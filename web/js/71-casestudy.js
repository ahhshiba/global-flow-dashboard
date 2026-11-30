/* 沙盤推演的「事件研究」檢視（2026-11-12，gfd/casestudy.py）：2005 年以後的重大事件清單＋每個事件一張四段研究表
   （背景／事前／事件中／事件後）＋「資料顯示」與「可以拿去驗證的假說」。給研究團隊每週做一個 Case Study；預設打開雷曼。
   資料：延後載入鍵 casestudy（data/casestudy/site.json；公開版 docs/data/casestudy.json）。

   掛點：window.CS_EXTRA_SECTIONS（陣列）。別的模組（例：13F 機構持股）往裡面放
     { id: "inst13f", title: "大型對沖基金公開持股（13F）", scope: "page" | "event", render(host, ctx) }
   scope "page"＝畫在事件清單下面、一次；scope "event"＝畫在每個事件研究表的最後（ctx.event＝目前事件的研究表，ctx.site＝整包資料）。
   可選 when(ctx)：回傳 false 就不畫這一段（連卡片都不放），例：機制鏈只有有機制檔的事件才畫（72-csknow.js）。
   render 回傳的節點（或直接畫進 host）放進一張卡片；丟例外只讓那一段顯示「這一段繪製失敗」。 */
window.CS_EXTRA_SECTIONS = window.CS_EXTRA_SECTIONS || [];

const CES_W = { 10: "10 天", 21: "21 天", 42: "42 天", 63: "3 個月", 126: "6 個月", 252: "12 個月" };
function cesU(v, unit, d) {
  if (!fin(v)) return "—";
  return fmtSigned(v, d ?? (unit === "bp" ? 0 : 1), unit === "%" ? "%" : unit === "bp" ? "bp" : " 點");
}
const cesPct = (v) => (fin(v) ? `${fmtNum(v, 0)}%` : "—");
const cesBn = (v) => {   // 十億美元 → 約 N 兆／億／萬美元（避免 0.02 十億顯示成 0.0）
  if (!fin(v)) return "—";
  const x = v * 1e9;
  if (x >= 1e12) return `約 ${fmtNum(x / 1e12, x >= 1e13 ? 0 : 1)} 兆美元`;
  if (x >= 1e8) return `約 ${fmtNum(x / 1e8, 0)} 億美元`;
  return `約 ${fmtNum(x / 1e4, 0)} 萬美元`;
};
const cesKind = (S, k) => ((S && S.kind_label) || {})[k] || "其他";
const cesFname = (x) => [x.name, x.stock ? h("span", { class: "tag" }, "個股") : null];

/* 掛點：別的模組加的段落，各自一張卡片；失敗只影響那一段 */
function cesExtras(scope, ctx) {
  const out = [];
  for (const s of window.CS_EXTRA_SECTIONS || []) {
    if (!s || (s.scope || "event") !== scope || typeof s.render !== "function") continue;
    if (typeof s.when === "function" && !s.when(ctx)) continue;    // 只在某些事件才有的段落（例：機制鏈只有雷曼）
    const c = card({ title: s.title || s.id || "其他", span: 12 });
    c.el.classList.add("ces-extra");
    try {
      const node = s.render(c.body, ctx);
      if (node && node.nodeType) c.body.append(node);
    } catch (err) {
      c.body.replaceChildren(h("p", { class: "empty" }, `這一段繪製失敗：${err.message}`));
      console.warn(err);
    }
    out.push(c.el);
  }
  return out;
}

/* ── S4（2026-11-28）：事件研究各段的圖。只畫研究表裡已有的數字，格式用本檔原本的 cesU／cesPct／fmtNum；原表退到圖下面的「看數字」 ── */
const cesTip = (title, ...rows) => `<div class="tip-h">${esc(title)}</div>` + rows.map((r) => `<div>${r}</div>`).join("");

/* 前 10 大危機段：S&P 500 最大跌幅排序橫條，點一條打開那一段的研究表 */
function cesTopFig(T, sel, onPick, nums) {
  const segs = T.segments;
  const fig = vzFig("cs-top10", { nums, numsLabel: "看數字（表格裡也可以點）",
    read: "每一條是一段危機（同一場行情裡的事件併成一段），長度＝S&P 500 從段前高點到段內最低點的最大跌幅，由深到淺排；點一條（或用上下鍵選到後按 Enter）打開那一段主要事件的研究表，被選到的那一條底色較深。" });
  const isSel = (x) => x.events.some((e) => e.id === sel);
  const rows = segs.map((x) => ({
    label: x.name, sub: `${x.peak_date} → ${x.trough_date}`, sel: isSel(x),
    vals: [{ text: `−${fmtNum(x.dd, 1)}%`, sub: `跌 ${x.fall_days} 日` }],
    items: [{ t: "bar", from: 0, to: x.dd, fill: "var(--accent)", op: isSel(x) ? 1 : 0.78 }],
    tip: () => cesTip(`${x.rank}. ${x.name}`, `S&P 500 最大跌幅 <b class="mono">−${fmtNum(x.dd, 1)}%</b>（跌 ${x.fall_days} 個交易日）`,
      `恢復到前高 <b class="mono">${fin(x.recovery_days) ? `${x.recovery_days} 個交易日` : "尚未恢復"}</b>${x.recovered ? `（${esc(x.recovered)}）` : ""}`,
      `VIX 高點 <b class="mono">${fin(x.vix_max) ? fmtNum(x.vix_max, 1) : "—"}</b>`),
  }));
  mount(fig.host, () => vzRowsChart(fig.host, { rows, tickFmt: (v) => `${v}%`, label: "前幾大危機段的 S&P 500 最大跌幅", onRow: (i) => onPick(segs[i].main) }));
  const deep = segs.reduce((p, q) => (q.dd > p.dd ? q : p)), shallow = segs.reduce((p, q) => (q.dd < p.dd ? q : p));
  const slow = segs.filter((x) => fin(x.recovery_days)).reduce((p, q) => (q.recovery_days > p.recovery_days ? q : p), { recovery_days: -1 });
  const open = segs.filter((x) => !fin(x.recovery_days)).length;
  fig.setSeen(`${segs.length} 段裡最深的是 ${deep.name}（−${fmtNum(deep.dd, 1)}%、跌 ${deep.fall_days} 個交易日），最淺的是 ${shallow.name}（−${fmtNum(shallow.dd, 1)}%）`
    + (slow.recovery_days > 0 ? `；恢復到前高最久的是 ${slow.name}（${slow.recovery_days} 個交易日）` : "") + (open ? `；還沒恢復到前高的有 ${open} 段。` : "。"));
  return fig;
}

