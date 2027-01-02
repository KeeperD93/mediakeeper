"""Start an image the way people run it, and check that it works.

    python3 .github/scripts/check-image.py install IMAGE [COMPOSE_FILE]
    python3 .github/scripts/check-image.py update IMAGE PUBLISHED_IMAGE PUBLISHED_COMPOSE_FILE

"install" starts it on an empty volume. "update" fills a published version, then replaces
its image: once normally, once cut in the middle of the migrations and started again.

Needs Docker and nothing else. The containers, their port and their volumes are its own: an
installation on the same machine is left alone.
"""
# ruff: noqa: S108, S310, S603, S607, S608 -- every command and address below is its own
import contextlib
import http.cookiejar
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Iterable
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
ROWS = REPO_ROOT / "backend" / "tests" / "_filled_database.py"
CONTAINER = "mk-image-check"
ADDRESS = "http://127.0.0.1:18888"
START_TIMEOUT = 180
FOLDER = Path(tempfile.mkdtemp(prefix="mk-image-check-"))
STARTED = time.monotonic()

# The compose file under test, with an image, a name and a port that disturb nobody. Without
# a restart policy, a container that stops is a failure to read, not a loop.
OVERRIDE = f"""
services:
  mediakeeper:
    image: ${{MK_CHECK_IMAGE}}
    container_name: {CONTAINER}
    restart: "no"
    ports: !override
      - "127.0.0.1:18888:8888"
    environment:
      - MK_ADMIN_USERS=admin,bob
"""

ADMIN, ADMIN_PASSWORD = "admin", "Example-Pass-123!"
# Another administrator: the other accounts sign in through a media server.
SECOND, SECOND_PASSWORD = "bob", "Example-Pass-456!"
ARTICLE = "<p>Écrit par Alice.</p>"
SECRETS = "sha256sum /data/.pg_password /data/.jwt_secret /data/.encryption_key"
# The program itself, not the "su" that started it: only there is the name an argument of its own.
KILL_TASKS = """
import os, pathlib
for line in pathlib.Path("/proc").glob("[0-9]*/cmdline"):
    if b"run_worker.py" in line.read_bytes().split(b"\\0"):
        os.kill(int(line.parent.name), 9)
"""

# The migration in the middle of the update stops there, once: a sequence keeps counting when
# its transaction is rolled back. But not when it is cut before any other one was written: the
# only migration of an update would stop there again, hence the switch, which writes what was
# counted and asks for the rights of the owner. One statement by line, for "postgres --single".
PAUSE = """CREATE SEQUENCE pause_steps
CREATE FUNCTION pause_update() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$ BEGIN IF nextval('pause_steps') = {step} THEN PERFORM pg_switch_wal(); PERFORM pg_sleep(3600); END IF; RETURN NEW; END $$
CREATE TRIGGER pause_update BEFORE UPDATE ON alembic_version FOR EACH ROW EXECUTE FUNCTION pause_update()
"""


class CheckFailed(Exception):
    pass


def check(condition: object, message: str) -> None:
    if not condition:
        raise CheckFailed(message)


def say(message: str) -> None:
    print(f"[{time.monotonic() - STARTED:3.0f} s] {message}", flush=True)


def docker(*args: str, stdin: str | None = None, **env: str) -> str:
    result = subprocess.run(
        ["docker", *args], input=stdin, capture_output=True, encoding="utf-8", errors="replace",
        env={**os.environ, **env}, check=False,
    )
    check(result.returncode == 0, f"docker {' '.join(args)}\n{result.stdout}{result.stderr}")
    return result.stdout


class Browser:
    """Requests that keep their cookies, like the pages do."""

    def __init__(self, cookies: Iterable[http.cookiejar.Cookie] = ()) -> None:
        self.cookies = http.cookiejar.CookieJar()
        for cookie in cookies:
            self.cookies.set_cookie(cookie)
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))

    def ask(self, method: str, path: str, body: dict | None = None) -> tuple[int, str]:
        request = urllib.request.Request(ADDRESS + path, method=method)
        if body is not None:
            request.data = json.dumps(body).encode()
            request.add_header("Content-Type", "application/json")
        for cookie in self.cookies:
            if cookie.name == "mk_csrf":
                request.add_header("X-CSRF-Token", cookie.value or "")
        try:
            with self._opener.open(request, timeout=30) as response:
                return response.status, response.read().decode()
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode()

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        status, text = self.ask(method, path, body)
        check(status in (200, 201), f"{method} {path} answered {status}: {text[:500]}")
        return json.loads(text)

    def sign_in(self, name: str, password: str) -> dict:
        return self.call("POST", "/api/auth/portal-login", {"username": name, "password": password})


