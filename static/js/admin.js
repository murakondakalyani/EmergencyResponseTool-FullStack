const OPEN = ["Pending", "Approved", "Donor Assigned"];
let tab = "requests";
let requests = [], donors = [], users = [];

function actions(r) {
  const id = esc(r._id);
  const reject = `<button class="btn line" data-do="reject" data-id="${id}">Reject</button>`;
  if (r.status === "Pending") {
    return `<div class="row"><button class="btn" data-do="approve" data-id="${id}">Approve</button>${reject}</div>`;
  }
  if (r.status === "Approved") {
    const matches = r.matches || [];
    const picker = matches.length ? `<div class="assign"><select aria-label="Choose a donor" id="donor-${id}">
      ${matches.map((d) => `<option value="${esc(d._id)}">${esc(d.name)}, ${esc(d.blood_group)}, ${esc(d.area)}${d.same_city ? "" : `, ${esc(d.city)} (other city)`}</option>`).join("")}
      </select><button class="btn" data-do="assign" data-id="${id}">Assign donor</button></div>`
      : `<p class="soft">No suitable donor is available right now.</p>`;
    return picker + `<div class="row">${reject}</div>`;
  }
  if (r.status === "Donor Assigned") {
    return `<p class="contact">Donor: <b>${esc(r.donor)}</b>, ${tel(r.donor_phone)}</p>
      <div class="row"><button class="btn line" data-do="complete" data-id="${id}">Mark completed</button></div>`;
  }
  return facts(r.donor && `Donor: ${esc(r.donor)}`, r.note && `Reason: ${esc(r.note)}`);
}

function card(r) {
  return `<article class="item">${drop(r.blood_group)}
    <div class="title"><h3>${esc(r.patient || r.hospital)}</h3><span class="row">${urgencyTag(r.urgency)}${statusTag(r.status)}</span></div>
    <p class="soft">${facts(units(r), esc(r.hospital), place(r), when(r.created_at))}</p>
    <div class="more"><p>${facts(r.requester && `Requested by ${esc(r.requester)}`, r.phone && tel(r.phone),
      r.proof && `<a href="/uploads/${encodeURIComponent(r.proof)}" target="_blank" rel="noopener">Open proof</a>`)}</p>${actions(r)}</div></article>`;
}

function table(heads, rows) {
  return `<div class="table"><table><thead><tr>${heads.map((h) => `<th>${h}</th>`).join("")}</tr></thead>
    <tbody>${rows.map((row) => `<tr>${row.map((cell, i) => `<td data-l="${heads[i]}"><span>${cell}</span></td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

function render() {
  const count = (status) => requests.filter((r) => r.status === status).length;
  const free = donors.filter((d) => d.available !== false && !d.busy).length;
  draw($("#stats"), [
    ["Waiting for approval", count("Pending"), count("Pending") > 0],
    ["Looking for a donor", count("Approved"), count("Approved") > 0],
    ["Donors available", free], ["Completed", count("Completed")],
  ].map(([label, n, alert]) => `<div class="${alert ? "alert" : ""}"><dt>${label}</dt><dd>${n}</dd></div>`).join(""));

  const words = $("#search").value.trim().toLowerCase();
  const group = $("#groupFilter").value;
  $("#groupFilter").disabled = tab === "users";
  const fits = (x) => (!words || [x.name, x.patient, x.requester, x.email, x.hospital, x.area, x.city, x.donor]
    .some((v) => (v || "").toLowerCase().includes(words))) && (tab === "users" || !group || x.blood_group === group);
  const none = (title, text) => words || (group && tab !== "users")
    ? empty("Nothing matches", "Try another search or blood group.") : empty(title, text);

  let html;
  if (tab === "requests" || tab === "history") {
    const shown = requests.filter((r) => OPEN.includes(r.status) === (tab === "requests")).filter(fits);
    html = shown.length ? `<div class="list">${shown.map(card).join("")}</div>`
      : tab === "requests" ? none("No open requests", "New requests appear here by themselves.")
      : none("No history yet", "Completed, rejected and cancelled requests are kept here.");
  } else if (tab === "donors") {
    const shown = donors.filter(fits);
    html = shown.length ? table(["Name", "Group", "Location", "Phone", "Status"], shown.map((d) => [
      `<b>${esc(d.name)}</b>`, esc(d.blood_group), place(d), d.phone ? tel(d.phone) : "Not given",
      d.busy ? `<span class="tag wait">Helping now</span>` : d.available === false ? `<span class="tag">Paused</span>` : `<span class="tag ok">Available</span>`,
    ])) : none("No donors yet", "People appear here after they save a donor profile.");
  } else {
    const shown = users.filter(fits);
    html = shown.length ? table(["Name", "Email", "Type", "Joined", "Access"], shown.map((u) => [
      `<b>${esc(u.name)}</b>`, esc(u.email), u.role === "donor" ? "Donor" : "Requester", when(u.created_at),
      `<button class="btn line" data-do="block" data-id="${esc(u._id)}" data-blocked="${u.blocked ? "" : "1"}">${u.blocked ? "Unblock" : "Block"}</button>`,
    ])) : none("No users yet", "Registered accounts appear here.");
  }
  draw($("#panel"), html);
}

async function load() {
  [requests, donors, users] = await Promise.all([api("/requests"), api("/donors"), api("/users")]);
  render();
}

$(".tabs").addEventListener("click", (e) => {
  if (!e.target.dataset.tab) return;
  tab = e.target.dataset.tab;
  document.querySelectorAll("[data-tab]").forEach((b) => b.setAttribute("aria-selected", b === e.target));
  render();
});
$("#search").addEventListener("input", render);
$("#groupFilter").addEventListener("change", render);

$("#panel").addEventListener("click", async (e) => {
  const button = e.target.closest("[data-do]");
  if (!button) return;
  const { do: action, id } = button.dataset;
  if (action === "assign") {
    return act(button, "/assign", { id, donor_id: document.getElementById("donor-" + id).value }, load);
  }
  if (action === "reject") {
    const answer = await ask({ title: "Reject this request?", text: "The requester will see your reason.", yes: "Reject", input: true });
    return answer && act(button, "/reject", { id, note: answer.text }, load);
  }
  if (action === "block") {
    const blocked = button.dataset.blocked === "1";
    if (blocked && !await ask({ title: "Block this account?", text: "They will be logged out and can't log in until you unblock them.", yes: "Block" })) return;
    return act(button, "/users/block", { id, blocked }, load);
  }
  act(button, "/" + action, { id }, load);
});

keepFresh(load);
