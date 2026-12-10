"use strict";
/* 資金流向觀測台：共用工具與圖表（純 SVG，無外部函式庫） */

const GFD = JSON.parse(document.getElementById("gfd-data").textContent);
const A = GFD.analysis;

/* 用到才載入的大塊資料（build.py LAZY_KEYS）：事件衝擊、訊號劇本、沙盤推演、完整日線、鉅亨每日（最新一天／全部）、時事（news_events）。
   GFD.lazy[鍵] 是網址（公開版，docs/data/*.json）或 "#元素 id"（本機單檔版，同頁另一個 JSON 區塊）。
   沒有 GFD.lazy 的舊頁面＝資料都已內嵌，一律視為已就緒。 */
const LAZY = GFD.lazy || {};
const LAZY_DONE = {}, LAZY_PENDING = {};
const dataReady = (key) => !LAZY[key] || !!LAZY_DONE[key];
function needData(key) {
  if (dataReady(key)) return Promise.resolve();
  if (!LAZY_PENDING[key]) {
    const src = LAZY[key];
    const get = src[0] === "#"
      ? new Promise((ok) => setTimeout(ok, 0)).then(() => JSON.parse(document.getElementById(src.slice(1)).textContent))
      : fetch(src).then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); });
    LAZY_PENDING[key] = get.then((v) => { applyLazy(key, v); LAZY_DONE[key] = true; },
      (err) => { delete LAZY_PENDING[key]; throw err; });   // 失敗不記住，下次再試
  }
  return LAZY_PENDING[key];
}
function applyLazy(key, v) {
  if (key === "cascade" || key === "playbook" || key === "scenario") A[key] = v;
  if (key === "scenario" && typeof scSyncSettings === "function") scSyncSettings(v);   // 設定檔的白話名稱與門檻（63-settings.js）
  else if (key === "daily") GFD.daily = v;
  else if (key === "daily_latest") GFD.daily_latest = v;
  else if (key === "news_events") GFD.news_events = v;   // 時事分頁（45-news.js）
  else if (key === "news_history") GFD.news_history = v; // 時事分頁「過去的時事」點開某一天才載入（45-news.js）
  else if (key === "casestudy") GFD.casestudy = v;       // 沙盤推演的「事件研究」檢視（71-casestudy.js）
  else if (key === "inst13f") GFD.inst13f = v;           // 大型對沖基金 13F（71-inst13f.js，事件研究分頁的一段）
  else if (key === "policyflow") GFD.policyflow = v;     // 事件研究的「央行政策與資金流」那一段（71-policyflow.js）
  else if (key === "twmarket") GFD.twmarket = v;         // 「台股」分頁（22-twmarket.js）
  else if (key === "cot") GFD.cot = v;                   // 「熱錢部位」分頁（23-cot.js）
  else if (key === "profiles") GFD.profiles = v;         // 「機構檔案」分頁（24-profiles.js）
  else if (key === "shorts") GFD.shorts = v;             // 機構具名空單（74-shorts.js，「機構檔案」分頁的一段）
  else if (key === "nport") GFD.nport = v;               // 「機構檔案」分頁的 N-PORT 那一段（81-nport.js）
  else if (key === "audit") GFD.audit = v;               // 數字稽核橫條（76-audit.js，機構檔案與熱錢部位分頁最上面）
  else if (key === "longview") GFD.longview = v;         // 「時間軸」分頁（21-longview.js）
  else if (key === "detail") {
    Object.assign(DETAIL, v);                        // DETAIL 和 GFD.detail 是同一個物件：尾巴換成完整日線
    for (const k of Object.keys(INSTR_CACHE)) delete INSTR_CACHE[k];
  }
}
// 預先下載只對公開版的網址有意義；本機版的資料就在頁面裡，預先解析只會讓滑過按鈕時卡一下
const prefetch = (keys) => { for (const k of keys) if (LAZY[k] && LAZY[k][0] !== "#") needData(k).catch(() => {}); };
/* 分頁需要的大塊資料：還沒到就先顯示載入中，到了再畫；滑過分頁鈕就先開始下載 */
const TAB_NEEDS = { cascade: ["cascade"], playbook: ["playbook"], scenario: ["scenario"], daily: ["daily_latest"], news: ["news_events"], casestudy: ["casestudy"], twmarket: ["twmarket"], cot: ["cot"], profiles: ["profiles"], long: ["longview"] };
function loadingNote(text) { return h("p", { class: "empty loading", role: "status" }, h("span", { class: "spin", "aria-hidden": "true" }), text); }
function loadFailed(err, retry) {
  return h("div", { class: "empty" }, `資料載入失敗（${err.message}）。`,
    h("button", { class: "tool", type: "button", onclick: retry }, "再試一次"));
}
function lazyTab(id, draw) {
  return (root, redo) => {
    const keys = TAB_NEEDS[id] || [];
    if (keys.every(dataReady)) { root._lazyTicket = null; return draw(root, redo); }
    root.replaceChildren(loadingNote("載入資料中…"));
    const ticket = root._lazyTicket = {};          // 等待期間又被要求重畫（例如換了期間）：只讓最後一次生效
    Promise.all(keys.map(needData)).then(() => {
      if (root._lazyTicket !== ticket) return;
      root.dataset.range = state.range;            // 和啟動程式的重畫判斷對齊（失敗後按「再試一次」成功時也要補回）
      const outer = root.closest(".tab");
      if (outer && outer !== root) outer.dataset.range = state.range;
      try { draw(root, redo); addToc(root); } catch (err) {
        root.replaceChildren(h("p", { class: "empty" }, `這個分頁繪製失敗：${err.message}`));
        console.error(err);
      }
    }, (err) => {
      if (root._lazyTicket !== ticket) return;
      root.replaceChildren(loadFailed(err, () => lazyTab(id, draw)(root, redo)));
      delete root.dataset.range;                   // 啟動程式看到範圍標記不符就會重畫：切走再切回來會自動再試一次
      const tab = root.closest(".tab");            // 沙盤推演的檢視容器在分頁裡面：啟動程式看的是外層分頁的標記
      if (tab && tab !== root) delete tab.dataset.range;
    });
  };
}
const MONTHS = A.months;
const XS = MONTHS.map((m) => { const [y, mo] = m.split("-").map(Number); return y + (mo - 1) / 12; });
const SVGNS = "http://www.w3.org/2000/svg";
const EVENT_BANDS = (A.events_cfg || []).map((e) => ({ start: e.start, end: e.end, name: e.name }));
const RANGES = [["all", "全期"], ["20", "20 年"], ["10", "10 年"], ["5", "5 年"], ["3", "3 年"], ["1", "1 年"]];

const store = {
  get(k, d) { try { const v = localStorage.getItem("gfd:" + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem("gfd:" + k, JSON.stringify(v)); } catch (e) { /* 無痕視窗等情況直接略過 */ } },
};
const state = { range: store.get("range", "all"), hidden: store.get("hidden", {}) };

/* ── DOM ── */
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "html") el.innerHTML = v;
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) {
    if (kid == null || kid === false) continue;
    el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
function sv(tag, attrs, text) {
  const el = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v != null) el.setAttribute(k, v);
  if (text != null) el.textContent = text;
  return el;
}
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fin = (v) => typeof v === "number" && isFinite(v);

