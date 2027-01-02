/** SLA display helpers; the server is authoritative for milestone status and time. */
import { date, el } from './utils.js';

const STATUS_LABELS = {
  not_started: 'Not started', pending: 'Pending', overdue: 'Overdue',
  met: 'Met', breached: 'Breached', missed: 'Missed',
};

/** Format a positive interval in rounded-up minutes, without false precision. */
export function duration(minutes) {
  const total = Math.max(0, Math.ceil(minutes));
  const days = Math.floor(total / 1440), hours = Math.floor(total % 1440 / 60), mins = total % 60;
  return [days && days + 'd', hours && hours + 'h', mins && mins + 'm'].filter(Boolean).join(' ') || '0m';
}

/** A milestone uses the API's as_of clock, not the workstation clock. */
export function milestone(row, kind) {
  const response = kind === 'response';
  const status = row[kind + '_status'];
  const deadline = row[kind + '_due_at'];
  const completed = row[response ? 'first_response_at' : 'resolved_at'];
  const minutes = row[kind + '_minutes'];
  const remaining = (Date.parse(deadline) - Date.parse(row.as_of)) / 60000;
  const soon = status === 'pending' && Number.isFinite(remaining) && remaining <= 15;
  const badgeStatus = Object.hasOwn(STATUS_LABELS, status) ? status : 'not_started';
  const badge = el('span', soon ? 'Due soon' : STATUS_LABELS[badgeStatus],
    'sla-badge sla-' + (soon ? 'due-soon' : badgeStatus));
  const details = [];
  if (deadline) details.push('Due: ' + date(deadline));
  if (status === 'pending' && Number.isFinite(remaining)) {
    details.push(remaining <= 0 ? 'Due now' : duration(remaining) + ' remaining');
  } else if (status === 'overdue' && Number.isFinite(remaining)) {
    details.push(duration(-remaining) + ' overdue');
  } else if (completed && (status === 'met' || status === 'breached')) {
    details.push((response ? 'Replied: ' : 'Resolved: ') + date(completed));
  } else if (status === 'missed') {
    details.push('Closed without a qualifying public reply');
  } else if (status === 'not_started' && response && completed) {
    details.push('Early reply recorded: ' + date(completed));
  } else if (status === 'not_started') {
    details.push('No deadline assigned');
  }
  return { badge, details, minutes };
}

/** Populate compact cells or detail cards without inserting untrusted HTML. */
export function appendMilestone(container, row, kind, showTarget = false) {
  const {badge, details, minutes} = milestone(row, kind);
  container.append(badge);
  if (showTarget && minutes != null) container.append(el('small', 'Target: ' + duration(minutes)));
  details.forEach((text, i) => container.append(el('small', text, i === 1 ? 'sla-timing' : undefined)));
}

/** Compliance is completed/missed targets only; open overdue work is counted separately. */
export function statistics(rows) {
  const tracked = rows.filter(row => row.tracking_status === 'tracked');
  const count = kind => {
    const met = tracked.filter(row => row[kind + '_status'] === 'met').length;
    const completed = tracked.filter(row => ['met', 'breached', 'missed'].includes(row[kind + '_status'])).length;
    return { met, completed, rate: completed ? Math.round(met / completed * 100) + '%' : '—' };
  };
  return {
    tracked: tracked.length, untracked: rows.length - tracked.length,
    overdue: tracked.filter(row => [row.response_status, row.resolution_status].includes('overdue')).length,
    response: count('response'), resolution: count('resolution'),
  };
}

export function matches(row, filter) {
  const states = [row.response_status, row.resolution_status];
  switch (filter) {
    case 'overdue': return states.includes('overdue');
    case 'breached': return states.some(status => status === 'breached' || status === 'missed');
    case 'pending': return states.includes('pending');
    case 'untracked': return row.tracking_status !== 'tracked';
    case 'met': return states.every(status => status === 'met');
    default: return true;
  }
}
