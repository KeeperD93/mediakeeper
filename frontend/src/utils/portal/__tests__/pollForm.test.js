/** What the form of a poll opens on, and what it sends. */
import { describe, expect, it } from 'vitest'
import { aPoll } from '@/__tests__/pollFixtures'
import { contentOf, formOf, newOption } from '../pollForm'

const filled = changes => ({ ...formOf(null), question: ' Which movie? ', ...changes })
const options = texts => texts.map(newOption)

describe('a new poll', () => {
  it('opens for a week, to everybody, with everything on show', () => {
    expect(contentOf(filled({ options: options([' Comedy ', '', 'Drama']) }), null)).toEqual({
      question: 'Which movie?',
      description: null,
      options: ['Comedy', 'Drama'],
      free_text: false,
      multiple: false,
      hours: 168,
      audience: 'everyone',
      anonymous: false,
      results_visible: true,
      names_visible: true,
      result_days: 7,
    })
  })

  it('never asks for what the server refuses: names without answers, a result nobody sees', () => {
    expect(contentOf(filled({ anonymous: true }), null)).toMatchObject({
      names_visible: false,
      result_days: 7,
    })
    expect(contentOf(filled({ visible: false }), null)).toMatchObject({
      results_visible: false,
      names_visible: false,
      result_days: null,
    })
  })

  it('leaves out what was typed for the other kind of poll', () => {
    const form = filled({ options: options(['Comedy', 'Drama']), multiple: true, written: true })
    expect(contentOf(form, null)).toMatchObject({ options: [], free_text: true, multiple: false })
  })
})

describe('a poll to correct', () => {
  it('opens on its own words and sends the revision that was read, never the settings', () => {
    const poll = aPoll({ description: 'Saturday.', free_text: true, multiple: true, revision: 4 })
    expect(contentOf(formOf(poll), poll)).toEqual({
      question: 'Which movie?',
      description: 'Saturday.',
      options: ['Comedy', 'Drama'],
      free_text: true,
      multiple: true,
      revision: 4,
    })
  })

  it('stays a written one', () => {
    const poll = aPoll({ options: [], free_text: true })
    expect(contentOf(formOf(poll), poll)).toMatchObject({ options: [], free_text: true })
  })
})
