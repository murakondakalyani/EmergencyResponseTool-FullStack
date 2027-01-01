const STEPS = ["Pending", "Approved", "Donor Assigned", "Completed"];
const STEP_NAMES = ["Sent", "Verified", "Donor found", "Completed"];

function card(r) {
  const at = STEPS.indexOf(r.status);
  const steps = at < 0 ? "" : `<ol class="steps">${STEP_NAMES.map((name, i) =>
    `<li class="${i <= at ? "done" : ""}">${name}</li>`).join("")}</ol>`;
  const donor = r.donor && r.status === "Donor Assigned"
    ? `<p class="contact"><b>${esc(r.donor)}</b> is your donor. Call ${tel(r.donor_phone)}</p>` : "";
  const note = r.note ? `<p class="error">Reason: ${esc(r.note)}</p>` : "";
  const open = ["Pending", "Approved", "Donor Assigned"].includes(r.status);
  const buttons = open ? `<div class="row">
    ${r.status === "Donor Assigned" ? `<button class="btn" data-do="complete" data-id="${esc(r._id)}">Blood received</button>` : ""}
    <button class="btn line" data-do="cancel" data-id="${esc(r._id)}">Cancel request</button></div>` : "";
  return `<article class="item">${drop(r.blood_group)}
    <div class="title"><h3>${esc(r.patient || r.hospital)}</h3><span class="row">${urgencyTag(r.urgency)}${statusTag(r.status)}</span></div>
    <p class="soft">${facts(units(r), esc(r.hospital), place(r), when(r.created_at))}</p>
    <div class="more">${steps}${donor}${note}${buttons}</div></article>`;
}

async function load() {
  const requests = await api("/requests");
  $("#cols").classList.toggle("has-items", requests.length > 0);
  draw($("#list"), requests.map(card).join("") ||
    empty("No requests yet", "Your requests and their progress will show here after you send the form."));
}

onSubmit($("#requestForm"), async (data) => {
  const result = await api("/request", data);
  $("#requestForm").reset();
  toast(result.msg);
  await load();
  $("#list").scrollIntoView({ block: "center" });
});

$("#list").addEventListener("click", async (e) => {
  const button = e.target.closest("[data-do]");
  if (!button) return;
  const { do: action, id } = button.dataset;
  const sure = await ask(action === "cancel"
    ? { title: "Cancel this request?", text: "Donors will no longer see it. You can't undo this.", yes: "Cancel request" }
    : { title: "Blood received?", text: "This closes the request and frees the donor.", yes: "Yes, received" });
  if (sure) act(button, "/" + action, { id }, load);
});

keepFresh(load);
