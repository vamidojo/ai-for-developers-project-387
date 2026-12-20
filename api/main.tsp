import "@typespec/http";
import "@typespec/openapi";

using TypeSpec.Http;
using TypeSpec.OpenAPI;

@service(#{ title: "Календарь звонков" })
@server("/api", "Префикс API: совпадает с прокси Vite и маршрутами бекенда")
namespace CallCalendar;

model HealthStatus {
  status: "ok";
}

model MeetingType {
  @minLength(1)
  @maxLength(64)
  @pattern("^[a-z0-9]+(?:-[a-z0-9]+)*$")
  id: string;

  @minLength(1)
  @maxLength(120)
  @pattern(".*\\S.*")
  title: string;

  @minLength(1)
  @maxLength(1000)
  @pattern(".*\\S.*")
  description: string;

  @minValue(1)
  @maxValue(480)
  durationMinutes: int32;
}

enum ApiErrorCode {
  MALFORMED_JSON,
  VALIDATION_FAILED,
  MEETING_TYPE_ID_TAKEN,
  MEETING_TYPE_NOT_FOUND,
  OUTSIDE_BOOKING_WINDOW,
  INVALID_SLOT,
  SLOT_TAKEN,
  INTERNAL_ERROR,
}

enum FieldErrorCode {
  REQUIRED,
  INVALID_FORMAT,
  OUT_OF_RANGE,
  ALREADY_EXISTS,
}

model FieldError {
  field: string;
  code: FieldErrorCode;
}

model ApiError {
  code: ApiErrorCode;
  fieldErrors?: FieldError[];
}

model AvailabilitySlot {
  @doc("Начало интервала в UTC.")
  startsAt: utcDateTime;

  @doc("Конец интервала в UTC.")
  endsAt: utcDateTime;
}

model AvailabilityDay {
  @doc("Локальная календарная дата в Europe/Berlin.")
  date: plainDate;

  @doc("Свободные интервалы на эту дату.")
  slots: AvailabilitySlot[];
}

model Availability {
  @doc("Идентификатор выбранного типа встречи.")
  meetingTypeId: string;

  @pattern("^Europe/Berlin$")
  @doc("Часовой пояс календаря.")
  timeZone: string;

  @doc("Даты окна бронирования в порядке возрастания.")
  days: AvailabilityDay[];
}

model BookingRequest {
  @doc("ID выбранного типа встречи.")
  @minLength(1)
  @maxLength(64)
  @pattern("^[a-z0-9]+(?:-[a-z0-9]+)*$")
  meetingTypeId: string;

  @doc("Начало выбранного слота в UTC с точностью до секунды.")
  @format("date-time")
  @pattern("^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
  startsAt: string;

  @doc("Имя гостя после очистки должно содержать от 1 до 120 символов.")
  @minLength(1)
  @maxLength(120)
  @pattern(".*\\S.*")
  guestName: string;

  @doc("Необязательная публичная заметка, не более 500 символов после обрезки пробелов.")
  @pattern("^[\\u0009-\\u000d\\u0020\\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff]*(?:[^\\u0009-\\u000d\\u0020\\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff](?:[\\s\\S]{0,498}[^\\u0009-\\u000d\\u0020\\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff])?)?[\\u0009-\\u000d\\u0020\\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff]*$")
  note?: string;
}

model BookingConfirmation {
  @doc("UUID v4 созданной записи.")
  @format("uuid")
  id: string;

  @doc("ID типа встречи.")
  meetingTypeId: string;

  @doc("Название типа встречи.")
  meetingTypeTitle: string;

  @doc("Начало записи в UTC.")
  startsAt: utcDateTime;

  @doc("Конец записи в UTC.")
  endsAt: utcDateTime;
}

model UpcomingMeeting {
  @doc("UUID v4 бронирования.")
  @format("uuid")
  id: string;

  @doc("ID типа встречи.")
  meetingTypeId: string;

  @doc("Название типа встречи.")
  meetingTypeTitle: string;

  @doc("Имя гостя после очистки.")
  @minLength(1)
  @maxLength(120)
  @pattern(".*\\S.*")
  guestName: string;

  @doc("Начало встречи в UTC.")
  startsAt: utcDateTime;

  @doc("Конец встречи в UTC.")
  endsAt: utcDateTime;

  @doc("Публичная заметка после обрезки пробелов; отсутствует, если она пуста.")
  @minLength(1)
  @maxLength(500)
  note?: string;
}

@doc("Проверка того, что приложение поднято и отвечает.")
@route("/health")
@get
@operationId("getHealth")
op getHealth(): HealthStatus;

@doc("Список типов встреч в порядке создания.")
@route("/meeting-types")
@get
@operationId("getMeetingTypes")
op getMeetingTypes(): {
  @statusCode statusCode: 200;
  @header("Cache-Control") cacheControl: "no-store";
  @body body: MeetingType[];
} | {
  @statusCode statusCode: 500;
  @header("Cache-Control") cacheControl: "no-store";
  @body body: ApiError;
};

@doc("Создание типа встречи владельцем.")
@route("/meeting-types")
@post
@operationId("createMeetingType")
op createMeetingType(@doc("Поля создаваемого типа встречи.") @body body: MeetingType): {
  @statusCode statusCode: 201;
  @body body: MeetingType;
} | {
  @statusCode statusCode: 400;
  @body body: ApiError;
} | {
  @statusCode statusCode: 409;
  @body body: ApiError;
} | {
  @statusCode statusCode: 422;
  @body body: ApiError;
} | {
  @statusCode statusCode: 500;
  @body body: ApiError;
};

@doc("Доступные даты и слоты для выбранного типа встречи.")
@route("/meeting-types/{meetingTypeId}/slots")
@get
@operationId("getMeetingTypeSlots")
op getMeetingTypeSlots(
  @path
  @doc("Идентификатор типа встречи.")
  @minLength(1)
  @maxLength(64)
  @pattern("^[a-z0-9]+(?:-[a-z0-9]+)*$")
  meetingTypeId: string,
): {
  @statusCode statusCode: 200;
  @header("Cache-Control") cacheControl: "no-store";
  @body body: Availability;
} | {
  @statusCode statusCode: 404;
  @body body: ApiError;
} | {
  @statusCode statusCode: 422;
  @body body: ApiError;
} | {
  @statusCode statusCode: 500;
  @header("Cache-Control") cacheControl: "no-store";
  @body body: ApiError;
};

@doc("Создание записи на выбранный свободный слот.")
@route("/bookings")
@post
@operationId("createBooking")
op createBooking(@doc("Данные выбранного типа, слота и гостя.") @body body: BookingRequest): {
  @statusCode statusCode: 201;
  @body body: BookingConfirmation;
} | {
  @statusCode statusCode: 400;
  @body body: ApiError;
} | {
  @statusCode statusCode: 404;
  @body body: ApiError;
} | {
  @statusCode statusCode: 409;
  @body body: ApiError;
} | {
  @statusCode statusCode: 422;
  @body body: ApiError;
} | {
  @statusCode statusCode: 500;
  @body body: ApiError;
};

@doc("Ближайшие встречи владельца в хронологическом порядке.")
@route("/owner/upcoming-meetings")
@get
@operationId("getOwnerUpcomingMeetings")
op getOwnerUpcomingMeetings(): {
  @statusCode statusCode: 200;
  @header("Cache-Control") cacheControl: "no-store";
  @body body: UpcomingMeeting[];
} | {
  @statusCode statusCode: 500;
  @header("Cache-Control") cacheControl: "no-store";
  @body body: ApiError;
};
