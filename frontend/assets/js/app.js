import { api } from "./api.js";
import { $, label, date, el } from "./utils.js";

let tickets = [],
  selected = null,
  toastTimer;
function notify(text) {
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").hidden = true), 3500);
}
function render() {
  $("total").textContent = tickets.length;
  $("open").textContent = tickets.filter((t) => t.status === "Open").length;
  $("progress").textContent = tickets.filter(
    (t) => t.status === "In progress",
  ).length;
  $("resolved").textContent = tickets.filter(
    (t) => t.status === "Resolved",
  ).length;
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
$("new").addEventListener("click", () => {
  $("createForm").reset();
  $("createForm").querySelector(".formerror").textContent = "";
  $("createDialog").showModal();
});
for (const button of document.querySelectorAll(".close"))
  button.addEventListener("click", () => button.closest("dialog").close());
for (const id of ["search", "filterStatus", "filterPriority"])
  $(id).addEventListener(id === "search" ? "input" : "change", render);
$("refresh").addEventListener("click", load);
function bindForm(id, dialog, save, message) {
  const f = $(id);
  f.addEventListener("submit", async (e) => {
    e.preventDefault();
    const button = f.querySelector("[type=submit]");
    const error = f.querySelector(".formerror");
    error.textContent = "";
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
load();
