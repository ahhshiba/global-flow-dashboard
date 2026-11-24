"use strict";
/* 分頁：熱錢部位（2026-11-21，gfd/cot.py）
   CFTC 持倉報告 2006 起的週資料：(a) 四大市場合成線（事件、危機段、聯準會循環疊在上面）；(b) 標的熱度表；(c) 危機段撤退表；
   (d) 事前登記的檢定結果；(e) 常駐限制。資料＝GFD.cot（延後載入鍵 cot；公開版 docs/data/cot.json）。純 SVG，沒有圖表函式庫。 */

const COT_COLOR = { fx: "var(--s1)", bond: "var(--s3)", equity: "var(--s2)", commodity: "var(--s4)" };
const COT_RANGES = [["all", "全期"], ["10", "10 年"], ["5", "5 年"]];
const COT_MODES = [["z", "合成 z 分數"], ["pos", "淨部位占未平倉比"]];
const cotDay = (iso) => Date.parse(iso.length === 7 ? iso + "-01T00:00:00Z" : iso + "T00:00:00Z") / 86400000;
const cotMonthEnd = (m) => { const [y, mo] = m.split("-").map(Number); return Date.UTC(y, mo, 0) / 86400000; };
const cotSide = { hi: "高檔 ≥90", lo: "低檔 ≤10" };

