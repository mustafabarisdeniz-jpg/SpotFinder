from datetime import datetime, timedelta, timezone
import secrets
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.enums import ReservationStatus, SpotStatus
from app.models.facility import ZoneAndSpot
from app.models.lobby import StudyLobby
from app.models.reservation import Reservation
from app.models.user import User
from app.schemas.reservation import (
    BREAK_DURATION_MINUTES,
    BREAK_EXTENSION_MINUTES,
    BUS_DELAY_EXTRA_MINUTES,
    CHECKIN_EARLY_WINDOW_MINUTES,
    CHECKIN_GRACE_MINUTES,
    ReservationCreateRequest,
    ReservationResponse,
)

ACTIVE_RESERVATION_STATUSES = (
    ReservationStatus.PENDING_CHECKIN,
    ReservationStatus.ACTIVE,
    ReservationStatus.ON_BREAK,
)

MIN_RELIABILITY_SCORE_FOR_RESERVATION = 20
MIN_DURATION_MINUTES = 15
MAX_DURATION_HOURS = 8
COMPLETED_SCORE_REWARD = 2


def _ensure_utc(dt: datetime) -> datetime:
    """Naive veya farklı saat dilimli datetime değerlerini UTC timezone-aware hale getirir."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _to_reservation_response(reservation: Reservation) -> ReservationResponse:
    """Reservation ORM nesnesini masa ve tesis bilgileriyle zenginleştirerek şemaya dönüştürür."""
    spot = reservation.spot
    facility = spot.facility if spot is not None else None
    return ReservationResponse(
        id=reservation.id,
        user_id=reservation.user_id,
        spot_id=reservation.spot_id,
        spot_code=spot.spot_code if spot else None,
        zone_name=spot.zone_name if spot else None,
        zone_type=spot.zone_type if spot else None,
        facility_id=spot.facility_id if spot else None,
        facility_name=facility.name if facility else None,
        demo_qr_token=spot.qr_secret_token if spot else None,
        start_time=reservation.start_time,
        end_time=reservation.end_time,
        checked_in_at=reservation.checked_in_at,
        break_started_at=reservation.break_started_at,
        is_delay_used=reservation.is_delay_used,
        is_break_extended=reservation.is_break_extended,
        status=reservation.status,
        created_at=reservation.created_at,
    )


async def _load_reservation_for_user(
    db: AsyncSession,
    reservation_id: uuid.UUID,
    user_id: uuid.UUID,
    lock_for_update: bool = True,
) -> Reservation:
    """Kullanıcıya ait rezervasyonu (ve bağlı masayı) veritabanı kilidiyle yükler."""
    stmt = (
        select(Reservation)
        .options(selectinload(Reservation.spot).selectinload(ZoneAndSpot.facility))
        .where(Reservation.id == reservation_id)
    )
    if lock_for_update:
        stmt = stmt.with_for_update()

    result = await db.execute(stmt)
    reservation = result.scalar_one_or_none()
    if reservation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Rezervasyon bulunamadı.",
        )
    if reservation.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bu rezervasyon üzerinde işlem yapma yetkiniz bulunmamaktadır.",
        )
    return reservation


async def sync_spot_status_after_release(
    db: AsyncSession,
    spot: ZoneAndSpot,
    now: datetime,
) -> None:
    """Bir oturum sonlandığında masada başka aktif/yaklaşan oturum yoksa masayı AVAILABLE yapar."""
    if spot.status == SpotStatus.MAINTENANCE:
        return

    await db.flush()
    upcoming_window = now + timedelta(minutes=CHECKIN_EARLY_WINDOW_MINUTES)
    stmt = (
        select(Reservation)
        .where(
            Reservation.spot_id == spot.id,
            Reservation.status.in_(ACTIVE_RESERVATION_STATUSES),
            Reservation.start_time <= upcoming_window,
            Reservation.end_time > now,
        )
        .order_by(Reservation.start_time.asc())
        .limit(1)
    )
    next_res = (await db.execute(stmt)).scalar_one_or_none()
    if next_res is None:
        spot.status = SpotStatus.AVAILABLE
    elif next_res.status == ReservationStatus.ACTIVE:
        spot.status = SpotStatus.OCCUPIED
    elif next_res.status == ReservationStatus.ON_BREAK:
        spot.status = SpotStatus.ON_BREAK
    else:
        spot.status = SpotStatus.RESERVED


async def create_reservation(
    db: AsyncSession,
    current_user: User,
    payload: ReservationCreateRequest,
) -> ReservationResponse:
    """Yarış durumu (race condition) korumalı ve tarih/saat çakışma kontrollü rezervasyon oluşturur."""
    if current_user.reliability_score < MIN_RELIABILITY_SCORE_FOR_RESERVATION:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"SpotRozet güven puanınız ({current_user.reliability_score}) minimum sınırın "
                f"({MIN_RELIABILITY_SCORE_FOR_RESERVATION}) altında olduğu için yeni rezervasyon oluşturamazsınız."
            ),
        )

    now = datetime.now(timezone.utc)
    start_time = _ensure_utc(payload.start_time)
    end_time = _ensure_utc(payload.end_time)

    if start_time < now - timedelta(minutes=2):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Geçmiş bir tarih/saat için rezervasyon oluşturulamaz.",
        )
    if end_time <= start_time:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Bitiş zamanı başlangıç zamanından sonra olmalıdır.",
        )

    duration = end_time - start_time
    if duration < timedelta(minutes=MIN_DURATION_MINUTES):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Rezervasyon süresi en az {MIN_DURATION_MINUTES} dakika olmalıdır.",
        )
    if duration > timedelta(hours=MAX_DURATION_HOURS):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Tek seferde en fazla {MAX_DURATION_HOURS} saatlik rezervasyon yapılabilir.",
        )

    # Race condition önleme: hedef masa satırını FOR UPDATE ile kilitle
    spot_stmt = (
        select(ZoneAndSpot)
        .options(selectinload(ZoneAndSpot.facility))
        .where(ZoneAndSpot.id == payload.spot_id)
        .with_for_update()
    )
    spot = (await db.execute(spot_stmt)).scalar_one_or_none()
    if spot is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Seçilen masa bulunamadı.",
        )
    if spot.status == SpotStatus.MAINTENANCE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Seçilen masa şu anda bakımda olduğu için rezerve edilemez.",
        )

    # 1) Seçilen masada zaman çakışması kontrolü
    spot_conflict_stmt = (
        select(Reservation.id)
        .where(
            Reservation.spot_id == spot.id,
            Reservation.status.in_(ACTIVE_RESERVATION_STATUSES),
            Reservation.start_time < end_time,
            Reservation.end_time > start_time,
        )
        .limit(1)
    )
    if (await db.execute(spot_conflict_stmt)).scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Seçilen masa belirtilen tarih ve saat aralığında zaten rezerve edilmiş veya dolu.",
        )

    # 2) Öğrencinin aynı zaman diliminde başka bir masada aktif rezervasyonu var mı kontrolü
    user_conflict_stmt = (
        select(Reservation.id)
        .where(
            Reservation.user_id == current_user.id,
            Reservation.status.in_(ACTIVE_RESERVATION_STATUSES),
            Reservation.start_time < end_time,
            Reservation.end_time > start_time,
        )
        .limit(1)
    )
    if (await db.execute(user_conflict_stmt)).scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Belirtilen saat aralığında zaten başka bir aktif/bekleyen rezervasyonunuz bulunmaktadır.",
        )

    new_reservation = Reservation(
        user_id=current_user.id,
        spot_id=spot.id,
        start_time=start_time,
        end_time=end_time,
        status=ReservationStatus.PENDING_CHECKIN,
        is_delay_used=False,
        is_break_extended=False,
    )
    db.add(new_reservation)

    # Rezervasyon başlangıcı yakınsa (<= 15 dk) masayı hemen RESERVED olarak işaretle
    if (
        start_time <= now + timedelta(minutes=CHECKIN_EARLY_WINDOW_MINUTES)
        and spot.status == SpotStatus.AVAILABLE
    ):
        spot.status = SpotStatus.RESERVED

    await db.commit()
    await db.refresh(new_reservation)
    new_reservation.spot = spot
    return _to_reservation_response(new_reservation)


async def list_user_reservations(
    db: AsyncSession,
    current_user: User,
    active_only: bool = True,
) -> list[ReservationResponse]:
    """Giriş yapan kullanıcının aktif veya tüm rezervasyonlarını döndürür."""
    stmt = (
        select(Reservation)
        .options(selectinload(Reservation.spot).selectinload(ZoneAndSpot.facility))
        .where(Reservation.user_id == current_user.id)
    )
    if active_only:
        stmt = stmt.where(Reservation.status.in_(ACTIVE_RESERVATION_STATUSES))

    stmt = stmt.order_by(Reservation.start_time.desc())
    reservations = (await db.execute(stmt)).scalars().all()
    return [_to_reservation_response(r) for r in reservations]


async def checkin_with_qr(
    db: AsyncSession,
    current_user: User,
    reservation_id: uuid.UUID,
    qr_token: str,
) -> ReservationResponse:
    """Masa üzerindeki QR token ile oturumu başlatır (PENDING_CHECKIN -> ACTIVE) veya moladan döndürür (ON_BREAK -> ACTIVE)."""
    reservation = await _load_reservation_for_user(
        db, reservation_id, current_user.id, lock_for_update=True
    )

    spot_stmt = (
        select(ZoneAndSpot)
        .options(selectinload(ZoneAndSpot.facility))
        .where(ZoneAndSpot.id == reservation.spot_id)
        .with_for_update()
    )
    spot = (await db.execute(spot_stmt)).scalar_one()

    if not secrets.compare_digest(spot.qr_secret_token, qr_token.strip()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="QR kod doğrulaması başarısız! Okutulan QR anahtarı bu masaya ait değil.",
        )

    now = datetime.now(timezone.utc)
    if now >= _ensure_utc(reservation.end_time):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Rezervasyonun toplam oturum süresi sona ermiştir.",
        )

    if reservation.status == ReservationStatus.PENDING_CHECKIN:
        start_utc = _ensure_utc(reservation.start_time)
        earliest_allowed = start_utc - timedelta(minutes=CHECKIN_EARLY_WINDOW_MINUTES)
        grace_minutes = CHECKIN_GRACE_MINUTES + (
            BUS_DELAY_EXTRA_MINUTES if reservation.is_delay_used else 0
        )
        deadline = start_utc + timedelta(minutes=grace_minutes)

        if now < earliest_allowed:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"QR check-in işlemi başlangıç saatinden en fazla {CHECKIN_EARLY_WINDOW_MINUTES} dakika önce yapılabilir.",
            )
        if now > deadline:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Check-in süresi dolduğu için giriş yapılamaz.",
            )

        reservation.status = ReservationStatus.ACTIVE
        reservation.checked_in_at = now
        spot.status = SpotStatus.OCCUPIED

    elif reservation.status == ReservationStatus.ON_BREAK:
        if reservation.break_started_at is not None:
            break_allowance = BREAK_DURATION_MINUTES + (
                BREAK_EXTENSION_MINUTES if reservation.is_break_extended else 0
            )
            break_deadline = _ensure_utc(reservation.break_started_at) + timedelta(
                minutes=break_allowance
            )
            if now > break_deadline:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Mola süreniz dolduğu için oturum devam ettirilemez.",
                )

        reservation.status = ReservationStatus.ACTIVE
        reservation.break_started_at = None
        reservation.is_break_extended = False
        spot.status = SpotStatus.OCCUPIED

    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Mevcut rezervasyon durumunda ({reservation.status.value}) QR check-in yapılamaz.",
        )

    await db.commit()
    await db.refresh(reservation)
    reservation.spot = spot
    return _to_reservation_response(reservation)


async def apply_bus_delay(
    db: AsyncSession,
    current_user: User,
    reservation_id: uuid.UUID,
) -> ReservationResponse:
    """Yoldaki öğrenciye tek seferlik +10 dakika ek check-in süresi tanır (Otobüs Gecikmesi Esnekliği)."""
    reservation = await _load_reservation_for_user(
        db, reservation_id, current_user.id, lock_for_update=True
    )

    if reservation.status != ReservationStatus.PENDING_CHECKIN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Gecikme esnekliği (+10 dk) yalnızca giriş bekleyen (PENDING_CHECKIN) rezervasyonlar için kullanılabilir.",
        )

    if reservation.is_delay_used:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tek seferlik +10 dakika otobüs gecikmesi hakkı bu rezervasyon için zaten kullanıldı.",
        )

    now = datetime.now(timezone.utc)
    base_deadline = _ensure_utc(reservation.start_time) + timedelta(
        minutes=CHECKIN_GRACE_MINUTES
    )
    if now > base_deadline:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Standart 15 dakikalık giriş süresi dolduğu için gecikme hakkı tanımlanamaz.",
        )

    reservation.is_delay_used = True
    await db.commit()
    await db.refresh(reservation)
    return _to_reservation_response(reservation)


async def start_smart_break(
    db: AsyncSession,
    current_user: User,
    reservation_id: uuid.UUID,
) -> ReservationResponse:
    """Aktif oturumu olan öğrenci için 45 dakikalık akıllı mola başlatır."""
    reservation = await _load_reservation_for_user(
        db, reservation_id, current_user.id, lock_for_update=True
    )

    if reservation.status != ReservationStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Yalnızca aktif (QR check-in yapılmış) oturumlarda mola başlatılabilir.",
        )

    now = datetime.now(timezone.utc)
    if now >= _ensure_utc(reservation.end_time):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Oturum bitiş süresi geldiği için mola başlatılamaz.",
        )

    spot_stmt = (
        select(ZoneAndSpot)
        .options(selectinload(ZoneAndSpot.facility))
        .where(ZoneAndSpot.id == reservation.spot_id)
        .with_for_update()
    )
    spot = (await db.execute(spot_stmt)).scalar_one()

    reservation.status = ReservationStatus.ON_BREAK
    reservation.break_started_at = now
    reservation.is_break_extended = False
    spot.status = SpotStatus.ON_BREAK

    await db.commit()
    await db.refresh(reservation)
    reservation.spot = spot
    return _to_reservation_response(reservation)


async def extend_smart_break(
    db: AsyncSession,
    current_user: User,
    reservation_id: uuid.UUID,
) -> ReservationResponse:
    """Molada olan öğrenciye tek seferlik +15 dakika ek mola süresi tanır."""
    reservation = await _load_reservation_for_user(
        db, reservation_id, current_user.id, lock_for_update=True
    )

    if (
        reservation.status != ReservationStatus.ON_BREAK
        or reservation.break_started_at is None
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mola uzatma yalnızca aktif molada (ON_BREAK) olan oturumlar için kullanılabilir.",
        )

    if reservation.is_break_extended:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tek seferlik +15 dakika mola uzatma hakkı bu mola için zaten kullanıldı.",
        )

    now = datetime.now(timezone.utc)
    base_break_deadline = _ensure_utc(reservation.break_started_at) + timedelta(
        minutes=BREAK_DURATION_MINUTES
    )
    if now > base_break_deadline:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="45 dakikalık mola süresi dolduğu için uzatma yapılamaz.",
        )

    reservation.is_break_extended = True
    await db.commit()
    await db.refresh(reservation)
    return _to_reservation_response(reservation)


async def checkout_reservation(
    db: AsyncSession,
    current_user: User,
    reservation_id: uuid.UUID,
) -> ReservationResponse:
    """Oturumu erken veya zamanında sonlandırır, masayı boşa çıkarır ve SpotRozet ödül puanını günceller."""
    reservation = await _load_reservation_for_user(
        db, reservation_id, current_user.id, lock_for_update=True
    )

    if reservation.status not in ACTIVE_RESERVATION_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Bu rezervasyon zaten sonlandırılmış ({reservation.status.value}).",
        )

    spot_stmt = (
        select(ZoneAndSpot)
        .options(selectinload(ZoneAndSpot.facility))
        .where(ZoneAndSpot.id == reservation.spot_id)
        .with_for_update()
    )
    spot = (await db.execute(spot_stmt)).scalar_one()

    now = datetime.now(timezone.utc)
    was_checked_in = reservation.checked_in_at is not None

    reservation.status = ReservationStatus.COMPLETED
    reservation.break_started_at = None

    # Bağlı açık çalışma lobisi varsa otomatik kapat
    await db.execute(
        update(StudyLobby)
        .where(
            StudyLobby.reservation_id == reservation.id,
            StudyLobby.is_open.is_(True),
        )
        .values(is_open=False)
    )

    # Erken çıkış yapıldığında takvim aralığını serbest bırak ki başka öğrenci hemen rezerve edebilsin
    start_utc = _ensure_utc(reservation.start_time)
    if now < _ensure_utc(reservation.end_time):
        reservation.end_time = now if now > start_utc else start_utc

    if was_checked_in:
        locked_user = (
            await db.execute(
                select(User).where(User.id == current_user.id).with_for_update()
            )
        ).scalar_one()
        locked_user.reliability_score = min(
            100, locked_user.reliability_score + COMPLETED_SCORE_REWARD
        )

    await sync_spot_status_after_release(db, spot, now)

    await db.commit()
    await db.refresh(reservation)
    reservation.spot = spot
    return _to_reservation_response(reservation)
