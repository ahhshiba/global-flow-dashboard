"use strict";
/* 機構檔案：五大市場卡「五大市場：比例、走勢與標的」（2026-11-27，規格 M；gfd/inst_five.py）
   每家一張，在「一句話看懂」之後。五列：股市、債市、匯市、商品、現金。每列：各來源的最新值（常駐寫分母與日期；滑過或點一下看來源）、
   每個來源一張小折線（橫軸時間、縱軸占該來源分母的％；不同來源各畫各的，不疊在同一個座標）、規則產生的「看到什麼」、「看標的」按鈕展開明細。
   擁有者會議：「不用花時間做漂亮網頁」「圖表簡單（橫軸時間、縱軸比例）」。
   明細是每家一個檔（GFD.profiles.five_src：公開版 docs/data/five_<機構>.json，本機版同頁 JSON 區塊），按「看標的」才載入；
   N-PORT 的明細沿用持股明細檔（holdings_<機構>.json 的 nport.funds[].groups），不另存一份。 */

const FIVE_D = {}, FIVE_DP = {};
function fiveDetail(P, key) {
  if (FIVE_D[key]) return Promise.resolve(FIVE_D[key]);
  const src = (P.five_src || {})[key];
  if (!src) return Promise.reject(new Error("這個版本沒有五大市場明細檔（先跑 python3 gfd.py analyze，再 build）"));
  if (!FIVE_DP[key]) {
    const get = src[0] === "#"
      ? new Promise((ok) => setTimeout(ok, 0)).then(() => JSON.parse(document.getElementById(src.slice(1)).textContent))
      : fetch(src).then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); });
    FIVE_DP[key] = get.then((v) => (FIVE_D[key] = v), (err) => { delete FIVE_DP[key]; throw err; });
  }
  return FIVE_DP[key];
}

function fivePct(v) {
  if (!fin(v)) return "—";
  if (v === 0) return "0%";
  const a = Math.abs(v), s = v < 0 ? "−" : "";
  return s + (a >= 0.1 ? (100 * a).toFixed(0) : a >= 0.001 ? (100 * a).toFixed(1) : (100 * a).toFixed(2)) + "%";
}

/* 小折線：series＝[{ key, label, color, dash, r（圓點半徑，預設 2.3）, pts:[{x, v, lab, cut（不和前一點連線）}] }]；縱軸含 0（淨部位可以是負的）；相鄰兩點的橫軸距離 > gap 就斷開。
   系列依序畫，後面的在上層 */
function fiveChart(series, opts = {}) {
  const plot = h("div", { class: "chart five-ch" });
  const draw = () => {
    const all = series.flatMap((s) => s.pts).filter((p) => fin(p.v));
    if (!all.length) { plot.replaceChildren(h("p", { class: "muted" }, "沒有資料")); return; }
    const W = Math.max(220, plot.clientWidth || 300), H = opts.height || 150, ml = 40, mr = 8, mt = 8, mb = 20, pw = W - ml - mr, ph = H - mt - mb;
    const xs = all.map((p) => p.x), x0 = Math.min(...xs), x1 = Math.max(...xs);
    const vs = all.map((p) => p.v), lo = Math.min(0, ...vs), hi = Math.max(0.01, ...vs);
    const t = linTicks(lo, hi, 3);
    const X = (x) => ml + ((x - x0) / ((x1 - x0) || 1)) * pw, Y = (v) => mt + (1 - (v - t.min) / ((t.max - t.min) || 1)) * ph;
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", class: "five-svg",
      "aria-label": `${opts.label || "折線"}：${series.map((s) => s.label).join("、")}` });
    // 刻度標籤的小數位數依刻度間距決定，保證相鄰標籤不重複（範圍很小時例如 0～0.05%）
    const stp = t.ticks.length > 1 ? Math.abs(t.ticks[1] - t.ticks[0]) : 1;
    let dg = Math.max(0, Math.ceil(-Math.log10(100 * stp) - 1e-9));
    const lab = opts.yfmt || ((v) => `${(100 * v).toFixed(dg).replace(/^-/, "−")}%`);       // yfmt：縱軸不是比例時（例：選擇權名目金額）
    while (!opts.yfmt && dg < 6 && new Set(t.ticks.map(lab)).size < t.ticks.length) dg++;
    for (const v of t.ticks) svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(v), y2: Y(v), class: v === 0 ? "five-zero" : "five-grid" }),
      sv("text", { x: ml - 4, y: Y(v) + 3.5, "text-anchor": "end", class: "five-yt" }, lab(v)));
    const span = Math.max(1, x1 - x0), step = Math.max(1, Math.ceil(span / Math.max(2, Math.floor(pw / 46))));
    const yrs = [];
    for (let x = Math.ceil(x0 - 1e-9); x <= x1 + 1e-9; x += step) yrs.push(x);
    // 2026-12-10「都要加時間在橫軸」：期間短到放不下兩個年份（例：N-PORT 只有 5 季）就改標各點的季別（2025Q2…），太擠就隔幾個標一個
    const ptLab = (p) => p.q || String(p.lab || "").replace(/[（(].*$/, "").trim();
    const pq = [...new Map(all.filter((p) => ptLab(p)).sort((a, b) => a.x - b.x).map((p) => [p.x, ptLab(p)])).entries()];
    if (yrs.length < 2 && pq.length >= 2) {
      const every = Math.max(1, Math.ceil(pq.length / Math.max(2, Math.floor(pw / 58))));
      pq.forEach(([x, t], i) => { if (i % every === 0) svg.append(xtText(X(x), H - 5, t, W)); });
    } else {
      for (const x of yrs) svg.append(xtText(X(x), H - 5, String(x), W));
      if (x1 - x0 < 1) svg.append(sv("text", { x: ml + pw / 2, y: H - 5, "text-anchor": "middle" }, all[0].lab || ""));
    }
    const gap = opts.gap || 1.01;
    for (const s of series) {
      let d = "", prev = null;
      for (const p of s.pts) {
        if (!fin(p.v)) { prev = null; continue; }
        d += `${prev != null && p.x - prev <= gap && !p.cut ? "L" : "M"}${X(p.x).toFixed(1)},${Y(p.v).toFixed(1)}`;
        prev = p.x;
      }
      svg.append(sv("path", { d, class: "five-line", style: `stroke:${s.color}${s.dash ? ";stroke-dasharray:" + s.dash : ""}` }));
      for (const p of s.pts) if (fin(p.v)) {
        const c = sv("circle", { cx: X(p.x), cy: Y(p.v), r: s.r || 2.3, style: `fill:${s.color}` });
        c.append(sv("title", {}, `${p.lab || p.x}：${s.label} ${(opts.vfmt || fivePct)(p.v)}`));
        svg.append(c);
      }
    }
    plot.replaceChildren(svg);
  };
  const legend = series.length > 1 ? h("div", { class: "five-lg" }, series.map((s) => h("span", {},
    h("i", { class: s.dash ? (s.dash === "2 2" ? "pf5-dash pf5-dot" : "pf5-dash") : null, style: s.dash ? `border-top-color:${s.color}` : `background:${s.color}` }), s.label))) : null;
  draw();
  mount(plot, draw);
  return h("div", { class: "five-chw" }, legend, plot);
}

