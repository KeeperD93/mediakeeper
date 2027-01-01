/**
 * House rules of the style sheets: conventions of CONTRIBUTING.md that stylelint does not know.
 *
 * What broke them before they existed is frozen, per file and per rule, in
 * stylelint-suppressions.json: see style-baseline.mjs.
 */
import { readFileSync, readdirSync } from 'node:fs'
import postcss from 'postcss'
import stylelint from 'stylelint'

const { report, ruleMessages, validateOptions } = stylelint.utils
const FROZEN = 'What a file already had is counted in stylelint-suppressions.json.'

/** `visit(root, reject)` calls `reject(node)` on each node that breaks the rule. */
function houseRule(name, message, visit) {
  const ruleName = `mediakeeper/${name}`
  const messages = ruleMessages(ruleName, { rejected: `${message} ${FROZEN}` })
  const rule = primary => (root, result) => {
    if (!validateOptions(result, ruleName, { actual: primary, possible: [true] })) return
    visit(root, node => report({ result, ruleName, node, message: messages.rejected }))
  }
  return stylelint.createPlugin(ruleName, Object.assign(rule, { ruleName, messages }))
}

// No tap leaves these hovered: a scrollbar, and the browser's own look of a filled field,
// which has to be replaced in each state.
const NOT_A_TAP = /:(?::-webkit-scrollbar[\w-]*|-webkit-autofill)(?::[\w-]+)*:hover/g

/** Whether every device the media query lets through answers `hover` with one of `values`. */
function answersHover(params, values) {
  return params
    .split(',')
    .every(query => !/\bnot\b/.test(query) && new RegExp(`\\(hover:\\s*(${values})\\)`).test(query))
}

function isGated(rule) {
  for (let parent = rule.parent; parent; parent = parent.parent) {
    // Under `hover: none`, the effect is being undone for the devices that keep it.
    if (parent.name === 'media' && answersHover(parent.params, 'hover|none')) return true
  }
  return false
}

const hoverGated = houseRule(
  'hover-gated',
  'Put ":hover" inside "@media (hover: hover)": a tap leaves the effect on.',
  (root, reject) => {
    root.walkRules(/:hover/, rule => {
      if (!rule.selector.replace(NOT_A_TAP, '').includes(':hover') || isGated(rule)) return
      const onlyUndoes = rule.nodes.every(node => node.type !== 'decl' || node.value === 'none')
      if (!onlyUndoes) reject(rule)
    })
  },
)

const noTransitionAll = houseRule(
  'no-transition-all',
  'Name the properties to animate instead of "all", which also moves the unexpected ones.',
  (root, reject) => {
    root.walkDecls(/^(-webkit-)?transition(-property)?$/, declaration => {
      if (/(^|[\s,])all($|[\s,])/.test(declaration.value)) reject(declaration)
    })
  },
)

const STYLES = new URL('../src/styles/', import.meta.url)

/** What the token sheets declare for the whole page, by name. */
function readTokens() {
  const tokens = new Map()
  for (const file of readdirSync(STYLES, { recursive: true })) {
    if (!file.endsWith('.css')) continue
    const sheet = postcss.parse(readFileSync(new URL(file.replaceAll('\\', '/'), STYLES), 'utf8'))
    sheet.walkDecls(/^--/, ({ parent, prop, value }) => {
      if (parent.selector === ':root') tokens.set(prop, value)
    })
  }
  return tokens
}

const TOKENS = readTokens()
const BREAKPOINTS = [...TOKENS].flatMap(([name, value]) =>
  name.startsWith('--bp-') ? [parseFloat(value)] : [],
)

