"use strict";
/* S2 機構檔案圖表輔助（2026-11-28）：「機構檔案」分頁各卡片共用的純 HTML／SVG 小積木，不新增函式庫。
   原則：只把頁面已載入的數字換一種呈現（排序、數字畫成長度、前→後畫成兩點一線）；數字文字一律沿用各卡片原本的格式化函式（profPct／profUsd／profPP／mixPct／fivePct／npPct），
   不重新四捨五入、不新增統計量。每張圖：上方一句「怎麼讀」、≥ 2 個系列有圖例、每一列可滑過或用 Tab 聚焦看數值、原本的表退到圖下面的「看數字」（點開）。
   顏色只用站上既有的 CSS 變數（--s1／--s2 系列色、--div-pos／--div-neg 發散兩端，加中性灰 --ink-2），亮暗兩套由變數自己切換。
   圖一律標 data-viz="<id>"，測試用它定位（tests/test_viz_prof.py）。
   積木：
     vizBars(rows, opts)        排序橫條（一列一個數；長條從 0 起、數值標在尾端；可有基準線；opts.vw＝尾端數字預留寬度 px、opts.stack＝名稱在長條上面）
     vizDivCell(lines, mx, o)   以 0 為中線的雙向橫條（正向右、負向左），一格可疊幾條；同一條線上可左右各一根（多／空）
     vizDumbbell(v0, v1, text)  啞鈴（前→後兩點一線，座標 0～100%，用百分比座標所以不必量寬度）
     vizHow／vizLegend／vizNumbers／vizRow／vizNa／vizBind／vizRove（方向鍵在列之間移動） */

const VIZ = { up: "var(--div-pos)", dn: "var(--div-neg)", act: "var(--s2)", px: "var(--s1)", one: "var(--s1)" };

const vizHow = (text) => h("p", { class: "viz-how" }, h("b", {}, "怎麼讀："), text);

/* 圖例：items＝[{ label, kind: box|ring|dot|tick, color }]；≥ 2 個系列一定要有 */
function vizLegend(items) {
  return h("div", { class: "viz-lg", role: "list", "aria-label": "圖例" }, items.map((it) =>
    h("span", { class: "viz-lg-i", role: "listitem" }, h("i", { class: `viz-sw viz-sw-${it.kind || "box"}`, style: `--c:${it.color}`, "aria-hidden": "true" }), it.label)));
}

/* 原本的表退到這裡（點開）；表本身一個字都不改 */
function vizNumbers(...kids) {
  const d = moreBox("看數字", ...kids);
  d.setAttribute("data-viz-numbers", "");
  return d;
}

/* replaceChildren／append 直接收 null 會印出「null」、收陣列會印出「[object ...]」：先攤平、濾掉空值 */
const vizKids = (...kids) => kids.flat(Infinity).filter((n) => n != null && n !== false);
const vizNa = (text) => h("span", { class: "viz-na" }, text);

/* 提示框：標題＋每個數字一列（顏色鍵、名稱、數值）＋備註；全部經 esc（名稱來自資料） */
function vizTipHtml(title, rows, note) {
  return `<div class="tip-h">${esc(title)}</div>` + rows.map((r) => tipRow(r.c, r.n, esc(r.v))).join("") + (note ? `<div class="tip-note">${esc(note)}</div>` : "");
}
function vizBind(el, build) {
  const at = (x, y) => showTip(build(), x, y);
  el.addEventListener("pointermove", (e) => at(e.clientX, e.clientY));
  el.addEventListener("pointerleave", hideTip);
  el.addEventListener("focus", () => { const r = el.getBoundingClientRect(); at(r.left + Math.min(r.width, 240), r.top + r.height / 2); });
  el.addEventListener("blur", hideTip);
}

