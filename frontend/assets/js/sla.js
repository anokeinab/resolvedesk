/** Role-scoped SLA dashboard, administrator policy editor and ticket milestone cards. */
import { api } from './api.js';
import { $, date, el, label } from './utils.js';
import { appendMilestone, matches, statistics } from './sla-format.js';

const HASH = '#slaDashboard';
const PAGE_SIZE = 25;
const PRIORITIES = ['Urgent', 'High', 'Medium', 'Low'];
const nav = $('slaNav'), panel = $('slaDashboard'), dialog = $('editDialog');
let identity = null, dashboard = null, ticket = null, openTicketCallback = null;
const staff = user => ['admin', 'technician'].includes(user?.role);
const accessDenied = error => [401, 403].includes(error.status);

/** Bind responses to the current identity; a valid but different cookie is not this workspace. */
async function verifyIdentity(state, signal) {
  const {user} = await api('/api/auth/me', {signal, cache: 'no-store'});
  if (user.id !== state.user.id || user.role !== state.user.role) {
    const error = new Error('Session identity changed');
    error.status = 403;
    throw error;
  }
}

function clearMetrics() {
  for (const id of ['slaTracked', 'slaOverdue', 'slaResponseRate', 'slaResolutionRate']) $(id).textContent = '—';
  $('slaUntracked').textContent = 'Awaiting SLA start';
  $('slaResponseSample').textContent = 'Completed or missed targets';
  $('slaResolutionSample').textContent = 'Completed targets';
}

function dashboardControls(state, busy = false) {
  if (dashboard !== state) return;
  $('slaRefresh').disabled = busy;
  $('slaTableWrap').setAttribute('aria-busy', String(busy));
  $('slaPrevious').disabled = busy || state.page <= 0;
  $('slaNext').disabled = busy || (state.page + 1) * PAGE_SIZE >= state.visibleCount;
}

/** Clear all rendered data and cancel in-flight requests on navigation or identity changes. */
function leaveDashboard() {
  if (dashboard) {
    dashboard.request?.abort();
    dashboard.policyRequest?.abort();
    for (const request of dashboard.policyWrites) request.abort();
    clearInterval(dashboard.timer);
  }
  dashboard = null;
  panel.hidden = true;
  nav.removeAttribute('aria-current');
  $('slaRows').replaceChildren();
  $('slaPolicyRows').replaceChildren();
  $('slaPolicies').hidden = true;
  $('slaConfigure').hidden = true;
  $('slaCount').textContent = '';
  $('slaPage').textContent = 'Page 1';
  for (const id of ['slaError', 'slaPolicyError']) { $(id).textContent = ''; $(id).hidden = true; }
  $('slaEmpty').hidden = true;
  $('slaRefresh').disabled = false;
  $('slaPolicyRefresh').disabled = false;
  $('slaPrevious').disabled = true;
  $('slaNext').disabled = true;
  $('slaTableWrap').setAttribute('aria-busy', 'false');
  clearMetrics();
}

function leaveTicket() {
  if (ticket) {
    ticket.request?.abort();
    clearInterval(ticket.timer);
  }
  ticket = null;
  $('ticketSla').hidden = true;
  $('ticketSlaTargets').replaceChildren();
  $('ticketSlaMeta').textContent = '';
  $('ticketSlaError').textContent = '';
  $('ticketSlaError').hidden = true;
  $('ticketSlaRefresh').disabled = false;
}

/** Stop both SLA polling loops before reloading a revoked workspace. */
function revoke(status) {
  identity = null;
  nav.hidden = true;
  leaveDashboard();
  leaveTicket();
  if (dialog.open) dialog.close();
  window.location.replace(status === 401 ? '/login' : '/');
}

