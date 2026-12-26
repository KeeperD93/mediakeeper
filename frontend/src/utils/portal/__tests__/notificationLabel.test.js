import { describe, it, expect, vi } from 'vitest'
import { createI18n } from 'vue-i18n'
import {
  Bell,
  Film,
  Flag,
  ListPlus,
  Megaphone,
  MessageSquare,
  Target,
  TicketCheck,
} from 'lucide-vue-next'
import {
  iconComponentForNotification,
  labelForNotification,
} from '@/utils/portal/notificationLabel'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'

describe('iconComponentForNotification', () => {
  it('returns Bell for an empty or unknown type', () => {
    expect(iconComponentForNotification(null)).toBe(Bell)
    expect(iconComponentForNotification(undefined)).toBe(Bell)
    expect(iconComponentForNotification('')).toBe(Bell)
    expect(iconComponentForNotification('unknown_topic')).toBe(Bell)
  })

  it('maps each prefixed family to its dedicated Lucide glyph', () => {
    expect(iconComponentForNotification('event_invitation')).toBe(Film)
    expect(iconComponentForNotification('event_room_open')).toBe(Film)
    expect(iconComponentForNotification('request_approved')).toBe(Target)
    expect(iconComponentForNotification('ticket_created')).toBe(TicketCheck)
    expect(iconComponentForNotification('list_copied')).toBe(ListPlus)
    expect(iconComponentForNotification('chat_dm')).toBe(MessageSquare)
  })

  it('flags reported chat messages with the Flag glyph', () => {
    expect(iconComponentForNotification('chat_message_reported')).toBe(Flag)
  })

  it('uses Megaphone for admin broadcasts', () => {
    expect(iconComponentForNotification('admin_message')).toBe(Megaphone)
  })
})

