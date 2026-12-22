"""One delivery: what each answer of a push service comes to, and what we refuse
to send in the first place."""
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from constants.push import FAILED, GONE, MAX_PAYLOAD_BYTES, RETRY, SENT
from services.portal.push import (
    VapidKeys,
    b64url_encode,
    generate_key_pair,
    send_to_device,
)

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

    async def post(url, *, content, headers, timeout):
        captured.append({"url": url, "content": content, "headers": dict(headers)})
        return next(iterator)

    fake = AsyncMock()
    fake.post = post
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
async def test_an_unreachable_service_fails_without_raising(device_key, keys):
    fake = AsyncMock()
    fake.post = AsyncMock(side_effect=httpx.ConnectError("no route"))

    with patch("services.portal.push._send.get_external_client", return_value=fake):
        outcome = await send_to_device(
            ENDPOINT, p256dh=device_key, auth=AUTH, payload={"title": "x"}, keys=keys
        )

    assert outcome == FAILED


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
