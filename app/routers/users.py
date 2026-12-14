from fastapi import APIRouter, Depends, Response

from app.core.security import get_current_user
from app.models.user import User
from app.schemas.user import UserResponse

router = APIRouter(prefix="/users", tags=["Users (Kullanıcı Profili)"])


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Aktif Kullanıcı Profili ve Güven Puanı",
    description=(
        "JWT Bearer Token ile giriş yapmış kullanıcının kimlik, bölüm, rol, güncel "
        "`reliability_score` (güven puanı) ve `spot_badge` bilgilerini önbelleksiz (`no-store`) olarak döner."
    ),
    responses={
        200: {"description": "Kullanıcı profil bilgileri başarıyla getirildi."},
        401: {"description": "Token eksik, geçersiz veya süresi dolmuş."},
    },
)
async def read_current_user(
    response: Response,
    current_user: User = Depends(get_current_user),
) -> UserResponse:
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Vary"] = "Authorization"
    return UserResponse.model_validate(current_user)
