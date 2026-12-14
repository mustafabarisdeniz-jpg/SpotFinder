"""SpotFinder Örnek Veri (Seed Data) Yükleme Scripti.

DEÜ Merkez Kütüphane, DEÜ İİBF Kütüphane ve Buca Belediyesi Gençlik Merkezi,
26 örnek masa, son 4 haftalık saatlik yoğunluk geçmişi (occupancy_logs) ve
arayüz demo öğrenci hesaplarını Neon PostgreSQL veritabanına idempotent olarak yükler.

Kullanım:
    python seed.py
"""

import asyncio
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
import hashlib
from typing import Any

from sqlalchemy import func, select

from app.core.database import AsyncSessionLocal, engine, init_db
from app.core.security import hash_password
from app.models.enums import SpotStatus, UserRole, ZoneType
from app.models.facility import Facility, ZoneAndSpot
from app.models.occupancy_log import OccupancyLog
from app.models.user import User


def _generate_qr_token(spot_code: str) -> str:
    """Masa kodu üzerinden deterministik ve benzersiz QR doğrulama anahtarı üretir."""
    digest = hashlib.sha256(
        f"spotfinder-qr-2026:{spot_code}".encode("utf-8")
    ).hexdigest()[:16]
    return f"SF-QR-{spot_code}-{digest}"


SEED_FACILITIES: list[dict[str, Any]] = [
    {
        "name": "DEÜ Merkez Kütüphane",
        "campus_or_district": "Tınaztepe",
        "latitude": Decimal("38.368810"),
        "longitude": Decimal("27.209420"),
        "total_capacity": 600,
        "is_exam_week_mode": True,
        "open_time": time(0, 0),
        "close_time": time(23, 59),
        "base_profile": "high_exam",
        "spots": [
            {
                "zone_name": "2. Kat Sessiz Salon",
                "zone_type": ZoneType.SILENT,
                "spot_code": f"TINAZ-K2-M{i:02d}",
                "has_power_outlet": True,
            }
            for i in range(1, 7)
        ]
        + [
            {
                "zone_name": "Zemin Kat Grup Çalışma",
                "zone_type": ZoneType.COLLABORATIVE,
                "spot_code": f"TINAZ-ZK-G{i:02d}",
                "has_power_outlet": True,
            }
            for i in range(1, 5)
        ],
    },
    {
        "name": "DEÜ İİBF Kütüphane",
        "campus_or_district": "Dokuzçeşmeler",
        "latitude": Decimal("38.385420"),
        "longitude": Decimal("27.167840"),
        "total_capacity": 250,
        "is_exam_week_mode": False,
        "open_time": time(8, 30),
        "close_time": time(21, 0),
        "base_profile": "moderate_campus",
        "spots": [
            {
                "zone_name": "1. Kat Sessiz Okuma Salonu",
                "zone_type": ZoneType.SILENT,
                "spot_code": f"IIBF-K1-M{i:02d}",
                "has_power_outlet": i % 2 == 1 or i <= 3,
            }
            for i in range(1, 6)
        ]
        + [
            {
                "zone_name": "Zemin Kat Ortak Proje Alanı",
                "zone_type": ZoneType.COLLABORATIVE,
                "spot_code": f"IIBF-ZK-G{i:02d}",
                "has_power_outlet": True,
            }
            for i in range(1, 4)
        ],
    },
    {
        "name": "Buca Belediyesi Gençlik Merkezi",
        "campus_or_district": "Buca / Dokuzçeşmeler",
        "latitude": Decimal("38.388150"),
        "longitude": Decimal("27.172510"),
        "total_capacity": 180,
        "is_exam_week_mode": False,
        "open_time": time(9, 0),
        "close_time": time(22, 0),
        "base_profile": "calm_municipal",
        "spots": [
            {
                "zone_name": "Etüt ve Sessiz Çalışma Salonu",
                "zone_type": ZoneType.SILENT,
                "spot_code": f"BUCA-ETUT-M{i:02d}",
                "has_power_outlet": True,
            }
            for i in range(1, 5)
        ]
        + [
            {
                "zone_name": "Ortak Çalışma ve Atölye Alanı",
                "zone_type": ZoneType.COLLABORATIVE,
                "spot_code": f"BUCA-ORT-G{i:02d}",
                "has_power_outlet": True,
            }
            for i in range(1, 3)
        ]
        + [
            {
                "zone_name": "Sosyal Etkinlik ve Satranç Alanı",
                "zone_type": ZoneType.EVENT_SOCIAL,
                "spot_code": f"BUCA-SOS-E{i:02d}",
                "has_power_outlet": False,
            }
            for i in range(1, 3)
        ],
    },
]

