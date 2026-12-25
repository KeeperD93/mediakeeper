/** The tabs of the debug page of the portal administration. */
export const DEBUG_TAB = Object.freeze({
  MEMBERS: 'members',
  CATALOGUE: 'catalogue',
  MAINTENANCE: 'maintenance',
} as const)

export type DebugTab = (typeof DEBUG_TAB)[keyof typeof DEBUG_TAB]
