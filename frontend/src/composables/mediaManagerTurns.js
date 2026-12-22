const _turns = { search: 0, names: 0 }
/**
 * Whoever takes a turn ends the one before: a search or a generation under way
 * asks the function returned whether what it brings is still wanted.
 */
export function takeTurn(kind) {
  const turn = ++_turns[kind]
  return () => _turns[kind] === turn
}
