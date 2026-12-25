/**
 * "Requested by Alice on …", on the card of a title and on its page. The server gives no name when requests are
 * anonymous, nor for a member who keeps to themselves or left: the date then stands alone.
 */
export function requestedTooltip(t, request, date) {
  if (!date) return ''
  if (request.requested_by_self) return t('portal.card.tooltipRequestedByYou', { date })
  return request.requested_by
    ? t('portal.card.tooltipRequestedBy', { user: request.requested_by, date })
    : t('portal.card.tooltipRequestedOn', { date })
}