function cotChart(host, S, mode, years, info) {
  const W8 = S.weekly, dates = W8.dates, n = dates.length;
  const xs = dates.map(cotDay);
  const last = xs[n - 1];
  let i0 = 0;
  if (years !== "all") { const from = last - Number(years) * 365.25; i0 = Math.max(0, xs.findIndex((x) => x >= from)); }
  const src = mode === "z" ? W8.comp : W8.pos;
  const lines = S.markets.map((m) => ({ id: m.id, name: m.name, values: src[m.id], color: COT_COLOR[m.id] }));
  let lo = Infinity, hi = -Infinity;
  for (const l of lines) for (let i = i0; i < n; i++) { const v = l.values[i]; if (fin(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); } }
  if (!isFinite(lo)) { lo = -1; hi = 1; }
  lo = Math.min(lo, 0); hi = Math.max(hi, 0);
  const t = linTicks(lo, hi, 5);
  const W = Math.max(300, host.clientWidth || 640), narrow = W < 560;
  const LANE = 12, mt = 2 * LANE + 10, PH = narrow ? 220 : 300, mb = 26;
  const ml = Math.max(...t.ticks.map((v) => fmtAxis(v).length)) * 6.9 + 14, mr = 10, pw = W - ml - mr;
  const H = mt + PH + 14 + mb;
  const X = (x) => ml + ((x - xs[i0]) / ((last - xs[i0]) || 1)) * pw;
  const Y = (v) => mt + (1 - (v - t.min) / ((t.max - t.min) || 1)) * PH;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", class: "cot-chart",
    "aria-label": `四大市場熱錢合成（${mode === "z" ? "z 分數" : "淨部位占未平倉比"}）：${dates[i0]}～${dates[n - 1]}` });
  // 危機段（灰底）
  for (const c of S.crisis || []) {
    const a = Math.max(X(cotDay(c.pre_rep)), ml), b = Math.min(X(cotDay(c.trough_rep)), ml + pw);
    if (b <= ml || a >= ml + pw) continue;
    svg.append(sv("rect", { x: a, y: mt, width: Math.max(1.5, b - a), height: PH, class: "cot-crisis" }));
  }
  // 聯準會循環（圖底下一條色帶）
  const fy = mt + PH + 4;
  for (const f of S.fed || []) {
    const a = Math.max(X(cotDay(f.start)), ml), b = Math.min(X(cotMonthEnd(f.end)), ml + pw);
    if (b <= ml || a >= ml + pw) continue;
    svg.append(sv("rect", { x: a, y: fy, width: Math.max(2, b - a), height: 7, class: `cot-fed cot-fed-${f.dir}` },));
  }
  for (const v of t.ticks) {
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(v), y2: Y(v), style: `stroke:${v === 0 ? "var(--line-strong)" : "var(--grid)"};stroke-width:1` }));
    svg.append(sv("text", { x: ml - 8, y: Y(v) + 3.5, "text-anchor": "end" }, fmtAxis(v)));
  }
  for (const l of lines) {
    let d = "", pen = false;
    for (let i = i0; i < n; i++) {
      const v = l.values[i];
      if (!fin(v)) { pen = false; continue; }
      d += `${pen ? "L" : "M"}${X(xs[i]).toFixed(1)},${Y(v).toFixed(1)}`; pen = true;
    }
    if (d) svg.append(sv("path", { d, style: `fill:none;stroke:${l.color};stroke-width:1.6;stroke-linejoin:round` }));
  }
  // x 軸
  const span = (last - xs[i0]) / 365.25, step = narrow ? (span > 12 ? 4 : span > 6 ? 2 : 1) : (span > 12 ? 2 : 1);
  for (let y = Number(dates[i0].slice(0, 4)) + 1; y <= Number(dates[n - 1].slice(0, 4)); y++) {
    if (y % step) continue;
    const x = X(cotDay(`${y}-01-01`));
    if (x < ml || x > ml + pw) continue;
    svg.append(sv("text", { x, y: H - 8, "text-anchor": "middle" }, String(y)));
  }
  // 標記列：事件庫、危機段名稱
  const lab = (j, txt) => svg.append(sv("text", { x: ml - 8, y: 4 + j * LANE + LANE / 2 + 3.5, "text-anchor": "end", class: "cot-lane" }, txt));
  lab(0, "事件"); lab(1, "危機");
  const marks = [];
  for (const e of S.events || []) marks.push({ lane: 0, date: e.date, name: e.name, note: e.cat });
  for (const c of S.crisis || []) marks.push({ lane: 1, date: c.pre_rep, name: c.name, note: `段前 4 週 ${c.pre_rep} → 低點 ${c.trough_rep}`, crisis: c });
  const cross = sv("line", { y1: mt, y2: mt + PH, style: "stroke:var(--ink-2);stroke-width:1;opacity:.45", visibility: "hidden" });
  const hit = sv("rect", { x: ml, y: mt, width: pw, height: PH, class: "hit", tabindex: 0, "aria-label": "合成線：左右方向鍵逐週查看" });
  svg.append(cross, hit);
  for (const m of marks) {
    const x = X(cotDay(m.date));
    if (x < ml - 1 || x > ml + pw + 1) continue;
    const y = 4 + m.lane * LANE + LANE / 2;
    const g = sv("g", { class: "cot-mark", tabindex: 0, role: "button", "aria-label": `${m.date} ${m.name}` });
    g.append(sv("rect", { x: x - 6, y: y - 6, width: 12, height: 12, style: "fill:transparent" }));
    g.append(m.lane ? sv("rect", { x: x - 3.5, y: y - 3.5, width: 7, height: 7, style: "fill:var(--ink-2)" })
      : sv("circle", { cx: x, cy: y, r: 3.2, style: "fill:var(--accent)" }));
    const pick = () => showInfo(m);
    g.addEventListener("click", pick);
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
    svg.append(g);
  }
  const unit = mode === "z" ? "" : " 個百分點";
  const valHTML = (i) => lines.map((l) => tipRow(l.color, l.name, fin(l.values[i]) ? fmtSigned(l.values[i], mode === "z" ? 2 : 1) + unit : "—")).join("");
  function idxOf(day) { let a = 0, b = n - 1; while (b - a > 1) { const m = (a + b) >> 1; if (xs[m] < day) a = m; else b = m; } return Math.abs(xs[a] - day) <= Math.abs(xs[b] - day) ? a : b; }
  function showInfo(m) {
    const i = idxOf(cotDay(m.date));
    const kids = [h("div", { class: "tw-info-h" }, m.date, h("span", { class: "sub" }, m.lane ? "危機段" : "事件庫")),
      h("div", { class: "tw-info-m" }, h("b", {}, m.name), m.note ? h("span", { class: "tag" }, m.note) : null)];
    if (m.crisis && m.crisis.text) kids.push(h("p", {}, m.crisis.text));
    kids.push(h("div", { class: "tw-info-v", html: `<div class="sub">${esc(dates[i])} 那週</div>` + valHTML(i) }));
    info.replaceChildren(...kids);
  }
  let cur = null;
  function at(i) {
    i = Math.max(i0, Math.min(n - 1, i)); cur = i;
    const x = X(xs[i]);
    cross.setAttribute("x1", x); cross.setAttribute("x2", x); cross.setAttribute("visibility", "visible");
    return { x, html: `<div class="tip-h">${esc(dates[i])}</div>${valHTML(i)}` };
  }
  const nearest = (cx) => {
    const b = svg.getBoundingClientRect(), px = (cx - b.left) * (W / b.width);
    return idxOf(xs[i0] + ((px - ml) / pw) * (last - xs[i0]));
  };
  hit.addEventListener("pointermove", (e) => { const r = at(nearest(e.clientX)); showTip(r.html, e.clientX, e.clientY); });
  hit.addEventListener("pointerleave", () => { cross.setAttribute("visibility", "hidden"); hideTip(); });
  hit.addEventListener("blur", () => { cross.setAttribute("visibility", "hidden"); hideTip(); });
  hit.addEventListener("keydown", (e) => {
    const k = { ArrowLeft: -1, ArrowRight: 1, PageUp: -13, PageDown: 13, Home: -1e9, End: 1e9 };
    if (!(e.key in k)) return;
    e.preventDefault();
    const r = at((cur ?? n - 1) + k[e.key]);
    const b = svg.getBoundingClientRect();
    showTip(r.html, b.left + r.x * (b.width / W), b.top + mt + 24);
  });
  host.replaceChildren(svg);
}

function cotLegend(S) {
  return h("div", { class: "cot-legend" },
    ...S.markets.map((m) => h("span", {}, h("i", { style: `background:${COT_COLOR[m.id]}` }), m.name, h("span", { class: "sub" }, `：${m.dir}`))),
    h("span", {}, h("i", { class: "cot-sw-crisis" }), "危機段（段前 4 週 → 低點）"),
    h("span", {}, h("i", { class: "cot-sw-up" }), "聯準會升息循環"),
    h("span", {}, h("i", { class: "cot-sw-down" }), "降息循環"));
}

