"use strict";
/* 分頁：時間軸（2026-12-04，規格 U；gfd/longview.py）
   三段：① 四大市場 1990 年起的月資料 ② 1980 年起重大事件依影響市值排序 ③ 台股 1990 年至今。
   資料＝GFD.longview（延後載入鍵 longview；公開版 docs/data/longview.json；結構見 README「時間軸分頁」一節）。
   三段共用同一個多列時間軸元件 lngPanels：每列一個 SVG（自己的 Y 軸與格線），共用月份軸；十字線、事件標記線、被選事件的線貫穿所有列。
   這個檔案的頂層名稱一律用 lng／LNG 前綴，樣式一律 .lng- 前綴（web/app.css 檔尾）。圖是站內一貫的純 SVG 寫法，沒有圖表函式庫。 */

const LNG_RANGES = [["all", "全期"], ["20", "近 20 年"], ["10", "近 10 年"], ["event", "所選事件前 1 年～後 2 年"]];
const LNG_SORTS = [["loss", "影響市值（到谷底）"], ["gdp", "占全球 GDP"], ["loss60", "60 日內"], ["date", "日期"]];
const LNG_TOPN = 15;     // 時間軸上只標影響市值前幾名的主要事件
const LNG_FIRST = 20;    // 事件表預設列幾個
/* 顏色：每個市場的第一條線用熱錢部位分頁的市場代表色（匯 --s1、債 --s3、股 --s2、商品 --s7）。
   同一列的其他線用 dataviz 的檢查程式（validate_palette，--pairs all）在亮、暗兩套顏色都過關的組合：
   股市 s2／s7／s9／s10、債市 s3／s1／s9、匯市 s1／s2／s9、商品 s7／s9／s2、融資 s11／s6。
   預設關閉的三條（那斯達克 100、恆生、歐元）顏色不夠分，另外用虛線分辨。 */
const LNG_COLOR = {
  equity: { acwi: "--s2", spx: "--s7", n225: "--s9", twii: "--s10", ndx: "--s11", hsi: "--s12" },
  bond: { us10y: "--s3", us3m: "--s1", jp10y: "--s9" },
  fx: { dxy: "--s1", usdjpy: "--s2", usdtwd: "--s9", usdeur: "--s12" },
  commodity: { brent: "--s7", gold: "--s9", copper: "--s2" },
  tw: { twii: "--s10", foreign: "--s2", usdtwd: "--s9", margin_cbc: "--s11", margin_twse: "--s6" },
};
const LNG_DASH = { ndx: "6 3", hsi: "2 3", usdeur: "6 3" };
const LNG_ST = { range: null, sort: null, sel: null, all: false, on: null };

/* ── 數字格式（這個分頁的四捨五入規則都在這裡） ──
   後端給的數字已經四捨五入過：百分比小數 2 位、美元＝十億美元小數 1 位、新台幣＝億元小數 1 位。
   畫面：百分比 2 位；系統估計的美元金額一律「兆美元」2 位（和後端的計算說明同一種寫法）；外部估計不到 1 兆的寫「億美元」；
   新台幣 ≥ 1 兆寫「兆元」2 位，否則「億元」整數。用 toFixed 進位（和後端 Python 的 f"{x:,.2f}" 相同），不用 toLocaleString。 */
