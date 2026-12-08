"use strict";
/* S1 熱錢部位分頁的圖表（2026-11-28，規格 S）
   只畫頁面已載入的 JSON（GFD.cot、GFD.hfagg）裡既有的數字：排序、把既有比例畫成長度、把既有的值畫成點／線；不新增任何統計量。
   每張圖固定順序：怎麼讀 → 圖 → 圖例 → 常駐說明 → 看到什麼 → 「看數字」（原表，點開）；原本常駐的限制不收進點開。
   純 SVG，沿用 10-core.js 的 sv／h／showTip／mount；顏色只用站上既有的 CSS 變數（市場色＝COT_COLOR、多空＝HF_COL、發散＝--div-neg／--div-pos）。
   本檔在 23-cot.js 之後、27-hfagg.js 之前載入；所有函式都在畫面渲染時才被呼叫，所以不受載入順序影響。
   命名一律 vz 開頭（所有 JS 檔合成同一個 script，不能撞名）。 */

/* 淨部位占未平倉比（%）的軸刻度：和圖上數值標籤同一個格式化函式（fmtSigned，負號是「−」不是 ASCII「-」），零刻度寫「0%」 */
const cvzPctTick = (v) => (v === 0 ? "0%" : fmtSigned(v, Number.isInteger(v) ? 0 : 1, "%"));
const CVZ_HOT = "var(--div-pos)", CVZ_COLD = "var(--div-neg)", CVZ_MID = "var(--muted)";   // 中間的點畫成空心灰圈（不和藍點搶色）；紅／藍只給兩端

/* ── 組裝：標題 → 怎麼讀 → 圖 → 圖例 → 常駐說明 → 看到什麼 → 看數字 ── */
/* o.fold（2026-12-07，規格 HS1「以收合為主」）：圖前不放說明；「怎麼讀這張圖」、圖下的說明（notes）、「看到什麼」一起收進預設關閉的「這張圖怎麼讀」，
   內容一字不改；o.keep＝要常駐在圖下的節點（會改變結論的一句話），o.extra＝圖下另外的點開處（例：「看全部」） */
function cvzBlock(o) {
  const det = o.table ? moreBox(o.tableLabel || "看數字", o.table) : null;
  if (det) det.setAttribute("data-viz-table", o.id);
  if (o.fold) {
    const how = moreBox("這張圖怎麼讀", h("p", { class: "cvz-how" }, h("b", {}, "怎麼讀這張圖："), ...[].concat(o.how)), ...(o.notes || []),
      o.seenNodes ? o.seenNodes : null, o.seen ? h("p", { class: "cvz-seen" }, h("b", {}, "看到什麼："), ...emNums(o.seen)) : null);
    how.classList.add("cvz-howbox");
    return h("div", { class: "cvz cvz-fold", "data-viz": o.id },
      o.title ? h("h4", { class: "cot-h4 cvz-h" }, o.title) : null,
      o.legend || null, o.plot, o.axname ? h("p", { class: "cvz-axname" }, o.axname) : null, ...(o.keep || []), ...(o.extra || []), how, det);
  }
  return h("div", { class: "cvz", "data-viz": o.id },
    o.title ? h("h4", { class: "cot-h4 cvz-h" }, o.title) : null,
    h("p", { class: "cvz-how" }, h("b", {}, "怎麼讀這張圖："), ...[].concat(o.how)),
    o.plot, o.legend || null, ...(o.notes || []),
    o.seenNodes ? o.seenNodes : null,
    o.seen ? h("p", { class: "cvz-seen" }, h("b", {}, "看到什麼："), ...emNums(o.seen)) : null,
    det);
}
const cvzSw = (kind, color, label) => h("span", {}, h("i", { class: `cvz-sw ${kind}`, style: kind === "ring" ? `border-color:${color}` : `background:${color}` }), label);
const cvzLegend = (items) => h("div", { class: "cvz-legend" }, items.map(([k, c, t]) => cvzSw(k, c, t)));
const cvzTipHTML = (title, sub, rows) => `<div class="tip-h">${esc(title)}</div>${sub ? `<div class="tip-sub">${esc(sub)}</div>` : ""}`
  + rows.map(([c, k, v]) => tipRow(c || "transparent", k, esc(v))).join("");
/* 估字寬（全形字＝字級、半形約 0.58），標籤放不下就截斷加「…」；完整名稱在提示框與 aria-label */
function cvzFit(txt, px, fs) {
  const w = (s) => [...s].reduce((a, c) => a + (c.charCodeAt(0) > 0x2e80 ? fs : fs * 0.58), 0);
  if (w(txt) <= px) return txt;
  let s = [...txt];
  while (s.length > 1 && w(s.join("") + "…") > px) s.pop();
  return s.join("") + "…";
}
/* 長條：只有資料端（離基線遠的那端）圓角 4px，基線端是直的 */
function cvzBar(xa, xb, y, hh, cls, color, op) {
  const r = Math.min(4, hh / 2, Math.abs(xb - xa)), d = xb >= xa ? 1 : -1;
  const p = Math.abs(xb - xa) < 0.5 ? `M${xa},${y}h${d}v${hh}h${-d}Z`
    : `M${xa},${y}H${xb - d * r}Q${xb},${y} ${xb},${y + r}V${y + hh - r}Q${xb},${y + hh} ${xb - d * r},${y + hh}H${xa}Z`;
  return sv("path", { d: p, class: `cvz-mark cvz-bar ${cls || ""}`, style: `fill:${color}${op != null ? `;opacity:${op}` : ""}` });
}
/* 刻度太密就隔一個取一個 */
function cvzThin(ticks, pxPer) { const k = Math.max(1, Math.ceil(40 / Math.max(1, pxPer))); return ticks.filter((_, i) => i % k === 0); }

/* ── 通用「小圖並排」：列＝項目（左邊標籤）、一格一個欄位（市場、指標…）。窄螢幕自動改成由上往下疊。
   S：id、aria、rows[{label,sub,head,small,...}]、panels[{id,name,color,lo,hi,ticks,tickFmt}]、lo／hi／ticks／tickFmt（共用刻度）、
      rowH、labelW、padL、padR、zero（0 線）、under(g,geo)、draw(g,row,ctx)、tip(rowIndex)、unit（刻度後綴）── */
