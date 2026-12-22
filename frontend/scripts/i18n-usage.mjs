/**
 * Finds the texts the interface asks for that the locales do not hold.
 *
 * Two passes over the source, tests and stories left out:
 *   - what `t`, `te` and <i18n-t keypath> receive. A key built from parts must
 *     match at least one text once its variable parts are replaced;
 *   - every other string that starts like a key, for those kept in a constant
 *     and translated elsewhere.
 */
import { readdir, readFile } from 'node:fs/promises'
import path from 'node:path'
import { babelParse, extractIdentifiers, parse as parseComponent, walk } from 'vue/compiler-sfc'

/** Names of server settings: they share their first word with a group of texts. */
const NOT_TEXTS = new Set([
  'donation.enabled',
  'donation.url',
  'donation.message',
  'donation.button_label',
])

const TRANSLATE = new Set(['t', 'te', '$t', '$te'])
const TEXT_COMPONENTS = new Set(['i18n-t', 'I18nT', 'Translation'])
const KEY_SHAPE = /^\w+(\.\w+)+$/
// Stands for the part of a key that only the running code knows.
const UNKNOWN = '\u0000'

// Node types of a parsed template.
const INTERPOLATION = 5
const ATTRIBUTE = 6

function parseCode(code) {
  return babelParse(code, { sourceType: 'module', plugins: ['typescript'] }).program
}

/** The first form that parses. The build refuses a template none of them fits. */
function parseFirst(...candidates) {
  for (const code of candidates) {
    try {
      return [parseCode(code)]
    } catch {
      continue
    }
  }
  return []
}

function readDirective({ name, arg, exp, forParseResult }, isTextComponent) {
  const code = exp.content
  if (name === 'slot') return parseFirst(`(${code}) => {}`)
  if (name === 'for') {
    const { source, value, key, index } = forParseResult
    const aliases = [value, key, index].filter(Boolean).map(({ content }) => content)
    return [...parseFirst(`(${aliases.join(', ')}) => {}`), ...parseFirst(`(${source.content})`)]
  }
  // <i18n-t :keypath="..."> asks for a text just as `t(...)` does.
  if (isTextComponent && arg?.content === 'keypath') return parseFirst(`$t(${code})`)
  // An event handler may hold statements.
  return parseFirst(`(${code})`, code)
}

function readTemplate(root) {
  const programs = []
  const attributes = []
  const visit = node => {
    for (const prop of node.props ?? []) {
      if (prop.type === ATTRIBUTE) {
        if (prop.value) attributes.push({ name: prop.name, value: prop.value.content })
      } else if (prop.exp) {
        programs.push(...readDirective(prop, TEXT_COMPONENTS.has(node.tag)))
      }
    }
    if (node.type === INTERPOLATION) programs.push(...parseFirst(`(${node.content.content})`))
    for (const child of node.children ?? []) visit(child)
  }
  visit(root)
  return { programs, attributes }
}

function readSource(source, isComponent) {
  if (!isComponent) return { scripts: [parseCode(source)], templates: [], attributes: [] }
  const { descriptor } = parseComponent(source, { sourceMap: false })
  const blocks = [descriptor.script, descriptor.scriptSetup].filter(Boolean)
  const { programs, attributes } = readTemplate(descriptor.template?.ast ?? {})
  return {
    scripts: blocks.map(({ content }) => parseCode(content)),
    templates: programs,
    attributes,
  }
}

function isTopLevel(declaration, program) {
  return program.body.some(node => node === declaration || node.declaration === declaration)
}

/**
 * The constants of a file: `all` for its scripts, `topLevel` for its template.
 * A name declared twice is left out, since which one is meant is unclear.
 */
function collectConstants(programs) {
  const declared = new Map()
  const all = new Map()
  const topLevel = new Map()
  const declare = pattern => {
    for (const { name } of extractIdentifiers(pattern)) {
      declared.set(name, (declared.get(name) ?? 0) + 1)
    }
  }
  for (const program of programs) {
    walk(program, {
      enter(node, parent) {
        if (node.type === 'VariableDeclarator') {
          declare(node.id)
          if (parent.kind === 'const' && node.id.type === 'Identifier' && node.init) {
            all.set(node.id.name, node.init)
            if (isTopLevel(parent, program)) topLevel.set(node.id.name, node.init)
          }
        }
        if (/Function|Method/.test(node.type)) node.params?.forEach(declare)
        if (/^Import.*Specifier$/.test(node.type)) declare(node.local)
      },
    })
  }
  const once = constants => new Map([...constants].filter(([name]) => declared.get(name) === 1))
  return { all: once(all), topLevel: once(topLevel) }
}

function combine(left, right) {
  return left.flatMap(start => right.map(end => start + end))
}

