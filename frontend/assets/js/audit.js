/** Administrator-only security audit view backed by cursor-based API pagination. */
import { api } from './api.js';
import { $, el, date } from './utils.js';

const EVENT_LABELS = {
  login_succeeded: 'Successful login',
  login_failed: 'Failed login',
  login_throttled: 'Login throttled',
  logout: 'Logout',
  session_rotated: 'Session rotated',
  sessions_revoked: 'Sessions revoked',
  user_created: 'Account created',
  user_updated: 'Account updated',
  role_changed: 'Role changed',
  account_deactivated: 'Account deactivated',
  account_reactivated: 'Account reactivated',
  access_denied: 'Access denied',
  csrf_rejected: 'Untrusted request rejected',
};

const ROLE_LABELS = { admin: 'Administrator', technician: 'Technician', employee: 'Employee' };
const HASH = '#securityAudit';
const CHECK_MS = 30000;
const panel = $('securityAudit');
const nav = $('auditNav');
const filter = $('auditEventType');
const pageSize = $('auditPageSize');
let adminId = null;
let active = false;
let pageRequest = null;
let sessionRequest = null;
let checkTimer = null;
let cursorStack = [null];
let olderCursor = null;

// Options come from the explicit API event enum, not free-text search.
for (const [value, label] of Object.entries(EVENT_LABELS)) {
  const option = el('option', label);
  option.value = value;
  filter.append(option);
}

/** Use safe text nodes and the historical actor role from the event snapshot. */
function renderEvent(event) {
  const row = el('tr');
  const eventCell = el('td');
  eventCell.append(el('strong', Object.hasOwn(EVENT_LABELS, event.event_type)
    ? EVENT_LABELS[event.event_type] : 'Security event'), el('small', event.detail));
  const outcome = el('td');
  const success = event.outcome === 'success';
  outcome.append(el('span', success ? 'Success' : 'Denied', 'audit-outcome ' + (success ? 'audit-success' : 'audit-denied')),
    el('small', 'HTTP ' + event.status_code));
  const actor = el('td');
  actor.append(el('span', event.actor_id == null ? 'Unauthenticated' : 'Account #' + event.actor_id));
  if (event.actor_role) actor.append(el('small', Object.hasOwn(ROLE_LABELS, event.actor_role)
    ? ROLE_LABELS[event.actor_role] : 'Unknown role'));
  const target = el('td', event.target_user_id == null ? '—' : 'Account #' + event.target_user_id);
  const operation = el('td');
  operation.append(el('strong', event.method), el('small', event.route, 'audit-route'));
  const time = el('time', date(event.created_at));
  time.dateTime = event.created_at;
  const when = el('td');
  when.append(time);
  row.append(eventCell, outcome, actor, target, el('td', event.source_ip || '—'), operation, when);
  return row;
}

/** Disable pagination while loading and expose an accessible busy state. */
function controls(busy = false) {
  $('auditRefresh').disabled = busy;
  $('auditNewer').disabled = busy || cursorStack.length === 1;
  $('auditOlder').disabled = busy || olderCursor == null;
  $('auditTableWrap').setAttribute('aria-busy', String(busy));
}

/** Remove all security records and page cursors from the visible workspace. */
function clearRecords() {
  $('auditRows').replaceChildren();
  $('auditEmpty').hidden = true;
  $('auditError').hidden = true;
  $('auditError').textContent = '';
  $('auditCount').textContent = '';
  $('auditPage').textContent = 'Page 1';
  cursorStack = [null];
  olderCursor = null;
  controls();
}

/** Abort outstanding work and discard cached data when leaving the section. */
function leave() {
  active = false;
  pageRequest?.abort();
  sessionRequest?.abort();
  pageRequest = null;
  sessionRequest = null;
  clearInterval(checkTimer);
  checkTimer = null;
  clearRecords();
  panel.hidden = true;
  nav.removeAttribute('aria-current');
}

/** Stop all requests before reloading or redirecting after access is revoked. */
function revoke(status) {
  adminId = null;
  nav.hidden = true;
  leave();
  window.location.replace(status === 401 ? '/login' : '/');
}

/** Fail closed on network errors too; a manual refresh can retry. */
function unavailable(message) {
  pageRequest?.abort();
  pageRequest = null;
  clearRecords();
  $('auditError').textContent = message;
  $('auditError').hidden = false;
  $('auditCount').textContent = 'Security events unavailable.';
}

