from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from backend.api.schemas import MeetingType
from backend.app import create_app
from backend.storage.calendar import CalendarStore


def test_availability_returns_14_ordered_berlin_dates_from_tomorrow() -> None:
    now = datetime(2026, 3, 28, 22, 30, tzinfo=UTC)
    store = CalendarStore(
        [
            MeetingType(
                id="intro-call",
                title="Знакомство",
                description="Первая встреча",
                duration_minutes=20,
            ),
        ]
    )
    client = TestClient(create_app(store, clock=lambda: now))

    response = client.get("/api/meeting-types/intro-call/slots")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["meetingTypeId"] == "intro-call"
    assert body["timeZone"] == "Europe/Berlin"
    assert [day["date"] for day in body["days"]] == [
        "2026-03-29",
        "2026-03-30",
        "2026-03-31",
        "2026-04-01",
        "2026-04-02",
        "2026-04-03",
        "2026-04-04",
        "2026-04-05",
        "2026-04-06",
        "2026-04-07",
        "2026-04-08",
        "2026-04-09",
        "2026-04-10",
        "2026-04-11",
    ]
    assert body["days"][0]["slots"] == []
    assert body["days"][6]["slots"] == []
    assert body["days"][7]["slots"] == []
    assert body["days"][1]["slots"][0]["startsAt"] == "2026-03-30T07:00:00Z"


@pytest.mark.parametrize(
    ("now", "expected_first_date"),
    [
        (datetime(2026, 1, 1, 22, 59, 59, tzinfo=UTC), "2026-01-02"),
        (datetime(2026, 1, 1, 23, 0, tzinfo=UTC), "2026-01-03"),
    ],
)
def test_availability_window_rolls_over_at_berlin_midnight(
    now: datetime,
    expected_first_date: str,
) -> None:
    client = _create_client(now)

    response = client.get("/api/meeting-types/intro-call/slots")

    assert response.status_code == 200
    assert response.json()["days"][0]["date"] == expected_first_date


def test_twenty_minute_slots_fit_workday_and_use_utc() -> None:
    now = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)
    client = _create_client(now)

    response = client.get("/api/meeting-types/intro-call/slots")

    tuesday = response.json()["days"][0]
    starts = [slot["startsAt"] for slot in tuesday["slots"]]
    assert tuesday["date"] == "2026-01-06"
    assert len(starts) == 31
    assert starts[0] == "2026-01-06T08:00:00Z"
    assert starts[-1] == "2026-01-06T15:30:00Z"
    assert tuesday["slots"][-1]["endsAt"] == "2026-01-06T15:50:00Z"
    assert "2026-01-06T15:45:00Z" not in starts


def test_autumn_dst_keeps_nine_am_berlin_start() -> None:
    now = datetime(2026, 10, 24, 22, 30, tzinfo=UTC)
    client = _create_client(now)

    response = client.get("/api/meeting-types/intro-call/slots")

    monday = response.json()["days"][0]
    assert monday["date"] == "2026-10-26"
    assert monday["slots"][0]["startsAt"] == "2026-10-26T08:00:00Z"


def test_eight_hour_meeting_has_one_exact_fit_per_weekday() -> None:
    now = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)
    client = _create_client(now, duration_minutes=480)

    response = client.get("/api/meeting-types/intro-call/slots")

    tuesday = response.json()["days"][0]
    assert tuesday["slots"] == [
        {
            "startsAt": "2026-01-06T08:00:00Z",
            "endsAt": "2026-01-06T16:00:00Z",
        }
    ]


def test_invalid_meeting_type_id_returns_422() -> None:
    response = _create_client(datetime(2026, 1, 1, tzinfo=UTC)).get(
        "/api/meeting-types/Invalid-ID/slots"
    )

    assert response.status_code == 422
    assert response.json() == {
        "code": "VALIDATION_FAILED",
        "fieldErrors": [{"field": "meetingTypeId", "code": "INVALID_FORMAT"}],
    }


def test_unknown_meeting_type_id_returns_404() -> None:
    response = _create_client(datetime(2026, 1, 1, tzinfo=UTC)).get(
        "/api/meeting-types/unknown/slots"
    )

    assert response.status_code == 404
    assert response.json() == {"code": "MEETING_TYPE_NOT_FOUND"}


def _create_client(now: datetime, duration_minutes: int = 20) -> TestClient:
    meeting_type = MeetingType(
        id="intro-call",
        title="Знакомство",
        description="Первая встреча",
        duration_minutes=duration_minutes,
    )
    return TestClient(create_app(CalendarStore([meeting_type]), clock=lambda: now))
