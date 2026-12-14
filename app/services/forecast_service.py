from datetime import datetime, timedelta, timezone
from decimal import Decimal
import math
from typing import Optional
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.occupancy_log import OccupancyLog
from app.schemas.facility import (
    AlternativeFacilityRecommendation,
    FacilityForecastResponse,
    FacilityOccupancyResponse,
    HourlyForecastPoint,
)
from app.services.facility_service import list_facilities_with_occupancy

TR_TZ = timezone(timedelta(hours=3))
HIGH_OCCUPANCY_THRESHOLD = 85.0
EXAM_WEEK_MULTIPLIER = 1.12


def _haversine_km(
    lat1: Optional[Decimal],
    lon1: Optional[Decimal],
    lat2: Optional[Decimal],
    lon2: Optional[Decimal],
) -> Optional[float]:
    """İki koordinat arasındaki mesafeyi Haversine formülü ile kilometre cinsinden hesaplar."""
    if None in (lat1, lon1, lat2, lon2):
        return None
    r_earth = 6371.0
    phi1 = math.radians(float(lat1))  # type: ignore[arg-type]
    phi2 = math.radians(float(lat2))  # type: ignore[arg-type]
    d_phi = math.radians(float(lat2) - float(lat1))  # type: ignore[arg-type]
    d_lambda = math.radians(float(lon2) - float(lon1))  # type: ignore[arg-type]

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(r_earth * c, 2)


async def _load_historical_Maps(
    db: AsyncSession,
) -> tuple[
    dict[tuple[uuid.UUID, int, int], float],
    dict[tuple[uuid.UUID, int], float],
]:
    """Tüm tesisler için gün+saat ve genel saat bazlı tarihsel doluluk ortalamalarını çeker."""
    day_hour_res = await db.execute(
        select(
            OccupancyLog.facility_id,
            OccupancyLog.day_of_week,
            OccupancyLog.hour_of_day,
            func.avg(OccupancyLog.occupancy_percentage),
        ).group_by(
            OccupancyLog.facility_id,
            OccupancyLog.day_of_week,
            OccupancyLog.hour_of_day,
        )
    )
    day_hour_map: dict[tuple[uuid.UUID, int, int], float] = {
        (fac_id, int(dow), int(hod)): float(avg_val)
        for fac_id, dow, hod, avg_val in day_hour_res.all()
    }

    hour_only_res = await db.execute(
        select(
            OccupancyLog.facility_id,
            OccupancyLog.hour_of_day,
            func.avg(OccupancyLog.occupancy_percentage),
        ).group_by(OccupancyLog.facility_id, OccupancyLog.hour_of_day)
    )
    hour_only_map: dict[tuple[uuid.UUID, int], float] = {
        (fac_id, int(hod)): float(avg_val)
        for fac_id, hod, avg_val in hour_only_res.all()
    }

    return day_hour_map, hour_only_map


def _predict_for_facility(
    fac: FacilityOccupancyResponse,
    now_tr: datetime,
    day_hour_map: dict[tuple[uuid.UUID, int, int], float],
    hour_only_map: dict[tuple[uuid.UUID, int], float],
    hours_ahead: int = 3,
) -> tuple[list[HourlyForecastPoint], float, float]:
    """Bir tesis için gelecek N saatin saatlik tahmin noktalarını, ortalamasını ve zirvesini hesaplar."""
    points: list[HourlyForecastPoint] = []

    for step in range(1, hours_ahead + 1):
        target_dt = (now_tr + timedelta(hours=step)).replace(
            minute=0, second=0, microsecond=0
        )
        dow = target_dt.weekday()
        hod = target_dt.hour

        hist = day_hour_map.get((fac.id, dow, hod))
        if hist is None:
            hist = hour_only_map.get((fac.id, hod))

        if hist is not None:
            # Tarihsel ortalama (%85 ağırlık) + anlık canlı doluluk baskısı (%15 ağırlık)
            blended = (hist * 0.85) + (fac.occupancy_rate * 0.15)
            # Canlı doluluk tarihsel veriden yüksekse yakın saatte canlı trendi koru
            if fac.occupancy_rate > hist and step == 1:
                blended = (fac.occupancy_rate * 0.65) + (hist * 0.35)
        else:
            blended = fac.occupancy_rate

        if fac.is_exam_week_mode:
            blended *= EXAM_WEEK_MULTIPLIER

        predicted = round(min(100.0, max(0.0, blended)), 1)
        points.append(
            HourlyForecastPoint(
                hour_label=f"{hod:02d}:00",
                day_of_week=dow,
                hour_of_day=hod,
                predicted_occupancy_rate=predicted,
            )
        )

    avg_rate = round(
        sum(p.predicted_occupancy_rate for p in points) / len(points), 1
    )
    peak_rate = round(max(p.predicted_occupancy_rate for p in points), 1)
    return points, avg_rate, peak_rate


