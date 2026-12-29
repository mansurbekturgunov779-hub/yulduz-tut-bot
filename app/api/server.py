from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import build_api_router
from app.config import BASE_DIR
from app.services import GameService

WEBAPP_DIR: Path = BASE_DIR / "webapp"


def create_app(service: GameService, bot: Any | None = None) -> FastAPI:
    app = FastAPI(title="Yulduz Tut Bot & Mini App API", version="3.0.0")
    app.state.service = service
    app.state.bot = bot

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(build_api_router())

    if WEBAPP_DIR.exists():
        app.mount("/webapp", StaticFiles(directory=str(WEBAPP_DIR), html=True), name="webapp")

    @app.get("/", include_in_schema=False)
    async def root() -> Any:
        index_file = WEBAPP_DIR / "index.html"
        if index_file.exists():
            return RedirectResponse(url="/webapp/")
        return FileResponse(index_file) if index_file.exists() else {"service": "Yulduz Tut API", "status": "ok"}

    return app
