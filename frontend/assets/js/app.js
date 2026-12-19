"use strict";
/* GoldDesign 1.1 — رابط کاربری.
   همهٔ پیام‌ها، زمان‌ها و عددها از پاسخ واقعی Backend یا رویدادهای واقعی رابط می‌آیند؛
   هیچ درصد پیشرفت یا پیام ساختگی تولید نمی‌شود. تنها تأخیر عمدی، «حداقل زمان نمایش مراحل»
   (MIN_TOTAL_MS) است که پس از رسیدن پاسخ واقعی و فقط برای خوانایی روند اعمال می‌شود. */

const $ = (id) => document.getElementById(id);
const SVG_NS = "http://www.w3.org/2000/svg";
const REDUCED = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const MIN_TOTAL_MS = 1800;          // حداقل زمان نمایش کل روند تحلیل (از لحظهٔ کلیک)
const MAX_FILE_BYTES = 20 * 1024 * 1024;

const state = {
  file: null, token: 0, geometry: null, geoController: null, busy: false,
  materials: {}, elements: [], elementsById: {}, catalog: [], catalogLoaded: false,
  composition: [], lastAlloy: null, selectedMaterialId: null,
};

/* ---------------- ابزارهای عمومی ---------------- */
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "text") el.textContent = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  kids.flat().forEach((c) => { if (c != null && c !== false) el.append(c.nodeType ? c : document.createTextNode(c)); });
  return el;
}
const nf = (v, max = 4, min = 0) => Number.isFinite(Number(v)) && v !== null && v !== ""
  ? new Intl.NumberFormat("en-US", { maximumFractionDigits: max, minimumFractionDigits: min, useGrouping: false }).format(Number(v)) : "—";
const msText = (v) => (Number.isFinite(Number(v)) ? `${nf(v, 1, 1)} ms` : "");
// ایزوله‌کردن عدد و واحد لاتین داخل متن راست‌به‌چپ تا ترتیب «15.5 g/cm³» به‌هم نریزد.
const bidi = (t) => String(t).replace(/[A-Za-z0-9][A-Za-z0-9.,²³\/×+−\-%· ]*[A-Za-z0-9²³%]|[0-9]/g, (m) => `\u2066${m}\u2069`);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const nextFrame = () => new Promise((r) => requestAnimationFrame(() => r()));
const normalize = (s) => String(s ?? "").toLowerCase().replace(/ي/g, "ی").replace(/ك/g, "ک").replace(/[\u200c\u200f\u200e]/g, "").trim();
const CLOCK = new Intl.DateTimeFormat("en-GB", { hour12: false, hour: "2-digit", minute: "2-digit", second: "2-digit" });
const RISK_LABELS = { low: "پایین", medium: "متوسط", high: "بالا", unknown: "نامشخص" };
const CATEGORY_LABELS = { precious_metal: "فلز گران‌بها", base_metal: "فلز پایه / آلیاژی" };
const KIND_LABELS = { standard: "استاندارد", custom: "سفارشی", calculated: "محاسبه‌شده" };

class ApiError extends Error {
  constructor(message, { stage = null, items = [], status = null } = {}) {
    super(message); this.stage = stage; this.items = items; this.status = status;
  }
}

async function api(url, options = {}) {
  let response;
  try { response = await fetch(url, options); }
  catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError("ارتباط با سرور محلی برقرار نشد. اجرای سرور را بررسی کنید.");
  }
  const responseText = await response.text();
  const isJson = (response.headers.get("content-type") || "").includes("application/json");
  let data = null;
  if (isJson && responseText) {
    try { data = JSON.parse(responseText); } catch { data = null; }
  }
  if (!response.ok) {
    let diagnosticBody = responseText;
    if (isJson && data) {
      const sensitiveKeys = new Set(["composition", "components", "input", "body"]);
      const redactSensitive = (value) => {
        if (Array.isArray(value)) return value.map(redactSensitive);
        if (!value || typeof value !== "object") return value;
        return Object.fromEntries(Object.entries(value).map(([key, item]) => [
          key,
          sensitiveKeys.has(key.toLowerCase()) ? "[redacted]" : redactSensitive(item),
        ]));
      };
      diagnosticBody = JSON.stringify(redactSensitive(data));
    }
    console.error("[GoldDesign API] HTTP error", {
      url: response.url || url,
      status: response.status,
      statusText: response.statusText,
      responseBody: diagnosticBody,
    });
    const detail = data?.detail;
    let message = "درخواست ناموفق بود.";
    let items = [];
    if (typeof detail === "string") message = detail;
    else if (Array.isArray(detail)) message = "ورودی نامعتبر است: " + detail.map((d) => `${(d.loc || []).slice(-1)[0] ?? ""}: ${d.msg}`).join(" | ");
    else if (detail?.errors) { message = detail.errors.join(" | "); items = detail.error_items || []; }
    else {
      const bodyMessage = String(responseText || response.statusText || "پاسخ خالی است.").trim().slice(0, 400);
      message = `خطای HTTP ${response.status}: ${bodyMessage}`;
    }
    throw new ApiError(message, { stage: response.headers.get("X-GD-Stage"), items, status: response.status });
  }
  return data;
}

/* ---------------- گزارش عملیات (لاگ واقعی) ---------------- */
const logEntries = [];
let logFilter = "all";
function log(message, level = "info") {
  const entry = { time: new Date(), message: bidi(message), level };
  logEntries.push(entry);
  if (logEntries.length > 500) logEntries.shift();
  renderLog();
}
window.goldDesignLog = log;
function renderLog() {
  const box = $("log");
  const counts = { all: logEntries.length, warn: 0, error: 0 };
  logEntries.forEach((e) => { if (e.level === "warn") counts.warn++; if (e.level === "error") counts.error++; });
  $("cnt-all").textContent = counts.all; $("cnt-warn").textContent = counts.warn; $("cnt-error").textContent = counts.error;
  const shown = logEntries.filter((e) => logFilter === "all" || e.level === logFilter);
  box.replaceChildren();
  if (!shown.length) box.append(h("div", { class: "log-empty", text: logEntries.length ? "پیامی در این دسته نیست." : "گزارشی ثبت نشده است. با انتخاب فایل DXF، رویدادها اینجا ثبت می‌شوند." }));
  const tag = { info: "info", ok: "ok", warn: "warn", error: "err" };
  shown.forEach((e) => box.append(h("div", { class: `ln ${e.level}` }, h("time", { text: CLOCK.format(e.time) }), h("span", { class: "lv", text: tag[e.level] || "info" }), h("span", { class: "tx", text: e.message }))));
  box.scrollTop = box.scrollHeight;
}
document.querySelectorAll(".log-tools [data-filter]").forEach((b) => b.addEventListener("click", () => {
  logFilter = b.dataset.filter;
  document.querySelectorAll(".log-tools [data-filter]").forEach((x) => x.classList.toggle("is-on", x === b));
  renderLog();
}));
$("clear-log-btn").addEventListener("click", () => { logEntries.length = 0; renderLog(); });

