"use strict";
/* 推論分頁的兩個事前登記檢定（2026-11-27，gfd/infer_tests.py → data/infer/tests.json，延後載入鍵 infer_tests）
   (A) order 20：熱錢部位的變化走在價格前面還是後面？公布之後外人還剩多少資訊？
   (B) order 50：機構在 13F 主動加碼的產業，之後一年相對大盤有沒有比較好？
   掛在 window.INFER_SECTIONS（分頁骨架在 28-infer.js，不在這裡）：{id, title, order, render(host, ctx), summary(ctx), ready()}（load 是 ready 的別名）。
   ready() 回傳 Promise；summary(ctx) 直接回傳 tests.json 的 sections[].summary（Python 產生，JS 不另外組字串），還沒載入時回 null。
   資料自己載入（不經 applyLazy，同 27-hfagg.js），圖是純 SVG。數字從 JSON 的原始值只四捨五入一次（ROUND_HALF_UP，同 Python）。 */

let IT_P = null;
function itNeed() {
  if (GFD.infer_tests !== undefined) return Promise.resolve(GFD.infer_tests);
  if (IT_P) return IT_P;
  const src = (typeof LAZY !== "undefined" && LAZY) ? LAZY.infer_tests : null;
  if (!src) { GFD.infer_tests = null; return Promise.resolve(null); }
  IT_P = (src[0] === "#"
    ? new Promise((ok) => setTimeout(ok, 0)).then(() => { const el = document.getElementById(src.slice(1)); return el ? JSON.parse(el.textContent) : null; })
    : fetch(src).then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); }))
    .then((v) => { GFD.infer_tests = v; return v; }, (err) => { IT_P = null; throw err; });
  return IT_P;
}

