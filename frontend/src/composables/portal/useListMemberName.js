import { useI18n } from 'vue-i18n'

/**
 * What a contributor of a shared list is called. A private profile comes without a name:
 * the number of its row, sent to the owner, tells one from another.
 */
export function useListMemberName() {
  const { t } = useI18n()
  return ({ username, id }) =>
    username || (id ? t('portal.lists.numberedMember', { n: id }) : t('portal.lists.someMember'))
}
