/**
 * Dashboard controller: load tickets, render statistics and filters, and bind ticket creation/update forms.
 */

import { api } from "./api.js";
import { $, label, date, el } from "./utils.js";

// In-memory ticket snapshot, selected ticket ID and notification timer.
let tickets = [],
  selected = null,
  toastTimer;
/** Show brief success feedback and replace any earlier timer. */
function notify(text) {
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").hidden = true), 3500);
}
/** Recompute dashboard counts and rebuild the filtered ticket table. */
function render() {
  $("total").textContent = tickets.length;
  $("open").textContent = tickets.filter((t) => t.status === "Open").length;
  $("progress").textContent = tickets.filter(
    (t) => t.status === "In progress",
  ).length;
  $("resolved").textContent = tickets.filter(
    (t) => t.status === "Resolved",
  ).length;
  // Filters are combined; the summary cards reflect the full ticket collection.
  const q = $("search").value.trim().toLowerCase(),
    status = $("filterStatus").value,
    priority = $("filterPriority").value;
  const visible = tickets.filter(
    (t) =>
      (!status || t.status === status) &&
      (!priority || t.priority === priority) &&
      [label(t), t.title, t.requester, t.category, t.assignee, t.description]
        .join(" ")
        .toLowerCase()
        .includes(q),
  );
  $("count").textContent =
    `Showing ${visible.length} of ${tickets.length} requests`;
  $("rows").replaceChildren();
  $("empty").hidden = visible.length > 0;
  // Construct DOM nodes using textContent to avoid treating ticket text as markup.
  for (const t of visible) {
    const tr = el("tr"),
      issue = el("td");
    issue.append(
      el("strong", t.title),
      el("small", `${label(t)} · ${t.category}`),
    );
    tr.append(issue, el("td", t.requester));
    for (const value of [t.priority, t.status]) {
      const td = el("td");
      td.append(
        el("span", value, `tag ${value.toLowerCase().replaceAll(" ", "-")}`),
      );
      tr.append(td);
    }
    tr.append(el("td", t.assignee || "Unassigned"));
    const action = el("td"),
      button = el("button", "Manage", "view");
    button.setAttribute("aria-label", `Manage ${label(t)}`);
    button.addEventListener("click", () => edit(t));
    action.append(button);
    tr.append(action);
    $("rows").append(tr);
  }
}
/** Fetch the latest ticket collection and display a readable API error on failure. */
async function load() {
  try {
    tickets = await api("/api/tickets");
    $("error").hidden = true;
    render();
  } catch (err) {
    $("error").textContent = `Could not load tickets: ${err.message}`;
    $("error").hidden = false;
    $("count").textContent = "Unable to load requests";
  }
}
/** Populate the management dialog from the selected ticket. */
function edit(t) {
  selected = t.id;
  $("editId").textContent = label(t);
  $("editTitle").textContent = t.title;
  $("editMeta").textContent =
    `${t.requester} · ${t.category} · Created ${date(t.created_at)}`;
  $("editDesc").textContent = t.description;
  const f = $("editForm");
  f.elements.status.value = t.status;
  f.elements.priority.value = t.priority;
  f.elements.assignee.value = t.assignee;
  f.querySelector(".formerror").textContent = "";
  $("editDialog").showModal();
}
// Open and reset the new-ticket dialog.
$("new").addEventListener("click", () => {
  $("createForm").reset();
  $("createForm").querySelector(".formerror").textContent = "";
  $("createDialog").showModal();
});
// Wire modal dismissal, live filters and manual refresh.
for (const button of document.querySelectorAll(".close"))
  button.addEventListener("click", () => button.closest("dialog").close());
for (const id of ["search", "filterStatus", "filterPriority"])
  $(id).addEventListener(id === "search" ? "input" : "change", render);
$("refresh").addEventListener("click", load);
/** Bind a form to its API operation and refresh the dashboard after a successful save. */
function bindForm(id, dialog, save, message) {
  const f = $(id);
  f.addEventListener("submit", async (e) => {
    e.preventDefault();
    const button = f.querySelector("[type=submit]");
    const error = f.querySelector(".formerror");
    error.textContent = "";
    // Prevent duplicate submissions while the request is in flight.
    button.disabled = true;
    try {
      await save(Object.fromEntries(new FormData(f)));
      $(dialog).close();
      notify(message);
      await load();
    } catch (err) {
      error.textContent = err.message;
    } finally {
      button.disabled = false;
    }
  });
}
// POST creates a ticket; PATCH updates the selected ticket.
bindForm(
  "createForm",
  "createDialog",
  (data) => api("/api/tickets", { method: "POST", body: JSON.stringify(data) }),
  "Ticket created",
);
bindForm(
  "editForm",
  "editDialog",
  (data) =>
    api(`/api/tickets/${selected}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),
  "Ticket updated",
);
// Fetch the initial dashboard data after the module is loaded.
load();