/** The value without the calls `isDropped(name, content)` picks, nor anything inside them. */
function dropCalls(value, isDropped) {
  const call = /([\w-]+)\(/g
  let kept = ''
  let from = 0
  for (let match; (match = call.exec(value));) {
    const start = call.lastIndex
    let end = start
    for (let depth = 1; depth && end < value.length; end++) {
      if (value[end] === '(') depth++
      if (value[end] === ')') depth--
    }
    if (!isDropped(match[1], value.slice(start, end))) continue
    kept += value.slice(from, match.index)
    from = call.lastIndex = end
  }
  return kept + value.slice(from)
}

// Shadows and gradients are drawn for one place; in a mask, a colour is only an opacity.
const DRAWN_PROPERTY = /shadow|mask/
const DRAWN_CALL = /^url$|gradient$|^drop-shadow$/i
// Veils and picture backgrounds: no token holds a scale of black.
const BLACK =
  /#(?:0{3}[\da-f]?|0{6}(?:[\da-f]{2})?)\b|rgba?\(\s*0[\s,]+0[\s,]+0\b(?:[^()]|\([^()]*\))*\)/gi
const LITERAL_COLOR =
  /#(?:[\da-f]{3,4}){1,2}\b|\b(?:(?:rgb|hsl)a?|hwb|(?:ok)?(?:lab|lch))\(\s*[\d.]/i
const NAMED_COLOR =
  /(?<![\w-])(?:white|red|green|blue|yellow|orange|purple|pink|gold|silver|gr[ae]y)(?![\w-])/i
const COLORED_PROPERTY = /color|background|border|outline|fill|stroke/

function isTokenFallback(name, content) {
  return name === 'var' && TOKENS.has(content.match(/^\s*(--[\w-]+)\s*,/)?.[1])
}

const noRawColor = houseRule(
  'no-raw-color',
  'Use a token: a colour is written in src/styles/tokens or src/styles/portal/tokens.',
  (root, reject) => {
    root.walkDecls(declaration => {
      const { parent, prop, value } = declaration
      // main.css declares some tokens itself, and "@property" takes no token.
      const isToken =
        prop.startsWith('--') && (parent.selector === ':root' || parent.name === 'theme')
      if (isToken || parent.name === 'property' || DRAWN_PROPERTY.test(prop)) return
      // The colour behind a token belongs to no-token-fallback.
      const rest = dropCalls(
        value.replace(/(["']).*?\1/gs, ''),
        (name, content) => DRAWN_CALL.test(name) || isTokenFallback(name, content),
      ).replace(BLACK, '')
      if (LITERAL_COLOR.test(rest) || (COLORED_PROPERTY.test(prop) && NAMED_COLOR.test(rest))) {
        reject(declaration)
      }
    })
  },
)

const noTokenFallback = houseRule(
  'no-token-fallback',
  'Drop the value after the comma: the token is always loaded, and the copy drifts from it.',
  (root, reject) => {
    root.walkDecls(declaration => {
      const fallbacks = declaration.value.matchAll(/var\(\s*(--[\w-]+)\s*,(?!\s*(?:var\(|\)))/g)
      if ([...fallbacks].some(([, name]) => TOKENS.has(name))) reject(declaration)
    })
  },
)

/** An upper bound of `767px` or `767.98px` stops right before `768px`; `1px` bounds nothing. */
function isKnownWidth(pixels, isUpperBound) {
  return (
    pixels <= 1 ||
    BREAKPOINTS.some(
      width => pixels === width || (isUpperBound && pixels >= width - 1 && pixels < width),
    )
  )
}

const knownBreakpoints = houseRule(
  'known-breakpoints',
  `Use a width of src/styles/breakpoints.css (${BREAKPOINTS.join(', ')} px).`,
  (root, reject) => {
    root.walkAtRules('media', atRule => {
      for (const [feature] of atRule.params.matchAll(/\([^()]*\bwidth\b[^()]*\)/g)) {
        const isUpperBound = /max-|</.test(feature)
        const isUnknown = [...feature.matchAll(/([\d.]+)([a-z]+)/g)].some(
          ([, size, unit]) => unit !== 'px' || !isKnownWidth(Number(size), isUpperBound),
        )
        if (isUnknown) return reject(atRule)
      }
    })
  },
)

export default [hoverGated, noTransitionAll, noRawColor, noTokenFallback, knownBreakpoints]
