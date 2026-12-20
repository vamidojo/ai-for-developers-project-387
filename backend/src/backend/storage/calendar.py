from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from threading import RLock
from typing import TypeVar
from uuid import UUID

from backend.api.schemas import MeetingType

Result = TypeVar("Result")


@dataclass(frozen=True)
class BookingRecord:
    id: UUID
    meeting_type_id: str
    starts_at: datetime
    ends_at: datetime
    guest_name: str
    note: str = ""


class MeetingTypeIdTaken(Exception):
    pass


class CalendarStore:
    def __init__(self, meeting_types: list[MeetingType] | None = None) -> None:
        self._meeting_types = list(meeting_types or [])
        self._bookings: list[BookingRecord] = []
        self._lock = RLock()

    def run_atomically(self, operation: Callable[[CalendarStore], Result]) -> Result:
        with self._lock:
            return operation(self)

    def list_meeting_types(self) -> list[MeetingType]:
        with self._lock:
            return self._meeting_types.copy()

    def get(self, meeting_type_id: str) -> MeetingType | None:
        with self._lock:
            return next(
                (
                    meeting_type
                    for meeting_type in self._meeting_types
                    if meeting_type.id == meeting_type_id
                ),
                None,
            )

    def create(self, meeting_type: MeetingType) -> MeetingType:
        with self._lock:
            if any(existing.id == meeting_type.id for existing in self._meeting_types):
                raise MeetingTypeIdTaken
            self._meeting_types.append(meeting_type)
            return meeting_type

    def list_bookings(self) -> list[BookingRecord]:
        with self._lock:
            return self._bookings.copy()

    def add_booking(self, booking: BookingRecord) -> None:
        with self._lock:
            self._bookings.append(booking)