/* ── 格式 ── */
function fmtNum(v, d) {
  if (!fin(v)) return "—";
  const a = Math.abs(v);
  if (d == null) d = a >= 1000 ? 0 : a >= 100 ? 1 : a >= 10 ? 2 : a >= 1 ? 3 : 4;
  return v.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
}
function fmtSigned(v, d = 1, suf = "") {
  if (!fin(v)) return "—";
  const t = Math.abs(v).toFixed(d);
  return (Number(t) === 0 ? "±" : v > 0 ? "+" : "−") + t + suf;
}
const dirClass = (v) => (!fin(v) || v === 0 ? "flat" : v > 0 ? "up" : "down");
const arrow = (v) => (!fin(v) || v === 0 ? "" : v > 0 ? "▲" : "▼");
function chg(v, d = 1, suf = "%") { return h("span", { class: dirClass(v) }, `${arrow(v)} ${fmtSigned(v, d, suf)}`.trim()); }
function chgHTML(v, d = 1, suf = "%") { return `<span class="${dirClass(v)}">${arrow(v)} ${fmtSigned(v, d, suf)}</span>`; }
function fmtAxis(v) {
  const a = Math.abs(v);
  if (a >= 1e6) return (v / 1e6).toFixed(a >= 1e7 ? 0 : 1) + "M";
  if (a >= 1e4) return (v / 1e3).toFixed(0) + "k";
  if (a >= 100) return v.toFixed(0);
  if (a >= 10) return v.toFixed(a % 1 ? 1 : 0);
  return String(+v.toFixed(2));
}
function seriesFmt(sid) {
  const s = A.series[sid];
  if (!s) return (v) => fmtNum(v);
  if (s.kind === "yield") return (v) => (fin(v) ? v.toFixed(2) + "%" : "—");
  const unit = s.unit && !["點", "指數", "比值"].includes(s.unit) ? " " + s.unit : "";
  return (v) => (fin(v) ? fmtNum(v) + unit : "—");
}
function ser(sid, slot, extra) {
  const s = A.series[sid];
  return Object.assign({ key: sid, name: s ? s.name : sid, color: `var(--s${slot})`, values: s ? s.values : [], fmt: seriesFmt(sid) }, extra || {});
}
const has = (sid) => !!(A.series[sid] && A.series[sid].stats);

/* ── 期間 ── */
function rangeStart() {
  if (state.range === "all") return 0;
  return Math.max(0, MONTHS.length - 1 - Number(state.range) * 12);
}
function rangeChips(onChange) {
  const wrap = h("div", { class: "chips", role: "group", "aria-label": "期間" }, h("span", { class: "lab" }, "期間"));
  for (const [k, label] of RANGES) {
    wrap.append(h("button", {
      class: "chip", type: "button", "aria-pressed": String(state.range === k),
      onclick: () => { state.range = k; store.set("range", k); onChange(); },
    }, label));
  }
  return wrap;
}

/* ── 尺寸變化重繪 ──
   不另外留一份「畫過的外框」清單：以前有一個只增不減的 Set（原本要給 redrawVisible 用，但沒有任何地方呼叫它），
   換掉的圖表外框永遠留在記憶體裡，連續切換幾百次之後頁面會卡死。ResizeObserver 對觀察目標只留弱參考，外框離開頁面後瀏覽器會自己回收。 */
const ro = new ResizeObserver((entries) => {
  for (const e of entries) {
    const host = e.target;
    const w = Math.round(e.contentRect.width);
    if (w && host._w !== w && host._render) { host._w = w; requestAnimationFrame(() => host.isConnected && host._render()); }
  }
});
function mount(host, render) {
  host._render = render;
  ro.observe(host);
  if (host.clientWidth) { host._w = host.clientWidth; render(); } else requestAnimationFrame(() => { host._w = host.clientWidth; render(); });
}

/* ── 提示框 ── */
const tipEl = document.getElementById("tip");
function showTip(html, x, y) {
  tipEl.innerHTML = html;
  tipEl.hidden = false;
  const r = tipEl.getBoundingClientRect();
  let left = x + 14, top = y + 14;
  if (left + r.width > innerWidth - 8) left = x - r.width - 14;
  if (top + r.height > innerHeight - 8) top = y - r.height - 14;
  tipEl.style.left = Math.max(8, left) + "px";
  tipEl.style.top = Math.max(8, top) + "px";
}
function hideTip() { tipEl.hidden = true; }
const tipRow = (color, name, val) => `<div class="tip-r"><i style="background:${color}"></i><span>${esc(name)}</span><b>${val}</b></div>`;

/* ── 刻度 ── */
function linTicks(lo, hi, count) {
  if (lo === hi) { lo -= 1; hi += 1; }
  const raw = (hi - lo) / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const err = raw / mag;
  const step = (err >= 7.5 ? 10 : err >= 3.5 ? 5 : err >= 1.5 ? 2 : 1) * mag;
  const min = Math.floor(lo / step) * step, max = Math.ceil(hi / step) * step;
  const ticks = [];
  for (let v = min; v <= max + step * 1e-6; v += step) ticks.push(+v.toFixed(10));
  return { min, max, ticks };
}
function logTicks(lo, hi) {
  const out = [];
  for (let e = Math.floor(Math.log10(lo)); e <= Math.ceil(Math.log10(hi)); e++) {
    for (const m of [1, 2, 5]) { const v = m * 10 ** e; if (v >= lo && v <= hi) out.push(v); }
  }
  if (out.length < 3) return linTicks(lo, hi, 4).ticks.filter((v) => v > 0 && v >= lo && v <= hi);
  if (out.length > 9) return out.filter((v) => /^1/.test(String(v)) || /^5/.test(String(v)));
  return out;
}
/* 橫軸時間標籤（2026-12-10 擁有者「都要加時間在橫軸」）：class xtime（tests/test_xaxis_time.py 用它找標籤）。
   置中放在刻度上；字寬估計會超出圖的左右邊（viewBox 0～W）時改成靠邊對齊（x 不動，只換 text-anchor），不會被裁掉。
   px＝字級（估寬用，多抓 1px）；attrs 可以帶 class、style 等，class 會接在 xtime 後面；
   attrs.lo＝左邊界（例：繪圖區左緣 ml）：置中會伸進縱軸刻度數字那一欄時，改成從刻度往右寫 */
function xtText(x, y, label, W, attrs = {}, px = 11) {
  const { lo = 1, ...rest } = attrs;
  const half = vzW(label, px + 1) / 2;
  const anchor = x + half > W - 1 ? "end" : x - half < lo ? "start" : "middle";
  const cls = ["xtime", rest.class].filter(Boolean).join(" ");
  return sv("text", Object.assign({}, rest, { x: Math.max(1, Math.min(W - 1, x)), y, "text-anchor": anchor, class: cls }), label);
}
function bandsAt(label) { return EVENT_BANDS.filter((b) => label >= b.start && label <= b.end).map((b) => b.name); }

