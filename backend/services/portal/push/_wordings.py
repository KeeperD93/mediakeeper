"""What each pushed message says, in both languages, and the page it opens.

Read on a locked screen, by whoever looks at it: a message says what happened,
never the device, the reason or the content behind it. Those wait on the bell.
"""
from collections.abc import Callable
from typing import Final

from constants.notifications import (
    NOTIF_ACCESS_ENDING,
    NOTIF_ACHIEVEMENT_UNLOCKED,
    NOTIF_CHAT_MENTION,
    NOTIF_DISPLAY_NAME_RESET,
    NOTIF_EVENT_ROOM_OPEN,
    NOTIF_FAVORITE_GENRE_ADDED,
    NOTIF_HEALTH_PROBLEM,
    NOTIF_LEADERBOARD_MONTH,
    NOTIF_LEADERBOARD_TOP3,
    NOTIF_LEVEL_UP,
    NOTIF_LIST_ITEM_AVAILABLE,
    NOTIF_MAINTENANCE_STARTED,
    NOTIF_NEW_DEVICE,
    NOTIF_NEW_REQUEST,
    NOTIF_NEWS_PUBLISHED,
    NOTIF_PASSWORD_CHANGED,
    NOTIF_PORTAL_VERSION,
    NOTIF_REPORT_HANDLED,
    NOTIF_REQUEST_AVAILABLE,
    NOTIF_REQUEST_SEASON_AVAILABLE,
    NOTIF_SIGN_IN_REFUSED,
    NOTIF_STREAK_AT_RISK,
    NOTIF_XP_BOOST_STARTED,
)

TEST: Final[str] = "test"

# A type worded two ways goes by its own name with this at the end for the second.
OTHERWISE: Final[str] = "+"


def _several(payload: dict) -> bool:
    return (payload.get("count") or 0) > 1


# The types worded two ways, and what the bell payload holds when the second applies.
SECOND_WAY: Final[dict[str, Callable[[dict], bool]]] = {
    NOTIF_LIST_ITEM_AVAILABLE: _several,
    NOTIF_FAVORITE_GENRE_ADDED: _several,
    NOTIF_HEALTH_PROBLEM: _several,
    NOTIF_NEWS_PUBLISHED: _several,
    # "Less than two days" stays true however late the phone takes it.
    NOTIF_ACCESS_ENDING: lambda payload: payload.get("days_left", 0) <= 1,
}

