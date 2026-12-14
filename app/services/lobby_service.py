from datetime import datetime, timezone
from typing import Optional
import uuid

from fastapi import HTTPException, status
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.enums import (
    ParticipantStatus,
    ZoneType,
    calculate_spot_badge,
)
from app.models.facility import ZoneAndSpot
from app.models.lobby import LobbyParticipant, StudyLobby
from app.models.reservation import Reservation
from app.models.user import User
from app.schemas.lobby import (
    LobbyCreateRequest,
    LobbyParticipantResponse,
    LobbyResponse,
    ParticipantDecisionRequest,
)
from app.services.reservation_service import ACTIVE_RESERVATION_STATUSES


def _build_participant_response(p: LobbyParticipant) -> LobbyParticipantResponse:
    user = p.user
    score = user.reliability_score if user else 100
    return LobbyParticipantResponse(
        id=p.id,
        lobby_id=p.lobby_id,
        user_id=p.user_id,
        user_full_name=user.full_name if user else "Öğrenci",
        user_department=user.department if user else None,
        user_reliability_score=score,
        user_spot_badge=calculate_spot_badge(score),
        status=p.status,
    )


def _build_lobby_response(lobby: StudyLobby) -> LobbyResponse:
    host = lobby.host_user
    res = lobby.reservation
    spot = res.spot
    facility = spot.facility

    participants_out = [_build_participant_response(p) for p in lobby.participants]
    accepted_guests = sum(
        1 for p in lobby.participants if p.status == ParticipantStatus.ACCEPTED
    )
    host_score = host.reliability_score if host else 100

    return LobbyResponse(
        id=lobby.id,
        reservation_id=lobby.reservation_id,
        host_user_id=lobby.host_user_id,
        host_full_name=host.full_name,
        host_department=host.department,
        host_reliability_score=host_score,
        host_spot_badge=calculate_spot_badge(host_score),
        facility_id=facility.id,
        facility_name=facility.name,
        campus_or_district=facility.campus_or_district,
        zone_name=spot.zone_name,
        zone_type=spot.zone_type,
        spot_code=spot.spot_code,
        reservation_end_time=res.end_time,
        topic_tag=lobby.topic_tag,
        description=lobby.description,
        max_participants=lobby.max_participants,
        accepted_participants_count=1 + accepted_guests,
        is_open=lobby.is_open,
        participants=participants_out,
    )


async def _fetch_lobby_full(db: AsyncSession, lobby_id: uuid.UUID) -> StudyLobby:
    stmt = (
        select(StudyLobby)
        .options(
            selectinload(StudyLobby.host_user),
            selectinload(StudyLobby.reservation)
            .selectinload(Reservation.spot)
            .selectinload(ZoneAndSpot.facility),
            selectinload(StudyLobby.participants).selectinload(LobbyParticipant.user),
        )
        .where(StudyLobby.id == lobby_id)
        .execution_options(populate_existing=True)
    )
    lobby = (await db.execute(stmt)).scalar_one_or_none()
    if lobby is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Çalışma lobisi bulunamadı.",
        )
    return lobby


async def create_study_lobby(
    db: AsyncSession,
    current_user: User,
    payload: LobbyCreateRequest,
) -> LobbyResponse:
    """Aktif rezervasyon üzerine ortak çalışma veya sosyal etkinlik mikro-lobisi açar."""
    res_stmt = (
        select(Reservation)
        .options(selectinload(Reservation.spot).selectinload(ZoneAndSpot.facility))
        .where(Reservation.id == payload.reservation_id)
        .with_for_update()
    )
    reservation = (await db.execute(res_stmt)).scalar_one_or_none()
    if reservation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Belirtilen rezervasyon bulunamadı.",
        )
    if reservation.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Yalnızca kendi rezervasyonunuz üzerine çalışma lobisi açabilirsiniz.",
        )

    now = datetime.now(timezone.utc)
    end_utc = (
        reservation.end_time
        if reservation.end_time.tzinfo
        else reservation.end_time.replace(tzinfo=timezone.utc)
    )
    if reservation.status not in ACTIVE_RESERVATION_STATUSES or end_utc <= now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Yalnızca devam eden aktif rezervasyonlar üzerine lobi açılabilir.",
        )

    if reservation.spot.zone_type == ZoneType.SILENT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Tam sessiz (SILENT) salonlardaki masalarda grup çalışma lobisi açılamaz. "
                "Lütfen Ortak Çalışma (COLLABORATIVE) veya Sosyal Etkinlik (EVENT_SOCIAL) alanı seçin."
            ),
        )

    existing_open = (
        await db.execute(
            select(StudyLobby.id).where(
                StudyLobby.reservation_id == reservation.id,
                StudyLobby.is_open.is_(True),
            )
        )
    ).scalar_one_or_none()
    if existing_open is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bu rezervasyon için zaten açık bir çalışma lobiniz bulunmaktadır.",
        )

    lobby = StudyLobby(
        reservation_id=reservation.id,
        host_user_id=current_user.id,
        topic_tag=payload.topic_tag,
        description=payload.description.strip() if payload.description else None,
        max_participants=payload.max_participants,
        is_open=True,
    )
    db.add(lobby)
    await db.commit()

    loaded = await _fetch_lobby_full(db, lobby.id)
    return _build_lobby_response(loaded)


