/**
 * Leaving for the sign-in page. It takes a moment to load, and this page stays on
 * screen meanwhile: whatever fails on it by then needs no message (useToast).
 */
let leaving = false

export function isLeavingForSignIn(): boolean {
  return leaving
}

export function openSignInPage(href: string): void {
  leaving = true
  window.location.href = href
}