/* ── 折線圖（單一 Y 軸；指數化或原始值） ── */
function lineChart(host, o) {
  const xs = o.xs || XS, labels = o.labels || MONTHS;
  const i0 = Math.min(o.start ?? 0, xs.length - 1), i1 = xs.length - 1;
  const hidden = o.hidden || new Set();
  const data = o.series.filter((s) => !hidden.has(s.key)).map((s) => {
    let base = null;
    const plot = s.values.map((v, i) => {
      if (i < i0 || !fin(v)) return null;
      if (o.mode !== "index") return v;
      if (base == null) base = v;
      return base > 0 ? (v / base) * 100 : null;
    });
    return Object.assign({}, s, { plot });
  });
  let lo = Infinity, hi = -Infinity;
  for (const d of data) for (let i = i0; i <= i1; i++) { const v = d.plot[i]; if (v != null) { lo = Math.min(lo, v); hi = Math.max(hi, v); } }
  if (!isFinite(lo)) { host.replaceChildren(h("p", { class: "empty" }, "這個期間沒有資料（或所有序列都被隱藏）")); return; }
  for (const r of o.refs || []) { lo = Math.min(lo, r.y); hi = Math.max(hi, r.y); }
  const W = Math.max(260, host.clientWidth || 600), H = o.height || 260;
  const useLog = !!o.log && lo > 0;
  let y0, y1, ticks;
  if (o.yDomain) { [y0, y1] = o.yDomain; ticks = linTicks(y0, y1, 4).ticks.filter((t) => t >= y0 - 1e-9 && t <= y1 + 1e-9); }
  else if (useLog) { y0 = lo / 1.06; y1 = hi * 1.06; ticks = logTicks(y0, y1); }
  else { const t = linTicks(lo, hi, H < 200 ? 3 : 5); y0 = t.min; y1 = t.max; ticks = t.ticks; }
  const yFmt = o.yFmt || fmtAxis;
  const ml = Math.max(...ticks.map((t) => yFmt(t).length)) * 6.9 + 12;
  const direct = o.direct !== false && data.length <= 4 && W > 560;
  const mr = direct ? Math.min(170, Math.max(...data.map((d) => d.name.length)) * 11.5 + 18) : 12;
  const mt = 10, mb = 24, pw = W - ml - mr, ph = H - mt - mb;
  const X = (x) => ml + ((x - xs[i0]) / ((xs[i1] - xs[i0]) || 1)) * pw;
  const Y = (v) => (useLog
    ? mt + (1 - (Math.log(v) - Math.log(y0)) / (Math.log(y1) - Math.log(y0))) * ph
    : mt + (1 - (v - y0) / (y1 - y0 || 1)) * ph);
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", class: "line-chart", "aria-label": o.label || "折線圖" });

  for (const t of ticks) {
    const y = Y(t);
    if (y < mt - 1 || y > mt + ph + 1) continue;
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: y, y2: y, style: "stroke:var(--grid);stroke-width:1" }));
    svg.append(sv("text", { x: ml - 8, y: y + 3.5, "text-anchor": "end" }, yFmt(t)));
  }
  // X 軸：年份或月份
  const span = xs[i1] - xs[i0];
  const byDay = String(labels[i1] || "").length >= 10;  // 日期精度到日（日線、週線）
  const maxTicks = Math.max(2, Math.floor(pw / 72));
  if (byDay && span < 0.3) {
    const step = Math.max(1, Math.ceil((i1 - i0) / maxTicks));
    for (let i = i0; i <= i1; i += step) svg.append(xtText(X(xs[i]), H - 6, labels[i].slice(5), W));
  } else if (span < 2.5 && String(labels[i1] || "").length >= 7) {
    const every = [1, 2, 3, 6].find((e) => (span * 12) / e <= maxTicks) || 6;
    let prev = null;
    for (let i = i0; i <= i1; i++) {
      const ym = labels[i].slice(0, 7);
      if (ym === prev) continue;
      const isFirst = prev === null;
      prev = ym;
      if (isFirst && byDay) continue;  // 區間第一個月通常不是從月初開始
      if ((Number(ym.slice(5, 7)) - 1) % every) continue;
      svg.append(xtText(X(xs[i]), H - 6, ym, W));
    }
  } else {
    const maxT = Math.max(2, Math.floor(pw / 62));
    const step = [1, 2, 5, 10].find((s) => span / s <= maxT) || 10;
    for (let y = Math.ceil(xs[i0]); y <= xs[i1]; y++) {
      if (y % step) continue;
      const x = X(y);
      svg.append(sv("line", { x1: x, x2: x, y1: mt + ph, y2: mt + ph + 4, style: "stroke:var(--line-strong)" }));
      svg.append(xtText(x, H - 6, String(y), W));
    }
  }
  svg.append(sv("line", { x1: ml, x2: ml + pw, y1: mt + ph, y2: mt + ph, style: "stroke:var(--line-strong);stroke-width:1" }));

  for (const b of o.bands || []) {
    const a = MONTHS.indexOf(b.start), z = MONTHS.indexOf(b.end);
    if (a < 0 || z < i0) continue;
    const xa = X(xs[Math.max(a, i0)]), xz = X(xs[Math.min(z, i1)]);
    svg.append(sv("rect", { x: xa, y: mt, width: Math.max(2, xz - xa), height: ph, style: "fill:var(--band)" }));
    if (xz - xa > 44) svg.append(sv("text", { x: xa + 4, y: mt + 12, style: "font-size:11px" }, b.name.length > 6 ? b.name.slice(0, 6) + "…" : b.name));
  }
  for (const r of o.refs || []) {
    const y = Y(r.y);
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: y, y2: y, style: "stroke:var(--line-strong);stroke-width:1" }));
    if (r.label) svg.append(sv("text", { x: ml + 6, y: y - 4 }, r.label));
  }

  for (const d of data) {
    let path = "", pen = false, segs = 0, firstX = null, lastX = null;
    for (let i = i0; i <= i1; i++) {
      const v = d.plot[i];
      if (v == null || (useLog && v <= 0)) { pen = false; continue; }
      const x = X(xs[i]).toFixed(1), y = Y(v).toFixed(1);
      if (!pen) segs++;
      path += `${pen ? "L" : "M"}${x},${y}`;
      pen = true;
      if (firstX == null) firstX = x;
      lastX = x;
    }
    if (o.area && data.length === 1 && segs === 1) {
      const base = !useLog && y0 < 0 && y1 > 0 ? Y(0) : mt + ph;
      svg.append(sv("path", { d: `${path}L${lastX},${base}L${firstX},${base}Z`, style: `fill:color-mix(in srgb, ${d.color} 12%, transparent);stroke:none` }));
    }
    svg.append(sv("path", { d: path, style: `fill:none;stroke:${d.color};stroke-width:${d.width || 1.8};stroke-linejoin:round;stroke-linecap:round` }));
  }

  if (direct) {
    const ends = data.map((d) => {
      for (let i = i1; i >= i0; i--) if (d.plot[i] != null && !(useLog && d.plot[i] <= 0)) return { d, x: X(xs[i]), y: Y(d.plot[i]), y0: Y(d.plot[i]) };
      return null;
    }).filter(Boolean).sort((a, b) => a.y - b.y);
    for (let k = 1; k < ends.length; k++) if (ends[k].y - ends[k - 1].y < 14) ends[k].y = ends[k - 1].y + 14;
    const over = ends.length ? ends[ends.length - 1].y - (mt + ph) : 0;
    if (over > 0) ends.forEach((e) => { e.y -= over; });
    for (const e of ends) {
      svg.append(sv("circle", { cx: e.x, cy: e.y0, r: 3, style: `fill:${e.d.color};stroke:var(--surface);stroke-width:2` }));
      svg.append(sv("text", { x: ml + pw + 8, y: e.y + 4, class: "lbl" }, e.d.name));
    }
  }

  // 十字準線與提示
  const cross = sv("line", { y1: mt, y2: mt + ph, style: "stroke:var(--ink-2);stroke-width:1;opacity:.45", visibility: "hidden" });
  const dots = data.map((d) => sv("circle", { r: 4, style: `fill:${d.color};stroke:var(--surface);stroke-width:2`, visibility: "hidden" }));
  const hit = sv("rect", { x: ml, y: mt, width: Math.max(1, pw), height: ph, class: "hit", tabindex: 0, "aria-label": `${o.label || "圖表"}：用左右方向鍵查看各月數值` });
  svg.append(cross, ...dots, hit);
  let cur = null;
  const tipFmt = o.tipFmt || ((r) => (r.d.fmt ? r.d.fmt(r.raw) : fmtNum(r.raw)) + (o.mode === "index" ? ` <span class="muted">· ${fmtNum(r.v, 0)}</span>` : ""));
  function at(i) {
    i = Math.max(i0, Math.min(i1, i));
    cur = i;
    const x = X(xs[i]);
    cross.setAttribute("x1", x); cross.setAttribute("x2", x); cross.setAttribute("visibility", "visible");
    const rows = [];
    data.forEach((d, k) => {
      const v = d.plot[i];
      if (v == null || (useLog && v <= 0)) { dots[k].setAttribute("visibility", "hidden"); return; }
      dots[k].setAttribute("cx", x); dots[k].setAttribute("cy", Y(v)); dots[k].setAttribute("visibility", "visible");
      rows.push({ d, v, raw: d.values[i] });
    });
    rows.sort((a, b) => b.v - a.v);
    const ev = o.bands ? bandsAt(labels[i]) : [];
    const extra = o.tipNote ? o.tipNote(i) : "";
    const html = `<div class="tip-h">${esc(labels[i])}${o.mode === "index" ? "　指數化" : ""}</div>`
      + (rows.length ? rows.map((r) => tipRow(r.d.color, r.d.name, tipFmt(r))).join("") : '<div class="muted">無資料</div>')
      + (ev.length ? `<div class="tip-note">危機區間：${esc(ev.join("、"))}</div>` : "")
      + (extra ? `<div class="tip-note">${extra}</div>` : "");
    return { x, html };
  }
  function nearest(clientX) {
    const r = svg.getBoundingClientRect();
    const px = (clientX - r.left) * (W / r.width);
    const xv = xs[i0] + ((px - ml) / pw) * (xs[i1] - xs[i0]);
    let a = i0, b = i1;
    while (b - a > 1) { const m = (a + b) >> 1; if (xs[m] < xv) a = m; else b = m; }
    return xv - xs[a] < xs[b] - xv ? a : b;
  }
  function clear() { cross.setAttribute("visibility", "hidden"); dots.forEach((d) => d.setAttribute("visibility", "hidden")); hideTip(); }
  hit.addEventListener("pointermove", (e) => { const r = at(nearest(e.clientX)); showTip(r.html, e.clientX, e.clientY); });
  hit.addEventListener("pointerleave", clear);
  hit.addEventListener("blur", clear);
  hit.addEventListener("keydown", (e) => {
    const keys = { ArrowLeft: -1, ArrowRight: 1, Home: -1e9, End: 1e9 };
    if (!(e.key in keys)) return;
    e.preventDefault();
    const r = at((cur ?? i1) + keys[e.key]);
    const b = svg.getBoundingClientRect();
    showTip(r.html, b.left + r.x * (b.width / W), b.top + mt + 24);
  });
  host.replaceChildren(svg);
}

