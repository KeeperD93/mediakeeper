import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import { BACKUP_RETENTION_MODE } from '@/constants/backup'
import BackupRetentionSection from '../BackupRetentionSection.vue'

const box = wrapper => wrapper.find('input[type="checkbox"]')

describe('BackupRetentionSection', () => {
  it('shows the box as it is, and passes a change on', async () => {
    const wrapper = mount(BackupRetentionSection, { props: { keepLastComplete: false } })
    expect(box(wrapper).element.checked).toBe(false)

    await box(wrapper).setValue(true)

    expect(wrapper.emitted('update:keepLastComplete')).toEqual([[true]])
  })

  it('names the box by its label', () => {
    const wrapper = mount(BackupRetentionSection)

    expect(box(wrapper).element.closest('label').textContent).toContain('backup.keepLastComplete')
  })

  it('has no box while nothing is deleted', () => {
    const wrapper = mount(BackupRetentionSection, {
      props: { retentionMode: BACKUP_RETENTION_MODE.OFF },
    })

    expect(box(wrapper).exists()).toBe(false)
  })
})
