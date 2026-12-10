"use strict";
/* 分頁：台股（2026-11-17，gfd/twmarket.py）
   近 10 年加權指數、外資買賣超、美元兌新台幣、融資餘額四列同步時間軸（共用 x 軸，1／3／10 年），疊上事件庫、時事帳本與異常日標記（點標記看說明）；
   下方異常日表、描述性關係小表（常駐「相關不等於因果」與樣本數）。資料＝GFD.twmarket（延後載入鍵 twmarket；公開版 docs/data/twmarket.json）。
   圖是站內一貫的純 SVG 寫法（sv／linTicks／showTip），沒有圖表函式庫。 */

const TW_RANGES = [["1", "1 年"], ["3", "3 年"], ["10", "10 年"]];
const TW_MARK = {
  lib: { label: "事件", color: "var(--accent)", name: "事件庫" },
  news: { label: "時事", color: "var(--s3)", name: "時事帳本" },
  anomaly: { label: "異常", color: "var(--up)", name: "異常日" },
};
const twDay = (iso) => Date.parse(iso + "T00:00:00Z") / 86400000;
const twSg = (v, d = 0) => (fin(v) ? `${v > 0 ? "+" : v < 0 ? "−" : "±"}${fmtNum(Math.abs(v), d)}` : "—");   // 帶正負號、千分位
const twYi = (v, d = 0) => (fin(v) ? `${twSg(v, d)} 億` : "—");

