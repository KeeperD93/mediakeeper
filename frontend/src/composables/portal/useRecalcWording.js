import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { howToText, isHidden, shownValues } from '@/composables/portal/useTrophyCatalogue'
import { localizedNumber } from '@/utils/localizedNumber'

const SCOPE = 'portal.admin.debug.recalc'

/**
 * What the simulation says of a trophy, in words. `trophies`, the catalogue, and `revealed`, the
 * secret ones the administrator asked to reveal, are getters.
 */
export function useRecalcWording(trophies, revealed) {
  const { t } = useI18n()
  const byId = computed(() => new Map(trophies().map(trophy => [trophy.id, trophy])))

  const trophyOf = id => byId.value.get(id)

  /** Whether why it moves would tell how it is earned. */
  const isSecret = id => isHidden(trophyOf(id), revealed())

  function takenText({ achievement_id: id, reason, found, asked }) {
    const trophy = trophyOf(id)
    return t(`${SCOPE}.taken.${reason}`, {
      ...shownValues(trophy.how_to.values),
      n: localizedNumber(found),
      m: localizedNumber(asked),
      condition: howToText(t, trophy),
    })
  }

  const keptText = reason => t(`${SCOPE}.kept.${reason}`)

  return { trophyOf, isSecret, takenText, keptText }
}