/* 標的明細（點「看標的」才載入） */
function fiveRows(rows, eq) {
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data five-tbl" },
    h("thead", {}, h("tr", {}, h("th", { class: "n" }, "#"), h("th", {}, "名稱"), h("th", { class: "n" }, "市值"), h("th", { class: "n" }, "占 13F"), h("th", {}, "判定規則"))),
    h("tbody", {}, rows.length ? rows.map((r, i) => h("tr", {}, h("td", { class: "n" }, String(i + 1)),
      h("td", {}, r[0], h("span", { class: "sub" }, [r[1], r[4]].filter(Boolean).join("；"))),
      h("td", { class: "n" }, fiveUsd(r[2])), h("td", { class: "n" }, fivePct(r[3])), h("td", {}, r[5] === "prn" ? "PRN（可轉債）" : r[5] === "unresolved" ? "基金未細分" : r[5])))
      : h("tr", {}, h("td", { colspan: "5", class: "muted" }, "這一期沒有。")))));
}

function five13Detail(P, x, mk, F, host) {
  const ps = F.f13.periods;
  let pi = ps.length - 1;
  const box = h("div");
  const draw = () => {
    const Pd = ps[pi], C = Pd.classes[mk], eq = Pd.recon.equity;
    const sel = h("label", { class: "i13-pick" }, h("span", { class: "lab" }, "期"), h("select", { class: "i13-sel five-per", "aria-label": "期",
      onchange: (e) => { pi = Number(e.target.value); draw(); } }, ps.map((p, i) => h("option", { value: String(i), selected: i === pi ? "" : null }, p.label))));
    const head = mk === "equity"
      ? `${Pd.label}：股市共 ${fmtNum(C.n, 0)} 檔、${fiveUsd(C.value)}（占 13F ${fivePct(C.w)}）；其中個股 ${fmtNum(C.n_stock, 0)} 檔 ${fiveUsd(C.stock_value)}、股票型 ETF ${fmtNum(C.n_listed, 0)} 檔。下面只列股票型 ETF 前 ${C.rows.length}。`
      : `${Pd.label}：${CLASS_ZH5[mk]}共 ${fmtNum(C.n, 0)} 檔、${fiveUsd(C.value)}（占 13F ${fivePct(C.w)}）；列前 ${C.rows.length}。`;
    box.replaceChildren(...vizKids(h("div", { class: "mix-ctl" }, sel),
      h("p", { class: "note prof-tight" }, ...emNums(head), " 來源：", provSpan(Pd.prov.acc || "13F", Pd.prov)),
      h("p", { class: "note prof-tight five-recon" }, "對帳：", `六類加總 ${fivePct(Pd.recon.w_sum)}；分母 ${fiveUsd(eq)}`,
        Pd.recon.equity_ok ? "＝持股明細的 13F 股票部位" : h("b", { class: "down" }, "和持股明細的 13F 股票部位不符"), Pd.trimmed ? "；這一期檔案太大，只列前 10。" : ""),
      fiveRows(C.rows, eq),
      mk === "equity" ? h("p", { class: "note prof-tight" }, "個股見下面「更多資料」裡的「13F 持股明細」卡。",
        h("button", { class: "linkish", type: "button", onclick: () => profFoldGo(".mix-hold") }, "跳過去")) : null,
      mk === "cash" ? h("p", { class: "note prof-tight" }, "13F 看不到真正的現金；這裡只是持有的國庫券／貨幣市場型 ETF。") : null));
  };
  draw();
  host.append(h("h5", {}, "13F（看穿 ETF）"), box);
}

function fiveNpDetail(P, x, mk, host) {
  const box = h("div", { class: "five-npd" });
  host.append(h("h5", {}, "N-PORT 公開基金（每檔最新一季，多／空各前 30）"), box);
  // 2026-12-04 規格 T2（B7）：「再試一次」只重畫自己這一塊（原本清掉整個 host，同一格已經畫好的 13F 明細會一起不見）
  const load = () => { box.replaceChildren(loadingNote("載入 N-PORT 明細中…")); profHold(P, x.key).then(ok, (err) => box.replaceChildren(loadFailed(err, load))); };
  const ok = (Fh) => {
    const fs = ((Fh.nport || {}).funds || []).filter((f) => f.groups);
    if (!fs.length) { box.replaceChildren(h("p", { class: "empty" }, "沒有 N-PORT 基金明細。")); return; }
    let fi = 0;
    const draw = () => {
      const f = fs[fi], ids = mk === "fx" ? ["fx", "usdx"] : [mk];
      const side = (sd, zh) => {
        const G = ids.map((id) => (f.groups[id] || {})[sd]).filter(Boolean);
        const rows = G.flatMap((g) => g.rows).sort((a, b) => b[4] - a[4]).slice(0, 30);
        const n = G.reduce((a, g) => a + g.n, 0), usd = G.reduce((a, g) => a + g.usd, 0);
        return h("div", {}, h("h5", {}, `${zh}（${fmtNum(n, 0)} 筆、名目 ${fiveUsd(usd)}、占淨資產 ${fivePct(f.nav ? usd / f.nav : null)}）`),
          rows.length ? h("div", { class: "tbl-wrap" }, h("table", { class: "data five-np" }, h("tbody", {}, rows.map((r) => h("tr", {},
            h("td", {}, r[0], h("span", { class: "sub" }, [r[1], r[2], r[3]].filter(Boolean).join("；"))), h("td", { class: "n" }, fiveUsd(r[4])), h("td", { class: "n" }, fivePct(r[5]))))))) : h("p", { class: "muted" }, "沒有"));
      };
      box.replaceChildren(h("div", { class: "mix-ctl" }, h("label", { class: "i13-pick" }, h("span", { class: "lab" }, "基金"), h("select", { class: "i13-sel five-fund", "aria-label": "基金",
        onchange: (e) => { fi = Number(e.target.value); draw(); } }, fs.map((y, i) => h("option", { value: String(i), selected: i === fi ? "" : null }, `${y.name}（${y.q}）`))))),
        h("p", { class: "note prof-tight" }, `${f.report} 申報；淨資產 ${fiveUsd(f.nav)}。來源：`, provSpan(f.prov.acc, f.prov), mk === "fx" ? "　匯市含美元指數期貨。" : ""),
        h("div", { class: "prof-two" }, side("long", "多"), side("short", "空")));
    };
    draw();
  };
  load();
}

