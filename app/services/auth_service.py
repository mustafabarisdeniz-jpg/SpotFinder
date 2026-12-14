from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import create_access_token, hash_password, verify_password
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from app.schemas.user import UserResponse


async def register_user(db: AsyncSession, payload: RegisterRequest) -> User:
    """Yeni öğrenci/kullanıcı kaydı oluşturur (.edu.tr ve mükerrerlik kontrolü ile)."""
    normalized_email = payload.email.strip().lower()
    if not normalized_email.endswith(settings.ALLOWED_EMAIL_DOMAIN_SUFFIX):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Sadece '{settings.ALLOWED_EMAIL_DOMAIN_SUFFIX}' uzantılı e-posta adresleri kabul edilmektedir.",
        )

    existing_result = await db.execute(
        select(User).where(User.email == normalized_email)
    )
    if existing_result.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bu e-posta adresi ile kayıtlı bir kullanıcı zaten mevcut.",
        )

    new_user = User(
        full_name=payload.full_name,
        email=normalized_email,
        password_hash=hash_password(payload.password),
        role=UserRole.STUDENT,
        department=payload.department.strip() if payload.department else None,
        reliability_score=100,
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)
    return new_user


async def authenticate_user(db: AsyncSession, payload: LoginRequest) -> TokenResponse:
    """E-posta ve şifre doğrulaması yaparak JWT Access Token üretir."""
    normalized_email = payload.email.strip().lower()
    result = await db.execute(select(User).where(User.email == normalized_email))
    user = result.scalar_one_or_none()

    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="E-posta adresi veya şifre hatalı.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token = create_access_token(
        subject=str(user.id),
        extra_claims={"role": user.role.value, "email": user.email},
    )

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user=UserResponse.model_validate(user),
    )
