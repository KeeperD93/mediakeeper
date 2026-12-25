import { describe, it, expect } from 'vitest'
import { parseActivityLog, parseActivityAlert } from '@/components/dashboard/activityLog'

// Pure parsers: the fake `t` echoes its key (and appends `|<user>` for messages
// carrying a `user` param) so we can assert which translation is selected and
// that the username was extracted — never read from Emby's localized `name`.
const t = (key, params) => (params ? `${key}|${params.user ?? ''}` : key)

describe('parseActivityLog', () => {
  it('maps playback.start to the watching action with media + device (FR)', () => {
    expect(
      parseActivityLog(
        { type: 'playback.start', name: 'Alice est en train de lire Mon Film sur Salon TV' },
        t,
      ),
    ).toEqual({
      user: 'Alice',
      action: 'dashboard.watching',
      media: 'Mon Film',
      rawMediaName: 'Mon Film',
      device: 'Salon TV',
    })
  })

  it('maps playback.stop to the finished action and omits the device', () => {
    const r = parseActivityLog(
      {
        type: 'playback.stop',
        name: "Alice vient d'arrêter la lecture de Ma Série - S2, Ep3 - Titre sur Salon TV",
      },
      t,
    )
    expect(r.action).toBe('dashboard.finished')
    expect(r.media).toBe('Ma Série - S2, Ep3 - Titre')
    expect(r.rawMediaName).toBe('Ma Série')
    expect(r.device).toBe('')
  })

  it('takes what the server found by the ids, whatever the language of the sentence', () => {
    const found = {
      user: 'Alice',
      media: 'Test Show S02E03',
      title: 'Test Show',
      device: 'Test TV',
    }
    const name = 'Alice hat die Wiedergabe von Test Show auf Test TV gestartet'

    expect(parseActivityLog({ type: 'playback.start', name, ...found }, t)).toEqual({
      user: 'Alice',
      action: 'dashboard.watching',
      media: 'Test Show S02E03',
      rawMediaName: 'Test Show',
      device: 'Test TV',
    })
    expect(parseActivityLog({ type: 'playback.stop', name, ...found }, t).device).toBe('')
  })

  it('keeps the device of the sentence when the server only found the title', () => {
    const r = parseActivityLog(
      {
        type: 'playback.start',
        name: 'Alice is playing Test Movie on Test TV',
        media: 'Test Movie',
        title: 'Test Movie',
        device: '',
      },
      t,
    )
    expect(r.device).toBe('Test TV')
  })

  it('maps user.authenticated to the signedIn action with no media', () => {
    expect(
      parseActivityLog(
        { type: 'user.authenticated', name: "Bob s'est authentifié sur MonServeur" },
        t,
      ),
    ).toEqual({
      user: 'Bob',
      action: 'dashboard.signedIn',
      media: '',
      rawMediaName: '',
      device: '',
    })
  })

  it('parses an English Emby playback entry (action stays locale-independent)', () => {
    const r = parseActivityLog(
      { type: 'playback.start', name: 'Carol is playing My Movie on Living Room' },
      t,
    )
    expect(r.user).toBe('Carol')
    expect(r.action).toBe('dashboard.watching')
    expect(r.media).toBe('My Movie')
    expect(r.device).toBe('Living Room')
  })

  it('keeps the title intact when it itself contains the device separator', () => {
    const r = parseActivityLog(
      {
        type: 'playback.start',
        name: 'Frank est en train de lire Le Pont sur la Rivière sur Chromecast',
      },
      t,
    )
    expect(r.media).toBe('Le Pont sur la Rivière')
    expect(r.device).toBe('Chromecast')
  })

  it('leaves the device empty when the entry has no separator', () => {
    const r = parseActivityLog(
      { type: 'playback.start', name: 'Eve est en train de lire Film Sans Device' },
      t,
    )
    expect(r.media).toBe('Film Sans Device')
    expect(r.device).toBe('')
  })

  it('falls back to the raw label for an unknown type', () => {
    const r = parseActivityLog({ type: 'system.unhandled', name: 'Raw Emby text' }, t)
    expect(r.user).toBe('dashboard.system')
    expect(r.action).toBe('Raw Emby text')
    expect(r.media).toBe('')
  })

  it('translates a plugin update, extracting plugin + version (FR Emby)', () => {
    const tt = (key, p) => (p ? `${key}|${p.plugin}|${p.version}` : key)
    const r = parseActivityLog(
      {
        type: 'plugins.pluginupdated',
        name: 'Plugin est mis à jour vers 1.2.3 sur Emby',
      },
      tt,
    )
    expect(r.user).toBe('dashboard.system')
    expect(r.action).toBe('dashboard.pluginUpdated|Plugin|1.2.3')
    expect(r.media).toBe('')
  })

  it('translates a plugin update from an English Emby entry', () => {
    const tt = (key, p) => (p ? `${key}|${p.plugin}|${p.version}` : key)
    const r = parseActivityLog(
      {
        type: 'plugins.pluginupdated',
        name: 'Plugin has been updated to 1.2.3 on Emby',
      },
      tt,
    )
    expect(r.action).toBe('dashboard.pluginUpdated|Plugin|1.2.3')
  })

  it('falls back to the raw label when a plugin update name is unparseable', () => {
    const r = parseActivityLog(
      { type: 'plugins.pluginupdated', name: 'Unexpected format string' },
      t,
    )
    expect(r.action).toBe('Unexpected format string')
  })

  it('keeps the backend-provided user instead of parsing the name', () => {
    const r = parseActivityLog({ type: 'user.authenticated', name: 'irrelevant', user: 'Dave' }, t)
    expect(r.user).toBe('Dave')
    expect(r.action).toBe('dashboard.signedIn')
  })
})

