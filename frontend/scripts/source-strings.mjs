/**
 * Reads the strings of the interface source: what a call receives, what an
 * attribute holds, what a constant names. A string built from parts keeps
 * UNKNOWN in place of what only the running code knows.
 */
import { readdir, readFile } from 'node:fs/promises'
import path from 'node:path'
import { babelParse, extractIdentifiers, parse as parseComponent, walk } from 'vue/compiler-sfc'

export const UNKNOWN = '\u0000'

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

function readDirective({ name, exp, forParseResult }) {
  if (name === 'slot') return parseFirst(`(${exp.content}) => {}`)
  if (name === 'for') {
    const { source, value, key, index } = forParseResult
    const aliases = [value, key, index].filter(Boolean).map(({ content }) => content)
    return [...parseFirst(`(${aliases.join(', ')}) => {}`), ...parseFirst(`(${source.content})`)]
  }
  // An event handler may hold statements.
  return parseFirst(`(${exp.content})`, exp.content)
}

function readTemplate(root) {
  const programs = []
  const attributes = []
  const visit = node => {
    for (const prop of node.props ?? []) {
      if (prop.type === ATTRIBUTE) {
        if (prop.value) attributes.push({ name: prop.name, value: prop.value.content })
      } else if (prop.exp) {
        const code = readDirective(prop)
        programs.push(...code)
        if (prop.name === 'bind' && prop.arg && code.length) {
          attributes.push({ name: prop.arg.content, expression: code[0].body[0].expression })
        }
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

const isSum = node => node?.type === 'BinaryExpression' && node.operator === '+'
const isString = node =>
  node.type === 'StringLiteral' || node.type === 'TemplateLiteral' || isSum(node)

/** The name of the function or method a call runs. */
function calleeName({ callee }) {
  return callee.type === 'MemberExpression' ? callee.property.name : callee.name
}

/**
 * Reports the strings of a file:
 *   onCall(name, args, read)   each call; `read(arg)` lists the strings of an argument
 *   onAttribute(name, values)  each attribute of the template, bound or not
 *   onString(values)           each string of the code, sums taken as a whole
 */
export function readStrings(source, { isComponent }, { onCall, onAttribute, onString }) {
  const { scripts, templates, attributes } = readSource(source, isComponent)
  const { all, topLevel } = collectConstants([...scripts, ...templates])

  for (const { name, value, expression } of attributes) {
    onAttribute(name, expression ? possibleStrings(expression, topLevel) : [value])
  }
  const visit = (program, constants) => {
    const read = node => possibleStrings(node, constants)
    walk(program, {
      enter(node, parent) {
        if (node.type === 'ImportDeclaration') return this.skip()
        if (node.type === 'CallExpression') onCall(calleeName(node), node.arguments, read)
        if (isString(node) && !isSum(parent)) onString(read(node))
      },
    })
  }
  for (const program of scripts) visit(program, all)
  for (const program of templates) visit(program, topLevel)
}

/** The source files of the interface, tests and stories left out. */
export async function readSourceFiles(sourceDir) {
  const entries = await readdir(sourceDir, { recursive: true, withFileTypes: true })
  const files = entries
    .filter(entry => entry.isFile() && /\.(vue|js|ts)$/.test(entry.name))
    .map(entry => path.join(entry.parentPath, entry.name))
    .filter(file => !file.includes('__tests__') && !/\.stories\.\w+$/.test(file))
    .sort()
  return Promise.all(
    files.map(async file => ({
      name: path.relative(sourceDir, file).split(path.sep).join('/'),
      source: await readFile(file, 'utf8'),
      isComponent: file.endsWith('.vue'),
    })),
  )
}
