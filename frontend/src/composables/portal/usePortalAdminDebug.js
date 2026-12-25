import { useApi } from '@/composables/useApi'

const BASE = '/api/portal/admin/debug'

/** Calls behind the portal's debug tools: XP, levels, trophies, checks on every player. */
export function usePortalAdminDebug() {
  const { apiGet, apiPost } = useApi()

  return {
    listUsers: async () => (await apiGet(`${BASE}/users`))?.items || [],
    // Every trophy, with how many hold it and the numbers its texts need.
    getCatalogue: () => apiGet(`${BASE}/achievements`),
    listHolders: async achievementId =>
      (await apiGet(`${BASE}/achievements/${achievementId}/holders`))?.items || [],
    // How far one member is on every trophy, with their XP and level.
    getMember: userId => apiGet(`${BASE}/users/${userId}/achievements`),
    grantXp: (userId, amount, note) =>
      apiPost(`${BASE}/grant-xp`, { user_id: userId, amount, note }),
    setLevel: (userId, level) => apiPost(`${BASE}/set-level`, { user_id: userId, level }),
    unlockAchievement: (userId, achievementId) =>
      apiPost(`${BASE}/unlock-achievement`, { user_id: userId, achievement_id: achievementId }),
    lockAchievement: (userId, achievementId) =>
      apiPost(`${BASE}/lock-achievement`, { user_id: userId, achievement_id: achievementId }),
    resetAchievementForAll: achievementId =>
      apiPost(`${BASE}/reset-achievement-for-all`, { achievement_id: achievementId }),
    recheckAllAchievements: () => apiPost(`${BASE}/recheck-all-achievements`, {}),
    simulateZoneCorrection: () => apiGet(`${BASE}/zone-correction/simulate`),
    // The zone and the plan of the simulation the admin saw: the server refuses any other.
    applyZoneCorrection: (timezone, plan) =>
      apiPost(`${BASE}/zone-correction/apply`, { timezone, plan }),
    simulateWatchXp: () => apiGet(`${BASE}/watch-xp/simulate`),
    // The moment and the plan of the simulation the admin saw: the server refuses another plan,
    // and a moment over an hour away.
    applyWatchXp: (asOf, plan) => apiPost(`${BASE}/watch-xp/apply`, { as_of: asOf, plan }),
  }
}
