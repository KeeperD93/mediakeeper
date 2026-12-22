/**
 * The confirmation opens above a window that listens to the keyboard too: the
 * keys go to the confirmation alone, then the focus returns where it was.
 */
import { describe, it, expect, vi, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { nextTick } from 'vue'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: k => k }) }))

import MkConfirmDialog from '@/components/common/MkConfirmDialog.vue'
import ListFormModal from '@/components/portal/lists/ListFormModal.vue'
import { useConfirm, _useConfirmState } from '@/composables/useConfirm'

const confirm = useConfirm()
const { state, cancel } = _useConfirmState()

const mounted = []

function mountDialog() {
  const w = mount(MkConfirmDialog, { attachTo: document.body })
  mounted.push(w)
  return w
}

// Closes on request, as its parents do.
function openWindow() {
  const w = mount(ListFormModal, {
    props: { open: true, mode: 'create', onClose: () => w.setProps({ open: false }) },
    attachTo: document.body,
  })
  mounted.push(w)
  return w
}

// From the focused element, as a browser does.
async function press(key, init = {}) {
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init })
  document.activeElement.dispatchEvent(event)
  await flushPromises()
  return event
}

describe('MkConfirmDialog — focus trap', () => {
  afterEach(async () => {
    while (state.value.open) {
      cancel()
      await nextTick()
    }
    mounted.splice(0).forEach(w => w.unmount())
  })

  it('leaves the window underneath open on Escape, the next one closes it', async () => {
    mountDialog()
    const win = openWindow()
    await flushPromises()
    const answer = confirm({ title: 'Delete?' })
    await flushPromises()

    await press('Escape')
    expect(await answer).toBe(false)
    expect(state.value.open).toBe(false)
    expect(win.emitted('close')).toBeUndefined()

    await press('Escape')
    expect(win.emitted('close')).toHaveLength(1)
  })

  it('closes one layer per Escape above two stacked windows', async () => {
    mountDialog()
    const below = openWindow()
    await flushPromises()
    const above = openWindow()
    await flushPromises()
    confirm({ title: 'Delete?' })
    await flushPromises()

    await press('Escape')
    expect(above.emitted('close')).toBeUndefined()
    expect(below.emitted('close')).toBeUndefined()

    await press('Escape')
    expect(above.emitted('close')).toHaveLength(1)
    expect(below.emitted('close')).toBeUndefined()

    await press('Escape')
    expect(below.emitted('close')).toHaveLength(1)
  })

  it('keeps Escape from a page that listens for it on the document', async () => {
    const onPageKeydown = vi.fn()
    document.addEventListener('keydown', onPageKeydown)
    mountDialog()
    confirm({ title: 'Delete?' })
    await flushPromises()

    await press('Escape')
    document.removeEventListener('keydown', onPageKeydown)

    expect(state.value.open).toBe(false)
    expect(onPageKeydown).not.toHaveBeenCalled()
  })

  it('wraps Tab and Shift+Tab between its two buttons', async () => {
    const w = mountDialog()
    openWindow()
    await flushPromises()
    confirm({ title: 'Delete?' })
    await flushPromises()
    const cancelBtn = w.get('.mk-confirm-btn-cancel').element
    const confirmBtn = w.get('.mk-confirm-btn-confirm').element
    expect(document.activeElement).toBe(cancelBtn)

    const back = await press('Tab', { shiftKey: true })
    expect(back.defaultPrevented).toBe(true)
    expect(document.activeElement).toBe(confirmBtn)

    const forward = await press('Tab')
    expect(forward.defaultPrevented).toBe(true)
    expect(document.activeElement).toBe(cancelBtn)
  })

  it('gives the focus back to the control that asked, a queued prompt included', async () => {
    mountDialog()
    const win = openWindow()
    await flushPromises()
    const opener = win.get('input').element
    opener.focus()
    confirm({ title: 'First?' })
    confirm({ title: 'Second?' })
    await flushPromises()
    expect(document.activeElement).not.toBe(opener)

    await press('Escape')
    expect(state.value).toMatchObject({ open: true, title: 'Second?' })
    expect(document.activeElement).not.toBe(opener)

    await press('Escape')
    expect(state.value.open).toBe(false)
    expect(document.activeElement).toBe(opener)
  })
})
