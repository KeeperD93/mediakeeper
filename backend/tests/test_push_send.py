"""One delivery: what each answer of a push service comes to, and what we refuse
to send in the first place."""
import asyncio
import time
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from constants.push import FAILED, GONE, MAX_PAYLOAD_BYTES, RETRY, SENT, TIMED_OUT
from core.url_safety import UnsafeOutboundURL
from services.portal.push import (
    VapidKeys,
    b64url_encode,
    generate_key_pair,
    send_to_device,
)
from services.portal.push import _send as sending

ENDPOINT = "https://push.example.net/push/JzLQ3raZJfFBR0aqvOMsLrt54w4rJUsV"
AUTH = b64url_encode(b"0123456789abcdef")


class _FakeResponse:
    def __init__(self, status_code: int, headers: dict | None = None):
        self.status_code = status_code
        self.headers = headers or {}


@pytest.fixture(autouse=True)
def _public_dns(monkeypatch):
    """The example host resolves to a public address, as a push service would.

    Same stand-in and same address as ``test_safe_http``: without it every send
    would stop at the outbound check and no answer of a push service would ever
    be exercised. The documentation ranges cannot serve here — Python reads them
    as private, which is exactly what the guard refuses.
    """

    async def _resolve(_host: str) -> list[str]:
        return ["8.8.8.8"]

    monkeypatch.setattr("core.url_safety.resolve_host", _resolve)


@pytest.fixture
def device_key() -> str:
    key = ec.generate_private_key(ec.SECP256R1())
    return b64url_encode(
        key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    )


@pytest.fixture
def keys() -> VapidKeys:
    private_pem, public_raw = generate_key_pair()
    return VapidKeys(
        private_pem=private_pem,
        public_raw=public_raw,
        subject="mailto:admin@example.invalid",
    )


def _client(responses):
    """A stand-in external client answering ``responses`` in order."""
    iterator = iter(responses)
    captured: list[dict] = []

    @asynccontextmanager
    async def stream(method, url, *, content, headers, timeout, follow_redirects):
        assert (method, follow_redirects) == ("POST", False)
        captured.append({"url": url, "content": content, "headers": dict(headers)})
        answer = next(iterator)
        if isinstance(answer, Exception):
            raise answer
        yield answer

    fake = AsyncMock()
    fake.stream = stream
    return fake, captured


async def _send(
    responses, *, device_key, keys, payload=None, endpoint=ENDPOINT, expires_in=None
):
    fake, captured = _client(responses)
    with patch("services.portal.push._send.get_external_client", return_value=fake):
        outcome = await send_to_device(
            endpoint,
            p256dh=device_key,
            auth=AUTH,
            payload=payload if payload is not None else {"title": "Test Movie"},
            keys=keys,
            expires_in=expires_in,
        )
    return outcome, captured


@pytest.mark.asyncio
async def test_an_accepted_message_is_signed_sealed_and_given_a_lifetime(device_key, keys):
    outcome, captured = await _send([_FakeResponse(201)], device_key=device_key, keys=keys)

    assert outcome == SENT
    assert len(captured) == 1
    sent = captured[0]
    assert sent["url"] == ENDPOINT
    assert sent["headers"]["Authorization"].startswith("vapid t=")
    assert sent["headers"]["Content-Encoding"] == "aes128gcm"
    assert sent["headers"]["TTL"] == "86400"
    assert sent["headers"]["Urgency"] == "normal"
    # The body is the sealed record, never the readable message.
    assert b"Test Movie" not in sent["content"]
    assert len(sent["content"]) > 86


@pytest.mark.asyncio
async def test_a_message_that_expires_is_dropped_then_and_hurried_until_then(device_key, keys):
    outcome, captured = await _send(
        [_FakeResponse(201)], device_key=device_key, keys=keys, expires_in=900
    )

    assert outcome == SENT
    assert captured[0]["headers"]["TTL"] == "900"
    assert captured[0]["headers"]["Urgency"] == "high"


