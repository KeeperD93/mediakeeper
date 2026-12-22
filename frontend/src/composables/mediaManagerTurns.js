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
