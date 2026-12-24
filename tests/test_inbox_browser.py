"""The messages client in the real browser, against an invented page. Nothing leaves this computer.

Run with FACEBOOK_AUTOMATION_BROWSER_TESTS=1.
"""

import os
from urllib.parse import urlparse

from inbox_automation import InboxError
from inbox_automation.browser import browser_session
import pytest

from facebook_automation.inbox import CHATS, Facebook, signed_in
from facebook_automation.inbox_page import FIELD
from messenger_page import ANN, BOB, FIRST, HTML, ME

pytestmark = pytest.mark.skipif(not os.environ.get("FACEBOOK_AUTOMATION_BROWSER_TESTS"), reason="needs the browser")
SECRET, GROUP, CLOSED, REQUEST = "e" + BOB, "7777", "8888", "9999"
TEXT = "Привет, Ann\n\nsecond line \U0001f334"


async def failure(call):
    with pytest.raises(InboxError) as caught:
        await call
    return caught.value.code, caught.value.exit_code


async def test_read_and_send_in_the_real_browser(tmp_path):
    posted, pin, empty, offline = [], [True], [False], [False]

    def told(name):
        return [body for path, body in posted if path == name]

    async def answer(route):
        request = route.request
        if offline[0] and request.url == CHATS:
            await route.abort()
        elif request.method == "POST":
            posted.append((urlparse(request.url).path, request.post_data))
            await route.fulfill(body="ok")
        else:
            await route.fulfill(content_type="text/html", body=HTML.replace("PIN = false", f"PIN = {str(pin[0]).lower()}").replace("EMPTY = false", f"EMPTY = {str(empty[0]).lower()}"))

    (tmp_path / "profile").mkdir()
    async with browser_session(tmp_path / "profile") as context:
        await context.route("**/*", answer)
        assert await signed_in(context) is False
        await context.add_cookies([{"name": "c_user", "value": ME, "url": "https://www.facebook.com"}, {"name": "xs", "value": "invented", "url": "https://www.facebook.com"}])
        assert await signed_in(context) is False  # the question about the PIN is still there

        # Reading works under the dialog, sending does not.
        client = await Facebook(context, timeout=10).open()
        assert (client.me, client.name) == (ME, "Max Owner")
        assert [m["text"] for m in await client.messages(SECRET)] == ["secret"]
        assert await failure(client.send(ANN, "x", None)) == ("DIALOG_OPEN", 3)
        pin[0], empty[0] = False, True
        await client.page.goto("about:blank")
        assert await signed_in(context) is True  # an account without a single chat
        assert await client.conversations(20) == []
        empty[0] = False
        await client.page.goto("about:blank")
        assert await signed_in(context) is True
        posted.clear()

        look = await client.shown()
        found = await client.conversations(20)
        assert [c["id"] for c in found[:5]] == [ANN, SECRET, GROUP, CLOSED, REQUEST] and len(found) == 20
        assert posted == [] and await client.shown() == look and client.page.url == CHATS
        assert (found[0]["title"], found[0]["unread"], found[0]["last_message"]["text"]) == ("Ann Lee", 2, "see this")
        assert found[1]["last_message"]["text"] == "" and found[1]["last_message"]["attachments"] == [{"kind": "other", "name": None}]
        assert found[2]["group"] and found[2]["title"] == "Trip" and found[5]["last_message"]["text"] == "old"
        assert [c["can_reply"] for c in found[:5]] == [True, True, True, False, False] and found[4]["folder"] == "requests"
        assert len({c["id"] for c in await client.conversations(100)}) == 40

        newest = await client.messages(ANN, 5)
        assert told("/marked-read") == [ANN] and client.page.url == CHATS
        # The same message has the same id in the list and in the chat.
        assert newest[0]["id"] == found[0]["last_message"]["id"] == f"{FIRST + 49000}.{ANN}"
        assert newest[0]["edited"] and newest[0]["sender"] == {"id": ANN, "handle": "", "name": "Ann Lee"}
        assert newest[0]["attachments"] == [{"kind": "image", "name": "a.png"}]
        assert newest[1]["deleted"] and newest[1]["attachments"] == []
        assert newest[2]["outgoing"] and newest[2]["attachments"][0]["kind"] == "forwarded"
        older = await client.messages(ANN, 30, before=newest[-1]["id"])
        assert [m["text"] for m in older] == [f"line {n}" for n in range(44, 14, -1)]
        assert [m["text"] for m in await client.messages(ANN, 100, before=f"{FIRST + 2000}.{ANN}")] == ["line 1", "line 0"]
        assert [(m["text"], m["sender"]["name"]) for m in await client.messages(GROUP)] == [("sure", "Bob"), ("yes", "Bob"), ("plan", "Ann Lee")]

        # An open chat marks what comes as read, so a chat that could not be left is left at the next look.
        offline[0] = True
        assert await client.messages(ANN, 1) and client.page.url != CHATS
        offline[0] = False
        assert await client.shown() and client.page.url == CHATS
        # A chat that opened but did not show itself in time is left too.
        wait = client._wait

        async def never(*selectors, seconds=None):
            return None if FIELD in selectors else await wait(*selectors, seconds=seconds)

        client._wait = never
        assert await failure(client.messages(ANN)) == ("CONVERSATION_NOT_FOUND", 3) and client.page.url == CHATS
        client._wait = wait

        assert await client.send(ANN, "dry", None) is None and told("/sent") == []
        boundary = []
        done = await client.send(ANN, TEXT, lambda: boundary.append(len(told("/sent"))))
        assert boundary == [0] and [text.split() for text in told("/sent")] == [TEXT.split()]
        assert done["id"].endswith("." + ANN) and done["created_at"]

        assert await failure(client.send(GROUP, "x", None)) == ("DRAFT_PRESENT", 3)
        assert await failure(client.send(CLOSED, "x", None)) == ("CANNOT_REPLY", 3)
        assert await failure(client.messages("4444")) == ("CONVERSATION_NOT_FOUND", 3)
        assert len(told("/sent")) == 1
        assert await failure(client.send(ANN, "refused", lambda: None)) == ("SEND_REJECTED", 4)
        client.timeout = 3
        with pytest.raises(TimeoutError):
            await client.send(ANN, "stuck", lambda: None)
        assert told("/sent")[1:] == ["refused", "stuck"] and told("/liked") == []
