import { describe, it, expect, afterEach, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import RichTextEditor from '@/components/common/rich-text/RichTextEditor.vue'

let wrapper

afterEach(() => wrapper?.unmount())

function mountEditor(modelValue) {
  wrapper = mount(RichTextEditor, { props: { modelValue } })
  return wrapper
}

describe('RichTextEditor', () => {
  it('replaces the content silently when the parent changes modelValue', async () => {
    mountEditor('<p>first</p>')
    await wrapper.setProps({ modelValue: '<h2>second</h2>' })

    expect(wrapper.find('.rte-prose h2').text()).toBe('second')
    // An emit here would bounce the normalised HTML back to the parent and mark the card dirty.
    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
  })

  it('applies then clears the font size from the toolbar select', async () => {
    mountEditor('<p>hello</p>')
    const select = wrapper.find('select.rte-select')

    wrapper.vm.editor.commands.selectAll()
    await select.setValue('1.35em')
    expect(wrapper.emitted('update:modelValue').at(-1)[0]).toBe(
      '<p><span style="font-size: 1.35em;">hello</span></p>',
    )

    wrapper.vm.editor.commands.selectAll()
    await select.setValue('')
    expect(wrapper.emitted('update:modelValue').at(-1)[0]).toBe('<p>hello</p>')
  })

  const written = () => wrapper.emitted('update:modelValue').at(-1)[0]
  const press = title => wrapper.find(`.rte-btn[title="richText.${title}"]`).trigger('click')

  it.each([
    ['h2', '<h2>hello</h2>'],
    ['h3', '<h3>hello</h3>'],
    ['bold', '<p><strong>hello</strong></p>'],
    ['italic', '<p><em>hello</em></p>'],
    ['underline', '<p><u>hello</u></p>'],
    ['strike', '<p><s>hello</s></p>'],
    ['bulletList', '<ul><li><p>hello</p></li></ul>'],
    ['orderedList', '<ol><li><p>hello</p></li></ol>'],
    ['alignLeft', '<p style="text-align: left;">hello</p>'],
    ['alignCenter', '<p style="text-align: center;">hello</p>'],
    ['alignRight', '<p style="text-align: right;">hello</p>'],
    ['quote', '<blockquote><p>hello</p></blockquote>'],
  ])('the %s button does what it says, and lights up', async (title, html) => {
    mountEditor('<p>hello</p>')
    wrapper.vm.editor.commands.selectAll()
    await press(title)
    expect(written()).toBe(html)
    await vi.waitFor(() =>
      expect(wrapper.findAll('.rte-btn.active').map(one => one.attributes('title'))).toEqual([
        `richText.${title}`,
      ]),
    )
    expect(wrapper.find('.rte-btn.active').attributes('aria-pressed')).toBe('true')
  })

  /** Key by key, as the rules that turn a beginning into a list wait for it. */
  const type = text => {
    const { view } = wrapper.vm.editor
    for (const key of text) {
      const { from, to } = view.state.selection
      const taken = view.someProp('handleTextInput', rule => rule(view, from, to, key))
      if (!taken) view.dispatch(view.state.tr.insertText(key, from, to))
    }
  }

  it.each([
    ['1. First', '<ol><li><p>First</p></li></ol>'],
    ['24. Christmas Eve', '<ol start="24"><li><p>Christmas Eve</p></li></ol>'],
    ['2027. A good year', '<p>2027. A good year</p>'],
    ['365. days', '<p>365. days</p>'],
    ['- First', '<ul><li><p>First</p></li></ul>'],
  ])('makes a list of a short number alone: %s', (typed, html) => {
    mountEditor('')
    type(typed)
    expect(written()).toBe(html)
  })

  const pasteText = text => {
    mountEditor('')
    const clipboardData = { getData: type => (type === 'text/plain' ? text : '') }
    const paste = Object.assign(new Event('paste'), { clipboardData })
    wrapper.vm.editor.view.pasteText(text, paste)
    return written()
  }

  it.each([
    ['1. One\n2. Two', '<ol><li><p>One</p></li><li><p>Two</p></li></ol>'],
    ['24) Christmas Eve', '<ol start="24"><li><p>Christmas Eve</p></li></ol>'],
    [' 9. Nine\r\n\r\n10. Ten', '<ol start="9"><li><p>Nine</p></li><li><p>Ten</p></li></ol>'],
  ])('does so too with a plain text pasted: %s', (text, html) => {
    expect(pasteText(text)).toBe(html)
  })

  // The library also counts in letters, where M is a thousand.
  it.each([
    '2027. A good year',
    '2027) A good year',
    '100) A hundred titles',
    'M. Smith is here on Saturday.',
    'A. Martin joins the team.',
    'I. Introduction',
    'X) taken out',
    'ok. see you on Saturday',
  ])('leaves any other beginning pasted as it is: %s', text => {
    expect(pasteText(text)).toBe(`<p>${text}</p>`)
  })

  it('goes on with the list the next number follows', () => {
    mountEditor('<ol><li><p>First</p></li></ol><p></p>')
    wrapper.vm.editor.commands.focus('end')
    type('2. Second')
    expect(written()).toBe('<ol><li><p>First</p></li><li><p>Second</p></li></ol>')
  })

  it('names the size of the text the caret is in, for the same one to be picked again', async () => {
    mountEditor('<p>one</p><p>two</p>')
    const caret = place => wrapper.vm.editor.commands.setTextSelection(place)
    const select = wrapper.find('.rte-select')
    caret({ from: 1, to: 4 })
    await select.setValue('1.35em')
    caret({ from: 6, to: 9 })
    await vi.waitFor(() => expect(select.element.value).toBe(''))

    await select.setValue('1.35em')
    const large = text => `<p><span style="font-size: 1.35em;">${text}</span></p>`
    expect(written()).toBe(large('one') + large('two'))
    caret(2)
    await vi.waitFor(() => expect(select.element.value).toBe('1.35em'))
  })

  it('takes a reset from the parent after two changes that cancel each other', async () => {
    mountEditor('<p>saved</p>')
    await wrapper.setProps({
      'onUpdate:modelValue': html => wrapper.setProps({ modelValue: html }),
    })
    wrapper.vm.editor.commands.insertContent('typed ')
    wrapper.vm.editor.commands.undo()
    await wrapper.vm.$nextTick()
    await wrapper.setProps({ modelValue: '<p>reset</p>' })
    expect(wrapper.vm.editor.getText()).toBe('reset')
  })

  it('puts a colour and a highlight, and takes them away', async () => {
    mountEditor('<p>hello</p>')
    const palette = at => wrapper.findAll('.rte-palette')[at].findAll('.rte-swatch')
    const pick = async (at, name) => {
      wrapper.vm.editor.commands.selectAll()
      const swatch = palette(at).find(
        one => one.attributes('aria-label') === `richText.colors.${name}`,
      )
      await swatch.trigger('click')
    }
    await pick(0, 'blue')
    expect(written()).toContain('<mark data-color="#bfdbfe"')
    await pick(1, 'red')
    expect(written()).toContain('<span style="color: rgb(248, 113, 113);">')
    await pick(0, 'none')
    await pick(1, 'none')
    expect(written()).toBe('<p>hello</p>')
  })

  it('links the words selected, keeps them on a cancel, and frees them on an empty address', async () => {
    const prompt = vi.spyOn(window, 'prompt')
    mountEditor('<p>hello</p>')
    wrapper.vm.editor.commands.selectAll()
    prompt.mockReturnValueOnce('https://example.test/')
    await press('link')
    expect(written()).toContain('href="https://example.test/"')
    prompt.mockReturnValueOnce(null)
    await press('link')
    expect(prompt).toHaveBeenLastCalledWith('URL', 'https://example.test/')
    expect(wrapper.find('.rte-prose a').exists()).toBe(true)
    prompt.mockReturnValueOnce('')
    await press('link')
    expect(written()).toBe('<p>hello</p>')
    prompt.mockRestore()
  })

  it('registers each extension once, link and underline included', () => {
    mountEditor('')
    const names = wrapper.vm.editor.extensionManager.extensions.map(ext => ext.name)

    expect(new Set(names).size).toBe(names.length)
    expect(names).toEqual(expect.arrayContaining(['link', 'underline', 'fontSize', 'table']))
  })
})
