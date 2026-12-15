/**
 * StaffBadge — a shield beside a staff pseudo, named for screen readers and
 * explained on hover; nothing at all for a member.
 */
import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'

import StaffBadge from '@/components/common/StaffBadge.vue'
import { STAFF_BADGE } from '@/constants/staffBadge'
import en from '@/locales/en.json'
import fr from '@/locales/fr.json'

describe('StaffBadge', () => {
  it('names the admin badge and explains it on hover', () => {
    const badge = mount(StaffBadge, { props: { badge: STAFF_BADGE.ADMIN } }).find('.mk-staff-badge')
    expect(badge.attributes('role')).toBe('img')
    expect(badge.attributes('aria-label')).toBe('common.administrator')
    expect(badge.attributes('title')).toBe('common.administrator')
    // The icon itself stays silent: the name is read once.
    expect(badge.find('svg').attributes('aria-hidden')).toBe('true')
  })

  it('reads "Administrateur" in French and "Administrator" in English', () => {
    expect(fr.common.administrator).toBe('Administrateur')
    expect(en.common.administrator).toBe('Administrator')
  })

  it.each([null, undefined, 'viewer', 'moderator'])('renders nothing for %s', badge => {
    const wrapper = mount(StaffBadge, { props: { badge } })
    expect(wrapper.find('.mk-staff-badge').exists()).toBe(false)
    expect(wrapper.text()).toBe('')
  })
})
