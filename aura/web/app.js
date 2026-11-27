"use strict";

const $ = (id) => document.getElementById(id);
const token = document.querySelector('meta[name="aura-token"]').content;
const routes = {home: "Overview", chat: "Assistant", tasks: "Tasks & calendar", files: "Workspace",
  research: "Research", documents: "Documents", activity: "Activity", settings: "Settings"};
const symbols = {home: "⌂", chat: "◌", tasks: "✓", files: "▱", research: "⌕", documents: "▤", activity: "↻", settings: "⚙"};
const toolLabels = {"files.mkdir":"Create folder", "files.write":"Save file", "files.read":"Read file",
  "files.import":"Import your file", "files.move":"Move or rename file", "files.trash":"Delete file with recovery",
  "files.restore":"Restore saved file version", "files.archive":"Create ZIP archive", "files.extract":"Extract ZIP archive",
  "files.duplicates":"Find duplicate files", "documents.create":"Create document", "documents.read":"Read document",
  "research.search":"Find research sources", "research.collect":"Read source pages", "research.summarize":"Draft cited report",
  "productivity.add_task":"Add task", "productivity.complete_task":"Complete task", "calendar.add_event":"Add calendar event",
  "calendar.export":"Export local calendar", "workflow.retry_uncertain":"Review an interrupted action before retrying"};
