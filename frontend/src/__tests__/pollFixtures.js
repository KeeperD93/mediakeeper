import { mount } from '@vue/test-utils'
import i18n from '@/i18n'

/** Mount with the real words, in French: what is said matters as much as what is sent. */
export function mountInFrench(component, { global = {}, ...options } = {}) {
  i18n.global.locale.value = 'fr'
  return mount(component, {
    attachTo: document.body,
    global: { plugins: [i18n], mocks: { $t: i18n.global.t }, ...global },
    ...options,
  })
}

/** A poll as the server describes it, open for two days, to choose from, with names on show. */
export const aPoll = (changes = {}) => ({
  id: 7,
  question: 'Which movie?',
  description: null,
  options: ['Comedy', 'Drama'],
  free_text: false,
  multiple: false,
  anonymous: false,
  results_visible: true,
  names_visible: true,
  revision: 1,
  open: true,
  ends_at: new Date(Date.now() + 49 * 3600e3).toISOString(),
  ends_local: '2026-07-14T18:30:00',
  voters: 3,
  votes: [2, 1],
  leading: [0],
  shows_names: true,
  ...changes,
})
