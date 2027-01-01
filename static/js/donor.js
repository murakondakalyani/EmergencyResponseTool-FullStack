const form = $("#donorForm");
let profile = null;

function card(r) {
  const mine = r.status === "Donor Assigned";
  const done = r.status === "Completed";
  const id = esc(r._id);
  return `<article class="item ${mine ? "mine" : ""}">${drop(r.blood_group)}
    <div class="title"><h3>${esc(r.hospital)}</h3><span class="row">${done ? statusTag(r.status) : urgencyTag(r.urgency)}</span></div>
    <p class="soft">${facts(units(r), place(r), when(r.created_at))}</p>
    <div class="more">${mine ? `<p class="contact">You accepted this for <b>${esc(r.patient || "the patient")}</b>. Call ${esc(r.requester || "the family")} on ${tel(r.phone)}</p>
      <div class="row"><button class="btn line" data-do="withdraw" data-id="${id}">I can't donate</button></div>`
    : done ? "" : `<div class="row"><button class="btn" data-do="accept" data-id="${id}">Accept and donate</button></div>`}</div></article>`;
}

async function load() {
  const requests = profile ? await api("/requests") : [];
  const active = requests.filter((r) => r.status === "Donor Assigned");
  const waiting = requests.filter((r) => r.status === "Approved");
  const done = requests.filter((r) => r.status === "Completed");
  $("#cols").classList.toggle("has-items", requests.length > 0);

  let html = "";
  if (!profile) {
    html = empty("Save your profile to start", "We need your blood group and city to find requests that suit you.");
  } else if (active.length) {
    // One donation at a time: other requests stay hidden until this one ends.
    html = `<h2>You are helping now</h2>` + active.map(card).join("");
  } else if (!profile.available) {
    html = empty("You are paused", "Turn on “Available to donate” when you are ready to help again.");
  } else {
    html = waiting.map(card).join("") ||
      empty("No requests near you right now", `Keep this page open. New ${esc(profile.city)} requests will appear by themselves.`);
  }
  if (done.length) html += `<h2 style="margin-top:20px">Your past donations</h2>` + done.map(card).join("");
  draw($("#list"), html);
}

async function loadProfile() {
  profile = await api("/donor/me");
  if (!profile) return;
  profile.available ??= true;
  for (const key of ["name", "phone", "area", "city", "blood_group"]) {
    form.elements[key].value = profile[key] || "";
  }
  $("#available").checked = profile.available;
  $("#availableBox").hidden = false;
}

onSubmit(form, async (data) => {
  toast((await api("/donor/register", Object.fromEntries(data))).msg);
  await loadProfile();
  await load();
});

$("#available").addEventListener("change", (e) => {
  act(e.target, "/donor/availability", { available: e.target.checked }, async () => {
    await loadProfile();
    await load();
  });
});

$("#list").addEventListener("click", async (e) => {
  const button = e.target.closest("[data-do]");
  if (!button) return;
  const { do: action, id } = button.dataset;
  const sure = await ask(action === "accept"
    ? { title: "Accept this request?", text: "The family will get your name and phone number, and you will get theirs.", yes: "Accept" }
    : { title: "Release this request?", text: "It goes back to other donors. Please call the family first so they know.", yes: "Release" });
  if (sure) act(button, "/" + action, { id }, load);
});

loadProfile().then(() => keepFresh(load)).catch((problem) => toast(problem.message, true));
