/**
 * Fails when the interface calls an address the server does not answer, or
 * with a method it refuses. The routes come from the server code itself, so
 * `python` must find its dependencies (backend/requirements.txt).
 */
import { execFileSync } from 'node:child_process'
import path from 'node:path'
import process from 'node:process'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { UNKNOWN, readSourceFiles, readStrings } from './source-strings.mjs'

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..')

/** The method each helper sends; null when its second argument says it. */
const HELPERS = new Map([
  ['apiGet', 'GET'],
  ['apiPost', 'POST'],
  ['apiPut', 'PUT'],
  ['apiPatch', 'PATCH'],
  ['apiDelete', 'DELETE'],
  ['apiFetch', null],
  ['fetchApiResponse', null],
  ['portalAuthFetch', null],
  ['fetch', null],
])
/** OpenAPI does not describe WebSockets. */
const WEBSOCKETS = ['/api/portal/chat/ws/{room_id}']
const ANY_METHOD = null

/** `schema` is the OpenAPI document of the server. */
export function readRoutes(schema) {
  const routes = Object.entries(schema.paths).map(([address, operations]) => {
    const parameters = Object.values(operations).flatMap(operation => operation.parameters ?? [])
    return {
      segments: address.split('/'),
      methods: Object.keys(operations).map(method => method.toUpperCase()),
      parameters: new Map(
        parameters.filter(p => p.in === 'path').map(p => [`{${p.name}}`, p.schema]),
      ),
    }
  })
  for (const address of WEBSOCKETS) {
    routes.push({ segments: address.split('/'), methods: [], parameters: new Map() })
  }
  return routes
}

function toPattern(text) {
  const parts = text.split(UNKNOWN).map(part => part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  return new RegExp(`^${parts.join('.*')}$`)
}

function segmentMatches(called, expected, parameters) {
  if (!expected.startsWith('{')) {
    return called.includes(UNKNOWN) ? toPattern(called).test(expected) : called === expected
  }
  if (called === '' || called.includes(UNKNOWN)) return called !== ''
  const { type, pattern } = parameters.get(expected) ?? {}
  if (type === 'integer') return /^\d+$/.test(called)
  return !pattern || new RegExp(pattern).test(called)
}

function findRoutes(address, routes) {
  const called = address.split(/[?#]/)[0].split('/')
  return routes.filter(
    ({ segments, parameters }) =>
      segments.length === called.length &&
      segments.every((expected, i) => segmentMatches(called[i], expected, parameters)),
  )
}

/** A constant such as `/api/lists` is completed by the calls that use it. */
function startsARoute(address, routes) {
  const start = address.replace(/\/$/, '').split('/')
  return routes.some(
    ({ segments, parameters }) =>
      segments.length > start.length &&
      start.every((called, i) => segmentMatches(called, segments[i], parameters)),
  )
}

/** The methods of a request: GET unless its options say otherwise, unknown when they are unclear. */
function readMethods(options, read) {
  if (!options) return ['GET']
  if (options.type !== 'ObjectExpression') return [ANY_METHOD]
  if (options.properties.some(property => property.type === 'SpreadElement')) return [ANY_METHOD]
  const method = options.properties.find(property => property.key.name === 'method')
  if (!method) return ['GET']
  return read(method.value).map(name => (name.includes(UNKNOWN) ? ANY_METHOD : name))
}

/** `${origin}/api/health` is on the server too, `https://example.com/api/health` is not. */
function readAddress(text) {
  const start = text.search(/\/api\//)
  return start === 0 || text[start - 1] === UNKNOWN ? text.slice(start) : null
}

/** The addresses of a file: those it calls, with their method, then those it only names. */
export function collectAddresses(source, options) {
  const calls = []
  const named = new Set()
  let unknown = 0
  const nameAll = values =>
    values
      .map(readAddress)
      .filter(Boolean)
      .forEach(address => named.add(address))

  readStrings(source, options, {
    onCall(name, [address, requestOptions], read) {
      if (!HELPERS.has(name) || !address) return
      const helperMethod = HELPERS.get(name)
      const methods = helperMethod ? [helperMethod] : readMethods(requestOptions, read)
      for (const called of read(address).map(readAddress)) {
        if (!called) unknown += 1
        else for (const method of methods) calls.push({ method, address: called })
      }
    },
    onAttribute: (_name, values) => nameAll(values),
    onString: nameAll,
  })
  return { calls, named: [...named], unknown }
}

export function findBrokenCalls({ calls, named }, routes) {
  const failures = new Map()
  const show = address => address.replaceAll(UNKNOWN, '*')
  for (const { method, address } of calls) {
    const matches = findRoutes(address, routes)
    const methods = new Set(matches.flatMap(route => route.methods))
    if (!matches.length) failures.set(address, `${show(address)}: no such route`)
    else if (method !== ANY_METHOD && !methods.has(method)) {
      const accepted = [...methods].join(', ') || 'a WebSocket'
      failures.set(address, `${method} ${show(address)}: the server only accepts ${accepted}`)
    }
  }
  for (const address of named) {
    if (failures.has(address)) continue
    if (!findRoutes(address, routes).length && !startsARoute(address, routes)) {
      failures.set(address, `${show(address)}: no such route`)
    }
  }
  return [...failures.values()].sort()
}

function exportSchema() {
  const output = execFileSync('python', [path.join('backend', 'scripts', 'export_openapi.py')], {
    cwd: REPO_ROOT,
    encoding: 'utf8',
    maxBuffer: 64 * 1024 * 1024,
  })
  return JSON.parse(output)
}

async function main() {
  const routes = readRoutes(exportSchema())
  const total = { calls: 0, named: 0, unknown: 0 }
  const failures = []
  for (const { name, source, isComponent } of await readSourceFiles(
    path.join(REPO_ROOT, 'frontend', 'src'),
  )) {
    const addresses = collectAddresses(source, { isComponent })
    total.calls += addresses.calls.length
    total.named += addresses.named.length
    total.unknown += addresses.unknown
    for (const failure of findBrokenCalls(addresses, routes)) failures.push(`${name}: ${failure}`)
  }

  if (failures.length) {
    console.error(`[api-routes] FAIL - ${failures.length} broken address(es):`)
    for (const failure of failures) console.error(`  ${failure}`)
    process.exit(1)
  }
  console.log(
    `[api-routes] OK - ${total.calls} calls and ${total.named} addresses match ${routes.length} routes; ` +
      `${total.unknown} calls whose address is built elsewhere.`,
  )
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  await main()
}
