"""Messages of one signed-in account, through Messenger's own page inside Facebook.

The client reads the chats and messages the page has loaded and decrypted, and sends through the page's composer with
one click on Send. Messenger marks a chat as read when it is opened, so new messages are taken from the list alone.
"""

import asyncio
from datetime import datetime, timezone
from functools import partial
import json
import re
import time
from urllib.parse import urlparse

from inbox_automation import Client, InboxError, Network, before_time, page_size
from inbox_automation.browser import one
from inbox_automation.cli import main as run
from inbox_automation.client import PAGE
from playwright.async_api import Error as BrowserError

from . import human
from . import inbox_page as page_

ORIGIN = "https://www.facebook.com"
CHATS = ORIGIN + "/messages/new"  # /messages itself opens the newest chat and marks it as read
SIGNED_OUT = re.compile(r"^/(login|recover|reg|r\.php|logout)([/.]|$)|^/$")
CHALLENGE = re.compile(r"^/(checkpoint|two_step_verification|two_factor|auth_platform|challenge|confirmemail|privacy/consent)([/.]|$)")
CONVERSATION_ID = re.compile(r"e?\d{1,20}")  # "e" stands for an end-to-end encrypted chat: the same person can have both
KINDS = {1: "image", 2: "image", 3: "gif", 4: "video", 5: "audio", 6: "file", 7: "shared", 8: "image", 9: "video", 10: "image",
         12: "audio", 15: "image"}
FAILED = (4, 5)          # send statuses: refused for good, and refused for now
TAKEN = 80               # authority of a message as Facebook's server gave it
YOU = re.compile(r"^\S{1,12}?\s?[:\uff1a]\s?")  # Facebook puts "You: " before one's own last message, in the account's language
READING = 90             # seconds one page of older messages may take
COVERED = "Messenger covers the chats with a dialog, usually for the PIN of encrypted chats; run login again and answer it in the window."


def blocked(url: str) -> InboxError | None:
    path = urlparse(url).path or "/"
    if CHALLENGE.search(path):
        return InboxError("CHALLENGE", "Facebook asks for a verification; run login again and pass it in the window.")
    if SIGNED_OUT.search(path):
        return InboxError("SIGNED_OUT", "Facebook ended this session; run login again.")
    return None


def conversation_id(value: str) -> str:
    if not isinstance(value, str) or not CONVERSATION_ID.fullmatch(value):
        raise InboxError("INVALID_CONVERSATION", "Take the conversation id from the conversations list.")
    return value


def path(conversation: str) -> str:
    return f"/messages/e2ee/t/{conversation[1:]}" if conversation.startswith("e") else f"/messages/t/{conversation}"


