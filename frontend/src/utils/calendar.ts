import type { AvailabilitySlot } from '../api/generated'

export function formatCalendarDate(date: string): string {
  return new Intl.DateTimeFormat('ru-RU', {
    timeZone: 'Europe/Berlin',
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  }).format(new Date(`${date}T12:00:00Z`))
}

function formatBerlinTime(timestamp: string): string {
  return new Intl.DateTimeFormat('ru-RU', {
    timeZone: 'Europe/Berlin',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).format(new Date(timestamp))
}

export function formatBerlinDateTime(timestamp: string): string {
  return new Intl.DateTimeFormat('ru-RU', {
    timeZone: 'Europe/Berlin',
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(timestamp))
}

export function formatSlot(slot: AvailabilitySlot): string {
  return `${formatBerlinTime(slot.startsAt)}–${formatBerlinTime(slot.endsAt)}`
}