function cotPctBar(p) {
  if (!fin(p)) return h("span", { class: "muted" }, "—");
  const cls = p >= 90 ? "cot-hot" : p <= 10 ? "cot-cold" : "";
  return h("span", { class: `cot-pct ${cls}` }, h("span", { class: "cot-bar", "aria-hidden": "true" }, h("i", { style: `left:${p}%` })), h("b", {}, fmtNum(p, 0)));
}

function cotHeat(S) {
  const inst = Object.fromEntries(S.insts.map((x) => [x.id, x]));
  const rows = [];
  for (const m of S.markets) {
    rows.push(h("tr", { class: "cot-grp" }, h("th", { colspan: 5, scope: "colgroup" }, m.name, h("span", { class: "sub" }, `　${m.dir}`))));
    for (const x of S.now.filter((r) => r.m === m.id)) {
      rows.push(h("tr", {},
        h("td", {}, inst[x.id].name, h("span", { class: "sub" }, `${inst[x.id].who}・${x.date}`)),
        h("td", { class: "n" }, fmtSigned(x.npct, 1, "%"), h("span", { class: "sub" }, `${fmtSigned(x.net, 0)} 口`)),
        h("td", { class: "n" }, cotPctBar(x.pct)),
        h("td", { class: "n" }, fin(x.chg13) ? fmtSigned(x.chg13, 1) : "—"),
        h("td", { class: "n" }, fin(x.am) ? fmtSigned(x.am, 1, "%") : h("span", { class: "muted" }, "—"))));
    }
  }
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data cot-heat" },
    h("thead", {}, h("tr", {}, h("th", {}, "標的"), h("th", { class: "n" }, "淨部位", h("span", { class: "sub" }, "占未平倉")),
      h("th", { class: "n" }, "3 年百分位"), h("th", { class: "n" }, "近 13 週", h("span", { class: "sub" }, "個百分點")),
      h("th", { class: "n" }, "資產管理", h("span", { class: "sub" }, "占未平倉")))),
    h("tbody", {}, rows)));
}

function cotCrisis(S) {
  const body = (S.crisis || []).flatMap((c) => [h("tr", { class: "cot-cr-main" },
    h("td", {}, c.name, h("span", { class: "sub" }, `${c.pre_rep} → ${c.trough_rep}（${c.weeks} 週）・S&P 500 −${c.dd}%`)),
    ...S.markets.map((m) => {
      const v = c.markets[m.id];
      return h("td", { class: "n" }, fin(v.d_pos) ? h("span", { class: dirClass(v.d_pos) }, fmtSigned(v.d_pos, 1)) : "—",
        fin(v.d_z) ? h("span", { class: "sub" }, `z ${fmtSigned(v.d_z, 2)}`) : null);
    })),
  h("tr", { class: "cot-cr-text" }, h("td", { colspan: 5 }, ...emNums(c.text)))]);
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data cot-crisis-t" },
    h("thead", {}, h("tr", {}, h("th", {}, "危機段", h("span", { class: "sub" }, "段前 4 週 → 段內低點")),
      ...S.markets.map((m) => h("th", { class: "n" }, m.name)))),
    h("tbody", {}, body)));
}

function cotCrisisDetail(S) {
  const inst = S.insts;
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data cot-crisis-d" },
    h("thead", {}, h("tr", {}, h("th", {}, "標的"), ...(S.crisis || []).map((c) => h("th", { class: "n" }, c.name.replace(/^(\d{4}(?:–\d{2})?) /, "$1\n"))))),
    h("tbody", {}, inst.map((x) => h("tr", {}, h("td", {}, x.name),
      ...(S.crisis || []).map((c) => { const v = c.insts[x.id]; return h("td", { class: "n" }, v ? h("span", { class: dirClass(v.d) }, fmtSigned(v.d, 1)) : "—"); }))))));
}

/* 危機段折線圖（2026-11-25，規格 F）：段開始前 12 週 → 低點後 12 週。主圖＝四大市場（淨部位占未平倉比或 3 年 z，與上方合成線同口徑）；
   副圖＝S&P 500 週五收盤相對段前 4 週的累積報酬。三條直線：段前 4 週（起算點）、段開始、低點。 */