DEMO_USERS: list[dict[str, Any]] = [
    {
        "full_name": "Ayşe Demir",
        "email": "ayse.demir@ogr.deu.edu.tr",
        "password": "SpotFinder2026!",
        "department": "Yönetim Bilişim Sistemleri",
        "reliability_score": 96,
    },
    {
        "full_name": "Mehmet Kaya",
        "email": "mehmet.kaya@ogr.deu.edu.tr",
        "password": "SpotFinder2026!",
        "department": "İktisat",
        "reliability_score": 84,
    },
]


def _synthetic_hourly_occupancy(profile: str, dow: int, hod: int, week_idx: int) -> float:
    """Tesis profiline ve günün saatine göre gerçekçi tarihsel doluluk yüzdesi üretir."""
    jitter = ((week_idx * 3 + dow * 2 + hod) % 5) - 2.0  # -2 .. +2
    if profile == "high_exam":
        # 7/24 açık merkez kütüphane: gündüz ve akşam %86-%95, gece %68-%80
        if 9 <= hod <= 22:
            base = 91.0
        elif 23 <= hod or hod <= 2:
            base = 84.0
        else:
            base = 74.0
    elif profile == "moderate_campus":
        if 10 <= hod <= 18:
            base = 56.0 if dow < 5 else 42.0
        elif 8 <= hod <= 21:
            base = 44.0
        else:
            base = 12.0
    else:
        # Belediye gençlik merkezi: sakin alternatif (%36-%52)
        if 11 <= hod <= 20:
            base = 48.0 if dow < 5 else 52.0
        elif 9 <= hod <= 22:
            base = 35.0
        else:
            base = 10.0
    return round(min(99.0, max(5.0, base + jitter)), 1)


