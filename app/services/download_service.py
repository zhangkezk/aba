"""Download manager for streaming tar.gz files from remote servers.

Files are streamed from the remote server via tar -czf - and written locally.
No temporary files are left on the remote server.
"""

import asyncio
import json
import logging
import os
import shlex
import uuid
from dataclasses import dataclass, field
from datetime import datetime

import aiofiles
import asyncssh

from app.config import config
from app.services.ssh_service import ssh_manager

logger = logging.getLogger(__name__)


@dataclass
class DownloadTask:
    """Represents a single download task for one server."""
    task_id: str
    server_id: int
    server_name: str
    server_ip: str
    status: str = "pending"  # pending, running, completed, failed
    progress: int = 0  # bytes written
    file_path: str = ""  # local tar.gz path
    filename: str = ""
    error: str = ""


class DownloadManager:
    """Manages concurrent downloads."""

    def __init__(self):
        self._tasks: dict[str, DownloadTask] = {}
        self._semaphore: asyncio.Semaphore | None = None

    def _get_semaphore(self, concurrency: int) -> asyncio.Semaphore:
        if self._semaphore is None or self._semaphore._value != concurrency:
            self._semaphore = asyncio.Semaphore(concurrency)
        return self._semaphore

    def create_task(
        self,
        task_id: str,
        server_id: int,
        server_name: str,
        server_ip: str,
        start_time: str,
        end_time: str,
    ) -> DownloadTask:
        """Create a download task and a local file path."""
        # Generate safe filename
        safe_start = start_time.replace(":", "").replace(" ", "-")[:15]
        safe_end = end_time.replace(":", "").replace(" ", "-")[:15]
        safe_name = server_name.replace(" ", "_").replace("/", "_")
        safe_ip = server_ip.replace(".", "-")
        filename = f"{safe_name}_{safe_ip}_{safe_start}_{safe_end}.tar.gz"
        file_path = os.path.join(config.DOWNLOAD_DIR, filename)

        # Ensure unique
        base, ext = os.path.splitext(file_path)
        counter = 1
        while os.path.exists(file_path):
            file_path = f"{base}_{counter}{ext}"
            counter += 1

        task = DownloadTask(
            task_id=task_id,
            server_id=server_id,
            server_name=server_name,
            server_ip=server_ip,
            file_path=file_path,
            filename=os.path.basename(file_path),
        )
        self._tasks[task_id] = task
        return task

    def get_task(self, task_id: str) -> DownloadTask | None:
        return self._tasks.get(task_id)

    def list_tasks(self) -> list[DownloadTask]:
        return list(self._tasks.values())

    async def download_server_files(
        self,
        server: dict,
        file_paths: list[str],
        start_time: str,
        end_time: str,
        concurrency: int = 4,
    ) -> DownloadTask:
        """Download selected files from a single server.

        Args:
            server: Server dict from the database.
            file_paths: List of file paths (basenames) relative to log_path.
            start_time: Start time string (for filename).
            end_time: End time string (for filename).
            concurrency: Max concurrent downloads.

        Returns:
            DownloadTask with completion status.
        """
        task_id = str(uuid.uuid4())[:8]
        task = self.create_task(
            task_id=task_id,
            server_id=server["id"],
            server_name=server["name"],
            server_ip=server["ip"],
            start_time=start_time,
            end_time=end_time,
        )

        sem = self._get_semaphore(concurrency)

        async def _download():
            async with sem:
                task.status = "running"

                # Build tar command: cd to log_path, tar specific files to stdout
                # Filter out entries that look like ls -l output (start with '-', 'd', 'l', etc.)
                # and use -- to prevent tar from misinterpreting filenames as options
                log_path = shlex.quote(server["log_path"].rstrip("/"))
                safe_files = []
                for f in file_paths:
                    basename = f.split("/")[-1]
                    # Skip entries that look like ls -l permission strings
                    if basename.startswith("-") and len(basename) == 10:
                        logger.warning(f"Skipping likely permission string: {basename}")
                        continue
                    safe_files.append(basename)
                if not safe_files:
                    task.status = "failed"
                    task.error = "没有有效的文件名（所有文件路径都被过滤）"
                    return
                files_arg = " ".join(shlex.quote(f) for f in safe_files)
                cmd = f"cd {log_path} && tar -czf - -- {files_arg}"
                logger.info(f"Download from {server['name']}: tar {len(safe_files)} files")

                try:
                    async with asyncssh.connect(
                        host=server["ip"],
                        username=server["username"],
                        password=server["password"],
                        known_hosts=None,
                        connect_timeout=config.SSH_TIMEOUT,
                    ) as conn:
                        proc = await conn.create_process(cmd, encoding=None)

                        # Read from stdout until EOF (don't rely on at_eof() —
                        # it has a race condition with fast-exiting processes)
                        async with aiofiles.open(task.file_path, "wb") as f:
                            while True:
                                try:
                                    data = await asyncio.wait_for(
                                        proc.stdout.read(65536),
                                        timeout=config.SSH_COMMAND_TIMEOUT,
                                    )
                                except asyncio.TimeoutError:
                                    raise asyncssh.TimeoutError("stdout read timed out")
                                if not data:
                                    break
                                await f.write(data)
                                task.progress += len(data)

                        await proc.wait()

                    # Check output: proc.returncode is an int (exit status), safer than wait() return
                    file_exists = os.path.exists(task.file_path)
                    file_size = os.path.getsize(task.file_path) if file_exists else 0
                    logger.info(
                        f"Download {server['name']}: returncode={proc.returncode}, "
                        f"file_size={file_size}"
                    )

                    if proc.returncode is not None and proc.returncode != 0:
                        task.status = "failed"
                        task.error = f"远程 tar 命令失败 (exit code: {proc.returncode})"
                    elif file_size > 0:
                        task.status = "completed"
                    else:
                        task.status = "failed"
                        task.error = "下载的文件为空"

                except (asyncssh.PermissionDenied, asyncssh.PasswordChangeRequired,
                        asyncssh.IllegalUserName):
                    task.status = "failed"
                    task.error = "SSH 认证失败"
                    logger.warning(f"SSH auth failed for {server['name']} ({server['ip']})")
                except asyncssh.TimeoutError:
                    task.status = "failed"
                    task.error = "SSH 操作超时"
                    logger.warning(f"SSH timeout for {server['name']} ({server['ip']})")
                except asyncssh.ProcessError as e:
                    task.status = "failed"
                    task.error = f"远程命令执行失败: {e}"
                    logger.warning(f"Remote command failed for {server['name']}: {e}")
                except asyncssh.ChannelOpenError as e:
                    task.status = "failed"
                    task.error = f"SSH 通道打开失败: {e}"
                    logger.warning(f"SSH channel open failed for {server['name']}: {e}")
                except asyncssh.DisconnectError as e:
                    task.status = "failed"
                    task.error = f"SSH 连接断开: {e}"
                    logger.warning(f"SSH disconnected for {server['name']} ({server['ip']}): {e}")
                except OSError as e:
                    task.status = "failed"
                    task.error = f"网络错误: {e}"
                    logger.warning(f"Network error for {server['name']} ({server['ip']}): {e}")
                except Exception as e:
                    task.status = "failed"
                    task.error = f"下载失败: {e}"
                    logger.exception(f"Download error for {server['name']} ({server['ip']})")

        # Start download in background
        asyncio.create_task(_download())
        return task

    async def start_batch_download(
        self,
        selections: list[dict],
        start_time: str,
        end_time: str,
        db_servers: list[dict],
        concurrency: int = 4,
    ) -> list[DownloadTask]:
        """Start downloads for multiple servers concurrently.

        Args:
            selections: List of {server_id, file_path, ...} from the UI.
            start_time: Start time string.
            end_time: End time string.
            db_servers: Full server dicts from the database.
            concurrency: Max concurrent downloads.

        Returns:
            List of DownloadTask objects.
        """
        # Group files by server
        server_files: dict[int, list[str]] = {}
        for sel in selections:
            sid = int(sel["server_id"])
            if sid not in server_files:
                server_files[sid] = []
            server_files[sid].append(sel["file_path"])

        # Build server lookup
        server_map = {s["id"]: s for s in db_servers}

        tasks = []
        for sid, files in server_files.items():
            if sid not in server_map:
                continue
            task = await self.download_server_files(
                server=server_map[sid],
                file_paths=files,
                start_time=start_time,
                end_time=end_time,
                concurrency=concurrency,
            )
            tasks.append(task)

        return tasks


# Singleton
download_manager = DownloadManager()