function cvzPanels(host, S) {
  const W = Math.max(280, host.clientWidth || 640), n = S.panels.length;
  // S.axEnds＝[左端, 右端] 兩端的白話（刻度下一行）、S.axTitle＝橫軸名稱（再下一行置中）：每一格各寫一次（2026-12-07，規格 HS1：軸名寫在軸上）
  const AXE = S.axEnds ? 16 : 0, AXT = S.axTitle ? 16 : 0;
  const mr = 12, gap = 14, HEADH = 26, PHEAD = n > 1 ? 26 : 6, PAX = 22 + AXE + AXT, padL = S.padL ?? 8, padR = S.padR ?? 8;
  const LW0 = S.labelW || 170, minPanel = S.minPanel || 150;
  const LW = W < 560 ? Math.min(LW0, Math.round(W * 0.42)) : LW0;
  const wide = n === 1 || (W - LW - mr - (n - 1) * gap) / n >= minPanel;
  const RH = wide ? (S.rowH || 22) : (S.rowHn || S.rowH || 22);
  const rh = S.rows.map((r) => (r.head ? HEADH : RH)), ry = []; let acc = 0;
  rh.forEach((v, i) => { ry.push(acc); acc += v; });
  const RowsH = acc, pw = wide ? (W - LW - mr - (n - 1) * gap) / n : W - LW - mr, blkH = PHEAD + RowsH + PAX;
  const blocks = S.panels.map((p, k) => ({ p, x0: wide ? LW + k * (pw + gap) : LW, y0: wide ? 0 : k * (blkH + 12) }));
  const H = wide ? blkH : n * blkH + (n - 1) * 12;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", class: "cvz-svg", "data-viz-svg": S.id, "aria-label": S.aria });
  const bands = new Map(), order = [];
  const gHit = sv("g", { class: "cvz-hitg", tabindex: 0, role: "group", "aria-label": `${S.aria}：上下方向鍵逐列查看` });
  S.rows.forEach((r, i) => { if (!r.head) { bands.set(i, []); order.push(i); } });
  const labelFs = 11.5;
  const drawLabels = (y0, withHead) => S.rows.forEach((r, i) => {
    const cy = y0 + PHEAD + ry[i] + rh[i] / 2;
    if (r.head) {
      if (!withHead) return;
      svg.append(sv("line", { x1: 0, x2: W, y1: y0 + PHEAD + ry[i] + 0.5, y2: y0 + PHEAD + ry[i] + 0.5, class: "cvz-grid" }));
      svg.append(sv("text", { x: 0, y: cy + 5, class: "cvz-head" }, cvzFit(r.head, W - 8, 12.5)));
    } else if (r.sub) {
      // r.short：標籤放不下時先換成短名（例：去掉括號裡的原名），還放不下才截斷
      const lab = r.short && cvzFit(r.label, LW - 10, labelFs) !== r.label ? r.short : r.label;
      svg.append(sv("text", { x: LW - 8, y: cy - 2, "text-anchor": "end", class: `cvz-lab${r.small ? " cvz-small" : ""}` }, cvzFit(lab, LW - 10, labelFs)));
      svg.append(sv("text", { x: LW - 8, y: cy + 10, "text-anchor": "end", class: "cvz-sublab" }, cvzFit(r.sub, LW - 10, 10.5)));
    } else svg.append(sv("text", { x: LW - 8, y: cy + 4, "text-anchor": "end", class: `cvz-lab${r.small ? " cvz-small" : ""}` }, cvzFit(r.label, LW - 10, labelFs)));
  });
  // 列的底色（滑過時才亮）要放在標記底下
  const hl = (y0, x1) => S.rows.forEach((r, i) => {
    if (r.head) return;
    const b = sv("rect", { x: 0, y: y0 + PHEAD + ry[i], width: W, height: rh[i], class: "cvz-rowhl" });
    svg.append(b); bands.get(i).push(b);
  });
  if (wide) { hl(0); drawLabels(0, true); }
  blocks.forEach((B, k) => {
    const { p, x0, y0 } = B;
    const lo = p.lo ?? S.lo, hi = p.hi ?? S.hi, inner = pw - padL - padR;
    const X = (v) => x0 + padL + ((v - lo) / ((hi - lo) || 1)) * inner;
    let ticks = p.ticks ?? S.ticks;
    if (typeof ticks === "function") ticks = ticks(inner); else ticks = cvzThin(ticks, inner * ((ticks[1] ?? 1) - (ticks[0] ?? 0)) / ((hi - lo) || 1));
    const fmt = p.tickFmt ?? S.tickFmt ?? ((v) => fmtAxis(v));
    const gB = sv("g", { class: "cvz-panel", "data-panel": p.id });
    if (!wide) { hl(y0); drawLabels(y0, true); }
    if (n > 1 || p.name) {
      if (p.color) svg.append(sv("rect", { x: x0 + padL, y: y0 + 9, width: 12, height: 4, rx: 2, style: `fill:${p.color}` }));
      svg.append(sv("text", { x: x0 + padL + (p.color ? 17 : 0), y: y0 + 15, class: "cvz-phead" }, p.name || ""));
    }
    const geo = { x0: x0 + padL, x1: x0 + padL + inner, y0: y0 + PHEAD, y1: y0 + PHEAD + RowsH, X };
    if (S.under) S.under(gB, geo, p);
    for (const v of ticks) {
      const zero = S.zero && v === 0;
      gB.append(sv("line", { x1: X(v), x2: X(v), y1: geo.y0, y2: geo.y1, class: zero ? "cvz-zero" : "cvz-grid" }));
      gB.append(sv("text", { x: X(v), y: geo.y1 + 15, "text-anchor": "middle", class: "cvz-ax" }, fmt(v)));
    }
    if (S.zero && lo < 0 && hi > 0 && !ticks.includes(0)) gB.append(sv("line", { x1: X(0), x2: X(0), y1: geo.y0, y2: geo.y1, class: "cvz-zero" }));
    // axEnds／axTitle 也可以是函式（給這一格的內寬，回傳要寫的字）：窄的時候換短句，不靠截斷
    const axE = typeof S.axEnds === "function" ? S.axEnds(inner) : S.axEnds, axT = typeof S.axTitle === "function" ? S.axTitle(inner) : S.axTitle;
    if (axE) {
      // S.axEndsOut：兩端的字可以伸進左右留白（padL／padR），窄螢幕放得下完整短句（驗收第 2 輪：標的熱度 390 寬要寫得出「比平常」）
      const ex0 = S.axEndsOut ? geo.x0 - padL : geo.x0, ex1 = S.axEndsOut ? geo.x1 + padR : geo.x1, ew = (ex1 - ex0) / 2 - 4;
      gB.append(sv("text", { x: ex0, y: geo.y1 + 15 + AXE, "text-anchor": "start", class: "cvz-axend" }, cvzFit(axE[0], ew, 10.5)));
      gB.append(sv("text", { x: ex1, y: geo.y1 + 15 + AXE, "text-anchor": "end", class: "cvz-axend" }, cvzFit(axE[1], ew, 10.5)));
    }
    if (axT) gB.append(sv("text", { x: (geo.x0 + geo.x1) / 2, y: geo.y1 + 15 + AXE + AXT, "text-anchor": "middle", class: "cvz-axt" }, cvzFit(axT, inner, 11)));
    S.rows.forEach((r, i) => { if (!r.head) S.draw(gB, r, { X, cy: geo.y0 + ry[i] + rh[i] / 2, panel: p, pi: k, i, rh: rh[i], geo }); });
    svg.append(gB);
    if (!wide) {
      // 每個區塊自己的感應列
      S.rows.forEach((r, i) => { if (!r.head) gHit.append(cvzHitRow(i, y0 + PHEAD + ry[i], rh[i])); });
    }
  });
  // 感應層：每列一個透明長方形；整組可用方向鍵逐列看
  function cvzHitRow(i, y, hh) {
    const r = sv("rect", { x: 0, y, width: W, height: hh, class: "cvz-hitrow", "data-i": i });
    const go = (e) => show(i, e.clientX, e.clientY);
    r.addEventListener("pointermove", go); r.addEventListener("pointerdown", go);
    return r;
  }
  let cur = -1;
  function show(i, cx, cy) {
    cur = i;
    for (const [k, arr] of bands) for (const b of arr) { if (k === i) b.setAttribute("data-on", ""); else b.removeAttribute("data-on"); }
    let x = cx, y = cy;
    if (x == null) { const b = bands.get(i)[0].getBoundingClientRect(); x = b.left + Math.min(b.width, 560) * 0.5; y = b.top + b.height; }
    showTip(S.tip(i), x, y);
  }
  const off = () => { cur = -1; for (const arr of bands.values()) for (const b of arr) b.removeAttribute("data-on"); hideTip(); };
  if (wide) S.rows.forEach((r, i) => { if (!r.head) gHit.append(cvzHitRow(i, ry[i] + PHEAD, rh[i])); });
  svg.addEventListener("pointerleave", off);
  gHit.addEventListener("blur", off);
  gHit.addEventListener("keydown", (e) => {
    const d = { ArrowUp: -1, ArrowLeft: -1, ArrowDown: 1, ArrowRight: 1 }[e.key];
    if (e.key === "Home" || e.key === "End") { e.preventDefault(); show(order[e.key === "Home" ? 0 : order.length - 1]); return; }
    if (!d) return;
    e.preventDefault();
    const at = order.indexOf(cur);
    show(order[Math.max(0, Math.min(order.length - 1, (at < 0 ? (d > 0 ? -1 : order.length) : at) + d))]);
  });
  svg.append(gHit);
  host.replaceChildren(svg);
}