/* ── 表格替代視圖 ── */
function seriesTable(series, i0, mode) {
  const idx = [];
  for (let i = MONTHS.length - 1; i >= i0; i--) if (i === MONTHS.length - 1 || MONTHS[i].endsWith("-12")) idx.push(i);
  const head = h("tr", {}, h("th", {}, "月份"), series.map((s) => h("th", { class: "n" }, s.name)));
  const rows = idx.map((i) => h("tr", {}, h("td", { class: "n" }, MONTHS[i]), series.map((s) => h("td", { class: "n" }, s.fmt ? s.fmt(s.values[i]) : fmtNum(s.values[i])))));
  return h("table", { class: "data" }, h("thead", {}, head), h("tbody", {}, rows));
}

/* ── 卡片、圖例 ── */
function card({ title, sub, span = 12, note }) {
  const tools = h("div", { class: "tools" });
  const body = h("div");
  const el = h("article", { class: `card span-${span}` },
    h("div", { class: "card-h" }, h("div", {}, h("h3", {}, title), sub ? h("p", { class: "card-sub" }, sub) : null), tools),
    body, note ? h("p", { class: "note" }, note) : null);
  return { el, body, tools };
}
/* 收合卡（2026-10-02）：預設只有標題與說明，按「展開」才畫內容。總覽要輕，熱圖、危機表這種大東西用到才算；記住開合狀態 */
function foldCard({ title, sub, span = 12, note, key, render }) {
  const c = card({ title, sub, span, note });
  const noteEl = c.el.querySelector(":scope > .note");
  let open = !!store.get("fold:" + key, false), drawn = false;
  const btn = h("button", { class: "tool", type: "button" }, "展開");
  const set = (v, remember = true) => {
    if (v && !drawn) {
      // 先畫成功才算展開：畫圖出錯只影響這張卡，不記住「展開」，否則之後每次進來都會把整個分頁弄壞
      // 每次都從空白卡片重畫；失敗時連同畫到一半加進標題列的按鈕一起拿掉，重試才不會疊兩份
      const keep = new Set(c.tools.children);
      c.body.replaceChildren();
      try {
        render(c.body, c.tools);
        drawn = true;
      } catch (err) {
        console.error(err);
        [...c.tools.children].forEach((el) => { if (!keep.has(el)) el.remove(); });
        c.body.replaceChildren(h("p", { class: "empty" }, `這張圖繪製失敗：${err.message}　`,
          h("button", { class: "tool", type: "button", onclick: () => set(true) }, "再試一次")));
        c.body.hidden = false;
        c.el.classList.remove("folded");
        btn.textContent = "收合";
        btn.setAttribute("aria-expanded", "true");
        open = true;
        store.set("fold:" + key, false);
        return;
      }
    }
    open = v;
    if (remember) store.set("fold:" + key, v);
    btn.textContent = v ? "收合" : "展開";
    btn.setAttribute("aria-expanded", String(v));
    c.body.hidden = !v;
    if (noteEl) noteEl.hidden = !v;
    c.el.classList.toggle("folded", !v);
  };
  btn.addEventListener("click", () => set(!open));
  c.tools.append(btn);
  set(open, false);
  return Object.assign(c, { open: () => set(true) });
}
// 滑鼠移到／手指按到會打開單一標的檢視的按鈕上，就先在背景下載完整日線
function warmDetail(btn) {
  if (dataReady("detail")) return btn;
  const go = () => prefetch(["detail"]);
  btn.addEventListener("pointerenter", go, { once: true });
  btn.addEventListener("pointerdown", go, { once: true });
  btn.addEventListener("focus", go, { once: true });
  return btn;
}
function toolButton(label, pressed, onclick) {
  const b = h("button", { class: "tool", type: "button", "aria-pressed": String(pressed) }, label);
  b.addEventListener("click", () => { const now = b.getAttribute("aria-pressed") !== "true"; b.setAttribute("aria-pressed", String(now)); onclick(now); });
  return b;
}
function legend(series, key, onToggle) {
  const hid = new Set(state.hidden[key] || []);
  const el = h("div", { class: "legend" });
  for (const s of series) {
    const b = h("button", { class: "lg", type: "button", "aria-pressed": String(!hid.has(s.key)), title: "點一下顯示／隱藏" },
      h("i", { style: `background:${s.color}` }), h("span", {}, s.name));
    b.addEventListener("click", () => {
      if (hid.has(s.key)) hid.delete(s.key); else hid.add(s.key);
      state.hidden[key] = [...hid];
      store.set("hidden", state.hidden);
      b.setAttribute("aria-pressed", String(!hid.has(s.key)));
      onToggle();
    });
    el.append(b);
  }
  return { el, hid };
}

/* ── 單一標的線圖（日／週／月／年） ── */
const DETAIL = GFD.detail || {};
const DAY_MS = 86400000;
const RES_LABEL = { d: "日", w: "週", m: "月", y: "年" };
// [鍵, 標籤, 年數]
const RES_RANGES = {
  d: [["1m", "1 個月", 1 / 12], ["3m", "3 個月", 0.25], ["6m", "6 個月", 0.5], ["1y", "1 年", 1], ["3y", "3 年", 3]],
  w: [["1y", "1 年", 1], ["3y", "3 年", 3], ["5y", "5 年", 5], ["10y", "10 年", 10], ["15y", "15 年", 15]],
  m: [["5y", "5 年", 5], ["10y", "10 年", 10], ["20y", "20 年", 20], ["all", "全期", 99]],
  y: [["all", "全期", 99]],
};
const RES_DEFAULT = { d: "6m", w: "3y", m: "all", y: "all" };
const isoDay = (n) => new Date(n * DAY_MS).toISOString().slice(0, 10);
function dayToX(n) {
  const d = new Date(n * DAY_MS), y = d.getUTCFullYear(), a = Date.UTC(y, 0, 1);
  return y + (d - a) / (Date.UTC(y + 1, 0, 1) - a);
}
const LEADER_BY_ID = {};
for (const L of Object.values(A.leaders || {})) for (const it of L.items) LEADER_BY_ID[it.id] = it;
const isRate = (unit) => unit === "%" || unit === "個百分點";
function fmtUnit(v, unit) {
  if (!fin(v)) return "—";
  if (unit === "%") return v.toFixed(3) + "%";
  if (unit === "個百分點") return fmtSigned(v, 2) + " 個百分點";
  if (!unit || ["點", "指數", "比值", "2010=100"].includes(unit)) return fmtNum(v);
  return `${fmtNum(v)} ${unit}`;
}

