"use strict";
/* 機構檔案分頁的兩段（2026-11-26，gfd/csknow.py load_scale_all；資料在延後載入鍵 casestudy 的 knowledge.scale＝data/casestudy/knowledge.json）：
   - order 1「規模、策略與整體輪廓」：成立年、規模時點、四大市場、整體輪廓公開程度、11 家規模排名（標出這家）；
     橋水另顯示旗下策略、All Weather 的資產類別說法、逐年；波克夏另顯示背景、逐年大事、年底現金。
   - order 2「四次大跌的公開紀錄」：2000–2002、2008、2020、2022 每段的市場事實與這家有出處的做法（沒有就寫沒有）。
   擁有者要求：版面以清楚為主、簡單表格；會改變結論的限制常駐（規模口徑不一、報酬多為媒體引述）。出處等級用 72-csknow.js 的 ckQ。 */

const IS_BN = (v) => (fin(v) ? `${Math.round(v * 10).toLocaleString("en-US")} 億美元` : "—");
const isRow = (cells, attrs) => h("tr", attrs || {}, cells.map((c) => (c && c.nodeType ? c : h("td", {}, c == null ? "—" : String(c)))));
const isTable = (head, rows, cls) => h("div", { class: "tbl-wrap" }, h("table", { class: `data ${cls || ""}` },
  h("thead", {}, h("tr", {}, head.map((t) => h("th", {}, t)))), h("tbody", {}, rows)));
const isSrc = (x, label) => h("span", { class: "ck-meta" }, ...ckSrc(x, label || x.as_of || "出處"));
const isLi = (x, lead) => h("li", {}, lead ? h("b", { class: "ck-yr" }, lead) : null, h("span", {}, x.text), " ", isSrc(x), ckQuote(x));

function isScale(host, ctx, draw) {
  const go = () => {
    const S = ((GFD.casestudy || {}).knowledge || {}).scale;
    if (!S) return host.replaceChildren(h("p", { class: "empty" }, "這個版本還沒有規模資料（先跑 python3 -m gfd.csknow --build，再 build）。"));
    const x = S.institutions.find((i) => i.key === (ctx && ctx.key));
    if (!x) return host.replaceChildren(h("p", { class: "empty" }, "這家機構不在規模檔（settings/knowledge/inst_scale.toml）裡。"));
    draw(host, S, x);
  };
  if (dataReady("casestudy")) return go();
  host.replaceChildren(loadingNote("載入規模資料中…"));
  needData("casestudy").then(go, (err) => host.replaceChildren(loadFailed(err, () => isScale(host, ctx, draw))));
}

/* 排名一句話（規則產生）：名次、口徑、和前後一名差多少；不排名的寫原因 */
function isRankSentence(S, x) {
  const R = S.ranking, r = R.find((t) => t.key === x.key), n = R.filter((t) => t.rank).length;
  if (!r || !r.rank) return `${x.label} 的數字是${S.basis[r ? r.basis : "unknown"] || "—"}，和基金規模不是同一種東西，不排名。`;
  const up = R.find((t) => t.rank === r.rank - 1), dn = R.find((t) => t.rank === r.rank + 1);
  const close = [up, dn].filter((t) => t && Math.abs(t.usd_bn - r.usd_bn) / r.usd_bn < 0.1).map((t) => t.label);
  return `${x.label} 最新規模 ${IS_BN(r.usd_bn)}（${r.as_of}，${S.basis[r.basis]}），在 ${n} 家對沖基金裡排第 ${r.rank}`
    + (close.length ? `；和 ${close.join("、")} 差不到一成，口徑不同時名次可能對調` : "")
    + (r.stale ? `；這個數字是 ${r.as_of} 的，已經很舊` : "") + "。";
}

/* 圖（S2 組）：11 家規模排名——排名的每家一條橫條（長度＝最新規模，從 0 起，單一色），這家的那一列加底色與「這家」標籤（不用灰色對比：藍與灰在亮色下的色差不夠）；
   實心＝口徑是基金淨資產／客戶資產、空心＝其他口徑（集團總額、出處沒講口徑；和跨機構總表的「管理資產規模」圖同一個規則）；
   口徑與時點寫在名稱下面（各家不同，只能當量級參考），舊數字標「（舊）」；不排名的（波克夏：公司股東權益，不是管理資產）不畫長條。 */
