/** Ticket details: switch between public replies, private notes and read-only activity. */
import { api } from './api.js';
import { $, el, date } from './utils.js';
import { appendActivity } from './activity.js';
import { refreshSlaAfterReply } from './sla.js';

const PAGE_SIZE = 100;
const REFRESH_MS = 15000;
const dialog = $('editDialog');
const list = $('commentList');
const body = $('commentBody');
const form = $('commentForm');
let current = null;
let timer = null;
let selection = null;
const modes = {
  comments: { heading: 'Conversation', visibility: 'Visible to the requester, assigned technician and administrators.', label: 'Write a reply', placeholder: 'Add information or ask a question…', send: 'Send reply', singular: 'reply', plural: 'replies' },
  notes: { heading: 'Internal notes', visibility: 'Private — visible only to administrators and the assigned technician. Never include passwords or secrets.', label: 'Write an internal note', placeholder: 'Record troubleshooting steps or technical findings…', send: 'Add internal note', singular: 'note', plural: 'notes' },
  activity: { heading: 'Activity history', visibility: 'Automatic record of ticket changes. Events cannot be edited here.', singular: 'event', plural: 'events' }
};

/** Ignore asynchronous replies from a dialog that has closed or changed tickets. */
function active(state) {
  return current === state && dialog.open;
}

/** Keep controls disabled during requests and until the API confirms access. */
function controls(state) {
  if (!active(state)) return;
  $('commentRefresh').disabled = state.busy || state.revoked;
  $('commentRefresh').textContent = state.more ? 'Load more' : 'Refresh';
  const readOnly = state.mode === 'activity';
  body.disabled = readOnly || !state.allowed;
  $('commentSend').disabled = readOnly || !state.allowed || state.busy;
  $('publicMode').disabled = state.sending;
  $('privateMode').disabled = state.sending || !selection?.canReadNotes;
  $('activityMode').disabled = state.sending;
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
  $('commentStatus').textContent = `${modes[state.mode].heading} unavailable. Refresh to retry.`;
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
    // Hide the private mode if assignment or role has changed. The public mode
    // may still be accessible (for example, to the ticket requester).
    selection.canReadNotes = false;
    $('privateMode').hidden = true;
    if (error.status === 401) {
      reset();
      window.location.replace('/login');
    }
  }
}

/** Fetch one chronological page of messages or events; the cursor prevents duplicates. */
async function readPage(state) {
  const path = `/api/tickets/${state.ticketId}/${state.mode}?after_id=${state.cursor}&limit=${PAGE_SIZE}`;
  const messages = await api(path);
  if (!active(state)) return;
  for (const message of messages) {
    if (state.mode === 'activity') appendActivity(list, message);
    else appendMessage(message);
    state.cursor = message.id;
    state.count += 1;
  }
  state.allowed = true;
  state.more = messages.length === PAGE_SIZE;
  $('commentError').hidden = true;
  $('commentError').textContent = '';
  const copy = modes[state.mode];
  $('commentStatus').textContent = state.count === 0
    ? (state.mode === 'activity'
      ? 'No activity recorded yet. History begins when activity recording is enabled.'
      : `No ${copy.plural} yet.`)
    : `${state.count} ${state.count === 1 ? copy.singular : copy.plural} loaded${state.more ? ' · More may be available' : ''}.`;
  // Do not jump the outer dialog scroll position during background refresh.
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
function clearDiscussion() {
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
  form.hidden = true;
}

/** Clear the entire selection when a ticket closes or the page is left. */
function reset() {
  clearDiscussion();
  selection = null;
  $('messageModes').hidden = true;
  $('privateMode').hidden = true;
}

/** Change destinations explicitly; never transfer a draft between modes. */
function openMode(mode) {
  if (!selection || !dialog.open || (mode === 'notes' && !selection.canReadNotes)) return;
  if (current?.sending || current?.mode === mode) return;
  if (body.value.trim() && !window.confirm('Discard your unsent message and switch sections?')) return;
  clearDiscussion();
  const copy = modes[mode];
  const state = { ticketId: selection.ticketId, mode, cursor: 0, count: 0, more: false, busy: false, sending: false, allowed: false, revoked: false };
  current = state;
  $('conversationPanel').dataset.mode = mode;
  $('conversationPanel').hidden = false;
  $('conversationHeading').textContent = copy.heading;
  $('conversationVisibility').textContent = copy.visibility;
  // Activity events are generated by the backend, not entered by users.
  form.hidden = mode === 'activity';
  if (!form.hidden) {
    $('commentLabel').textContent = copy.label;
    body.placeholder = copy.placeholder;
    $('commentSend').textContent = copy.send;
  }
  list.setAttribute('aria-label', copy.heading);
  $('publicMode').setAttribute('aria-pressed', String(mode === 'comments'));
  $('privateMode').setAttribute('aria-pressed', String(mode === 'notes'));
  $('activityMode').setAttribute('aria-pressed', String(mode === 'activity'));
  $('privateMode').hidden = !selection.canReadNotes;
  // Everyone with ticket access may switch between public replies and activity.
  $('messageModes').hidden = false;
  $('commentStatus').textContent = `Loading ${copy.heading.toLowerCase()}…`;
  // Only one mode polls at a time, and authorization is checked on every read.
  timer = setInterval(() => refresh(state), REFRESH_MS);
  refresh(state);
}

/** Start in public mode. Never fetch notes automatically for employees. */
export function openConversation(ticketId, canReadNotes = false) {
  reset();
  selection = { ticketId, canReadNotes: canReadNotes === true };
  openMode('comments');
}

$('publicMode').addEventListener('click', () => openMode('comments'));
$('privateMode').addEventListener('click', () => openMode('notes'));
$('activityMode').addEventListener('click', () => openMode('activity'));
window.addEventListener('pagehide', reset);
window.addEventListener('pageshow', event => { if (event.persisted) window.location.reload(); });

$('commentRefresh').addEventListener('click', () => { if (current) refresh(current); });
dialog.addEventListener('close', () => { if (!dialog.open) reset(); });

/** Post only the body; the server supplies author identity and creation time. */
form.addEventListener('submit', async event => {
  event.preventDefault();
  const state = current;
  if (!state || !active(state) || state.mode === 'activity' || !state.allowed || state.busy || state.revoked) return;
  const text = body.value.trim();
  if (!text || text.length > 3000) {
    $('commentError').textContent = 'Enter a message of 1 to 3000 characters.';
    $('commentError').hidden = false;
    return;
  }
  state.busy = true;
  state.sending = true;
  controls(state);
  body.readOnly = true;
  try {
    await api(`/api/tickets/${state.ticketId}/${state.mode}`, {
      method: 'POST', body: JSON.stringify({ body: text })
    });
    if (!active(state)) return;
    // Clear the draft only after confirmed success. Fetch in order rather than
    // appending the POST response, which could skip other concurrent messages.
    form.reset();
    if (state.mode === 'comments') refreshSlaAfterReply(state.ticketId);
    await readPage(state);
  } catch (error) {
    invalidate(state, error);
  } finally {
    state.busy = false;
    state.sending = false;
    if (active(state)) body.readOnly = false;
    controls(state);
  }
});