/* 有日線來源的用日線彙整出週／月／年；只有月資料的（央行、世界銀行、比值）只提供月／年 */
const INSTR_CACHE = {};
function instrument(sid) {
  if (sid in INSTR_CACHE) return INSTR_CACHE[sid];
  const meta = A.series[sid] || LEADER_BY_ID[sid];
  let out = null;
  const D = DETAIL[sid];
  if (meta && D) {
    const note = { d: "日收盤", w: "週收盤（該週最後交易日）", m: "月收盤（該月最後交易日）", y: "年收盤" };
    const res = {};
    for (const r of ["d", "w", "m", "y"]) {
      const blk = D[r];
      if (!blk || blk[0].length < 2) continue;
      res[r] = { xs: blk[0].map(dayToX), labels: blk[0].map((n) => (r === "y" ? isoDay(n).slice(0, 4) : r === "m" ? isoDay(n).slice(0, 7) : isoDay(n))),
        values: blk[1], unit: D.unit, src: `${D.src}・${note[r]}${D.stale ? "・本次抓取失敗，沿用上次資料" : ""}` };
    }
    out = { name: meta.name, res };
  } else if (meta) {
    const unit = A.series[sid] ? A.series[sid].unit : "";
    const note = A.series[sid] ? A.series[sid].note : "還原權息月報酬";
    const xs = [], labels = [], values = [];
    meta.values.forEach((v, i) => { if (fin(v)) { xs.push(XS[i]); labels.push(MONTHS[i]); values.push(v); } });
    if (values.length >= 2) {
      const yx = [], yl = [], yv = [];
      labels.forEach((l, i) => {
        if (i === labels.length - 1 || labels[i + 1].slice(0, 4) !== l.slice(0, 4)) { yx.push(xs[i]); yl.push(l.slice(0, 4)); yv.push(values[i]); }
      });
      out = { name: meta.name, res: {
        m: { xs, labels, values, unit, src: `${note}・月資料（這個標的沒有日線來源）` },
        y: { xs: yx, labels: yl, values: yv, unit, src: `${note}・年底值` } } };
    }
  }
  INSTR_CACHE[sid] = out;
  return out;
}

function singleEngine(key, getSeries, redraw) {
  const ctl = h("div", { class: "viewer-ctl" });
  ctl.hidden = true;
  let pick = store.get("pick:" + key, null);
  let res = store.get("res:" + key, "d");
  let rng = store.get("rng:" + key, null);
  // 等完整日線時只掛一次 then；不論成功或失敗都交給 redraw()，由當下的模式決定畫什麼
  // （等待中可能已切成表格或關掉單一標的）。waitErr＝上一次下載失敗，下一次單一標的繪製時顯示一次
  let waiting = false, waitBox = null, waitErr = null;
  const save = () => { store.set("pick:" + key, pick); store.set("res:" + key, res); store.set("rng:" + key, rng); };
  const seg = (label, items, current, onPick) => h("div", { class: "seg", role: "group", "aria-label": label }, items.map(([k, text, disabled]) => {
    const b = h("button", { type: "button", "aria-pressed": String(k === current), disabled: disabled || null,
      title: disabled ? "這個標的沒有這個週期的資料" : null }, text);
    b.addEventListener("click", () => onPick(k));
    return b;
  }));

  function render(host, tbl, table, useLog) {
    if (!dataReady("detail")) {             // 頁面只內嵌日線尾巴；完整日／週／月／年線第一次打開才載入
      waitBox = table ? tbl : host;            // 當下看得見的那一格（線圖或表格）
      ctl.replaceChildren();
      if (waitErr) {                           // 顯示一次就清掉：按「再試一次」或下次打開會重新下載
        waitBox.replaceChildren(loadFailed(waitErr, redraw));
        waitErr = null;
        return;
      }
      waitBox.replaceChildren(loadingNote("載入日線資料中…"));
      if (!waiting) {
        waiting = true;
        needData("detail").then(() => { waiting = false; if (waitBox.isConnected) redraw(); },
          (err) => { waiting = false; waitErr = err; if (waitBox.isConnected) redraw(); });
      }
      return;
    }
    const series = getSeries();
    if (!series.length) { ctl.replaceChildren(); host.replaceChildren(h("p", { class: "empty" }, "沒有可單獨檢視的標的")); return; }
    if (!series.some((s) => s.key === pick)) pick = series[0].key;
    const ins = instrument(pick);
    const avail = ["d", "w", "m", "y"].filter((r) => ins.res[r]);
    if (!avail.includes(res)) res = avail[0];
    const ranges = RES_RANGES[res];
    if (!ranges.some((x) => x[0] === rng)) rng = RES_DEFAULT[res];
    const R = ins.res[res];
    const i1 = R.xs.length - 1;
    const years = ranges.find((x) => x[0] === rng)[2];
    let i0 = R.xs.findIndex((x) => x >= R.xs[i1] - years - 1e-9);
    if (i0 < 0 || i0 >= i1) i0 = Math.max(0, i1 - 1);
    const color = (series.find((s) => s.key === pick) || {}).color || "var(--s1)";
    const first = R.values[i0], last = R.values[i1];
    let hiI = i0, loI = i0;
    for (let i = i0; i <= i1; i++) {
      if (R.values[i] > R.values[hiI]) hiI = i;
      if (R.values[i] < R.values[loI]) loI = i;
    }
    const rate = isRate(R.unit);
    const change = rate ? chg((last - first) * 100, 0, "bp") : chg((last / first - 1) * 100, 2, "%");

    const rows = [];
    if (series.length > 1) {
      rows.push(h("div", { class: "viewer-row", role: "group", "aria-label": "選擇標的" }, series.map((s) => {
        const b = h("button", { class: "lg pick", type: "button", "aria-pressed": String(s.key === pick) }, h("i", { style: `background:${s.color}` }), h("span", {}, s.name));
        b.addEventListener("click", () => { pick = s.key; save(); redraw(); });
        return b;
      })));
    }
    rows.push(h("div", { class: "viewer-row" },
      seg("週期", ["d", "w", "m", "y"].map((r) => [r, RES_LABEL[r] + "線", !ins.res[r]]), res, (k) => { res = k; rng = null; save(); redraw(); }),
      ranges.length > 1 ? seg("期間", ranges.map(([k, t]) => [k, t, false]), rng, (k) => { rng = k; save(); redraw(); }) : null));
    rows.push(h("div", { class: "viewer-sum" },
      h("span", { class: "v-name" }, ins.name),
      h("span", { class: "v-last" }, fmtUnit(last, R.unit)),
      h("span", { class: "muted" }, R.labels[i1]),
      h("span", {}, "區間 ", change),
      h("span", {}, "高 ", h("b", { class: "mono" }, fmtUnit(R.values[hiI], R.unit)), h("span", { class: "muted" }, ` ${R.labels[hiI]}`)),
      h("span", {}, "低 ", h("b", { class: "mono" }, fmtUnit(R.values[loI], R.unit)), h("span", { class: "muted" }, ` ${R.labels[loI]}`))));
    rows.push(h("p", { class: "note", style: "margin:0" }, `資料：${R.src}`));
    ctl.replaceChildren(...rows);

    if (table) {
      const tr = [];
      for (let i = i1; i >= i0 && tr.length < 400; i--) {
        const prev = i > 0 ? R.values[i - 1] : null;
        const d = prev == null ? null : rate ? (R.values[i] - prev) * 100 : (R.values[i] / prev - 1) * 100;
        tr.push(h("tr", {}, h("td", { class: "n" }, R.labels[i]), h("td", { class: "n" }, fmtUnit(R.values[i], R.unit)),
          h("td", { class: "n" }, d == null ? "—" : chg(d, rate ? 1 : 2, rate ? "bp" : "%"))));
      }
      tbl.replaceChildren(h("table", { class: "data" },
        h("thead", {}, h("tr", {}, h("th", {}, RES_LABEL[res] + "期"), h("th", { class: "n" }, "收盤"), h("th", { class: "n" }, `較前一${RES_LABEL[res]}`))),
        h("tbody", {}, tr)));
      return;
    }
    lineChart(host, {
      series: [{ key: pick, name: ins.name, color, values: R.values, fmt: (v) => fmtUnit(v, R.unit) }],
      xs: R.xs, labels: R.labels, start: i0, log: useLog, area: true, height: 280, direct: false,
      label: `${ins.name} ${RES_LABEL[res]}線`, tipFmt: (r) => fmtUnit(r.raw, R.unit),
    });
  }
  return { ctl, render, setPick(k) { pick = k; save(); } };
}

