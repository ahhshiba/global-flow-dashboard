"use strict";
/* 對沖基金業整體：五大市場放了多少（2026-11-27，gfd/hfagg.py）
   (a)「熱錢部位」分頁一張卡（錨點 #hfagg）：OFR Form PF 合計的五大市場（多／空／淨占淨資產）＋利率衍生品、聯準會資產負債表比例、策略分群、規模分群、11 家歸群；
   (b) 機構檔案分頁每家一段「同類基金合計」（window.PROF_EXTRA_SECTIONS，id peer）。
   資料＝GFD.hfagg（延後載入鍵 hfagg；公開版 docs/data/hfagg.json、本機版同頁 JSON 區塊）。這個檔自己載入（不經 applyLazy），純 SVG。
   網址 #hfagg：打開熱錢部位分頁並捲到這張卡（分頁路由只認分頁 id，所以在這裡先把 #hfagg 換成 #cot）。 */

let HF_P = null;
function hfNeed() {
  if (GFD.hfagg !== undefined) return Promise.resolve(GFD.hfagg);
  if (HF_P) return HF_P;
  const src = (typeof LAZY !== "undefined" && LAZY) ? LAZY.hfagg : null;
  if (!src) { GFD.hfagg = null; return Promise.resolve(null); }
  HF_P = (src[0] === "#"
    ? new Promise((ok) => setTimeout(ok, 0)).then(() => { const el = document.getElementById(src.slice(1)); return el ? JSON.parse(el.textContent) : null; })
    : fetch(src).then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); }))
    .then((v) => { GFD.hfagg = v; return v; }, (err) => { HF_P = null; throw err; });
  return HF_P;
}

// 多／空：熱錢部位分頁裡用那一頁的方向雙色（--cot-up 賭漲＝金、--cot-dn 賭跌＝青；規格 HS1），機構檔案分頁沒有這兩個變數、照舊藍／橘
const HF_COL = { long: "var(--cot-up, var(--s1))", short: "var(--cot-dn, var(--s2))", a: "var(--s3)", b: "var(--s7)" };
const HF_MAIN = ["equity", "bonds", "fx"];   // 熱錢部位分頁預設只攤開這三列，其餘收進「進階」（規格 HS1）
const HF_STRAT_COL = ["var(--s1)", "var(--s2)", "var(--s3)", "var(--s4)", "var(--s5)", "var(--s6)", "var(--s7)", "var(--s8)", "var(--s12)"];
/* 四捨五入規則同 gfd/hfagg.py（ROUND_HALF_UP，.x5 進位、負數往離 0 的方向）：不用 toFixed（二進位誤差會讓 4.85 變 4.8），
   而是對 JSON 數字的最短十進位字串做進位。site.json 的比例存到小數 10 位，所以和 Python 句子裡的數字一致。 */
function hfRound(v, d) {
  if (!fin(v)) return null;
  const a = Math.abs(v);
  let str = String(a);
  if (/e/i.test(str)) str = a.toFixed(12);
  const [ip, fp0 = ""] = str.split(".");
  const fp = fp0.padEnd(d + 1, "0");
  const digits = (ip + fp.slice(0, d)).split("").map(Number);
  if (fp[d] >= "5") {
    let k = digits.length - 1;
    while (k >= 0 && digits[k] === 9) { digits[k] = 0; k--; }
    if (k < 0) digits.unshift(1); else digits[k]++;
  }
  let out = digits.join("");
  if (d) out = out.slice(0, out.length - d) + "." + out.slice(out.length - d);
  out = out.replace(/^0+(?=\d)/, "");
  return (v < 0 && /[1-9]/.test(out) ? "-" : "") + out;
}
const hfN = (v, d = 1) => { const r = hfRound(v, d); if (r == null) return "—"; const [a, b] = r.split("."); return a.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + (b != null ? "." + b : ""); };
const hfP = (v, d = 1) => (fin(v) ? `${hfRound(v, d)}%` : "—");
const hfScaled = (v, div, d) => (fin(v) ? hfN(Number((v / div).toPrecision(12)), d) : "—");   // 除法後先收掉浮點尾巴再進位
const hfT = (v) => (fin(v) ? `${hfScaled(v, 1e12, 2)} 兆美元` : "—");
const hfB = (v) => hfScaled(v, 1e9, 0);
/* 「2026Q2」→「2026 年第 2 季」（預設畫面用；進階裡的表照原樣） */
const hfQPlain = (q) => String(q || "").replace(/^(\d{4})Q([1-4])$/, "$1 年第 $2 季");
const hfQ = (d) => `${d.slice(0, 4)}Q${Math.floor((Number(d.slice(5, 7)) + 2) / 3)}`;
const hfX = (d) => Number(d.slice(0, 4)) + (Number(d.slice(5, 7)) - 1.5) / 12;
const hfUnavailable = (why) => h("p", { class: "empty hf-na" }, "資料暫時取不到", why ? `（${why}）` : "", "。");

