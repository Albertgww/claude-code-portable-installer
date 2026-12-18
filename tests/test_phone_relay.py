import json
import urllib.error
import urllib.request

import pytest

from claude_portable.phone_relay import PhoneRelay

AUTH = "https://claude.ai/oauth/authorize?abc"


@pytest.fixture
def relay():
    received = []
    r = PhoneRelay(AUTH, lambda code: (received.append(code), (True, "ok"))[1], host="127.0.0.1")
    assert r.start()
    r.received = received
    yield r
    r.stop()


def test_page_needs_token(relay):
    with urllib.request.urlopen(relay.url) as resp:
        page = resp.read().decode()
    assert AUTH in page and "Send to PC" in page
    base = relay.url.rsplit("/", 1)[0]
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(base + "/wrong-token")
    assert err.value.code == 404


def test_code_is_forwarded(relay):
    req = urllib.request.Request(relay.url + "/code", data=json.dumps({"code": "  abc#def  "}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req) as resp:
        assert json.loads(resp.read()) == {"ok": True, "message": "ok"}
    assert relay.received == ["abc#def"]


def test_post_without_token_rejected(relay):
    base = relay.url.rsplit("/", 1)[0]
    req = urllib.request.Request(base + "/x/code", data=b'{"code":"a"}', method="POST")
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(req)
    assert relay.received == []