/* ═══ 1. 標的熱度：每個標的的 3 年百分位（依市場分組，組內由高到低）═══
   2026-12-07（規格 HS1）：標的名用白話（原名在滑過提示與「看數字」的表）；名字下面一行小字＝現在實際賭漲還是賭跌的多（now[].npct 的正負號，
   原則 2：排第 99 的美國長期公債仍是賭跌的多）；兩端用方向雙色（不用紅藍）；橫軸寫名稱與兩端的意思。
   預設只畫極端的列（第 90 以上、第 10 以下），全部 27 列在「看全部」點開處；「怎麼讀」「看到什麼」收進「這張圖怎麼讀」 */
const CVZ_UP = "var(--cot-up, var(--s9))", CVZ_DN = "var(--cot-dn, var(--s10))";
function cvzHeatSpec(S, id, only) {
  const inst = Object.fromEntries(S.insts.map((x) => [x.id, x]));
  const rows = [];
  for (const m of COT_ORDER.map((k) => S.markets.find((x) => x.id === k)).filter(Boolean)) {
    const xs = S.now.filter((r) => r.m === m.id && (!only || (fin(r.pct) && (r.pct >= 90 || r.pct <= 10))))
      .slice().sort((a, b) => (fin(b.pct) ? b.pct : -1) - (fin(a.pct) ? a.pct : -1));
    if (!xs.length) continue;
    rows.push({ head: m.name });
    for (const x of xs) { const nm = cotPlainName(S, x.id); rows.push({ label: nm, short: nm.replace(/（[^（）]*）$/, ""), sub: `現在${cotExtTag(x)}`, x }); }
  }
  const spec = {
    id, aria: `${only ? "3 年來最極端的標的" : `${S.now.length} 個標的`}：和自己過去 3 年比的分數（部位日 ${S.data_until}），依市場分組`, rows, panels: [{ id: "pct" }], lo: 0, hi: 100, padL: 30, padR: 30, labelW: 196, rowH: 34, rowHn: 34,
    ticks: (inner) => (inner >= 260 ? [0, 10, 50, 90, 100] : [0, 50, 100]),
    // 驗收第 1 輪：兩端不再塗方向色、兩端的字不寫「最偏賭漲」（排第 99 的長期公債其實是賭跌的多）；窄的時候用短句
    // 驗收第 2 輪：窄版也要有「比平常」（只寫「偏賭漲」會讓排第 99、實際賭跌的多的標的被讀成在賭漲）
    axEnds: (inner) => (inner >= 300 ? ["← 比平常偏賭跌", "比平常偏賭漲 →"] : ["←比平常偏跌", "比平常偏漲→"]), axEndsOut: true,
    axTitle: (inner) => (inner >= 300 ? "和自己過去 3 年比的分數（0＝3 年來最偏賭跌，100＝最偏賭漲或賭跌最少）" : "3 年比分數（0～100）"),
    under(g, geo) {
      g.append(sv("rect", { x: geo.X(0), y: geo.y0, width: geo.X(10) - geo.X(0), height: geo.y1 - geo.y0, class: "cvz-zone", style: `fill:${CVZ_MID}` }));
      g.append(sv("rect", { x: geo.X(90), y: geo.y0, width: geo.X(100) - geo.X(90), height: geo.y1 - geo.y0, class: "cvz-zone", style: `fill:${CVZ_MID}` }));
    },
    /* 點的顏色＝現在實際的方向（now[].npct 的正負號，和第一張圖同一組顏色：金＝賭漲的多、青＝賭跌的多）；在最極端的一端（≤10、≥90）外面再加一個大圈 */
    draw(g, row, c) {
      const x = row.x;
      if (!fin(x.pct)) { g.append(sv("text", { x: c.X(50), y: c.cy + 4, "text-anchor": "middle", class: "cvz-ax" }, "沒有 3 年百分位（歷史還不夠）")); return; }
      const z = !fin(x.npct) || Number(Math.abs(x.npct).toFixed(1)) === 0, col = z ? CVZ_MID : x.npct > 0 ? CVZ_UP : CVZ_DN, ext = x.pct >= 90 || x.pct <= 10;
      g.append(sv("line", { x1: c.X(50), x2: c.X(x.pct), y1: c.cy, y2: c.cy, class: "cvz-mark cvz-stem", style: `stroke:${ext ? "var(--ink-2)" : "var(--line-strong)"}` }));
      if (ext) g.append(sv("circle", { cx: c.X(x.pct), cy: c.cy, r: 9, class: "cvz-mark cvz-ring", style: "fill:none;stroke:var(--ink);stroke-width:1.6" }));
      g.append(sv("circle", { cx: c.X(x.pct), cy: c.cy, r: 5, class: "cvz-mark cvz-dot", "data-ext": ext ? (x.pct >= 90 ? "hot" : "cold") : "", "data-dir": z ? "flat" : x.npct > 0 ? "up" : "dn",
        style: `fill:${col};stroke:var(--surface)` }));
      if (ext) g.append(sv("text", { x: c.X(x.pct) + (x.pct >= 90 ? 13 : -13), y: c.cy + 4, "text-anchor": x.pct >= 90 ? "start" : "end", class: "cvz-val" }, fmtNum(x.pct, 0)));
    },
    tip(i) {
      const x = rows[i].x, it = inst[x.id];
      return cvzTipHTML(`${cotPlainName(S, x.id)}（原名：${it.name}）`, `${it.who}・${x.date}`, [
        [null, "和自己 3 年比的分數（3 年百分位）", fin(x.pct) ? fmtNum(x.pct, 0) : "—"],
        [fin(x.npct) && Number(Math.abs(x.npct).toFixed(1)) !== 0 ? (x.npct > 0 ? CVZ_UP : CVZ_DN) : null, "現在實際", cotExtTag(x)],
        [null, "淨部位占未平倉", `${fmtSigned(x.npct, 1, "%")}（${fmtSigned(x.net, 0)} 口）`],
        [null, "近 13 週（個百分點）", fin(x.chg13) ? fmtSigned(x.chg13, 1) : "—"],
        [null, "資產管理占未平倉", fin(x.am) ? fmtSigned(x.am, 1, "%") : "—"]]);
    },
  };
  return { spec, n: rows.filter((r) => !r.head).length };
}
function cvzHeatBlock(S) {
  const inst = Object.fromEntries(S.insts.map((x) => [x.id, x]));
  const main = cvzHeatSpec(S, "cot-heat", true), full = cvzHeatSpec(S, "cot-heat-all", false);
  const useMain = main.n > 0 ? main : full;
  const plot = h("div", { class: "chart cvz-plot" });
  mount(plot, () => cvzPanels(plot, useMain.spec));
  let extra = [];
  if (useMain === main) {
    const plotAll = h("div", { class: "chart cvz-plot" });
    mount(plotAll, () => cvzPanels(plotAll, full.spec));
    const box = moreBox(`看全部 ${S.now.length} 個標的（含中間的）`, plotAll);
    box.classList.add("cvz-heat-all");
    extra = [box];
  }
  const ranked = S.now.filter((x) => fin(x.pct)).slice().sort((a, b) => b.pct - a.pct);
  const list = (arr) => (arr.length ? arr.map((x) => `${inst[x.id].name} ${fmtNum(x.pct, 0)}（${cotExtTag(x)}）`).join("、") : "沒有");
  const seen = `分數最高（3 年百分位 ≥ 90）：${list(ranked.filter((x) => x.pct >= 90))}；分數最低（≤ 10）：${list(ranked.filter((x) => x.pct <= 10).reverse())}；其餘標的在 10～90 之間。`;
  const dirs = h("ul", { class: "cvz-note cvz-dirs" }, S.markets.map((m) => h("li", {}, h("b", {}, m.name), `：${m.dir}`)));
  return cvzBlock({ id: "cot-heat", plot, fold: true, extra,
    how: "每一列是一個標的，圓點的位置＝這週的淨部位占未平倉比和自己過去 3 年比的分數（3 年百分位；0＝3 年來最偏賭跌、50＝中間、100＝3 年來最偏賭漲或賭跌最少）。圓點的顏色＝現在實際的方向：金色點＝現在賭漲的多、青色點＝現在賭跌的多；外面有大圈＝在最極端的一端（分數 ≥ 90 或 ≤ 10）；同一市場內由高排到低。分數高不代表在賭漲：要看顏色和名字下面的小字。極端不代表接下來會反轉或延續（見下方檢定）。",
    legend: cvzLegend([["dot", CVZ_UP, "金點＝現在賭漲的多"], ["dot", CVZ_DN, "青點＝現在賭跌的多"], ["ring", "var(--ink)", "大圈＝和自己 3 年比在最極端的一端（分數 90 以上或 10 以下）"]]),
    notes: [dirs], seen, table: cotHeat(S), // 摘要照表格實際的欄位順序寫；「金額」欄只有資料帶金額時才有（cotHeatHasUsd，23-cot.js），沒有就不寫（2026-12-07 第二輪）；用詞白話、原名在括號（HS1）
    tableLabel: cotHeatTableLabel(S) });
}

