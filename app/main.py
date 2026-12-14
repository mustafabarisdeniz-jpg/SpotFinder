from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.core.database import engine, init_db
from app.routers import auth, facilities, lobbies, reservations, users
from app.tasks.reservation_monitor import (
    process_reservation_timeouts,
    start_reservation_scheduler,
    stop_reservation_scheduler,
)

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Uygulama başlangıcında tabloları senkronize eder ve APScheduler zamanlayıcısını başlatır."""
    await init_db()
    await process_reservation_timeouts()
    start_reservation_scheduler()
    try:
        yield
    finally:
        stop_reservation_scheduler()
        await engine.dispose()


openapi_tags = [
    {
        "name": "Auth (Kimlik Doğrulama)",
        "description": "`.edu.tr` kurumsal e-posta doğrulamalı kayıt ve JWT Access Token işlemleri.",
    },
    {
        "name": "Users (Kullanıcı Profili)",
        "description": "Oturum açmış öğrencinin profil, `reliability_score` ve `spot_badge` (SpotRozet) sorgulama işlemleri.",
    },
    {
        "name": "Facilities (Tesisler ve Masalar)",
        "description": (
            "Kütüphane ve gençlik merkezlerinin anlık doluluk oranları, kat/priz/alan tipi filtreli "
            "masa sorgulamaları ve gelecek 3 saatlik yoğunluk tahmini / alternatif sakin tesis önerisi."
        ),
    },
    {
        "name": "Reservations (Dinamik Rezervasyon, QR & Mola)",
        "description": (
            "Zaman çakışması korumalı masa rezervasyonu, QR check-in, +10 dk otobüs gecikmesi esnekliği, "
            "45+15 dk akıllı mola yönetimi ve erken çıkış (check-out) işlemleri."
        ),
    },
    {
        "name": "Micro-Lobbies (Çalışma Arkadaşı Eşleşmesi)",
        "description": (
            "Ortak çalışma ve etkinlik alanlarında `#Ders_Etiketi` ile çalışma arkadaşı lobisi açma, "
            "etikete göre filtreleme, katılım isteği gönderme ve kurucu onayı işlemleri."
        ),
    },
    {
        "name": "Sistem",
        "description": "Web arayüzü, servis bilgisi ve sağlık kontrolü uçları.",
    },
]

app = FastAPI(
    title=settings.PROJECT_NAME,
    version="1.0.0",
    description=(
        "**SpotFinder** – Kampüs kütüphaneleri ve belediye gençlik/etüt merkezleri için "
        "anlık doluluk takibi, QR kod doğrulamalı dinamik rezervasyon, +10 dk otobüs gecikmesi esnekliği, "
        "45+15 dk akıllı mola yönetimi, SpotRozet öncelik puanı, yoğunluk tahmini ve mikro-lobi eşleşme platformu."
    ),
    openapi_tags=openapi_tags,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.include_router(auth.router, prefix=settings.API_V1_PREFIX)
app.include_router(users.router, prefix=settings.API_V1_PREFIX)
app.include_router(facilities.router, prefix=settings.API_V1_PREFIX)
app.include_router(reservations.router, prefix=settings.API_V1_PREFIX)
app.include_router(lobbies.router, prefix=settings.API_V1_PREFIX)


@app.get(
    "/",
    include_in_schema=False,
    response_class=FileResponse,
)
async def serve_frontend() -> FileResponse:
    """Kök dizinde modern tek sayfa SpotFinder Web Arayüzünü önbelleksiz başlıkla servis eder."""
    return FileResponse(
        STATIC_DIR / "index.html",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


@app.get(
    "/api/info",
    tags=["Sistem"],
    summary="API Sürüm ve Servis Bilgisi",
    description="SpotFinder API sürüm ve dokümantasyon bağlantı bilgisini JSON olarak döner.",
)
async def api_info() -> dict[str, str]:
    return {
        "service": settings.PROJECT_NAME,
        "version": "1.0.0",
        "frontend_url": "/",
        "docs_url": "/docs",
    }


@app.get(
    "/health",
    tags=["Sistem"],
    summary="Sağlık Kontrolü (Health Check)",
    description="API servisinin ve arka plan zamanlayıcısının ayakta olduğunu doğrular.",
)
async def health_check() -> dict[str, str]:
    return {"status": "ok"}