def iso(milliseconds: int) -> str | None:
    if milliseconds <= 0:
        return None
    return datetime.fromtimestamp(milliseconds / 1000, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def person(key: str, name: str = "") -> dict:
    return {"id": key, "handle": "", "name": name or "Facebook"}


def conversation(raw: dict, me: dict) -> dict:
    other = None if raw["group"] else person(raw["id"].lstrip("e"), raw["title"])
    last = None
    if raw["time"]:
        # An encrypted chat may not say who wrote last. One's own message never leaves a chat unread; the reverse is a
        # guess, and the harmless one: a message already read elsewhere is not announced as news.
        outgoing = raw["sender"] == me["id"] if raw["sender"] else not raw["unread"]
        sender = me if outgoing else other or person(raw["sender"] or raw["id"].lstrip("e"))
        text = YOU.sub("", raw["text"], count=1) if raw["sender"] == me["id"] and not raw["admin"] else raw["text"]
        last = {"id": f"{raw['time']}.{raw['id']}", "sender": sender, "outgoing": outgoing, "text": text, "subject": None,
                "created_at": iso(raw["time"]), "edited": False, "deleted": False, "attachments": [] if text else [{"kind": "other", "name": None}]}
    return {"id": raw["id"], "title": raw["title"] or "Facebook", "group": raw["group"], "participants": [other] if other else [],
            "unread": raw["unread"], "can_reply": not (raw["closed"] or raw["request"]), "folder": "requests" if raw["request"] else "inbox",
            "updated_at": iso(raw["time"]), "last_message": last}


def attachments(raw: dict) -> list[dict]:
    found = [{"kind": KINDS.get(a["type"], "other"), "name": a["name"] or None} for a in raw["attachments"]]
    if raw["forwarded"]:
        found.insert(0, {"kind": "forwarded", "name": None})
    if not (found or raw["text"] or raw["deleted"]):
        found.append({"kind": "other", "name": None})
    return found


def messages(raws: list[dict], conversation: str, me: dict, other: str = "") -> list[dict]:
    """Newest first, and "raws" of one millisecond have to come so. "other" is the name of the other person in a chat of two.

    The list of chats knows only the time of the newest message, so that time with the chat makes the message's id: the
    list and the chat name one message alike. Messages of one millisecond get a number, the newest of them none."""
    found, same = [], {}
    names = {raw["sender"]: raw["name"] for raw in raws if raw["name"]}  # the page shows it beside one message of several
    for raw in sorted(raws, key=lambda r: r["time"], reverse=True):
        if raw["admin"] and not (raw["text"] and raw["time"]):
            continue  # nothing shown, or the page's own words about encryption
        number = same[raw["time"]] = same.get(raw["time"], -1) + 1
        mine = raw["sender"] == me["id"]
        sender = me if mine else person(raw["sender"], other or names.get(raw["sender"], ""))
        found.append({"id": f"{raw['time']}.{conversation}" + (f"-{number}" if number else ""), "sender": sender, "outgoing": mine,
                      "text": "" if raw["deleted"] else raw["text"], "subject": None, "created_at": iso(raw["time"]),
                      "edited": raw["edited"], "deleted": raw["deleted"], "attachments": [] if raw["deleted"] else attachments(raw)})
    return found


def older_than(found: list[dict], before: str | None) -> list[dict]:
    moment = before_time(before)
    place = next((i for i, m in enumerate(found) if m["id"] == before), None)
    return found[place + 1:] if place is not None else [m for m in found if int(m["id"].split(".", 1)[0]) < moment]


def same_text(a: str, b: str) -> bool:
    return a.split() == b.split()


class Facebook(Client):
    reading_marks_read = True

    def __init__(self, context, timeout=45):
        self.context, self.timeout = context, timeout
        self.page, self.me, self.handle, self.name = None, None, "", ""
        self.others = {}  # chats of two, with the other person's name

    @property
    def _owner(self) -> dict:
        return person(self.me, self.name)

    async def open(self):
        """Open the list of chats and learn who is signed in."""
        self.page = self.context.pages[0] if self.context.pages else await self.context.new_page()
        await self._goto(CHATS)
        await self._ready()
        await self._wait(page_.ROW, seconds=10)  # the list is there before its chats
        owner = await self.page.evaluate(page_.OWNER)
        if not owner["id"].strip("0"):
            raise InboxError("SIGNED_OUT", "Facebook ended this session; run login again.")
        self.me, self.name = owner["id"], owner["name"]
        return self

    async def shown(self) -> str:
        """Times and counters, not the visible text: the list rewrites "2m" to "3m" with no news."""
        error = blocked(self.page.url)
        if error:
            raise error
        await self._ready()  # leaving a chat may have failed, and an open chat marks what comes as read
        return json.dumps([[r["id"], r["time"], r["unread"]] for r in await self._rows()])

    async def conversations(self, limit=PAGE) -> list[dict]:
        limit, found = page_size(limit), {}
        await self._ready()
        try:
            while True:
                for raw in await self._rows():
                    found[raw["id"]] = raw
                if len(found) >= limit or not await self._more(page_.ROW, page_.ROW, 1):
                    break
        finally:
            await self.page.evaluate(page_.TO_TOP, page_.ROW)  # where new messages appear
        return sorted((conversation(raw, self._owner) for raw in found.values()), key=lambda c: c["updated_at"] or "", reverse=True)[:limit]

    async def messages(self, conversation: str, limit=PAGE, before: str | None = None) -> list[dict]:
        """Newest first."""
        size, found, deadline = page_size(limit), {}, time.monotonic() + READING
        before_time(before)
        await self._enter(conversation)
        try:
            await self.page.evaluate(page_.TO_END, page_.CHAT_AREA)  # an unread chat may open at its first new message
            await self._settled()
            while True:
                for raw in await self._messages():
                    found[raw["key"]] = raw
                page = older_than(messages(list(found.values()), conversation, self._owner, self.others.get(conversation, "")), before)
                if len(page) >= size or time.monotonic() > deadline or not await self._more(page_.CHAT_AREA, page_.MESSAGE, -1):
                    return page[:size]
        finally:
            await self._leave()

    async def send(self, conversation: str, text: str, before_send) -> dict | None:
        """Enter the text and click Send once. Without before_send everything but the click is checked."""
        await self._enter(conversation)
        try:
            return await self._send(conversation, text, before_send)
        finally:
            await self._leave()

    async def _send(self, conversation, text, before_send):
        if await self._present(page_.DIALOG):
            raise InboxError("DIALOG_OPEN", COVERED, 3)
        if not await self._wait(page_.FIELD, seconds=10):
            raise InboxError("CANNOT_REPLY", "Messenger takes no message in this chat; a request has to be accepted on Facebook first.", 3)
        field = await one(self.page.locator(page_.FIELD), "the message field")
        await self._settled()
        if await self._typed(field):
            raise InboxError("DRAFT_PRESENT", "This conversation holds an unsent draft; send or delete it on Facebook first.", 3)
        try:
            await human.enter_message(self.page, field, text)
            await self.page.wait_for_timeout(500)
            if not same_text(await self._typed(field), text):
                raise InboxError("TEXT_MISMATCH", "The message field does not hold the requested text.", 3)
            button = await self._send_button()
            self._same(conversation)
        except BaseException:
            await self._clear(field)
            raise
        if before_send is None:
            await self._clear(field)
            return None
        known = {raw["key"] for raw in await self._messages()}
        before_send()
        await button.click(timeout=self.timeout * 1000)
        return await self._sent(conversation, text, known)

    async def _send_button(self):
        for _ in range(20):
            button = (await self.page.evaluate_handle(page_.SEND)).as_element()
            if button and await button.is_enabled():
                return button
            await asyncio.sleep(0.25)
        raise InboxError("UI_CHANGED", "The Send button did not appear.", 3)

    async def _sent(self, conversation, text, known) -> dict:
        """Wait until Facebook's server has taken the message. Its time, and so its id, is final only then."""
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            raws = await self._messages()
            for raw in raws:
                if raw["sender"] == self.me and raw["key"] not in known and same_text(raw["text"], text):
                    if raw["status"] in FAILED:
                        raise InboxError("SEND_REJECTED", "Facebook did not accept the message; look at the conversation.", 4)
                    if raw["authority"] >= TAKEN:
                        done = next(m for m in messages([raw], conversation, self._owner))
                        return {"id": done["id"], "created_at": done["created_at"]}
            await asyncio.sleep(0.3)
        raise TimeoutError

    # The page

    async def _goto(self, url):
        await self.page.goto(url, wait_until="domcontentloaded", timeout=self.timeout * 1000)

    async def _present(self, *selectors) -> str | None:
        return await self.page.evaluate(page_.PRESENT, list(selectors))

    async def _wait(self, *selectors, seconds=None) -> str | None:
        """The first selector that appears, or None in time."""
        deadline = time.monotonic() + (seconds or self.timeout)
        while True:
            error = blocked(self.page.url)
            if error:
                raise error
            try:
                found = await self._present(*selectors)
            except BrowserError:
                found = None  # the page is on its way to another address
            if found or time.monotonic() > deadline:
                return found
            await asyncio.sleep(0.25)

    def _at(self) -> str:
        return urlparse(self.page.url).path.rstrip("/")

    async def _ready(self):
        """The list, with no chat open."""
        if self._at() != "/messages/new":
            await self._goto(CHATS)
        if not await self._wait(page_.LIST):
            raise InboxError("PAGE_CHANGED", "Messenger did not load its chats.", 3)

    def _same(self, conversation):
        if self._at() != path(conversation):
            raise InboxError("CONVERSATION_NOT_FOUND", "Messenger opened another conversation.", 3)

    async def _enter(self, conversation):
        address = path(conversation_id(conversation))
        await self._ready()
        try:
            row = self.page.locator(f'[role=grid] a[role=link][href*="{address}/"]')
            if await row.count() == 1 and not await self._present(page_.DIALOG):
                await row.click(timeout=self.timeout * 1000)
            else:  # a chat opens by its address under a dialog too
                await self._goto(ORIGIN + address + "/")
            deadline = time.monotonic() + 10
            while self._at() != address and time.monotonic() < deadline:
                error = blocked(self.page.url)
                if error:
                    raise error
                await asyncio.sleep(0.1)
            self._same(conversation)
            if not await self._wait(page_.MESSAGE, page_.FIELD):
                raise InboxError("CONVERSATION_NOT_FOUND", "Messenger did not open this conversation.", 3)
        except BaseException:
            await self._leave()
            raise

    async def _leave(self):
        """An open chat marks every new message as read. The next look repairs a failure here."""
        try:
            await self._goto(CHATS)
            await self._ready()
        except Exception:
            pass

    async def _rows(self) -> list[dict]:
        rows = self._readable(await self.page.evaluate(page_.ROWS, [page_.ROW]))
        self.others.update({r["id"]: r["title"] for r in rows if not r["group"]})
        return rows

    async def _messages(self) -> list[dict]:
        return self._readable(await self.page.evaluate(page_.MESSAGES, [page_.MESSAGE]))

    def _readable(self, items):
        if items and not any(items):
            raise InboxError("PAGE_CHANGED", "Messenger changed its page; update facebook-automation.", 3)
        return [item for item in items if item]

    async def _settled(self):
        """Messages appear in portions, from the browser's database first and from the server after it."""
        before, deadline = None, time.monotonic() + 15
        while time.monotonic() < deadline:
            now, loading = await self.page.evaluate(page_.RENDERED, [page_.MESSAGE, page_.LOADING])
            if now and now == before and not loading:
                return
            before = now
            await asyncio.sleep(0.5)

    async def _more(self, area, items, direction) -> bool:
        """Scroll one screen on. False when the list has come to its end."""
        before, _ = await self.page.evaluate(page_.RENDERED, [items, page_.LOADING])
        moved = await self.page.evaluate(page_.SCROLL, [area, direction])
        started = time.monotonic()
        while True:
            await asyncio.sleep(0.25)
            now, loading = await self.page.evaluate(page_.RENDERED, [items, page_.LOADING])
            if now != before:
                return True
            waited = time.monotonic() - started
            if waited > (10 if loading else 1 if moved else 2):
                return moved

    async def _typed(self, field) -> str:
        return (await field.inner_text()).strip()

    async def _clear(self, field):
        try:
            await field.press("ControlOrMeta+A")
            await field.press("Backspace")
        except Exception:
            pass


async def signed_in(context) -> bool:
    """Signed in, and no dialog left to answer: Messenger asks for the PIN of encrypted chats over the list."""
    names = {c["name"] for c in await context.cookies(ORIGIN) if c["value"]}
    if not {"c_user", "xs"} <= names:
        return False
    try:
        page = context.pages[0] if context.pages else await context.new_page()
        at = urlparse(page.url).path if page.url.startswith(ORIGIN) else ""
        if not at.startswith("/messages") and not CHALLENGE.search(at):
            await page.goto(CHATS, wait_until="domcontentloaded", timeout=45_000)
            await page.wait_for_timeout(8000)  # the page decides by itself whether it asks for the PIN
        seen = await page.evaluate(page_.PRESENT, [page_.ROW, page_.LIST])
        if seen == page_.LIST:  # not loaded yet, or an account without chats
            await page.wait_for_timeout(8000)
            seen = await page.evaluate(page_.PRESENT, [page_.ROW, page_.LIST])
        return blocked(page.url) is None and bool(seen) and not await page.evaluate(page_.PRESENT, [page_.DIALOG])
    except BrowserError:
        return False


NETWORK = Network(id="facebook", title="Facebook", login_url=CHATS, signed_in=signed_in, client=Facebook, port=8802)
main = partial(run, NETWORK)
