/** A colour of the palettes, and the name it is read out by (`richText.colors.<name>`). */
export interface PaletteColor {
  name: string
  value: string
}

const colors = (named: Record<string, string>): readonly PaletteColor[] =>
  Object.freeze(Object.entries(named).map(([name, value]) => Object.freeze({ name, value })))

export const TEXT_COLORS = colors({
  white: '#ffffff',
  grey: '#cbd5e1',
  red: '#f87171',
  orange: '#fb923c',
  yellow: '#facc15',
  green: '#4ade80',
  blue: '#60a5fa',
  violet: '#a78bfa',
})

export const HIGHLIGHT_COLORS = colors({
  yellow: '#fde68a',
  red: '#fca5a5',
  green: '#bbf7d0',
  blue: '#bfdbfe',
  violet: '#ddd6fe',
})

/** The sizes of the menu, with the key of their name (`richText.<label>`). */
export const TEXT_SIZES = Object.freeze([
  { label: 'sizeS', value: '0.875em' },
  { label: 'sizeM', value: '1.125em' },
  { label: 'sizeL', value: '1.35em' },
  { label: 'sizeXL', value: '1.65em' },
] as const)
