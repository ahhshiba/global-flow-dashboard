/* 分頁：時事（2026-11-09，gfd/news_events.py）
   每天早上讀前一天的鉅亨新聞 → 歸納影響市場的時事 → 從歷史事件庫找可重算的先例與當時的資金反應 → 受影響資產 21 個交易日的漲／持平／跌與機率。
   資料＝GFD.news_events（build.py 的延後載入鍵 news_events；公開版 docs/data/news_events.json）。只有新聞標題、連結與數字，沒有新聞摘要。
   版面：限制說明（常駐）→ 今天的事件卡（發生什麼 → 先例表 → 資金流向判斷 → 一致度與可信度）→ 過去的時事（全部日子，點開才載入
   GFD.news_history＝延後載入鍵 news_history）→ 已結算成績（即時／回補分開）→ 下載。2026-11-11 起有「回補」的日子（事後用當時的新聞重做）。 */

const NE_CLS = { "漲": "pill-up", "跌": "pill-down", "持平": "fc-flat", "無訊號": "pill-bad" };
const NE_ARROW = { "漲": "▲ 漲", "跌": "▼ 跌", "持平": "— 持平", "無訊號": "無訊號" };
const nePill = (j, extra) => h("span", { class: `pill ${NE_CLS[j] || "pill-bad"}` }, NE_ARROW[j] || j || "—", extra ? ` ${extra}` : null);
const nePct = (v) => (fin(v) ? `${v.toFixed(0)}%` : "—");
const neProbs = (u, f, d) => (fin(u) ? `${u.toFixed(0)}／${f.toFixed(0)}／${d.toFixed(0)}` : "—");

const neOffReason = (st) => String(st || "").replace(/^不可用[:：]?\s*/, "") || "沒有原因";
function neNotes(N) {
  return h("div", { class: "ne-notes", role: "note" },
    h("b", {}, "先看這裡："), h("ul", {}, (N.notes || []).map((t) => h("li", {}, t))));
}

function nePrecTable(ev) {
  const sids = (ev.judgments || []).map((j) => [j.sid, j.name]);
  if (!sids.length && ev.prec.length) {
    const s = new Set();
    for (const p of ev.prec) for (const k of Object.keys(p.react || {})) s.add(k);
    for (const k of s) sids.push([k, k]);
  }
  const head = h("tr", {}, h("th", {}, "先例"), h("th", { class: "n" }, "相似度"),
    sids.map(([, name]) => h("th", { class: "n" }, name, h("span", { class: "sub" }, "21 日超額"))));
  const rows = ev.prec.map((p) => h("tr", {},
    h("td", {}, p.name, h("span", { class: "sub" }, `${p.date}・${p.cat_name}・命中 ${p.hits} 個關鍵詞`)),
    h("td", { class: "n" }, p.score.toFixed(2)),
    sids.map(([sid]) => {
      const r = (p.react || {})[sid];
      if (!r) return h("td", { class: "n muted" }, "—");
      return h("td", { class: "n", title: `10／21／42 日：${fmtSigned(r.w10, 1, "%")}／${fmtSigned(r.w21, 1, "%")}／${fmtSigned(r.w42, 1, "%")}；超額＝減該標的平常的同期間變動` },
        h("span", { class: dirClass(r.exc21) }, fmtSigned(r.exc21, 1, "%")),
        h("span", { class: "sub" }, `${fmtSigned(r.w10, 1)}／${fmtSigned(r.w21, 1)}／${fmtSigned(r.w42, 1)}`));
    })));
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data ne-prec" }, h("thead", {}, head), h("tbody", {}, rows)));
}