async def list_study_lobbies(
    db: AsyncSession,
    topic_tag: Optional[str] = None,
    facility_id: Optional[uuid.UUID] = None,
    only_open: bool = True,
) -> list[LobbyResponse]:
    """Açık mikro-lobileri ders etiketine ve tesise göre filtreleyerek listeler."""
    now = datetime.now(timezone.utc)
    stmt = (
        select(StudyLobby)
        .join(Reservation, StudyLobby.reservation_id == Reservation.id)
        .join(ZoneAndSpot, Reservation.spot_id == ZoneAndSpot.id)
        .options(
            selectinload(StudyLobby.host_user),
            selectinload(StudyLobby.reservation)
            .selectinload(Reservation.spot)
            .selectinload(ZoneAndSpot.facility),
            selectinload(StudyLobby.participants).selectinload(LobbyParticipant.user),
        )
        .where(
            Reservation.status.in_(ACTIVE_RESERVATION_STATUSES),
            Reservation.end_time > now,
        )
    )

    if only_open:
        stmt = stmt.where(StudyLobby.is_open.is_(True))

    if topic_tag is not None and topic_tag.strip():
        clean_tag = topic_tag.strip().lstrip("#")
        stmt = stmt.where(StudyLobby.topic_tag.ilike(f"%{clean_tag}%"))

    if facility_id is not None:
        stmt = stmt.where(ZoneAndSpot.facility_id == facility_id)

    stmt = stmt.order_by(Reservation.end_time.asc())
    lobbies = (await db.execute(stmt)).scalars().all()
    return [_build_lobby_response(lb) for lb in lobbies]


async def request_join_lobby(
    db: AsyncSession,
    current_user: User,
    lobby_id: uuid.UUID,
) -> LobbyParticipantResponse:
    """Öğrencinin açık bir mikro-lobiye katılım isteği göndermesini sağlar."""
    stmt = (
        select(StudyLobby)
        .options(
            selectinload(StudyLobby.reservation),
            selectinload(StudyLobby.participants),
        )
        .where(StudyLobby.id == lobby_id)
        .with_for_update()
    )
    lobby = (await db.execute(stmt)).scalar_one_or_none()
    if lobby is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Çalışma lobisi bulunamadı.",
        )

    if lobby.host_user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Kendi oluşturduğunuz çalışma lobisine katılım isteği gönderemezsiniz.",
        )

    now = datetime.now(timezone.utc)
    end_utc = (
        lobby.reservation.end_time
        if lobby.reservation.end_time.tzinfo
        else lobby.reservation.end_time.replace(tzinfo=timezone.utc)
    )
    if (
        not lobby.is_open
        or lobby.reservation.status not in ACTIVE_RESERVATION_STATUSES
        or end_utc <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Bu çalışma lobisi kapanmış veya oturum süresi sona ermiştir.",
        )

    accepted_guests = sum(
        1 for p in lobby.participants if p.status == ParticipantStatus.ACCEPTED
    )
    if 1 + accepted_guests >= lobby.max_participants:
        lobby.is_open = False
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Bu çalışma lobisinin kontenjanı dolmuştur.",
        )

    duplicate = next(
        (p for p in lobby.participants if p.user_id == current_user.id), None
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Bu lobiye zaten başvurunuz bulunmaktadır (Durum: {duplicate.status.value}).",
        )

    participant = LobbyParticipant(
        lobby_id=lobby.id,
        user_id=current_user.id,
        status=ParticipantStatus.REQUESTED,
    )
    db.add(participant)
    await db.commit()
    await db.refresh(participant)
    participant.user = current_user
    return _build_participant_response(participant)