# kind -> language -> (title, body)
TEXTS: Final[dict[str, dict[str, tuple[str, str]]]] = {
    TEST: {
        "fr": ("MediaKeeper", "Les notifications fonctionnent sur cet appareil."),
        "en": ("MediaKeeper", "Notifications are working on this device."),
    },
    NOTIF_REQUEST_AVAILABLE: {
        "fr": ("Votre demande est disponible", "{title} est maintenant disponible."),
        "en": ("Your request is available", "{title} is now available."),
    },
    NOTIF_REQUEST_SEASON_AVAILABLE: {
        "fr": ("Une saison est disponible", "{title} : la saison {season} est maintenant disponible."),
        "en": ("A season is available", "{title}: season {season} is now available."),
    },
    # "Less than": still true on a phone that takes the message ten minutes late.
    NOTIF_EVENT_ROOM_OPEN: {
        "fr": ("La salle est ouverte", "{title} commence dans moins de 15 minutes."),
        "en": ("The room is open", "{title} starts in less than 15 minutes."),
    },
    NOTIF_LIST_ITEM_AVAILABLE: {
        "fr": ("Un titre de vos listes est arrivé", "{title} est dans la bibliothèque."),
        "en": ("A title from your lists has landed", "{title} is in the library."),
    },
    NOTIF_LIST_ITEM_AVAILABLE + OTHERWISE: {
        "fr": ("Des titres de vos listes sont arrivés", "{count} titres sont dans la bibliothèque."),
        "en": ("Titles from your lists have landed", "{count} titles are in the library."),
    },
    NOTIF_FAVORITE_GENRE_ADDED: {
        "fr": ("Vos genres préférés", "Un nouveau titre est arrivé dans la bibliothèque."),
        "en": ("Your favorite genres", "A new title has landed in the library."),
    },
    NOTIF_FAVORITE_GENRE_ADDED + OTHERWISE: {
        "fr": ("Vos genres préférés", "{count} nouveaux titres sont arrivés dans la bibliothèque."),
        "en": ("Your favorite genres", "{count} new titles have landed in the library."),
    },
    # No name: the trophies are named in the portal's own translations.
    NOTIF_ACHIEVEMENT_UNLOCKED: {
        "fr": ("Trophée débloqué", "Vous avez débloqué un trophée."),
        "en": ("Trophy unlocked", "You unlocked a trophy."),
    },
    NOTIF_LEVEL_UP: {
        "fr": ("Niveau supérieur", "Vous avez atteint le niveau {level}."),
        "en": ("Level up", "You reached level {level}."),
    },
    NOTIF_XP_BOOST_STARTED: {
        "fr": ("Bonus d'XP en cours", "{name} : votre XP est multipliée par {multiplier}."),
        "en": ("XP boost running", "{name}: your XP is multiplied by {multiplier}."),
    },
    NOTIF_LEADERBOARD_TOP3: {
        "fr": ("Vous êtes dans le top 3", "Place {rank} au classement du mois."),
        "en": ("You are in the top 3", "Rank {rank} in this month's ranking."),
    },
    NOTIF_LEADERBOARD_MONTH: {
        "fr": ("Classement du mois terminé", "Vous finissez à la place {rank}."),
        "en": ("The month's ranking is in", "You finished at rank {rank}."),
    },
    NOTIF_STREAK_AT_RISK: {
        "fr": ("Votre série s'arrête ce soir", "{days} jours d'affilée : regardez quelque chose pour la garder."),
        "en": ("Your run ends tonight", "{days} days in a row: watch something to keep it going."),
    },
    NOTIF_NEW_DEVICE: {
        "fr": ("Nouvelle connexion à votre compte", "Si ce n'est pas vous, prévenez l'administrateur."),
        "en": ("New sign-in to your account", "If this was not you, tell the administrator."),
    },
    NOTIF_SIGN_IN_REFUSED: {
        "fr": ("Connexions refusées", "Plusieurs tentatives de connexion à votre compte ont été refusées."),
        "en": ("Sign-ins refused", "Several attempts to sign in to your account were refused."),
    },
    NOTIF_PASSWORD_CHANGED: {
        "fr": ("Mot de passe changé", "Si ce n'est pas vous, prévenez l'administrateur."),
        "en": ("Password changed", "If this was not you, tell the administrator."),
    },
    NOTIF_DISPLAY_NAME_RESET: {
        "fr": ("Pseudo réinitialisé", "Un administrateur vous demande d'en choisir un nouveau."),
        "en": ("Username reset", "An administrator asks you to pick a new one."),
    },
    NOTIF_ACCESS_ENDING: {
        "fr": ("Votre accès se termine bientôt", "Il vous reste {days_left} jours d'accès au portail."),
        "en": ("Your access ends soon", "You have {days_left} days of access to the portal left."),
    },
    NOTIF_ACCESS_ENDING + OTHERWISE: {
        "fr": ("Votre accès se termine", "Il prend fin dans moins de deux jours."),
        "en": ("Your access is ending", "It ends in less than two days."),
    },
    NOTIF_MAINTENANCE_STARTED: {
        "fr": ("Maintenance", "Le portail est passé en maintenance."),
        "en": ("Maintenance", "The portal went into maintenance."),
    },
    NOTIF_NEWS_PUBLISHED: {
        "fr": ("Nouvelle actualité", "À lire dans le portail : {title}"),
        "en": ("Latest news", "To read on the portal: {title}"),
    },
    NOTIF_NEWS_PUBLISHED + OTHERWISE: {
        "fr": ("Nouvelles actualités", "{count} actualités à lire dans le portail."),
        "en": ("Latest news", "{count} news items to read on the portal."),
    },
    NOTIF_PORTAL_VERSION: {
        "fr": ("Nouvelle version du portail", "Découvrez les nouveautés de la version {version}."),
        "en": ("New portal version", "See what is new in version {version}."),
    },
    NOTIF_CHAT_MENTION: {
        "fr": ("On parle de vous dans le chat", "{from} a écrit votre pseudo."),
        "en": ("Your name came up in the chat", "{from} wrote it."),
    },
    NOTIF_REPORT_HANDLED: {
        "fr": ("Signalement traité", "Un de vos signalements a été traité."),
        "en": ("Report handled", "One of your reports has been handled."),
    },
    NOTIF_NEW_REQUEST: {
        "fr": ("Une nouvelle demande", "Elle attend votre réponse dans le portail."),
        "en": ("A new request", "It is waiting for your answer on the portal."),
    },
    NOTIF_HEALTH_PROBLEM: {
        "fr": ("Page Santé", "Un fichier de la bibliothèque a un nouveau problème."),
        "en": ("Health page", "A file of the library has a new problem."),
    },
    NOTIF_HEALTH_PROBLEM + OTHERWISE: {
        "fr": ("Page Santé", "{count} fichiers de la bibliothèque ont un nouveau problème."),
        "en": ("Health page", "{count} files of the library have a new problem."),
    },
}

