import json

from inbox_automation import InboxError
import pytest

from facebook_automation.inbox import NETWORK, blocked, conversation, conversation_id, main, messages, older_than, path, same_text

ME, ANN, BOB = {"id": "1000", "handle": "", "name": "Max"}, "2000", "3000"
AT = 1_700_000_000_123


def row(**changes):
    return {"id": ANN, "title": "Ann", "group": False, "time": AT, "unread": 0, "closed": False, "request": False, "sender": ANN, "text": "hi", "admin": False} | changes


def raw(**changes):
    return {"id": "mid.1", "key": "1", "time": AT, "sender": ANN, "name": "", "admin": False, "text": "hi", "status": 2, "authority": 80, "edited": False,
            "deleted": False, "forwarded": False, "attachments": []} | changes


def test_the_list_and_the_chat_name_one_message_alike():
    last, found = conversation(row(), ME)["last_message"], messages([raw()], ANN, ME, "Ann")
    assert last == found[0] and last["id"] == f"{AT}.{ANN}" and last["created_at"] == "2023-11-14T22:13:20.123Z"
    assert last["sender"] == {"id": ANN, "handle": "", "name": "Ann"} and not last["outgoing"]


def test_what_a_row_of_the_list_says():
    parsed = conversation(row(sender="1000", text="Вы: Price: 100"), ME)
    assert parsed["last_message"]["text"] == "Price: 100" and parsed["last_message"]["outgoing"] and parsed["last_message"]["sender"] == ME
    assert conversation(row(sender="1000", text="Vous : oui"), ME)["last_message"]["text"] == "oui"
    # Only one's own message has "You:" before it, and a line about the chat has none.
    assert conversation(row(text="Price: 100"), ME)["last_message"]["text"] == "Price: 100"
    assert conversation(row(sender="1000", text="Notice: 1", admin=True), ME)["last_message"]["text"] == "Notice: 1"
    assert parsed["participants"] == [{"id": ANN, "handle": "", "name": "Ann"}] and parsed["can_reply"] and parsed["folder"] == "inbox"
    assert conversation(row(time=0), ME)["last_message"] is None
    asked = conversation(row(request=True), ME)
    assert not asked["can_reply"] and asked["folder"] == "requests" and not conversation(row(closed=True), ME)["can_reply"]


def test_an_encrypted_chat_that_this_browser_cannot_read():
    parsed = conversation(row(id="e" + ANN, sender="", text="", unread=1), ME)
    assert parsed["last_message"]["attachments"] == [{"kind": "other", "name": None}] and parsed["last_message"]["sender"]["id"] == ANN
    assert not parsed["last_message"]["outgoing"] and parsed["participants"][0]["id"] == ANN
    assert conversation(row(id="e" + ANN, sender="", text=""), ME)["last_message"]["outgoing"]  # nothing unread: one's own


def test_a_group():
    parsed = conversation(row(id="77", title="Trip", group=True), ME)
    assert parsed["group"] and parsed["participants"] == [] and parsed["last_message"]["sender"]["id"] == ANN
    found = messages([raw(key="1", name="Ann"), raw(key="2", time=AT + 1), raw(key="3", time=AT + 2, sender=BOB)], "77", ME)
    assert [m["sender"]["name"] for m in found] == ["Facebook", "Ann", "Ann"]


def test_what_a_message_carries():
    kinds = [{"type": n, "name": ""} for n in (2, 3, 4, 5, 6, 7, 99)]
    found = messages([raw(text="", forwarded=True, attachments=kinds, edited=True)], ANN, ME)
    assert [a["kind"] for a in found[0]["attachments"]] == ["forwarded", "image", "gif", "video", "audio", "file", "shared", "other"] and found[0]["edited"]
    assert messages([raw(text="")], ANN, ME)[0]["attachments"] == [{"kind": "other", "name": None}]
    gone = messages([raw(deleted=True, text="hi", attachments=kinds)], ANN, ME)[0]
    assert (gone["deleted"], gone["text"], gone["attachments"]) == (True, "", [])


def test_lines_about_the_chat():
    lines = [raw(key="1", admin=True, time=0, text="Messages are encrypted"), raw(key="2", admin=True, text=""), raw(key="3", admin=True, text="Ann named the chat")]
    assert [m["text"] for m in messages(lines, ANN, ME)] == ["Ann named the chat"]


def test_messages_of_one_millisecond():
    found = messages([raw(key=str(n), text=str(n)) for n in range(3)] + [raw(key="9", time=AT - 5)], ANN, ME)
    assert [m["id"] for m in found] == [f"{AT}.{ANN}", f"{AT}.{ANN}-1", f"{AT}.{ANN}-2", f"{AT - 5}.{ANN}"]
    assert older_than(found, None) == found and older_than(found, found[1]["id"]) == found[2:]
    assert older_than(found, f"{AT}.gone") == found[3:]


@pytest.mark.parametrize("address,code", [("", "SIGNED_OUT"), ("login/?next=x", "SIGNED_OUT"), ("login.php", "SIGNED_OUT"), ("checkpoint/1", "CHALLENGE"),
                                          ("two_step_verification/two_factor", "CHALLENGE")])
def test_pages_that_are_not_messenger(address, code):
    assert blocked("https://www.facebook.com/" + address).code == code


def test_addresses():
    assert blocked("https://www.facebook.com/messages/t/1/") is None and blocked("https://www.facebook.com/messages/new") is None
    assert path("2000") == "/messages/t/2000" and path("e2000") == "/messages/e2ee/t/2000"


@pytest.mark.parametrize("value", ["", "../home", "new", "e", "2000/", "2000\n", "g2000", None])
def test_a_conversation_id_cannot_change_the_address(value):
    with pytest.raises(InboxError) as failure:
        conversation_id(value)
    assert failure.value.code == "INVALID_CONVERSATION"


def test_a_page_may_change_spaces_but_not_words():
    assert same_text("a  b\nc", "a b c") and not same_text("a b", "a b c")


def test_the_command_is_facebooks(capsys, tmp_path, monkeypatch):
    assert main(["--state-dir", str(tmp_path / "state"), "accounts"]) == 0
    assert json.loads(capsys.readouterr().out) == {"platform": "facebook", "schema": 1, "status": "ok", "error": None, "accounts": []}
    assert main(["--version"]) == 0
    assert json.loads(capsys.readouterr().out)["version"] == NETWORK.version != "0"
    monkeypatch.setenv("FACEBOOK_AUTOMATION_DAILY_SENDS", "7")
    assert (NETWORK.daily_budget(), NETWORK.setting("TOKEN"), NETWORK.port) == (7, "FACEBOOK_AUTOMATION_TOKEN", 8802)