/* ═══ 2. 危機與修正：每一段「段前 4 週 → 段內低點」的淨部位占未平倉比（空心圓 → 實心圓）═══ */
/* 窄螢幕的列標籤會截掉尾巴，所以「＊」（口徑不同）與「樣本少」都放在標籤最前面，不能被截掉 */
function cvzCrisisBlock(S, R, tables) {
  const cr = S.crisis.filter((c) => c.group === "crisis"), co = S.crisis.filter((c) => c.group === "correction");
  const rows = [{ head: `全球性危機（美股大盤跌 ≥ ${R.crisis_dd}%）：${cr.length} 段` }, ...cr.map((c) => ({ label: (c.basis === "long" ? "＊" : "") + c.name, c })),
    { head: `修正（跌 ${R.corr_dd}～${R.crisis_dd}%）：${co.length} 段` }, ...co.map((c) => ({ label: (c.basis === "long" ? "＊" : "") + c.name, c }))];
  let lo = 0, hi = 0;
  for (const c of S.crisis) for (const m of S.markets) { const v = c.markets[m.id]; for (const q of [v.pos0, v.pos1]) if (fin(q)) { lo = Math.min(lo, q); hi = Math.max(hi, q); } }
  const t = linTicks(lo, hi, 5);
  const spec = {
    id: "cot-crisis", aria: `16 段危機與修正：四大市場淨部位占未平倉比，段前 4 週到段內低點`, rows, lo: t.min, hi: t.max, ticks: t.ticks, zero: true, padL: 6, padR: 6, labelW: 208, rowH: 21, rowHn: 19, minPanel: 150,
    axEnds: ["←賭跌的多", "賭漲的多→"], axTitle: "賭漲減賭跌（%）",
    tickFmt: cvzPctTick,
    panels: S.markets.map((m) => ({ id: m.id, name: m.name, color: COT_COLOR[m.id] })),
    draw(g, row, c) {
      const v = row.c.markets[c.panel.id];
      if (!v || !fin(v.pos0) || !fin(v.pos1)) { g.append(sv("text", { x: c.X(0), y: c.cy + 4, "text-anchor": "middle", class: "cvz-ax" }, "沒有資料")); return; }
      const col = c.panel.color;
      g.append(sv("line", { x1: c.X(v.pos0), x2: c.X(v.pos1), y1: c.cy, y2: c.cy, class: "cvz-mark cvz-link", style: `stroke:${col}` }));
      g.append(sv("circle", { cx: c.X(v.pos0), cy: c.cy, r: 4, class: "cvz-mark cvz-dot cvz-dot0", style: `fill:var(--surface);stroke:${col}` }));
      g.append(sv("circle", { cx: c.X(v.pos1), cy: c.cy, r: 4.5, class: "cvz-mark cvz-dot cvz-dot1", style: `fill:${col};stroke:var(--surface)` }));
    },
    tip(i) {
      const c = rows[i].c;
      return cvzTipHTML(c.name, `${cotBasisTag(c.basis)}・起算 ${c.pre_rep} → 低點 ${c.trough_rep}（${c.weeks} 週）`,
        S.markets.map((m) => { const v = c.markets[m.id]; return [COT_COLOR[m.id], m.name, fin(v.pos0) && fin(v.pos1) ? `${fmtSigned(v.pos0, 1)} → ${fmtSigned(v.pos1, 1)}・${v.label}` : "—"]; }));
    },
  };
  const plot = h("div", { class: "chart cvz-plot" });
  mount(plot, () => cvzPanels(plot, spec));
  const CS = S.crisis_summary, CC = S.crisis_compare;
  const seen = [CS && CS.text && CS.text[0], CC && CC.text && CC.text[0]].filter(Boolean).join(" ");
  const hasLong = S.crisis.some((c) => c.basis === "long");
  return cvzBlock({ id: "cot-crisis", plot, fold: true,
    axname: "橫軸：每 100 份合約裡，賭漲比賭跌多幾份（%）；0 的左邊＝賭跌的多、右邊＝賭漲的多。四個小圖用同一把尺。",
    how: "每一列是一段（上面 3 段是全球性危機、下面是修正）；四個小圖＝四大市場、用同一把尺（淨部位占未平倉 %）。空心圓＝段前 4 週，實心圓＝段內低點那週，連線＝這段怎麼變；跨過 0 線＝由淨空轉淨多（或反過來）。這是期貨部位的變化，不是價格漲跌。",
    legend: cvzLegend([["ring", "var(--ink-2)", "大跌前一個月（段前 4 週）"], ["dot", "var(--ink-2)", "跌到最低那週"], ...S.markets.map((m) => ["line", COT_COLOR[m.id], m.name])]),
    notes: hasLong ? [h("p", { class: "cvz-note" }, "＊＝2006-06 以前的段，用大型投機客口徑（CFTC 舊口徑「非商業」）；其餘用對沖基金口徑。兩個口徑不是同一群人，口徑不同的段不要直接比大小。")] : [],
    seen, table: tables, tableLabel: "看數字：每段的起點 → 終點、標籤、同一窗價格" });
}

