/**
 * A line of the changelog finds its topic from the page it names, alike in both languages:
 * the menu of a French administrator and that of an English one hold the same lines.
 */
import { describe, expect, it } from 'vitest'
import { CHANGELOG_SIDE, TOPIC_ORDER, TOPIC_RULES } from '@/constants/changelog'
import { byPage, inPieces, linesOf, readLine, topicEntries, topicOf } from '@/utils/changelog'

const { ADMIN, PORTAL } = CHANGELOG_SIDE

describe('topicOf', () => {
  it.each([
    [ADMIN, 'Statistiques', 'Statistics', 'stats'],
    [ADMIN, 'Gestionnaire', 'Media Manager', 'library'],
    [ADMIN, 'Doublons et retrait de pistes', 'Duplicates and track removal', 'library'],
    [ADMIN, 'Sous-titres', 'Subtitles', 'subtitles'],
    [ADMIN, 'Utilisateurs portail (admin)', 'Portal users (admin)', 'users'],
    [ADMIN, 'Cloche du portail', 'Portal bell', 'notifications'],
    [ADMIN, 'Paramètres du portail', 'Portal settings', 'portal'],
    [ADMIN, 'Sauvegardes', 'Backups', 'security'],
    [ADMIN, "Assistant d'installation", 'Setup wizard', 'system'],
    [ADMIN, 'Identité visuelle', 'Branding', 'interface'],
    [PORTAL, "Jours d'affilée", 'Days in a row', 'trophies'],
    [PORTAL, 'Trophées de genres', 'Genre trophies', 'trophies'],
    [PORTAL, "Quoi de neuf aujourd'hui ?", "Today's digest", 'home'],
    [PORTAL, 'Soirées ciné', 'Movie nights', 'nights'],
    [PORTAL, "Fiche d'un titre", 'Title page', 'titles'],
    [PORTAL, 'Données personnelles', 'Personal data', 'account'],
    [PORTAL, 'Pseudos', 'Usernames', 'profile'],
    [PORTAL, 'Rétrospective', 'Year in review', 'profile'],
    [PORTAL, 'Mes listes', 'My lists', 'lists'],
    [PORTAL, 'Problèmes', 'Issues', 'help'],
    [PORTAL, 'Nombres', 'Numbers', 'interface'],
  ])('%s: « %s » and "%s" are %s', (side, french, english, topic) => {
    expect([topicOf(french, side), topicOf(english, side)]).toEqual([topic, topic])
  })

  it('shows every topic a rule can give', () => {
    for (const side of [ADMIN, PORTAL])
      expect([...TOPIC_ORDER[side]].sort()).toEqual(
        [...TOPIC_RULES[side].map(rule => rule.id), 'interface'].sort(),
      )
  })
})

describe('readLine', () => {
  it('sets the page apart from the text, which then starts a sentence', () => {
    expect(readLine('Statistiques — épisodes comptés une fois.', ADMIN)).toEqual({
      page: 'Statistiques',
      text: 'Épisodes comptés une fois.',
      topic: 'stats',
    })
  })

  it('keeps whole a line whose dash comes after a sentence, or that has none', () => {
    const long = 'Trophées « Premier essai » et « Second essai de tous » — en pause deux semaines.'
    expect(readLine(long, PORTAL)).toEqual({ page: '', text: long, topic: 'trophies' })
    expect(readLine('Nouveau départ', ADMIN)).toMatchObject({ page: '', text: 'Nouveau départ' })
  })
})

describe('the lines of a version', () => {
  it('come kind by kind, what is to do first, whatever the order they were written in', () => {
    const lines = linesOf({ Fixed: ['Aide — a'], Action: ['Aide — b'], Added: ['Aide — c'] }, ADMIN)
    expect(lines.map(line => [line.kind, line.text])).toEqual([
      ['action', 'B'],
      ['added', 'C'],
      ['fixed', 'A'],
    ])
    expect(linesOf(null, ADMIN)).toEqual([])
  })

  it('gather the topics too small for an entry, unless there is a single one', () => {
    const some = (topic, count) => Array.from({ length: count }, () => ({ topic }))
    const lines = [...some('system', 5), ...some('stats', 1), ...some('users', 2)]
    expect(topicEntries(lines, ADMIN)).toEqual([
      { id: 'system', topics: ['system'] },
      { id: 'others', topics: ['stats', 'users'] },
    ])
    expect(topicEntries([...some('system', 5), ...some('stats', 1)], ADMIN)).toEqual([
      { id: 'stats', topics: ['stats'] },
      { id: 'system', topics: ['system'] },
    ])
  })

  it('stay together page by page, the longest page first', () => {
    const lines = ['a', 'b', 'a', 'c', 'b', 'a'].map((page, n) => ({ page, n }))
    expect(byPage(lines).map(line => `${line.page}${line.n}`)).toEqual([
      'a0',
      'a2',
      'a5',
      'b1',
      'b4',
      'c3',
    ])
  })
})

it('sets apart what is written as code', () => {
  expect(inPieces('`A_NAME` ne règle plus `B`.')).toEqual([
    { words: 'A_NAME', code: true },
    { words: ' ne règle plus ', code: false },
    { words: 'B', code: true },
    { words: '.', code: false },
  ])
})
