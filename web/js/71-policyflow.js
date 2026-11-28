"use strict";
/* 事件研究分頁的兩段（掛點 window.CS_EXTRA_SECTIONS，見 71-casestudy.js）：
   1. scope "page"「央行政策與資金流」：聯準會／歐洲央行／人行每一次升降息之後，各資產比平常多漲或多跌多少（中位數）、幾次同方向、和隨機月份比。
   2. scope "event"：央行事件（cat=cb）的研究表最後加「同一家央行這次之前／之後的變動」；其他事件不顯示。
   資料：延後載入鍵 policyflow（data/policyflow/site.json，gfd/policyflow.py；公開版 docs/data/policyflow.json），這一段畫的時候才載入。 */
window.CS_EXTRA_SECTIONS = window.CS_EXTRA_SECTIONS || [];

const PFW_DISCLAIMER = "這是政策之後發生了什麼，不是政策造成了什麼：央行常常是在市場已經出事之後才動（例如危機中降息），所以「降息後股市跌」不代表降息造成下跌。";
const pfwU = (v, unit) => (fin(v) ? fmtSigned(v, unit === "bp" ? 0 : 1, unit === "bp" ? "bp" : "%") : "—");
const pfwBp = (v) => (fin(v) ? fmtSigned(v, Math.abs(v) % 1 ? 1 : 0, "bp") : "—");

/* 資料還沒到：先顯示載入中，到了再畫；失敗給「再試一次」 */
function pfwWithData(host, draw) {
  if (dataReady("policyflow")) return draw();
  host.replaceChildren(loadingNote("載入央行政策資料中…"));
  needData("policyflow").then(() => { if (host.isConnected || host.parentNode) draw(); },
    (err) => host.replaceChildren(loadFailed(err, () => pfwWithData(host, draw))));
}

/* 一格：中位數超額（大字）＋同方向次數＋標記 */
function pfwCell(c, unit) {
  if (!c) return h("td", { class: "n" }, h("span", { class: "muted" }, "—"));
  return h("td", { class: "n" },
    h("span", { class: dirClass(c.ex) }, pfwU(c.ex, unit)),
    h("span", { class: "sub" }, `${c.same}/${c.n} 次同方向`),
    c.out ? h("span", { class: "pill pill-neutral pfw-pill" }, "超出隨機範圍") : null,
    c.small ? h("span", { class: "pill pill-meh pfw-pill" }, "樣本少") : null);
}

/* S4（2026-11-28）：每家央行的圖。每個資產兩條（升息、降息之後）：灰帶＝隨機月份的 90% 範圍，圓點＝「比平常多漲或多跌」的中位數；
   實心＝超出隨機範圍、空心＝在範圍內。只畫 % 的資產（殖利率 bp 單位不同，數字在表裡）。圖與表的數字都來自 B.groups，格式用本檔的 pfwU。 */
function pfwBankFig(B, win, S, nums) {
  const G = B.groups, T = S.tests || {};
  const assets = B.assets.filter((a) => a.unit === "%");
  const skip = B.assets.length - assets.length;
  const wl = (S.windows.find((w) => w.id === win) || {}).label || "";
  const gs = [["up", "升息之後", "var(--s1)"], ["down", "降息之後", "var(--s2)"]];
  const fig = vzFig(`pfw-${B.id}`, { nums, numsLabel: "看數字（含次數與標記）",
    read: `每個資產兩條（上＝升息、下＝降息）：圓點＝「${wl}」比平常多漲（右）或多跌（左）的中位數；灰帶＝把月份隨機換掉後、這個數字平常會落在的 90% 範圍；`
      + "空心＝落在範圍內，看不出和運氣的差別。" + (skip ? "殖利率（bp）單位不同，沒有畫在這張圖。" : ""),
    legend: vzLegend([{ name: "升息之後", color: "var(--s1)", kind: "dot" }, { name: "降息之後", color: "var(--s2)", kind: "dot" },
      { name: "空心＝在隨機範圍內", color: "var(--ink-2)", kind: "ring" }, { name: "隨機月份 90% 範圍", color: "var(--ink-2)", kind: "band" }]) });
  const rows = [];
  let nOut = 0, nAll = 0;
  for (const a of assets) {
    const cells = gs.map(([g]) => ((G[g].cells || {})[a.id] || {})[win] || null);
    if (!cells.some(Boolean)) continue;
    rows.push({
      label: a.name,
      vals: cells.map((c) => (c ? { text: pfwU(c.ex, a.unit), sub: `${c.n} 次${c.small ? "・樣本少" : ""}` } : { text: "無資料" })),
      items: cells.flatMap((c, ln) => (c ? [{ t: "band", lo: c.lo, hi: c.hi, lane: ln, h: 9 },
        { t: "dot", x: c.ex, fill: gs[ln][2], hollow: !c.out, r: 4.5, lane: ln }] : [])),
      tip: () => `<div class="tip-h">${esc(a.name)}　${esc(wl)}</div>` + cells.map((c, ln) => tipRow(gs[ln][2], gs[ln][1],
        c ? `${pfwU(c.ex, a.unit)}　<span class="muted">隨機範圍 ${pfwU(c.lo, a.unit)}～${pfwU(c.hi, a.unit)}・${c.same}/${c.n} 次同方向${c.out ? "・超出" : ""}${c.small ? "・樣本少" : ""}</span>` : "無資料")).join(""),
    });
    cells.forEach((c) => { if (c) { nAll++; if (c.out) nOut++; } });
  }
  if (!rows.length) return null;
  const m = Math.max(...rows.flatMap((r) => r.items.flatMap((it) => [Math.abs(it.x ?? 0), Math.abs(it.lo ?? 0), Math.abs(it.hi ?? 0)])));
  mount(fig.host, () => vzRowsChart(fig.host, { rows, lanes: 2, laneH: 15, domain: [-m * 1.05, m * 1.05], tickFmt: (v) => `${fmtAxis(v)}%`, label: `${B.name}升降息之後：各資產比平常多漲或多跌`, rowPad: 14 }));
  fig.setSeen(`這家央行圖上 ${nAll} 格（${assets.length} 個資產 × 升息／降息，${wl}）裡，圓點跑到隨機範圍外（實心）的有 ${nOut} 格。`
    + `全部（3 家央行、6 段時間）比了 ${T.n} 格，純運氣就預期約 ${T.expect} 格會超出、實際超出 ${T.out} 格，所以單一實心點不能當結論。`);
  return fig;
}

