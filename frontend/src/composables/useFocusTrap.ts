import { watch, nextTick, onBeforeUnmount, shallowReactive, type Ref } from 'vue'

export interface UseFocusTrapOptions {
  active: Ref<boolean>
  containerRef: Ref<HTMLElement | null>
  onEscape?: () => void
  initialFocusRef?: Ref<HTMLElement | null>
  returnFocusOnDeactivate?: boolean
}

const FOCUSABLE_SELECTOR = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled]):not([type="hidden"])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]:not([tabindex="-1"])',
  '[contenteditable="true"]',
].join(',')

// Open traps, the last opened on top. It alone answers the keyboard: a key pressed
// in a window opened above another must not act on both.
const openTraps = shallowReactive<Array<(event: KeyboardEvent) => void>>([])

/**
 * Whether a window holds the keyboard: a page's own shortcuts wait until it closes, and
 * so does what moves by itself behind it. Reactive: a computed or a watch follows it.
 */
export function isKeyboardTrapped(): boolean {
  return openTraps.length > 0
}

/** Shown, and all it is in too: a control of a hidden part does not take the focus. */
function isVisible(el: HTMLElement): boolean {
  const win = el.ownerDocument.defaultView
  if (!win) return true
  // Inherited from the part it is in, unlike display.
  if (win.getComputedStyle(el).visibility === 'hidden') return false
  for (let part: HTMLElement | null = el; part; part = part.parentElement) {
    if (win.getComputedStyle(part).display === 'none') return false
  }
  return true
}

function getFocusables(container: HTMLElement): HTMLElement[] {
  return Array.from(container.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)).filter(isVisible)
}

function comesBefore(el: HTMLElement, other: HTMLElement): boolean {
  return Boolean(el.compareDocumentPosition(other) & Node.DOCUMENT_POSITION_FOLLOWING)
}

export function useFocusTrap(options: UseFocusTrapOptions): void {
  if (typeof document === 'undefined') return

  const returnFocus = options.returnFocusOnDeactivate ?? true
  let previouslyFocused: HTMLElement | null = null
  let listenerAttached = false

  function onKeydown(event: KeyboardEvent): void {
    if (openTraps.at(-1) !== onKeydown) return
    const container = options.containerRef.value
    if (!container) return
    if (
      event.key === 'Escape' &&
      !event.altKey &&
      !event.ctrlKey &&
      !event.metaKey &&
      !event.shiftKey
    ) {
      event.preventDefault()
      if (options.onEscape) {
        // Spent here: the page underneath may listen for Escape on the document.
        event.stopPropagation()
        options.onEscape()
      }
      return
    }
    if (event.key !== 'Tab') return
    const focusables = getFocusables(container)
    if (focusables.length === 0) {
      event.preventDefault()
      container.focus()
      return
    }
    const first = focusables[0]
    const last = focusables[focusables.length - 1]
    const current = document.activeElement as HTMLElement | null
    // Focus out of the Tab order but inside: the container itself (its initial focus
    // without initialFocusRef, a click on the panel's text) or a title given the focus.
    // Before the first control it starts the cycle, after the last one it ends it.
    const outOfCycle = !!current && container.contains(current) && !focusables.includes(current)
    // A control greyed out or removed under the focus leaves it to the page behind.
    const lost = !current || current === document.body
    const atStart = lost || current === first || (outOfCycle && comesBefore(current, first))
    const atEnd = lost || current === last || (outOfCycle && comesBefore(last, current))
    if (event.shiftKey && atStart) {
      event.preventDefault()
      last.focus()
    } else if (!event.shiftKey && atEnd) {
      event.preventDefault()
      first.focus()
    }
  }

  function attach(): void {
    if (listenerAttached) return
    document.addEventListener('keydown', onKeydown, true)
    openTraps.push(onKeydown)
    listenerAttached = true
  }

  function detach(): void {
    if (!listenerAttached) return
    document.removeEventListener('keydown', onKeydown, true)
    openTraps.splice(openTraps.indexOf(onKeydown), 1)
    listenerAttached = false
  }

  function activate(): void {
    previouslyFocused = (document.activeElement as HTMLElement | null) ?? null
    attach()
    void nextTick(() => {
      if (!options.active.value) return
      const container = options.containerRef.value
      // Focusable but out of the Tab order: a click on the panel's text then
      // lands on the panel, not on <body>, so Shift+Tab still wraps.
      if (container && !container.hasAttribute('tabindex')) container.tabIndex = -1
      const target = options.initialFocusRef?.value ?? container
      target?.focus?.()
    })
  }

  function deactivate(): void {
    detach()
    if (!returnFocus) {
      previouslyFocused = null
      return
    }
    const target = previouslyFocused
    previouslyFocused = null
    if (!target || !target.isConnected) return
    void nextTick(() => target.focus?.())
  }

  watch(
    () => options.active.value,
    (isActive, wasActive) => {
      if (isActive && !wasActive) activate()
      else if (!isActive && wasActive) deactivate()
    },
    { immediate: true },
  )

  onBeforeUnmount(() => {
    if (listenerAttached) deactivate()
  })
}
