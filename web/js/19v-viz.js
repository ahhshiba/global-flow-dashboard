"use strict";
/* S4 組（2026-11-28）：其餘分頁（總覽、VIX、債市、台股、時事、事件研究）加圖表用的輔助。
   只畫頁面已經載入的數字，不算新統計量；圖上與提示框的數字一律用呼叫端傳進來的格式函式（沿用各表原本的格式化）。
   檔名排在 10-core.js 之後、20-markets.js 之前（build.py 依檔名排序組 JS）；這裡只放函式宣告，用到的 h／sv／fin／linTicks／showTip 都在畫圖時才呼叫。
   核心：vzRowsChart＝一列一個項目的橫向圖（長條、區間帶、圓點、堆疊段都是「列裡的 items」），
        vzFig＝一張圖的外框（怎麼讀這張圖 → 圖例 → 圖 → 看到什麼 → 看數字（點開）），測試用 data-viz 屬性定位。 */

/* 文字寬度粗估（全形 ≈ 字級、半形 ≈ 0.58 字級）：SVG 文字不會自動換行，標籤欄寬度靠它算 */
function vzW(s, px) {
  let w = 0;
  for (const ch of String(s ?? "")) w += ch.charCodeAt(0) > 0x2e80 ? px : px * 0.58;
  return w;
}
function vzClip(s, px, maxW) {
  s = String(s ?? "");
  if (vzW(s, px) <= maxW) return s;
  let out = "";
  for (const ch of s) { if (vzW(out + ch + "…", px) > maxW) break; out += ch; }
  return out + "…";
}

/* 圓角只在資料端、基線端是直角的橫條 */
function vzBarPath(x0, x1, y, hgt, r) {
  const w = Math.abs(x1 - x0);
  if (!(w > 0.4)) return "";
  r = Math.min(r ?? 3, w, hgt / 2);
  if (x1 >= x0) return `M${x0},${y}H${x1 - r}A${r},${r} 0 0 1 ${x1},${y + r}V${y + hgt - r}A${r},${r} 0 0 1 ${x1 - r},${y + hgt}H${x0}Z`;
  return `M${x0},${y}H${x1 + r}A${r},${r} 0 0 0 ${x1},${y + r}V${y + hgt - r}A${r},${r} 0 0 0 ${x1 + r},${y + hgt}H${x0}Z`;
}

/* 一張圖的外框。read＝怎麼讀（一句話）；top＝圖上方的控制（例如期間按鈕）；legend＝圖例節點；nums＝點開才有的原表（節點或陣列） */
function vzFig(id, o) {
  const host = h("div", { class: "chart vz-chart" });
  const seen = h("p", { class: "vz-seen" });
  const setSeen = (t) => { seen.replaceChildren(h("b", {}, "看到什麼："), t); seen.hidden = !t; };
  seen.hidden = true;
  const nums = o.nums ? moreBox(o.numsLabel || "看數字", ...[].concat(o.nums)) : null;
  if (nums) nums.classList.add("vz-nums");
  const el = h("div", { class: "vz-fig", "data-viz": id },
    o.read ? h("p", { class: "vz-read" }, h("b", {}, "怎麼讀這張圖："), o.read) : null,
    o.top || null, o.legend || null, host, seen, nums);
  return { el, host, setSeen, nums };
}
/* 圖例：kind＝bar（色塊）／ring（空心圈）／dot（實心圈）／band（灰帶）；每項 {name, color, kind} */
function vzLegend(items) {
  return h("div", { class: "vz-legend", role: "list", "aria-label": "圖例" }, items.map((it) =>
    h("span", { class: "vz-lg", role: "listitem" }, h("i", { class: `vz-sw vz-sw-${it.kind || "bar"}`, style: it.color ? `--c:${it.color}` : null }), it.name)));
}
/* 序數色（一個色相、由淺到深；站內強調色對底色混合）：n 級 */
function vzOrd(i, n) {
  const pct = n <= 2 ? [52, 100][i] : n === 3 ? [46, 73, 100][i] : [44, 63, 82, 100][i];   // 亮暗兩套都跑過 validate_palette.js --ordinal（淺端對底色 ≥ 2:1）
  return `color-mix(in srgb, var(--accent) ${pct}%, var(--surface))`;
}