function renderMetrics(rows) {
  const stats = statistics(rows);
  $('slaTracked').textContent = stats.tracked;
  $('slaUntracked').textContent = stats.untracked + ' without an active SLA';
  $('slaOverdue').textContent = stats.overdue;
  $('slaResponseRate').textContent = stats.response.rate;
  $('slaResolutionRate').textContent = stats.resolution.rate;
  $('slaResponseSample').textContent = stats.response.met + ' of ' + stats.response.completed + ' completed or missed';
  $('slaResolutionSample').textContent = stats.resolution.met + ' of ' + stats.resolution.completed + ' completed';
}

/** Show one local page while statistics cover all retrieved, authorized tickets. */
function renderDashboard(state) {
  if (dashboard !== state) return;
  const filtered = state.rows.filter(row => matches(row, $('slaFilter').value));
  state.visibleCount = filtered.length;
  state.page = Math.min(state.page, Math.max(0, Math.ceil(filtered.length / PAGE_SIZE) - 1));
  const page = filtered.slice(state.page * PAGE_SIZE, (state.page + 1) * PAGE_SIZE);
  const fragment = document.createDocumentFragment();
  for (const record of page) {
    const ref = label({id: record.ticket_id});
    const row = el('tr');
    const issue = el('td');
    issue.append(el('strong', ref), el('small', record.ticket_status));
    const policy = el('td');
    if (record.tracking_status === 'tracked') {
      policy.append(el('span', record.policy_priority, 'tag ' + record.policy_priority.toLowerCase()));
      if (record.ticket_priority !== record.policy_priority) policy.append(el('small', 'Current priority: ' + record.ticket_priority));
    } else {
      policy.append(el('span', record.tracking_status === 'pending_triage' ? 'Pending triage' : 'Not tracked', 'sla-badge'));
      if (record.tracking_status === 'not_tracked') policy.append(el('small', record.ticket_priority));
    }
    const response = el('td', undefined, 'sla-milestone');
    const resolution = el('td', undefined, 'sla-milestone');
    appendMilestone(response, record, 'response');
    appendMilestone(resolution, record, 'resolution');
    const action = el('td'), button = el('button', 'Open', 'view');
    button.type = 'button';
    button.setAttribute('aria-label', 'Open ' + ref);
    button.addEventListener('click', () => {
      if (dashboard === state && openTicketCallback) openTicketCallback(record.ticket_id);
    });
    action.append(button);
    row.append(issue, policy, response, resolution, action);
    fragment.append(row);
  }
  $('slaRows').replaceChildren(fragment);
  $('slaEmpty').hidden = !state.loaded || page.length !== 0;
  $('slaCount').textContent = state.loaded
    ? `${filtered.length} of ${state.rows.length} accessible tickets · Local deadlines` : '';
  $('slaPage').textContent = 'Page ' + (state.page + 1) + ' of ' + Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  dashboardControls(state, Boolean(state.request));
}

/** Walk the API cursor rather than silently calculating rates from a truncated page. */
async function getAllSummaries(state, request) {
  const rows = [];
  let before = null;
  for (;;) {
    const params = new URLSearchParams({limit: '100'});
    if (before != null) params.set('before_id', String(before));
    const page = await api('/api/sla/tickets?' + params, {signal: request.signal, cache: 'no-store'});
    if (dashboard !== state || state.request !== request) return null;
    if (!Array.isArray(page) || page.length > 100) throw new Error('Invalid SLA page');
    // Strict descending cursors also prevent duplicates and infinite loops.
    for (const row of page) {
      if (!Number.isSafeInteger(row.ticket_id) || row.ticket_id <= 0 || (before != null && row.ticket_id >= before)) {
        throw new Error('Invalid SLA cursor');
      }
      rows.push(row);
      before = row.ticket_id;
    }
    if (page.length < 100) return rows;
  }
}

