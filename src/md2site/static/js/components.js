/* md2site v0.5 components runtime */
(function () {
"use strict";
var ns = (window.md2site = window.md2site || {});
if (typeof ns.onReady !== "function") {
ns.onReady = function (fn) {
if (document.readyState === "loading") {
document.addEventListener("DOMContentLoaded", fn);
} else {
fn();
}
};
}
function fallbackCopy(text) {
var ta = document.createElement("textarea");
ta.value = text;
ta.setAttribute("readonly", "");
ta.style.position = "fixed";
ta.style.top = "-9999px";
ta.style.left = "-9999px";
document.body.appendChild(ta);
ta.focus();
ta.select();
var ok = false;
try {
ok = document.execCommand("copy");
} catch (e) {
ok = false;
}
document.body.removeChild(ta);
return ok;
}
if (typeof ns.copyText !== "function") {
ns.copyText = function (text, announceEl) {
var finish = function (ok) {
var msg = ok ? "Copied" : "Copy failed";
var target = announceEl || document.getElementById("a11y-announcer");
if (target) {
target.textContent = msg;
}
return ok;
};
if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
return navigator.clipboard.writeText(text).then(
function () {
return finish(true);
},
function () {
return finish(fallbackCopy(text));
}
);
}
return Promise.resolve(finish(fallbackCopy(text)));
};
}
function getRootPrefix() {
var meta = document.querySelector('meta[name="md2site-root"]');
return meta ? meta.getAttribute("content") || "" : "";
}
function flashButtonLabel(btn, origLabel, ok) {
btn.textContent = ok ? "Copied" : "Copy failed";
if (btn._md2sTimer) {
window.clearTimeout(btn._md2sTimer);
}
btn._md2sTimer = window.setTimeout(function () {
btn.textContent = origLabel;
}, 1800);
}
function initPromptCopy() {
var btns = document.querySelectorAll(".copy-prompt");
for (var i = 0; i < btns.length; i++) {
(function (btn) {
btn.hidden = false;
var origLabel = btn.textContent || "Copy prompt";
btn.addEventListener("click", function () {
var panel = btn.closest(".prompt-panel");
var pre = panel ? panel.querySelector(".prompt-text") : null;
var text = pre ? pre.textContent || "" : "";
ns.copyText(text).then(function (ok) {
flashButtonLabel(btn, origLabel, ok);
});
});
})(btns[i]);
}
}
function loadMarkdownPayload(key, cb) {
var store = (window.__MD2SITE_MD__ = window.__MD2SITE_MD__ || {});
if (typeof store[key] === "string") {
cb(true, store[key]);
return;
}
var script = document.createElement("script");
script.src = getRootPrefix() + "assets/md/" + key + ".js";
script.onload = function () {
var val = window.__MD2SITE_MD__ && window.__MD2SITE_MD__[key];
cb(typeof val === "string", val || "");
};
script.onerror = function () {
cb(false, "");
};
document.head.appendChild(script);
}
function initCopyMarkdown() {
var btns = document.querySelectorAll(".copy-markdown");
for (var i = 0; i < btns.length; i++) {
(function (btn) {
btn.hidden = false;
var origLabel = btn.textContent || "Copy as Markdown";
btn.addEventListener("click", function () {
var key = btn.getAttribute("data-md-key") || "";
if (!key) {
flashButtonLabel(btn, origLabel, false);
return;
}
loadMarkdownPayload(key, function (loaded, mdText) {
if (!loaded) {
var ann = document.getElementById("a11y-announcer");
if (ann) {
ann.textContent = "Copy failed";
}
flashButtonLabel(btn, origLabel, false);
return;
}
ns.copyText(mdText).then(function (ok) {
flashButtonLabel(btn, origLabel, ok);
});
});
});
})(btns[i]);
}
}
function openStepForHash() {
var hash = window.location.hash;
if (!hash || hash.indexOf("#step-") !== 0) {
return;
}
var target = document.getElementById(hash.slice(1));
if (target && target.classList && target.classList.contains("step-details")) {
target.open = true;
}
}
function initStepsHelpers() {
var steps = document.querySelectorAll("details.step-details");
if (!steps.length) {
return;
}
openStepForHash();
window.addEventListener("hashchange", openStepForHash);
window.addEventListener("beforeprint", function () {
for (var i = 0; i < steps.length; i++) {
steps[i]._wasOpen = steps[i].open;
steps[i].open = true;
}
});
window.addEventListener("afterprint", function () {
for (var i = 0; i < steps.length; i++) {
if (steps[i]._wasOpen === false) {
steps[i].open = false;
}
}
});
}
function detectSortValue(cell) {
var raw = cell.getAttribute("data-sort-value");
var txt = (raw !== null ? raw : cell.textContent || "").trim();
if (!txt) {
return { kind: 3, val: "" };
}
if (/^\d{4}-\d{2}-\d{2}/.test(txt)) {
var ts = Date.parse(txt);
if (!isNaN(ts)) {
return { kind: 0, val: ts };
}
}
var numMatch = txt.match(/^([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*(?:[a-zA-Z%]+)?$/);
if (numMatch) {
var num = parseFloat(numMatch[1].replace(/,/g, ""));
if (!isNaN(num)) {
return { kind: 0, val: num };
}
}
if (/^\d+(?:\.\d+){1,3}$/.test(txt)) {
return {
kind: 1,
val: txt.split(".").map(function (p) {
return parseInt(p, 10);
}),
};
}
return { kind: 2, val: txt.toLowerCase(), raw: txt };
}
function compareSortVals(a, b) {
if (a.kind !== b.kind) {
return a.kind - b.kind;
}
if (a.kind === 0) {
return a.val - b.val;
}
if (a.kind === 1) {
var len = Math.max(a.val.length, b.val.length);
for (var i = 0; i < len; i++) {
var av = a.val[i] || 0;
var bv = b.val[i] || 0;
if (av !== bv) {
return av - bv;
}
}
return 0;
}
return (a.raw || a.val).localeCompare(b.raw || b.val, undefined, { numeric: true });
}
function initTables() {
var tables = document.querySelectorAll('table[data-sortable="true"]');
for (var t = 0; t < tables.length; t++) {
(function (table) {
var tbody = table.querySelector("tbody");
var thead = table.querySelector("thead");
if (!tbody || !thead) {
return;
}
var rows = Array.prototype.slice.call(tbody.querySelectorAll("tr"));
for (var r = 0; r < rows.length; r++) {
rows[r]._origIdx = r;
}
var ths = thead.querySelectorAll("th");
for (var c = 0; c < ths.length; c++) {
(function (th, colIdx) {
var btn = document.createElement("button");
btn.type = "button";
btn.className = "sort-btn";
while (th.firstChild) {
btn.appendChild(th.firstChild);
}
th.appendChild(btn);
btn.addEventListener("click", function () {
var cur = th.getAttribute("aria-sort");
var next = cur === "ascending" ? "descending" : cur === "descending" ? "none" : "ascending";
for (var k = 0; k < ths.length; k++) {
ths[k].removeAttribute("aria-sort");
}
var ordered = rows.slice();
if (next !== "none") {
th.setAttribute("aria-sort", next);
var dir = next === "ascending" ? 1 : -1;
ordered.sort(function (ra, rb) {
var ca = ra.children[colIdx];
var cb = rb.children[colIdx];
var cmp = compareSortVals(
ca ? detectSortValue(ca) : { kind: 3, val: "" },
cb ? detectSortValue(cb) : { kind: 3, val: "" }
);
return cmp !== 0 ? cmp * dir : ra._origIdx - rb._origIdx;
});
} else {
ordered.sort(function (ra, rb) {
return ra._origIdx - rb._origIdx;
});
}
var emptyRow = tbody.querySelector(".table-empty-row");
for (var m = 0; m < ordered.length; m++) {
tbody.appendChild(ordered[m]);
}
if (emptyRow) {
tbody.appendChild(emptyRow);
}
});
})(ths[c], c);
}
var wrap = table.parentElement;
var tools = wrap ? wrap.querySelector(".table-tools") : null;
if (tools && table.getAttribute("data-filterable") === "true") {
tools.hidden = false;
var input = tools.querySelector(".table-filter");
var statusEl = tools.querySelector(".table-filter-status");
var timer = null;
if (input) {
input.addEventListener("input", function () {
if (timer) {
window.clearTimeout(timer);
}
timer = window.setTimeout(function () {
var q = input.value.trim().toLowerCase();
var shown = 0;
for (var r2 = 0; r2 < rows.length; r2++) {
var hit = !q || (rows[r2].textContent || "").toLowerCase().indexOf(q) !== -1;
rows[r2].hidden = !hit;
if (hit) {
shown++;
}
}
var emptyRow = tbody.querySelector(".table-empty-row");
if (shown === 0) {
if (!emptyRow) {
emptyRow = document.createElement("tr");
emptyRow.className = "table-empty-row";
var td = document.createElement("td");
td.colSpan = Math.max(1, ths.length);
td.textContent = "No matching rows";
emptyRow.appendChild(td);
tbody.appendChild(emptyRow);
}
emptyRow.hidden = false;
} else if (emptyRow) {
emptyRow.hidden = true;
}
if (statusEl) {
statusEl.textContent = shown + " of " + rows.length + " rows";
}
}, 120);
});
}
}
})(tables[t]);
}
}
function serializeTaskListMd(ul, indent) {
var lines = [];
var items = ul.children;
for (var i = 0; i < items.length; i++) {
var li = items[i];
if (li.tagName !== "LI") {
continue;
}
var cb = li.querySelector('input[type="checkbox"]');
if (cb) {
var clone = li.cloneNode(true);
var subLists = clone.querySelectorAll("ul, ol");
for (var s = 0; s < subLists.length; s++) {
if (subLists[s].parentNode) {
subLists[s].parentNode.removeChild(subLists[s]);
}
}
var cbs = clone.querySelectorAll('input[type="checkbox"]');
for (var c = 0; c < cbs.length; c++) {
if (cbs[c].parentNode) {
cbs[c].parentNode.removeChild(cbs[c]);
}
}
var txt = (clone.textContent || "").replace(/\s+/g, " ").trim();
lines.push(indent + "- [" + (cb.checked ? "x" : " ") + "] " + txt);
}
var nested = li.querySelectorAll(":scope > ul, :scope > ol");
for (var n = 0; n < nested.length; n++) {
lines.push(serializeTaskListMd(nested[n], indent + "  "));
}
}
return lines.join("\n");
}
function initInteractiveTasks() {
var lists = document.querySelectorAll('ul[data-interactive-tasks="true"]');
for (var i = 0; i < lists.length; i++) {
(function (ul) {
var siteId = ul.getAttribute("data-site-id") || "default";
var pageKey = ul.getAttribute("data-page-key") || window.location.pathname;
var storageKey = "md2site-tasks:" + siteId + ":" + pageKey;
var cbs = ul.querySelectorAll('input[data-task-id]');
if (!cbs.length) {
return;
}
var defaults = {};
var validIds = {};
for (var j = 0; j < cbs.length; j++) {
var tid = cbs[j].getAttribute("data-task-id");
defaults[tid] = cbs[j].defaultChecked;
validIds[tid] = true;
cbs[j].disabled = false;
}
function readStore() {
try {
var raw = window.localStorage.getItem(storageKey);
return raw ? JSON.parse(raw) : {};
} catch (e) {
return null;
}
}
function writeStore(map) {
try {
window.localStorage.setItem(storageKey, JSON.stringify(map));
return true;
} catch (e) {
return false;
}
}
function applyMap(map) {
if (!map || typeof map !== "object") {
return;
}
for (var k = 0; k < cbs.length; k++) {
var id = cbs[k].getAttribute("data-task-id");
if (Object.prototype.hasOwnProperty.call(map, id) && validIds[id]) {
cbs[k].checked = Boolean(map[id]);
}
}
}
var initial = readStore();
var storageOk = initial !== null;
if (storageOk) {
applyMap(initial);
}
ul.addEventListener("change", function (ev) {
var t = ev.target;
if (!t || !t.hasAttribute("data-task-id")) {
return;
}
var stateMap = {};
for (var k = 0; k < cbs.length; k++) {
stateMap[cbs[k].getAttribute("data-task-id")] = cbs[k].checked;
}
if (!writeStore(stateMap) && !ul._warnedStorage) {
ul._warnedStorage = true;
var hint = document.createElement("p");
hint.className = "tasks-storage-note";
hint.textContent = "Checklist state could not be saved to localStorage.";
ul.parentNode.insertBefore(hint, ul.nextSibling);
}
});
window.addEventListener("storage", function (ev) {
if (ev.key === storageKey && ev.newValue) {
try {
applyMap(JSON.parse(ev.newValue));
} catch (e) {
}
}
});
var toolbar = document.createElement("div");
toolbar.className = "tasks-toolbar";
var copyBtn = document.createElement("button");
copyBtn.type = "button";
copyBtn.className = "tasks-copy-btn";
copyBtn.textContent = "Copy checked as Markdown";
copyBtn.addEventListener("click", function () {
var mdOut = serializeTaskListMd(ul, "");
ns.copyText(mdOut).then(function (ok) {
flashButtonLabel(copyBtn, "Copy checked as Markdown", ok);
});
});
var resetBtn = document.createElement("button");
resetBtn.type = "button";
resetBtn.className = "tasks-reset-btn";
resetBtn.textContent = "Reset";
resetBtn.addEventListener("click", function () {
for (var k = 0; k < cbs.length; k++) {
var id = cbs[k].getAttribute("data-task-id");
cbs[k].checked = Boolean(defaults[id]);
}
try {
window.localStorage.removeItem(storageKey);
} catch (e) {
}
});
toolbar.appendChild(copyBtn);
toolbar.appendChild(resetBtn);
ul.parentNode.insertBefore(toolbar, ul.nextSibling);
})(lists[i]);
}
}
function initAbbrPopovers() {
var abbrs = document.querySelectorAll("article abbr[title]");
if (!abbrs.length) {
return;
}
var pop = document.createElement("div");
pop.className = "abbr-popover";
pop.id = "md2site-abbr-popover";
pop.setAttribute("role", "tooltip");
pop.hidden = true;
document.body.appendChild(pop);
var active = null;
function hide() {
pop.hidden = true;
if (active) {
active.removeAttribute("aria-describedby");
active = null;
}
}
function show(el) {
var title = el.getAttribute("title");
if (!title) {
return;
}
if (active && active !== el) {
active.removeAttribute("aria-describedby");
}
active = el;
el.setAttribute("aria-describedby", pop.id);
pop.textContent = title;
pop.hidden = false;
var rect = el.getBoundingClientRect();
pop.style.left = Math.max(8, rect.left + window.scrollX) + "px";
pop.style.top = rect.bottom + window.scrollY + 6 + "px";
}
for (var i = 0; i < abbrs.length; i++) {
(function (el) {
if (!el.hasAttribute("tabindex")) {
el.setAttribute("tabindex", "0");
}
el.addEventListener("focus", function () {
show(el);
});
el.addEventListener("mouseenter", function () {
show(el);
});
el.addEventListener("blur", hide);
el.addEventListener("mouseleave", hide);
el.addEventListener("click", function () {
if (active === el && !pop.hidden) {
hide();
} else {
show(el);
}
});
})(abbrs[i]);
}
document.addEventListener("keydown", function (ev) {
if (ev.key === "Escape") {
hide();
}
});
}
function initCopySvg() {
var btns = document.querySelectorAll(".svg-figure .copy-svg");
for (var i = 0; i < btns.length; i++) {
(function (btn) {
btn.hidden = false;
btn.addEventListener("click", function () {
var fig = btn.closest(".svg-figure");
var svg = fig ? fig.querySelector("svg") : null;
if (!svg) return;
var clone = svg.cloneNode(true);
if (!clone.getAttribute("xmlns")) {
clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
}
ns.copyText(clone.outerHTML, btn, "Copied!");
});
})(btns[i]);
}
}
ns.onReady(function () {
initPromptCopy();
initCopyMarkdown();
initStepsHelpers();
initTables();
initInteractiveTasks();
initAbbrPopovers();
initCopySvg();
});
})();