const activeStates = new Set(["planning", "running", "awaiting_approval", "listening"]);
let route = "home", folder = ".", entries = [], editorPath = null, approval = null;
let currentJob = null, latestJob = null, toastTimer, smallHandler = null, settingsLoaded = false;
const finished = new Set(), callbacks = new Map();

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function button(text, action, className = "text-button") {
  const node = el("button", text, className);
  node.type = "button";
  node.addEventListener("click", () => guard(action));
  return node;
}
function toast(message, error = false) {
  $("toast").textContent = message;
  $("toast").className = "toast" + (error ? " error" : "");
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, error ? 9000 : 5000);
}
async function guard(action) {
  try { return await action(); } catch (error) { toast(error.message, true); }
}
async function api(path, body) {
  const response = await fetch(path, {method: body === undefined ? "GET" : "POST",
    headers: {"X-Aura-Token": token, ...(body === undefined ? {} : {"Content-Type": "application/json"})},
    ...(body === undefined ? {} : {body: JSON.stringify(body)})});
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || "AURA could not complete the request.");
  return value;
}
function empty(container, title, detail) {
  const node = el("div", undefined, "empty");
  node.append(el("strong", title), el("p", detail));
  container.replaceChildren(node);
}
function date(value) {
  return value ? new Date(value).toLocaleString([], {dateStyle: "medium", timeStyle: "short"}) : "No due date";
}
function row(title, detail) {
  const node = el("div", undefined, "list-row");
  const content = el("div", undefined, "row-content");
  const name = el("strong", title);
  name.title = title;
  content.append(name, el("small", detail));
  node.append(content);
  return node;
}
function status(value) { return el("span", value.replaceAll("_", " "), "row-status " + value); }
function message(role, text) {
  const node = el("div", undefined, "message " + role);
  node.append(el("span", role === "user" ? "You" : "A", "message-avatar"), el("div", text, "message-body"));
  $("messages").append(node);
  $("messages").scrollTop = $("messages").scrollHeight;
}
function navigate(destination, focus = true) {
  if (!routes[destination]) destination = "home";
  const changed = route !== destination;
  route = destination;
  for (const id of Object.keys(routes)) $(id).hidden = id !== route;
  for (const node of $("navigation").children) {
    const selected = node.hash === "#" + route;
    node.classList.toggle("active", selected);
    if (selected) node.setAttribute("aria-current", "page"); else node.removeAttribute("aria-current");
  }
  $("page-title").textContent = routes[route];
  document.title = "AURA · " + routes[route];
  document.querySelector(".sidebar").classList.remove("open");
  syncSidebar();
  if (location.hash !== "#" + route) history.replaceState(null, "", "#" + route);
  if (changed && focus) $("main").focus();
  guard(refreshView);
}
async function refreshView() {
  switch (route) {
    case "home": await loadHome(); break;
    case "tasks": await loadTasks(); break;
    case "files": await loadFiles(); break;
    case "activity": await loadActivity(); break;
    case "settings": await loadSettings(); break;
  }
}
async function loadHome() {
  const data = await api("/api/home");
  const stats = [[data.briefing.tasks.length, "Open tasks", "✓"], [data.briefing.events.length, "Events in 24 hours", "◷"], [data.briefing.overdue.length, "Overdue tasks", "↻"]];
  $("stats").replaceChildren(...stats.map(([count, label, symbol]) => {
    const node = el("div", undefined, "stat"), copy = el("div");
    copy.append(el("strong", count), el("span", label));
    node.append(copy, el("div", symbol, "stat-symbol")); return node;
  }));
  renderTasks($("home-tasks"), data.briefing.tasks.slice(0, 4), false);
  renderRuns($("home-runs"), data.runs, false);
}
function renderTasks(container, tasks, interactive = true) {
  container.replaceChildren();
  if (!tasks.length) return empty(container, "A little breathing room.", "Add a task to plan your next step.");
  for (const task of tasks) {
    const node = row(task.title, task.priority + " priority · " + date(task.due));
    if (task.completed) node.firstChild.classList.add("completed");
    if (interactive) {
      const check = el("input"); check.type = "checkbox"; check.checked = Boolean(task.completed);
      check.disabled = Boolean(task.completed); check.setAttribute("aria-label", "Complete " + task.title);
      check.addEventListener("change", () => {
        check.disabled = true;
        guard(async () => {
          try { await runTool("Complete task: " + task.title, "productivity.complete_task", {id: task.id}); }
          catch (error) { check.checked = false; check.disabled = false; throw error; }
        });
      });
      node.prepend(check);
    }
    container.append(node);
  }
}
async function loadTasks() {
  const [tasks, calendar] = await Promise.all([api("/api/tasks"), api("/api/calendar")]);
  renderTasks($("task-list"), tasks.tasks.filter((task) => $("show-completed").checked || !task.completed));
  $("event-list").replaceChildren(...calendar.events.map((event) => row(event.title, date(event.start) + " → " + date(event.end))));
  if (!calendar.events.length) empty($("event-list"), "Your calendar is ready.", "Create your first local event above.");
}
function renderRuns(container, runs, interactive = true) {
  container.replaceChildren();
  if (!runs.length) return empty(container, "Your work will appear here.", "Completed and interrupted workflows are saved automatically.");
  for (const run of runs) {
    const node = row(run.request, date(run.updated) + " · " + run.id);
    node.append(status(run.status));
    if (interactive) {
      const actions = el("div", undefined, "row-actions");
      actions.append(button("Details", () => inspectRun(run.id)));
      if (run.status !== "completed") actions.append(button("Resume", () => submit({request: "Resume workflow", resume: run.id})));
      node.append(actions);
    }
    container.append(node);
  }
}
async function loadActivity() {
  const data = await api("/api/activity");
  renderRuns($("run-list"), data.runs);
  $("checkpoint-list").replaceChildren(...data.checkpoints.map((item) => {
    const node = row(item.original, item.kind + " · " + date(item.created));
    node.append(button("Restore", () => runTool("Restore " + item.original, "files.restore", {checkpoint: item.id})));
    return node;
  }));
  if (!data.checkpoints.length) empty($("checkpoint-list"), "No saved versions yet.", "Overwrites, moves and deletions create recovery checkpoints.");
}
async function inspectRun(id) {
  const run = await api("/api/run?id=" + encodeURIComponent(id));
  navigate("chat");
  renderWorkflow({id: run.id, request: run.request, plan: run.plan, status: run.status,
    events: run.events.map((event) => ({...event, status: event.status === "completed" || event.status === "restored" ? "step_completed" : "step_started"})), run_id: id});
  message("assistant", JSON.stringify(run.events.map(({tool, status, result}) => ({tool, status, result})), null, 2));
}
function join(name) { return folder === "." ? name : folder + "/" + name; }
function filename(path) { return path.split("/").pop(); }
async function loadFiles() {
  const data = await api("/api/files?path=" + encodeURIComponent(folder));
  entries = data.entries;
  const crumbs = $("breadcrumbs");
  crumbs.replaceChildren(button("Workspace", () => { folder = "."; return loadFiles(); }));
  if (folder !== ".") {
    let path = "";
    for (const segment of folder.split("/")) {
      path += (path ? "/" : "") + segment; const target = path;
      crumbs.append(el("span", "/"), button(segment, () => { folder = target; return loadFiles(); }));
    }
  }
  renderFiles();
}
function renderFiles() {
  const matching = entries.filter((item) => filename(item.path).toLowerCase().includes($("file-filter").value.toLowerCase()));
  $("file-list").replaceChildren();
  if (!matching.length) return empty($("file-list"), entries.length ? "No matching files." : "A fresh start.", "Create a folder, add a note, or upload a file.");
  for (const item of matching.sort((a, b) => Number(b.directory) - Number(a.directory))) {
    const node = row(filename(item.path), item.directory ? "Folder" : item.path);
    node.prepend(el("span", item.directory ? "▱" : "▤", "file-icon"));
    const actions = el("div", undefined, "row-actions");
    if (item.directory) {
      actions.append(button("Open", () => { folder = item.path; return loadFiles(); }));
      actions.append(button("Zip", () => smallForm("Create archive", "Save archive as", filename(item.path) + ".zip", (name) => runTool("Archive " + item.path, "files.archive", {path: item.path, destination: join(name)}))));
    } else {
      actions.append(button("Preview", () => previewFile(item.path)), button("Download", () => download(item.path)));
      if (item.path.toLowerCase().endsWith(".zip")) actions.append(button("Extract", () => smallForm("Extract archive", "Destination folder", filename(item.path).slice(0, -4), (name) => runTool("Extract " + item.path, "files.extract", {path: item.path, destination: join(name)}))));
      actions.append(button("Move", () => smallForm("Move or rename file", "New workspace path", item.path, (destination) => runTool("Move " + item.path, "files.move", {source: item.path, destination}))));
      actions.append(button("Delete", () => runTool("Delete " + item.path, "files.trash", {path: item.path})));
    }
    node.append(actions); $("file-list").append(node);
  }
}
async function previewFile(path) {
  const result = await api("/api/file?path=" + encodeURIComponent(path));
  editorPath = path;
  const office = /\.(pdf|docx|xlsx|pptx)$/i.test(path);
  $("editor-title").textContent = filename(path);
  $("editor-content").value = result.content;
  $("editor-content").readOnly = office;
  $("save-note").hidden = office;
  $("editor-hint").textContent = office ? "Text preview (up to 30,000 characters). Download to open the original document." : "Saving replaces this file after approval and keeps a recovery checkpoint.";
  $("file-editor").hidden = false;
  $("file-editor").scrollIntoView({behavior: "smooth", block: "start"});
}
async function download(path) {
  const response = await fetch("/api/download?path=" + encodeURIComponent(path), {headers: {"X-Aura-Token": token}});
  if (!response.ok) { const result = await response.json(); throw new Error(result.error); }
  const url = URL.createObjectURL(await response.blob()), link = el("a");
  link.href = url; link.download = filename(path); document.body.append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
function smallForm(title, label, initial, handler) {
  $("small-title").textContent = title;
  $("small-label").firstChild.textContent = label;
  $("small-input").value = initial;
  smallHandler = handler; $("form-dialog").showModal(); $("small-input").focus();
}
function plan(goal, steps) { return {goal, steps: steps.map(([tool, args], index) => ({id: "step" + (index + 1), tool, arguments: args}))}; }
function runTool(request, tool, args, after) { return submit({request, plan: plan(request, [[tool, args]])}, after); }
async function submit(options, after) {
  const result = await api("/api/jobs", options);
  if (after) callbacks.set(result.id, after);
  if (!options.listen) message("user", options.request || "Run reviewed plan");
  toast(options.listen ? "Listening to your microphone…" : "Task started. You can follow progress or press Stop.");
  return result;
}
function renderWorkflow(job) {
  const box = $("workflow"); box.hidden = false;
  box.replaceChildren(el("h2", job.status === "ready" ? "Review your plan" : "Workflow · " + job.status.replaceAll("_", " ")), el("p", job.request, "muted"));
  const steps = job.plan?.steps || [];
  if (!steps.length) box.append(el("p", job.plan?.answer || "AURA is preparing the next step.", "muted"));
  for (const [index, step] of steps.entries()) {
    const done = job.events.some((event) => event.step_id === step.id && event.status === "step_completed");
    const node = el("div", undefined, "workflow-step");
    node.append(el("span", done ? "✓" : index + 1, "step-number"), el("span", toolLabels[step.tool] || step.tool));
    const detail = el("details"), summary = el("summary", "Details");
    detail.append(summary, el("pre", JSON.stringify(step.arguments, null, 2))); node.append(detail); box.append(node);
  }
  if (job.status === "ready") {
    const actions = el("div", undefined, "workflow-actions");
    actions.append(button("Run this plan", () => submit({request: job.request, preview_id: job.id}), "button primary")); box.append(actions);
  }
  if (job.run_id) box.append(el("p", "Saved run: " + job.run_id, "muted"));
}
async function poll() {
  try {
    const data = await api("/api/state");
    $("connection-banner").hidden = true;
    currentJob = data.jobs.find((job) => activeStates.has(job.status)) || null;
    $("stop-task").hidden = !currentJob;
    $("job-banner").hidden = !currentJob;
    if (currentJob) {
      $("job-banner").replaceChildren(el("strong", currentJob.status === "awaiting_approval" ? "Waiting for your approval. " : currentJob.status === "planning" ? "Preparing a plan. " : currentJob.status === "listening" ? "Listening. " : "Working. "),
        document.createTextNode(currentJob.request || "Voice input"), button("View progress →", () => navigate("chat")));
    }
    const last = data.jobs.at(-1);
    if (last && JSON.stringify(last) !== latestJob) { renderWorkflow(last); latestJob = JSON.stringify(last); }
    const pending = currentJob?.approval;
    if (pending && approval?.id !== pending.id) {
      if ($("form-dialog").open) $("form-dialog").close();
      approval = {...pending, jobId: currentJob.id};
      $("approval-title").textContent = toolLabels[pending.tool] || pending.tool;
      $("approval-details").textContent = JSON.stringify(pending.arguments, null, 2);
      if (!$("approval-dialog").open) $("approval-dialog").showModal();
    } else if (!pending && $("approval-dialog").open) { $("approval-dialog").close(); approval = null; }
    for (const job of data.jobs) {
      if (activeStates.has(job.status) || finished.has(job.id)) continue;
      finished.add(job.id);
      if (job.status === "transcribed") {
        navigate("chat"); $("prompt").value = job.answer; $("prompt").focus(); toast("Voice transcribed. Review it, then send.");
      } else if (job.status === "ready") {
        navigate("chat"); toast("Your plan is ready to review.");
      } else {
        message("assistant", job.answer || job.error || "Task " + job.status + ".");
        toast(job.status === "completed" ? "Task completed. Results are saved in Activity." : (job.error || "Task " + job.status + ". See Activity for details."), job.status !== "completed");
        await refreshView();
        if (job.status === "completed" && callbacks.has(job.id)) await guard(() => callbacks.get(job.id)(job));
      }
      callbacks.delete(job.id);
    }
    $("notices").replaceChildren(...data.notices.map((notice) => el("div", notice.message, "notice")));
  } catch (error) {
    $("connection-banner").hidden = false;
    $("connection-banner").textContent = "Connection interrupted. Keep the AURA launcher open. " + error.message;
  } finally { setTimeout(poll, currentJob ? 800 : 2000); }
}
async function decide(decision) {
  if (!approval) return;
  await api("/api/approve", {job_id: approval.jobId, approval_id: approval.id, decision});
  $("approval-dialog").close(); approval = null;
}
async function loadSettings() {
  const settings = await api("/api/settings");
  for (const [key, value] of Object.entries(settings)) {
    const field = $("settings-form").elements.namedItem(key);
    if (!field) continue;
    if (field.type === "checkbox") field.checked = value; else field.value = value ?? "";
  }
  $("greeting").textContent = settings.user_name ? "Ready when you are, " + settings.user_name + "." : "Your workspace, ready.";
  settingsLoaded = true;
}
async function health() {
  try {
    const data = await api("/api/health");
    const ready = data.model.reachable && data.model.installed;
    const text = data.offline ? "Local tools mode" : ready ? "Local AI ready" : "Local AI unavailable";
    $("health-badge").textContent = text; $("health-badge").classList.toggle("warning", !ready);
    $("model-connection").textContent = text + (ready || data.offline ? "" : " · Start Ollama and check the model in Settings");
    $("microphone").disabled = !data.voice;
    $("microphone").title = data.voice ? "Record a short voice message" : "Install AURA's voice dependencies first";
    for (const option of $("document-format").options) option.disabled = !data.documents["." + option.value];
  } catch (error) { $("health-badge").textContent = "Connection unavailable"; }
  setTimeout(health, 45000);
}
function form(id, handler) {
  $(id).addEventListener("submit", (event) => {
    event.preventDefault(); const node = event.currentTarget;
    guard(async () => {
      const controls = [...node.querySelectorAll('button[type="submit"]')];
      controls.forEach((control) => { control.disabled = true; });
      try { await handler(Object.fromEntries(new FormData(node)), node); }
      finally { controls.forEach((control) => { control.disabled = false; }); }
    });
  });
}
for (const [id, title] of Object.entries(routes)) {
  const link = el("a", undefined, "nav-item"); link.href = "#" + id;
  const symbol = el("span", symbols[id]); symbol.setAttribute("aria-hidden", "true");
  link.append(symbol, el("span", title)); $("navigation").append(link);
}
const shortcuts = [["tasks", "Plan your day", "Tasks, deadlines and events"], ["research", "Explore a topic", "Sources and cited reports"], ["files", "Organize your files", "A place for your project"], ["documents", "Create a document", "Turn notes into a report"]];
for (const [id, title, detail] of shortcuts) {
  const node = button("", () => navigate(id), "quick");
  node.append(el("span", symbols[id], "stat-symbol"), el("strong", title), el("p", detail)); $("quick-actions").append(node);
}
document.addEventListener("click", (event) => {
  const destination = event.target.closest("[data-navigate]");
  if (destination) navigate(destination.dataset.navigate);
  const suggestion = event.target.closest("[data-prompt]");
  if (suggestion) { $("prompt").value = suggestion.dataset.prompt; $("prompt").focus(); }
});
window.addEventListener("hashchange", () => navigate(location.hash.slice(1)));
$("mobile-menu").addEventListener("click", () => {
  document.querySelector(".sidebar").classList.toggle("open");
  syncSidebar();
});
function syncSidebar() {
  const sidebar = document.querySelector(".sidebar");
  const open = sidebar.classList.contains("open");
  sidebar.inert = window.innerWidth <= 760 && !open;
  $("mobile-menu").setAttribute("aria-expanded", String(open));
}
window.addEventListener("resize", syncSidebar);
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") { document.querySelector(".sidebar").classList.remove("open"); syncSidebar(); }
});
$("new-task").addEventListener("click", () => { navigate("chat"); $("prompt").focus(); });
$("stop-task").addEventListener("click", () => guard(async () => {
  if (currentJob) await api("/api/cancel", {job_id: currentJob.id});
  toast("Stopping before the next action. Completed changes remain in Activity.");
}));
form("chat-form", async () => {
  const request = $("prompt").value.trim(); if (!request) return;
  await submit({request}); $("prompt").value = "";
});
$("prompt").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); $("chat-form").requestSubmit(); }
});
$("preview-task").addEventListener("click", () => guard(() => submit({request: $("prompt").value.trim(), preview: true})));
$("microphone").addEventListener("click", () => guard(() => submit({listen: true})));
$("approve-action").addEventListener("click", () => guard(() => decide(true)));
$("deny-action").addEventListener("click", () => guard(() => decide(false)));
$("approval-dialog").addEventListener("cancel", (event) => { event.preventDefault(); guard(() => decide(false)); });
form("task-form", async (data, node) => { await runTool("Add task: " + data.title, "productivity.add_task", data); node.reset(); });
form("event-form", async (data, node) => {
  await runTool("Add event: " + data.title, "calendar.add_event", {title: data.title, start: new Date(data.start).toISOString(), duration_minutes: Number(data.duration)}); node.reset();
});
$("show-completed").addEventListener("change", () => guard(loadTasks));
$("export-calendar").addEventListener("click", () => guard(() => {
  const path = "calendar/aura-" + Date.now() + ".ics";
  return runTool("Export local calendar", "calendar.export", {path}, () => download(path));
}));
$("file-filter").addEventListener("input", renderFiles);
$("new-folder").addEventListener("click", () => smallForm("New folder", "Folder name", "", (name) => runTool("Create folder " + name, "files.mkdir", {path: join(name)})));
$("new-note").addEventListener("click", () => smallForm("New note", "Filename", "notes.md", (name) => {
  const path = join(name);
  return runTool("Create note " + name, "files.write", {path, content: ""}, () => previewFile(path));
}));
$("small-cancel").addEventListener("click", () => $("form-dialog").close());
form("small-form", async () => { await smallHandler($("small-input").value.trim()); $("form-dialog").close(); });
$("upload-file").addEventListener("click", () => $("file-picker").click());
$("file-picker").addEventListener("change", () => guard(async () => {
  const file = $("file-picker").files[0]; $("file-picker").value = ""; if (!file) return;
  if (file.size > 5000000) throw new Error("Choose a file smaller than 5 MB.");
  const data = await new Promise((resolve, reject) => {
    const reader = new FileReader(); reader.onload = () => resolve(reader.result.split(",")[1]);
    reader.onerror = () => reject(new Error("Could not read the selected file.")); reader.readAsDataURL(file);
  });
  await runTool("Upload " + file.name, "files.import", {path: join(file.name), data});
}));
$("close-editor").addEventListener("click", () => { $("file-editor").hidden = true; editorPath = null; });
$("save-note").addEventListener("click", () => guard(() => runTool("Save " + editorPath, "files.write", {path: editorPath, content: $("editor-content").value, overwrite: true})));
$("duplicates").addEventListener("click", () => guard(async () => { navigate("chat"); await runTool("Find duplicate files", "files.duplicates", {}); }));
form("research-form", async (data) => {
  const urls = data.urls.split(/\s+/).filter(Boolean);
  if (urls.length > 5 || urls.some((url) => !/^https?:\/\//i.test(url))) throw new Error("Provide up to five HTTP or HTTPS source URLs.");
  const steps = urls.length ? [] : [["research.search", {query: data.topic, limit: 5}]];
  const collection = steps.length + 1;
  steps.push(["research.collect", {urls: urls.length ? urls : {$ref: "step1.urls"}}]);
  steps.push(["research.summarize", {topic: data.topic, sources: {$ref: "step" + collection + ".sources"}}]);
  steps.push(["files.write", {path: data.path, content: {$ref: "step" + (collection + 1) + ".content"}}]);
  await submit({request: "Research: " + data.topic, plan: plan(data.topic, steps)}); navigate("chat");
});
form("document-form", async (data) => {
  if (!/^[^<>:"/\\|?*\x00-\x1f]+$/.test(data.filename)) throw new Error("Use a filename without slashes or special path characters.");
  const suffix = "." + data.format;
  const path = "documents/" + data.filename.replace(/\.(docx|pdf|pptx|xlsx)$/i, "") + suffix;
  await runTool("Create document: " + data.title, "documents.create", {path, title: data.title, sections: [{body: data.body, table: data.table}]}, () => {
    folder = "documents"; navigate("files"); return previewFile(path);
  });
});
$("refresh-activity").addEventListener("click", () => guard(loadActivity));
form("settings-form", async (data, node) => {
  const values = {...data, offline: node.elements.offline.checked, reminders_enabled: node.elements.reminders_enabled.checked,
    allow_model_download: node.elements.allow_model_download.checked, microphone: data.microphone === "" ? null : Number(data.microphone), language: data.language || null};
  await api("/api/settings", values);
  finished.clear(); latestJob = null; folder = "."; editorPath = null; $("file-editor").hidden = true;
  $("messages").replaceChildren();
  await loadHistory(); await loadSettings(); toast("Settings saved.");
});
async function loadHistory() {
  const history = await api("/api/history");
  $("messages").replaceChildren();
  if (!history.messages.length) message("assistant", "Welcome. Describe a task, or use a guided shortcut. I’ll show you the result and keep a record of each action.");
  for (const item of history.messages) message(item.role, item.content);
}
async function start() {
  const [, , state] = await Promise.all([loadHistory(), loadSettings(), api("/api/state")]);
  for (const job of state.jobs) if (!activeStates.has(job.status)) finished.add(job.id);
  if (!settingsLoaded) toast("Check your settings before starting.", true);
  navigate(location.hash.slice(1) || "home", false);
  health(); poll();
}
guard(start);
