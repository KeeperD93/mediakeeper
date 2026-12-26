"""What each pushed message says, in both languages.

Read on a locked screen, by whoever looks at it: a message says what happened,
never the device, the reason or the content behind it. Those wait on the bell. So does
a title a screen must not show (``WITHOUT_TITLE``).
"""
from collections.abc import Callable
from typing import Final

from constants.notifications import (
    NOTIF_ACCESS_ENDING,
    NOTIF_ACHIEVEMENT_UNLOCKED,
    NOTIF_ADMIN_MESSAGE,
    NOTIF_AWAITED_FILM,
    NOTIF_CHAT_MENTION,
    NOTIF_CHAT_MESSAGE_REPORTED,
    NOTIF_DISPLAY_NAME_RESET,
    NOTIF_EVENT_ACCEPTED,
    NOTIF_EVENT_CANCELLED,
    NOTIF_EVENT_DECLINED,
    NOTIF_EVENT_INVITATION,
    NOTIF_EVENT_MODIFIED,
    NOTIF_EVENT_REMOVED,
    NOTIF_EVENT_ROOM_OPEN,
    NOTIF_FAVORITE_GENRE_ADDED,
    NOTIF_FOLLOWED_SERIES,
    NOTIF_HEALTH_PROBLEM,
    NOTIF_LEADERBOARD_MONTH,
    NOTIF_LEADERBOARD_TOP3,
    NOTIF_LEVEL_UP,
    NOTIF_LIST_CONTRIBUTOR_ADDED,
    NOTIF_LIST_ITEM_AVAILABLE,
    NOTIF_LIST_TITLE_ADDED,
    NOTIF_MAINTENANCE_STARTED,
    NOTIF_NEW_DEVICE,
    NOTIF_NEW_REQUEST,
    NOTIF_NEWS_PUBLISHED,
    NOTIF_PASSWORD_CHANGED,
    NOTIF_POLL_OPENED,
    NOTIF_POLL_REMINDER,
    NOTIF_POLL_RESULT,
    NOTIF_PORTAL_VERSION,
    NOTIF_REPORT_HANDLED,
    NOTIF_REQUEST_APPROVED,
    NOTIF_REQUEST_AVAILABLE,
    NOTIF_REQUEST_REJECTED,
    NOTIF_REQUEST_SEASON_AVAILABLE,
    NOTIF_SIGN_IN_REFUSED,
    NOTIF_STREAK_AT_RISK,
    NOTIF_TICKET_ANSWERED,
    NOTIF_TICKET_CREATED,
    NOTIF_TICKET_REPLIED,
    NOTIF_TICKET_RESOLVED,
    NOTIF_XP_BOOST_STARTED,
    NOTIF_YEAR_IN_REVIEW,
)

TEST: Final[str] = "test"

# A type worded two ways goes by its own name with this at the end for the second.
OTHERWISE: Final[str] = "+"


def _several(payload: dict) -> bool:
    return (payload.get("count") or 0) > 1


