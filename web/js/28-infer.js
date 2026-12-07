"use strict";
/* 推論分頁（2026-11-27，gfd/infer.py，規格 P）：哪些說法資料撐得住、哪些撐不住。
   資料＝GFD.infer（延後載入鍵 infer；公開版 docs/data/infer.json、本機版同頁 JSON 區塊）。這個檔自己載入（不經 applyLazy），純 SVG。
   掛點：window.INFER_SECTIONS，每項 {id, title, order, render(host, ctx), summary(ctx)}；分頁依 order 排，各畫成一張卡；
   summary(ctx) 回傳 {question, answer, grade, n} 或 null，分頁最上面的「總表」把它們列成一張表。可選 ready()：回傳 Promise，畫之前等它。
   這個檔的三條推論 order＝10、30、40；規格 Q（web/js/29-infer-tests.js）是 20、50。
   數字的文字全部在 Python 進位一次（ROUND_HALF_UP）後放進資料，這裡直接顯示；只有圖上的滑過數字在這裡進位（同 27-hfagg.js 的規則）。 */

window.INFER_SECTIONS = window.INFER_SECTIONS || [];
let INF_P = null;
function infNeed() {
  if (GFD.infer !== undefined) return Promise.resolve(GFD.infer);
  if (INF_P) return INF_P;
  const src = (typeof LAZY !== "undefined" && LAZY) ? LAZY.infer : null;
  if (!src) { GFD.infer = null; return Promise.resolve(null); }
  INF_P = (src[0] === "#"
    ? new Promise((ok) => setTimeout(ok, 0)).then(() => { const el = document.getElementById(src.slice(1)); return el ? JSON.parse(el.textContent) : null; })
    : fetch(src).then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); }))
    .then((v) => { GFD.infer = v; return v; }, (err) => { INF_P = null; throw err; });
  return INF_P;
}

