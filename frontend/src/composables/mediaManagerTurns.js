import { naming } from './mediaManagerState'

const _turns = { search: 0, names: 0, destination: 0 }
/**
 * Whoever takes a turn ends the one before: a search, a generation or a choice
 * still waiting for the server asks the function returned whether what it
 * brings is wanted.
 */
export function takeTurn(kind) {
  const turn = ++_turns[kind]
  return () => _turns[kind] === turn
}

/** The names still being generated are given up: nobody waits for them any more. */
export function stopNaming() {
  takeTurn('names')
  naming.value = null
}