/* ---------------- مراحل تحلیل ---------------- */
const STAGES = [
  { id: "read", title: "دریافت و بررسی فایل DXF" },
  { id: "entities", title: "شناسایی موجودیت‌های هندسی" },
  { id: "contours", title: "بررسی کانتورها و مرزهای بسته" },
  { id: "area", title: "محاسبه مساحت خالص (با کسر نواحی داخلی)" },
  { id: "density", title: "دریافت چگالی ماده انتخاب‌شده" },
  { id: "weight", title: "محاسبه حجم، ضخامت و وزن" },
  { id: "validate", title: "بررسی هشدارها و اعتبار نتایج" },
  { id: "result", title: "نمایش نتیجه نهایی" },
];
function renderStages() {
  $("stage-list").replaceChildren(...STAGES.map((s, i) => h("li", { "data-id": s.id, "data-state": "pending" },
    h("span", { class: "dot" }), h("span", { class: "tt" }, `${i + 1}. ${s.title}`, h("small", { class: "det" })), h("span", { class: "dur" }))));
}
function setStage(id, st, detail = "", durMs = null) {
  const li = $("stage-list").querySelector(`[data-id="${id}"]`);
  if (!li) return;
  li.dataset.state = st === "ok" ? "done" : st;
  li.querySelector(".det").textContent = bidi(detail);
  li.querySelector(".det").style.display = detail ? "block" : "none";
  li.querySelector(".dur").textContent = st === "active" ? "…" : (durMs != null ? msText(durMs) : "");
}
function setOps(mode, label, timeText = "") {
  $("ops-bar").dataset.mode = mode;
  $("ops-label").textContent = label;
  $("ops-time").textContent = timeText;
}
function resetStages() { renderStages(); STAGES.forEach((s) => setStage(s.id, "pending")); setOps("idle", "در انتظار شروع"); }

/* ---------------- نمایشگر هندسه (SVG واقعی با Zoom/Pan) ---------------- */
const view = { w: 0, h: 0, scale: 1, cx: 0, cy: 0, fit: 1, bounds: null, unit: "mm", pointers: new Map(), pinch: 0, gridRaf: 0 };
const svgEl = $("viewer-svg"), gGrid = $("grid-layer"), gGeo = $("geo-layer"), viewerEl = $("viewer");

function niceStep(target, up = true) {
  const pow = Math.pow(10, Math.floor(Math.log10(target)));
  const f = target / pow;
  const picks = [1, 2, 5, 10];
  const m = up ? picks.find((p) => p >= f - 1e-9) : [...picks].reverse().find((p) => p <= f + 1e-9);
  return (m ?? 1) * pow;
}
function applyView() {
  if (!view.w || !view.h || !Number.isFinite(view.scale)) return;
  const vw = view.w / view.scale, vh = view.h / view.scale;
  svgEl.setAttribute("viewBox", `${view.cx - vw / 2} ${view.cy - vh / 2} ${vw} ${vh}`);
  if (!view.gridRaf) view.gridRaf = requestAnimationFrame(() => { view.gridRaf = 0; drawGrid(); });
}
function drawGrid() {
  if (!state.geometry) return;
  const vw = view.w / view.scale, vh = view.h / view.scale;
  const x0 = view.cx - vw / 2, x1 = view.cx + vw / 2, y0 = view.cy - vh / 2, y1 = view.cy + vh / 2;
  const step = niceStep(20 / view.scale), major = step * 5;
  let minor = "", maj = "";
  for (let x = Math.ceil(x0 / step) * step; x <= x1; x += step) { const k = Math.round(x / step); (k % 5 === 0 ? (maj += `M${x} ${y0}V${y1}`) : (minor += `M${x} ${y0}V${y1}`)); }
  for (let y = Math.ceil(y0 / step) * step; y <= y1; y += step) { const k = Math.round(y / step); (k % 5 === 0 ? (maj += `M${x0} ${y}H${x1}`) : (minor += `M${x0} ${y}H${x1}`)); }
  const parts = [h2("path", { class: "g-grid", d: minor }), h2("path", { class: "g-grid major", d: maj })];
  if (x0 <= 0 && x1 >= 0) parts.push(h2("path", { class: "g-axis", d: `M0 ${y0}V${y1}` }));
  if (y0 <= 0 && y1 >= 0) parts.push(h2("path", { class: "g-axis", d: `M${x0} 0H${x1}` }));
  gGrid.replaceChildren(...parts);
  void major;
  const len = niceStep(110 / view.scale, false);
  const bar = $("scale-bar");
  bar.style.width = `${len * view.scale}px`;
  bar.textContent = `${nf(len, 6)} ${view.unit}`;
}
function h2(tag, attrs = {}) { const el = document.createElementNS(SVG_NS, tag); for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v); return el; }
function clampScale(s) { return Math.min(Math.max(s, view.fit / 30), view.fit * 8000); }
function fitView() {
  const b = view.bounds;
  if (!b || !view.w || !view.h) return;
  const bw = Math.max(b.x1 - b.x0, 1e-9), bh = Math.max(b.y1 - b.y0, 1e-9), pad = 36;
  view.fit = Math.min((view.w - 2 * pad) / bw, (view.h - 2 * pad) / bh);
  view.scale = view.fit; view.cx = (b.x0 + b.x1) / 2; view.cy = (b.y0 + b.y1) / 2;
  applyView();
}
function zoomAt(factor, px = view.w / 2, py = view.h / 2) {
  const next = clampScale(view.scale * factor);
  const wx = view.cx + (px - view.w / 2) / view.scale, wy = view.cy + (py - view.h / 2) / view.scale;
  view.scale = next; view.cx = wx - (px - view.w / 2) / next; view.cy = wy - (py - view.h / 2) / next;
  applyView();
}
function toWorld(ev) {
  const r = viewerEl.getBoundingClientRect();
  const px = ev.clientX - r.left, py = ev.clientY - r.top;
  return { px, py, x: view.cx + (px - view.w / 2) / view.scale, y: -(view.cy + (py - view.h / 2) / view.scale) };
}
new ResizeObserver(() => {
  const r = viewerEl.getBoundingClientRect();
  const first = !view.w;
  view.w = r.width; view.h = r.height;
  if (view.bounds) { if (first) fitView(); else applyView(); }
}).observe(viewerEl);
viewerEl.addEventListener("wheel", (ev) => {
  if (!state.geometry) return;
  ev.preventDefault();
  const dy = ev.deltaMode === 1 ? ev.deltaY * 16 : ev.deltaY;
  const { px, py } = toWorld(ev);
  zoomAt(Math.pow(1.0018, -dy), px, py);
}, { passive: false });
viewerEl.addEventListener("pointerdown", (ev) => {
  if (!state.geometry || ev.target.closest(".toolbar")) return;
  viewerEl.setPointerCapture(ev.pointerId);
  view.pointers.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
  viewerEl.classList.add("is-panning");
  if (view.pointers.size === 2) { const [a, b] = [...view.pointers.values()]; view.pinch = Math.hypot(a.x - b.x, a.y - b.y); }
});
viewerEl.addEventListener("pointermove", (ev) => {
  if (!state.geometry) return;
  const w = toWorld(ev);
  $("cursor-readout").textContent = `X ${nf(w.x, 3, 3)}   Y ${nf(w.y, 3, 3)}  ${view.unit}`;
  const prev = view.pointers.get(ev.pointerId);
  if (!prev) return;
  if (view.pointers.size === 1) {
    view.cx -= (ev.clientX - prev.x) / view.scale; view.cy -= (ev.clientY - prev.y) / view.scale; applyView();
  }
  view.pointers.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
  if (view.pointers.size === 2) {
    const [a, b] = [...view.pointers.values()];
    const d = Math.hypot(a.x - b.x, a.y - b.y);
    if (view.pinch > 0 && d > 0) {
      const r = viewerEl.getBoundingClientRect();
      zoomAt(d / view.pinch, (a.x + b.x) / 2 - r.left, (a.y + b.y) / 2 - r.top);
    }
    view.pinch = d;
  }
});
const endPointer = (ev) => { view.pointers.delete(ev.pointerId); if (!view.pointers.size) viewerEl.classList.remove("is-panning"); view.pinch = 0; };
viewerEl.addEventListener("pointerup", endPointer);
viewerEl.addEventListener("pointercancel", endPointer);
viewerEl.addEventListener("pointerleave", () => { if (!view.pointers.size) $("cursor-readout").textContent = "—"; });
viewerEl.addEventListener("dblclick", (ev) => { if (state.geometry && !ev.target.closest(".toolbar")) fitView(); });
viewerEl.addEventListener("keydown", (ev) => {
  if (!state.geometry) return;
  const k = ev.key;
  if (k === "+" || k === "=") zoomAt(1.25); else if (k === "-" || k === "_") zoomAt(0.8); else if (k === "0") fitView();
  else if (k === "ArrowLeft") { view.cx -= 40 / view.scale; applyView(); } else if (k === "ArrowRight") { view.cx += 40 / view.scale; applyView(); }
  else if (k === "ArrowUp") { view.cy -= 40 / view.scale; applyView(); } else if (k === "ArrowDown") { view.cy += 40 / view.scale; applyView(); }
  else return;
  ev.preventDefault();
});
$("zoom-in").addEventListener("click", () => zoomAt(1.4));
$("zoom-out").addEventListener("click", () => zoomAt(1 / 1.4));
$("zoom-fit").addEventListener("click", fitView);