/* 折線：橫軸時間、縱軸比例（從 0 起，含負值時含 0）。lines＝[{name, values, color, dash}]；滑過顯示那一季的數字 */
function hfChart(host, dates, lines, o = {}) {
  const unit = o.unit ?? "%", nd = o.nd ?? 1;
  const xs = dates.map(hfX), n = dates.length;
  let lo = 0, hi = -Infinity;
  for (const l of lines) for (const v of l.values || []) if (fin(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
  if (!isFinite(hi)) { host.replaceChildren(h("p", { class: "muted" }, "沒有資料")); return; }
  const t = linTicks(lo, hi, o.ticks || 4);
  const W = Math.max(260, host.clientWidth || 600), H = o.height || (W < 560 ? 150 : 170);
  // o.yTitle：縱軸名稱（轉 90 度放在刻度左邊）；有它時橫軸下面也寫「年份」（規格 HS1：軸名用白話）。沒有時照舊（機構檔案分頁）
  const yT = o.yTitle ? 16 : 0, xT = o.yTitle ? 14 : 0;
  const ml = Math.max(...t.ticks.map((v) => fmtAxis(v).length)) * 6.9 + 18 + yT, mr = 8, mt = 8, mb = 22 + xT, pw = W - ml - mr, ph = H - mt - mb;
  const X = (x) => ml + ((x - xs[0]) / ((xs[n - 1] - xs[0]) || 1)) * pw;
  const Y = (v) => mt + (1 - (v - t.min) / ((t.max - t.min) || 1)) * ph;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", class: "hf-chart",
    "aria-label": `${o.label || "折線"}：${hfQ(dates[0])}～${hfQ(dates[n - 1])}，${lines.map((l) => l.name).join("、")}（${unit === "%" ? "%" : unit.trim()}）` });
  for (const v of t.ticks) {
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(v), y2: Y(v), style: `stroke:${v === 0 ? "var(--line-strong)" : "var(--grid)"};stroke-width:1` }));
    svg.append(sv("text", { x: ml - 6, y: Y(v) + 3.5, "text-anchor": "end" }, fmtAxis(v) + (unit === "%" ? "%" : "")));
  }
  const y0 = Math.floor(xs[0]) + 1, y1 = Math.floor(xs[n - 1]), step = W < 560 ? 4 : 2;
  for (let y = y0; y <= y1; y++) {
    if ((y - y0) % step) continue;
    svg.append(sv("text", { x: X(y), y: H - 6 - xT, "text-anchor": "middle" }, String(y)));
  }
  if (o.yTitle) {
    svg.append(sv("text", { transform: `translate(11,${(mt + ph / 2).toFixed(1)}) rotate(-90)`, "text-anchor": "middle", class: "hf-axt" }, o.yTitle),
      sv("text", { x: ml + pw / 2, y: H - 3, "text-anchor": "middle", class: "hf-axt" }, "年份"));
  }
  for (const l of lines) {
    let d = "", pen = false;
    l.values.forEach((v, i) => { if (!fin(v)) { pen = false; return; } d += `${pen ? "L" : "M"}${X(xs[i]).toFixed(1)},${Y(v).toFixed(1)}`; pen = true; });
    if (d) svg.append(sv("path", { d, class: "hf-line", style: `stroke:${l.color}${l.dash ? ";stroke-dasharray:4 3" : ""}` }));
  }
  const cross = sv("line", { y1: mt, y2: mt + ph, class: "hf-cross", visibility: "hidden" });
  const hit = sv("rect", { x: ml, y: mt, width: pw, height: ph, class: "hit", tabindex: 0, "aria-label": `${o.label || "折線"}：左右方向鍵逐季查看` });
  svg.append(cross, hit);
  let cur = n - 1;
  const at = (i, cx, cy) => {
    cur = Math.max(0, Math.min(n - 1, i));
    const x = X(xs[cur]);
    cross.setAttribute("x1", x); cross.setAttribute("x2", x); cross.setAttribute("visibility", "visible");
    const html = `<div class="tip-h">${hfQ(dates[cur])}</div>` + lines.map((l) => tipRow(l.color, l.name, fin(l.values[cur]) ? `${hfRound(l.values[cur], nd)}${unit}` : "—")).join("");
    const b = svg.getBoundingClientRect();
    showTip(html, cx ?? b.left + (x / W) * b.width, cy ?? b.top + 20);
  };
  const nearest = (cx) => { const b = svg.getBoundingClientRect(); const px = ((cx - b.left) / b.width) * W; let best = 0; xs.forEach((x, i) => { if (Math.abs(X(x) - px) < Math.abs(X(xs[best]) - px)) best = i; }); return best; };
  const off = () => { cross.setAttribute("visibility", "hidden"); hideTip(); };
  hit.addEventListener("pointermove", (e) => at(nearest(e.clientX), e.clientX, e.clientY));
  hit.addEventListener("pointerdown", (e) => at(nearest(e.clientX), e.clientX, e.clientY));
  hit.addEventListener("pointerleave", off); hit.addEventListener("blur", off);
  hit.addEventListener("keydown", (e) => {
    const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!d) return;
    e.preventDefault(); at(cur + d);
  });
  host.replaceChildren(svg);
}
function hfLegend(lines) {
  return h("div", { class: "legend hf-legend" }, lines.map((l) => h("span", { class: "hf-lg" }, h("i", { style: `background:${l.color}` }), l.name)));
}
function hfPlot(dates, lines, o) {
  const box = h("div", { class: "chart hf-plot" });
  const wrap = h("div", { class: "hf-plotwrap" }, hfLegend(lines), box);
  mount(box, () => hfChart(box, dates, lines, o));
  return wrap;
}
/* lead：放在點開處最前面的節點（驗收第 2 輪：股市／債市／匯市三列的原文 note 從預設畫面搬進這裡，內容一字不變） */
const hfDefLine = (S, codes, lead) => {
  const ds = (codes || []).filter((c) => S.defs[c]);
  return ds.length ? moreBox(`代碼與原文定義（${ds.length} 個）`, lead || null, h("ul", { class: "hf-defs" }, ds.map((c) => h("li", {},
    h("code", {}, c), "：", S.defs[c].name, h("span", { class: "sub" }, S.defs[c].notes, `（單位 ${S.defs[c].unit}；最後更新 ${S.defs[c].last_update}；`,
      h("a", { href: S.defs[c].url, rel: "noopener", target: "_blank" }, "API"), "）"))))) : null;
};

