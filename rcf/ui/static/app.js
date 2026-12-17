const state = {
  project: localStorage.getItem("project") || "default",
  run: null,
  poll: null,
  browsePath: null,
};

const $ = (selector) => document.querySelector(selector);
const esc = (value) => String(value).replace(/[&<>"]/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

async function api(method, path, body) {
  const response = await fetch(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || response.statusText);
  return data;
}
const get = (path) => api("GET", path);
const project = (suffix) => `/api/projects/${encodeURIComponent(state.project)}${suffix}`;

function toast(message, isError = false) {
  const el = $("#toast");
  el.textContent = message;
  el.className = isError ? "error" : "";
  el.hidden = false;
  clearTimeout(el.timer);
  el.timer = setTimeout(() => { el.hidden = true; }, 4000);
}

const guard = (fn) => (...args) => fn(...args).catch((error) => toast(error.message, true));

function setProject(name) {
  state.project = name;
  localStorage.setItem("project", name);
  $("#current").textContent = name;
}

// ---------------------------------------------------------------- panels

const panels = { projects: loadProjects, input: loadInput, config: loadConfig,
                 run: loadRun, results: loadResults };

function show(name) {
  document.querySelectorAll("main > section").forEach((s) => { s.hidden = s.id !== `panel-${name}`; });
  document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("active", b.dataset.panel === name));
  guard(panels[name])();
}

// ---------------------------------------------------------------- projects

async function loadProjects() {
  const { projects } = await get("/api/projects");
  $("#project-list").innerHTML = projects.map((name) => `
    <li class="${name === state.project ? "active" : ""}">
      <span>${esc(name)}</span>
      <button data-select="${esc(name)}">select</button>
      <button data-clean="${esc(name)}">clean</button>
      <button data-delete="${esc(name)}" class="danger">delete</button>
    </li>`).join("") || "<li>no projects yet</li>";
}

$("#project-list").addEventListener("click", guard(async (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const { select, clean, delete: remove } = button.dataset;
  if (select) setProject(select);
  if (clean && confirm(`Clear Internal/ and Output/ of "${clean}"?`)) {
    await api("POST", `/api/projects/${encodeURIComponent(clean)}/clean`);
    toast("cleaned");
  }
  if (remove && confirm(`Delete project "${remove}" and everything in it?`)) {
    await api("DELETE", `/api/projects/${encodeURIComponent(remove)}`);
    toast("deleted");
  }
  await loadProjects();
}));

$("#new-project").addEventListener("submit", guard(async (event) => {
  event.preventDefault();
  const name = $("#new-name").value.trim();
  await api("POST", "/api/projects", { name });
  $("#new-name").value = "";
  setProject(name);
  await loadProjects();
  toast(`created ${name}`);
}));

// ---------------------------------------------------------------- input

async function loadInput() {
  const summary = await get(project("/input"));
  $("#input-summary").innerHTML = summary.images === 0
    ? "<p>No images yet. Import a directory below.</p>"
    : `<p>${summary.images} images · digest <code>${summary.digest}</code></p>`
      + summary.spaces.map((space) => `
        <h3>space ${esc(space.space)} <small>${space.backgrounds} background images</small></h3>
        <table>
          <tr><th>condition</th><th>dose</th><th>n</th><th>replicates</th></tr>
          ${space.groups.map((g) => `<tr><td>${esc(g.condition)}</td><td>${g.dose}</td>
            <td>${g.n}</td><td>${esc(g.stems.join(", "))}</td></tr>`).join("")}
        </table>`).join("");
  if (!state.browsePath) await browse("");
}

async function browse(path) {
  const listing = await get(`/api/browse?path=${encodeURIComponent(path)}`);
  state.browsePath = listing.path;
  $("#browse-path").textContent = listing.path;
  $("#browse-list").innerHTML = `<li data-dir="${esc(listing.parent)}">..</li>`
    + listing.dirs.map((name) => `<li data-dir="${esc(`${listing.path}/${name}`)}">${esc(name)}/</li>`).join("");
}

$("#browse-list").addEventListener("click", guard(async (event) => {
  const item = event.target.closest("li");
  if (item) await browse(item.dataset.dir);
}));

$("#import").addEventListener("click", guard(async () => {
  if (!confirm(`Import "${state.browsePath}" into "${state.project}"?\n\nGenerated results for this project will be cleared.`)) return;
  await api("POST", project("/import"), { source: state.browsePath });
  toast("imported");
  await loadInput();
}));

// ---------------------------------------------------------------- config

function showEffective(effective) {
  $("#config-effective").textContent = JSON.stringify(effective, null, 2);
}

async function loadConfig() {
  const cfg = await get(project("/config"));
  $("#config-text").value = cfg.text;
  showEffective(cfg.effective);
}

$("#config-save").addEventListener("click", guard(async () => {
  const cfg = await api("PUT", project("/config"), { text: $("#config-text").value });
  showEffective(cfg.effective);
  toast("saved");
}));

// ---------------------------------------------------------------- run

async function loadRun() {
  const options = await get(project("/options"));
  $("#run-mode").innerHTML = Object.keys(options.modes).map((m) => `<option>${esc(m)}</option>`).join("")
    + `<option value="">stages ticked below</option>`;
  $("#run-stages").innerHTML = options.stages.map((s) =>
    `<label><input type="checkbox" value="${esc(s)}"> ${esc(s)}</label>`).join("");
  $("#run-selection").innerHTML = options.selections.map((s) => `<option>${esc(s)}</option>`).join("");
  if (state.run) await pollRun();
}

$("#run-start").addEventListener("click", guard(async () => {
  const mode = $("#run-mode").value;
  const stages = [...document.querySelectorAll("#run-stages input:checked")].map((i) => i.value);
  const words = mode ? [mode] : stages;
  if (!words.length) throw new Error("pick a mode or tick at least one stage");
  const reset = $("#run-reset").checked;
  if (reset && !confirm("Reset clears Internal/ and Output/ before running. Continue?")) return;
  const { id } = await api("POST", "/api/runs", {
    project: state.project, words, selection: $("#run-selection").value,
    force: $("#run-force").checked, reset,
  });
  state.run = id;
  $("#run-log").textContent = "";
  await pollRun();
}));

$("#run-stop").addEventListener("click", guard(async () => {
  if (state.run) await api("POST", `/api/runs/${state.run}/stop`);
}));

async function pollRun() {
  clearTimeout(state.poll);
  const run = await get(`/api/runs/${state.run}`);
  const status = $("#run-status");
  status.textContent = `#${run.id} ${run.status} — rcf ${run.argv.join(" ")}`;
  status.className = run.status;
  const log = $("#run-log");
  log.textContent = run.log.join("\n");
  log.scrollTop = log.scrollHeight;
  if (run.status === "running") state.poll = setTimeout(() => guard(pollRun)(), 1000);
}

// ---------------------------------------------------------------- results

async function loadResults() {
  const { files } = await get(project("/output"));
  $("#result-list").innerHTML = files.map((f) =>
    `<li data-path="${esc(f.path)}">${esc(f.path.replace(/^Output\//, ""))}</li>`).join("")
    || "<li>nothing yet — run something first</li>";
}

$("#result-list").addEventListener("click", guard(async (event) => {
  const item = event.target.closest("li[data-path]");
  if (item) await openFile(item.dataset.path);
}));

async function openFile(path) {
  document.querySelectorAll("#result-list li").forEach((li) =>
    li.classList.toggle("active", li.dataset.path === path));
  const url = project(`/file?path=${encodeURIComponent(path)}`);
  const view = $("#result-view");
  $("#result-title").textContent = path;

  if (path.endsWith(".html")) {
    view.innerHTML = `<iframe src="${url}"></iframe>`;
  } else if (path.endsWith(".png")) {
    view.innerHTML = `<img src="${url}" alt="">`;
  } else if (path.endsWith(".csv")) {
    const rows = (await (await fetch(url)).text()).trim().split("\n").map((r) => r.split(","));
    view.innerHTML = `<table>${rows.map((row, i) => `<tr>${row.map((cell) =>
      i ? `<td>${esc(cell)}</td>` : `<th>${esc(cell)}</th>`).join("")}</tr>`).join("")}</table>`;
  } else {
    view.innerHTML = `<pre>${esc(await (await fetch(url)).text())}</pre>`;
  }
}

// ---------------------------------------------------------------- init

setProject(state.project);
document.querySelectorAll("nav button").forEach((b) => b.addEventListener("click", () => show(b.dataset.panel)));
show("projects");