/* ROUND_HALF_UP：對 JSON 數字的最短十進位字串做進位（不用 toFixed，二進位誤差會讓 0.125 變 0.12） */
function itRound(v, d) {
  if (!fin(v)) return null;
  const a = Math.abs(v);
  let str = String(a);
  if (/e/i.test(str)) str = a.toFixed(14);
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
const itN = (v, d = 2) => { const r = itRound(v, d); return r == null ? "—" : r; };
const itS = (v, d = 2) => { const r = itRound(v, d); return r == null ? "—" : (r[0] === "-" ? r : "+" + r); };
const IT_TONE = { "站得住": "ok", "有一點跡象": "meh", "看不出來": "bad", "資料不足": "bad" };
const itGrade = (g) => h("span", { class: `pill pill-${IT_TONE[g] || "bad"} it-grade` }, g || "—");
const itNA = (why) => h("p", { class: "empty it-na" }, "資料暫時取不到", why ? `（${why}）` : "", "。");
const IT_FREQ = { w: "週", q: "季", y: "年" };
const IT_HYP = { H1: "追價（k = −1）", H2: "領先（k = +1）", H2_avail: "公布後才用" };

/* 長條圖：bars＝[{x 標籤, v 值, hi 是否強調}]；縱軸是相關係數（−1～1 的一段） */
function itBars(host, bars, o = {}) {
  const W = Math.max(260, host.clientWidth || 600), H = o.height || 170;
  const ml = 40, mr = 8, mt = 10, mb = 34, pw = W - ml - mr, ph = H - mt - mb;
  const vals = bars.map((b) => b.v).filter(fin);
  if (!vals.length) { host.replaceChildren(h("p", { class: "muted" }, "沒有資料")); return; }
  const m = Math.max(o.min || 0.2, ...vals.map(Math.abs)) * 1.12;
  const n = bars.length, bw = Math.max(3, (pw / n) * 0.62);
  const X = (i) => ml + ((i + 0.5) / n) * pw, Y = (v) => mt + (1 - (v + m) / (2 * m)) * ph;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", class: "it-chart", "aria-label": o.label || "長條圖" });
  for (const t of [-m, -m / 2, 0, m / 2, m]) {
    const tv = Number(t.toPrecision(2));
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(t), y2: Y(t), style: `stroke:${t === 0 ? "var(--line-strong)" : "var(--grid)"};stroke-width:1` }));
    svg.append(sv("text", { x: ml - 6, y: Y(t) + 3.5, "text-anchor": "end" }, t === 0 ? "0" : tv.toFixed(2)));
  }
  const every = Math.ceil(n / Math.max(4, Math.floor(pw / 34)));
  bars.forEach((b, i) => {
    if (fin(b.v)) {
      svg.append(sv("rect", { x: X(i) - bw / 2, y: Y(Math.max(0, b.v)), width: bw, height: Math.max(1, Math.abs(Y(b.v) - Y(0))), rx: 1.5,
        class: "it-bar" + (b.hi ? " it-bar-hi" : ""), style: `fill:${b.v >= 0 ? "var(--div-pos)" : "var(--div-neg)"}` }));
    }
    if (i % every === 0 || b.hi) svg.append(sv("text", { x: X(i), y: H - mb + (o.timeX ? 17 : 14), "text-anchor": "middle", class: [b.hi ? "it-tick-hi" : "", o.timeX ? "xtime" : ""].join(" ").trim() }, String(b.x)));
    const hit = sv("rect", { x: X(i) - pw / n / 2, y: mt, width: pw / n, height: ph, class: "hit" });
    hit.addEventListener("pointermove", (e) => showTip(`<div class="tip-h">${esc(o.xName || "")} ${esc(String(b.x))}</div><div>${esc(o.yName || "相關")} <b class="mono">${itS(b.v, 3)}</b>${b.n != null ? `　n = ${b.n}` : ""}</div>`, e.clientX, e.clientY));
    hit.addEventListener("pointerleave", hideTip);
    svg.append(hit);
  });
  if (fin(o.mean)) {   // 2026-11-28 規格 R：平均線（只畫在圖上）
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(o.mean), y2: Y(o.mean), class: "ivz-meanline" }));
    svg.append(sv("text", { x: ml + pw - 2, y: Y(o.mean) - 4, "text-anchor": "end", class: "lbl it-mean-lbl ivz-halo" }, `${o.meanName || "平均"} ${itS(o.mean, 3)}`));
  }
  if (o.left) svg.append(sv("text", { x: ml, y: H - 4, class: "lbl", style: "font-size:11px" }, o.left));
  if (o.right) svg.append(sv("text", { x: ml + pw, y: H - 4, class: "lbl", "text-anchor": "end", style: "font-size:11px" }, o.right));
  host.replaceChildren(svg);
}
function itPlot(bars, o) {
  const box = h("div", { class: "chart it-plot" });
  // 等呼叫端把 box 放進頁面（同一個工作內）之後再量寬度：看得見就當場畫，看不見（分頁隱藏）才等 requestAnimationFrame／ResizeObserver
  queueMicrotask(() => mount(box, () => itBars(box, bars, o)));
  return box;
}
/* 「…最低的是 Bridgewater 12 個月（−0.321…）；登記的是單尾（IC > 0），反方向不檢定，只是描述。」是 gfd/infer_tests.py 產生、存在 tests.json 的字串（不改資料）；
   顯示時在這一句後面緊接一句常駐說明，免得被聽成「有反向訊號」。家數從 tests 裡「各家自己」的檢定（id 以 inst_ 開頭）數出來，不寫死 */
const itNInst = (tests) => (tests || []).filter((x) => String(x.id).startsWith("inst_")).length;
function itSeenLi(t, nInst) {
  const li = h("li", {}, ...emNums(t));
  if (String(t).includes("反方向不檢定")) li.append(" ", h("span", { class: "it-revnote" }, `反方向沒有事前登記檢定；這是看到結果之後，才從所有次要檢定（各家機構自己的，加上幾個合計版本）裡挑出最極端的一個。事後才看到的方向不能當成「跟它反著做」的依據，要另外登記、用之後的新資料才能檢驗。`));
  return li;
}
const itLimits = (lims, post) => h("div", { class: "it-lim" }, h("b", {}, "限制（會改變結論的，常駐）"),
  h("ul", {}, lims.map((t) => h("li", {}, t))),
  h("p", { class: "it-post" }, h("b", {}, "登記後的更動："), post && post.length ? post.join("；") : "無（判準在跑真資料之前先 commit，之後沒有改過）"));