const INF_TONE = { "站得住": "ok", "有一點跡象": "meh", "看不出來": "bad", "資料不足": "bad", "描述，不是預測": "bad" };
const infGrade = (g) => h("span", { class: `pill pill-${INF_TONE[g] || "bad"} inf-grade` }, g || "—");
const infList = (items, cls) => h("ul", { class: `tw-notes ${cls || ""}` }, (items || []).map((t) => h("li", {}, ...emNums(t))));
const INF_COL = ["var(--s1)", "var(--s2)", "var(--s3)", "var(--s4)"];
/* 每段折線：每個市場（與 Form PF 的每個量）固定自己的顏色，不照「第幾條」編號——資料少一條線、或有線先不畫時，其餘的線不換色（2026-12-07） */
const INF_SEG_COL = { equity: "var(--s1)", bond: "var(--s2)", fx: "var(--s3)", commodity: "var(--s4)", pf_eq_net: "var(--s1)", pf_eq_long: "var(--s2)", pf_cash: "var(--s3)" };
/* ROUND_HALF_UP：對 JSON 數字的最短十進位字串做 .x5 進位（不用 toFixed，二進位誤差會讓 4.85 變 4.8） */
function infRound(v, d) {
  if (!fin(v)) return "—";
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
const infX = (d) => { const t = Date.UTC(+d.slice(0, 4), +d.slice(5, 7) - 1, +d.slice(8, 10)); const y0 = Date.UTC(+d.slice(0, 4), 0, 1); return +d.slice(0, 4) + (t - y0) / (365.25 * 86400000); };

/* 簡單折線：橫軸時間、縱軸比例。series＝[{name, dates, vals, color, key}]；marks＝[{name, date}] 畫成直線。
   每條線用自己的 dates 定位（橫軸是時間，不是第幾筆）：同一張圖的線日期不必相同。
   十字線走「所有線日期的聯集」；某一天某條線沒有值，讀數顯示「—」，不借鄰近那一筆（2026-12-07）。 */
function infChart(host, series, marks, o = {}) {
  const all = series.flatMap((s) => s.vals.filter(fin));
  const xsAll = series.flatMap((s) => s.dates.map(infX));
  if (!all.length || !xsAll.length) { host.replaceChildren(h("p", { class: "muted" }, "沒有資料")); return; }
  const lo0 = Math.min(0, ...all), hi0 = Math.max(0, ...all);
  const t = linTicks(lo0, hi0, 4);
  const xa = Math.min(...xsAll), xb = Math.max(...xsAll);
  const W = Math.max(260, host.clientWidth || 600), H = W < 560 ? 160 : 190;
  const ml = Math.max(...t.ticks.map((v) => fmtAxis(v).length)) * 6.9 + 18, mr = 8, mt = 16, mb = 22, pw = W - ml - mr, ph = H - mt - mb;
  const X = (x) => ml + ((x - xa) / ((xb - xa) || 1)) * pw;
  const Y = (v) => mt + (1 - (v - t.min) / ((t.max - t.min) || 1)) * ph;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", class: "inf-chart",
    "aria-label": `${o.label || "折線"}：${series.map((s) => s.name).join("、")}` });
  for (const v of t.ticks) {
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(v), y2: Y(v), style: `stroke:${v === 0 ? "var(--line-strong)" : "var(--grid)"};stroke-width:1` }));
    svg.append(sv("text", { x: ml - 6, y: Y(v) + 3.5, "text-anchor": "end" }, fmtAxis(v) + "%"));
  }
  const span = xb - xa, step = span > 6 ? 2 : span > 1.6 ? 1 : 0.25;
  for (let x = Math.ceil(xa / step) * step; x <= xb + 1e-9; x += step) {
    const yy = Math.floor(x + 1e-9), q = Math.round((x - yy) * 4);
    svg.append(sv("text", { x: X(x), y: H - 6, "text-anchor": "middle" }, step < 1 ? (q ? `${yy}Q${q + 1}` : String(yy)) : String(yy)));
  }
  (marks || []).forEach((m, k) => {
    const x = X(infX(m.date));
    if (x < ml - 1 || x > ml + pw + 1) return;
    svg.append(sv("line", { x1: x, x2: x, y1: mt, y2: mt + ph, class: "inf-mark" }));
    svg.append(sv("text", { x: x + 3, y: mt - 4 + (k % 2) * 0, class: "lbl" }, m.name));
  });
  series.forEach((s, k) => {
    let d = "", pen = false;
    s.vals.forEach((v, i) => { if (!fin(v) || s.dates[i] == null) { pen = false; return; } d += `${pen ? "L" : "M"}${X(infX(s.dates[i])).toFixed(1)},${Y(v).toFixed(1)}`; pen = true; });   // 沒有日期的點不畫（第二道防線；呼叫端已經先濾掉筆數對不上的線）
    if (d) svg.append(sv("path", { d, class: "inf-line", "data-key": s.key || s.name, style: `stroke:${s.color || INF_COL[k % 4]}` }));
  });
  const days = [...new Set(series.flatMap((s) => s.dates))].filter((d) => d != null).sort();
  const dayX = days.map((d) => X(infX(d)));
  const hit = sv("rect", { x: ml, y: mt, width: pw, height: ph, class: "hit", tabindex: 0, "aria-label": `${o.label || "折線"}：左右方向鍵逐點查看` });
  const cross = sv("line", { y1: mt, y2: mt + ph, class: "hf-cross", visibility: "hidden" });
  svg.append(cross, hit);
  let cur = days.length - 1;
  const at = (i, cx, cy) => {
    cur = Math.max(0, Math.min(days.length - 1, i));
    const x = dayX[cur];
    cross.setAttribute("x1", x); cross.setAttribute("x2", x); cross.setAttribute("visibility", "visible");
    const day = days[cur];
    const html = `<div class="tip-h">${esc(day)}</div>` + series.map((s, k) => {
      const j = s.dates.indexOf(day);
      return tipRow(s.color || INF_COL[k % 4], s.name, j >= 0 && fin(s.vals[j]) ? `${infRound(s.vals[j], 1)}%` : "—");
    }).join("");
    const b = svg.getBoundingClientRect();
    showTip(html, cx ?? b.left + (x / W) * b.width, cy ?? b.top + 20);
  };
  const nearest = (cx) => { const b = svg.getBoundingClientRect(); const px = ((cx - b.left) / b.width) * W; let best = 0;
    dayX.forEach((x, i) => { if (Math.abs(x - px) < Math.abs(dayX[best] - px)) best = i; }); return best; };
  const off = () => { cross.setAttribute("visibility", "hidden"); hideTip(); };
  hit.addEventListener("pointermove", (e) => at(nearest(e.clientX), e.clientX, e.clientY));
  hit.addEventListener("pointerdown", (e) => at(nearest(e.clientX), e.clientX, e.clientY));
  hit.addEventListener("pointerleave", off); hit.addEventListener("blur", off);
  hit.addEventListener("keydown", (e) => { const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (!d) return; e.preventDefault(); at(cur + d); });
  host.replaceChildren(svg);
}
function infPlot(series, marks, o) {
  const box = h("div", { class: "chart inf-plot" });
  const lg = h("div", { class: "legend inf-legend" }, series.map((s, k) => h("span", { class: "hf-lg" }, h("i", { style: `background:${s.color || INF_COL[k % 4]}` }), s.name)));
  mount(box, () => infChart(box, series, marks, o));
  return h("div", { class: "inf-plotwrap" }, lg, box);
}