/* ── 核心：橫向列圖 ──
   o.rows: [{ label, sub, dim, sel, vals: [{text, sub}]（每條 lane 一個，放右邊欄）, items: [...], tip: () => html }]
   items（x 是資料值；lane 是這一列內的第幾條，預設 0）：
     { t: "bar", from, to, fill, op, lane }   { t: "band", lo, hi, fill, op, lane }   { t: "dot", x, fill, hollow, r, lane, stroke }
     { t: "seg", from, to, fill, text, textFill, lane }（堆疊段，有空間才寫字）   { t: "line", x1, x2, lane, stroke }   { t: "text", x, text, anchor, lane }
     { t: "tick", x, lane, h }（這一列自己的小刻度：一條比長條略高的短豎線，外圈有底色細框，壓在長條上也看得到）
   o.domain＝[lo,hi]（沒給就由資料決定並含 0）；o.refs＝[{x, label, faint}] 垂直參考線（faint＝淡色虛線）；o.tickFmt；o.lanes；o.laneH；o.onRow(i)＝點列（長條可點選）。 */
function vzRowsChart(host, o) {
  const rows = o.rows || [];
  if (!rows.length) { host.replaceChildren(h("p", { class: "empty" }, o.empty || "沒有資料")); return; }
  const W = Math.max(260, host.clientWidth || 600);
  const lanes = o.lanes || 1, L = o.laneH || 14, labFont = 12.5;
  const narrow = !!o.topLabels || W < 520;
  const hasSub = rows.some((r) => r.sub);
  const rowH0 = lanes * L + (o.rowPad ?? 12);
  const rowH = narrow ? rowH0 : Math.max(rowH0, hasSub ? 34 : 28);
  const topH = narrow ? 17 : 0;
  const valTexts = rows.flatMap((r) => (r.vals || []).map((v) => (v.text || "") + (v.sub ? "  " + v.sub : "")));
  // 窄螢幕、一列只有一條：數字放在標籤那一行的右端，圖本身拿到整個寬度（不然右邊欄吃掉一半寬度）
  const inlineVals = narrow && lanes === 1 && valTexts.length > 0;
  const valW = inlineVals ? 0 : valTexts.length ? Math.min(Math.round(W * 0.46), Math.ceil(Math.max(...valTexts.map((t) => vzW(t, 11.5)))) + 8) : 0;
  const labW = narrow ? 0 : Math.min(Math.round(W * 0.36), Math.ceil(Math.max(...rows.map((r) => Math.max(vzW(r.label, labFont), vzW(r.sub || "", 11))))) + 14);
  const mt = (o.refs || []).some((r) => r.label) ? 20 : 6, axisH = 24;
  const ml = labW + 2, mr = valW + (valW ? 8 : 6), pw = Math.max(60, W - ml - mr);
  const H = mt + rows.length * (rowH + topH) + axisH;

  let lo = Infinity, hi = -Infinity;
  const take = (v) => { if (fin(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); } };
  for (const r of rows) for (const it of r.items || []) { take(it.from); take(it.to); take(it.lo); take(it.hi); take(it.x); take(it.x1); take(it.x2); }
  for (const f of o.refs || []) take(f.x);
  if (o.domain) { lo = o.domain[0]; hi = o.domain[1]; } else if (o.zero !== false) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
  if (!isFinite(lo)) { host.replaceChildren(h("p", { class: "empty" }, o.empty || "沒有資料")); return; }
  const tk = linTicks(lo, hi, narrow ? 3 : 5);
  const d0 = o.domain ? lo : tk.min, d1 = o.domain ? hi : tk.max;
  const ticks = (o.ticks || tk.ticks).filter((v) => v >= d0 - 1e-9 && v <= d1 + 1e-9);
  const tickFmt = o.tickFmt || fmtAxis;
  const X = (v) => ml + ((v - d0) / ((d1 - d0) || 1)) * pw;
  const rowTop = (k) => mt + k * (rowH + topH);
  const laneY = (k, ln) => rowTop(k) + topH + (rowH - lanes * L) / 2 + ln * L;

  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", "aria-label": o.label || "圖表" });
  const cur = sv("rect", { x: 0, width: W, height: rowH + topH, class: "vz-cur", visibility: "hidden" });
  svg.append(cur);
  rows.forEach((r, k) => { if (r.sel) svg.append(sv("rect", { x: 0, y: rowTop(k), width: W, height: rowH + topH, class: "vz-sel" })); });
  for (const t of ticks) {
    const x = X(t);
    svg.append(sv("line", { x1: x, x2: x, y1: mt, y2: H - axisH, class: Math.abs(t) < 1e-9 && d0 < 0 ? "vz-zero" : "vz-grid" }));
    svg.append(sv("text", { x, y: H - axisH + 15, "text-anchor": "middle" }, tickFmt(t)));
  }
  svg.append(sv("line", { x1: ml, x2: ml + pw, y1: H - axisH, y2: H - axisH, class: "vz-axis" }));
  if (d0 < 0 && d1 > 0 && !ticks.some((t) => Math.abs(t) < 1e-9)) svg.append(sv("line", { x1: X(0), x2: X(0), y1: mt, y2: H - axisH, class: "vz-zero" }));
  for (const f of o.refs || []) {
    const x = X(f.x);
    svg.append(sv("line", { x1: x, x2: x, y1: mt - 4, y2: H - axisH, class: f.faint ? "vz-ref vz-ref-faint" : "vz-ref" }));
    if (f.label) svg.append(sv("text", { x, y: mt - 8, "text-anchor": "middle", class: "vz-reflab" }, f.label));
  }
  rows.forEach((r, k) => {
    const g = sv("g", { class: `vz-row${r.dim ? " vz-dim" : ""}` });
    const t0 = rowTop(k);
    const iv = inlineVals && r.vals && r.vals[0] ? r.vals[0] : null, ivW = iv ? vzW((iv.text || "") + (iv.sub ? "  " + iv.sub : ""), 11.5) + 14 : 0;
    const lab = sv("text", narrow ? { x: 2, y: t0 + 12, class: "vz-lab" } : { x: 2, y: t0 + (r.sub ? rowH / 2 - 2 : rowH / 2 + 4), class: "vz-lab" },
      vzClip(r.label, labFont, narrow ? W - 8 - ivW : labW - 10));
    if (r.sel) lab.setAttribute("font-weight", "700");
    g.append(lab);
    if (r.sub) g.append(sv("text", narrow ? { x: 2 + vzW(vzClip(r.label, labFont, W - 8 - ivW), labFont) + 8, y: t0 + 12, class: "vz-sublab" } : { x: 2, y: t0 + rowH / 2 + 12, class: "vz-sublab" },
      vzClip(r.sub, 11, narrow ? Math.max(0, W - 18 - ivW - vzW(vzClip(r.label, labFont, W - 8 - ivW), labFont)) : labW - 10)));
    if (iv) {
      const t = sv("text", { x: W - 2, y: t0 + 12, "text-anchor": "end", class: "vz-val" });
      t.append(document.createTextNode(iv.text || ""));
      if (iv.sub) t.append(sv("tspan", { class: "vz-valsub", dx: 6 }, iv.sub));
      g.append(t);
    }
    for (const it of r.items || []) {
      const y = laneY(k, it.lane || 0), mid = y + L / 2;
      const bh = Math.min(L - 3, it.h || 12), by = mid - bh / 2;
      if (it.t === "bar") {
        const p = vzBarPath(X(it.from), X(it.to), by, bh, 3);
        if (p) g.append(sv("path", { d: p, style: `fill:${it.fill};${it.op != null ? `fill-opacity:${it.op};` : ""}${it.stroke ? `stroke:${it.stroke};stroke-width:1;` : ""}` }));
      } else if (it.t === "seg") {
        const xa = X(Math.min(it.from, it.to)), xb = X(Math.max(it.from, it.to));
        if (xb - xa > 0.4) g.append(sv("rect", { x: xa, y: by, width: Math.max(0.5, xb - xa - (it.gap ?? 2)), height: bh, rx: 2, style: `fill:${it.fill}` }));
        if (it.text && xb - xa >= vzW(it.text, 11) + 10) g.append(sv("text", { x: (xa + xb - (it.gap ?? 2)) / 2, y: mid + 4, "text-anchor": "middle", class: "vz-seg", style: `fill:${it.textFill || "#fff"}` }, it.text));
      } else if (it.t === "band") {
        const xa = X(it.lo), xb = X(it.hi);
        g.append(sv("rect", { x: Math.min(xa, xb), y: mid - (it.h || 8) / 2, width: Math.max(2, Math.abs(xb - xa)), height: it.h || 8, rx: 2, style: `fill:${it.fill || "var(--ink-2)"};fill-opacity:${it.op ?? 0.2}` }));
      } else if (it.t === "line") {
        g.append(sv("line", { x1: X(it.x1), x2: X(it.x2), y1: mid, y2: mid, style: `stroke:${it.stroke || "var(--ink-2)"};stroke-width:${it.w || 2};stroke-linecap:round` }));
      } else if (it.t === "dot") {
        const rr = it.r || 5;
        g.append(sv("circle", { cx: X(it.x), cy: mid, r: rr, style: it.hollow
          ? `fill:var(--surface);stroke:${it.fill};stroke-width:2` : `fill:${it.fill};stroke:var(--surface);stroke-width:2` }));
      } else if (it.t === "tick") {
        const tx = X(it.x), th = it.h || 18;
        g.append(sv("line", { x1: tx, x2: tx, y1: mid - th / 2, y2: mid + th / 2, class: "vz-tick-halo" }), sv("line", { x1: tx, x2: tx, y1: mid - th / 2, y2: mid + th / 2, class: "vz-tick" }));
      } else if (it.t === "text") {
        g.append(sv("text", { x: X(it.x), y: mid + 4, "text-anchor": it.anchor || "start", class: "vz-note" }, it.text));
      }
    }
    (inlineVals ? [] : r.vals || []).forEach((v, ln) => {
      const y = laneY(k, v.lane ?? ln) + L / 2 + 4;
      const t = sv("text", { x: W - 2, y, "text-anchor": "end", class: "vz-val" });
      t.append(document.createTextNode(v.text || ""));
      if (v.sub) { const s2 = sv("tspan", { class: "vz-valsub", dx: 6 }, v.sub); t.append(s2); }
      g.append(t);
    });
    svg.append(g);
  });
  // 一個可聚焦的覆蓋層：滑過／上下鍵逐列看數字；onRow 有給就可以點／按 Enter
  const hit = sv("rect", { x: 0, y: mt, width: W, height: rows.length * (rowH + topH), class: "hit vz-hit", tabindex: 0,
    "aria-label": `${o.label || "圖表"}：用上下方向鍵逐列查看數字${o.onRow ? "，Enter 選取" : ""}` });
  svg.append(hit);
  let at = null;
  const show = (k, x, y) => {
    at = k;
    cur.setAttribute("y", rowTop(k)); cur.setAttribute("visibility", "visible");
    const html = rows[k].tip ? rows[k].tip() : "";
    if (html) showTip(html, x, y);
  };
  const rowAt = (clientY) => {
    const b = svg.getBoundingClientRect();
    return Math.max(0, Math.min(rows.length - 1, Math.floor(((clientY - b.top) * (H / (b.height || H)) - mt) / (rowH + topH))));
  };
  hit.addEventListener("pointermove", (e) => show(rowAt(e.clientY), e.clientX, e.clientY));
  const clear = () => { cur.setAttribute("visibility", "hidden"); hideTip(); };
  hit.addEventListener("pointerleave", clear);
  hit.addEventListener("blur", clear);
  if (o.onRow) {
    hit.style.cursor = "pointer";
    hit.addEventListener("click", (e) => o.onRow(rowAt(e.clientY)));
  }
  hit.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && o.onRow && at != null) { e.preventDefault(); o.onRow(at); return; }
    const d = { ArrowUp: -1, ArrowDown: 1, Home: -1e9, End: 1e9 }[e.key];
    if (d == null) return;
    e.preventDefault();
    const k = Math.max(0, Math.min(rows.length - 1, (at ?? (d > 0 ? -1 : rows.length)) + d));
    const b = svg.getBoundingClientRect();
    show(k, b.left + Math.min(b.width - 20, ml + 24), b.top + (mt + k * (rowH + topH) + rowH / 2) * (b.height / H));
  });
  host.replaceChildren(svg);
}

