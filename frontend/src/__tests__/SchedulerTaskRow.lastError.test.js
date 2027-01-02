/**
 * A failed scheduler run is named by a translated sentence, in the row tooltip
 * and in its menu: what to do when the server stored the code of a refusal, else
 * the exception class it stored.
 */
import { describe, it, expect, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import fr from '@/locales/fr.json'

vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: key => key }),
}))

import { createI18n } from 'vue-i18n'
import SchedulerTaskRow from '@/components/settings/SchedulerTaskRow.vue'
import SchedulerTaskRowMenu from '@/components/settings/SchedulerTaskRowMenu.vue'

const TASK = {
  key: 'watchlist_scan',
  label: 'Watchlist scan',
  label_key: '',
  description: 'scheduler.watchlist_check',
  enabled: true,
  interval_sec: 3600,
  default_sec: 3600,
  last_run: null,
  last_status: 'error',
  last_error: 'TimeoutError',
  run_count: 2,
  progress: null,
}
const SENTENCES = [
  [
    'TimeoutError',
    'La dernière exécution a échoué (TimeoutError). Le détail est dans les journaux du serveur.',
  ],
  ['backup_directory_missing', fr.common.apiError.backup_directory_missing],
]
const { t } = createI18n({
  legacy: false,
  locale: 'fr',
  messages: { fr },
  missingWarn: false,
}).global
const global = { mocks: { $t: t } }
const noop = () => {}

describe('Scheduler last error', () => {
  it.each(SENTENCES)('says %s in the row tooltip', (last_error, sentence) => {
    const w = mount(SchedulerTaskRow, {
      global,
      props: {
        task: { ...TASK, last_error },
        schedEditValues: {},
        intervalToAmount: () => 1,
        formatSeconds: () => '1h',
        formatRunDate: () => '',
        schedStatusDot: () => 'dot-error',
        schedIsDirty: () => false,
        schedToggle: noop,
        schedSaveInterval: noop,
        schedReset: noop,
        schedRunNow: noop,
        schedOnAmountChange: noop,
        schedOnUnitChange: noop,
      },
    })
    expect(w.get('.str-meta-error').attributes('title')).toBe(sentence)
    w.unmount()
  })

  it.each(SENTENCES)('says %s in the task menu', (last_error, sentence) => {
    const w = mount(SchedulerTaskRowMenu, {
      global,
      props: { task: { ...TASK, last_error }, formatSeconds: () => '1h' },
    })
    expect(w.get('.strm-error-body').text()).toBe(sentence)
    w.unmount()
  })
})
