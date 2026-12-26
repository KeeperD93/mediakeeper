/** What a poll says of itself: who will see what, how its answers add up, when it ends. */
import { describe, expect, it } from 'vitest'
import i18n from '@/i18n'
import { aPoll } from '@/__tests__/pollFixtures'
import { countKey, pollEnd, pollRows, privacyText, shareOf } from '../polls'

const HIDDEN = { results_visible: false, names_visible: false }

describe('who will see what', () => {
  const key = name => `portal.polls.${name}`

  it.each([
    [{ anonymous: true, names_visible: false }, 'anonymous', true],
    [{ anonymous: true, ...HIDDEN }, 'anonymousHidden', true],
    [{}, 'named', false],
    [{ names_visible: false }, 'namesToAdmins', true],
    [HIDDEN, 'hidden', false],
  ])('says it for %o, and when it can be guessed all the same', (settings, seen, guessable) => {
    for (const [kind, options] of Object.entries({ choice: ['Comedy', 'Drama'], written: [] })) {
      const said = [key(`privacy.${kind}.${seen}`), ...(guessable ? [key('guessable')] : [])]
      expect(privacyText(aPoll({ ...settings, options }), name => name)).toBe(said.join(' '))
    }
  })
})

describe('the answers', () => {
  it('counts votes, voters when several can be chosen, answers when they are written', () => {
    expect(countKey(aPoll())).toBe('portal.polls.count.votes')
    expect(countKey(aPoll({ multiple: true }))).toBe('portal.polls.count.voters')
    expect(countKey(aPoll({ options: [], free_text: true }))).toBe('portal.polls.count.answers')
  })

  it('gives shares of the voters, and none without a voter', () => {
    expect(shareOf(2, 3)).toBe(67)
    expect(shareOf(0, 0)).toBe(0)
  })

  it('puts the answer to write last, and unfolds it alone when nobody is named', () => {
    const rows = pollRows(
      aPoll({ free_text: true, votes: [2, 0, 1], voters: 3, shows_names: false, anonymous: true }),
      'Other',
    )
    expect(rows.map(row => [row.label, row.votes, row.unfolds])).toEqual([
      ['Comedy', 2, false],
      ['Drama', 0, false],
      ['Other', 1, true],
    ])
  })

  it('unfolds every answer somebody chose when the names show', () => {
    expect(pollRows(aPoll({ votes: [3, 0] }), 'Other').map(row => row.unfolds)).toEqual([
      true,
      false,
    ])
  })
})

it('ends at the hour of the server, whatever the clock of the reader', () => {
  i18n.global.locale.value = 'fr'
  const now = Date.UTC(2026, 6, 12, 12)
  const ends = { ends_at: '2026-07-14T15:30:00Z' }
  expect(pollEnd(aPoll(ends), now)).toEqual({
    date: 'mardi 14 juillet à 18:30',
    leftKey: 'portal.dailyDigest.boost.left.days',
    left: 2,
  })
  // In the history, the year of another one.
  expect(pollEnd(aPoll(ends), Date.UTC(2027, 1, 1)).date).toBe('mardi 14 juillet 2026 à 18:30')
})