/* 事前訊號：亮後 12 個月大跌的比例（橫條）對這個訊號自己平常任一個月的比例（每列的小刻度 s.base.drop_all）；全體的平常比例留成淡色虛線當參考 */
function cesPreFig(P, S, lit, nums) {
  const base = P.any_month.drop_all;
  const fig = vzFig("cs-pre", { nums, numsLabel: "看數字（含沒出事的次數）",
    read: `每一條是事件前一個月亮著的一個訊號：長度＝這個訊號以前亮著的月份、之後 12 個月內 S&P 500 跌 ≥ ${S.drop_thr}% 的比例；每一列上的小刻度＝這個訊號平常的比例（不看訊號、任一個月），條超過刻度才是比平常高；淡色虛線＝全體任一個月的平常比例（${cesPct(base)}）。`
      + "沒超過刻度＝這個訊號亮了也沒比平常更容易出事；淺色條＝樣本少。右邊小字＝以次計（出事次數／亮過幾次），「沒出事」＝亮起後 12 個月內既沒大跌、也沒有同類事件的次數。",
    legend: vzLegend([{ name: "亮後 12 個月大跌的比例（淺色＝樣本少）", color: "var(--accent)", kind: "bar" }, { name: "這個訊號平常的比例（刻度）", kind: "tick" }, { name: "全體任一個月的平常比例（淡色虛線）", kind: "line" }]) });
  const list = lit.slice().sort((a, b) => (fin(b.base.drop_m) ? b.base.drop_m : -1) - (fin(a.base.drop_m) ? a.base.drop_m : -1));
  const rows = list.map((s) => ({
    label: s.plain, sub: s.label + (s.small ? "｜樣本少" : ""),
    vals: [{ text: cesPct(s.base.drop_m), sub: `${s.base.drop_e_k}/${s.base.episodes} 次・沒出事 ${s.base.quiet} 次` }],
    items: [...(fin(s.base.drop_m) ? [{ t: "bar", from: 0, to: s.base.drop_m, fill: "var(--accent)", op: s.small ? 0.35 : 0.9, stroke: s.small ? "var(--accent)" : null }] : []),
      ...(fin(s.base.drop_all) ? [{ t: "tick", x: s.base.drop_all }] : [])],   // 這個訊號自己的平常比例（JSON：signals[].base.drop_all）
    tip: () => cesTip(s.plain, esc(s.label) + (s.small ? "（樣本少）" : ""),
      `亮後 12 個月大跌 <b class="mono">${cesPct(s.base.drop_m)}</b>（亮著的 ${s.base.months_on} 個月）`,
      `以次計 <b class="mono">${s.base.drop_e_k}/${s.base.episodes}</b> 次；平常任一個月 ${cesPct(s.base.drop_all)}；沒出事 ${s.base.quiet} 次`),
  }));
  mount(fig.host, () => vzRowsChart(fig.host, { rows, domain: [0, 100], ticks: [0, 25, 50, 75, 100], tickFmt: (v) => `${v}%`, refs: [{ x: base, label: `全體平常 ${cesPct(base)}`, faint: true }],
    label: "事件前一個月亮著的訊號：亮後 12 個月大跌的比例（每列小刻度＝這個訊號平常的比例）" }));
  const ok = list.filter((s) => fin(s.base.drop_m));
  const above = ok.filter((s) => s.base.drop_m > base), eps = list.map((s) => s.base.episodes);
  if (ok.length) {
    const top = ok[0], low = ok[ok.length - 1];
    fig.setSeen(`${list.length} 個訊號裡，亮後大跌比例高於平常（${cesPct(base)}）的有 ${above.length} 個（其中標「樣本少」的 ${above.filter((s) => s.small).length} 個）；最高是 ${top.plain}（${cesPct(top.base.drop_m)}、以次計 ${top.base.drop_e_k}/${top.base.episodes}），`
      + `最低是 ${low.plain}（${cesPct(low.base.drop_m)}）。每個訊號以前只亮過 ${Math.min(...eps)}～${Math.max(...eps)} 次，高於平常不等於有預測力。`);
  }
  return fig;
}

