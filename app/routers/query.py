"""Log query endpoints."""

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse

from app.database import get_db, get_server, search_servers
from app.main import render
from app.services.detection import run_detection_on_servers

router = APIRouter(tags=["query"])


@router.get("/query", response_class=HTMLResponse)
async def query_page(
    request: Request,
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    db=Depends(get_db),
):
    """Main query page with initial server list."""
    servers, total, total_pages = await search_servers(db, query=q, page=page, per_page=10)
    now = datetime.now()
    return render(
        "query/form.html",
        {
            "request": request,
            "active_page": "query",
            "servers": servers,
            "total": total,
            "total_pages": total_pages,
            "page": page,
            "query": q,
            "now": now,
        },
    )


@router.get("/api/query/servers/search", response_class=HTMLResponse)
async def api_search_servers(
    request: Request,
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=10, ge=1, le=50),
    view: str = Query(default="dropdown"),
    db=Depends(get_db),
):
    """HTMX endpoint: returns dropdown suggestions or result list with checkboxes."""
    servers, total, total_pages = await search_servers(
        db, query=q, page=page, per_page=per_page
    )
    if view == "list":
        # Return the full server list with checkboxes and pagination
        template = "query/_server_result_list.html"
    else:
        # Return compact dropdown suggestions
        template = "query/_server_dropdown.html"
    return render(
        template,
        {
            "request": request,
            "servers": servers,
            "total": total,
            "total_pages": total_pages,
            "page": page,
            "query": q,
        },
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
        preset_map = {"10m": 10, "30m": 30, "1h": 60}
        mmin = preset_map.get(preset, 10)
        start_time = now - timedelta(minutes=mmin)
        end_time = now
    elif start_time_str and end_time_str:
        start_time = datetime.fromisoformat(start_time_str)
        end_time = datetime.fromisoformat(end_time_str)
    else:
        mmin = 30
        start_time = now - timedelta(minutes=30)
        end_time = now

    server_list = []
    for sid in server_ids:
        try:
            s = await get_server(db, sid)
            server_list.append(s)
        except Exception:
            pass

    if not server_list:
        return HTMLResponse(
            '<div class="alert alert-warning">请至少选择一台服务器</div>'
        )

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
