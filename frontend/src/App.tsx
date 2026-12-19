import '@mantine/core/styles.css'
import { Anchor, Container, MantineProvider, Text, Title } from '@mantine/core'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useState } from 'react'

import BookingPage from './pages/BookingPage'
import OwnerPage from './pages/OwnerPage'

function App() {
  const isBookingPage = window.location.pathname === '/booking'
  const isOwnerPage = window.location.pathname === '/owner'
  const [queryClient] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: false } } }),
  )

  return (
    <QueryClientProvider client={queryClient}>
      <MantineProvider>
        <Container component="main" size="sm" px="md" py="xl">
          {isBookingPage ? (
            <BookingPage />
          ) : isOwnerPage ? (
            <OwnerPage />
          ) : (
            <>
              <Title order={1}>Календарь звонков</Title>
              <Text mt="md">
                Сервис помогает записаться на встречу без регистрации.
              </Text>
              <Anchor display="inline-block" href="/booking" mt="lg" size="md">
                Перейти к записи
              </Anchor>
            </>
          )}
        </Container>
      </MantineProvider>
    </QueryClientProvider>
  )
}

export default App