const COT_CR_MODES = [["pos", "淨部位占未平倉比"], ["z", "3 年 z 分數"]];
function cotSegChart(host, S, c, mode) {
  const W8 = S.weekly, dates = W8.dates;
  const ia = dates.indexOf(c.win[0]), ib = dates.indexOf(c.win[1]);
  if (ia < 0 || ib < ia) { host.replaceChildren(h("p", { class: "muted" }, "這段的週資料對不上。")); return; }
  const n = ib - ia + 1, idx = (d) => dates.indexOf(d) - ia;
  const src = mode === "z" ? W8.comp : W8.pos;
  const lines = S.markets.map((m) => ({ id: m.id, name: m.name, color: COT_COLOR[m.id], values: src[m.id].slice(ia, ib + 1) }));
  const spx = c.spx || [];
  let lo = Infinity, hi = -Infinity;
  for (const l of lines) for (const v of l.values) if (fin(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
  const empty = !isFinite(lo);
  if (empty) { lo = -1; hi = 1; }
  lo = Math.min(lo, 0); hi = Math.max(hi, 0);
  const t = linTicks(lo, hi, 4);
  let slo = 0, shi = 0;
  for (const v of spx) if (fin(v)) { slo = Math.min(slo, v); shi = Math.max(shi, v); }
  const st = linTicks(slo, shi, 2);
  const W = Math.max(280, host.clientWidth || 560), narrow = W < 520;
  const LANE = 13, mt = 3 * LANE + 6, PH = narrow ? 170 : 210, GAP = 22, SH = narrow ? 64 : 80, mb = 22;
  const ml = Math.max(...[...t.ticks, ...st.ticks].map((v) => fmtAxis(v).length + 1)) * 6.9 + 12, mr = 10, pw = W - ml - mr;
  const sy0 = mt + PH + GAP, H = sy0 + SH + mb;
  const X = (i) => ml + (i / ((n - 1) || 1)) * pw;
  const Y = (v) => mt + (1 - (v - t.min) / ((t.max - t.min) || 1)) * PH;
  const SY = (v) => sy0 + (1 - (v - st.min) / ((st.max - st.min) || 1)) * SH;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", class: "cot-seg-chart",
    "aria-label": `${c.name}：${c.win[0]}～${c.win[1]} 四大市場${mode === "z" ? " 3 年 z 分數" : "淨部位占未平倉比"}與 S&P 500 累積報酬` });
  // 段前 4 週 → 低點的灰底（與上方合成線一致）
  svg.append(sv("rect", { x: X(idx(c.pre_rep)), y: mt, width: Math.max(1.5, X(idx(c.trough_rep)) - X(idx(c.pre_rep))), height: PH, class: "cot-crisis" }));
  for (const v of t.ticks) {
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(v), y2: Y(v), style: `stroke:${v === 0 ? "var(--line-strong)" : "var(--grid)"};stroke-width:1` }));
    svg.append(sv("text", { x: ml - 6, y: Y(v) + 3.5, "text-anchor": "end" }, fmtAxis(v)));
  }
  for (const v of st.ticks) {
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: SY(v), y2: SY(v), style: `stroke:${v === 0 ? "var(--line-strong)" : "var(--grid)"};stroke-width:1` }));
    svg.append(sv("text", { x: ml - 6, y: SY(v) + 3.5, "text-anchor": "end" }, fmtAxis(v) + "%"));
  }
  svg.append(sv("text", { x: ml + 2, y: sy0 - 6, class: "cot-sublab" }, "S&P 500 週五收盤，相對段前 4 週（%）"));
  if (empty) svg.append(sv("text", { x: ml + pw / 2, y: mt + PH / 2, "text-anchor": "middle", class: "cot-sublab" },
    mode === "z" ? "這段沒有 z（3 年歷史還不夠）" : "這段沒有部位資料"));
  for (const l of lines) {
    let d = "", pen = false;
    l.values.forEach((v, i) => { if (!fin(v)) { pen = false; return; } d += `${pen ? "L" : "M"}${X(i).toFixed(1)},${Y(v).toFixed(1)}`; pen = true; });
    if (d) svg.append(sv("path", { d, class: "cot-seg-line", style: `fill:none;stroke:${l.color};stroke-width:1.8;stroke-linejoin:round` }));
  }
  {
    let d = "", pen = false;
    spx.forEach((v, i) => { if (!fin(v)) { pen = false; return; } d += `${pen ? "L" : "M"}${X(i).toFixed(1)},${SY(v).toFixed(1)}`; pen = true; });
    if (d) svg.append(sv("path", { d, class: "cot-seg-spx", style: "fill:none;stroke:var(--ink-2);stroke-width:1.6;stroke-linejoin:round" }));
    if (c.spx_min && fin(c.spx_min.v)) {
      const mx = X(idx(c.spx_min.date)), my = SY(c.spx_min.v);
      svg.append(sv("circle", { cx: mx, cy: my, r: 3.2, style: "fill:var(--ink)" }));
      const right = mx > ml + pw * 0.6;
      svg.append(sv("text", { x: right ? mx - 6 : mx + 6, y: Math.min(my + 4, sy0 + SH + 2), "text-anchor": right ? "end" : "start", class: "cot-minlab" },
        `最低 ${fmtSigned(c.spx_min.v, 1)}%`));
    }
  }
  // 三條直線＋標籤（各佔一列：段前 4 週和段開始只差 4 週、2018 那段段開始和低點只差 1 週，同一列會疊在一起）
  const vls = [[c.pre_rep, "起算（段前 4 週）", "cot-vl-pre", 0, "end"], [c.start_rep, "段開始", "cot-vl-start", 1, "start"], [c.trough_rep, "低點", "cot-vl-trough", 2, "start"]];
  for (const [d, label, cls, lane, anc] of vls) {
    if (!d || idx(d) < 0) continue;
    const x = X(idx(d));
    svg.append(sv("line", { x1: x, x2: x, y1: 4 + lane * LANE, y2: sy0 + SH, class: `cot-vl ${cls}` }));
    let a = anc, tx = anc === "end" ? x - 4 : x + 4;
    if (a === "start" && tx > ml + pw - label.length * 11) { a = "end"; tx = x - 4; }
    if (a === "end" && tx < label.length * 11) { a = "start"; tx = x + 4; }
    svg.append(sv("text", { x: tx, y: 4 + lane * LANE + LANE / 2 + 3, "text-anchor": a, class: "cot-vlab" }, label));
  }
  // x 軸：月份刻度，間距至少 64px
  const months = [];
  for (let i = 0; i < n; i++) { const m = dates[ia + i].slice(0, 7); if (!months.length || months[months.length - 1][1] !== m) months.push([i, m]); }
  const per = pw / Math.max(1, months.length), step = [1, 2, 3, 6, 12].find((s) => per * s >= 64) || 12;
  for (const [i, m] of months.slice(1)) {
    const mo = Number(m.slice(5, 7));
    if ((mo - 1) % step) continue;
    svg.append(sv("text", { x: X(i), y: H - 6, "text-anchor": "middle" }, mo === 1 || step >= 12 ? m.slice(0, 4) : m.slice(2).replace("-", "/")));
  }
  const cross = sv("line", { y1: mt, y2: sy0 + SH, style: "stroke:var(--ink-2);stroke-width:1;opacity:.5", visibility: "hidden" });
  const hit = sv("rect", { x: ml, y: mt, width: pw, height: sy0 + SH - mt, class: "hit", tabindex: 0, "aria-label": `${c.name}：左右方向鍵逐週查看` });
  svg.append(cross, hit);
  const unit = mode === "z" ? "" : " 個百分點";
  const tipHTML = (i) => `<div class="tip-h">${esc(dates[ia + i])} 那週</div>`
    + lines.map((l) => tipRow(l.color, l.name, fin(l.values[i]) ? fmtSigned(l.values[i], mode === "z" ? 2 : 1) + unit : "—")).join("")
    + tipRow("var(--ink-2)", "S&P 500（相對段前 4 週）", fin(spx[i]) ? fmtSigned(spx[i], 1) + "%" : "—");
  let cur = null;
  const at = (i) => { i = Math.max(0, Math.min(n - 1, i)); cur = i; const x = X(i);
    cross.setAttribute("x1", x); cross.setAttribute("x2", x); cross.setAttribute("visibility", "visible"); return { x, html: tipHTML(i) }; };
  const nearest = (cx) => { const b = svg.getBoundingClientRect(), px = (cx - b.left) * (W / b.width); return Math.round(((px - ml) / pw) * (n - 1)); };
  hit.addEventListener("pointermove", (e) => { const r = at(nearest(e.clientX)); showTip(r.html, e.clientX, e.clientY); });
  hit.addEventListener("pointerdown", (e) => { const r = at(nearest(e.clientX)); showTip(r.html, e.clientX, e.clientY); });
  const off = () => { cross.setAttribute("visibility", "hidden"); hideTip(); };
  hit.addEventListener("pointerleave", off);
  hit.addEventListener("blur", off);
  hit.addEventListener("keydown", (e) => {
    const k = { ArrowLeft: -1, ArrowRight: 1, Home: -1e9, End: 1e9 };
    if (!(e.key in k)) return;
    e.preventDefault();
    const r = at((cur ?? idx(c.trough_rep)) + k[e.key]);
    const b = svg.getBoundingClientRect();
    showTip(r.html, b.left + r.x * (b.width / W), b.top + mt + 24);
  });
  host.replaceChildren(svg);
}