/* ── 檢定 A ── */
function itSeenLL(c) {
  const ll = c.leadlag || [];
  const at = (k) => (ll.find((v) => v.k === k) || {}).r;
  const big = ll.filter((v) => fin(v.r)).reduce((a, v) => (!a || Math.abs(v.r) > Math.abs(a.r) ? v : a), null);
  return `${c.name}：前一期（k = −1）相關 ${itS(at(-1))}、下一期（k = +1）${itS(at(1))}、同一期（k = 0）${itS(at(0))}；`
    + (big ? `−${ll.length >> 1}～+${ll.length >> 1} 期裡絕對值最大的在 k = ${big.k}（${itS(big.r)}）。` : "");
}
function itDrawA(host, S) {
  if (!S || !S.A) { host.replaceChildren(itNA(S && S.why)); return; }
  const X = S.A, SM = X.summary, cells = X.cells.filter((c) => c.hyp);
  const sel = h("select", { class: "it-sel", "aria-label": "選一組看領先落後圖" }, cells.map((c, i) => h("option", { value: String(i) }, c.name)));
  const plotHost = h("div", { class: "it-llwrap" });
  const seen = h("p", { class: "it-seen" });
  const draw = () => {
    const c = cells[Number(sel.value) || 0];
    const L = c.leadlag.length >> 1;
    plotHost.replaceChildren(itPlot(c.leadlag.map((v) => ({ x: v.k, v: v.r, n: v.n, hi: v.k === -1 || v.k === 1 })),
      { label: `${c.name} 領先落後相關（橫軸 k，${IT_FREQ[c.freq]}）`, xName: "k =", left: `← 部位跟在價格後面（k < 0）`, right: `部位走在價格前面（k > 0）→`, min: 0.15 }));
    seen.replaceChildren(h("b", {}, "看到什麼："), ...emNums(itSeenLL(c)), h("span", { class: "sub" }, `（只有 k = −1、+1 兩格有檢定；其他 k 只畫圖。單位：${IT_FREQ[c.freq]}，最多 ±${L} 期）`));
  };
  sel.addEventListener("change", draw);
  const rows = [];
  for (const c of cells) for (const hk of ["H1", "H2", "H2_avail"]) {
    const Hh = c.hyp[hk];
    rows.push(h("tr", { "data-g": c.id, "data-h": hk }, h("td", {}, c.name, h("span", { class: "sub" }, `${IT_FREQ[c.freq]}；${Hh.first || "—"}～${Hh.last || "—"}`)),
      h("td", {}, IT_HYP[hk]), h("td", { class: "n" }, itS(Hh.r, 3)), h("td", { class: "n" }, itN(Hh.p, 3)),
      h("td", { class: "n" }, Hh.sig ? "是" : "否"), h("td", { class: "n" }, itN(Hh.pct, 0)), h("td", { class: "n" }, String(Hh.n)), h("td", {}, itGrade(Hh.grade))));
  }
  const D = GFD.infer || null;
  let figs = [];
  try { figs = [ivzScatter(S, D), ivzLLGrid(S), ivzNullHist(S)]; } catch (err) { console.error(err); }
  host.replaceChildren(
    h("p", { class: "it-q" }, h("b", {}, "問題："), X.question),
    h("p", { class: "it-how" }, h("b", {}, "做法："), X.method),
    h("p", { class: "ces-warn it-count" }, `一共比了 ${SM.m_main + SM.m_avail} 個檢定：${X.n_groups} 組 × 追價、領先＝${SM.m_main} 個一起做多重比較校正（BH，q = 0.10），`
      + `另外「公布後才用」${SM.m_avail} 個自成一族校正。判準 ${S.registered} 先 commit 再跑（區塊長度、重排 ${S.prereg.A.perms} 次、種子 ${S.prereg.A.seed}、等級規則都事前寫死）。`),
    ...figs.filter(Boolean),
    h("div", { class: "it-sec" }, h("h4", {}, "放大看一組：領先落後圖"), h("label", { class: "it-pick" }, "組別 ", sel), plotHost, seen),
    h("div", { class: "it-sec" }, h("h4", {}, "資料顯示"), h("ul", { class: "it-list" }, X.seen.map((t) => h("li", {}, ...emNums(t))))),
    h("div", { class: "it-sec it-verdict" }, h("h4", {}, "推論與等級"),
      h("p", {}, "跟在價格後面（追價）：", itGrade(SM.grade_chase), "　走在價格前面（領先）：", itGrade(SM.grade_lead), "　公布後外人能用：", itGrade(SM.grade_avail)),
      h("p", { class: "it-effect" }, ...emNums(X.effect)),
      h("p", {}, ...emNums(X.answer)),
      h("p", { class: "it-v1" }, `原規則（登記時）的卡片等級：追價 ${SM.grade_chase_v1}、領先 ${SM.grade_lead_v1}、公布後可用 ${SM.grade_avail_v1}。`
        + `登記後的更動 1（更保守）：原始 p ≤ 0.10 的組數要超過隨機對照的第 95 百分位才算「有一點跡象」——追價 ${SM.raw10_chase} 組（門檻 ${SM.null_p95_chase}）、`
        + `領先 ${SM.raw10_lead} 組（門檻 ${SM.null_p95_lead}）、公布後 ${SM.raw10_avail} 組（門檻 ${SM.null_p95_avail}）。`),
      h("p", { class: "note" }, "等級規則（事前寫死）：BH 校正後成立而且勝過隨機對照第 95 百分位＝站得住；原始 p ≤ 0.10 但沒過校正＝有一點跡象；其他＝看不出來；配對少於 20 期＝資料不足。"
        + "卡片的總等級：任一組站得住＝站得住；「有一點跡象」要原始 p ≤ 0.10 的組數超過隨機對照的第 95 百分位（登記後的更動 1），否則看不出來。")),
    itLimits(X.limits, S.post_reg),
    moreBox("看數字（結果表：16 組 × 3 個假說）", h("div", { class: "it-sec" }, h("h4", {}, "結果表"),
      h("div", { class: "tbl-wrap" }, h("table", { class: "data it-tab it-tab-a" },
        h("thead", {}, h("tr", {}, h("th", {}, "組別"), h("th", {}, "假說"), h("th", { class: "n" }, "相關"), h("th", { class: "n" }, "原始 p"),
          h("th", { class: "n" }, "校正後成立"), h("th", { class: "n" }, "隨機對照百分位"), h("th", { class: "n" }, "樣本數（期）"), h("th", {}, "等級"))),
        h("tbody", {}, rows))),
      h("p", { class: "note" }, "相關＝部位變化 × 報酬（Pearson）。追價是單尾（> 0）、其他雙尾。隨機對照百分位＝實際值在 500 條同樣自相關（AR(1)）的隨機部位序列裡排第幾（追價比相關、其他比絕對值）。"))),
    moreBox("判準全文與對帳", h("ul", { class: "it-list" },
      Object.entries(S.prereg.A.hypotheses).map(([k, v]) => h("li", {}, `${k}：${v}`)),
      h("li", {}, `區塊長度：週 ${S.prereg.A.block.w}、季 ${S.prereg.A.block.q}、年 ${S.prereg.A.block.y} 期；重排 ${S.prereg.A.perms} 次；隨機對照 ${S.prereg.A.random_control.n} 條（種子 ${S.prereg.A.random_control.seed}）`),
      h("li", {}, `可得性：Form PF 季末 + ${S.prereg.A.avail.pf_days} 天、13F 年底 + ${S.prereg.A.avail.f13_days} 天、CFTC 部位日 + ${S.prereg.A.avail.cot_days} 天後第一個收盤`),
      ...(S.recon || []).map((r) => h("li", {}, `${r.ok ? "相符" : r.ok == null ? "沒有對帳" : "不符"}：${r.check}`)))),
  );
  draw();
}