/* 一個市場一列：最新值＋小折線（多／空）＋看到什麼 */
/* 跳到同頁 CFTC「標的熱度」表的商品那一組（找不到就跳到那張卡） */
function hfGotoCftcCommodity(e) {
  if (e) e.preventDefault();
  const tab = document.getElementById("tab-cot");
  if (!tab) return;
  const grp = [...tab.querySelectorAll("table.cot-heat tr.cot-grp")].find((r) => r.textContent.trim().startsWith("商品"));
  const cardEl = [...tab.querySelectorAll(".card")].find((c) => (c.querySelector(".card-h h3") || {}).textContent?.startsWith("標的熱度"));
  const t = grp || cardEl;
  if (t) jumpTo(t);
}
function hfNoCommodityRow(m) {
  return h("section", { class: "hf-row hf-row-none", "data-m": m.id, "aria-label": m.name },
    h("h4", { class: "hf-rt" }, m.name),
    h("p", { class: "hf-none" }, h("b", {}, "這份統計沒有單獨的商品欄"), "，所以這一列不放數字、不畫折線。"),
    h("p", { class: "ces-warn hf-warn" }, m.note),
    h("p", {}, "商品期貨的熱錢部位："
      , h("a", { href: "#cot", class: "hf-cftc", onclick: hfGotoCftcCommodity }, "看同頁 CFTC「標的熱度」的商品期貨（Managed Money）"),
      "；商品曝險合在「其他（含商品，拆不開）」那一列。"));
}
/* 預設攤開的三列（股市／債市／匯市）預設只留一句白話；hfagg.json 的原文 note 收進該列的「代碼與原文定義」點開處（驗收第 2 輪） */
const HF_PLAIN_NOTE = { equity: "股市＝股票本身，加上跟著股價漲跌的合約。", bonds: "債市＝美國和外國政府的債券，加上公司債這類借錢給別人的債券。", fx: "匯市＝換外幣的合約和外幣存款。" };
function hfRow(S, m) {
  if (m.no_data) return hfNoCommodityRow(m);
  const plainNote = HF_MAIN.includes(m.id) && HF_PLAIN_NOTE[m.id] && m.note ? HF_PLAIN_NOTE[m.id] : null;
  const x = m.latest;
  const lines = [{ name: m.id === "cash" ? "未設質現金" : "賭漲（漲了會賺）", values: m.long, color: HF_COL.long }];
  if (m.short) lines.push({ name: "賭跌（跌了會賺）", values: m.short, color: HF_COL.short });
  const title = m.id === "cash" ? "現金（未設質現金，回推）" : m.name;
  const vals = h("div", { class: "hf-vals" },
    h("span", { class: "hf-v" }, h("span", { class: "lab" }, m.id === "cash" ? "持有" : "賭漲"), h("b", { class: "num" }, hfP(x.long))),
    h("span", { class: "hf-v" }, h("span", { class: "lab" }, "賭跌"), h("b", { class: "num" }, m.short ? hfP(x.short) : "不適用")),
    h("span", { class: "hf-v" }, h("span", { class: "lab" }, "賭漲減賭跌"), h("b", { class: "num" }, m.net ? hfP(x.net) : "不適用")),
    h("span", { class: "hf-when" }, `每 100 元本金押了幾元（%）；${hfQPlain(x.q)}`));
  const top = fin(x.top10) ? `這一類押最多的 10 檔基金占 ${hfP(x.top10)}。` : "";
  const row = h("section", { class: "hf-row", "data-m": m.id, "aria-label": title },
    h("h4", { class: "hf-rt" }, title), vals,
    plainNote ? h("p", { class: "note hf-plain-note" }, plainNote)
      : m.note && (m.id === "other" || m.id === "cash" || m.id === "ird") ? h("p", { class: "ces-warn hf-warn" }, m.note) : (m.note ? h("p", { class: "note" }, m.note) : null),
    hfPlot(S.dates, lines, { label: `${title}占淨資產`, yTitle: "每 100 元本金（%）" }),
    moreBox("這一列的歷史變化（看到什麼）", h("p", { class: "hf-seen" }, h("b", {}, "看到什麼："), ...emNums(m.seen + (m.seen_net ? " " + m.seen_net : "") + (top ? " " + top : "")))));
  if (m.parts && m.parts.length) {
    const i = S.dates.length - 1;
    row.append(moreBox(m.id === "bonds" ? "展開：美國政府債／外國主權債／信用（＋其中的美國公債）" : "展開：股票現貨／股票衍生品",
      ...m.parts.map((p) => h("div", { class: "hf-part" },
        h("h5", {}, p.name, h("span", { class: "sub" }, ` 賭漲 ${hfP(p.long[i])}、賭跌 ${hfP(p.short[i])}、賭漲減賭跌 ${hfP(p.net[i])}（${x.q}）`)),
        hfPlot(S.dates, [{ name: "賭漲（漲了會賺）", values: p.long, color: HF_COL.long }, { name: "賭跌（跌了會賺）", values: p.short, color: HF_COL.short }], { label: `${p.name}占淨資產`, yTitle: "每 100 元本金（%）" }),
        h("p", { class: "hf-seen" }, ...emNums(p.seen))))));
  }
  const codes = m.id === "cash" ? m.prov_codes : (m.prov_codes || []).concat(...(m.parts || []).map((p) => Object.values(p.codes || {})));
  row.append(hfDefLine(S, codes, plainNote ? h("p", { class: "note hf-orig-note" }, m.note) : null));
  return row;
}