function lngFix(v, d = 2) {
  if (!fin(v)) return "—";
  const t = Math.abs(v).toFixed(d), k = t.indexOf(".");
  const int = (k < 0 ? t : t.slice(0, k)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return (v < 0 && Number(t) !== 0 ? "−" : "") + int + (k < 0 ? "" : t.slice(k));
}
function lngSg(v, d = 0) {
  if (!fin(v)) return "—";
  return (Number(Math.abs(v).toFixed(d)) === 0 ? "±" : v > 0 ? "+" : "−") + lngFix(Math.abs(v), d);
}
const LNG_F = {
  pct: (v) => (fin(v) ? `${lngFix(v, 2)}%` : "—"),
  tn: (bn) => (fin(bn) ? lngFix(bn / 1000, 2) : "—"),                       // 十億美元 → 兆（只有數字）
  sys: (bn) => (fin(bn) ? `${lngFix(bn / 1000, 2)} 兆美元` : "—"),            // 系統估計
  usd: (bn) => (!fin(bn) ? "—" : Math.abs(bn) >= 1000 ? `${lngFix(bn / 1000, 2)} 兆美元` : `${lngFix(bn * 10, 0)} 億美元`),   // 外部估計
  twd: (yi) => (!fin(yi) ? "—" : Math.abs(yi) >= 10000 ? `${lngFix(yi / 10000, 2)} 兆元` : `${lngFix(yi, 0)} 億元`),
  move: (v, unit) => (!fin(v) ? "—" : unit === "bp" ? `${lngSg(v, 1)} 個基點` : `${lngSg(v, 2)}%`),
  yi: (v, d = 0) => (fin(v) ? `${lngSg(v, d)} 億` : "—"),
  raw: (v, dp) => (fin(v) ? lngFix(v, Math.abs(v) >= 1000 ? 0 : Math.abs(v) >= 100 ? Math.min(dp ?? 2, 1) : Math.min(dp ?? 2, 3)) : "—"),
};
const lngVar = (c) => `var(${c})`;
/* Y 軸刻度的寫法：同一條軸只用一種——有刻度到一萬就全部寫成 k（5k／10k／20k），否則照原數字（加千分位） */
function lngAxisFmt(ticks) {
  const big = ticks.some((t) => Math.abs(t) >= 10000);
  return (v) => (v === 0 ? "0" : big ? `${lngFix(v / 1000, Number.isInteger(v / 1000) ? 0 : 1)}k` : Math.abs(v) >= 1000 ? lngFix(v, 0) : fmtAxis(v).replace("-", "−"));
}
/* 日期 → 月份軸上的位置（可以有小數：月中的事件落在兩個月之間；早於起點是負數） */
function lngT(S, iso) {
  const y = Number(iso.slice(0, 4)), m = Number(iso.slice(5, 7)), d = Number(iso.slice(8, 10)) || 1;
  const y0 = Number(S.start.slice(0, 4)), m0 = Number(S.start.slice(5, 7));
  return (y - y0) * 12 + (m - m0) + (d - 1) / new Date(Date.UTC(y, m, 0)).getUTCDate();
}
const lngMi = (S, ym) => (Number(ym.slice(0, 4)) - Number(S.start.slice(0, 4))) * 12 + Number(ym.slice(5, 7)) - Number(S.start.slice(5, 7));

/* ── 共用元件：多列時間軸 ──
   cfg：{ S, i0, i1（顯示的月份索引，含頭尾）, rows, marks, sel, info, onPick(id), onToggle(key, on), label }
   rows[]：{ id, title, scale（log／linear）, kind（line／bar）, zero, series[], gaps[], annual[], extra[] }
     series[]：{ key, name, color, dash, values（畫的值）, on, toggle, text(i)＝這個月要顯示的文字 }
     gaps[]：{ a, b（月份索引，含頭尾）, labels[]（由長到短，放得下哪個用哪個）, why }
     annual[]：{ y, a, b, v（畫的高度）, e（誤差）, uncertain, text }——年資料畫成跨 12 個月的淡色寬長條
   marks[]：{ id, t, rank, name, tip }（時間軸最上面一排的事件標記）；sel：{ id, t, t2, rank }（被選事件；t2＝谷底日） */
function lngPanels(host, cfg) {
  const S = cfg.S, M = S.months;
  const W = Math.max(280, host.clientWidth || 640), narrow = W < 560;
  const PH = narrow ? 104 : 132, PT = 6, AX = 24;
  const n0 = cfg.i0, n1 = cfg.i1, span = n1 - n0 + 1;
  const rows = cfg.rows;
  // 各列的 Y 範圍與刻度（只看畫面上這段期間、開著的線）
  for (const r of rows) {
    r.live = r.series.filter((s) => s.on);
    let lo = Infinity, hi = -Infinity;
    for (const s of r.live) for (let i = n0; i <= n1; i++) { const v = s.values[i]; if (fin(v)) { if (v < lo) lo = v; if (v > hi) hi = v; } }
    for (const a of r.annual || []) if (a.b >= n0 && a.a <= n1) { lo = Math.min(lo, a.v - a.e); hi = Math.max(hi, a.v + a.e); }
    r.empty = !isFinite(lo);
    if (r.empty) { lo = r.scale === "log" ? 50 : 0; hi = r.scale === "log" ? 200 : 1; }
    if (r.zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
    if (r.scale === "log" && lo > 0) {
      if (hi / lo < 1.05) { lo /= 1.05; hi *= 1.05; }
      let ticks = logTicks(lo, hi);
      const lead = (v) => Math.round(v / 10 ** Math.floor(Math.log10(v) + 1e-9));
      const maxT = narrow ? 5 : 7;
      if (ticks.length > maxT) ticks = ticks.filter((v) => lead(v) !== 2);
      if (ticks.length > maxT) ticks = ticks.filter((v) => lead(v) === 1);
      const pad = (Math.log(hi) - Math.log(lo)) * 0.05;
      r.fy = Math.log; r.y0 = Math.log(lo) - pad; r.y1 = Math.log(hi) + pad; r.ticks = ticks;
    } else {
      const t = linTicks(lo, hi, narrow ? 3 : 4);
      r.fy = (v) => v; r.y0 = t.min; r.y1 = t.max; r.ticks = t.ticks;
    }
    r.fa = lngAxisFmt(r.ticks);
  }
  const ml = Math.max(36, ...rows.flatMap((r) => r.ticks.map((t) => r.fa(t).length * 6.7 + 14))), mr = 12;
  const pw = W - ml - mr;
  const X = (t) => ml + ((t - n0) / span) * pw;
  const Y = (r, v) => PT + (1 - (r.fy(v) - r.y0) / ((r.y1 - r.y0) || 1)) * PH;
  const clampX = (t) => X(Math.max(n0, Math.min(n1 + 1, t)));
  // X 軸刻度：全期每 5 年一格；期間短就每年、再短就加上季
  const yFirst = Number(M[n0].slice(0, 4)), yLast = Number(M[n1].slice(0, 4));
  const pxY = pw / (span / 12);
  let step = [1, 2, 5, 10].find((s) => s * pxY >= (narrow ? 40 : 52)) || 10;
  if (span > 300) step = Math.max(step, 5);
  const xt = [];
  for (let y = yFirst; y <= yLast + 1; y++) {
    const t = lngMi(S, `${y}-01`);
    if (t < n0 || t > n1 + 1) continue;
    xt.push({ t, label: y % step === 0 || (span <= 48) ? String(y) : null, year: true });
  }
  if (span <= 48 && (pw / span) * 3 >= 34) {
    for (let i = n0; i <= n1; i++) { const mo = Number(M[i].slice(5, 7)); if (mo === 4 || mo === 7 || mo === 10) xt.push({ t: i, label: `${mo}月` }); }
  }
  // 事件標記：太近的錯開成最多三排，還排不下就併到前一個（標記上加「+」）
  const sel = cfg.sel && cfg.sel.t >= n0 && cfg.sel.t < n1 + 1 ? cfg.sel : null;
  const MR = narrow ? 7.5 : 8.5, MD = MR * 2 + 3;
  const all = cfg.marks.filter((m) => m.t >= n0 && m.t < n1 + 1 && (!sel || m.id !== sel.id)).map((m) => ({ ...m }));
  if (sel) all.push({ ...sel, isSel: true });
  all.sort((a, b) => a.t - b.t);
  const lanes = [], shown = [];
  for (const m of all) {
    m.x = X(m.t); m.group = [m];
    let ln = lanes.findIndex((p) => m.x - p.x >= MD);
    if (ln < 0 && lanes.length < 3) ln = lanes.length;
    if (ln < 0) {                               // 併到最靠近的那一個
      let best = 0;
      for (let j = 1; j < lanes.length; j++) if (lanes[j].x > lanes[best].x) best = j;
      lanes[best].group.push(m);
      continue;
    }
    m.lane = ln; lanes[ln] = m; shown.push(m);
  }
  const NL = Math.max(1, lanes.length), LH = MD + 1, laneH = NL * LH + 5;
  const markY = (m) => (NL - 1 - m.lane) * LH + MR + 2;
  const head = (m) => m.group.find((g) => g.isSel) || m.group.reduce((a, b) => ((a.rank || 999) <= (b.rank || 999) ? a : b));
  const wrap = h("div", { class: "lng-rows", tabindex: "0", role: "group",
    "aria-label": `${cfg.label}：${M[n0]}～${M[n1]}。左右方向鍵逐月查看，數字顯示在圖下方。` });
  const laneSvg = sv("svg", { viewBox: `0 0 ${W} ${laneH}`, height: laneH, class: "lng-lane", role: "group", "aria-label": "事件標記（數字＝影響市值名次）" });
  laneSvg.append(sv("text", { x: ml - 8, y: laneH - 9, "text-anchor": "end" }, "事件"));
  if (!shown.length) laneSvg.append(sv("text", { x: ml + 4, y: laneH - 9 }, `這段期間沒有前 ${LNG_TOPN} 名的事件`));
  for (const m of shown) {
    const hd = head(m), y = markY(m), on = !!hd.isSel, more = m.group.length > 1;
    laneSvg.append(sv("line", { x1: m.x, x2: m.x, y1: y + MR, y2: laneH, class: "lng-mk-line" }));
    const names = m.group.slice().sort((a, b) => (a.rank || 999) - (b.rank || 999)).map((g) => `${g.rank ? `第 ${g.rank} 名 ` : ""}${g.name}（${g.date}）`);
    const g = sv("g", { class: `lng-mk${on ? " lng-mk-on" : ""}`, tabindex: 0, role: "button", "data-id": hd.id, "aria-pressed": String(on),
      "aria-label": `${names.join("、")}。按 Enter 選這個事件` });
    g.append(sv("circle", { cx: m.x, cy: y, r: MR }));
    g.append(sv("text", { x: m.x, y: y + 3.6, "text-anchor": "middle", class: on ? "lng-on-fill" : null }, `${hd.rank || "●"}${more ? "+" : ""}`));
    const pick = () => cfg.onPick(hd.id);
    g.addEventListener("click", pick);
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
    g.addEventListener("pointermove", (e) => { if (e.pointerType !== "touch") showTip(m.group.map((x) => x.tip).join(""), e.clientX, e.clientY); });
    g.addEventListener("pointerleave", hideTip);
    laneSvg.append(g);
  }
  wrap.append(laneSvg);
  // 各列
  const dots = [];
  const slot = pw / span;
  rows.forEach((r, k) => {
    const last = k === rows.length - 1;
    const H = PT + PH + (last ? AX : 4);
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, class: "lng-svg", role: "img",
      "aria-label": `${r.title}：${r.live.map((s) => s.name).join("、") || "沒有開著的線"}` });
    // 沒有資料的期間：淡色區塊
    for (const g of r.gaps || []) {
      if (g.b < n0 || g.a > n1) continue;
      const x0 = clampX(g.a), x1 = clampX(g.b + 1);
      const rect = sv("rect", { x: x0, y: PT, width: Math.max(0, x1 - x0), height: PH, class: "lng-gap" });
      rect.append(sv("title", {}, g.why));
      svg.append(rect);
    }
    for (const t of xt) if (t.year && (t.label || step === 1)) { const x = X(t.t); svg.append(sv("line", { x1: x, x2: x, y1: PT, y2: PT + PH, class: "lng-vgrid" })); }
    for (const t of r.ticks) {
      const y = Y(r, t);
      if (y < PT - 0.5 || y > PT + PH + 0.5) continue;
      svg.append(sv("line", { x1: ml, x2: ml + pw, y1: y, y2: y, class: r.zero && t === 0 ? "lng-zero" : "lng-grid" }));
      svg.append(sv("text", { x: ml - 8, y: y + 3.6, "text-anchor": "end" }, r.fa(t)));
    }
    if (sel && fin(sel.t2) && sel.t2 > sel.t) {            // 被選事件：事件日到谷底日的底色
      const x0 = clampX(sel.t), x1 = clampX(sel.t2);
      if (x1 > x0) svg.append(sv("rect", { x: x0, y: PT, width: x1 - x0, height: PH, class: "lng-sel-band" }));
    }
    for (const m of shown) if (!head(m).isSel) svg.append(sv("line", { x1: m.x, x2: m.x, y1: 0, y2: PT + PH, class: "lng-mk-line" }));
    // 年資料（估計值）：跨 12 個月的淡色寬長條＋誤差線；正負號不確定的畫成虛線空心並標「？」
    for (const a of r.annual || []) {
      if (a.b < n0 || a.a > n1) continue;
      const x0 = clampX(a.a) + 1, x1 = clampX(a.b + 1) - 1, y0 = Y(r, 0), y1 = Y(r, a.v), xc = (x0 + x1) / 2;
      svg.append(sv("rect", { x: x0, y: Math.min(y0, y1), width: Math.max(1, x1 - x0), height: Math.max(1, Math.abs(y1 - y0)),
        class: `lng-est${a.uncertain ? " lng-est-q" : ""}`, style: `--c:${r.series[0].color}` }));
      if (a.e > 0 && Math.abs(Y(r, a.v + a.e) - Y(r, a.v - a.e)) >= 3) svg.append(sv("line", { x1: xc, x2: xc, y1: Y(r, a.v + a.e), y2: Y(r, a.v - a.e), class: "lng-err" }));
      if (a.uncertain && x1 - x0 >= 8) svg.append(sv("text", { x: xc, y: Math.min(y0, y1) - 4, "text-anchor": "middle", class: "lng-q" }, "？"));
    }
    // 資料：長條或線
    for (const s of r.live) {
      if (r.kind === "bar") {
        const bw = Math.max(0.8, slot - (slot > 5 ? 2 : slot > 2.4 ? 0.7 : 0)), y0 = Y(r, 0);
        let d = "";
        for (let i = n0; i <= n1; i++) {
          const v = s.values[i];
          if (!fin(v)) continue;
          const x = X(i) + (slot - bw) / 2, y1 = Y(r, v);
          d += `M${x.toFixed(1)},${y0.toFixed(1)}V${y1.toFixed(1)}h${bw.toFixed(2)}V${y0.toFixed(1)}Z`;
        }
        if (d) svg.append(sv("path", { d, class: "lng-bars", "data-k": s.key, style: `fill:${s.color}` }));
      } else {
        let d = "", pen = false;
        for (let i = n0; i <= n1; i++) {
          const v = s.values[i];
          if (!fin(v)) { pen = false; continue; }
          d += `${pen ? "L" : "M"}${X(i + 0.5).toFixed(1)},${Y(r, v).toFixed(1)}`;
          pen = true;
        }
        if (d) svg.append(sv("path", { d, class: "lng-line", "data-k": s.key, style: `stroke:${s.color}`, "stroke-dasharray": s.dash || null }));
      }
    }
    // 空白區塊裡的原因（放得下哪一句用哪一句；橫的放不下就直排）
    for (const g of r.gaps || []) {
      if (g.b < n0 || g.a > n1) continue;
      const x0 = clampX(g.a), x1 = clampX(g.b + 1), w = x1 - x0;
      const flat = g.labels.find((t) => vzW(t, 11) <= w - 10);
      if (flat) svg.append(sv("text", { x: x0 + 5, y: PT + 13, class: "lng-gap-t" }, flat));
      else {
        const tall = g.labels.find((t) => vzW(t, 11) <= PH - 8);
        if (tall && w >= 13) svg.append(sv("text", { x: (x0 + x1) / 2, y: PT + 5, class: "lng-gap-t lng-gap-v" }, tall));
      }
    }
    if (r.empty) svg.append(sv("text", { x: ml + 8, y: PT + PH / 2, class: "lng-gap-t" }, r.live.length ? "這段期間沒有資料" : "這一列的線都關掉了（點上面的圖例打開）"));
    if (last) {
      svg.append(sv("line", { x1: ml, x2: ml + pw, y1: PT + PH, y2: PT + PH, class: "lng-axis" }));
      for (const t of xt) {
        const x = X(t.t);
        if (t.year) svg.append(sv("line", { x1: x, x2: x, y1: PT + PH, y2: PT + PH + 4, class: "lng-axis" }));
        if (t.label && x <= ml + pw - 8) svg.append(sv("text", { x, y: PT + PH + 17, "text-anchor": "middle", class: t.year ? "lng-yr" : null }, t.label));
      }
    }
    const rowDots = r.live.map((s) => { const c = sv("circle", { r: 3.5, class: "lng-dot", style: `fill:${s.color}`, visibility: "hidden" }); svg.append(c); return c; });
    dots.push(rowDots);
    const hit = sv("rect", { x: ml, y: PT, width: pw, height: PH, class: "hit" });
    svg.append(hit);
    hit.addEventListener("pointermove", (e) => { const i = at(idxAt(e.clientX)); if (narrow || e.pointerType === "touch") pin(i); else showTip(tipHTML(i), e.clientX, e.clientY); });
    hit.addEventListener("pointerleave", clear);
    hit.addEventListener("click", (e) => { pin(at(idxAt(e.clientX))); });
    // 這一列的標題與圖例（HTML，放在圖上面）
    const lg = lngLegend(r, cfg, host);
    wrap.append(h("div", { class: "lng-row", "data-row": r.id },
      h("div", { class: "lng-row-h" }, h("span", { class: "lng-row-t" }, r.title), lg), svg));
  });
  // 貫穿所有列的線：十字線、被選事件
  const cross = h("div", { class: "lng-cross", hidden: true, style: `top:${laneH}px;bottom:${AX}px` });
  wrap.append(cross);
  if (sel) {
    const sm = shown.find((m) => m.group.some((g) => g.isSel));
    wrap.append(h("div", { class: "lng-sel-line", "data-id": sel.id, style: `left:${X(sel.t).toFixed(1)}px;top:${sm ? markY(sm) + MR : laneH}px;bottom:${AX}px` }));
  }
  let cur = null;
  function idxAt(clientX) {
    const b = wrap.getBoundingClientRect();
    const px = (clientX - b.left) * (W / (b.width || W));
    return Math.max(n0, Math.min(n1, n0 + Math.floor(((px - ml) / pw) * span)));
  }
  function at(i) {
    i = Math.max(n0, Math.min(n1, i));
    cur = i;
    const x = X(i + 0.5);
    cross.style.left = `${x.toFixed(1)}px`; cross.hidden = false;
    rows.forEach((r, k) => r.live.forEach((s, j) => {
      const v = s.values[i], c = dots[k][j];
      if (!fin(v) || r.kind === "bar") { c.setAttribute("visibility", "hidden"); return; }
      c.setAttribute("cx", x); c.setAttribute("cy", Y(r, v)); c.setAttribute("visibility", "visible");
    }));
    return i;
  }
  function clear() { cross.hidden = true; dots.flat().forEach((c) => c.setAttribute("visibility", "hidden")); hideTip(); }
  const evAt = (i) => all.filter((m) => Math.floor(m.t) === i);
  const annAt = (r, i) => (r.annual || []).find((a) => i >= a.a && i <= a.b);
  const gapAt = (r, i) => (r.gaps || []).find((g) => i >= g.a && i <= g.b);
  function items(r, i) {                       // 這個月這一列要列出的數字
    const out = r.series.filter((s) => s.on).map((s) => ({ color: s.color, name: s.name, text: s.text(i), none: !fin(s.values[i]) }));
    const a = annAt(r, i);
    if (a) out.push({ color: r.series[0].color, name: `${a.y} 年（年度估計，不是官方金額）`, text: a.text, est: true });
    return out;
  }
  function tipHTML(i) {
    let html = `<div class="tip-h">${esc(M[i])}</div>`;
    for (const r of rows) {
      html += `<div class="lng-tip-g">${esc(r.short || r.title)}</div>` + items(r, i).map((x) => tipRow(x.color, x.name, esc(x.text))).join("");
      const g = gapAt(r, i);
      if (g && !annAt(r, i)) html += `<div class="tip-note">${esc(g.labels[g.labels.length - 1])}</div>`;
    }
    const ev = evAt(i);
    if (ev.length) html += `<div class="tip-note">${ev.map((m) => esc(`${m.rank ? `第 ${m.rank} 名 ` : ""}${m.name}（${m.date}）`)).join("<br>")}</div>`;
    return html;
  }
  function pin(i) {                            // 圖下方固定的那一塊（手機、鍵盤、點一下）
    if (!cfg.info) return;
    const ev = evAt(i);
    cfg.info.replaceChildren(h("div", { class: "lng-info-h" }, M[i], ev.length ? h("span", { class: "sub" }, ev.map((m) => `${m.rank ? `第 ${m.rank} 名 ` : ""}${m.name}（${m.date}）`).join("、")) : null),
      h("div", { class: "lng-info-g" }, rows.map((r) => h("div", { class: "lng-info-c" }, h("div", { class: "lng-info-t" }, r.short || r.title),
        items(r, i).map((x) => h("div", { class: `lng-info-r${x.est ? " lng-info-est" : ""}` }, h("i", { style: `background:${x.color}` }), h("span", {}, x.name), h("b", {}, x.text))),
        gapAt(r, i) && !annAt(r, i) ? h("div", { class: "lng-info-n" }, gapAt(r, i).why) : null))));
  }
  wrap.addEventListener("keydown", (e) => {
    if (e.target !== wrap) return;
    const keys = { ArrowLeft: -1, ArrowRight: 1, PageUp: -12, PageDown: 12, Home: -1e9, End: 1e9 };
    if (!(e.key in keys)) return;
    e.preventDefault();
    pin(at((cur ?? n1) + keys[e.key]));
  });
  wrap.addEventListener("blur", (e) => { if (e.target === wrap) clear(); });
  host.replaceChildren(wrap);
  host.dataset.i0 = String(n0); host.dataset.i1 = String(n1);
  host._at = (i) => { pin(at(i)); return tipHTML(i); };     // 給測試與外部呼叫：把十字線放到第 i 個月
}

