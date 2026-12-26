"""The addresses of one name: each is tried shortly after the one before, and the first to answer is kept."""
import asyncio

import httpcore
import pytest

from core.safe_http import SafeOutboundBackend


class _Stream:
    def __init__(self):
        self.closed = asyncio.Event()

    async def aclose(self):
        self.closed.set()


@pytest.fixture
def connect(monkeypatch):
    """Connects to a name whose addresses each do what they are given to do."""
    monkeypatch.setattr("core.safe_http._NEXT_AFTER_SECONDS", 0.01, raising=False)

    async def _connect(*doors, timeout=None):
        addresses = {f"8.8.8.{n}": door for n, door in enumerate(doors, 1)}

        async def _resolve(_host):
            return list(addresses)

        class _Doors:
            async def connect_tcp(self, host, port, **_):
                return await addresses[host]()

        monkeypatch.setattr("core.safe_http.resolve_host", _resolve)
        backend = SafeOutboundBackend(base=_Doors())
        return await asyncio.wait_for(backend.connect_tcp("dns.example", 443, timeout=timeout), 5)

    return _connect


async def _never_answers():
    await asyncio.Event().wait()


@pytest.mark.parametrize("addresses", [1, 2, 8])
@pytest.mark.parametrize("whose_clock", ["the one asked for", "the one of the caller"])
async def test_a_host_that_is_down_takes_no_longer_than_asked(connect, addresses, whose_clock):
    """However many addresses its name has, and none is still being tried afterwards."""
    trying, all_given_up = [], asyncio.Event()

    async def _never_answers_either():
        trying.append(1)
        try:
            await _never_answers()
        finally:
            trying.pop()
            if not trying:
                all_given_up.set()

    doors = [_never_answers_either] * addresses
    if whose_clock == "the one asked for":
        with pytest.raises(httpcore.ConnectTimeout):
            await connect(*doors, timeout=0.05)
    else:
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.05):
                await connect(*doors)
    await asyncio.wait_for(all_given_up.wait(), 5)


@pytest.mark.parametrize("timeout", [None, 5.0])
async def test_an_address_that_never_answers_holds_nobody_up(connect, timeout):
    """No time asked for, as a message to a phone does: it has a clock of its own."""
    good = _Stream()

    async def _answers():
        return good

    assert (await connect(_never_answers, _never_answers, _answers, timeout=timeout))._base is good


async def test_a_slow_address_goes_on_while_the_next_one_is_tried(connect):
    slow, next_is_tried = _Stream(), asyncio.Event()

    async def _answers_late():
        await next_is_tried.wait()
        return slow

    async def _comes_next():
        next_is_tried.set()
        await _never_answers()

    assert (await connect(_answers_late, _comes_next, timeout=5.0))._base is slow


async def test_one_connection_is_kept_when_two_addresses_answer(connect):
    streams, both = [_Stream(), _Stream()], asyncio.Event()

    async def _waits_for_the_other():
        await both.wait()
        return streams[0]

    async def _lets_both_answer():
        both.set()
        return streams[1]

    kept = await connect(_waits_for_the_other, _lets_both_answer)
    [other] = [stream for stream in streams if stream is not kept._base]
    await asyncio.wait_for(other.closed.wait(), 5)
    assert not kept._base.closed.is_set()


async def test_a_name_whose_addresses_all_refuse_says_so(connect):
    async def _refuses():
        raise httpcore.ConnectError("refused")

    with pytest.raises(httpcore.ConnectError):
        await connect(_refuses, _refuses, timeout=5.0)
