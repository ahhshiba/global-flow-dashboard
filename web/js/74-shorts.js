"use strict";
/* 機構具名空單（2026-11-23，gfd/shorts.py）：「機構檔案」分頁裡每家機構的一段。
   資料＝GFD.shorts（build.py 延後載入鍵 shorts；公開版 docs/data/shorts.json）；畫的時候才載入。
   掛點：window.PROF_EXTRA_SECTIONS（機構檔案分頁，另一個分支）：{id, title, order, render(host, ctx)}，ctx.key＝機構 key（同 inst13f 的 institutions[].key）。
   版面：常駐限制 → 一句話 → 月別揭露中檔數（依申報國堆疊）→ 現行的國別／產業分布 → 最大空單（比例最高、持續最久）→ 現行清單
   → 有名的案例對照 → 點開：名稱對照、來源與口徑、規則。純 SVG，沒有圖表函式庫。 */

const SH_SRC = { UK: ["英國", "var(--s1)"], DE: ["德國", "var(--s2)"], NL: ["荷蘭", "var(--s3)"], JP: ["日本", "var(--s4)"] };
const SH_STATE = { open: "現行", below: "跌破 0.5%", cutoff: "英國停止具名時仍 ≥0.5%", stale: "一年沒更新（過期）", gap: "之後沒有回報" };
const shPct = (v) => (fin(v) ? `${v.toFixed(2)}%` : "—");

function shNotes(D) {
  return h("div", { class: "ne-notes sh-notes", role: "note" }, h("b", {}, "先看這裡："),
    h("ul", {}, (D.limits || []).map((t) => h("li", {}, t))));
}

function shChart(host, D, I) {
  const months = D.months, n = months.length;
  const srcs = Object.keys(SH_SRC).filter((s) => I.monthly[s]);
  const tot = months.map((_, j) => srcs.reduce((a, s) => a + (I.monthly[s].n[j] || 0), 0));
  const hi = Math.max(1, ...tot);
  const t = linTicks(0, hi, 4);
  const W = Math.max(280, host.clientWidth || 600), narrow = W < 520;
  const PH = narrow ? 130 : 160, mt = 8, mb = 22;
  const ml = Math.max(...t.ticks.map((v) => String(v).length)) * 7 + 12, mr = 6, pw = W - ml - mr, H = mt + PH + mb;
  const bw = pw / n;
  const X = (j) => ml + j * bw;
  const Y = (v) => mt + (1 - (v - t.min) / ((t.max - t.min) || 1)) * PH;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", class: "sh-chart",
    "aria-label": `${I.label} 每月底揭露中的空單檔數（${months[0]}～${months[n - 1]}，依申報國堆疊）` });
  for (const v of t.ticks) {
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(v), y2: Y(v), style: `stroke:${v === 0 ? "var(--line-strong)" : "var(--grid)"};stroke-width:1` }));
    svg.append(sv("text", { x: ml - 6, y: Y(v) + 3.5, "text-anchor": "end" }, String(v)));
  }
  for (let j = 0; j < n; j++) {
    let base = 0;
    for (const s of srcs) {
      const v = I.monthly[s].n[j];
      if (!fin(v) || v <= 0) continue;
      svg.append(sv("rect", { x: X(j) + (bw > 3 ? 0.4 : 0), y: Y(base + v), width: Math.max(0.8, bw - (bw > 3 ? 0.8 : 0)), height: Math.max(0.5, Y(base) - Y(base + v)),
        style: `fill:${SH_SRC[s][1]}`, class: "sh-bar" }));
      base += v;
    }
  }
  const y0 = Number(months[0].slice(0, 4)), y1 = Number(months[n - 1].slice(0, 4));
  const step = narrow ? (y1 - y0 > 8 ? 4 : 2) : (y1 - y0 > 10 ? 2 : 1);
  for (let y = y0 + 1; y <= y1; y++) {
    if (y % step) continue;
    const j = months.indexOf(`${y}-01`);
    if (j < 0) continue;
    svg.append(sv("text", { x: X(j), y: H - 6, "text-anchor": "middle" }, String(y)));
  }
  const hit = sv("rect", { x: ml, y: mt, width: pw, height: PH, class: "hit", tabindex: 0, "aria-label": "滑過或用左右方向鍵看每個月的檔數" });
  let cur = n - 1;
  const tipAt = (j, cx, cy) => {
    const rows = srcs.map((s) => tipRow(SH_SRC[s][1], SH_SRC[s][0], fin(I.monthly[s].n[j]) ? `${I.monthly[s].n[j]} 檔` : "沒有資料")).join("");
    showTip(`<div class="tip-h">${esc(months[j])} 月底</div>${rows}<div class="tip-r"><span>合計（有資料的國家）</span><b>${tot[j]} 檔</b></div>`, cx, cy);
  };
  hit.addEventListener("pointermove", (e) => {
    const r = svg.getBoundingClientRect(), x = (e.clientX - r.left) * (W / r.width);
    cur = Math.max(0, Math.min(n - 1, Math.floor((x - ml) / bw)));
    tipAt(cur, e.clientX, e.clientY);
  });
  hit.addEventListener("pointerleave", hideTip);
  hit.addEventListener("keydown", (e) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    cur = Math.max(0, Math.min(n - 1, cur + (e.key === "ArrowLeft" ? -1 : 1)));
    const r = svg.getBoundingClientRect();
    tipAt(cur, r.left + (X(cur) / W) * r.width, r.top + 20);
  });
  hit.addEventListener("blur", hideTip);
  svg.append(hit);
  host.replaceChildren(svg);
}