class Installation:
    """One compose project: a volume, and the container of the moment."""

    def __init__(self, project: str, compose_file: Path) -> None:
        self.project = project
        self.volume = f"{project}_mk_data"
        self._files = ["-f", str(compose_file), "-f", str(FOLDER / "override.yml")]
        self._since = ""

    def compose(self, image: str, *args: str) -> None:
        docker("compose", "-p", self.project, *self._files, *args, MK_CHECK_IMAGE=image)

    def start(self, image: str) -> None:
        self._since = f"{time.time():.3f}"
        self.compose(image, "up", "--detach")

    def stop(self, image: str) -> None:
        self.compose(image, "stop")

    def logs(self) -> str:
        """What the container wrote since its last start."""
        result = subprocess.run(
            ["docker", "logs", "--since", self._since, CONTAINER],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", check=False,
        )
        return result.stdout

    def wait_until(self, ready, what: str, timeout: int = START_TIMEOUT) -> None:
        deadline = time.monotonic() + timeout
        while not ready():
            check(self.state() == "running", f"The container stopped before: {what}")
            check(time.monotonic() < deadline, f"Not after {timeout} s: {what}")
            time.sleep(0.5)

    def state(self, field: str = ".State.Status") -> str:
        return docker("inspect", "--format", f"{{{{{field}}}}}", CONTAINER).strip()

    def wait_ready(self) -> None:
        def ready() -> bool:
            with contextlib.suppress(OSError):  # Nothing listens yet, or the port closes on us.
                return Browser().ask("GET", "/api/health")[0] == 200
            return False
        self.wait_until(ready, "the server answers")

    def rows(self, command: str, stdin: str | None = None) -> str:
        docker("cp", str(ROWS), f"{CONTAINER}:/tmp/rows.py")
        return docker("exec", "--interactive", CONTAINER, "python3", "/tmp/rows.py", command, stdin=stdin)

    def alembic(self, command: str) -> str:
        return docker("exec", "--workdir", "/app/backend", CONTAINER, "alembic", command).strip()

    def sql(self, query: str) -> str:
        command = f'psql --dbname=mediakeeper_db --tuples-only --no-align --command="{query}"'
        return docker("exec", CONTAINER, "su", "postgres", "--command", command).strip()

    def remove(self, image: str) -> None:
        self.compose(image, "down", "--volumes", "--timeout", "5")
        docker("volume", "rm", "--force", self.volume)


def check_pages() -> None:
    status, page = Browser().ask("GET", "/")
    script = re.search(r'<script type="module"[^>]* src="([^"]+)"', page)
    check(status == 200 and script, f"The home page answered {status}: {page[:300]}")
    status, code = Browser().ask("GET", script[1])
    check(status == 200 and "<html" not in code[:200], f"Its script {script[1]} answered {status}")


def check_running(server: Installation) -> None:
    """What holds of any version just started."""
    check_pages()
    revision, head = server.alembic("current"), server.alembic("heads")
    check(revision == head, f"The database is at {revision}, the image at {head}")
    server.wait_until(lambda: "background worker started" in server.logs(), "the background tasks start", 60)
    check_log(server)
    say(f"runs at {revision}")


def check_log(server: Installation) -> None:
    errors = [line for line in server.logs().splitlines() if re.search(r"\[(ERROR|CRITICAL)\]|^Traceback", line)]
    check(not errors, "Errors in the log:\n" + "\n".join(errors[:20]))