# The types worded two ways, and what the bell payload holds when the second applies.
SECOND_WAY: Final[dict[str, Callable[[dict], bool]]] = {
    NOTIF_LIST_TITLE_ADDED: _several,
    NOTIF_LIST_ITEM_AVAILABLE: _several,
    NOTIF_FAVORITE_GENRE_ADDED: _several,
    NOTIF_FOLLOWED_SERIES: _several,
    # It came out, then it is in the library.
    NOTIF_AWAITED_FILM: lambda payload: bool(payload.get("in_library")),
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
    NOTIF_REQUEST_APPROVED: {
        "fr": ("Votre demande est acceptée", "Votre demande pour {title} a été acceptée."),
        "en": ("Your request is approved", "Your request for {title} was approved."),
    },
    NOTIF_REQUEST_AVAILABLE: {
        "fr": ("Votre demande est disponible", "{title} est maintenant disponible."),
        "en": ("Your request is available", "{title} is now available."),
    },
    NOTIF_REQUEST_SEASON_AVAILABLE: {
        "fr": ("Une saison est disponible", "{title} : la saison {season} est maintenant disponible."),
        "en": ("A season is available", "{title}: season {season} is now available."),
    },
    # Without the reason, which waits on the bell.
    NOTIF_REQUEST_REJECTED: {
        "fr": ("Votre demande est refusée", "Votre demande pour {title} a été refusée."),
        "en": ("Your request is rejected", "Your request for {title} was rejected."),
    },
    NOTIF_TICKET_REPLIED: {
        "fr": ("Une réponse à votre problème", "{title} : un administrateur vous a répondu."),
        "en": ("A reply to your issue", "{title}: an administrator replied to you."),
    },
    NOTIF_TICKET_RESOLVED: {
        "fr": ("Votre problème est traité", "{title} : le problème que vous avez signalé est traité."),
        "en": ("Your issue is resolved", "{title}: the issue you reported is resolved."),
    },
    NOTIF_TICKET_CREATED: {
        "fr": ("Un nouveau problème", "Il attend votre réponse dans le portail."),
        "en": ("A new issue", "It is waiting for your answer on the portal."),
    },
    NOTIF_TICKET_ANSWERED: {
        "fr": ("Un membre répond à un problème", "Sa réponse vous attend dans le portail."),
        "en": ("A member replied to an issue", "Their reply is waiting for you on the portal."),
    },
    NOTIF_EVENT_INVITATION: {
        "fr": ("Invitation à une soirée ciné", "{from} vous invite : {title}"),
        "en": ("Movie night invitation", "{from} invites you: {title}"),
    },
    NOTIF_EVENT_ACCEPTED: {
        "fr": ("Invitation acceptée", "{from} participe à votre soirée {title}."),
        "en": ("Invitation accepted", "{from} is coming to your movie night {title}."),
    },
    NOTIF_EVENT_DECLINED: {
        "fr": ("Invitation déclinée", "{from} ne participe pas à votre soirée {title}."),
        "en": ("Invitation declined", "{from} is not coming to your movie night {title}."),
    },
    NOTIF_EVENT_MODIFIED: {
        "fr": ("Une soirée a changé", "La soirée {title} a été modifiée."),
        "en": ("A movie night has changed", "The movie night {title} was changed."),
    },
    NOTIF_EVENT_CANCELLED: {
        "fr": ("Une soirée est annulée", "La soirée {title} n'aura pas lieu."),
        "en": ("A movie night is cancelled", "The movie night {title} will not take place."),
    },
    NOTIF_EVENT_REMOVED: {
        "fr": ("Vous ne participez plus à une soirée", "On vous a retiré de la soirée {title}."),
        "en": ("You are off a movie night", "You were taken off the movie night {title}."),
    },
    # "Less than": still true on a phone that takes the message ten minutes late.
    NOTIF_EVENT_ROOM_OPEN: {
        "fr": ("La salle est ouverte", "{title} commence dans moins de 15 minutes."),
        "en": ("The room is open", "{title} starts in less than 15 minutes."),
    },
    NOTIF_LIST_CONTRIBUTOR_ADDED: {
        "fr": ("Une liste à plusieurs", "On vous a ajouté à une liste."),
        "en": ("A shared list", "You were added to a list."),
    },
    # Under the name its owner gave the list, never that of a title or of a member.
    NOTIF_LIST_TITLE_ADDED: {
        "fr": ("Un titre dans votre liste", "{title} : un membre y a ajouté un titre."),
        "en": ("A title in your list", "{title}: a member added a title to it."),
    },
    NOTIF_LIST_TITLE_ADDED + OTHERWISE: {
        "fr": ("Des titres dans votre liste", "{title} : {count} titres ajoutés par d'autres membres."),
        "en": ("Titles in your list", "{title}: {count} titles added by other members."),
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
    NOTIF_FOLLOWED_SERIES: {
        "fr": ("Une série que vous suivez", "{title} : un nouvel épisode est dans la bibliothèque."),
        "en": ("A series you follow", "{title}: a new episode is in the library."),
    },
    NOTIF_FOLLOWED_SERIES + OTHERWISE: {
        "fr": ("Une série que vous suivez", "{title} : {count} nouveaux épisodes sont dans la bibliothèque."),
        "en": ("A series you follow", "{title}: {count} new episodes are in the library."),
    },
    # Not "today": still true for a phone that takes it the day after.
    NOTIF_AWAITED_FILM: {
        "fr": ("Un film que vous attendez", "{title} est sorti."),
        "en": ("A movie you are waiting for", "{title} is out."),
    },
    NOTIF_AWAITED_FILM + OTHERWISE: {
        "fr": ("Un film que vous attendez", "{title} est dans la bibliothèque."),
        "en": ("A movie you are waiting for", "{title} is in the library."),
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
    NOTIF_YEAR_IN_REVIEW: {
        "fr": ("Votre rétrospective est prête", "Retrouvez votre année {year} en chiffres."),
        "en": ("Your year in review is ready", "Look back on your {year} in figures."),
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
    NOTIF_POLL_OPENED: {
        "fr": ("Un nouveau sondage", "Votre avis compte : {title}"),
        "en": ("A new poll", "Have your say: {title}"),
    },
    NOTIF_POLL_REMINDER: {
        "fr": ("Un sondage vous attend", "Vous n'avez pas encore répondu : {title}"),
        "en": ("A poll is waiting", "You have not answered yet: {title}"),
    },
    NOTIF_POLL_RESULT: {
        "fr": ("Résultat d'un sondage", "À lire dans le portail : {title}"),
        "en": ("Poll result", "To read on the portal: {title}"),
    },
    NOTIF_PORTAL_VERSION: {
        "fr": ("Nouvelle version du portail", "Découvrez les nouveautés de la version {version}."),
        "en": ("New portal version", "See what is new in version {version}."),
    },
    NOTIF_ADMIN_MESSAGE: {
        "fr": ("Message de l'administration", "À lire dans le portail : {title}"),
        "en": ("Message from the administration", "To read on the portal: {title}"),
    },
    NOTIF_CHAT_MENTION: {
        "fr": ("On parle de vous dans le chat", "{from} a écrit votre pseudo."),
        "en": ("Your name came up in the chat", "{from} wrote it."),
    },
    NOTIF_CHAT_MESSAGE_REPORTED: {
        "fr": ("Un message du chat est signalé", "À vérifier dans le portail."),
        "en": ("A chat message was reported", "To be looked at on the portal."),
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

_IN_THE_PORTAL: Final[dict[str, str]] = {
    "fr": "Les détails sont dans le portail.",
    "en": "The details are on the portal.",
}

# What the body says instead when the title is one to keep off a locked screen
# (:mod:`._secret_titles`): every wording that names a film, a series or an event.
WITHOUT_TITLE: Final[dict[str, dict[str, str]]] = {
    NOTIF_REQUEST_APPROVED: _IN_THE_PORTAL,
    NOTIF_REQUEST_AVAILABLE: _IN_THE_PORTAL,
    NOTIF_REQUEST_REJECTED: _IN_THE_PORTAL,
    NOTIF_REQUEST_SEASON_AVAILABLE: {
        "fr": "La saison {season} est maintenant disponible.",
        "en": "Season {season} is now available.",
    },
    NOTIF_LIST_TITLE_ADDED: {
        "fr": "Un membre y a ajouté un titre.",
        "en": "A member added a title to it.",
    },
    NOTIF_LIST_TITLE_ADDED + OTHERWISE: {
        "fr": "{count} titres ajoutés par d'autres membres.",
        "en": "{count} titles added by other members.",
    },
    NOTIF_LIST_ITEM_AVAILABLE: {
        "fr": "Il est dans la bibliothèque.",
        "en": "It is in the library.",
    },
    NOTIF_FOLLOWED_SERIES: {
        "fr": "Un nouvel épisode est dans la bibliothèque.",
        "en": "A new episode is in the library.",
    },
    NOTIF_FOLLOWED_SERIES + OTHERWISE: {
        "fr": "{count} nouveaux épisodes sont dans la bibliothèque.",
        "en": "{count} new episodes are in the library.",
    },
    NOTIF_AWAITED_FILM: {
        "fr": "Il est sorti.",
        "en": "It is out.",
    },
    NOTIF_AWAITED_FILM + OTHERWISE: {
        "fr": "Il est dans la bibliothèque.",
        "en": "It is in the library.",
    },
    NOTIF_TICKET_REPLIED: {
        "fr": "Un administrateur vous a répondu.",
        "en": "An administrator replied to you.",
    },
    NOTIF_TICKET_RESOLVED: {
        "fr": "Le problème que vous avez signalé est traité.",
        "en": "The issue you reported is resolved.",
    },
    NOTIF_EVENT_INVITATION: {
        "fr": "{from} vous invite.",
        "en": "{from} invites you.",
    },
    NOTIF_EVENT_ACCEPTED: {
        "fr": "{from} participe à votre soirée.",
        "en": "{from} is coming to your movie night.",
    },
    NOTIF_EVENT_DECLINED: {
        "fr": "{from} ne participe pas à votre soirée.",
        "en": "{from} is not coming to your movie night.",
    },
    NOTIF_EVENT_MODIFIED: {
        "fr": "Une soirée où vous allez a été modifiée.",
        "en": "A movie night you are going to was changed.",
    },
    NOTIF_EVENT_CANCELLED: {
        "fr": "Une soirée où vous alliez n'aura pas lieu.",
        "en": "A movie night you were going to will not take place.",
    },
    NOTIF_EVENT_REMOVED: {
        "fr": "On vous a retiré d'une soirée.",
        "en": "You were taken off a movie night.",
    },
    NOTIF_EVENT_ROOM_OPEN: {
        "fr": "Votre soirée commence dans moins de 15 minutes.",
        "en": "Your movie night starts in less than 15 minutes.",
    },
}
