/** Role-aware ticket workspace. The API remains the authority for every operation. */
import { api } from './api.js';
import { openConversation } from './comments.js';
import { setAuditIdentity } from './audit.js';
import { setSlaIdentity, openTicketSla, refreshSlaDashboard } from './sla.js';
import { $, label, date, el } from './utils.js';
import { initUsers, refreshAccounts, accountOptions, showError } from './users.js';

let tickets = [], selected = null, toastTimer, actor = null;

/** Display transient feedback without interpreting user-supplied text as HTML. */
function notify(text) {
  $('toast').textContent = text;
  $('toast').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $('toast').hidden = true; }, 3500);
}

/** Reflect the verified session identity; counts are scoped by the server. */
function showIdentity(user) {
  actor = user;
  setAuditIdentity(user);
  setSlaIdentity(user, openTicketFromSla);
  $('accountInfo').textContent = `${user.username} · ${user.role}`;
  $('ticketHeading').textContent = user.role === 'admin' ? 'Support tickets' : user.role === 'technician' ? 'My and assigned tickets' : 'My tickets';
  $('scopeLabel').textContent = user.role === 'admin' ? 'All requests' : 'Your accessible requests';
}

/** Determine which editing controls to show; never use this as a security check. */
function canEdit(ticket) {
  return actor.role === 'admin' || (actor.role === 'technician' && ticket.assignee_id === actor.id);
}

/** Render accessible ticket data and combined filters with safe DOM nodes. */
function render() {
  $('total').textContent = tickets.length;
  for (const [id, status] of [['open','Open'], ['progress','In progress'], ['resolved','Resolved']]) {
    $(id).textContent = tickets.filter(t => t.status === status).length;
  }
  const q = $('search').value.trim().toLowerCase();
  const status = $('filterStatus').value;
  const priority = $('filterPriority').value;
  const visible = tickets.filter(t => (!status || t.status === status) && (!priority || t.priority === priority) &&
    [label(t), t.title, t.requester, t.category, t.assignee, t.description].join(' ').toLowerCase().includes(q));
  $('count').textContent = `Showing ${visible.length} of ${tickets.length} requests`;
  $('rows').replaceChildren();
  $('empty').hidden = visible.length > 0;
  for (const ticket of visible) {
    const row = el('tr'), issue = el('td');
    issue.append(el('strong', ticket.title), el('small', `${label(ticket)} · ${ticket.category}`));
    row.append(issue, el('td', ticket.requester));
    for (const value of [ticket.priority, ticket.status]) {
      const cell = el('td');
      cell.append(el('span', value, `tag ${value.toLowerCase().replaceAll(' ', '-')}`));
      row.append(cell);
    }
    row.append(el('td', ticket.assignee || 'Unassigned'));
    const action = el('td'), button = el('button', canEdit(ticket) ? 'Manage' : 'View', 'view');
    button.type = 'button';
    button.setAttribute('aria-label', `${button.textContent} ${label(ticket)}`);
    button.addEventListener('click', () => edit(ticket));
    action.append(button);
    row.append(action);
    $('rows').append(row);
  }
}

/** Refresh tickets; clear previously rendered data if access is lost. */
async function load() {
  try {
    tickets = await api('/api/tickets');
    $('error').hidden = true;
    render();
  } catch (error) {
    tickets = [];
    if (actor) render();
    $('error').textContent = `Could not load tickets: ${error.message}`;
    $('error').hidden = false;
    $('count').textContent = 'Unable to load requests';
  }
}

/** Resolve the dashboard reference against a freshly authorized ticket list. */
async function openTicketFromSla(id) {
  const user = actor;
  await load();
  if (actor !== user || window.location.hash !== '#slaDashboard' || $('editDialog').open) return;
  const ticket = tickets.find(row => row.id === id);
  if (ticket) await edit(ticket);
  else notify('Ticket is no longer available.');
}