function isRankViz(S, x) {
  const R = S.ranking, mx = Math.max(1, ...R.filter((r) => r.rank).map((r) => r.usd_bn));
  const rows = R.slice().sort((a, b) => (a.rank || 99) - (b.rank || 99)).map((r) => {
    const sub = `${S.basis[r.basis] || "—"}・${r.as_of || "—"}${r.stale ? "（舊）" : ""}`, me = r.key === x.key;
    if (!r.rank) return { label: r.label, tag: me ? "這家" : null, sel: me, sub, na: `不排名（${IS_BN(r.usd_bn)}，和基金規模不是同一種東西）`, dim: true };
    return { rank: r.rank, label: r.label, tag: me ? "這家" : null, sel: me, sub, v: r.usd_bn, text: IS_BN(r.usd_bn), hollow: r.basis !== "net",   // 和跨機構總表的「管理資產規模」圖同一個判斷（25-alloc.js profCrossViz：口徑不是基金淨資產／客戶資產就空心）
      tip: () => vizTipHtml(r.label, [{ c: VIZ.one, n: "最新規模", v: IS_BN(r.usd_bn) }, { c: VIZ.one, n: "口徑", v: S.basis[r.basis] || "—" }, { c: VIZ.one, n: "時點", v: `${r.as_of || "—"}${r.stale ? "（舊）" : ""}` }],
        "口徑與時點各家不同，口徑不同時名次可能對調") };
  });
  return vizBars(rows, { id: "scale-rank", max: mx, vw: 112, series: 2, label: `${S.ranking.filter((r) => r.rank).length} 家對沖基金的最新規模排名` });
}

function isRanking(S, x) {
  return isTable(["名次", "機構", "最新規模", "口徑", "時點", "等級", "監理口徑（參考）"], S.ranking.map((r) => isRow([
    h("td", { class: "rank" }, r.rank ? String(r.rank) : "—"), r.label, h("td", { class: "n" }, IS_BN(r.usd_bn)),
    S.basis[r.basis] || "—", `${r.as_of || "—"}${r.stale ? "（舊）" : ""}`, h("td", {}, ckQ(r.source_quality)),
    h("td", { class: "n" }, r.raum_bn ? `${IS_BN(r.raum_bn)}` : "—")], r.key === x.key ? { class: "sel", "aria-current": "true" } : null)), "is-rank");
}

function isMain(host, S, x) {
  const f = x.founded;
  const kids = [
    h("div", { class: "cs-warn prof-persist is-limits" }, h("b", {}, "先看限制："), S.note),
    h("p", {}, h("b", {}, "策略："), x.style.text, " ", isSrc(x.style, "出處")),
    h("p", {}, h("b", {}, "成立："), f.year ? `${f.year} 年` : "UNVERIFIED", "——", f.text, " ", f.url ? isSrc(f, "出處") : ckQ("unverified"), ckQuote(f)),
    h("h4", { class: "sub-h" }, "規模時點"),
    isTable(["時點", "規模", "口徑", "說明", "出處"], x.aum.map((a) => isRow([a.as_of, h("td", { class: "n" }, IS_BN(a.usd_bn)),
      h("td", {}, S.basis[a.basis], h("span", { class: "sub" }, a.basis_note)), a.text, h("td", {}, ...ckSrc(a, "出處"))]))),
    h("h4", { class: "sub-h" }, "四大市場（有沒有做，不是比重）"),
    isTable(["市場", "程度", "說明", "出處"], S.markets.map((m) => { const c = x.markets[m.id]; return isRow([m.label, S.levels[c.level], c.note, h("td", {}, ...ckSrc(c, "出處"))]); })),
    h("h4", { class: "sub-h" }, "整體輪廓公開到什麼程度"),
    h("p", {}, x.visibility_summary),
    isTable(["管道", "程度", "說明", "出處"], Object.keys(S.channels).map((ch) => { const v = x.visibility[ch];
      return isRow([S.channels[ch], S.vis_levels[v.level], v.text, h("td", {}, ...(v.url ? ckSrc(v, "出處") : [ckQ("unverified"), " 推論"]))]); })),
    h("h4", { class: "sub-h" }, `11 家規模排名（查證日 ${S.checked}）`),
    vizHow("每條長條從 0 起，長度＝那家的最新規模；有底色和「這家」標籤的那一列是這家。實心條＝規模口徑是基金淨資產／客戶資產，空心條＝其他口徑（集團總額含承諾資本、出處沒講口徑），和「跨機構總表」的管理資產規模圖是同一個規則；太舊的數字（兩年以上）只在名稱下面標「（舊）」，不改實心或空心。各家規模的口徑與時點不同（名稱下面小字有寫），口徑不同時名次可能對調，只能當量級參考。滑過看口徑與時點。"),
    vizLegend([{ label: "基金淨資產／客戶資產", color: VIZ.one }, { label: "其他口徑（集團總額、出處沒講口徑）", kind: "ring", color: VIZ.one }]),
    isRankViz(S, x),
    h("p", { class: "is-see" }, h("b", {}, "看到什麼："), isRankSentence(S, x)),
    vizNumbers(isRanking(S, x)),
    h("p", { class: "note" }, "排名用每家最新一筆「不是監理口徑」的數字；監理口徑（Form ADV，含槓桿）是第三方轉錄、出處等級低，只當參考。"),
  ];
  if (x.key === "bridgewater") kids.push(...isBridgewater(S.bridgewater));
  if (x.key === "berkshire") kids.push(...isBerkshire(S.berkshire));
  const pend = S.pending.filter((p) => p.inst === x.key);
  if (pend.length) kids.push(moreBox(`待查（UNVERIFIED，${pend.length} 條；沒有寫進上面）`, h("ul", { class: "hg-list" }, pend.map((p) => h("li", {}, p.text)))));
  host.replaceChildren(...kids);
}

