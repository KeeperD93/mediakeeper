import { describe, it, expect, vi, beforeEach } from 'vitest'
import { computed, defineComponent, h, ref, type Ref, type VNode } from 'vue'
import { mount, flushPromises } from '@vue/test-utils'
import { isKeyboardTrapped, useFocusTrap } from '@/composables/useFocusTrap'

interface HarnessRefs {
  active: Ref<boolean>
}

function buildHarness({ useInitial = false, focusable = true } = {}) {
  const onEscape = vi.fn()
  const refs = {} as HarnessRefs
  const Harness = defineComponent({
    setup() {
      const active = ref(false)
      const containerRef = ref<HTMLElement | null>(null)
      const initialRef = ref<HTMLElement | null>(null)
      refs.active = active
      useFocusTrap({
        active,
        containerRef,
        onEscape,
        initialFocusRef: useInitial ? initialRef : undefined,
      })
      return { containerRef, initialRef }
    },
    render() {
      return h(
        'div',
        { ref: 'containerRef', tabindex: focusable ? -1 : undefined, 'data-testid': 'container' },
        [
          h(
            'button',
            { ref: useInitial ? 'initialRef' : undefined, 'data-testid': 'first' },
            'first',
          ),
          h('button', { 'data-testid': 'middle' }, 'middle'),
          h('button', { 'data-testid': 'last' }, 'last'),
        ],
      )
    },
  })
  const wrapper = mount(Harness, { attachTo: document.body })
  return { wrapper, onEscape, refs }
}

/** A window, open unless told otherwise, and what `content` draws in it. */
function mountWindow(content: () => VNode[], active = ref(true)) {
  const Window = defineComponent({
    setup() {
      const containerRef = ref<HTMLElement | null>(null)
      useFocusTrap({ active, containerRef })
      return () => h('div', { ref: containerRef, tabindex: -1 }, content())
    },
  })
  return mount(Window, { attachTo: document.body })
}

