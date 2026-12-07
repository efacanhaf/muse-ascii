import { parsePack, decodeFrame, frameAt, drawCells } from "./pack.js";
import { hudSvg } from "./hud.js";

const $ = (s) => document.querySelector(s);
const CELLS = [6, 5, 4, 3, 2, 1];
const state = {
  boards: [], board: null, avatars: [], avatar: null, device: null,
  showHud: true, clip: 0, cells: new Set([5, 4, 3]), fps: 24, style: "passthru", palette: "original", brightness: 1, zoom: 1,
  previews: new Map(),   // cell -> { level, canvasEl, image, buf, key, size }
  gen: 0,
};

async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "content-type": "application/json" }, ...opts });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.headers.get("content-type")?.includes("json") ? r.json() : r.arrayBuffer();
}

function toast(msg, frac = null, kind = "") {
  const t = $("#toast");
  t.hidden = false;
  t.className = kind;
  t.querySelector(".msg").textContent = msg;
  t.querySelector(".bar i").style.width = frac == null ? "0" : `${Math.round(frac * 100)}%`;
  if (kind) setTimeout(() => { if (t.className === kind) t.hidden = true; }, kind === "err" ? 9000 : 4000);
}

async function waitJob(job, label, quiet = false) {
  if (job.state === "done") return job.result;
  for (;;) {
    await new Promise((r) => setTimeout(r, 400));
    job = await api(`/api/jobs/${job.id}`);
    if (!quiet) toast(`${label}: ${job.message}`, job.progress);
    if (job.state === "done") return job.result;
    if (job.state === "error") throw new Error(job.error);
  }
}

// ---- gadget -------------------------------------------------------------------------------
const STEPS = [
  ["firmware", "Muse firmware running"],
  ["export", "muse-ascii firmware (can export the avatar)"],
  ["paired", "Paired in the Muse app"],
  ["online", "Online with Muse"],
];
let pollTimer = null, busyJob = false;

async function scan() {
  if (busyJob) return;
  $("#device-pill").textContent = "scanning USB…";
  let s;
  try { s = await api("/api/setup"); } catch (e) { $("#device-pill").textContent = e.message; return; }
  state.setup = s;
  state.device = s.device || null;
  renderDevice();
  renderSetup();
  if (s.board && s.board !== state.board?.id) { $("#board").value = s.board; selectBoard(s.board); }
  clearTimeout(pollTimer);
  if (["pair", "wait"].includes(s.next)) pollTimer = setTimeout(scan, 5000);
}