/* ═══ 3. 事前登記的檢定：把 91 組的 p 值由小到大排開，畫上 BH 門檻線 ═══ */
function cvzTestChart(host, S, st) {
  const T = S.test, inst = Object.fromEntries(S.insts.map((x) => [x.id, x]));
  const cells = [...T.cells, ...T.pooled].filter((c) => c.p != null).sort((a, b) => a.p - b.p);
  const m = cells.length, M = T.m || m, q = st.q;
  const Wh = Math.max(280, host.clientWidth || 640), mt = 20, mb = 36, ml = 40, mr = 14;
  /* 窄螢幕：每個點至少留 9px 的間距（91 個點擠在 390px 會疊成一團）；容器放不下就把圖撐寬，在圖自己的容器裡橫向捲動（整頁不捲），並顯示「左右滑動看全部」 */
  const need = ml + mr + (m + 1) * 9, scroll = Wh < need, W = scroll ? need : Wh;
  const PH = 270, pw = W - ml - mr, H = mt + PH + mb;
  host.classList.toggle("cvz-scrollx", scroll);
  if (st.hint) st.hint.hidden = !scroll;
  const X = (r) => ml + (r / (m + 1)) * pw, Y = (p) => mt + (1 - p) * PH;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", class: "cvz-svg", "data-viz-svg": "cot-test", ...(scroll ? { width: W, style: `width:${W}px;max-width:none` } : {}),
    "aria-label": `${m} 組檢定的 p 值由小到大排開，與 Benjamini–Hochberg 門檻線（q = ${st.qs}）` });
  for (const v of [0, 0.25, 0.5, 0.75, 1]) {
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(v), y2: Y(v), class: v === 0 ? "cvz-zero" : "cvz-grid" }));
    svg.append(sv("text", { x: ml - 6, y: Y(v) + 4, "text-anchor": "end", class: "cvz-ax" }, fmtAxis(v)));
  }
  const xt = [1, 20, 40, 60, 80, m];
  for (const r of xt) svg.append(sv("text", { x: X(r), y: mt + PH + 15, "text-anchor": "middle", class: "cvz-ax" }, String(r)));
  svg.append(sv("text", { x: ml + pw / 2, y: H - 5, "text-anchor": "middle", class: "cvz-axt" }, `排名（p 由小到大，共 ${m} 組）`));
  svg.append(sv("text", { x: ml - 6, y: 9, "text-anchor": "end", class: "cvz-axt" }, "p 值"));
  // p = 0.05 線（未校正）
  svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(0.05), y2: Y(0.05), class: "cvz-ref" }));
  // BH 門檻線：第 k 小的 p 要 ≤ k × q ÷ 組數 才算成立
  let bh = null;
  if (q != null) {
    bh = sv("line", { x1: X(0), x2: X(M), y1: Y(0), y2: Y(q), class: "cvz-bh" });
    svg.append(bh);
  }
  const lab = (txt, x, y, anc) => svg.append(sv("text", { x, y, "text-anchor": anc, class: "cvz-reflab" }, txt));
  const bhx = X(M) - 4;
  if (q != null) lab(`BH 門檻（q = ${st.qs}）：要在這條線以下才成立`, Math.min(ml + pw, bhx), Y(q) - 9, "end");
  lab("未校正 p = 0.05", X(13), Y(0.05) - 5, "start");
  const dots = cells.map((c, k) => {
    const x = X(k + 1), y = Y(c.p);
    const pooled = c.inst === "_pool", sig = !!c.sig;
    const el = pooled ? sv("circle", { cx: x, cy: y, r: 5, class: "cvz-mark cvz-dot cvz-pool", style: "fill:var(--surface);stroke:var(--ink);stroke-width:2" })
      : sv("circle", { cx: x, cy: y, r: 4, class: `cvz-mark cvz-dot${sig ? " cvz-sig" : ""}`, style: `fill:${sig ? "var(--ink)" : "var(--s1)"};stroke:var(--surface);stroke-width:1.2` });
    svg.append(el);
    return { c, x, y, el, rank: k + 1 };
  });
  const ring = sv("circle", { r: 8, class: "cvz-ring", visibility: "hidden" });
  const hit = sv("rect", { x: ml, y: mt, width: pw, height: PH, class: "cvz-hit hit", tabindex: 0, "aria-label": "檢定 p 值：左右方向鍵逐組查看" });
  svg.append(ring, hit);
  const side = { hi: "高檔 ≥ 90", lo: "低檔 ≤ 10" };
  const html = (d) => {
    const c = d.c, u = c.unit === "bp" ? " bp" : c.unit === "σ" ? "σ" : "%";
    return cvzTipHTML(c.inst === "_pool" ? "全部標的合併" : inst[c.inst].name, `${side[c.side]}・之後 ${c.h} 週・${c.n} 次`, [
      [c.inst === "_pool" ? "var(--ink)" : "var(--s1)", "延續方向平均", fmtSigned(c.mean, 2, u)],
      [null, "延續的比例", `${fmtNum(c.hit, 0)}%`],
      [null, "隨機 90% 範圍", `${fmtSigned(c.null_lo, 2)}～${fmtSigned(c.null_hi, 2)}`],
      [null, "p", fmtNum(c.p, 2)], [null, "校正後 q", fmtNum(c.q, 2)], [null, "排名", `${d.rank}／${m}`]]);
  };
  let cur = -1;
  const at = (k, cx, cy) => {
    cur = Math.max(0, Math.min(m - 1, k));
    const d = dots[cur];
    ring.setAttribute("cx", d.x); ring.setAttribute("cy", d.y); ring.setAttribute("visibility", "visible");
    let x = cx, y = cy;
    if (x == null) { const b = svg.getBoundingClientRect(); x = b.left + d.x * (b.width / W); y = b.top + d.y * (b.height / H); }
    showTip(html(d), x, y);
  };
  const nearest = (e) => {
    const b = svg.getBoundingClientRect(), px = (e.clientX - b.left) * (W / b.width), py = (e.clientY - b.top) * (H / b.height);
    let best = 0, bd = Infinity;
    dots.forEach((d, k) => { const dd = (d.x - px) ** 2 + ((d.y - py) * 0.6) ** 2; if (dd < bd) { bd = dd; best = k; } });
    return best;
  };
  const off = () => { cur = -1; ring.setAttribute("visibility", "hidden"); hideTip(); };
  hit.addEventListener("pointermove", (e) => at(nearest(e), e.clientX, e.clientY));
  hit.addEventListener("pointerdown", (e) => at(nearest(e), e.clientX, e.clientY));
  hit.addEventListener("pointerleave", off); hit.addEventListener("blur", off);
  hit.addEventListener("keydown", (e) => {
    const d = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -1, ArrowDown: 1 }[e.key];
    if (e.key === "Home" || e.key === "End") { e.preventDefault(); at(e.key === "Home" ? 0 : m - 1); return; }
    if (!d) return;
    e.preventDefault(); at((cur < 0 ? (d > 0 ? -1 : m) : cur) + d);
  });
  host.replaceChildren(svg);
}
function cvzTestBlock(S) {
  const T = S.test, mq = /q\s*=\s*([0-9.]+)/.exec((T.prereg && T.prereg.multiple) || ""), st = { q: mq ? Number(mq[1]) : null, qs: mq ? mq[1] : "—" };
  const plot = h("div", { class: "chart cvz-plot" });
  st.hint = h("p", { class: "cvz-note cvz-swipe" }, "左右滑動看全部（只有這張圖會橫向捲動，整頁不會動）。");
  st.hint.hidden = true;
  mount(plot, () => cvzTestChart(plot, S, st));
  const box = h("div", { class: "cvz-testbox" }, plot, st.hint);
  const inst = Object.fromEntries(S.insts.map((x) => [x.id, x]));
  const cells = [...T.cells, ...T.pooled].filter((c) => c.p != null).sort((a, b) => a.p - b.p), c0 = cells[0];
  const side = { hi: "高檔 ≥ 90", lo: "低檔 ≤ 10" };
  const seen = c0 ? `p 最小的一格是 ${c0.inst === "_pool" ? "全部標的合併" : inst[c0.inst].name}・${side[c0.side]}・之後 ${c0.h} 週（${c0.n} 次）：p ${fmtNum(c0.p, 2)}，校正後 q ${fmtNum(c0.q, 2)}`
    + `${st.q != null ? (c0.q > st.q ? `，仍在成立門檻 ${st.qs} 之上` : `，在成立門檻 ${st.qs} 以下`) : ""}；未校正 p ≤ 0.05 的有 ${T.n_raw05} 組，純運氣預期約 ${T.expect05} 組；校正後成立 ${T.n_sig} 組。` : "沒有可檢定的格子。";
  return cvzBlock({ id: "cot-test", plot: box,
    how: `每個圓點是一格比較（${T.n_inst} 個標的 × 高／低檔 × 4／13 週，加合併格，共 ${T.m} 組），由 p 最小排到最大。斜線是 Benjamini–Hochberg 門檻：第 k 小的 p 要落在這條線以下才算成立；細橫線＝未校正的 p = 0.05。如果全是運氣，p 值排開後會大致沿著對角線；真有訊號的格子會掉到最左下角、貼近或低於斜線。`,
    legend: cvzLegend([["dot", "var(--s1)", "單一標的的一格"], ["ring", "var(--ink)", "全部標的合併格"], ...(st.q != null ? [["line", "var(--ink)", `BH 門檻（q = ${st.qs}）`]] : []), ["line", "var(--muted)", "p = 0.05（未校正）"],
      ...(cells.some((c) => c.sig) ? [["dot", "var(--ink)", "校正後成立的格子"]] : [])]),
    notes: [h("p", { class: "cvz-note" }, `另有 ${T.n_small} 格事件數 < 5，沒有檢定，不在圖上。`)],
    seen, table: cotTest(S), tableLabel: "看數字：每一格的延續方向平均、隨機範圍、p" });
}