/* ── 檢定 B ── */
function itDrawB(host, S) {
  if (!S || !S.B) { host.replaceChildren(itNA(S && S.why)); return; }
  const X = S.B, M = X.tests[0];
  const pos = M.ic.filter((v) => v > 0).length;
  const seen = `${M.n} 年裡 IC > 0 的有 ${pos} 年；平均 ${itS(M.mean, 3)}，隨機打亂的 90% 範圍 ${itS(M.null_lo, 3)}～${itS(M.null_hi, 3)}；`
    + `最高 ${itS(Math.max(...M.ic), 3)}（${M.years[M.ic.indexOf(Math.max(...M.ic))]} 年的 13F）、最低 ${itS(Math.min(...M.ic), 3)}（${M.years[M.ic.indexOf(Math.min(...M.ic))]}）。`;
  const all = X.tests.concat([X.reverse]);
  const VT = ((GFD.infer || {}).viz || {}).tests || {};
  const fig5a = ivzFig("5a", { title: "歷年 IC（主要檢定：等權、12 個月）",
    how: `每根長條是一年：8 個產業「主動加碼排名」和「之後 12 個月相對 S&P 500 報酬排名」的等級相關（+1＝完全一致、−1＝完全相反）。黑色橫線是 ${M.n} 年的平均。`
      + "下面那一條：灰色帶＝每年把產業標籤隨機打亂時「平均 IC」的第 5～95 百分位，黑點＝實際的平均 IC；黑點在灰帶裡＝和隨機分不開。灰帶是平均的範圍，不是單一年的範圍，不要拿單一年的長條和它比。",
    body: h("div", {}, itPlot(M.years.map((y, i) => ({ x: y, v: M.ic[i], n: 8 })), { label: "主要檢定的歷年 rank IC（橫軸是 13F 的年份，縱軸是等級相關）", timeX: true, xName: "13F 年份", yName: "rank IC", min: 0.3, mean: M.mean, meanName: "平均" }),
      h("p", { class: "ivz-sub" }, "平均 IC vs 隨機打亂（第 5～95 百分位）"), ivzMeanStrip(M, "主要檢定的平均 IC")),
    after: h("p", { class: "it-seen" }, h("b", {}, "看到什麼："), ...emNums(seen), h("span", { class: "sub" }, "（橫軸是 13F 的年底，報酬是隔年 3 月起 12 個月）")),
    table: ivzTable(["13F 年份", "rank IC"], M.years.map((y, i) => [String(y), itS(M.ic[i], 3)])) });
  let fig5b = null, fig5c = null;
  try { fig5b = ivzBGroups(VT.b_groups); fig5c = ivzCases(VT.b_cases); } catch (err) { console.error(err); }
  host.replaceChildren(
    h("p", { class: "it-q" }, h("b", {}, "問題："), X.question),
    h("p", { class: "it-how" }, h("b", {}, "做法："), X.method),
    h("p", { class: "ces-warn it-count" }, `一共 ${X.m} 個檢定一起做多重比較校正（BH，q = 0.10）：主要 1 個（等權、12 個月、全部機構）＋次要 ${X.m - 1} 個（3 個月、市值加權、11 家各自、focus 五家）；`
      + `反向檢查（追價）另算 1 個。${X.ext ? `另外並列「加進醫療、通訊、房地產」的版本（登記後的更動 2）再 ${X.ext.m} ＋ 1 個，檢定 B 一共 ${X.n_tests_all} 個。` : ""}只用 13F 公布後的報酬（隔年 3 月起）。判準 ${S.registered} 先 commit 再跑。`),
    fig5a, fig5b, fig5c,
    h("div", { class: "it-sec" }, h("h4", {}, "資料顯示"), h("ul", { class: "it-list" }, X.seen.map((t) => itSeenLi(t, itNInst(X.tests))))),
    h("div", { class: "it-sec it-verdict" }, h("h4", {}, "推論與等級"), h("p", {}, "卡片等級：", itGrade(X.grade)), h("p", {}, ...emNums(X.answer)),
      h("p", { class: "it-v1" }, `原規則（登記時）的等級：${X.grade_v1}。登記後的更動 1：15 個檢定裡原始 p ≤ 0.10 的有 ${X.n_raw10} 個，隨機對照的第 95 百分位是 ${X.null_p95} 個。`)),
    X.ext ? itExt(X.ext) : null,
    h("div", { class: "it-sec" }, h("h4", {}, "會議提到的三個例子（只列事實，不是檢定）"),
      ...X.cases.map((cs) => h("div", { class: "it-case" }, h("p", { class: "it-case-h" }, h("b", {}, cs.title)), h("ul", { class: "it-list" }, cs.items.map((it) => h("li", {}, ...emNums(it.text))))))),
    itLimits(X.limits, S.post_reg),
    moreBox("看數字（結果表與產業對應的價格序列）",
      h("div", { class: "it-sec" }, h("h4", {}, "結果表"),
        h("div", { class: "tbl-wrap" }, h("table", { class: "data it-tab it-tab-b" },
          h("thead", {}, h("tr", {}, h("th", {}, "檢定"), h("th", { class: "n" }, "平均 IC"), h("th", { class: "n" }, "t 值"), h("th", { class: "n" }, "原始 p"),
            h("th", { class: "n" }, "校正後成立"), h("th", { class: "n" }, "隨機對照百分位"), h("th", { class: "n" }, "樣本數（年）"), h("th", {}, "等級"))),
          h("tbody", {}, all.map((x) => h("tr", { "data-t": x.id, class: x.primary ? "it-primary" : "" }, h("td", {}, x.label), h("td", { class: "n" }, itS(x.mean, 3)),
            h("td", { class: "n" }, itN(x.t, 2)), h("td", { class: "n" }, itN(x.p, 3)), h("td", { class: "n" }, x.sig ? "是" : "否"), h("td", { class: "n" }, itN(x.pct, 0)),
            h("td", { class: "n" }, String(x.n)), h("td", {}, itGrade(x.grade))))))),
        h("p", { class: "note" }, "IC＝每年 8 個產業「主動加碼排名」和「之後相對 S&P 500 報酬排名」的等級相關，+1＝完全一致、−1＝完全相反。p 是單尾（IC > 0）；反向檢查是雙尾。隨機對照＝每年把產業標籤打亂 2000 次。")),
      h("div", { class: "it-sec" }, h("h4", {}, "產業對應的價格序列"),
        h("div", { class: "tbl-wrap" }, h("table", { class: "data it-tab it-tab-px" },
          h("thead", {}, h("tr", {}, h("th", {}, "產業"), h("th", {}, "價格序列"), h("th", {}, "日線起始"))),
          h("tbody", {}, Object.entries(X.sector_px).map(([s, v]) => h("tr", {}, h("td", {}, s), h("td", {}, v.px), h("td", {}, v.first || "—"))),
            Object.keys(X.sector_unmatched_prereg || {}).map((s) => {
              const v = X.ext && X.ext.sector_px[s];
              return h("tr", { class: "it-unm" }, h("td", {}, s), h("td", {}, v ? `${v.px}（登記後補抓，只用在並列版與案例）` : "對不到"), h("td", {}, v ? v.first : (X.sector_unmatched[s] || "—")));
            })))))),
  );
}