def check_started_again(server: Installation, image: str) -> None:
    check_log(server)  # Some tasks only start after a while.
    secrets, before = docker("exec", CONTAINER, "sh", "-c", SECRETS), server.rows("snapshot")
    server.stop(image)
    server.start(image)
    server.wait_ready()
    check_running(server)
    redone = re.findall(r"Running upgrade .*|>> (?:First launch|Initialising|Auto-generating).*|ADMIN ACCOUNT.*", server.logs())
    check(not redone, f"The second start did again: {redone}")
    check(docker("exec", CONTAINER, "sh", "-c", SECRETS) == secrets, "The second start changed a secret")
    check_kept(server, before)
    Browser().sign_in(ADMIN, ADMIN_PASSWORD)
    say("started again, nothing was done twice")


def check_stops_as_a_whole(server: Installation) -> None:
    """The background tasks die: the container ends, for Docker to start it again, its database closed first."""
    def closed() -> int:
        # An archive: "exec" would need a container that still runs.
        return docker("cp", f"{CONTAINER}:/data/logs/postgresql.log", "-").count("database system is shut down")
    before = closed()
    docker("exec", CONTAINER, "python3", "-c", KILL_TASKS)
    deadline = time.monotonic() + 30
    while server.state() == "running":
        check(time.monotonic() < deadline, "The container outlives its background tasks")
        time.sleep(0.5)
    check(server.state(".State.ExitCode") != "0", "The container ended as if nothing had happened")
    check(closed() == before + 1, "The database was cut short, not closed")
    say("stopped as a whole when its background tasks died")


def check_kept(server: Installation, before: str) -> None:
    lost = server.rows("losses", stdin=before)
    check(not lost.strip(), f"Lost on the way:\n{lost}")


def first_sign_in(server: Installation) -> Browser:
    """What the very first visitor does, with the password shown in the log."""
    shown = re.search(r"^ +Password: (\S+)$", server.logs(), re.MULTILINE)
    check(shown, "The log shows no first password")
    admin = Browser()
    check(admin.sign_in(ADMIN, shown[1])["must_change_password"], "The first password can stay")
    admin.call("POST", "/api/auth/change-password", {
        "current_password": shown[1], "new_password": ADMIN_PASSWORD, "confirm_password": ADMIN_PASSWORD,
    })
    check(Browser().ask("POST", "/api/auth/portal-login", {"username": ADMIN, "password": shown[1]})[0] == 401,
          "The first password still opens the door")
    check(not admin.call("GET", "/api/auth/me")["must_change_password"], "The new password was not kept")
    return admin


def install(image: str, compose: str = str(REPO_ROOT / "docker-compose.prod.yml")) -> None:
    server = Installation("mk-image-check-install", Path(compose))
    try:
        say(f"installing {image}")
        server.start(image)
        server.wait_ready()
        first_sign_in(server)
        check_running(server)
        server.wait_until(lambda: server.state(".State.Health.Status") == "healthy", "Docker finds it healthy", 90)
        say("Docker finds it healthy")
        check_started_again(server, image)
        check_stops_as_a_whole(server)
    except Exception:
        explain(server)
        raise
    finally:
        server.remove(image)


class Published:
    """A published version in use: what the application wrote itself, and the made-up rows."""

    def __init__(self, server: Installation, image: str) -> None:
        self.image = image
        server.start(image)
        server.wait_ready()
        self.admin = first_sign_in(server)
        # The administrator takes a portal session too, for the help.
        self.admin.sign_in(ADMIN, ADMIN_PASSWORD)
        self.admin.call("POST", "/api/portal/admin/users/local", {
            "username": SECOND, "password": SECOND_PASSWORD, "display_name": "Bob",
        })
        self.admin.call("POST", "/api/settings/tools/opensubtitles", {"enabled": False, "password": "example"})
        articles = self.admin.call("GET", "/api/portal/admin/help/articles?lang=fr")["items"]
        self.article = articles[0]["id"]
        self.admin.call("PUT", f"/api/portal/admin/help/articles/{self.article}/translations/fr",
                        {"title": articles[0]["title"], "body_html": ARTICLE})
        print(server.rows("fill"), end="")
        self.rows = server.rows("snapshot")
        self.revision = server.alembic("current").split()[0]
        say(f"filled a published version, at {self.revision}")
        server.stop(image)

    def check_updated(self, server: Installation) -> None:
        check_running(server)
        check_kept(server, self.rows)
        # Two updates start from this version: each finds the cookies it gave.
        admin = Browser(self.admin.cookies)
        # Published before a sign-in could be closed for good: everybody signs in again, once.
        if "closed_sessions" not in json.loads(self.rows):
            status, text = admin.ask("GET", "/api/auth/me")
            check(status == 401, f"The cookies of before answered {status}: {text[:500]}")
            admin.sign_in(ADMIN, ADMIN_PASSWORD)
        admin.call("GET", "/api/auth/me")
        Browser().sign_in(ADMIN, ADMIN_PASSWORD)
        Browser().sign_in(SECOND, SECOND_PASSWORD)
        tools = admin.call("GET", "/api/settings/tools")
        check(tools["opensubtitles"]["password_configured"], "A setting kept encrypted cannot be read any more")
        body = server.sql(f"SELECT body_html FROM help_article_translations WHERE lang = 'fr' AND article_id = {self.article}")
        check(body == ARTICLE, f"The edited help article reads: {body}")