function renderSetup() {
  const s = state.setup || {};
  const steps = s.steps || {};
  $("#steps").innerHTML = STEPS.map(([k, label]) =>
    `<li class="${steps[k] ? "done" : ""}">${steps[k] ? "✓" : "○"} ${label}</li>`).join("");
  const p = $("#setup-panel");
  $("#export").disabled = s.next !== "ready";
  if (s.next === "plug") {
    p.innerHTML = `<p class="muted small">Plug the board in with a USB data cable, then scan.</p>`;
  } else if (s.next === "free") {
    p.innerHTML = `<p class="warn small">${s.error}</p>`;
  } else if (s.next === "install") {
    const opts = state.boards.map((b) => `<option value="${b.id}" ${b.id === (s.board || state.board?.id) ? "selected" : ""}>${b.name}</option>`).join("");
    p.innerHTML = `<p class="small">${s.device ? "This board runs Muse firmware that can't export the avatar." :
        `${s.port || "The board"} doesn't answer as a Muse gadget (blank, or other firmware).`} Install the muse-ascii firmware:</p>
      <label>Board <select id="inst-board">${opts}</select></label>
      <label class="check"><input type="checkbox" id="inst-erase" ${s.device ? "" : "checked"}>
        Erase the whole flash first — needed if it ran other firmware. Erases that firmware, pairing and Wi-Fi. Back it up first if you may want it back.</label>
      <div id="chip" class="muted small"></div>
      <div class="row"><button id="identify">Identify chip</button><button id="install" class="primary">Install firmware</button></div>`;
    $("#identify").onclick = identifyChip;
    $("#install").onclick = installFirmware;
  } else if (s.next === "pair") {
    p.innerHTML = `<div class="pairing"><b>Pair it in the Muse app</b><ol class="small">
      <li>Set the SDK token below if you haven't.</li>
      <li>In the Muse app, add a gadget and pick <b>${s.device?.name || "MuseGadget-…"}</b>.</li>
      <li>Choose your Wi-Fi when the app asks.</li>
      <li>When the gadget asks to confirm, press its <b>BOOT</b> button.</li></ol>
      <span class="muted small">Waiting for the pairing… (checks every 5 s)</span></div>`;
  } else if (s.next === "wait") {
    p.innerHTML = `<p class="muted small">Paired. Waiting for it to get online with Muse (Wi-Fi)…</p>`;
  } else {
    p.innerHTML = "";
  }
}

async function identifyChip() {
  const port = state.setup.port;
  $("#chip").textContent = "asking the chip (the board restarts)…";
  try {
    const c = await waitJob(await api("/api/identify", { method: "POST", body: JSON.stringify({ port }) }), "identify", true);
    $("#chip").textContent = `${c.chip} · ${c.flash_mb} MB flash · ${c.psram_mb} MB PSRAM · ${c.mac}`;
  } catch (e) { $("#chip").textContent = e.message; }
}

async function installFirmware() {
  const port = state.setup.port, board = $("#inst-board").value, erase = $("#inst-erase").checked;
  const b = state.boards.find((x) => x.id === board);
  if (!confirm(`Install the muse-ascii firmware for ${b.name} on ${port}?` +
      (erase ? "\n\nThe WHOLE flash is erased first: the firmware on it, pairing and Wi-Fi are lost." : ""))) return;
  busyJob = true;
  try {
    await waitJob(await api("/api/install", { method: "POST", body: JSON.stringify({ port, board, erase }) }), "install");
    toast("firmware installed — now the SDK token and pairing", 1, "ok");
  } catch (e) { toast(e.message, null, "err"); }
  busyJob = false;
  scan();
}

async function saveToken() {
  const port = state.setup?.port, token = $("#token").value;
  if (!port) return toast("no gadget to send it to", null, "err");
  try {
    await api("/api/token", { method: "POST", body: JSON.stringify({ port, token }) });
    $("#token").value = "";
    toast("token stored; the gadget restarts with it", 1, "ok");
    setTimeout(scan, 8000);
  } catch (e) { toast(e.message, null, "err"); }
}

function renderDevice() {
  const d = state.device, pill = $("#device-pill");
  document.querySelectorAll('.card button[data-ready="1"]').forEach((b) => { b.disabled = !(d && d.board); });
  if (!d) { const s = state.setup || {}; pill.textContent = s.port ? `${s.port}: no Muse firmware` : "no gadget on USB"; pill.className = "pill bad"; $("#device").textContent = ""; return; }
  if (d.busy || d.error) { pill.textContent = d.busy ? `${d.port}: busy` : `${d.port}: no Muse firmware`; pill.className = "pill bad"; $("#device").textContent = ""; return; }
  pill.textContent = `${d.name || d.port} · ${d.link || "?"}`;
  pill.className = d.link === "Online" ? "pill ok" : "pill bad";
  $("#device").innerHTML = `<dl><dt>port</dt><dd>${d.port}</dd><dt>board</dt><dd>${d.board}</dd>
    <dt>name</dt><dd>${d.name}</dd><dt>wi-fi</dt><dd>${d.wifi}</dd><dt>muse</dt><dd>${d.link}</dd>
    <dt>firmware</dt><dd>${d.firmware}</dd></dl>`;
}

async function exportAvatar() {
  $("#export").disabled = true;
  try {
    const rev = await waitJob(await api("/api/export", { method: "POST", body: JSON.stringify({}) }), "export");
    toast("avatar exported", 1, "ok");
    await loadAvatars(rev);
  } catch (e) { toast(e.message, null, "err"); }
  $("#export").disabled = false;
}

// ---- avatar / board -------------------------------------------------------------------------
async function loadAvatars(select) {
  state.avatars = await api("/api/avatars");
  const sel = $("#avatar");
  sel.innerHTML = state.avatars.map((a) => `<option value="${a.revision}">${a.demo ? "Demo avatar" :
    `Your avatar · ${a.revision.slice(0, 8)}`} · ${a.kinds.join(", ")}</option>`).join("")
    || `<option value="">no export yet: export from the gadget</option>`;
  if (select) sel.value = select;
  state.avatar = sel.value || null;
  $("#demo-note").hidden = state.avatar !== "demo";
  showOriginal();
  rebuild();
}

function showOriginal() {
  const v = $("#original");
  if (!state.avatar) { v.removeAttribute("src"); return; }
  v.src = `/api/avatars/${state.avatar}/${state.clip ? "working" : "idle"}.png`;
}

function selectBoard(id) {
  state.board = state.boards.find((b) => b.id === id);
  const b = state.board;
  $("#board-note").textContent = `${b.screen_w}×${b.screen_h}${b.round ? " round" : ""} · avatar ${b.canvas}px · ` +
    `${(b.slot_bytes / 1048576).toFixed(1)} MB for the pack` + (b.verified ? " · verified" : " · not verified on hardware");
  rebuild();
}

// ---- previews ---------------------------------------------------------------------------
function cardFor(cell) {
  const b = state.board, z = state.zoom;
  const card = document.createElement("div");
  card.className = "card";
  const dev = document.createElement("div");
  dev.className = "device" + (b.round ? " round" : "");
  dev.style.width = `${b.screen_w * z}px`; dev.style.height = `${b.screen_h * z}px`;
  const ringD = Math.min(b.screen_w, b.screen_h) - 8;
  const ring = document.createElement("div");
  ring.className = "ring";
  Object.assign(ring.style, { width: `${ringD * z}px`, height: `${ringD * z}px`,
    left: `${(b.screen_w - ringD) / 2 * z}px`, top: `${(b.screen_h - ringD) / 2 * z}px` });
  const cv = document.createElement("canvas");
  cv.width = cv.height = b.canvas;
  Object.assign(cv.style, { width: `${b.canvas * z}px`, height: `${b.canvas * z}px`,
    left: `${(b.screen_w - b.canvas) / 2 * z}px`, top: `${(b.screen_h - b.canvas) / 2 * z}px` });
  const busy = document.createElement("div");
  busy.className = "busy"; busy.textContent = `building ${cell} px…`;
  const hud = hudSvg(b);
  hud.style.display = state.showHud ? "" : "none";
  ring.style.display = state.showHud ? "none" : "";
  dev.append(ring, cv, busy, hud);
  const meta = document.createElement("div");
  meta.className = "meta";
  meta.innerHTML = `<b>${cell} px</b> cells · ${state.style}`;
  const flash = document.createElement("button");
  flash.className = "primary"; flash.textContent = "Flash to gadget"; flash.disabled = true;
  card.append(dev, meta, flash);
  return { card, cv, busy, meta, flash };
}

async function rebuild() {
  const gen = ++state.gen;
  const box = $("#previews");
  box.innerHTML = "";
  state.previews.clear();
  if (!state.board || !state.avatar) {
    box.innerHTML = `<p class="muted">Export an avatar from the gadget (or pick one) and a board.</p>`;
    return;
  }
  const cells = CELLS.filter((c) => state.cells.has(c));
  const ui = cells.map((c) => [c, cardFor(c)]);
  ui.forEach(([, u]) => box.append(u.card));
  for (const [cell, u] of ui) {
    try {
      const job = await api("/api/packs", { method: "POST", body: JSON.stringify({
        avatar: state.avatar, board: state.board.id, style: state.style, palette: state.palette,
        levels: [{ cell, fps: state.fps, working: true }] }) });
      const key = await waitJob(job, `${cell} px`, true);
      if (gen !== state.gen) return;
      const buf = await api(`/api/packs/${key}`);
      const pack = parsePack(buf);
      const level = pack.levels[0];
      const ctx = u.cv.getContext("2d");
      state.previews.set(cell, { level, ctx, image: ctx.createImageData(pack.canvas, pack.canvas),
        cells: new Uint16Array(level.cols * level.rows), canvas: pack.canvas, last: -1 });
      u.busy.remove();
      const fits = pack.size <= state.board.slot_bytes;
      // Size grows about linearly with the frame rate: the highest offered rate that fits.
      const fitFps = [24, 12, 8, 6, 4, 2].find((f) => pack.size * f / state.fps <= state.board.slot_bytes * 0.97);
      u.meta.innerHTML = `<b>${cell} px</b> · ${state.style} · ${level.cols}×${level.rows} cells · ${level.clips[0].fps} fps<br>` +
        `<span class="${fits ? "" : "warn"}">${(pack.size / 1048576).toFixed(2)} MB of ${(state.board.slot_bytes / 1048576).toFixed(1)} MB</span>` +
        (fits ? "" : `<br><span class="warn">too big for the gadget${fitFps ? ` · fits at ${fitFps} fps` : ""}</span>`);
      u.flash.dataset.ready = fits ? "1" : "";
      u.flash.disabled = !fits || !state.device || !state.device.board;
      if (!fits) u.flash.textContent = "Doesn't fit";
      u.flash.onclick = () => flashPack(key, cell);
    } catch (e) {
      u.busy.textContent = e.message;
    }
  }
}

async function flashPack(key, cell) {
  if (!confirm(`Write the ${cell} px pack to ${state.device.name} (${state.device.port})? Firmware, pairing and Wi-Fi stay as they are.`)) return;
  try {
    const r = await waitJob(await api("/api/flash", { method: "POST", body: JSON.stringify({ key }) }), "flash");
    toast(`written to ${r.port} (${(r.bytes / 1048576).toFixed(2)} MB), the gadget restarts`, 1, "ok");
  } catch (e) { toast(e.message, null, "err"); }
}

function tick(now) {
  const t = now / 1000;
  for (const p of state.previews.values()) {
    const clip = p.level.clips[state.clip];
    const f = frameAt(clip, t);
    const key = f * 10 + state.clip + state.brightness * 1000;
    if (key !== p.last) {
      p.last = key;
      decodeFrame(p.level, state.clip, f, p.cells);
      drawCells(p.level, p.cells, p.canvas, p.image, state.brightness);
      p.ctx.putImageData(p.image, 0, 0);
    }
  }
  requestAnimationFrame(tick);
}

// ---- controls ---------------------------------------------------------------------------
function seg(id, fn) {
  $(id).addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    $(id).querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
    fn(b.dataset.v);
  });
}

async function init() {
  state.boards = await api("/api/boards");
  const looks = await api("/api/looks");
  $("#style").innerHTML = Object.keys(looks.styles).map((s) => `<option>${s}</option>`).join("");
  $("#palette").innerHTML = looks.palettes.map((p) => `<option>${p}</option>`).join("");
  $("#style-note").textContent = looks.styles[state.style];
  $("#style").onchange = (e) => { state.style = e.target.value; $("#style-note").textContent = looks.styles[state.style]; rebuild(); };
  $("#palette").onchange = (e) => { state.palette = e.target.value; rebuild(); };
  $("#board").innerHTML = state.boards.map((b) => `<option value="${b.id}">${b.name}${b.verified ? "" : " (unverified)"}</option>`).join("");
  $("#board").onchange = (e) => selectBoard(e.target.value);
  $("#cells").innerHTML = CELLS.map((c) => `<button data-c="${c}" class="${state.cells.has(c) ? "on" : ""}">${c}px</button>`).join("");
  $("#cells").onclick = (e) => {
    const b = e.target.closest("button"); if (!b) return;
    const c = +b.dataset.c;
    state.cells.has(c) ? state.cells.delete(c) : state.cells.add(c);
    b.classList.toggle("on");
    rebuild();
  };
  $("#fps").onchange = (e) => { state.fps = +e.target.value; rebuild(); };
  $("#brightness").oninput = (e) => { state.brightness = +e.target.value; };
  $("#avatar").onchange = (e) => { state.avatar = e.target.value; $("#demo-note").hidden = state.avatar !== "demo"; showOriginal(); rebuild(); };
  seg("#clip", (v) => { state.clip = +v; showOriginal(); });
  seg("#zoom", (v) => { state.zoom = +v; rebuild(); });
  $("#scan").onclick = scan;
  $("#hud-show").onchange = (e) => {
    state.showHud = e.target.checked;
    document.querySelectorAll(".device svg.hud").forEach((s) => { s.style.display = state.showHud ? "" : "none"; });
    document.querySelectorAll(".device .ring").forEach((r) => { r.style.display = state.showHud ? "none" : ""; });
  };
  $("#token-save").onclick = saveToken;
  $("#export").onclick = exportAvatar;
  state.board = state.boards[0];
  selectBoard(state.board.id);
  await loadAvatars();
  requestAnimationFrame(tick);
  scan();
}

init().catch((e) => toast(e.message, null, "err"));
