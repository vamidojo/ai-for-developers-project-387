from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from typing import Any, Protocol
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.api.schemas import MeetingType
from backend.app import create_app
from backend.storage.calendar import BookingRecord, CalendarStore


class HttpResponse(Protocol):
    status_code: int

    def json(self) -> Any: ...


def test_upcoming_meetings_are_ordered_and_strictly_after_now() -> None:
    now = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)
    meeting_types = [
        MeetingType(
            id="intro-call",
            title="Знакомство",
            description="Первая встреча",
            duration_minutes=30,
        ),
        MeetingType(
            id="follow-up",
            title="Повторная встреча",
            description="Следующая встреча",
            duration_minutes=30,
        ),
    ]
    store = CalendarStore(meeting_types)
    nearest = BookingRecord(
        id=uuid4(),
        meeting_type_id="intro-call",
        starts_at=datetime(2026, 1, 6, 8, 0, tzinfo=UTC),
        ends_at=datetime(2026, 1, 6, 8, 30, tzinfo=UTC),
        guest_name="Ada Lovelace",
    )
    outside_window = BookingRecord(
        id=uuid4(),
        meeting_type_id="follow-up",
        starts_at=datetime(2026, 2, 1, 8, 0, tzinfo=UTC),
        ends_at=datetime(2026, 2, 1, 8, 30, tzinfo=UTC),
        guest_name="Grace Hopper",
    )
    store.add_booking(nearest)
    store.add_booking(outside_window)
    store.add_booking(
        BookingRecord(
            id=uuid4(),
            meeting_type_id="intro-call",
            starts_at=now,
            ends_at=now + timedelta(minutes=30),
            guest_name="At current time",
        )
    )
    store.add_booking(
        BookingRecord(
            id=uuid4(),
            meeting_type_id="follow-up",
            starts_at=now - timedelta(minutes=30),
            ends_at=now,
            guest_name="Already passed",
        )
    )
    client = TestClient(create_app(store, clock=lambda: now))

    response = client.get("/api/owner/upcoming-meetings")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == [
        {
            "id": str(nearest.id),
            "meetingTypeId": "intro-call",
            "meetingTypeTitle": "Знакомство",
            "guestName": "Ada Lovelace",
            "startsAt": "2026-01-06T08:00:00Z",
            "endsAt": "2026-01-06T08:30:00Z",
        },
        {
            "id": str(outside_window.id),
            "meetingTypeId": "follow-up",
            "meetingTypeTitle": "Повторная встреча",
            "guestName": "Grace Hopper",
            "startsAt": "2026-02-01T08:00:00Z",
            "endsAt": "2026-02-01T08:30:00Z",
        },
    ]


def test_upcoming_meetings_can_be_read_during_booking_creation() -> None:
    now = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)
    app = create_app(
        CalendarStore(
            [
                MeetingType(
                    id="intro-call",
                    title="Знакомство",
                    description="Первая встреча",
                    duration_minutes=30,
                ),
            ]
        ),
        clock=lambda: now,
    )
    clients = [TestClient(app), TestClient(app)]
    barrier = Barrier(2, timeout=5)

    def create_booking() -> HttpResponse:
        barrier.wait()
        return clients[0].post(
            "/api/bookings",
            json={
                "meetingTypeId": "intro-call",
                "startsAt": "2026-01-06T08:00:00Z",
                "guestName": "Ada",
            },
        )

    def read_upcoming() -> HttpResponse:
        barrier.wait()
        return clients[1].get("/api/owner/upcoming-meetings")

    with ThreadPoolExecutor(max_workers=2) as executor:
        booking_future = executor.submit(create_booking)
        upcoming_future = executor.submit(read_upcoming)
        booking_response = booking_future.result()
        upcoming_response = upcoming_future.result()

    assert booking_response.status_code == 201
    assert upcoming_response.status_code == 200
    upcoming = upcoming_response.json()
    assert len(upcoming) in {0, 1}
    if upcoming:
        assert upcoming[0]["id"] == booking_response.json()["id"]