/* 一列：左邊名稱（可帶名次、標籤、小字備註），右邊 cells；tip＝() => 提示框 HTML */
function vizRow(o) {
  const lab = h("div", { class: "viz-lab" },
    o.rank != null ? h("span", { class: "viz-rk" }, String(o.rank)) : null,
    o.go ? h("button", { class: "linkish viz-nm", type: "button", onclick: o.go }, o.label) : h("span", { class: "viz-nm" }, o.label),
    o.tag ? h("span", { class: "tag" }, o.tag) : null,
    o.sub ? h("span", { class: "viz-sub" }, o.sub) : null);
  const row = h("div", { class: `viz-row${o.dim ? " viz-dim" : ""}${o.sel ? " viz-sel" : ""}${o.cls ? " " + o.cls : ""}${o.on ? " viz-act" : ""}`, tabindex: "0", role: o.on ? "button" : "group", "aria-label": o.aria || o.label,
    "aria-current": o.sel ? "true" : null }, lab, ...o.cells);
  if (o.on) {       // 整列可點（例：點產業長條＝篩那個產業）；Enter／空白鍵等同點一下
    row.addEventListener("click", (e) => { if (!e.target.closest("a")) o.on(); });
    row.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target === row) { e.preventDefault(); o.on(); } });
  }
  if (o.pressed != null) row.setAttribute("aria-pressed", String(o.pressed));
  vizBind(row, o.tip || (() => vizTipHtml(o.label, [], o.aria)));
  return row;
}

/* 方向鍵（↑↓、Home、End）在同一張圖的各列之間移動；只有一列在 Tab 順序裡（不然一頁幾百個 Tab 停靠點），聚焦的那一列顯示提示框 */
function vizRove(box) {
  const rows = () => Array.prototype.slice.call(box.querySelectorAll(".viz-row:not(.viz-head)"));
  const set = (cur) => rows().forEach((r) => r.setAttribute("tabindex", r === cur ? "0" : "-1"));
  const r0 = rows()[0];
  if (r0) set(r0);
  box.addEventListener("focusin", (e) => { const r = e.target.closest(".viz-row:not(.viz-head)"); if (r && box.contains(r)) set(r); });
  box.addEventListener("keydown", (e) => {
    if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) return;
    const cur = e.target.closest(".viz-row:not(.viz-head)");
    if (!cur) return;
    const rs = rows(), i = rs.indexOf(cur);
    const nx = e.key === "ArrowDown" ? rs[i + 1] : e.key === "ArrowUp" ? rs[i - 1] : e.key === "Home" ? rs[0] : rs[rs.length - 1];
    if (nx) { e.preventDefault(); nx.focus(); }
  });
  return box;
}

/* 橫條格：v＝長度（≥ 0）、max＝刻度上限（長條從 0 起，長度和數字成正比）、text＝標在尾端的數字；ref＝基準線的位置（和 v 同單位） */
function vizBarCell(v, max, text, o = {}) {
  const f = max > 0 && fin(v) && v > 0 ? Math.min(1, v / max) : 0;
  const track = h("div", { class: "viz-track" },
    f > 0 ? h("i", { class: `viz-bar${o.hollow ? " hollow" : ""}`, style: `--f:${f.toFixed(4)};--c:${o.color || VIZ.one}` }) : null,
    h("b", { class: "viz-val" }, text));
  if (o.ref != null && max > 0 && o.ref <= max) track.append(h("i", { class: "viz-ref", style: `--f:${(o.ref / max).toFixed(4)}`, "aria-hidden": "true" }));
  return h("div", { class: "viz-plot" }, track);
}

/* 排序橫條：rows＝[{ label, sub, tag, rank, go, key, v, text, color, hollow, dim, na, tip, on, pressed }]；na＝沒有這個數（不畫長條，寫原因） */
function vizBars(rows, opts = {}) {
  const max = opts.max != null ? opts.max : Math.max(0, ...rows.filter((r) => fin(r.v)).map((r) => r.v));
  const list = rows.map((r) => vizRow({ label: r.label, sub: r.sub, tag: r.tag, rank: r.rank, go: r.go, dim: r.dim, sel: r.sel, tip: r.tip, on: r.on, pressed: r.pressed,
    aria: r.aria || `${r.label}${r.text ? "：" + r.text : r.na ? "：" + r.na : ""}`,
    cells: [r.na ? h("div", { class: "viz-plot" }, vizNa(r.na)) : vizBarCell(r.v, max, r.text, { color: r.color, hollow: r.hollow, ref: opts.ref })] }));
  return vizRove(h("div", { class: `viz viz-chart viz-bars${opts.stack ? " viz-stack" : ""}${opts.cls ? " " + opts.cls : ""}`, "data-viz": opts.id, "data-series": opts.series || 1, role: "group", "aria-label": opts.label || opts.id,
    style: opts.vw ? `--viz-w:${opts.vw}px` : null }, ...list));
}

