from collections import defaultdict
from typing import Optional
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import SpotStatus, ZoneType
from app.models.facility import Facility, ZoneAndSpot
from app.schemas.facility import FacilityOccupancyResponse


async def list_facilities_with_occupancy(
    db: AsyncSession,
) -> list[FacilityOccupancyResponse]:
    """Tüm tesisleri tek sorguda hesaplanan anlık doluluk istatistikleriyle listeler."""
    facilities_result = await db.execute(select(Facility).order_by(Facility.name))
    facilities = facilities_result.scalars().all()

    counts_result = await db.execute(
        select(
            ZoneAndSpot.facility_id,
            ZoneAndSpot.status,
            func.count(ZoneAndSpot.id),
        ).group_by(ZoneAndSpot.facility_id, ZoneAndSpot.status)
    )

    grouped_counts: dict[uuid.UUID, dict[SpotStatus, int]] = defaultdict(
        lambda: defaultdict(int)
    )
    for fac_id, spot_status, count in counts_result.all():
        grouped_counts[fac_id][spot_status] = int(count)

    response_list: list[FacilityOccupancyResponse] = []
    for fac in facilities:
        status_map = grouped_counts[fac.id]
        available = status_map[SpotStatus.AVAILABLE]
        reserved = status_map[SpotStatus.RESERVED]
        occupied = status_map[SpotStatus.OCCUPIED]
        on_break = status_map[SpotStatus.ON_BREAK]
        maintenance = status_map[SpotStatus.MAINTENANCE]

        total_spots = available + reserved + occupied + on_break + maintenance
        usable_spots = total_spots - maintenance
        active_used = reserved + occupied + on_break

        occupancy_rate = (
            round((active_used / usable_spots) * 100.0, 2)
            if usable_spots > 0
            else 0.0
        )

        response_list.append(
            FacilityOccupancyResponse(
                id=fac.id,
                name=fac.name,
                campus_or_district=fac.campus_or_district,
                latitude=fac.latitude,
                longitude=fac.longitude,
                total_capacity=fac.total_capacity,
                is_exam_week_mode=fac.is_exam_week_mode,
                open_time=fac.open_time,
                close_time=fac.close_time,
                total_spots=total_spots,
                available_spots=available,
                reserved_spots=reserved,
                occupied_spots=occupied,
                on_break_spots=on_break,
                maintenance_spots=maintenance,
                occupancy_rate=occupancy_rate,
            )
        )

    return response_list


async def list_facility_spots(
    db: AsyncSession,
    facility_id: uuid.UUID,
    zone_type: Optional[ZoneType] = None,
    has_power_outlet: Optional[bool] = None,
    zone_name: Optional[str] = None,
    spot_status: Optional[SpotStatus] = None,
) -> list[ZoneAndSpot]:
    """Seçilen tesise ait masaları kat/bölge, alan profili, priz ve duruma göre filtreler."""
    fac_exists = await db.scalar(
        select(Facility.id).where(Facility.id == facility_id)
    )
    if fac_exists is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Belirtilen tesis bulunamadı.",
        )

    stmt = select(ZoneAndSpot).where(ZoneAndSpot.facility_id == facility_id)

    if zone_type is not None:
        stmt = stmt.where(ZoneAndSpot.zone_type == zone_type)
    if has_power_outlet is not None:
        stmt = stmt.where(ZoneAndSpot.has_power_outlet == has_power_outlet)
    if zone_name is not None and zone_name.strip():
        stmt = stmt.where(ZoneAndSpot.zone_name.ilike(f"%{zone_name.strip()}%"))
    if spot_status is not None:
        stmt = stmt.where(ZoneAndSpot.status == spot_status)

    stmt = stmt.order_by(ZoneAndSpot.zone_name, ZoneAndSpot.spot_code)
    result = await db.execute(stmt)
    return list(result.scalars().all())
