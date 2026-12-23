import { describe, expect, it } from 'vitest'
import { collectAddresses, findBrokenCalls, readRoutes } from '../../scripts/check-api-routes.mjs'

const id = { name: 'list_id', in: 'path', schema: { type: 'integer' } }
const kind = { name: 'kind', in: 'path', schema: { type: 'string', pattern: '^(movie|tv)$' } }
const ROUTES = readRoutes({
  paths: {
    '/api/lists': { get: {}, post: {} },
    '/api/lists/{list_id}': { get: { parameters: [id] }, delete: { parameters: [id] } },
    '/api/lists/{list_id}/items': { post: { parameters: [id] } },
    '/api/search/movie': { get: {} },
    '/api/search/tv': { get: {} },
    '/api/top/{kind}': { get: { parameters: [kind] } },
  },
})
const check = (source, isComponent = false) =>
  findBrokenCalls(collectAddresses(source, { isComponent }), ROUTES)

describe('a call to the server', () => {
  it.each([
    "apiGet('/api/lists')",
    "api.apiPost('/api/lists', { name: 'Test' })",
    'apiDelete(`/api/lists/${id}`)',
    'apiGet(`/api/lists?page=${page}`)',
    "apiGet('/api/lists' + (page ? `?page=${page}` : ''))",
    'apiGet(`/api/search/${kind}?q=${q}`)',
    "apiGet(tv ? '/api/search/tv' : '/api/search/movie')",
    "apiGet('/api/top/movie')",
    "const BASE = '/api/lists'; apiPost(`${BASE}/${id}/items`)",
    "apiFetch('/api/lists')",
    "apiFetch('/api/lists', { method: 'POST', body })",
    "apiFetch('/api/lists', { method: again ? 'POST' : 'GET' })",
    "apiFetch('/api/lists', options)",
    'new WebSocket(`${protocol}://${location.host}/api/portal/chat/ws/${room}`)',
  ])('passes %s', source => {
    expect(check(source)).toEqual([])
  })

  it.each([
    ["apiGet('/api/list')", '/api/list: no such route'],
    ['apiGet(`/api/lists/${id}/item`)', '/api/lists/*/item: no such route'],
    ["apiGet('/api/lists/export')", '/api/lists/export: no such route'],
    ["apiGet('/api/top/person')", '/api/top/person: no such route'],
    ["apiGet('/api/lists/')", '/api/lists/: no such route'],
    ["apiPut('/api/lists', { name: 'Test' })", 'PUT /api/lists: the server only accepts GET, POST'],
    [
      "apiFetch('/api/search/tv', { method: 'POST' })",
      'POST /api/search/tv: the server only accepts GET',
    ],
    ["fetch('/api/lists/7/items')", 'GET /api/lists/7/items: the server only accepts POST'],
  ])('refuses %s', (source, message) => {
    expect(check(source)).toEqual([message])
  })
})

it('reports a wrong constant and the call that completes it', () => {
  expect(check("const BASE = '/api/list'; apiGet(`${BASE}/7`)")).toEqual([
    '/api/list/7: no such route',
    '/api/list: no such route',
  ])
})

describe('an address the code only names', () => {
  it('is checked in an attribute, bound or not', () => {
    const image = src => `<template><img ${src} /></template>`
    expect(check(image(':src="\'/api/top/\' + kind"'), true)).toEqual([])
    expect(check(image(':src="`/api/tops/${kind}`"'), true)).toEqual(['/api/tops/*: no such route'])
    expect(check(image('src="/api/tops"'), true)).toEqual(['/api/tops: no such route'])
  })

  it('may be the start of a route', () => {
    expect(check("url.startsWith('/api/search/')")).toEqual([])
    expect(check("const BASE = '/api/searches'")).toEqual(['/api/searches: no such route'])
  })

  it('is left alone when it belongs to another site', () => {
    expect(check("url.startsWith('https://example.com/api/hooks/')")).toEqual([])
  })
})

it('counts the calls whose address it cannot read', () => {
  expect(collectAddresses('apiGet(url)', { isComponent: false }).unknown).toBe(1)
})