async def seed_data() -> None:
    """Tabloları doğrular; tesisleri, masaları, demo öğrencileri ve yoğunluk loglarını ekler."""
    print("[1/4] Veritabanı tabloları kontrol ediliyor / senkronize ediliyor...")
    await init_db()

    created_facilities = 0
    created_spots = 0
    created_users = 0
    created_logs = 0

    async with AsyncSessionLocal() as session:
        print("[2/4] Örnek tesisler ve çalışma masaları kontrol ediliyor...")
        facility_map: dict[str, Facility] = {}

        for fac_data in SEED_FACILITIES:
            result = await session.execute(
                select(Facility).where(Facility.name == fac_data["name"])
            )
            facility = result.scalar_one_or_none()

            if facility is None:
                facility = Facility(
                    name=fac_data["name"],
                    campus_or_district=fac_data["campus_or_district"],
                    latitude=fac_data["latitude"],
                    longitude=fac_data["longitude"],
                    total_capacity=fac_data["total_capacity"],
                    is_exam_week_mode=fac_data["is_exam_week_mode"],
                    open_time=fac_data["open_time"],
                    close_time=fac_data["close_time"],
                )
                session.add(facility)
                await session.flush()
                created_facilities += 1
                print(f"  + Tesis eklendi: {facility.name} ({facility.campus_or_district})")
            else:
                print(f"  = Tesis mevcut: {facility.name}")

            facility_map[fac_data["name"]] = facility

            for spot_data in fac_data["spots"]:
                spot_result = await session.execute(
                    select(ZoneAndSpot).where(
                        ZoneAndSpot.spot_code == spot_data["spot_code"]
                    )
                )
                if spot_result.scalar_one_or_none() is None:
                    spot = ZoneAndSpot(
                        facility_id=facility.id,
                        zone_name=spot_data["zone_name"],
                        zone_type=spot_data["zone_type"],
                        spot_code=spot_data["spot_code"],
                        qr_secret_token=_generate_qr_token(spot_data["spot_code"]),
                        has_power_outlet=spot_data["has_power_outlet"],
                        status=SpotStatus.AVAILABLE,
                    )
                    session.add(spot)
                    created_spots += 1

        print("[3/4] Demo öğrenci hesapları kontrol ediliyor...")
        for demo in DEMO_USERS:
            existing_u = (
                await session.execute(
                    select(User).where(User.email == demo["email"])
                )
            ).scalar_one_or_none()
            if existing_u is None:
                session.add(
                    User(
                        full_name=demo["full_name"],
                        email=demo["email"],
                        password_hash=hash_password(demo["password"]),
                        role=UserRole.STUDENT,
                        department=demo["department"],
                        reliability_score=demo["reliability_score"],
                    )
                )
                created_users += 1
                print(f"  + Demo öğrenci eklendi: {demo['full_name']} ({demo['email']})")
            else:
                print(f"  = Demo öğrenci mevcut: {demo['email']}")

        print("[4/4] Yoğunluk tahmin motoru için tarihsel loglar (occupancy_logs) kontrol ediliyor...")
        existing_log_count = await session.scalar(
            select(func.count()).select_from(OccupancyLog)
        )
        if not existing_log_count or existing_log_count == 0:
            now_utc = datetime.now(timezone.utc).replace(
                minute=0, second=0, microsecond=0
            )
            logs_batch: list[OccupancyLog] = []
            # Son 14 gün x 24 saat x 3 tesis = 1008 gerçekçi saatlik kayıt
            for day_offset in range(1, 15):
                week_idx = day_offset // 7
                for hour in range(24):
                    rec_dt = now_utc - timedelta(days=day_offset)
                    rec_dt = rec_dt.replace(hour=hour)
                    dow = rec_dt.weekday()
                    for fac_data in SEED_FACILITIES:
                        fac_obj = facility_map[fac_data["name"]]
                        pct = _synthetic_hourly_occupancy(
                            fac_data["base_profile"], dow, hour, week_idx
                        )
                        logs_batch.append(
                            OccupancyLog(
                                facility_id=fac_obj.id,
                                recorded_at=rec_dt,
                                occupancy_percentage=pct,
                                day_of_week=dow,
                                hour_of_day=hour,
                            )
                        )
            session.add_all(logs_batch)
            created_logs = len(logs_batch)
            print(f"  + {created_logs} adet saatlik yoğunluk geçmişi eklendi.")
        else:
            print(f"  = Tarihsel yoğunluk logları zaten mevcut ({existing_log_count} kayıt).")

        await session.commit()

        sample_spots_res = await session.execute(
            select(ZoneAndSpot).order_by(ZoneAndSpot.spot_code).limit(5)
        )
        sample_spots = sample_spots_res.scalars().all()

    print(
        f"\nSeed tamamlandı! Yeni tesis: {created_facilities}, Yeni masa: {created_spots}, "
        f"Yeni demo kullanıcı: {created_users}, Yeni yoğunluk logu: {created_logs}."
    )
    print("\nSwagger UI (/docs) QR Check-in Testleri İçin Örnek Masa QR Anahtarları:")
    for s in sample_spots:
        print(f"  - {s.spot_code}: {s.qr_secret_token}")


async def main() -> None:
    try:
        await seed_data()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
