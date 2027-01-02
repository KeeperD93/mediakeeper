/** What a name loses and gains, word by word, in the order they are read. */
const wordsOf = text => text.split(/(?<=[\s._\-()[\]])|(?=[\s._\-()[\]])/u).filter(Boolean)

export function changesBetween(before, after) {
  const [a, b] = [wordsOf(before), wordsOf(after)]
  // The longest run of words they share, in order: kept[i][j] is its length from a[i] and b[j] on.
  const kept = Array.from({ length: a.length + 1 }, () => new Array(b.length + 1).fill(0))
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--)
      kept[i][j] = a[i] === b[j] ? kept[i + 1][j + 1] + 1 : Math.max(kept[i + 1][j], kept[i][j + 1])

  const parts = []
  const add = (text, kind) => {
    const last = parts.at(-1)
    if (last?.kind === kind) last.text += text
    else parts.push({ text, kind })
  }
  let [i, j] = [0, 0]
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) {
      add(a[i++], 'kept')
      j++
    } else if (i < a.length && (j === b.length || kept[i + 1][j] >= kept[i][j + 1]))
      add(a[i++], 'gone')
    else add(b[j++], 'new')
  }
  return parts.map(({ text, kind }) => ({ text, isGone: kind === 'gone', isNew: kind === 'new' }))
}
