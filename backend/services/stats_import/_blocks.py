"""Reading a Jellystats backup: its tables, whichever way it was written."""
import io
import json

ACTIVITY = "jf_playback_activity"
PLUGIN = "jf_playback_reporting_plugin_data"
TABLES = frozenset({"jf_libraries", "jf_library_items", "jf_library_episodes", "jf_users", ACTIVITY, PLUGIN})


def read_backup(content: bytes) -> dict | list:
    """One JSON document, or since 2026 one line of JSON per row. ``ValueError`` for anything else."""
    try:
        return json.loads(content)
    except json.JSONDecodeError as error:
        if error.msg != "Extra data":  # what follows the first line of the second kind
            raise
    tables: dict[str, list] = {}
    for line in io.BytesIO(content):
        if not line.strip():
            continue
        entry = json.loads(line)
        if not isinstance(entry, dict):
            raise ValueError("not a row of a backup")
        if entry.get("type") == "row" and entry.get("table") in TABLES:
            tables.setdefault(entry["table"], []).append(entry.get("data"))
    return tables


def _extract_blocks(data, key: str) -> list[dict]:
    """Return entries for a given key (jf_libraries, jf_library_items, ...).

    The document may be a dict or a list of them."""
    blocks = data if isinstance(data, list) else [data]
    return [
        entry for block in blocks if isinstance(block, dict)
        for entry in block.get(key) or [] if isinstance(entry, dict)
    ]
