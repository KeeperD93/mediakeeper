"""What the daily summary says, in both languages, one line for each thing it tells.

Numbers rather than names: it is read on a locked screen, by whoever looks at it, and
opens the page that has the rest. The families go by the names of the settings screen.
"""
from typing import Final

from constants.daily_digest import (
    FOR_YOU_REQUEST_APPROVED,
    FOR_YOU_REQUEST_AVAILABLE,
    FOR_YOU_TICKET_REPLY,
)
from constants.notifications import (
    FAMILY_ACCOUNT,
    FAMILY_CHAT,
    FAMILY_LIBRARY,
    FAMILY_LISTS,
    FAMILY_PARTIES,
    FAMILY_PROGRESS,
    FAMILY_REQUESTS,
    FAMILY_SERVER,
    FAMILY_STAFF,
    FAMILY_TICKETS,
)
from services.portal.push._messages import FALLBACK_LANGUAGE

NEWS: Final[str] = "news"
POLL: Final[str] = "poll"
RELEASE: Final[str] = "release"
ENDING: Final[str] = "ending"
UNREAD: Final[str] = "unread"

TITLES: Final[dict[str, str]] = {
    "fr": "Quoi de neuf aujourd'hui ?",
    "en": "Today's digest",
}

# line -> language -> (for one, for several)
LINES: Final[dict[str, dict[str, tuple[str, str]]]] = {
    FOR_YOU_REQUEST_AVAILABLE: {
        "fr": ("Une de vos demandes est disponible", "{n} de vos demandes sont disponibles"),
        "en": ("One of your requests is available", "{n} of your requests are available"),
    },
    FOR_YOU_REQUEST_APPROVED: {
        "fr": ("Une de vos demandes est acceptée", "{n} de vos demandes sont acceptées"),
        "en": ("One of your requests is approved", "{n} of your requests are approved"),
    },
    FOR_YOU_TICKET_REPLY: {
        "fr": ("Une réponse à un de vos problèmes", "Des réponses à {n} de vos problèmes"),
        "en": ("A reply to one of your issues", "Replies to {n} of your issues"),
    },
    NEWS: {
        "fr": ("Une actualité à lire", "{n} actualités à lire"),
        "en": ("A news item to read", "{n} news items to read"),
    },
    POLL: {
        "fr": ("Un sondage attend votre réponse", "{n} sondages attendent votre réponse"),
        "en": ("A poll is waiting for your answer", "{n} polls are waiting for your answer"),
    },
    RELEASE: {
        "fr": ("Une nouvelle version du portail",) * 2,
        "en": ("A new portal version",) * 2,
    },
    # By the days left, and by "less than" for the last ones: still true read in the evening.
    ENDING: {
        "fr": ("Votre accès se termine dans moins de deux jours", "Votre accès se termine dans {n} jours"),
        "en": ("Your access ends in less than two days", "Your access ends in {n} days"),
    },
}

UNREAD_LINE: Final[dict[str, str]] = {
    "fr": "Non lues dans la cloche : {families}",
    "en": "Unread in the bell: {families}",
}

FAMILIES: Final[dict[str, dict[str, str]]] = {
    "fr": {
        FAMILY_REQUESTS: "vos demandes",
        FAMILY_TICKETS: "vos problèmes",
        FAMILY_PARTIES: "les soirées ciné",
        FAMILY_LISTS: "vos listes",
        FAMILY_CHAT: "le chat",
        FAMILY_LIBRARY: "la bibliothèque",
        FAMILY_PROGRESS: "votre progression",
        FAMILY_ACCOUNT: "votre compte",
        FAMILY_SERVER: "le serveur",
        FAMILY_STAFF: "pour l’équipe",
    },
    "en": {
        FAMILY_REQUESTS: "your requests",
        FAMILY_TICKETS: "your issues",
        FAMILY_PARTIES: "movie nights",
        FAMILY_LISTS: "your lists",
        FAMILY_CHAT: "chat",
        FAMILY_LIBRARY: "library",
        FAMILY_PROGRESS: "your progress",
        FAMILY_ACCOUNT: "your account",
        FAMILY_SERVER: "server",
        FAMILY_STAFF: "for the team",
    },
}


def summary_text(language: str, counts: dict[str, int], unread: dict[str, int]) -> tuple[str, str]:
    """The title and the body: a line for each of ``counts`` that is not zero, in the order
    of ``LINES``, then the ``unread`` ones by family."""
    language = language if language in TITLES else FALLBACK_LANGUAGE
    lines = [
        wordings[language][n > 1].format(n=n)
        for line, wordings in LINES.items() if (n := counts.get(line, 0))
    ]
    if unread:
        families = ", ".join(f"{FAMILIES[language][family]} ({n})" for family, n in unread.items())
        lines.append(UNREAD_LINE[language].format(families=families))
    return TITLES[language], "\n".join(lines)