function setViewerState(mode, text) {
  const chip = $("viewer-status");
  chip.dataset.state = mode; chip.textContent = text;
}
function showViewerOnly(which, message = "") {
  $("viewer-placeholder").hidden = which !== "placeholder";
  $("viewer-loader").hidden = which !== "loader";
  const err = $("viewer-error"); err.hidden = which !== "error";
  if (which === "error") err.replaceChildren(h("strong", { text: "پیش‌نمایش ساخته نشد" }), h("span", { text: message }));
  const showGeo = which === "geometry";
  svgEl.toggleAttribute("hidden", !showGeo);   // SVGElement خاصیت hidden ندارد؛ باید attribute تنظیم شود
  $("viewer-toolbar").hidden = !showGeo; $("viewer-readout").hidden = !showGeo;
  if (!showGeo) $("legend").hidden = true;
}
function resetGeoStrip() { ["geo-dims", "geo-contours", "geo-entities", "geo-unit", "geo-status", "geo-rejected"].forEach((id) => { $(id).textContent = "—"; $(id).removeAttribute("title"); }); }
function clearViewer() {
  state.geometry = null; gGeo.replaceChildren(); gGrid.replaceChildren(); view.bounds = null;
  showViewerOnly("placeholder"); setViewerState("idle", "منتظر فایل"); resetGeoStrip();
}

function renderGeometry(geo, phase = "fill") {
  const unit = geo.coordinate_unit === "mm" ? "mm" : "واحد نقشه";
  view.unit = unit;
  gGeo.replaceChildren();
  gGeo.dataset.phase = phase;
  const pathD = (pts) => pts.map(([x, y], i) => `${i ? "L" : "M"}${x} ${-y}`).join("") + "Z";
  const items = [...geo.contours].sort((a, b) => a.depth - b.depth).map((c) => ({ cls: c.role, d: pathD(c.points), role: c.role }));
  geo.rejected_paths.forEach((r) => items.push({ cls: "open", d: pathD(r.points).replace(/Z$/, ""), role: "open" }));
  items.forEach((it) => gGeo.append(h2("path", { class: `c ${it.cls}`, d: it.d, "data-role": it.role })));
  const vb = geo.view_bbox;
  view.bounds = vb ? { x0: vb[0], x1: vb[2], y0: -vb[3], y1: -vb[1] } : null;
  state.geometry = geo;
  showViewerOnly(view.bounds ? "geometry" : "placeholder");
  fitView();
  const legend = $("legend");
  const entries = [["outer", "مرز خارجی"]];
  if (geo.counts.hole) entries.push(["hole", "حفره / مرز داخلی"]);
  if (geo.counts.island) entries.push(["island", "جزیرهٔ داخل حفره"]);
  if (geo.rejected_paths.length) entries.push(["open", "مسیر باز (در مساحت لحاظ نشده)"]);
  legend.replaceChildren(...entries.map(([c, t]) => h("li", {}, h("i", { class: c }), t)));
  legend.hidden = !view.bounds;
}
function updateGeoStrip(geo) {
  const unit = geo.coordinate_unit === "mm" ? "mm" : "واحد نقشه";
  $("geo-dims").textContent = geo.width != null ? bidi(`${nf(geo.width, 3)} × ${nf(geo.height, 3)} ${unit}`) : "—";
  const c = geo.counts;
  $("geo-contours").textContent = `خارجی ${c.outer} · حفره ${c.hole}${c.island ? ` · جزیره ${c.island}` : ""}`;
  $("geo-entities").textContent = `${c.entities}`;
  $("geo-entities").title = Object.entries({ ...geo.entity_counts, ...geo.ignored_by_type }).map(([k, v]) => `${k}: ${v}`).join("، ");
  $("geo-unit").textContent = geo.unit_known ? geo.drawing_unit : "نامشخص";
  const label = { ok: "سالم", warning: "دارای هشدار", no_closed_contour: "بدون کانتور بسته", empty: "خالی" }[geo.geometry_status] || geo.geometry_status;
  $("geo-status").textContent = label;
  $("geo-rejected").textContent = String(geo.rejected_paths?.length ?? 0);
  $("geo-rejected").title = (geo.rejected_paths || []).map((p) => `${p.kind || "مسیر باز"}${p.handle ? ` · ${p.handle}` : ""}`).join("، ");
}

/* ---------------- بارگذاری فایل و پیش‌نمایش آنی ---------------- */
const fileInput = $("dxf-file"), fileDrop = $("file-drop");
function setFileLabel(file) {
  $("file-name").textContent = file ? file.name : "فایل DXF را انتخاب کنید یا اینجا رها کنید";
  $("file-meta").textContent = file ? bidi(`${nf(file.size / 1024, 1)} KB`) : "DXF · حداکثر ۲۰ مگابایت · پیش‌نمایش بلافاصله ساخته می‌شود";
  fileDrop.classList.toggle("has-file", Boolean(file));
}
function hideResult() { $("result").hidden = true; $("empty-state").hidden = false; }

async function loadGeometry(file, token, reason = "select") {
  if (state.geoController) state.geoController.abort();
  state.geoController = new AbortController();
  state.geometry = null; gGeo.replaceChildren(); view.bounds = null;
  showViewerOnly("loader"); setViewerState("busy", "در حال خواندن"); resetGeoStrip();
  if (reason === "select") log(`فایل انتخاب شد: ${file.name} (${nf(file.size / 1024, 1)} KB).`);
  const body = new FormData();
  body.append("file", file); body.append("unit_override", $("unit").value);
  try {
    const geo = await api("/api/geometry", { method: "POST", body, signal: state.geoController.signal });
    if (token !== state.token) return;
    renderGeometry(geo, "fill");
    updateGeoStrip(geo);
    const chip = { ok: ["ok", "هندسه سالم"], warning: ["warning", "هندسه دارای هشدار"], no_closed_contour: ["warning", "بدون کانتور بسته"], empty: ["error", "هندسه خالی"] }[geo.geometry_status] || ["idle", ""];
    setViewerState(chip[0], chip[1]);
    const c = geo.counts, unit = geo.coordinate_unit === "mm" ? "mm" : "واحد نقشه";
    log(`هندسه خوانده شد: ${c.entities} موجودیت · ${c.outer + c.hole + c.island} کانتور بسته (خارجی ${c.outer}، حفره ${c.hole}${c.island ? `، جزیره ${c.island}` : ""}) · ${msText(geo.timings_ms.total_ms)} در سرور.`, "ok");
    if (geo.width != null) log(`ابعاد کلی: ${nf(geo.width, 3)} × ${nf(geo.height, 3)} ${unit}.`);
    if (geo.geometry_status === "empty") { log(geo.status_text, "error"); showViewerOnly("error", geo.status_text); }
    else if (geo.geometry_status === "no_closed_contour") log(geo.status_text, "warn");
    geo.warnings.forEach((w) => log(w, "warn"));
    geo.notes.forEach((n) => log(n));
    $("form-error").textContent = "";
  } catch (error) {
    if (error.name === "AbortError" || token !== state.token) return;
    state.geometry = null;
    showViewerOnly("error", error.message); setViewerState("error", "خطا");
    log(`خطا در پیش‌نمایش: ${error.message}`, "error");
    $("form-error").textContent = error.message;
  }
}

