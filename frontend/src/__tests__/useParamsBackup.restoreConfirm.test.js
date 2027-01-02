/**
 * A restore replaces what is there: the window says which backup, or which file,
 * what it replaces and what it leaves, before anything is sent.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { TOAST_TYPE } from '@/constants/toast'
import { formatBackupDate } from '@/utils/backupFormat'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'

const mocks = vi.hoisted(() => ({ apiFetch: vi.fn(), ask: vi.fn(), showToast: vi.fn() }))

vi.mock('@/i18n', () => ({ default: { global: { t: key => key } }, getLocale: () => 'en' }))
vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key, named) => key + (named ? JSON.stringify(named) : '') }),
}))
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiFetch: mocks.apiFetch, apiGet: vi.fn() }),
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: mocks.showToast }) }))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => mocks.ask }))

import { useParamsBackup } from '@/composables/useParamsBackup'

const BACKUP = {
  filename: 'mediakeeper_backup_20270101_081300.zip',
  created_at: '2027-01-01T08:13:00+00:00',
  size_bytes: 2048,
  components: {
    settings: true,
    preferences: true,
    scheduler: false,
    watchlist: true,
    pg_dump: true,
  },
}
const chosen = name => ({ target: { files: [new File(['x'.repeat(2048)], name)], value: name } })
const asked = () => mocks.ask.mock.calls[0][0]

describe('the question before a restore', () => {
  const ticked = useParamsBackup().selectedComponents

  beforeEach(() => {
    vi.clearAllMocks()
    mocks.ask.mockResolvedValue(true)
    mocks.apiFetch.mockResolvedValue({ json: async () => ({ results: { settings: 'ok' } }) })
  })
  afterEach(() => {
    ticked.value = { ...ticked.value, settings: true, preferences: true, watchlist: true }
  })

  it('names the backup, and the ticked parts it holds', async () => {
    ticked.value.preferences = false

    await useParamsBackup().restoreBackup(BACKUP)

    const date = formatBackupDate(BACKUP.created_at)
    expect(asked().message).toContain(`backup.restoreConfirm{"date":"${date}","size":"2`)
    expect(asked().message).toContain('"limits":"backup.restoreLimits"')
    expect(asked().items).toEqual(['backup.compSettings', 'backup.compWatchlist'])
    // The schedule is ticked, and the question did not name it: this backup has none.
    expect(JSON.parse(mocks.apiFetch.mock.calls[0][1].body).components).toMatchObject({
      settings: true,
      preferences: false,
      scheduler: false,
      watchlist: true,
    })
  })

  it('lists the ticked parts when the archive could not be read', async () => {
    await useParamsBackup().restoreBackup({ ...BACKUP, components: {} })

    expect(asked().items).toHaveLength(4)
    expect(mocks.apiFetch).toHaveBeenCalledOnce()
  })

  it.each(['settings.json', 'backup.zip'])('asks before a file is sent (%s)', async name => {
    mocks.ask.mockResolvedValue(false)
    const event = chosen(name)

    await useParamsBackup().uploadRestore(event)

    expect(asked().message).toContain(`backup.importConfirm{"name":"${name}","size":"2`)
    expect(asked().items).toHaveLength(4)
    expect(mocks.apiFetch).not.toHaveBeenCalled()
    expect(event.target.value).toBe('') // the same file can be chosen again
  })

  it('sends the file once agreed', async () => {
    await useParamsBackup().uploadRestore(chosen('settings.json'))

    expect(mocks.apiFetch.mock.calls.map(([url]) => url)).toEqual([
      '/api/backup/upload-restore-json',
    ])
  })

  it('sends nothing when refused', async () => {
    mocks.ask.mockResolvedValue(false)

    await useParamsBackup().restoreBackup(BACKUP)

    expect(mocks.apiFetch).not.toHaveBeenCalled()
  })

  it('asks nothing when the backup holds none of the ticked parts', async () => {
    Object.assign(ticked.value, { settings: false, preferences: false, watchlist: false })

    await useParamsBackup().restoreBackup(BACKUP)

    expect(mocks.ask).not.toHaveBeenCalled()
    expect(mocks.apiFetch).not.toHaveBeenCalled()
    expect(mocks.showToast).toHaveBeenCalledWith('backup.restoredNothing', TOAST_TYPE.WARN)
  })

  it('says in both languages that the database stays as it is', () => {
    expect(fr.backup.restoreLimits).toMatch(/base de données .* ne se restaure pas ici/)
    expect(en.backup.restoreLimits).toMatch(/database .* is not restored here/)
    for (const { backup } of [fr, en]) {
      expect(backup.restoreConfirm).toContain('{limits}')
      expect(backup.importConfirm).toContain('{limits}')
    }
  })
})