function neJudgTable(ev) {
  const head = h("tr", {}, h("th", {}, "資產"), h("th", {}, "AI 判斷", h("span", { class: "sub" }, "P漲／持平／跌")),
    h("th", {}, "只用先例", h("span", { class: "sub" }, "先例 漲／持平／跌 次數")), h("th", {}, "氣候基準", h("span", { class: "sub" }, "平常的分類頻率")),
    h("th", {}, "原因"), h("th", {}, "到期"));
  const rows = ev.judgments.map((j) => h("tr", {},
    h("td", {}, j.name, h("span", { class: "sub" }, `平常 ${fmtSigned(j.center, 2, "%")}・持平帶 ±${fin(j.band) ? j.band.toFixed(2) : "—"}%・起始 ${j.start_date}`)),
    h("td", {}, nePill(j.j_ai), h("span", { class: "sub" }, neProbs(j.pu_ai, j.pf_ai, j.pd_ai))),
    h("td", {}, nePill(j.j_prec), h("span", { class: "sub" }, `${j.prec_up}／${j.prec_flat}／${j.prec_down}（${j.n_prec} 個）`)),
    h("td", {}, nePill(j.j_clim), h("span", { class: "sub" }, neProbs(j.pc_up, j.pc_flat, j.pc_down))),
    h("td", { class: "ne-why" },
      h("div", {}, h("span", { class: "tag ne-src" }, "來自先例"), j.from_precedent || "（沒有）"),
      h("div", {}, h("span", { class: "tag ne-src ai" }, "AI 推論"), j.ai_inference || "（沒有）")),
    h("td", {}, j.status === "已結算"
      ? [h("span", { class: dirClass(j.excess) }, `${fmtSigned(j.actual, 2, "%")}`), h("span", { class: "sub" }, `${j.settled}・實際 ${j.act_cls}・AI ${j.ok_ai}、先例 ${j.ok_prec}、氣候 ${j.ok_clim}`)]
      : h("span", { class: "muted" }, `未到期（${j.h} 個交易日）`))));
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data ne-judg" }, h("thead", {}, head), h("tbody", {}, rows)));
}

function neConsistency(ev, N) {
  const J = ev.judgments || [];
  const both = J.filter((j) => j.same_dir === "同向" || j.same_dir === "不同向");
  const same = both.filter((j) => j.same_dir === "同向").length;
  const agree = J.filter((j) => fin(j.prec_agree_pct)).map((j) => `${j.name} ${j.prec_agree_dir === "—" ? "漲跌各半" : j.prec_agree_dir} ${nePct(j.prec_agree_pct)}`);
  const tiles = [
    ["先例數", ev.has_prec ? `${ev.prec.length} 個` : `不足 ${N.min_prec} 個`, `相似度 ≥ ${N.min_similarity}，最多 ${N.prec_k} 個`],
    ["先例一致比例", agree.length ? agree.join("；") : "—", "先例裡同方向（漲或跌）的比例"],
    ["AI 與先例", both.length ? `${same}／${both.length} 同向` : "—", "兩者都有判斷的資產"],
  ];
  return h("div", { class: "ne-cons" }, tiles.map(([k, v, s]) => h("div", { class: "ne-tile" }, h("div", { class: "lab" }, k), h("div", { class: "v" }, v), h("div", { class: "sub" }, s))));
}

const neBfPill = () => h("span", { class: "pill pill-neutral ne-bf", title: "事後用當時的新聞重做" }, "回補");

/* ── S4（2026-11-28）：時事分頁的圖。只畫事件卡與成績表裡已有的數字，數字位數沿用本檔的 neProbs／nePct／toFixed；原表退到圖下面的「看數字」 ── */
const NE_SIDE = { "跌": "var(--down)", "持平": "var(--ink-2)", "漲": "var(--up)" };
const neCount = (J, key) => {
  const c = {};
  for (const j of J) c[j[key]] = (c[j[key]] || 0) + 1;
  return ["漲", "持平", "跌", "無訊號"].filter((k) => c[k]).map((k) => `${k} ${c[k]} 項`).join("、") || "—";
};
const neTip = (title, ...rows) => `<div class="tip-h">${esc(title)}</div>` + rows.join("");

