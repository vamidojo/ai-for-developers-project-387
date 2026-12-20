from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier, Lock
from typing import Any, Protocol, TypeVar
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from backend.api.schemas import MeetingType
from backend.app import create_app
from backend.storage.calendar import CalendarStore


class HttpResponse(Protocol):
    status_code: int

    def json(self) -> Any: ...


Result = TypeVar("Result")


class SynchronizedCalendarStore(CalendarStore):
    def __init__(self, meeting_types: list[MeetingType]) -> None:
        super().__init__(meeting_types)
        self._entry_barrier = Barrier(2, timeout=5)
        self._entry_lock = Lock()
        self._atomic_entries = 0

    def run_atomically(self, operation: Callable[[CalendarStore], Result]) -> Result:
        with self._entry_lock:
            self._atomic_entries += 1
            wait_for_pair = self._atomic_entries <= 2
        if wait_for_pair:
            self._entry_barrier.wait()
        return super().run_atomically(operation)


def test_booking_confirmation_uses_server_end_and_hides_guest_name() -> None:
    now = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)
    store = CalendarStore(
        [
            MeetingType(
                id="intro-call",
                title="Знакомство",
                description="Первая встреча",
                duration_minutes=30,
            ),
        ]
    )
    client = TestClient(create_app(store, clock=lambda: now))

    response = client.post(
        "/api/bookings",
        json={
            "meetingTypeId": "intro-call",
            "startsAt": "2026-01-06T08:00:00Z",
            "guestName": "  Ada Lovelace  ",
        },
    )

    assert response.status_code == 201
    booking = response.json()
    assert UUID(booking["id"]).version == 4
    assert booking == {
        "id": booking["id"],
        "meetingTypeId": "intro-call",
        "meetingTypeTitle": "Знакомство",
        "startsAt": "2026-01-06T08:00:00Z",
        "endsAt": "2026-01-06T08:30:00Z",
    }
    assert "guestName" not in booking


def test_booking_note_is_trimmed_and_shown_with_the_upcoming_meeting() -> None:
    client = _create_client()
    response = client.post(
        "/api/bookings",
        json={
            **_booking_request("intro-call", "2026-01-06T08:00:00Z", "Ada"),
            "note": "  Discuss the project  ",
        },
    )

    assert response.status_code == 201
    assert "note" not in response.json()
    meetings = client.get("/api/owner/upcoming-meetings").json()
    assert len(meetings) == 1
    assert meetings[0]["id"] == response.json()["id"]
    assert meetings[0]["note"] == "Discuss the project"


@pytest.mark.parametrize("note", ["", " \t\n", "\ufeff\u00a0"])
def test_empty_booking_note_is_omitted(note: str) -> None:
    client = _create_client()
    response = client.post(
        "/api/bookings",
        json={**_booking_request("intro-call", "2026-01-06T08:00:00Z", "Ada"), "note": note},
    )
    assert response.status_code == 201
    assert "note" not in client.get("/api/owner/upcoming-meetings").json()[0]


def test_booking_note_limit_is_applied_after_trimming() -> None:
    client = _create_client()
    body = _booking_request("intro-call", "2026-01-06T08:00:00Z", "Ada")
    too_long = client.post("/api/bookings", json={**body, "note": " " + "x" * 501 + " "})
    assert too_long.status_code == 422
    assert too_long.json() == {
        "code": "VALIDATION_FAILED",
        "fieldErrors": [{"field": "note", "code": "OUT_OF_RANGE"}],
    }
    accepted = client.post("/api/bookings", json={**body, "note": " " + "x" * 500 + " "})
    assert accepted.status_code == 201
    assert client.get("/api/owner/upcoming-meetings").json()[0]["note"] == "x" * 500


def test_booking_note_limit_counts_unicode_characters() -> None:
    client = _create_client()
    body = _booking_request("intro-call", "2026-01-06T08:00:00Z", "Ada")
    too_long = client.post("/api/bookings", json={**body, "note": "😀" * 501})
    assert too_long.status_code == 422
    accepted = client.post("/api/bookings", json={**body, "note": " \ufeff" + "😀" * 500 + " "})
    assert accepted.status_code == 201
    assert client.get("/api/owner/upcoming-meetings").json()[0]["note"] == "😀" * 500