function shDist(title, list, total) {
  const max = Math.max(1, ...list.map((x) => x.n));
  return h("div", { class: "sh-dist" }, h("h4", {}, title, h("span", { class: "muted" }, `（${total}）`)),
    list.length ? h("ul", {}, list.slice(0, 8).map((x) => h("li", {}, h("span", { class: "sh-dk" }, x.k),
      h("span", { class: "sh-db", "aria-hidden": "true" }, h("i", { style: `width:${(100 * x.n / max).toFixed(1)}%` })), h("b", { class: "num" }, String(x.n)))))
      : h("p", { class: "muted" }, "沒有"));
}

function shTable(list, mode) {
  const head = mode === "cur"
    ? ["發行公司", "國", "最新比例", "最新申報", "揭露起"]
    : ["發行公司", "國", "最高比例", "期間", "天數"];
  const row = (e) => h("tr", {},
    h("td", {}, e.issuer, h("span", { class: "sub" }, `${e.entity}・${e.isin.startsWith("JP:") ? "代碼 " + e.isin.slice(3) : e.isin}・${e.industry}`)),
    h("td", {}, SH_SRC[e.src][0]),
    h("td", { class: "n" }, shPct(mode === "cur" ? e.last : e.peak), mode === "cur" ? null : h("span", { class: "sub" }, e.peak_date)),
    mode === "cur" ? h("td", { class: "n" }, e.last_date) : h("td", { class: "n" }, e.start, h("span", { class: "sub" }, e.end ? `～${e.end}` : SH_STATE[e.state] || "")),
    h("td", { class: "n" }, mode === "cur" ? e.start : (fin(e.days) ? String(e.days) : "—")));
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data sh-tbl" },
    h("thead", {}, h("tr", {}, head.map((t, k) => h("th", { class: k >= 2 ? "n" : null }, t)))), h("tbody", {}, list.map(row))));
}

function shSplit(list, show, mode, moreLabel) {
  return [list.length ? shTable(list.slice(0, show), mode) : h("p", { class: "empty" }, "沒有"),
    list.length > show ? moreBox(moreLabel(list.length - show), shTable(list.slice(show), mode)) : null];
}