/* 資金流向判斷：每個資產三條橫條（AI 判斷、只用先例、氣候基準），各自分成 跌／持平／漲 三段 */
function neJudgFig(ev, N, nums) {
  const J = ev.judgments;
  const SEG = [["跌", "var(--down)", "var(--vz-on-down)"], ["持平", "var(--vz-flat)", "var(--vz-on-flat)"], ["漲", "var(--up)", "var(--vz-on-up)"]];
  const fig = vzFig("ne-judg", { nums, numsLabel: "看數字與原因",
    read: `每個資產有三條橫條，是三種看法對「之後 ${N.horizon} 個交易日」的分類：AI 判斷與氣候基準（平常的分類頻率）各自合計 100%，只用先例那條按先例個數切；左綠＝跌、中灰＝持平、右紅＝漲（台灣慣例）。`
      + "AI 那條和氣候基準越像，代表 AI 沒有比平常更有想法。",
    legend: vzLegend(SEG.map(([k, c]) => ({ name: k, color: c, kind: "bar" }))) });
  const f0 = (v) => `${v.toFixed(0)}%`;
  const rows = J.map((j) => {
    const ai = [j.pd_ai, j.pf_ai, j.pu_ai], cl = [j.pc_down, j.pc_flat, j.pc_up], pr = [j.prec_down, j.prec_flat, j.prec_up];
    const segs = (vals, lane, total, fmt) => {
      let acc = 0;
      return vals.map((v, i) => {
        if (!fin(v) || !(total > 0) || !(v > 0)) return null;
        const w = (v / total) * 100, it = { t: "seg", from: acc, to: acc + w, fill: SEG[i][1], textFill: SEG[i][2], text: fmt(v), lane };
        acc += w;
        return it;
      }).filter(Boolean);
    };
    return {
      label: j.name,
      vals: [{ text: "AI 判斷" }, { text: "只用先例", sub: j.n_prec ? `${j.n_prec} 個` : "" }, { text: "氣候基準" }],
      items: [...segs(ai, 0, 100, f0), ...(j.n_prec > 0 ? segs(pr, 1, j.n_prec, (v) => String(v)) : [{ t: "text", x: 0, text: "沒有先例", lane: 1 }]), ...segs(cl, 2, 100, f0)],
      tip: () => neTip(j.name, tipRow("var(--s1)", "AI 判斷", `跌 ${f0(j.pd_ai)}／持平 ${f0(j.pf_ai)}／漲 ${f0(j.pu_ai)}　<span class="muted">→ ${esc(j.j_ai)}</span>`),
        tipRow("var(--s2)", "只用先例", j.n_prec ? `跌 ${j.prec_down}／持平 ${j.prec_flat}／漲 ${j.prec_up}（${j.n_prec} 個）　<span class="muted">→ ${esc(j.j_prec)}</span>` : "沒有先例"),
        tipRow("var(--ink-2)", "氣候基準", `跌 ${f0(j.pc_down)}／持平 ${f0(j.pc_flat)}／漲 ${f0(j.pc_up)}　<span class="muted">→ ${esc(j.j_clim)}</span>`)),
    };
  });
  mount(fig.host, () => vzRowsChart(fig.host, { rows, lanes: 3, laneH: 17, domain: [0, 100], ticks: [0, 25, 50, 75, 100], tickFmt: (v) => `${v}%`, label: "AI 判斷、只用先例、氣候基準的跌／持平／漲分配", rowPad: 14 }));
  fig.setSeen(`${J.length} 個資產各自的分類（AI 判斷與只用先例用站上的門檻規則：漲或跌的機率要過門檻才判漲或跌，否則算持平，所以不一定是機率最高的那一類；氣候基準是最常見的那一類），AI 判斷：${neCount(J, "j_ai")}；只用先例：${neCount(J, "j_prec")}；氣候基準：${neCount(J, "j_clim")}。`);
  return fig;
}