/* 一列的圖例：≥ 2 條線才有；可以開關的是按鈕（aria-pressed），其餘是說明用的色塊 */
function lngLegend(r, cfg, host) {
  const extra = r.extra || [];
  if (r.series.length < 2 && !extra.length) return null;
  return h("div", { class: "legend lng-lg", role: "group", "aria-label": `${r.short || r.title} 的圖例` },
    r.series.map((s) => (s.toggle
      ? h("button", { class: "lg", type: "button", "aria-pressed": String(!!s.on), "data-k": s.key,
        title: s.on ? "點一下隱藏這條線" : "點一下顯示這條線",
        onclick: () => {
          cfg.onToggle(s.key, !s.on);
          host._render();
          const b = host.querySelector(`.lg[data-k="${s.key}"]`);
          if (b) b.focus();
        } }, h("i", { class: `lng-sw lng-sw-${r.kind === "bar" ? "bar" : s.dash ? "dash" : "line"}`, style: `--c:${s.color}` }), h("span", {}, s.name))
      : h("span", { class: "lg lng-lg-s" }, h("i", { class: `lng-sw lng-sw-${r.kind === "bar" ? "bar" : "line"}`, style: `--c:${s.color}` }), h("span", {}, s.name)))),
    extra.map((x) => h("span", { class: "lg lng-lg-s" }, h("i", { class: `lng-sw lng-sw-${x.kind}`, style: `--c:${x.color}` }), h("span", {}, x.name))));
}

