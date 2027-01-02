/** What a paste keeps: its shape and the colours of the palettes, not those of another page. */
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'

import RichTextEditor from '@/components/common/rich-text/RichTextEditor.vue'
import { keepPaletteStyles } from '@/utils/richText'

describe('keepPaletteStyles', () => {
  it('leaves the colours and the sizes of elsewhere behind', () => {
    const left = keepPaletteStyles(
      '<p style="color: black; font-size: 11pt; text-align: center">' +
        '<span style="color: #000; background-color: white; font-size: 14.6px">x</span>' +
        '<mark data-color="red" style="background-color: red">y</mark></p>',
    )
    expect(left).toBe(
      '<p style="text-align: center;"><span style="">x</span><mark style="">y</mark></p>',
    )
  })

  it('keeps those of the palettes, however they are spelt', () => {
    const left = keepPaletteStyles(
      '<span style="color: RGB(248,113,113); font-size: 1.35em">x</span>' +
        '<mark data-color="#FDE68A" style="background-color: #fde68a">y</mark>',
    )
    expect(left).toContain('color: RGB(248,113,113); font-size: 1.35em')
    expect(left).toContain('data-color="#FDE68A"')
    expect(left).toContain('background-color: #fde68a')
  })
})

describe('a paste in a short text', () => {
  const paste = (html, props) => {
    const wrapper = mount(RichTextEditor, { props: { modelValue: '', ...props } })
    wrapper.vm.editor.view.pasteHTML(html, new Event('paste'))
    const written = wrapper.vm.editor.getHTML()
    wrapper.unmount()
    return written
  }

  it('loses its pictures and the styles of its page, and keeps the rest', () => {
    const page =
      '<h2>Title</h2><p style="color: black">Before <img src="https://spy.test/a.gif" srcset="b 2x">' +
      '<picture><source srcset="c"><img src="d"></picture><strong>after</strong></p>' +
      '<ul><li>One</li></ul><figure><img src="e"><figcaption>Caption</figcaption></figure>'
    const written = paste(page, { short: true })
    expect(written).toBe(
      '<h2>Title</h2><p>Before <strong>after</strong></p><ul><li><p>One</p></li></ul><p>Caption</p>',
    )
  })

  it('leaves the colours and the sizes of its page, where an article keeps them', () => {
    const black = '<p><span style="color: #000000; font-size: 11pt">Hello</span></p>'
    expect(paste(black, { short: true })).toBe('<p><span>Hello</span></p>')
    expect(paste(black)).toBe(
      '<p><span style="color: rgb(0, 0, 0); font-size: 11pt;">Hello</span></p>',
    )
  })

  const cells = (...words) => words.map(word => `<td>${word}</td>`).join('')
  const TABLES = {
    plain: `<table><tr>${cells('1', '2')}</tr><tr>${cells('3', '4')}</tr></table>`,
    'of a spreadsheet': `<table><colgroup><col></colgroup><tbody><tr>${cells('1', '2')}</tr>
      <tr>${cells('3', '4')}</tr></tbody></table>`,
    'of a word processor': `<table><tr>${cells('<p>1</p>', '<p>2</p>')}</tr>
      <tr>${cells('<p><span>3</span></p>', '<p>4</p>')}</tr></table>`,
    'with a head and a foot': `<table><thead><tr><th>1</th><th>2</th></tr></thead>
      <tfoot><tr>${cells('3', '4')}</tr></tfoot></table>`,
  }

  it.each(Object.entries(TABLES))('has a line for each row of a table %s', (_, table) => {
    const written = paste(`<p>Before</p>${table}<p>After</p>`, { short: true })
    expect(written).toBe('<p>Before</p><p>1 2</p><p>3 4</p><p>After</p>')
    expect(paste(table)).toContain('<table')
  })

  it('keeps the title of a table, an empty cell and the formatting of the others', () => {
    const table = `<table><caption>Title</caption><tr>${cells('', '<strong>2</strong>')}</tr></table>`
    expect(paste(table, { short: true })).toBe('<p>Title</p><p><strong>2</strong></p>')
  })

  it('reads a mail laid out in tables as it is written', () => {
    const body = '<p>Hello,</p><p>See you</p><ul><li>One</li></ul>'
    const inner = `<table><tr>${cells('Date', 'Monday')}</tr></table>`
    const mail = `<table><tr>${cells(body)}</tr><tr>${cells(inner)}</tr></table>`
    expect(paste(mail, { short: true })).toBe(
      '<p>Hello,</p><p>See you</p><ul><li><p>One</p></li></ul><p>Date Monday</p>',
    )
  })
})
