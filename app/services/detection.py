"""Unified log file detection — active-period overlap algorithm.

For each log file, compute its "active period" (the time range during which
the program was writing to it). If the active period overlaps the query window,
the file is included.

Active period of a file = [previous file's mtime in same family, this file's mtime]
For the first file in a family, active period starts at 00:00 of the filename date.
"""

import asyncio
import logging
import re
import shlex
from collections import defaultdict
from datetime import datetime, timedelta

from app.services.ssh_service import DetectionResult, ssh_manager

logger = logging.getLogger(__name__)

# Regex: strip date suffix from filename to get base name
# bp99.log.2026-06-09-100.gz → base = bp99
# bp99ConPool.log.2026-06-09-0.gz → base = bp99ConPool
# bp99Bfm.log → base = bp99Bfm


def get_base_name(filename: str) -> str:
    """Extract the log family base name.

    All filenames follow the pattern: <base>.log[.<date>-<N>[.gz]]
    The base is everything before the first '.log'.
    """
    idx = filename.find(".log")
    if idx > 0:
        return filename[:idx]
    # Fallback if no ".log" found (should not happen with these servers)
    return filename.rsplit(".", 1)[0]


def extract_date_from_filename(filename: str) -> datetime | None:
    """Extract date string from filename like 'bp99.log.2026-06-09-100.gz'.

    Returns a datetime at midnight of the filename date, or None.
    """
    # Strip .gz if present
    f = filename[:-3] if filename.endswith(".gz") else filename
    m = re.search(r"(\d{4}-\d{2}-\d{2})-\d+$", f)
    if m:
        try:
            return datetime.strptime(m.group(1), "%Y-%m-%d")
        except ValueError:
            return None
    return None