def update(image: str, published_image: str, published_compose: str) -> None:
    server = Installation("mk-image-check-update", Path(published_compose))
    interrupted = Installation("mk-image-check-interrupted", Path(published_compose))
    current = server
    try:
        say(f"starting {published_image}")
        published = Published(server, published_image)
        docker("volume", "create", interrupted.volume)
        docker("run", "--rm", "--volume", f"{server.volume}:/from:ro", "--volume", f"{interrupted.volume}:/to",
               "--entrypoint", "cp", image, "--archive", "/from/.", "/to/")

        say(f"updating to {image}")
        server.start(image)
        server.wait_ready()
        published.check_updated(server)
        check_started_again(server, image)
        server.compose(image, "rm", "--force", "--stop")

        current = interrupted
        update_cut_short(interrupted, image, published)
    except Exception:
        explain(current)
        raise
    finally:
        server.remove(image)
        interrupted.remove(image)


def update_cut_short(server: Installation, image: str, published: Published) -> None:
    count = "from alembic.script import ScriptDirectory as S; print(len(list(S('alembic').iterate_revisions('heads', '{}'))))"
    steps = int(docker("run", "--rm", "--workdir", "/app/backend", "--entrypoint", "python3", image,
                       "-c", count.format(published.revision)))
    if not steps:
        say("no migration since the published version: nothing to cut short")
        return
    # The published image still owns the files: the number of its postgres account may be another.
    docker("run", "--rm", "--interactive", "--volume", f"{server.volume}:/data", "--entrypoint", "su", published.image,
           "postgres", "--command", "/usr/lib/postgresql/*/bin/postgres --single -D /data/pg mediakeeper_db",
           stdin=PAUSE.format(step=(steps + 1) // 2))

    server.start(image)
    # Nobody can ask before PostgreSQL runs.
    def paused() -> bool:
        with contextlib.suppress(CheckFailed):
            return server.sql("SELECT count(*) FROM pg_stat_activity WHERE wait_event = 'PgSleep'") == "1"
        return False
    server.wait_until(paused, "the update reaches its middle")
    say(f"cutting the update after {server.logs().count('Running upgrade')} of {steps} migrations")
    docker("kill", CONTAINER)

    server.start(image)
    server.wait_ready()
    published.check_updated(server)
    say("the update went to its end after the cut")


def explain(server: Installation) -> None:
    with contextlib.suppress(CheckFailed):
        print(server.logs()[-20_000:])
        # An archive, padded with empty bytes: "exec" would need a container that still runs.
        print(docker("cp", f"{CONTAINER}:/data/logs/postgresql.log", "-").rstrip("\0")[-5_000:])


if __name__ == "__main__":
    (FOLDER / "override.yml").write_text(OVERRIDE, encoding="utf-8")
    try:
        {"install": install, "update": update}[sys.argv[1]](*sys.argv[2:])
        say("everything holds")
    except CheckFailed as failure:
        sys.exit(f"::error::{failure}")
    finally:
        shutil.rmtree(FOLDER)