function isBridgewater(B) {
  const ret = B.years.filter((y) => y.return_pct != null);
  return [
    h("h4", { class: "sub-h" }, B.title),
    h("p", {}, B.lead),
    h("div", { class: "cs-warn prof-persist" }, h("b", {}, "限制："), B.caveat),
    h("p", { class: "is-concl" }, h("b", {}, B.conclusion)),
    h("h4", { class: "sub-h" }, "旗下策略"),
    h("ul", { class: "ck-ev" }, B.strategies.map((s) => isLi(s, `${s.name}${s.usd_bn ? `（約 ${IS_BN(s.usd_bn)}）` : ""}`))),
    h("h4", { class: "sub-h" }, "All Weather：資產類別怎麼配"),
    ...Object.keys(B.topics).map((t) => h("div", {}, h("p", {}, h("b", {}, B.topics[t])),
      h("ul", { class: "ck-ev" }, B.all_weather.filter((a) => a.topic === t).map((a) => isLi(a))))),
    h("h4", { class: "sub-h" }, `逐年（${B.years.length} 條；有年報酬的 ${ret.length} 條，多半是媒體引知情人士）`),
    isTable(["年", "類別", "年報酬", "內容", "出處"], B.years.map((y) => isRow([y.year, y.fund,
      h("td", { class: "n" }, y.return_pct == null ? "" : `${y.return_pct > 0 ? "+" : ""}${y.return_pct.toFixed(1)}%`), y.text, h("td", {}, ...ckSrc(y, "出處"))]))),
    B.pending.length ? moreBox(`橋水待查（${B.pending.length} 條）`, h("ul", { class: "hg-list" }, B.pending.map((p) => h("li", {}, p.text)))) : null,
  ].filter(Boolean);
}

function isBerkshire(K) {
  return [
    h("h4", { class: "sub-h" }, K.title), h("p", {}, K.lead),
    h("div", { class: "cs-warn prof-persist" }, h("b", {}, "限制："), K.caveat),
    h("h4", { class: "sub-h" }, "背景"), h("ul", { class: "ck-ev" }, K.background.map((b) => isLi(b))),
    h("h4", { class: "sub-h" }, `逐年大動作（${K.years.length} 條）`),
    h("ul", { class: "ck-ev" }, K.years.map((y) => isLi(y, y.year))),
    h("h4", { class: "sub-h" }, `年底現金（${K.cash.length} 年；口徑見每列）`),
    isTable(["年底", "現金", "口徑", "出處"], K.cash.map((c) => isRow([c.year, h("td", { class: "n" }, IS_BN(c.usd_bn)), c.basis_note, h("td", {}, ...ckSrc(c, "出處"))]))),
    K.pending.length ? moreBox(`波克夏待查（${K.pending.length} 條）`, h("ul", { class: "hg-list" }, K.pending.map((p) => h("li", {}, p.text)))) : null,
  ].filter(Boolean);
}

function isCrash(host, S, x) {
  const C = S.crash;
  const mine = C.crashes.map((c) => c.entries.filter((e) => e.inst === x.key).length);
  const kids = [
    h("div", { class: "cs-warn prof-persist is-limits" }, h("b", {}, "先看限制："), C.caveat),
    h("p", { class: "is-see" }, h("b", {}, "看到什麼："), `${x.label} 在 4 段大跌裡有 ${mine.filter((n) => n).length} 段找得到公開紀錄`
      + (mine.some((n) => !n) ? `；${C.crashes.filter((_, k) => !mine[k]).map((c) => c.period).join("、")} 沒有` : "") + "。"),
  ];
  C.crashes.forEach((c) => {
    const es = c.entries.filter((e) => e.inst === x.key);
    kids.push(h("h4", { class: "sub-h" }, `${c.period} ${c.label}`),
      h("p", { class: "muted" }, "當時市場："),
      h("ul", { class: "ck-ev" }, c.market.map((m) => isLi(m, m.as_of))),
      h("p", { class: "muted" }, `${x.label}：`),
      es.length ? h("ul", { class: "ck-ev" }, es.map((e) => isLi(e, e.as_of))) : h("p", {}, "沒有找到有出處的公開紀錄（不代表那段沒事）。"));
  });
  kids.push(moreBox(`研究假說（${C.hypotheses.length} 條，不是事實）`, h("ul", { class: "hg-list" }, C.hypotheses.map((t) => h("li", {}, t)))));
  const pend = C.pending.filter((p) => p.inst === x.key);
  if (pend.length) kids.push(moreBox(`待查（${pend.length} 條）`, h("ul", { class: "hg-list" }, pend.map((p) => h("li", {}, p.text)))));
  host.replaceChildren(...kids);
}

window.PROF_EXTRA_SECTIONS = window.PROF_EXTRA_SECTIONS || [];
window.PROF_EXTRA_SECTIONS.push(
  { id: "scale", title: "規模、策略與整體輪廓（公開資料）", order: 1, render(host, ctx) { isScale(host, ctx, isMain); } },
  { id: "crash", title: "四次股市大跌的公開紀錄（2000–2002、2008、2020、2022）", order: 2, render(host, ctx) { isScale(host, ctx, isCrash); } });
