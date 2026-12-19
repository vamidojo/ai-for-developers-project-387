from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from backend.api.schemas import Availability, AvailabilityDay, AvailabilitySlot, MeetingType
from backend.storage.calendar import BookingRecord

BERLIN = ZoneInfo("Europe/Berlin")
WORKDAY_START = time(9)
WORKDAY_END = time(17)
SLOT_INCREMENT = timedelta(minutes=15)


def intervals_overlap(
    first_starts_at: datetime,
    first_ends_at: datetime,
    second_starts_at: datetime,
    second_ends_at: datetime,
) -> bool:
    return first_starts_at < second_ends_at and second_starts_at < first_ends_at


def create_availability(
    meeting_type: MeetingType,
    now: datetime,
    bookings: Sequence[BookingRecord] = (),
) -> Availability:
    first_date = now.astimezone(BERLIN).date() + timedelta(days=1)
    days = [
        _create_day(
            first_date + timedelta(days=offset),
            meeting_type.duration_minutes,
            bookings,
        )
        for offset in range(14)
    ]
    return Availability(
        meeting_type_id=meeting_type.id,
        time_zone="Europe/Berlin",
        days=days,
    )


def _create_day(
    day: date,
    duration_minutes: int,
    bookings: Sequence[BookingRecord],
) -> AvailabilityDay:
    slots: list[AvailabilitySlot] = []
    if day.weekday() < 5:
        start = datetime.combine(day, WORKDAY_START, tzinfo=BERLIN)
        close = datetime.combine(day, WORKDAY_END, tzinfo=BERLIN)
        duration = timedelta(minutes=duration_minutes)

        while start + duration <= close:
            slot = AvailabilitySlot(
                starts_at=start.astimezone(UTC),
                ends_at=(start + duration).astimezone(UTC),
            )
            if not any(
                intervals_overlap(
                    booking.starts_at,
                    booking.ends_at,
                    slot.starts_at,
                    slot.ends_at,
                )
                for booking in bookings
            ):
                slots.append(slot)
            start += SLOT_INCREMENT

    return AvailabilityDay(date=day, slots=slots)
