from datetime import datetime
from typing import Optional
import uuid

from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field

from app.models.enums import SpotBadge, UserRole, calculate_spot_badge


class UserResponse(BaseModel):
    """Kullanıcı profil, güven puanı ve SpotRozet öncelik yanıt şeması."""

    id: uuid.UUID = Field(..., description="Kullanıcının benzersiz UUID kimliği")
    full_name: str = Field(..., description="Ad ve soyad")
    email: EmailStr = Field(..., description="Kurumsal e-posta adresi")
    role: UserRole = Field(..., description="Kullanıcı rolü (STUDENT, ADMIN, STAFF)")
    department: Optional[str] = Field(
        default=None, description="Öğrencinin kayıtlı olduğu bölüm"
    )
    reliability_score: int = Field(
        ...,
        ge=0,
        le=100,
        description="0-100 arası güncel SpotRozet güven puanı (No-show: -10, Mola ihlali: -5, Tamamlama: +2)",
    )
    created_at: datetime = Field(..., description="Hesap oluşturulma zamanı")

    @computed_field(
        description="Güven puanına göre hesaplanan SpotRozet öncelik kademesi (ALTIN_SPOT, GUMUS_SPOT, BRONZ_SPOT, KISITLI)"
    )
    @property
    def spot_badge(self) -> SpotBadge:
        return calculate_spot_badge(self.reliability_score)

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "6c84fb90-12c4-11e1-840d-7b25c5ee775a",
                "full_name": "Ayşe Demir",
                "email": "ayse.demir@ogr.deu.edu.tr",
                "role": "STUDENT",
                "department": "Yönetim Bilişim Sistemleri",
                "reliability_score": 100,
                "spot_badge": "ALTIN_SPOT",
                "created_at": "2026-12-12T13:30:00Z",
            }
        },
    )
