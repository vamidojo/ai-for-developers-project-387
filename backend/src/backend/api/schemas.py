import re
from datetime import date as CalendarDate
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator

ECMASCRIPT_TRIM_CHARACTERS = (
    "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005"
    "\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
)
UTC_DATE_TIME_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


class HealthStatus(BaseModel):
    status: Literal["ok"]


class MeetingType(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
    )
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=1000)
    duration_minutes: int = Field(alias="durationMinutes", ge=1, le=480, strict=True)

    @field_validator("title", "description", mode="before")
    @classmethod
    def require_non_whitespace_text(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip(ECMASCRIPT_TRIM_CHARACTERS)
            if not value:
                raise ValueError("Text must contain a non-whitespace character")
        return value


class AvailabilitySlot(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    starts_at: datetime = Field(alias="startsAt")
    ends_at: datetime = Field(alias="endsAt")

    @field_validator("starts_at", "ends_at")
    @classmethod
    def require_utc(cls, value: datetime) -> datetime:
        offset = value.utcoffset()
        if offset is None or offset.total_seconds() != 0:
            raise ValueError("Availability timestamps must be in UTC")
        return value

    @field_validator("starts_at", "ends_at")
    @classmethod
    def require_whole_seconds(cls, value: datetime) -> datetime:
        if value.microsecond != 0:
            raise ValueError("Availability timestamps must have whole-second precision")
        return value

    @field_serializer("starts_at", "ends_at")
    def serialize_utc_as_z(self, value: datetime) -> str:
        return value.isoformat(timespec="seconds").replace("+00:00", "Z")


class AvailabilityDay(BaseModel):
    date: CalendarDate
    slots: list[AvailabilitySlot]


class Availability(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    meeting_type_id: str = Field(alias="meetingTypeId")
    time_zone: Literal["Europe/Berlin"] = Field(alias="timeZone")
    days: list[AvailabilityDay]


class BookingRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    meeting_type_id: str = Field(
        alias="meetingTypeId",
        min_length=1,
        max_length=64,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
    )
    starts_at: datetime = Field(alias="startsAt")
    guest_name: str = Field(alias="guestName", min_length=1, max_length=120)
    note: str = Field(default="", max_length=500)

    @field_validator("starts_at", mode="before")
    @classmethod
    def require_utc_timestamp_format(cls, value: object) -> object:
        if not isinstance(value, str) or not UTC_DATE_TIME_PATTERN.fullmatch(value):
            raise ValueError("Timestamp must be UTC RFC 3339 with whole seconds")
        return value

    @field_validator("starts_at")
    @classmethod
    def require_utc_timestamp(cls, value: datetime) -> datetime:
        offset = value.utcoffset()
        if offset is None or offset.total_seconds() != 0 or value.microsecond != 0:
            raise ValueError("Timestamp must be UTC RFC 3339 with whole seconds")
        return value

    @field_validator("guest_name", mode="before")
    @classmethod
    def strip_guest_name(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip(ECMASCRIPT_TRIM_CHARACTERS)
        return value

    @field_validator("note", mode="before")
    @classmethod
    def strip_note(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip(ECMASCRIPT_TRIM_CHARACTERS)
        return value


class BookingConfirmation(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    meeting_type_id: str = Field(alias="meetingTypeId")
    meeting_type_title: str = Field(alias="meetingTypeTitle")
    starts_at: datetime = Field(alias="startsAt")
    ends_at: datetime = Field(alias="endsAt")

    @field_validator("starts_at", "ends_at")
    @classmethod
    def require_utc(cls, value: datetime) -> datetime:
        offset = value.utcoffset()
        if offset is None or offset.total_seconds() != 0:
            raise ValueError("Booking timestamps must be in UTC")
        return value

    @field_serializer("starts_at", "ends_at")
    def serialize_utc_as_z(self, value: datetime) -> str:
        return value.isoformat(timespec="seconds").replace("+00:00", "Z")


class UpcomingMeeting(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    meeting_type_id: str = Field(alias="meetingTypeId")
    meeting_type_title: str = Field(alias="meetingTypeTitle")
    guest_name: str = Field(alias="guestName")
    starts_at: datetime = Field(alias="startsAt")
    ends_at: datetime = Field(alias="endsAt")
    note: str | None = None

    @field_validator("starts_at", "ends_at")
    @classmethod
    def require_utc(cls, value: datetime) -> datetime:
        offset = value.utcoffset()
        if offset is None or offset.total_seconds() != 0:
            raise ValueError("Upcoming meeting timestamps must be in UTC")
        return value

    @field_serializer("starts_at", "ends_at")
    def serialize_utc_as_z(self, value: datetime) -> str:
        return value.isoformat(timespec="seconds").replace("+00:00", "Z")
