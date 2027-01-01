"""Remember the starter articles of the help, so that a later version can replace them.

An article nobody retouched is told by the print of its text, in each version it had. Run it
after changing one: ``python backend/scripts/known_help_texts.py``. It only ever adds.
"""
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from services.portal.help_content import HELP_SEED  # noqa: E402
from services.portal.help_known_texts import FORMER_TITLES, KNOWN_TEXTS  # noqa: E402
from services.portal.help_sanitize import fingerprint, sanitize_html  # noqa: E402

FILE = BACKEND / "services" / "portal" / "help_known_texts.py"


def known_texts() -> dict[str, dict[str, list[str]]]:
    """Those already known, then those of today."""
    known = {slug: {lang: [*prints] for lang, prints in langs.items()} for slug, langs in KNOWN_TEXTS.items()}
    for entry in HELP_SEED:
        for lang in ("fr", "en"):
            prints = known.setdefault(entry["slug"], {}).setdefault(lang, [])
            today = fingerprint(entry[lang]["title"], sanitize_html(entry[lang]["body_html"]))
            if today not in prints:
                prints.append(today)
    return known


def rendered(known: dict[str, dict[str, list[str]]], titles: dict[str, tuple[str, ...]]) -> str:
    lines = [
        '"""The starter articles of the help, in every version they had: see ``help_seed``.',
        "",
        "The print of each text, title included, the oldest first. Written by",
        "``scripts/known_help_texts.py``, but for the former titles.",
        '"""',
        "from typing import Final",
        "",
        "# The French titles an article no longer has: one whose address moved is found by its title.",
        "FORMER_TITLES: Final[dict[str, tuple[str, ...]]] = {",
        *(f"    {_quoted(slug)}: ({' '.join(_quoted(title) + ',' for title in former)})," for slug, former in titles.items()),
        "}",
        "",
        "KNOWN_TEXTS: Final[dict[str, dict[str, tuple[str, ...]]]] = {",
    ]
    for slug, langs in known.items():
        lines.append(f"    {_quoted(slug)}: {{")
        for lang, prints in langs.items():
            lines.append(f"        {_quoted(lang)}: (")
            lines += [f"            {_quoted(one)}," for one in prints]
            lines.append("        ),")
        lines.append("    },")
    return "\n".join([*lines, "}", ""])


def _quoted(text: str) -> str:
    return f'"{text}"'


if __name__ == "__main__":
    FILE.write_text(rendered(known_texts(), FORMER_TITLES), encoding="utf-8", newline="\n")
    print(f"{FILE.name}: up to date")
