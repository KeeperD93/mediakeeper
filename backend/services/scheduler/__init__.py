"""
Scheduler service — Mediakeeper task planner.

Each configurable task is defined in TASK_DEFINITIONS. The config
(interval, enabled) is stored in the DB (scheduler_tasks). The scheduler
recharge la config all les 60s.

Tasks NOT handled here (hardcoded in main.py as critical):
  - stats_collection : POLL_INTERVAL_SECONDS (services.stats_collector._measure)
  - library_cache    : 3600s

Package split into modules (Rule 9, <= 300 lines).
"""
from ._db import forget_interrupted_runs
from ._progress import load_progress
from ._scheduler import Scheduler, get_scheduler, init_scheduler
from ._tasks import TASK_DEFINITIONS, held_back

__all__ = [
    "Scheduler",
    "TASK_DEFINITIONS",
    "forget_interrupted_runs",
    "get_scheduler",
    "held_back",
    "init_scheduler",
    "load_progress",
]
