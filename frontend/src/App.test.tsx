import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import App from './App'

const fetchMock = vi.fn<typeof fetch>()

beforeEach(() => {
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  vi.unstubAllGlobals()
  window.history.replaceState({}, '', '/')
})

test('отображает главную страницу без запроса к backend', () => {
  render(<App />)

  expect(
    screen.getByRole('heading', { level: 1, name: 'Календарь звонков' }),
  ).toBeInTheDocument()
  expect(
    screen.getByText('Сервис помогает записаться на встречу без регистрации.'),
  ).toBeInTheDocument()
  expect(screen.queryByText(/Статус бекенда/)).not.toBeInTheDocument()
  expect(
    screen.queryByRole('link', { name: 'Панель владельца' }),
  ).not.toBeInTheDocument()
  expect(fetchMock).not.toHaveBeenCalled()
})

test('предлагает перейти к записи на отдельную страницу', () => {
  render(<App />)

  expect(
    screen.getByRole('link', { name: 'Перейти к записи' }),
  ).toHaveAttribute('href', '/booking')
})

test('показывает загрузку и пустой каталог на странице записи', async () => {
  window.history.pushState({}, '', '/booking')
  let resolveResponse!: (response: Response) => void
  fetchMock.mockReturnValue(
    new Promise((resolve) => {
      resolveResponse = resolve
    }),
  )

  render(<App />)

  expect(
    screen.getByRole('heading', { level: 1, name: 'Запись на встречу' }),
  ).toBeInTheDocument()
  expect(screen.getByText('Загружаем типы встреч…')).toBeInTheDocument()

  await act(async () => {
    resolveResponse(Response.json([]))
  })

  expect(
    await screen.findByText('Пока нет доступных встреч.'),
  ).toBeInTheDocument()
  expect(String(fetchMock.mock.calls[0][0])).toBe('/api/meeting-types')
})

test('предлагает повторить загрузку каталога после ошибки', async () => {
  window.history.pushState({}, '', '/booking')
  fetchMock
    .mockRejectedValueOnce(new TypeError('Failed to fetch'))
    .mockResolvedValueOnce(Response.json([]))

  render(<App />)

  fireEvent.click(await screen.findByRole('button', { name: 'Повторить' }))

  expect(
    await screen.findByText('Пока нет доступных встреч.'),
  ).toBeInTheDocument()
  expect(fetchMock).toHaveBeenCalledTimes(2)
})

test('показывает типы встреч в порядке ответа API', async () => {
  window.history.pushState({}, '', '/booking')
  fetchMock.mockResolvedValue(
    Response.json([
      {
        id: 'consultation',
        title: 'Консультация',
        description: 'Обсуждение задачи',
        durationMinutes: 30,
      },
      {
        id: 'planning',
        title: 'Планирование',
        description: 'Планирование проекта',
        durationMinutes: 60,
      },
    ]),
  )

  render(<App />)

  const meetingTypeTitles = await screen.findAllByRole('button')

  expect(meetingTypeTitles.map((heading) => heading.textContent)).toEqual([
    'Консультация',
    'Планирование',
  ])
})

test('загружает слоты и показывает выбранное время по Берлину', async () => {
  window.history.pushState({}, '', '/booking')
  fetchMock
    .mockResolvedValueOnce(
      Response.json([
        {
          id: 'intro-call',
          title: 'Знакомство',
          description: 'Первая встреча',
          durationMinutes: 20,
        },
      ]),
    )
    .mockResolvedValueOnce(
      Response.json({
        meetingTypeId: 'intro-call',
        timeZone: 'Europe/Berlin',
        days: [
          {
            date: '2026-03-30',
            slots: [
              {
                startsAt: '2026-03-30T07:00:00Z',
                endsAt: '2026-03-30T07:20:00Z',
              },
            ],
          },
        ],
      }),
    )

  render(<App />)

  fireEvent.click(await screen.findByRole('button', { name: 'Знакомство' }))
  fireEvent.click(await screen.findByRole('button', { name: '2026-03-30' }))
  fireEvent.click(await screen.findByRole('button', { name: '09:00–09:20' }))

  expect(
    screen.getByText('Выбран слот: 09:00–09:20 (время Берлина)'),
  ).toBeInTheDocument()
  expect(String(fetchMock.mock.calls[1][0])).toBe(
    '/api/meeting-types/intro-call/slots',
  )
})

