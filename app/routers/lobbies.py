from typing import Optional
import uuid

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User
from app.schemas.lobby import (
    LobbyCreateRequest,
    LobbyParticipantResponse,
    LobbyResponse,
    ParticipantDecisionRequest,
)
from app.services.lobby_service import (
    create_study_lobby,
    decide_lobby_participant,
    leave_study_lobby,
    list_study_lobbies,
    list_user_joined_lobbies,
    request_join_lobby,
)

router = APIRouter(
    prefix="/lobbies", tags=["Micro-Lobbies (Çalışma Arkadaşı Eşleşmesi)"]
)


@router.post(
    "",
    response_model=LobbyResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Aktif Rezervasyon Üzerine Çalışma / Etkinlik Lobisi Aç",
    description=(
        "`COLLABORATIVE` (Ortak Çalışma) veya `EVENT_SOCIAL` (Sosyal/Etkinlik) alanındaki aktif bir "
        "rezervasyon üzerine ders/konu etiketi (`#YBS_Algoritma`, `#Satranc` vb.) ve kontenjan belirleyerek "
        "mikro-lobi açar. `SILENT` (Tam Sessiz) salonlarda lobi açılmasına izin verilmez."
    ),
    responses={
        201: {"description": "Çalışma lobisi başarıyla açıldı."},
        400: {"description": "Sessiz alan kısıtı veya aktif olmayan rezervasyon."},
        403: {"description": "Rezervasyon başka kullanıcıya ait."},
        409: {"description": "Bu rezervasyon için zaten açık lobi var."},
    },
)
async def create_lobby_endpoint(
    payload: LobbyCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LobbyResponse:
    return await create_study_lobby(db, current_user, payload)


@router.get(
    "",
    response_model=list[LobbyResponse],
    summary="Açık Çalışma Lobilerini Ders Etiketine ve Tesise Göre Listele",
    description=(
        "Aktif çalışma ve etkinlik lobilerini listeler. `topic_tag` (örn. `Algoritma` veya `#YBS_Algoritma`) "
        "ve `facility_id` parametreleriyle filtrelenebilir."
    ),
)
async def list_lobbies_endpoint(
    topic_tag: Optional[str] = Query(
        default=None,
        description="Ders veya etkinlik etiketi filtresi (Örn: #YBS_Algoritma, Satranc)",
    ),
    facility_id: Optional[uuid.UUID] = Query(
        default=None,
        description="Belirli bir tesisteki lobileri filtrele",
    ),
    only_open: bool = Query(
        default=True,
        description="True ise yalnızca kontenjanı açık lobileri, False ise aktif tüm lobileri döndürür",
    ),
    db: AsyncSession = Depends(get_db),
) -> list[LobbyResponse]:
    return await list_study_lobbies(
        db, topic_tag=topic_tag, facility_id=facility_id, only_open=only_open
    )


@router.get(
    "/joined",
    response_model=list[LobbyResponse],
    summary="Katılımcısı Olduğum Aktif Çalışma Oturumlarını Listele",
    description=(
        "Giriş yapan öğrencinin katılımcı olarak başvurduğu (`REQUESTED`) veya onaylandığı (`ACCEPTED`) "
        "devam eden aktif mikro-lobi çalışma oturumlarını döndürür."
    ),
)
async def list_my_joined_lobbies_endpoint(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[LobbyResponse]:
    return await list_user_joined_lobbies(db, current_user)


@router.post(
    "/{id}/join",
    response_model=LobbyParticipantResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Çalışma Lobisine Katılım İsteği Gönder",
    description="Açık bir mikro-lobiye `REQUESTED` durumunda katılım başvurusu gönderir.",
    responses={
        201: {"description": "Katılım isteği başarıyla gönderildi."},
        400: {"description": "Kendi lobinize başvuru, kapalı lobi veya dolu kontenjan."},
        409: {"description": "Bu lobiye zaten başvuru yapılmış."},
    },
)
async def join_lobby_endpoint(
    lobby_id: uuid.UUID = Path(..., alias="id", description="Lobi UUID kimliği"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LobbyParticipantResponse:
    return await request_join_lobby(db, current_user, lobby_id)


@router.post(
    "/{id}/leave",
    response_model=LobbyResponse,
    summary="Çalışma Lobisinden Ayrıl / Katılımcı Check-out",
    description=(
        "Lobiye katılmış (`ACCEPTED`) veya onay bekleyen (`REQUESTED`) öğrencinin kendi çalışma grubu "
        "oturumunu sonlandırmasını sağlar. Ayrılma sonrası lobideki boş kontenjan 1 artar ve daha önce "
        "kontenjan doluluğu nedeniyle kapanmış olan lobi tekrar katılıma (`is_open=True`) açılır."
    ),
    responses={
        200: {"description": "Lobiden çıkış yapıldı ve kontenjan güncellendi."},
        400: {"description": "Lobi kurucusu bu uçtan ayrılamaz (masa check-out kullanmalıdır)."},
        404: {"description": "Lobi veya aktif katılımcı kaydı bulunamadı."},
    },
)
async def leave_lobby_endpoint(
    lobby_id: uuid.UUID = Path(..., alias="id", description="Lobi UUID kimliği"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LobbyResponse:
    return await leave_study_lobby(db, current_user, lobby_id)


@router.patch(
    "/{id}/participants/{user_id}",
    response_model=LobbyResponse,
    summary="Katılım İsteğini Onayla veya Reddet (Lobi Kurucusu)",
    description=(
        "Lobi kurucusunun (`host_user_id`) gelen katılım isteğini `ACCEPTED` veya `REJECTED` olarak "
        "güncellemesini sağlar. Kontenjan dolduğunda lobi otomatik olarak `is_open=False` durumuna geçer."
    ),
    responses={
        200: {"description": "Katılımcı durumu güncellendi."},
        400: {"description": "Kontenjan dolu."},
        403: {"description": "İşlemi yalnızca lobi kurucusu yapabilir."},
        404: {"description": "Lobi veya katılımcı bulunamadı."},
    },
)
async def decide_participant_endpoint(
    payload: ParticipantDecisionRequest,
    lobby_id: uuid.UUID = Path(..., alias="id", description="Lobi UUID kimliği"),
    participant_user_id: uuid.UUID = Path(
        ..., alias="user_id", description="Başvuran öğrencinin UUID kimliği"
    ),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LobbyResponse:
    return await decide_lobby_participant(
        db, current_user, lobby_id, participant_user_id, payload
    )
