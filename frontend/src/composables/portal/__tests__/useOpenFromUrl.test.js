import { beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick, reactive } from 'vue'

const mocks = vi.hoisted(() => ({ route: null, replace: vi.fn() }))
vi.mock('vue-router', () => ({
  useRoute: () => mocks.route,
  useRouter: () => ({ replace: mocks.replace }),
}))

import { useOpenFromUrl } from '@/composables/portal/useOpenFromUrl'

describe('useOpenFromUrl', () => {
  beforeEach(() => {
    mocks.route = reactive({ path: '/portal', query: {}, hash: '' })
    mocks.replace.mockReset()
  })

  function start(open) {
    const scope = effectScope()
    scope.run(() => useOpenFromUrl('digest', open))
    return scope
  }

  it('opens on arrival and takes only its own request out of the address', () => {
    mocks.route.query = { open: 'digest', tab: 'x' }
    const open = vi.fn()

    start(open).stop()

    expect(open).toHaveBeenCalledOnce()
    expect(mocks.replace).toHaveBeenCalledWith({
      path: '/portal',
      query: { tab: 'x' },
      hash: '',
    })
  })

  it('opens again when asked again from the page it is already on', async () => {
    const open = vi.fn()
    const scope = start(open)
    expect(open).not.toHaveBeenCalled()

    mocks.route.query = { open: 'digest' }
    await nextTick()
    mocks.route.query = {}
    await nextTick()
    mocks.route.query = { open: 'digest' }
    await nextTick()

    expect(open).toHaveBeenCalledTimes(2)
    scope.stop()
  })

  it('hands over which one is asked for, and takes that out of the address too', () => {
    mocks.route.query = { open: 'digest', digest: '3', tab: 'x' }
    const open = vi.fn()

    start(open).stop()

    expect(open).toHaveBeenCalledExactlyOnceWith('3')
    expect(mocks.replace.mock.calls[0][0].query).toEqual({ tab: 'x' })
  })

  it('leaves a request for something else to whoever answers it', () => {
    mocks.route.query = { open: 'chat' }
    const open = vi.fn()

    start(open).stop()

    expect(open).not.toHaveBeenCalled()
    expect(mocks.replace).not.toHaveBeenCalled()
  })
})
