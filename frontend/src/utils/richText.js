import { InputRule } from '@tiptap/core'
import { Plugin } from '@tiptap/pm/state'
import StarterKit from '@tiptap/starter-kit'
import { HIGHLIGHT_COLORS, TEXT_COLORS, TEXT_SIZES } from '@/constants/richText'

const startsWithAYear = event => /^\s*\d{3,}\./.test(event.clipboardData?.getData('text/plain'))

/** A numbered list that one or two figures start by themselves, typed or pasted, and no more. */
const withShortNumbers = list =>
  list.extend({
    addInputRules() {
      return this.parent().map(rule => new InputRule({ ...rule, find: /^(\d{1,2})\.\s$/ }))
    },
    addProseMirrorPlugins() {
      return this.parent().map(({ props }) => {
        const handlePaste = (view, event) =>
          !startsWithAYear(event) && props.handlePaste(view, event)
        return new Plugin({ props: { ...props, handlePaste } })
      })
    },
  })

/** The usual tools of the editor, where « 2027. A good year » stays a sentence. */
export const EditorKit = StarterKit.extend({
  addExtensions() {
    return this.parent().map(tool => (tool.name === 'orderedList' ? withShortNumbers(tool) : tool))
  },
})

const probe = document.createElement('i')

/** A colour as the browser spells it, whichever way it was written. */
function spelt(color) {
  probe.style.color = ''
  probe.style.color = color
  return probe.style.color
}

const spellings = colors => new Set(colors.map(color => spelt(color.value)))
const TEXT = spellings(TEXT_COLORS)
const HIGHLIGHT = spellings(HIGHLIGHT_COLORS)
const SIZES = new Set(TEXT_SIZES.map(size => size.value))

/**
 * A pasted text without the colours and the sizes of where it comes from: black on the dark
 * portal, it could not be read. Those of the palettes stay, for a text moved around.
 */
export function keepPaletteStyles(html) {
  const { body } = new DOMParser().parseFromString(html, 'text/html')
  for (const { style } of body.querySelectorAll('[style]')) {
    if (!TEXT.has(spelt(style.color))) style.color = ''
    if (!HIGHLIGHT.has(spelt(style.backgroundColor))) style.backgroundColor = ''
    if (!SIZES.has(style.fontSize)) style.fontSize = ''
  }
  for (const mark of body.querySelectorAll('[data-color]')) {
    if (!HIGHLIGHT.has(spelt(mark.dataset.color))) mark.removeAttribute('data-color')
  }
  return body.innerHTML
}