async function loadDashboard(state, force = false) {
  if (dashboard !== state || (state.request && !force)) return;
  state.request?.abort();
  const request = new AbortController();
  state.request = request;
  $('slaError').hidden = true;
  $('slaCount').textContent = 'Refreshing SLA information…';
  dashboardControls(state, true);
  try {
    await verifyIdentity(state, request.signal);
    if (dashboard !== state || state.request !== request) return;
    const rows = await getAllSummaries(state, request);
    if (rows === null || dashboard !== state || state.request !== request) return;
    state.rows = rows;
    state.loaded = true;
    renderMetrics(rows);
    renderDashboard(state);
  } catch (error) {
    if (dashboard !== state || state.request !== request) return;
    if (accessDenied(error)) revoke(error.status);
    else {
      state.rows = [];
      state.loaded = false;
      state.page = 0;
      clearMetrics();
      renderDashboard(state);
      $('slaError').textContent = 'SLA information unavailable. Select Refresh to retry.';
      $('slaError').hidden = false;
    }
  } finally {
    if (dashboard === state && state.request === request) {
      state.request = null;
      dashboardControls(state);
    }
  }
}

/** One independent form per priority prevents accidental multi-policy updates. */
function policyCard(state, policy) {
  const form = el('form', undefined, 'sla-policy-card');
  const heading = el('h3', policy.priority);
  const fields = el('div', undefined, 'formrow');
  const inputs = {};
  for (const [key, title] of [['response_minutes', 'First response (minutes)'], ['resolution_minutes', 'Resolution (minutes)']]) {
    const field = el('label', title);
    const input = el('input');
    input.type = 'number';
    input.min = '1';
    input.max = '525600';
    input.step = '1';
    input.required = true;
    input.name = key;
    input.value = String(policy[key]);
    field.append(input);
    fields.append(field);
    inputs[key] = input;
  }
  const last = el('p', policy.updated_at ? 'Updated: ' + date(policy.updated_at) : 'Default policy', 'meta');
  const error = el('p', '', 'formerror');
  error.setAttribute('role', 'alert');
  const actions = el('div', undefined, 'actions');
  const status = el('p', '', 'meta');
  status.setAttribute('role', 'status');
  const save = el('button', 'Save ' + policy.priority, 'primary');
  save.type = 'submit';
  actions.append(status, save);
  form.append(heading, fields, last, error, actions);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (dashboard !== state || identity?.role !== 'admin' || save.disabled) return;
    error.textContent = status.textContent = '';
    const data = Object.fromEntries(Object.entries(inputs).map(([key, input]) => [key, input.valueAsNumber]));
    if (!Object.values(data).every(value => Number.isInteger(value) && value >= 1 && value <= 525600) ||
        data.resolution_minutes < data.response_minutes) {
      error.textContent = 'Use whole minutes from 1 to 525600; resolution must be at least the response target.';
      return;
    }
    const request = new AbortController();
    state.policyWrites.add(request);
    save.disabled = true;
    Object.values(inputs).forEach(input => input.disabled = true);
    $('slaPolicyRefresh').disabled = true;
    try {
      await verifyIdentity(state, request.signal);
      if (dashboard !== state || !state.policyWrites.has(request)) return;
      const result = await api('/api/sla/policies/' + encodeURIComponent(policy.priority), {
        method: 'PUT', body: JSON.stringify(data), signal: request.signal
      });
      if (dashboard !== state || !state.policyWrites.has(request)) return;
      for (const key of Object.keys(inputs)) inputs[key].value = String(result[key]);
      last.textContent = 'Updated: ' + date(result.updated_at);
      status.textContent = 'Saved for future commitments.';
    } catch (err) {
      if (dashboard !== state || !state.policyWrites.has(request)) return;
      if (accessDenied(err)) revoke(err.status);
      else error.textContent = 'Unable to save policy. Check the values or retry.';
    } finally {
      state.policyWrites.delete(request);
      if (dashboard === state) {
        save.disabled = false;
        Object.values(inputs).forEach(input => input.disabled = false);
        $('slaPolicyRefresh').disabled = Boolean(state.policyRequest || state.policyWrites.size);
      }
    }
  });
  return form;
}