describe('parseActivityAlert', () => {
  it('localizes a failed sign-in and keeps the attempted username (FR)', () => {
    const r = parseActivityAlert(
      {
        type: 'user.authenticationfailed',
        name: 'Tentative de connexion échouée pour mallory sur MonServeur',
      },
      t,
    )
    expect(r).toBe('dashboard.signInFailedFor|mallory')
  })

  it('extracts the username from an English failed-sign-in line', () => {
    const r = parseActivityAlert(
      { type: 'user.authenticationfailed', name: 'Failed sign-in for trudy from Roku' },
      t,
    )
    expect(r).toBe('dashboard.signInFailedFor|trudy')
  })

  it('extracts the username when no trailing separator is present', () => {
    const r = parseActivityAlert(
      { type: 'user.authenticationfailed', name: 'Tentative de connexion échouée pour mallory' },
      t,
    )
    expect(r).toBe('dashboard.signInFailedFor|mallory')
  })

  it('falls back to the generic label when no username can be extracted', () => {
    const r = parseActivityAlert(
      { type: 'user.authenticationfailed', name: 'Authentication failure' },
      t,
    )
    expect(r).toBe('dashboard.signInFailed')
  })

  it('keeps the raw Emby label for unmapped alert types', () => {
    const r = parseActivityAlert({ type: 'plugin.installed', name: 'Plugin X installed' }, t)
    expect(r).toBe('Plugin X installed')
  })

  it('localizes a password-change alert from the backend-resolved user', () => {
    const r = parseActivityAlert(
      {
        type: 'user.passwordchanged',
        name: 'Le mot de passe a été modifié pour User_test sur X',
        user: 'User_test',
      },
      t,
    )
    expect(r).toBe('dashboard.alertPasswordChanged|User_test')
  })

  it('localizes a user-created alert (name has no "pour", user comes from backend)', () => {
    const r = parseActivityAlert(
      {
        type: 'user.created',
        name: 'Le nouvel utilisateur User_test est créé sur X',
        user: 'User_test',
      },
      t,
    )
    expect(r).toBe('dashboard.alertUserCreated|User_test')
  })

  it('localizes a policy-update alert, parsing the user from the name as fallback', () => {
    const r = parseActivityAlert(
      {
        type: 'user.policyupdated',
        name: 'La stratégie utilisateur a été mise à jour pour User_test sur X',
      },
      t,
    )
    expect(r).toBe('dashboard.alertPolicyUpdated|User_test')
  })

  it('localizes plugin install/uninstall alerts', () => {
    expect(parseActivityAlert({ type: 'plugins.plugininstalled', name: 'x' }, t)).toBe(
      'dashboard.alertPluginInstalled',
    )
    expect(parseActivityAlert({ type: 'plugins.pluginuninstalled', name: 'x' }, t)).toBe(
      'dashboard.alertPluginUninstalled',
    )
  })

  it('falls back to the raw name when a user alert has no resolvable user', () => {
    const r = parseActivityAlert(
      { type: 'user.created', name: 'Raw text without user', user: '' },
      t,
    )
    expect(r).toBe('Raw text without user')
  })
})
