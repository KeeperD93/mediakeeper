/** Categories of a version, in the order they are read. The server names them as the changelog does. */
export const CHANGELOG_KIND = Object.freeze({
  ACTION: 'action',
  ADDED: 'added',
  CHANGED: 'changed',
  FIXED: 'fixed',
  REMOVED: 'removed',
} as const)

export type ChangelogKind = (typeof CHANGELOG_KIND)[keyof typeof CHANGELOG_KIND]

export const CHANGELOG_KINDS: readonly ChangelogKind[] = Object.freeze(
  Object.values(CHANGELOG_KIND),
)

/** Kinds counted in the header, where a click keeps only their lines. */
export const COUNTED_KINDS: readonly ChangelogKind[] = Object.freeze([
  CHANGELOG_KIND.ADDED,
  CHANGELOG_KIND.CHANGED,
  CHANGELOG_KIND.FIXED,
])

/** The two parts of the application, each with its own changelog. */
export const CHANGELOG_SIDE = Object.freeze({
  ADMIN: 'admin',
  PORTAL: 'portal',
} as const)

export type ChangelogSide = (typeof CHANGELOG_SIDE)[keyof typeof CHANGELOG_SIDE]

/** Entries of the menu that are no topic: what the admin has to do, and every line. */
export const TOPIC_TODO = 'todo'
export const TOPIC_ALL = 'all'
/** Where the topics too small for an entry of their own go. */
export const TOPIC_OTHERS = 'others'
/** Whatever no rule below recognises. */
export const TOPIC_FALLBACK = 'interface'

/** A topic with fewer lines than this shares « Others » with the ones like it. */
export const TOPIC_MIN_LINES = 3

/** Longer than this, what comes before the dash is a sentence, not the name of a page. */
export const PAGE_NAME_MAX_CHARS = 45

export interface TopicRule {
  id: string
  /** Beginnings of words, French then English, without accents: see `topicOf`. */
  words: readonly string[]
}

const wordList = (list: string): readonly string[] => list.split(',').map(one => one.trim())

/**
 * Which topic a line belongs to, from the name of the page it starts with. The first rule
 * that recognises a word wins: their order settles « Portal users » or « XP and leaderboard ».
 */
export const TOPIC_RULES: Readonly<Record<ChangelogSide, readonly TopicRule[]>> = Object.freeze({
  admin: [
    {
      id: 'users',
      words:
        wordList(`utilisateur, administrateur, connexion, deconnexion, reconnexion, mot de passe,
        fiche joueur, user, administrator, sign in, sign out, login, reconnect, password,
        player sheet, session, avatar, onboarding`),
    },
    {
      id: 'notifications',
      words: wordList(`cloche, alerte, bell, alert, notification, discord, webhook`),
    },
    {
      id: 'portal',
      words: wordList(`portail, actualite, aide, probleme, signalement, remontee, trophee, niveau,
        classement, evenement, demande, television, liste, decouvrir, recommandation,
        mise en avant, soiree, recap, profil, portal, news, help, issue, report form,
        feedback, bug reporting, troph, level, leaderboard, event, request, live tv, list,
        discover, recommendation, featured, daily digest, moderation, ticket, xp, adult,
        chat, top 20`),
    },
    {
      id: 'library',
      words: wordList(`gestionnaire, media manager, mediatheque, doublon, sante, affiche,
        bandes annonces, titre bloque, media library, duplicate, health, poster, trailer,
        blocked title`),
    },
    {
      id: 'subtitles',
      words: wordList(`sous titre, subtitle`),
    },
    {
      id: 'stats',
      words: wordList(`statisti, stats`),
    },
    {
      id: 'watchlist',
      words: wordList(`suivi, watchlist, series tracking, follow up`),
    },
    {
      id: 'security',
      words: wordList(`securite, confidentialite, rgpd, sauvegarde, renforcement, security, privacy,
        gdpr, backup, hardening, csrf, csp, xss, blacklist, proxy, image proxy`),
    },
    {
      id: 'system',
      words:
        wordList(`planificateur, journaux, mises a jour, assistant, installation, reseau, conteneur,
        serveur, redemarrage, lents, fuseau, langue, parametre, reglage, demarrage,
        base de donnees, dependance, deploiement, scheduler, log, update, setup, instance,
        network, container, server, slow, time zone, language, setting, startup, database,
        dependenc, frontend deps, deployment, maintenance, debug, configuration, tmdb,
        migration, build, test, api`),
    },
  ],
  portal: [
    {
      id: 'trophies',
      words: wordList(`trophee, affilee, niveau, points de visionnage, badges epingles, classement,
        top du mois, trophy, trophies, achievement, days in a row, level, pinned badge,
        leaderboard, top of the month, xp`),
    },
    {
      id: 'home',
      words: wordList(`accueil, quoi de neuf, surpr, recherche, catalogue, carrousel, decouvrir,
        premiere connexion, bouton en bas, jaquette, recommande, reprendre la lecture,
        affiche, nouveautes, home, what s new, today s digest, search, catalog, carousel,
        discover, first sign in, button at the bottom, poster, recommended,
        continue watching, hero, genres, top genres`),
    },
    {
      id: 'nights',
      words:
        wordList(`soiree, salle, evenement, calendrier, movie night, cinema room, event, calendar,
        upcoming event, invitation`),
    },
    {
      id: 'lists',
      words: wordList(`liste, list`),
    },
    {
      id: 'help',
      words:
        wordList(`aide, probleme, signaler, signalement, remontee, sondage, soutien, credit, help,
        issue, report, feedback, poll, support, chat, ticket`),
    },
    {
      id: 'titles',
      words:
        wordList(`fiche, page d un titre, sous titre, subtitle, page detail, page personne, personne saga, titre, demande,
        bandes annonces, cartes media, pastille, title, series page, page of a movie,
        detail page, media detail, media card, person page, person saga, request, trailer,
        availability`),
    },
    {
      id: 'profile',
      words:
        wordList(`profil, pseudo, dernieres lectures, temps de visionnage, retrospective, username,
        recent watches, watch time, year in review, avatar`),
    },
    {
      id: 'account',
      words: wordList(`connexion, deconnexion, reconnexion, parametre, donnees personnelles,
        confidentialite, compte, preference, administrateur, sign in, sign out, login,
        reconnect, setting, personal data, privacy, account, administrator, session,
        adult, contenu adulte, contenus adultes, masquer les contenus`),
    },
    {
      id: 'notifications',
      words: wordList(`cloche, bell, notification`),
    },
  ],
})

/** The topics as the menu shows them: the order of the pages, not of the rules. */
export const TOPIC_ORDER: Readonly<Record<ChangelogSide, readonly string[]>> = Object.freeze({
  admin: [
    'stats',
    'watchlist',
    'library',
    'subtitles',
    'notifications',
    'portal',
    'users',
    'security',
    'system',
    TOPIC_FALLBACK,
  ],
  portal: [
    'home',
    'titles',
    'nights',
    'lists',
    'trophies',
    'profile',
    'account',
    'notifications',
    'help',
    TOPIC_FALLBACK,
  ],
})