/* ── 資料 → 列 ── */
function lngOn(key, dflt) { const o = LNG_ST.on || {}; return key in o ? !!o[key] : dflt; }
function lngMarketRows(S) {
  return S.markets.map((mk) => ({
    id: mk.id, title: mk.title, short: mk.name, scale: mk.scale, kind: "line",
    series: mk.series.map((s) => {
      const key = `${mk.id}.${s.id}`, unit = s.unit === "%" ? "%" : ` ${s.unit}`;
      return { key, name: s.name, color: lngVar((LNG_COLOR[mk.id] || {})[s.id] || "--s12"), dash: LNG_DASH[s.id] || null,
        values: mk.mode === "index" ? s.index : s.values, on: lngOn(key, s.on !== false), toggle: true,
        text: (i) => (mk.mode === "index"
          ? (fin(s.index[i]) ? `${lngFix(s.index[i], 1)}（原值 ${LNG_F.raw(s.values[i], s.dp)}${unit}）` : "—")
          : (fin(s.values[i]) ? `${lngFix(s.values[i], 2)}${unit}` : "—")) };
    }),
  }));
}
function lngTwRows(S) {
  return S.tw.rows.map((row) => {
    const multi = row.series.length > 1;
    const r = { id: row.id, short: row.name, scale: row.scale, kind: row.kind, zero: row.kind === "bar",
      title: `${row.name}（${row.unit}${row.kind === "bar" ? "，月合計" : ""}${row.scale === "log" ? "，對數軸" : ""}${row.id === "fx" ? "，往上＝新台幣貶值" : ""}${multi ? "，兩條線不拼接" : ""}）` };
    r.series = row.series.map((s) => {
      const key = `tw.${s.id}`;
      return { key, name: multi || row.kind === "bar" ? s.name : row.name, color: lngVar(LNG_COLOR.tw[s.id] || "--s12"), dash: null, values: s.values,
        on: multi ? lngOn(key, true) : true, toggle: multi,
        text: (i) => (!fin(s.values[i]) ? "—" : row.kind === "bar" ? LNG_F.yi(s.values[i], 0) : row.id === "margin" ? `${lngFix(s.values[i], 0)} 億` : LNG_F.raw(s.values[i], s.dp)) };
    });
    const ann = row.annual || [];
    if (ann.length) {
      // 年度估計畫成「全年合計 ÷ 12」：和右邊的月資料同一個刻度（面積＝全年合計），不另外開一個 Y 軸
      r.annual = ann.map((a) => ({ y: a.y, a: lngMi(S, `${a.y}-01`), b: lngMi(S, `${a.y}-12`), v: a.net / 12, e: a.err / 12, uncertain: !!a.sign_uncertain,
        text: `全年 ${lngSg(a.net, 0)} 億（誤差上限 ±${lngFix(a.err, 0)}）＝平均每月 ${lngSg(a.net / 12, 0)} 億${a.sign_uncertain ? "；正負號不確定" : ""}` }));
      r.extra = [{ kind: "est", color: r.series[0].color, name: `${ann[0].y}～${ann[ann.length - 1].y} 年度估計（由交易比重換算，不是官方金額；高度＝全年合計 ÷ 12）` },
        ...(ann.some((a) => a.sign_uncertain) ? [{ kind: "estq", color: r.series[0].color, name: "正負號不確定的年份（標「？」）" }] : [])];
      r.title = `${row.name}（${row.unit}；${ann[0].y}～${ann[ann.length - 1].y} 是年度估計換成平均每月）`;
    }
    r.gaps = (row.gaps || []).map((g) => {
      const a = lngMi(S, g.from), b = lngMi(S, g.to);
      const hasAnn = (r.annual || []).some((x) => x.b >= a && x.a <= b);
      const labels = /還沒有開放/.test(g.why) ? [`${g.from.slice(0, 4)} 年尚未開放`, "尚未開放"]
        : hasAnn ? ["這一段沒有月資料，只有年度估計（淡色寬長條）", "沒有月資料，只有年度估計", "只有年度估計"]
          : [g.why.split(/[：。]/)[0], "沒有資料"];
      return { a, b, why: g.why, labels };
    });
    return r;
  });
}
function lngMarks(S) {
  return S.events.list.filter((e) => e.main && e.rank && e.rank <= LNG_TOPN && e.ok).map((e) => lngMark(S, e));
}
function lngMark(S, e) {
  const tr = e.trough || {};
  return { id: e.id, t: lngT(S, e.date), t2: tr.date ? lngT(S, tr.date) : null, rank: e.rank, name: e.name, date: e.date,
    tip: `<div class="tip-h">${e.rank ? `第 ${e.rank} 名　` : ""}${esc(e.date)}</div><div><b>${esc(e.name)}</b></div>`
      + `<div class="tip-note">影響市值（到谷底）${esc(LNG_F.sys(tr.loss_bn))}，全球股市跌 ${esc(LNG_F.pct(tr.dd_pct))}</div>` };
}
function lngRange(S, sel) {      // 目前的期間 → 月份索引（含頭尾）
  const n = S.months.length;
  if (LNG_ST.range === "event" && sel && sel.t >= 0 && sel.t < n) { const m = Math.floor(sel.t); return [Math.max(0, m - 12), Math.min(n - 1, m + 24)]; }
  if (LNG_ST.range === "20" || LNG_ST.range === "10") return [Math.max(0, n - Number(LNG_ST.range) * 12), n - 1];
  return [0, n - 1];
}

