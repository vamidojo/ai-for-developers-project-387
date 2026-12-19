import type { ApiError } from './generated'
import { ResponseError } from './generated'

export async function getApiError(
  error: unknown,
): Promise<ApiError | undefined> {
  if (!(error instanceof ResponseError)) {
    return undefined
  }

  try {
    return (await error.response.json()) as ApiError
  } catch {
    return undefined
  }
}
