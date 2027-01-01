import { describe, it, expect, vi, afterEach } from 'vitest'
import { ref } from 'vue'

vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: k => k }),
}))

import { applyLocaleEphemeral, getLocale } from '@/i18n'
import {
  levelBarPercent,
  levelFromXp,
  levelFloorXp,
  levelProgressText,
  useProfileXp,
  xpForLevel,
} from '@/composables/portal/useProfileXp'

import { localizedNumber } from '@/utils/localizedNumber'

// Monday → Sunday, as the server sends them; Sunday is the busiest day.
const busySunday = () => ref({ day_stats: [1, 0, 0, 0, 0, 0, 5].map(count => ({ count })) })

const labels = weekData => weekData.value.map(day => day.label)

describe('useProfileXp — days of the week', () => {
  const initial = getLocale()

  afterEach(async () => {
    await applyLocaleEphemeral(initial)
  })

  it('writes the days in French on a French profile, Monday first', async () => {
    await applyLocaleEphemeral('fr')
    const { weekData, topDay } = useProfileXp(ref({}), busySunday())

    expect(labels(weekData)).toEqual(['L', 'M', 'M', 'J', 'V', 'S', 'D'])
    expect(weekData.value.filter(day => day.top)).toEqual([weekData.value[6]])
    expect(topDay.value).toBe('Dimanche')
  })

  it('writes the days in English on an English profile, Monday first', async () => {
    await applyLocaleEphemeral('en')
    const { weekData, topDay } = useProfileXp(ref({}), busySunday())

    expect(labels(weekData)).toEqual(['M', 'T', 'W', 'T', 'F', 'S', 'S'])
    expect(topDay.value).toBe('Sunday')
  })

  it('follows a change of language', async () => {
    await applyLocaleEphemeral('fr')
    const { weekData, topDay } = useProfileXp(ref({}), busySunday())
    expect(topDay.value).toBe('Dimanche')

    await applyLocaleEphemeral('en')
    expect(topDay.value).toBe('Sunday')
    expect(labels(weekData)[0]).toBe('M')
  })

  it('keeps the seven labels without any play', async () => {
    await applyLocaleEphemeral('en')
    const { weekData, topDay } = useProfileXp(ref({}), ref({ day_stats: null }))

    expect(labels(weekData)).toEqual(['M', 'T', 'W', 'T', 'F', 'S', 'S'])
    expect(weekData.value.every(day => day.pct === 0 && !day.top)).toBe(true)
    expect(topDay.value).toBe('—')
  })
})

describe('xpForLevel', () => {
  // Same table as the server test of xp_for_level.
  it.each([
    [1, 100],
    [16, 13_600],
    [50, 127_500],
  ])('level %i takes %i XP, as on the server', (level, xp) => {
    expect(xpForLevel(level)).toBe(xp)
  })
})

describe('levelFromXp', () => {
  it('follows the server at both sides of each step', () => {
    for (const [xp, level] of [
      [0, 1],
      [299, 1],
      [300, 2],
      [999, 3],
      [1000, 4],
      [127499, 49],
      [127500, 50],
      [9000000, 50],
    ]) {
      expect(levelFromXp(xp), xp).toBe(level)
    }
  })
})

describe('levelBarPercent', () => {
  // Same table as the server test of level_bar_percent: halves round up on both sides.
  it.each([
    [1, 0, 0],
    [1, 50, 17],
    [2, 450, 50],
    [3, 500, 0],
    [3, 610, 3],
    [3, 650, 13],
    [3, 658, 15],
    [3, 998, 100],
    [50, 127_500, 100],
  ])('level %i at %i XP reads %i %%', (level, xp, percent) => {
    expect(levelBarPercent(level, xp)).toBe(percent)
    const { xpPercent } = useProfileXp(ref({ level, xp }), ref(null))
    expect(xpPercent.value).toBe(percent)
  })
})

describe('useProfileXp — level bar', () => {
  it('starts the first level at 0 XP, like the server', () => {
    expect(levelFloorXp(1)).toBe(0)
    expect(levelFloorXp(2)).toBe(300)
  })

  it('moves the bar from the first XP at level 1', () => {
    const { xpPercent } = useProfileXp(ref({ level: 1, xp: 50 }), ref(null))
    expect(xpPercent.value).toBe(17)
  })

  // The words of the daily digest: xp_into_level, out of xp_next_level - xp_current_level.
  it.each([
    [1, 50, '50 / 300 XP'],
    [3, 790, '190 / 400 XP'],
    [2, 250, '0 / 300 XP'],
    [50, 130_000, `${localizedNumber(130_000)} XP`],
  ])('writes level %i at %i XP from the start of the level: %s', (level, xp, text) => {
    expect(levelProgressText(level, xp)).toBe(text)
  })

  it('measures a higher level from its own floor', () => {
    const { xpPercent } = useProfileXp(ref({ level: 2, xp: 450 }), ref(null))
    expect(xpPercent.value).toBe(50)
  })
})
