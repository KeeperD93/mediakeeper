/** Cinema room — « Next film », pressed by a viewer of a marathon. */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { ref } from 'vue'
import i18n from '@/i18n'
import { useCinemaRoomLaunch } from '@/composables/portal/useCinemaRoomLaunch'

const ME = 99
const marathon = () => ({
  id: 42,
  current_step: 0,
  tmdb_ids: [
    { tmdb_id: 1, media_type: 'movie', title: 'Test Movie 1' },
    { tmdb_id: 2, media_type: 'movie', title: 'Test Movie 2' },
  ],
  invitations: [{ user_id: ME, user_step: 0 }],
})

const advanceSelf = vi.fn()
const showToast = vi.fn()
const onShownOut = vi.fn()
const flow = { resetAcademy: vi.fn() }

function open() {
  const event = ref(marathon())
  let launch
  mount({
    setup() {
      launch = useCinemaRoomLaunch({
        event,
        profile: ref({ user_id: ME }),
        flow,
        marathonProgress: { bump: vi.fn() },
        advanceSelf,
        onShownOut,
        checkAvailability: vi.fn(),
        getAvailability: vi.fn(),
        t: i18n.global.t,
        showToast,
      })
      return () => null
    },
  })
  return launch
}

describe('useCinemaRoomLaunch, next film', () => {
  beforeEach(() => vi.clearAllMocks())

  it('moves the viewer on to the next film', async () => {
    advanceSelf.mockResolvedValue({ ok: true, user_step: 1, current_step: 1 })
    const launch = open()

    await launch.onAdvanceSelfClick()

    // From the film on screen: asked twice, the server moves on once.
    expect(advanceSelf).toHaveBeenCalledWith(42, 0)
    expect(launch.currentMedia.value.title).toBe('Test Movie 2')
    expect(flow.resetAcademy).toHaveBeenCalledOnce()
    expect(showToast).not.toHaveBeenCalled()
  })

  it.each([
    ['event_ended', 'portal.cinema.errors.event_ended'],
    ['http_502', 'portal.cinema.errors.advance_failed'],
    ['Failed to fetch', 'portal.cinema.errors.advance_failed'],
  ])('says why it stays on the same film (%s)', async (code, key) => {
    advanceSelf.mockRejectedValue(new Error(code))
    const launch = open()

    await launch.onAdvanceSelfClick()
    await flushPromises()

    expect(i18n.global.te(key)).toBe(true)
    expect(showToast.mock.calls).toEqual([[i18n.global.t(key), 'warn']])
    expect(launch.currentMedia.value.title).toBe('Test Movie 1')
    expect(flow.resetAcademy).not.toHaveBeenCalled()
    expect(onShownOut).not.toHaveBeenCalled()
  })

  it.each(['event_cancelled', 'removed_user', 'not_member'])(
    'leaves it to the room to show out who has no place any more (%s)',
    async code => {
      advanceSelf.mockRejectedValue(new Error(code))

      await open().onAdvanceSelfClick()

      expect(onShownOut.mock.calls).toEqual([[code]])
      expect(showToast).not.toHaveBeenCalled()
    },
  )
})