/* 四列同步時間軸 */
function twPanels(host, S, years, info) {
  const D = S.daily, n = D.dates.length;
  const last = twDay(D.dates[n - 1]);
  const from = last - years * 365.25;
  let i0 = D.dates.findIndex((d) => twDay(d) >= from);
  if (i0 < 0) i0 = 0;
  const xs = D.dates.map(twDay);
  // 外資累計：期間起點＝0（缺資料的日子當 0，缺幾天寫在說明裡）
  const cum = new Array(n).fill(null);
  let acc = 0;
  for (let i = i0; i < n; i++) { if (fin(D.fgn[i])) acc += D.fgn[i]; cum[i] = acc; }
  const rows = [
    { key: "twii", name: "加權指數", values: D.twii, color: "var(--s1)", fmt: (v) => fmtNum(v, 0) },
    { key: "cum", name: "外資累計買賣超（億元，期間起點＝0）", values: cum, color: "var(--s2)", fmt: (v) => twYi(v, 0), zero: true },
    { key: "fx", name: "美元兌新台幣（數字變大＝新台幣貶值）", values: D.fx, color: "var(--s4)", fmt: (v) => fmtNum(v, 3) },
    { key: "margin", name: "融資餘額（億元）", values: D.margin, color: "var(--s11)", fmt: (v) => `${fmtNum(v, 0)} 億`, sparse: true },
  ];
  const W = Math.max(300, host.clientWidth || 640);
  const narrow = W < 560;
  const PH = narrow ? 96 : 120, GAP = 40, LANE = 13;      // GAP：列與列之間（2026-12-10 起上一列的年份也放在這裡，26 → 40）
  const lanes = ["lib", "news", "anomaly"];
  const mt = lanes.length * LANE + 8, mb = 22;
  // 各列的 y 範圍
  for (const r of rows) {
    let lo = Infinity, hi = -Infinity;
    for (let i = i0; i < n; i++) { const v = r.values[i]; if (fin(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); } }
    if (r.zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
    if (!isFinite(lo)) { lo = 0; hi = 1; r.empty = true; }
    const t = linTicks(lo, hi, 3);
    r.y0 = t.min; r.y1 = t.max; r.ticks = t.ticks;
  }
  const ml = Math.max(...rows.flatMap((r) => r.ticks.map((t) => fmtAxis(t).length))) * 6.9 + 12, mr = 10;
  const pw = W - ml - mr;
  const H = mt + rows.length * (PH + GAP) - GAP + mb + 16;
  const X = (x) => ml + ((x - xs[i0]) / ((xs[n - 1] - xs[i0]) || 1)) * pw;
  const top = (k) => mt + 16 + k * (PH + GAP);
  const Y = (r, k, v) => top(k) + (1 - (v - r.y0) / ((r.y1 - r.y0) || 1)) * PH;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", class: "tw-chart",
    "aria-label": `台股四列時間軸：${D.dates[i0]}～${D.dates[n - 1]}` });
  // 標記列（三排：事件庫、時事帳本、異常日）
  lanes.forEach((ln, j) => {
    const y = 4 + j * LANE + LANE / 2;
    svg.append(sv("text", { x: ml - 8, y: y + 3.5, "text-anchor": "end", class: "tw-lane" }, TW_MARK[ln].label));
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: y, y2: y, style: "stroke:var(--grid);stroke-width:1" }));
  });
  const marks = (S.marks || []).filter((m) => twDay(m.date) >= xs[i0]);
  const sel = sv("line", { y1: mt, y2: H - mb, style: "stroke:var(--ink-2);stroke-width:1;stroke-dasharray:3 3;opacity:.7", visibility: "hidden" });
  // 各列
  rows.forEach((r, k) => {
    const t0 = top(k);
    svg.append(sv("text", { x: ml, y: t0 - 6, class: "tw-row-name" }, r.name));
    for (const t of r.ticks) {
      const y = Y(r, k, t);
      svg.append(sv("line", { x1: ml, x2: ml + pw, y1: y, y2: y, style: `stroke:${r.zero && t === 0 ? "var(--line-strong)" : "var(--grid)"};stroke-width:1` }));
      svg.append(sv("text", { x: ml - 8, y: y + 3.5, "text-anchor": "end" }, fmtAxis(t)));
    }
    let path = "", pen = false, pts = 0;
    for (let i = i0; i < n; i++) {
      const v = r.values[i];
      if (!fin(v)) { if (!r.sparse) pen = false; continue; }
      path += `${pen ? "L" : "M"}${X(xs[i]).toFixed(1)},${Y(r, k, v).toFixed(1)}`;
      pen = true; pts++;
    }
    if (path) svg.append(sv("path", { d: path, style: `fill:none;stroke:${r.color};stroke-width:1.6;stroke-linejoin:round` }));
    if (r.sparse && pts < 80) {             // 融資：月底點（回補時只有月底），點少時把點畫出來
      for (let i = i0; i < n; i++) if (fin(r.values[i])) svg.append(sv("circle", { cx: X(xs[i]), cy: Y(r, k, r.values[i]), r: 2, style: `fill:${r.color}` }));
    }
    if (r.empty) svg.append(sv("text", { x: ml + 8, y: t0 + PH / 2 }, "這段期間沒有資料"));
  });
  // x 軸：刻度位置一次算好（1.5 年內標月份、更長標年份）；最下面一列畫在軸下，其他三列各自標在自己的圖下面（2026-12-10「都要加時間在橫軸」）
  const span = (xs[n - 1] - xs[i0]) / 365.25;
  const yb = H - mb + 4;
  const xt = [];
  if (span <= 1.5) {
    const every = narrow ? 3 : 2;
    let prev = null;
    for (let i = i0; i < n; i++) {
      const ym = D.dates[i].slice(0, 7);
      if (ym === prev) continue;
      const first = prev === null;
      prev = ym;
      if (first || (Number(ym.slice(5)) - 1) % every) continue;
      xt.push({ x: X(xs[i]), t: ym, tick: false });
    }
  } else {
    const step = narrow ? (span > 5 ? 2 : 1) : 1;
    for (let y = Math.ceil(Number(D.dates[i0].slice(0, 4))); y <= Number(D.dates[n - 1].slice(0, 4)); y++) {
      if (y % step) continue;
      const x = X(twDay(`${y}-01-01`));
      if (x < ml || x > ml + pw) continue;
      xt.push({ x, t: String(y), tick: true });
    }
  }
  // 2026-12-10：太靠左的第一個時間標籤會黏到 y 軸刻度數字（「0」＋「2017」讀成「02017」）→ 不標
  while (xt.length > 1 && xt[0].x - vzW(xt[0].t, 11.5) / 2 < ml - 4) xt.shift();
  svg.append(sv("line", { x1: ml, x2: ml + pw, y1: H - mb - 12, y2: H - mb - 12, style: "stroke:var(--line-strong);stroke-width:1" }));
  for (const t of xt) {
    if (t.tick) svg.append(sv("line", { x1: t.x, x2: t.x, y1: H - mb - 12, y2: H - mb - 8, style: "stroke:var(--line-strong)" }));
    svg.append(sv("text", { x: t.x, y: yb, "text-anchor": "middle", class: "xtime" }, t.t));
  }
  rows.forEach((r, k) => {
    if (k === rows.length - 1) return;
    const yl = top(k) + PH + 14;
    for (const t of xt) svg.append(sv("text", { x: t.x, y: yl, "text-anchor": "middle", class: "xtime tw-yr" }, t.t));
  });
  svg.append(sel);
  // 十字準線（四列一起）
  const cross = sv("line", { y1: mt, y2: H - mb - 12, style: "stroke:var(--ink-2);stroke-width:1;opacity:.45", visibility: "hidden" });
  const dots = rows.map((r) => sv("circle", { r: 3.5, style: `fill:${r.color};stroke:var(--surface);stroke-width:2`, visibility: "hidden" }));
  const hit = sv("rect", { x: ml, y: mt, width: pw, height: H - mb - 12 - mt, class: "hit", tabindex: 0,
    "aria-label": "四列時間軸：左右方向鍵逐日查看，Enter 看最近的標記" });
  svg.append(cross, ...dots, hit);
  // 標記（放在十字準線上面，點得到）
  const groups = new Map();
  for (const m of marks) {
    const key = `${m.src}|${m.date}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(m);
  }
  const markEls = [];
  for (const [key, ms] of groups) {
    const [src, date] = key.split("|");
    const j = lanes.indexOf(src);
    if (j < 0) continue;
    const x = X(twDay(date)), y = 4 + j * LANE + LANE / 2;
    const g = sv("g", { class: "tw-mark", tabindex: 0, role: "button", "aria-label": `${date} ${TW_MARK[src].name}：${ms.map((m) => m.name).join("、")}` });
    g.append(sv("rect", { x: x - 6, y: y - 6, width: 12, height: 12, style: "fill:transparent" }));
    g.append(src === "anomaly"
      ? sv("path", { d: `M${x - 4},${y - 3.5}L${x + 4},${y - 3.5}L${x},${y + 4}Z`, style: `fill:${TW_MARK[src].color}` })
      : src === "news" ? sv("rect", { x: x - 3, y: y - 3, width: 6, height: 6, style: `fill:${TW_MARK[src].color}` })
        : sv("circle", { cx: x, cy: y, r: 3.5, style: `fill:${TW_MARK[src].color}` }));
    const pick = () => { showMarks(date, src); };
    g.addEventListener("click", pick);
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
    svg.append(g);
    markEls.push({ x, date, src });
  }
  function idxOf(date) { let a = 0, b = n - 1; const v = twDay(date); while (b - a > 1) { const m = (a + b) >> 1; if (xs[m] < v) a = m; else b = m; } return Math.abs(xs[a] - v) <= Math.abs(xs[b] - v) ? a : b; }
  function valuesHTML(i) {
    return rows.map((r) => {
      let v = r.values[i], note = "";
      if (r.sparse && !fin(v)) {            // 融資：這天沒有數字 → 往前找最近一個（月底）
        for (let j = i; j >= 0; j--) if (fin(r.values[j])) { v = r.values[j]; note = `（${D.dates[j]}）`; break; }
      }
      return tipRow(r.color, r.name.replace(/（.*$/, ""), (fin(v) ? r.fmt(v) : "—") + note);
    }).join("") + tipRow("var(--s2)", "外資當日", twYi(D.fgn[i], 1));
  }
  function showMarks(date, src) {
    const i = idxOf(date);
    const x = X(twDay(date));
    sel.setAttribute("x1", x); sel.setAttribute("x2", x); sel.setAttribute("visibility", "visible");
    const near = marks.filter((m) => m.date === date && (!src || m.src === src));
    info.replaceChildren(
      h("div", { class: "tw-info-h" }, date, h("span", { class: "sub" }, near.length ? near.map((m) => TW_MARK[m.src].name).filter((v, k, a) => a.indexOf(v) === k).join("、") : "")),
      ...near.map((m) => h("div", { class: "tw-info-m" },
        h("span", { class: `tw-dot tw-${m.src}`, "aria-hidden": "true" }),
        h("b", {}, m.name), m.cat ? h("span", { class: "tag" }, m.cat) : null,
        m.note ? h("p", {}, m.note) : null)),
      h("div", { class: "tw-info-v", html: valuesHTML(i) }));
  }
  let cur = null;
  function at(i) {
    i = Math.max(i0, Math.min(n - 1, i));
    cur = i;
    const x = X(xs[i]);
    cross.setAttribute("x1", x); cross.setAttribute("x2", x); cross.setAttribute("visibility", "visible");
    rows.forEach((r, k) => {
      const v = r.values[i];
      if (!fin(v)) { dots[k].setAttribute("visibility", "hidden"); return; }
      dots[k].setAttribute("cx", x); dots[k].setAttribute("cy", Y(r, k, v)); dots[k].setAttribute("visibility", "visible");
    });
    const here = marks.filter((m) => m.date === D.dates[i]);
    return { x, html: `<div class="tip-h">${esc(D.dates[i])}</div>${valuesHTML(i)}`
      + (here.length ? `<div class="tip-note">${here.map((m) => esc(TW_MARK[m.src].label + "：" + m.name)).join("<br>")}</div>` : "") };
  }
  const nearest = (clientX) => {
    const b = svg.getBoundingClientRect();
    const px = (clientX - b.left) * (W / b.width);
    const xv = xs[i0] + ((px - ml) / pw) * (xs[n - 1] - xs[i0]);
    let a = i0, c = n - 1;
    while (c - a > 1) { const m = (a + c) >> 1; if (xs[m] < xv) a = m; else c = m; }
    return xv - xs[a] < xs[c] - xv ? a : c;
  };
  const clear = () => { cross.setAttribute("visibility", "hidden"); dots.forEach((d) => d.setAttribute("visibility", "hidden")); hideTip(); };
  const nearMark = (i) => {
    const x = X(xs[i]);
    let best = null;
    for (const m of markEls) if (Math.abs(m.x - x) <= 10 && (!best || Math.abs(m.x - x) < Math.abs(best.x - x))) best = m;
    return best;
  };
  hit.addEventListener("pointermove", (e) => { const r = at(nearest(e.clientX)); showTip(r.html, e.clientX, e.clientY); });
  hit.addEventListener("pointerleave", clear);
  hit.addEventListener("blur", clear);
  hit.addEventListener("click", (e) => { const i = nearest(e.clientX); const m = nearMark(i); showMarks(m ? m.date : D.dates[i], m ? null : "none"); });
  hit.addEventListener("keydown", (e) => {
    const keys = { ArrowLeft: -1, ArrowRight: 1, PageUp: -20, PageDown: 20, Home: -1e9, End: 1e9 };
    if (e.key === "Enter") { e.preventDefault(); const i = cur ?? n - 1; const m = nearMark(i); showMarks(m ? m.date : D.dates[i], m ? null : "none"); return; }
    if (!(e.key in keys)) return;
    e.preventDefault();
    const r = at((cur ?? n - 1) + keys[e.key]);
    const b = svg.getBoundingClientRect();
    showTip(r.html, b.left + r.x * (b.width / W), b.top + mt + 24);
  });
  host.replaceChildren(svg);
  return { i0 };
}

function twAnomTable(S) {
  const rows = (S.anomalies || []).slice().reverse();
  if (!rows.length) return h("p", { class: "empty" }, "沒有異常日。");
  // 新聞標題放在每一天的第二行（跨全部欄），手機上也不會被擠成一字一行
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data tw-anom" },
    h("thead", {}, h("tr", {}, h("th", {}, "日期", h("span", { class: "sub" }, "下一行：當天新聞標題")), h("th", { class: "n" }, "大盤"),
      h("th", { class: "n" }, "外資", h("span", { class: "sub" }, "億元")), h("th", { class: "n" }, "融資變化", h("span", { class: "sub" }, "億元")))),
    h("tbody", {}, rows.flatMap((a) => [h("tr", { class: "tw-anom-main" },
      h("td", {}, a.date, h("span", { class: "sub" }, a.why)),
      h("td", { class: "n" }, fin(a.ret) ? chg(a.ret, 2) : "—"),
      h("td", { class: "n" }, h("span", { class: dirClass(a.fgn) }, twSg(a.fgn, 0))),
      h("td", { class: "n" }, h("span", { class: dirClass(a.margin_chg) }, fin(a.margin_chg) ? fmtSigned(a.margin_chg, 1) : "—"))),
    h("tr", { class: "tw-anom-news" }, h("td", { colspan: 4, class: "tw-news" }, a.news && a.news.length
      ? a.news.map((x) => h("div", {}, x.url ? h("a", { href: x.url, target: "_blank", rel: "noopener" }, x.title) : x.title))
      : h("span", { class: "muted" }, "沒有當天的鉅亨每日，只標日期")))]))));
}

function twRelTable(S) {
  const verdict = (x) => (x.outside == null ? h("span", { class: "muted" }, "樣本不夠")
    : x.outside ? h("span", { class: "pill pill-neutral" }, "超出隨機範圍") : h("span", { class: "pill pill-meh" }, "在隨機範圍內"));
  const rel = h("div", { class: "tbl-wrap" }, h("table", { class: "data tw-rel" },
    h("thead", {}, h("tr", {}, h("th", {}, "關係（月資料）"), h("th", { class: "n" }, "相關係數"), h("th", { class: "n" }, "樣本", h("span", { class: "sub" }, "月數（有效）")),
      h("th", { class: "n" }, "隨機月份", h("span", { class: "sub" }, "90% 範圍")), h("th", {}, "判讀"))),
    h("tbody", {}, (S.relations || []).map((x) => h("tr", {},
      h("td", {}, x.name, x.what ? h("span", { class: "sub" }, x.what) : null),
      h("td", { class: "n" }, fin(x.r) ? fmtSigned(x.r, 2) : "—"),
      h("td", { class: "n" }, `${x.n}`, x.n_eff !== x.n ? h("span", { class: "sub" }, `有效約 ${x.n_eff}`) : null),
      h("td", { class: "n" }, fin(x.lo) ? `${fmtSigned(x.lo, 2)}～${fmtSigned(x.hi, 2)}` : "—"),
      h("td", {}, verdict(x)))))));
  const bk = h("div", { class: "tbl-wrap" }, h("table", { class: "data tw-rel" },
    h("thead", {}, h("tr", {}, h("th", {}, "分組"), h("th", { class: "n" }, "融資增幅大的月份", h("span", { class: "sub" }, "之後平均")),
      h("th", { class: "n" }, "其他月份", h("span", { class: "sub" }, "之後平均")), h("th", { class: "n" }, "差", h("span", { class: "sub" }, "隨機 90% 範圍")), h("th", {}, "判讀"))),
    h("tbody", {}, (S.buckets || []).map((x) => h("tr", {},
      h("td", {}, x.name),
      h("td", { class: "n" }, fin(x.hi_mean) ? fmtSigned(x.hi_mean, 2, "%") : "—", h("span", { class: "sub" }, `${x.hi_n} 個月`)),
      h("td", { class: "n" }, fin(x.lo_mean) ? fmtSigned(x.lo_mean, 2, "%") : "—", h("span", { class: "sub" }, `${x.lo_n} 個月`)),
      h("td", { class: "n" }, fin(x.diff) ? fmtSigned(x.diff, 2) : "—", fin(x.lo) ? h("span", { class: "sub" }, `${fmtSigned(x.lo, 2)}～${fmtSigned(x.hi, 2)}`) : null),
      h("td", {}, verdict(x)))))));
  return [rel, bk];
}

/* S4（2026-11-28）：描述性關係的森林圖。每一列＝一組關係，灰帶＝隨機月份的 90% 範圍，圓點＝實際的數字；實心＝超出隨機範圍、空心＝在範圍內。
   數字與判讀都是 S.relations／S.buckets 現成的欄位，格式同 twRelTable（相關係數 fmtSigned 2 位）。用到新台幣的列另外標＊，指向下面常駐的匯率警語。 */
function twForestFig(S, nums) {
  const rel = S.relations || [], bk = S.buckets || [];
  if (!rel.length && !bk.length) return null;
  const fxBad = ((S.quality || {}).fx_dev || []).length;
  const verdict = (x) => (x.outside == null ? "樣本不夠" : x.outside ? "超出隨機範圍" : "在隨機範圍內");
  const fig = vzFig("tw-rel", { nums, numsLabel: "看數字（兩張表）",
    read: "每一列是一組關係：灰帶＝把其中一條整段平移 12 個月以上（每一種平移都算）後，這個數字平常會落在的 90% 範圍；圓點＝實際的數字。"
      + "空心＝落在灰帶裡，看不出和隨機的差別；實心＝跑到灰帶外。相關不等於因果，外資買超和新台幣升值常是同一件事的兩面。",
    legend: vzLegend([{ name: "超出隨機範圍", color: "var(--accent)", kind: "dot" }, { name: "在隨機範圍內", color: "var(--accent)", kind: "ring" },
      { name: "隨機月份 90% 範圍", color: "var(--ink-2)", kind: "band" }]) });
  const mk = (list, val, fmtV) => list.map((x) => ({
    label: x.name, sub: fxBad && /新台幣/.test(x.name) ? "＊用到匯率，見下方「匯率資料注意」" : null,
    vals: [{ text: fin(val(x)) ? fmtV(val(x)) : "—", sub: verdict(x) }],
    items: fin(x.lo) ? [{ t: "band", lo: x.lo, hi: x.hi, h: 12 }, ...(fin(val(x)) ? [{ t: "dot", x: val(x), fill: "var(--accent)", hollow: !x.outside, r: 5 }] : [])] : [],
    tip: () => `<div class="tip-h">${esc(x.name)}</div><div>${fmtV(val(x))}　<span class="muted">${verdict(x)}</span></div>`
      + (fin(x.lo) ? `<div class="tip-note">隨機月份 90% 範圍 ${fmtSigned(x.lo, 2)}～${fmtSigned(x.hi, 2)}；樣本 ${x.n ?? ""}${x.n_eff != null && x.n_eff !== x.n ? `（有效約 ${x.n_eff}）` : ""}</div>` : ""),
  }));
  const h1 = h("h4", { class: "sub-h" }, "月資料的相關係數（−1 到 +1）");
  const host2 = h("div", { class: "chart vz-chart" });
  fig.host.before(h1);
  if (bk.length) fig.host.after(h("h4", { class: "sub-h" }, "融資增幅大的月份 vs 其他月份：之後平均報酬的差（個百分點）"), host2);
  mount(fig.host, () => vzRowsChart(fig.host, { rows: mk(rel, (x) => x.r, (v) => fmtSigned(v, 2)), domain: [-1, 1], ticks: [-1, -0.5, 0, 0.5, 1], tickFmt: (v) => fmtSigned(v, 1).replace("±", ""),
    topLabels: true, laneH: 18, label: "外資與融資的相關係數，對照隨機月份的範圍" }));
  if (bk.length) {
    const m = Math.max(...bk.flatMap((x) => [Math.abs(x.diff || 0), Math.abs(x.lo || 0), Math.abs(x.hi || 0)]));
    mount(host2, () => vzRowsChart(host2, { rows: mk(bk, (x) => x.diff, (v) => fmtSigned(v, 2)), domain: [-m * 1.1, m * 1.1], tickFmt: (v) => fmtAxis(v),
      topLabels: true, laneH: 18, label: "融資增幅大的月份之後的報酬差，對照隨機月份的範圍" }));
  }
  const outs = [...rel, ...bk].filter((x) => x.outside);
  fig.setSeen(`${rel.length + bk.length} 組裡超出隨機範圍的有 ${outs.length} 組` + (outs.length ? `：${outs.map((x) => `${x.name}（${fmtSigned(x.r ?? x.diff, 2)}）`).join("、")}` : "") + "；其餘都在隨機範圍內。"
    + (fxBad ? "用到新台幣的那一列，匯率資料在部分月份和央行月均差超過 1%，見下方警語。" : ""));
  return fig;
}

TABS.twmarket = lazyTab("twmarket", (root) => {
  const S = GFD.twmarket;
  if (!S || !S.daily || !S.daily.dates || !S.daily.dates.length) {
    root.replaceChildren(tabHead("台股：大盤、外資、新台幣、融資"),
      h("p", { class: "empty" }, "台股資金面還沒有資料（先執行 python3 -m gfd.twmarket --backfill，再 python3 gfd.py analyze）。"));
    return;
  }
  const D = S.daily, n = D.dates.length;
  const lastOf = (arr) => { for (let i = n - 1; i >= 0; i--) if (fin(arr[i])) return [arr[i], D.dates[i], i]; return [null, null, -1]; };
  const [tw, twd, twi] = lastOf(D.twii), [f20, f20d] = lastOf(D.fgn20), [fxv, fxd] = lastOf(D.fx), [mg, mgd] = lastOf(D.margin);
  const yAgo = twDay(twd) - 365;
  const j1 = D.dates.findIndex((d) => twDay(d) >= yAgo);
  const tw1 = j1 >= 0 && fin(D.twii[j1]) ? 100 * (tw / D.twii[j1] - 1) : null;
  const lead = `加權指數 ${fmtNum(tw, 0)}（一年 ${fin(tw1) ? fmtSigned(tw1, 1, "%") : "—"}）；外資近 20 個交易日累計 ${twYi(f20, 0)}；`
    + `美元兌新台幣 ${fmtNum(fxv, 3)}；融資餘額 ${fmtNum(mg, 0)} 億（${mgd}）。`;
  root.replaceChildren(tabHead("台股：大盤、外資、新台幣、融資",
    `${D.dates[0]} 起每個交易日。外資＝證交所三大法人買賣金額的外資及陸資；融資＝證交所信用交易統計的融資金額；加權指數與匯率是系統既有的日線。`, false, null, lead));
  const g = h("div", { class: "grid" });
  root.append(g);
  g.append(h("div", { class: "span-12" }, statTiles([
    { label: "加權指數", value: fmtNum(tw, 0), sub: `${twd}・一年 ${fin(tw1) ? fmtSigned(tw1, 1, "%") : "—"}` },
    { label: "外資近 20 日累計", value: twYi(f20, 0), sub: f20d ? `到 ${f20d}` : "" },
    { label: "美元兌新台幣", value: fmtNum(fxv, 3), sub: `${fxd}・變大＝新台幣貶值` },
    { label: "融資餘額", value: `${fmtNum(mg, 0)} 億`, sub: `${mgd}${D.mflag[lastOf(D.margin)[2]] === "p" ? "・當天表的輔助數字" : ""}` },
  ])));

  // 1. 四列同步時間軸
  const c1 = card({ title: "四條同步時間軸：大盤、外資、新台幣、融資", span: 12,
    sub: "共用同一條時間軸；最上面三排是標記：● 事件庫、■ 時事帳本、▼ 異常日。點標記（或點圖）看說明。",
    note: "融資餘額 2016 年起到首次回補只有每個月底（請求數限制），之後每天更新才有日資料。外資累計從選的期間起點算起。" });
  let yrs = store.get("tw:range", "10");
  if (!TW_RANGES.some(([k]) => k === yrs)) yrs = "10";
  const chips = h("div", { class: "chips", role: "group", "aria-label": "期間" });
  const plot = h("div", { class: "chart tw-plot" });
  const info = h("div", { class: "tw-info", role: "status", "aria-live": "polite" }, h("p", { class: "muted" }, "點上面的標記（或圖上任一天）看當天的事件與數字。"));
  const drawChips = () => chips.replaceChildren(h("span", { class: "lab" }, "期間"), ...TW_RANGES.map(([k, label]) => h("button", {
    class: "chip", type: "button", "aria-pressed": String(k === yrs),
    onclick: () => { yrs = k; store.set("tw:range", k); drawChips(); plot._render(); },
  }, label)));
  drawChips();
  c1.tools.append(chips);
  c1.body.append(plot, info);
  g.append(c1.el);
  mount(plot, () => twPanels(plot, S, Number(yrs), info));

  // 2. 異常日
  const c2 = card({ title: `異常日（${(S.anomalies || []).length} 天）`, span: 12,
    sub: `大盤單日跌幅 ≥ ${Math.abs(S.drop_thr)}%，或外資單日賣超在這 10 年的前 1%（門檻：賣超 ≥ ${fmtNum(Math.abs(S.sell_thr || 0), 0)} 億元，依整段算，是事後標記）。`,
    note: "融資變化＝當天那份信用交易統計的「今日餘額 − 前日餘額」（今日餘額是證交所的輔助數字）。新聞只有標題，來自鉅亨每日（2026-09 起才有）。" });
  c2.body.append(twAnomTable(S));
  g.append(c2.el);

  // 3. 描述性關係
  const c3 = card({ title: "描述性關係（月資料）", span: 12,
    sub: "隨機月份＝把其中一條整段平移 12 個月以上（每一種平移都算），看相關係數平常落在哪裡。" });
  const relTables = twRelTable(S);
  const rfig = twForestFig(S, relTables);   // S4：先給森林圖（相關係數與融資分組差對隨機範圍），兩張原表在「看數字」；下面的匯率警語位置不變、常駐
  c3.body.append(h("p", { class: "ces-warn tw-warn" }, "相關不等於因果。", S.disclaimer.replace(/^這些都是/, "這些是")), ...(rfig ? [rfig.el] : relTables));
  const qq = S.quality || {};
  if ((qq.fx_dev || []).length) c3.body.append(h("p", { class: "ces-warn tw-warn" },
    "匯率資料注意：新台幣用 Yahoo 美元兌新台幣（取最近 5 個報價日的中位數，只用當天以前的資料）；和台灣央行月均差超過 1% 的月份："
    + qq.fx_dev.map((x) => `${x.m}（${fmtSigned(x.dev, 1, "%")}）`).join("、") + "，這幾個月的新台幣升貶（含外資 vs 新台幣的相關）只供參考。"));
  c3.body.append(h("p", { class: "note" }, "融資「增幅大」＝當月融資月增率在過去 36 個月（含當月、只用當時以前的資料）排前 1/3。之後 3 個月的報酬彼此重疊，有效樣本約三分之一。"));
  g.append(c3.el);

  // 4. 說明與資料品質（點開）
  const q = S.quality || {};
  g.append(h("div", { class: "span-12" }, moreBox("口徑、來源與資料品質",
    h("ul", { class: "tw-notes" }, (S.notes || []).map((t) => h("li", {}, t))),
    h("ul", { class: "tw-notes" },
      h("li", {}, `三大法人：${q.bfi_days}/${q.days} 個交易日（${q.bfi_first}～${q.bfi_last}），缺 ${q.bfi_missing} 天；合計列對帳不符 ${(q.bfi_check_bad || []).length} 天。`),
      h("li", {}, `融資：${q.margin_reqs} 份信用交易統計（${q.margin_first}～${q.margin_last}）；今日＝前日＋買進−賣出−現金償還不符 ${(q.margin_check_bad || []).length} 份（四捨五入差 1～2 仟元 ${q.margin_check_round || 0} 份不算）。`),
      (q.fx_dev || []).length ? h("li", {}, "匯率：Yahoo 美元兌新台幣的月平均和台灣央行月均差超過 1% 的月份："
        + q.fx_dev.map((x) => `${x.m}（${fmtSigned(x.dev, 1, "%")}）`).join("、") + "；這幾個月的新台幣升貶只供參考。") : null,
      h("li", {}, "來源：" + Object.values(S.sources || {}).join("；"))))));
});
