import pytest
from fastapi.testclient import TestClient

from backend.api.schemas import MeetingType
from backend.app import create_app
from backend.storage.calendar import CalendarStore


def test_meeting_type_catalog_is_empty_and_not_cached() -> None:
    client = TestClient(create_app())

    response = client.get("/api/meeting-types")

    assert response.status_code == 200
    assert response.json() == []
    assert response.headers["cache-control"] == "no-store"


def test_meeting_type_catalog_preserves_order_and_is_isolated() -> None:
    meeting_types = [
        MeetingType(
            id="consultation",
            title="Консультация",
            description="Обсуждение задачи",
            duration_minutes=30,
        ),
        MeetingType(
            id="planning",
            title="Планирование",
            description="Планирование проекта",
            duration_minutes=60,
        ),
    ]
    client = TestClient(create_app(CalendarStore(meeting_types)))
    isolated_client = TestClient(create_app())

    response = client.get("/api/meeting-types")

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": "consultation",
            "title": "Консультация",
            "description": "Обсуждение задачи",
            "durationMinutes": 30,
        },
        {
            "id": "planning",
            "title": "Планирование",
            "description": "Планирование проекта",
            "durationMinutes": 60,
        },
    ]
    assert isolated_client.get("/api/meeting-types").json() == []


def test_meeting_type_creation_trims_text_and_adds_to_catalog() -> None:
    client = TestClient(create_app())
    request_body = {
        "id": "intro-call",
        "title": "  Знакомство  ",
        "description": "  Первая встреча  ",
        "durationMinutes": 45,
    }

    response = client.post("/api/meeting-types", json=request_body)

    expected_meeting_type = {
        "id": "intro-call",
        "title": "Знакомство",
        "description": "Первая встреча",
        "durationMinutes": 45,
    }
    assert response.status_code == 201
    assert response.json() == expected_meeting_type
    assert client.get("/api/meeting-types").json() == [expected_meeting_type]


@pytest.mark.parametrize(
    ("field", "text"),
    [
        ("title", "x" * 120),
        ("description", "x" * 1000),
    ],
)
def test_meeting_type_length_limits_apply_after_trimming(field: str, text: str) -> None:
    request_body = {
        "id": "intro-call",
        "title": "Знакомство",
        "description": "Первая встреча",
        "durationMinutes": 30,
    }
    request_body[field] = f"  {text}  "

    response = TestClient(create_app()).post("/api/meeting-types", json=request_body)

    assert response.status_code == 201
    assert response.json()[field] == text


def test_created_meeting_types_are_listed_in_creation_order() -> None:
    client = TestClient(create_app())
    for meeting_type in [
        {
            "id": "first-call",
            "title": "Первая встреча",
            "description": "Описание первой встречи",
            "durationMinutes": 30,
        },
        {
            "id": "second-call",
            "title": "Вторая встреча",
            "description": "Описание второй встречи",
            "durationMinutes": 45,
        },
    ]:
        response = client.post("/api/meeting-types", json=meeting_type)
        assert response.status_code == 201

    assert [meeting_type["id"] for meeting_type in client.get("/api/meeting-types").json()] == [
        "first-call",
        "second-call",
    ]


def test_duplicate_meeting_type_id_returns_conflict_without_overwriting() -> None:
    client = TestClient(create_app())
    original = {
        "id": "intro-call",
        "title": "Знакомство",
        "description": "Первая встреча",
        "durationMinutes": 30,
    }
    client.post("/api/meeting-types", json=original)

    response = client.post(
        "/api/meeting-types",
        json={**original, "title": "Другое название"},
    )

    assert response.status_code == 409
    assert response.json() == {
        "code": "MEETING_TYPE_ID_TAKEN",
        "fieldErrors": [{"field": "id", "code": "ALREADY_EXISTS"}],
    }
    assert client.get("/api/meeting-types").json() == [original]


@pytest.mark.parametrize(
    ("request_body", "field", "field_error_code"),
    [
        (
            {
                "id": "Invalid ID",
                "title": "Знакомство",
                "description": "Первая встреча",
                "durationMinutes": 30,
            },
            "id",
            "INVALID_FORMAT",
        ),
        (
            {
                "id": "intro-call",
                "title": "   ",
                "description": "Первая встреча",
                "durationMinutes": 30,
            },
            "title",
            "INVALID_FORMAT",
        ),
        (
            {
                "id": "intro-call",
                "title": "Знакомство",
                "description": "Первая встреча",
                "durationMinutes": 0,
            },
            "durationMinutes",
            "OUT_OF_RANGE",
        ),
        (
            {
                "id": "intro-call",
                "title": "Знакомство",
                "description": "Первая встреча",
                "durationMinutes": "30",
            },
            "durationMinutes",
            "INVALID_FORMAT",
        ),
        (
            {
                "id": "intro-call",
                "description": "Первая встреча",
                "durationMinutes": 30,
            },
            "title",
            "REQUIRED",
        ),
    ],
)
def test_invalid_meeting_type_creation_returns_field_errors(
    request_body: dict[str, object],
    field: str,
    field_error_code: str,
) -> None:
    response = TestClient(create_app()).post(
        "/api/meeting-types",
        json=request_body,
    )

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_FAILED"
    assert {"field": field, "code": field_error_code} in response.json()["fieldErrors"]


@pytest.mark.parametrize("body", ['{"id":', "�", b"\xff"])
def test_malformed_meeting_type_json_returns_bad_request(body: str | bytes) -> None:
    response = TestClient(create_app()).post(
        "/api/meeting-types",
        content=body,
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 400
    assert response.json() == {"code": "MALFORMED_JSON"}


def test_unexpected_error_does_not_leak_details(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_creation(self: CalendarStore, meeting_type: MeetingType) -> MeetingType:
        raise RuntimeError("sensitive internal details")

    monkeypatch.setattr(CalendarStore, "create", fail_creation)
    client = TestClient(create_app(), raise_server_exceptions=False)

    response = client.post(
        "/api/meeting-types",
        json={
            "id": "intro-call",
            "title": "Знакомство",
            "description": "Первая встреча",
            "durationMinutes": 30,
        },
    )

    assert response.status_code == 500
    assert response.json() == {"code": "INTERNAL_ERROR"}
    assert "sensitive internal details" not in response.text
