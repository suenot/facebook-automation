"""An invented page that keeps its data the way Messenger does: in the properties of React components around its elements.

Text rests encoded, numbers are two halves, lists load more when they are scrolled, an open chat is marked as read, and
an empty message field has a Like button, which sends at once, in the place of Send.
"""

ME, ANN, BOB = "100000000000001", "100000000000002", "100000000000003"
FIRST = 1_700_000_000_000

HTML = r"""<!doctype html><title>Messenger</title>
<style>body{margin:0;display:flex;font:14px sans-serif} .area{height:400px;overflow-y:auto} #left{width:300px} #right{width:500px}
 [role=row],[data-pagelet]{min-height:56px;box-sizing:border-box;border:1px solid #ccc} #right [role=textbox]{white-space:pre-wrap;min-height:40px;border:1px solid}
 [role=dialog]{position:fixed;inset:0;background:#fffc}</style>
<div id="left" class="area"><div role="grid"></div></div><div id="right" role="main"></div>
<script>
const ME = '100000000000001', ANN = '100000000000002', BOB = '100000000000003', FIRST = 1700000000000, PIN = false, EMPTY = false;
const big = value => { const n = BigInt(value); return [Number(n >> 32n), Number(n & 0xffffffffn) | 0]; };
const hide = text => 'v1:' + btoa(unescape(encodeURIComponent(text)));
const modules = {
  CurrentUserInitialData: {USER_ID: ME, NAME: 'Max Owner'},
  MWUnvaultedText: {getMWUnvaultedText: (_, value) => value.startsWith('v1:') ? decodeURIComponent(escape(atob(value.slice(3)))) : value},
  LSMessagingThreadTypeUtil: {isGroup: type => type[1] === 2, isMessageRequest: thread => Boolean(thread.request)},
};
window.require = name => modules[name];
// An element, the components around it, and the element they all stand in.
const make = (parent, tag, attributes, ...components) => {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes || {})) name === 'text' ? element.textContent = value : element.setAttribute(name, value);
  parent.append(element);
  const outer = Object.keys(parent).find(name => name.startsWith('__reactFiber$'));
  let above = outer ? parent[outer] : null;
  for (const props of components.reverse()) above = {memoizedProps: props, stateNode: null, return: above};
  element['__reactFiber$x1'] = {memoizedProps: {get broken() { throw new Error('no') }}, stateNode: element, return: above};
  return element;
};
let made = 0;
const message = (sender, at, text, more) => ({messageId: 'mid.$' + ++made, offlineThreadingId: big(7000000000000000000n + BigInt(made)), timestampMs: big(at), senderId: big(sender),
  text: text && hide(text), isAdminMessage: false, authorityLevel: big(80), sendStatusV2: big(2), editCount: big(0), isUnsent: false, isForwarded: false, ...more});
const line = (n, name) => message(n % 2 ? ME : ANN, FIRST + n * 1000, 'line ' + n);
const picture = {attachmentType: big(2), attachmentIndex: big(0), titleText: hide('a.png')};  // Facebook gives some files no id
const chats = [
  {id: ANN, title: 'Ann Lee', messages: Array.from({length: 50}, (_, n) => line(n)), unread: 2},
  {id: BOB, title: 'Bob', secret: true, messages: [message(ME, 0, '', {isAdminMessage: true, words: 'Messages are encrypted'}), message(BOB, FIRST - 5000, 'secret')], hidden: true},
  {id: '7777', title: 'Trip', group: true, draft: 'unsent', messages: [message(ANN, FIRST - 7000, 'plan'), message(BOB, FIRST - 7000, 'yes'), message(BOB, FIRST - 6000, 'sure')]},
  {id: '8888', title: 'Shop', closed: true, messages: [message('8888', FIRST - 9000, 'sale')]},
  {id: '9999', title: 'Stranger', request: true, messages: [message('9999', FIRST - 9500, 'hey')]},
];
chats[0].messages[49] = message(ANN, FIRST + 49000, 'see this', {editCount: big(1), files: [picture]});
chats[0].messages[48] = message(ANN, FIRST + 48000, '', {isUnsent: true});
chats[0].messages[47] = message(ME, FIRST + 47000, 'passed on', {isForwarded: true});
for (let n = 0; n < 35; n++) chats.push({id: String(5000 + n), title: 'P' + n, messages: [message(ME, FIRST - 1e6 - n * 1000, 'old')]});

if (EMPTY) chats.length = 0;
const left = document.querySelector('#left'), grid = left.firstChild, right = document.querySelector('#right');
const names = {[ANN]: 'Ann Lee', [BOB]: 'Bob'}, address = chat => '/messages/' + (chat.secret ? 'e2ee/' : '') + 't/' + chat.id + '/';
let drawn = 0;
function drawList(count) {
  for (const chat of chats.slice(drawn, count)) {
    const last = chat.messages.at(-1), mine = last.senderId[1] === big(ME)[1];
    const words = modules.MWUnvaultedText.getMWUnvaultedText(false, last.text || '');
    const thread = {threadKey: big(chat.id), threadType: big(chat.group ? 2 : 1), lastActivityTimestampMs: last.timestampMs, disableComposerInput: Boolean(chat.closed),
      lastReadWatermarkTimestampMs: chat.unread ? big(FIRST) : last.timestampMs, unreadMessageCount: big(chat.unread || 0), cannotReplyReason: null, request: chat.request,
      snippetSenderContactId: chat.hidden ? null : last.senderId, snippet: chat.hidden ? null : hide((mine ? 'Вы: ' : '') + words), isAdminSnippet: false};
    const link = make(make(grid, 'div', {role: 'row'}, {thread}), 'a', {role: 'link', href: address(chat)});
    make(link, 'span', {text: chat.title}); make(link, 'span', {text: chat.hidden ? 'Messages are encrypted' : words}); make(link, 'span', {text: '5m'});
    link.onclick = event => { event.preventDefault(); history.pushState({}, '', link.href); render(); };
  }
  drawn = Math.max(drawn, count);
}
setTimeout(() => drawList(20), 300);
left.onscroll = () => { if (left.scrollTop + left.clientHeight > left.scrollHeight - 100 && drawn < chats.length) setTimeout(() => drawList(chats.length), 500); };
if (PIN) make(document.body, 'div', {role: 'dialog', 'aria-modal': 'true', text: 'Enter your PIN'});

function render() {
  right.replaceChildren();
  const chat = chats.find(one => address(one) === location.pathname);
  if (!chat) return;
  fetch('/marked-read', {method: 'POST', body: chat.id});
  const table = make(make(right, 'div', {class: 'area'}), 'div', {'data-scope': 'messages_table'}), area = table.parentElement;
  let loaded = 20, waiting = null;
  const draw = () => {
    table.replaceChildren();
    for (const [n, item] of chat.messages.slice(-loaded).entries()) {
      const sender = Object.keys(names).find(key => big(key)[1] === item.senderId[1]);
      const row = make(table, 'div', {'data-pagelet': 'MWMessageRow'}, {message: item});
      if (item.words) { make(row, 'span', {text: item.words}); continue; }
      make(make(row, 'div', {}, {head: {}}), 'img', {alt: 'Somebody who has seen it'});
      for (const file of item.files || []) { const open = make(row, 'a', {}, {attachment: file}); make(open, 'img', {alt: 'A picture of a cat'}); make(row, 'div', {role: 'button'}, {attachment: {...file}}); }
      // Only the last message of several in a row has its sender's picture.
      if (sender && chat.messages.slice(-loaded)[n + 1]?.senderId[1] !== item.senderId[1]) make(row, 'img', {alt: names[sender]});
      make(row, 'span', {text: modules.MWUnvaultedText.getMWUnvaultedText(false, item.text || '')});
    }
  };
  area.onscroll = () => {
    if (area.scrollTop > 60 || loaded >= chat.messages.length || waiting) return;
    waiting = make(right, 'div', {role: 'progressbar'});
    setTimeout(() => { const height = area.scrollHeight; loaded += 20; waiting.remove(); waiting = null; draw(); area.scrollTop += area.scrollHeight - height; }, 1500);
  };
  draw(); area.scrollTop = area.scrollHeight;
  if (chat.closed || chat.request) return;
  const field = make(right, 'div', {role: 'textbox', contenteditable: 'true', 'data-lexical-editor': 'true', text: chat.draft || ''}), place = make(right, 'span');
  const send = () => {
    const words = field.innerText, at = Date.now();
    fetch('/sent', {method: 'POST', body: words});
    field.textContent = ''; buttons();
    const item = message(ME, at, words, {authorityLevel: big(20), sendStatusV2: big(1)});
    chat.messages.push(item); loaded++; draw();
    if (words !== 'stuck') setTimeout(() => {
      if (words === 'refused') item.sendStatusV2 = big(4); else Object.assign(item, {authorityLevel: big(80), timestampMs: big(at + 250)});
      draw();
    }, 700);
  };
  const buttons = () => {
    place.replaceChildren();
    if (field.innerText.trim()) make(place, 'div', {role: 'button', tabindex: '0', text: '➤'}, {hasStuffToSend: true, onPress: send}).onclick = send;
    else make(place, 'div', {role: 'button', tabindex: '0', text: '👍'}, {onPress: send}).onclick = () => fetch('/liked', {method: 'POST', body: 'x'});
  };
  field.addEventListener('input', () => { fetch('/typing', {method: 'POST', body: chat.id}); buttons(); });
  field.addEventListener('keydown', event => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); send(); } });
  buttons();
}
render();
</script>"""
