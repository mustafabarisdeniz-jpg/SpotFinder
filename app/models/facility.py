from datetime import time
from decimal import Decimal
from typing import TYPE_CHECKING, Optional
import uuid

from sqlalchemy import (
    Boolean,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Time,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import SpotStatus, ZoneType

if TYPE_CHECKING:
    from app.models.occupancy_log import OccupancyLog
    from app.models.reservation import Reservation


class Facility(Base):
    __tablename__ = "facilities"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    campus_or_district: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True
    )
    latitude: Mapped[Optional[Decimal]] = mapped_column(Numeric(9, 6), nullable=True)
    longitude: Mapped[Optional[Decimal]] = mapped_column(Numeric(9, 6), nullable=True)
    total_capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    is_exam_week_mode: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    open_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)
    close_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)

    spots: Mapped[list["ZoneAndSpot"]] = relationship(
        "ZoneAndSpot", back_populates="facility", cascade="all, delete-orphan"
    )
    occupancy_logs: Mapped[list["OccupancyLog"]] = relationship(
        "OccupancyLog", back_populates="facility", cascade="all, delete-orphan"
    )


class ZoneAndSpot(Base):
    __tablename__ = "zones_and_spots"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    facility_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("facilities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    zone_name: Mapped[str] = mapped_column(String(100), nullable=False)
    zone_type: Mapped[ZoneType] = mapped_column(
        SAEnum(ZoneType, name="zone_type_enum"), nullable=False
    )
    spot_code: Mapped[str] = mapped_column(
        String(20), unique=True, index=True, nullable=False
    )
    qr_secret_token: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False
    )
    has_power_outlet: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    status: Mapped[SpotStatus] = mapped_column(
        SAEnum(SpotStatus, name="spot_status_enum"),
        default=SpotStatus.AVAILABLE,
        nullable=False,
    )

    facility: Mapped["Facility"] = relationship("Facility", back_populates="spots")
    reservations: Mapped[list["Reservation"]] = relationship(
        "Reservation", back_populates="spot", cascade="all, delete-orphan"
    )
