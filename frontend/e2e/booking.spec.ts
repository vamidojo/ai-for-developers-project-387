import { expect, test } from '@playwright/test'

function firstWeekdayInBerlinBookingWindow(): string {
  const dateParts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Europe/Berlin',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(new Date())
  const year = dateParts.find((part) => part.type === 'year')?.value
  const month = dateParts.find((part) => part.type === 'month')?.value
  const day = dateParts.find((part) => part.type === 'day')?.value
  if (!year || !month || !day) {
    throw new Error('Unable to determine the current Europe/Berlin date')
  }

  const tomorrow = new Date(
    Date.UTC(Number(year), Number(month) - 1, Number(day) + 1),
  )
  for (let offset = 0; offset < 14; offset += 1) {
    const candidate = new Date(tomorrow)
    candidate.setUTCDate(tomorrow.getUTCDate() + offset)
    const weekday = new Intl.DateTimeFormat('en-US', {
      timeZone: 'Europe/Berlin',
      weekday: 'short',
    }).format(candidate)
    if (weekday !== 'Sat' && weekday !== 'Sun') {
      return candidate.toISOString().slice(0, 10)
    }
  }

  throw new Error('No weekday in the 14-day booking window')
}

test('owner creates a meeting type and guest books it through the real API', async ({
  page,
}) => {
  await page.goto('/')
  await expect(
    page.getByRole('heading', { name: 'Календарь звонков' }),
  ).toBeVisible()

  const ownerPage = await page.context().newPage()
  await ownerPage.goto('/owner')
  const bookingRequests: string[] = []
  page.on('request', (request) => {
    if (
      request.url().endsWith('/api/bookings') &&
      request.method() === 'POST'
    ) {
      bookingRequests.push(request.postData() ?? '')
    }
  })

  await ownerPage.getByLabel('ID').fill('browser-intro')
  await ownerPage.getByLabel('Название').fill('Разговор с командой')
  await ownerPage.getByLabel('Описание').fill('Обсуждение через браузер')
  await ownerPage.getByLabel('Длительность, минут').fill('20')
  await ownerPage.getByRole('button', { name: 'Создать тип встречи' }).click()
  await expect(ownerPage.getByText('Тип встречи создан.')).toBeVisible()
  await expect(ownerPage.getByText('Ближайших встреч пока нет.')).toBeVisible()

  await page.getByRole('link', { name: 'Перейти к записи' }).click()
  await page.getByRole('button', { name: 'Разговор с командой' }).click()
  await page
    .getByRole('button', { name: firstWeekdayInBerlinBookingWindow() })
    .click()
  await page
    .getByRole('list', { name: 'Свободные слоты' })
    .getByRole('button')
    .first()
    .click()
  await page.getByLabel('Имя').fill('Ada Browser')
  await expect(page.getByText(/Заметка публична/)).toContainText(
    'не указывайте конфиденциальные данные',
  )
  await page.getByLabel('Заметка').fill('  <b>Тема встречи</b>  ')

  const bookingResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith('/api/bookings') &&
      response.request().method() === 'POST',
  )
  await page.getByRole('button', { name: 'Подтвердить запись' }).click()
  const response = await bookingResponse
  expect(response.status()).toBe(201)
  expect(JSON.parse(response.request().postData() ?? '{}')).toMatchObject({
    meetingTypeId: 'browser-intro',
    guestName: 'Ada Browser',
    note: '<b>Тема встречи</b>',
  })
  await expect(page.getByText('Вы записаны на встречу')).toBeVisible()
  await expect(
    page.getByRole('region', { name: 'Подтверждение записи' }),
  ).toContainText('09:00–09:20 (время Берлина)')
  await expect(page.getByRole('link', { name: 'На главную' })).toHaveAttribute(
    'href',
    '/',
  )
  expect(bookingRequests).toHaveLength(1)

  const conflictingResponse = await page.request.post(
    new URL('/api/bookings', page.url()).toString(),
    { data: JSON.parse(bookingRequests[0] ?? '{}') },
  )
  expect(conflictingResponse.status()).toBe(409)

  await ownerPage.getByRole('button', { name: 'Обновить встречи' }).click()
  const meeting = ownerPage
    .getByRole('listitem')
    .filter({ hasText: 'Ada Browser' })
  await expect(meeting).toHaveCount(1)
  await expect(meeting).toContainText('Разговор с командой')
  await expect(meeting).toContainText('09:00–09:20 (время Берлина)')
  await expect(meeting).toContainText('<b>Тема встречи</b>')
  await expect(meeting.locator('b')).toHaveCount(0)
})
