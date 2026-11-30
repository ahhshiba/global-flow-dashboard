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
    const lab = (v) => `${(100 * v).toFixed(dg).replace(/^-/, "−")}%`;
    while (dg < 6 && new Set(t.ticks.map(lab)).size < t.ticks.length) dg++;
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
        c.append(sv("title", {}, `${p.lab || p.x}：${s.label} ${fivePct(p.v)}`));
        svg.append(c);
      }
    }
    plot.replaceChildren(svg);
  };
  const legend = series.length > 1 ? h("div", { class: "five-lg" }, series.map((s) => h("span", {}, h("i", { style: `background:${s.color}` }), s.label))) : null;
  draw();
  mount(plot, draw);
  return h("div", { class: "five-chw" }, legend, plot);
}

const FIVE_COL = { f13: "var(--s1)", long: "var(--s10)", short: "var(--s8)", net: "var(--s4)", a: "var(--s7)", b: "var(--s2)" };

/* 一個來源一格：名稱、最新值（點開看來源）、分母（常駐）、補充、小折線、看到什麼 */
function fiveSrc(V, mk, s) {
  if (s.none) return h("div", { class: "five-src five-none" }, h("h5", {}, s.label), h("p", { class: "five-nodata" }, s.none));
  let val, chart;
  if (s.flat0) {                 // 整條序列都是 0：不畫圖，只留數值、分母與那一句
    val = s.kind === "nport" ? h("span", {}, "多 ", provSpan(fivePct(s.long), s.prov), "／空 ", fivePct(s.short), "／淨 ", h("b", {}, fivePct(s.net))) : provSpan(fivePct(s.value), s.prov);
    chart = null;
  } else if (s.kind === "13f") {
    val = provSpan(fivePct(s.value), s.prov);
    const ser = V.f13.series;
    chart = fiveChart([{ key: "f13", label: "13F（看穿 ETF）", color: FIVE_COL.f13,
      pts: ser.map((p, i) => ({ x: p.x, v: p.w[mk], lab: p.label, cut: i > 0 && p.not_q4 })) }], { label: `13F ${mk}` });
  } else if (s.kind === "nport") {
    val = h("span", {}, "多 ", provSpan(fivePct(s.long), s.prov), "／空 ", fivePct(s.short), "／淨 ", h("b", {}, fivePct(s.net)));
    const ser = V.nport.series;
    chart = fiveChart([["long", "多方", 0, null], ["short", "空方", 1, "5 3"], ["net", "淨（多−空）", 2, "2 2"]].map(([k, lab, i, dash]) =>
      ({ key: k, label: lab, color: FIVE_COL[k], dash, pts: ser.map((q) => ({ x: q.x, v: q.m[mk][i], lab: q.q })) })), { label: `N-PORT ${mk}`, gap: 0.26 });
  } else {
    val = provSpan(fivePct(s.value), s.prov);
    const ser = V.bs.series;
    const keys = { equity: [["equity", "上市股票"], ["eqm", "權益法投資"]], bond: [["fixed", "固定到期證券"]], cash: [["cash", "現金及約當現金"], ["tbills", "國庫券"]] }[mk] || [];
    const lines = keys.length > 1 ? [{ key: "tot", label: "合計", color: FIVE_COL.f13, pts: ser.map((b) => ({ x: b.x, v: keys.reduce((a, [k]) => a + b.pct[k], 0), lab: String(b.year) })) }] : [];
    keys.forEach(([k, lab], i) => lines.push({ key: k, label: lab, color: i ? FIVE_COL.b : FIVE_COL.a, dash: keys.length > 1 ? "4 3" : null, pts: ser.map((b) => ({ x: b.x, v: b.pct[k], lab: String(b.year) })) }));
    chart = fiveChart(lines, { label: `資產負債表 ${mk}` });
  }
  return h("div", { class: "five-src", "data-kind": s.kind, "data-flat0": s.flat0 ? "1" : null },
    h("h5", {}, s.label),
    h("p", { class: "five-val" }, val, h("span", { class: "five-date" }, `（${s.date}）`)),
    h("p", { class: "five-den" }, h("b", {}, "分母："), s.denom),
    s.parts ? h("p", { class: "five-sub" }, s.parts.map((p) => `${p[0]} ${fivePct(p[1])}（${profUsd(p[2])}）`).join("；")) : null,
    s.sub ? h("p", { class: "five-sub" }, s.sub) : null,
    chart,
    h("p", { class: "prof-see-line five-see" }, h("b", {}, "看到什麼："), ...emNums(s.see || "")));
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
      mk === "equity" ? h("p", { class: "note prof-tight" }, "個股見下面的「13F 持股明細」卡。",
        h("button", { class: "linkish", type: "button", onclick: () => { const el = document.querySelector("#tab-profiles .mix-hold"); if (el) jumpTo(el); } }, "跳過去")) : null,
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
  mk === "equity" ? h("p", { class: "note prof-tight" }, "上市股票的逐檔明細見下面的「13F 持股明細」卡（13F 只涵蓋美國上市的部分）。") : null,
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

function fiveMarket(P, x, m) {
  const V = x.five;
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
      if (V.f13) five13Detail(P, x, m.id, F, det);
      if (V.nport) fiveNpDetail(P, x, m.id, det);
      if (V.bs) fiveBsDetail(m.id, F, det);
    }, (err) => { loaded = false; det.replaceChildren(loadFailed(err, () => { btn.click(); btn.click(); })); });
  };
  return h("section", { class: "five-row", "data-mk": m.id },
    h("div", { class: "five-rh" }, h("h4", { class: "sub-h" }, m.label), m.sources.length ? btn : null),
    m.gap ? h("p", { class: "cs-warn prof-persist five-gap" }, h("b", {}, "看不到："), m.gap) : null,
    m.sources.length ? h("div", { class: "five-srcs" }, m.sources.map((s) => fiveSrc(V, m.id, s))) : null,
    det);
}

