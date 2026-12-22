import { fetchApiResponse } from '@/composables/useApi'

/**
 * Whether the server answers and has finished starting. While it restarts, a proxy
 * in front of it answers 502 or the call gets nothing at all.
 */
export async function serverAnswers(signal?: AbortSignal): Promise<boolean> {
  try {
    const res = await fetchApiResponse('/api/health', {
      retryOn401: false,
      redirectOn401: false,
      signal,
    })
    return res.status < 500
  } catch {
    return false
  }
}
