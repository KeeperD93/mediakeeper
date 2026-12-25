/** The wall opened on a trophy just won: that trophy stands there, not its family's next tier. */
import { describe, expect, it, vi } from 'vitest'
import { nextTick, ref } from 'vue'

vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: key => key, te: () => true }),
}))
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiPost: vi.fn() }) }))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ replaceProfile: vi.fn() }),
}))

import { useTrophyDisplay } from '@/composables/portal/useTrophyDisplay'

const tier = (n, status) => ({
  id: `test_family_${n}`,
  name_key: 'test.family',
  category: 'watching',
  tier: n,
  status,
  required: true,
})
const ITEMS = [
  tier(1, 'unlocked'),
  tier(2, 'unlocked'),
  tier(3, 'progress'),
  {
    id: 'test_secret',
    name_key: 'test.secret',
    category: 'secret',
    secret: true,
    tier: 4,
    status: 'unlocked',
  },
]
const ids = list => list.value.map(trophy => trophy.id).sort()

describe('useTrophyDisplay, opened on a trophy', () => {
  it('shows the tier won in the wall, and nowhere else', () => {
    const wall = useTrophyDisplay(ref({ items: ITEMS }), ref({}))
    expect(ids(wall.filteredTrophies)).toEqual(['test_family_3', 'test_secret'])
    const counted = wall.countedTrophiesUnlocked.value

    wall.openedTrophy.value = ITEMS[1]

    expect(ids(wall.filteredTrophies)).toEqual(['test_family_2', 'test_secret'])
    expect(ids(wall.displayTrophies)).toEqual(['test_family_3', 'test_secret'])
    expect(wall.countedTrophiesUnlocked.value).toBe(counted)
  })

  it('goes back to the next tier once the wall is closed', async () => {
    const wall = useTrophyDisplay(ref({ items: ITEMS }), ref({}))
    wall.openedTrophy.value = ITEMS[1]
    wall.showAllTrophies.value = true
    await nextTick()
    expect(ids(wall.filteredTrophies)).toContain('test_family_2')

    wall.showAllTrophies.value = false
    await nextTick()

    expect(ids(wall.filteredTrophies)).toEqual(['test_family_3', 'test_secret'])
  })
})
