from datetime import datetime, timedelta
from typing import Optional
import uuid

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, computed_field

from app.models.enums import ReservationStatus, ZoneType

CHECKIN_EARLY_WINDOW_MINUTES = 15
CHECKIN_GRACE_MINUTES = 15
BUS_DELAY_EXTRA_MINUTES = 10
BREAK_DURATION_MINUTES = 45
BREAK_EXTENSION_MINUTES = 15


class ReservationCreateRequest(BaseModel):
    """Yeni masa rezervasyonu oluşturma isteği şeması."""

    spot_id: uuid.UUID = Field(..., description="Rezerve edilecek masanın UUID kimliği")
    start_time: datetime = Field(
        ..., description="Rezervasyon başlangıç zamanı (ISO 8601 formatı)"
    )
    end_time: datetime = Field(
        ..., description="Rezervasyon bitiş zamanı (ISO 8601 formatı)"
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "spot_id": "d2a1b4c8-9e77-4f12-8b10-5c4d3e2f1a99",
                "start_time": "2026-12-12T17:10:00+03:00",
                "end_time": "2026-12-12T19:10:00+03:00",
            }
        }
    )


class QRCheckInRequest(BaseModel):
    """Masa üzerindeki fiziksel QR anahtarı ile oturum doğrulama şeması."""

    qr_token: str = Field(
        ...,
        min_length=3,
        max_length=255,
        validation_alias=AliasChoices("qr_token", "qr_secret_token"),
        description="Masa üzerindeki QR kod doğrulama anahtarı (Örn: SF-QR-TINAZ-K2-M01-...)",
    )

    model_config = ConfigDict(
        populate_by_name=True,
        json_schema_extra={
            "example": {
                "qr_token": "SF-QR-TINAZ-K2-M01-0123456789abcdef",
            }
        },
    )


class ReservationResponse(BaseModel):
    """Rezervasyon detayları, masa bilgisi ve son işlem tarihlerini içeren yanıt şeması."""

    id: uuid.UUID = Field(..., description="Rezervasyon UUID kimliği")
    user_id: uuid.UUID = Field(..., description="Öğrenci UUID kimliği")
    spot_id: uuid.UUID = Field(..., description="Masa UUID kimliği")
    spot_code: Optional[str] = Field(default=None, description="Fiziksel masa kodu")
    zone_name: Optional[str] = Field(default=None, description="Kat / çalışma salonu adı")
    zone_type: Optional[ZoneType] = Field(
        default=None, description="Alan tipi (SILENT, COLLABORATIVE, EVENT_SOCIAL)"
    )
    facility_id: Optional[uuid.UUID] = Field(default=None, description="Tesis UUID kimliği")
    facility_name: Optional[str] = Field(default=None, description="Tesis adı")
    demo_qr_token: Optional[str] = Field(
        default=None,
        description="Arayüzde QR Check-in simülasyonu için yalnızca rezervasyon sahibine gösterilen masa QR anahtarı",
    )

    start_time: datetime = Field(..., description="Rezervasyon başlangıç zamanı")
    end_time: datetime = Field(..., description="Rezervasyon bitiş zamanı")
    checked_in_at: Optional[datetime] = Field(
        default=None, description="QR check-in yapılan zaman"
    )
    break_started_at: Optional[datetime] = Field(
        default=None, description="Aktif molanın başladığı zaman"
    )
    is_delay_used: bool = Field(
        ..., description="Otobüs gecikmesi (+10 dk) esneklik hakkı kullanıldı mı?"
    )
    is_break_extended: bool = Field(
        ..., description="Mola uzatma (+15 dk) hakkı kullanıldı mı?"
    )
    status: ReservationStatus = Field(..., description="Rezervasyonun güncel durumu")
    created_at: datetime = Field(..., description="Oluşturulma zamanı")

    @computed_field(
        description="Giriş bekleyen (PENDING_CHECKIN) rezervasyonlar için son QR okutma zamanı"
    )
    @property
    def checkin_deadline(self) -> Optional[datetime]:
        if self.status != ReservationStatus.PENDING_CHECKIN:
            return None
        grace = CHECKIN_GRACE_MINUTES + (
            BUS_DELAY_EXTRA_MINUTES if self.is_delay_used else 0
        )
        return self.start_time + timedelta(minutes=grace)

    @computed_field(
        description="Molada (ON_BREAK) olan oturumlar için masaya son dönüş (QR okutma) zamanı"
    )
    @property
    def break_deadline(self) -> Optional[datetime]:
        if self.status != ReservationStatus.ON_BREAK or self.break_started_at is None:
            return None
        allowance = BREAK_DURATION_MINUTES + (
            BREAK_EXTENSION_MINUTES if self.is_break_extended else 0
        )
        return self.break_started_at + timedelta(minutes=allowance)

    model_config = ConfigDict(from_attributes=True)
