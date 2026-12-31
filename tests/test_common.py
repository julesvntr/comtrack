import io
import urllib.error

import pytest

import common


@pytest.fixture(autouse=True)
def fresh_hosts():
    common._silent.clear()
    yield
    common._silent.clear()


def http_error(code):
    return urllib.error.HTTPError("https://x.org/a", code, "no", {}, io.BytesIO())


def replies(monkeypatch, *answers):
    """urlopen gives these answers in turn; returns the list of calls."""
    left, calls = list(answers), []

    def urlopen(req, timeout=None):
        calls.append(req.full_url)
        a = left.pop(0)
        if isinstance(a, Exception):
            raise a
        return io.BytesIO(a)

    monkeypatch.setattr(common.urllib.request, "urlopen", urlopen)
    return calls


def test_a_slow_site_is_tried_again_after_a_pause(monkeypatch):
    calls, pauses = replies(monkeypatch, TimeoutError("timed out"), http_error(503), b"ok"), []
    assert common.http_get("https://x.org/a", sleep=pauses.append) == b"ok"
    assert len(calls) == 3 and pauses == list(common.WAITS)


@pytest.mark.parametrize("code", [401, 403, 404, 429])
def test_a_refusal_is_final(monkeypatch, code):
    calls = replies(monkeypatch, http_error(code), b"never read")
    with pytest.raises(urllib.error.HTTPError):
        common.http_get("https://x.org/a", sleep=pytest.fail)
    assert len(calls) == 1


def test_a_silent_host_is_not_waited_for_twice(monkeypatch):
    calls = replies(monkeypatch, *[TimeoutError("timed out")] * 3, b"other host")
    with pytest.raises(TimeoutError):
        common.http_get("https://x.org/a", sleep=lambda s: None)
    with pytest.raises(ConnectionError):
        common.http_get("https://x.org/b", sleep=pytest.fail)
    assert common.http_get("https://y.org/a") == b"other host" and len(calls) == 4


def test_an_error_page_on_one_file_does_not_condemn_its_host(monkeypatch):
    replies(monkeypatch, *[http_error(500)] * 3, b"next file")
    with pytest.raises(urllib.error.HTTPError):
        common.http_get("https://x.org/a", sleep=lambda s: None)
    assert common.http_get("https://x.org/b") == b"next file"


def test_single_try_for_collectors_that_retry_themselves(monkeypatch):
    calls = replies(monkeypatch, TimeoutError("timed out"))
    with pytest.raises(TimeoutError):
        common.http_get("https://x.org/a", waits=None, sleep=pytest.fail)
    assert len(calls) == 1 and not common._silent
