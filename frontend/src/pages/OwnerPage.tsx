import { Button, Text, Title } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'

import { api } from '../api/client'
import { getApiError } from '../api/errors'
import { formatBerlinDateTime, formatSlot } from '../utils/calendar'

function OwnerPage() {
  const [id, setId] = useState('')
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [durationMinutes, setDurationMinutes] = useState('')
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [created, setCreated] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const {
    data: upcomingMeetings = [],
    isError: isUpcomingMeetingsError,
    isFetching: isUpcomingMeetingsFetching,
    isPending: isUpcomingMeetingsPending,
    refetch: refetchUpcomingMeetings,
  } = useQuery({
    queryKey: ['ownerUpcomingMeetings'],
    queryFn: () => api.getOwnerUpcomingMeetings(),
    retry: false,
  })

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const cleanTitle = title.trim()
    const cleanDescription = description.trim()
    const duration = Number(durationMinutes)

    if (
      cleanTitle.length < 1 ||
      cleanTitle.length > 120 ||
      cleanDescription.length < 1 ||
      cleanDescription.length > 1000 ||
      !Number.isInteger(duration) ||
      duration < 1 ||
      duration > 480
    ) {
      setCreated(false)
      setErrorMessage(
        'Название, описание или длительность не соответствуют ограничениям.',
      )
      return
    }

    setErrorMessage(null)
    setCreated(false)
    setIsSubmitting(true)

    try {
      await api.createMeetingType({
        meetingType: {
          id,
          title: cleanTitle,
          description: cleanDescription,
          durationMinutes: duration,
        },
      })
      setId('')
      setTitle('')
      setDescription('')
      setDurationMinutes('')
      setCreated(true)
    } catch (error) {
      const apiError = await getApiError(error)

      setErrorMessage(
        apiError?.code === 'MEETING_TYPE_ID_TAKEN'
          ? 'Этот ID уже занят.'
          : apiError?.code === 'VALIDATION_FAILED'
            ? 'Проверьте значения полей и попробуйте снова.'
            : 'Не удалось создать тип встречи. Проверьте соединение и попробуйте снова.',
      )
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <>
      <Title order={1}>Панель владельца</Title>
      <section aria-labelledby="upcoming-meetings-title">
        <Title id="upcoming-meetings-title" order={2} mt="md">
          Ближайшие встречи
        </Title>
        <Button
          mt="md"
          disabled={isUpcomingMeetingsFetching}
          onClick={() => void refetchUpcomingMeetings()}
        >
          Обновить встречи
        </Button>
        {isUpcomingMeetingsPending && (
          <Text mt="md" role="status">
            Загружаем ближайшие встречи…
          </Text>
        )}
        {!isUpcomingMeetingsPending && isUpcomingMeetingsFetching && (
          <Text mt="md" role="status">
            Обновляем встречи…
          </Text>
        )}
        {isUpcomingMeetingsError && (
          <>
            <Text mt="md" role="alert">
              Не удалось загрузить ближайшие встречи.
            </Text>
            <Button
              mt="md"
              disabled={isUpcomingMeetingsFetching}
              onClick={() => void refetchUpcomingMeetings()}
            >
              Повторить загрузку встреч
            </Button>
          </>
        )}
        {!isUpcomingMeetingsPending &&
          !isUpcomingMeetingsError &&
          upcomingMeetings.length === 0 && (
            <Text mt="md">Ближайших встреч пока нет.</Text>
          )}
        {!isUpcomingMeetingsPending && upcomingMeetings.length > 0 && (
          <ul aria-label="Ближайшие встречи">
            {upcomingMeetings.map((meeting) => (
              <li key={meeting.id}>
                <Text>{meeting.meetingTypeTitle}</Text>
                <Text>{meeting.guestName}</Text>
                {meeting.note && <Text>Заметка: {meeting.note}</Text>}
                <time dateTime={meeting.startsAt}>
                  {formatBerlinDateTime(meeting.startsAt)}
                </time>
                <Text>{formatSlot(meeting)} (время Берлина)</Text>
              </li>
            ))}
          </ul>
        )}
      </section>
      <Title order={2} mt="md">
        Новый тип встречи
      </Title>
      <form onSubmit={handleSubmit}>
        <label htmlFor="meeting-type-id">ID</label>
        <input
          id="meeting-type-id"
          name="id"
          required
          minLength={1}
          maxLength={64}
          pattern="[a-z0-9]+(?:-[a-z0-9]+)*"
          value={id}
          onChange={(event) => setId(event.currentTarget.value)}
        />
        <label htmlFor="meeting-type-title">Название</label>
        <input
          id="meeting-type-title"
          name="title"
          required
          value={title}
          onChange={(event) => setTitle(event.currentTarget.value)}
        />
        <label htmlFor="meeting-type-description">Описание</label>
        <textarea
          id="meeting-type-description"
          name="description"
          required
          value={description}
          onChange={(event) => setDescription(event.currentTarget.value)}
        />
        <label htmlFor="meeting-type-duration">Длительность, минут</label>
        <input
          id="meeting-type-duration"
          name="durationMinutes"
          type="number"
          required
          min={1}
          max={480}
          step={1}
          value={durationMinutes}
          onChange={(event) => setDurationMinutes(event.currentTarget.value)}
        />
        <Button mt="md" type="submit" disabled={isSubmitting}>
          Создать тип встречи
        </Button>
      </form>
      {errorMessage && (
        <Text mt="md" role="alert">
          {errorMessage}
        </Text>
      )}
      {created && (
        <Text mt="md" role="status">
          Тип встречи создан.
        </Text>
      )}
    </>
  )
}

export default OwnerPage