function fiveBsDetail(mk, F, host) {
  const Y = ((F.bs || {}).years || []).slice().reverse();
  const cols = { equity: [["equity", "上市股票"], ["eqm", "權益法投資"]], bond: [["fixed", "固定到期證券"]], cash: [["cash", "現金及約當現金"], ["tbills", "短期國庫券"]] }[mk];
  if (!cols || !Y.length) return;
  // 2026-12-04 規格 T2（B6）：append 不略過 null（原本按「看標的」會印出字面「nullnull」），包一層 vizKids
  host.append(...vizKids(h("h5", {}, "資產負債表（逐年，占總資產）"), h("div", { class: "tbl-wrap" }, h("table", { class: "data five-bs" },
    h("thead", {}, h("tr", {}, h("th", {}, "年"), h("th", { class: "n" }, "總資產"), ...cols.map(([, z]) => h("th", { class: "n" }, z)), cols.length > 1 ? h("th", { class: "n" }, "合計") : null)),
    h("tbody", {}, Y.map((b) => h("tr", {}, h("td", {}, provSpan(String(b.year), { src: "10-K R 頁", acc: b.acc, url: b.url, period: `${b.year}-12-31`, denom: "總資產" })),
      h("td", { class: "n" }, fiveUsd(b.assets)),
      ...cols.map(([k]) => h("td", { class: "n" }, fivePct(b[k] / b.assets), h("span", { class: "sub" }, fiveUsd(b[k])))),
      cols.length > 1 ? h("td", { class: "n" }, fivePct(cols.reduce((a, [k]) => a + b[k], 0) / b.assets)) : null))))),
  mk === "equity" ? h("p", { class: "note prof-tight" }, "上市股票的逐檔明細見下面「更多資料」裡的「13F 持股明細」卡（13F 只涵蓋美國上市的部分）。") : null,
  mk === "bond" ? fiveBondNotes(F.bs.bond_notes) : null,
  mk === "cash" ? h("p", { class: "note prof-tight" }, "2015 年度以前國庫券沒有單獨一列（含在現金及約當現金裡），2016 年度起才分開列。") : null));
}

/* 波克夏債券依類型（10-K 附註；列名照年報原文） */
function fiveBondNotes(BN) {
  if (!BN) return h("p", { class: "empty" }, "這個版本沒有債券附註資料。");
  const ok = BN.years.filter((y) => y.rows);
  const out = [h("h5", {}, "債券依類型（10-K 附註，年底公允價值；比例＝÷ 附註合計）")];
  if (!ok.length) { out.push(h("p", { class: "empty" }, "每一年都解析不出：" + BN.bad.map((b) => `${b.year} ${b.why}`).join("；"))); return h("div", { class: "five-bn" }, out); }
  const L = ok[ok.length - 1];
  const pv = (y, lab) => ({ src: "10-K 附註 R 頁", acc: y.acc, url: y.url, period: `${y.year}-12-31`, denom: "附註依類型表的合計（Fair Value）", how: `列名原文：${lab}；${y.page}；${BN.how}` });
  out.push(profSeeFold(h("p", { class: "prof-see-line" }, h("b", {}, "看到什麼："), ...emNums(BN.see || ""))),
    h("div", { class: "tbl-wrap" }, h("table", { class: "data five-bnt" },
      h("thead", {}, h("tr", {}, h("th", {}, `${L.year} 年底（列名照原文）`), h("th", { class: "n" }, "公允價值"), h("th", { class: "n" }, "占附註合計"))),
      h("tbody", {}, L.rows.map((r) => h("tr", {}, h("td", {}, provSpan(r[0], pv(L, r[0])), r[1] ? h("span", { class: "sub" }, r[1]) : null),
        h("td", { class: "n" }, fiveUsd(r[2])), h("td", { class: "n" }, fivePct(r[3])))),
        h("tr", {}, h("td", {}, "合計"), h("td", { class: "n" }, fiveUsd(L.total)), h("td", { class: "n" }, fivePct(1)))))),
    fiveChart(BN.labels.map((lab, i) => ({ key: `b${i}`, label: lab, color: ["var(--s1)", "var(--s10)", "var(--s8)", "var(--s4)", "var(--s7)", "var(--s2)", "var(--s3)", "var(--s9)"][i % 8],
      dash: i >= 4 ? "4 3" : null, pts: ok.map((y) => { const r = y.rows.filter((q) => q[0] === lab); return { x: y.year, v: r.length ? r.reduce((a, q) => a + q[3], 0) : null, lab: String(y.year) }; }) })),
    { label: "波克夏債券依類型占附註合計" }),
    h("p", { class: "note prof-tight" }, "橫軸年底、縱軸占附註合計。", BN.label_note),
    h("h5", {}, "逐年對帳：附註合計 vs 資產負債表的固定到期證券"),
    h("div", { class: "tbl-wrap" }, h("table", { class: "data five-bnr" },
      h("thead", {}, h("tr", {}, h("th", {}, "年"), h("th", { class: "n" }, "附註合計"), h("th", { class: "n" }, "資產負債表"), h("th", { class: "n" }, "差"), h("th", {}, "說明"))),
      h("tbody", {}, BN.years.slice().reverse().map((y) => y.rows
        ? h("tr", {}, h("td", {}, provSpan(String(y.year), pv(y, "合計"))), h("td", { class: "n" }, fiveUsd(y.total)), h("td", { class: "n" }, fiveUsd(y.bs_fixed)),
          h("td", { class: "n" }, fin(y.bs_gap) ? (Math.abs(y.bs_gap) > 0.01 ? h("b", { class: "down" }, fmtSigned(100 * y.bs_gap, 2, "%")) : fmtSigned(100 * y.bs_gap, 2, "%")) : "—"), h("td", {}, y.bs_note || ""))
        : h("tr", {}, h("td", {}, String(y.year)), h("td", { colspan: "4", class: "muted" }, `解析不出：${y.why}`)))))));
  return h("div", { class: "five-bn" }, out);
}

const CLASS_ZH5 = { equity: "股市", bond: "債市", fx: "匯市", commodity: "商品", cash: "現金", other: "其他" };

/* ── 2026-12-03 規格 T：主卡「〈機構〉：看得到的資產類別」 ──
   擁有者：「我只要每家機構看的到的資產類別都顯示出來，數據及圖表整理」。只換排法，數字全部是 five 既有欄位，格式沿用 fivePct／profUsd。
   判斷規則（寫死）：某來源的某類別「看得到」＝該來源這一類的序列裡至少有一期的原始值不是 0；否則那一格不畫，列進「看不到」那一行。
   一個類別在所有來源都看不到才算「這家看不到」。類別顏色在總覽與各段折線之間一致（站上既有的 --s 系列色）。

   2026-12-04 規格 T2（第二輪，審查後）：
   - 順序：公開來源 → 總覽（數字先）→ 限制框 → 讀圖說明 → 各類別段 → 看不到 → 判斷規則。
   - 看得到的格子再分三種（fiveCellKind）：一般（畫圖）／微量（歷年每一期絕對值都 < 1%）／常數（每一期都相同）；後兩種只寫一行、不畫圖。
     選擇權最新一期 PUT、CALL 都是 0 時也只寫一行。
   - N-PORT 折線：多方＝類別色實線、空方＝類別色虛線、淨＝中性文字色點線（畫在最上層）；序列最後一季晚於最新值時常駐註明、那一點不連線。
   - 限制框依這家實際有的來源組句（原句取自 JSON 的 premise／note，只接固定字），常駐、不進任何 <details>。 */
