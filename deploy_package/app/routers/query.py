"""Log query endpoints."""

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse

from app.database import get_db, get_server, list_servers
from app.main import render
from app.services.detection import run_detection_on_servers

router = APIRouter(tags=["query"])


@router.get("/query", response_class=HTMLResponse)
async def query_page(request: Request, db=Depends(get_db)):
    servers = await list_servers(db)
    now = datetime.now()
    return render(
        "query/form.html",
        {"request": request, "active_page": "query", "servers": servers, "now": now},
    )


@router.post("/api/query", response_class=HTMLResponse)
async def api_query(
    request: Request,
    server_ids: list[int] = Form(...),
    preset: str = Form(default=""),
    start_time_str: str = Form(default=""),
    end_time_str: str = Form(default=""),
    concurrency: int = Form(default=4),
    db=Depends(get_db),
):
    # Resolve time range
    now = datetime.now()
    mmin = None
    start_time = None
    end_time = None

    if preset:
        # Preset mode
        preset_map = {"10m": 10, "30m": 30, "1h": 60}
        mmin = preset_map.get(preset, 10)
        start_time = now - timedelta(minutes=mmin)
        end_time = now
    elif start_time_str and end_time_str:
        # Custom range mode
        start_time = datetime.fromisoformat(start_time_str)
        end_time = datetime.fromisoformat(end_time_str)
    else:
        # Default: last 30 minutes
        mmin = 30
        start_time = now - timedelta(minutes=30)
        end_time = now

    # Fetch selected servers
    server_list = []
    for sid in server_ids:
        try:
            s = await get_server(db, sid)
            server_list.append(s)
        except Exception:
            pass

    if not server_list:
        return HTMLResponse(
            '<div class="alert alert-warning">Please select at least one server</div>'
        )

    # Run detection
    results = await run_detection_on_servers(
        servers=server_list,
        start_time=start_time,
        end_time=end_time,
        mmin=mmin,
        concurrency=min(concurrency, 8),
    )

    return render(
        "query/results.html",
        {
            "request": request,
            "results": results,
            "start_time": start_time.strftime("%Y-%m-%d %H:%M:%S"),
            "end_time": end_time.strftime("%Y-%m-%d %H:%M:%S"),
        },
    )


@router.get("/api/query/servers", response_class=HTMLResponse)
async def api_query_servers(request: Request, db=Depends(get_db)):
    """Refresh the server checkbox list (HTMX fragment)."""
    servers = await list_servers(db)
    now = datetime.now()
    return render(
        "query/form.html",
        {"request": request, "servers": servers, "now": now},
        block="server_checkbox_block",
    )