function hfLimits(S) {
  const q = S.quotes || {};
  return h("div", { class: "ces-warn hf-limits" }, h("b", {}, "先看限制："), h("ul", {}, S.limits.map((t) => h("li", {}, ...emNums(t)))),
    h("p", { class: "hf-quote" }, "OFR 原文（合格對沖基金）：", ...["qhf", "lhfa"].map((k) => q[k] ? h("q", {}, q[k].quote + (q[k].found ? "" : "（原文沒找到）")) : null),
      " ", h("a", { href: (q.qhf || {}).url || "#", rel: "noopener", target: "_blank" }, "出處")),
    h("p", { class: "note hf-diffnote" }, "「看到什麼」括號裡的變化量用未四捨五入的原始值計算，和句中兩個顯示值相減可能差 0.1 個百分點。"));
}

function hfFed(S) {
  const F = S.fed;
  const box = h("div", { class: "hf-sec" }, h("h4", { class: "hf-h" }, "聯準會：對沖基金資產負債表（各類資產占總資產）"));
  if (!F) { box.append(hfUnavailable("聯準會那張表沒有快取")); return box; }
  const q = F.quotes || {};
  box.append(h("p", { class: "ces-warn hf-warn" }, `這張表已停止更新（聯準會原文：${(q.discontinued || {}).quote || "—"}），只到 ${F.latest.q}；`,
    "它是資產負債表上的市值（不含衍生品），和上面 Form PF 的名目曝險口徑不同，兩邊不能加減。涵蓋申報 Form PF 的全部對沖基金（含小基金、境內外）。單位：", F.unit, "。"));
  const lines = F.groups.map((g, i) => ({ name: g.name.split("（")[0], values: g.pct, color: HF_STRAT_COL[i] }));
  box.append(hfPlot(F.dates, lines, { label: "聯準會：各類資產占總資產" }));
  const cashG = F.groups.find((g) => g.id === "cash"), eqG = F.groups.find((g) => g.id === "equity");
  box.append(h("p", { class: "hf-seen" }, h("b", {}, "看到什麼："), ...emNums(`${cashG.seen} ${eqG.seen}`)),
    moreBox("其餘各類的「看到什麼」", h("ul", { class: "hf-list" }, F.groups.filter((g) => g !== cashG && g !== eqG).map((g) => h("li", {}, ...emNums(g.seen))))));
  const L = F.latest;
  // 2026-11-28（規格 S）：最新一季各類占比先畫成長條，原表（含衍生品、淨資產兩列）收進「看數字」（23v-viz.js）
  const fedTable = h("div", { class: "tbl-wrap" }, h("table", { class: "data hf-fed-t" },
    h("thead", {}, h("tr", {}, h("th", {}, `項目（${L.q}）`), h("th", { class: "n" }, "十億美元"), h("th", { class: "n" }, "占總資產"))),
    h("tbody", {}, ...L.rows.map((r) => h("tr", {}, h("td", {}, r.name), h("td", { class: "n" }, hfN(r.bn, 1)), h("td", { class: "n" }, hfP(r.pct)))),
      h("tr", { class: "hf-tot" }, h("td", {}, "合計（Total assets）"), h("td", { class: "n" }, hfN(L.total_bn, 1)), h("td", { class: "n" }, "100%")),
      h("tr", {}, h("td", {}, "衍生品（多方價值）", h("span", { class: "sub" }, "不在總資產裡，另列（聯準會：memo item）")), h("td", { class: "n" }, hfN(L.deriv_bn, 1)), h("td", { class: "n" }, hfP(L.deriv_pct))),
      h("tr", {}, h("td", {}, "淨資產（Total net assets）"), h("td", { class: "n" }, hfN(L.net_bn, 1)), h("td", { class: "n" }, hfP(L.net_pct))))));
  box.append(cvzFedBlock(S, F, fedTable),
  moreBox("欄位原文定義與出處", h("ul", { class: "hf-defs" }, F.groups.map((g) => h("li", {}, h("b", {}, g.name), "＝", g.cols.join(" ＋ "),
    h("span", { class: "sub" }, g.cols.map((c) => `${c}：${g.defs[c] || "（字典裡沒有）"}`).join(" ")))),
    h("li", {}, h("b", {}, "衍生品"), h("span", { class: "sub" }, F.deriv.defn || "")),
    h("li", {}, h("a", { href: F.prov.url, rel: "noopener", target: "_blank" }, "CSV"), "、", h("a", { href: F.prov.page, rel: "noopener", target: "_blank" }, "說明頁"), "、",
      h("a", { href: F.prov.dict_url, rel: "noopener", target: "_blank" }, "Data Dictionary"), `（抓取 ${F.prov.fetched || "—"}）`))));
  return box;
}