/* 先例與當時的反應：每個資產一列，每個先例一個點（21 日超額），灰帶＝這次判斷用的持平帶 */
function nePrecFig(ev, nums) {
  const J = ev.judgments || [];
  const sids = J.length ? J.map((j) => [j.sid, j.name, j]) : (() => { const set = new Set(); for (const p of ev.prec) for (const k of Object.keys(p.react || {})) set.add(k); return [...set].map((k) => [k, k, null]); })();
  const rows = sids.map(([sid, name, j]) => {
    const pts = ev.prec.map((p) => ({ p, r: (p.react || {})[sid] })).filter((x) => x.r && fin(x.r.exc21));
    return { sid, name, j, pts };
  }).filter((r) => r.pts.length);
  if (!rows.length) return null;
  const fig = vzFig("ne-prec", { nums, numsLabel: "看數字（含 10／42 日）",
    read: "每一列是一個資產，每個圓點是一個先例事件之後 21 個交易日、比這個資產平常多漲或多跌的幅度（超額）：點越集中在同一側＝先例越一致；灰帶＝持平帶，點落在灰帶裡就算「持平」。顏色是當時的分類。",
    legend: vzLegend([{ name: "漲", color: "var(--up)", kind: "dot" }, { name: "持平", color: "var(--ink-2)", kind: "dot" }, { name: "跌", color: "var(--down)", kind: "dot" },
      { name: "持平帶", color: "var(--ink-2)", kind: "band" }]) });
  const out = rows.map((r) => ({
    label: r.name,
    vals: [{ text: r.j ? `${r.j.prec_up}漲 ${r.j.prec_flat}平 ${r.j.prec_down}跌` : `${r.pts.length} 個先例` }],
    items: [...(r.j && fin(r.j.band) ? [{ t: "band", lo: -r.j.band, hi: r.j.band, h: 12 }] : []),
      ...r.pts.map((x) => ({ t: "dot", x: x.r.exc21, fill: NE_SIDE[x.r.cls] || "var(--ink-2)", r: 5 }))],
    tip: () => neTip(r.name, ...r.pts.map((x) => tipRow(NE_SIDE[x.r.cls] || "var(--ink-2)", `${x.p.name}（${x.p.date}）`, `${fmtSigned(x.r.exc21, 1, "%")}　<span class="muted">${esc(x.r.cls || "")}・當時持平帶 ±${fin(x.r.band) ? x.r.band.toFixed(2) : "—"}%</span>`))),
  }));
  const m = Math.max(1, ...rows.flatMap((r) => [...r.pts.map((x) => Math.abs(x.r.exc21)), r.j && fin(r.j.band) ? r.j.band : 0]));
  mount(fig.host, () => vzRowsChart(fig.host, { rows: out, domain: [-m * 1.08, m * 1.08], tickFmt: (v) => `${fmtAxis(v)}%`, label: "先例之後 21 個交易日的超額", laneH: 18, rowPad: 10 }));
  const best = J.filter((j) => fin(j.prec_agree_pct)).sort((a, b) => b.prec_agree_pct - a.prec_agree_pct)[0];
  fig.setSeen(`${ev.prec.length} 個先例、${rows.length} 個資產。` + (best ? `先例方向最一致的是 ${best.name}（${best.prec_agree_dir === "—" ? "漲跌各半" : best.prec_agree_dir} ${nePct(best.prec_agree_pct)}）。` : "")
    + "先例只有幾個，點很少，一致不等於這次也會一樣。");
  return fig;
}