/* ── ② 事件明細 ── */
function lngWinTable(e, tw) {
  const src = tw ? e.tw : e, w = src.w60, t = src.trough;
  if (!w || !t) return null;
  const amt = (o) => (tw ? LNG_F.twd(o.loss_yi) : LNG_F.sys(o.loss_bn));
  const day = (d, n) => (d ? [d, h("span", { class: "sub" }, `第 ${n} 個交易日`)] : "沒有跌破");
  const back = t.dd_pct === 0 ? "沒有跌破事件前收盤" : t.recovered ? ["已收回", h("span", { class: "sub" }, `${t.recover_date}・第 ${t.recover_day} 個交易日`)]
    : t.capped ? "看滿 3 年（756 個交易日）都沒有收回" : t.open ? "尚未收回，數字之後還會變" : "—";
  const p = tw ? "tw-" : "";
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data lng-win" },
    h("thead", {}, h("tr", {}, h("th", {}, tw ? "台股（加權指數）" : `全球股市（${e.index_name}）`), h("th", { class: "n" }, "60 日內"), h("th", { class: "n" }, "到谷底"))),
    h("tbody", {},
      h("tr", {}, h("td", {}, "跌幅"), h("td", { class: "n", "data-f": `${p}w-dd` }, LNG_F.pct(w.dd_pct)), h("td", { class: "n", "data-f": `${p}t-dd` }, LNG_F.pct(t.dd_pct))),
      h("tr", {}, h("td", {}, "影響市值"), h("td", { class: "n", "data-f": `${p}w-loss` }, amt(w)), h("td", { class: "n", "data-f": `${p}t-loss` }, amt(t))),
      tw ? null : h("tr", {}, h("td", {}, "占全球 GDP"), h("td", { class: "n", "data-f": "w-gdp" }, LNG_F.pct(w.gdp_pct)), h("td", { class: "n", "data-f": "t-gdp" }, LNG_F.pct(t.gdp_pct))),
      h("tr", {}, h("td", {}, "最低收盤日"), h("td", { class: "n" }, day(w.low_date, w.day)), h("td", { class: "n" }, day(t.date, t.day))),
      h("tr", {}, h("td", {}, "有沒有收回"), h("td", { class: "n lng-wrap" }, w.partial ? "事件後還沒滿 60 個交易日" : h("span", { class: "sub" }, "只看 60 個交易日")), h("td", { class: "n lng-wrap" }, back)))));
}
function lngDetail(S, e, act) {
  const E = S.events, byId = act.byId, t = e.trough || {}, w = e.w60 || {};
  const t0 = lngT(S, e.date), inAxis = t0 >= 0 && t0 < S.months.length;
  const box = h("div", { class: "lng-detail", "data-id": e.id });
  box.append(h("div", { class: "lng-d-h" },
    h("h4", {}, e.rank ? `第 ${e.rank} 名　` : "", e.name),
    h("span", { class: "sub" }, `${e.date}${e.approx ? "（概略日）" : ""}・${e.cat_name}・用的指數：${e.index_name}`)));
  if (e.note) box.append(h("p", { class: "lng-d-note" }, e.note));
  if (e.src === "extra" && e.url) box.append(h("p", { class: "lng-d-src" }, "事件出處（補充事件）：", h("a", { href: e.url, target: "_blank", rel: "noopener" }, "原文"),
    `　等級 ${E.quality_label[e.source_quality] || e.source_quality || "—"}`, e.quote ? h("q", {}, e.quote) : null));
  box.append(h("div", { class: "lng-d-act" },
    inAxis ? h("button", { class: "tool lng-go", type: "button", onclick: () => act.goAxis(e.id) }, "在時間軸上看（事件前 1 年～後 2 年）")
      : h("span", { class: "lng-d-na" }, `這個事件早於 ${S.start}，兩張時間軸從 ${S.start.slice(0, 4)} 年開始，標不出來。`),
    e.has_table ? h("button", { class: "tool lng-open", type: "button",
      onclick: () => { window.cesSel = e.id; window.gotoTab("scenario", () => { window.scView = "casestudy"; }); } }, "打開研究表（事件研究）") : null,
    h("button", { class: "tool", type: "button", onclick: () => act.select(null) }, "取消選取")));
  if (!e.ok) { box.append(h("p", { class: "lng-d-na" }, `全球股市的數字算不出來：${e.why || ""}`)); return box; }
  box.append(statTiles([
    { label: "事件前全球股市市值", value: h("span", { "data-f": "cap" }, LNG_F.sys(e.cap_pre_bn)), sub: `事件前收盤 ${e.pre_date}` },
    { label: "影響市值（到谷底）", value: LNG_F.sys(t.loss_bn), sub: `跌 ${LNG_F.pct(t.dd_pct)}・占全球 GDP ${LNG_F.pct(t.gdp_pct)}`, tone: "ok" },
    { label: "影響市值（60 日內）", value: LNG_F.sys(w.loss_bn), sub: `跌 ${LNG_F.pct(w.dd_pct)}・占全球 GDP ${LNG_F.pct(w.gdp_pct)}` },
    { label: "台股影響市值（到谷底）", value: e.tw && e.tw.ok ? LNG_F.twd(e.tw.trough.loss_yi) : "—", sub: e.tw && e.tw.ok ? `加權指數跌 ${LNG_F.pct(e.tw.trough.dd_pct)}` : (e.tw || {}).why || "" },
  ]));
  if (e.why) box.append(h("p", { class: "lng-d-na" }, e.why));
  if (t.open) box.append(h("p", { class: "ces-warn lng-open-warn" }, "這個事件還沒收回到事件前的水準，也還沒看滿 3 年：到谷底的數字之後還會變。"));
  const two = h("div", { class: "lng-two" }, lngWinTable(e, false));
  if (e.tw && e.tw.ok) two.append(h("div", {}, lngWinTable(e, true), h("p", { class: "note" }, `事件前台股市值 ${LNG_F.twd(e.tw.cap_pre_yi)}（事件前收盤 ${e.tw.pre_date}）。`)));
  else two.append(h("p", { class: "lng-d-na" }, `台股：${(e.tw || {}).why || "算不出來"}`));
  box.append(two);
  // 四大市場同期變動
  const mv = e.moves || {};
  box.append(h("h5", { class: "sub-h" }, `四大市場同期變動（事件後第 ${E.params.win} 個交易日的收盤，相對事件前收盤）`),
    h("div", { class: "lng-moves" }, E.moves.map((m) => h("div", { class: "lng-move", title: (mv.why || {})[m.id] || null },
      h("span", {}, m.name), fin(mv[m.id]) ? h("b", { class: dirClass(mv[m.id]) }, `${arrow(mv[m.id])} ${LNG_F.move(mv[m.id], m.unit)}`.trim()) : h("b", { class: "flat" }, "—"),
      !fin(mv[m.id]) && (mv.why || {})[m.id] ? h("span", { class: "sub" }, mv.why[m.id]) : null))));
  // 外部估計
  if ((e.ext || []).length) {
    box.append(h("h5", { class: "sub-h" }, `外部估計 ${e.ext.length} 筆（統計期間與範圍各不相同，只能並列參考，不能和系統估計直接比）`),
      h("ul", { class: "lng-ext" }, e.ext.map((x) => h("li", {},
        h("b", {}, fin(x.usd_bn) ? LNG_F.usd(x.usd_bn) : "沒有金額"),
        x.range_bn ? h("span", { class: "sub" }, `（${LNG_F.usd(x.range_bn[0])}～${LNG_F.usd(x.range_bn[1])}）`) : null,
        h("span", { class: "tag" }, `範圍：${x.scope_label || "見說明"}`),
        h("span", { class: "tag" }, `出處等級：${x.quality_label || x.source_quality || "—"}`),
        h("p", {}, x.what),
        h("p", { class: "lng-ext-s" }, x.period ? `統計期間：${x.period}。` : x.as_of ? `資料日期：${x.as_of}。` : "", "出處：",
          x.url ? h("a", { href: x.url, target: "_blank", rel: "noopener" }, x.source) : x.source),
        x.quote ? h("q", {}, x.quote) : null))));
  } else box.append(h("p", { class: "lng-d-na" }, "外部估計：沒有查到。"));
  // 同一段的其他事件
  if ((e.siblings || []).length) {
    box.append(h("h5", { class: "sub-h" }, `同一段行情的其他事件（谷底日相同，${e.siblings.length} 個；這一段只算在「${e.name}」名下）`),
      h("ul", { class: "lng-sib" }, e.siblings.map((id) => byId[id]).filter(Boolean).map((s) => h("li", {}, `${s.date}　${s.name}`,
        h("span", { class: "sub" }, s.trough ? `從這天起算：跌 ${LNG_F.pct(s.trough.dd_pct)}、${LNG_F.sys(s.trough.loss_bn)}` : "")))));
  }
  // 每個數字怎麼來的（後端產生的計算說明）
  const calc = e.calc || {};
  const lab = { cap: "事件前全球市值", w60: "60 日內", trough: "到谷底", gdp: "占全球 GDP", tw: "台股" };
  const keys = Object.keys(lab).filter((k) => calc[k]);
  if (keys.length) box.append(h("h5", { class: "sub-h" }, "這些數字怎麼來的（來源與算式）"),
    h("ul", { class: "lng-calc" }, keys.map((k) => h("li", {}, h("b", {}, `${lab[k]}：`), calc[k]))));
  return box;
}

