/** The calendar of the portal: which events it still lists. */
import { describe, it, expect, vi, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { ref } from 'vue'
import i18n from '@/i18n'
import CalendarButton from '@/components/portal/CalendarButton.vue'
import { isKeyboardTrapped } from '@/composables/useFocusTrap'

vi.mock('@/composables/portal/usePortalAuth', async () => {
  const { ref } = await import('vue')
  return { usePortalAuth: () => ({ profile: ref({ user_id: 99, id: 99 }) }) }
})
const mockEvents = ref([])
vi.mock('@/composables/portal/useRooms', () => ({
  useRooms: () => ({ events: mockEvents, loading: ref(false), fetchAll: vi.fn() }),
}))
vi.mock('@/components/portal/follows/FollowedTitles.vue', () => ({
  default: {
    props: ['mediaType'],
    emits: ['open'],
    template: '<a class="reminders" @click="$emit(\'open\')">{{ mediaType }}</a>',
  },
}))

const HOUR_MS = 3_600_000
const evening = (id, title, startedHoursAgo, more = {}) => ({
  id,
  title,
  kind: 'private',
  status: 'scheduled',
  is_terminated: false,
  scheduled_at: new Date(Date.now() - startedHoursAgo * HOUR_MS).toISOString(),
  tmdb_ids: [{}, {}, {}],
  invitations: [{ user_id: 99, status: 'accepted' }],
  ...more,
})

describe('CalendarButton', () => {
  afterEach(() => (document.body.innerHTML = ''))

  it('keeps an evening as long as its room is open, and drops one that is over', async () => {
    mockEvents.value = [
      evening(1, 'Tomorrow', -24),
      evening(2, 'Marathon under way', 10),
      evening(3, 'Over since noon', 30, { is_terminated: true }),
      evening(4, 'Called off', -2, { status: 'cancelled', is_terminated: true }),
    ]
    const wrapper = mount(CalendarButton, {
      attachTo: document.body,
      global: { plugins: [i18n], stubs: { EventDetailModal: true, EventCreateModal: true } },
    })
    await flushPromises()
    await wrapper.find('button').trigger('click')
    await flushPromises()

    const text = document.body.textContent
    expect(text.indexOf('Marathon under way')).toBeGreaterThan(-1)
    expect(text.indexOf('Tomorrow')).toBeGreaterThan(text.indexOf('Marathon under way'))
    expect(text).not.toContain('Over since noon')
    expect(text).not.toContain('Called off')

    const under = [...document.querySelectorAll('.pt-cal-kind--under-way')]
    expect(
      under.map(tag => tag.closest('.pt-cal-item').querySelector('.pt-cal-title').textContent),
    ).toEqual(['Marathon under way'])
    wrapper.unmount()
  })

  it('holds the films waited for, and closes once one of them is opened', async () => {
    mockEvents.value = []
    const wrapper = mount(CalendarButton, {
      attachTo: document.body,
      global: { plugins: [i18n], stubs: { EventDetailModal: true } },
    })
    await wrapper.find('button').trigger('click')
    await flushPromises()

    const reminders = document.querySelector('.pt-cal-popup .reminders')
    expect(reminders.textContent).toBe('movie')
    reminders.click()
    await flushPromises()

    expect(document.querySelector('.pt-cal-popup')).toBeNull()
    wrapper.unmount()
  })

  it('tells a guest the host removed from one still invited', async () => {
    mockEvents.value = [
      evening(1, 'Mine', -24, { invitations: [{ user_id: 99, status: 'removed' }] }),
      evening(2, 'Yours', -48, { invitations: [{ user_id: 99, status: 'pending' }] }),
    ]
    const wrapper = mount(CalendarButton, {
      attachTo: document.body,
      global: { plugins: [i18n], stubs: { EventDetailModal: true, EventCreateModal: true } },
    })
    await flushPromises()
    await wrapper.find('button').trigger('click')
    await flushPromises()

    const status = document.querySelectorAll('.pt-cal-status-pill')
    expect([...status].map(dot => dot.title)).toEqual([
      i18n.global.t('portal.mkCalendar.status.removed'),
      i18n.global.t('portal.mkCalendar.status.pending'),
    ])
    wrapper.unmount()
  })

  it('holds the keyboard while its list is open, and gives it back with Escape', async () => {
    mockEvents.value = [evening(1, 'Tomorrow', -24)]
    const wrapper = mount(CalendarButton, {
      attachTo: document.body,
      global: { plugins: [i18n], stubs: { EventDetailModal: true, EventCreateModal: true } },
    })
    const trigger = wrapper.get('.pt-cal-trigger')
    expect(trigger.attributes('aria-expanded')).toBe('false')
    trigger.element.focus()
    await trigger.trigger('click')
    await flushPromises()

    const list = document.querySelector('.pt-cal-popup[role="dialog"][aria-modal="true"]')
    expect(document.activeElement).toBe(list)
    expect(document.getElementById(list.getAttribute('aria-labelledby')).textContent).toBe(
      'portal.mkCalendar.upcoming',
    )
    expect(trigger.attributes('aria-expanded')).toBe('true')
    expect(isKeyboardTrapped()).toBe(true)

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await flushPromises()

    expect(document.querySelector('.pt-cal-popup')).toBeNull()
    expect(document.activeElement).toBe(trigger.element)
    expect(isKeyboardTrapped()).toBe(false)
    wrapper.unmount()
  })
})