function cotSegLegend(S) {
  return h("div", { class: "cot-legend" },
    ...S.markets.map((m) => h("span", {}, h("i", { style: `background:${COT_COLOR[m.id]}` }), m.name)),
    h("span", {}, h("i", { style: "background:var(--ink-2)" }), "S&P 500（副圖）"),
    h("span", {}, h("i", { class: "cot-sw-vl cot-sw-pre" }), "起算（段前 4 週）"),
    h("span", {}, h("i", { class: "cot-sw-vl cot-sw-start" }), "段開始"),
    h("span", {}, h("i", { class: "cot-sw-vl cot-sw-trough" }), "低點"));
}

/* 跨危機總結：常駐文字＋點狀圖（每個市場一列，每點＝一段的「段前 4 週 → 低點」變化，直線＝中位數） */
function cotCrSumChart(host, S) {
  const CS = S.crisis_summary, name = Object.fromEntries((S.crisis || []).map((c) => [c.id, c.name]));
  let lo = 0, hi = 0;
  for (const m of S.markets) for (const x of CS.markets[m.id].vals) { lo = Math.min(lo, x.v); hi = Math.max(hi, x.v); }
  const t = linTicks(lo, hi, 5);
  const W = Math.max(280, host.clientWidth || 560), RH = 30, mt = 6, ml = 44, mr = 12, pw = W - ml - mr, H = mt + RH * S.markets.length + 26;
  const X = (v) => ml + ((v - t.min) / ((t.max - t.min) || 1)) * pw;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", class: "cot-sum-chart",
    "aria-label": `${CS.n} 段危機的段前 4 週到低點變化，四大市場點狀圖` });
  for (const v of t.ticks) {
    svg.append(sv("line", { x1: X(v), x2: X(v), y1: mt, y2: mt + RH * S.markets.length, style: `stroke:${v === 0 ? "var(--line-strong)" : "var(--grid)"};stroke-width:1` }));
    svg.append(sv("text", { x: X(v), y: H - 8, "text-anchor": "middle" }, fmtAxis(v)));
  }
  S.markets.forEach((m, k) => {
    const y = mt + RH * k + RH / 2, x0 = CS.markets[m.id];
    svg.append(sv("text", { x: ml - 8, y: y + 4, "text-anchor": "end", class: "cot-sumlab" }, m.name));
    if (fin(x0.median)) svg.append(sv("line", { x1: X(x0.median), x2: X(x0.median), y1: y - 10, y2: y + 10, style: "stroke:var(--ink);stroke-width:2" }));
    for (const x of x0.vals) {
      const g = sv("circle", { cx: X(x.v), cy: y, r: 4.5, class: "cot-dot", tabindex: 0, style: `fill:${COT_COLOR[m.id]};stroke:var(--surface);stroke-width:1` });
      const html = `<div class="tip-h">${esc(name[x.id] || x.id)}</div>` + tipRow(COT_COLOR[m.id], m.name, fmtSigned(x.v, 1) + " 個百分點");
      g.addEventListener("pointerenter", (e) => showTip(html, e.clientX, e.clientY));
      g.addEventListener("pointerleave", hideTip);
      g.addEventListener("focus", () => { const b = g.getBoundingClientRect(); showTip(html, b.left, b.top); });
      g.addEventListener("blur", hideTip);
      svg.append(g);
    }
  });
  host.replaceChildren(svg);
}

