"""What the application learns as it answers, forgotten: the next page then asks for everything, as the
first one after a start."""
import asyncio
import sys
from collections.abc import Callable

from core.ttl_cache import TTLCache


def _kept_in_memory() -> list[tuple[dict, str, object, object]]:
    """Each value a module of the application holds, and a copy of those that change in place."""
    return [
        (vars(module), key, value, value.copy() if isinstance(value, (dict, list, set)) else None)
        for name, module in list(sys.modules.items())
        if module is not None and name.startswith(("api.", "core.", "services."))
        for key, value in vars(module).items() if not key.startswith("__")
    ]


def cold_start() -> Callable[[], None]:
    """What puts the memory of the application back as it is now."""
    kept = _kept_in_memory()
    lists = [cache for *_, value, _ in kept if isinstance(cache := getattr(value, "_cache", None), TTLCache)]
    turns = [value for *_, value, _ in kept if isinstance(value, (asyncio.Lock, asyncio.Semaphore))]

    def forget() -> None:
        for module, key, value, copy in kept:
            if module.get(key) is not value:
                module[key] = value
            if copy is not None and value != copy:
                value.clear()
                value.extend(copy) if isinstance(value, list) else value.update(copy)
        for cache in lists:
            cache.invalidate()
            cache._locks.clear()
        for turn in turns:
            turn._loop = None  # or it belongs for good to the event loop of the first test that waited for it

    return forget
