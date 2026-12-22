from dataclasses import dataclass


@dataclass(frozen=True)
class Principal:
    """Authenticated caller as resolved from identity service data (never from token claims only)."""

    id: int
    role: str
    username: str
    display_name: str | None
    unit_id: int | None
    phone: str | None