@pytest.mark.parametrize("note", [None, 42, False, [], {}])
def test_booking_note_rejects_non_strings(note: object) -> None:
    response = _create_client().post(
        "/api/bookings",
        json={**_booking_request("intro-call", "2026-01-06T08:00:00Z", "Ada"), "note": note},
    )
    assert response.status_code == 422
    assert response.json() == {
        "code": "VALIDATION_FAILED",
        "fieldErrors": [{"field": "note", "code": "INVALID_FORMAT"}],
    }


@pytest.mark.parametrize("with_note", [True, False])
def test_taken_slot_with_or_without_note_does_not_create_another_booking(with_note: bool) -> None:
    client = _create_client()
    body = _booking_request("intro-call", "2026-01-06T08:00:00Z", "Ada")
    first = client.post("/api/bookings", json={**body, "note": "First"})
    second = client.post(
        "/api/bookings", json={**body, **({"note": "Second"} if with_note else {})}
    )
    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json() == {"code": "SLOT_TAKEN"}
    meetings = client.get("/api/owner/upcoming-meetings").json()
    assert len(meetings) == 1
    assert meetings[0]["note"] == "First"


def test_sequential_cross_type_booking_conflict() -> None:
    client = _create_client()
    first = client.post(
        "/api/bookings",
        json=_booking_request("intro-call", "2026-01-06T08:00:00Z", "Ada"),
    )

    overlapping = client.post(
        "/api/bookings",
        json=_booking_request("follow-up", "2026-01-06T08:30:00Z", "Grace"),
    )

    assert first.status_code == 201
    assert overlapping.status_code == 409
    assert overlapping.json() == {"code": "SLOT_TAKEN"}


def test_adjacent_booking_is_allowed() -> None:
    client = _create_client()
    first = client.post(
        "/api/bookings",
        json=_booking_request("intro-call", "2026-01-06T08:00:00Z", "Ada"),
    )

    adjacent = client.post(
        "/api/bookings",
        json=_booking_request("follow-up", "2026-01-06T09:00:00Z", "Grace"),
    )

    assert first.status_code == 201
    assert adjacent.status_code == 201


def test_booking_removes_overlapping_slots_for_every_type() -> None:
    client = _create_client()
    booking = client.post(
        "/api/bookings",
        json=_booking_request("intro-call", "2026-01-06T09:00:00Z", "Ada"),
    )

    availability = client.get("/api/meeting-types/follow-up/slots")
    starts = [slot["startsAt"] for slot in availability.json()["days"][0]["slots"]]

    assert booking.status_code == 201
    assert "2026-01-06T08:45:00Z" not in starts
    assert "2026-01-06T08:30:00Z" in starts


@pytest.mark.parametrize(
    ("starts_at", "expected_code"),
    [
        ("2026-01-05T08:00:00Z", "OUTSIDE_BOOKING_WINDOW"),
        ("2026-01-20T08:00:00Z", "OUTSIDE_BOOKING_WINDOW"),
        ("2026-01-10T08:00:00Z", "INVALID_SLOT"),
        ("2026-01-06T08:07:00Z", "INVALID_SLOT"),
        ("2026-01-06T15:45:00Z", "INVALID_SLOT"),
    ],
)
def test_booking_rejects_dates_or_slots_outside_calendar_rules(
    starts_at: str,
    expected_code: str,
) -> None:
    response = _create_client().post(
        "/api/bookings",
        json=_booking_request("intro-call", starts_at, "Ada"),
    )

    assert response.status_code == 422
    assert response.json() == {"code": expected_code}


@pytest.mark.parametrize("guest_name", ["", "   ", "x" * 121])
def test_booking_validates_cleaned_guest_name(guest_name: str) -> None:
    response = _create_client().post(
        "/api/bookings",
        json=_booking_request("intro-call", "2026-01-06T08:00:00Z", guest_name),
    )

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_FAILED"
    assert {"field": "guestName", "code": "OUT_OF_RANGE"} in response.json()["fieldErrors"]