async def decide_lobby_participant(
    db: AsyncSession,
    current_user: User,
    lobby_id: uuid.UUID,
    participant_user_id: uuid.UUID,
    decision: ParticipantDecisionRequest,
) -> LobbyResponse:
    """Lobi kurucusunun katılım isteğini onaylamasını (ACCEPTED) veya reddetmesini (REJECTED) sağlar."""
    stmt = (
        select(StudyLobby)
        .options(
            selectinload(StudyLobby.reservation),
            selectinload(StudyLobby.participants),
        )
        .where(StudyLobby.id == lobby_id)
        .with_for_update()
    )
    lobby = (await db.execute(stmt)).scalar_one_or_none()
    if lobby is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Çalışma lobisi bulunamadı.",
        )

    if lobby.host_user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Yalnızca lobi kurucusu katılım isteklerini onaylayabilir veya reddedebilir.",
        )

    target_participant = next(
        (p for p in lobby.participants if p.user_id == participant_user_id),
        None,
    )
    if target_participant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Belirtilen kullanıcıya ait katılım isteği bulunamadı.",
        )

    accepted_others = sum(
        1
        for p in lobby.participants
        if p.user_id != participant_user_id and p.status == ParticipantStatus.ACCEPTED
    )

    if decision.status == ParticipantStatus.ACCEPTED:
        if 1 + accepted_others >= lobby.max_participants:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Lobi maksimum kontenjanına ulaştığı için yeni katılımcı onaylanamaz.",
            )
        target_participant.status = ParticipantStatus.ACCEPTED
        if 1 + accepted_others + 1 >= lobby.max_participants:
            lobby.is_open = False
    else:
        target_participant.status = ParticipantStatus.REJECTED
        if (
            lobby.reservation.status in ACTIVE_RESERVATION_STATUSES
            and 1 + accepted_others < lobby.max_participants
        ):
            lobby.is_open = True

    await db.commit()
    loaded = await _fetch_lobby_full(db, lobby.id)
    return _build_lobby_response(loaded)


async def list_user_joined_lobbies(
    db: AsyncSession,
    current_user: User,
) -> list[LobbyResponse]:
    """Giriş yapan öğrencinin katılımcı (ACCEPTED veya REQUESTED) olduğu aktif lobileri döndürür."""
    now = datetime.now(timezone.utc)
    stmt = (
        select(StudyLobby)
        .join(Reservation, StudyLobby.reservation_id == Reservation.id)
        .options(
            selectinload(StudyLobby.host_user),
            selectinload(StudyLobby.reservation)
            .selectinload(Reservation.spot)
            .selectinload(ZoneAndSpot.facility),
            selectinload(StudyLobby.participants).selectinload(LobbyParticipant.user),
        )
        .where(
            Reservation.status.in_(ACTIVE_RESERVATION_STATUSES),
            Reservation.end_time > now,
            StudyLobby.participants.any(
                and_(
                    LobbyParticipant.user_id == current_user.id,
                    LobbyParticipant.status.in_(
                        (ParticipantStatus.ACCEPTED, ParticipantStatus.REQUESTED)
                    ),
                )
            ),
        )
        .order_by(Reservation.end_time.asc())
    )
    lobbies = (await db.execute(stmt)).scalars().all()
    return [_build_lobby_response(lb) for lb in lobbies]


async def leave_study_lobby(
    db: AsyncSession,
    current_user: User,
    lobby_id: uuid.UUID,
) -> LobbyResponse:
    """Katılımcının kendi çalışma lobisi oturumundan çıkış yapmasını (check-out / ayrılma) sağlar ve kontenjanı 1 artırır."""
    stmt = (
        select(StudyLobby)
        .options(
            selectinload(StudyLobby.reservation),
            selectinload(StudyLobby.participants),
        )
        .where(StudyLobby.id == lobby_id)
        .with_for_update()
    )
    lobby = (await db.execute(stmt)).scalar_one_or_none()
    if lobby is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Çalışma lobisi bulunamadı.",
        )

    if lobby.host_user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Lobi kurucusu lobiden ayrılamaz; oturumu kapatmak için masa Check-out işlemini kullanın.",
        )

    target_participant = next(
        (p for p in lobby.participants if p.user_id == current_user.id),
        None,
    )
    if target_participant is None or target_participant.status == ParticipantStatus.REJECTED:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bu çalışma lobisinde ayrılacak aktif bir katılım kaydınız bulunmamaktadır.",
        )

    accepted_remaining = sum(
        1
        for p in lobby.participants
        if p.user_id != current_user.id and p.status == ParticipantStatus.ACCEPTED
    )

    await db.delete(target_participant)
    await db.flush()

    now = datetime.now(timezone.utc)
    end_utc = (
        lobby.reservation.end_time
        if lobby.reservation.end_time.tzinfo
        else lobby.reservation.end_time.replace(tzinfo=timezone.utc)
    )
    if (
        lobby.reservation.status in ACTIVE_RESERVATION_STATUSES
        and end_utc > now
        and (1 + accepted_remaining) < lobby.max_participants
    ):
        lobby.is_open = True

    await db.commit()
    loaded = await _fetch_lobby_full(db, lobby.id)
    return _build_lobby_response(loaded)