function onFileChosen(file) {
  state.token += 1;
  state.file = file || null;
  setFileLabel(file);
  $("form-error").textContent = "";
  hideResult(); resetStages();
  if (!file) { if (state.geoController) state.geoController.abort(); clearViewer(); return; }
  if (!file.name.toLowerCase().endsWith(".dxf")) { const m = "فقط فایل با پسوند DXF پذیرفته می‌شود."; $("form-error").textContent = m; log(m, "error"); clearViewer(); showViewerOnly("error", m); setViewerState("error", "خطا"); return; }
  if (file.size > MAX_FILE_BYTES) { const m = "حجم فایل از سقف ۲۰ مگابایت بیشتر است."; $("form-error").textContent = m; log(m, "error"); clearViewer(); showViewerOnly("error", m); setViewerState("error", "خطا"); return; }
  if (file.size === 0) { const m = "فایل انتخاب‌شده خالی است."; $("form-error").textContent = m; log(m, "error"); clearViewer(); showViewerOnly("error", m); setViewerState("error", "خطا"); return; }
  loadGeometry(file, state.token);
}
fileInput.addEventListener("change", () => onFileChosen(fileInput.files[0]));
["dragenter", "dragover"].forEach((t) => fileDrop.addEventListener(t, (e) => { e.preventDefault(); fileDrop.classList.add("is-over"); }));
["dragleave", "drop"].forEach((t) => fileDrop.addEventListener(t, (e) => { e.preventDefault(); fileDrop.classList.remove("is-over"); }));
fileDrop.addEventListener("drop", (e) => {
  const file = e.dataTransfer?.files?.[0];
  if (!file) return;
  const dt = new DataTransfer(); dt.items.add(file); fileInput.files = dt.files;
  onFileChosen(file);
});
$("unit").addEventListener("change", () => {
  if (!state.file || state.busy) return;
  state.token += 1; hideResult(); resetStages();
  log(`واحد فایل روی «${$("unit").selectedOptions[0].text}» تنظیم شد؛ هندسه دوباره ساخته می‌شود.`);
  loadGeometry(state.file, state.token, "unit");
});

/* ---------------- مواد (لیست انتخاب در فرم) ---------------- */
async function loadMaterials(keep = true) {
  const select = $("material");
  const previous = keep ? select.value : "";
  try {
    const data = await api("/api/materials");
    state.materials = {};
    select.replaceChildren(new Option("یک ماده انتخاب کنید", ""));
    const groups = { standard: h("optgroup", { label: "مواد استاندارد" }), calculated: h("optgroup", { label: "آلیاژهای محاسبه‌شده" }), custom: h("optgroup", { label: "مواد سفارشی" }) };
    data.materials.forEach((m) => { state.materials[m.id] = m; groups[m.kind || "standard"].append(new Option(m.label, m.id)); });
    ["standard", "calculated", "custom"].forEach((k) => { if (groups[k].children.length) select.append(groups[k]); });
    if (previous && state.materials[previous]) select.value = previous;
    else if (state.materials.gold_18k_yellow) select.value = "gold_18k_yellow";
    updateDensity();
    log(`بانک مواد بارگذاری شد؛ ${data.count} ماده در دسترس است.`, "ok");
  } catch (error) {
    select.replaceChildren(new Option("خطا در دریافت مواد", ""));
    $("form-error").textContent = error.message;
    log(`دریافت بانک مواد ناموفق بود: ${error.message}`, "error");
  }
}
function updateDensity() {
  const m = state.materials[$("material").value];
  $("density-note").textContent = m ? bidi(`چگالی: ${nf(m.density_g_cm3, 4)} g/cm³ · ${m.kind_label || (m.is_custom ? "ماده سفارشی" : "استاندارد")}`) : "چگالی پس از انتخاب ماده نمایش داده می‌شود.";
  const note = $("material-note");
  note.hidden = !m;
  note.textContent = m ? [...(m.notes || []), ...(m.warnings || [])].join(" ") : "";
}
$("material").addEventListener("change", updateDensity);

