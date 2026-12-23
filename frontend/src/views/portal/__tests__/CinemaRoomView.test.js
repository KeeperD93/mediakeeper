/**
 * CinemaRoomView — render-time guards.
 *
 * 1. Info button is rendered when a trailer is playing (canLaunch=false +
 *    currentTrailer set).
 * 2. The launch CTA is a <button>, not an <a> — regression guard on the
 *    retarget that keeps users on the cinema page after clicking.
 * 3. After the academy countdown ends and the current media has a
 *    poster_url, the poster <img> is rendered inside the screen.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { ref, computed } from 'vue'

vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: (k, named) => (named ? `${k}:${JSON.stringify(named)}` : k) }),
}))

const mockRouterPush = vi.fn()
const mockRouterReplace = vi.fn()
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { id: '42' } }),
  useRouter: () => ({ push: mockRouterPush, replace: mockRouterReplace }),
}))

const mockEnterRoom = vi.fn()
const mockGetOne = vi.fn()
const mockAdvanceSelf = vi.fn().mockResolvedValue({ ok: true })
const mockHeartbeat = vi.fn().mockResolvedValue({ ok: true })
const mockLeaveRoom = vi.fn().mockResolvedValue({ ok: true })
vi.mock('@/composables/portal/useRooms', () => ({
  useRooms: () => ({
    enterRoom: mockEnterRoom,
    getOne: mockGetOne,
    advanceSelf: mockAdvanceSelf,
    heartbeat: mockHeartbeat,
    leaveRoom: mockLeaveRoom,
  }),
}))

const presence = {}
vi.mock('@/composables/portal/usePresenceHeartbeat', () => ({
  // The presence composable starts a setInterval + window listener on
  // mount; stub it so the test suite stays deterministic and doesn't
  // need to flush real timers.
  usePresenceHeartbeat: (eventId, onShownOut) => Object.assign(presence, { eventId, onShownOut }),
}))

const mockPortalProfile = ref({ user_id: 99, id: 99 })
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: mockPortalProfile }),
}))

const marathonProgressState = {
  progress: ref({ is_marathon: false, current_step: 0, ready: false, participants: [] }),
  loading: ref(false),
  error: ref(null),
  enabled: ref(false),
  ready: ref(false),
  start: vi.fn(),
  stop: vi.fn(),
  bump: vi.fn(),
}
vi.mock('@/composables/portal/useMarathonProgress', () => ({
  useMarathonProgress: () => marathonProgressState,
}))

const flowState = {
  now: ref(Date.now()),
  remainingMs: ref(60_000),
  countdownNegative: ref(false),
  canLaunch: ref(false),
  canStartAcademy: ref(false),
  countdownDisplay: ref('01:00'),
  academyActive: ref(false),
  academyValue: ref(10),
  academyDone: ref(false),
  startTicker: vi.fn(),
  startAcademy: vi.fn(),
  skipToReady: vi.fn(),
  resetAcademy: vi.fn(),
}
vi.mock('@/composables/portal/useCinemaRoomFlow', () => ({
  useCinemaRoomFlow: () => flowState,
}))

const mockShowToast = vi.fn()
vi.mock('@/composables/useToast', () => ({
  useToast: () => ({ showToast: mockShowToast }),
}))

vi.mock('@/composables/apiClient', () => ({
  fetchApiResponse: vi.fn(),
}))

const mockCheckAvailability = vi.fn().mockResolvedValue()
const mockGetAvailability = vi.fn().mockReturnValue(null)
vi.mock('@/composables/portal/useAvailability', () => ({
  useAvailability: () => ({
    checkAvailability: mockCheckAvailability,
    getAvailability: mockGetAvailability,
  }),
}))

const carouselState = {
  queue: ref([]),
  currentIndex: ref(0),
  currentTrailer: ref(null),
  hasTrailer: ref(false),
  videoPlaying: ref(false),
  transitioning: ref(false),
  fadeStyle: computed(() => ({ transitionDuration: '600ms' })),
  muted: ref(true),
  start: vi.fn().mockResolvedValue(undefined),
  advanceNext: vi.fn(),
  applyMute: vi.fn(),
  destroy: vi.fn(),
}

vi.mock('@/composables/portal/useCinemaTrailerCarousel', () => ({
  useCinemaTrailerCarousel: () => carouselState,
}))

vi.mock('@/components/portal/EventRoomChat.vue', () => ({
  default: { template: '<div class="event-room-chat-stub" />' },
}))
vi.mock('@/components/portal/cinema/CinemaRoomSeats.vue', () => ({
  default: { template: '<div class="cinema-seats-stub" />' },
}))
vi.mock('@/components/portal/cinema/CinemaRoomStage.vue', () => ({
  default: { template: '<div class="cinema-stage-stub" />' },
}))
vi.mock('@/components/portal/cinema/MarathonProgressPanel.vue', () => ({
  default: { template: '<div class="marathon-panel-stub" />' },
}))
vi.mock('lucide-vue-next', () => ({
  Check: { template: '<svg class="lucide-check" />' },
  Film: { template: '<svg class="lucide-film" />' },
  Info: { template: '<svg class="lucide-info" />' },
  LogOut: { template: '<svg class="lucide-logout" />' },
  Play: { template: '<svg class="lucide-play" />' },
  Volume2: { template: '<svg class="lucide-vol2" />' },
  VolumeX: { template: '<svg class="lucide-volx" />' },
}))

vi.mock('@/assets/styles/portal/cinema-room-stage.css', () => ({}))
vi.mock('@/assets/styles/portal/cinema-room-screen.css', () => ({}))
vi.mock('@/assets/styles/portal/cinema-room-seats.css', () => ({}))
vi.mock('@/assets/styles/portal/cinema-room-hud.css', () => ({}))

function setEvent({ scheduledOffsetMs = 60_000, posterUrl = '' } = {}) {
  return {
    id: 42,
    title: 'Test Event',
    scheduled_at: new Date(Date.now() + scheduledOffsetMs).toISOString(),
    tmdb_ids: [
      {
        tmdb_id: 1234,
        media_type: 'movie',
        title: 'Pinned Movie',
        poster_url: posterUrl,
        emby_url: 'https://emby.example/web/index.html#!/item?id=emby-1',
      },
    ],
  }
}

async function mountView() {
  const View = (await import('@/views/portal/CinemaRoomView.vue')).default
  return mount(View)
}

describe('CinemaRoomView.vue', () => {
  beforeEach(() => {
    mockEnterRoom.mockReset()
    mockGetOne.mockReset()
    mockRouterPush.mockReset()
    mockRouterReplace.mockReset()
    mockShowToast.mockReset()
    carouselState.queue.value = []
    carouselState.currentIndex.value = 0
    carouselState.currentTrailer.value = null
    carouselState.hasTrailer.value = false
    carouselState.transitioning.value = false
    carouselState.start.mockClear()
    carouselState.applyMute.mockClear()
    carouselState.destroy.mockClear()
    flowState.canLaunch.value = false
    flowState.canStartAcademy.value = false
    flowState.academyActive.value = false
    flowState.academyDone.value = false
    flowState.countdownNegative.value = false
    marathonProgressState.progress.value = {
      is_marathon: false,
      current_step: 0,
      ready: false,
      participants: [],
    }
    marathonProgressState.ready.value = false
    marathonProgressState.start.mockClear()
    marathonProgressState.stop.mockClear()
  })

  it('renders the Info button while a trailer is playing', async () => {
    mockEnterRoom.mockResolvedValue({ event: setEvent({ scheduledOffsetMs: 60_000 }) })
    carouselState.queue.value = [
      {
        key: 'aaaaaaaaaaa',
        title: 'Trailer A',
        source: 'youtube',
        emby_item_id: 'emby-abc',
        tmdb_id: 1234,
        media_type: 'movie',
        emby_url: 'https://emby.example/web/index.html#!/item?id=emby-abc',
      },
    ]
    carouselState.currentTrailer.value = carouselState.queue.value[0]
    carouselState.hasTrailer.value = true

    const wrapper = await mountView()
    await flushPromises()

    expect(wrapper.find('.pt-cr-info').exists()).toBe(true)
    expect(wrapper.find('.pt-cr-info').attributes('aria-label')).toContain('Trailer A')
  })

  it('renders the launch CTA as a <button>, not an <a> (retarget guard)', async () => {
    mockEnterRoom.mockResolvedValue({ event: setEvent({ scheduledOffsetMs: -1000 }) })
    flowState.canLaunch.value = true
    const wrapper = await mountView()
    await flushPromises()

    // Walk past the academy countdown synchronously.
    flowState.academyActive.value = false
    flowState.academyDone.value = true
    await flushPromises()

    const cta = wrapper.find('.pt-cr-launch-btn')
    expect(cta.exists()).toBe(true)
    expect(cta.element.tagName).toBe('BUTTON')
    expect(wrapper.find('a.pt-cr-launch-btn').exists()).toBe(false)
  })

  it('renders the poster when academyDone + currentMedia.poster_url is set', async () => {
    mockEnterRoom.mockResolvedValue({
      event: setEvent({
        scheduledOffsetMs: -1000,
        posterUrl: '/api/emby/image/emby-1?type=Primary',
      }),
    })
    flowState.canLaunch.value = true
    const wrapper = await mountView()
    await flushPromises()

    flowState.academyActive.value = false
    flowState.academyDone.value = true
    await flushPromises()

    const poster = wrapper.find('img.pt-cr-screen-poster')
    expect(poster.exists()).toBe(true)
    expect(poster.attributes('src')).toBe('/api/emby/image/emby-1?type=Primary')
    expect(wrapper.find('.pt-cr-screen-ready-text').exists()).toBe(false)
  })

  it('keeps the launch button enabled on the first step of a marathon (no advance gating)', async () => {
    // Previously the button gated on ``marathonProgress.ready`` which
    // is always ``false`` on step 0 (nobody has watched anything yet),
    // so the very first launch of every marathon was unclickable. The
    // button now opens the current film unconditionally — advance to
    // the next step is a separate concern (auto-advance / future
    // dedicated CTA), see the launch handler comment.
    const marathon = setEvent({ scheduledOffsetMs: -1000 })
    marathon.tmdb_ids = [
      { tmdb_id: 1, media_type: 'movie', title: 'A' },
      { tmdb_id: 2, media_type: 'movie', title: 'B' },
    ]
    mockEnterRoom.mockResolvedValue({ event: marathon })
    flowState.canLaunch.value = true
    marathonProgressState.progress.value = {
      is_marathon: true,
      current_step: 0,
      total_steps: 2,
      ready: false,
      participants: [],
      ineligible_count: 0,
    }
    marathonProgressState.ready.value = false

    const wrapper = await mountView()
    await flushPromises()
    flowState.academyDone.value = true
    await flushPromises()

    const cta = wrapper.find('.pt-cr-launch-btn')
    expect(cta.exists()).toBe(true)
    expect(cta.attributes('disabled')).toBeUndefined()
  })

  it.each(['not_member', 'forbidden'])(
    'opens the window of the event, where it can be accepted, on %s',
    async code => {
      vi.spyOn(console, 'error').mockImplementation(() => {})
      mockEnterRoom.mockRejectedValue(new Error(code))

      const wrapper = await mountView()
      await flushPromises()

      expect(mockRouterReplace.mock.calls).toEqual([
        [{ name: 'portal-home', query: { open: 'event', event: 42 } }],
      ])
      expect(mockShowToast).not.toHaveBeenCalled()
      expect(wrapper.find('.pt-cr-stage').exists()).toBe(false)
    },
  )

  it.each(['removed_user', 'event_cancelled', 'event_ended', 'not_found'])(
    'goes home and says why on %s, without showing the room',
    async code => {
      vi.spyOn(console, 'error').mockImplementation(() => {})
      mockEnterRoom.mockRejectedValue(new Error(code))

      const wrapper = await mountView()
      await flushPromises()

      expect(mockGetOne).not.toHaveBeenCalled()
      expect(wrapper.find('.pt-cr-stage').exists()).toBe(false)
      expect(mockShowToast.mock.calls).toEqual([[`portal.cinema.errors.${code}`, 'warn']])
      expect(mockRouterReplace).toHaveBeenCalledWith({ name: 'portal-home' })
      expect(presence.eventId.value).toBeNull()
    },
  )

  it('goes home when the event looked at from the outside turns out to be over', async () => {
    // The cutoff may pass between the two answers: no zombie seats.
    mockEnterRoom.mockRejectedValue(new Error('room_full'))
    mockGetOne.mockResolvedValue({ ...setEvent(), is_terminated: true })

    await mountView()
    await flushPromises()

    expect(mockShowToast.mock.calls).toEqual([['portal.cinema.errors.event_ended', 'warn']])
    expect(mockRouterReplace).toHaveBeenCalledWith({ name: 'portal-home' })
  })

  it('says the room is full, once, and shows it all the same', async () => {
    mockEnterRoom.mockRejectedValue(new Error('room_full'))
    mockGetOne.mockResolvedValue(setEvent())

    const wrapper = await mountView()
    await flushPromises()

    expect(mockShowToast.mock.calls).toEqual([['portal.cinema.errors.room_full', 'info']])
    expect(wrapper.find('.pt-cr-stage').exists()).toBe(true)
    expect(presence.eventId.value).toBeNull()
    expect(mockRouterReplace).not.toHaveBeenCalled()
  })

  it('announces a seated member only, and shows out the one removed since', async () => {
    mockEnterRoom.mockResolvedValue({ event: setEvent() })
    const wrapper = await mountView()
    expect(presence.eventId.value).toBeNull()
    await flushPromises()
    expect(presence.eventId.value).toBe(42)

    presence.onShownOut('removed_user')
    await flushPromises()

    expect(presence.eventId.value).toBeNull()
    expect(wrapper.find('.pt-cr-stage').exists()).toBe(false)
    expect(mockShowToast.mock.calls).toEqual([['portal.cinema.errors.removed_user', 'warn']])
  })

  it('offers to try again when the room could not open', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    mockEnterRoom.mockRejectedValueOnce(new Error('http_502'))
    mockEnterRoom.mockResolvedValue({ event: setEvent() })
    const wrapper = await mountView()
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toBe('portal.cinema.errors.load_failed')
    expect(marathonProgressState.start).not.toHaveBeenCalled()

    await wrapper.get('.pt-cr-failed button').trigger('click')
    await flushPromises()

    expect(wrapper.find('.pt-cr-failed').exists()).toBe(false)
    expect(wrapper.find('.pt-cr-stage').exists()).toBe(true)
    expect(marathonProgressState.start).toHaveBeenCalledOnce()
  })

  it('falls back to the title when academyDone but no poster is set', async () => {
    mockEnterRoom.mockResolvedValue({
      event: setEvent({ scheduledOffsetMs: -1000, posterUrl: '' }),
    })
    flowState.canLaunch.value = true
    const wrapper = await mountView()
    await flushPromises()

    flowState.academyActive.value = false
    flowState.academyDone.value = true
    await flushPromises()

    expect(wrapper.find('img.pt-cr-screen-poster').exists()).toBe(false)
    expect(wrapper.find('.pt-cr-screen-ready-text').text()).toBe('Pinned Movie')
  })
})