/* 事件中：事件前 10 天 → 事件後 10 天（價格類資產；殖利率 bp 與 VIX 點的單位不同，只在表裡） */
function cesDuringFig(D, nums) {
  const list = D.assets.filter((a) => a.unit === "%" && fin(a.pre10) && fin(a.post10));
  if (!list.length) return null;
  const skip = D.assets.length - list.length;
  const fig = vzFig("cs-during", { nums, numsLabel: "看數字",
    read: "每一列是一項資產：空心圈＝事件前 10 天的漲跌、實心圈＝事件後 10 天的漲跌，連線越長＝前後差越大；垂直線是 0%。"
      + (skip ? `殖利率（bp）與 VIX（點）單位不同，沒有畫在這張圖，數字在下面的表。` : ""),
    legend: vzLegend([{ name: "事件前 10 天", color: "var(--accent)", kind: "ring" }, { name: "事件後 10 天", color: "var(--accent)", kind: "dot" }]) });
  const rows = list.map((a) => ({
    label: a.name, sub: a.proxy ? `代理：${a.proxy}` : null,
    vals: [{ text: `${cesU(a.pre10, a.unit)} → ${cesU(a.post10, a.unit)}` }],
    items: [{ t: "line", x1: a.pre10, x2: a.post10, stroke: "var(--line-strong)", w: 3 }, { t: "dot", x: a.pre10, fill: "var(--accent)", hollow: true }, { t: "dot", x: a.post10, fill: "var(--accent)" }],
    tip: () => cesTip(a.name, `事件前 10 天 <b class="mono">${cesU(a.pre10, a.unit)}</b>`, `事件後 10 天 <b class="mono">${cesU(a.post10, a.unit)}</b>`,
      `和平常的差 <b class="mono">${cesU(a.excess10, a.unit)}</b>（平常 ${cesU(a.base10, a.unit)}）`),
  }));
  mount(fig.host, () => vzRowsChart(fig.host, { rows, tickFmt: (v) => `${v}%`, label: "事件前後各 10 天的漲跌", laneH: 16 }));
  const worse = list.filter((a) => a.post10 < a.pre10).length;
  const lo = list.reduce((p, q) => (q.post10 < p.post10 ? q : p)), hi = list.reduce((p, q) => (q.post10 > p.post10 ? q : p));
  fig.setSeen(`${list.length} 項裡事件後 10 天比事件前 10 天更差的有 ${worse} 項；事件後 10 天跌最多的是 ${lo.name}（${cesU(lo.post10, "%")}），漲最多的是 ${hi.name}（${cesU(hi.post10, "%")}）。`);
  return fig;
}

/* 事件後：選一段時間，各資產的漲跌（橫條，由漲到跌排）與減掉平常後的超額（圓圈） */
function cesPostFig(P, nums) {
  const list = P.assets.filter((a) => a.unit === "%");
  const skip = P.assets.length - list.length;
  let w = window.cesPostW && P.windows.includes(window.cesPostW) ? window.cesPostW : (P.windows.includes(63) ? 63 : P.windows[0]);
  const chips = h("div", { class: "chips", role: "group", "aria-label": "看哪一段時間" });
  const fig = vzFig("cs-post", { nums, numsLabel: "看數字（每格附超額）", top: chips,
    read: "選一段時間：每一條是一項資產從事件日前最後一個收盤起算的漲跌（紅＝漲、綠＝跌，台灣慣例），由漲最多排到跌最多；圓圈＝減掉這個資產平常同樣長度的中位數後的超額。"
      + (skip ? "殖利率（bp）與 VIX（點）單位不同，沒有畫在這張圖，數字在下面的表。" : ""),
    legend: vzLegend([{ name: "漲", color: "var(--up)", kind: "bar" }, { name: "跌", color: "var(--down)", kind: "bar" }, { name: "超額（減平常）", color: "var(--ink)", kind: "ring" }]) });
  const draw = () => {
    chips.replaceChildren(h("span", { class: "lab" }, "看哪一段"), ...P.windows.map((k) => h("button", { class: "chip", type: "button", "aria-pressed": String(k === w),
      onclick: () => { w = window.cesPostW = k; draw(); } }, CES_W[k] || `${k} 天`)));
    const cur = list.filter((a) => fin(a[`w${w}`])).sort((a, b) => b[`w${w}`] - a[`w${w}`]);
    const rows = cur.map((a) => ({
      label: a.name, sub: a.proxy ? `代理：${a.proxy}` : null,
      vals: [{ text: cesU(a[`w${w}`], a.unit), sub: fin(a[`x${w}`]) ? `超額 ${cesU(a[`x${w}`], a.unit)}` : "" }],
      items: [{ t: "bar", from: 0, to: a[`w${w}`], fill: a[`w${w}`] >= 0 ? "var(--up)" : "var(--down)" }].concat(fin(a[`x${w}`]) ? [{ t: "dot", x: a[`x${w}`], fill: "var(--ink)", hollow: true, r: 4 }] : []),
      tip: () => cesTip(`${a.name}　${CES_W[w] || w + " 天"}`, `漲跌 <b class="mono">${cesU(a[`w${w}`], a.unit)}</b>`, fin(a[`x${w}`]) ? `超額（減平常） <b class="mono">${cesU(a[`x${w}`], a.unit)}</b>` : "沒有超額"),
    }));
    mount(fig.host, () => vzRowsChart(fig.host, { rows, tickFmt: (v) => `${v}%`, label: `事件後 ${CES_W[w] || w + " 天"} 各資產的漲跌`, empty: "這一段時間沒有資料" }));
    if (cur.length) {
      const up = cur[0], dn = cur[cur.length - 1];
      fig.setSeen(`${CES_W[w] || w + " 天"}：${cur.length} 項裡漲的有 ${cur.filter((a) => a[`w${w}`] > 0).length} 項；漲最多的是 ${up.name}（${cesU(up[`w${w}`], "%")}），跌最多的是 ${dn.name}（${cesU(dn[`w${w}`], "%")}）。`);
    } else fig.setSeen("");
  };
  draw();
  return fig;
}