const FIVE_CAT = [
  { id: "equity", label: "股市", color: "var(--s1)" }, { id: "bond", label: "債市", color: "var(--s3)" },
  { id: "fx", label: "匯市", color: "var(--s2)" }, { id: "commodity", label: "商品", color: "var(--s7)" },
  { id: "cash", label: "現金", color: "var(--s4)" }, { id: "other", label: "其他", color: "var(--s5)" }];
const FIVE_BSK = { equity: ["equity", "eqm"], bond: ["fixed"], cash: ["cash", "tbills"], other: ["rest"] };
const FIVE_OPT = { PUT: "var(--s8)", CALL: "var(--s7)" };
/* 微量門檻：現有折線（fiveChart）的縱軸上限最少是 1%，歷年每一期都不到 1% 的序列畫出來是一條貼著 0 的平線，比一行字多不出任何資訊 */
const FIVE_MINI = 0.01;
/* 規格 T2 C2 的固定字原本是「13F 的債市、商品同樣只是 ETF 形式的部位；真正的債券…」。但 13F 的債市＝申報為 PRN 的部位（多為可轉債）＋債券 ETF（gfd/inst_five.py 的分類），
   D. E. Shaw、Point72、Millennium、Two Sigma、Man 的 13F 債市大半是 PRN，照原句會和同一張卡債市那一格的「其中 PRN（多為可轉債）x%、債券 ETF y%」互相矛盾，所以把債市那半句寫準 */
const FIVE_ETF_NOTE = "13F 的債市只有債券 ETF 與申報為 PRN 的部位（多為可轉債），商品同樣只是 ETF 形式的部位；其他債券、期貨、外匯遠期與交換沒有公開資料（Form PF 不公開）。"
  + "「看穿 ETF」＝ETF 依它投資的資產歸類（例：債券 ETF 算債市），歸類是規則判斷。";
const fiveNz = (v) => fin(v) && v !== 0;
/* 「其中 A x%、B y%」這種補充行（JSON 的 sub）：最新一期顯示為 0 的子類不列出（2026-12-07，同 profZero）；一個都不剩就整行不放；其餘的字照原樣。
   不是「其中」開頭的句子（例：「美元指數期貨（併進匯市）這一季是 0」）不動。 */
function fiveSubTrim(t) {
  if (!t || !/^其中/.test(t)) return t || null;
  const parts = t.replace(/^其中\s*/, "").split("、");
  const keep = parts.filter((p) => { const m = /([−-]?\d+(?:\.\d+)?%)$/.exec(p.trim()); return !(m && profZero(m[1])); });
  if (keep.length === parts.length) return t;
  return keep.length ? `其中${/^[A-Za-z0-9]/.test(keep[0]) ? " " : ""}${keep.join("、")}` : null;
}
/* 金額是 0 一律寫「$0」（profUsd(0) 會寫成「$0K」；不改 profUsd／i13Usd，別的卡照舊） */
const fiveUsd = (v) => (v === 0 ? "$0" : profUsd(v));
/* 非同步內容（選擇權段、N-PORT 限制補句）寫入前：節點還在文件上、而且所在的主卡還是同一家（快速切換機構時，舊卡的回呼不能寫進新卡） */
const fiveLive = (node, key) => { const c = node && node.isConnected ? node.closest(".pf5-card") : null; return !!c && c.dataset.inst === key; };

/* 「其他」的來源：13F 的其他（加密、波動率、多資產、基金未細分）＋資產負債表的其餘；分母、來源沿用同一來源股市那一格。
   13F 那筆不放 see：JSON 的 other13.see 只講「基金未細分」一個子類，和這一格畫的「其他合計」對不上（規格 T2 B3） */
function fiveOtherSrcs(V) {
  const eq = ((V.markets || []).find((m) => m.id === "equity") || { sources: [] }).sources;
  const base = (k) => eq.find((s) => s.kind === k) || {};
  const out = [];
  const pz = { "crypto-trust": "加密資產信託", "crypto-fund": "加密資產基金", vix: "波動率", "multi-asset": "多資產", unresolved: "基金未細分" };
  if (V.f13 && V.other13) {
    const o = V.other13, b = base("13f");
    // 2026-12-07：最新一期顯示為 0 的子類不列出（profZero）；一個都不剩就不放這一行；「基金未細分」有列出才放它的說明
    const ps = Object.entries(o.parts).map(([k, v]) => [k, fivePct(v)]).filter(([, t]) => !profZero(t));
    out.push({ kind: "13f", label: b.label || "13F（看穿 ETF）", value: o.value, usd: o.usd, date: o.date, denom: b.denom, prov: b.prov, see: null,
      sub: ps.length ? "其中 " + ps.map(([k, t]) => `${pz[k] || k} ${t}`).join("、") + (ps.some(([k]) => k === "unresolved") ? "（基金未細分＝判斷不出是哪一類的基金）" : "") : null });
  }
  if (V.bs && V.rest) {
    const r = V.rest, b = base("bs");
    out.push({ kind: "bs", label: b.label || "資產負債表", value: r.value, usd: r.usd, date: r.date, denom: b.denom, prov: b.prov, see: r.see, sub: r.label });
  }
  return out;
}

/* 一個來源在一個類別的逐期序列：vals＝[值]（N-PORT 是 [多, 空, 淨]）；rep＝13F 的申報期間、q／n＝N-PORT 的季與那一季納入的基金檔數 */
function fivePts(V, id, kind) {
  if (kind === "13f") return V.f13.series.map((p, i) => ({ x: p.x, lab: p.label, rep: p.report, cut: i > 0 && p.not_q4, vals: [p.w[id]] }));
  if (kind === "nport") return V.nport.series.map((q) => ({ x: q.x, lab: `${q.q}（${q.n_funds} 檔）`, q: q.q, n: q.n_funds, vals: q.m[id] || [] }));
  const ks = FIVE_BSK[id] || [];
  return V.bs.series.map((b) => ({ x: b.x, lab: String(b.year), vals: [ks.reduce((a, k) => a + b.pct[k], 0)] }));
}

/* 看得到的一格怎麼畫：mini＝歷年每一期的絕對值都 < FIVE_MINI（N-PORT 看每一期 多／空／淨 三個數）；const＝每一期都相同（例：波克夏 13F 股市每一期 100%）；其餘 normal。
   mini、const 只寫一行不畫圖：前者畫出來是貼底的平線、後者是一條水平線。用 JSON 原值判斷，不用四捨五入後的顯示值 */
function fiveCellKind(pts) {
  const rows = pts.map((p) => p.vals.filter(fin));
  if (rows.every((r) => r.every((v) => Math.abs(v) < FIVE_MINI))) return "mini";
  const full = rows.filter((r) => r.length);
  if (full.every((r) => r.length === full[0].length && r.every((v, i) => v === full[0][i]))) return "const";
  return "normal";
}

