/** An answered poll leaves the bell without reading it again: the hour of that call would name the voter. */
import { expect, it, vi } from 'vitest'

const apiGet = vi.hoisted(() => vi.fn())
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet, apiPost: vi.fn() }) }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: vi.fn() }) }))

import { useNotifications } from '@/composables/portal/useNotifications'

const line = (id, type, pollId, read = false) => ({ id, type, read, payload: { poll_id: pollId } })

it('takes out the lines that asked for it, and those alone', async () => {
  const { items, unread, fetchList, fetchCount, forgetPoll } = useNotifications()
  apiGet.mockResolvedValueOnce({ unread: 3 }).mockResolvedValueOnce({
    items: [
      line(1, 'poll_reminder', 7),
      line(2, 'poll_opened', 8),
      line(3, 'poll_result', 7),
      line(4, 'news_published'),
    ],
  })
  await fetchCount()
  await fetchList()
  apiGet.mockClear()

  forgetPoll(7)
  expect(items.value.map(item => item.id)).toEqual([2, 3, 4])
  expect(unread.value).toBe(2)
  forgetPoll(7)
  expect(unread.value).toBe(2)
  expect(apiGet).not.toHaveBeenCalled()
})