function cotCrSummary(S) {
  const CS = S.crisis_summary;
  if (!CS || !CS.n) return null;
  const plot = h("div", { class: "chart cot-sum-plot" });
  const el = h("div", { class: "cot-cr-sum" },
    h("h4", {}, `跨危機總結（${CS.n} 段）`),
    h("ul", { class: "cot-sum-text" }, CS.text.map((x) => h("li", {}, ...emNums(x)))),
    h("p", { class: "sub" }, "點狀圖：每一點＝一段危機「段前 4 週 → 低點」的變化（個百分點），粗直線＝中位數；滑過點看是哪一段。"), plot);
  mount(plot, () => cotCrSumChart(plot, S));
  return el;
}

function cotCrSegs(S) {
  let mode = store.get("cot:crmode", "pos");
  if (!COT_CR_MODES.some(([k]) => k === mode)) mode = "pos";
  const plots = [];
  const chips = h("div", { class: "chips cot-cr-chips", role: "group", "aria-label": "危機段折線圖顯示" });
  const drawChips = () => chips.replaceChildren(...COT_CR_MODES.map(([k, label]) => h("button", { class: "chip", type: "button", "aria-pressed": String(k === mode),
    onclick: () => { mode = k; store.set("cot:crmode", k); drawChips(); plots.forEach((p) => p._render && p._render()); } }, label)));
  drawChips();
  const grid = h("div", { class: "cot-segs" });
  for (const c of S.crisis || []) {
    if (!c.win) continue;
    const plot = h("div", { class: "chart cot-seg-plot" });
    plots.push(plot);
    grid.append(h("section", { class: "cot-seg", "aria-label": c.name },
      h("h4", {}, c.name, h("span", { class: "sub" }, `${c.win[0]} ～ ${c.win[1]}・S&P 500 最大跌幅 −${fmtNum(c.dd, 1)}%`)),
      plot,
      h("ol", { class: "cot-story" }, (c.story || []).map((x) => h("li", {}, ...emNums(x))))));
    mount(plot, () => cotSegChart(plot, S, c, mode));
  }
  return h("div", { class: "cot-cr-segs" },
    h("div", { class: "cot-cr-head" }, h("h4", {}, "每一段的折線圖與詳細敘述"), chips),
    h("p", { class: "sub" }, "x 軸＝段開始前 12 週 → 低點後 12 週（週資料）；灰底＝段前 4 週 → 低點（上表比的那段）。敘述全部由固定規則從資料產生："
      + `「最先轉向」＝${S.crisis_summary ? S.crisis_summary.turn_def : ""}（從段前 4 週之後找到低點）。`),
    cotSegLegend(S), grid);
}

function cotVerdictPill(c) {
  if (c.verdict === "延續") return h("span", { class: "pill pill-neutral" }, "延續");
  if (c.verdict === "反轉") return h("span", { class: "pill pill-neutral" }, "反轉");
  if (c.verdict === "樣本太少") return h("span", { class: "muted" }, "樣本太少");
  return h("span", { class: "pill pill-meh" }, "看不出來");
}

function cotCell(c) {
  if (!c) return h("td", { class: "n" }, h("span", { class: "muted" }, "—"));
  if (c.p == null) return h("td", { class: "n" }, h("span", { class: "muted" }, `${c.n} 次・樣本太少`));
  const u = c.unit === "bp" ? " bp" : c.unit === "σ" ? "σ" : "%";
  return h("td", { class: "n" },
    h("div", {}, fmtSigned(c.mean, 2, u), " ", cotVerdictPill(c)),
    h("span", { class: "sub" }, `${c.n} 次・延續 ${fmtNum(c.hit, 0)}%`),
    h("span", { class: "sub" }, `隨機 ${fmtSigned(c.null_lo, 2)}～${fmtSigned(c.null_hi, 2)}・p ${fmtNum(c.p, 2)}`));
}

