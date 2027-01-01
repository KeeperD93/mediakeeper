"""The starter articles of the help, in every version they had: see ``help_seed``.

The print of each text, title included, the oldest first. Written by
``scripts/known_help_texts.py``, but for the former titles.
"""
from typing import Final

# The French titles an article no longer has: one whose address moved is found by its title.
FORMER_TITLES: Final[dict[str, tuple[str, ...]]] = {
    "les-differents-tags": ("Les différents tags",),
    "comment-creer-un-ticket-de-probleme": ("Comment créer un ticket de problème ?",),
}

KNOWN_TEXTS: Final[dict[str, dict[str, tuple[str, ...]]]] = {
    "les-notifications": {
        "fr": (
            "f9d0526807a2835a",
            "69fb38103fc7cd0a",
            "3cbdd8b4bf4007c1",
            "e8a10cb1486d4fab",
            "d1a340d22846cff0",
        ),
        "en": (
            "f94f7af1b5fb3d47",
            "121c1dcc4bfa0868",
            "4e125560398b88df",
            "c20a193b885b9a81",
            "dc48c0bacf3350be",
        ),
    },
    "regarder-du-contenu-surprise": {
        "fr": (
            "de248086d0f215c6",
            "1b92b2eeffa21ed2",
            "81409c09008fb34a",
        ),
        "en": (
            "18d54aee377079c6",
            "b0c18a4d24e295d7",
            "83e6db3f382937f2",
        ),
    },
    "comment-faire-une-demande": {
        "fr": (
            "0dff64fbb4db284e",
            "8b17938aee387556",
        ),
        "en": (
            "604502c0f66c2399",
        ),
    },
    "les-differents-tags": {
        "fr": (
            "0e31e88cba8ccb33",
            "706d4596e8b22b82",
        ),
        "en": (
            "e302013474186904",
            "5b5db6632fd57cb8",
        ),
    },
    "les-quotas-de-demandes": {
        "fr": (
            "2a2f1b2916af97d2",
            "4f87d47881c0f006",
            "9120a4153ba14422",
            "e27224d7a4bd16b3",
        ),
        "en": (
            "5ea843a1f5d398b1",
            "abd9f8943f6d7405",
            "40f516740b7705dc",
        ),
    },
    "comment-gagner-de-l-xp": {
        "fr": (
            "a0ef7aea05788062",
            "055be4adaec32b51",
            "b7ae98d0bc188803",
            "3d79092ec96ba67c",
            "0f23ab48c34d899e",
            "f62a202d79cc8026",
        ),
        "en": (
            "83ce7c4821ea8bfa",
            "5677dea847a2675b",
            "9f6a726101bfdfa6",
            "dda1046bf5d6387d",
            "635b6d9be94e8750",
        ),
    },
    "les-paliers-et-grades": {
        "fr": (
            "f72e8412317ff525",
            "a6bcbefada7b53b5",
        ),
        "en": (
            "23cd61eb9c9e3ab4",
            "df89669386c2012b",
        ),
    },
    "le-classement-mensuel": {
        "fr": (
            "b4ac8a44568ee093",
            "fd8e6aaacf642d44",
            "ae1602feea10616e",
            "3728dd7b2bacd4df",
        ),
        "en": (
            "fdabe39a41a8487c",
            "4ea370013543cf41",
            "12b8db238cb67bcd",
        ),
    },
    "comment-fonctionnent-les-recommandations": {
        "fr": (
            "cb53602d1e6f2762",
            "d8eb14097ff2c5de",
        ),
        "en": (
            "35d8d23e7fb97d4b",
            "a5e3661503a0ede3",
        ),
    },
    "choisir-son-pseudo": {
        "fr": (
            "59e2382b240c5a4f",
            "b17835d9485ff539",
            "2b985b07d0bc91af",
        ),
        "en": (
            "c84e856a4dd87de6",
        ),
    },
    "ajouter-un-avatar-perso": {
        "fr": (
            "5d9f5a99a5068a97",
            "defa32b02772a28a",
        ),
        "en": (
            "e177e4e96b6eacd6",
            "4b264d460f8d50d4",
        ),
    },
    "visibilite-du-profil": {
        "fr": (
            "58c146daf9a2b88d",
            "f92f87c96211411e",
            "563bf5de23b6b6a5",
            "fa7f37d448b9aa50",
            "4b03c992fcaca000",
        ),
        "en": (
            "7c89bec67a4c7429",
            "3fdd68425e70fa93",
            "338cdd94754e6f76",
            "9a53a7d0d4920acd",
            "ec5497cc847baed5",
        ),
    },
    "parametrer-son-compte": {
        "fr": (
            "ded246355153f096",
            "c4234e892bf57b0e",
        ),
        "en": (
            "fdf99cc108c00be1",
            "bb6d40a45ecdb155",
        ),
    },
    "comment-creer-un-ticket-de-probleme": {
        "fr": (
            "aae9f93e93a6f187",
            "4ecad3fe551f6688",
        ),
        "en": (
            "ec00f65f83410a1c",
            "3efa3c86e1b4bcb1",
        ),
    },
    "le-calendrier-et-les-evenements": {
        "fr": (
            "1f134bbb7228dd42",
            "addaee3eb11a7028",
            "b54817e27f0e0021",
            "8a9cd05be6a52fdd",
        ),
        "en": (
            "d5eba8dc16f35763",
            "02e8462dc875bfa0",
            "b0fed580e1da7e1e",
        ),
    },
    "creer-et-partager-une-liste": {
        "fr": (
            "e42512ba5e21abe8",
            "f92ee07e276c6e75",
            "c17cd25f060db2b4",
            "4ca2a5005d25c612",
            "b408d2e647bc2d76",
        ),
        "en": (
            "3402ee1394bd636e",
            "e0174f50faab71c6",
            "57b72fb817afe03e",
            "63efa6a93e13c0b5",
            "f9afee43195f95a5",
        ),
    },
    "suivre-une-serie-et-attendre-un-film": {
        "fr": (
            "e26030aff65a2121",
        ),
        "en": (
            "8c3ae308726ee5eb",
        ),
    },
    "repondre-a-un-sondage": {
        "fr": (
            "aca970b493be7ebe",
        ),
        "en": (
            "0a70f9b08fba73c6",
        ),
    },
}
