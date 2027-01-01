// Shared helpers for every page.
const $ = (selector) => document.querySelector(selector);

// Anything typed by a person must go through esc() before it joins HTML.
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

async function api(url, data) {
  const options = {};
  if (data instanceof FormData) {
    options.method = "POST";
    options.body = data;
  } else if (data) {
    options.method = "POST";
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(data);
  }
  let response;
  try {
    response = await fetch(url, options);
  } catch {
    throw new Error("Can't reach the server. Check that the app is running.");
  }
  const result = await response.json().catch(() => ({ msg: "The server had a problem. Try again." }));
  if (response.status === 401 && !location.pathname.includes("login")) {
    location.href = "/login";
  }
  if (!response.ok) throw new Error(result.msg);
  return result;
}

let toastTimer;
function toast(message, bad = false) {
  const box = $("#toast");
  box.textContent = message;
  box.className = bad ? "bad" : "";
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (box.hidden = true), 4500);
}

// Confirmation box. Resolves to null if the person goes back.
function ask({ title, text, yes, input = false }) {
  const box = $("#ask");
  $("#askTitle").textContent = title;
  $("#askText").textContent = text;
  $("#askYes").textContent = yes;
  $("#askLabel").hidden = !input;
  $("#askInput").required = input;
  $("#askInput").value = "";
  box.returnValue = "";
  box.showModal();
  (input ? $("#askInput") : $("#askYes")).focus();
  return new Promise((resolve) => {
    box.onclose = () => resolve(box.returnValue === "yes" ? { text: $("#askInput").value } : null);
  });
}
// Enter in the reason box should confirm, not press the first button.
$("#askInput").addEventListener("keydown", (e) => {
  if (e.key === "Enter") { e.preventDefault(); $("#askYes").click(); }
});

// Sends a form, shows its error inside it, and blocks double clicks.
function onSubmit(form, send) {
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const button = form.querySelector(".btn");
    const error = form.querySelector(".error");
    error.hidden = true;
    button.disabled = true;
    try {
      await send(new FormData(form));
    } catch (problem) {
      error.textContent = problem.message;
      error.hidden = false;
    }
    button.disabled = false;
  });
}

// Runs an action button, then refreshes the page's data either way.
async function act(button, url, data, refresh) {
  button.disabled = true;
  try {
    toast((await api(url, data)).msg);
  } catch (problem) {
    toast(problem.message, true);
  }
  button.disabled = false;
  await refresh();
}

// Redraws only when the HTML changed, so a refresh never closes an open menu.
function draw(element, html) {
  if (element.drawn === html) return;
  element.drawn = html;
  element.innerHTML = html;
}

// Loads now, then every 8 seconds while the page is visible.
function keepFresh(load) {
  const run = () => load().catch((problem) => toast(problem.message, true));
  setInterval(() => { if (!document.hidden) run(); }, 8000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) run(); });
  return run();
}

const drop = (group, extra = "") => `<svg class="drop ${extra}" viewBox="0 0 60 76" role="img" aria-label="Blood group ${esc(group)}">
  <path d="M30 0C30 0 0 30 0 47a30 29 0 0 0 60 0C60 30 30 0 30 0Z" fill="#c2102e"/>
  <path d="M30 0c0 0 30 30 30 47a30 29 0 0 1-30 29 46 46 0 0 0 0-76Z" fill="#960a21"/>
  <text x="30" y="55" text-anchor="middle" font-size="21" font-weight="800" fill="#fff" font-family="Hanken Grotesk,Segoe UI,sans-serif">${esc(group).replace("-", "−")}</text></svg>`;

const TAGS = { "Pending": "wait", "Approved": "go", "Donor Assigned": "ok", "Completed": "ok" };
const LABELS = { "Pending": "Being verified", "Approved": "Looking for a donor", "Donor Assigned": "Donor found" };
const statusTag = (s) => `<span class="tag ${TAGS[s] || ""}">${esc(LABELS[s] || s)}</span>`;
const urgencyTag = (u) => u ? `<span class="tag ${u === "Critical" ? "hot" : ""}">${esc(u)}</span>` : "";
const units = (r) => r.units ? `${esc(r.units)} ${r.units === 1 ? "unit" : "units"}` : "";
const place = (r) => esc([r.area, r.city].filter(Boolean).join(", "));
const tel = (number) => number ? `<a href="tel:${esc(number.replace(/[^\d+]/g, ""))}">${esc(number)}</a>` : "no phone number saved";
const facts = (...parts) => parts.filter(Boolean).join(" · ");

function when(iso) {
  if (!iso) return "";
  const minutes = Math.floor((Date.now() - new Date(iso)) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 1440) return `${Math.floor(minutes / 60)} h ago`;
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

const empty = (title, text) => `<div class="empty"><h3>${title}</h3><p>${text}</p></div>`;
