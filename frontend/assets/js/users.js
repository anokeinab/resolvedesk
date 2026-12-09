/** Administrator account management and verified account selectors. */
import { api } from './api.js';
import { $, el } from './utils.js';

let accounts = [];
let editing = null;
let actor = null;
let onChange;
let notify;

/** Build options from server-provided IDs; display names are never authorization inputs. */
export function accountOptions(select, placeholder, techniciansOnly = false) {
  const first = el('option', placeholder);
  first.value = '';
  select.replaceChildren(first);
  for (const account of accounts) {
    if (!account.is_active || (techniciansOnly && account.role !== 'technician')) continue;
    const option = el('option', `${account.full_name} (@${account.username})`);
    option.value = String(account.id);
    select.append(option);
  }
}

/** Fetch accounts afresh so deactivated users are not offered for assignment. */
export async function refreshAccounts() {
  accounts = await api('/api/users');
  $('userRows').replaceChildren();
  $('userCount').textContent = `${accounts.length} registered accounts`;
  for (const account of accounts) {
    const row = el('tr');
    const identity = el('td');
    identity.append(el('strong', account.full_name), el('small', `@${account.username}`));
    const action = el('td');
    const button = el('button', 'Edit', 'view');
    button.type = 'button';
    button.setAttribute('aria-label', `Edit ${account.username}`);
    button.addEventListener('click', () => openUser(account));
    action.append(button);
    row.append(identity, el('td', account.email), el('td', account.role), el('td', account.is_active ? 'Active' : 'Inactive'), action);
    $('userRows').append(row);
  }
  $('usersError').hidden = true;
}

/** Populate an account dialog; the current administrator cannot disable their own access. */
function openUser(account = null) {
  editing = account;
  const form = $('userForm');
  form.reset();
  form.querySelector('.formerror').textContent = '';
  $('userDialogTitle').textContent = account ? 'Edit user' : 'New user';
  $('userPasswordField').hidden = Boolean(account);
  form.elements.password.disabled = Boolean(account);
  form.elements.password.required = !account;
  $('userActiveField').hidden = !account;
  form.elements.is_active.disabled = !account || account.id === actor.id;
  form.elements.role.disabled = Boolean(account && account.id === actor.id);
  if (account) {
    for (const field of ['username', 'full_name', 'email', 'role']) form.elements[field].value = account[field];
    form.elements.is_active.value = String(account.is_active);
  }
  $('userDialog').showModal();
}

/** Enable the administration panel only after a successful admin identity check. */
export function initUsers(user, notifyCallback, changeCallback) {
  actor = user;
  notify = notifyCallback;
  onChange = changeCallback;
  $('users').hidden = false;
  $('usersNav').hidden = false;
  $('newUser').addEventListener('click', () => openUser());
  $('refreshUsers').addEventListener('click', async () => {
    try { await refreshAccounts(); } catch (error) { showError(error); }
  });
  $('userDialog').addEventListener('close', () => { $('userForm').elements.password.value = ''; });
  $('userForm').addEventListener('submit', saveUser);
}

/** Report API errors without inserting HTML or echoing credentials. */
export function showError(error) {
  $('usersError').textContent = error.message;
  $('usersError').hidden = false;
}

/** POST or PATCH validated fields; omit disabled fields and convert booleans to JSON. */
async function saveUser(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const error = form.querySelector('.formerror');
  const button = form.querySelector('[type=submit]');
  const data = Object.fromEntries(new FormData(form));
  if ('is_active' in data) data.is_active = data.is_active === 'true';
  button.disabled = true;
  error.textContent = '';
  try {
    const account = await api(editing ? `/api/users/${editing.id}` : '/api/users', {
      method: editing ? 'PATCH' : 'POST', body: JSON.stringify(data),
    });
    $('userDialog').close();
    notify(editing ? 'Account updated' : 'Account created');
    if (account.id === actor.id) onChange(account);
    try { await refreshAccounts(); } catch (err) { showError(err); }
  } catch (err) {
    error.textContent = err.message;
  } finally {
    form.elements.password.value = '';
    button.disabled = false;
  }
}