function cotTest(S) {
  const T = S.test;
  const key = (c) => `${c.inst}|${c.side}|${c.h}`;
  const M = Object.fromEntries([...T.cells, ...T.pooled].map((c) => [key(c), c]));
  const inst = Object.fromEntries(S.insts.map((x) => [x.id, x]));
  const ids = ["_pool", ...S.insts.filter((x) => T.cells.some((c) => c.inst === x.id)).map((x) => x.id)];
  const rows = ids.flatMap((id) => ["hi", "lo"].map((side, k) => h("tr", { class: k ? "cot-t-lo" : "cot-t-hi" },
    k ? null : h("td", { rowspan: 2 }, id === "_pool" ? "全部標的合併" : inst[id].name,
      h("span", { class: "sub" }, id === "_pool" ? "每筆先除以該標的報酬標準差" : (inst[id].px || ""))),
    h("td", {}, cotSide[side]),
    cotCell(M[`${id}|${side}|4`]), cotCell(M[`${id}|${side}|13`]))));
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data cot-test" },
    h("thead", {}, h("tr", {}, h("th", {}, "標的", h("span", { class: "sub" }, "檢定用價格")), h("th", {}, "極端"),
      h("th", { class: "n" }, "之後 4 週", h("span", { class: "sub" }, "延續方向平均")), h("th", { class: "n" }, "之後 13 週", h("span", { class: "sub" }, "延續方向平均")))),
    h("tbody", {}, rows)));
}

