"""FastAPI application entry point."""

import logging
import os
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import config
from app.database import init_db

# Configure root logger: always output to stderr so errors are visible
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    stream=sys.stderr,
)


templates = Jinja2Templates(directory="app/templates")


def render(name: str, context: dict = None, status_code: int = 200, block: str = None) -> HTMLResponse:
    """Render a Jinja2 template and return an HTMLResponse.

    This helper avoids the API incompatibility between Starlette 0.x and 1.x
    (where TemplateResponse signature changed from (name, context) to
    (request, name, context)).

    If `block` is given, only that Jinja2 block is rendered (for HTMX fragments).
    """
    if context is None:
        context = {}

    template = templates.get_template(name)


    if block and block in template.blocks:
        # Render only the named block (HTMX fragment)
        ctx = template.new_context(context)
        content = "".join(template.blocks[block](ctx))
    else:
        content = template.render(context)

    return HTMLResponse(content, status_code=status_code)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown lifecycle."""
    # Startup
    await init_db()
    os.makedirs(config.DOWNLOAD_DIR, exist_ok=True)
    yield
    # Shutdown: nothing to clean up


app = FastAPI(title="Log Download Assistant", lifespan=lifespan)

# Static files
app.mount("/static", StaticFiles(directory="app/static"), name="static")


@app.get("/")
async def index(request: Request):
    return render("index.html", {"request": request, "active_page": "home"})


# ── Import routers ──
from app.routers import servers, query, download
from app.tools.router import router as tools_router
app.include_router(servers.router)
app.include_router(query.router)
app.include_router(download.router)
app.include_router(tools_router)