@pytest.mark.parametrize(
    "starts_at",
    ["2026-01-06T09:00:00+01:00", "2026-01-06T08:00:00.000Z"],
)
def test_booking_requires_utc_whole_second_timestamp(starts_at: str) -> None:
    response = _create_client().post(
        "/api/bookings",
        json=_booking_request("intro-call", starts_at, "Ada"),
    )

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_FAILED"
    assert {"field": "startsAt", "code": "INVALID_FORMAT"} in response.json()["fieldErrors"]


def test_unknown_meeting_type_cannot_be_booked() -> None:
    response = _create_client().post(
        "/api/bookings",
        json=_booking_request("unknown", "2026-01-06T08:00:00Z", "Ada"),
    )

    assert response.status_code == 404
    assert response.json() == {"code": "MEETING_TYPE_NOT_FOUND"}


def test_outside_window_takes_priority_over_existing_conflict() -> None:
    now: list[datetime] = [datetime(2026, 1, 5, 12, 0, tzinfo=UTC)]
    client = _create_client(clock=lambda: now[0])
    request_body = _booking_request("intro-call", "2026-01-06T08:00:00Z", "Ada")
    first = client.post("/api/bookings", json=request_body)
    now[0] = datetime(2026, 1, 5, 23, 0, tzinfo=UTC)

    repeated = client.post("/api/bookings", json=request_body)

    assert first.status_code == 201
    assert repeated.status_code == 422
    assert repeated.json() == {"code": "OUTSIDE_BOOKING_WINDOW"}


def test_concurrent_cross_type_overlap_creates_exactly_one_booking() -> None:
    app = create_app(
        SynchronizedCalendarStore(_meeting_types()),
        clock=lambda: datetime(2026, 1, 5, 12, 0, tzinfo=UTC),
    )
    clients = [TestClient(app), TestClient(app)]
    requests = [
        _booking_request("intro-call", "2026-01-06T08:00:00Z", "Ada"),
        _booking_request("follow-up", "2026-01-06T08:30:00Z", "Grace"),
    ]

    def submit(
        client: TestClient,
        request_body: dict[str, str],
    ) -> HttpResponse:
        return client.post("/api/bookings", json=request_body)

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(
            executor.map(submit, clients, requests),
        )

    assert sorted(response.status_code for response in responses) == [201, 409]
    conflict = next(response for response in responses if response.status_code == 409)
    assert conflict.json() == {"code": "SLOT_TAKEN"}

    successful_index = next(
        index for index, response in enumerate(responses) if response.status_code == 201
    )
    successful_response = responses[successful_index]
    successful_request = requests[successful_index]
    upcoming_response = clients[0].get("/api/owner/upcoming-meetings")

    assert upcoming_response.status_code == 200
    upcoming_meetings = upcoming_response.json()
    assert len(upcoming_meetings) == 1
    assert upcoming_meetings[0]["id"] == successful_response.json()["id"]
    assert upcoming_meetings[0]["meetingTypeId"] == successful_request["meetingTypeId"]
    assert upcoming_meetings[0]["guestName"] == successful_request["guestName"]
    assert upcoming_meetings[0]["startsAt"] == successful_request["startsAt"]
    assert upcoming_meetings[0]["endsAt"] == successful_response.json()["endsAt"]


def _create_client(
    clock: Callable[[], datetime] = lambda: datetime(2026, 1, 5, 12, 0, tzinfo=UTC),
) -> TestClient:
    return TestClient(create_app(CalendarStore(_meeting_types()), clock=clock))


def _meeting_types() -> list[MeetingType]:
    return [
        MeetingType(
            id="intro-call",
            title="Знакомство",
            description="Первая встреча",
            duration_minutes=60,
        ),
        MeetingType(
            id="follow-up",
            title="Повторная встреча",
            description="Следующая встреча",
            duration_minutes=30,
        ),
    ]


def _booking_request(
    meeting_type_id: str,
    starts_at: str,
    guest_name: str,
) -> dict[str, str]:
    return {
        "meetingTypeId": meeting_type_id,
        "startsAt": starts_at,
        "guestName": guest_name,
    }
