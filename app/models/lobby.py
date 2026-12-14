from typing import TYPE_CHECKING, Optional
import uuid

from sqlalchemy import Boolean, Enum as SAEnum, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import ParticipantStatus

if TYPE_CHECKING:
    from app.models.reservation import Reservation
    from app.models.user import User


class StudyLobby(Base):
    __tablename__ = "study_lobbies"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    reservation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reservations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    host_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    topic_tag: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    description: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    max_participants: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    is_open: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    reservation: Mapped["Reservation"] = relationship(
        "Reservation", back_populates="study_lobbies"
    )
    host_user: Mapped["User"] = relationship("User", back_populates="hosted_lobbies")
    participants: Mapped[list["LobbyParticipant"]] = relationship(
        "LobbyParticipant", back_populates="lobby", cascade="all, delete-orphan"
    )


class LobbyParticipant(Base):
    __tablename__ = "lobby_participants"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    lobby_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("study_lobbies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[ParticipantStatus] = mapped_column(
        SAEnum(ParticipantStatus, name="participant_status_enum"),
        default=ParticipantStatus.REQUESTED,
        nullable=False,
    )

    lobby: Mapped["StudyLobby"] = relationship(
        "StudyLobby", back_populates="participants"
    )
    user: Mapped["User"] = relationship("User", back_populates="lobby_participations")