/** The strings an expression can produce, its unknown parts marked. */
function possibleStrings(node, constants, depth = 0) {
  const read = child => possibleStrings(child, constants, depth + 1)
  if (depth > 10) return [UNKNOWN]
  switch (node.type) {
    case 'StringLiteral':
      return [node.value]
    case 'TemplateLiteral':
      return node.quasis.reduce(
        (strings, quasi, i) =>
          combine(i ? combine(strings, read(node.expressions[i - 1])) : strings, [
            quasi.value.cooked,
          ]),
        [''],
      )
    case 'BinaryExpression':
      return node.operator === '+' ? combine(read(node.left), read(node.right)) : [UNKNOWN]
    case 'ConditionalExpression':
      return [...read(node.consequent), ...read(node.alternate)]
    case 'LogicalExpression':
      return [...read(node.left), ...read(node.right)]
    case 'Identifier':
      return constants.has(node.name) ? read(constants.get(node.name)) : [UNKNOWN]
    case 'CallExpression': {
      // const k = key => `portal.example.${key}`
      const helper = node.callee.type === 'Identifier' && constants.get(node.callee.name)
      const [param, ...others] = helper?.params ?? []
      if (param?.type !== 'Identifier' || others.length || !node.arguments.length) return [UNKNOWN]
      const known = new Map(constants).set(param.name, node.arguments[0])
      return possibleStrings(helper.body, known, depth + 1)
    }
    default:
      return [UNKNOWN]
  }
}

function isTranslation({ callee }) {
  if (callee.type === 'Identifier') return TRANSLATE.has(callee.name)
  return callee.type === 'MemberExpression' && TRANSLATE.has(callee.property.name)
}

/** The keys of a file: those it translates, then those it only names. */
export function collectKeys(source, { isComponent }) {
  const { scripts, templates, attributes } = readSource(source, isComponent)
  const constants = collectConstants([...scripts, ...templates])
  const translated = new Set()
  const named = new Set()

  for (const { name, value } of attributes) (name === 'keypath' ? translated : named).add(value)

  const readProgram = (program, visible) =>
    walk(program, {
      enter(node) {
        if (node.type === 'ImportDeclaration') return this.skip()
        if (node.type === 'CallExpression' && isTranslation(node) && node.arguments.length) {
          for (const key of possibleStrings(node.arguments[0], visible)) translated.add(key)
        }
        if (node.type === 'StringLiteral') named.add(node.value)
        if (node.type === 'TemplateLiteral') {
          named.add(node.quasis.map(quasi => quasi.value.cooked).join(UNKNOWN))
        }
      },
    })
  for (const program of scripts) readProgram(program, constants.all)
  for (const program of templates) readProgram(program, constants.topLevel)
  return { translated, named }
}

/** `texts` lists the keys the locales hold. Returns what is missing among the keys of a file. */
export function createKeyFinder(texts) {
  const known = new Set(texts)
  const roots = new Set(texts.map(key => key.split('.')[0]))
  const groups = new Set(
    texts.flatMap(key => key.split('.').map((_, depth, parts) => parts.slice(0, depth).join('.'))),
  )

  const exists = key => {
    if (!key.includes(UNKNOWN)) return known.has(key)
    const parts = key.split(UNKNOWN).map(part => part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
    const pattern = new RegExp(`^${parts.join('.+')}$`)
    return texts.some(text => pattern.test(text))
  }
  // Nothing to compare when the whole key comes from elsewhere.
  const isKnowable = key => key.replaceAll(UNKNOWN, '') !== ''
  // The name of a group is fine there: longer keys are built from it.
  const looksLikeKey = key =>
    KEY_SHAPE.test(key.replaceAll(UNKNOWN, 'x')) &&
    roots.has(key.split('.')[0]) &&
    !groups.has(key) &&
    !NOT_TEXTS.has(key)

  return ({ translated, named }) => {
    const candidates = [...[...translated].filter(isKnowable), ...[...named].filter(looksLikeKey)]
    const missing = new Set(candidates.filter(key => !exists(key)))
    return [...missing].map(key => key.replaceAll(UNKNOWN, '*')).sort()
  }
}

export async function findMissingTexts(sourceDir, texts) {
  const entries = await readdir(sourceDir, { recursive: true, withFileTypes: true })
  const files = entries
    .filter(entry => entry.isFile() && /\.(vue|js|ts)$/.test(entry.name))
    .map(entry => path.join(entry.parentPath, entry.name))
    .filter(file => !file.includes('__tests__') && !/\.stories\.\w+$/.test(file))
    .sort()

  const findMissing = createKeyFinder(texts)
  const failures = []
  for (const file of files) {
    const source = await readFile(file, 'utf8')
    const keys = collectKeys(source, { isComponent: file.endsWith('.vue') })
    const name = path.relative(sourceDir, file).split(path.sep).join('/')
    for (const key of findMissing(keys)) failures.push(`${name}: no text for "${key}"`)
  }
  return failures
}
