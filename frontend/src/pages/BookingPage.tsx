import { Anchor, Button, Text, Title } from '@mantine/core'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type FormEvent } from 'react'

import { api } from '../api/client'
import { getApiError } from '../api/errors'
import type { AvailabilitySlot, BookingConfirmation } from '../api/generated'
import {
  formatBerlinDateTime,
  formatCalendarDate,
  formatSlot,
} from '../utils/calendar'

function BookingPage() {
  const [selectedMeetingTypeId, setSelectedMeetingTypeId] = useState<
    string | null
  >(null)
  const [selectedDate, setSelectedDate] = useState<string | null>(null)
  const [selectedSlot, setSelectedSlot] = useState<AvailabilitySlot | null>(
    null,
  )
  const [guestName, setGuestName] = useState('')
  const [note, setNote] = useState('')
  const [bookingError, setBookingError] = useState<string | null>(null)
  const [bookingConfirmation, setBookingConfirmation] =
    useState<BookingConfirmation | null>(null)
  const [isBooking, setIsBooking] = useState(false)
  const [needsAvailabilityRefresh, setNeedsAvailabilityRefresh] =
    useState(false)
  const bookingInFlight = useRef(false)
  const queryClient = useQueryClient()
  const {
    data: meetingTypes = [],
    isError,
    isFetching,
    isPending,
    refetch,
  } = useQuery({
    queryKey: ['meetingTypes'],
    queryFn: () => api.getMeetingTypes(),
    retry: false,
  })
  const {
    data: availability,
    isError: isAvailabilityError,
    isFetching: isAvailabilityFetching,
    isPending: isAvailabilityPending,
    refetch: refetchAvailability,
  } = useQuery({
    queryKey: ['availability', selectedMeetingTypeId],
    queryFn: () =>
      api.getMeetingTypeSlots({
        meetingTypeId: selectedMeetingTypeId ?? '',
      }),
    enabled: selectedMeetingTypeId !== null,
    retry: false,
  })
  const selectedDay = availability?.days.find(
    (day) => day.date === selectedDate,
  )
  const hasAvailableSlots =
    availability?.days.some((day) => day.slots.length > 0) ?? false

  const submitBooking = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const cleanGuestName = guestName.trim()
    const cleanNote = note.trim()
    if (cleanGuestName.length < 1 || cleanGuestName.length > 120) {
      setBookingError('Введите имя гостя длиной от 1 до 120 символов.')
      return
    }
    if (Array.from(cleanNote).length > 500) {
      setBookingError('Заметка должна содержать не более 500 символов.')
      return
    }
    if (selectedMeetingTypeId === null || selectedSlot === null) {
      return
    }
    if (bookingInFlight.current) {
      return
    }

    bookingInFlight.current = true
    setBookingError(null)
    setNeedsAvailabilityRefresh(false)
    setIsBooking(true)

    try {
      const confirmation = await api.createBooking({
        bookingRequest: {
          meetingTypeId: selectedMeetingTypeId,
          startsAt: selectedSlot.startsAt,
          guestName: cleanGuestName,
          ...(cleanNote ? { note: cleanNote } : {}),
        },
      })
      setBookingConfirmation(confirmation)
      setSelectedSlot(null)
      await queryClient.invalidateQueries({ queryKey: ['availability'] })
    } catch (error) {
      const apiError = await getApiError(error)
      if (
        apiError?.code === 'SLOT_TAKEN' ||
        apiError?.code === 'OUTSIDE_BOOKING_WINDOW' ||
        apiError?.code === 'INVALID_SLOT'
      ) {
        setSelectedSlot(null)
        setBookingError(
          apiError.code === 'SLOT_TAKEN'
            ? 'Этот слот уже занят. Выберите другое время'
            : apiError.code === 'OUTSIDE_BOOKING_WINDOW'
              ? 'Дата выпала из окна бронирования. Выберите другую дату.'
              : 'Выбранное время недоступно. Выберите другое.',
        )
        const refreshedAvailability = await refetchAvailability()
        const refreshedSelectedDate = refreshedAvailability.data?.days.find(
          (day) => day.date === selectedDate,
        )
        if (
          selectedDate !== null &&
          (!refreshedSelectedDate || refreshedSelectedDate.slots.length === 0)
        ) {
          setSelectedDate(null)
        }
      } else if (apiError?.code === 'MEETING_TYPE_NOT_FOUND') {
        setSelectedMeetingTypeId(null)
        setSelectedDate(null)
        setSelectedSlot(null)
        setBookingError('Тип встречи больше недоступен. Выберите другой тип.')
        await queryClient.invalidateQueries({ queryKey: ['meetingTypes'] })
      } else if (apiError?.code === 'VALIDATION_FAILED') {
        setBookingError(
          apiError.fieldErrors?.some((error) => error.field === 'note')
            ? 'Проверьте заметку: не более 500 символов.'
            : 'Проверьте имя гостя и попробуйте снова.',
        )
      } else {
        setBookingError(
          'Не удалось подтвердить запись; результат неизвестен. Обновите календарь перед новой попыткой.',
        )
        setNeedsAvailabilityRefresh(true)
      }
    } finally {
      bookingInFlight.current = false
      setIsBooking(false)
    }
  }

  return (
    <>
      <Title order={1}>Запись на встречу</Title>
      {(isPending || isFetching) && (
        <Text mt="md" role="status">
          Загружаем типы встреч…
        </Text>
      )}
      {!isPending && !isFetching && isError && (
        <>
          <Text mt="md" role="alert">
            Не удалось загрузить список встреч.
          </Text>
          <Button mt="md" onClick={() => void refetch()}>
            Повторить
          </Button>
        </>
      )}
      {!isPending &&
        !isFetching &&
        !isError &&
        (meetingTypes.length === 0 ? (
          <Text mt="md">Пока нет доступных встреч.</Text>
        ) : (
          <ul>
            {meetingTypes.map((meetingType) => (
              <li key={meetingType.id}>
                <Button
                  aria-pressed={selectedMeetingTypeId === meetingType.id}
                  disabled={isBooking}
                  type="button"
                  variant={
                    selectedMeetingTypeId === meetingType.id
                      ? 'filled'
                      : 'default'
                  }
                  onClick={() => {
                    setSelectedMeetingTypeId(meetingType.id)
                    setSelectedDate(null)
                    setSelectedSlot(null)
                    setBookingError(null)
                    setBookingConfirmation(null)
                  }}
                >
                  {meetingType.title}
                </Button>
                <Text>{meetingType.description}</Text>
                <Text>{meetingType.durationMinutes} мин.</Text>
              </li>
            ))}
          </ul>
        ))}
      {selectedMeetingTypeId !== null &&
        (isAvailabilityPending || isAvailabilityFetching) && (
          <Text mt="md" role="status">
            Загружаем свободные даты…
          </Text>
        )}
      {selectedMeetingTypeId !== null &&
        !isAvailabilityPending &&
        !isAvailabilityFetching &&
        isAvailabilityError && (
          <>
            <Text mt="md" role="alert">
              Не удалось загрузить свободные даты.
            </Text>
            <Button mt="md" onClick={() => void refetchAvailability()}>
              Повторить загрузку слотов
            </Button>
          </>
        )}
      {availability && !isAvailabilityFetching && !isAvailabilityError && (
        <section aria-label="Доступные даты и слоты">
          <Text mt="md">Часовой пояс: время Берлина</Text>
          {!hasAvailableSlots && (
            <Text mt="md">В ближайшие 14 дней нет свободных слотов.</Text>
          )}
          <ul aria-label="Доступные даты">
            {availability.days.map((day) => {
              const dateKey = day.date
              return (
                <li key={dateKey}>
                  <Button
                    aria-label={dateKey}
                    aria-pressed={selectedDate === dateKey}
                    disabled={isBooking || day.slots.length === 0}
                    type="button"
                    variant={selectedDate === dateKey ? 'filled' : 'default'}
                    onClick={() => {
                      setSelectedDate(dateKey)
                      setSelectedSlot(null)
                      setBookingError(null)
                      setBookingConfirmation(null)
                    }}
                  >
                    {formatCalendarDate(day.date)}
                  </Button>
                </li>
              )
            })}
          </ul>
          {selectedDate !== null && selectedDay?.slots.length === 0 && (
            <Text mt="md">Нет свободных слотов на эту дату.</Text>
          )}
          {selectedDay && selectedDay.slots.length > 0 && (
            <ul aria-label="Свободные слоты">
              {selectedDay.slots.map((slot) => (
                <li key={slot.startsAt}>
                  <Button
                    aria-pressed={selectedSlot?.startsAt === slot.startsAt}
                    disabled={isBooking}
                    type="button"
                    variant={
                      selectedSlot?.startsAt === slot.startsAt
                        ? 'filled'
                        : 'default'
                    }
                    onClick={() => {
                      setSelectedSlot(slot)
                      setBookingError(null)
                      setBookingConfirmation(null)
                    }}
                  >
                    {formatSlot(slot)}
                  </Button>
                </li>
              ))}
            </ul>
          )}
          {selectedSlot && (
            <>
              <Text mt="md" role="status">
                Выбран слот: {formatSlot(selectedSlot)} (время Берлина)
              </Text>
              <form aria-label="Подтверждение записи" onSubmit={submitBooking}>
                <label htmlFor="guest-name">Имя</label>
                <input
                  id="guest-name"
                  name="guestName"
                  required
                  value={guestName}
                  disabled={isBooking}
                  onChange={(event) => setGuestName(event.currentTarget.value)}
                />
                <label htmlFor="booking-note">Заметка</label>
                <textarea
                  id="booking-note"
                  name="note"
                  aria-describedby="booking-note-help"
                  value={note}
                  disabled={isBooking}
                  onChange={(event) => setNote(event.currentTarget.value)}
                />
                <Text id="booking-note-help">
                  Заметка публична, не указывайте конфиденциальные данные. Не
                  более 500 символов после обрезки пробелов.
                </Text>
                <Button mt="md" type="submit" disabled={isBooking}>
                  {isBooking ? 'Отправляем…' : 'Подтвердить запись'}
                </Button>
              </form>
            </>
          )}
        </section>
      )}
      {bookingError && (
        <Text mt="md" role="alert">
          {bookingError}
        </Text>
      )}
      {needsAvailabilityRefresh && selectedMeetingTypeId !== null && (
        <Button
          mt="md"
          onClick={() => {
            setNeedsAvailabilityRefresh(false)
            void refetchAvailability()
          }}
        >
          Обновить свободные даты
        </Button>
      )}
      {bookingConfirmation && (
        <section aria-label="Подтверждение записи">
          <Text mt="md" role="status">
            Вы записаны на встречу
          </Text>
          <Text>{bookingConfirmation.meetingTypeTitle}</Text>
          <Text>
            {formatBerlinDateTime(bookingConfirmation.startsAt)} —{' '}
            {formatSlot(bookingConfirmation)} (время Берлина)
          </Text>
          <Anchor href="/">На главную</Anchor>
        </section>
      )}
    </>
  )
}

export default BookingPage
