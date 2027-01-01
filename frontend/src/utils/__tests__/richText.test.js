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

  it('has no table, where an article keeps them', () => {
    const table = '<table><tbody><tr><td>1</td><td>2</td></tr></tbody></table>'
    expect(paste(table, { short: true })).not.toContain('<table')
    expect(paste(table)).toContain('<table')
  })
})
