/**
 * The card of the full recalculation, with the real texts: what each button waits for, how each work
 * ends, what is said of each trophy, and a secret one whose reason is only shown once asked for.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { reactive } from 'vue'
import { mount, flushPromises } from '@vue/test-utils'

const api = {
  getFullRecalc: vi.fn(),
  getFullRecalcReadiness: vi.fn(),
  getFullRecalcSimulation: vi.fn(),
  simulateFullRecalc: vi.fn(),
  applyFullRecalc: vi.fn(),
  undoFullRecalc: vi.fn(),
}
const confirm = vi.fn()
const apiPatch = vi.fn()
const apiPost = vi.fn()
vi.mock('@/composables/portal/usePortalAdminDebug', () => ({ usePortalAdminDebug: () => api }))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => confirm }))
vi.mock('@/composables/useApi', async original => ({
  ...(await original()),
  useApi: () => ({ apiPatch, apiPost }),
}))

import AdminDebugFullRecalc from '@/components/portal/admin/AdminDebugFullRecalc.vue'
import i18n, { applyLocaleEphemeral } from '@/i18n'
import { DEFAULT_PAGE_SIZE } from '@/constants/pagination'

const AS_OF = '2026-03-10T12:00:00+00:00'
const READY = {
  zone_chosen: true,
  portal_closed: true,
  libraries_known: true,
  has_tmdb: true,
  series_scanned: true,
  watched_left: 0,
  languages_left: 0,
  gone_series_left: 0,
}
const TROPHIES = [
  ['movie_buff_5', 'movieBuff', 5, 5, false, 'watch_movies', {}],
  ['secret_classic', 'secretClassic', 3, 1, true, 'secret_classic', { year: '1980' }],
  [
    'season_binge_1',
    'seasonBinge',
    1,
    3,
    false,
    'season_binge',
    { episodes: 3, hours: 24, days: 14 },
  ],
].map(([id, name, tier, tiers, secret, rule, values]) => ({
  id,
  name_key: `portal.achievements.${name}`,
  tier,
  tiers,
  secret,
  threshold: 1,
  how_to: { rule, values },
}))
const member = (id, more = {}) => ({
  user_id: id,
  username: `member-${id}`,
  display_name: `Member ${id}`,
  xp: 100,
  xp_after: 100,
  level: 1,
  level_after: 1,
  given: [],
  redated: [],
  taken: [],
  kept: [],
  not_reviewed: [],
  lower: [],
  takes_off: [],
  series_to_find: 0,
  ...more,
})
const ALICE = member(1, {
  username: 'alice',
  display_name: 'Alice',
  xp_after: 40,
  level: 2,
  taken: [
    { achievement_id: 'movie_buff_5', found: 412, asked: 500, reason: 'films' },
    { achievement_id: 'secret_classic', found: 0, asked: 1, reason: 'condition_not_met' },
  ],
  kept: [{ achievement_id: 'season_binge_1', reason: 'gift' }],
})
const simulation = (rows = [ALICE], more = {}) => ({
  as_of: AS_OF,
  plan: 'plan',
  players: 3,
  players_changed: rows.length,
  given: 0,
  redated: 0,
  taken: 2,
  kept: 1,
  not_reviewed: 0,
  xp_before: 100,
  xp_after: 40,
  levels_up: 0,
  levels_down: 1,
  taken_from: [
    { achievement_id: 'secret_classic', members: 1, holders: 4 },
    { achievement_id: 'movie_buff_5', members: 1, holders: 1 },
  ],
  broken: [],
  rows,
  ...more,
})
const job = (work, state, more = {}) => ({
  work,
  state,
  as_of: AS_OF,
  step: 'planning',
  done: 0,
  total: 0,
  error: null,
  result: null,
  ...more,
})

let wrapper
async function card({ status = {}, readiness = READY, found = null } = {}) {
  api.getFullRecalc.mockResolvedValue({
    awaited_since: AS_OF,
    undoable: null,
    has_simulation: Boolean(found),
    job: found ? job('simulate', 'done') : null,
    ...status,
  })
  api.getFullRecalcReadiness.mockResolvedValue(readiness)
  api.getFullRecalcSimulation.mockResolvedValue(found)
  const revealed = reactive(new Set())
  wrapper = mount(AdminDebugFullRecalc, {
    attachTo: document.body,
    props: { trophies: TROPHIES, revealed, onReveal: id => revealed.add(id) },
    global: { plugins: [i18n], mocks: { $t: i18n.global.t }, stubs: { teleport: false } },
  })
  await flushPromises()
  return wrapper
}
const button = name => wrapper.findAll('button').find(one => one.text() === name)
const said = () => wrapper.find('.rou').text()

describe('AdminDebugFullRecalc', () => {
  beforeEach(async () => {
    vi.resetAllMocks()
    await applyLocaleEphemeral('en')
    vi.spyOn(console, 'error').mockImplementation(() => {})
  })
  afterEach(() => wrapper.unmount())

  it.each([
    [{}, 'To do once after the update'],
    [{ awaited_since: null, imported_since: AS_OF }, 'A history was imported'],
    [{ undoable: { as_of: AS_OF, until: AS_OF } }, 'could not read every member'],
    [
      { awaited_since: null, undoable: { as_of: AS_OF, until: AS_OF } },
      'Last recalculation: March 10, 2026',
    ],
    [{ awaited_since: null }, 'Nothing is waiting'],
  ])('says what is awaited: %o', async (status, text) => {
    await card({ status })
    expect(wrapper.text()).toContain(text)
  })

  it('waits for a simulation, a time zone and a closed portal to apply', async () => {
    await card()
    expect(button('Simulate').attributes('disabled')).toBeUndefined()
    expect(button('Apply').attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('Simulate first.')
    wrapper.unmount()

    await card({ found: simulation(), readiness: { ...READY, zone_chosen: false } })
    expect(button('Apply').attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('A time zone is needed first.')
    wrapper.unmount()

    await card({ found: simulation(), readiness: { ...READY, portal_closed: false } })
    expect(button('Apply').attributes('disabled')).toBeDefined()
    wrapper.unmount()

    await card({ found: simulation() })
    expect(button('Apply').attributes('disabled')).toBeUndefined()
  })

  it('undoes a recalculation, once, with the portal closed', async () => {
    const undoable = { as_of: AS_OF, until: '2026-04-09T12:00:00+00:00' }
    await card({ status: { undoable }, readiness: { ...READY, portal_closed: false } })
    expect(button('Undo the recalculation').attributes('disabled')).toBeDefined()
    wrapper.unmount()

    await card({ status: { undoable } })
    expect(wrapper.text()).toContain('Possible until April 9, 2026.')
    confirm.mockResolvedValue(true)
    api.undoFullRecalc.mockResolvedValue({ job: job('undo', 'running'), undoable })
    await button('Undo the recalculation').trigger('click')
    await flushPromises()
    expect(api.undoFullRecalc).toHaveBeenCalledWith(AS_OF)
    // « Cancel » would answer either way.
    expect(confirm.mock.calls[0][0]).toMatchObject({
      confirmLabel: 'Undo the recalculation',
      cancelLabel: 'Close',
    })
  })

  it('lists what is not ready, and closes the portal from there', async () => {
    await card({
      readiness: {
        ...READY,
        portal_closed: false,
        series_scanned: false,
        watched_left: 1240,
        gone_series_left: null,
      },
    })
    const text = wrapper.find('details').text()
    expect(text).toContain('4 things to look at')
    expect(text).toContain('1,240 more to ask TMDB about')
    expect(text).toContain('as soon as the libraries are known')

    confirm.mockResolvedValue(false)
    await button('Put it in maintenance').trigger('click')
    await flushPromises()
    expect(apiPatch).not.toHaveBeenCalled()
    confirm.mockResolvedValue(true)
    await button('Put it in maintenance').trigger('click')
    await flushPromises()
    expect(apiPatch).toHaveBeenCalledWith('/api/portal/admin/maintenance', { enabled: true })
    await button('Launch it now').trigger('click')
    await flushPromises()
    expect(apiPost).toHaveBeenCalledWith('/api/scheduler/tasks/watchlist_scan/run', {})
    expect(wrapper.find('[data-line="series"]').text()).toContain('asked for')
  })

  it('says one thing of TMDB without its key', async () => {
    await card({ readiness: { ...READY, has_tmdb: false, series_scanned: false } })
    const lines = wrapper.findAll('[data-line]').map(line => line.attributes('data-line'))
    expect(lines).toEqual(['zone', 'portal', 'libraries', 'tmdb', 'languages'])
  })

  it('says why a trophy goes, and of a secret one only once asked', async () => {
    await card({ found: simulation() })
    await wrapper.find('.rme-head').trigger('click')
    const [films, secret] = wrapper.findAll('[data-part="taken"] .rtr')
    expect(films.text()).toContain('Movies watched to the end: 412 of 500.')
    expect(secret.text()).toContain('Secret trophy')
    expect(secret.text()).not.toContain('No play meets')

    await secret.find('button').trigger('click')
    await flushPromises()
    expect(secret.text()).toContain('No play meets the condition. Finish a movie')
    expect(document.activeElement).toBe(secret.find('.rtr-text').element)
    const kept = wrapper.find('[data-part="kept"]')
    expect(kept.find('h5').text()).toBe('Kept, and why')
    expect(kept.text()).toContain('Given by hand')
  })

  it('names the tier of a trophy that has several, and none of one that stands alone', async () => {
    await card({ found: simulation() })
    await wrapper.find('.rme-head').trigger('click')
    const tags = place => wrapper.findAll(place).map(row => row.find('.pt-debug-ach-tag').exists())
    expect(tags('[data-part="taken"] .rtr')).toEqual([true, false])
    expect(tags('[data-list="taken"] .rsu-row').sort()).toEqual([false, true])
    expect(wrapper.text()).toContain('Tier 5')
    expect(wrapper.text()).not.toContain('Tier 3')
  })

  it('leaves a trophy to a member, and says what is counted again', async () => {
    await card({ found: simulation() })
    await wrapper.find('.rme-head').trigger('click')
    await wrapper.find('[data-part="taken"] input').setValue(true)
    expect(wrapper.text()).toContain('Kept because you asked: 1.')
    confirm.mockResolvedValue(true)
    api.applyFullRecalc.mockResolvedValue({ job: job('apply', 'running'), has_simulation: true })
    await button('Apply').trigger('click')
    await flushPromises()
    expect(api.applyFullRecalc).toHaveBeenCalledWith(AS_OF, 'plan', [
      { user_id: 1, achievement_id: 'movie_buff_5' },
    ])
    // The button went off with the focus: the card keeps the place of the keyboard.
    expect(document.activeElement).toBe(wrapper.element)
  })

  it('shows first a trophy taken from more than half of who holds it', async () => {
    await card({ found: simulation() })
    const rows = wrapper.findAll('[data-list="taken"] .rsu-row').map(row => row.text())
    expect(rows[0]).toContain('1 of 1')
    expect(rows[1]).toContain('1 of 4')
    expect(wrapper.text()).toContain('To look at first')
  })

  it('shows some of the members at a time, searched by name and filtered', async () => {
    const rows = [
      ALICE,
      ...Array.from({ length: 2 * DEFAULT_PAGE_SIZE }, (_, n) => member(n + 2)),
      member(99, { display_name: 'Noël', level_after: 3 }),
    ]
    await card({ found: simulation(rows) })
    const names = () => wrapper.findAll('.rme-name').map(one => one.text())
    expect(names()).toHaveLength(DEFAULT_PAGE_SIZE)
    await button(`Show ${DEFAULT_PAGE_SIZE} more members`).trigger('click')
    await flushPromises()
    expect(names()).toHaveLength(2 * DEFAULT_PAGE_SIZE)
    expect(document.activeElement).toBe(wrapper.findAll('.rme-head')[DEFAULT_PAGE_SIZE].element)
    await button('Show 2 more members').trigger('click')
    expect(names()).toHaveLength(rows.length)

    await wrapper.find('input[type="search"]').setValue('noel')
    expect(names()).toEqual(['Noël'])
    await wrapper.find('input[type="search"]').setValue('')
    await wrapper.find('.rms select').setValue('down')
    expect(names()).toEqual(['Alice'])
    await wrapper.find('.rms select').setValue('taken')
    expect(names()).toEqual(['Alice'])
  })

  const RESULT = { players: 2, given: 3, taken: 1, redated: 4, spared: 1, gone: 1, broken: 0 }
  it.each([
    ['simulate', 'done', {}, ['nothing was written']],
    [
      'apply',
      'done',
      { result: { ...RESULT, backup: 'test.zip' } },
      [
        '2 members changed',
        'given: 3, taken back: 1, dated again: 4',
        'test.zip',
        'tell the members',
      ],
    ],
    [
      'apply',
      'done',
      { result: { ...RESULT, players: 0, spared: 0, gone: 0, backup: null } },
      ['nothing to change', 'open the portal again'],
    ],
    [
      'apply',
      'done',
      { result: { ...RESULT, players: 0, spared: 0, gone: 0, broken: 2, backup: null } },
      ['nobody changed', '2 members could not be read'],
    ],
    [
      'undo',
      'done',
      { result: { players: 1, gone: 0, left: 2, xp_left: 5 } },
      ['1 member has back', 'Trophies: 2, XP gains: 5'],
    ],
    ['apply', 'failed', { error: 'backup_incomplete' }, ['backup could not be made in full']],
    [
      'apply',
      'failed',
      { error: 'apply_uncertain', is_written: true },
      ['did not confirm', 'everything was written'],
    ],
    [
      'undo',
      'failed',
      { error: 'undo_uncertain', is_written: false },
      ['did not confirm', 'nothing was written'],
    ],
    ['simulate', 'interrupted', { is_written: false }, ['A restart cut the simulation']],
    ['apply', 'interrupted', { is_written: false }, ['before its end: nothing was written']],
    ['apply', 'interrupted', { is_written: true }, ['written in full']],
    ['undo', 'interrupted', { is_written: false }, ['before its end: nothing changed']],
    ['undo', 'interrupted', { is_written: true }, ['undone in full']],
  ])('tells how %s ended: %s %o', async (work, state, more, texts) => {
    await card({ status: { job: job(work, state, more) } })
    for (const text of texts) expect(said()).toContain(text)
    expect(said()).not.toMatch(/[{}]|recalc\./)
  })

  it('says how far it is, and holds every button back meanwhile', async () => {
    const running = job('apply', 'running', { step: 'writing', done: 30, total: 1200 })
    await card({ status: { job: running } })
    const bar = wrapper.find('[role="progressbar"]')
    expect(bar.attributes('aria-valuetext')).toBe('Member 30 of 1,200')
    expect(wrapper.find('.rpr-fill').attributes('style')).toContain('2.5%')
    expect(wrapper.text()).toContain('Writing the changes.')
    expect(wrapper.findAll('.rac button').every(one => one.element.disabled)).toBe(true)
    expect(wrapper.text()).not.toContain('Simulate first.')
    wrapper.unmount()

    await card({ status: { job: { ...running, step: 'waiting', done: 0, total: 0 } } })
    expect(wrapper.find('[role="progressbar"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('Waiting for what had begun before to end.')
  })

  it('says at once why nothing began', async () => {
    await card()
    api.simulateFullRecalc.mockRejectedValue(new Error('already_running'))
    await button('Simulate').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').text()).toContain('already running')
  })

  it('can be asked again when the server does not answer at first', async () => {
    await card()
    wrapper.unmount()
    api.getFullRecalc.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    wrapper = mount(AdminDebugFullRecalc, {
      props: { trophies: TROPHIES, revealed: new Set() },
      global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
    })
    await flushPromises()
    await button('Retry').trigger('click')
    await flushPromises()
    expect(button('Simulate')).toBeDefined()
  })
})
