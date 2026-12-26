"""The program that follows the plays, next to the one of a test: ``python -m tests._other_program <what>``.

It says each thing it does on a line, and waits for one before it goes on."""
import asyncio
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _say(what: str) -> None:
    print(f"> {what}", flush=True)


async def _run(what: str) -> None:
    # Every table, as the program has them.
    import main  # noqa: F401
    from core.database import AsyncSessionLocal
    from services.portal.achievements import check_all_achievements
    from services.portal.recalc_lock import outside_recalculation

    async with AsyncSessionLocal() as db:
        if what == "stays":
            async with outside_recalculation(db) as is_free:
                _say("inside" if is_free else "kept out")
                await asyncio.to_thread(sys.stdin.readline)
        else:
            given = await check_all_achievements(db, int(what))
            _say(",".join(sorted(one["achievement_id"] for one in given)) or "nothing")


class Program:
    def __init__(self, process: asyncio.subprocess.Process) -> None:
        self.process = process

    async def says(self) -> str:
        """The next thing it says: its logs go to the same place."""
        while line := await self.process.stdout.readline():
            if line.startswith(b"> "):
                return line[2:].decode().strip()
        raise AssertionError("the other program ended without a word")

    async def goes_on(self) -> None:
        self.process.stdin.write(b"\n")
        await self.process.stdin.drain()
        await self.process.wait()


@asynccontextmanager
async def other_program(what: str) -> AsyncIterator[Program]:
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "tests._other_program", what, cwd=BACKEND,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        yield Program(process)
    finally:
        if process.returncode is None:
            process.kill()
        await process.wait()


if __name__ == "__main__":
    asyncio.run(_run(sys.argv[1]))