/* 每條推論共用的骨架（2026-11-28 規格 R 改順序）：問題 → 圖（各自的「怎麼讀」與「看到什麼」）→ 資料顯示（事實）→ 推論與等級 → 反例與限制（常駐）→ 看數字（點開） */
function infBlocks(host, { question, facts, infer, grade, n, limits, figs, numbers }) {
  host.append(h("p", { class: "inf-q" }, h("b", {}, "問題："), question), ...(figs || []).filter(Boolean),
    h("div", { class: "inf-facts" }, h("h4", {}, "資料顯示（只有事實）"), infList(facts)),
    h("div", { class: "inf-infer" }, h("h4", {}, "推論與等級 ", infGrade(grade), h("span", { class: "inf-n" }, `樣本：${n}`)), infList(infer)),
    h("div", { class: "inf-limits ces-warn" }, h("h4", {}, "反例與限制"), infList(limits)),
    ...(numbers && numbers.length ? [moreBox("看數字（原本的表格與折線）", ...numbers.filter(Boolean))] : []));
}
const infSegName = (s) => `${s.name}（−${infRound(s.dd, 1)}%）`;

/* 推論 1：大跌時錢往哪裡移（order 10） */
function infMatrix(M, ids, withPost) {
  const segs = Object.fromEntries(M.segs.map((s) => [s.id, s]));
  const g = ids === M.groups.crisis ? "crisis" : "correction";
  const head = h("tr", {}, h("th", {}, "動作"), ...ids.map((i) => h("th", {}, segs[i].name, h("span", { class: "sub" }, `−${infRound(segs[i].dd, 1)}%`))),
    h("th", {}, g === "crisis" ? "危機組 k/n" : "修正組 ↑／↓／持平"), h("th", {}, "等級"));
  const body = [];
  const groupRow = (label) => h("tr", { class: "cot-grp" }, h("th", { colspan: ids.length + 3, scope: "colgroup" }, label));
  const rowOf = (r) => {
    const s = r.sum[g];
    return h("tr", { "data-act": r.id }, h("td", {}, r.name, r.note ? h("span", { class: "sub inf-rownote" }, r.note) : null),
      ...ids.map((i) => h("td", {}, r.txt[i] || "沒資料", withPost && r.txt_post && r.txt_post[i] ? h("span", { class: "sub" }, `段後：${r.txt_post[i]}`) : null)),
      h("td", { class: "n" }, g === "crisis" ? `${s.kn}（${s.top}）` : `↑${s.cnt["↑"]}／↓${s.cnt["↓"]}／持平${s.cnt["持平"]}${s.cnt["不一致"] ? `／不一致${s.cnt["不一致"]}` : ""}（${s.n}）`),
      h("td", {}, s.grade === "背景（不評等）" ? h("span", { class: "inf-bg" }, s.grade) : infGrade(s.grade)));
  };
  body.push(groupRow("資金動作"), ...M.rows.map(rowOf), groupRow("價格（背景，不是資金）"), ...M.prices.map(rowOf));
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data inf-matrix" }, h("thead", {}, head), h("tbody", {}, body)));
}
function infSegCharts(M) {
  const order = [...M.groups.crisis, ...M.groups.correction];
  const segs = Object.fromEntries(M.segs.map((s) => [s.id, s]));
  let cur = store.get("inf:seg", order[0]);
  if (!order.includes(cur)) cur = order[0];
  const chips = h("div", { class: "chips", role: "group", "aria-label": "選一段" });
  const box = h("div", { class: "inf-segplot" });
  const draw = () => {
    chips.replaceChildren(h("span", { class: "lab" }, "段"), ...order.map((id) => h("button", { class: "chip", type: "button", "aria-pressed": String(id === cur),
      onclick: () => { cur = id; store.set("inf:seg", id); draw(); } }, segs[id].name)));
    const C = M.charts[cur];
    const kids = [];
    // 2026-12-07：每條線用資料檔裡自己的 dates（gfd/infer.py 的 seg_charts；各市場缺的週不同，日期不一定相同）。
    // 原本四條線共用一個 dates、而且那只是最後一條線（商品）的：1997 那一段股債匯 25 筆對 24 天，點了會丟 TypeError；2003 SARS 筆數相等但股債匯有一點被畫在差 4 天的位置。
    // 某條線少一天時那一天不補點（線直接連到下一筆），滑過那一天它的讀數是「—」；不另外加說明句（頁面以少字為主）。
    // 防線（留著）：舊資料檔的線沒有自己的 dates 時退回頂層的；數值筆數和日期筆數對不上的線不知道該對到哪一天，硬畫會錯位，先不畫並寫明。
    const all = C && C.cot ? (C.cot.lines || []).map((l, k) => ({ key: l.id, name: l.name, dates: l.dates || C.cot.dates || [], vals: l.vals || [], color: INF_SEG_COL[l.id] || INF_COL[k % 4] })) : [];
    if (all.some((s) => s.dates.length)) {
      const ok = all.filter((s) => s.vals.length === s.dates.length), bad = all.filter((s) => s.vals.length !== s.dates.length);
      kids.push(h("p", { class: "inf-seen" }, h("b", {}, "看到什麼："), ...emNums(C.cot.seen)),
        ok.length ? infPlot(ok, C.cot.marks, { label: `${segs[cur].name}：${C.cot.basis}${C.cot.unit}` }) : null,
        bad.length ? h("p", { class: "note inf-seg-skip" }, `這一段的${bad.map((s) => s.name).join("、")}線先不畫：資料檔裡${bad.length > 1 ? "它們" : "它"}的數值筆數和日期筆數對不上（${bad.map((s) => `${s.vals.length} 筆對 ${s.dates.length} 天`).join("、")}），照畫會錯位。上面那句「看到什麼」不受影響（它不是從這張圖算的）。`) : null,
        h("p", { class: "note" }, `縱軸：${C.cot.basis}${C.cot.unit}（多單 − 空單；外匯做多外幣為正）。直線＝段前、低點、段後三個時點。`));
    }
    if (C && C.pf) {
      kids.push(h("p", { class: "inf-seen" }, h("b", {}, "看到什麼："), ...emNums(C.pf.seen)),
        infPlot(C.pf.lines.map((l, k) => ({ key: l.id, name: l.name, dates: l.dates, vals: l.vals, color: INF_SEG_COL[l.id] || INF_COL[k % 4] })), C.pf.marks, { label: `${segs[cur].name}：Form PF ${C.pf.unit}` }),
        h("p", { class: "note" }, `縱軸：Form PF 合計${C.pf.unit}（季資料）；分母淨資產大跌時自己也在跌。`));
    }
    const list = kids.filter(Boolean);
    box.replaceChildren(...(list.length ? list : [h("p", { class: "muted" }, "這一段沒有可畫的資料。")]));
  };
  draw();
  return h("div", { class: "inf-charts" }, chips, box);
}
window.INFER_SECTIONS.push({
  id: "moves", order: 10, title: "推論 1：股市大跌時，錢往哪裡移？",
  summary: (ctx) => (ctx.data && ctx.data.moves ? ctx.data.moves.summary : null),
  render(host, ctx) {
    const D = ctx.data, M = D && D.moves;
    if (!M) { host.append(h("p", { class: "empty" }, "推論分頁還沒有資料（先執行 python3 gfd.py analyze）。")); return; }
    const HT = ivzHeat(M);
    const fig1a = ivzFig("1a", { title: `動作 × 事件：${M.rows.length} 個資金動作 × ${M.segs.length} 段（左邊粗框是 3 段危機）`,
      how: "每一列是一個資金動作（最上面的價格是背景，不評等），每一欄是一段下跌；格子顏色＝那一段從段前到低點附近，這個動作往上（紅）、往下（藍）、持平（灰）。"
        + "「錢有固定去處」的話，同一列在左邊 3 段危機應該是同一個顏色。右邊小橫條＝最多的那個方向占幾段（上＝危機組、下＝修正組）。滑過格子看數值與日期。",
      legend: HT.legend, body: HT.box,
      seen: `危機組可比的 ${M.n_comp} 個資金動作裡，有資料的危機段全部同向的 ${M.n_cons} 個；每段方向擲銅板的純運氣預期約 ${infRound(M.expect, 1)} 個。價格列是背景，不算進去。`,
      table: h("div", {}, h("p", { class: "note" }, "危機組（格子＝段前 → 低點附近，下面小字是段前 → 段後）"), infMatrix(M, M.groups.crisis, true),
        h("p", { class: "note" }, `修正組 ${M.groups.correction.length} 段逐段（跌 10～30%）`), infMatrix(M, M.groups.correction, false)),
      tableLabel: "看數字（動作 × 事件的原表）" });
    const DB = ivzDumbbell(M);
    const fig1b = DB ? ivzFig("1b", { title: "直接回答會議的問題：跌 50% 時，錢去哪裡？",
      how: `每一列一個動作，兩個點是兩段跌幅 ≥ ${infRound(M.dd50.thr, 0)}% 的下跌各自的變化，畫在同一條軸上；中線是 0。兩個點在 0 的同一邊（深色連線、右邊寫「同向」）＝兩段方向一樣。單位不同的分成不同小圖，不共用軸。`,
      legend: DB.legend, body: DB.wrap,
      seen: (() => { const R = M.dd50.rows.filter((r) => r.kind !== "price" && r.kind !== "13f"); const same = R.filter((r) => r.same);
        return `${R.length} 個期貨部位動作裡，兩段方向相同的 ${same.length} 個（${same.map((r) => ivzShort(r.name)).join("、") || "沒有"}）；只有 ${M.dd50.segs.length} 段可看，不是統計。`; })(),
      after: h("div", {}, h("p", { class: "inf-warn ces-warn" }, `只有跌幅 ≥ ${infRound(M.dd50.thr, 0)}% 的段才列：${M.dd50.segs.map(infSegName).join("、")}。這是那 ${M.dd50.segs.length} 段實際發生的變化，不是預測。逐標的的期貨列，2006 年以前的段是舊口徑（大型投機客）、之後的段是對沖基金口徑，所以「兩段方向是否相同」比的不是同一群人；市場合成列兩段都是舊口徑。`),
        h("p", { class: "inf-warn ces-warn inf-dd70" }, h("b", {}, "跌 70% 時："), M.dd70.text)),
      table: infDd50(M), tableLabel: "看數字（跌 50% 對照表）" }) : null;
    const CB = M.corr_test ? ivzCorrBars(M, D.viz) : null;
    const fig1c = CB ? ivzFig("1c", { title: "修正組逐動作：雙尾符號檢定＋BH 校正（登記後新增）",
      how: "每一列是一個有做檢定的動作（13 段修正裡有 3 段以上非持平），中線往左＝往下的段數、往右＝往上的段數，依一致的比例排序。黑色刻度＝其他動作不變時，這個動作要有幾段同向，BH 校正後才會成立；長條碰不到刻度＝還不夠一致。",
      legend: CB.legend, body: CB.box,
      seen: `${M.corr_test.m} 個動作裡原始 p ≤ 0.10 的 ${CB.top.length} 個（★）：${CB.fx.join("、")}；BH 校正後成立 ${M.corr_test.n_sig} 個。`,
      after: infCorrNotes(M), table: infCorrTable(M), tableLabel: "看數字（逐動作的檢定表）" }) : null;
    infBlocks(host, { question: M.summary.question, facts: M.facts, infer: M.infer, grade: M.grade, n: M.summary.n,
      limits: [...D.traps, `一共比了 ${M.n_comp} 個（危機組有 2 段以上可比的）資金動作；價格只是背景、不算進去。持平門檻：期貨淨部位 ±1 個百分點、比例 ±1 個百分點、13F 總值與淨買賣 ±5%、PUT 占比 ±5 個百分點。`],
      figs: [fig1a, fig1b, fig1c],
      numbers: [h("h4", { class: "inf-h4" }, "每段的折線（橫軸時間、縱軸淨部位占比）"), infSegCharts(M)] });
    host.append(h("p", { class: "note" }, D.round_note));
  },
});