/* 雙向橫條格：lines＝一條一條往下疊；每條是一個 item，或一個 item 陣列（同一條線上，例：左邊空、右邊多）。
   item＝{ v（帶正負）, text, color, na, thin, nolabel }，mx＝刻度上限（絕對值）；thin＝細一點的條（例：兩塊相加的合計），nolabel＝不在尾端標數字（數字已寫在別處） */
function vizDivCell(lines, mx, o = {}) {
  const wrap = h("div", { class: "viz-dp", style: o.vw ? `--viz-w:${o.vw}px` : null });
  for (const ln of lines) {
    const arr = Array.isArray(ln) ? ln : [ln];
    const line = h("div", { class: `viz-dl${arr[0].thin ? " thin" : ""}` });
    for (const it of arr) {
      if (it.na) { line.append(h("span", { class: "viz-na viz-dna" }, it.na)); continue; }
      const neg = it.v < 0, f = mx > 0 ? Math.min(1, Math.abs(it.v) / mx) : 0, side = neg ? "neg" : "pos";
      if (f > 0 && it.v !== 0) line.append(h("i", { class: `viz-dbar ${side}`, style: `--f:${f.toFixed(4)};--c:${it.color}` }));
      if (!it.nolabel) line.append(h("b", { class: `viz-dv ${it.v === 0 ? (it.side || "pos") : side}`, style: `--f:${(it.v === 0 ? 0 : f).toFixed(4)}` }, it.text));
    }
    wrap.append(line);
  }
  return h("div", { class: "viz-plot" }, wrap);
}

/* 啞鈴：v0（空心圓）→ v1（實心圓），座標 0～top（比例，top 由資料決定並畫在座標軸上）；用百分比座標，寬度隨容器走。text＝右邊的「前 → 後」文字 */
const vizPos = (v, top = 1) => `${(3 + 94 * Math.max(0, Math.min(1, v / top))).toFixed(2)}%`;
function vizDumbbell(v0, v1, text, top = 1, ticks = [0, 0.25, 0.5, 0.75, 1]) {
  const H = 22, svg = sv("svg", { class: "viz-db", width: "100%", height: H, "aria-hidden": "true", focusable: "false" });
  for (const t of ticks) svg.append(sv("line", { x1: vizPos(t, top), x2: vizPos(t, top), y1: 0, y2: H, class: "viz-gl" }));
  svg.append(sv("line", { x1: vizPos(v0, top), x2: vizPos(v1, top), y1: H / 2, y2: H / 2, class: "viz-conn" }),
    sv("circle", { cx: vizPos(v0, top), cy: H / 2, r: 5, class: "viz-pre" }), sv("circle", { cx: vizPos(v1, top), cy: H / 2, r: 5, class: "viz-post" }));
  return h("div", { class: "viz-plot viz-dbw" }, svg, h("b", { class: "viz-dbv" }, text));
}
/* 啞鈴的座標軸（放在表頭列，和每列的啞鈴同寬同對齊） */
function vizDbAxis(top = 1, ticks = [0, 0.25, 0.5, 0.75, 1]) {
  const H = 16, svg = sv("svg", { class: "viz-db viz-axis", width: "100%", height: H, "aria-hidden": "true", focusable: "false" });
  for (const t of ticks) svg.append(sv("text", { x: vizPos(t, top), y: 11, "text-anchor": "middle" }, `${Math.round(100 * t)}%`));
  return h("div", { class: "viz-plot viz-dbw" }, svg, h("span", { class: "viz-dbv" }));
}