function updateCalculationMode() {
  const mode = $("calculation-mode").value;
  const targetMode = mode === "target_weight";
  const plateMode = mode === "plate_dimensions";
  $("thickness-field").hidden = targetMode;
  $("target-weight-field").hidden = !targetMode && !plateMode;
  document.querySelectorAll(".mode-option").forEach((button) => {
    const active = button.dataset.mode === mode;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  $("calculate-btn").querySelector("span").textContent = targetMode ? "محاسبه ضخامت از وزن هدف" : plateMode ? "محاسبه ابعاد پلاک" : "محاسبه وزن";
}
document.querySelectorAll(".mode-option").forEach((button) => {
  button.addEventListener("click", () => {
    if (state.busy) return;
    $("calculation-mode").value = button.dataset.mode;
    updateCalculationMode();
  });
});
updateCalculationMode();

/* ---------------- اجرای تحلیل و انیمیشن مراحل ---------------- */
function setBusy(on) {
  state.busy = on;
  $("calculate-btn").disabled = on;
  const mode = $("calculation-mode").value;
  $("calculate-btn").querySelector("span").textContent = on ? "در حال تحلیل…" : (mode === "target_weight" ? "محاسبه ضخامت از وزن هدف" : mode === "plate_dimensions" ? "محاسبه ابعاد پلاک" : "محاسبه وزن");
  ["dxf-file", "unit", "material", "thickness", "target-weight", "calculation-mode"].forEach((id) => { $(id).disabled = on; });
  document.querySelectorAll(".mode-option").forEach((button) => { button.disabled = on; });
}
function geoPhase(phase) { gGeo.dataset.phase = phase; }
async function revealPaths(totalMs) {
  const paths = [...gGeo.querySelectorAll(".c")];
  if (REDUCED || !paths.length) { paths.forEach((p) => p.classList.remove("pending")); return; }
  const batch = Math.max(1, Math.ceil(paths.length / Math.max(1, Math.floor(totalMs / 40))));
  for (let i = 0; i < paths.length; i += batch) {
    paths.slice(i, i + batch).forEach((p) => p.classList.remove("pending"));
    await sleep(40);
  }
}
function countUp(el, value, digits, ms = 650) {
  const finalText = nf(value, digits);
  if (REDUCED) { el.textContent = finalText; return Promise.resolve(); }
  const t0 = performance.now();
  return new Promise((resolve) => {
    const step = (now) => {
      const p = Math.min(1, (now - t0) / ms), eased = 1 - Math.pow(1 - p, 3);
      if (p < 1) { el.textContent = nf(value * eased, digits); requestAnimationFrame(step); }
      else { el.textContent = finalText; resolve(); }
    };
    requestAnimationFrame(step);
  });
}
function fillResult(d) {
  $("empty-state").hidden = true; $("result").hidden = false;
  const targetMode = d.mode === "target_weight" || d.mode === "plate_dimensions";
  const plateMode = d.mode === "plate_dimensions";
  const m = state.materials[d.material_id];
  $("weight-material").textContent = bidi(m ? m.label + " · " + (m.kind_label || "") : d.material_id);
  $("thickness-value").textContent = nf(d.thickness_mm, 3);
  $("density-value").textContent = nf(d.density_g_cm3, 4);
  $("gross-value").textContent = nf(d.gross_area_mm2, 4);
  $("void-value").textContent = nf(d.void_area_mm2, 4);
  $("target-weight-result-row").hidden = !targetMode;
  $("target-weight-result").textContent = targetMode ? nf(d.target_weight_g, 4) : "—";
  $("plate-dimensions-result-row").hidden = !plateMode;
  $("plate-scale-result-row").hidden = !plateMode;
  $("plate-dimensions-result").textContent = plateMode ? nf(d.width_mm, 3) + " × " + nf(d.height_mm, 3) : "—";
  $("plate-scale-result").textContent = plateMode ? nf(d.scale_factor, 6) : "—";
  $("download-scaled-dxf").hidden = !plateMode || !state.scaledDxf;
  $("result-file").textContent = d.file_name;
  $("result-unit").textContent = bidi(d.drawing_unit + " (" + (d.unit_source === "manual" ? "انتخاب دستی" : "از هدر فایل") + ") · ×" + nf(d.unit_to_mm, 6) + " → mm");
  $("contour-summary").textContent = "خارجی " + d.outer_count + " · حفره " + d.hole_count + (d.island_count ? " · جزیره " + d.island_count : "");
  $("result-bounds").textContent = Array.isArray(d.bbox_mm) ? nf(d.bbox_mm[2] - d.bbox_mm[0], 4) + " × " + nf(d.bbox_mm[3] - d.bbox_mm[1], 4) + " mm" : "—";
  $("result-invalid").textContent = String(d.invalid_entities ?? 0);
  const list = $("warning-list"); list.replaceChildren();
  d.warnings.forEach((w) => list.append(h("li", { text: w })));
  $("warnings").hidden = !d.warnings.length;
}
function stageFailed(stageId, message) {
  const normalizedStage = stageId === "target_weight" ? "weight" : stageId;
  const idx = Math.max(0, STAGES.findIndex((s) => s.id === normalizedStage));
  STAGES.forEach((s, i) => { if (i < idx) setStage(s.id, "done"); });
  setStage(STAGES[idx].id, "error", message);
  setOps("error", "تحلیل ناموفق بود");
}

async function runAnalysis(event) {
  event.preventDefault(); if (state.busy) return;
  const err = $("form-error"); err.textContent = "";
  const file = state.file, material = $("material").value;
  const mode = $("calculation-mode").value;
  const targetMode = mode === "target_weight";
  const plateMode = mode === "plate_dimensions";
  const thickness = Number($("thickness").value), targetWeight = Number($("target-weight").value);
  const fail = (m) => { err.textContent = m; log(m, "error"); };
  if (!file) return fail("ابتدا فایل DXF را انتخاب کنید.");
  if (!Number.isFinite(file.size) || file.size > MAX_FILE_BYTES) return fail("حجم فایل از سقف ۲۰ مگابایت بیشتر است.");
  if (!file.name.toLowerCase().endsWith(".dxf")) return fail("فقط فایل با پسوند DXF پذیرفته می‌شود.");
  if ((targetMode || plateMode) && (!Number.isFinite(targetWeight) || targetWeight <= 0)) return fail("وزن هدف باید عددی بزرگ‌تر از صفر باشد.");
  if (!targetMode && (!Number.isFinite(thickness) || thickness <= 0)) return fail("ضخامت باید عددی بزرگ‌تر از صفر باشد.");
  if (!material) return fail("جنس قطعه را انتخاب کنید.");
  if (state.geometry?.geometry_status === "empty") return fail("هندسهٔ قابل‌محاسبه‌ای در فایل نیست.");
  setBusy(true); hideResult(); resetStages();
  const t0 = performance.now(); setStage("read", "active"); setOps("busy", "در حال تحلیل…");
  const mat = state.materials[material];
  state.scaledDxf = null; $("download-scaled-dxf").hidden = true;
  const inputSummary = targetMode ? "وزن هدف " + nf(targetWeight, 4) + " g" : plateMode ? "وزن هدف " + nf(targetWeight, 4) + " g · ضخامت " + nf(thickness, 3) + " mm" : "ضخامت " + nf(thickness, 3) + " mm";
  log("شروع تحلیل: " + file.name + " · " + inputSummary + " · ماده «" + (mat?.label || material) + "».");
  if (state.geometry) { geoPhase("draw"); gGeo.querySelectorAll(".c").forEach((p) => p.classList.add("pending")); }
  const body = new FormData(); body.append("file", file); body.append("material_id", material); body.append("unit_override", $("unit").value);
  const endpoint = plateMode ? "/api/calculate-plate-target" : targetMode ? "/api/calculate-target" : "/api/calculate";
  if (targetMode || plateMode) body.append("target_weight_g", String(targetWeight));
  if (!targetMode) body.append("thickness_mm", String(thickness));
  let data;
  try {
    data = await api(endpoint, { method: "POST", body });
    if (targetMode) { data.thickness_mm = data.required_thickness_mm; data.weight_g = data.calculated_weight_g; }
    if (plateMode) { data.weight_g = data.final_weight_g; state.scaledDxf = { name: data.output_file_name, base64: data.output_dxf_base64 }; }
  }
  catch (error) { stageFailed(error.stage || "read", error.message); if (state.geometry) { geoPhase("fill"); gGeo.querySelectorAll(".c").forEach((p) => p.classList.remove("pending")); } err.textContent = error.message; log("تحلیل ناموفق بود: " + error.message, "error"); setBusy(false); return; }
  const remaining = Math.max(0, MIN_TOTAL_MS - (performance.now() - t0));
  const slot = REDUCED ? 0 : Math.max(70, remaining / STAGES.length);
  const T = data.timings_ms || {};
  const entityTotal = Object.values(data.entity_counts || {}).reduce((a, b) => a + b, 0);
  const typeList = Object.entries(data.entity_counts || {}).map(([k, v]) => k + " " + v).join("، ");
  const checksOk = (data.checks || []).filter((c) => c.ok).length, failedChecks = (data.checks || []).filter((c) => !c.ok);
  const total = data.outer_count + data.hole_count + data.island_count;
  const details = {
    read: [file.name + " · " + nf(file.size / 1024, 1) + " KB · واحد " + data.drawing_unit + " (" + (data.unit_source === "manual" ? "دستی" : "هدر فایل") + ") × " + nf(data.unit_to_mm, 6), T.read_ms, "ok"],
    entities: [entityTotal + " موجودیت پردازش شد" + (typeList ? " (" + typeList + ")" : "") + " · نادیده‌گرفته‌شده " + data.ignored_entities + (data.unsupported_ignored ? " (" + data.unsupported_ignored + " پشتیبانی‌نشده)" : ""), T.entities_ms, data.unsupported_ignored ? "warn" : "ok"],
    contours: ["بسته " + data.closed_entities + " · مونتاژشده از قطعات باز " + data.assembled_contours + " · خارجی " + data.outer_count + " · حفره " + data.hole_count + " · جزیره " + data.island_count + (data.invalid_entities ? " · نامعتبر/ردشده " + data.invalid_entities : ""), T.assemble_ms, data.invalid_entities ? "warn" : "ok"],
    area: ["ناخالص " + nf(data.gross_area_mm2, 4) + " − حفره‌ها " + nf(data.void_area_mm2, 4) + " = خالص " + nf(data.area_mm2, 4) + " mm²", T.nesting_ms, "ok"],
    density: [(mat?.label || data.material_id) + " · " + nf(data.density_g_cm3, 4) + " g/cm³", T.density_ms, "ok"],
    weight: targetMode ? ["وزن هدف " + nf(data.target_weight_g, 4) + " g · ضخامت لازم " + nf(data.required_thickness_mm, 4) + " mm · وزن محاسبه‌شده " + nf(data.calculated_weight_g, 4) + " g", T.target_weight_ms, "ok"] : plateMode ? ["وزن هدف " + nf(data.target_weight_g, 4) + " g · وزن DXF خروجی " + nf(data.final_weight_g, 4) + " g · ابعاد " + nf(data.width_mm, 3) + " × " + nf(data.height_mm, 3) + " mm", T.transform_ms, Math.abs(data.weight_difference_g) > 1e-6 ? "warn" : "ok"] : ["حجم " + nf(data.volume_cm3, 6) + " cm³ · وزن " + nf(data.weight_g, 4) + " g", T.weight_ms, "ok"],
    validate: [checksOk + "/" + (data.checks || []).length + " بررسی موفق · " + data.warnings.length + " هشدار", T.validation_ms, data.warnings.length || failedChecks.length ? "warn" : "ok"],
  };
  const geoEffect = { entities: () => revealPaths(slot), contours: async () => { if (state.geometry) geoPhase("roles"); await sleep(slot); }, area: async () => { if (state.geometry) geoPhase("fill"); await sleep(slot); } };
  for (const s of STAGES) {
    setStage(s.id, "active");
    if (s.id === "result") { fillResult(data); await Promise.all([countUp($("weight-value"), data.weight_g, 4), countUp($("area-value"), data.area_mm2, 4), countUp($("volume-value"), data.volume_cm3, 6)]); $("weight-value").textContent = nf(data.weight_g, 4); if (state.geometry && !REDUCED) { gGeo.classList.add("pulse"); setTimeout(() => gGeo.classList.remove("pulse"), 1100); } setStage("result", "done", "زمان پردازش سرور " + msText(T.pipeline_ms) + " (زمان نمایش مراحل جدا از محاسبه است)", performance.now() - t0); break; }
    await (geoEffect[s.id] ? geoEffect[s.id]() : sleep(slot));
    const [detail, dur, status] = details[s.id]; setStage(s.id, status, detail, dur);
    log(s.title + ": " + detail + (msText(dur) ? " — " + msText(dur) : ""), status === "warn" ? "warn" : "info");
    if (s.id === "entities") (data.notes || []).forEach((n) => log(n));
    if (s.id === "validate") { data.warnings.forEach((w) => log(w, "warn")); failedChecks.forEach((c) => log("بررسی ناموفق: " + c.label, "error")); }
  }
  setOps("done", data.warnings.length ? "تحلیل کامل شد · " + data.warnings.length + " هشدار" : "تحلیل با موفقیت کامل شد", msText(performance.now() - t0));
  const summary = targetMode ? "وزن هدف " + nf(data.target_weight_g, 4) + " g · ضخامت لازم " + nf(data.required_thickness_mm, 4) + " mm" : plateMode ? "ابعاد نهایی " + nf(data.width_mm, 3) + " × " + nf(data.height_mm, 3) + " mm · وزن " + nf(data.final_weight_g, 4) + " g" : "وزن " + nf(data.weight_g, 4) + " g";
  log("نتیجه: " + summary + " · مساحت خالص " + nf(data.area_mm2, 4) + " mm² · " + total + " کانتور · چگالی " + nf(data.density_g_cm3, 4) + " g/cm³.", "ok");
  setBusy(false);
}
$("calculator-form").addEventListener("submit", runAnalysis);
$("new-analysis-btn").addEventListener("click", () => {
  if (state.busy) return;
  fileInput.value = ""; onFileChosen(null); setOps("idle", "در انتظار شروع");
  log("تحلیل جدید آغاز شد؛ فایل و نتیجهٔ قبلی پاک شد.");
});

/* ---------------- مواد و آلیاژها ---------------- */
function switchTab(name) {
  document.querySelectorAll(".tabs [data-tab]").forEach((b) => b.classList.toggle("is-on", b.dataset.tab === name));
  document.querySelectorAll(".tab-pane").forEach((p) => { p.hidden = p.id !== `tab-${name}`; });
  if (name === "catalog" && !state.catalogLoaded) loadCatalog();
  if (name === "history") loadHistory();
}
document.querySelectorAll(".tabs [data-tab]").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));

