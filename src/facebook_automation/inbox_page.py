"""Scripts that read Messenger's page inside Facebook.

Messenger keeps chats in a database in the browser and draws them from its rows, which React components hold in their
properties. A script of the driver runs beside the page and sees plain elements; wrappedJSObject is Firefox's way to
the element as the page itself sees it, with those properties. The page's words follow the account's language, so
nothing here looks for words.
"""

LIST = '[role=grid]'
ROW = '[role=grid] a[role=link][href*="/t/"]'
CHAT_AREA = '[data-scope="messages_table"]'
MESSAGE = '[role=main] [data-pagelet="MWMessageRow"]'
FIELD = '[role=main] [role=textbox][contenteditable=true][data-lexical-editor]'
DIALOG = '[role=dialog][aria-modal=true]'
LOADING = '[role=main] [role=progressbar], [role=main] [data-visualcompletion="loading-state"]'

HELPERS = r"""
  const own = element => {
    const node = element.wrappedJSObject || element;
    const key = Object.keys(node).find(name => name.startsWith('__reactFiber$'));
    return key ? node[key] : null;
  };
  // The first answer that a component around the element gives, up to the element "top" when it is named.
  const around = (element, levels, answer, top) => {
    const end = top && (top.wrappedJSObject || top);
    for (let fiber = own(element), level = 0; fiber && level < levels; level++, fiber = fiber.return) {
      const props = fiber.memoizedProps;
      if (props && typeof props === 'object') {
        try {
          const found = answer(props);
          if (found) return found;
        } catch (_) {}
      }
      if (end && fiber.stateNode === end) return null;
    }
    return null;
  };
  // The page keeps 64-bit numbers as two halves.
  const number = value => value && value.length === 2 ? value[0] * 4294967296 + (value[1] >>> 0) : 0;
  const id = value => value && value.length === 2 ? (BigInt(value[0]) * 4294967296n + BigInt(value[1] >>> 0)).toString() : '';
  const page = window.wrappedJSObject || window;
  // Text rests encoded in the database; the page's own function reads it.
  const plain = value => {
    if (typeof value !== 'string' || !value) return '';
    const read = page.require('MWUnvaultedText').getMWUnvaultedText(false, value);
    return typeof read === 'string' ? read : '';
  };
"""

# Which of the selectors is on the page, first one first.
PRESENT = """names => names.find(name => document.querySelector(name)) || null"""

ROWS = "([rows]) => {" + HELPERS + r"""
  const found = [];
  for (const link of document.querySelectorAll(rows)) {
    const address = (link.getAttribute('href') || '').match(/\/messages\/(e2ee\/)?t\/(\d+)/);
    const thread = around(link, 90, props => props.thread && props.thread.threadKey ? props.thread : null);
    if (!address || !thread || id(thread.threadKey) !== address[2]) { found.push(null); continue; }
    const spans = [...link.querySelectorAll('span')];
    const time = number(thread.lastActivityTimestampMs), kinds = page.require('LSMessagingThreadTypeUtil');
    found.push({
      id: (address[1] ? 'e' : '') + address[2], title: ((spans.find(span => span.textContent.trim()) || {}).textContent || '').trim(),
      group: Boolean(kinds.isGroup(thread.threadType)), time,
      unread: time > number(thread.lastReadWatermarkTimestampMs) ? Math.max(1, number(thread.unreadMessageCount)) : 0,
      closed: Boolean(thread.disableComposerInput) || number(thread.cannotReplyReason) > 0, request: Boolean(kinds.isMessageRequest(thread)),
      // The row itself may show a draft, or a line about encryption for a message that this browser cannot read.
      sender: id(thread.snippetSenderContactId), text: plain(thread.snippet).trim(), admin: Boolean(thread.isAdminSnippet),
    });
  }
  return found;
}"""

MESSAGES = "([messages]) => {" + HELPERS + r"""
  const found = [];
  // Newest first, as they stand on the screen. The page has no other order for messages of one millisecond.
  const top = row => row.getBoundingClientRect().top;
  for (const row of [...document.querySelectorAll(messages)].reverse().sort((a, b) => top(b) - top(a))) {
    const item = around(row, 40, props => props.message && props.message.messageId ? props.message : null);
    if (!item) { found.push(null); continue; }
    const inside = [...row.querySelectorAll('*')];
    let name = '';
    const files = new Map();
    for (const element of inside) {
      // The sender's picture carries the name. So do the small pictures of those who have seen the message.
      if (!name && element.tagName === 'IMG' && element.alt && !around(element, 60, props => props.head || props.attachment, row)) name = element.alt;
      if (/^(IMG|VIDEO|AUDIO|A|SVG)$/i.test(element.tagName) || element.getAttribute('role') === 'button') {
        around(element, 60, props => {
          const file = props.attachment;
          if (file && file.attachmentType) files.set([id(file.attachmentFbid), number(file.attachmentIndex), number(file.attachmentType)].join(' '), file);
          return null;
        }, row);
      }
    }
    const admin = Boolean(item.isAdminMessage);
    found.push({
      id: String(item.messageId), key: String(item.offlineThreadingId || item.messageId), time: number(item.timestampMs),
      sender: id(item.senderId), name: admin ? '' : name,
      // The page puts names into the lines about the chat itself while it draws them.
      admin, text: admin ? row.textContent.trim() : plain(item.text),
      status: number(item.sendStatusV2) || number(item.sendStatus), authority: number(item.authorityLevel),
      edited: number(item.editCount) > 0, deleted: Boolean(item.isUnsent), forwarded: Boolean(item.isForwarded),
      attachments: [...files.values()].map(file => ({type: number(file.attachmentType), name: plain(file.titleText)})),
    });
  }
  return found;
}"""

# The element that scrolls stands somewhere above the list and has no name of its own.
SCROLLER = r"""
  const scroller = name => {
    for (let element = document.querySelector(name); element; element = element.parentElement) {
      if (/auto|scroll/.test(getComputedStyle(element).overflowY) && element.scrollHeight > element.clientHeight + 1) return element;
    }
    return null;
  };
"""
# Scrolls one screen on; says whether the list moved.
SCROLL = "([area, direction]) => {" + SCROLLER + r"""
  const element = scroller(area);
  if (!element) return false;
  const before = element.scrollTop;
  element.scrollTop = before + direction * Math.max(100, element.clientHeight * 0.8);
  return Math.abs(element.scrollTop - before) > 1;
}"""
TO_TOP = "area => {" + SCROLLER + "const element = scroller(area); if (element) element.scrollTop = 0; }"
TO_END = "area => {" + SCROLLER + "const element = scroller(area); if (element) element.scrollTop = element.scrollHeight; }"
# What a list shows now, and whether Messenger is loading more.
RENDERED = "([items, loading]) => {" + HELPERS + r"""
  return [[...document.querySelectorAll(items)].map(element => element.getAttribute('href')
    || around(element, 40, props => props.message && props.message.messageId ? props.message.messageId + ' ' + number(props.message.authorityLevel) : null) || '?').join(' '),
    Boolean(document.querySelector(loading))];
}"""
# An empty field has a Like button in the place of Send, and it sends at once. Only the component tells them apart.
SEND = "() => {" + HELPERS + r"""
  return [...document.querySelectorAll('[role=main] [role=button]')].find(button => around(button, 25, props => 'hasStuffToSend' in props && 'onPress' in props)) || null;
}"""
OWNER = """() => {
  const user = (window.wrappedJSObject || window).require('CurrentUserInitialData');
  return {id: String(user.USER_ID || ''), name: String(user.NAME || '')};
}"""
