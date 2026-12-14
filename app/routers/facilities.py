from typing import Optional
import uuid

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.enums import SpotStatus, ZoneType
from app.schemas.facility import (
    FacilityForecastResponse,
    FacilityOccupancyResponse,
    SpotResponse,
)
from app.services.facility_service import (
    list_facilities_with_occupancy,
    list_facility_spots,
)
from app.services.forecast_service import get_facility_occupancy_forecast

router = APIRouter(prefix="/facilities", tags=["Facilities (Tesisler ve Masalar)"])


@router.get(
    "",
    response_model=list[FacilityOccupancyResponse],
    summary="Tesisleri Anlık Doluluk Oranlarıyla Listele",
    description=(
        "Kampüs kütüphaneleri ve belediye gençlik/etüt merkezlerini boş, rezerve, dolu, "
        "molada olan masa sayıları ve gerçek zamanlı doluluk yüzdesi (`occupancy_rate`) ile listeler."
    ),
)
async def get_facilities(
    db: AsyncSession = Depends(get_db),
) -> list[FacilityOccupancyResponse]:
    return await list_facilities_with_occupancy(db)


@router.get(
    "/{id}/spots",
    response_model=list[SpotResponse],
    summary="Tesis İçi Masaları Kat/Bölge ve Özelliklere Göre Filtrele",
    description=(
        "Seçilen tesisteki tüm çalışma masalarını döndürür. İsteğe bağlı olarak "
        "alan tipine (`SILENT`, `COLLABORATIVE`, `EVENT_SOCIAL`), elektrik prizi durumuna "
        "(`has_power_outlet`), kat/salon adına (`zone_name`) ve masa durumuna (`status`) göre filtrelenebilir."
    ),
    responses={
        200: {"description": "Filtrelenen masa listesi başarıyla getirildi."},
        404: {"description": "Tesis bulunamadı."},
    },
)
async def get_facility_spots(
    facility_id: uuid.UUID = Path(..., alias="id", description="Tesis UUID kimliği"),
    zone_type: Optional[ZoneType] = Query(
        default=None,
        description="Alan tipi filtresi: SILENT (Sessiz), COLLABORATIVE (Ortak Çalışma), EVENT_SOCIAL (Sosyal/Etkinlik)",
    ),
    has_power_outlet: Optional[bool] = Query(
        default=None,
        description="Elektrik prizi filtresi (true: sadece prizli masalar)",
    ),
    zone_name: Optional[str] = Query(
        default=None,
        description="Kat veya bölge adına göre arama (Örn: '2. Kat', 'Zemin')",
    ),
    status: Optional[SpotStatus] = Query(
        default=None,
        description="Masa anlık durum filtresi (Örn: AVAILABLE)",
    ),
    db: AsyncSession = Depends(get_db),
) -> list[SpotResponse]:
    spots = await list_facility_spots(
        db=db,
        facility_id=facility_id,
        zone_type=zone_type,
        has_power_outlet=has_power_outlet,
        zone_name=zone_name,
        spot_status=status,
    )
    return [SpotResponse.model_validate(s) for s in spots]


@router.get(
    "/{id}/forecast",
    response_model=FacilityForecastResponse,
    summary="Gelecek 3 Saat Yoğunluk Tahmini ve En Yakın Sakin Tesis Önerisi",
    description=(
        "`occupancy_logs` tablosundaki saatlik geçmiş kullanım verilerini, anlık doluluk trendini ve "
        "sınav haftası katsayısını analiz ederek gelecek 3 saatlik tahmini doluluk yüzdesini döndürür. "
        "Tahmini yoğunluk **%85'in üzerindeyse**, Haversine coğrafi mesafe hesabıyla en yakın daha sakin "
        "alternatif tesisi (`recommended_alternative`) otomatik önerir."
    ),
    responses={
        200: {"description": "Yoğunluk tahmini ve karar destek önerisi hesaplandı."},
        404: {"description": "Tesis bulunamadı."},
    },
)
async def get_facility_forecast_endpoint(
    facility_id: uuid.UUID = Path(..., alias="id", description="Tesis UUID kimliği"),
    db: AsyncSession = Depends(get_db),
) -> FacilityForecastResponse:
    return await get_facility_occupancy_forecast(db, facility_id)