@pytest.mark.asyncio
async def test_a_message_good_for_more_than_a_day_waits_like_any_other(device_key, keys):
    _, captured = await _send(
        [_FakeResponse(201)], device_key=device_key, keys=keys, expires_in=7 * 86400
    )

    assert captured[0]["headers"]["TTL"] == "86400"
    assert captured[0]["headers"]["Urgency"] == "normal"


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [200, 202])
async def test_the_other_accepting_answers_also_count_as_sent(status, device_key, keys):
    outcome, _captured = await _send([_FakeResponse(status)], device_key=device_key, keys=keys)
    assert outcome == SENT


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [404, 410])
async def test_a_device_that_went_away_is_reported_gone(status, device_key, keys):
    outcome, captured = await _send([_FakeResponse(status)], device_key=device_key, keys=keys)

    assert outcome == GONE
    assert len(captured) == 1


@pytest.mark.asyncio
async def test_a_service_that_asks_to_wait_is_retried_once(device_key, keys):
    outcome, captured = await _send(
        [_FakeResponse(429, {"Retry-After": "0"}), _FakeResponse(201)],
        device_key=device_key,
        keys=keys,
    )

    assert outcome == SENT
    assert len(captured) == 2


@pytest.mark.asyncio
async def test_a_service_that_keeps_refusing_is_left_for_later(device_key, keys):
    outcome, captured = await _send(
        [_FakeResponse(429, {"Retry-After": "0"}), _FakeResponse(429, {"Retry-After": "0"})],
        device_key=device_key,
        keys=keys,
    )

    assert outcome == RETRY
    assert len(captured) == 2


@pytest.mark.asyncio
async def test_a_refusal_of_the_message_itself_is_not_retried(device_key, keys):
    outcome, captured = await _send([_FakeResponse(413)], device_key=device_key, keys=keys)

    assert outcome == FAILED
    assert len(captured) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(("failure", "said"), [
    (httpx.ConnectError("certificate verify failed"), "ConnectError certificate verify failed"),
    (httpx.InvalidURL("not an address"), "InvalidURL not an address"),
    # Good a moment before, the name leads inside as the message leaves.
    (UnsafeOutboundURL("dns_resolves_private"), "UnsafeOutboundURL dns_resolves_private"),
    (httpx.ConnectError(f"nothing listens at {ENDPOINT}\n" + "x" * 5_000), "ConnectError nothing listens at https://push.example.net/"),
], ids=["a certificate", "an address", "a private name", "one that repeats it"])
async def test_an_unreachable_service_fails_without_raising(device_key, keys, caplog, failure, said):
    """The log says why, in one line. The address stays out of it: it is all it takes to write to the device."""
    outcome, captured = await _send([failure], device_key=device_key, keys=keys)

    assert outcome == FAILED
    assert len(captured) == 1
    [line] = [record.getMessage() for record in caplog.records if "Could not reach" in record.getMessage()]
    assert said in line
    assert ENDPOINT.rsplit("/", 1)[1] not in line
    assert (len(line) < 400, "\n" in line) == (True, False)


@pytest.fixture
async def talking_to(monkeypatch):
    """A real server on this machine, answering what each test gives it."""
    servers = []
    client = httpx.AsyncClient(trust_env=False)

    async def allowed(_url):
        return None

    monkeypatch.setattr(sending, "validate_outbound_url", allowed)
    monkeypatch.setattr(sending, "get_external_client", lambda: client)
    monkeypatch.setattr(sending, "SEND_TIMEOUT_SECONDS", 0.5)

    async def start(answer) -> str:
        async def serve(reader, writer):
            await reader.readuntil(b"\r\n\r\n")
            try:
                await answer(writer)
            except ConnectionError:
                pass
            finally:
                writer.close()

        servers.append(await asyncio.start_server(serve, "127.0.0.1", 0))
        return f"http://127.0.0.1:{servers[-1].sockets[0].getsockname()[1]}/box"

    yield start
    await client.aclose()
    for server in servers:
        server.close()