function profFiveCard(P, x) {
  const V = x.five;
  const c = card({ title: "五大市場：比例、走勢與標的", span: 12,
    sub: "股市、債市、匯市、商品、現金各一列。每個來源各自的分母（常駐寫在數字下面）；小折線橫軸時間、縱軸占該來源分母的％。點數字看來源，按「看標的」看明細。" });
  c.el.classList.add("five-card");
  c.body.append(h("div", { class: "cs-warn prof-persist five-premise" }, h("b", {}, "先看限制："), h("ul", {}, V.premise.map((t) => h("li", {}, t)))));
  c.body.append(h("p", { class: "note prof-tight five-diffnote" }, "「看到什麼」括號裡的變化量用未四捨五入的原始值計算，和句中兩個顯示值相減可能差 0.1 個百分點。"));
  if (V.f13) c.body.append(h("p", { class: "note prof-tight" }, `13F：${V.f13.note}`));
  if (V.nport) c.body.append(h("p", { class: "note prof-tight" }, `N-PORT（${V.nport.funds.join("、")}）：${V.nport.note}`));
  if (V.bs) c.body.append(h("p", { class: "note prof-tight" }, `資產負債表：${V.bs.note}`));
  for (const m of V.markets) c.body.append(fiveMarket(P, x, m));
  if (V.rest) c.body.append(h("section", { class: "five-row five-rest" }, h("h4", { class: "sub-h" }, "資產負債表的其餘"),
    h("p", {}, `${V.rest.label}：${fivePct(V.rest.value)}（${profUsd(V.rest.usd)}，${V.rest.date}）。股市＋債市＋現金＋其餘＝${fivePct(V.rest.sum_pct)}。`),
    h("p", { class: "prof-see-line" }, h("b", {}, "看到什麼："), ...emNums(V.rest.see))));
  if (V.other13) {
    const o = V.other13, pz = { "crypto-trust": "加密資產信託", "crypto-fund": "加密資產基金", vix: "波動率", "multi-asset": "多資產", unresolved: "基金未細分" };
    c.body.append(h("section", { class: "five-row five-oth" }, h("h4", { class: "sub-h" }, "13F 的其他（不屬於五大市場）"),
      h("p", {}, `${o.date}：${fivePct(o.value)}（${profUsd(o.usd)}）＝ ` + Object.entries(o.parts).map(([k, v]) => `${pz[k] || k} ${fivePct(v)}`).join("、") + "。"),
      h("p", { class: "prof-see-line" }, h("b", {}, "看到什麼："), ...emNums(o.see)),
      h("p", { class: "note prof-tight" }, "基金未細分＝名稱與 titleOfClass 判斷不出是哪一類的基金（不當成股票）；分類規則見 settings/etf_asset_class.toml，逐檔覆核表 etf_class_review.csv。")));
  }
  return c.el;
}

function profFiveCards(P, x) {
  return x && x.five ? [profFiveCard(P, x)] : [];
}