/* 判準與登記後的改動：一條一個 <li>，日期粗體開頭（常駐，不收進點開） */
function infPostReg(D) {
  const L = D.post_reg || [];
  if (!L.length) return h("div", { class: "inf-postreg" }, h("p", {}, h("b", {}, "判準："), `${D.registered} 先寫進程式並 commit，之後才對真資料跑。登記後沒有改過判準。`));
  return h("div", { class: "inf-postreg" },
    h("p", {}, h("b", {}, "判準："), `${D.registered} 先寫進程式並 commit，之後才對真資料跑。登記後的改動共 ${L.length} 條（都在看過結果之後，逐條如下）：`),
    h("ul", { class: "tw-notes inf-postreg-list" }, L.map((x) => {
      const m = String(x).match(/^(\d{4}-\d{2}-\d{2})(.*)$/s);
      return h("li", {}, ...(m ? [h("b", {}, m[1]), m[2]] : [x]));
    })));
}
/* 跌 50%：一張表（列＝動作，價格背景放最上面；欄＝兩段＋兩段方向是否相同）。格子文字直接用矩陣裡 Python 進位好的文字 */
function infDd50(M) {
  const segs = M.dd50.segs;
  const byId = Object.fromEntries([...M.prices, ...M.rows].map((r) => [r.id, r]));
  const order = [...M.dd50.rows.filter((r) => r.kind === "price"), ...M.dd50.rows.filter((r) => r.kind !== "price")];
  const same = (r) => {
    const ds = segs.map((s) => ((r.cells || {})[s.id] || {}).dir);
    const got = ds.filter((d) => d != null);
    if (got.length < 2) return "只有一段有資料";
    if (got.every((d) => d === "↑")) return "↑↑";
    if (got.every((d) => d === "↓")) return "↓↓";
    return "不同";
  };
  const rows = order.map((x) => {
    const r = byId[x.id];
    return h("tr", { "data-dd50": x.id }, h("td", {}, x.name, x.kind === "price" ? h("span", { class: "sub" }, "背景（價格，不是資金）") : null),
      ...segs.map((s) => h("td", {}, (r && r.txt && r.txt[s.id]) || "沒資料")), h("td", { class: "n" }, r ? same(r) : "—"));
  });
  return h("div", { class: "tbl-wrap inf-dd50" }, h("table", { class: "data inf-dd50-t" },
    h("thead", {}, h("tr", {}, h("th", {}, "動作"), ...segs.map((s) => h("th", {}, infSegName(s))), h("th", {}, "兩段方向是否相同"))),
    h("tbody", {}, rows)));
}