/* 2026-12-07 擁有者「最新占比 0% 的細小類別拿掉」：只寫一行的格子（微量格、常數格）最新一期顯示出來是 0 → 不列出（profZero，24-profiles.js）。
   用畫面上會顯示的文字判斷（fivePct），所以 0.003% 顯示成「0.00%」也算；N-PORT 要多、空、淨三個都是 0。一般格（有折線）最新是 0 也照畫。 */
function fiveGone(e) {
  if (e.how === "normal") return false;
  const s = e.s;
  return s.kind === "nport" ? profZero(fivePct(s.long), fivePct(s.short), fivePct(s.net)) : profZero(fivePct(s.value));
}
/* 被拿掉的那一格在「不列出」清單裡的一句話：來源、最新值、日期、為什麼只有一行 */
function fiveGoneText(e) {
  const s = e.s, v = s.kind === "nport" ? `多 ${fivePct(s.long)}／空 ${fivePct(s.short)}／淨 ${fivePct(s.net)}` : fivePct(s.value);
  return `${s.label} 最新一期 ${v}（${s.date}；${e.how === "mini" ? "歷年每一期都不到 1%" : "每一期都相同"}）`;
}

/* 每個類別：看得到而且列出來的來源格 cells（how＝normal／mini／const）、最新一期是 0 所以不列出的一行式格子 gone、看不到的來源 miss（一句話事實） */
function fiveCells(V) {
  const mk = Object.fromEntries((V.markets || []).map((m) => [m.id, m]));
  return FIVE_CAT.map((c) => {
    const m = mk[c.id], cells = [], gone = [], miss = [];
    for (const s of (c.id === "other" ? fiveOtherSrcs(V) : (m ? m.sources : []))) {
      if (s.none) { miss.push(`${s.label}：${s.none}`); continue; }
      const pts = fivePts(V, c.id, s.kind);
      if (pts.some((p) => p.vals.some(fiveNz))) { const e = { s, pts, how: fiveCellKind(pts) }; (fiveGone(e) ? gone : cells).push(e); }
      else miss.push(s.kind === "13f" ? "13F：每一期都是 0" : s.kind === "nport" ? "N-PORT：每一季多空都是 0" : `${s.label}：每一年都是 0`);
    }
    // 規格 T2（C3）：N-PORT 的「其他」類不在 five 這份摘要裡（JSON 沒有這一欄，不補數字），只留一句指路
    const npOther = c.id === "other" && !!V.nport;
    if (npOther) miss.push("N-PORT：「其他」類不在這份摘要裡，見「更多資料」的 N-PORT 卡");
    return Object.assign({}, c, { gap: m ? m.gap : null, cells, gone, miss, npOther });
  });
}

const fiveSw = (color) => h("i", { class: "pf5-sw", style: `background:${color}`, "aria-hidden": "true" });

/* 總覽：加總 100% 的來源（13F、資產負債表）＝一條分段橫條＋小表（表的每一列有色塊，就是圖例，不另外排一排）；
   只有一列時（例：波克夏 13F 只有股市）不畫橫條和表，改成一行 */
function fiveShareBlock(name, denomZh, rows, date) {
  if (rows.length === 1) {
    const r = rows[0];
    return h("div", { class: "pf5-ov pf5-ov1", "data-ov": name }, h("p", { class: "pf5-one", "data-mk": r.c.id },
      h("b", {}, `${name}：`), h("span", { class: "pf5-v" }, fivePct(r.s.value)), ` 是${r.c.label}（${fiveUsd(r.s.usd)}，${date}）`));
  }
  const title = `${name}：${denomZh}（${date}）`;
  const tip = (r) => () => vizTipHtml(r.c.label, [{ c: r.c.color, n: "占比", v: fivePct(r.s.value) }, { c: r.c.color, n: "金額", v: fiveUsd(r.s.usd) }], date);
  const bar = h("div", { class: "pf5-bar", role: "img", "aria-label": `${title}：` + rows.map((r) => `${r.c.label} ${fivePct(r.s.value)}`).join("、") },
    rows.filter((r) => fin(r.s.value) && r.s.value > 0).map((r) => {
      const seg = h("span", { class: "pf5-seg", style: `width:${(100 * r.s.value).toFixed(3)}%;background:${r.c.color}` });
      vizBind(seg, tip(r));
      return seg;
    }));
  return h("div", { class: "pf5-ov", "data-ov": name },
    h("h5", {}, title), bar,
    h("div", { class: "tbl-wrap" }, h("table", { class: "data pf5-tbl" },
      h("thead", {}, h("tr", {}, h("th", {}, "類別"), h("th", { class: "n" }, "最新比例"), h("th", { class: "n" }, "金額"))),
      h("tbody", {}, rows.map((r) => h("tr", { "data-mk": r.c.id }, h("td", {}, fiveSw(r.c.color), r.c.label),
        h("td", { class: "n pf5-v" }, fivePct(r.s.value)), h("td", { class: "n" }, fiveUsd(r.s.usd))))))));
}

/* 總覽：N-PORT（多／空／淨，不加總）＝每類一列左右橫條（空在左、多在右）＋淨值 */
function fiveNpBlock(title, rows) {
  const mx = Math.max(0.01, ...rows.flatMap((r) => [r.s.long, r.s.short]).filter(fin));
  return h("div", { class: "pf5-ov", "data-ov": "N-PORT" }, h("h5", {}, title),
    vizHow("每一類一列：中線＝0，往右＝多方名目、往左＝空方名目（占這幾檔基金淨資產；可以超過 100%），最右邊是淨（多−空）。顏色＝類別。"),
    vizRove(h("div", { class: "viz viz-chart pf5-np", role: "group", "aria-label": title }, rows.map((r) => vizRow({ label: r.c.label,
      aria: `${r.c.label}：多 ${fivePct(r.s.long)}、空 ${fivePct(r.s.short)}、淨 ${fivePct(r.s.net)}`,
      cells: [vizDivCell([[{ v: -(r.s.short || 0), text: `空 ${fivePct(r.s.short)}`, color: r.c.color, side: "neg" }, { v: r.s.long || 0, text: `多 ${fivePct(r.s.long)}`, color: r.c.color }]], mx, { vw: 70 }),
        h("div", { class: "viz-tot" }, h("b", { class: "pf5-v" }, fivePct(r.s.net)), h("span", { class: "viz-sub" }, "淨"))],
      tip: () => vizTipHtml(r.c.label, [{ c: r.c.color, n: "多（名目）", v: fivePct(r.s.long) }, { c: r.c.color, n: "空（名目）", v: fivePct(r.s.short) }, { c: r.c.color, n: "淨（多−空）", v: fivePct(r.s.net) }], r.s.denom) })))));
}

function fiveOverview(V, cats) {
  const pick = (kind) => cats.map((c) => { const e = c.cells.find((q) => q.s.kind === kind); return e ? { c, s: e.s } : null; }).filter(Boolean);
  const out = [];
  const r13 = pick("13f");
  if (r13.length) out.push(fiveShareBlock("13F（看穿 ETF）", "占 13F 股票部位市值", r13, r13[0].s.date));
  const rbs = pick("bs");
  if (rbs.length) out.push(fiveShareBlock("資產負債表", "占總資產", rbs, rbs[0].s.date));
  const rnp = pick("nport");
  if (rnp.length) out.push(fiveNpBlock(`${rnp[0].s.label}：多／空名目占淨資產（${rnp[0].s.date}）`, rnp));
  return h("div", { class: "pf5-ovs" }, out);
}

