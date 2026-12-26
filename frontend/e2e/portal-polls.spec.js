// A poll in the daily digest: what is said before anybody votes, the votes without
// leaving the poll, and an answer that survives a server gone silent. Every call mocked.

import { test, expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { DEFAULT_VIEWER_PROFILE } from './_fixtures/portal-auth-mocks.js'
import { NAMELESS, asked, openDigestWithPoll, settled } from './_fixtures/portal-polls.js'

const LONG = {
  question: 'Which of these evenings would you like us to prepare for the end of the year? '
    .repeat(2)
    .trim(),
  description: 'It starts at eight.\nEverybody may bring a guest.',
  options: [
    'A whole night of science fiction movies, with a break in the middle of it',
    `One word that never ends ${'a'.repeat(60)}`,
  ],
  free_text: true,
  votes: [2, 1, 0],
}

async function openFromMenu(page) {
  await page.locator('.pt-avatar-trigger').click()
  await page.locator('.pt-avatar-pop').getByText("Quoi de neuf aujourd'hui ?").click()
}

const inView = locator => expect(locator).toBeInViewport()

async function expectNoViolation(page) {
  const results = await new AxeBuilder({ page }).include('.ppl').analyze()
  expect(results.violations, JSON.stringify(results.violations, null, 2)).toEqual([])
}

for (const compact of [false, true]) {
  const where = compact ? 'compact' : 'full'

  test(`says who will see what before the vote, then shows the votes in place (${where})`, async ({
    page,
  }) => {
    const { calls, answers, card, tracker } = await openDigestWithPoll(page, asked(), { compact })
    await expect(card).toContainText('voient votre nom et votre réponse')
    await expect(card).toContainText('100 XP dès votre réponse.')
    await expectNoViolation(page)

    await card.getByRole('button', { name: 'Voir les votes' }).click()
    const votes = card.getByRole('group', { name: 'Les votes' })
    await expect(votes).toBeFocused()
    await inView(votes)
    const comedy = votes.getByRole('button', { name: /^Comedy/ })
    await expect(comedy).toContainText('2 votes · 67 %')
    await comedy.click()
    await expect(comedy).toHaveAttribute('aria-expanded', 'true')
    await expect(votes.getByText('Alice', { exact: true })).toBeVisible()
    await expectNoViolation(page)

    await card.getByRole('button', { name: 'Revenir aux choix' }).click()
    await settled(page)
    if (compact) await card.getByRole('button', { name: 'Drama' }).click()
    else {
      await card.getByRole('radio', { name: 'Drama' }).check()
      await card.getByRole('button', { name: 'Voter' }).click()
    }
    await expect(card.getByRole('status')).toHaveText('Votre vote est enregistré. +100 XP')
    await expect(votes).toBeFocused()
    await expect(votes).toContainText('votre vote')
    expect(answers).toEqual([{ member: DEFAULT_VIEWER_PROFILE.user_id, revision: 1, picks: [1] }])
    // Any other address would leave the hour of the vote in a log.
    const after = calls.slice(calls.indexOf('POST /api/portal/polls/7/answer') + 1)
    expect(after).toEqual(['GET /api/portal/polls'])
    expect(tracker.unexpected).toEqual([])
  })
}

test('nothing votes by accident when the choices come up under the finger', async ({ page }) => {
  // The window opens by itself: a tap was on its way to the page.
  await page.addInitScript(() => {
    new MutationObserver((_, observer) => {
      const answer = document.querySelector('.ppl-chip')
      if (!answer) return
      observer.disconnect()
      requestAnimationFrame(() => answer.click())
    }).observe(document, { childList: true, subtree: true })
  })
  const { answers, card } = await openDigestWithPoll(page, asked(), { compact: true })
  expect(answers).toEqual([])

  // The second half of a double tap, once what a button brings or moves is drawn.
  const twice = name =>
    page.getByRole('button', { name }).evaluate(button => {
      const again = () => document.querySelector('.ppl-chip').click()
      button.click()
      requestAnimationFrame(() => requestAnimationFrame(again))
    })
  await card.getByRole('button', { name: 'Voir les votes' }).click()
  await twice('Revenir aux choix')
  await settled(page)
  await page.getByRole('button', { name: 'Lire la suite' }).click()
  await settled(page)
  await twice('Réduire')
  await settled(page)

  // A key held down goes on, on the answer that took the focus.
  await card.getByRole('button', { name: 'Voir les votes' }).click()
  await card.getByRole('button', { name: 'Revenir aux choix' }).focus()
  await page.keyboard.down('Enter')
  await settled(page)
  await page.keyboard.down('Enter')
  await page.keyboard.up('Enter')
  await settled(page)
  expect(answers).toEqual([])

  await card.getByRole('button', { name: 'Drama' }).click()
  await expect(card.getByRole('status')).toContainText('Votre vote est enregistré.')
  expect(answers).toHaveLength(1)
})

test('the arrows of the keyboard walk along the compact answers without voting', async ({
  page,
  isMobile,
}) => {
  test.skip(isMobile, 'a keyboard')
  const { answers, card } = await openDigestWithPoll(page, asked(), { compact: true })
  await card.getByRole('button', { name: 'Comedy' }).focus()
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Tab')
  await expect(card.getByRole('button', { name: 'Drama' })).toBeFocused()
  expect(answers).toEqual([])
  await page.keyboard.press('Enter')
  await expect(card.getByRole('status')).toContainText('Votre vote est enregistré.')
  expect(answers).toHaveLength(1)
})

test('an anonymous vote unfolds nobody, and is known again by this browser', async ({ page }) => {
  const poll = asked({ ...NAMELESS, free_text: true, votes: [2, 1, 1], voters: 4 })
  const { answers, card } = await openDigestWithPoll(page, poll)
  await expect(card).toContainText('Vote anonyme.')
  await expect(card).toContainText('100 XP à la fin du sondage.')

  await card.getByRole('radio', { name: 'Autre, à préciser' }).check()
  await expect(card).toContainText('Ce que vous écrivez peut vous trahir')
  await card.getByLabel('Votre réponse').fill('A western')
  await settled(page)
  await card.getByRole('button', { name: 'Voter' }).click()
  await expect(card.getByRole('status')).toHaveText(
    'Votre vote est enregistré. 100 XP vous attendent à la fin du sondage.',
  )
  expect(answers[0].key).toMatch(/^[0-9a-f]{32}$/)

  const votes = card.getByRole('group', { name: 'Les votes' })
  await expect(votes.getByRole('button')).toHaveCount(1) // what was written, and no name
  await votes.getByRole('button', { name: /^Autre/ }).click()
  await expect(votes.getByText('A western')).toBeVisible()

  await page.reload()
  await expect(card.getByRole('group', { name: 'Les votes' })).toContainText('votre vote')
  await card.getByRole('button', { name: 'Revenir aux choix' }).click()
  await expect(card.getByLabel('Votre réponse')).toHaveValue('A western')
})

test('a silent server loses nothing of what was written, even once the window is closed', async ({
  page,
}) => {
  const poll = asked({ options: [], free_text: true, votes: [0], voters: 0, leading: [] })
  const { answers, card, failing } = await openDigestWithPoll(page, poll)
  await card.getByLabel('Votre réponse').fill('A page for the series we follow')
  failing.status = 502
  await card.getByRole('button', { name: 'Envoyer' }).click()
  await expect(card.getByRole('status')).toContainText(
    'On ne sait pas si votre réponse est partie.',
  )

  failing.status = 0
  await page.getByRole('dialog').getByRole('button', { name: 'Fermer' }).click()
  await expect(card).toBeHidden()
  await openFromMenu(page)
  await expect(card.getByLabel('Votre réponse')).toHaveValue('A page for the series we follow')
  await settled(page)
  await card.getByRole('button', { name: 'Envoyer' }).click()
  await expect(card.getByRole('status')).toContainText('Votre réponse est enregistrée.')
  expect(answers).toHaveLength(1)
})

test('a notification opens the window on its poll, however far down it stands', async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 667 })
  const { card } = await openDigestWithPoll(page, asked(), {
    path: '/portal/lists?open=digest&digest=7',
  })
  const question = card.getByRole('heading', { name: 'Which movie?' })
  await expect(question).toBeFocused()
  await inView(question)
  await expect(page).toHaveURL(/\/portal\/lists$/)
})

test('a notification about a poll that was deleted says so', async ({ page }) => {
  await openDigestWithPoll(page, asked(), { path: '/portal/lists?open=digest&digest=99' })
  await expect(page.getByText("Ce sondage n'est plus affiché.")).toBeVisible()
})

test('long questions and answers stay inside a phone', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 667 })
  const { card } = await openDigestWithPoll(page, asked(LONG))
  const spill = () => card.evaluate(element => element.scrollWidth - element.clientWidth)
  expect(await spill()).toBe(0)
  for (const target of await card.getByRole('radio').all()) {
    const box = await target.locator('xpath=ancestor::label').boundingBox()
    expect(box.height).toBeGreaterThanOrEqual(44)
  }
  const toVotes = card.getByRole('button', { name: 'Voir les votes' })
  expect((await toVotes.boundingBox()).height).toBeGreaterThanOrEqual(44)
  await toVotes.click()
  expect(await spill()).toBe(0)
})