/* 修正組逐動作的符號檢定（登記後新增，見 POST_REG_CHANGES）。2026-11-28 規格 R：常駐的說明與卡片層級（infCorrNotes）放在圖下面，逐列的表（infCorrTable）收進「看數字」 */
function infCorrTable(M) {
  const CT = M.corr_test;
  const rows = CT.rows.map((x) => h("tr", { "data-ct": x.id }, h("td", {}, x.name), h("td", { class: "n" }, x.kn), h("td", { class: "n" }, x.p_txt),
    h("td", {}, x.bh === true ? "成立" : x.bh === false ? "不成立" : "未檢定（n < 3）"), h("td", {}, infGrade(x.grade))));
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data inf-corr" },
    h("thead", {}, h("tr", {}, h("th", {}, "動作"), h("th", {}, "k/n（多數方向）"), h("th", {}, "原始 p"), h("th", {}, `BH（q＝${CT.q}）`), h("th", {}, "等級"))),
    h("tbody", {}, rows)));
}
function infCorrNotes(M) {
  const CT = M.corr_test;
  return h("div", { class: "inf-ct" },
    h("p", { class: "inf-warn ces-warn inf-ct-m" }, ...emNums(CT.text)),
    h("p", { class: "inf-warn ces-warn inf-ct-card" }, h("b", {}, "修正組整體 "), infGrade(CT.card_grade), " ", ...emNums(CT.card_text)),
    h("p", { class: "inf-ct-rules" }, h("b", {}, "等級規則表（登記後更動）："), CT.grade_table.map((g) => `${g.rule}＝${g.grade}`).join("；") + "。"),
    h("p", { class: "note" }, `n 只算 ↑ 與 ↓（持平、不一致、沒資料、和前一段共用同一筆讀數的都不算）；n < 3 沒做檢定的 ${CT.rows.filter((x) => x.p == null).length} 個動作不在圖上，在「看數字」的表裡。`));
}

