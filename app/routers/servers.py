"""Server CRUD + CSV import endpoints."""

import csv
import io

from fastapi import APIRouter, Depends, Form, Query, Request, UploadFile
from fastapi.responses import HTMLResponse

from app.database import (
    create_server,
    delete_server,
    delete_servers_batch,
    get_db,
    get_server,
    list_servers,
    search_servers,
    update_server,
)
from app.main import render

router = APIRouter(tags=["servers"])


# ── Pages ───────────────────────────────────────────────────────────────

@router.get("/servers", response_class=HTMLResponse)
async def servers_page(
    request: Request,
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    db=Depends(get_db),
):
    servers, total, total_pages = await search_servers(db, query=q, page=page, per_page=10)
    return render(
        "servers/list.html",
        {
            "request": request,
            "servers": servers,
            "total": total,
            "total_pages": total_pages,
            "page": page,
            "query": q,
            "active_page": "servers",
        },
    )


@router.get("/api/servers/import/page", response_class=HTMLResponse)
async def import_page(request: Request):
    return render("servers/import.html", {"request": request, "active_page": "servers"})


# ── CRUD API ────────────────────────────────────────────────────────────

@router.get("/api/servers", response_class=HTMLResponse)
async def api_list_servers(request: Request, db=Depends(get_db)):
    servers = await list_servers(db)
    return render(
        "servers/list.html", {"request": request, "servers": servers, "active_page": "servers"},
        block="server_table_block"
    )


@router.post("/api/servers", response_class=HTMLResponse)
async def api_create_server(
    request: Request,
    name: str = Form(...),
    ip: str = Form(...),
    username: str = Form(...),
    password: str = Form(...),
    log_path: str = Form(...),
    file_filter: str = Form(default=""),
    db=Depends(get_db),
):
    await create_server(db, {
        "name": name.strip(), "ip": ip.strip(), "username": username.strip(),
        "password": password, "log_path": log_path.strip(), "file_filter": file_filter.strip(),
    })
    servers = await list_servers(db)
    return render(
        "servers/list.html", {"request": request, "servers": servers, "active_page": "servers"},
        block="server_table_block"
    )


@router.get("/api/servers/search", response_class=HTMLResponse)
async def api_search_servers(
    request: Request,
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    db=Depends(get_db),
):
    """HTMX endpoint: returns paginated, searchable server list with checkboxes."""
    servers, total, total_pages = await search_servers(
        db, query=q, page=page, per_page=10
    )
    return render(
        "servers/list.html",
        {
            "request": request,
            "servers": servers,
            "total": total,
            "total_pages": total_pages,
            "page": page,
            "query": q,
            "active_page": "servers",
        },
        block="server_table_block"
    )


@router.get("/api/servers/{server_id}", response_class=HTMLResponse)
async def api_get_server_edit_form(request: Request, server_id: int, db=Depends(get_db)):
    server = await get_server(db, server_id)
    return render(
        "servers/list.html", {"request": request, "edit_server": server, "active_page": "servers"},
        block="edit_form_block"
    )


@router.put("/api/servers/{server_id}", response_class=HTMLResponse)
async def api_update_server(
    request: Request,
    server_id: int,
    name: str = Form(...),
    ip: str = Form(...),
    username: str = Form(...),
    password: str = Form(...),
    log_path: str = Form(...),
    file_filter: str = Form(default=""),
    db=Depends(get_db),
):
    await update_server(db, server_id, {
        "name": name.strip(), "ip": ip.strip(), "username": username.strip(),
        "password": password, "log_path": log_path.strip(), "file_filter": file_filter.strip(),
    })
    servers = await list_servers(db)
    return render(
        "servers/list.html", {"request": request, "servers": servers, "active_page": "servers"},
        block="server_table_block"
    )


@router.delete("/api/servers/{server_id}", response_class=HTMLResponse)
async def api_delete_server(request: Request, server_id: int, db=Depends(get_db)):
    await delete_server(db, server_id)
    servers = await list_servers(db)
    return render(
        "servers/list.html", {"request": request, "servers": servers, "active_page": "servers"},
        block="server_table_block"
    )


@router.post("/api/servers/batch-delete", response_class=HTMLResponse)
async def api_batch_delete_servers(
    request: Request,
    ids: list[int] = Form(...),
    db=Depends(get_db),
):
    """Delete multiple servers by ID list."""
    deleted_count = await delete_servers_batch(db, ids)
    servers = await list_servers(db)
    return render(
        "servers/list.html",
        {
            "request": request,
            "servers": servers,
            "active_page": "servers",
            "batch_delete_result": deleted_count,
        },
        block="server_table_block"
    )


# ── CSV Import ──────────────────────────────────────────────────────────

@router.post("/api/servers/import", response_class=HTMLResponse)
async def api_import_csv(request: Request, file: UploadFile, db=Depends(get_db)):
    if not file.filename or not file.filename.endswith(".csv"):
        return HTMLResponse(
            '<div class="alert alert-error">Not a .csv file</div>'
        )

    content = await file.read()
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = content.decode("gbk")
        except UnicodeDecodeError:
            return HTMLResponse(
                '<div class="alert alert-error">Cannot decode file. Use UTF-8 or GBK encoding.</div>'
            )

    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        return HTMLResponse(
            '<div class="alert alert-error">CSV file is empty or invalid</div>'
        )

    # Normalize field names: strip whitespace, lowercase
    fieldnames = [f.strip().lower() for f in reader.fieldnames]

    required_fields = {"name", "ip", "username", "password", "log_path"}
    if not required_fields.issubset(set(fieldnames)):
        missing = required_fields - set(fieldnames)
        return HTMLResponse(
            f'<div class="alert alert-error">CSV missing columns: {", ".join(missing)}. '
            f'Required: name, ip, username, password, log_path</div>'
        )

    success_count = 0
    skipped = []
    errors = []

    for i, row in enumerate(reader, start=1):
        # Normalize keys
        row = {k.strip().lower(): v.strip() if v else "" for k, v in row.items()}

        name = row.get("name", "")
        if not name:
            skipped.append(f"Row {i}: empty name")
            continue

        try:
            await create_server(db, {
                "name": name,
                "ip": row.get("ip", ""),
                "username": row.get("username", ""),
                "password": row.get("password", ""),
                "log_path": row.get("log_path", ""),
                "file_filter": row.get("file_filter", ""),
            })
            success_count += 1
        except Exception as e:
            detail = str(e.detail) if hasattr(e, "detail") else str(e)
            errors.append(f"Row {i} ({name}): {detail}")

    servers = await list_servers(db)

    return render(
        "servers/list.html",
        {
            "request": request,
            "servers": servers,
            "active_page": "servers",
            "import_result": {
                "success": success_count,
                "skipped": skipped,
                "errors": errors,
            },
        },
        block="server_table_block"
    )