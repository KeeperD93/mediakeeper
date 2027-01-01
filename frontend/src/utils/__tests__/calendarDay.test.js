/** A release date is a day, the same for whoever reads it. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { applyLocaleEphemeral } from '@/i18n'
import { localizedDate } from '@/utils/datetime'
import { formatDate, toDate } from '@/utils/format'

describe.each(['America/New_York', 'America/Sao_Paulo', 'Europe/Paris', 'Asia/Tokyo'])(
  'in %s',
  zone => {
    beforeEach(() => vi.stubEnv('TZ', zone))
    afterEach(() => vi.unstubAllEnvs())

    it('shows the day itself', () => {
      applyLocaleEphemeral('en')
      expect(localizedDate('2026-12-25', { day: 'numeric', month: 'long' })).toBe('December 25')
      expect(formatDate('2026-12-25', 'en')).toBe('December 25, 2026')
    })

    it('still reads an instant at the hour of the reader', () => {
      expect(toDate('2026-12-25T12:00:00Z').getTime()).toBe(Date.UTC(2026, 11, 25, 12))
    })
  },
)