function pfwBank(B, win, S) {
  const box = h("section", { class: "pfw-bank" });
  const cn = B.counts, G = B.groups;
  box.append(h("h4", { class: "ces-h" }, `${B.name}`, h("span", { class: "pfw-meta" },
    `${B.since}～${B.until}｜升息 ${cn.up} 次（${G.up.cyc} 個循環）、降息 ${cn.down} 次（${G.down.cyc} 個循環）`)));
  const tbl = (gids, assets) => h("div", { class: "tbl-wrap" }, h("table", { class: "data ces-tbl pfw-tbl" },
    h("thead", {}, h("tr", {}, h("th", {}, "資產"), ...gids.map((g) => h("th", { class: "n" }, `${G[g].label}`, h("span", { class: "sub" }, `${G[g].n} 次`))))),
    h("tbody", {}, assets.map((a) => h("tr", {}, h("td", {}, a.name), ...gids.map((g) => pfwCell(((G[g].cells || {})[a.id] || {})[win], a.unit)))))));
  const fig = pfwBankFig(B, win, S, tbl(["up", "down"], B.assets));   // S4：先給圖，原表在「看數字」
  box.append(fig ? fig.el : tbl(["up", "down"], B.assets));
  const evs = B.events || [];
  const mk = B.assets.filter((a) => !a.tic);
  box.append(
    h("details", { class: "hg-why" }, h("summary", {}, "分成「循環第一次」和「其他」"),
      h("p", { class: "note" }, "循環第一次＝和前一次變動方向相反，或相隔 12 個月以上。次數很少，看方向就好。"),
      tbl(["up_first", "up_other", "down_first", "down_other"], B.assets),
      h("p", { class: "note" }, "循環第一次的月份：" + evs.filter((e) => e.first === true).map((e) => `${e.m}（${e.dir === "up" ? "升" : "降"} ${pfwBp(e.bp)}）`).join("、") + "。")),
    h("details", { class: "hg-why" }, h("summary", {}, `逐次清單（${evs.length} 次，${(S.windows.find((w) => w.id === win) || {}).label || ""}的漲跌）`),
      h("div", { class: "tbl-wrap" }, h("table", { class: "data ces-tbl pfw-list" },
        h("thead", {}, h("tr", {}, h("th", {}, "月份"), h("th", { class: "n" }, "變動"), h("th", { class: "n" }, "之後利率"),
          ...mk.map((a) => h("th", { class: "n" }, a.name)))),
        h("tbody", {}, evs.slice().reverse().map((e) => h("tr", {},
          h("td", {}, e.m, e.first === true ? h("span", { class: "tag" }, "循環第一次") : null, e.note ? h("span", { class: "sub" }, e.note) : null),
          h("td", { class: "n" }, h("span", { class: dirClass(e.bp) }, pfwBp(e.bp))),
          h("td", { class: "n" }, `${fmtNum(e.level, 2)}%`),
          ...mk.map((a) => { const v = ((e.r || {})[a.id] || {})[win]; return h("td", { class: "n" }, h("span", { class: dirClass(v && v[0]) }, pfwU(v && v[0], a.unit))); })))))),
      h("p", { class: "note" }, "這裡是原始漲跌（沒有減平常）；還沒滿那段時間的顯示「—」。")),
    h("details", { class: "hg-why" }, h("summary", {}, "資料顯示／可以拿去驗證的假說"),
      h("div", { class: "ces-two" },
        h("div", {}, h("h4", { class: "ces-h" }, "資料顯示"), h("ul", { class: "ces-facts" }, (B.facts || []).map((x) => h("li", {}, x)))),
        h("div", {}, h("h4", { class: "ces-h" }, "可以拿去驗證的假說"),
          (B.hypotheses || []).length ? h("ol", { class: "ces-hyp" }, B.hypotheses.map((x) => h("li", {}, x.text,
            x.small ? h("span", { class: "pill pill-meh" }, "樣本少") : null, h("span", { class: "sub" }, `怎麼驗：${x.check}`))))
            : h("p", { class: "empty" }, "沒有超出隨機範圍的格子，不產生假說。"))),
      h("p", { class: "note" }, `口徑：${B.segment}`)));
  return box;
}