test('повторно загружает календарь после ошибки и отключает пустую дату', async () => {
  window.history.pushState({}, '', '/booking')
  fetchMock
    .mockResolvedValueOnce(
      Response.json([
        {
          id: 'intro-call',
          title: 'Знакомство',
          description: 'Первая встреча',
          durationMinutes: 20,
        },
      ]),
    )
    .mockResolvedValueOnce(
      Response.json({ code: 'INTERNAL_ERROR' }, { status: 500 }),
    )
    .mockResolvedValueOnce(
      Response.json({
        meetingTypeId: 'intro-call',
        timeZone: 'Europe/Berlin',
        days: [{ date: '2026-03-30', slots: [] }],
      }),
    )

  render(<App />)

  fireEvent.click(await screen.findByRole('button', { name: 'Знакомство' }))
  expect(
    await screen.findByText('Не удалось загрузить свободные даты.'),
  ).toBeInTheDocument()
  fireEvent.click(
    screen.getByRole('button', { name: 'Повторить загрузку слотов' }),
  )
  expect(
    await screen.findByRole('button', { name: '2026-03-30' }),
  ).toBeDisabled()
  expect(fetchMock).toHaveBeenCalledTimes(3)
})

test('объясняет отсутствие свободных слотов во всём календарном окне', async () => {
  window.history.pushState({}, '', '/booking')
  fetchMock
    .mockResolvedValueOnce(
      Response.json([
        {
          id: 'intro-call',
          title: 'Знакомство',
          description: 'Первая встреча',
          durationMinutes: 20,
        },
      ]),
    )
    .mockResolvedValueOnce(
      Response.json({
        meetingTypeId: 'intro-call',
        timeZone: 'Europe/Berlin',
        days: [
          { date: '2026-03-30', slots: [] },
          { date: '2026-03-31', slots: [] },
        ],
      }),
    )

  render(<App />)

  fireEvent.click(await screen.findByRole('button', { name: 'Знакомство' }))

  expect(
    await screen.findByText('В ближайшие 14 дней нет свободных слотов.'),
  ).toBeInTheDocument()
  expect(screen.getByRole('button', { name: '2026-03-30' })).toBeDisabled()
  expect(screen.getByRole('button', { name: '2026-03-31' })).toBeDisabled()
})

test('сбрасывает выбранный слот при смене типа встречи и даты', async () => {
  window.history.pushState({}, '', '/booking')
  fetchMock
    .mockResolvedValueOnce(
      Response.json([
        {
          id: 'intro-call',
          title: 'Знакомство',
          description: 'Первая встреча',
          durationMinutes: 20,
        },
        {
          id: 'follow-up',
          title: 'Повторная встреча',
          description: 'Следующая встреча',
          durationMinutes: 20,
        },
      ]),
    )
    .mockResolvedValueOnce(
      Response.json({
        meetingTypeId: 'intro-call',
        timeZone: 'Europe/Berlin',
        days: [
          {
            date: '2026-03-30',
            slots: [
              {
                startsAt: '2026-03-30T07:00:00Z',
                endsAt: '2026-03-30T07:20:00Z',
              },
            ],
          },
        ],
      }),
    )
    .mockResolvedValueOnce(
      Response.json({
        meetingTypeId: 'follow-up',
        timeZone: 'Europe/Berlin',
        days: [
          {
            date: '2026-04-01',
            slots: [
              {
                startsAt: '2026-04-01T07:00:00Z',
                endsAt: '2026-04-01T07:20:00Z',
              },
            ],
          },
          {
            date: '2026-04-02',
            slots: [
              {
                startsAt: '2026-04-02T07:00:00Z',
                endsAt: '2026-04-02T07:20:00Z',
              },
            ],
          },
        ],
      }),
    )

  render(<App />)

  fireEvent.click(await screen.findByRole('button', { name: 'Знакомство' }))
  fireEvent.click(await screen.findByRole('button', { name: '2026-03-30' }))
  fireEvent.click(await screen.findByRole('button', { name: '09:00–09:20' }))
  expect(
    screen.getByText('Выбран слот: 09:00–09:20 (время Берлина)'),
  ).toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'Повторная встреча' }))
  const firstFollowUpDate = await screen.findByRole('button', {
    name: '2026-04-01',
  })
  expect(firstFollowUpDate).toHaveAttribute('aria-pressed', 'false')
  expect(
    screen.queryByText('Выбран слот: 09:00–09:20 (Europe/Berlin)'),
  ).not.toBeInTheDocument()

  fireEvent.click(firstFollowUpDate)
  fireEvent.click(await screen.findByRole('button', { name: '09:00–09:20' }))
  fireEvent.click(screen.getByRole('button', { name: '2026-04-02' }))

  expect(
    screen.queryByText('Выбран слот: 09:00–09:20 (Europe/Berlin)'),
  ).not.toBeInTheDocument()
})