/* 已結算成績：命中率與 Brier 的橫條（即時／回補、三種做法）；沒有已結算樣本的列寫「樣本不足」，不畫條 */
function neStatsFig(N, nums) {
  if (!(N.stats || []).some((s) => s.group)) return null;
  const pick = (g, obj) => (N.stats || []).find((s) => s.group === g && s.block === "全部已結算" && s.obj.startsWith(obj));
  const METH = [["AI", "AI 判斷", "var(--s1)"], ["只用先例", "只用先例", "var(--s2)"], ["氣候", "氣候基準", "var(--ink-2)"]];
  const groups = ["即時", "回補"];
  const cells = groups.flatMap((g) => METH.map(([key, name, color]) => ({ g, name, color, s: pick(g, key) })));
  const fig = vzFig("ne-stats", { nums, numsLabel: "看數字",
    read: `把 AI 判斷、只用先例、氣候基準（平常的分類頻率）三種做法擺在一起比：命中率越長越好、Brier 越短越好；Brier 的垂直線＝亂猜（約 0.667）。有效樣本少於 ${N.low_n} 的不要解讀；還沒有已結算樣本的寫「樣本不足」。`,
    legend: vzLegend(METH.map(([, name, color]) => ({ name, color, kind: "bar" }))) });
  const mk = (metric) => cells.map((c) => {
    const ok = c.s && c.s.n_eff && fin(c.s[metric]);
    return { label: `${c.g}・${c.name}`, dim: !ok, vals: [ok ? { text: metric === "hit" ? `${c.s.hit.toFixed(0)}%` : c.s.brier.toFixed(3), sub: `n=${c.s.n_eff}` } : { text: "樣本不足" }],
      items: ok ? [{ t: "bar", from: 0, to: c.s[metric], fill: c.color }] : [],
      tip: () => neTip(`${c.g}・${c.name}`, ok ? `${metric === "hit" ? "命中率" : "Brier"} <b class="mono">${metric === "hit" ? c.s.hit.toFixed(0) + "%" : c.s.brier.toFixed(3)}</b>　<span class="muted">有效樣本 ${c.s.n_eff}</span>` : `沒有已結算的樣本（有效樣本 ${c.s ? c.s.n_eff : 0}）`) };
  });
  const host2 = h("div", { class: "chart vz-chart" });
  fig.host.before(h("h4", { class: "sub-h" }, "命中率（%，越高越好）"));
  fig.host.after(h("h4", { class: "sub-h" }, "Brier 分數（越低越好）"), host2);
  mount(fig.host, () => vzRowsChart(fig.host, { rows: mk("hit"), domain: [0, 100], ticks: [0, 25, 50, 75, 100], tickFmt: (v) => `${v}%`, label: "命中率", topLabels: false }));
  mount(host2, () => vzRowsChart(host2, { rows: mk("brier"), domain: [0, 0.8], ticks: [0, 0.2, 0.4, 0.6, 0.8], tickFmt: (v) => String(v), refs: [{ x: 0.667, label: "亂猜 0.667" }], label: "Brier 分數" }));
  const line = (g) => {
    const ss = METH.map(([key, name]) => [name, pick(g, key)]);
    return ss.every(([, s]) => s && s.n_eff) ? `${g}（有效樣本 ${ss.map(([, s]) => s.n_eff).join("／")}）：命中率 ${ss.map(([n, s]) => `${n} ${s.hit.toFixed(0)}%`).join("、")}；Brier ${ss.map(([, s]) => s.brier.toFixed(3)).join("／")}`
      : `${g}：還沒有已結算的樣本`;
  };
  fig.setSeen(groups.map(line).join("。") + "。亂猜的 Brier 約 0.667。");
  return fig;
}

function neEventCard(ev, N) {
  const c = card({ title: `${ev.n}. ${ev.title}`, span: 12, sub: `${ev.date}・${ev.cat_name}・關鍵詞：${(ev.keywords || []).join("、") || "—"}` });
  c.el.classList.add("ne-event");
  if (ev.backfill) c.tools.append(neBfPill());
  c.tools.append(ev.has_prec ? h("span", { class: "pill pill-ok" }, ev.prec_label) : h("span", { class: "pill pill-warn" }, "沒有可循的先例"));
  c.body.append(
    h("h4", { class: "ne-h" }, "發生什麼"),
    h("p", { class: "ne-what" }, ev.what || "—"),
    h("ul", { class: "ne-news" }, (ev.news || []).map((n) => h("li", {}, h("span", { class: "muted" }, `${n.date} ${n.time}　`),
      n.url ? h("a", { href: n.url, target: "_blank", rel: "noopener" }, n.title) : n.title))),
    h("h4", { class: "ne-h" }, "一致度與可信度"), neConsistency(ev, N));
  c.body.append(h("h4", { class: "ne-h" }, "先例與當時的資金反應"));
  if (ev.prec.length) { const pt = nePrecTable(ev), pf = nePrecFig(ev, pt); c.body.append(pf ? pf.el : pt); }   // S4：先給先例的點圖，原表在「看數字」
  else c.body.append(h("p", { class: "empty" }, "事件庫裡沒有相似度達門檻、又有反應資料的先例。"));
  c.body.append(h("h4", { class: "ne-h" }, `資金流向判斷（${N.horizon} 個交易日）`));
  if (ev.has_prec && ev.judgments.length) { const jt = neJudgTable(ev); c.body.append(neJudgFig(ev, N, jt).el); }   // S4：先給三種看法的機率橫條，原表（含原因）在「看數字與原因」
  else if (!ev.has_prec) {
    const near = (ev.near || []).map((x) => `${x.date} ${x.name}（${x.score.toFixed(2)}${x.has_data ? "" : "，沒有反應資料"}）`).join("；");
    c.body.append(h("p", { class: "ne-noprec" }, `沒有可循的先例（達門檻的先例少於 ${N.min_prec} 個），這件不判方向。` + (near ? `最接近的：${near}。` : "")));
  } else c.body.append(h("p", { class: "empty" }, "AI 沒有給這件事的受影響資產。"));
  return c.el;
}