/* ── ③ 外資 1991～2003 年度估計的小圖（一年一列的橫條；另一個刻度：億元／年） ── */
function lngAnnual(row) {
  const ann = row.annual || [];
  if (!ann.length) return null;
  const lo = Math.min(0, ...ann.map((a) => a.net - a.err)), hi = Math.max(0, ...ann.map((a) => a.net + a.err)), sp = (hi - lo) || 1;
  const P = (v) => ((v - lo) / sp) * 100;
  const list = h("div", { class: "lng-ann", role: "list", "data-n": String(ann.length) }, ann.map((a) => {
    const x0 = P(Math.min(0, a.net)), x1 = P(Math.max(0, a.net));
    return h("div", { class: `lng-ann-r${a.sign_uncertain ? " lng-ann-q" : ""}`, role: "listitem",
      title: `${a.y} 年：買進 ${lngFix(a.buy, 0)} 億、賣出 ${lngFix(a.sell, 0)} 億；換算用的成交金額 ${lngFix(a.turnover_yi, 0)} 億（${a.turnover_basis_label}）` },
    h("span", { class: "lng-ann-y" }, String(a.y)),
    h("span", { class: "lng-ann-t" },
      h("i", { class: "lng-ann-0", style: `left:${P(0).toFixed(2)}%` }),
      h("i", { class: "lng-ann-b", style: `left:${x0.toFixed(2)}%;width:${Math.max(0.4, x1 - x0).toFixed(2)}%` }),
      a.err > 0 ? h("i", { class: "lng-ann-e", style: `left:${P(a.net - a.err).toFixed(2)}%;width:${(P(a.net + a.err) - P(a.net - a.err)).toFixed(2)}%` }) : null),
    h("span", { class: "lng-ann-v" }, h("b", {}, lngSg(a.net, 0)), ` ±${lngFix(a.err, 0)}`),
    a.sign_uncertain ? h("span", { class: "lng-ann-w" }, h("b", {}, "正負號不確定："), a.sign_why || "") : null);
  }));
  const tbl = h("div", { class: "tbl-wrap" }, h("table", { class: "data lng-ann-tbl" },
    h("thead", {}, h("tr", {}, h("th", {}, "年"), h("th", { class: "n" }, "買賣超", h("span", { class: "sub" }, "億元")), h("th", { class: "n" }, "誤差上限"),
      h("th", { class: "n" }, "買進"), h("th", { class: "n" }, "賣出"), h("th", { class: "n" }, "成交金額", h("span", { class: "sub" }, "億元，單邊")), h("th", {}, "出處"))),
    h("tbody", {}, ann.map((a) => h("tr", {}, h("td", {}, String(a.y), a.sign_uncertain ? h("span", { class: "sub" }, "正負號不確定") : null),
      h("td", { class: "n" }, lngSg(a.net, 0)), h("td", { class: "n" }, `±${lngFix(a.err, 0)}`), h("td", { class: "n" }, lngFix(a.buy, 0)), h("td", { class: "n" }, lngFix(a.sell, 0)),
      h("td", { class: "n" }, lngFix(a.turnover_yi, 0)),
      h("td", { class: "lng-wrap" }, a.url ? h("a", { href: a.url, target: "_blank", rel: "noopener" }, `${a.edition} 年版年報`) : `${a.edition} 年版年報`,
        a.url_turnover ? [" × ", h("a", { href: a.url_turnover, target: "_blank", rel: "noopener" }, "成交金額")] : null))))));
  return h("div", { class: "lng-ann-box" },
    h("h4", { class: "lng-ann-h" }, `外資買賣超 ${ann[0].y}～${ann[ann.length - 1].y}：年度估計`,
      h("span", { class: "sub" }, `${row.annual_unit}／年；由證交所年報的交易比重換算，不是官方金額。細線＝誤差上限（±）。這張圖的刻度是「一整年」，和上面時間軸的「每月」不同。`)),
    list,
    moreBox("看數字與每年的出處", tbl),
    (row.annual_method || []).length ? moreBox("年度估計怎麼算的", h("ul", { class: "lng-notes" }, row.annual_method.map((t) => h("li", {}, t)))) : null);
}

/* 看數字：每年 12 月與最新一個月（點開才建表） */
function lngNums(S, rows, label) {
  const box = moreBox(label);
  box.classList.add("lng-nums");
  box.addEventListener("toggle", () => {
    const body = box.querySelector(".more-b");
    if (!box.open || body.childElementCount) return;
    const n = S.months.length, idx = [];
    for (let i = n - 1; i >= 0; i--) if (i === n - 1 || S.months[i].endsWith("-12")) idx.push(i);
    const cols = rows.flatMap((r) => r.series.map((s) => ({ r, s })));
    body.append(h("div", { class: "tbl-wrap" }, h("table", { class: "data lng-nums-t" },
      h("thead", {}, h("tr", {}, h("th", {}, "月份"), cols.map((c) => h("th", { class: "n" }, c.s.name, h("span", { class: "sub" }, c.r.short || ""))))),
      h("tbody", {}, idx.map((i) => h("tr", {}, h("td", { class: "n" }, S.months[i]), cols.map((c) => h("td", { class: "n" }, c.s.text(i)))))))));
  });
  return box;
}