test('подтверждает бронирование через SDK только после ответа 201', async () => {
  window.history.pushState({}, '', '/booking')
  const availability = {
    meetingTypeId: 'intro-call',
    timeZone: 'Europe/Berlin',
    days: [
      {
        date: '2026-03-30',
        slots: [
          {
            startsAt: '2026-03-30T07:00:00Z',
            endsAt: '2026-03-30T07:20:00Z',
          },
        ],
      },
    ],
  }
  fetchMock
    .mockResolvedValueOnce(
      Response.json([
        {
          id: 'intro-call',
          title: 'Знакомство',
          description: 'Первая встреча',
          durationMinutes: 20,
        },
      ]),
    )
    .mockResolvedValueOnce(Response.json(availability))
    .mockResolvedValueOnce(
      Response.json(
        {
          id: '550e8400-e29b-41d4-a716-446655440000',
          meetingTypeId: 'intro-call',
          meetingTypeTitle: 'Знакомство',
          startsAt: '2026-03-30T07:00:00Z',
          endsAt: '2026-03-30T07:20:00Z',
        },
        { status: 201 },
      ),
    )
    .mockResolvedValueOnce(
      Response.json({
        ...availability,
        days: [{ ...availability.days[0], slots: [] }],
      }),
    )

  render(<App />)

  fireEvent.click(await screen.findByRole('button', { name: 'Знакомство' }))
  fireEvent.click(await screen.findByRole('button', { name: '2026-03-30' }))
  fireEvent.click(await screen.findByRole('button', { name: '09:00–09:20' }))
  fireEvent.change(screen.getByLabelText('Имя'), {
    target: { value: '  Ada Lovelace  ' },
  })
  fireEvent.change(screen.getByLabelText('Заметка'), {
    target: { value: ` ${'😀'.repeat(501)} ` },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Подтвердить запись' }))
  expect(screen.getByRole('alert')).toHaveTextContent('не более 500 символов')
  expect(fetchMock).toHaveBeenCalledTimes(2)
  fireEvent.change(screen.getByLabelText('Заметка'), {
    target: { value: '   ' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Подтвердить запись' }))

  const confirmation = await screen.findByRole('region', {
    name: 'Подтверждение записи',
  })
  expect(
    within(confirmation).getByText('Вы записаны на встречу'),
  ).toBeInTheDocument()
  expect(within(confirmation).getByText('Знакомство')).toBeInTheDocument()
  expect(within(confirmation).getByText(/2026/)).toBeInTheDocument()
  expect(within(confirmation).getByText(/09:00–09:20/)).toBeInTheDocument()
  expect(within(confirmation).getByText(/время Берлина/)).toBeInTheDocument()
  expect(
    within(confirmation).getByRole('link', { name: 'На главную' }),
  ).toHaveAttribute('href', '/')
  expect(fetchMock.mock.calls[2][1]).toMatchObject({
    method: 'POST',
    body: JSON.stringify({
      meetingTypeId: 'intro-call',
      startsAt: '2026-03-30T07:00:00Z',
      guestName: 'Ada Lovelace',
    }),
  })
  expect(fetchMock).toHaveBeenCalledTimes(4)
})

test.each([
  ['SLOT_TAKEN', 409, 'Этот слот уже занят. Выберите другое время'],
  ['INVALID_SLOT', 422, 'Выбранное время недоступно. Выберите другое.'],
])(
  'сохраняет имя и обновляет слоты после %s',
  async (code, status, message) => {
    window.history.pushState({}, '', '/booking')
    const availableSlots = [
      {
        startsAt: '2026-03-30T07:00:00Z',
        endsAt: '2026-03-30T07:30:00Z',
      },
      {
        startsAt: '2026-03-30T07:30:00Z',
        endsAt: '2026-03-30T08:00:00Z',
      },
    ]
    fetchMock
      .mockResolvedValueOnce(
        Response.json([
          {
            id: 'intro-call',
            title: 'Знакомство',
            description: 'Первая встреча',
            durationMinutes: 30,
          },
        ]),
      )
      .mockResolvedValueOnce(
        Response.json({
          meetingTypeId: 'intro-call',
          timeZone: 'Europe/Berlin',
          days: [{ date: '2026-03-30', slots: availableSlots }],
        }),
      )
      .mockResolvedValueOnce(Response.json({ code }, { status }))
      .mockResolvedValueOnce(
        Response.json({
          meetingTypeId: 'intro-call',
          timeZone: 'Europe/Berlin',
          days: [
            {
              date: '2026-03-30',
              slots: [availableSlots[1]],
            },
          ],
        }),
      )

    render(<App />)

    fireEvent.click(await screen.findByRole('button', { name: 'Знакомство' }))
    fireEvent.click(await screen.findByRole('button', { name: '2026-03-30' }))
    fireEvent.click(await screen.findByRole('button', { name: '09:00–09:30' }))
    fireEvent.change(screen.getByLabelText('Имя'), {
      target: { value: 'Ada Lovelace' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Подтвердить запись' }))

    expect(await screen.findByText(message)).toBeInTheDocument()
    await waitFor(() => {
      expect(
        screen.queryByRole('button', { name: '09:00–09:30' }),
      ).not.toBeInTheDocument()
    })
    expect(fetchMock).toHaveBeenCalledTimes(4)

    fireEvent.click(screen.getByRole('button', { name: '09:30–10:00' }))
    expect(screen.getByLabelText('Имя')).toHaveValue('Ada Lovelace')
  },
)

test('сбрасывает дату без слотов после конфликта и сохраняет имя', async () => {
  window.history.pushState({}, '', '/booking')
  fetchMock
    .mockResolvedValueOnce(
      Response.json([
        {
          id: 'intro-call',
          title: 'Знакомство',
          description: 'Первая встреча',
          durationMinutes: 30,
        },
      ]),
    )
    .mockResolvedValueOnce(
      Response.json({
        meetingTypeId: 'intro-call',
        timeZone: 'Europe/Berlin',
        days: [
          {
            date: '2026-03-30',
            slots: [
              {
                startsAt: '2026-03-30T07:00:00Z',
                endsAt: '2026-03-30T07:30:00Z',
              },
            ],
          },
        ],
      }),
    )
    .mockResolvedValueOnce(
      Response.json({ code: 'SLOT_TAKEN' }, { status: 409 }),
    )
    .mockResolvedValueOnce(
      Response.json({
        meetingTypeId: 'intro-call',
        timeZone: 'Europe/Berlin',
        days: [
          { date: '2026-03-30', slots: [] },
          {
            date: '2026-03-31',
            slots: [
              {
                startsAt: '2026-03-31T07:00:00Z',
                endsAt: '2026-03-31T07:30:00Z',
              },
            ],
          },
        ],
      }),
    )

  render(<App />)

  fireEvent.click(await screen.findByRole('button', { name: 'Знакомство' }))
  fireEvent.click(await screen.findByRole('button', { name: '2026-03-30' }))
  fireEvent.click(await screen.findByRole('button', { name: '09:00–09:30' }))
  fireEvent.change(screen.getByLabelText('Имя'), {
    target: { value: 'Ada Lovelace' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Подтвердить запись' }))

  expect(
    await screen.findByText('Этот слот уже занят. Выберите другое время'),
  ).toBeInTheDocument()
  expect(
    await screen.findByRole('button', { name: '2026-03-30' }),
  ).toHaveAttribute('aria-pressed', 'false')
  fireEvent.click(screen.getByRole('button', { name: '2026-03-31' }))
  fireEvent.click(await screen.findByRole('button', { name: '09:00–09:30' }))
  expect(screen.getByLabelText('Имя')).toHaveValue('Ada Lovelace')
})

test('сбрасывает дату после OUTSIDE_BOOKING_WINDOW и сохраняет имя', async () => {
  window.history.pushState({}, '', '/booking')
  fetchMock
    .mockResolvedValueOnce(
      Response.json([
        {
          id: 'intro-call',
          title: 'Знакомство',
          description: 'Первая встреча',
          durationMinutes: 30,
        },
      ]),
    )
    .mockResolvedValueOnce(
      Response.json({
        meetingTypeId: 'intro-call',
        timeZone: 'Europe/Berlin',
        days: [
          {
            date: '2026-03-30',
            slots: [
              {
                startsAt: '2026-03-30T07:00:00Z',
                endsAt: '2026-03-30T07:30:00Z',
              },
            ],
          },
        ],
      }),
    )
    .mockResolvedValueOnce(
      Response.json({ code: 'OUTSIDE_BOOKING_WINDOW' }, { status: 422 }),
    )
    .mockResolvedValueOnce(
      Response.json({
        meetingTypeId: 'intro-call',
        timeZone: 'Europe/Berlin',
        days: [
          {
            date: '2026-03-31',
            slots: [
              {
                startsAt: '2026-03-31T07:00:00Z',
                endsAt: '2026-03-31T07:30:00Z',
              },
            ],
          },
        ],
      }),
    )

  render(<App />)

  fireEvent.click(await screen.findByRole('button', { name: 'Знакомство' }))
  fireEvent.click(await screen.findByRole('button', { name: '2026-03-30' }))
  fireEvent.click(await screen.findByRole('button', { name: '09:00–09:30' }))
  fireEvent.change(screen.getByLabelText('Имя'), {
    target: { value: 'Ada Lovelace' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Подтвердить запись' }))

  expect(
    await screen.findByText(
      'Дата выпала из окна бронирования. Выберите другую дату.',
    ),
  ).toBeInTheDocument()
  expect(
    screen.queryByRole('button', { name: '2026-03-30' }),
  ).not.toBeInTheDocument()
  const nextDate = await screen.findByRole('button', { name: '2026-03-31' })
  expect(nextDate).toHaveAttribute('aria-pressed', 'false')

  fireEvent.click(nextDate)
  fireEvent.click(await screen.findByRole('button', { name: '09:00–09:30' }))
  expect(screen.getByLabelText('Имя')).toHaveValue('Ada Lovelace')
})

test('обновляет каталог после ответа MEETING_TYPE_NOT_FOUND', async () => {
  window.history.pushState({}, '', '/booking')
  fetchMock
    .mockResolvedValueOnce(
      Response.json([
        {
          id: 'intro-call',
          title: 'Знакомство',
          description: 'Первая встреча',
          durationMinutes: 30,
        },
      ]),
    )
    .mockResolvedValueOnce(
      Response.json({
        meetingTypeId: 'intro-call',
        timeZone: 'Europe/Berlin',
        days: [
          {
            date: '2026-03-30',
            slots: [
              {
                startsAt: '2026-03-30T07:00:00Z',
                endsAt: '2026-03-30T07:30:00Z',
              },
            ],
          },
        ],
      }),
    )
    .mockResolvedValueOnce(
      Response.json({ code: 'MEETING_TYPE_NOT_FOUND' }, { status: 404 }),
    )
    .mockResolvedValueOnce(Response.json([]))

  render(<App />)

  fireEvent.click(await screen.findByRole('button', { name: 'Знакомство' }))
  fireEvent.click(await screen.findByRole('button', { name: '2026-03-30' }))
  fireEvent.click(await screen.findByRole('button', { name: '09:00–09:30' }))
  fireEvent.change(screen.getByLabelText('Имя'), {
    target: { value: 'Ada' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Подтвердить запись' }))

  expect(
    await screen.findByText(
      'Тип встречи больше недоступен. Выберите другой тип.',
    ),
  ).toBeInTheDocument()
  expect(
    await screen.findByText('Пока нет доступных встреч.'),
  ).toBeInTheDocument()
  expect(fetchMock).toHaveBeenCalledTimes(4)
})

test('не отправляет пустое после trim имя гостя', async () => {
  window.history.pushState({}, '', '/booking')
  fetchMock
    .mockResolvedValueOnce(
      Response.json([
        {
          id: 'intro-call',
          title: 'Знакомство',
          description: 'Первая встреча',
          durationMinutes: 30,
        },
      ]),
    )
    .mockResolvedValueOnce(
      Response.json({
        meetingTypeId: 'intro-call',
        timeZone: 'Europe/Berlin',
        days: [
          {
            date: '2026-03-30',
            slots: [
              {
                startsAt: '2026-03-30T07:00:00Z',
                endsAt: '2026-03-30T07:30:00Z',
              },
            ],
          },
        ],
      }),
    )

  render(<App />)

  fireEvent.click(await screen.findByRole('button', { name: 'Знакомство' }))
  fireEvent.click(await screen.findByRole('button', { name: '2026-03-30' }))
  fireEvent.click(await screen.findByRole('button', { name: '09:00–09:30' }))
  fireEvent.change(screen.getByLabelText('Имя'), {
    target: { value: '   ' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Подтвердить запись' }))

  expect(
    await screen.findByText('Введите имя гостя длиной от 1 до 120 символов.'),
  ).toBeInTheDocument()
  expect(screen.getByLabelText('Имя')).toHaveValue('   ')
  expect(screen.getByRole('button', { name: '09:00–09:30' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  expect(fetchMock).toHaveBeenCalledTimes(2)
})

test('сохраняет имя и слот после серверного VALIDATION_FAILED', async () => {
  window.history.pushState({}, '', '/booking')
  fetchMock
    .mockResolvedValueOnce(
      Response.json([
        {
          id: 'intro-call',
          title: 'Знакомство',
          description: 'Первая встреча',
          durationMinutes: 30,
        },
      ]),
    )
    .mockResolvedValueOnce(
      Response.json({
        meetingTypeId: 'intro-call',
        timeZone: 'Europe/Berlin',
        days: [
          {
            date: '2026-03-30',
            slots: [
              {
                startsAt: '2026-03-30T07:00:00Z',
                endsAt: '2026-03-30T07:30:00Z',
              },
            ],
          },
        ],
      }),
    )
    .mockResolvedValueOnce(
      Response.json(
        {
          code: 'VALIDATION_FAILED',
          fieldErrors: [{ field: 'guestName', code: 'OUT_OF_RANGE' }],
        },
        { status: 422 },
      ),
    )

  render(<App />)

  fireEvent.click(await screen.findByRole('button', { name: 'Знакомство' }))
  fireEvent.click(await screen.findByRole('button', { name: '2026-03-30' }))
  fireEvent.click(await screen.findByRole('button', { name: '09:00–09:30' }))
  fireEvent.change(screen.getByLabelText('Имя'), {
    target: { value: 'Ada Lovelace' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Подтвердить запись' }))

  expect(
    await screen.findByText('Проверьте имя гостя и попробуйте снова.'),
  ).toBeInTheDocument()
  expect(screen.getByLabelText('Имя')).toHaveValue('Ada Lovelace')
  expect(screen.getByRole('button', { name: '09:00–09:30' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  expect(fetchMock).toHaveBeenCalledTimes(3)
})

test.each(['сбоя сети', 'ответа 5xx'])(
  'не повторяет POST автоматически после %s',
  async (failure) => {
    window.history.pushState({}, '', '/booking')
    fetchMock
      .mockResolvedValueOnce(
        Response.json([
          {
            id: 'intro-call',
            title: 'Знакомство',
            description: 'Первая встреча',
            durationMinutes: 30,
          },
        ]),
      )
      .mockResolvedValueOnce(
        Response.json({
          meetingTypeId: 'intro-call',
          timeZone: 'Europe/Berlin',
          days: [
            {
              date: '2026-03-30',
              slots: [
                {
                  startsAt: '2026-03-30T07:00:00Z',
                  endsAt: '2026-03-30T07:30:00Z',
                },
              ],
            },
          ],
        }),
      )
    if (failure === 'сбоя сети') {
      fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    } else {
      fetchMock.mockResolvedValueOnce(
        Response.json({ code: 'INTERNAL_ERROR' }, { status: 500 }),
      )
    }

    render(<App />)

    fireEvent.click(await screen.findByRole('button', { name: 'Знакомство' }))
    fireEvent.click(await screen.findByRole('button', { name: '2026-03-30' }))
    fireEvent.click(await screen.findByRole('button', { name: '09:00–09:30' }))
    fireEvent.change(screen.getByLabelText('Имя'), {
      target: { value: 'Ada' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Подтвердить запись' }))

    expect(
      await screen.findByText(
        /Не удалось подтвердить запись; результат неизвестен/,
      ),
    ).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: 'Обновить свободные даты' }),
    ).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledTimes(3)
    expect(
      fetchMock.mock.calls.filter(([url]) => String(url) === '/api/bookings'),
    ).toHaveLength(1)
  },
)

test('показывает ближайшие встречи в Berlin time и сохраняет форму при обновлении', async () => {
  window.history.pushState({}, '', '/owner')
  const upcomingMeetings = [
    {
      id: '550e8400-e29b-41d4-a716-446655440000',
      meetingTypeId: 'intro-call',
      meetingTypeTitle: 'Знакомство',
      guestName: 'Ada Lovelace',
      note: '<b>Тема</b>',
      startsAt: '2026-03-30T07:00:00Z',
      endsAt: '2026-03-30T07:20:00Z',
    },
    {
      id: '550e8400-e29b-41d4-a716-446655440001',
      meetingTypeId: 'follow-up',
      meetingTypeTitle: 'Повторная встреча',
      guestName: 'Grace Hopper',
      startsAt: '2026-04-01T07:00:00Z',
      endsAt: '2026-04-01T07:30:00Z',
    },
  ]
  fetchMock
    .mockResolvedValueOnce(Response.json(upcomingMeetings))
    .mockResolvedValueOnce(Response.json(upcomingMeetings))

  render(<App />)

  const meetings = await screen.findAllByRole('listitem')
  expect(meetings).toHaveLength(2)
  expect(meetings[0]).toHaveTextContent('Знакомство')
  expect(meetings[0]).toHaveTextContent('Ada Lovelace')
  expect(meetings[0]).toHaveTextContent('Заметка: <b>Тема</b>')
  expect(meetings[0].querySelector('b')).toBeNull()
  expect(meetings[0]).toHaveTextContent('09:00')
  expect(meetings[0]).toHaveTextContent('09:00–09:20')
  expect(meetings[0]).toHaveTextContent('время Берлина')
  expect(meetings[1]).toHaveTextContent('Повторная встреча')
  expect(meetings[1]).toHaveTextContent('Grace Hopper')
  expect(meetings[1]).not.toHaveTextContent('Заметка:')

  fireEvent.change(screen.getByLabelText('ID'), {
    target: { value: 'draft-id' },
  })
  fireEvent.change(screen.getByLabelText('Название'), {
    target: { value: 'Черновик' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Обновить встречи' }))

  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
  expect(screen.getByLabelText('ID')).toHaveValue('draft-id')
  expect(screen.getByLabelText('Название')).toHaveValue('Черновик')
})

test('показывает загрузку и пустой список ближайших встреч', async () => {
  window.history.pushState({}, '', '/owner')
  let resolveResponse!: (response: Response) => void
  fetchMock.mockReturnValue(
    new Promise((resolve) => {
      resolveResponse = resolve
    }),
  )

  render(<App />)

  expect(screen.getByText('Загружаем ближайшие встречи…')).toBeInTheDocument()
  await act(async () => {
    resolveResponse(Response.json([]))
  })

  expect(
    await screen.findByText('Ближайших встреч пока нет.'),
  ).toBeInTheDocument()
})

test('повторно загружает список встреч после ошибки', async () => {
  window.history.pushState({}, '', '/owner')
  fetchMock
    .mockRejectedValueOnce(new TypeError('Failed to fetch'))
    .mockResolvedValueOnce(Response.json([]))

  render(<App />)

  expect(
    await screen.findByText('Не удалось загрузить ближайшие встречи.'),
  ).toBeInTheDocument()
  fireEvent.click(
    screen.getByRole('button', { name: 'Повторить загрузку встреч' }),
  )

  expect(
    await screen.findByText('Ближайших встреч пока нет.'),
  ).toBeInTheDocument()
  expect(fetchMock).toHaveBeenCalledTimes(2)
})

test('создаёт тип встречи на странице владельца и очищает форму', async () => {
  window.history.pushState({}, '', '/owner')
  fetchMock.mockResolvedValueOnce(Response.json([])).mockResolvedValueOnce(
    Response.json(
      {
        id: 'intro-call',
        title: 'Знакомство',
        description: 'Первая встреча',
        durationMinutes: 45,
      },
      { status: 201 },
    ),
  )

  render(<App />)

  fireEvent.change(screen.getByLabelText('ID'), {
    target: { value: 'intro-call' },
  })
  fireEvent.change(screen.getByLabelText('Название'), {
    target: { value: '  Знакомство  ' },
  })
  fireEvent.change(screen.getByLabelText('Описание'), {
    target: { value: '  Первая встреча  ' },
  })
  fireEvent.change(screen.getByLabelText('Длительность, минут'), {
    target: { value: '45' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Создать тип встречи' }))

  expect(await screen.findByText('Тип встречи создан.')).toBeInTheDocument()
  expect(fetchMock).toHaveBeenCalledWith(
    '/api/meeting-types',
    expect.objectContaining({
      method: 'POST',
      body: JSON.stringify({
        id: 'intro-call',
        title: 'Знакомство',
        description: 'Первая встреча',
        durationMinutes: 45,
      }),
    }),
  )
  expect(screen.getByLabelText('ID')).toHaveValue('')
  expect(screen.getByLabelText('Название')).toHaveValue('')
  expect(screen.getByLabelText('Описание')).toHaveValue('')
  expect(screen.getByLabelText('Длительность, минут')).toHaveValue(null)
})

test('сохраняет ввод и показывает конфликт повторного ID', async () => {
  window.history.pushState({}, '', '/owner')
  fetchMock.mockResolvedValueOnce(Response.json([])).mockResolvedValueOnce(
    Response.json(
      {
        code: 'MEETING_TYPE_ID_TAKEN',
        fieldErrors: [{ field: 'id', code: 'ALREADY_EXISTS' }],
      },
      { status: 409 },
    ),
  )

  render(<App />)

  fireEvent.change(screen.getByLabelText('ID'), {
    target: { value: 'intro-call' },
  })
  fireEvent.change(screen.getByLabelText('Название'), {
    target: { value: 'Знакомство' },
  })
  fireEvent.change(screen.getByLabelText('Описание'), {
    target: { value: 'Первая встреча' },
  })
  fireEvent.change(screen.getByLabelText('Длительность, минут'), {
    target: { value: '30' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Создать тип встречи' }))

  expect(await screen.findByText('Этот ID уже занят.')).toBeInTheDocument()
  expect(screen.getByLabelText('ID')).toHaveValue('intro-call')
  expect(screen.getByLabelText('Название')).toHaveValue('Знакомство')
  expect(screen.getByLabelText('Описание')).toHaveValue('Первая встреча')
  expect(screen.getByLabelText('Длительность, минут')).toHaveValue(30)
})

test('не отправляет пустое после trim название', async () => {
  window.history.pushState({}, '', '/owner')

  render(<App />)

  fireEvent.change(screen.getByLabelText('ID'), {
    target: { value: 'intro-call' },
  })
  fireEvent.change(screen.getByLabelText('Название'), {
    target: { value: '   ' },
  })
  fireEvent.change(screen.getByLabelText('Описание'), {
    target: { value: 'Первая встреча' },
  })
  fireEvent.change(screen.getByLabelText('Длительность, минут'), {
    target: { value: '30' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Создать тип встречи' }))

  expect(
    await screen.findByText(
      'Название, описание или длительность не соответствуют ограничениям.',
    ),
  ).toBeInTheDocument()
  expect(
    fetchMock.mock.calls.filter(
      ([url, options]) =>
        String(url) === '/api/meeting-types' && options?.method === 'POST',
    ),
  ).toHaveLength(0)
})