async def get_facility_occupancy_forecast(
    db: AsyncSession,
    facility_id: uuid.UUID,
) -> FacilityForecastResponse:
    """Seçilen tesisin yoğunluk tahminini üretir; >%85 ise en yakın daha sakin tesisi önerir."""
    all_facilities = await list_facilities_with_occupancy(db)
    target = next((f for f in all_facilities if f.id == facility_id), None)
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Belirtilen tesis bulunamadı.",
        )

    day_hour_map, hour_only_map = await _load_historical_Maps(db)
    now_tr = datetime.now(TR_TZ)

    points, avg_pred, peak_pred = _predict_for_facility(
        target, now_tr, day_hour_map, hour_only_map, hours_ahead=3
    )

    is_high_alert = (
        avg_pred > HIGH_OCCUPANCY_THRESHOLD or peak_pred > HIGH_OCCUPANCY_THRESHOLD
    )

    alternative: Optional[AlternativeFacilityRecommendation] = None
    if is_high_alert:
        candidates: list[tuple[int, float, float, FacilityOccupancyResponse]] = []
        for other in all_facilities:
            if other.id == target.id:
                continue
            _, other_avg, _ = _predict_for_facility(
                other, now_tr, day_hour_map, hour_only_map, hours_ahead=3
            )
            dist = _haversine_km(
                target.latitude, target.longitude, other.latitude, other.longitude
            )
            dist_sort = dist if dist is not None else 9999.0
            # Önce %85 altı sakin olanları (bucket=0) ve en yakın mesafede olanları önceliklendir
            calm_bucket = 0 if other_avg <= HIGH_OCCUPANCY_THRESHOLD else 1
            candidates.append((calm_bucket, dist_sort, other_avg, other))

        if candidates:
            candidates.sort(key=lambda item: (item[0], item[1], item[2]))
            _, best_dist, best_pred, best_fac = candidates[0]
            real_dist = (
                best_dist if best_dist < 9999.0 else None
            )
            dist_text = f"{real_dist} km uzaklıktaki " if real_dist is not None else ""

            alternative = AlternativeFacilityRecommendation(
                facility_id=best_fac.id,
                name=best_fac.name,
                campus_or_district=best_fac.campus_or_district,
                distance_km=real_dist,
                current_occupancy_rate=best_fac.occupancy_rate,
                predicted_occupancy_rate=best_pred,
                available_spots=best_fac.available_spots,
                recommendation_reason=(
                    f"{target.name} için tahmini yoğunluk %{peak_pred} (>%{int(HIGH_OCCUPANCY_THRESHOLD)}). "
                    f"Boşuna sıra beklememek için {dist_text}{best_fac.name} "
                    f"(Tahmini doluluk: %{best_pred}, Boş masa: {best_fac.available_spots}) önerilir."
                ),
            )

    if is_high_alert and alternative is not None:
        advisory = alternative.recommendation_reason
    elif is_high_alert:
        advisory = (
            f"{target.name} gelecek saatlerde yüksek yoğunlukta (%{peak_pred}) görünüyor."
        )
    else:
        advisory = (
            f"{target.name} gelecek 3 saat için uygun yoğunlukta (Ortalama tahmini: %{avg_pred}). "
            f"Şu an {target.available_spots} boş masa mevcut."
        )

    return FacilityForecastResponse(
        facility_id=target.id,
        facility_name=target.name,
        campus_or_district=target.campus_or_district,
        is_exam_week_mode=target.is_exam_week_mode,
        current_occupancy_rate=target.occupancy_rate,
        predicted_occupancy_rate=avg_pred,
        peak_predicted_rate=peak_pred,
        high_occupancy_threshold=HIGH_OCCUPANCY_THRESHOLD,
        is_high_occupancy_alert=is_high_alert,
        advisory_message=advisory,
        hourly_forecasts=points,
        recommended_alternative=alternative,
    )
