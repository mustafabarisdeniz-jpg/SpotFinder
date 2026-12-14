from datetime import time
from decimal import Decimal
from typing import Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import SpotStatus, ZoneType


class FacilityOccupancyResponse(BaseModel):
    """Tesis bilgileri ve gerçek zamanlı masa doluluk istatistikleri."""

    id: uuid.UUID = Field(..., description="Tesis UUID kimliği")
    name: str = Field(..., description="Tesis / Kütüphane / Gençlik Merkezi adı")
    campus_or_district: Optional[str] = Field(
        default=None, description="Yerleşke veya ilçe bilgisi"
    )
    latitude: Optional[Decimal] = Field(default=None, description="Enlem (Latitude)")
    longitude: Optional[Decimal] = Field(default=None, description="Boylam (Longitude)")
    total_capacity: int = Field(..., description="Tesisin toplam mimari kapasitesi")
    is_exam_week_mode: bool = Field(
        ..., description="Vize/Final sınav haftası yoğunluk modu aktif mi?"
    )
    open_time: Optional[time] = Field(default=None, description="Açılış saati")
    close_time: Optional[time] = Field(default=None, description="Kapanış saati")

    total_spots: int = Field(
        ..., description="Sistemde tanımlı toplam akıllı (QR kodlu) masa sayısı"
    )
    available_spots: int = Field(..., description="Şu an boş olan masa sayısı")
    reserved_spots: int = Field(
        ..., description="Rezerve edilmiş (check-in bekleyen) masa sayısı"
    )
    occupied_spots: int = Field(
        ..., description="Aktif oturumu devam eden dolu masa sayısı"
    )
    on_break_spots: int = Field(..., description="Molada olan masa sayısı")
    maintenance_spots: int = Field(..., description="Bakımda olan masa sayısı")
    occupancy_rate: float = Field(
        ...,
        ge=0.0,
        le=100.0,
        description="Kullanılabilir masalar üzerinden anlık doluluk yüzdesi (%)",
    )

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "b1f4c8e2-3a11-4d9c-9f2a-1e8d7c6b5a40",
                "name": "DEÜ Merkez Kütüphane",
                "campus_or_district": "Tınaztepe",
                "latitude": "38.368810",
                "longitude": "27.209420",
                "total_capacity": 600,
                "is_exam_week_mode": True,
                "open_time": "00:00:00",
                "close_time": "23:59:00",
                "total_spots": 10,
                "available_spots": 7,
                "reserved_spots": 1,
                "occupied_spots": 2,
                "on_break_spots": 0,
                "maintenance_spots": 0,
                "occupancy_rate": 30.0,
            }
        },
    )


class SpotResponse(BaseModel):
    """Tesis içi çalışma masası durum ve özellik yanıt şeması."""

    id: uuid.UUID = Field(..., description="Masa UUID kimliği")
    facility_id: uuid.UUID = Field(..., description="Bağlı olduğu tesisin UUID kimliği")
    zone_name: str = Field(
        ..., description="Kat veya çalışma bölgesi adı (Örn: 2. Kat Sessiz Salon)"
    )
    zone_type: ZoneType = Field(
        ..., description="Alan profili (SILENT, COLLABORATIVE, EVENT_SOCIAL)"
    )
    spot_code: str = Field(..., description="Fiziksel masa kodu (Örn: TINAZ-K2-M01)")
    has_power_outlet: bool = Field(..., description="Masada elektrik prizi var mı?")
    status: SpotStatus = Field(
        ...,
        description="Masanın anlık durumu (AVAILABLE, RESERVED, OCCUPIED, ON_BREAK, MAINTENANCE)",
    )

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "d2a1b4c8-9e77-4f12-8b10-5c4d3e2f1a99",
                "facility_id": "b1f4c8e2-3a11-4d9c-9f2a-1e8d7c6b5a40",
                "zone_name": "2. Kat Sessiz Salon",
                "zone_type": "SILENT",
                "spot_code": "TINAZ-K2-M01",
                "has_power_outlet": True,
                "status": "AVAILABLE",
            }
        },
    )


class HourlyForecastPoint(BaseModel):
    """Saatlik tahmini doluluk veri noktası."""

    hour_label: str = Field(..., description="Saat dilimi etiketi (Örn: '18:00')")
    day_of_week: int = Field(..., ge=0, le=6, description="Haftanın günü (0=Pazartesi, 6=Pazar)")
    hour_of_day: int = Field(..., ge=0, le=23, description="Günün saati (0-23)")
    predicted_occupancy_rate: float = Field(
        ..., ge=0.0, le=100.0, description="Tahmini doluluk yüzdesi (%)"
    )


class AlternativeFacilityRecommendation(BaseModel):
    """Yoğunluk %85'i aştığında önerilen en yakın daha sakin tesis bilgisi."""

    facility_id: uuid.UUID = Field(..., description="Önerilen alternatif tesisin UUID kimliği")
    name: str = Field(..., description="Önerilen tesisin adı")
    campus_or_district: Optional[str] = Field(default=None, description="Yerleşke / İlçe")
    distance_km: Optional[float] = Field(
        default=None, description="Seçili tesise kuş uçuşu mesafe (km)"
    )
    current_occupancy_rate: float = Field(..., description="Anlık doluluk yüzdesi (%)")
    predicted_occupancy_rate: float = Field(
        ..., description="Gelecek saatler için tahmini doluluk yüzdesi (%)"
    )
    available_spots: int = Field(..., description="Şu an boş olan masa sayısı")
    recommendation_reason: str = Field(..., description="Öğrenciye gösterilecek yönlendirme açıklaması")


class FacilityForecastResponse(BaseModel):
    """Seçilen tesis için gelecek 3 saatlik yoğunluk tahmini ve alternatif tesis önerisi."""

    facility_id: uuid.UUID
    facility_name: str
    campus_or_district: Optional[str] = None
    is_exam_week_mode: bool
    current_occupancy_rate: float = Field(..., description="Şu anki gerçek zamanlı doluluk (%)")
    predicted_occupancy_rate: float = Field(
        ..., description="Gelecek 3 saat için ortalama tahmini doluluk (%)"
    )
    peak_predicted_rate: float = Field(
        ..., description="Gelecek 3 saat içindeki en yüksek tahmini doluluk (%)"
    )
    high_occupancy_threshold: float = Field(
        default=85.0, description="Alternatif tesis önerisi tetikleme eşiği (%)"
    )
    is_high_occupancy_alert: bool = Field(
        ..., description="Tahmini yoğunluk %85 eşiğinin üzerinde mi?"
    )
    advisory_message: str = Field(..., description="Kullanıcı karar destek özeti")
    hourly_forecasts: list[HourlyForecastPoint] = Field(
        ..., description="Gelecek 3 saat için saat bazlı tahmini doluluk listesi"
    )
    recommended_alternative: Optional[AlternativeFacilityRecommendation] = Field(
        default=None,
        description="Yoğunluk %85 üzerindeyse önerilen en yakın daha sakin tesis",
    )