async function loadElements() {
  try {
    const data = await api("/api/elements");
    state.elements = data.elements; state.elementsById = Object.fromEntries(data.elements.map((e) => [e.id, e]));
    log(`فهرست عناصر بارگذاری شد؛ ${data.count} عنصر (${data.selectable_count} قابل‌انتخاب برای آلیاژسازی).`, "ok");
    const blocked = data.elements.filter((e) => !e.selectable);
    blocked.forEach((e) => log(`عنصر ${e.name_fa} (${e.symbol}) قابل‌انتخاب نیست: ${e.unavailable_reason}`, "warn"));
    renderElementList(); renderComposition();
  } catch (error) { log(`دریافت فهرست عناصر ناموفق بود: ${error.message}`, "error"); $("element-results").replaceChildren(h("div", { class: "log-empty", text: error.message })); }
}

/* --- بانک مواد --- */
let catalogKind = "all";
async function loadCatalog() {
  try {
    const data = await api("/api/alloys");
    state.catalog = data.materials; state.catalogLoaded = true;
    renderCatalog();
  } catch (error) { $("catalog-list").replaceChildren(h("div", { class: "log-empty", text: error.message })); log(`دریافت بانک مواد ناموفق بود: ${error.message}`, "error"); }
}
function renderCatalog() {
  const q = normalize($("catalog-search").value);
  const rows = state.catalog.filter((m) => (catalogKind === "all" || m.kind === catalogKind) && (!q || [m.name_fa, m.name_en, m.id, m.category].some((t) => normalize(t).includes(q))));
  const list = $("catalog-list");
  list.replaceChildren();
  if (!rows.length) list.append(h("div", { class: "log-empty", text: "مادهٔ مطابقی پیدا نشد." }));
  rows.forEach((m) => list.append(h("button", { type: "button", class: `row${state.selectedMaterialId === m.id ? " is-selected" : ""}`, onclick: () => { state.selectedMaterialId = m.id; renderCatalog(); renderMaterialDetail(m); } },
    h("span", { class: "t" }, h("b", {}, m.name_fa, m.kind !== "standard" ? h("span", { class: `badge ${m.kind}`, text: KIND_LABELS[m.kind] }) : null), h("small", { text: `${m.name_en} · ${m.id}` })),
    h("span", { class: "v", text: `${nf(m.density_g_cm3, 4)} g/cm³` }))));
  const sel = state.catalog.find((m) => m.id === state.selectedMaterialId);
  if (sel) renderMaterialDetail(sel);
}
function renderMaterialDetail(m) {
  const box = $("material-detail");
  const parts = [h("h3", { text: m.name_fa }), h("p", { class: "sub", text: `${m.name_en} · ${m.id}` })];
  parts.push(h("table", { class: "comp-table" },
    h("tr", {}, h("td", { text: "نوع" }), h("td", { text: m.kind_label })),
    h("tr", {}, h("td", { text: "چگالی" }), h("td", { text: `${nf(m.density_g_cm3, 4)} g/cm³` })),
    h("tr", {}, h("td", { text: "دسته" }), h("td", { text: m.category }))));
  if (m.composition) {
    parts.push(h("p", { class: "muted", text: "ترکیب شیمیایی ثبت‌شده (درصد وزنی):" }));
    parts.push(h("table", { class: "comp-table" }, Object.entries(m.composition).map(([id, p]) => h("tr", {}, h("td", { text: state.elementsById[id] ? `${state.elementsById[id].name_fa} (${state.elementsById[id].symbol})` : id }), h("td", { text: `${nf(p, 4)} %` })))));
  } else parts.push(h("p", { class: "muted", text: `ترکیب شیمیایی: ${m.composition_status}` }));
  if (m.warnings?.length) parts.push(h("ul", {}, m.warnings.map((w) => h("li", { text: w }))));
  if (m.notes?.length) parts.push(h("ul", { class: "plain" }, m.notes.map((w) => h("li", { text: w }))));
  const actions = h("div", { class: "actions" }, h("button", { type: "button", class: "ghost-btn", text: "انتخاب برای محاسبه وزن", onclick: () => {
    $("material").value = m.id; updateDensity(); log(`ماده «${m.name_fa}» برای محاسبه انتخاب شد.`); window.scrollTo({ top: 0, behavior: REDUCED ? "auto" : "smooth" });
  } }));
  if (m.kind !== "standard") actions.append(h("button", { type: "button", class: "ghost-btn", text: "حذف", onclick: async () => {
    if (!window.confirm(`ماده «${m.name_fa}» حذف شود؟`)) return;
    try { await api(`/api/materials/${encodeURIComponent(m.id)}`, { method: "DELETE" }); log(`ماده «${m.name_fa}» حذف شد.`, "ok"); state.selectedMaterialId = null; $("material-detail").replaceChildren(h("p", { class: "muted", text: "ماده حذف شد." })); await Promise.all([loadMaterials(), loadCatalog()]); }
    catch (error) { log(`حذف ماده ناموفق بود: ${error.message}`, "error"); $("material-detail").append(h("p", { class: "form-error", text: error.message })); }
  } }));
  parts.push(actions);
  box.replaceChildren(...parts);
}
$("catalog-search").addEventListener("input", renderCatalog);
document.querySelectorAll("#catalog-kinds [data-kind]").forEach((b) => b.addEventListener("click", () => {
  catalogKind = b.dataset.kind; document.querySelectorAll("#catalog-kinds [data-kind]").forEach((x) => x.classList.toggle("is-on", x === b)); renderCatalog();
}));

