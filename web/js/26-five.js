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

/* 小折線：series＝[{ key, label, color, dash, pts:[{x, v, lab}] }]；縱軸含 0（淨部位可以是負的）；相鄰兩點的橫軸距離 > gap 就斷開 */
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
    for (let x = Math.ceil(x0 - 1e-9); x <= x1 + 1e-9; x += step) svg.append(sv("text", { x: X(x), y: H - 5, "text-anchor": "middle" }, String(x)));
    if (x1 - x0 < 1) svg.append(sv("text", { x: ml + pw / 2, y: H - 5, "text-anchor": "middle" }, all[0].lab || ""));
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
        const c = sv("circle", { cx: X(p.x), cy: Y(p.v), r: 2.3, style: `fill:${s.color}` });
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
      h("td", { class: "n" }, profUsd(r[2])), h("td", { class: "n" }, fivePct(r[3])), h("td", {}, r[5] === "prn" ? "PRN（可轉債）" : r[5] === "unresolved" ? "基金未細分" : r[5])))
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
      ? `${Pd.label}：股市共 ${fmtNum(C.n, 0)} 檔、${profUsd(C.value)}（占 13F ${fivePct(C.w)}）；其中個股 ${fmtNum(C.n_stock, 0)} 檔 ${profUsd(C.stock_value)}、股票型 ETF ${fmtNum(C.n_listed, 0)} 檔。下面只列股票型 ETF 前 ${C.rows.length}。`
      : `${Pd.label}：${CLASS_ZH5[mk]}共 ${fmtNum(C.n, 0)} 檔、${profUsd(C.value)}（占 13F ${fivePct(C.w)}）；列前 ${C.rows.length}。`;
    box.replaceChildren(...vizKids(h("div", { class: "mix-ctl" }, sel),
      h("p", { class: "note prof-tight" }, ...emNums(head), " 來源：", provSpan(Pd.prov.acc || "13F", Pd.prov)),
      h("p", { class: "note prof-tight five-recon" }, "對帳：", `六類加總 ${fivePct(Pd.recon.w_sum)}；分母 ${profUsd(eq)}`,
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
  const box = h("div", { class: "five-npd" }, loadingNote("載入 N-PORT 明細中…"));
  host.append(h("h5", {}, "N-PORT 公開基金（每檔最新一季，多／空各前 30）"), box);
  profHold(P, x.key).then((Fh) => {
    const fs = ((Fh.nport || {}).funds || []).filter((f) => f.groups);
    if (!fs.length) { box.replaceChildren(h("p", { class: "empty" }, "沒有 N-PORT 基金明細。")); return; }
    let fi = 0;
    const draw = () => {
      const f = fs[fi], ids = mk === "fx" ? ["fx", "usdx"] : [mk];
      const side = (sd, zh) => {
        const G = ids.map((id) => (f.groups[id] || {})[sd]).filter(Boolean);
        const rows = G.flatMap((g) => g.rows).sort((a, b) => b[4] - a[4]).slice(0, 30);
        const n = G.reduce((a, g) => a + g.n, 0), usd = G.reduce((a, g) => a + g.usd, 0);
        return h("div", {}, h("h5", {}, `${zh}（${fmtNum(n, 0)} 筆、名目 ${profUsd(usd)}、占淨資產 ${fivePct(f.nav ? usd / f.nav : null)}）`),
          rows.length ? h("div", { class: "tbl-wrap" }, h("table", { class: "data five-np" }, h("tbody", {}, rows.map((r) => h("tr", {},
            h("td", {}, r[0], h("span", { class: "sub" }, [r[1], r[2], r[3]].filter(Boolean).join("；"))), h("td", { class: "n" }, profUsd(r[4])), h("td", { class: "n" }, fivePct(r[5]))))))) : h("p", { class: "muted" }, "沒有"));
      };
      box.replaceChildren(h("div", { class: "mix-ctl" }, h("label", { class: "i13-pick" }, h("span", { class: "lab" }, "基金"), h("select", { class: "i13-sel five-fund", "aria-label": "基金",
        onchange: (e) => { fi = Number(e.target.value); draw(); } }, fs.map((y, i) => h("option", { value: String(i), selected: i === fi ? "" : null }, `${y.name}（${y.q}）`))))),
        h("p", { class: "note prof-tight" }, `${f.report} 申報；淨資產 ${profUsd(f.nav)}。來源：`, provSpan(f.prov.acc, f.prov), mk === "fx" ? "　匯市含美元指數期貨。" : ""),
        h("div", { class: "prof-two" }, side("long", "多"), side("short", "空")));
    };
    draw();
  }, (err) => box.replaceChildren(loadFailed(err, () => { host.replaceChildren(); fiveNpDetail(P, x, mk, host); })));
}

function fiveBsDetail(mk, F, host) {
  const Y = ((F.bs || {}).years || []).slice().reverse();
  const cols = { equity: [["equity", "上市股票"], ["eqm", "權益法投資"]], bond: [["fixed", "固定到期證券"]], cash: [["cash", "現金及約當現金"], ["tbills", "短期國庫券"]] }[mk];
  if (!cols || !Y.length) return;
  host.append(h("h5", {}, "資產負債表（逐年，占總資產）"), h("div", { class: "tbl-wrap" }, h("table", { class: "data five-bs" },
    h("thead", {}, h("tr", {}, h("th", {}, "年"), h("th", { class: "n" }, "總資產"), ...cols.map(([, z]) => h("th", { class: "n" }, z)), cols.length > 1 ? h("th", { class: "n" }, "合計") : null)),
    h("tbody", {}, Y.map((b) => h("tr", {}, h("td", {}, provSpan(String(b.year), { src: "10-K R 頁", acc: b.acc, url: b.url, period: `${b.year}-12-31`, denom: "總資產" })),
      h("td", { class: "n" }, profUsd(b.assets)),
      ...cols.map(([k]) => h("td", { class: "n" }, fivePct(b[k] / b.assets), h("span", { class: "sub" }, profUsd(b[k])))),
      cols.length > 1 ? h("td", { class: "n" }, fivePct(cols.reduce((a, [k]) => a + b[k], 0) / b.assets)) : null))))),
  mk === "equity" ? h("p", { class: "note prof-tight" }, "上市股票的逐檔明細見下面「更多資料」裡的「13F 持股明細」卡（13F 只涵蓋美國上市的部分）。") : null,
  mk === "bond" ? fiveBondNotes(F.bs.bond_notes) : null,
  mk === "cash" ? h("p", { class: "note prof-tight" }, "2015 年度以前國庫券沒有單獨一列（含在現金及約當現金裡），2016 年度起才分開列。") : null);
}

/* 波克夏債券依類型（10-K 附註；列名照年報原文） */
function fiveBondNotes(BN) {
  if (!BN) return h("p", { class: "empty" }, "這個版本沒有債券附註資料。");
  const ok = BN.years.filter((y) => y.rows);
  const out = [h("h5", {}, "債券依類型（10-K 附註，年底公允價值；比例＝÷ 附註合計）")];
  if (!ok.length) { out.push(h("p", { class: "empty" }, "每一年都解析不出：" + BN.bad.map((b) => `${b.year} ${b.why}`).join("；"))); return h("div", { class: "five-bn" }, out); }
  const L = ok[ok.length - 1];
  const pv = (y, lab) => ({ src: "10-K 附註 R 頁", acc: y.acc, url: y.url, period: `${y.year}-12-31`, denom: "附註依類型表的合計（Fair Value）", how: `列名原文：${lab}；${y.page}；${BN.how}` });
  out.push(h("p", { class: "prof-see-line" }, h("b", {}, "看到什麼："), ...emNums(BN.see || "")),
    h("div", { class: "tbl-wrap" }, h("table", { class: "data five-bnt" },
      h("thead", {}, h("tr", {}, h("th", {}, `${L.year} 年底（列名照原文）`), h("th", { class: "n" }, "公允價值"), h("th", { class: "n" }, "占附註合計"))),
      h("tbody", {}, L.rows.map((r) => h("tr", {}, h("td", {}, provSpan(r[0], pv(L, r[0])), r[1] ? h("span", { class: "sub" }, r[1]) : null),
        h("td", { class: "n" }, profUsd(r[2])), h("td", { class: "n" }, fivePct(r[3])))),
        h("tr", {}, h("td", {}, "合計"), h("td", { class: "n" }, profUsd(L.total)), h("td", { class: "n" }, fivePct(1)))))),
    fiveChart(BN.labels.map((lab, i) => ({ key: `b${i}`, label: lab, color: ["var(--s1)", "var(--s10)", "var(--s8)", "var(--s4)", "var(--s7)", "var(--s2)", "var(--s3)", "var(--s9)"][i % 8],
      dash: i >= 4 ? "4 3" : null, pts: ok.map((y) => { const r = y.rows.filter((q) => q[0] === lab); return { x: y.year, v: r.length ? r.reduce((a, q) => a + q[3], 0) : null, lab: String(y.year) }; }) })),
    { label: "波克夏債券依類型占附註合計" }),
    h("p", { class: "note prof-tight" }, "橫軸年底、縱軸占附註合計。", BN.label_note),
    h("h5", {}, "逐年對帳：附註合計 vs 資產負債表的固定到期證券"),
    h("div", { class: "tbl-wrap" }, h("table", { class: "data five-bnr" },
      h("thead", {}, h("tr", {}, h("th", {}, "年"), h("th", { class: "n" }, "附註合計"), h("th", { class: "n" }, "資產負債表"), h("th", { class: "n" }, "差"), h("th", {}, "說明"))),
      h("tbody", {}, BN.years.slice().reverse().map((y) => y.rows
        ? h("tr", {}, h("td", {}, provSpan(String(y.year), pv(y, "合計"))), h("td", { class: "n" }, profUsd(y.total)), h("td", { class: "n" }, profUsd(y.bs_fixed)),
          h("td", { class: "n" }, fin(y.bs_gap) ? (Math.abs(y.bs_gap) > 0.01 ? h("b", { class: "down" }, fmtSigned(100 * y.bs_gap, 2, "%")) : fmtSigned(100 * y.bs_gap, 2, "%")) : "—"), h("td", {}, y.bs_note || ""))
        : h("tr", {}, h("td", {}, String(y.year)), h("td", { colspan: "4", class: "muted" }, `解析不出：${y.why}`)))))));
  return h("div", { class: "five-bn" }, out);
}

const CLASS_ZH5 = { equity: "股市", bond: "債市", fx: "匯市", commodity: "商品", cash: "現金", other: "其他" };

/* ── 2026-12-03 規格 T：主卡「〈機構〉：看得到的資產類別」 ──
   擁有者：「我只要每家機構看的到的資產類別都顯示出來，數據及圖表整理」。只換排法，數字全部是 five 既有欄位，格式沿用 fivePct／profUsd。
   判斷規則（寫死）：某來源的某類別「看得到」＝該來源這一類的序列裡至少有一期的原始值不是 0；否則那一格不畫，列進「看不到」那一行。
   一個類別在所有來源都看不到才算「這家看不到」。類別顏色在總覽與各段折線之間一致（站上既有的 --s 系列色）。 */
const FIVE_CAT = [
  { id: "equity", label: "股市", color: "var(--s1)" }, { id: "bond", label: "債市", color: "var(--s3)" },
  { id: "fx", label: "匯市", color: "var(--s2)" }, { id: "commodity", label: "商品", color: "var(--s7)" },
  { id: "cash", label: "現金", color: "var(--s4)" }, { id: "other", label: "其他", color: "var(--s5)" }];
const FIVE_BSK = { equity: ["equity", "eqm"], bond: ["fixed"], cash: ["cash", "tbills"], other: ["rest"] };
const FIVE_OPT = { PUT: "var(--s8)", CALL: "var(--s7)" };
const fiveNz = (v) => fin(v) && v !== 0;

/* 「其他」的來源：13F 的其他（加密、波動率、多資產、基金未細分）＋資產負債表的其餘；分母、來源沿用同一來源股市那一格 */
function fiveOtherSrcs(V) {
  const eq = ((V.markets || []).find((m) => m.id === "equity") || { sources: [] }).sources;
  const base = (k) => eq.find((s) => s.kind === k) || {};
  const out = [];
  const pz = { "crypto-trust": "加密資產信託", "crypto-fund": "加密資產基金", vix: "波動率", "multi-asset": "多資產", unresolved: "基金未細分" };
  if (V.f13 && V.other13) {
    const o = V.other13, b = base("13f");
    out.push({ kind: "13f", label: b.label || "13F（看穿 ETF）", value: o.value, usd: o.usd, date: o.date, denom: b.denom, prov: b.prov, see: o.see,
      sub: "其中 " + Object.entries(o.parts).map(([k, v]) => `${pz[k] || k} ${fivePct(v)}`).join("、") + "（基金未細分＝判斷不出是哪一類的基金）" });
  }
  if (V.bs && V.rest) {
    const r = V.rest, b = base("bs");
    out.push({ kind: "bs", label: b.label || "資產負債表", value: r.value, usd: r.usd, date: r.date, denom: b.denom, prov: b.prov, see: r.see, sub: r.label });
  }
  return out;
}

/* 一個來源在一個類別的逐期序列：vals＝[值]（N-PORT 是 [多, 空, 淨]） */
function fivePts(V, id, kind) {
  if (kind === "13f") return V.f13.series.map((p, i) => ({ x: p.x, lab: p.label, cut: i > 0 && p.not_q4, vals: [p.w[id]] }));
  if (kind === "nport") return V.nport.series.map((q) => ({ x: q.x, lab: q.q, vals: q.m[id] || [] }));
  const ks = FIVE_BSK[id] || [];
  return V.bs.series.map((b) => ({ x: b.x, lab: String(b.year), vals: [ks.reduce((a, k) => a + b.pct[k], 0)] }));
}

/* 每個類別：看得到的來源格 cells、看不到的來源 miss（一句話事實） */
function fiveCells(V) {
  const mk = Object.fromEntries((V.markets || []).map((m) => [m.id, m]));
  return FIVE_CAT.map((c) => {
    const m = mk[c.id], cells = [], miss = [];
    for (const s of (c.id === "other" ? fiveOtherSrcs(V) : (m ? m.sources : []))) {
      if (s.none) { miss.push(`${s.label}：${s.none}`); continue; }
      const pts = fivePts(V, c.id, s.kind);
      if (pts.some((p) => p.vals.some(fiveNz))) cells.push({ s, pts });
      else miss.push(s.kind === "13f" ? "13F：每一期都是 0" : s.kind === "nport" ? "N-PORT：每一季多空都是 0" : `${s.label}：每一年都是 0`);
    }
    return Object.assign({}, c, { gap: m ? m.gap : null, cells, miss });
  });
}

const fiveSw = (color) => h("i", { class: "pf5-sw", style: `background:${color}`, "aria-hidden": "true" });

/* 總覽：加總 100% 的來源（13F、資產負債表）＝一條分段橫條＋小表 */
function fiveShareBlock(title, rows, date) {
  const tip = (r) => () => vizTipHtml(r.c.label, [{ c: r.c.color, n: "占比", v: fivePct(r.s.value) }, { c: r.c.color, n: "金額", v: profUsd(r.s.usd) }], date);
  const bar = h("div", { class: "pf5-bar", role: "img", "aria-label": `${title}：` + rows.map((r) => `${r.c.label} ${fivePct(r.s.value)}`).join("、") },
    rows.filter((r) => fin(r.s.value) && r.s.value > 0).map((r) => {
      const seg = h("span", { class: "pf5-seg", style: `width:${(100 * r.s.value).toFixed(3)}%;background:${r.c.color}` });
      vizBind(seg, tip(r));
      return seg;
    }));
  return h("div", { class: "pf5-ov", "data-ov": title.split("：")[0] },
    h("h5", {}, title), bar,
    vizLegend(rows.map((r) => ({ label: r.c.label, color: r.c.color }))),
    h("div", { class: "tbl-wrap" }, h("table", { class: "data pf5-tbl" },
      h("thead", {}, h("tr", {}, h("th", {}, "類別"), h("th", { class: "n" }, "最新比例"), h("th", { class: "n" }, "金額"))),
      h("tbody", {}, rows.map((r) => h("tr", { "data-mk": r.c.id }, h("td", {}, fiveSw(r.c.color), r.c.label),
        h("td", { class: "n pf5-v" }, fivePct(r.s.value)), h("td", { class: "n" }, profUsd(r.s.usd))))))));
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
  if (r13.length) out.push(fiveShareBlock(`13F（看穿 ETF）：占 13F 股票部位市值（${r13[0].s.date}）`, r13, r13[0].s.date));
  const rbs = pick("bs");
  if (rbs.length) out.push(fiveShareBlock(`資產負債表：占總資產（${rbs[0].s.date} 年底）`, rbs, rbs[0].s.date));
  const rnp = pick("nport");
  if (rnp.length) out.push(fiveNpBlock(`${rnp[0].s.label}：多／空名目占淨資產（${rnp[0].s.date}）`, rnp));
  return h("div", { class: "pf5-ovs" }, out);
}

/* 一個看得到的來源一格：最新值＋日期、分母、補充、折線、看到什麼 */
function fiveCell(c, e) {
  const s = e.s;
  let val, chart;
  if (s.kind === "nport") {
    val = h("span", {}, "多 ", provSpan(fivePct(s.long), s.prov), "／空 ", fivePct(s.short), "／淨 ", h("b", {}, fivePct(s.net)));
    chart = fiveChart([["多方", 0, null], ["空方", 1, "5 3"], ["淨（多−空）", 2, "2 2"]].map(([lab, i, dash]) =>
      ({ key: String(i), label: lab, color: c.color, dash, pts: e.pts.map((p) => ({ x: p.x, v: p.vals[i], lab: p.lab })) })), { label: `${s.label} ${c.label}`, gap: 0.26 });
  } else {
    val = provSpan(fivePct(s.value), s.prov);
    chart = fiveChart([{ key: s.kind, label: s.label, color: c.color, pts: e.pts.map((p) => ({ x: p.x, v: p.vals[0], lab: p.lab, cut: p.cut })) }], { label: `${s.label} ${c.label}` });
  }
  return h("div", { class: "five-src", "data-kind": s.kind },
    h("h5", {}, s.label),
    h("p", { class: "five-val" }, val, h("span", { class: "five-date" }, `（${s.date}）`)),
    s.denom ? h("p", { class: "five-den" }, h("b", {}, "分母："), s.denom) : null,
    s.parts ? h("p", { class: "five-sub" }, s.parts.map((p) => `${p[0]} ${fivePct(p[1])}（${profUsd(p[2])}）`).join("；")) : null,
    s.sub ? h("p", { class: "five-sub" }, s.sub) : null,
    chart,
    // 「13F 的其他」的 see 只講「基金未細分」：它每一期都是 0 而其他子類不是 0 時（例：Man 的多資產），那句會誤導，不放
    s.see && !/每一期都是 0%/.test(s.see) ? h("p", { class: "prof-see-line five-see" }, h("b", {}, "看到什麼："), ...emNums(s.see)) : null);
}

/* 一個看得到的類別一段：類別名＋「看標的」→ 各來源一格（只有一格時佔滿整個寬度）→ 明細 */
function fiveSection(P, x, V, c) {
  const kinds = c.cells.map((e) => e.s.kind);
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
    h("div", { class: "five-rh" }, h("h4", { class: "sub-h" }, fiveSw(c.color), c.label), hasDet ? btn : null),
    h("div", { class: `five-srcs pf5-cells pf5-n${Math.min(2, c.cells.length)}` }, c.cells.map((e) => fiveCell(c, e))),
    det);
}

/* 選擇權（13F 的 PUT／CALL 名目）：用持股明細檔（25-alloc.js 的 holdings_<機構>.json）逐期的 opts；這家每一期都是 0 就整段不畫 */
function fiveOptSection(P, x) {
  const host = h("section", { class: "five-row pf5-row pf5-opt", "data-opt": "", hidden: true });
  if (!(P.holdings_src || {})[x.key]) return host;
  profHold(P, x.key).then((F) => {
    const ys = (F.years || []).filter((y) => y.opts && y.opts.PUT && y.opts.CALL);
    if (!ys.some((y) => fiveNz(y.opts.PUT.value) || fiveNz(y.opts.CALL.value))) { host.remove(); return; }
    const L = ys[ys.length - 1];
    const ser = ["PUT", "CALL"].map((k) => ({ key: k, label: k, color: FIVE_OPT[k], dash: k === "CALL" ? "5 3" : null,
      pts: ys.map((y, i) => ({ x: y.year, v: y.opts[k].value, lab: y.report, cut: i > 0 && y.not_q4 })) }));
    host.replaceChildren(h("div", { class: "five-rh" }, h("h4", { class: "sub-h" }, "選擇權（13F，名目）")),
      h("div", { class: "five-srcs pf5-cells pf5-n1" }, h("div", { class: "five-src", "data-kind": "opt" },
        h("h5", {}, "13F 申報的 PUT／CALL"),
        h("p", { class: "five-val" }, "PUT ", provSpan(profUsd(L.opts.PUT.value), L.prov), "／CALL ", profUsd(L.opts.CALL.value), h("span", { class: "five-date" }, `（${L.report}）`)),
        h("p", { class: "five-den" }, h("b", {}, "限制："), "名目是標的股票市值，不是權利金；不在 13F 股票部位的分母裡。"),
        fiveChart(ser, { label: "13F 選擇權名目", yfmt: (v) => (v === 0 ? "$0" : profUsd(v)), vfmt: profUsd }))));
    host.hidden = false;
  }, () => host.remove());
  return host;
}

function profFiveCard(P, x) {
  const V = x.five;
  const c = card({ title: `${x.label}：看得到的資產類別`, span: 12 });
  c.el.classList.add("five-card", "pf5-card");
  const cats = fiveCells(V);
  const eq = ((V.markets || []).find((m) => m.id === "equity") || { sources: [] }).sources.filter((s) => !s.none);
  // a. 來源列：這家有哪些公開來源、各自的分母與日期（字串都是 JSON 既有的 denom）
  c.body.append(h("p", { class: "pf5-srcline" }, h("b", {}, "公開來源："), ...eq.flatMap((s, i) => [i ? "・" : null, `${s.label}——${s.denom}`])));
  // b. 常駐限制：只列和這家實際有的來源相關的句子
  const lim = (V.premise || []).filter((t) => (/^不同來源/.test(t) && eq.length > 1) || (/^13F/.test(t) && V.f13) || (/^N-PORT/.test(t) && V.nport)).slice(0, 3);
  if (lim.length) c.body.append(h("div", { class: "cs-warn prof-persist five-premise" }, h("b", {}, "先看限制："), h("ul", {}, lim.map((t) => h("li", {}, t)))));
  // c. 總覽
  c.body.append(h("h4", { class: "sub-h pf5-h" }, "總覽：每個來源最新一期（不同來源各用自己的分母，不能相加）"), fiveOverview(V, cats));
  // d. 每個看得到的類別一段（選擇權放在「其他」之前）
  const vis = cats.filter((q) => q.cells.length);
  for (const q of vis) {
    if (q.id === "other") c.body.append(fiveOptSection(P, x));
    c.body.append(fiveSection(P, x, V, q));
  }
  if (!vis.some((q) => q.id === "other")) c.body.append(fiveOptSection(P, x));
  // e. 看不到的類別收成一行（原因點開看）
  const full = cats.filter((q) => !q.cells.length), part = cats.filter((q) => q.cells.length && q.miss.length);
  if (full.length || part.length) {
    const sum = full.length ? `這家看不到：${full.map((q) => q.label).join("、")}（點開看原因）` : "每一類都至少有一個來源看得到（有些來源缺某些類別，點開看）";
    c.body.append(h("details", { class: "more pf5-miss" }, h("summary", {}, sum), h("div", { class: "more-b" }, h("ul", { class: "hg-list" },
      full.map((q) => h("li", { "data-mk": q.id }, h("b", {}, `${q.label}：`), [q.gap, ...q.miss].filter(Boolean).join("；"))),
      part.map((q) => h("li", { "data-mk": q.id }, h("b", {}, `${q.label}（只畫看得到的來源）：`), q.miss.join("；")))))));
  }
  // f. 判斷規則
  c.body.append(h("p", { class: "note prof-tight pf5-rule" }, "判斷規則：某個來源的某一類「看得到」＝那個來源這一類的序列裡至少有一期的原始值不是 0；否則那一格不畫、列進「看不到」。"
    + "一類在所有來源都看不到才算「這家看不到」。點數字看來源；「看到什麼」括號裡的變化量用未四捨五入的原始值計算，和句中兩個顯示值相減可能差 0.1 個百分點。"));
  return c.el;
}

function profFiveCards(P, x) {
  return x && x.five ? [profFiveCard(P, x)] : [];
}