window.CS_EXTRA_SECTIONS.push({
  id: "policyflow", title: "央行政策與資金流", scope: "page",
  render(host) {
    pfwWithData(host, () => {
      const S = GFD.policyflow;
      if (!S || !S.banks || !S.banks.length) {
        host.replaceChildren(h("p", { class: "empty" }, "央行政策研究還沒有資料（執行 python3 gfd.py analyze 會產生）。"));
        return;
      }
      let win = window.pfwWin || "h3";
      const chips = h("div", { class: "chips", role: "group", "aria-label": "看哪一段時間" });
      const banks = h("div", { class: "pfw-banks" });
      const draw = () => {
        chips.replaceChildren(h("span", { class: "lab" }, "看哪一段"), ...S.windows.map((w) =>
          h("button", { class: "chip", type: "button", "aria-pressed": String(w.id === win), onclick: () => { win = window.pfwWin = w.id; draw(); } }, w.label)));
        banks.replaceChildren(...S.banks.map((B) => pfwBank(B, win, S)));
      };
      draw();
      const T = S.tests || {};
      host.replaceChildren(
        h("p", { class: "ces-warn pfw-warn", role: "note" }, S.disclaimer || PFW_DISCLAIMER),
        h("p", { class: "pfw-lead" }, `每一格是「比平常多漲或多跌多少」的中位數：政策利率改變的那個月月底起算，減掉這個資產任一個月同樣長度的中位數。`
          + `只能精確到月。「公布前 3 個月」那一欄是政策做之前市場已經怎麼走。`),
        chips, banks,
        h("p", { class: "note" }, `一共比了 ${T.n} 格（3 家央行 × 6 組 × 各資產 × 6 段時間），${T.out} 格超出隨機範圍；純運氣大約會有 ${T.expect} 格，`
          + `而且同一個循環裡連續升息不是獨立樣本，所以單一格「超出隨機範圍」不能當結論。資料到 ${S.data_end}。`),
        h("details", { class: "hg-why" }, h("summary", {}, "怎麼算的、限制"), h("ul", { class: "hg-list" }, (S.notes || []).map((x) => h("li", {}, x)))));
    });
  },
});

window.CS_EXTRA_SECTIONS.push({
  id: "policyflow-event", title: "同一家央行這次之前／之後的變動", scope: "event",
  render(host, ctx) {
    const T = (ctx && ctx.event) || {};
    const card = host.closest(".ces-extra");
    if (T.cat !== "cb") { if (card) card.style.display = "none"; return; }   // 只有央行事件才有這一段
    pfwWithData(host, () => {
      const X = ((GFD.policyflow || {}).cb_events || {})[T.id];
      if (!X) { host.replaceChildren(h("p", { class: "empty" }, "這個事件對不到有政策利率資料的央行。")); return; }
      const row = (c, tag) => h("tr", {},
        h("td", {}, c.m, c.first === true ? h("span", { class: "tag" }, "循環第一次") : null, c.note ? h("span", { class: "sub" }, c.note) : null),
        h("td", { class: "n" }, tag || (c.gap < 0 ? `前 ${-c.gap} 個月` : `後 ${c.gap} 個月`)),
        h("td", { class: "n" }, h("span", { class: dirClass(c.bp) }, `${c.dir === "up" ? "升息" : "降息"} ${pfwBp(c.bp)}`)),
        h("td", { class: "n" }, `${fmtNum(c.level, 2)}%`));
      const rows = [...X.before.map((c) => row(c)), ...X.same.map((c) => row(c, "同一個月")), ...X.after.map((c) => row(c))];
      host.replaceChildren(
        h("p", { class: "pfw-lead" }, `${X.bank_name}${fin(X.level_before) ? `：事件前一個月底政策利率 ${fmtNum(X.level_before, 2)}%` : "：事件前沒有政策利率資料（序列 1995 年起）"}。`
          + "下面是事件月之前最近 3 次、同一個月、之後最近 3 次的變動（月資料）。"),
        rows.length ? h("div", { class: "tbl-wrap" }, h("table", { class: "data ces-tbl" },
          h("thead", {}, h("tr", {}, h("th", {}, "月份"), h("th", { class: "n" }, "和事件差"), h("th", { class: "n" }, "變動"), h("th", { class: "n" }, "之後利率"))),
          h("tbody", {}, rows))) : h("p", { class: "empty" }, "前後都沒有變動資料。"),
        h("p", { class: "note" }, `口徑：${X.segment}${X.until ? `（只用到 ${X.until}）` : ""}　這家央行全部升降息之後各資產怎麼走，看上面「央行政策與資金流」。`));
    });
  },
});