/** Read a newest-first page, requesting one extra row to determine if older records exist. */
async function loadPage(stack = [null]) {
  if (!active || adminId == null) return;
  pageRequest?.abort();
  const request = new AbortController();
  pageRequest = request;
  clearRecords();
  controls(true);
  $('auditCount').textContent = 'Loading security events…';
  const size = pageSize.value === '50' ? 50 : 25;
  const params = new URLSearchParams({limit: String(size + 1)});
  const before = stack.at(-1);
  if (before != null) params.set('before_id', String(before));
  if (Object.hasOwn(EVENT_LABELS, filter.value)) params.set('event_type', filter.value);
  try {
    const result = await api('/api/audit-logs?' + params, {signal: request.signal, cache: 'no-store'});
    // Even an aborted request may resolve; never populate an old filter or session.
    if (pageRequest !== request || !active || adminId == null) return;
    const page = result.slice(0, size);
    const rows = document.createDocumentFragment();
    for (const event of page) rows.append(renderEvent(event));
    $('auditRows').replaceChildren(rows);
    cursorStack = stack;
    olderCursor = result.length > size ? page.at(-1).id : null;
    $('auditCount').textContent = page.length
      ? `${page.length} event${page.length === 1 ? '' : 's'} on this page · Newest first`
      : '0 events';
    $('auditPage').textContent = 'Page ' + stack.length;
    $('auditEmpty').hidden = page.length !== 0;
  } catch (error) {
    if (pageRequest !== request || !active) return;
    if ([401, 403].includes(error.status)) revoke(error.status);
    else unavailable('Unable to load security events. Select Refresh to retry.');
  } finally {
    if (pageRequest === request) {
      pageRequest = null;
      controls();
    }
  }
}

/** Verify ongoing access without automatically jumping back to the newest page. */
async function verifySession() {
  if (!active || adminId == null || document.hidden || sessionRequest) return;
  const request = new AbortController();
  sessionRequest = request;
  try {
    const { user } = await api('/api/auth/me', {signal: request.signal, cache: 'no-store'});
    if (sessionRequest !== request || !active) return;
    if (user.role !== 'admin' || user.id !== adminId) revoke(403);
  } catch (error) {
    if (sessionRequest !== request || !active) return;
    if ([401, 403].includes(error.status)) revoke(error.status);
    else unavailable('Unable to verify the session. Select Refresh to retry.');
  } finally {
    if (sessionRequest === request) sessionRequest = null;
  }
}

/** Load audit data lazily; only the active section checks its session. */
function enter() {
  if (adminId == null || active) return;
  active = true;
  panel.hidden = false;
  nav.setAttribute('aria-current', 'location');
  filter.value = '';
  pageSize.value = '25';
  loadPage();
  panel.scrollIntoView?.({block: 'start'});
  checkTimer = setInterval(verifySession, CHECK_MS);
}

function syncHash() {
  if (window.location.hash === HASH && adminId != null) enter();
  else if (active) leave();
}

/** Called only after the workspace receives a verified identity from the server. */
export function setAuditIdentity(user) {
  const nextId = user?.role === 'admin' ? user.id : null;
  if (adminId !== nextId) leave();
  adminId = nextId;
  nav.hidden = adminId == null;
  syncHash();
}

nav.addEventListener('click', event => {
  event.preventDefault();
  if (adminId == null) return;
  if (window.location.hash !== HASH) window.location.hash = HASH;
  enter();
});
window.addEventListener('hashchange', syncHash);
filter.addEventListener('change', () => loadPage());
pageSize.addEventListener('change', () => loadPage());
$('auditRefresh').addEventListener('click', () => loadPage());
$('auditNewer').addEventListener('click', () => {
  if (!pageRequest && cursorStack.length > 1) loadPage(cursorStack.slice(0, -1));
});
$('auditOlder').addEventListener('click', () => {
  if (!pageRequest && olderCursor != null) loadPage([...cursorStack, olderCursor]);
});
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) verifySession();
});
window.addEventListener('pagehide', leave);
// Clear sensitive data immediately on sign-out, even before the logout API returns.
$('logoutButton').addEventListener('click', () => {
  // Block reopening until a new verified page load, even if logout is slow.
  adminId = null;
  nav.hidden = true;
  leave();
}, {capture: true});
