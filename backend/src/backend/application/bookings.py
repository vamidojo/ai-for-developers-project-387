from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from backend.api.schemas import BookingConfirmation, BookingRequest
from backend.application.availability import create_availability, intervals_overlap
from backend.storage.calendar import BookingRecord, CalendarStore

BERLIN = ZoneInfo("Europe/Berlin")


class BookingRuleError(Exception):
    def __init__(self, status_code: int, code: str) -> None:
        self.status_code = status_code
        self.code = code


def create_booking(
    store: CalendarStore,
    request: BookingRequest,
    clock: Callable[[], datetime],
) -> BookingConfirmation:
    def reserve(calendar: CalendarStore) -> BookingConfirmation:
        meeting_type = calendar.get(request.meeting_type_id)
        if meeting_type is None:
            raise BookingRuleError(404, "MEETING_TYPE_NOT_FOUND")

        now = clock()
        berlin_today = now.astimezone(BERLIN).date()
        first_date = berlin_today + timedelta(days=1)
        last_date = first_date + timedelta(days=13)
        requested_date = request.starts_at.astimezone(BERLIN).date()
        if requested_date < first_date or requested_date > last_date:
            raise BookingRuleError(422, "OUTSIDE_BOOKING_WINDOW")

        availability = create_availability(meeting_type, now)
        valid_starts = {slot.starts_at for day in availability.days for slot in day.slots}
        if request.starts_at not in valid_starts:
            raise BookingRuleError(422, "INVALID_SLOT")

        ends_at = request.starts_at + timedelta(minutes=meeting_type.duration_minutes)
        if any(
            intervals_overlap(
                booking.starts_at,
                booking.ends_at,
                request.starts_at,
                ends_at,
            )
            for booking in calendar.list_bookings()
        ):
            raise BookingRuleError(409, "SLOT_TAKEN")

        record = BookingRecord(
            id=uuid4(),
            meeting_type_id=meeting_type.id,
            starts_at=request.starts_at,
            ends_at=ends_at,
            guest_name=request.guest_name,
            note=request.note,
        )
        calendar.add_booking(record)
        return BookingConfirmation(
            id=record.id,
            meeting_type_id=meeting_type.id,
            meeting_type_title=meeting_type.title,
            starts_at=record.starts_at,
            ends_at=record.ends_at,
        )

    return store.run_atomically(reserve)
