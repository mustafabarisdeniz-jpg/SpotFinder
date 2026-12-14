import enum


class UserRole(str, enum.Enum):
    STUDENT = "STUDENT"
    ADMIN = "ADMIN"
    STAFF = "STAFF"


class ZoneType(str, enum.Enum):
    SILENT = "SILENT"
    COLLABORATIVE = "COLLABORATIVE"
    EVENT_SOCIAL = "EVENT_SOCIAL"


class SpotStatus(str, enum.Enum):
    AVAILABLE = "AVAILABLE"
    RESERVED = "RESERVED"
    OCCUPIED = "OCCUPIED"
    ON_BREAK = "ON_BREAK"
    MAINTENANCE = "MAINTENANCE"


class ReservationStatus(str, enum.Enum):
    PENDING_CHECKIN = "PENDING_CHECKIN"
    ACTIVE = "ACTIVE"
    ON_BREAK = "ON_BREAK"
    COMPLETED = "COMPLETED"
    CANCELLED_NO_SHOW = "CANCELLED_NO_SHOW"
    EXPIRED_BREAK = "EXPIRED_BREAK"


class ParticipantStatus(str, enum.Enum):
    REQUESTED = "REQUESTED"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"


class SpotBadge(str, enum.Enum):
    """Güven puanına (reliability_score) göre hesaplanan SpotRozet öncelik kademesi."""

    ALTIN_SPOT = "ALTIN_SPOT"
    GUMUS_SPOT = "GUMUS_SPOT"
    BRONZ_SPOT = "BRONZ_SPOT"
    KISITLI = "KISITLI"


def calculate_spot_badge(score: int) -> SpotBadge:
    """0-100 arası güven puanına karşılık gelen SpotRozet seviyesini döner."""
    if score >= 90:
        return SpotBadge.ALTIN_SPOT
    if score >= 70:
        return SpotBadge.GUMUS_SPOT
    if score >= 30:
        return SpotBadge.BRONZ_SPOT
    return SpotBadge.KISITLI

