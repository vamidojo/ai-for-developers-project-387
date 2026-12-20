from collections.abc import Callable
from datetime import datetime
from typing import cast

from fastapi import APIRouter, Request, Response

from backend.api.schemas import UpcomingMeeting
from backend.application.upcoming_meetings import get_upcoming_meetings
from backend.storage.calendar import CalendarStore

router = APIRouter()


@router.get(
    "/owner/upcoming-meetings",
    response_model=list[UpcomingMeeting],
    response_model_exclude_none=True,
)
def get_owner_upcoming_meetings(
    request: Request,
    response: Response,
) -> list[UpcomingMeeting]:
    response.headers["Cache-Control"] = "no-store"
    store = cast(CalendarStore, request.app.state.calendar_store)
    clock = cast(Callable[[], datetime], request.app.state.clock)
    return get_upcoming_meetings(store, clock)
