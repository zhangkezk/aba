"""Download endpoints."""

import json

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse

from app.database import get_db, get_server
from app.main import render
from app.services.download_service import download_manager

router = APIRouter(tags=["download"])


@router.get("/download", response_class=HTMLResponse)
async def download_page(request: Request):
    """Download task status page."""
    tasks = download_manager.list_tasks()
    return render(
        "download/selection.html",
        {"request": request, "active_page": "download", "tasks": tasks},
    )


@router.post("/api/download/start", response_class=HTMLResponse)
async def api_download_start(
    request: Request,
    start_time: str = Form(default=""),
    end_time: str = Form(default=""),
    selections_json: str = Form(default="[]"),
    concurrency: int = Form(default=4),
    db=Depends(get_db),
):
    """Start downloading selected files."""
    try:
        selections = json.loads(selections_json)
    except json.JSONDecodeError:
        return HTMLResponse(
            '<div class="alert alert-error">Invalid selection data</div>'
        )

    if not selections:
        return HTMLResponse(
            '<div class="alert alert-warning">Please select at least one file</div>'
        )

    # Fetch all needed servers from DB
    server_ids = list({int(sel["server_id"]) for sel in selections})
    db_servers = []
    for sid in server_ids:
        try:
            s = await get_server(db, sid)
            db_servers.append(s)
        except Exception:
            pass

    # Start downloads
    await download_manager.start_batch_download(
        selections=selections,
        start_time=start_time,
        end_time=end_time,
        db_servers=db_servers,
        concurrency=min(concurrency, 8),
    )

    # Return progress view
    tasks = download_manager.list_tasks()
    return render(
        "download/progress.html",
        {"request": request, "tasks": tasks, "poll": True},
    )


@router.get("/api/download/progress", response_class=HTMLResponse)
async def api_download_progress(request: Request):
    """HTMX-polled progress fragment."""
    tasks = download_manager.list_tasks()
    return render(
        "download/progress.html",
        {"request": request, "tasks": tasks, "poll": True},
    )


@router.get("/api/download/{task_id}")
async def api_download_file(task_id: str):
    """Serve the downloaded tar.gz file."""
    task = download_manager.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Download task not found")
    if task.status != "completed":
        raise HTTPException(status_code=409, detail="File not yet ready")

    import os
    if not os.path.exists(task.file_path):
        raise HTTPException(status_code=404, detail="File was deleted")

    return FileResponse(
        path=task.file_path,
        media_type="application/gzip",
        filename=task.filename,
        headers={
            "Content-Disposition": f'attachment; filename="{task.filename}"'
        },
    )