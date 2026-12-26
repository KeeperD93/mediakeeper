/**
 * Portal admin → debug tools: the player picker reads its labels from the translations,
 * a list that fails to load says so, and the level field sends only the server's bounds.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const listUsers = vi.fn()
const getCatalogue = vi.fn()
const getMember = vi.fn()
const setLevel = vi.fn()
const grantXp = vi.fn()
const unlockAchievement = vi.fn()
const lockAchievement = vi.fn()
const recheckAllAchievements = vi.fn()
const getFullRecalc = vi.fn()
const getFullRecalcReadiness = vi.fn()
const showToast = vi.fn()
vi.mock('@/composables/portal/usePortalAdminDebug', () => ({
  usePortalAdminDebug: () => ({
    listUsers,
    getCatalogue,
    getMember,
    setLevel,
    grantXp,
    unlockAchievement,
    lockAchievement,
    recheckAllAchievements,
    getFullRecalc,
    getFullRecalcReadiness,
  }),
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => async () => true }))
vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key, named) => (named ? `${key}=${named.n}` : key) }),
}))
vi.mock('@/i18n', () => ({ getLocale: () => 'en' }))

import AdminDebug from '@/components/portal/admin/AdminDebug.vue'
import { TOAST_TYPE } from '@/constants/toast'

const USERS = [
  { user_id: 1, display_name: 'Alice', role: 'admin', level: 2, xp: 1300 },
  { user_id: 2, display_name: 'Bob', role: 'viewer', level: 1, xp: 0 },
]

async function mountPage() {
  const wrapper = mount(AdminDebug)
  await flushPromises()
  return wrapper
}

const openTab = (wrapper, id) =>
  wrapper
    .findAll('[role="tab"]')
    .find(tab => tab.text().startsWith(`portal.admin.debug.tabs.${id}`)) // a mark can follow
    .trigger('click')

async function mountWithBob() {
  listUsers.mockResolvedValue(USERS)
  const wrapper = await mountPage()
  await wrapper.findAll('select')[0].setValue(2)
  await flushPromises() // the actions wait for what Bob holds
  return wrapper
}

const buttonOf = (wrapper, key) =>
  wrapper.findAll('button').find(b => b.text() === `portal.admin.debug.${key}`)

// Picks Bob, then returns the level field and its button.
async function mountLevelTool() {
  const wrapper = await mountWithBob()
  const input = wrapper.find('input[placeholder="portal.admin.debug.levelTarget"]')
  return { input, button: buttonOf(wrapper, 'levelApply') }
}

describe('AdminDebug', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    getCatalogue.mockResolvedValue({ finished_means: {}, items: [] })
    getMember.mockResolvedValue({ xp: 0, level: 1, earns: true, items: [] })
    getFullRecalc.mockResolvedValue({ awaited_since: null, undoable: null, job: null })
    getFullRecalcReadiness.mockResolvedValue({
      watched_left: 0,
      languages_left: 0,
      gone_series_left: 0,
    })
  })

  it('labels each player with translated level and XP, and marks the admins', async () => {
    listUsers.mockResolvedValue(USERS)
    const options = (await mountPage()).findAll('option').map(o => o.text())
    expect(options).toContain(
      'Alice · common.administrator · portal.admin.debug.level=2 · portal.admin.debug.xp=1,300',
    )
    expect(options).toContain('Bob · portal.admin.debug.level=1 · portal.admin.debug.xp=0')
  })

  it('sends only whole levels from 1 to 50, like the server', async () => {
    setLevel.mockResolvedValue({ xp: 0, level: 1 })
    const { input, button } = await mountLevelTool()
    expect(input.attributes('min')).toBe('1')
    expect(input.attributes('max')).toBe('50')

    for (const typed of ['0', '-4', '51', '1.5', '']) {
      await input.setValue(typed)
      expect(button.attributes('disabled'), typed).toBeDefined()
      await button.trigger('click')
    }
    expect(setLevel).not.toHaveBeenCalled()

    for (const level of [1, 50]) {
      await input.setValue(String(level))
      expect(button.attributes('disabled')).toBeUndefined()
      await button.trigger('click')
      await flushPromises()
      expect(setLevel).toHaveBeenLastCalledWith(2, level)
    }
  })

  it('logs a failed level change and says so', async () => {
    const failure = new Error('http_500')
    setLevel.mockRejectedValue(failure)
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {})
    const { input, button } = await mountLevelTool()
    await input.setValue('3')
    await button.trigger('click')
    await flushPromises()
    expect(consoleError).toHaveBeenCalledWith('[AdminDebug.applyLevel]', failure)
    expect(showToast).toHaveBeenCalledWith('portal.admin.debug.errorGeneric', TOAST_TYPE.ERR)
  })

  it('logs the failures of the XP and trophy actions', async () => {
    const failure = new Error('http_500')
    for (const call of [grantXp, unlockAchievement, lockAchievement]) {
      call.mockRejectedValue(failure)
    }
    getCatalogue.mockResolvedValue({
      finished_means: {},
      items: ['test_trophy', 'test_held'].map(id => ({
        id,
        name_key: `test.${id}`,
        category: 'watch',
        tier: 1,
      })),
    })
    getMember.mockResolvedValue({
      xp: 0,
      level: 1,
      earns: true,
      items: [{ id: 'test_held', unlocked: true, unlocked_at: null, progress: 1, threshold: 1 }],
    })
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {})
    const wrapper = await mountWithBob()
    await wrapper.find('input[placeholder="portal.admin.debug.xpAmount"]').setValue('10')
    for (const key of ['xpApply', 'achievementUnlock', 'achievementLock']) {
      await buttonOf(wrapper, key).trigger('click')
      await flushPromises() // one action at a time
    }
    for (const action of ['applyXp', 'unlockAch', 'lockAch']) {
      expect(consoleError).toHaveBeenCalledWith(`[AdminDebug.${action}]`, failure)
    }
  })

  it('reads the members again once their XP moved', async () => {
    grantXp.mockResolvedValue({ xp: 10, level: 1 })
    const wrapper = await mountWithBob()
    listUsers.mockResolvedValue([{ ...USERS[1], xp: 10 }])
    await wrapper.find('input[placeholder="portal.admin.debug.xpAmount"]').setValue('10')
    await buttonOf(wrapper, 'xpApply').trigger('click')
    await flushPromises()
    expect(grantXp).toHaveBeenCalledWith(2, 10, null)
    expect(wrapper.text()).toContain('Bob · portal.admin.debug.level=1 · portal.admin.debug.xp=10')
  })

  it('keeps every tool on every player under Maintenance', async () => {
    listUsers.mockResolvedValue(USERS)
    const wrapper = await mountPage()
    expect(wrapper.text()).not.toContain('portal.admin.debug.recheckSection')
    await openTab(wrapper, 'maintenance')
    const titles = wrapper.findAll('h3').map(h => h.text())
    expect(titles).toEqual([
      'portal.admin.debug.recalc.title',
      'portal.admin.debug.recheckSection',
      'portal.admin.debug.resetForAllSection',
      'portal.admin.debug.zoneSection',
    ])
  })

  it('leaves a tool as it was after a look at another tab', async () => {
    listUsers.mockResolvedValue(USERS)
    let answer
    recheckAllAchievements.mockReturnValue(new Promise(resolve => (answer = resolve)))
    const wrapper = await mountPage()
    await openTab(wrapper, 'maintenance')
    await buttonOf(wrapper, 'recheckApply').trigger('click')
    await openTab(wrapper, 'members')
    await openTab(wrapper, 'maintenance')
    const running = buttonOf(wrapper, 'recheckRunning')
    expect(running.attributes('disabled')).toBeDefined()

    await openTab(wrapper, 'members')
    answer({ users_processed: 2, users_with_new_unlocks: 1, total_new_unlocks: 3 })
    await flushPromises()
    expect(listUsers).toHaveBeenCalledTimes(2) // read again, whatever tab is shown
    await openTab(wrapper, 'maintenance')
    expect(wrapper.text()).toContain('portal.admin.debug.recheckResult')
  })

  it('holds the check of everybody back while a full recalculation is awaited', async () => {
    listUsers.mockResolvedValue(USERS)
    const told = { awaited_since: null, imported_since: null, undoable: null, job: null }
    getFullRecalc.mockResolvedValue(told)
    const wrapper = await mountPage()
    await openTab(wrapper, 'maintenance')
    await flushPromises()
    expect(buttonOf(wrapper, 'recheckApply').attributes('disabled')).toBeUndefined()
    expect(wrapper.text()).not.toContain('recheckWaits')
    wrapper.unmount()

    for (const since of ['awaited_since', 'imported_since']) {
      getFullRecalc.mockResolvedValue({ ...told, [since]: '2026-03-10T12:00:00+00:00' })
      const awaited = await mountPage()
      await openTab(awaited, 'maintenance')
      await flushPromises()
      const button = buttonOf(awaited, 'recheckApply')
      expect(button.attributes('disabled'), since).toBeDefined()
      expect(awaited.find(`[id="${button.attributes('aria-describedby')}"]`).text()).toBe(
        'portal.admin.debug.recheckWaits',
      )
      expect(awaited.find('.mk-tab-badge').text()).toBe('!')
      awaited.unmount()
    }
  })

  it('says so when the player list fails to load', async () => {
    listUsers.mockRejectedValue(new Error('http_500'))
    vi.spyOn(console, 'error').mockImplementation(() => {})
    await mountPage()
    expect(showToast).toHaveBeenCalledWith('portal.admin.debug.errorGeneric', TOAST_TYPE.ERR)
  })
})