/* ═══ 4. 平時走向「依環境分組」：6 種環境 × 4 個市場的淨部位中位數 ═══ */
function cvzEnvBlock(S, NT, ulNode, tableNode) {
  const rows = NT.groups.map((g) => { const [a, b] = g.name.split(" × "); return { label: `${g.small ? "樣本少・" : ""}${a}・${g.weeks} 週`, sub: b || "", small: !!g.small, g }; });
  let lo = 0, hi = 0;
  for (const g of NT.groups) for (const m of S.markets) { const v = g.markets[m.id].median; if (fin(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); } }
  const t = linTicks(lo, hi, 4);
  const spec = {
    id: "cot-env", aria: "6 種環境下四大市場淨部位占未平倉比的中位數（只用平時的週）", rows, lo: t.min, hi: t.max, ticks: t.ticks, zero: true, padL: 34, padR: 34, labelW: 214, rowH: 38, rowHn: 34, minPanel: 150,
    tickFmt: cvzPctTick,
    panels: S.markets.map((m) => ({ id: m.id, name: m.name, color: COT_COLOR[m.id] })),
    draw(g, row, c) {
      const v = row.g.markets[c.panel.id].median;
      if (!fin(v)) { g.append(sv("text", { x: c.X(0), y: c.cy + 4, "text-anchor": "middle", class: "cvz-ax" }, "沒有資料")); return; }
      g.append(cvzBar(c.X(0), c.X(v), c.cy - 7, 14, "", c.panel.color, row.small ? 0.5 : null));
      g.append(sv("text", { x: c.X(v) + (v >= 0 ? 5 : -5), y: c.cy + 4, "text-anchor": v >= 0 ? "start" : "end", class: "cvz-val" }, fmtSigned(v, 1, "%")));
    },
    tip(i) {
      const g = rows[i].g;
      return cvzTipHTML(g.name, `${g.weeks} 週${g.small ? "・樣本少" : ""}`, S.markets.map((m) => { const v = g.markets[m.id]; return [COT_COLOR[m.id], m.name, fin(v.median) ? `${fmtSigned(v.median, 1, "%")}（淨多 ${fmtNum(v.long_share, 0)}% 的週）` : "—"]; }));
    },
  };
  const plot = h("div", { class: "chart cvz-plot" });
  mount(plot, () => cvzPanels(plot, spec));
  return cvzBlock({ id: "cot-env", plot,
    how: "每一列是一種環境（聯準會升息／降息／不動 × S&P 500 在 200 日線上或下），每個小圖是一個市場、同一把尺。棒子＝那種環境下（只用平時的週）淨部位占未平倉比的中位數：向右＝多數時間淨做多、向左＝淨做空。淡色、標「樣本少」的列只有幾十週，不要當結論。",
    legend: cvzLegend(S.markets.map((m) => ["line", COT_COLOR[m.id], m.name])),
    seenNodes: h("div", {}, h("p", { class: "cvz-seen" }, h("b", {}, "看到什麼："), "每一組一句（只是描述，沒有做檢定）："), ulNode),
    table: tableNode, tableLabel: "看數字：6 組環境 × 4 個市場的中位數與淨多週數" });
}

