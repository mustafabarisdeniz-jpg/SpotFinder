from datetime import datetime
import re
from typing import Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import ParticipantStatus, SpotBadge, ZoneType


class LobbyCreateRequest(BaseModel):
    """Aktif bir rezervasyon üzerine çalışma arkadaşı / etkinlik lobisi açma isteği."""

    reservation_id: uuid.UUID = Field(
        ..., description="Lobinin açılacağı aktif rezervasyonun UUID kimliği"
    )
    topic_tag: str = Field(
        ...,
        min_length=2,
        max_length=50,
        description="Ders veya etkinlik etiketi (Örn: #YBS_Algoritma, #MakroIktisat, #Satranc)",
    )
    description: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Çalışma konusu veya grup beklentisi hakkında kısa açıklama",
    )
    max_participants: int = Field(
        default=2,
        ge=2,
        le=8,
        description="Lobi kurucusu dahil maksimum katılımcı kontenjanı (2-8 kişi)",
    )

    @field_validator("topic_tag")
    @classmethod
    def normalize_topic_tag(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned.startswith("#"):
            cleaned = f"#{cleaned}"
        cleaned = re.sub(r"\s+", "_", cleaned)
        if len(cleaned) < 2:
            raise ValueError("Geçerli bir ders/konu etiketi giriniz (Örn: #YBS_Algoritma).")
        return cleaned

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "reservation_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
                "topic_tag": "#YBS_Algoritma",
                "description": "Veri yapıları ve graf algoritmaları final soruları çözüyoruz.",
                "max_participants": 3,
            }
        }
    )


class ParticipantDecisionRequest(BaseModel):
    """Lobi kurucusunun katılım isteğini onaylama veya reddetme şeması."""

    status: ParticipantStatus = Field(
        ..., description="Karar durumu: ACCEPTED (Onayla) veya REJECTED (Reddet)"
    )

    @field_validator("status")
    @classmethod
    def validate_decision(cls, value: ParticipantStatus) -> ParticipantStatus:
        if value not in (ParticipantStatus.ACCEPTED, ParticipantStatus.REJECTED):
            raise ValueError("Durum yalnızca 'ACCEPTED' veya 'REJECTED' olabilir.")
        return value

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "status": "ACCEPTED",
            }
        }
    )


class LobbyParticipantResponse(BaseModel):
    """Lobi katılımcısı / başvuru sahibi detay şeması."""

    id: uuid.UUID
    lobby_id: uuid.UUID
    user_id: uuid.UUID
    user_full_name: str
    user_department: Optional[str] = None
    user_reliability_score: int
    user_spot_badge: SpotBadge
    status: ParticipantStatus

    model_config = ConfigDict(from_attributes=True)


class LobbyResponse(BaseModel):
    """Çalışma arkadaşı / mikro-lobi tam detay yanıt şeması."""

    id: uuid.UUID
    reservation_id: uuid.UUID
    host_user_id: uuid.UUID
    host_full_name: str
    host_department: Optional[str] = None
    host_reliability_score: int
    host_spot_badge: SpotBadge

    facility_id: uuid.UUID
    facility_name: str
    campus_or_district: Optional[str] = None
    zone_name: str
    zone_type: ZoneType
    spot_code: str
    reservation_end_time: datetime

    topic_tag: str
    description: Optional[str] = None
    max_participants: int
    accepted_participants_count: int = Field(
        ..., description="Kurucu dahil onaylanmış mevcut kişi sayısı"
    )
    is_open: bool
    participants: list[LobbyParticipantResponse] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)
