"""
Statistics service — re-export module.

The code is split into 3 files for maintainability:
  - stats_collector.py   : periodic collection of Emby sessions
  - stats_aggregator.py  : aggregation, queries, charts, exclusions
  - stats_import.py      : import/purge Jellystats

This file re-exports everything for backwards compatibility of existing imports.
"""

# --- Collector ---
# --- Aggregator ---
from services.stats_aggregator import (  # noqa: F401
    add_exclusion,
    delete_user_stats,
    get_activity_grouped,
    get_activity_history,
    get_activity_minimap,
    get_activity_users,
    get_daily_chart_data,
    get_detailed_sessions,
    get_exclusions,
    get_global_totals,
    get_libraries_stats,
    get_playback_stats,
    get_records,
    get_user_profile,
    get_users_stats,
    get_weekly_heatmap,
    hide_user,
    merge_user_stats,
    refresh_library_cache,
    remove_exclusion,
    unhide_user,
)
from services.stats_collector import (  # noqa: F401
    _item_lib_cache,
    _resolve_library,
    collect_active_sessions,
)

# --- Import ---
from services.stats_import import (  # noqa: F401
    import_jellystats_backup,
    purge_jellystats_import,
    read_backup,
)
