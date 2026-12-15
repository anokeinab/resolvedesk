/** Public ticket conversation controller. The API verifies every read and write. */
import { api } from './api.js';
import { $, el, date } from './utils.js';

const PAGE_SIZE = 100;
const REFRESH_MS = 15000;
const dialog = $('editDialog');
const list = $('commentList');
const body = $('commentBody');
const form = $('commentForm');
let current = null;
let timer = null;

/** Ignore asynchronous replies from a dialog that has closed or changed tickets. */
function active(state) {
  return current === state && dialog.open;
}

/** Keep controls disabled during requests and until the API confirms access. */
function controls(state) {
  if (!active(state)) return;
  $('commentRefresh').disabled = state.busy || state.revoked;
  $('commentRefresh').textContent = state.more ? 'Load more' : 'Refresh';
  body.disabled = !state.allowed;
  $('commentSend').disabled = !state.allowed || state.busy;
}

/** Render all message content as text, never as executable HTML. */
function appendMessage(message) {
  const article = el('article', undefined, 'comment-message');
  const author = el('div', undefined, 'comment-author');
  const roles = { admin: 'Administrator', technician: 'Technician', employee: 'Employee' };
  author.append(el('strong', message.author_name),
    el('small', roles[message.author_role] || message.author_role),
    el('small', date(message.created_at)));
  article.append(author, el('p', message.body));
  list.append(article);
}

/** Stop the current automatic refresh without changing the selected ticket. */
function stopPolling() {
  clearInterval(timer);
  timer = null;
}

/** Clear cached messages on failure and stop polling when access is revoked. */
function invalidate(state, error) {
  if (!active(state)) return;
  state.allowed = false;
  state.cursor = 0;
  state.more = false;
  state.count = 0;
  list.replaceChildren();
  $('commentStatus').textContent = 'Conversation unavailable. Refresh to retry.';
  $('commentError').textContent = error.message;
  $('commentError').hidden = false;

  // An invalid session or revoked ticket access is not a transient network error.
  // Stop background requests and remove the draft from the now-restricted view.
  if ([401, 403, 404].includes(error.status)) {
    state.revoked = true;
    stopPolling();
    form.reset();
    $('commentStatus').textContent = error.status === 401
      ? 'Session expired. Please sign in again.'
      : 'Ticket access unavailable. Close and reopen the ticket to retry.';
    if (error.status === 401) window.location.replace('/login');
  }
}

/** Fetch one chronological page; a cursor prevents duplicates and missed replies. */
async function readPage(state) {
  const path = `/api/tickets/${state.ticketId}/comments?after_id=${state.cursor}&limit=${PAGE_SIZE}`;
  const messages = await api(path);
  if (!active(state)) return;
  const atBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 40;
  for (const message of messages) {
    appendMessage(message);
    state.cursor = message.id;
    state.count += 1;
  }
  state.allowed = true;
  state.more = messages.length === PAGE_SIZE;
  $('commentError').hidden = true;
  $('commentError').textContent = '';
  $('commentStatus').textContent = state.count === 0
    ? 'No replies yet. Start the conversation below.'
    : `${state.count} ${state.count === 1 ? 'reply' : 'replies'} loaded${state.more ? ' · More may be available' : ''}.`;
  if (atBottom && messages.length) list.scrollTop = list.scrollHeight;
}

/** Serialize reads and writes so polling cannot race with reply submission. */
async function refresh(state) {
  if (!active(state) || state.busy || state.revoked) return;
  state.busy = true;
  controls(state);
  try {
    await readPage(state);
  } catch (error) {
    invalidate(state, error);
  } finally {
    state.busy = false;
    controls(state);
  }
}

/** Clear state and stop polling when the ticket dialog closes. */
function reset() {
  stopPolling();
  current = null;
  list.replaceChildren();
  form.reset();
  body.readOnly = false;
  body.disabled = true;
  $('commentSend').disabled = true;
  $('commentRefresh').disabled = true;
  $('commentStatus').textContent = '';
  $('commentError').textContent = '';
  $('commentError').hidden = true;
  $('conversationPanel').hidden = true;
}

/** Open a conversation for the selected ticket, with fresh access verification. */
export function openConversation(ticketId) {
  reset();
  const state = { ticketId, cursor: 0, count: 0, more: false, busy: false, allowed: false, revoked: false };
  current = state;
  $('conversationPanel').hidden = false;
  $('commentStatus').textContent = 'Loading conversation…';
  // Recheck access while the dialog is open, until access is explicitly denied.
  timer = setInterval(() => refresh(state), REFRESH_MS);
  refresh(state);
}

$('commentRefresh').addEventListener('click', () => { if (current) refresh(current); });
dialog.addEventListener('close', () => { if (!dialog.open) reset(); });

/** Post only the body; the server supplies author identity and creation time. */
form.addEventListener('submit', async event => {
  event.preventDefault();
  const state = current;
  if (!state || !active(state) || !state.allowed || state.busy) return;
  const text = body.value.trim();
  if (!text || text.length > 3000) {
    $('commentError').textContent = 'Enter a reply of 1 to 3000 characters.';
    $('commentError').hidden = false;
    return;
  }
  state.busy = true;
  controls(state);
  body.readOnly = true;
  try {
    await api(`/api/tickets/${state.ticketId}/comments`, {
      method: 'POST', body: JSON.stringify({ body: text })
    });
    if (!active(state)) return;
    // Clear the draft only after confirmed success. Fetch in order rather than
    // appending the POST response, which could skip other concurrent messages.
    form.reset();
    await readPage(state);
  } catch (error) {
    invalidate(state, error);
  } finally {
    state.busy = false;
    if (active(state)) body.readOnly = false;
    controls(state);
  }
});