_MEDIA_PAGE: Final[str] = "/portal/media/{media_type}/{tmdb_id}"
_ACCOUNT_TAB: Final[str] = "/portal/settings#account"

# The bell types a push follows, each with the page it opens: the one the bell
# opens too. A type missing here stays on the bell.
DESTINATIONS: Final[dict[str, str]] = {
    NOTIF_REQUEST_AVAILABLE: _MEDIA_PAGE,
    NOTIF_REQUEST_SEASON_AVAILABLE: _MEDIA_PAGE,
    NOTIF_EVENT_ROOM_OPEN: "/portal/rooms/{event_id}",
    NOTIF_LIST_ITEM_AVAILABLE: _MEDIA_PAGE,
    NOTIF_LIST_ITEM_AVAILABLE + OTHERWISE: "/portal/lists",
    NOTIF_FAVORITE_GENRE_ADDED: "/portal/category/recently-added",
    NOTIF_ACHIEVEMENT_UNLOCKED: "/portal/me",
    NOTIF_LEVEL_UP: "/portal/me",
    NOTIF_XP_BOOST_STARTED: "/portal",
    NOTIF_LEADERBOARD_TOP3: "/portal/leaderboard",
    NOTIF_LEADERBOARD_MONTH: "/portal/leaderboard",
    NOTIF_STREAK_AT_RISK: "/portal/me",
    NOTIF_NEW_DEVICE: _ACCOUNT_TAB,
    NOTIF_SIGN_IN_REFUSED: _ACCOUNT_TAB,
    NOTIF_PASSWORD_CHANGED: _ACCOUNT_TAB,
    NOTIF_DISPLAY_NAME_RESET: "/portal/settings#identity",
    NOTIF_ACCESS_ENDING: _ACCOUNT_TAB,
    NOTIF_MAINTENANCE_STARTED: "/portal",
    NOTIF_NEWS_PUBLISHED: "/portal?open=digest",
    NOTIF_PORTAL_VERSION: "/portal/changelog",
    NOTIF_CHAT_MENTION: "/portal?open=chat",
    NOTIF_REPORT_HANDLED: "/portal",
    NOTIF_NEW_REQUEST: "/portal/requests",
    NOTIF_HEALTH_PROBLEM: "/health",
}

# The types that mean nothing long after they were sent, in seconds: a maintenance
# is over by then, or its members have seen it for themselves.
LASTS: Final[dict[str, int]] = {NOTIF_MAINTENANCE_STARTED: 2 * 3600}

# The types that mean nothing past a moment, each with the field of the bell
# payload that holds that moment.
EXPIRES_AT: Final[dict[str, str]] = {
    NOTIF_EVENT_ROOM_OPEN: "scheduled_at",
    NOTIF_XP_BOOST_STARTED: "ends_at",
    NOTIF_STREAK_AT_RISK: "until",
    NOTIF_ACCESS_ENDING: "ends_at",
}
