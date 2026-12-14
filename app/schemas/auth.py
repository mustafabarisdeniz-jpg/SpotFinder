from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.config import settings
from app.schemas.user import UserResponse


class RegisterRequest(BaseModel):
    """Kurumsal (.edu.tr) e-posta doğrulamalı kullanıcı kayıt şeması."""

    full_name: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="Öğrencinin ad ve soyadı",
    )
    email: EmailStr = Field(
        ...,
        max_length=150,
        description="Üniversite kurumsal e-posta adresi (.edu.tr uzantılı olmalıdır)",
    )
    password: str = Field(
        ...,
        min_length=6,
        max_length=72,
        description="Hesap şifresi (en az 6 karakter)",
    )
    department: Optional[str] = Field(
        default=None,
        max_length=100,
        description="Fakülte / Bölüm adı (Örn: Yönetim Bilişim Sistemleri)",
    )

    @field_validator("full_name")
    @classmethod
    def normalize_full_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Ad soyad en az 2 karakter olmalıdır.")
        return cleaned

    @field_validator("email")
    @classmethod
    def validate_edu_tr_email(cls, value: EmailStr) -> str:
        normalized = str(value).strip().lower()
        domain = normalized.split("@")[-1]
        suffix = settings.ALLOWED_EMAIL_DOMAIN_SUFFIX
        if not domain.endswith(suffix) or len(domain) <= len(suffix):
            raise ValueError(
                f"Kayıt için yalnızca '{suffix}' uzantılı üniversite e-posta adresleri kabul edilmektedir."
            )
        return normalized

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "full_name": "Ayşe Demir",
                "email": "ayse.demir@ogr.deu.edu.tr",
                "password": "SpotFinder2026!",
                "department": "Yönetim Bilişim Sistemleri",
            }
        }
    )


class LoginRequest(BaseModel):
    """JWT giriş isteği şeması."""

    email: EmailStr = Field(..., description="Kayıtlı kurumsal e-posta adresi")
    password: str = Field(..., min_length=1, description="Hesap şifresi")

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "email": "ayse.demir@ogr.deu.edu.tr",
                "password": "SpotFinder2026!",
            }
        }
    )


class TokenResponse(BaseModel):
    """Başarılı giriş sonrası dönen JWT Access Token şeması."""

    access_token: str = Field(..., description="JWT erişim anahtarı")
    token_type: str = Field(default="bearer", description="Yetkilendirme tipi")
    expires_in_minutes: int = Field(
        ..., description="Token geçerlilik süresi (dakika)"
    )
    user: UserResponse = Field(..., description="Giriş yapan kullanıcının profil özeti")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "token_type": "bearer",
                "expires_in_minutes": 1440,
                "user": {
                    "id": "6c84fb90-12c4-11e1-840d-7b25c5ee775a",
                    "full_name": "Ayşe Demir",
                    "email": "ayse.demir@ogr.deu.edu.tr",
                    "role": "STUDENT",
                    "department": "Yönetim Bilişim Sistemleri",
                    "reliability_score": 100,
                    "created_at": "2026-12-12T13:30:00Z",
                },
            }
        }
    )