/* ── 分頁 ── */
TABS.long = lazyTab("long", (root) => {
  const S = GFD.longview;
  const title = "時間軸：四大市場、重大事件、台股";
  if (!S || !S.months || !S.months.length || !S.events || !S.tw) {
    root.replaceChildren(tabHead(title),
      h("p", { class: "empty" }, "時間軸還沒有資料（先執行 python3 -m gfd.longview --build，或 python3 gfd.py analyze）。"));
    return;
  }
  const E = S.events, byId = {};
  for (const e of E.list) byId[e.id] = e;
  if (LNG_ST.range == null) LNG_ST.range = store.get("lng:range", "all");
  if (!LNG_RANGES.some(([k]) => k === LNG_ST.range) || (LNG_ST.range === "event" && !LNG_ST.sel)) LNG_ST.range = "all";
  if (LNG_ST.sort == null) LNG_ST.sort = store.get("lng:sort", "loss");
  if (!E.orders[LNG_ST.sort]) LNG_ST.sort = "loss";
  if (LNG_ST.on == null) LNG_ST.on = store.get("lng:on", {}) || {};
  if (LNG_ST.sel && !byId[LNG_ST.sel]) LNG_ST.sel = null;
  const marks = lngMarks(S);
  const selMark = () => (LNG_ST.sel && byId[LNG_ST.sel].ok ? { ...lngMark(S, byId[LNG_ST.sel]), isSel: true } : null);
  const selInAxis = () => { const m = selMark(); return !!m && m.t >= 0 && m.t < S.months.length; };
  const onToggle = (key, on) => { LNG_ST.on[key] = on; store.set("lng:on", LNG_ST.on); };

  root.replaceChildren(tabHead(title,
    `${S.start}～${S.end} 的月資料放在同一條時間軸上；重大事件從 ${E.params.since.slice(0, 4)} 年起，共 ${E.n} 個、歸成 ${E.n_main} 段行情，依影響市值排序。選了事件之後，兩張時間軸都會標出它。`));
  const g = h("div", { class: "grid" });
  root.append(g);

  // 兩張時間軸（① ③）共用：期間、被選事件
  const charts = [];
  function makeChart(id, label, rowsOf) {
    const chips = h("div", { class: "chips lng-range", role: "group", "aria-label": "期間" });
    const note = h("p", { class: "lng-selnote", role: "status" });
    const plot = h("div", { class: "chart lng-plot", "data-chart": id });
    const info = h("div", { class: "lng-info", role: "status", "aria-live": "polite" },
      h("p", { class: "muted" }, "滑過或點圖上任一個月，看那個月每條線的數字（鍵盤：先點圖，再按左右方向鍵逐月移動）。"));
    const drawChips = () => chips.replaceChildren(h("span", { class: "lab" }, "期間"), ...LNG_RANGES.map(([k, lab]) => {
      const off = k === "event" && !selInAxis();
      return h("button", { class: "chip", type: "button", "aria-pressed": String(k === LNG_ST.range), "data-r": k, disabled: off,
        title: off ? "先在下面的事件表選一個 1990 年以後的事件" : null, onclick: () => setRange(k) }, lab);
    }));
    const drawNote = () => {
      const e = LNG_ST.sel ? byId[LNG_ST.sel] : null;
      if (!e) { note.replaceChildren(); note.hidden = true; return; }
      note.hidden = false;
      const m = selMark(), [i0, i1] = lngRange(S, m);
      const where = !m || m.t < 0 ? `早於 ${S.start}，這張圖標不出來` : m.t < i0 || m.t >= i1 + 1 ? "不在目前的期間裡（換成「全期」或「所選事件前 1 年～後 2 年」就看得到）"
        : `直線＝事件日${e.trough && e.trough.date ? `，底色＝到谷底日 ${e.trough.date}` : "（沒有跌破事件前收盤，沒有底色）"}`;
      note.replaceChildren(h("i", { class: "lng-selsw", "aria-hidden": "true" }), h("b", {}, `所選事件：${e.rank ? `第 ${e.rank} 名　` : ""}${e.name}（${e.date}）`), `　${where}　`,
        h("button", { class: "tool", type: "button", onclick: () => select(null) }, "取消選取"));
    };
    const render = () => {
      const m = selMark(), [i0, i1] = lngRange(S, m);
      lngPanels(plot, { S, i0, i1, rows: rowsOf(), marks, sel: m, info, label, onPick: (eid) => select(eid), onToggle });
    };
    const c = { id, chips, note, plot, info, drawChips, drawNote, render };
    charts.push(c);
    drawChips(); drawNote();
    return c;
  }
  function refreshCharts() { for (const c of charts) { c.drawChips(); c.drawNote(); if (c.plot._render) c.plot._render(); } }
  function setRange(k) {
    LNG_ST.range = k;
    if (k !== "event") store.set("lng:range", k);
    refreshCharts();
  }
  function select(id) {
    LNG_ST.sel = id && id !== LNG_ST.sel ? id : null;     // 再點一次同一個事件＝取消選取
    if (!LNG_ST.sel && LNG_ST.range === "event") LNG_ST.range = store.get("lng:range", "all");
    if (LNG_ST.sel && LNG_ST.range === "event" && !selInAxis()) LNG_ST.range = store.get("lng:range", "all");
    if (LNG_ST.sel && !LNG_ST.all && E.orders[LNG_ST.sort].indexOf(LNG_ST.sel) >= LNG_FIRST) LNG_ST.all = true;
    const back = id && tblHost.contains(document.activeElement) ? id : null;     // 表格整個重畫：用鍵盤點的話把焦點放回同一列
    drawTable();
    if (back) { const b = tblHost.querySelector(`tr.lng-ev-r[data-id="${back}"] .rowbtn`); if (b) b.focus(); }
    refreshCharts();
  }
  function goAxis(id) {
    LNG_ST.sel = id; LNG_ST.range = "event";
    drawTable(); refreshCharts();
    jumpTo(c1.el);
  }

  // ① 四大市場
  const c1 = card({ title: "① 四大市場：股市、債市、匯市、商品", span: 12,
    sub: `四列共用同一條時間軸（${S.start} 起，月資料）。最上面一排帶數字的圓圈＝影響市值前 ${LNG_TOPN} 名的事件（數字是名次），點圓圈選那個事件。圖例可以點，開關一條線。` });
  c1.el.classList.add("lng-card"); c1.el.id = "lng-markets";
  const ch1 = makeChart("markets", "四大市場時間軸", () => lngMarketRows(S));
  c1.tools.append(ch1.chips);
  c1.body.append(ch1.note, ch1.plot, ch1.info,
    h("p", { class: "note lng-basis" }, S.basis_note, " 股市與商品用對數軸（同樣的垂直距離＝同樣的漲跌倍數）；匯市往上＝美元升值；債市是殖利率（%），不指數化。"),
    lngNums(S, lngMarketRows(S), "看數字（每年 12 月與最新一個月）"));

  // ② 重大事件
  const c2 = card({ title: `② 重大事件：依影響市值排序（${E.n_main} 段行情）`, span: 12,
    sub: `影響市值＝事件前全球股市市值 × 全球股市跌幅（每個事件都用同一套算法）。每週討論一個，週次＝名次。點一列看明細，兩張時間軸會標出那個事件。` });
  c2.el.classList.add("lng-card"); c2.el.id = "lng-events";
  const sortChips = h("div", { class: "chips lng-sort", role: "group", "aria-label": "排序" });
  const tblHost = h("div", { class: "lng-ev-host" });
  const moreBtn = h("button", { class: "tool lng-all", type: "button", onclick: () => { LNG_ST.all = !LNG_ST.all; drawTable(); } });
  const today = new Date(), iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const isThisWeek = (e) => { if (!e.week_start) return false; const a = new Date(`${e.week_start}T00:00:00`), b = new Date(a); b.setDate(b.getDate() + 7); return iso(today) >= iso(a) && iso(today) < iso(b); };
  const sched = E.schedule || {};
  function drawTable() {
    const key = LNG_ST.sort, order = E.orders[key] || [];
    const list = LNG_ST.all ? order : order.slice(0, LNG_FIRST);
    sortChips.replaceChildren(h("span", { class: "lab" }, "排序"), ...LNG_SORTS.map(([k, lab]) => h("button", { class: "chip", type: "button", "aria-pressed": String(k === key), "data-s": k,
      onclick: () => { LNG_ST.sort = k; store.set("lng:sort", k); drawTable(); } }, lab)));
    const barKey = key === "gdp" ? "gdp" : key === "loss60" ? "loss60" : "loss";
    const val = { loss: (e) => (e.trough || {}).loss_bn, gdp: (e) => (e.trough || {}).gdp_pct, loss60: (e) => (e.w60 || {}).loss_bn };
    const max = Math.max(1e-9, ...order.map((id) => val[barKey](byId[id]) || 0));
    const cell = (k, text, e, lbl) => h("td", { class: `n lng-c-${k}`, "data-l": lbl }, h("span", { class: "lng-num" }, text),
      k === barKey ? h("span", { class: "lng-bar", "data-k": k, "aria-hidden": "true" }, h("i", { style: `width:${(100 * (val[k](e) || 0) / max).toFixed(1)}%` })) : null);
    const body = h("tbody", {});
    for (const id of list) {
      const e = byId[id], t = e.trough || {}, w = e.w60 || {}, on = id === LNG_ST.sel, x = e.ext_max;
      const tr = h("tr", { class: `lng-ev-r${on ? " lng-on" : ""}`, "data-id": id, onclick: (ev) => { if (!ev.target.closest("a")) select(id); } },
        h("td", { class: "n lng-c-rk" }, h("b", {}, String(e.rank ?? "—")),
          e.done ? h("span", { class: "pill pill-neutral" }, "已討論")
            : sched.start && e.week ? h("span", { class: "sub" }, `第 ${e.week} 週`, e.week_start ? `・${e.week_start.slice(5)} 起` : "", isThisWeek(e) ? h("span", { class: "pill pill-warn" }, "本週") : null) : null),
        h("td", { class: "lng-c-dt" }, e.date, e.approx ? h("span", { class: "sub" }, "概略日") : null),
        h("td", { class: "lng-c-ev" }, h("button", { class: "rowbtn", type: "button", "aria-expanded": String(on) }, e.name),
          h("span", { class: "sub" }, e.cat_name, (e.siblings || []).length ? `・同段另有 ${e.siblings.length} 個事件` : "",
            t.open ? "・尚未收回，之後還會變" : t.capped ? "・3 年內沒有收回" : "")),
        e.ok ? h("td", { class: "n lng-c-dd", "data-l": "跌幅" }, LNG_F.pct(t.dd_pct), h("span", { class: "sub" }, t.date ? `谷底 ${t.date}` : "沒有跌破")) : h("td", { class: "lng-c-dd lng-wrap", "data-l": "跌幅" }, `算不出來：${e.why || ""}`),
        cell("loss", LNG_F.tn(t.loss_bn), e, "影響市值（兆）"),
        cell("gdp", LNG_F.pct(t.gdp_pct), e, "占 GDP"),
        cell("loss60", LNG_F.tn(w.loss_bn), e, "60 日內（兆）"),
        h("td", { class: "lng-c-ext", "data-l": "外部估計" }, x ? [h("span", { class: "lng-num" }, fin(x.usd_bn) ? LNG_F.usd(x.usd_bn) : "有說明、沒有金額"),
          h("span", { class: "sub" }, `${x.scope_label || "範圍見明細"}・出處：${x.quality_label || "—"}${e.ext_n > 1 ? `・共 ${e.ext_n} 筆` : ""}`)] : h("span", { class: "muted" }, "—")));
      body.append(tr);
      if (on) body.append(h("tr", { class: "lng-det" }, h("td", { colspan: 8 }, lngDetail(S, e, { byId, goAxis, select }))));
    }
    tblHost.replaceChildren(h("table", { class: "data lng-ev", "data-sort": key },
      h("thead", {}, h("tr", {}, h("th", { class: "n" }, "名次", h("span", { class: "sub" }, "＝第幾週")), h("th", {}, "日期"), h("th", {}, "事件", h("span", { class: "sub" }, "類別")),
        h("th", { class: "n" }, "全球股市跌幅", h("span", { class: "sub" }, "到谷底")), h("th", { class: "n" }, "影響市值", h("span", { class: "sub" }, "到谷底，兆美元")),
        h("th", { class: "n" }, "占全球 GDP", h("span", { class: "sub" }, "到谷底")), h("th", { class: "n" }, "60 日內", h("span", { class: "sub" }, "兆美元")),
        h("th", {}, "外部估計", h("span", { class: "sub" }, "金額最大的一筆・範圍・出處等級")))), body));
    moreBtn.textContent = LNG_ST.all ? `只看前 ${LNG_FIRST} 個` : `顯示全部 ${order.length} 個`;
    moreBtn.hidden = order.length <= LNG_FIRST;
  }
  const zero = E.orders.loss.filter((id) => ((byId[id].trough || {}).dd_pct || 0) === 0).length;
  c2.body.append(
    h("div", { class: "lng-limits", role: "note" }, h("b", {}, "先看限制（這些數字要這樣讀）"), h("ul", {}, (E.limits || []).map((t) => h("li", {}, t)))),
    h("p", { class: "lng-sched" }, sched.start ? `每週討論一個：第 1 週從 ${sched.start} 開始，還要 ${sched.weeks} 週。` : `每週討論一個，照名次往下排，共 ${sched.weeks ?? E.n_main} 週（還沒設定開始日，所以不列日期）。`,
      (sched.done || []).length ? `已討論 ${sched.done.length} 個。` : "", zero ? `最後 ${zero} 個事件之後全球股市沒有跌破事件前收盤，影響市值是 0。` : ""),
    sortChips, tblHost, moreBtn,
    moreBox(`怎麼算的（${(E.rules || []).length} 條規則）`, h("ul", { class: "lng-notes" }, (E.rules || []).map((t) => h("li", {}, t)))));
  drawTable();

  // ③ 台股
  const c3 = card({ title: "③ 台股 1990 年至今：加權指數、外資買賣超、美元兌新台幣、融資餘額", span: 12,
    sub: "四列共用同一條時間軸，期間與事件標記和上面那張圖連動。外資買賣超的月資料從 2004-04 開始；更早的期間在圖上用淡色區塊標出原因。" });
  c3.el.classList.add("lng-card"); c3.el.id = "lng-tw";
  const ch3 = makeChart("tw", "台股時間軸", () => lngTwRows(S));
  const fRow = S.tw.rows.find((r) => r.id === "foreign") || {};
  const gapWhy = (fRow.gaps || []).map((x) => h("li", { class: "lng-gap-why" }, `外資買賣超 ${x.from}～${x.to}：${x.why}`));
  c3.tools.append(ch3.chips);
  c3.body.append(ch3.note, ch3.plot, ch3.info, lngAnnual(fRow) || "",
    h("ul", { class: "lng-notes lng-tw-notes" }, gapWhy, (S.tw.notes || []).map((t) => h("li", {}, t))),
    h("p", { class: "lng-link" }, h("button", { class: "tool", type: "button", onclick: () => window.gotoTab("twmarket") }, "到「台股」分頁看 2016 年起的逐日資料 →")),
    lngNums(S, lngTwRows(S), "看數字（每年 12 月與最新一個月）"));

  const jump = h("nav", { class: "lng-jump chips", "aria-label": "跳到這一段" }, h("span", { class: "lab" }, "跳到"),
    [["① 四大市場", c1], ["② 重大事件", c2], ["③ 台股", c3]].map(([lab, c]) => h("button", { class: "chip", type: "button", onclick: () => jumpTo(c.el) }, lab)));
  g.before(jump);
  g.append(c1.el, c2.el, c3.el);

  // 來源與資料品質（點開）
  const q = S.quality || {}, qt = q.tw || {};
  const over = (q.recon || []).filter((x) => x.n_over > 0);
  g.append(h("div", { class: "span-12" }, moreBox("來源與資料品質",
    h("div", { class: "tbl-wrap" }, h("table", { class: "data lng-src" },
      h("thead", {}, h("tr", {}, h("th", {}, "來源"), h("th", {}, "用在哪裡"), h("th", {}, "抓取日"))),
      h("tbody", {}, (S.sources || []).map((s) => h("tr", {}, h("td", { class: "lng-wrap" }, s.url ? h("a", { href: s.url, target: "_blank", rel: "noopener" }, s.name) : s.name, s.note ? h("span", { class: "sub" }, s.note) : null),
        h("td", { class: "lng-wrap" }, s.used), h("td", {}, s.fetched || "—")))))),
    h("ul", { class: "lng-notes" },
      h("li", {}, `和系統既有月資料對帳（${q.recon_from || ""} 起同一個月）：${(q.recon || []).length} 條序列裡，差超過 ${q.recon_thr}% 的有 ${over.length} 條`
        + (over.length ? `（${over.map((x) => `${x.id} ${x.n_over} 個月`).join("、")}）。` : "。")),
      h("li", {}, `外資月報表 ${qt.bfi_month_cached ?? "—"}／${qt.bfi_month_expected ?? "—"} 份；證交所融資 ${qt.margin_months ?? "—"} 個月（${qt.margin_first || "—"}～${qt.margin_last || "—"}）；外資年度估計 ${(qt.annual || {}).n ?? 0} 年。`),
      (q.warnings || []).map((t) => h("li", {}, t))))));

  mount(ch1.plot, ch1.render);
  mount(ch3.plot, ch3.render);
});