describe('labelForNotification', () => {
  const t = (key, params) => (params ? `${key}|${Object.values(params).join(',')}` : key)

  it('renders admin messages through i18n with the payload title', () => {
    const label = labelForNotification(
      { type: 'admin_message', payload: { title: 'Maintenance' } },
      t,
    )
    expect(label).toBe('portal.notifications.tpl.adminMessage|Maintenance')
  })

  it('renders list notifications through i18n, not the raw type code', () => {
    expect(labelForNotification({ type: 'list_copied' }, t)).toBe(
      'portal.notifications.tpl.listCopied',
    )
    expect(labelForNotification({ type: 'list_contributor_added' }, t)).toBe(
      'portal.notifications.tpl.listContributorAdded',
    )
  })

  it.each([
    ['fr', 1, '"Test list" : 1 titre ajouté à votre liste'],
    ['fr', 3, '"Test list" : 3 titres ajoutés à votre liste'],
    ['en', 1, '"Test list": 1 title added to your list'],
    ['en', 3, '"Test list": 3 titles added to your list'],
  ])('counts the titles put in one of my lists (%s, %i)', (locale, count, told) => {
    const { t: say } = createI18n({ legacy: false, locale, messages: { fr, en } }).global
    const notif = { type: 'list_title_added', payload: { title: 'Test list', count } }

    expect(labelForNotification(notif, say)).toBe(told)
  })

  it('shows the reason of a rejected request when the admin gave one', () => {
    const spy = vi.fn(key => key)
    const notif = reason => ({
      type: 'request_rejected',
      payload: { title: 'Test Movie', reason },
    })

    labelForNotification(notif('Not released yet'), spy)
    labelForNotification(notif(null), spy)

    // Exact parameter names: a misnamed one would leave the reason blank on screen.
    expect(spy.mock.calls).toEqual([
      [
        'portal.notifications.tpl.requestRejectedReason',
        { title: 'Test Movie', reason: 'Not released yet' },
      ],
      ['portal.notifications.tpl.requestRejected', { title: 'Test Movie' }],
    ])
  })

  it('still falls back to the raw type for a genuinely unknown event', () => {
    expect(labelForNotification({ type: 'totally_unknown' }, t)).toBe('totally_unknown')
  })

  it('reads the trophy name as a key, in the reader of the day language', () => {
    const spy = vi.fn(key => (key === 'portal.achievements.requester' ? 'Demandeur' : key))

    labelForNotification(
      { type: 'achievement_unlocked', payload: { name_key: 'portal.achievements.requester' } },
      spy,
    )

    expect(spy).toHaveBeenCalledWith('portal.notifications.tpl.achievementUnlocked', {
      name: 'Demandeur',
    })
  })

  it('reads the XP of a month recap in the language of the app', () => {
    const spy = vi.fn(key => key)

    labelForNotification({ type: 'leaderboard_month', payload: { rank: 7, xp: 1240 } }, spy)

    const [, params] = spy.mock.calls[0]
    expect(params.rank).toBe(7)
    // Grouped, not a bare 1240: the figure follows the reader's language.
    expect(String(params.xp)).not.toBe('1240')
    expect(String(params.xp)).toMatch(/1.240/)
  })

  it('names the year there is to look back on', () => {
    const spy = vi.fn(key => key)

    labelForNotification({ type: 'year_in_review', payload: { year: 2026 } }, spy)

    // As it is written, never grouped into « 2 026 ».
    expect(spy).toHaveBeenCalledWith('portal.notifications.tpl.yearInReview', { year: 2026 })
  })

  it('names how many days a run at stake has behind it', () => {
    const spy = vi.fn(key => key)

    labelForNotification({ type: 'streak_at_risk', payload: { days: 12 } }, spy)

    expect(spy).toHaveBeenCalledWith('portal.notifications.tpl.streakAtRisk', { days: 12 })
  })

  it('names the rank of a top three standing', () => {
    const spy = vi.fn(key => key)

    labelForNotification({ type: 'leaderboard_top3', payload: { rank: 2 } }, spy)

    expect(spy).toHaveBeenCalledWith('portal.notifications.tpl.leaderboardTop3', { rank: 2 })
  })

  it('names the boost and what it multiplies', () => {
    const spy = vi.fn(key => key)

    labelForNotification(
      { type: 'xp_boost_started', payload: { name: 'Test Boost', multiplier: 2 } },
      spy,
    )

    expect(spy).toHaveBeenCalledWith('portal.notifications.tpl.xpBoostStarted', {
      name: 'Test Boost',
      multiplier: 2,
    })
  })

  it('names the level it was reached at', () => {
    const spy = vi.fn(key => key)

    labelForNotification({ type: 'level_up', payload: { level: 12 } }, spy)

    expect(spy).toHaveBeenCalledWith('portal.notifications.tpl.levelUp', { level: 12 })
  })

  it('an open room counts the minutes left as it is read, then only says it opened', () => {
    const start = new Date('2026-01-01T21:00:00Z')
    const row = {
      type: 'event_room_open',
      payload: { event_id: 3, title: 'Test Movie night', scheduled_at: start.toISOString() },
    }
    const readAt = minutesBefore => {
      vi.setSystemTime(start.getTime() - minutesBefore * 60000)
      const spy = vi.fn(key => key)
      labelForNotification(row, spy)
      return spy.mock.calls[0]
    }
    vi.useFakeTimers()

    const title = 'Test Movie night'
    expect(readAt(14.5)).toEqual(['portal.notifications.tpl.roomOpen', { title, minutes: 15 }])
    expect(readAt(3)).toEqual(['portal.notifications.tpl.roomOpen', { title, minutes: 3 }])
    expect(readAt(0)).toEqual(['portal.notifications.tpl.roomOpened', { title }])
    expect(readAt(-600)).toEqual(['portal.notifications.tpl.roomOpened', { title }])
    vi.useRealTimers()
  })

  it('a season of a requested series names the season and the title', () => {
    const spy = vi.fn(key => key)

    labelForNotification(
      { type: 'request_season_available', payload: { season: 2, title: 'Test Show' } },
      spy,
    )

    expect(spy).toHaveBeenCalledWith('portal.notifications.tpl.requestSeasonAvailable', {
      season: 2,
      title: 'Test Show',
    })
  })

  it('one title of a list names it, several only say how many', () => {
    const spy = vi.fn(key => key)

    labelForNotification({ type: 'list_item_available', payload: { title: 'Test Movie' } }, spy)
    labelForNotification({ type: 'list_item_available', payload: { count: 4 } }, spy)

    expect(spy.mock.calls).toEqual([
      ['portal.notifications.tpl.listItemAvailable', { title: 'Test Movie' }],
      ['portal.notifications.tpl.listItemsAvailable', { n: '4' }],
    ])
  })

  it('a genre arrival hands the count both to read and to pick the plural', () => {
    const spy = vi.fn(key => key)

    labelForNotification({ type: 'favorite_genre_added', payload: { count: 3 } }, spy)
    labelForNotification({ type: 'favorite_genre_added', payload: {} }, spy)

    expect(spy.mock.calls).toEqual([
      ['portal.notifications.tpl.favoriteGenreAdded', { n: '3' }, 3],
      ['portal.notifications.tpl.favoriteGenreAdded', { n: '0' }, 0],
    ])
  })

  it('counts the new episodes of a followed series', () => {
    const spy = vi.fn(key => key)

    labelForNotification(
      { type: 'followed_series_episodes', payload: { title: 'Test Show', count: 3 } },
      spy,
    )

    expect(spy).toHaveBeenCalledExactlyOnceWith(
      'portal.notifications.tpl.followedSeries',
      { title: 'Test Show', n: '3' },
      3,
    )
  })

  it('tells an awaited film that came out from one that landed', () => {
    const spy = vi.fn(key => key)
    const payload = { title: 'Test Movie' }

    labelForNotification({ type: 'awaited_film', payload }, spy)
    labelForNotification({ type: 'awaited_film', payload: { ...payload, in_library: true } }, spy)

    expect(spy.mock.calls).toEqual([
      ['portal.notifications.tpl.awaitedFilmOut', payload],
      ['portal.notifications.tpl.awaitedFilmArrived', payload],
    ])
  })
})
