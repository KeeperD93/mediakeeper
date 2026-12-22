/** The actions a bonus is limited to, in the admin's order; none means it covers them all. */
export const actionsOfXpEvent = event =>
  (event.action_filter || '')
    .split(',')
    .map(action => action.trim())
    .filter(Boolean)