function hfStrats(S) {
  const box = h("div", { class: "hf-sec" }, h("h4", { class: "hf-h" }, "依策略分群（Form PF；每檔基金只歸一種策略）"));
  box.append(h("p", { class: "note" }, `OFR 原文：${S.cohort.multi_rule}（單一策略不到 75% 的基金歸多策略）。槓桿＝總資產 ÷ 淨資產；未設質現金比＝沒有拿去當擔保的現金 ÷ 總資產。`));
  // 2026-11-28（規格 S）：九種策略的規模、槓桿、現金比先畫成長條，「看到什麼」跟在圖後面，原表收進「看數字」（23v-viz.js）
  const stratTable = h("div", { class: "tbl-wrap" }, h("table", { class: "data hf-strat-t" },
    h("thead", {}, h("tr", {}, h("th", {}, `策略（${S.latest_q}）`), h("th", { class: "n" }, "檔數"), h("th", { class: "n" }, "淨資產（十億美元）"), h("th", { class: "n" }, "占全體淨資產"),
      h("th", { class: "n" }, "槓桿（總資產加權）"), h("th", { class: "n" }, "槓桿（淨資產加權）"), h("th", { class: "n" }, "現金比（占總資產）"))),
    h("tbody", {}, S.strategies.map((x) => h("tr", { "data-s": x.id }, h("td", {}, x.name, h("span", { class: "sub" }, x.en)),
      h("td", { class: "n" }, hfN(x.latest.count, 0)), h("td", { class: "n" }, hfB(x.latest.nav)), h("td", { class: "n" }, hfP(x.latest.nav_share)),
      h("td", { class: "n" }, hfN(x.latest.lev_gav, 2)), h("td", { class: "n" }, hfN(x.latest.lev_nav, 2)), h("td", { class: "n" }, hfP(x.latest.cash_gav)))))));
  box.append(cvzStratBlock(S, stratTable));
  box.append(hfPlot(S.dates, S.strategies.map((x, i) => ({ name: x.name.split("（")[0], values: x.nav_share, color: HF_STRAT_COL[i] })), { label: "各策略占全體淨資產" }),
    moreBox("各策略逐年的「看到什麼」（占淨資產、槓桿、現金比）", h("ul", { class: "hf-list" }, S.strategies.map((x) => h("li", {}, ...emNums(`${x.seen_share} ${x.seen} ${x.seen_cash}`))))));
  return box;
}

