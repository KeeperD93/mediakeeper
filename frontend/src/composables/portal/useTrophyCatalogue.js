import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { TROPHY_FILTER } from '@/constants/adminDebug'
import { localizedDate } from '@/utils/datetime'
import { localizedNumber } from '@/utils/localizedNumber'

const DAY_OF_THE_YEAR = /^\d\d-\d\d$/

function shownValue(value) {
  if (typeof value === 'number') return localizedNumber(value)
  // Of a leap year, so that any day exists: only the day and the month are written.
  return DAY_OF_THE_YEAR.test(value)
    ? localizedDate(`2028-${value}`, { day: 'numeric', month: 'long' })
    : value
}

/** The numbers the server read from the rules, as a text of the page writes them. */
export const shownValues = values =>
  Object.fromEntries(Object.entries(values).map(([name, value]) => [name, shownValue(value)]))

/** How a trophy is earned, in words. `threshold`: what a Master asks for depends on who asks. */
export const howToText = (t, { how_to: { rule, values }, threshold: usual }, threshold = usual) =>
  t(
    `portal.admin.debug.howTo.${rule}`,
    { ...shownValues(values), threshold: localizedNumber(threshold) },
    threshold,
  )

/**
 * « Palier 3 », or nothing for a trophy that has a single one: its number is only its rarity, and
 * would say that there are others.
 */
export const tierText = (t, { tier, tiers }) =>
  tiers === 1 ? '' : t('portal.admin.debug.tier', { n: tier })

/** Letters alone: « noel » finds « Esprit de Noël ». */
export const searched = text => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().trim()

/** Whether to keep how it is earned for later: the administrator plays too. */
export const isHidden = (trophy, revealed) => trophy.secret && !revealed.has(trophy.id)

/**
 * The trophies of the debug page, searched by name and filtered.
 * `trophies` and `standings` (by trophy id, null without a member) are getters.
 */
export function useTrophyCatalogue(trophies, standings) {
  const { t } = useI18n()

  const query = ref('')
  const category = ref('')
  const tier = ref('')
  const held = ref(TROPHY_FILTER.ALL)

  // A secret trophy also shows under the category it is about, as on the wall of the members.
  const categories = computed(() => [...new Set(trophies().map(trophy => trophy.category))])
  const tiers = computed(() =>
    [...new Map(trophies().map(trophy => [trophy.tier, trophy.rarity]))]
      .map(([level, rarity]) => ({ level, rarity }))
      .sort((a, b) => a.level - b.level),
  )

  function isHeldAsAsked(trophy) {
    if (held.value === TROPHY_FILTER.ALL || !standings()) return true
    const isHeld = Boolean(standings().get(trophy.id)?.unlocked)
    return isHeld === (held.value === TROPHY_FILTER.HELD)
  }

  const found = computed(() => {
    const wanted = searched(query.value)
    return trophies().filter(
      trophy =>
        (!category.value ||
          [trophy.category, trophy.secondary_category].includes(category.value)) &&
        (!tier.value || trophy.tier === tier.value) &&
        isHeldAsAsked(trophy) &&
        // Never by its description: the one of a secret trophy tells how to earn it.
        (searched(t(trophy.name_key)).includes(wanted) || trophy.id.includes(wanted)),
    )
  })

  // The tiers of one trophy bear one name.
  const families = computed(() => {
    const byName = new Map()
    for (const trophy of found.value) {
      const tiersOf = byName.get(trophy.name_key)
      if (tiersOf) tiersOf.push(trophy)
      else byName.set(trophy.name_key, [trophy])
    }
    return [...byName.values()]
  })

  return { query, category, tier, held, categories, tiers, found, families }
}
