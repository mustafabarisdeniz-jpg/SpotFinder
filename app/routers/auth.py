from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from app.schemas.user import UserResponse
from app.services.auth_service import authenticate_user, register_user

router = APIRouter(prefix="/auth", tags=["Auth (Kimlik Doğrulama)"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary=".edu.tr Doğrulamalı Öğrenci Kaydı",
    description=(
        "Yalnızca `.edu.tr` uzantılı üniversite e-postaları ile yeni kullanıcı kaydı oluşturur. "
        "Yeni kullanıcılar varsayılan olarak `STUDENT` rolü ve `100` güven puanı (`reliability_score`) ile başlar."
    ),
    responses={
        201: {"description": "Kullanıcı başarıyla oluşturuldu."},
        409: {"description": "Bu e-posta adresi zaten kayıtlı."},
        422: {"description": "Geçersiz veri veya .edu.tr olmayan e-posta adresi."},
    },
)
async def register(
    payload: RegisterRequest,
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    user = await register_user(db, payload)
    return UserResponse.model_validate(user)


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="JWT Kullanıcı Girişi",
    description=(
        "Kayıtlı e-posta ve şifre ile giriş yaparak `Bearer` tipinde JWT Access Token üretir. "
        "Dönen `access_token` değerini Swagger UI sağ üstteki **Authorize** butonuna yapıştırarak korumalı uçları test edebilirsiniz."
    ),
    responses={
        200: {"description": "Giriş başarılı, JWT token üretildi."},
        401: {"description": "E-posta veya şifre hatalı."},
    },
)
async def login(
    payload: LoginRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    return await authenticate_user(db, payload)