/* --- انتخاب عنصر و ترکیب --- */
function elementMatches(e, q) {
  if (!q) return true;
  const sym = normalize(e.symbol);
  return normalize(e.name_fa).includes(q) || normalize(e.name_en).includes(q) || sym === q || sym.startsWith(q) || normalize(e.id).includes(q);
}
function renderElementList() {
  const q = normalize($("element-search").value);
  const list = $("element-results"); list.replaceChildren();
  const rows = state.elements.filter((e) => elementMatches(e, q));
  if (!state.elements.length) list.append(h("div", { class: "log-empty", text: "در حال دریافت عناصر…" }));
  else if (!rows.length) list.append(h("div", { class: "log-empty", text: "عنصری با این عبارت پیدا نشد." }));
  rows.forEach((e) => {
    const added = state.composition.some((c) => c.id === e.id);
    const note = !e.selectable ? e.unavailable_reason : added ? "افزوده شد" : `${nf(e.density_g_cm3, 4)} g/cm³`;
    const btn = h("button", { type: "button", role: "option", class: "row", disabled: !e.selectable || added, title: !e.selectable ? e.unavailable_reason : "", onclick: () => addElement(e.id) },
      h("span", { class: "t" }, h("b", { text: `${e.name_fa} (${e.symbol})` }), h("small", { text: `${e.name_en} · ${e.id} · ${CATEGORY_LABELS[e.category] || e.category}` })),
      h("span", { class: "v", text: note }));
    list.append(btn);
  });
}
$("element-search").addEventListener("input", renderElementList);
$("element-search").addEventListener("keydown", (ev) => {
  if (ev.key !== "Enter") return;
  ev.preventDefault();
  const q = normalize($("element-search").value);
  const first = state.elements.filter((e) => elementMatches(e, q) && e.selectable && !state.composition.some((c) => c.id === e.id))[0];
  if (first) addElement(first.id);
});
function addElement(id) {
  const e = state.elementsById[id];
  if (!e) return;
  if (!e.selectable) return log(`افزودن عنصر ${e.name_fa} ممکن نیست: ${e.unavailable_reason}`, "error");
  if (state.composition.some((c) => c.id === id)) return log(`عنصر ${e.name_fa} قبلاً در ترکیب هست؛ تکرار مجاز نیست.`, "warn");
  state.composition.push({ id, percent: "", error: "" });
  renderComposition(); renderElementList();
  const inputs = document.querySelectorAll(".comp-row input"); inputs[inputs.length - 1]?.focus();
}
function compositionTotal() { return state.composition.reduce((s, c) => s + (Number.isFinite(parseFloat(c.percent)) ? parseFloat(c.percent) : 0), 0); }
function updateTotal() {
  const total = compositionTotal(), box = $("composition-total");
  const ok = state.composition.length && Math.abs(total - 100) <= 0.01;
  box.textContent = `${nf(total, 4)} / 100 %`;
  box.className = `num-latin ${state.composition.length ? (ok ? "ok" : "bad") : ""}`;
  const diff = 100 - total;
  const hintText = !state.composition.length ? "از فهرست عناصر یک یا چند عنصر اضافه کنید و درصد وزنی را وارد کنید. مجموع باید ۱۰۰ باشد."
    : ok ? "مجموع درصدها معتبر است." : diff > 0 ? `${nf(diff, 4)} درصد تا ۱۰۰ باقی مانده است.` : `مجموع ${nf(-diff, 4)} درصد از ۱۰۰ بیشتر است.`;
  $("composition-hint").textContent = bidi(hintText);
}
function renderComposition() {
  const box = $("composition-rows"); box.replaceChildren();
  state.composition.forEach((c) => {
    const e = state.elementsById[c.id];
    const input = h("input", { type: "number", min: "0.001", max: "100", step: "0.001", placeholder: "% وزنی", value: c.percent, "aria-label": `درصد وزنی ${e?.name_fa || c.id}`, oninput: (ev) => { c.percent = ev.target.value; c.error = ""; row.classList.remove("has-error"); const s = row.querySelector("small"); s.textContent = `${e?.name_en || ""} · ${e?.id || c.id}`; s.className = ""; updateTotal(); } });
    const row = h("div", { class: `comp-row${c.error ? " has-error" : ""}` },
      h("span", { class: "t" }, h("b", { text: e ? `${e.name_fa} (${e.symbol})` : c.id }), h("small", { class: c.error ? "err" : "", text: c.error || `${e?.name_en || ""} · ${e?.id || c.id}` })),
      input, h("button", { type: "button", class: "icon-btn", title: "حذف عنصر", "aria-label": "حذف عنصر", text: "×", onclick: () => { state.composition = state.composition.filter((x) => x !== c); renderComposition(); renderElementList(); } }));
    box.append(row);
  });
  updateTotal();
}
$("reset-composition-btn").addEventListener("click", () => { state.composition = []; $("alloy-result").hidden = true; renderComposition(); renderElementList(); });

