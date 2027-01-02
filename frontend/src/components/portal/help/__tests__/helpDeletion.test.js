/** Deleting an article is asked in the application, never by the browser, and only a yes deletes it. */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const confirm = vi.hoisted(() => vi.fn())
const help = vi.hoisted(() => ({
  listTrash: vi.fn(),
  hardDelete: vi.fn(),
  softDelete: vi.fn(),
}))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => confirm }))
vi.mock('@/composables/portal/usePortalHelpAdmin', () => ({ usePortalHelpAdmin: () => help }))

import i18n from '@/i18n'
import HelpEditView from '@/components/portal/help/HelpEditView.vue'
import HelpTrashView from '@/components/portal/help/HelpTrashView.vue'

const ARTICLE = { id: 4, title: 'Test article', body_html: '', category: 'lists', deleted_at: null }
const global = { plugins: [i18n], stubs: { RichTextEditor: true } }

beforeEach(() => {
  vi.clearAllMocks()
  vi.stubGlobal('confirm', () => {
    throw new Error('asked by the browser')
  })
  help.listTrash.mockResolvedValue({ items: [ARTICLE], retentionDays: 30 })
})

async function remove(page) {
  await flushPromises()
  await page.find('.pt-help-edit-action--danger').trigger('click')
  await flushPromises()
  expect(confirm.mock.calls[0][0].variant).toBe('danger')
  return confirm.mock.calls[0][0].message
}

describe.each([
  [false, 0],
  [true, 1],
])('an answer of %s', (answer, deleted) => {
  beforeEach(() => confirm.mockResolvedValue(answer))

  it(`deletes for good ${deleted} article`, async () => {
    const page = mount(HelpTrashView, { global })
    expect(await remove(page)).toBe(i18n.global.t('portal.help.admin.confirmHardDelete'))
    expect(help.hardDelete).toHaveBeenCalledTimes(deleted)
    expect(page.emitted('purged') ?? []).toHaveLength(deleted)
  })

  it(`puts in the bin ${deleted} article`, async () => {
    const page = mount(HelpEditView, { props: { article: ARTICLE }, global })
    expect(await remove(page)).toBe(i18n.global.t('portal.help.admin.confirmDelete'))
    expect(help.softDelete).toHaveBeenCalledTimes(deleted)
    expect(page.emitted('deleted') ?? []).toHaveLength(deleted)
  })
})