async def detect_changed_files(
    server: dict,
    start_time: datetime,
    end_time: datetime,
    mmin: int | None = None,
) -> DetectionResult:
    """Detect log files whose active period overlaps the query window.

    The unified algorithm:
      1. List ALL files in the log directory with mtime
      2. Group by base name (log family)
      3. Sort each group by mtime
      4. Active period of file[i] = [file[i-1].mtime, file[i].mtime]
         (first file: start = filename date at 00:00)
      5. File matches if active period ∩ [start_time, end_time] ≠ ∅
    """
    result = DetectionResult(
        server_id=server["id"],
        server_name=server["name"],
        server_ip=server["ip"],
        success=False,
    )

    host = server["ip"]
    username = server["username"]
    password = server["password"]
    log_path = server["log_path"]
    file_filter = server.get("file_filter", "")

    path = shlex.quote(log_path.rstrip("/"))

    # ── Build find command: get ALL files with mtime ──
    # Use stat for portability (find -printf is GNU-only and can break on
    # some servers; stat is available on virtually all modern Unixes).
    # The pipeline: find lists paths, xargs runs stat to get epoch + path.
    cmd = (
        f"find {path} -type f -print0 2>/dev/null | "
        f"xargs -0 stat -c '%Y %n' 2>/dev/null"
        f" || find {path} -type f -exec stat -c '%Y %n' {{}} \\; 2>/dev/null"
    )

    ssh_result = await ssh_manager.execute_command(
        host=host, username=username, password=password, command=cmd,
    )

    if not ssh_result.success:
        result.error = ssh_result.error
        return result

    # ── Parse find output ──
    log_path_raw = log_path.rstrip("/")
    all_files: list[dict] = []
    for line in ssh_result.data.strip().split("\n"):
        line = line.strip()
        if not line:
            continue
        parts = line.split(" ", 1)
        if len(parts) != 2:
            continue
        try:
            epoch = float(parts[0])
            filepath = parts[1]

            # Skip entries that don't look like real file paths
            if not filepath.startswith(log_path_raw):
                logger.debug(f"Skipping path outside log dir: {filepath}")
                continue
            if not filepath.startswith("/"):
                logger.debug(f"Skipping non-absolute path: {filepath}")
                continue

            filename = filepath.split("/")[-1] if "/" in filepath else filepath

            # Skip entries whose "filename" looks like an ls -l permission string
            # e.g. "-rw-r-----", "drwxr-xr-x"
            if (len(filename) == 10 and filename[0] in ("-", "d", "l", "c", "b", "p", "s")
                    and all(c in "-rwxstTlLbcdp" for c in filename)):
                logger.warning(f"Skipping ls-l permission string parsed as filename: {filename}")
                continue

            # Validate epoch is reasonable (after year 2000, before year 2100)
            if epoch < 946684800:  # 2000-01-01 00:00:00 UTC
                logger.debug(f"Skipping file with old epoch ({epoch}): {filename}")
                continue

            mtime = datetime.fromtimestamp(epoch)
            base = get_base_name(filename)
            file_date = extract_date_from_filename(filename)
            all_files.append({
                "path": filepath,
                "filename": filename,
                "base": base,
                "mtime": mtime,
                "file_date": file_date,
            })
        except (ValueError, OSError):
            continue

    if not all_files:
        # No files at all — fallback
        ls_result = await ssh_manager.execute_command(
            host=host, username=username, password=password,
            command=f"ls -ltr {path} | tail -10",
        )
        result.success = True
        result.no_matches = True
        result.last10_output = ls_result.data if ls_result.success else ls_result.error
        return result

    # ── Group by base name and sort by mtime ──
    groups: dict[str, list[dict]] = defaultdict(list)
    for f in all_files:
        groups[f["base"]].append(f)

    for base in groups:
        groups[base].sort(key=lambda x: x["mtime"])

    # ── Compute active period for each file ──
    matched_files: set[str] = set()

    for base, files in groups.items():
        for i, f in enumerate(files):
            # Active start
            if i > 0:
                active_start = files[i - 1]["mtime"]
            else:
                # First file in family
                if f["file_date"]:
                    active_start = f["file_date"]  # midnight of filename date
                else:
                    # No date in filename — use mtime - 1 day as fallback
                    active_start = f["mtime"] - timedelta(days=1)

            # Active end
            active_end = f["mtime"]

            # Check overlap with query window: [active_start, active_end] ∩ [start_time, end_time]
            # Overlap exists if: active_start < end_time AND active_end >= start_time
            if active_start < end_time and active_end >= start_time:
                # Apply file_filter if set
                if file_filter:
                    # Simple glob matching: check if filename matches the pattern
                    import fnmatch
                    if fnmatch.fnmatch(f["filename"], file_filter):
                        matched_files.add(f["path"])
                else:
                    matched_files.add(f["path"])

    # ── Return results ──
    matched = sorted(matched_files)

    if matched:
        result.success = True
        result.matched_files = matched
    else:
        # No matches — fallback with ls -ltr
        ls_result = await ssh_manager.execute_command(
            host=host, username=username, password=password,
            command=f"ls -ltr {path} | tail -10",
        )
        result.success = True
        result.no_matches = True
        result.last10_output = ls_result.data if ls_result.success else ls_result.error

    return result


async def run_detection_on_servers(
    servers: list[dict],
    start_time: datetime,
    end_time: datetime,
    mmin: int | None = None,
    concurrency: int = 4,
) -> list[DetectionResult]:
    """Run detection on multiple servers concurrently."""
    ssh_manager.semaphore = asyncio.Semaphore(concurrency)

    async def detect_one(server: dict) -> DetectionResult:
        return await detect_changed_files(server, start_time, end_time, mmin)

    tasks = [detect_one(s) for s in servers]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    processed = []
    for i, r in enumerate(results):
        if isinstance(r, Exception):
            processed.append(
                DetectionResult(
                    server_id=servers[i]["id"],
                    server_name=servers[i]["name"],
                    server_ip=servers[i]["ip"],
                    success=False,
                    error=f"Internal error: {r}",
                )
            )
        else:
            processed.append(r)

    return processed