async def _byte_by_byte(writer, opening: bytes) -> None:
    writer.write(opening)
    for _ in range(100):
        writer.write(b"x")
        await writer.drain()
        await asyncio.sleep(0.1)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("opening", "expected"),
    [
        # Never done with its headers: every byte starts a client's own timeout over.
        (b"HTTP/1.1 201 Created\r\nX-Slow: ", FAILED),
        # Has said what counts: the endless body is nobody's business.
        (b"HTTP/1.1 201 Created\r\nContent-Length: 1000000\r\n\r\n", SENT),
    ],
    ids=["endless-headers", "endless-body"],
)
async def test_a_service_that_never_finishes_is_given_up_in_time(
    talking_to, device_key, keys, opening, expected
):
    endpoint = await talking_to(lambda writer: _byte_by_byte(writer, opening))

    start = time.perf_counter()
    outcome = await send_to_device(
        endpoint, p256dh=device_key, auth=AUTH, payload={"title": "x"}, keys=keys
    )

    assert outcome == expected
    assert time.perf_counter() - start < 2


@pytest.mark.asyncio
async def test_waiting_to_try_again_counts_in_the_time_of_a_send(monkeypatch, device_key, keys):
    monkeypatch.setattr(sending, "SEND_TIMEOUT_SECONDS", 0.2)

    outcome, captured = await _send(
        [_FakeResponse(429, {"Retry-After": "5"})], device_key=device_key, keys=keys
    )

    assert outcome == FAILED
    assert len(captured) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("hangs_on", ["its-name", "its-answer"])
@pytest.mark.parametrize(
    ("meanwhile", "expected"),
    # Nobody else gets a message either: our own network may well be what is down.
    [(201, TIMED_OUT), (500, FAILED), (None, FAILED)],
    ids=["another-goes-through", "another-is-refused", "nothing-else-sent"],
)
async def test_a_device_is_at_fault_only_while_the_others_get_their_messages(
    monkeypatch, device_key, keys, hangs_on, meanwhile, expected
):
    async def resolve(host):
        if (hangs_on, host) == ("its-name", "slow.example.net"):
            await asyncio.sleep(60)
        return ["8.8.8.8"]

    @asynccontextmanager
    async def stream(_method, url, **_kwargs):
        if "slow" in url:
            await asyncio.sleep(60)
        yield _FakeResponse(meanwhile)

    monkeypatch.setattr("core.url_safety.resolve_host", resolve)
    monkeypatch.setattr(sending, "SEND_TIMEOUT_SECONDS", 0.2)
    monkeypatch.setattr(sending, "get_external_client", lambda: SimpleNamespace(stream=stream))

    async def send(endpoint):
        return await send_to_device(
            endpoint, p256dh=device_key, auth=AUTH, payload={"title": "x"}, keys=keys
        )

    # One that went through before says nothing of now.
    monkeypatch.setattr(sending, "_last_taken", time.monotonic())
    slow = asyncio.create_task(send("https://slow.example.net/push/a"))
    await asyncio.sleep(0.05)
    if meanwhile:
        await send(ENDPOINT)

    assert await slow == expected


@pytest.mark.asyncio
async def test_a_message_over_the_record_budget_never_leaves(device_key, keys):
    outcome, captured = await _send(
        [_FakeResponse(201)],
        device_key=device_key,
        keys=keys,
        payload={"title": "x" * (MAX_PAYLOAD_BYTES + 1)},
    )

    assert outcome == FAILED
    assert captured == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "endpoint",
    [
        "https://127.0.0.1/push/abc",
        "https://[::1]/push/abc",
        "http://push.example.net/push/abc",
        "file:///etc/passwd",
    ],
)
async def test_an_address_aimed_at_the_inside_never_leaves(endpoint, device_key, keys):
    outcome, captured = await _send(
        [_FakeResponse(201)], device_key=device_key, keys=keys, endpoint=endpoint
    )

    assert outcome == FAILED
    assert captured == []


@pytest.mark.asyncio
async def test_unusable_device_keys_report_the_device_gone(keys):
    outcome, captured = await _send(
        [_FakeResponse(201)], device_key=b64url_encode(b"too short"), keys=keys
    )

    assert outcome == GONE
    assert captured == []


@pytest.mark.asyncio
async def test_nothing_is_sent_when_the_instance_has_no_contact(device_key):
    private_pem, public_raw = generate_key_pair()
    keys = VapidKeys(private_pem=private_pem, public_raw=public_raw, subject="")

    outcome, captured = await _send([_FakeResponse(201)], device_key=device_key, keys=keys)

    assert outcome == FAILED
    assert captured == []
