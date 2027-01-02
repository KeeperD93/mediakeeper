import { beforeEach, describe, expect, it, vi } from 'vitest'

const { apiGet, apiPost, showToast } = vi.hoisted(() => ({
  apiGet: vi.fn(),
  apiPost: vi.fn(),
  showToast: vi.fn(),
}))

vi.mock('@/composables/useApi', () => ({
  useApi: () => ({ apiGet, apiPost }),
  resolveApiError: code => `told:${code}`,
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: key => key }) }))

import { useStatsUI } from '@/composables/useStatsUI'

const ALICE = { user_id: 'emby-alice', name: 'Alice' }
const BOB = { user_id: 'emby-bob', name: 'Bob' }

describe('useStatsUI, a member handed over to another', () => {
  beforeEach(async () => {
    vi.clearAllMocks()
    vi.spyOn(console, 'error').mockImplementation(() => {})
    apiGet.mockResolvedValue({ users: [ALICE, BOB] })
    await useStatsUI().openMergeModal(ALICE)
    useStatsUI().mergeModal.targetId = BOB.user_id
  })

  it('says who received the plays and closes', async () => {
    apiPost.mockResolvedValue({ merged: 3 })
    await useStatsUI().handleMerge()
    expect(showToast).toHaveBeenCalledWith('stats.userMerged', 'ok')
    expect(useStatsUI().mergeModal.open).toBe(false)
  })

  it('says why it was refused, and shows who is still there', async () => {
    apiPost.mockRejectedValue(new Error('user_not_found'))
    apiGet.mockResolvedValue({ users: [ALICE] })
    await useStatsUI().handleMerge()

    const { mergeModal, mergeTargets } = useStatsUI()
    expect(showToast).toHaveBeenCalledExactlyOnceWith('told:user_not_found', 'err')
    expect(mergeModal).toMatchObject({ open: true, source: ALICE, targetId: null })
    expect(mergeTargets.value).toEqual([])
  })
})