function showAlloyResult(nodes, isError = false) {
  const box = $("alloy-result"); box.hidden = false; box.className = `alloy-result${isError ? " is-error" : ""}`; box.replaceChildren(...nodes);
}
async function analyzeAlloy() {
  const rows = state.composition;
  rows.forEach((c) => { c.error = ""; });
  const problems = [];
  if (!rows.length) problems.push("حداقل یک عنصر به ترکیب اضافه کنید.");
  rows.forEach((c) => {
    const e = state.elementsById[c.id], p = parseFloat(c.percent);
    if (c.percent === "" || !Number.isFinite(p)) c.error = "درصد را وارد کنید.";
    else if (p <= 0 || p > 100) c.error = "درصد باید بزرگ‌تر از صفر و حداکثر ۱۰۰ باشد.";
    else if (!e?.selectable) c.error = e?.unavailable_reason || "عنصر قابل‌استفاده نیست.";
  });
  const total = compositionTotal();
  if (rows.length && !rows.some((c) => c.error) && Math.abs(total - 100) > 0.01) problems.push(`مجموع درصدها باید ۱۰۰ باشد؛ مجموع فعلی ${nf(total, 4)} است.`);
  if (rows.some((c) => c.error)) problems.push("ردیف‌های دارای خطا را اصلاح کنید.");
  if (problems.length) { renderComposition(); showAlloyResult(problems.map((p) => h("span", { class: "err", text: p })), true); problems.forEach((p) => log(`تحلیل ترکیب: ${p}`, "warn")); return; }
  showAlloyResult([h("small", { text: "در حال تحلیل ترکیب…" })]);
  try {
    const data = await api("/api/alloys/analyze", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: $("alloy-name").value, components: rows.map((c) => ({ element: c.id, percent: parseFloat(c.percent) })) }) });
    state.lastAlloy = data;
    const nodes = [h("b", { text: `چگالی نظری: ${nf(data.density_g_cm3, 4)} g/cm³` }), h("span", { text: `سطح هشدار ترکیب: ${RISK_LABELS[data.risk_level] || "نامشخص"}` })];
    (data.analysis.warnings || []).forEach((w) => nodes.push(h("span", { class: "warn", text: `${state.elementsById[w.element]?.name_fa || w.element}: ${w.message}` })));
    nodes.push(h("small", { text: "این چگالی یک تخمین نظری از ترکیب وزنی است؛ تأیید کیفیت، ایمنی یا جایگزین وزن‌کشی واقعی نیست." }));
    nodes.push(h("div", { class: "row-actions" }, h("button", { type: "button", class: "ghost-btn", text: "ثبت به‌عنوان ماده قابل‌انتخاب در محاسبه وزن", onclick: () => saveHistoryAsMaterial(data.id) })));
    showAlloyResult(nodes);
    log(`تحلیل ترکیب ذخیره شد (شماره ${data.id}) · چگالی نظری ${nf(data.density_g_cm3, 4)} g/cm³ · سطح هشدار ${RISK_LABELS[data.risk_level] || "نامشخص"}.`, "ok");
    (data.analysis.warnings || []).forEach((w) => log(`${state.elementsById[w.element]?.name_fa || w.element}: ${w.message}`, "warn"));
  } catch (error) {
    (error.items || []).forEach((it) => { const row = rows.find((c) => c.id === it.element); if (row) row.error = it.message; });
    renderComposition();
    showAlloyResult([h("span", { class: "err", text: error.message })], true);
    log(`تحلیل ترکیب ناموفق بود: ${error.message}`, "error");
  }
}
$("analyze-alloy-btn").addEventListener("click", analyzeAlloy);
async function saveHistoryAsMaterial(historyId) {
  try {
    const r = await api(`/api/alloys/history/${historyId}/material`, { method: "POST" });
    log(`آلیاژ محاسبه‌شده به‌عنوان ماده «${r.name_fa}» با چگالی ${nf(r.density_g_cm3, 4)} g/cm³ ثبت شد.`, "ok");
    await Promise.all([loadMaterials(), loadCatalog(), loadHistory()]);
  } catch (error) { log(`ثبت ماده ناموفق بود: ${error.message}`, "error"); showAlloyResult([h("span", { class: "err", text: error.message })], true); }
}

/* --- تاریخچه --- */
async function loadHistory() {
  const list = $("history-list");
  try {
    const data = await api("/api/alloys/history");
    list.replaceChildren();
    if (!data.items.length) list.append(h("div", { class: "log-empty", text: "هنوز تحلیلی ذخیره نشده است." }));
    data.items.forEach((it) => {
      const comp = Object.entries(it.composition).map(([id, p]) => `${state.elementsById[id]?.name_fa || id} ${nf(p, 3)}%`).join(" · ");
      list.append(h("div", { class: "row" },
        h("span", { class: "t" }, h("b", {}, it.name || `تحلیل شماره ${it.id}`, h("span", { class: "badge calculated", text: "محاسبه‌شده" })),
          h("small", { text: comp }), h("small", { text: `${it.created_at} UTC · سطح هشدار: ${RISK_LABELS[it.risk_level] || "نامشخص"}` })),
        h("span", { class: "v" }, `${nf(it.density_g_cm3, 4)} g/cm³ `, it.material_id ? h("span", { class: "badge custom", text: "ثبت‌شده به‌عنوان ماده" }) : h("button", { type: "button", class: "ghost-btn", text: "ثبت به‌عنوان ماده", onclick: () => saveHistoryAsMaterial(it.id) }))));
    });
  } catch (error) { list.replaceChildren(h("div", { class: "log-empty", text: error.message })); log(`دریافت تاریخچه ناموفق بود: ${error.message}`, "error"); }
}
$("refresh-history-btn").addEventListener("click", loadHistory);

/* --- ماده سفارشی --- */
$("custom-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const err = $("cm-error"); err.textContent = "";
  const density = Number($("cm-density").value);
  const body = { material_id: $("cm-id").value.trim(), name_fa: $("cm-fa").value.trim(), name_en: $("cm-en").value.trim(), density_g_cm3: density };
  if (!body.name_fa || !body.name_en || !body.material_id) return void (err.textContent = "نام فارسی، نام انگلیسی و شناسه الزامی است.");
  if (!/^[a-z0-9_]+$/.test(body.material_id)) return void (err.textContent = "شناسه فقط می‌تواند شامل حروف کوچک انگلیسی، عدد و _ باشد.");
  if (!Number.isFinite(density) || density <= 0) return void (err.textContent = "چگالی باید عددی بزرگ‌تر از صفر باشد.");
  try {
    await api("/api/materials", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    log(`ماده سفارشی «${body.name_fa}» با چگالی ${nf(density, 4)} g/cm³ ذخیره شد.`, "ok");
    ["cm-id", "cm-fa", "cm-en", "cm-density"].forEach((id) => { $(id).value = ""; });
    await Promise.all([loadMaterials(), loadCatalog()]);
  } catch (error) { err.textContent = error.message; log(`ذخیرهٔ ماده سفارشی ناموفق بود: ${error.message}`, "error"); }
});

/* ---------------- راه‌اندازی ---------------- */
renderStages(); renderLog(); renderComposition();
loadMaterials(false);
loadElements();
loadCatalog();


$("download-scaled-dxf").addEventListener("click", () => {
  if (!state.scaledDxf?.base64) return;
  const binary = atob(state.scaledDxf.base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  const blob = new Blob([bytes], { type: "application/dxf" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url; anchor.download = state.scaledDxf.name;
  document.body.append(anchor); anchor.click(); anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  log("فایل DXF مقیاس‌شده دانلود شد: " + state.scaledDxf.name, "ok");
});
