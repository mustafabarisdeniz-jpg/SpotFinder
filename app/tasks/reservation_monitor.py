from datetime import datetime, timedelta, timezone
import logging
from typing import Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select, update

from app.core.database import AsyncSessionLocal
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
)
from app.services.reservation_service import (
    COMPLETED_SCORE_REWARD,
    sync_spot_status_after_release,
)

logger = logging.getLogger("spotfinder.scheduler")

NO_SHOW_SCORE_PENALTY = 10
EXPIRED_BREAK_SCORE_PENALTY = 5

_scheduler: Optional[AsyncIOScheduler] = None


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


async def process_reservation_timeouts() -> dict[str, int]:
    """Süresi dolan check-in, mola ve oturumları işler; masa durumlarını ve SpotRozet puanlarını günceller."""
    stats = {
        "cancelled_no_show": 0,
        "expired_breaks": 0,
        "completed_sessions": 0,
        "activated_reserved": 0,
    }
    now = datetime.now(timezone.utc)

    async with AsyncSessionLocal() as session:
        # 1) PENDING_CHECKIN rezervasyonlarını kontrol et (15 dk + varsa 10 dk gecikme esnekliği)
        pending_stmt = (
            select(Reservation)
            .where(Reservation.status == ReservationStatus.PENDING_CHECKIN)
            .with_for_update(skip_locked=True)
        )
        pending_reservations = (await session.execute(pending_stmt)).scalars().all()

        for res in pending_reservations:
            start_utc = _to_utc(res.start_time)
            grace_minutes = CHECKIN_GRACE_MINUTES + (
                BUS_DELAY_EXTRA_MINUTES if res.is_delay_used else 0
            )
            deadline = start_utc + timedelta(minutes=grace_minutes)

            spot = (
                await session.execute(
                    select(ZoneAndSpot)
                    .where(ZoneAndSpot.id == res.spot_id)
                    .with_for_update()
                )
            ).scalar_one()

            if now > deadline:
                res.status = ReservationStatus.CANCELLED_NO_SHOW
                await session.execute(
                    update(StudyLobby)
                    .where(StudyLobby.reservation_id == res.id, StudyLobby.is_open.is_(True))
                    .values(is_open=False)
                )
                user = (
                    await session.execute(
                        select(User).where(User.id == res.user_id).with_for_update()
                    )
                ).scalar_one()
                user.reliability_score = max(
                    0, user.reliability_score - NO_SHOW_SCORE_PENALTY
                )
                await session.flush()
                await sync_spot_status_after_release(session, spot, now)
                stats["cancelled_no_show"] += 1
            elif (
                start_utc <= now + timedelta(minutes=CHECKIN_EARLY_WINDOW_MINUTES)
                and spot.status == SpotStatus.AVAILABLE
            ):
                spot.status = SpotStatus.RESERVED
                stats["activated_reserved"] += 1

        # 2) ON_BREAK (molada) olan oturumları kontrol et (45 dk + varsa 15 dk uzatma hakkı)
        break_stmt = (
            select(Reservation)
            .where(Reservation.status == ReservationStatus.ON_BREAK)
            .with_for_update(skip_locked=True)
        )
        break_reservations = (await session.execute(break_stmt)).scalars().all()

        for res in break_reservations:
            if res.break_started_at is None:
                continue
            allowance = BREAK_DURATION_MINUTES + (
                BREAK_EXTENSION_MINUTES if res.is_break_extended else 0
            )
            break_deadline = _to_utc(res.break_started_at) + timedelta(
                minutes=allowance
            )

            if now > break_deadline:
                spot = (
                    await session.execute(
                        select(ZoneAndSpot)
                        .where(ZoneAndSpot.id == res.spot_id)
                        .with_for_update()
                    )
                ).scalar_one()
                user = (
                    await session.execute(
                        select(User).where(User.id == res.user_id).with_for_update()
                    )
                ).scalar_one()

                res.status = ReservationStatus.EXPIRED_BREAK
                await session.execute(
                    update(StudyLobby)
                    .where(StudyLobby.reservation_id == res.id, StudyLobby.is_open.is_(True))
                    .values(is_open=False)
                )
                user.reliability_score = max(
                    0, user.reliability_score - EXPIRED_BREAK_SCORE_PENALTY
                )
                await session.flush()
                await sync_spot_status_after_release(session, spot, now)
                stats["expired_breaks"] += 1

        # 3) Normal bitiş saati (end_time) dolan ACTIVE veya ON_BREAK oturumları tamamla
        ended_stmt = (
            select(Reservation)
            .where(
                Reservation.status.in_(
                    (ReservationStatus.ACTIVE, ReservationStatus.ON_BREAK)
                ),
                Reservation.end_time <= now,
            )
            .with_for_update(skip_locked=True)
        )
        ended_reservations = (await session.execute(ended_stmt)).scalars().all()

        for res in ended_reservations:
            was_active = res.status == ReservationStatus.ACTIVE
            spot = (
                await session.execute(
                    select(ZoneAndSpot)
                    .where(ZoneAndSpot.id == res.spot_id)
                    .with_for_update()
                )
            ).scalar_one()

            res.status = ReservationStatus.COMPLETED
            res.break_started_at = None
            await session.execute(
                update(StudyLobby)
                .where(StudyLobby.reservation_id == res.id, StudyLobby.is_open.is_(True))
                .values(is_open=False)
            )

            if was_active and res.checked_in_at is not None:
                user = (
                    await session.execute(
                        select(User).where(User.id == res.user_id).with_for_update()
                    )
                ).scalar_one()
                user.reliability_score = min(
                    100, user.reliability_score + COMPLETED_SCORE_REWARD
                )

            await session.flush()
            await sync_spot_status_after_release(session, spot, now)
            stats["completed_sessions"] += 1

        await session.commit()

    if any(stats.values()):
        logger.info("APScheduler rezervasyon taraması tamamlandı: %s", stats)

    return stats


async def _safe_scheduled_job() -> None:
    """Zamanlayıcı döngüsünün geçici ağ/DB hatalarında kırılmasını önleyen sarmalayıcı."""
    try:
        await process_reservation_timeouts()
    except Exception:
        logger.exception("Rezervasyon zamanlayıcı görevi sırasında beklenmeyen hata oluştu.")


def start_reservation_scheduler() -> AsyncIOScheduler:
    """Her 1 dakikada bir çalışan APScheduler görevini başlatır."""
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        return _scheduler

    scheduler = AsyncIOScheduler(timezone=timezone.utc)
    scheduler.add_job(
        _safe_scheduled_job,
        trigger=IntervalTrigger(minutes=1),
        id="reservation_timeout_monitor",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    _scheduler = scheduler
    logger.info("SpotFinder APScheduler başlatıldı (1 dakikalık periyot).")
    return scheduler


def stop_reservation_scheduler() -> None:
    """Uygulama kapanırken APScheduler görevini güvenli şekilde durdurur."""
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("SpotFinder APScheduler durduruldu.")
    _scheduler = None