/** Show a read-only view, technician status editor, or administrator management form. */
async function edit(ticket) {
  selected = ticket.id;
  const admin = actor.role === 'admin', writable = canEdit(ticket);
  const form = $('editForm');
  $('editId').textContent = label(ticket);
  $('editTitle').textContent = ticket.title;
  $('editMeta').textContent = `${ticket.requester} · ${ticket.category} · Created ${date(ticket.created_at)}`;
  $('editDesc').textContent = ticket.description;
  form.elements.status.value = ticket.status;
  form.elements.priority.value = ticket.priority;
  form.elements.category.value = ticket.category;
  $('editCategoryField').hidden = !admin;
  form.elements.category.disabled = !admin;
  form.elements.status.disabled = !writable;
  form.elements.priority.disabled = !admin;
  $('saveTicket').hidden = !writable;
  $('editOwnerField').hidden = !admin;
  $('editAssigneeField').hidden = !admin;
  form.elements.requester_id.disabled = true;
  form.elements.assignee_id.disabled = true;
  $('assignmentNote').textContent = `Current assignment: ${ticket.assignee || 'Unassigned'}`;
  form.querySelector('.formerror').textContent = '';
  if (admin) {
    try {
      await refreshAccounts();
      accountOptions(form.elements.requester_id, `Keep current requester (${ticket.requester})`);
      accountOptions(form.elements.assignee_id, 'Keep current assignment', true);
      const clear = el('option', 'Unassign technician');
      clear.value = 'unassign';
      form.elements.assignee_id.append(clear);
      form.elements.requester_id.disabled = false;
      form.elements.assignee_id.disabled = false;
    } catch (error) {
      form.querySelector('.formerror').textContent = `Account selectors unavailable: ${error.message}`;
    }
  }
  $('editDialog').showModal();
  // Only staff with ticket-edit permissions see the private notes mode.
  // The server independently verifies note access on every request.
  openConversation(ticket.id, writable);
  openTicketSla(ticket.id);
}

/** Open a new request; only administrators may select another verified requester. */
$('new').addEventListener('click', async () => {
  const form = $('createForm');
  form.reset();
  form.querySelector('.formerror').textContent = '';
  const admin = actor.role === 'admin';
  // Disabled controls are omitted from FormData, not merely visually hidden.
  $('createTriageFields').hidden = !admin;
  $('createTriageNote').hidden = admin;
  form.elements.category.disabled = !admin;
  form.elements.priority.disabled = !admin;
  $('createOwnerField').hidden = !admin;
  form.elements.requester_id.disabled = true;
  if (admin) {
    try {
      await refreshAccounts();
      accountOptions(form.elements.requester_id, 'My account');
      form.elements.requester_id.disabled = false;
    } catch (error) { form.querySelector('.formerror').textContent = error.message; }
  }
  $('createDialog').showModal();
});

// Common dialog and search controls.
for (const button of document.querySelectorAll('.close')) button.addEventListener('click', () => button.closest('dialog').close());
for (const id of ['search', 'filterStatus', 'filterPriority']) $(id).addEventListener(id === 'search' ? 'input' : 'change', () => { if (actor) render(); });
$('refresh').addEventListener('click', () => { if (actor) load(); });

/** Submit only enabled fields; preserve existing legacy associations unless explicitly changed. */
function bindForm(id, dialog, save, message) {
  const form = $(id);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const button = form.querySelector('[type=submit]');
    const error = form.querySelector('.formerror');
    button.disabled = true;
    error.textContent = '';
    try {
      const data = Object.fromEntries(new FormData(form));
      for (const key of ['requester_id', 'assignee_id']) {
        if (data[key] === '') delete data[key];
        else if (key in data) data[key] = data[key] === 'unassign' ? null : Number(data[key]);
      }
      await save(data);
      $(dialog).close();
      notify(message);
      await load();
      refreshSlaDashboard();
    } catch (err) { error.textContent = err.message; }
    finally { button.disabled = false; }
  });
}
bindForm('createForm', 'createDialog', data => api('/api/tickets', {method:'POST', body:JSON.stringify(data)}), 'Ticket created');
bindForm('editForm', 'editDialog', data => api(`/api/tickets/${selected}`, {method:'PATCH', body:JSON.stringify(data)}), 'Ticket updated');

/** Fail closed until the current session has been confirmed by the server. */
async function init() {
  try {
    const { user } = await api('/api/auth/me');
    showIdentity(user);
    $('new').disabled = false;
    if (user.role === 'admin') {
      initUsers(user, notify, showIdentity);
      try { await refreshAccounts(); } catch (error) { showError(error); }
    }
    await load();
  } catch (error) {
    $('accountInfo').textContent = 'Session unavailable';
    $('error').textContent = 'Unable to verify session. Sign out and sign in again.';
    $('error').hidden = false;
  }
}
init();