/* ═══ 5. 聯準會：對沖基金資產負債表，最新一季各類占總資產（由大到小）═══ */
function cvzFedBlock(S, F, tableNode) {
  const L = F.latest, gi = (id) => F.groups.findIndex((g) => g.id === id);
  const rs = L.rows.slice().sort((a, b) => b.pct - a.pct).map((r) => ({ label: r.name.split("（")[0], sub: "", r, col: HF_STRAT_COL[Math.max(0, gi(r.id))] }));
  const mx = Math.max(...rs.map((x) => x.r.pct)), t = linTicks(0, mx, 4);
  const spec = {
    id: "hf-fed", aria: `聯準會對沖基金資產負債表：${L.q} 各類占總資產`, rows: rs, panels: [{ id: "pct" }], lo: 0, hi: t.max, ticks: t.ticks, labelW: 128, padL: 4, padR: 64, rowH: 26,
    tickFmt: (v) => `${fmtAxis(v)}%`,
    draw(g, row, c) {
      g.append(cvzBar(c.X(0), c.X(row.r.pct), c.cy - 8, 16, "", row.col));
      g.append(sv("text", { x: c.X(row.r.pct) + 6, y: c.cy + 4, class: "cvz-val" }, hfP(row.r.pct)));
    },
    tip(i) { const r = rs[i].r; return cvzTipHTML(r.name, `${L.q}（聯準會）`, [[rs[i].col, "占總資產", hfP(r.pct)], [null, "十億美元", hfN(r.bn, 1)]]); },
  };
  const plot = h("div", { class: "chart cvz-plot" });
  mount(plot, () => cvzPanels(plot, spec));
  const top = rs.slice(0, 3).map((x) => `${x.label} ${hfP(x.r.pct)}`).join("、");
  return cvzBlock({ id: "hf-fed", plot, title: `${L.q} 各類占總資產（由大到小）`,
    how: "每一條是資產負債表上的一類，長度＝占總資產的百分比，八類合計＝總資產（100%）；顏色和上面折線圖的同一類相同。衍生品（不在總資產裡、另列）與淨資產不在這張圖裡，見下方「看數字」。",
    notes: [], seen: `${L.q} 占總資產最多的三類：${top}（合計總資產 ${hfN(L.total_bn, 1)} 十億美元）。`, table: tableNode, tableLabel: `看數字：${L.q} 各項的十億美元與占總資產（含衍生品、淨資產）` });
}

/* ═══ 6／7. 長條並排（策略分群、規模分群）：一列一個群、一格一個指標，每格自己的刻度（單位不同）═══ */
function cvzBarTable(id, aria, rowsIn, metrics, tipFn, labelW) {
  const rows = rowsIn.map((r) => ({ label: r.label, sub: "", r }));
  const panels = metrics.map((m) => {
    const vals = rowsIn.map((r) => m.get(r.src)).filter(fin), t = linTicks(0, Math.max(...vals, 0), 3);
    return { id: m.id, name: m.name, lo: 0, hi: t.max, ticks: t.ticks, tickFmt: m.tick };
  });
  const spec = {
    id, aria, rows, panels, lo: 0, hi: 1, ticks: [0, 1], labelW, padL: 4, padR: 58, rowH: 24, rowHn: 22, minPanel: 190,
    draw(g, row, c) {
      const m = metrics[c.pi], v = m.get(row.r.src);
      if (!fin(v)) { g.append(sv("text", { x: c.X(0) + 4, y: c.cy + 4, class: "cvz-ax" }, "沒有資料")); return; }
      g.append(cvzBar(c.X(0), c.X(v), c.cy - 7, 14, "", row.r.col));
      g.append(sv("text", { x: c.X(v) + 6, y: c.cy + 4, class: "cvz-val" }, m.fmt(v)));
    },
    tip: (i) => tipFn(rows[i].r),
  };
  const plot = h("div", { class: "chart cvz-plot" });
  mount(plot, () => cvzPanels(plot, spec));
  return plot;
}
function cvzStratBlock(S, tableNode) {
  const rowsIn = S.strategies.map((x, i) => ({ label: x.name.split("（")[0], src: x, col: HF_STRAT_COL[i] }));
  const plot = cvzBarTable("hf-strat", `九種策略（${S.latest_q}）：占全體淨資產、槓桿、未設質現金比`, rowsIn, [
    { id: "share", name: "占全體淨資產", get: (x) => x.latest.nav_share, fmt: (v) => hfP(v), tick: (v) => `${fmtAxis(v)}%` },
    { id: "lev", name: "槓桿（總資產加權，倍）", get: (x) => x.latest.lev_gav, fmt: (v) => hfN(v, 2), tick: (v) => fmtAxis(v) },
    { id: "cash", name: "未設質現金比（占總資產）", get: (x) => x.latest.cash_gav, fmt: (v) => hfP(v), tick: (v) => `${fmtAxis(v)}%` }],
  (r) => { const x = r.src, L = x.latest; return cvzTipHTML(`${x.name}（${x.en}）`, `${S.latest_q}・Form PF`, [[r.col, "檔數", hfN(L.count, 0)], [null, "淨資產（十億美元）", hfB(L.nav)], [null, "占全體淨資產", hfP(L.nav_share)],
    [null, "槓桿（總資產加權）", hfN(L.lev_gav, 2)], [null, "槓桿（淨資產加權）", hfN(L.lev_nav, 2)], [null, "現金比（占總資產）", hfP(L.cash_gav)]]); }, 112);
  return cvzBlock({ id: "hf-strat", plot,
    how: "每一列是一種策略（每檔基金只歸一種），三個小圖各比一件事：規模（占全體淨資產）、槓桿（總資產 ÷ 淨資產，總資產加權）、未設質現金比。三個小圖的刻度不同（單位不同），每一格的長度要在自己的格子裡比；顏色和下面折線圖的同一種策略相同。",
    notes: [], seen: S.strat_lead, table: tableNode, tableLabel: `看數字：九種策略的檔數、淨資產、槓桿、現金比（${S.latest_q}）` });
}
function cvzSizeBlock(S, tableNode, noteNodes) {
  const i = S.dates.length - 1, g = (z, k) => (z[k] ? z[k][i] : null);
  const rowsIn = S.sizes.map((z, j) => ({ label: z.name, src: z, col: HF_STRAT_COL[j] }));
  const plot = cvzBarTable("hf-size", `依規模分群（${S.latest_q}）：槓桿、未設質現金比、平均債權人數、前 3 大債權人占借款`, rowsIn, [
    { id: "lev", name: "槓桿（簡單平均，倍）", get: (z) => g(z, "lev"), fmt: (v) => hfN(v, 2), tick: (v) => fmtAxis(v) },
    { id: "cash", name: "未設質現金比", get: (z) => g(z, "cash"), fmt: (v) => hfP(v), tick: (v) => `${fmtAxis(v)}%` },
    { id: "cred", name: "平均債權人數", get: (z) => g(z, "creditors"), fmt: (v) => hfN(v, 0), tick: (v) => fmtAxis(v) },
    { id: "top3", name: "前 3 大債權人占借款", get: (z) => g(z, "top3"), fmt: (v) => hfP(v), tick: (v) => `${fmtAxis(v)}%` }],
  (r) => { const z = r.src; return cvzTipHTML(z.name, `${S.latest_q}・每季依總資產排名`, [[r.col, "槓桿（簡單平均）", hfN(g(z, "lev"), 2)], [null, "未設質現金比（總資產加權）", hfP(g(z, "cash"))],
    [null, "平均債權人數", hfN(g(z, "creditors"), 0)], [null, "前 3 大債權人占借款", hfP(g(z, "top3"))]]); }, 112);
  return cvzBlock({ id: "hf-size", plot,
    how: "每一列是一個規模群（每季依總資產排名），四個小圖各比一件事，刻度各自獨立：槓桿、未設質現金比、平均債權人數、前 3 大債權人占借款。顏色和下面折線圖的同一群相同。",
    notes: noteNodes || [], table: tableNode, tableLabel: `看數字：規模分群的四項數字（${S.latest_q}）`,
    seen: `${S.latest_q} 槓桿（簡單平均）：${S.sizes.map((z) => `${z.name} ${hfN(g(z, "lev"), 2)} 倍`).join("、")}；前 3 大債權人占借款：${S.sizes.map((z) => `${z.name} ${hfP(g(z, "top3"))}`).join("、")}。` });
}