/* 檢定 B 的並列版（登記後的更動 2：加進 XLV／XLC／XLRE） */
function itExt(E) {
  return h("div", { class: "it-sec it-ext" }, h("h4", {}, E.label),
    h("p", { class: "ces-warn" }, "這一版是登記後才加的（更動 2），不是主要結果；XLC 2018-06、XLRE 2015-10 以前的窗口那個產業照實缺，那一年只用有價格的產業。"),
    h("div", { class: "tbl-wrap" }, h("table", { class: "data it-tab it-tab-bx" },
      h("thead", {}, h("tr", {}, h("th", {}, "檢定"), h("th", { class: "n" }, "平均 IC"), h("th", { class: "n" }, "t 值"), h("th", { class: "n" }, "原始 p"),
        h("th", { class: "n" }, "校正後成立"), h("th", { class: "n" }, "隨機對照百分位"), h("th", { class: "n" }, "樣本數（年）"), h("th", {}, "等級"))),
      h("tbody", {}, E.tests.concat([E.reverse]).map((x) => h("tr", { "data-t": x.id }, h("td", {}, x.label), h("td", { class: "n" }, itS(x.mean, 3)),
        h("td", { class: "n" }, itN(x.t, 2)), h("td", { class: "n" }, itN(x.p, 3)), h("td", { class: "n" }, x.sig ? "是" : "否"), h("td", { class: "n" }, itN(x.pct, 0)),
        h("td", { class: "n" }, String(x.n)), h("td", {}, itGrade(x.grade))))))),
    h("ul", { class: "it-list" }, E.seen.map((t) => itSeenLi(t, itNInst(E.tests)))),
    h("p", {}, "這一版的卡片等級：", itGrade(E.grade), `（原規則 ${E.grade_v1}）`));
}

function itSection(drawer) {
  return (host) => {
    host.replaceChildren(loadingNote("載入推論檢定資料中…"));
    itNeed().then((S) => drawer(host, S), (err) => host.replaceChildren(itNA(err.message)));
  };
}
/* 總表那一列：直接回傳 tests.json 的 sections[].summary（Python 產生） */
const itSum = (id, q) => () => {
  const S = GFD.infer_tests;
  if (S === undefined) return null;
  const sec = S && (S.sections || []).find((x) => x.id === id);
  return sec ? sec.summary : { question: q, answer: "資料暫時取不到", grade: "資料不足", n: "—" };
};
window.INFER_SECTIONS = window.INFER_SECTIONS || [];
window.INFER_SECTIONS.push(
  { id: "leadlag", title: "熱錢領先還是落後？（事前登記檢定）", order: 20, render: itSection(itDrawA), summary: itSum("leadlag", "熱錢部位走在價格前面還是後面？"), ready: itNeed, load: itNeed },
  { id: "rotation", title: "機構主動加碼的產業，之後有沒有比較好？（事前登記檢定）", order: 50, render: itSection(itDrawB), summary: itSum("rotation", "機構主動加碼的產業之後有沒有比較好？"), ready: itNeed, load: itNeed });