/* ── 分組橫條：每一列（資產）有幾條橫條（區間、期間），正負都有；沒資料（null）不畫條、寫「無資料」 ──
   o.series＝[{name, color}]；o.rows＝[{label, sub, dim, cells:[{v, text, sub, op, tip}|null], tip}]；o.fmt(v)＝右邊欄的數字格式 */
function vzGrouped(host, o) {
  const n = o.series.length;
  const rows = o.rows.map((r) => ({
    label: r.label, sub: r.sub, dim: r.dim, sel: r.sel, tip: r.tip,
    vals: r.cells.map((c) => (c && fin(c.v) ? { text: c.text ?? o.fmt(c.v), sub: c.sub } : { text: "無資料" })),
    items: r.cells.map((c, j) => (c && fin(c.v) ? { t: "bar", from: 0, to: c.v, fill: o.series[j].color, op: c.op, stroke: c.op != null && c.op < 1 ? o.series[j].color : null, lane: j } : null)).filter(Boolean),
  }));
  vzRowsChart(host, { rows, lanes: n, laneH: o.laneH || (n >= 4 ? 12 : 14), label: o.label, tickFmt: o.tickFmt, domain: o.domain, onRow: o.onRow, refs: o.refs, topLabels: o.topLabels });
}

/* ── 指數分區（總覽）與 VIX 區間（VIX 分頁）× 之後的報酬：每項資產一列、每個區間一條中位數橫條 ──
   o.rows＝[{name, cells:[{median, hit, n}|null（沒有樣本）]}]；o.buckets＝區間名稱（和原表欄名相同）；o.horizon＝「之後 3 個月」；o.nums＝原表節點。
   回傳 vzFig 的結果；呼叫端把 .el 放進卡片，換期間時再呼叫 fig.draw(rows, horizon) 重畫。 */