describe('useFocusTrap', () => {
  beforeEach(() => {
    document.body.innerHTML = ''
  })

  it('focuses initialFocusRef on activation when provided', async () => {
    const { wrapper, refs } = buildHarness({ useInitial: true })
    refs.active.value = true
    await flushPromises()
    expect(document.activeElement).toBe(wrapper.find('[data-testid="first"]').element)
    wrapper.unmount()
  })

  it('focuses container on activation when no initialFocusRef', async () => {
    const { wrapper, refs } = buildHarness({ useInitial: false })
    refs.active.value = true
    await flushPromises()
    expect(document.activeElement).toBe(wrapper.find('[data-testid="container"]').element)
    wrapper.unmount()
  })

  it('returns focus to previously focused element on deactivate', async () => {
    const trigger = document.createElement('button')
    trigger.textContent = 'trigger'
    document.body.appendChild(trigger)
    trigger.focus()
    expect(document.activeElement).toBe(trigger)

    const { wrapper, refs } = buildHarness({ useInitial: true })
    refs.active.value = true
    await flushPromises()
    expect(document.activeElement).not.toBe(trigger)

    refs.active.value = false
    await flushPromises()
    expect(document.activeElement).toBe(trigger)

    wrapper.unmount()
    trigger.remove()
  })

  it('calls onEscape on Escape key without modifier', async () => {
    const { wrapper, onEscape, refs } = buildHarness()
    refs.active.value = true
    await flushPromises()
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    expect(onEscape).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('wraps Tab from last focusable to first', async () => {
    const { wrapper, refs } = buildHarness()
    refs.active.value = true
    await flushPromises()
    const first = wrapper.find('[data-testid="first"]').element as HTMLButtonElement
    const last = wrapper.find('[data-testid="last"]').element as HTMLButtonElement
    last.focus()
    expect(document.activeElement).toBe(last)
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', bubbles: true }))
    expect(document.activeElement).toBe(first)
    wrapper.unmount()
  })

  it('wraps Shift+Tab from first focusable to last', async () => {
    const { wrapper, refs } = buildHarness()
    refs.active.value = true
    await flushPromises()
    const first = wrapper.find('[data-testid="first"]').element as HTMLButtonElement
    const last = wrapper.find('[data-testid="last"]').element as HTMLButtonElement
    first.focus()
    expect(document.activeElement).toBe(first)
    document.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Tab', shiftKey: true, bubbles: true }),
    )
    expect(document.activeElement).toBe(last)
    wrapper.unmount()
  })

  it('wraps Shift+Tab from the container itself to the last focusable', async () => {
    const { wrapper, refs } = buildHarness()
    refs.active.value = true
    await flushPromises()
    const last = wrapper.find('[data-testid="last"]').element as HTMLButtonElement
    expect(document.activeElement).toBe(wrapper.find('[data-testid="container"]').element)
    const shiftTab = new KeyboardEvent('keydown', {
      key: 'Tab',
      shiftKey: true,
      bubbles: true,
      cancelable: true,
    })
    document.dispatchEvent(shiftTab)
    expect(shiftTab.defaultPrevented).toBe(true)
    expect(document.activeElement).toBe(last)
    wrapper.unmount()
  })

  it.each([
    ['first', false],
    ['last', true],
  ])('brings a focus lost with its control back to the %s one', async (place, shiftKey) => {
    const { wrapper, refs } = buildHarness()
    refs.active.value = true
    await flushPromises()
    // What a browser does when the control that has the focus is greyed out or removed.
    ;(document.activeElement as HTMLElement).blur()
    expect(document.activeElement).toBe(document.body)
    const tab = new KeyboardEvent('keydown', { key: 'Tab', shiftKey, cancelable: true })
    document.dispatchEvent(tab)
    expect(tab.defaultPrevented).toBe(true)
    expect(document.activeElement).toBe(wrapper.find(`[data-testid="${place}"]`).element)
    wrapper.unmount()
  })

  it('makes a container without tabindex focusable, out of the Tab order', async () => {
    const { wrapper, refs } = buildHarness({ useInitial: true, focusable: false })
    const container = wrapper.find('[data-testid="container"]').element
    expect(container.hasAttribute('tabindex')).toBe(false)
    refs.active.value = true
    await flushPromises()
    expect(container.getAttribute('tabindex')).toBe('-1')
    wrapper.unmount()
  })

  it('detaches the keydown listener on unmount', async () => {
    const { wrapper, onEscape, refs } = buildHarness()
    refs.active.value = true
    await flushPromises()
    wrapper.unmount()
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    expect(onEscape).not.toHaveBeenCalled()
  })
})

describe('useFocusTrap, focus out of the Tab order inside the panel', () => {
  // A title given the focus (tabindex -1), controls, a note between them and one after.
  function buildPanel() {
    return mountWindow(() => [
      h('h2', { tabindex: -1, 'data-testid': 'title' }, 'title'),
      h('button', { 'data-testid': 'first' }, 'first'),
      h('p', { tabindex: -1, 'data-testid': 'between' }, 'between'),
      h('button', { 'data-testid': 'last' }, 'last'),
      h('p', { tabindex: -1, 'data-testid': 'after' }, 'after'),
    ])
  }

  function tab(from: Element, shiftKey: boolean): KeyboardEvent {
    ;(from as HTMLElement).focus()
    const event = new KeyboardEvent('keydown', {
      key: 'Tab',
      shiftKey,
      bubbles: true,
      cancelable: true,
    })
    document.dispatchEvent(event)
    return event
  }

  const el = (wrapper: ReturnType<typeof buildPanel>, id: string) =>
    wrapper.find(`[data-testid="${id}"]`).element

  beforeEach(() => {
    document.body.innerHTML = ''
  })

  it('wraps Shift+Tab from a title before the first control to the last one', async () => {
    const wrapper = buildPanel()
    await flushPromises()

    const event = tab(el(wrapper, 'title'), true)

    expect(event.defaultPrevented).toBe(true)
    expect(document.activeElement).toBe(el(wrapper, 'last'))
    wrapper.unmount()
  })

  it('wraps Tab from an element after the last control to the first one', async () => {
    const wrapper = buildPanel()
    await flushPromises()

    const event = tab(el(wrapper, 'after'), false)

    expect(event.defaultPrevented).toBe(true)
    expect(document.activeElement).toBe(el(wrapper, 'first'))
    wrapper.unmount()
  })

  it('leaves the moves that stay inside to the browser', async () => {
    const wrapper = buildPanel()
    await flushPromises()

    expect(tab(el(wrapper, 'title'), false).defaultPrevented).toBe(false)
    expect(tab(el(wrapper, 'between'), true).defaultPrevented).toBe(false)
    expect(tab(el(wrapper, 'between'), false).defaultPrevented).toBe(false)
    wrapper.unmount()
  })
})

describe('useFocusTrap, a part of the window put out of sight', () => {
  beforeEach(() => {
    document.body.innerHTML = ''
  })

  it.each([
    ['last', 'first', false],
    ['first', 'last', true],
  ])('goes round from the %s control in sight to the %s one', async (from, to, shiftKey) => {
    const outOfSight = (how: object) => h('div', how, [h('p', [h('button', 'out of sight')])])
    const wrapper = mountWindow(() => [
      outOfSight({ style: 'display: none' }),
      h('button', { id: 'first' }, 'first'),
      h('button', { id: 'last' }, 'last'),
      outOfSight({ style: 'visibility: hidden' }),
      outOfSight({ hidden: true }),
    ])
    await flushPromises()
    ;(wrapper.find(`#${from}`).element as HTMLElement).focus()

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', shiftKey, cancelable: true }))

    expect(document.activeElement?.id).toBe(to)
    wrapper.unmount()
  })
})

describe('useFocusTrap, a control that goes away under the focus', () => {
  type Control = { id: string; off?: boolean }

  const all = (...ids: string[]): Control[] => ids.map(id => ({ id }))

  function buildWindow(...ids: string[]) {
    const controls = ref(all(...ids))
    const active = ref(true)
    const wrapper = mountWindow(
      () => controls.value.map(({ id, off }) => h('button', { key: id, id, disabled: off }, id)),
      active,
    )
    const focus = (id: string) => (wrapper.find(`#${id}`).element as HTMLElement).focus()
    /** The window redrawn while `id` has the focus, which goes to the page. */
    const redraw = async (id: string, next: Control[]) => {
      focus(id)
      // A browser does it for a control that is greyed out, jsdom does not.
      ;(document.activeElement as HTMLElement).blur()
      controls.value = next
      await flushPromises()
      expect(document.activeElement).toBe(document.body)
    }
    return { active, controls, focus, redraw, wrapper }
  }

  function tab(shiftKey: boolean): string | undefined {
    const event = new KeyboardEvent('keydown', { key: 'Tab', shiftKey, cancelable: true })
    document.dispatchEvent(event)
    expect(event.defaultPrevented).toBe(true)
    return document.activeElement?.id
  }

  const greyed = { id: 'two', off: true }

  beforeEach(() => {
    document.body.innerHTML = ''
  })

  it.each([
    ['greyed out', [...all('close', 'one'), greyed, ...all('three', 'save')], 'three', 'one'],
    ['removed', all('close', 'one', 'three', 'save'), 'three', 'one'],
    ['back once the server answered', all('close', 'one', 'two', 'three'), 'three', 'one'],
    ['pushed down by what it brought', all('close', 'one', 'new', 'two', 'three'), 'new', 'one'],
    ['removed with its list', all('close', 'back', 'title', 'text', 'type'), 'back', 'close'],
    ['removed with all the others', all('back', 'title', 'text'), 'back', 'text'],
  ])('leaves its place to its neighbours: %s', async (_, next, after, before) => {
    for (const shiftKey of [false, true]) {
      const { redraw, wrapper } = buildWindow('close', 'one', 'two', 'three', 'save')
      await flushPromises()
      await redraw('two', next)
      expect(tab(shiftKey)).toBe(shiftKey ? before : after)
      wrapper.unmount()
    }
  })

  it('goes round from either end, and back to the only one left', async () => {
    const { redraw, wrapper } = buildWindow('close', 'one', 'save')
    await flushPromises()
    await redraw('save', [...all('close', 'one'), { id: 'save', off: true }])
    expect(tab(false)).toBe('close')
    await redraw('close', [{ id: 'close', off: true }, ...all('one', 'save')])
    expect(tab(true)).toBe('save')
    await redraw('save', all('save'))
    expect(tab(false)).toBe('save')
    wrapper.unmount()
  })

  it('is remembered below the window that asks to confirm', async () => {
    const below = buildWindow('close', 'one', 'two', 'three')
    await flushPromises()
    below.focus('two')
    const above = buildWindow('cancel', 'confirm')
    await flushPromises()
    above.focus('confirm')

    below.controls.value = all('close', 'one', 'three')
    above.active.value = false
    above.wrapper.unmount()
    await flushPromises()

    expect(document.activeElement).toBe(document.body)
    expect(tab(false)).toBe('three')
    below.wrapper.unmount()
  })

  it('is forgotten once the window closes', async () => {
    const { active, focus, wrapper } = buildWindow('close', 'one', 'two')
    await flushPromises()
    focus('one')
    active.value = false
    await flushPromises()
    active.value = true
    await flushPromises()
    ;(document.activeElement as HTMLElement).blur()

    expect(tab(false)).toBe('close')
    wrapper.unmount()
  })
})

describe('useFocusTrap, stacked windows', () => {
  beforeEach(() => {
    document.body.innerHTML = ''
  })

  const press = (key: string) =>
    document.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }))

  it('leaves the keyboard to the last window opened, then to the one below', async () => {
    const below = buildHarness()
    const above = buildHarness()
    below.refs.active.value = true
    await flushPromises()
    above.refs.active.value = true
    await flushPromises()

    press('Escape')
    expect(above.onEscape).toHaveBeenCalledTimes(1)
    expect(below.onEscape).not.toHaveBeenCalled()

    above.refs.active.value = false
    await flushPromises()
    press('Escape')
    expect(above.onEscape).toHaveBeenCalledTimes(1)
    expect(below.onEscape).toHaveBeenCalledTimes(1)
    below.wrapper.unmount()
    above.wrapper.unmount()
  })

  it('tells the page behind, live, until the last window is closed', async () => {
    const behind = computed(isKeyboardTrapped)
    expect(behind.value).toBe(false)
    const [first, second] = [buildHarness(), buildHarness()]
    first.refs.active.value = true
    second.refs.active.value = true
    await flushPromises()
    expect(behind.value).toBe(true)

    first.refs.active.value = false
    await flushPromises()
    expect(behind.value).toBe(true)
    second.wrapper.unmount()
    expect(behind.value).toBe(false)
    first.wrapper.unmount()
  })

  it('keeps the keyboard on the top window when the one below goes away first', async () => {
    const below = buildHarness()
    const above = buildHarness()
    below.refs.active.value = true
    await flushPromises()
    above.refs.active.value = true
    await flushPromises()

    below.wrapper.unmount()
    press('Escape')
    expect(above.onEscape).toHaveBeenCalledTimes(1)
    expect(below.onEscape).not.toHaveBeenCalled()
    above.wrapper.unmount()
  })
})