/* 最新值（點數字看來源）：N-PORT 寫「多 x／空 y／淨 z」 */
function fiveLatest(s) {
  return h("span", { class: "pf5-lv" }, s.kind === "nport"
    ? ["多 ", provSpan(fivePct(s.long), s.prov), "／空 ", fivePct(s.short), "／淨 ", h("b", {}, fivePct(s.net))]
    : provSpan(fivePct(s.value), s.prov));
}

/* 一般格：最新值＋日期、分母、補充、折線、看到什麼 */
function fiveCell(c, e) {
  const s = e.s, li = e.pts.length - 1;
  let chart, late = null;
  if (s.kind === "nport") {
    // B2：序列最後一季晚於這一格的最新值（例：Man 的最新值是 5 檔都申報的 2026Q2，序列還多一季只有 3 檔的 2026Q3）→ 圖點標出檔數、常駐註明、那一點不和前一點連線
    const L = e.pts[li], cur = e.pts.find((p) => p.q === s.date);
    const isLate = !!(L && L.q > s.date);
    if (isLate) late = h("p", { class: "five-sub pf5-late" }, `圖上最後一季 ${L.q} 只有 ${L.n} 檔基金申報（最新值用的 ${s.date} 是 ${cur ? cur.n : "—"} 檔），兩者不能直接比。`);
    // B1：多方＝類別色實線、空方＝類別色虛線、淨＝中性文字色點線（最後畫＝最上層；圓點小一號，和多方重疊時看得到下面的類別色）
    chart = fiveChart([["多方", 0, null, c.color], ["空方", 1, "5 3", c.color], ["淨（多−空）", 2, "2 2", "var(--ink)"]].map(([lab, i, dash, color]) =>
      ({ key: String(i), label: lab, color, dash, r: i === 2 ? 1.6 : null, pts: e.pts.map((p, j) => ({ x: p.x, v: p.vals[i], lab: p.lab, cut: isLate && j === li })) })),
    { label: `${s.label} ${c.label}`, gap: 0.26 });
  } else {
    // B5：13F 序列最後一點就是最新一期時，圖點用這一格的 s.value（未四捨五入的原值；序列存的是 6 位小數），格子上的最新值和圖點才會顯示一致
    const useLatest = s.kind === "13f" && li >= 0 && e.pts[li].rep === s.date && fin(s.value);
    chart = fiveChart([{ key: s.kind, label: s.label, color: c.color, pts: e.pts.map((p, j) => ({ x: p.x, v: useLatest && j === li ? s.value : p.vals[0], lab: p.lab, cut: p.cut })) }],
      { label: `${s.label} ${c.label}` });
  }
  return h("div", { class: "five-src", "data-kind": s.kind },
    h("h5", {}, s.label),
    h("p", { class: "five-val" }, fiveLatest(s), h("span", { class: "five-date" }, `（${s.date}）`)),
    s.denom ? h("p", { class: "five-den" }, h("b", {}, "分母："), s.denom) : null,
    s.parts ? h("p", { class: "five-sub" }, s.parts.map((p) => `${p[0]} ${fivePct(p[1])}（${fiveUsd(p[2])}）`).join("；")) : null,
    fiveSubTrim(s.sub) ? h("p", { class: "five-sub" }, fiveSubTrim(s.sub)) : null,
    late,
    chart,
    s.see ? profSeeFold(h("p", { class: "prof-see-line five-see" }, h("b", {}, "看到什麼："), ...emNums(s.see))) : null);
}

/* 微量格／常數格：一行，不畫折線、不放分母行、不放「其中…」、不放「看到什麼」（A1、A2）。「不到 1%」＝FIVE_MINI */
function fiveMiniLine(e) {
  const s = e.s, v0 = ((e.pts.find((p) => p.vals.some(fin)) || {}).vals || []).filter(fin);
  const why = e.how === "mini" ? "歷年每一期都不到 1%，不畫圖" : v0.length === 1 ? `每一期都是 ${fivePct(v0[0])}，不畫圖` : "每一期都相同，不畫圖";
  return h("p", { class: "pf5-mini", "data-kind": s.kind, "data-why": e.how }, h("b", {}, s.label), "：", fiveLatest(s), h("span", { class: "five-date" }, `（${s.date}）`), "・", why);
}

/* 一個看得到的類別一段：類別名（只有微量格時旁邊標「微量」）＋「看標的」→ 一般格排成格子（只有一格時佔滿整個寬度）→ 微量／常數格一行一行排在格子下面 → 明細 */
function fiveSection(P, x, V, c) {
  const kinds = c.cells.map((e) => e.s.kind);
  const norm = c.cells.filter((e) => e.how === "normal"), lines = c.cells.filter((e) => e.how !== "normal");
  const hasDet = kinds.includes("13f") || (kinds.includes("nport") && c.id !== "other") || (kinds.includes("bs") && c.id !== "other");
  const det = h("div", { class: "five-det", hidden: true });
  let loaded = false;
  const btn = h("button", { class: "tool five-btn", type: "button", "aria-expanded": "false" }, "看標的");
  btn.onclick = () => {
    det.hidden = !det.hidden;
    btn.setAttribute("aria-expanded", String(!det.hidden));
    btn.textContent = det.hidden ? "看標的" : "收起標的";
    if (det.hidden || loaded) return;
    loaded = true;
    det.replaceChildren(loadingNote("載入標的明細中…"));
    fiveDetail(P, x.key).then((F) => {
      det.replaceChildren();
      if (kinds.includes("13f")) five13Detail(P, x, c.id, F, det);
      if (kinds.includes("nport") && c.id !== "other") fiveNpDetail(P, x, c.id, det);
      if (kinds.includes("bs")) fiveBsDetail(c.id, F, det);
    }, (err) => { loaded = false; det.replaceChildren(loadFailed(err, () => { btn.click(); btn.click(); })); });
  };
  return h("section", { class: "five-row pf5-row", "data-mk": c.id },
    h("div", { class: "five-rh" }, h("h4", { class: "sub-h" }, fiveSw(c.color), c.label,
      c.cells.every((e) => e.how === "mini") ? h("span", { class: "pf5-tag" }, "微量") : null), hasDet ? btn : null),
    norm.length ? h("div", { class: `five-srcs pf5-cells pf5-n${Math.min(2, norm.length)}` }, norm.map((e) => fiveCell(c, e))) : null,
    lines.length ? h("div", { class: "pf5-minis" }, lines.map(fiveMiniLine)) : null,
    det);
}