function vzBucketFig(id, o) {
  const nb = o.buckets.length;
  const series = o.buckets.map((b, j) => ({ name: b, color: vzOrd(j, nb) }));
  const fig = vzFig(id, { read: o.read, legend: vzLegend(series.map((s) => ({ name: s.name, color: s.color, kind: "bar" }))), nums: o.nums });
  const fmtM = (v) => fmtSigned(v, 1, "%");
  fig.draw = (rowsIn, horizon) => {
    const rows = rowsIn.map((r) => ({
      label: r.name,
      cells: r.cells.map((c) => (c && c.n ? { v: c.median, text: fmtM(c.median), sub: `n=${c.n}` } : null)),
      tip: () => `<div class="tip-h">${esc(r.name)}　${esc(horizon)}</div>` + r.cells.map((c, j) => tipRow(series[j].color, o.buckets[j],
        c && c.n ? `${fmtM(c.median)}　<span class="muted">上漲 ${fmtNum(c.hit, 0)}%・n=${c.n}</span>` : "無樣本")).join(""),
    }));
    mount(fig.host, () => vzGrouped(fig.host, { series, rows, fmt: fmtM, tickFmt: (v) => `${fmtAxis(v)}%`, label: `${o.title || "區間"}之後報酬的中位數（${horizon}）` }));
    const flat = [];
    rowsIn.forEach((r) => r.cells.forEach((c, j) => { if (c && c.n) flat.push({ a: r.name, b: o.buckets[j], v: c.median, n: c.n }); }));
    if (!flat.length) { fig.setSeen(""); return; }
    const mx = flat.reduce((p, q) => (q.v > p.v ? q : p)), mn = flat.reduce((p, q) => (q.v < p.v ? q : p));
    const ns = flat.map((x) => x.n);
    fig.setSeen(`${flat.length} 格裡中位數為正的有 ${flat.filter((x) => x.v > 0).length} 格；最高是 ${mx.a}・${mx.b}（${fmtM(mx.v)}、n=${mx.n}），最低是 ${mn.a}・${mn.b}（${fmtM(mn.v)}、n=${mn.n}）。`
      + `各格樣本月數從 ${Math.min(...ns)} 到 ${Math.max(...ns)}，差很多，看每條右邊的 n。`);
  };
  return fig;
}