/* 標準圖表卡：比較模式（圖例＋折線）與單一標的模式（日／週／月／年線） */
function chartCard(o) {
  const series = o.series.filter((s) => s.values && s.values.some(fin));
  const c = card({ title: o.title, sub: o.sub, span: o.span, note: o.note });
  const host = h("div", { class: "chart" });
  const tbl = h("div", { class: "tbl-wrap" });
  tbl.hidden = true;
  let useLog = store.get("log:" + o.key, o.log ?? false);
  let table = false;
  const lg = series.length > 1 ? legend(series, o.key, () => draw()) : null;
  const viewable = () => series.filter((s) => instrument(s.key));
  const eng = o.single !== false && viewable().length ? singleEngine(o.key, viewable, () => draw()) : null;
  let single = !!eng && store.get("single:" + o.key, false);
  if (eng) c.tools.append(warmDetail(toolButton(series.length > 1 ? "單一標的" : "日／週／月／年", single, (v) => { single = v; store.set("single:" + o.key, v); draw(); })));
  if (o.logToggle) c.tools.append(toolButton("對數刻度", useLog, (v) => { useLog = v; store.set("log:" + o.key, v); draw(); }));
  c.tools.append(toolButton("表格", false, (v) => { table = v; host.hidden = v; tbl.hidden = !v; draw(); }));
  function draw() {
    if (lg) lg.el.hidden = single;
    if (eng) eng.ctl.hidden = !single;
    if (single) { eng.render(host, tbl, table, useLog); return; }
    const start = o.fixedStart ?? rangeStart();
    if (table) {
      const vis = series.filter((s) => !(lg && lg.hid.has(s.key)));
      tbl.replaceChildren(seriesTable(vis, start, o.mode));
      return;
    }
    lineChart(host, Object.assign({}, o, { series, start, log: useLog, hidden: lg ? lg.hid : null, label: o.title }));
  }
  if (lg) c.body.append(lg.el);
  if (eng) c.body.append(eng.ctl);
  c.body.append(host, tbl);
  mount(host, draw);
  return c.el;
}

/* ── 走勢小圖 ── */
/* t0／t1：頭尾時間（2026-12-10 擁有者：迷你走勢也要有時間）。有給就在線下面左右各標一個（9.5px 灰字，class xtime），
   整張高度多 12px；線本身放在裡面那層 SVG（照舊拉伸填滿寬度），字放在外層、不會被拉變形 */
