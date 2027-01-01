import { COUNTRY_CODES } from '@/constants/countries'
import { formatCountry } from '@/utils/formatIntlLabel'
import { browserZone } from '@/utils/instanceTimezone'

// ``timeZones`` before browsers named it ``getTimeZones``, neither in the oldest ones.
function zonesOf(code) {
  const place = new Intl.Locale('und', { region: code })
  return place.getTimeZones?.() ?? place.timeZones ?? []
}

/**
 * The country the browser seems to be in, '' when nothing tells. Its time zone comes first: many
 * read in a language of another country. ``languages`` count only with a country of their own.
 */
export function browserCountry(zone = browserZone(), languages = navigator.languages ?? []) {
  const regions = languages.map(tag => new Intl.Locale(tag).region)
  return (
    COUNTRY_CODES.find(code => zonesOf(code).includes(zone)) ??
    regions.find(code => COUNTRY_CODES.includes(code)) ??
    ''
  )
}

/** Every country, named in ``locale`` and in its alphabetical order. */
export function countryRows(locale) {
  return COUNTRY_CODES.map(code => ({ code, label: formatCountry(code, locale) })).sort((a, b) =>
    a.label.localeCompare(b.label, locale),
  )
}
