from collections.abc import Callable
from datetime import datetime

from backend.api.schemas import UpcomingMeeting
from backend.storage.calendar import CalendarStore


def get_upcoming_meetings(
    store: CalendarStore,
    clock: Callable[[], datetime],
) -> list[UpcomingMeeting]:
    def read(calendar: CalendarStore) -> list[UpcomingMeeting]:
        now = clock()
        meeting_types = {
            meeting_type.id: meeting_type for meeting_type in calendar.list_meeting_types()
        }
        upcoming_bookings = sorted(
            (booking for booking in calendar.list_bookings() if booking.starts_at > now),
            key=lambda booking: booking.starts_at,
        )
        return [
            UpcomingMeeting(
                id=booking.id,
                meeting_type_id=booking.meeting_type_id,
                meeting_type_title=meeting_types[booking.meeting_type_id].title,
                guest_name=booking.guest_name,
                starts_at=booking.starts_at,
                ends_at=booking.ends_at,
                note=booking.note or None,
            )
            for booking in upcoming_bookings
        ]

    return store.run_atomically(read)