/* 選擇權（13F 的 PUT／CALL 名目）：用持股明細檔（25-alloc.js 的 holdings_<機構>.json）逐期的 opts。data-opt＝chart（有圖）／fail（明細檔載入失敗）。
   每一期都是 0 整段不畫；最新一期 PUT、CALL 顯示出來都是 0（原本只剩一行）2026-12-07 起也不列出，改由 onGone(那一行原本的字) 交給主卡寫進「不列出」清單；
   載入失敗要說出來（不然看起來和「這家沒有選擇權」一樣） */
function fiveOptSection(P, x, onGone) {
  const host = h("section", { class: "five-row pf5-row pf5-opt", "data-opt": "", hidden: true });
  if (!(P.holdings_src || {})[x.key]) return host;
  const head = () => h("div", { class: "five-rh" }, h("h4", { class: "sub-h" }, "選擇權（13F，名目）"));
  profHold(P, x.key).then((F) => {
    if (!fiveLive(host, x.key)) return;
    const ys = (F.years || []).filter((y) => y.opts && y.opts.PUT && y.opts.CALL);
    const nzy = ys.filter((y) => fiveNz(y.opts.PUT.value) || fiveNz(y.opts.CALL.value));
    if (!nzy.length) { host.remove(); return; }
    const L = ys[ys.length - 1];
    if (profZero(fiveUsd(L.opts.PUT.value), fiveUsd(L.opts.CALL.value))) {
      // 最新一期 PUT、CALL 都是 0（例：AQR 只有 2012、2013 兩期申報過）：原本整段只剩一行，現在不列出（同一句話收進「不列出」清單）
      if (onGone) onGone(`最新一期（${L.report}）PUT ${fiveUsd(L.opts.PUT.value)}／CALL ${fiveUsd(L.opts.CALL.value)}；歷年只有 ${nzy.length} 期不是 0` + (nzy.length <= 4 ? `（${nzy.map((y) => y.year).join("、")}）` : ""));
      host.remove();
      return;
    } else {
      // 橫軸位置和 13F 折線同一套（刻度＝各年 12 月底）：年底申報落在那一年的刻度上，最新一季（例 2026-09-30）落在 2025.75，不是 2026
      const xOf = (y) => { const m = /^(\d{4})-(\d{2})/.exec(y.report || ""); return m ? Number(m[1]) - 1 + Number(m[2]) / 12 : y.year; };
      const ser = ["PUT", "CALL"].map((k) => ({ key: k, label: k, color: FIVE_OPT[k], dash: k === "CALL" ? "5 3" : null,
        pts: ys.map((y, i) => ({ x: xOf(y), v: y.opts[k].value, lab: y.report, cut: i > 0 && y.not_q4 })) }));
      // 規則產生的「看到什麼」：PUT、CALL 各自 首期 → 最新一期、最高那一期（取序列上的點，不算新的數）
      const see = (k) => { const hi = ys.reduce((m, y) => (y.opts[k].value > m.opts[k].value ? y : m), ys[0]);
        return `${k} ${ys[0].report} ${fiveUsd(ys[0].opts[k].value)} → ${L.report} ${fiveUsd(L.opts[k].value)}，最高 ${hi.report} ${fiveUsd(hi.opts[k].value)}`; };
      host.dataset.opt = "chart";
      host.replaceChildren(head(),
        h("div", { class: "five-srcs pf5-cells pf5-n1" }, h("div", { class: "five-src", "data-kind": "opt" },
          h("h5", {}, "13F 申報的 PUT／CALL"),
          h("p", { class: "five-val" }, h("span", { class: "pf5-lv" }, "PUT ", provSpan(fiveUsd(L.opts.PUT.value), L.prov), "／CALL ", fiveUsd(L.opts.CALL.value)), h("span", { class: "five-date" }, `（${L.report}）`)),
          h("p", { class: "five-den" }, h("b", {}, "限制："), "名目是標的股票市值，不是權利金；不在 13F 股票部位的分母裡。"),
          fiveChart(ser, { label: "13F 選擇權名目", yfmt: fiveUsd, vfmt: fiveUsd }),
          profSeeFold(h("p", { class: "prof-see-line five-see" }, h("b", {}, "看到什麼："), `13F 選擇權名目：${see("PUT")}；${see("CALL")}。`)))));
    }
    host.hidden = false;
  }, (err) => {
    if (!fiveLive(host, x.key)) return;
    host.dataset.opt = "fail";
    host.replaceChildren(head(), loadFailed(err, () => host.replaceWith(fiveOptSection(P, x, onGone))));
    host.hidden = false;
  });
  return host;
}

/* a. 公開來源：每個來源一行「標籤——分母」；N-PORT 那行寫出是哪幾檔基金（≤ 2 檔直接寫，≥ 3 檔收在行內的「看名單」） */
function fiveSources(V, eq) {
  return h("div", { class: "pf5-srcline" }, h("b", {}, "公開來源："), h("ul", { class: "pf5-srcs" }, eq.map((s) => {
    const fs = s.kind === "nport" && V.nport ? (V.nport.funds || []) : [];
    return h("li", { "data-kind": s.kind }, `${s.label}——${s.denom}`,
      fs.length && fs.length <= 2 ? `：${fs.join("、")}` : null,
      fs.length > 2 ? h("details", { class: "pf5-funds" }, h("summary", {}, "看名單"), h("span", { class: "pf5-funds-b" }, fs.join("、"))) : null);
  })));
}

/* b. 限制框（常駐，最多 4 條）：原句取自 JSON 的 premise／bs.note，只依這家實際有的來源挑句子、接固定字 */
function fivePremise(x, V, cats, eq) {
  const pre = V.premise || [], items = [];
  const see13 = (ok) => cats.some((q) => ok(q.id) && q.cells.some((e) => e.s.kind === "13f"));     // 13F 在這些類別有沒有看得到的格子
  const p0 = pre.find((t) => /^不同來源/.test(t));
  if (p0 && eq.length > 1) items.push(h("li", {}, p0.split("：")[0] + "（各自的分母見上面「公開來源」）。"));
  const p1 = pre.find((t) => /^13F/.test(t));
  if (p1 && V.f13) {
    // 第二句講 13F 的「現金」「匯市」是什麼：這家的 13F 兩類都看不到時不必講；13F 有股市以外的類別看得到時，接上「同樣只是 ETF 形式」與「看穿 ETF」的意思
    const first = p1.indexOf("。") >= 0 ? p1.slice(0, p1.indexOf("。") + 1) : p1;
    items.push(h("li", {}, (see13((id) => id === "cash" || id === "fx") ? p1 : first) + (see13((id) => id !== "equity") ? FIVE_ETF_NOTE : "")));
  }
  const p2 = pre.find((t) => /^N-PORT/.test(t));
  if (p2 && V.nport) {
    const fs = V.nport.funds || [];
    const li = h("li", { class: "pf5-np-lim" }, p2 + (fs.length && fs.length <= 2 ? `（這裡是 ${fs.join("、")}）` : ""));
    items.push(li);
    // N-PORT 資料檔的 limits 有一句「子顧問的基金…」：提到這家（機構標籤的第一個英文字）才整句照登。那份資料是延後載入的（81-nport.js 在收合區打開時才要），
    // 這裡自己要、載到再補上，不讓整張主卡等它；補之前確認這一條還在文件上、主卡還是同一家
    const w = (String(x.label).match(/[A-Za-z]+/) || [])[0];
    if (w && typeof needData === "function") needData("nport").then(() => {
      if (!fiveLive(li, x.key) || li.querySelector(".pf5-subadv")) return;
      const t = ((GFD.nport || {}).limits || []).find((q) => /^子顧問/.test(q) && new RegExp(`(^|[^A-Za-z])${w}([^A-Za-z]|$)`).test(q));
      if (t) li.append(h("span", { class: "pf5-subadv" }, t));
    }, () => {});
  }
  const bn = V.bs && V.bs.note ? V.bs.note.split("；")[1] : null;
  if (bn && eq.some((s) => s.kind === "bs")) items.push(h("li", {}, "資產負債表是" + bn));
  return items.length ? h("div", { class: "cs-warn prof-persist five-premise" }, h("b", {}, "讀這些數字要知道："), h("ul", {}, items.slice(0, 4))) : null;
}