function hfSizes(S) {
  const box = h("div", { class: "hf-sec" }, h("h4", { class: "hf-h" }, "依規模分群（每季依總資產排名）"));
  const i = S.dates.length - 1;
  const g = (z, k) => (z[k] ? z[k][i] : null);
  // 2026-11-28（規格 S）：規模分群的四項數字先畫成長條（債權人數會低估的說明常駐在圖下），原表收進「看數字」（23v-viz.js）
  const sizeTable = h("div", { class: "tbl-wrap" }, h("table", { class: "data hf-size-t" },
    h("thead", {}, h("tr", {}, h("th", {}, `分群（${S.latest_q}）`), h("th", { class: "n" }, "槓桿（簡單平均）"), h("th", { class: "n" }, "未設質現金比（總資產加權）"),
      h("th", { class: "n" }, "平均債權人數"), h("th", { class: "n" }, "前 3 大債權人占借款"))),
    h("tbody", {}, S.sizes.map((z) => h("tr", {}, h("td", {}, z.name), h("td", { class: "n" }, hfN(g(z, "lev"), 2)), h("td", { class: "n" }, hfP(g(z, "cash"))),
      h("td", { class: "n" }, hfN(g(z, "creditors"), 0)), h("td", { class: "n" }, hfP(g(z, "top3"))))))));
  box.append(cvzSizeBlock(S, sizeTable, [h("p", { class: "note" }, `前 10 大（依總資產）占全體總資產 ${hfP(g(S.sizes[0], "gav_share"))}、占全體總名目曝險 ${hfP(S.n10_gne_pct[i])}；第 11～50 大、51 名以後的占比 OFR 沒有提供。債權人數只算占淨資產 5% 以上的債權人（原文），會低估。`)]),
  hfPlot(S.dates, S.sizes.map((z, j) => ({ name: z.name, values: z.lev, color: HF_STRAT_COL[j] })), { label: "依規模分群的槓桿", unit: " 倍", nd: 2 }),
  h("p", { class: "hf-seen" }, h("b", {}, "看到什麼："), ...emNums(S.sizes.map((z) => z.seen).join(" "))),
  moreBox("現金比的「看到什麼」", h("ul", { class: "hf-list" }, S.sizes.map((z) => h("li", {}, ...emNums(z.seen_cash))))),
  hfDefLine(S, [].concat(...S.sizes.map((z) => Object.values(z.codes))).concat(["FPF-ALLQHF_N10_GNE_PERCENT"])));
  return box;
}

function hfCohort(S) {
  const box = h("div", { class: "hf-sec" }, h("h4", { class: "hf-h" }, "11 家機構各歸哪一群"));
  box.append(h("p", { class: "ces-warn hf-warn" }, S.cohort.note),
    h("div", { class: "tbl-wrap" }, h("table", { class: "data hf-coh-t" },
      h("thead", {}, h("tr", {}, h("th", {}, "機構"), h("th", {}, "歸群"), h("th", {}, "理由（我們的判斷）"), h("th", {}, "官網的策略描述（原文）"))),
      h("tbody", {}, S.cohort.rows.map((c) => h("tr", {}, h("td", {}, c.label), h("td", {}, c.cohort_name, h("span", { class: "sub" }, `信心 ${c.confidence}${c.alt_name ? `；也可能：${c.alt_name}` : ""}`)),
        h("td", {}, c.reason), h("td", {}, h("q", {}, c.style_quote), h("span", { class: "sub" }, h("a", { href: c.style_url, rel: "noopener", target: "_blank" }, "出處"), `（${c.style_quality}）`))))))));
  return box;
}

/* 一句結論：預設攤開的三個市場，每 100 元本金賭漲、賭跌各押幾元（latest.long／short 就是占淨資產 %）。
   驗收第 1 輪：不再下「都是賭漲的多」的結論——資料限制自己寫了「多和空常是同一筆交易的兩腳，不代表看多或看空」（hfagg.json limits），所以只報兩個數字 */