/* 事件後：外國持有美債 3／6／12 個月後的變化（各持有者；外國合計比單一持有者大一個數量級，只在表裡） */
function cesTicFig(X, nums) {
  const hs = (X.holders || []).filter((x) => [3, 6, 12].some((k) => fin(x[`c${k}`])));
  if (!hs.length) return null;
  const series = [3, 6, 12].map((k, j) => ({ name: `${k} 個月後`, color: vzOrd(j, 3) }));
  const fig = vzFig("cs-tic", { nums, numsLabel: "看數字（含外國合計）",
    read: `每一列是一個持有者，三條分別是從 ${X.base_month} 起算 3、6、12 個月後持有量的變化（十億美元，往右＝增加、往左＝減少）；顏色越濃＝越久之後。外國合計比單一持有者大很多，只放在下面的表。`,
    legend: vzLegend(series.map((s) => ({ name: s.name, color: s.color, kind: "bar" }))) });
  const f = (v) => (fin(v) ? fmtSigned(v, 1) : "—");
  const rows = hs.map((x) => ({
    label: x.name, sub: `${X.base_month} 持有 ${fmtNum(x.base, 1)}`,
    cells: [3, 6, 12].map((k) => (fin(x[`c${k}`]) ? { v: x[`c${k}`], text: f(x[`c${k}`]) } : null)),
    tip: () => cesTip(x.name, `${X.base_month} 持有 <b class="mono">${fmtNum(x.base, 1)}</b>`, ...[3, 6, 12].map((k) => `${k} 個月後 <b class="mono">${f(x[`c${k}`])}</b>`)),
  }));
  mount(fig.host, () => vzGrouped(fig.host, { series, rows, fmt: f, label: "外國持有美國公債：事件後各持有者的變化" }));
  const all = hs.flatMap((x) => [3, 6, 12].filter((k) => fin(x[`c${k}`])).map((k) => ({ n: x.name, k, v: x[`c${k}`] })));
  const mx = all.reduce((p, q) => (q.v > p.v ? q : p)), mn = all.reduce((p, q) => (q.v < p.v ? q : p));
  fig.setSeen(`${hs.length} 個持有者裡，增加最多的是 ${mx.n}（${mx.k} 個月後 ${f(mx.v)}），減少最多的是 ${mn.n}（${mn.k} 個月後 ${f(mn.v)}）。持有量變化含價格變動，不等於淨買賣。`);
  return fig;
}

/* 前 10 大危機段（2026-11-17，gfd/casestudy.py crisis_segments）：跌幅窗重疊的事件合併成一段、依 S&P 500 最大跌幅排；點一列打開段內主要事件的研究表 */
function cesTop10(S, sel, onPick) {
  const T = S.top10;
  if (!T || !T.segments || !T.segments.length) return null;
  const c = card({ title: `前 ${T.segments.length} 大危機段（${S.since} 年以後）`,
    sub: `同一場行情裡的事件併成一段（共 ${T.n_segments} 段），從段前高點量到段內最低點。點一列打開段內主要事件的研究表。` });
  c.el.classList.add("ces-top10");
  const ext = (x) => (x.ext || []).length
    ? x.ext.map((e) => h("span", { class: "ces-tx" }, cesBn(e.usd_bn), h("span", { class: "sub" }, cesKind(S, e.kind) + (e.source_quality === "secondary" ? "・二手" : ""))))
    : h("span", { class: "muted" }, "—");
  const topTbl = h("div", { class: "tbl-wrap" }, h("table", { class: "data ces-tbl ces-top" },
      h("thead", {}, h("tr", {}, h("th", { class: "n" }, "名次"), h("th", {}, "危機段"), h("th", { class: "n" }, "S&P 500 最大跌幅"),
        h("th", { class: "n" }, "恢復到前高"), h("th", { class: "n" }, "VIX 高點"), h("th", {}, "外部數字（種類）"))),
      h("tbody", {}, T.segments.map((x) => h("tr", { class: x.events.some((e) => e.id === sel) ? "sel" : null },
        h("td", { class: "n" }, String(x.rank)),
        h("td", {}, h("button", { class: "ces-pick", type: "button", "aria-pressed": String(x.main === sel), onclick: () => onPick(x.main) }, x.name),
          h("span", { class: "sub" }, `${x.peak_date} → ${x.trough_date}`),
          h("span", { class: "sub" }, `段內：${x.events.filter((e) => !e.rebound).map((e) => e.name).join("、")}`),
          x.events.some((e) => e.rebound) ? h("span", { class: "sub" }, `反彈途中：${x.events.filter((e) => e.rebound).map((e) => e.name).join("、")}`) : null),
        h("td", { class: "n" }, h("span", { class: "down" }, `−${fmtNum(x.dd, 1)}%`), h("span", { class: "sub" }, `跌 ${x.fall_days} 個交易日`)),
        h("td", { class: "n" }, fin(x.recovery_days) ? `${x.recovery_days} 個交易日` : "尚未恢復", x.recovered ? h("span", { class: "sub" }, x.recovered) : null),
        h("td", { class: "n" }, fin(x.vix_max) ? fmtNum(x.vix_max, 1) : "—"),
        h("td", {}, ext(x)))))));
  // S4：先給排序橫條（可點選），原表在「看數字」；怎麼合併的說明與備註照舊
  c.body.append(h("p", { class: "ces-extnote ces-top-note", role: "note" }, T.note),
    cesTopFig(T, sel, onPick, topTbl).el,
    h("details", { class: "hg-why" }, h("summary", {}, "怎麼合併、怎麼算"), h("ul", { class: "hg-list" }, (T.rules || []).map((t) => h("li", {}, t)))));
  return c.el;
}

