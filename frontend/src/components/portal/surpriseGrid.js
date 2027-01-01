// Lays out the cards of a draw: every one of them on the screen, whatever their number.

const MAX_CARD_WIDTH = 140
// Rows all full are nicer, but 47 cards only have them in one column: they must keep most of the card size.
const FULL_ROWS_KEEP = 0.8

export function surpriseGrid(width, height, count) {
  const gap = Math.max(4, Math.min(10, Math.floor(Math.min(width, height) / 90)))
  let largest = { cell: 0, cols: 1 }
  let fullRows = largest
  for (let cols = 1; cols <= count; cols++) {
    const rows = Math.ceil(count / cols)
    const cell = Math.floor(
      Math.min(
        (width - (cols - 1) * gap) / cols,
        (height - (rows - 1) * gap) / rows / 1.5,
        MAX_CARD_WIDTH,
      ),
    )
    if (cell > largest.cell) largest = { cell, cols }
    if (count % cols === 0 && cell > fullRows.cell) fullRows = { cell, cols }
  }
  return { gap, ...(fullRows.cell >= largest.cell * FULL_ROWS_KEEP ? fullRows : largest) }
}