/* ═══ 8. 對沖基金業整體：多、空各占淨資產多少（有多空兩邊的市場）═══ */
/* 「其他」那一列的完整名稱是「其他（含商品，拆不開）」；列標籤不能只剩「其他」（會被當成商品），所以改成「其他（含商品）」 */
const cvzHfName = (m) => (m.id === "other" ? "其他（含商品）" : m.name.split("（")[0]);
function cvzHfOverview(S) {
  const ms = S.markets.filter((m) => m.latest && m.short && m.net && m.id !== "ird" && m.id !== "cash");
  if (!ms.length) return null;
  const rows = ms.map((m) => ({ label: cvzHfName(m), sub: `賭漲減賭跌 ${hfP(m.latest.net)}`, m }));
  const mx = Math.max(...ms.map((m) => Math.max(m.latest.long, m.latest.short))), t = linTicks(0, mx, 4);
  const spec = {
    id: "hf-overview", aria: `${S.latest_q} 對沖基金業整體：${ms.map(cvzHfName).join("、")}每 100 元本金賭漲、賭跌各押多少`, rows, panels: [{ id: "all" }], lo: 0, hi: t.max, ticks: t.ticks, labelW: 118, padL: 4, padR: 96, rowH: 44,
    // 驗收第 2 輪：390 寬時整句放不下會被截成「每 100 元本金押…」，窄版換短句（不靠截斷）
    axTitle: (inner) => (inner >= 200 ? "每 100 元本金押了幾元（%）" : "每 100 元押幾元"),
    tickFmt: (v) => `${fmtAxis(v)}%`,
    draw(g, row, c) {
      const x = row.m.latest;
      g.append(cvzBar(c.X(0), c.X(x.long), c.cy - 16, 13, "cvz-long", HF_COL.long));
      g.append(sv("text", { x: c.X(x.long) + 6, y: c.cy - 5, class: "cvz-val" }, `賭漲 ${hfP(x.long)}`));
      g.append(cvzBar(c.X(0), c.X(x.short), c.cy + 3, 13, "cvz-short", HF_COL.short));
      g.append(sv("text", { x: c.X(x.short) + 6, y: c.cy + 14, class: "cvz-val" }, `賭跌 ${hfP(x.short)}`));
    },
    tip(i) { const m = rows[i].m, x = m.latest; return cvzTipHTML(m.name, `${x.q}（OFR Form PF）・占淨資產`, [[HF_COL.long, "賭漲（漲了會賺）", hfP(x.long)], [HF_COL.short, "賭跌（跌了會賺）", hfP(x.short)], [null, "賭漲減賭跌", hfP(x.net)]]); },
  };
  const plot = h("div", { class: "chart cvz-plot" });
  mount(plot, () => cvzPanels(plot, spec));
  const byL = ms.slice().sort((a, b) => b.latest.long - a.latest.long), byS = ms.slice().sort((a, b) => b.latest.short - a.latest.short);
  const nm = cvzHfName;
  const seen = `${S.latest_q} 多方占淨資產最多的是 ${byL.slice(0, 2).map((m) => `${nm(m)} ${hfP(m.latest.long)}`).join("、")}；空方最多的是 ${byS.slice(0, 2).map((m) => `${nm(m)} ${hfP(m.latest.short)}`).join("、")}。`;
  const skip = S.markets.filter((m) => !ms.includes(m)).map((m) => m.id);
  const why = [skip.includes("ird") ? "利率衍生品（用 10 年期約當名目計，金額極大，另列一行）" : null, skip.includes("cash") ? "現金（只有持有、沒有空方）" : null,
    skip.includes("commodity") ? "商品（這份統計沒有單獨的商品欄）" : null].filter(Boolean);
  const tbl = h("div", { class: "tbl-wrap" }, h("table", { class: "data hf-ov-t" },
    h("thead", {}, h("tr", {}, h("th", {}, `市場（${S.latest_q}）`), h("th", { class: "n" }, "多方占淨資產"), h("th", { class: "n" }, "空方占淨資產"), h("th", { class: "n" }, "淨（多 − 空）"))),
    h("tbody", {}, ms.map((m) => h("tr", {}, h("td", {}, m.name), h("td", { class: "n" }, hfP(m.latest.long)), h("td", { class: "n" }, hfP(m.latest.short)), h("td", { class: "n" }, hfP(m.latest.net)))))));
  return cvzBlock({ id: "hf-overview", plot, title: "一張圖看各市場：每 100 元本金，賭漲、賭跌各押了多少", fold: true,
    how: "每一列是一個市場，兩條長條＝全體合格對沖基金的賭漲（多方曝險）、賭跌（空方曝險），各自除以淨資產合計（＝每 100 元本金押了幾元）。賭漲和賭跌加起來可以遠超過 100%：這是名目曝險不是風險，賭漲和賭跌也常是同一筆交易的兩腳（見下面「進階」裡的資料限制）。",
    legend: cvzLegend([["line", HF_COL.long, "賭漲（漲了會賺）"], ["line", HF_COL.short, "賭跌（跌了會賺）"]]),
    notes: why.length || ms.some((m) => m.id === "other") ? [h("p", { class: "cvz-note" }, (why.length ? `不在這張圖裡：${why.join("、")}；見下面「進階」裡的各列。` : "")
      + (ms.some((m) => m.id === "other") ? "「其他」裡含商品，但官方統計拆不開，所以不能當成商品曝險來看。" : ""))] : [],
    seen, table: tbl, tableLabel: "看數字：各市場的多方、空方、淨" });
}