/* 推論 3：大跌之前，機構有沒有先動（order 30） */
window.INFER_SECTIONS.push({
  id: "lead", order: 30, title: "推論 3：大跌之前，機構有沒有先動？",
  summary: (ctx) => (ctx.data && ctx.data.lead ? ctx.data.lead.summary : null),
  render(host, ctx) {
    const D = ctx.data, L = D && D.lead;
    if (!L) { host.append(h("p", { class: "empty" }, "推論分頁還沒有資料。")); return; }
    const cr = L.peaks.filter((p) => p.group === "crisis");
    const table = (key, G, cls) => {
      const head = h("tr", {}, h("th", {}, "量（「先離開」的方向）"), ...cr.map((p) => h("th", {}, `${p.peak.slice(0, 4)} 高點`, h("span", { class: "sub" }, p.peak))),
        h("th", {}, "危機高點平均百分位"), h("th", {}, "等級"), h("th", {}, "修正組往先離開方向"));
      const rows = L.measures.map((m) => { const g = G(m); return h("tr", { "data-lead": m.id }, h("td", {}, m.name, h("span", { class: "sub" }, `先離開＝${m.want}`)),
        ...cr.map((p) => { const r = (m[key] || []).find((x) => x.peak === p.peak && x.id === p.id);
          return h("td", {}, r ? r.txt : "沒資料", r && r.pct_txt ? h("span", { class: "sub" }, r.pct_txt) : null,
            r && r.pub_txt ? h("span", { class: `sub inf-pubmark${r.public_before_peak ? "" : " inf-notpub"}` }, r.pub_txt) : null); }),
        h("td", { class: "n" }, g.mean_pct_txt || "—"), h("td", {}, infGrade(g.grade)), h("td", { class: "n" }, `${g.corr.leave}/${g.corr.n}`)); });
      return h("div", { class: "tbl-wrap" }, h("table", { class: `data inf-lead ${cls}` }, h("thead", {}, head), h("tbody", {}, rows)));
    };
    const scope = L.scope ? h("p", { class: "inf-warn ces-warn inf-scope" }, h("b", {}, "這一節問什麼："), L.scope) : null;
    const pubBox = h("div", { class: "inf-pubwrap" },
      h("p", { class: "inf-pubcount" }, h("b", {}, L.pub_count_txt || `${L.n_read} 筆高點前讀數裡，高點前外人看得到（已公布）的有 ${L.n_public} 筆。`)),
      h("ul", { class: "tw-notes inf-pubrules" }, Object.values(L.pub_rules || {}).map((x) => h("li", {}, x))),
      h("p", { class: "inf-twograde" }, "版本一（機構自己有沒有先動）：", infGrade(L.grade), "　版本二（只用高點前已公布的讀數，登記後新增）：", infGrade(L.grade_pub)));
    infBlocks(host, { question: "高點之前的 4 季／1 年內，資金有沒有「先」離開（先知），還是高點之後才動（跟隨）？", facts: L.facts, infer: L.infer, grade: L.grade, n: L.summary.n,
      limits: [D.prereg.lead_cap, D.prereg.lead_text, D.prereg.null_text + D.prereg.lead_null_stat,
        `比了 ${L.measures.length} 個量；年資料的隨機對照可抽的年份很少（13F 只有 ${(L.measures[0] || {}).n_pool ?? "—"} 個），百分位很粗。`,
        "13F 是年底對年底：高點前一年的「主動減」包含高點前幾個月以外的買賣；季中的進出看不到。"],
      figs: [scope, ivzEvent(D), ivzLeadStrip(D), pubBox],
      numbers: [h("div", { class: "inf-twover" },
        h("h4", { class: "inf-h4" }, "版本一：機構自己有沒有先動（部位日期早於高點）", " ", infGrade(L.grade)),
        table("rows", (m) => m, "inf-lead-orig"),
        h("h4", { class: "inf-h4" }, "版本二：只用高點前已公布的讀數（登記後新增）", " ", infGrade(L.grade_pub)),
        table("rows_pub", (m) => m.pub, "inf-lead-pub"),
        h("p", { class: "note" }, "版本二：高點前還沒公布的讀數換成當時已公布的最近一筆（13F 用再前一期）；隨機對照用同一組抽樣，等級照同一套規則。")),
        h("p", { class: "note" }, "百分位＝同樣的量在隨機挑的非高點日期上算 500 次，高點的讀數排第幾（0＝比全部隨機日期都低、100＝都高）。「先離開」的方向：科技比重↓、防禦類↑、PUT 占比↑、現金↑、股票淨部位↓。")] });
  },
});

