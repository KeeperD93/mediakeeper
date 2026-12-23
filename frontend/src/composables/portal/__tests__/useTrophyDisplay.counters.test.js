/** The counters and the percentage follow what the server asks for, not every card shown. */
import { describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'

vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: key => key, te: () => true }),
}))

import { useTrophyDisplay } from '@/composables/portal/useTrophyDisplay'

const trophy = (id, fields = {}) => ({
  id,
  name_key: id,
  category: 'watching',
  tier: 1,
  secret: false,
  status: 'unlocked',
  required: true,
  ...fields,
})
const senior = (tier, status, required = true) =>
  trophy(`senior_${tier}`, { name_key: 'senior', category: 'dedication', tier, status, required })

const display = items => useTrophyDisplay(ref({ items }), ref({}))

describe('useTrophyDisplay, counters', () => {
  it('completes a family with the last tier asked for, and goes on showing the next one', () => {
    const { displayTrophies, countedTrophiesUnlocked, countedTrophiesTotal, globalProgressPct } =
      display([
        senior(1, 'unlocked'),
        senior(2, 'unlocked'),
        senior(3, 'locked', false),
        trophy('movies'),
      ])
    expect(displayTrophies.value.map(t => t.id)).toContain('senior_3')
    expect([countedTrophiesUnlocked.value, countedTrophiesTotal.value]).toEqual([2, 2])
    expect(globalProgressPct.value).toBe(100)
  })

  it('leaves a trophy nobody asks for out of both sides, held or not', () => {
    const counted = [trophy('movies'), trophy('series', { status: 'locked' })]
    for (const status of ['unlocked', 'secret']) {
      const { displayTrophies, categoriesWithStats, globalProgressPct } = display([
        ...counted,
        trophy('total', { secret: true, status, required: false }),
      ])
      expect(displayTrophies.value).toHaveLength(3)
      expect(globalProgressPct.value).toBe(50)
      const all = categoriesWithStats.value.find(cat => cat.id === 'all')
      expect([all.unlocked, all.total]).toEqual([1, 2])
    }
  })
})
