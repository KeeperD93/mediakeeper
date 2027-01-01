/**
 * XP/level/time helpers for the profile page.
 *
 * Backend uses a quadratic XP curve: XP_for_level(n) = 50 * n * (n + 1).
 * Level 1 starts at 0 XP (levelFloorXp), level 2 = 300 XP, level 50 = 127 500 XP (cap).
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { MAX_LEVEL, MIN_LEVEL } from '@/constants/portal'
import { localizedDate } from '@/utils/datetime'
import { capitalize } from '@/utils/formatIntlLabel'
import { localizedNumber } from '@/utils/localizedNumber'

// Day 0 is Monday, as in day_stats: 2018-01-01 was a Monday.
const weekdayName = (index, weekday) => localizedDate(new Date(2018, 0, 1 + index), { weekday })
const TITLE_TIER_MAP = {
  1: 'common',
  2: 'uncommon',
  3: 'rare',
  4: 'epic',
  5: 'legendary',
  6: 'mythic',
}

export function xpForLevel(n) {
  return 50 * n * (n + 1)
}

/** Title a level carries, keyed under `portal.profile.titles` (server `title_for_level`). */
export function titleForLevel(level) {
  if (level >= 50) return 'legend'
  if (level >= 30) return 'master'
  if (level >= 20) return 'expert'
  if (level >= 12) return 'passionate'
  if (level >= 6) return 'regular'
  if (level >= 3) return 'amateur'
  return 'spectator'
}

/** Total XP at which a level starts: 0 for the first, the curve above it (server rule). */
export function levelFloorXp(level) {
  return level <= MIN_LEVEL ? 0 : xpForLevel(level)
}

/** The level a total of XP reaches (server rule: level_from_xp). */
export function levelFromXp(xp) {
  let level = MIN_LEVEL
  while (level < MAX_LEVEL && xpForLevel(level + 1) <= xp) level += 1
  return level
}

/**
 * Level-bar fill in whole percent, halves rounded up (server rule: level_bar_percent).
 * Integer maths: a float ratio can fall just under a .5 and shift the bar by one point.
 */
export function levelBarPercent(level, xp) {
  if (level >= MAX_LEVEL) return 100
  const floor = levelFloorXp(level)
  const span = Math.max(1, xpForLevel(level + 1) - floor)
  const into = Math.max(0, xp - floor)
  return Math.min(100, Math.floor((200 * into + span) / (2 * span)))
}

/**
 * What that bar shows, in figures, as the daily digest writes them: what was earned since the level
 * began, out of what it takes to leave it. The last level only has its total.
 */
export function levelProgressText(level, xp) {
  if (level >= MAX_LEVEL) return `${localizedNumber(xp)} XP`
  const floor = levelFloorXp(level)
  const into = localizedNumber(Math.max(0, xp - floor))
  return `${into} / ${localizedNumber(xpForLevel(level + 1) - floor)} XP`
}

export function formatTime(minutes, t) {
  if (!minutes) return '0h'
  if (minutes < 60) return `${minutes}m`
  const h = Math.floor(minutes / 60)
  if (h < 24) return `${h}h`
  const d = Math.floor(h / 24)
  return `${d}${t('stats.daysShort')} ${h % 24}h`
}

export function useProfileXp(profileData, stats) {
  const { t } = useI18n()

  const titleTierName = computed(() => TITLE_TIER_MAP[profileData.value?.title_tier] || 'common')

  const memberSince = computed(() => {
    const created = profileData.value?.created_at
    if (!created) return '—'
    const diff = Date.now() - new Date(created).getTime()
    return Math.max(1, Math.round(diff / (1000 * 60 * 60 * 24 * 30)))
  })

  const xpPercent = computed(() =>
    levelBarPercent(profileData.value?.level || MIN_LEVEL, profileData.value?.xp || 0),
  )

  // Bar chart of plays per day of week (Monday → Sunday).
  const weekData = computed(() => {
    const ds = stats.value?.day_stats
    if (ds && Array.isArray(ds) && ds.length === 7) {
      const maxVal = Math.max(...ds.map(d => d.count || 0), 1)
      const topIdx = ds.reduce(
        (best, d, i) => ((d.count || 0) > (ds[best].count || 0) ? i : best),
        0,
      )
      return ds.map((d, i) => ({
        label: weekdayName(i, 'narrow'),
        pct: Math.round(((d.count || 0) / maxVal) * 100),
        top: i === topIdx,
      }))
    }
    return Array.from({ length: 7 }, (_, i) => ({
      label: weekdayName(i, 'narrow'),
      pct: 0,
      top: false,
    }))
  })

  const topDay = computed(() => {
    const ds = stats.value?.day_stats
    if (ds && Array.isArray(ds) && ds.length === 7) {
      const topIdx = ds.reduce(
        (best, d, i) => ((d.count || 0) > (ds[best].count || 0) ? i : best),
        0,
      )
      if (ds[topIdx].count > 0) return capitalize(weekdayName(topIdx, 'long'))
    }
    return '—'
  })

  // Fun comparison for total watch time — "= 12 movies", "= 3 days", etc.
  const funTimeComparison = computed(() => {
    const h = Math.floor((stats.value?.total_minutes || 0) / 60)
    if (h < 2) return ''
    if (h < 24) return t('portal.profile.funTime.movies', { count: Math.round(h / 2) })
    const d = Math.floor(h / 24)
    if (d < 7) return t('portal.profile.funTime.days', { count: d })
    if (d < 30) return t('portal.profile.funTime.weeks', { count: Math.round(d / 7) })
    return t('portal.profile.funTime.months', { count: Math.round(d / 30) })
  })

  return {
    titleTierName,
    memberSince,
    xpPercent,
    weekData,
    topDay,
    funTimeComparison,
    formatTime: minutes => formatTime(minutes, t),
  }
}