/* 事件清單：預設依 S&P 500 最大跌幅排序，可切換外部估計金額 */
function cesList(S, sel, onPick) {
  const c = card({ title: `事件清單（${S.since} 年以後，${S.events.length} 個）`,
    sub: `點一列打開那個事件的研究表。客觀影響是系統用日收盤算的：事件後 ${S.list_days} 個交易日內 S&P 500 最大跌幅、VIX 最高、美國 10 年殖利率變動。` });
  c.el.classList.add("ces-list");
  let sortBy = window.cesSort || "spx", showAll = !!window.cesAll;
  const chips = h("div", { class: "chips", role: "group", "aria-label": "排序" });
  const wrap = h("div", { class: "tbl-wrap" });
  const more = h("button", { class: "tool", type: "button" });
  const draw = () => {
    chips.replaceChildren(h("span", { class: "lab" }, "排序"), ...[["spx", "S&P 500 最大跌幅"], ["ext", "外部估計金額"], ["date", "日期"]].map(([k, t]) =>
      h("button", { class: "chip", type: "button", "aria-pressed": String(k === sortBy), onclick: () => { sortBy = window.cesSort = k; draw(); } }, t)));
    const rows = S.events.slice();
    if (sortBy === "ext") rows.sort((a, b) => (fin(b.ext_max) ? b.ext_max : -1) - (fin(a.ext_max) ? a.ext_max : -1) || (b.spx_dd || 0) - (a.spx_dd || 0));
    else if (sortBy === "date") rows.sort((a, b) => (a.date < b.date ? 1 : -1));
    else rows.sort((a, b) => (fin(b.spx_dd) ? b.spx_dd : -1) - (fin(a.spx_dd) ? a.spx_dd : -1));
    const LIMIT = 15;
    let shown = showAll ? rows : rows.slice(0, LIMIT);
    if (!showAll && !shown.some((r) => r.id === sel)) shown = shown.concat(rows.filter((r) => r.id === sel));
    wrap.replaceChildren(h("table", { class: "data ces-tbl" },
      h("thead", {}, h("tr", {}, h("th", {}, "事件"), h("th", { class: "n" }, "S&P 500 最大跌幅"), h("th", { class: "n" }, "VIX 最高"),
        h("th", { class: "n" }, "美 10 年"), h("th", { class: "n" }, "外部估計"))),
      h("tbody", {}, shown.map((r) => h("tr", { class: r.id === sel ? "sel" : null },
        h("td", {}, h("button", { class: "ces-pick", type: "button", "aria-pressed": String(r.id === sel), onclick: () => onPick(r.id) }, r.name),
          h("span", { class: "sub" }, `${r.date}｜${r.cat_name}`)),
        h("td", { class: "n" }, fin(r.spx_dd) ? h("span", { class: r.spx_dd >= 10 ? "down" : null }, `${fmtNum(r.spx_dd, 1)}%`) : "—",
          fin(r.spx_dd_day) ? h("span", { class: "sub" }, `第 ${r.spx_dd_day} 天`) : null),
        h("td", { class: "n" }, fin(r.vix_max) ? fmtNum(r.vix_max, 1) : "—", fin(r.vix0) ? h("span", { class: "sub" }, `事件前 ${fmtNum(r.vix0, 1)}`) : null),
        h("td", { class: "n" }, cesU(r.tnx, "bp")),
        h("td", { class: "n" }, fin(r.ext_max) ? `${cesBn(r.ext_max)}` : h("span", { class: "muted" }, "—"),
          fin(r.ext_max) ? h("span", { class: "sub" }, `${cesKind(S, r.ext_kind)}`) : null))))));
    more.textContent = showAll ? "只看前 15 個" : `顯示全部 ${rows.length} 個`;
    more.hidden = rows.length <= LIMIT;
  };
  more.addEventListener("click", () => { showAll = window.cesAll = !showAll; draw(); });
  draw();
  c.body.append(h("p", { class: "ces-extnote" }, S.ext_note || "外部金額的統計期間與口徑不一（單日、數天、整場危機都有），只能當參考；排序以系統自己算的跌幅為準。"),
    chips, wrap, more,
    h("p", { class: "note" }, (S.impacts_present ? "外部估計＝研究整理挑出的「代表損失規模」那一筆（沒有代表數字的排最後）；點開事件看每個數字是什麼、哪一種、來源。"
      : "外部影響金額尚未整理。") + "資料庫沒有 MSCI 全球指數，所以沒有 MSCI 全球的跌幅。最大跌幅＝從事件前最後一個收盤算起，60 個交易日內最低的收盤跌了多少。"));
  return c.el;
}

