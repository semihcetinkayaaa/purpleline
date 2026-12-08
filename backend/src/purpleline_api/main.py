"""Purpleline API giriş noktası.

Yerelde çalıştırmak için (backend klasöründe, SSH tüneli açıkken):
    uv run fastapi dev src/purpleline_api/main.py
Belgeler ve deneme sayfası: http://127.0.0.1:8000/docs
"""

from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from purpleline_api import alarms, auth, incidents, integration, shifts, teams, tokens
from purpleline_api.config import settings
from purpleline_api.db import get_session
from purpleline_api.logging_setup import RequestLogMiddleware, setup_logging
from purpleline_api.mcp_server import mcp_uygulamasi

setup_logging()

# Purpleline MCP (yapay zekâ / sesli asistan araçları): /mcp adresinde, ekip entegrasyon anahtarıyla
_mcp_app, _mcp_asgi = mcp_uygulamasi()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    async with _mcp_app.router.lifespan_context(_mcp_app):  # MCP oturum yöneticisini başlatır
        yield


app = FastAPI(
    lifespan=lifespan,
    title="Purpleline API",
    version="0.1.0",
    description="Uygulama yönetim ekipleri için nöbet (on-call) platformu.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)
app.add_middleware(RequestLogMiddleware)

app.include_router(auth.router)
app.include_router(teams.router)
app.include_router(shifts.router)
app.include_router(tokens.router)
app.include_router(integration.router)
app.include_router(alarms.api)
app.include_router(alarms.web)
app.include_router(incidents.web)
app.include_router(incidents.callbacks)

SessionDep = Annotated[Session, Depends(get_session)]


@app.get("/health", tags=["sistem"])
def health() -> dict[str, str]:
    """API ayakta mı? Veritabanına dokunmaz."""
    return {"status": "ok"}


@app.get("/health/db", tags=["sistem"])
def health_db(session: SessionDep) -> dict[str, str]:
    try:
        session.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Veritabanına bağlanılamadı") from exc
    return {"status": "ok", "database": "ok"}


# En sonda: yukarıdaki API yollarıyla eşleşmeyen istekler MCP uygulamasına gider (/mcp)
app.mount("/", _mcp_asgi)