function shCase(c) {
  const ck = c.check;
  return h("div", { class: "sh-case" }, h("h4", {}, c.title),
    h("p", {}, h("span", { class: "sh-tag" }, "報導"), " ", c.claim, h("span", { class: "muted" }, `（${c.source_quality}）`)),
    h("p", { class: "sh-src" }, "出處：", c.urls.map((u, k) => [k ? "、" : "", h("a", { href: u.url, target: "_blank", rel: "noopener" }, u.label)])),
    h("p", {}, h("span", { class: "sh-tag sh-tag-d" }, "資料顯示"), ` ${ck.day} 揭露中：英國 `, h("b", { class: "num" }, `${ck.open.UK} 檔`), "、德國 ",
      h("b", { class: "num" }, `${ck.open.DE} 檔`), "、荷蘭 ", h("b", { class: "num" }, `${ck.open.NL} 檔`),
      `；${c.window[0]}～${c.window[1]} 有 ${ck.rows_in_window} 筆 ≥0.5% 申報${ck.first_in_window ? `（最早 ${ck.first_in_window}）` : ""}。`),
    ck.top.length ? h("p", { class: "muted" }, "當時比例最高：" + ck.top.map((t) => `${t.issuer}（${SH_SRC[t.src][0]}）${shPct(t.pct)}`).join("、")) : null,
    h("p", { class: "note" }, ck.note));
}

function shDetails(D, I) {
  const names = h("div", { class: "tbl-wrap" }, h("table", { class: "data" },
    h("thead", {}, h("tr", {}, h("th", {}, "揭露檔裡的申報主體名稱"), h("th", {}, "國"), h("th", { class: "n" }, "筆數"))),
    h("tbody", {}, I.names.map((x) => h("tr", {}, h("td", {}, x.name), h("td", {}, SH_SRC[x.src][0]), h("td", { class: "n" }, x.rows.toLocaleString()))))));
  const srcs = h("div", { class: "tbl-wrap" }, h("table", { class: "data" },
    h("thead", {}, h("tr", {}, h("th", {}, "國"), h("th", {}, "主管機關與口徑"), h("th", { class: "n" }, "筆數"), h("th", { class: "n" }, "期間"))),
    h("tbody", {}, D.sources.map((s) => h("tr", {},
      h("td", {}, s.name), h("td", {}, h("a", { href: s.page, target: "_blank", rel: "noopener" }, s.reg), h("span", { class: "sub" }, s.scope + (s.err ? `；${s.err}` : ""))),
      h("td", { class: "n" }, (s.rows || 0).toLocaleString()), h("td", { class: "n" }, s.first ? `${s.first}～${s.last}` : "—"))))));
  const R = D.rules || {};
  return moreBox("名稱對照、來源與規則",
    h("h4", {}, "名稱對照（精確比對）"), I.names.length ? names : h("p", { class: "muted" }, "四國揭露檔裡沒有對到這家的任何申報主體。"),
    I.note ? h("p", { class: "note" }, I.note) : null,
    h("p", { class: "note" }, R.match || ""),
    h("h4", {}, "來源"), srcs,
    h("ul", { class: "sh-skip" }, (D.skipped || []).map((x) => h("li", {}, `${x.country}（${x.reg}）沒有做：${x.reason}`))),
    h("h4", {}, "規則"), h("ul", {}, [R.count, R.stale, R.jp, R.industry].filter(Boolean).map((t) => h("li", {}, t))));
}

