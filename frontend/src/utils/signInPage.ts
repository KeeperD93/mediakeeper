/**
 * Leaving for the sign-in page, always by a full load: some twenty composables keep
 * what they loaded for as long as the page lives, and the next account must not find
 * it. The page stays on screen until the new one comes: whatever fails on it by then
 * needs no message (useToast), and no navigation may take it elsewhere (router).
 */
let target = ''

export function isLeavingForSignIn(): boolean {
  return target !== ''
}

/** Without an address, starts the load under way again: the browser may have stopped it. */
export function openSignInPage(href: string = target): void {
  if (!target) forgetOnceLeft()
  target = href
  window.location.href = href
}

// Back can bring a page back as it was, straight from the browser's memory: this one
// is emptied as it goes, and loads again if it returns.
function forgetOnceLeft(): void {
  window.addEventListener('pagehide', () => document.body.replaceChildren())
  window.addEventListener('pageshow', event => {
    if (event.persisted) window.location.reload()
  })
}
