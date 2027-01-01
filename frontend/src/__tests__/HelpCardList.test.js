/**
 * HelpCardList: an opened article body is scrubbed before it is rendered.
 */
import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'

import HelpCardList from '@/components/portal/help/HelpCardList.vue'

const ARTICLE = {
  id: 1,
  category: 'general',
  icon: 'BookOpen',
  title: 'Test article',
  is_draft: false,
  body_html: '<p>Test body</p><img src="x" onerror="alert(1)"><script>alert(1)</script>',
}

describe('HelpCardList', () => {
  it('scrubs the opened article body before rendering it', () => {
    const w = mount(HelpCardList, { props: { articles: [ARTICLE], expandedId: ARTICLE.id } })
    const body = w.get('.pt-help-card-content').html()
    expect(body).toContain('<p>Test body</p>')
    expect(body).not.toContain('onerror')
    expect(body).not.toContain('<script')
  })

  const excerptOf = body_html =>
    mount(HelpCardList, { props: { articles: [{ ...ARTICLE, body_html }] } })
      .get('.pt-help-card-excerpt')
      .text()

  it('sums an article up as it reads, tags and entities aside', () => {
    expect(
      excerptOf('<p>Dans la <strong>cloche</strong>, en haut.</p><ul><li>Un &amp; deux</li></ul>'),
    ).toBe('Dans la cloche, en haut. Un & deux')
    expect(excerptOf(null)).toBe('')
  })

  it('cuts it between two words', () => {
    const text = excerptOf(`<p>${'portal '.repeat(40)}</p>`)
    expect(text).toMatch(/portal…$/)
    expect(text.length).toBeLessThanOrEqual(141)
  })

  it('keeps the quotes with the name they hold', () => {
    const body_html =
      '<p>Touche <strong>« Suivre »</strong> : <a href="https://example.com/a?b">ici</a></p>'
    const w = mount(HelpCardList, {
      props: { articles: [{ ...ARTICLE, body_html }], expandedId: 1 },
    })
    const link = w.get('.pt-help-card-content a')
    expect(w.get('.pt-help-card-content strong').element.textContent).toBe('«\u00a0Suivre\u00a0»')
    expect(link.attributes('href')).toBe('https://example.com/a?b')
  })
})