function hfTake(S) {
  const ms = HF_MAIN.map((id) => S.markets.find((m) => m.id === id)).filter((m) => m && m.latest && fin(m.latest.long) && fin(m.latest.short));
  if (!ms.length) return null;
  const r0 = (v) => hfRound(v, 0);
  return plainTakeaway(`${hfQPlain(ms[0].latest.q)}，每 100 元本金：` + ms.map((m) => `${m.name}賭漲 ${r0(m.latest.long)} 元、賭跌 ${r0(m.latest.short)} 元`).join("；") + "。", ms[0].latest.date);
}
const HF_KEEP_LEV = "超過 100 是因為借錢放大（槓桿）；賭漲和賭跌常是同一筆交易的兩邊，所以不代表看漲或看跌。";
const HF_KEEP_SCOPE = "這張算的是大型對沖基金申報的全部部位（股票、債券本身和各種合約都算）；最上面幾張只算美國期貨的一小塊，所以方向可能和上面不一樣，兩個都對，只是算的範圍不同。";
function hfDraw(body, S) {
  if (!S || !S.ok) { body.replaceChildren(hfUnavailable(S && S.why)); return; }
  const i = S.dates.length - 1, rs = S.recon_summary;
  const main = S.markets.filter((m) => HF_MAIN.includes(m.id)), rest = S.markets.filter((m) => !HF_MAIN.includes(m.id));
  // 規格 HS1：預設＝一句結論、一行常駐、五大市場一覽、股市／債市／匯市三列；其餘原樣收進「進階」（內容不刪）
  const kids = [hfTake(S), plainKeep(HF_KEEP_LEV), plainKeep(HF_KEEP_SCOPE),
    cvzHfOverview(S),   // 2026-11-28（規格 S）：五大市場多空一覽（23v-viz.js）
    h("div", { class: "hf-rows" }, main.map((m) => hfRow(S, m))),
    plainAdvanced("進階：其他市場（商品、現金、利率衍生品、其他）、資料限制、聯準會的表、依策略和規模分群、11 家機構歸群、對帳",
      h("div", { class: "hf-rows hf-rows-more" }, rest.map((m) => hfRow(S, m))),
      h("p", { class: "note hf-src" }, "資料來源：美國財政部 OFR Hedge Fund Monitor 公布的 SEC Form PF 合計（全體合格對沖基金，每季）＋聯準會的對沖基金資產負債表。13F 只有美股多頭；這是 13F 之外看得到「熱錢在各市場放多少」最接近的官方資料。"),
      hfLimits(S),
      h("p", { class: "hf-lead" }, ...emNums(`${S.latest_q} 全體合格對沖基金 ${hfN(S.count[i], 0)} 檔、淨資產 ${hfT(S.nav_usd[i])}、總名目曝險 ${hfT(S.gne_usd[i])}（淨資產的 ${hfP(S.gne_pct[i], 0)}）。`
        + `上面每一列的分母都是淨資產合計；賭漲（多）＝漲了會賺的曝險、賭跌（空）＝跌了會賺的曝險（OFR 原文 long／short notional exposure）。`)),
      h("p", { class: "note" }, `附買回（基金借入現金、送出證券；OFR 記為空方）占淨資產 ${hfP(S.repo.repo[i])}、附賣回（借出現金）${hfP(S.repo.reverse[i])}，不在上面任何一列。`),
      hfFed(S), hfStrats(S), hfSizes(S), hfCohort(S),
      h("p", { class: "hf-recon" }, `對帳：${rs.n_ok}／${rs.n} 項相符`, rs.bad.length ? `；不符：${rs.bad.join("、")}` : "",
        "（多＋空＝總名目、七類相加＝全體、九種策略相加＝全體、兩種加權回推的現金一致、聯準會各項相加＝總資產…）。原始檔在 data/raw/hfagg/，每個數字都能從那裡重算。"),
      moreBox("對帳明細", h("ul", { class: "hf-list" }, S.recon.map((r) => h("li", {}, `${r.ok ? "相符" : "不符"}：${r.check}（${r.n} 季，最大差 ${r.max_abs_diff} ${r.unit}）`)))),
      moreBox("「看過、但沒有當現金」的代碼", h("ul", { class: "hf-defs" }, Object.entries(S.considered || {}).map(([c, d]) => h("li", {}, h("code", {}, c), "：", d.name,
        h("span", { class: "sub" }, `${d.notes} → ${d.why_not}`)))))),
  ];
  body.replaceChildren(...kids.filter(Boolean));
}

/* 熱錢部位分頁的卡（23-cot.js 呼叫） */
function hfaggCard() {
  // 規格 HS1：標題改成問題。改前標題「對沖基金業整體：五大市場放了多少（Form PF 合計）」、說明是資料出處（出處搬進「進階」的資料限制前面）
  const c = card({ title: "全美國的對沖基金，把錢押在哪些市場？賭漲多還是賭跌多？", span: 12,
    sub: "每 100 元本金，押在各市場賭漲、賭跌的各是多少（美國主管機關收到的對沖基金合計申報，每季更新）。" });
  c.el.id = "hfagg";
  c.el.classList.add("hf-card");
  c.body.append(loadingNote("載入對沖基金業整體資料中…"));
  hfNeed().then((S) => hfDraw(c.body, S), (err) => c.body.replaceChildren(hfUnavailable(err.message)));
  return c.el;
}

