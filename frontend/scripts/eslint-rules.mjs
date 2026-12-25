/**
 * House rules of the templates: conventions of CONTRIBUTING.md that ESLint does not know.
 *
 * What broke them before they existed is frozen, per file and per rule, in
 * eslint-suppressions.json.
 */
const FROZEN = 'What a file already had is counted in eslint-suppressions.json.'

/** `visitors(reject, sourceCode)` returns what to look at in the template, then in the script. */
function templateRule(message, visitors) {
  return {
    meta: { type: 'problem', schema: [], messages: { rejected: `${message} ${FROZEN}` } },
    create(context) {
      const { sourceCode } = context
      const reject = node => context.report({ node, messageId: 'rejected' })
      // The template is read after the script.
      return sourceCode.parserServices.defineTemplateBodyVisitor(...visitors(reject, sourceCode))
    },
  }
}

const dialogFocusTrap = templateRule(
  'A window keeps the keyboard inside: call useFocusTrap() in the component that draws it.',
  reject => {
    let trapped = false
    return [
      {
        "VAttribute[directive=false][key.name='role'][value.value=/^(alert)?dialog$/]"(node) {
          if (!trapped) reject(node)
        },
      },
      {
        "CallExpression[callee.name='useFocusTrap']"() {
          trapped = true
        },
      },
    ]
  },
)

const selectChevron = templateRule(
  'Give every <select> the class "mk-select-chevron": the native arrow sticks to the edge.',
  (reject, sourceCode) => [
    {
      "VElement[name='select']"({ startTag }) {
        // A list open on several choices has no arrow.
        if (!/mk-select-chevron|\smultiple\b/.test(sourceCode.getText(startTag))) reject(startTag)
      },
    },
  ],
)

export default {
  rules: { 'dialog-focus-trap': dialogFocusTrap, 'select-chevron': selectChevron },
}
