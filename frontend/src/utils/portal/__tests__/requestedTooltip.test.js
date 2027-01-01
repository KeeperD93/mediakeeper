import { describe, expect, it } from 'vitest'
import { requestedTooltip } from '@/utils/portal/requestedTooltip'

const t = (key, named) => `${key.split('.').pop()} ${JSON.stringify(named)}`
const DATE = 'December 25, 2026'

describe('requestedTooltip', () => {
  it('names who asked, and says "you" to who just did', () => {
    expect(requestedTooltip(t, { requested_by: 'Alice' }, DATE)).toBe(
      `tooltipRequestedBy {"user":"Alice","date":"${DATE}"}`,
    )
    expect(requestedTooltip(t, { requested_by_self: true }, DATE)).toBe(
      `tooltipRequestedByYou {"date":"${DATE}"}`,
    )
  })

  it('says the date alone when the server gives no name', () => {
    const alone = `tooltipRequestedOn {"date":"${DATE}"}`
    // Anonymous requests, a private profile, an account erased for good.
    expect(requestedTooltip(t, {}, DATE)).toBe(alone)
    expect(requestedTooltip(t, { requested_by: null }, DATE)).toBe(alone)
    expect(requestedTooltip(t, { requested_by: null, requested_by_deleted: true }, DATE)).toBe(
      alone,
    )
  })

  it('says nothing without a date', () => {
    expect(requestedTooltip(t, { requested_by: 'Alice' }, '')).toBe('')
  })
})
