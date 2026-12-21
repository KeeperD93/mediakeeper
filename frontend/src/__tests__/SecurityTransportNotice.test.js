/**
 * Settings > Security — the notice shown while the page itself answers in the clear.
 * It must key on the scheme alone: a forced cookie flag encrypts nothing.
 */
import { describe, it, expect, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import SecurityTransportNotice from '@/components/settings/security/SecurityTransportNotice.vue'
import { TLS_GUIDE_URL } from '@/constants/security'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: k => k }) }))

const render = transport => mount(SecurityTransportNotice, { props: { transport } })

describe('Security tab — transport notice', () => {
  it('stays away until the state has been read', () => {
    expect(render(null).find('.sec-transport').exists()).toBe(false)
  })

  it('stays away when the page answered over https', () => {
    const w = render({ scheme: 'https', secure_cookies: true })
    expect(w.find('.sec-transport').exists()).toBe(false)
  })

  it('shows up on a clear answer, as an alert, with the guide link', () => {
    const w = render({ scheme: 'http', secure_cookies: false })
    expect(w.find('.sec-transport').exists()).toBe(true)
    expect(w.find('.sec-transport').attributes('role')).toBe('alert')
    expect(w.find('a').attributes('href')).toBe(TLS_GUIDE_URL)
    expect(w.find('a').attributes('rel')).toBe('noopener')
  })

  it('keeps warning when the cookie flag was forced on a clear answer', () => {
    const w = render({ scheme: 'http', secure_cookies: true, cookie_secure_set: true })
    expect(w.find('.sec-transport').exists()).toBe(true)
  })
})