function shDraw(host, key) {
  const D = GFD.shorts;
  if (!D || !D.institutions) return host.replaceChildren(h("p", { class: "empty" }, "還沒有空單資料（要先手動回補：python3 -m gfd.shorts --backfill）。"));
  const I = D.institutions.find((x) => x.key === key);
  if (!I) return host.replaceChildren(h("p", { class: "empty" }, `沒有「${key}」這家的空單資料。`));
  const kids = [shNotes(D)];
  if (!I.rows) {
    kids.push(h("p", { class: "sh-lead" }, `四國揭露檔裡沒有 ${I.label} 的具名空單（≥0.5%）。`,
      "這不代表沒有做空：可能都在 0.5% 以下、在美股、在期貨或我們沒抓的國家。"), shDetails(D, I));
    return host.replaceChildren(...vizKids(kids));
  }
  const months = D.months, last = months[months.length - 1];
  const nowN = I.current_issuers != null ? I.current_issuers : I.current.length, nowRows = I.current.length, bySrc = Object.entries(I.current_by_src || {}).map(([s, v]) => `${SH_SRC[s][0]} ${v}`).join("、");
  kids.push(h("p", { class: "sh-lead" }, `${I.label}：現在揭露中 `, h("b", { class: "num" }, `${nowN} 檔`), bySrc ? `（${bySrc}）` : "",
    "；2012-11 以來 ", h("b", { class: "num" }, `${I.episodes.toLocaleString()} 段`), "空單（",
    I.rows.toLocaleString(), " 筆申報），月底同時揭露最多 ", h("b", { class: "num" }, `${I.max_month.n} 檔`), `（${I.max_month.month}）。`));
  const chartBox = h("div", { class: "chart sh-chart-box" });
  kids.push(h("h4", {}, "每月底揭露中的檔數（依申報國）"),
    h("div", { class: "legend sh-legend" }, Object.keys(SH_SRC).map((s) => h("span", { class: "sh-lg" }, h("i", { style: `background:${SH_SRC[s][1]}` }), SH_SRC[s][0]))),
    chartBox,
    h("p", { class: "note" }, `英國 2026-07 起沒有具名資料（那幾個月不是 0，是沒有資料）；日本只有最近約一年，算的是「當月有回報」的股票數。最新月份 ${last} 只到各國最後一天。`));
  kids.push(h("div", { class: "sh-dists" },
    shDist("現行・發行公司國別", I.now_country, `${nowRows} 筆`), shDist("現行・產業（粗分）", I.now_industry, `${nowRows} 筆`),
    shDist("歷年・產業（段數）", I.hist_industry, `${I.episodes} 段`)),
    h("p", { class: "note" }, `產業是發行公司英文名稱的關鍵字粗分；全部 10 家的空單段裡約 ${Math.round(100 * (D.rules.industry_unclassified || 0))}% 對不到，歸「未分類」。`));
  kids.push(h("h4", {}, "歷年比例最高的空單"), ...shSplit(I.top_peak, 5, "hist", (k) => `再看 ${k} 段`));
  kids.push(h("h4", {}, "歷年持續最久的空單"), ...shSplit(I.top_long, 5, "hist", (k) => `再看 ${k} 段`),
    h("p", { class: "note" }, "期間＝第一筆 ≥0.5% 到第一筆 <0.5% 的申報日；跌破 0.5% 之後還有沒有空單看不到。"));
  kids.push(h("h4", {}, `現行空單（${nowN} 家公司${nowRows !== nowN ? `、${nowRows} 筆：同一家公司被同集團不同子公司各自申報就分開列` : ""}）`),
    ...shSplit(I.current, 10, "cur", (k) => `再看 ${k} 筆`));
  if (I.cutoff && I.cutoff.length) kids.push(moreBox(`英國 2026-07-09 停止具名揭露時仍 ≥0.5% 的 ${I.cutoff.length} 檔（之後看不到）`, shTable(I.cutoff, "hist")));
  if (I.stale) kids.push(h("p", { class: "note" }, `另有 ${I.stale} 段最後一筆 ≥0.5% 之後超過一年沒有更新，視為過期、不算現行（多半是下市或主管機關沒清）。`));
  for (const c of I.cases || []) kids.push(shCase(c));
  kids.push(shDetails(D, I));
  host.replaceChildren(...vizKids(kids));
  mount(chartBox, () => shChart(chartBox, D, I));
}

function shortsSection(host, ctx) {
  const key = (ctx && ctx.key) || "";
  if (dataReady("shorts")) { shDraw(host, key); return; }
  host.replaceChildren(loadingNote("載入空單資料中…"));
  needData("shorts").then(() => shDraw(host, key), (err) => host.replaceChildren(loadFailed(err, () => shortsSection(host, ctx))));
}

window.PROF_EXTRA_SECTIONS = window.PROF_EXTRA_SECTIONS || [];
window.PROF_EXTRA_SECTIONS.push({ id: "shorts", title: "公開揭露的空單（歐洲／英國／日本）", order: 10, render: shortsSection });
