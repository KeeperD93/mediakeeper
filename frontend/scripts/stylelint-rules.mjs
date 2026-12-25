/**
 * House rules of the style sheets: conventions of CONTRIBUTING.md that stylelint does not know.
 *
 * What broke them before they existed is frozen, per file and per rule, in
 * stylelint-suppressions.json: see style-baseline.mjs.
 */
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

export default [hoverGated, noTransitionAll]
