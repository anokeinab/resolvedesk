/** Render server-generated activity events as a chronological, read-only timeline. */
import { el, date } from './utils.js';

const roles = { admin: 'Administrator', technician: 'Technician', employee: 'Employee' };
const labels = {
  created: 'Ticket created',
  status_changed: 'Status changed',
  category_changed: 'Category changed',
  priority_changed: 'Priority changed',
  assignee_changed: 'Technician assignment changed',
  requester_changed: 'Requester changed',
};

/** Give important workflow transitions meaningful labels without changing the API. */
function eventTitle(event) {
  if (event.event_type === 'status_changed') {
    if (event.new_value === 'Resolved') return 'Ticket resolved';
    if (event.old_value === 'Resolved') return 'Ticket reopened';
  }
  if (event.event_type === 'assignee_changed') {
    if (!event.new_value && event.new_user_id == null) return 'Technician unassigned';
    if (!event.old_value && event.old_user_id == null) return 'Technician assigned';
    if (event.old_user_id !== event.new_user_id) return 'Technician reassigned';
  }
  return Object.hasOwn(labels, event.event_type) ? labels[event.event_type] : 'Ticket updated';
}

/** Format verified snapshots, including two different accounts with identical names. */
function displayValue(event, side) {
  const value = event[side + '_value'];
  const id = event[side + '_user_id'];
  if (value == null || value === '') {
    return event.event_type === 'assignee_changed' ? 'Unassigned' : 'Not set';
  }
  // Account IDs are needed only to distinguish matching names, never to infer access.
  if (id != null && event.old_value === event.new_value && event.old_user_id !== event.new_user_id) {
    return `${value} (account #${id})`;
  }
  return value;
}

/** Append safe text nodes; event details may contain user-provided display names. */
export function appendActivity(list, event) {
  const entry = el('article', undefined, 'activity-entry');
  const heading = el('h4', eventTitle(event), 'activity-title');
  const meta = el('div', undefined, 'activity-meta');
  const timestamp = el('time', date(event.created_at));
  timestamp.dateTime = event.created_at;
  meta.append(el('span', event.actor_name), el('span', roles[event.actor_role] || 'User'), timestamp);
  entry.append(heading);

  // The API redacts requester-transfer values for non-admin readers. Never
  // display a misleading transition when both snapshots have been redacted.
  if (event.event_type !== 'created' &&
      !(event.old_value == null && event.new_value == null &&
        event.old_user_id == null && event.new_user_id == null)) {
    const values = el('div', undefined, 'activity-change');
    const arrow = el('span', '→', 'activity-arrow');
    arrow.setAttribute('aria-label', 'changed to');
    values.append(el('span', displayValue(event, 'old'), 'activity-value'),
      arrow, el('span', displayValue(event, 'new'), 'activity-value activity-new'));
    entry.append(values);
  }
  entry.append(meta);
  list.append(entry);
}