/* 機構檔案：同類基金合計 */
function hfPeerDraw(host, key, S) {
  if (!S || !S.ok) { host.replaceChildren(hfUnavailable(S && S.why)); return; }
  const row = (S.cohort.rows || []).find((r) => r.key === key);
  if (!row) { host.replaceChildren(h("p", { class: "muted" }, "這家沒有歸群資料。")); return; }
  if (row.cohort === "none") {
    host.replaceChildren(h("p", { class: "hf-na-t" }, h("b", {}, "不是對沖基金，不適用。"), row.reason),
      h("p", { class: "note" }, "全體對沖基金的五大市場見 ", h("a", { href: "#hfagg" }, "熱錢部位分頁的「對沖基金業整體」"), "。"));
    return;
  }
  const x = S.strategies.find((s) => s.id === row.cohort);
  const L = x.latest;
  host.replaceChildren(
    h("p", { class: "ces-warn hf-warn" }, "這是我們依各家官網的策略描述做的歸類，不是 Form PF 的實際申報；合計數字不是這一家的數字（Form PF 是每一檔基金各自歸群，一家公司的不同基金可能在不同群）。"),
    h("p", { class: "hf-peer-why" }, `歸在「${x.name}」策略群（信心 ${row.confidence}${row.alt_name ? `；也可能是「${row.alt_name}」` : ""}）：${row.reason}`,
      h("span", { class: "sub" }, "官網描述：", h("q", {}, row.style_quote), " ", h("a", { href: row.style_url, rel: "noopener", target: "_blank" }, "出處"))),
    statTiles([
      { label: `檔數（${S.latest_q}）`, value: hfN(L.count, 0), sub: `全體 ${hfN(S.count[S.count.length - 1], 0)} 檔` },
      { label: "淨資產合計", value: hfB(L.nav), sub: `十億美元；占全體 ${hfP(L.nav_share)}` },
      { label: "槓桿（總資產加權）", value: `${hfN(L.lev_gav, 2)} 倍`, sub: `淨資產加權 ${hfN(L.lev_nav, 2)} 倍` },
      { label: "未設質現金比", value: hfP(L.cash_gav), sub: "占總資產（總資產加權）" },
    ]),
    h("div", { class: "hf-peer-plots" },
      h("div", {}, h("h5", {}, "槓桿（倍）"), hfPlot(S.dates, [{ name: `${x.name}群槓桿`, values: x.lev_gav, color: HF_COL.a }], { label: `${x.name}群的槓桿`, unit: " 倍", nd: 2, height: 130 })),
      h("div", {}, h("h5", {}, "未設質現金比（%）"), hfPlot(S.dates, [{ name: `${x.name}群現金比`, values: x.cash_gav, color: HF_COL.b }], { label: `${x.name}群的未設質現金比`, height: 130 }))),
    h("p", { class: "hf-seen" }, h("b", {}, "看到什麼："), ...emNums(`${x.seen} ${x.seen_cash}`)),
    h("p", { class: "note" }, "全體的五大市場（股、債、匯、商品、現金）見 ", h("a", { href: "#hfagg" }, "熱錢部位分頁的「對沖基金業整體」"), "。"));
}
function hfPeerSection(host, ctx) {
  const key = (ctx && ctx.key) || "";
  host.replaceChildren(loadingNote("載入同類基金合計中…"));
  hfNeed().then((S) => hfPeerDraw(host, key, S), (err) => host.replaceChildren(hfUnavailable(err.message)));
}
window.PROF_EXTRA_SECTIONS = window.PROF_EXTRA_SECTIONS || [];
window.PROF_EXTRA_SECTIONS.push({ id: "peer", title: "同類基金合計（Form PF；不是這一家的數字）", order: 30, render: hfPeerSection });

/* #hfagg：分頁路由只認分頁 id——先換成 #cot，畫好卡片後捲過去（這段在 90-boot.js 之前執行，hashchange 也比它先收到） */
(function () {
  const go = () => {
    try { history.replaceState(null, "", "#cot"); } catch (e) { /* 沙箱 iframe */ }
    const t0 = Date.now();
    (function wait() {   // 等熱錢部位分頁畫好、這張卡的資料到了才捲（最多 15 秒）
      const el = document.getElementById("hfagg");
      if (el && el.isConnected && !el.closest("[hidden]") && el.querySelector(".hf-rows, .hf-na")) { jumpTo(el); return; }
      if (Date.now() - t0 < 15000) setTimeout(wait, 120);
    })();
  };
  if (location.hash === "#hfagg") go();
  window.addEventListener("hashchange", () => { if (location.hash === "#hfagg") go(); });
})();
