import { InputRule } from '@tiptap/core'
import { Plugin } from '@tiptap/pm/state'
import StarterKit from '@tiptap/starter-kit'
import { HIGHLIGHT_COLORS, TEXT_COLORS, TEXT_SIZES } from '@/constants/richText'

const startsAList = event => /^\s*\d{1,2}[.)]\s/.test(event.clipboardData?.getData('text/plain'))

/**
 * A numbered list that one or two figures start by themselves, typed or pasted, and no more: the
 * library also counts in letters, and « M. Smith » pasted would read « 1000. Smith ».
 */
const withShortNumbers = list =>
  list.extend({
    addInputRules() {
      return this.parent().map(rule => new InputRule({ ...rule, find: /^(\d{1,2})\.\s$/ }))
    },
    addProseMirrorPlugins() {
      return this.parent().map(({ props }) => {
        const handlePaste = (view, event) => startsAList(event) && props.handlePaste(view, event)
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

/** What a cell holds, less the paragraph some programs write around each. */
function contentOf(cell) {
  const only = cell.children.length === 1 && cell.firstElementChild
  const wrapped =
    only && only.matches('p, div') && only.textContent.trim() === cell.textContent.trim()
  return (wrapped ? only : cell).childNodes
}

/** A pasted text with a line for each row of its tables, whose cells would run together. */
export function tablesToLines(html) {
  const { body } = new DOMParser().parseFromString(html, 'text/html')
  const line = cells => {
    // Made by the document that was read, where no picture loads.
    const row = body.ownerDocument.createElement('div')
    for (const cell of cells) row.append(...contentOf(cell), ' ')
    return row
  }
  for (const table of body.querySelectorAll('table')) {
    const title = table.caption ? [line([table.caption])] : []
    table.replaceWith(...title, ...[...table.rows].map(row => line(row.cells)))
  }
  return body.innerHTML
}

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