TABS.cot = lazyTab("cot", (root) => {
  const S = GFD.cot;
  if (!S || !S.weekly || !S.weekly.dates || !S.weekly.dates.length) {
    root.replaceChildren(tabHead("熱錢部位：四大市場的投機資金"),
      h("p", { class: "empty" }, "熱錢部位還沒有資料（先執行 python3 -m gfd.cot --backfill，再 python3 gfd.py analyze）。"));
    return;
  }
  const T = S.test;
  const inst = Object.fromEntries(S.insts.map((x) => [x.id, x]));
  const ranked = S.now.filter((x) => fin(x.pct)).slice().sort((a, b) => b.pct - a.pct);
  const top = ranked.slice(0, 3), bot = ranked.slice(-3).reverse();
  const lead = `最新一週（部位日 ${S.data_until}）最擁擠：${top.map((x) => `${inst[x.id].name} ${fmtNum(x.pct, 0)}`).join("、")}；`
    + `最冷門：${bot.map((x) => `${inst[x.id].name} ${fmtNum(x.pct, 0)}`).join("、")}（3 年百分位）。`;
  root.replaceChildren(tabHead("熱錢部位：四大市場的投機資金",
    `CFTC 持倉報告（Commitments of Traders）${S.first} 起每週二的部位：外匯、債券、股價指數期貨看 Leveraged Funds（對沖基金／CTA），商品看 Managed Money（管理資金）。`
    + "百分位＝這週的淨部位占未平倉比在過去 3 年（只用當時以前的資料）排第幾；合成＝市場內各標的 3 年 z 分數的平均。", false, null, lead));
  const g = h("div", { class: "grid" });
  root.append(g);
  // 常駐：限制＋檢定結論（不收進點開）
  g.append(h("div", { class: "span-12 cot-limits ces-warn" },
    h("b", {}, "先看限制："), h("ul", {}, S.limits.map((t) => h("li", {}, t))),
    h("p", { class: "cot-verdict" }, h("b", {}, "檢定結論："), ...emNums(T.verdict))));

  // (a) 合成線
  const c1 = card({ title: "四大市場熱錢合成線", span: 12,
    sub: "每條線＝一個市場內各標的的平均；z 分數 0＝和自己過去 3 年平均一樣，+1＝比平常多做多一個標準差。灰底＝危機段（段前 4 週到段內低點），底下色帶＝聯準會升／降息循環，點上排標記看說明。",
    note: `z 分數要有 3 年歷史才算，所以 ${S.z_first} 才開始；「淨部位占未平倉比」2006 起就有，但各標的加入的時間不同（Ultra Bond 2010 起），平均的組成會變。` });
  let mode = store.get("cot:mode", "z"), yrs = store.get("cot:range", "all");
  if (!COT_MODES.some(([k]) => k === mode)) mode = "z";
  if (!COT_RANGES.some(([k]) => k === yrs)) yrs = "all";
  const chips = h("div", { class: "chips", role: "group", "aria-label": "顯示" });
  const plot = h("div", { class: "chart cot-plot" });
  const info = h("div", { class: "tw-info", role: "status", "aria-live": "polite" }, h("p", { class: "muted" }, "點上面的標記看事件或危機段當週四大市場的數字。"));
  const drawChips = () => chips.replaceChildren(
    ...COT_MODES.map(([k, label]) => h("button", { class: "chip", type: "button", "aria-pressed": String(k === mode),
      onclick: () => { mode = k; store.set("cot:mode", k); drawChips(); plot._render(); } }, label)),
    h("span", { class: "lab" }, "期間"),
    ...COT_RANGES.map(([k, label]) => h("button", { class: "chip", type: "button", "aria-pressed": String(k === yrs),
      onclick: () => { yrs = k; store.set("cot:range", k); drawChips(); plot._render(); } }, label)));
  drawChips();
  c1.body.append(chips, plot, cotLegend(S), info);
  g.append(c1.el);
  mount(plot, () => cotChart(plot, S, mode, yrs, info));

  // (b) 標的熱度表
  const c2 = card({ title: "標的熱度：現在熱錢在哪裡", span: 12,
    sub: "淨部位＝多單 − 空單（不含價差部位）；3 年百分位 ≥ 90 加實線框（擁擠做多）、≤ 10 加虛線框（擁擠做空）。資產管理（Asset Manager）只有金融期貨有。" });
  c2.body.append(h("p", { class: "ces-warn cot-warn" }, ...emNums(T.n_sig === 0
    ? "擁擠不代表接下來會反轉或延續，歷史上看不出來（見下方檢定）。" : T.verdict)), cotHeat(S),
  h("p", { class: "note" }, "會議看法對照（只引用檢定，不是建議）：", ...emNums(S.meeting)));
  g.append(c2.el);

  // (c) 危機段撤退表
  const c3 = card({ title: "危機段：熱錢從哪裡撤到哪裡", span: 12,
    sub: "前 10 大危機段（事件研究的排名）中 2006 年以後的：段前 4 週 → 段內低點，各市場「淨部位占未平倉比」（依上面的合成方向）平均變了幾個百分點；小字是合成 z 的變化。",
    note: "這是同時發生了什麼的描述，不是因果；同一段裡部位變化也可能是避險或基差交易平倉，不一定是看法改變。2008 年那段沒有 z（3 年歷史還不夠）。" });
  c3.body.append(cotCrSummary(S), cotCrisis(S), moreBox("各標的明細（淨部位占未平倉比的變化，個百分點，原始方向）", cotCrisisDetail(S)), cotCrSegs(S));
  g.append(c3.el);

  // (d) 檢定
  const tested = T.cells.filter((c) => c.p != null).map((c) => c.n);
  const nRange = tested.length ? `${Math.min(...tested)}～${Math.max(...tested)}` : "0";
  const c4 = card({ title: "事前登記的檢定：部位極端之後，是延續還是反轉？", span: 12,
    sub: `判準 ${T.prereg.registered} 先寫進程式並 commit，之後才對真資料跑（登記後的改動見下方）。極端＝3 年百分位 ≥ ${T.prereg.hi} 或 ≤ ${T.prereg.lo} 的第一週；從部位日 7 天後的第一個收盤起算。`
      + "延續方向平均＝高檔用報酬、低檔用 −報酬，正＝延續、負＝反轉；隨機＝同樣次數的隨機週（區塊平移，4 個事前定好的種子共 2000 次）的 90% 範圍。",
    note: `一共比了 ${T.m} 組（${T.n_inst} 個有價格的標的 × 高／低檔 × 4／13 週＋4 個合併格），用 Benjamini–Hochberg（q = 0.10）校正；`
      + `未校正 p ≤ 0.05 的 ${T.n_raw05} 組，純運氣預期約 ${T.expect05} 組。每格只有 ${nRange} 次，樣本少。沒有價格的標的（瑞郎、加幣、墨西哥披索、2 年美債、羅素 2000）沒有檢定。` });
  c4.body.append(h("p", { class: "ces-warn cot-warn" }, ...emNums(T.verdict)),
    T.post_reg ? h("p", { class: "note" }, "登記後的改動：" + T.post_reg) : null, cotTest(S),
    moreBox("判準全文", h("ul", { class: "tw-notes" }, ["signal", "entry_rule", "entry", "exit", "ret", "signed", "stats", "null", "p", "pooled", "multiple", "verdict", "exclude"]
      .map((k) => h("li", {}, T.prereg[k])))));
  g.append(c4.el);

  // (e) 標的清單、口徑與來源
  const c5 = card({ title: "四大市場分類與標的清單", span: 12 });
  c5.body.append(h("div", { class: "tbl-wrap" }, h("table", { class: "data cot-list" },
    h("thead", {}, h("tr", {}, h("th", {}, "標的"), h("th", {}, "CFTC 代碼"), h("th", {}, "有資料"), h("th", {}, "檢定用價格"))),
    h("tbody", {}, S.markets.flatMap((m) => [h("tr", { class: "cot-grp" }, h("th", { colspan: 4, scope: "colgroup" }, m.name)),
      ...S.insts.filter((x) => x.m === m.id).map((x) => h("tr", {},
        h("td", {}, x.name, h("span", { class: "sub" }, x.who)),
        h("td", {}, x.codes.map((c) => c.code + (c.a || c.b ? `（${c.a || "起"}～${c.b || "今"}）` : "")).join(" → ")),
        h("td", {}, `${x.first}～${x.last}`, h("span", { class: "sub" }, `${x.weeks} 週`)),
        h("td", {}, x.px || h("span", { class: "muted" }, "沒有（不做檢定）"))))])))),
  moreBox("清單的理由、接點與資料來源", h("ul", { class: "tw-notes" }, S.list_notes.map((t) => h("li", {}, t)),
    h("li", {}, "政府停擺期間的部位日不當事件：" + S.shutdowns.map((x) => `${x.name}（${x.a}～${x.b}）`).join("、") + "。"),
    h("li", {}, S.sources.cot), h("li", {}, S.sources.prices))));
  g.append(c5.el);
});
