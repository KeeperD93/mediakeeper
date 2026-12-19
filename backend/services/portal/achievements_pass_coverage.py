"""Which condition_types a check pass actually reads, read from their source.

``KNOWN_CONDITION_TYPES`` in ``achievements_validation`` is kept by hand, and
nothing tied it to the passes: that is how five trophies stayed declared, and
impossible to unlock, while the catalogue reported itself consistent. This
module answers the same question from the code instead — a condition_type is
implemented when a pass names it.

Deliberately apart from ``collect_violations``: this reads files from disk, and
a booting image should not parse its own source for something only a build can
change. The integrity test is where it runs, so the refusal lands in CI.
"""
import ast
from pathlib import Path

from services.portal.achievement_defs import ACHIEVEMENT_DEFS
from services.portal.achievement_defs_constants import PLACEHOLDER_IDS

# Every module a pass lives in, plus the pure rules a pass dispatches to. This
# list is kept by hand like the set it guards, but it cannot rot in silence:
# leave a pass out and its types read as unchecked, name one that is gone and
# the read fails. Either way the test says so.
CHECK_PASS_MODULES: tuple[str, ...] = (
    "achievements_checks_standard",
    "achievements_checks_local_time",
    "achievements_local_time",
    "achievements_checks_progression",
    "achievements_checks_secrets_a",
    "achievements_checks_secrets_b",
    "achievements_checks_meta",
)


def _docstring_nodes(tree: ast.AST) -> set[int]:
    """The ids of the string nodes that are docstrings, not values."""
    holders = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    return {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, holders) and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
        and isinstance(node.body[0].value.value, str)
    }


def _string_literals(source: str) -> set[str]:
    """Every string a module holds as a value. Docstrings do not count: naming a
    condition_type in prose is exactly the claim this module refuses to trust."""
    tree = ast.parse(source)
    docstrings = _docstring_nodes(tree)
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
    }


def names_read_by_passes() -> set[str]:
    """Every string the check passes hold, their condition_types among them."""
    here = Path(__file__).parent
    names: set[str] = set()
    for module in CHECK_PASS_MODULES:
        names |= _string_literals((here / f"{module}.py").read_text(encoding="utf-8"))
    return names


def find_unchecked_condition_types() -> list[str]:
    """condition_types no pass names, held by at least one reachable trophy.

    A type only placeholders declare is fine: nothing claims it can be earned.
    Anything else is a trophy shown to players that no code can ever grant.
    """
    named = names_read_by_passes()
    holders: dict[str, list[str]] = {}
    for definition in ACHIEVEMENT_DEFS:
        condition = definition.get("condition_type")
        if condition:
            holders.setdefault(condition, []).append(definition["id"])

    return sorted(
        condition
        for condition, ids in holders.items()
        if condition not in named
        and not all(ach_id in PLACEHOLDER_IDS for ach_id in ids)
    )
