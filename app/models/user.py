from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional
import uuid

from sqlalchemy import DateTime, Enum as SAEnum, Integer, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import UserRole

if TYPE_CHECKING:
    from app.models.lobby import LobbyParticipant, StudyLobby
    from app.models.reservation import Reservation


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    full_name: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(
        String(150), unique=True, index=True, nullable=False
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        SAEnum(UserRole, name="user_role_enum"),
        default=UserRole.STUDENT,
        nullable=False,
    )
    department: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    reliability_score: Mapped[int] = mapped_column(
        Integer, default=100, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )

    reservations: Mapped[list["Reservation"]] = relationship(
        "Reservation", back_populates="user", cascade="all, delete-orphan"
    )
    hosted_lobbies: Mapped[list["StudyLobby"]] = relationship(
        "StudyLobby", back_populates="host_user", cascade="all, delete-orphan"
    )
    lobby_participations: Mapped[list["LobbyParticipant"]] = relationship(
        "LobbyParticipant", back_populates="user", cascade="all, delete-orphan"
    )