function neStatsCard(N) {
  const c = card({ title: "已結算成績", span: 12,
    sub: `命中率越高越好；Brier 越低越好（亂猜約 0.667）。有效樣本少於 ${N.low_n} 時勿解讀。` });
  const pick = (g, obj) => (N.stats || []).find((s) => s.group === g && s.block === "全部已結算" && s.obj.startsWith(obj));
  const cell = (s) => h("td", {}, s && s.n_eff ? [h("span", {}, fin(s.hit) ? `${s.hit.toFixed(0)}%` : "—"),
    h("span", { class: "sub" }, `Brier ${fin(s.brier) ? s.brier.toFixed(3) : "—"}`)] : h("span", { class: "muted" }, "—"));
  const groups = (N.stats || []).some((s) => s.group) ? ["即時", "回補"] : [null];
  const rows = groups.map((g) => {
    const ai = g ? pick(g, "AI") : (N.stats || [])[0];
    const n = ai ? ai.n_eff : 0;
    return h("tr", {},
      h("td", {}, g === "回補" ? [neBfPill(), h("span", { class: "sub" }, N.backfill_note || "事後用當時的新聞重做")] : h("b", {}, g || "全部")),
      h("td", { class: "n" }, String(n), n < N.low_n ? h("span", { class: "sub ne-low" }, "樣本不足") : null),
      cell(ai), cell(g ? pick(g, "只用先例") : null), cell(g ? pick(g, "氣候") : null));
  });
  const statTbl = h("div", { class: "tbl-wrap" }, h("table", { class: "data ne-stats" },
    h("thead", {}, h("tr", {}, ["", "有效樣本", "AI 判斷", "只用先例", "氣候基準"].map((t, i) => h("th", { class: i === 1 ? "n" : null }, t)))),
    h("tbody", {}, rows)));
  const sfig = neStatsFig(N, statTbl);   // S4：先給命中率與 Brier 的橫條，原表在「看數字」
  c.body.append(h("p", { class: "muted ne-count" }, `已記帳 ${N.counts.judgments} 列：已結算 ${N.counts.done}、未到期 ${N.counts.pending}。即時與回補分開算。`),
    sfig ? sfig.el : statTbl);
  const base = (p) => p.split("/").pop();
  c.body.append(h("div", { class: "fc-links ne-links" }, GFD.public
    ? (N.csv || []).map((x) => h("a", { class: "tool", href: x.path, download: base(x.path) }, `下載 CSV：${x.kind}`))
    : [h("span", { class: "muted" }, "本機檔案："), ...(N.csv || []).map((x) => h("code", {}, (N.local_dir || "data/news_events/") + base(x.path)))]));
  return c.el;
}

function neDayBody(box, date, N) {
  const draw = () => {
    const evs = (GFD.news_history || {})[date] || [];
    const g = h("div", { class: "grid ne-day-grid" });
    for (const ev of evs) g.append(neEventCard(ev, N));
    box.replaceChildren(evs.length ? g : h("p", { class: "empty" }, "這一天沒有記帳的時事。"));
  };
  if (dataReady("news_history")) return draw();
  box.replaceChildren(loadingNote("載入中…"));
  needData("news_history").then(() => { if (box.isConnected) draw(); },
    (err) => { if (box.isConnected) box.replaceChildren(loadFailed(err, () => neDayBody(box, date, N))); });
}