function cesBackground(T, S) {
  const c = card({ title: `背景：${T.name}`, sub: `${T.date}${T.approx ? "（概略日）" : ""}｜${T.cat_name}${T.note ? "｜" + T.note : ""}` });
  const I = T.impact || {};
  c.body.append(h("div", { class: "ces-kpis" },
    [["S&P 500 最大跌幅", fin(I.spx_dd) ? `${fmtNum(I.spx_dd, 1)}%` : "—", fin(I.spx_dd_day) ? `事件後第 ${I.spx_dd_day} 個交易日` : ""],
      ["VIX 最高", fin(I.vix_max) ? fmtNum(I.vix_max, 1) : "—", fin(I.vix0) ? `事件前 ${fmtNum(I.vix0, 1)}` : ""],
      ["美國 10 年殖利率", cesU(I.tnx, "bp"), "60 個交易日變動"]].map(([k, v, s]) =>
      h("div", { class: "ces-kpi" }, h("div", { class: "ces-k" }, k), h("div", { class: "ces-v" }, v), h("div", { class: "ces-s" }, s)))));
  const X = T.background && T.background.external;
  if (X && X.impacts && X.impacts.length) {
    const link = (u) => (u && /^https?:\/\//.test(u) ? h("a", { href: u, target: "_blank", rel: "noopener noreferrer" }, "來源") : null);
    const HD = X.headline;
    c.body.append(h("h4", { class: "ces-h" }, "外部影響金額（研究整理，附來源）"),
      h("p", { class: "ces-extnote" }, S.ext_note || ""),
      HD && fin(HD.usd_bn)
        ? h("div", { class: "ces-head" }, h("div", { class: "ces-k" }, "代表數字（清單排序用）"),
          h("div", { class: "ces-v" }, `${cesBn(HD.usd_bn)}`, h("span", { class: "pill pill-neutral" }, cesKind(S, HD.kind))),
          h("p", {}, HD.what || ""), h("span", { class: "sub" }, HD.source || "", " ", link(HD.url)))
        : h("p", { class: "ces-none" }, "沒有代表損失規模的數字（下面的數字性質不同，不拿來排序）。"),
      h("ul", { class: "ces-ext" }, X.impacts.map((i) => h("li", {},
        h("span", { class: "pill pill-neutral" }, cesKind(S, i.kind)), " ",
        h("b", {}, fin(i.usd_bn) ? `${cesBn(i.usd_bn)}` : "沒有可靠數字"),
        i.range_bn && i.range_bn.length === 2 ? ` （範圍 ${cesBn(i.range_bn[0])}～${cesBn(i.range_bn[1])}）` : "",
        h("span", { class: "ces-what" }, i.what || ""),
        h("span", { class: "sub" }, [i.source, i.as_of].filter(Boolean).join("，"), " ", link(i.url),
          i.source_quality === "secondary" ? h("span", { class: "tag" }, "二手") : null)))),
      X.notes ? h("p", { class: "note" }, X.notes) : null,
      h("p", { class: "note" }, "不同性質的數字（市值蒸發、損失、紓困、暴露規模）不能相加，也不能互相比較。"));
  } else {
    c.body.append(h("p", { class: "ces-none" }, "影響金額尚未整理。"));
  }
  return c.el;
}

function cesPre(T, S) {
  const P = T.pre;
  const c = card({ title: "事前：事件前 12 個月", sub: P ? `只用事件日以前的資料：月資料到 ${P.cutoff}；基準率只用結果在事件前已經揭曉的月份（${P.any_month.first}～${P.outcome_until}）。`
    + (P.lag ? `${P.lag.rule}。` : "") : "" });
  if (!P) { c.body.append(h("p", { class: "empty" }, "資料不足。")); return c.el; }
  // 逐月亮燈數：12 格小長條（點開看是哪些）
  const maxN = Math.max(1, ...P.months.map((m) => m.n));
  c.body.append(h("h4", { class: "ces-h" }, "每個月亮著幾個訊號"),
    h("div", { class: "ces-bars", role: "img", "aria-label": "事件前 12 個月每月亮燈數" }, P.months.map((m) =>
      h("div", { class: "ces-bar", title: `${m.m}：${m.n} 個` }, h("span", { class: "ces-bn" }, String(m.n)),
        h("i", { style: `height:${Math.round(4 + 56 * m.n / maxN)}px` }), h("span", { class: "ces-bm" }, m.m.slice(2).replace("-", "/"))))),
    h("details", { class: "hg-why" }, h("summary", {}, "逐月是哪些訊號"),
      h("ul", { class: "hg-list" }, P.months.map((m) => h("li", {}, h("b", {}, `${m.m}（${m.n}）`), " ",
        m.on.map((id) => (P.signals.find((s) => s.id === id) || { plain: id }).plain + (m.new.includes(id) ? "★" : "")).join("、") || "—"))),
      h("p", { class: "note" }, "★＝那個月新亮起。")));
  // 訊號與基準率
  const A0 = P.any_month;
  const row = (s) => h("tr", {},
    h("td", {}, s.plain, h("span", { class: "sub" }, s.label + (s.small ? "｜樣本少" : ""))),
    h("td", { class: "n" }, s.last ? h("span", { class: "pill pill-warn" }, "亮") : h("span", { class: "muted" }, `${s.n_pre} 個月`)),
    h("td", { class: "n" }, `${s.base.episodes} 次`, h("span", { class: "sub" }, `${s.base.months_on} 個月`)),
    h("td", { class: "n" }, h("b", {}, cesPct(s.base.drop_m)), h("span", { class: "sub" }, `以次計 ${s.base.drop_e_k}/${s.base.episodes}`)),
    h("td", { class: "n" }, cesPct(s.base.drop_all)),
    h("td", { class: "n" }, `${s.base.quiet} 次`));
  const head = h("thead", {}, h("tr", {}, h("th", {}, "訊號"), h("th", { class: "n" }, "事件前一個月"), h("th", { class: "n" }, "以前亮過"),
    h("th", { class: "n" }, "亮後 12 個月大跌"), h("th", { class: "n" }, "平常任一個月"), h("th", { class: "n" }, "沒出事")));
  const lit = P.signals.filter((s) => s.last), rest = P.signals.filter((s) => !s.last);
  c.body.append(h("h4", { class: "ces-h" }, `事件前一個月亮著的訊號（${lit.length} 個）＋它們以前亮過幾次、之後有沒有出事`),
    h("p", { class: "ces-base" }, `平常任一個月起算，12 個月內 S&P 500 跌 ≥ ${S.drop_thr}% 的比例是 `, h("b", {}, cesPct(A0.drop_all)),
      `（${A0.first}～${A0.last}，${A0.months_all} 個月）。訊號亮後的比例要明顯高於這個才有參考價值；「沒出事」＝亮起後 12 個月內既沒大跌、也沒有同類事件的次數。`),
    lit.length ? cesPreFig(P, S, lit, h("div", { class: "tbl-wrap" }, h("table", { class: "data ces-tbl" }, head, h("tbody", {}, lit.map(row))))).el
      : h("p", { class: "empty" }, "事件前一個月沒有訊號亮著。"),
    rest.length ? h("details", { class: "hg-why" }, h("summary", {}, `事件前 12 個月亮過、但事件前一個月沒亮的 ${rest.length} 個`),
      h("div", { class: "tbl-wrap" }, h("table", { class: "data ces-tbl" }, head.cloneNode(true), h("tbody", {}, rest.map(row))))) : null);
  // 關鍵序列
  const cols = P.keys[0] ? P.keys[0].points.map((p) => (p.k ? `${p.k} 個月前` : "前一天")) : [];
  c.body.append(h("h4", { class: "ces-h" }, "關鍵數字：值（過去 10 年百分位）"),
    h("div", { class: "tbl-wrap" }, h("table", { class: "data ces-tbl" },
      h("thead", {}, h("tr", {}, h("th", {}, "數字"), ...cols.map((t) => h("th", { class: "n" }, t)))),
      h("tbody", {}, P.keys.map((k) => h("tr", {},
        h("td", {}, k.name, k.unit ? h("span", { class: "sub" }, k.unit) : null),
        ...k.points.map((p) => h("td", { class: "n" }, fin(p.v) ? fmtNum(p.v, 2) : "—", fin(p.pct) ? h("span", { class: "sub" }, `第 ${fmtNum(p.pct, 0)} 百分位`) : null))))))),
    h("p", { class: "note" }, "百分位＝過去 10 年裡有百分之幾的日子（月、年）比這個值低或一樣。"
      + P.keys.filter((k) => k.note).map((k) => `${k.name}：${k.note}。`).join("")));
  return c.el;
}

function cesDuring(T) {
  const D = T.during;
  const c = card({ title: `事件中：前後 ${D.days} 個交易日`, sub: "以事件日前最後一個收盤為 0。和平常的差＝事件後 10 天減掉這個資產平常 10 天的中位數；幾倍平常波動＝用事件前 60 天的日波動換算。" });
  const pick = ["^GSPC", "XLF", "GC=F", "HYG"].map((id) => D.assets.find((a) => a.id === id)).filter(Boolean);
  if (pick.length) {
    const host = h("div", { class: "chart ces-chart" });
    c.body.append(host);
    mount(host, () => lineChart(host, {
      xs: Array.from({ length: 2 * D.days + 1 }, (_, i) => i - D.days),
      labels: Array.from({ length: 2 * D.days + 1 }, (_, i) => (i === D.days ? "基準日（事件前最後一個收盤）" : `${i - D.days > 0 ? "後" : "前"} ${Math.abs(i - D.days)} 個交易日`)),
      series: pick.map((a, i) => ({ key: a.id, name: a.name, color: `var(--s${i + 1})`, values: a.path, fmt: (v) => cesU(v, a.unit) })),
      start: 0, height: 220, refs: [{ y: 0 }], label: "相對基準日的漲跌（%）", direct: true,
    }));
  }
  const duringTbl = h("div", { class: "tbl-wrap" }, h("table", { class: "data ces-tbl" },
    h("thead", {}, h("tr", {}, h("th", {}, "資產"), h("th", { class: "n" }, "事件前 10 天"), h("th", { class: "n" }, "事件後 10 天"),
      h("th", { class: "n" }, "和平常的差"), h("th", { class: "n" }, "幾倍平常波動"), h("th", { class: "n" }, "前後 21 天最大跌幅"))),
    h("tbody", {}, D.assets.map((a) => h("tr", {},
      h("td", {}, a.name, a.proxy ? h("span", { class: "sub" }, `代理：${a.proxy}`) : null),
      h("td", { class: "n" }, h("span", { class: dirClass(a.pre10) }, cesU(a.pre10, a.unit))),
      h("td", { class: "n" }, h("span", { class: dirClass(a.post10) }, cesU(a.post10, a.unit))),
      h("td", { class: "n" }, cesU(a.excess10, a.unit), h("span", { class: "sub" }, `平常 ${cesU(a.base10, a.unit)}`)),
      h("td", { class: "n" }, fin(a.z10) ? fmtSigned(a.z10, 1) : "—"),
      h("td", { class: "n" }, a.unit === "%" ? (fin(a.dd) ? `${fmtNum(a.dd, 1)}%` : "—")
        : h("span", {}, fin(a.range) ? `${fmtNum(a.range, a.unit === "bp" ? 0 : 1)}${a.unit === "bp" ? "bp" : " 點"}` : "—", h("span", { class: "sub" }, "最高 − 最低"))))))));
  // S4：折線圖下面加「事件前 → 事件後 10 天」的啞鈴圖，原表在「看數字」
  const dfig = cesDuringFig(D, duringTbl);
  c.body.append(dfig ? dfig.el : duringTbl,
    h("p", { class: "note" }, "價格是簡單報酬 %（「事件衝擊」用對數報酬，大跌時那邊的數字比這裡大）；殖利率 bp、VIX 點。"));
  return c.el;
}

function cesPost(T) {
  const P = T.post;
  const c = card({ title: "事件後：之後幾個月", sub: "每格上面是漲跌，下面是減掉這個資產平常同樣長度的中位數（超額）。從事件日前最後一個收盤起算。" });
  const postTbl = h("div", { class: "tbl-wrap" }, h("table", { class: "data ces-tbl" },
    h("thead", {}, h("tr", {}, h("th", {}, "資產"), ...P.windows.map((w) => h("th", { class: "n" }, CES_W[w] || `${w} 天`)))),
    h("tbody", {}, P.assets.map((a) => h("tr", {}, h("td", {}, a.name, a.proxy ? h("span", { class: "sub" }, `代理：${a.proxy}`) : null),
      ...P.windows.map((w) => h("td", { class: "n" }, h("span", { class: dirClass(a[`w${w}`]) }, cesU(a[`w${w}`], a.unit)),
        fin(a[`x${w}`]) ? h("span", { class: "sub" }, `超額 ${cesU(a[`x${w}`], a.unit)}`) : null)))))));
  // S4：先給「選一段時間、各資產漲跌」的橫條，原表（每格附超額）在「看數字」
  c.body.append(cesPostFig(P, postTbl).el);
  if (P.flow && P.flow.length) {
    const items = (xs) => xs.flatMap((x, i) => [i ? "、" : "", ...cesFname(x), ` ${cesU(x.v, "%")}`]);   // 2026-11-28：原本 map 出巢狀陣列，h() 只攤平一層，畫面上出現「[object HTMLSpanElement]」
    c.body.append(h("h4", { class: "ces-h" }, "錢往哪裡跑：漲最多與跌最多（依漲跌排名，不是資金流向）"),
      h("div", { class: "ces-flow" }, P.flow.map((f) => h("div", { class: "ces-fbox" }, h("div", { class: "ces-k" }, `${f.label}（${f.n} 個價格類標的）`),
        h("div", {}, h("span", { class: "muted" }, "漲最多 "), items(f.up)),
        h("div", {}, h("span", { class: "muted" }, "跌最多 "), items(f.down))))));
  }
  if (P.fixes && P.fixes.length) {
    c.body.append(h("p", { class: "note" }, "日資料壞值已修正（改用前一個有效收盤）：" + P.fixes.map((x) => `${x.name} ${x.date} ${x.was} → ${x.now}（${x.why}）`).join("；") + "。"));
  }
  const X = P.tic;
  if (X) {
    const rows = (X.total ? [X.total] : []).concat(X.holders || []);
    const ticTbl = h("div", { class: "tbl-wrap" }, h("table", { class: "data ces-tbl" },
      h("thead", {}, h("tr", {}, h("th", {}, "持有者"), h("th", { class: "n" }, `${X.base_month} 持有`), ...[3, 6, 12].map((k) => h("th", { class: "n" }, `${k} 個月後變化`)))),
      h("tbody", {}, rows.map((x) => h("tr", {}, h("td", {}, x.name), h("td", { class: "n" }, fmtNum(x.base, 1)),
        ...[3, 6, 12].map((k) => h("td", { class: "n" }, h("span", { class: dirClass(x[`c${k}`]) }, fin(x[`c${k}`]) ? fmtSigned(x[`c${k}`], 1) : "—"))))))));
    const tfig = cesTicFig(X, ticTbl);   // S4：各持有者 3／6／12 個月後變化的分組橫條，原表（含外國合計）在「看數字」
    c.body.append(h("h4", { class: "ces-h" }, `跨境資金：外國持有美國公債（十億美元，從 ${X.base_month} 起算）`),
      tfig ? tfig.el : ticTbl,
      h("p", { class: "note" }, X.note));
  }
  return c.el;
}

function cesFindings(T) {
  const c = card({ title: "資料顯示／可以拿去驗證的假說", sub: "左邊只有量到的事實，不寫推論；右邊是程式依規則產生的假說，給團隊下週驗。" });
  c.body.append(h("div", { class: "ces-two" },
    h("div", {}, h("h4", { class: "ces-h" }, "資料顯示"), h("ul", { class: "ces-facts" }, (T.facts || []).map((x) => h("li", {}, x)))),
    h("div", {}, h("h4", { class: "ces-h" }, "可以拿去驗證的假說"),
      (T.hypotheses || []).length ? h("ol", { class: "ces-hyp" }, T.hypotheses.map((x) => h("li", {}, x.text,
        x.small ? h("span", { class: "pill pill-meh" }, "樣本少") : null,
        x.check ? h("span", { class: "sub" }, `怎麼驗：${x.check}`) : null))) : h("p", { class: "empty" }, "沒有足夠的資料產生假說。"),
      T.full_base_note ? h("p", { class: "note" }, T.full_base_note) : null)));
  return c.el;
}

TABS.casestudy = lazyTab("casestudy", (root) => {
  const S = GFD.casestudy;
  root.replaceChildren(tabHead("事件研究：一次看一個重大事件",
    "事件清單用日收盤算客觀影響；研究表分四段：背景、事前（只用事件日以前的資料）、事件中（前後 10 個交易日）、事件後（10 天到 12 個月、錢往哪裡跑、跨境資金）。"
    + "事前訊號＝沙盤推演同一套 39 個觸發訊號的逐月狀態；基準率只用事件前已經揭曉的結果。全部是歷史描述，不是預測、不是投資建議。",
    false, null, "2005 年以後的重大事件，每個一張研究表：事前看到什麼、事件中怎麼走、之後錢往哪裡跑。"));
  root.append(h("p", { class: "ces-warn", role: "note" }, (S && S.disclaimer) || "只看出事的案例一定找得到徵兆，所以每個訊號都附上它在沒出事時亮過幾次。"));
  if (!S || !S.events || !S.events.length) {
    root.append(h("p", { class: "empty" }, "事件研究還沒有資料（執行 python3 gfd.py analyze 會產生）。"));
    return;
  }
  let sel = window.cesSel && (S.tables[window.cesSel] || (S.table_src || {})[window.cesSel]) ? window.cesSel : S.default;
  const grid = h("div", { class: "grid" });
  const body = h("div", { class: "grid ces-body" });
  const drawTable = (scroll) => {
    const T = S.tables[sel];
    const src = (S.table_src || {})[sel];
    if (!T && src) {
      // 公開版：其他事件的研究表各自一個檔，點到才下載（build.py）
      const want = sel;
      body.replaceChildren(loadingNote("載入研究表中…"));
      fetch(src).then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); }).then((v) => {
        S.tables[want] = v;
        if (sel === want) drawTable(scroll);
      }, (err) => { if (sel === want) body.replaceChildren(loadFailed(err, () => drawTable(scroll))); });
      return;
    }
    if (!T) { body.replaceChildren(h("p", { class: "empty" }, "這個事件沒有研究表。")); return; }
    const parts = [];
    for (const fn of [cesBackground, cesPre, cesDuring, cesPost, cesFindings]) {
      try { parts.push(fn(T, S)); } catch (err) {
        parts.push(h("p", { class: "empty span-12" }, `這一段繪製失敗：${err.message}`));
        console.error(err);
      }
    }
    body.replaceChildren(...parts, ...cesExtras("event", { event: T, site: S }));
    if (scroll) jumpTo(body.firstChild, false);
  };
  const pick = (id) => {
    sel = window.cesSel = id;
    grid.replaceChildren(...[cesTop10(S, sel, pick), cesList(S, sel, pick)].filter(Boolean), ...cesExtras("page", { site: S }));
    drawTable(true);
    addToc(root);
  };
  grid.replaceChildren(...[cesTop10(S, sel, pick), cesList(S, sel, pick)].filter(Boolean), ...cesExtras("page", { site: S }));
  drawTable(false);
  root.append(grid, body,
    h("details", { class: "hg-why ces-notes" }, h("summary", {}, "怎麼算的、限制"), h("ul", { class: "hg-list" }, (S.notes || []).map((x) => h("li", {}, x)))));
});
