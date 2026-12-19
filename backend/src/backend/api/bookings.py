from collections.abc import Callable
from datetime import datetime
from typing import cast

from fastapi import APIRouter, Request

from backend.api.errors import ApiError
from backend.api.schemas import BookingConfirmation, BookingRequest
from backend.application.bookings import BookingRuleError, create_booking
from backend.storage.calendar import CalendarStore

router = APIRouter()


@router.post("/bookings", response_model=BookingConfirmation, status_code=201)
def create_booking_endpoint(
    body: BookingRequest,
    request: Request,
) -> BookingConfirmation:
    store = cast(CalendarStore, request.app.state.calendar_store)
    clock = cast(Callable[[], datetime], request.app.state.clock)
    try:
        return create_booking(store, body, clock)
    except BookingRuleError as error:
        raise ApiError(error.status_code, error.code) from error