function neHistoryCard(N) {
  const latest = N.latest ? N.latest.date : null;
  const days = (N.days || []).filter((d) => d.date !== latest);
  const c = card({ title: "過去的時事", span: 12, sub: "點一天看當天的時事與判斷。標「回補」的是事後用當時的新聞重做。" });
  if (!days.length) { c.body.append(h("p", { class: "empty" }, "還沒有更早的紀錄。")); return c.el; }
  c.body.append(h("div", { class: "ne-days" }, days.map((d) => {
    const off = d.status && d.status.startsWith("不可用");
    const box = h("div", { class: "ne-day-body" });
    const det = h("details", { class: "ne-day" },
      h("summary", {},
        h("span", { class: "ne-day-date" }, d.date),
        d.backfill ? neBfPill() : null,
        off ? h("span", { class: "pill pill-warn" }, "不可用") : h("span", { class: "ne-day-n" }, `${d.n_events} 件`),
        d.ai_done ? h("span", { class: "ne-day-n" }, `AI 對 ${d.ai_ok}／${d.ai_done}`) : null,
        h("span", { class: "ne-day-t" }, off ? neOffReason(d.status) : (d.titles || []).join("、") || "沒有影響市場的時事")),
      box);
    if (!off && d.n_events) det.addEventListener("toggle", () => { if (det.open && !box.firstChild) neDayBody(box, d.date, N); });
    return det;
  })));
  return c.el;
}

TABS.news = lazyTab("news", (root) => {
  const N = GFD.news_events;
  root.replaceChildren(tabHead("時事：影響市場的事件有沒有跡可循",
    "每天早上讀前一天的鉅亨新聞，由 AI 歸納成少數幾件影響市場的時事並標上事件分類與關鍵詞；程式再依「分類相同＋關鍵詞命中」重算相似度，"
    + "從歷史事件庫找先例，附先例之後 10／21／42 個交易日的實際反應（事件衝擊的資料）。受影響資產給 21 個交易日的 P漲／P持平／P跌，"
    + "持平帶以各資產平常的 21 日報酬為中心。到期由系統自動對答案，和「只用先例」與「平常的分類頻率」兩個基準比較。", false));
  if (!N) {
    root.append(h("p", { class: "empty" }, "還沒有時事分析的資料（settings/scenario.toml 的 [news_events].enabled 開啟後，每天早上的排程會產生）。"));
    return;
  }
  root.append(neNotes(N));
  const g = h("div", { class: "grid" });
  root.append(g);
  const L = N.latest;
  const sc = card({ title: L ? `${L.date} 的時事分析${L.backfill ? "（回補）" : ""}` : "時事分析", span: 12,
    sub: N.enabled ? `模型 ${N.model}；每天早上一次，同一天不重複呼叫。` : "目前關閉：不再產生新的一天，已記帳的判斷照樣到期對答案。" });
  if (L) {
    const ok = L.status && !L.status.startsWith("不可用");
    sc.body.append(...[h("div", { class: "chips" },
      h("span", { class: `pill ${ok ? "pill-ok" : "pill-warn"}` }, ok ? L.status : "不可用"),
      h("span", { class: "pill pill-neutral" }, `新聞 ${L.news_n ?? 0} 則`),
      h("span", { class: "pill pill-neutral" }, `時事 ${L.n_events ?? 0} 件・判斷 ${L.n_judgments ?? 0} 列`)),
      ok ? null : h("p", { class: "ne-what ne-why-off" }, neOffReason(L.status)),   // 原因放在膠囊外面（膠囊不換行，長原因在手機上會撐出橫捲）
      L.note ? h("p", { class: "ne-what" }, L.note) : null].filter(Boolean));   // append 不會略過 null（會印出字面上的「null」），先濾掉
  } else sc.body.append(h("p", { class: "empty" }, "還沒有任何一天的紀錄。"));
  g.append(sc.el);
  for (const ev of N.events || []) g.append(neEventCard(ev, N));
  g.append(neHistoryCard(N), neStatsCard(N));
});
