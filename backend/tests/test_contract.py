import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import schemathesis
from fastapi.testclient import TestClient

from backend.api.schemas import MeetingType
from backend.app import create_app
from backend.storage.calendar import CalendarStore

OPENAPI_PATH = Path(__file__).resolve().parents[2] / "api" / "generated" / "openapi.yaml"

schema = schemathesis.openapi.from_path(OPENAPI_PATH)
schema.app = create_app()


@schema.parametrize()
def test_backend_conforms_to_openapi_contract(case: schemathesis.Case[Any]) -> None:
    case.call_and_validate()


@pytest.mark.parametrize(
    ("note", "valid"),
    [
        ("", True),
        ("\ufeff\u00a0" * 600, True),
        ("\ufeff" + "😀" * 500 + "\u00a0", True),
        ("  " + "x" * 501 + "  ", False),
        ("x" + " " * 499 + "y", False),
        ("x\ny", True),
    ],
)
def test_booking_note_contract_counts_after_trimming(note: str, valid: bool) -> None:
    note_schema = schema.raw_schema["components"]["schemas"]["BookingRequest"]["properties"]["note"]
    assert (re.fullmatch(note_schema["pattern"], note) is not None) is valid


def test_read_operations_document_cache_headers_and_internal_errors() -> None:
    paths = schema.raw_schema["paths"]
    for path, method in [
        ("/meeting-types", "get"),
        ("/meeting-types/{meetingTypeId}/slots", "get"),
        ("/owner/upcoming-meetings", "get"),
    ]:
        responses = paths[path][method]["responses"]
        cache_control = responses["200"]["headers"]["Cache-Control"]

        assert cache_control["schema"]["enum"] == ["no-store"]
        internal_error = responses["500"]
        assert internal_error["headers"]["Cache-Control"]["schema"]["enum"] == ["no-store"]
        assert (
            internal_error["content"]["application/json"]["schema"]["$ref"]
            == "#/components/schemas/ApiError"
        )


def test_successful_slots_response_matches_contract_for_known_type() -> None:
    contract = schemathesis.openapi.from_path(OPENAPI_PATH)
    contract.app = create_app(
        CalendarStore(
            [
                MeetingType(
                    id="intro-call",
                    title="Знакомство",
                    description="Первая встреча",
                    duration_minutes=30,
                )
            ]
        ),
        clock=lambda: datetime(2026, 1, 5, 12, 0, tzinfo=UTC),
    )
    operation = contract["/meeting-types/{meetingTypeId}/slots"]["GET"]
    case = operation.Case(path_parameters={"meetingTypeId": "intro-call"})

    response = case.call_and_validate()

    assert response.status_code == 200
    assert response.headers["cache-control"] == ["no-store"]


@pytest.mark.parametrize(
    ("path", "store_method"),
    [
        ("/api/meeting-types", "list_meeting_types"),
        ("/api/meeting-types/intro-call/slots", "get"),
        ("/api/owner/upcoming-meetings", "list_bookings"),
    ],
)
def test_read_operations_return_documented_internal_error(
    path: str,
    store_method: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_read(*args: object, **kwargs: object) -> None:
        raise RuntimeError("storage details must not leak")

    monkeypatch.setattr(CalendarStore, store_method, fail_read)
    response = TestClient(create_app(CalendarStore()), raise_server_exceptions=False).get(path)

    assert response.status_code == 500
    assert response.json() == {"code": "INTERNAL_ERROR"}
    assert response.headers["cache-control"] == "no-store"