function sparkline(values, { w = 160, h: hh = 26, color = "var(--accent)", t0 = null, t1 = null } = {}) {
  const pts = values.map((v, i) => [i, v]).filter((p) => fin(p[1]));
  const svg = sv("svg", { viewBox: `0 0 ${w} ${hh}`, preserveAspectRatio: "none", "aria-hidden": "true" });
  if (t0 && t1 && pts.length >= 2) {
    const outer = sv("svg", { class: "spark-t", width: w, role: "img", "aria-label": `走勢 ${t0}～${t1}`, style: `height:${hh + 14}px;overflow:visible` });
    svg.setAttribute("style", `height:${hh}px;width:100%;margin:0`);
    svg.setAttribute("width", "100%"); svg.setAttribute("height", hh);
    outer.append(svg, sv("text", { x: "0", y: hh + 10.5, class: "xtime spark-lab" }, t0), sv("text", { x: "100%", y: hh + 10.5, "text-anchor": "end", class: "xtime spark-lab" }, t1));
    fillSpark(svg, pts, values, w, hh, color);
    return outer;
  }
  if (pts.length < 2) return svg;
  fillSpark(svg, pts, values, w, hh, color);
  return svg;
}
const sparkDay = (n) => new Date(n * 864e5).toISOString().slice(0, 10);     // 日線明細的日期存「1970 起第幾天」
function fillSpark(svg, pts, values, w, hh, color) {
  const lo = Math.min(...pts.map((p) => p[1])), hi = Math.max(...pts.map((p) => p[1]));
  const n = values.length - 1 || 1;
  const X = (i) => 1 + (i / n) * (w - 4), Y = (v) => 2 + (1 - (v - lo) / (hi - lo || 1)) * (hh - 4);
  const d = pts.map((p, k) => `${k ? "L" : "M"}${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join("");
  svg.append(sv("path", { d: `${d}L${X(pts[pts.length - 1][0])},${hh}L${X(pts[0][0])},${hh}Z`, style: `fill:color-mix(in srgb, ${color} 13%, transparent)` }));
  svg.append(sv("path", { d, style: `fill:none;stroke:${color};stroke-width:1.5;vector-effect:non-scaling-stroke` }));
}

/* ── KPI 磚 ── */
/* 大數字一律是「最新已收盤價＋日漲跌」，和鉅亨每日頁同一份數字；研究用月資料只用來算 30 年位階。
   研究序列 → 每日報價代碼（沒列到的改用單一標的日線，再沒有才退回月資料並明講是月資料）。 */
const KPI_QUOTE = {
  fx_dxy: "GI:DXY:INDEX", fx_usdtwd: "FX:USDTWD:FOREX", fx_usdjpy: "FX:USDJPY:FOREX", fx_usdcny: "FX:USDCNY:FOREX",
  fx_eurusd: "FX:EURUSD:FOREX", b_us3m: "^IRX", b_us5y: "^FVX", b_us10y: "^TNX", b_us30y: "^TYX", b_jp10y: "JGB10Y",
  b_lqd: "LQD", b_hyg: "HYG", eq_spx: "GI:INX:INDEX", eq_dji: "GI:DJI:INDEX", eq_sox: "GI:SOX:INDEX", eq_hsi: "GI:HSI:INDEX",
  eq_twii: "TWS:TSE01:INDEX", eq_sse: "GI:SSEC:INDEX", c_gold: "GC=F", c_silver: "SI=F", c_copper: "HG=F", c_brent: "BZ=F",
  c_wti: "CL=F", c_natgas: "NG=F", c_maize: "ZC=F", c_soy: "ZS=F", v_vix: "^VIX",
};
const LATEST_QUOTES = Object.fromEntries((GFD.latest || { quotes: [] }).quotes.map((q) => [q.symbol, q]));

function latestClose(sid) {
  const D = (GFD.detail || {})[sid];
  const q = LATEST_QUOTES[KPI_QUOTE[sid]];
  const unit = D ? D.unit : (A.series[sid] || {}).unit;
  if (q) return { value: q.close, date: q.asof, dayChg: q.chg, rate: q.unit === "bp", unit, note: q.note, src: q.source };
  if (D && D.d && D.d[1].length >= 2) {
    const [t, v] = D.d;
    const n = v.length - 1;
    const rate = unit === "%" || unit === "個百分點";
    return { value: v[n], date: new Date(t[n] * 86400000).toISOString().slice(0, 10),
      dayChg: rate ? (v[n] - v[n - 1]) * 100 : (v[n] / v[n - 1] - 1) * 100, rate, unit, src: D.src };
  }
  return null;
}
function yearChange(sid, L) {
  const D = (GFD.detail || {})[sid];
  if (!D || !D.w) return null;
  const [t, v] = D.w;
  const target = Math.round(Date.parse(L.date) / 86400000) - 365;
  let j = -1;
  for (let i = 0; i < t.length; i++) if (t[i] <= target) j = i;
  if (j < 0 || !fin(v[j]) || v[j] === 0) return null;
  return L.rate ? (L.value - v[j]) * 100 : (L.value / v[j] - 1) * 100;
}

/* 只當觀察指標的序列（config OBSERVE_REASONS）：KPI 卡片上標出來，滑過看原因 */
function watchBadge(sid) {
  const w = (A.observe || {})[sid];
  if (!w) return null;
  return h("span", { class: `k-watch${w.kind === "managed" ? " k-managed" : ""}`, title: w.text }, w.kind === "managed" ? "勿操作" : "觀察用");
}
function kpi(sid, name) {
  const s = A.series[sid];
  if (!s || !s.stats) return h("div", { class: "kpi" }, h("div", { class: "k-name" }, name || sid), h("div", { class: "k-val muted" }, "—"));
  const st = s.stats;
  const pct = `30 年位階 ${fin(st.pct) ? st.pct.toFixed(0) : "—"}%`;
  const L = latestClose(sid);
  if (!L) {  // 沒有日資料來源（例：央行重貼現率）：明講是月資料
    const isY = s.kind === "yield";
    const unit = isY ? "%" : ["點", "指數", "比值"].includes(s.unit) ? "" : s.unit;
    const d = (v) => (isY ? chg(v, 0, "bp") : chg(v, 1, "%"));
    return h("div", { class: "kpi" },
      h("div", { class: `k-name${(A.observe || {})[sid] ? " has-watch" : ""}`, title: s.note }, name || s.name, watchBadge(sid)),
      h("div", { class: "k-val" }, isY ? fmtNum(st.value, 2) : fmtNum(st.value), unit ? h("span", { class: "k-unit" }, unit) : null),
      h("div", { class: "k-d" }, h("span", {}, h("span", { class: "muted" }, "1月 "), d(st.c1)), h("span", {}, h("span", { class: "muted" }, "12月 "), d(st.c12))),
      sparkline(s.values.slice(-37), { color: "var(--accent)", t0: MONTHS[MONTHS.length - 37], t1: MONTHS[MONTHS.length - 1] }),
      h("div", { class: "k-asof" }, `${st.last} 月資料・${pct}`));
  }
  const D = (GFD.detail || {})[sid];
  const rate = L.rate || L.unit === "%" || L.unit === "個百分點";
  const valText = L.unit === "%" ? fmtNum(L.value, 3) : L.unit === "個百分點" ? fmtSigned(L.value, 2) : fmtNum(L.value);
  const unitText = ["點", "指數", "比值", "2010=100"].includes(L.unit) ? "" : L.unit;
  const yc = yearChange(sid, L);
  return h("div", { class: "kpi" },
    h("div", { class: `k-name${(A.observe || {})[sid] ? " has-watch" : ""}`, title: `${s.note}；最新收盤來源：${L.src}` }, name || s.name, watchBadge(sid)),
    h("div", { class: "k-val" }, valText, unitText ? h("span", { class: "k-unit" }, unitText) : null),
    h("div", { class: "k-d" },
      h("span", {}, h("span", { class: "muted" }, "日 "), rate ? chg(L.dayChg, 1, "bp") : chg(L.dayChg, 2, "%")),
      h("span", {}, h("span", { class: "muted" }, "12月 "), fin(yc) ? (rate ? chg(yc, 0, "bp") : chg(yc, 1, "%")) : (rate ? chg(st.c12, 0, "bp") : chg(st.c12, 1, "%")))),
    sparkline(D && D.d ? D.d[1].slice(-120) : s.values.slice(-37), Object.assign({ color: "var(--accent)" },
      D && D.d ? { t0: sparkDay(D.d[0].slice(-120)[0]).slice(0, 7), t1: sparkDay(D.d[0][D.d[0].length - 1]) } : { t0: MONTHS[MONTHS.length - 37], t1: MONTHS[MONTHS.length - 1] })),
    h("div", { class: "k-asof" }, `${L.date.slice(5)} 收盤${L.note ? "・" + L.note : ""}・${pct}`));
}
function kpiRow(items) { return h("div", { class: "kpis span-12" }, items.filter(([sid]) => A.series[sid]).map(([sid, name]) => kpi(sid, name))); }

/* ── 中心對稱橫條 ── */
function divBars(rows, { suffix = "%", digits = 1 } = {}) {
  const max = Math.max(1, ...rows.map((r) => Math.abs(r.v || 0)));
  return h("div", { class: "bars" }, rows.map((r) => {
    const pct = fin(r.v) ? (Math.abs(r.v) / max) * 50 : 0;
    return h("div", { class: "bar-row" },
      h("span", {}, r.label),
      h("div", { class: "bar-track", role: "img", "aria-label": `${r.label} ${fmtSigned(r.v, digits, suffix)}` },
        fin(r.v) ? h("div", { class: `bar-fill ${r.v >= 0 ? "pos" : "neg"}`, style: `width:${pct}%` }) : null),
      h("span", { class: `n ${dirClass(r.v)}` }, fin(r.v) ? `${arrow(r.v)}${fmtSigned(r.v, digits, suffix)}` : "—"));
  }));
}

/* ── 關聯熱圖 ── */
function corrFill(r) {
  if (!fin(r)) return "var(--surface-2)";
  const p = Math.round(Math.min(1, Math.abs(r)) ** 0.8 * 100);
  return `color-mix(in oklab, ${r >= 0 ? "var(--div-pos)" : "var(--div-neg)"} ${p}%, var(--div-mid))`;
}
function heatmap(host, o) {
  const n = o.ids.length;
  const W = host.clientWidth || 800;
  const labW = 128;
  const cell = Math.max(20, Math.min(38, Math.floor((W - labW - 8) / n)));
  const topH = 104;
  const Wt = labW + n * cell + 6, Ht = topH + n * cell + 4;
  const svg = sv("svg", { viewBox: `0 0 ${Wt} ${Ht}`, width: Wt, height: Ht, role: "img", "aria-label": o.label || "關聯熱圖" });
  svg.style.width = Wt + "px";
  o.names.forEach((name, i) => {
    svg.append(sv("text", { x: labW - 8, y: topH + i * cell + cell / 2 + 4, "text-anchor": "end" }, name));
    const cx = labW + i * cell + cell / 2;
    svg.append(sv("text", { x: 0, y: 0, transform: `translate(${cx + 4},${topH - 8}) rotate(-55)` }, name));
  });
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
    const r = o.matrix[i][j];
    svg.append(sv("rect", { x: labW + j * cell + 1, y: topH + i * cell + 1, width: cell - 2, height: cell - 2, rx: 2, style: `fill:${corrFill(r)}` }));
    if (i !== j && fin(r) && Math.abs(r) >= 0.5 && cell >= 28) {
      const txt = (r < 0 ? "−" : "") + (cell >= 36 ? Math.abs(r).toFixed(2) : Math.abs(r).toFixed(2).slice(1));
      svg.append(sv("text", { x: labW + j * cell + cell / 2, y: topH + i * cell + cell / 2 + 4, "text-anchor": "middle",
        style: `font:500 11px var(--f-mono);fill:${Math.abs(r) >= 0.65 ? "#fff" : "var(--ink)"}` }, txt));
    }
  }
  const mark = sv("rect", { width: cell, height: cell, rx: 3, style: "fill:none;stroke:var(--ink);stroke-width:1.5", visibility: "hidden" });
  const hit = sv("rect", { x: labW, y: topH, width: n * cell, height: n * cell, class: "hit", tabindex: 0, "aria-label": "關聯熱圖：用方向鍵移動格子" });
  svg.append(mark, hit);
  let ci = 0, cj = 1;
  function tipFor(i, j) {
    mark.setAttribute("x", labW + j * cell); mark.setAttribute("y", topH + i * cell); mark.setAttribute("visibility", "visible");
    return o.tip(i, j);
  }
  hit.addEventListener("pointermove", (e) => {
    const b = svg.getBoundingClientRect();
    const j = Math.floor(((e.clientX - b.left) * (Wt / b.width) - labW) / cell), i = Math.floor(((e.clientY - b.top) * (Ht / b.height) - topH) / cell);
    if (i < 0 || j < 0 || i >= n || j >= n) return;
    ci = i; cj = j;
    showTip(tipFor(i, j), e.clientX, e.clientY);
  });
  const clear = () => { mark.setAttribute("visibility", "hidden"); hideTip(); };
  hit.addEventListener("pointerleave", clear);
  hit.addEventListener("blur", clear);
  hit.addEventListener("keydown", (e) => {
    const mv = { ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [-1, 0], ArrowDown: [1, 0] }[e.key];
    if (!mv) return;
    e.preventDefault();
    ci = Math.max(0, Math.min(n - 1, ci + mv[0])); cj = Math.max(0, Math.min(n - 1, cj + mv[1]));
    const b = svg.getBoundingClientRect();
    showTip(tipFor(ci, cj), b.left + (labW + cj * cell + cell) * (b.width / Wt), b.top + (topH + ci * cell + cell) * (b.height / Ht));
  });
  host.replaceChildren(svg);
}

/* ── 領先落後柱狀圖 ── */
function lagChart(host, p) {
  const W = Math.max(260, host.clientWidth || 400), H = 170;
  const ml = 34, mr = 8, mt = 8, mb = 38, pw = W - ml - mr, ph = H - mt - mb;
  const vals = p.leadlag;
  const m = Math.max(0.3, p.sig || 0, ...vals.map((v) => Math.abs(v.r || 0))) * 1.15;
  const X = (k) => ml + ((k + 6.5) / 13) * pw, Y = (r) => mt + (1 - (r + m) / (2 * m)) * ph;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", "aria-label": `${p.label} 領先落後相關` });
  for (const t of [-m, 0, m].map((x) => +x.toFixed(2))) {
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(t), y2: Y(t), style: `stroke:${t === 0 ? "var(--line-strong)" : "var(--grid)"}` }));
    svg.append(sv("text", { x: ml - 6, y: Y(t) + 3.5, "text-anchor": "end" }, t.toFixed(2)));
  }
  if (p.sig) for (const s of [p.sig, -p.sig]) svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(s), y2: Y(s), style: "stroke:var(--warn);stroke-width:1;opacity:.8" }));
  const bw = Math.max(6, (pw / 13) * 0.56);
  for (const v of vals) {
    if (!fin(v.r)) continue;
    const y = Y(Math.max(0, v.r)), hgt = Math.abs(Y(v.r) - Y(0));
    const rect = sv("rect", { x: X(v.k) - bw / 2, y, width: bw, height: Math.max(1, hgt), rx: 2, style: `fill:${v.r >= 0 ? "var(--div-pos)" : "var(--div-neg)"}` });
    svg.append(rect);
    svg.append(sv("text", { x: X(v.k), y: H - mb + 14, "text-anchor": "middle" }, String(v.k)));
    const hitR = sv("rect", { x: X(v.k) - pw / 26, y: mt, width: pw / 13, height: ph, class: "hit" });
    hitR.addEventListener("pointermove", (e) => showTip(`<div class="tip-h">k = ${v.k}</div>`
      + `<div>r = <b class="mono">${fmtSigned(v.r, 2)}</b>　n = ${v.n}</div>`
      + `<div class="tip-note">${v.k === 0 ? "同月" : v.k > 0 ? `${esc(A.series[p.a].name)} 領先 ${v.k} 個月` : `${esc(A.series[p.b].name)} 領先 ${-v.k} 個月`}</div>`, e.clientX, e.clientY));
    hitR.addEventListener("pointerleave", hideTip);
    svg.append(hitR);
  }
  svg.append(sv("text", { x: ml, y: H - 4, class: "lbl", style: "font-size:11px" }, `← ${A.series[p.b].name} 領先`));
  svg.append(sv("text", { x: ml + pw, y: H - 4, class: "lbl", "text-anchor": "end", style: "font-size:11px" }, `${A.series[p.a].name} 領先 →`));
  host.replaceChildren(svg);
}

/* ── 分頁頭 ── */
// lead＝由資料算出來的一句結論（先看這句）；有 lead 時，方法說明 desc 收進可展開的「怎麼算的」
function tabHead(title, desc, withRange, onRange, lead) {
  const text = lead
    ? [h("p", { class: "tab-lead" }, lead), desc ? h("details", { class: "how" }, h("summary", {}, "怎麼算的"), h("p", {}, desc)) : null]
    : [desc ? h("p", {}, desc) : null];
  return h("div", { class: "tab-head" },
    h("div", {}, h("h2", {}, title), ...text),
    withRange ? rangeChips(onRange) : null);
}

/* 本頁目錄（2026-10-02）：卡片多的分頁在標題下列出各卡片，點一下捲過去；手機上分頁動輒上萬像素 */
const tocCards = (root) => [...root.querySelectorAll(".card")]
  .filter((c) => !c.hidden && !c.parentElement.closest(".card") && c.querySelector(":scope > .card-h h3"));
function cardLabel(c) {
  const t = c.querySelector(":scope > .card-h h3").textContent.trim();
  const short = t.split(/[：（(]/)[0].trim();
  return (short || t).length > 14 ? (short || t).slice(0, 13) + "…" : (short || t);
}
function jumpTo(el, flash = true) {
  const bar = document.querySelector(".tabs");
  const off = (bar ? bar.getBoundingClientRect().height : 0) + 12;   // 分頁列固定在頂端，別讓卡片標題被它蓋住
  const calm = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  window.scrollTo({ top: Math.max(0, el.getBoundingClientRect().top + window.scrollY - off), behavior: calm ? "auto" : "smooth" });
  if (flash) { el.classList.remove("gl-flash"); void el.offsetWidth; el.classList.add("gl-flash"); }
}
function addToc(root) {
  const view = root.querySelector(":scope > .view-root");   // 有檢視切換的分頁（沙盤推演）：目錄放在目前的檢視裡
  if (view) return addToc(view);
  const old = root.querySelector(":scope > .toc");
  if (old) old.remove();
  if (root.id === "tab-glossary") return;          // FAQ 分頁是兩塊長清單，不放目錄
  const cards = tocCards(root);
  if (cards.length < 4) return;
  // 卡片可能被分頁內的重畫換掉：點的時候才依序號找當下的卡片
  const nav = h("nav", { class: "toc", "aria-label": "本頁目錄" }, h("span", { class: "lab" }, "本頁"),
    ...cards.map((c, i) => h("button", { class: "chip", type: "button",
      onclick: () => { const list = tocCards(root); const t = list[i] || list[list.length - 1]; if (t) jumpTo(t); } }, cardLabel(c))));
  const head = root.querySelector(":scope > .tab-head");
  const g1 = root.querySelector(":scope > .cot-g1");   // 熱錢部位（規格 HS1）：目錄放在第一張圖後面，第一屏留給問題、結論與第一張圖
  if (g1) g1.after(nav); else if (head) head.after(nav); else root.prepend(nav);
}
function findingsList(tab) {
  const items = (A.findings || []).filter((f) => !tab || f.tab === tab);
  if (!items.length) return null;
  const toneLabel = { up: "偏多", down: "偏空", alert: "注意", neutral: "觀察" };
  return h("ul", { class: "finds" }, items.map((f) => h("li", { class: `t-${f.tone}` },
    h("b", {}, f.title, " ", h("span", { class: `pill pill-${f.tone === "alert" ? "warn" : f.tone === "up" ? "up" : f.tone === "down" ? "down" : "neutral"}` }, toneLabel[f.tone] || "")),
    h("span", {}, ...emNums(f.text)))));
}

/* ── 易讀性元件（2026-10-02）：數字先、說明點開才有 ── */
// 自動敘述裡的數字加粗（+3.3%、−0.42、72%、+96bp、r = +0.10）：掃讀時眼睛先抓到數字。
// 前面是英數字的不算（日期 2025-02、代碼），後面接「個月／年」的不算（「10 年−3 個月」是名稱），
// 條件名稱裡的門檻（≥ 20%、≤ 5%）與 ± 門檻也不算——加粗的只留結果數字
const EM_NUM = /(?<![0-9A-Za-z.±])(?<![≥≤]\s?)(?:r = )?(?:[+\-−]\d[\d,]*(?:\.\d+)?(?:%|bp| 個百分點)?|\d[\d,]*(?:\.\d+)?%)(?!\s?(?:個月|年|[0-9]))/g;
function emNums(text) {
  const t = String(text ?? "");
  const out = [];
  let last = 0;
  for (const m of t.matchAll(EM_NUM)) {
    if (m.index > last) out.push(t.slice(last, m.index));
    out.push(h("b", { class: "num" }, m[0]));
    last = m.index + m[0].length;
  }
  if (last < t.length) out.push(t.slice(last));
  return out;
}
// 統計小卡：標籤、大數字、一句判讀。tone：ok／meh／bad／warn（不用漲跌色，紅綠在這裡會被讀成好壞）
function statTiles(items) {
  const list = items.filter(Boolean);
  // 欄數跟著格數走（6 格排 3×2、4 格排一列），不要排成 5＋1
  return h("div", { class: `stat-tiles n-${Math.min(list.length, 6)}` }, list.map((x) => h("div", { class: `stat-tile${x.tone ? " t-" + x.tone : ""}`, title: x.title || null },
    h("div", { class: "st-l" }, x.label),
    h("div", { class: "st-v" }, x.value),
    x.sub ? h("div", { class: "st-s" }, x.sub) : null)));
}
// 點開才有的細節（同一個樣式：箭頭＋強調色文字）
function moreBox(label, ...kids) {
  return h("details", { class: "more" }, h("summary", {}, label), h("div", { class: "more-b" }, ...kids));
}