/* 推論 4：現在的位置（order 40） */
window.INFER_SECTIONS.push({
  id: "now", order: 40, title: "推論 4：現在的位置",
  summary: (ctx) => (ctx.data && ctx.data.now ? ctx.data.now.summary : null),
  render(host, ctx) {
    const D = ctx.data, N = D && D.now;
    if (!N) { host.append(h("p", { class: "empty" }, "推論分頁還沒有資料。")); return; }
    const warn = h("p", { class: "inf-warn ces-warn" }, h("b", {}, N.warn), " ", h("a", { href: "#cot" }, "看熱錢部位分頁的事前登記檢定卡"),
      N.cot_verdict ? h("span", { class: "sub" }, ...emNums(N.cot_verdict)) : null);
    const head = h("tr", {}, h("th", {}, "指標"), h("th", {}, "現在（日期）"), h("th", {}, "自己歷史的百分位"), ...N.refs.map((x) => h("th", {}, x.name, h("span", { class: "sub" }, x.date))));
    const rows = N.rows.map((r) => h("tr", { "data-now": r.id }, h("td", {}, r.name),
      r.cur == null ? h("td", { colspan: 2 + N.refs.length }, "沒資料")
        : [h("td", {}, r.cur_txt, h("span", { class: "sub" }, r.date)),
          h("td", {}, h("b", {}, r.pct_txt), h("span", { class: "sub" }, r.hist), h("span", { class: "inf-trend" }, r.trend)),
          ...N.refs.map((x) => { const v = r.refs[x.id]; return h("td", {}, v ? v.txt : h("span", { class: "muted" }, "沒資料")); })]));
    infBlocks(host, { question: "把每個指標最新一筆放在自己的歷史裡，現在比歷次高點前高還是低？", facts: N.facts,
      infer: ["這一節只做描述：等級固定寫「描述，不是預測」。"], grade: N.grade, n: N.summary.n,
      limits: [N.warn, "資料日期各不相同：Form PF 落後約兩季、13F 季末後 45 天才公布、波克夏是年底、聯準會已停更（到 2025Q4）、CFTC 每週二。每個讀數旁邊都有日期。",
        "13F 合計每年有資料的家數不同（1999 年只有 2 家），和早年比要看家數；PUT ÷ CALL 是名目，不是權利金，也不一定是看空。"],
      figs: [warn, ivzNowMeters(D)],
      numbers: [h("div", { class: "tbl-wrap" }, h("table", { class: "data inf-now" }, h("thead", {}, head), h("tbody", {}, rows)))] });
  },
});

