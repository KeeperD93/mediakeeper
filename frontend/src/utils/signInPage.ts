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

/** Settles the address without going there yet: the server may not be able to serve it. */
export function chooseSignInPage(href: string): void {
  if (!target) forgetOnceLeft()
  target = href
}

/** The page stays after all: it speaks and moves again. */
export function stayOnPage(): void {
  target = ''
}

/** Without an address, goes to the one settled, again if the browser stopped that load. */
export function openSignInPage(href: string = target): void {
  chooseSignInPage(href)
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
