/** Nothing of a document read this way runs or loads. */
const bodyOf = html => new DOMParser().parseFromString(html || '', 'text/html').body

/** How many letters a formatted text has, its formatting left out, as the server counts them. */
export const textLength = html => bodyOf(html).textContent.length

const isEmpty = node => !node.textContent.trim() && node.nodeName !== 'HR'

/** The HTML of some blocks, without the empty ones at both ends. */
function htmlOf(blocks, body) {
  const box = body.cloneNode()
  const first = blocks.findIndex(node => !isEmpty(node))
  const last = blocks.findLastIndex(node => !isEmpty(node))
  box.append(...blocks.slice(Math.max(first, 0), last + 1))
  return box.innerHTML
}

/**
 * A news text in two parts: the one a closed card shows, its first block with the headings
 * above it, and the rest, empty when that is all.
 */
export function newsParts(html) {
  const body = bodyOf(html)
  const blocks = [...body.childNodes]
  const first = blocks.findIndex(node => !isEmpty(node) && !/^(?:H\d|HR)$/.test(node.nodeName))
  const cut = first + 1 || blocks.length
  return { lead: htmlOf(blocks.slice(0, cut), body), rest: htmlOf(blocks.slice(cut), body) }
}
