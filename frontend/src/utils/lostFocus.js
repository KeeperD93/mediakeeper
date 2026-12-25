/**
 * Whether the keyboard has no place left on the page: the control it was on went away, or off,
 * which some browsers leave focused all the same.
 */
export const isFocusLost = () =>
  document.activeElement === document.body || Boolean(document.activeElement?.disabled)
