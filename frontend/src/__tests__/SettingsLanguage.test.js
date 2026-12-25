/** Portal settings: the country of the instance, next to the default language. */
import { describe, it, expect, vi } from 'vitest'
import { reactive } from 'vue'
import { mount } from '@vue/test-utils'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ locale: { value: 'fr' } }) }))
vi.mock('@/i18n', () => ({ AVAILABLE_LOCALES: [{ code: 'fr', label: 'Français' }] }))

import SettingsLanguage from '@/components/portal/admin/settings/panels/SettingsLanguage.vue'

function open(country) {
  const draft = reactive({ default_language: '', country })
  const wrapper = mount(SettingsLanguage, { global: { provide: { settingsDraft: { draft } } } })
  return { draft, menu: wrapper.findAll('select')[1] }
}

describe('SettingsLanguage', () => {
  it('shows the country in force and writes the one picked', async () => {
    const { draft, menu } = open('FR')
    expect(menu.element.selectedOptions[0].text).toBe('France')
    await menu.setValue('DE')
    expect(draft.country).toBe('DE')
  })

  it('says a country is to choose as long as there is none, and never offers it again', async () => {
    const { menu } = open('')
    expect(menu.element.selectedOptions[0].text).toBe('settings.countryToChoose')
    await menu.setValue('JP')
    expect(menu.findAll('option').map(option => option.element.value)).not.toContain('')
  })
})