function profFiveCard(P, x) {
  const V = x.five;
  const c = card({ title: `${x.label}：看得到的資產類別`, span: 12 });
  c.el.classList.add("five-card", "pf5-card");
  c.el.dataset.inst = x.key;
  const cats = fiveCells(V);
  const eq = ((V.markets || []).find((m) => m.id === "equity") || { sources: [] }).sources.filter((s) => !s.none);
  // a. 公開來源 → c. 總覽（數字先）→ b. 限制框 → 讀圖說明
  c.body.append(fiveSources(V, eq), h("h4", { class: "sub-h pf5-h" }, "總覽：每個來源最新一期"), fiveOverview(V, cats));
  const lim = fivePremise(x, V, cats, eq);
  if (lim) c.body.append(lim);
  // 讀圖說明（常駐一行）：字串取自 JSON 的 note；只接「這個來源在主卡上真的畫了折線」的那幾句（例：波克夏的 13F 只有一行常數格，沒有 13F 折線，就不接 13F 那句）
  const drawn = (k) => cats.some((q) => q.cells.some((e) => e.s.kind === k && e.how === "normal"));
  const how = [V.f13 && V.f13.note && drawn("13f") ? `13F——${V.f13.note}` : null,
    V.nport && V.nport.note && drawn("nport") ? `N-PORT——${V.nport.note}` : null,
    V.bs && V.bs.note && drawn("bs") ? `資產負債表——${V.bs.note.split("；")[0].replace(/。$/, "")}。` : null].filter(Boolean);
  if (how.length) c.body.append(h("p", { class: "note pf5-how" }, h("b", {}, "怎麼讀圖："), how.join("")));
  // d. 每個看得到的類別一段（選擇權放在「其他」之前）
  // 一類只剩「最新一期是 0、不列出」的一行式格子（q.gone）時整段不畫；選擇權最新一期是 0 也不列出（非同步，載到才知道 → optGone，再重畫 e 那一行）
  const missHost = h("div", { class: "pf5-miss-w" });
  let optGone = null;
  const optSec = () => fiveOptSection(P, x, (t) => { optGone = t; drawMiss(); });
  const vis = cats.filter((q) => q.cells.length);
  for (const q of vis) {
    if (q.id === "other") c.body.append(optSec());
    c.body.append(fiveSection(P, x, V, q));
  }
  if (!vis.some((q) => q.id === "other")) c.body.append(optSec());
  // e. 看不到的類別、最新一期是 0 所以不列出的項目：收成一行（原因點開看）。data-miss＝full（整類看不到）／zero（最新一期是 0，不列出）／part（只畫看得到的來源）
  const why = (q) => [q.gap ? q.gap.replace(/。$/, "") : null, ...q.miss].filter(Boolean).join("；");     // gap 原句以句號結尾，直接接「；」會變成「。；」
  const go = (q) => (q.npOther ? [" ", h("button", { class: "linkish", type: "button", onclick: () => profFoldGo('.prof-extra[data-extra="nport"]') }, "跳過去")] : null);
  function drawMiss() {
    const full = cats.filter((q) => !q.cells.length && !q.gone.length), zero = cats.filter((q) => !q.cells.length && q.gone.length),
      part = cats.filter((q) => q.cells.length && (q.miss.length || q.gone.length));
    const was = missHost.querySelector("details"), open = !!(was && was.open);
    if (!full.length && !zero.length && !part.length && !optGone) { missHost.replaceChildren(); return; }
    const zl = zero.map((q) => q.label).concat(optGone ? ["選擇權"] : []);
    const heads = [full.length ? `這家看不到：${full.map((q) => q.label).join("、")}` : null, zl.length ? `最新一期是 0、不列出：${zl.join("、")}` : null].filter(Boolean);
    const sum = heads.length ? `${heads.join("；")}（點開看原因）` : "每一類都至少有一個來源看得到（有些來源缺某些類別，點開看）";
    missHost.replaceChildren(h("details", { class: "more pf5-miss", open: open || null }, h("summary", {}, sum), h("div", { class: "more-b" }, h("ul", { class: "hg-list" },
      full.map((q) => h("li", { "data-mk": q.id, "data-miss": "full" }, h("b", {}, `${q.label}：`), why(q), go(q))),
      zero.map((q) => h("li", { "data-mk": q.id, "data-miss": "zero" }, h("b", {}, `${q.label}（最新一期是 0，不列出）：`), [q.gone.map(fiveGoneText).join("；"), why(q)].filter(Boolean).join("；"), go(q))),
      optGone ? h("li", { "data-mk": "opt", "data-miss": "zero" }, h("b", {}, "選擇權（13F，名目；最新一期是 0，不列出）："), optGone) : null,
      part.map((q) => h("li", { "data-mk": q.id, "data-miss": "part" }, h("b", {}, `${q.label}（只畫看得到的來源）：`),
        [...q.miss, ...q.gone.map((e) => `${fiveGoneText(e)}，不列出`)].join("；"), go(q)))))));
  }
  drawMiss();
  c.body.append(missHost);
  // f. 判斷規則與顯示規則
  c.body.append(h("p", { class: "note prof-tight pf5-rule" }, "判斷規則：某個來源的某一類「看得到」＝那個來源這一類的序列裡至少有一期的原始值不是 0；否則那一格不畫、列進「看不到」。"
    + "一類在所有來源都看不到才算「這家看不到」。顯示規則：歷年每一期都不到 1% → 只列最新值、不畫圖；每一期都相同 → 不畫圖；這種只寫一行的項目（含選擇權）最新一期顯示出來是 0 → 不列出，收在上面那一行的點開處（合計與其他比例不變）。"
    + "點數字看來源；「看到什麼」括號裡的變化量用未四捨五入的原始值計算，和句中兩個顯示值相減可能差 0.1 個百分點。"));
  return c.el;
}

function profFiveCards(P, x) {
  return x && x.five ? [profFiveCard(P, x)] : [];
}