/* 分頁 */
function infDraw(root) {
  const D = GFD.infer;
  const ctx = { data: D, root };
  const secs = window.INFER_SECTIONS.slice().sort((a, b) => (a.order ?? 999) - (b.order ?? 999));
  root.replaceChildren(tabHead("推論：哪些說法資料撐得住、哪些撐不住",
    "每一條推論都照同一個順序：問題 → 資料顯示（只有事實）→ 推論與等級 → 反例與限制 → 樣本數。等級由程式依寫死的規則給，不是手寫。"));
  const g = h("div", { class: "grid" });
  root.append(g);
  if (D) {
    g.append(h("div", { class: "span-12 inf-top ces-warn" }, h("b", {}, "先看限制："), infList(D.limits),
      h("p", {}, h("b", {}, "等級規則："), D.grade_rules.map((x) => `「${x.grade}」＝${x.rule}`).join(" ")),
      infPostReg(D),
      D.viz && D.viz.changes ? h("div", { class: "inf-postreg inf-vizreg" }, h("p", {}, h("b", {}, "圖用的資料（只為呈現，不改任何判準、等級、檢定）：")),
        h("ul", { class: "tw-notes" }, D.viz.changes.map((x) => h("li", {}, x)))) : null));
  } else {
    g.append(h("p", { class: "empty span-12" }, "推論分頁還沒有資料（先執行 python3 gfd.py analyze）。"));
  }
  // 總表
  const sumRows = [];
  for (const s of secs) {
    let S = null;
    try { S = s.summary ? s.summary(ctx) : null; } catch (err) { console.error(err); }
    if (S) sumRows.push(h("tr", { "data-sec": s.id }, h("td", {}, h("a", { href: `#inf-${s.id}`, onclick: (e) => { e.preventDefault(); const t = document.getElementById(`inf-${s.id}`); if (t) jumpTo(t); } }, S.question)),
      h("td", {}, ...emNums(S.answer)), h("td", {}, infGrade(S.grade)), h("td", {}, S.n)));
  }
  let ov = null;
  try { ov = D ? ivzOverview(D, GFD.infer_tests) : null; } catch (err) { console.error(err); }
  if (ov) {
    const co = card({ title: "總覽：每個問題，實際有訊號的個數 vs 純運氣", span: 12, sub: "一眼看結論：藍條沒超過黑色刻度＝和運氣分不開。數字與等級都是下面各卡既有的結果，這張只是把它們畫在一起。" });
    co.el.id = "inf-overview";
    co.body.append(ov);
    g.append(co.el);
  }
  const cs = card({ title: "總表：每條推論一句話", span: 12, sub: "點問題跳到那一張卡。" });
  cs.el.id = "inf-summary";
  cs.body.append(sumRows.length ? h("div", { class: "tbl-wrap" }, h("table", { class: "data inf-sum" },
    h("thead", {}, h("tr", {}, h("th", {}, "問題"), h("th", {}, "一句話答案"), h("th", {}, "等級"), h("th", {}, "樣本數"))), h("tbody", {}, sumRows)))
    : h("p", { class: "muted" }, "還沒有任何推論。"));
  g.append(cs.el);
  for (const s of secs) {
    const c = card({ title: s.title || s.id, span: 12 });
    c.el.id = `inf-${s.id}`;
    c.el.classList.add("inf-sec");
    c.el.dataset.sec = s.id;
    let S = null;
    try { S = s.summary ? s.summary(ctx) : null; } catch (err) { console.error(err); }
    if (S) c.tools.append(h("span", { class: "inf-meta" }, infGrade(S.grade), h("span", { class: "inf-n" }, `樣本：${S.n}`)));
    try { s.render(c.body, ctx); } catch (err) {
      console.error(err);
      c.body.replaceChildren(h("p", { class: "empty" }, `這張卡繪製失敗：${err.message}`));
    }
    g.append(c.el);
  }
}
TABS.infer = (root) => {
  const ticket = root._infTicket = {};
  const secs = window.INFER_SECTIONS.slice();
  const waits = [infNeed(), ...secs.map((s) => (typeof s.ready === "function" ? Promise.resolve().then(() => s.ready()).catch((e) => { console.warn(e); }) : null))];
  if (GFD.infer !== undefined && secs.every((s) => typeof s.ready !== "function")) { infDraw(root); return; }
  root.replaceChildren(loadingNote("載入資料中…"));
  Promise.all(waits).then(() => {
    if (root._infTicket !== ticket) return;
    try { infDraw(root); addToc(root); } catch (err) {
      root.replaceChildren(h("p", { class: "empty" }, `這個分頁繪製失敗：${err.message}`));
      console.error(err);
    }
  }, (err) => {
    if (root._infTicket !== ticket) return;
    root.replaceChildren(loadFailed(err, () => TABS.infer(root)));
    delete root.dataset.range;
  });
};