/** Policy forms never refresh on a timer, so editing cannot destroy unsaved values. */
async function loadPolicies(state) {
  if (dashboard !== state || state.user.role !== 'admin' || state.policyWrites.size) return;
  state.policyRequest?.abort();
  const request = new AbortController();
  state.policyRequest = request;
  $('slaPolicyRefresh').disabled = true;
  $('slaPolicyRows').replaceChildren();
  $('slaPolicyError').hidden = true;
  try {
    await verifyIdentity(state, request.signal);
    if (dashboard !== state || state.policyRequest !== request) return;
    const rows = await api('/api/sla/policies', {signal: request.signal, cache: 'no-store'});
    if (dashboard !== state || state.policyRequest !== request) return;
    const forms = PRIORITIES.map(priority => {
      const policy = rows.find(row => row.priority === priority);
      if (!policy) throw new Error('Missing policy');
      return policyCard(state, policy);
    });
    $('slaPolicyRows').replaceChildren(...forms);
  } catch (error) {
    if (dashboard !== state || state.policyRequest !== request) return;
    if (accessDenied(error)) revoke(error.status);
    else {
      $('slaPolicyError').textContent = 'Policies unavailable. Select Reload policies to retry.';
      $('slaPolicyError').hidden = false;
    }
  } finally {
    if (dashboard === state && state.policyRequest === request) {
      state.policyRequest = null;
      $('slaPolicyRefresh').disabled = Boolean(state.policyWrites.size);
    }
  }
}

function enterDashboard() {
  if (!staff(identity) || dashboard) return;
  const state = {user: identity, request: null, policyRequest: null, policyWrites: new Set(),
    rows: [], loaded: false, page: 0, visibleCount: 0, timer: null};
  dashboard = state;
  panel.hidden = false;
  nav.setAttribute('aria-current', 'location');
  $('slaFilter').value = '';
  $('slaScope').textContent = identity.role === 'admin' ? 'All accessible tickets · 24/7 elapsed time · Refreshes every 30 seconds' : 'Your own and assigned tickets · 24/7 elapsed time · Refreshes every 30 seconds';
  $('slaPolicies').hidden = identity.role !== 'admin';
  $('slaConfigure').hidden = identity.role !== 'admin';
  loadDashboard(state);
  if (identity.role === 'admin') loadPolicies(state);
  panel.scrollIntoView?.({block: 'start'});
  // Don't poll hidden tabs or compete with the ticket dialog's own refresh.
  state.timer = setInterval(() => { if (!document.hidden && !dialog.open) loadDashboard(state); }, 30000);
}

function syncHash() {
  if (window.location.hash === HASH && staff(identity)) enterDashboard();
  else if (dashboard) leaveDashboard();
}

/** Called only with the verified identity obtained by the main app. */
export function setSlaIdentity(user, onOpenTicket = null) {
  if (identity?.id !== user?.id || identity?.role !== user?.role) {
    leaveDashboard();
    leaveTicket();
  }
  identity = user;
  openTicketCallback = onOpenTicket;
  nav.hidden = !staff(identity);
  syncHash();
}

export function refreshSlaDashboard() {
  if (dashboard) loadDashboard(dashboard, true);
}

/** Display the snapshot policy even if the ticket has since been reprioritized. */
function renderTicket(row) {
  const meta = $('ticketSlaMeta');
  if (row.tracking_status === 'tracked') {
    meta.textContent = row.policy_priority + ' policy · Started ' + date(row.started_at) +
      (row.ticket_priority !== row.policy_priority ? ' · Original commitment retained' : '');
  } else if (row.tracking_status === 'pending_triage') {
    meta.textContent = 'Pending triage. Targets start when the ticket receives a priority.';
  } else {
    meta.textContent = 'No SLA commitment recorded. Historical tickets are not backdated.';
  }
  const cards = [];
  for (const [kind, name] of [['response', 'First response'], ['resolution', 'Resolution']]) {
    const card = el('article', undefined, 'sla-target');
    card.append(el('h4', name));
    appendMilestone(card, row, kind, true);
    cards.push(card);
  }
  $('ticketSlaTargets').replaceChildren(...cards);
}

async function loadTicket(state, force = false) {
  if (ticket !== state || !dialog.open || (state.request && !force)) return;
  state.request?.abort();
  const request = new AbortController();
  state.request = request;
  $('ticketSlaRefresh').disabled = true;
  $('ticketSlaError').hidden = true;
  try {
    await verifyIdentity(state, request.signal);
    if (ticket !== state || state.request !== request || !dialog.open) return;
    const row = await api('/api/tickets/' + state.id + '/sla', {signal: request.signal, cache: 'no-store'});
    if (ticket !== state || state.request !== request || !dialog.open) return;
    renderTicket(row);
  } catch (error) {
    if (ticket !== state || state.request !== request || !dialog.open) return;
    if (accessDenied(error) || error.status === 404) revoke(error.status);
    else {
      $('ticketSlaTargets').replaceChildren();
      $('ticketSlaMeta').textContent = '';
      $('ticketSlaError').textContent = 'SLA information unavailable. Select Refresh to retry.';
      $('ticketSlaError').hidden = false;
    }
  } finally {
    if (ticket === state && state.request === request) {
      state.request = null;
      $('ticketSlaRefresh').disabled = false;
    }
  }
}

/** Everyone authorized to read the ticket may see its own read-only commitment. */
export function openTicketSla(id) {
  leaveTicket();
  if (!identity || !dialog.open) return;
  const state = {id, user: identity, request: null, timer: null};
  ticket = state;
  $('ticketSla').hidden = false;
  $('ticketSlaMeta').textContent = 'Loading SLA information…';
  loadTicket(state);
  state.timer = setInterval(() => { if (!document.hidden) loadTicket(state); }, 15000);
}

/** A new public reply can immediately satisfy the first-response milestone. */
export function refreshSlaAfterReply(id) {
  if (ticket?.id === id) loadTicket(ticket, true);
  refreshSlaDashboard();
}

nav.addEventListener('click', event => {
  event.preventDefault();
  if (!staff(identity)) return;
  if (window.location.hash !== HASH) window.location.hash = HASH;
  enterDashboard();
});
window.addEventListener('hashchange', syncHash);
$('slaRefresh').addEventListener('click', refreshSlaDashboard);
$('slaConfigure').addEventListener('click', () => { if (dashboard?.user.role === 'admin') $('slaPolicies').scrollIntoView?.({block: 'start'}); });
$('slaPolicyRefresh').addEventListener('click', () => { if (dashboard) loadPolicies(dashboard); });
$('slaFilter').addEventListener('change', () => {
  if (!dashboard) return;
  dashboard.page = 0;
  renderDashboard(dashboard);
});
$('slaPrevious').addEventListener('click', () => { if (dashboard && dashboard.page > 0) { dashboard.page--; renderDashboard(dashboard); } });
$('slaNext').addEventListener('click', () => {
  if (dashboard && (dashboard.page + 1) * PAGE_SIZE < dashboard.visibleCount) {
    dashboard.page++;
    renderDashboard(dashboard);
  }
});
$('ticketSlaRefresh').addEventListener('click', () => { if (ticket) loadTicket(ticket, true); });
dialog.addEventListener('close', () => {
  if (!dialog.open) leaveTicket();
});
document.addEventListener('visibilitychange', () => {
  if (document.hidden) return;
  if (ticket && dialog.open) loadTicket(ticket);
  else if (dashboard) loadDashboard(dashboard);
});
window.addEventListener('pagehide', () => { leaveDashboard(); leaveTicket(); });
$('logoutButton').addEventListener('click', () => {
  identity = null;
  nav.hidden = true;
  leaveDashboard();
  leaveTicket();
}, {capture: true});
