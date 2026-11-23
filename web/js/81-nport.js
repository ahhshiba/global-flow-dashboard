/* 註冊基金完整持股（SEC N-PORT，2026-11-23，gfd/nport.py）：「機構檔案」分頁的一段。
   資料＝GFD.nport（build.py 的延後載入鍵 nport；公開版 docs/data/nport.json），畫的時候才載入。
   掛點：window.PROF_EXTRA_SECTIONS（機構檔案分頁，另一個分支做的；這裡先建陣列再 push，順序不拘）。
   版面：限制（常駐，不收合）→ 基金選擇（全部加總／各檔）→ 四大市場 × 多空 季別堆疊圖 → 最新一季表、最大多空、幣別淨曝險 → 點開：債券、基金清單與依據。 */

const NP_MK = [["fx", "外匯"], ["bond", "債券"], ["equity", "股票"], ["commodity", "商品"]];
const NP_COLOR = { fx: "var(--s1)", bond: "var(--s3)", equity: "var(--s2)", commodity: "var(--s4)" };
function npUsd(v) {
  if (!fin(v)) return "—";
  const a = Math.abs(v), s = v < 0 ? "−" : "";
  if (a >= 1e12) return `${s}$${(a / 1e12).toFixed(2)} 兆`;
  if (a >= 1e9) return `${s}$${(a / 1e9).toFixed(a >= 1e11 ? 0 : 1)}B`;
  if (a >= 1e6) return `${s}$${(a / 1e6).toFixed(0)}M`;
  return `${s}$${Math.round(a / 1e3)}K`;
}
const npPct = (v, d = 0) => (fin(v) ? `${(100 * v).toFixed(d)}%` : "—");
const npSigned = (v, d = 0) => (fin(v) ? `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(100 * v).toFixed(d)}%` : "—");

function npLatestNav(I) {
  return I.funds.reduce((s, f) => { const q = (f.quarters || []).filter((x) => !x.error).pop(); return s + (q && fin(q.nav) ? q.nav : 0); }, 0);
}

function npLimits(D, I) {
  const withData = I.funds.filter((f) => (f.quarters || []).length);
  const nav = npLatestNav(I);
  const lead = withData.length
    ? `只是這 ${withData.length} 檔公開基金（最新一季淨資產合計 ${npUsd(nav)}），不是整家機構；名目本金不是風險；季末快照、晚 60 天公開。`
    : `只是這 ${I.funds.length} 檔公開基金，不是整家機構；名目本金不是風險；季末快照、晚 60 天公開。`;
  return h("div", { class: "ne-notes np-limits", role: "note" }, h("b", {}, "先看這裡："), " ", lead,
    h("ul", {}, (D.limits || []).map((t) => h("li", {}, t))));
}

/* 季別堆疊圖：0 以上＝多（四大市場疊起來），0 以下＝空；占淨資產 % */
function npChart(qs, label) {
  const W = 720, H = 260, ml = 48, mr = 10, mt = 12, mb = 30, pw = W - ml - mr, ph = H - mt - mb;
  const up = qs.map((q) => NP_MK.reduce((s, [k]) => s + (q.markets[k].long_pct || 0), 0));
  const dn = qs.map((q) => NP_MK.reduce((s, [k]) => s + (q.markets[k].short_pct || 0), 0));
  const top = Math.max(0.05, ...up), bot = Math.max(0.05, ...dn);
  const t = linTicks(-bot * 100, top * 100, 5);
  const V = (v) => mt + ((t.max - v * 100) / (t.max - t.min || 1)) * ph;
  const bw = Math.max(3, Math.min(34, (pw / qs.length) * 0.7));
  const X = (i) => ml + ((i + 0.5) / qs.length) * pw;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, class: "np-chart", role: "img", "aria-label": label });
  for (const v of t.ticks) {
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: V(v / 100), y2: V(v / 100), style: `stroke:var(--grid);stroke-width:${v === 0 ? 1.5 : 1}` }),
      sv("text", { x: ml - 6, y: V(v / 100) + 3.5, "text-anchor": "end", class: "lbl" }, `${fmtNum(v, 0)}%`));
  }
  qs.forEach((q, i) => {
    let a = 0, b = 0;
    for (const [k, zh] of NP_MK) {
      const lo = q.markets[k].long_pct || 0, sh = q.markets[k].short_pct || 0;
      if (lo > 0) {
        const r = sv("rect", { x: X(i) - bw / 2, y: V(a + lo), width: bw, height: Math.max(0.5, V(a) - V(a + lo)), style: `fill:${NP_COLOR[k]}` });
        r.append(sv("title", {}, `${q.q} ${zh} 多 ${npPct(lo, 1)}`));
        svg.append(r);
        a += lo;
      }
      if (sh > 0) {
        const r = sv("rect", { x: X(i) - bw / 2, y: V(-b), width: bw, height: Math.max(0.5, V(-b - sh) - V(-b)), style: `fill:${NP_COLOR[k]};opacity:.55` });
        r.append(sv("title", {}, `${q.q} ${zh} 空 ${npPct(sh, 1)}`));
        svg.append(r);
        b += sh;
      }
    }
  });
  const every = Math.max(1, Math.ceil(qs.length / 8));
  qs.forEach((q, i) => { if (i % every === 0 || i === qs.length - 1) svg.append(sv("text", { x: X(i), y: H - 10, "text-anchor": "middle", class: "lbl" }, q.q)); });
  svg.append(sv("text", { x: ml + 4, y: mt + 10, class: "lbl" }, "多 ↑"), sv("text", { x: ml + 4, y: mt + ph - 4, class: "lbl" }, "空 ↓"));
  const leg = h("div", { class: "np-legend" }, NP_MK.map(([k, zh]) => h("span", {}, h("i", { style: `background:${NP_COLOR[k]}` }), zh)),
    h("span", { class: "sub" }, "深色＝多、淡色＝空（往下）；高度＝名目 ÷ 淨資產"));
  return h("div", { class: "np-chart-wrap" }, svg, leg);
}

function npMarketTable(q) {
  const rows = NP_MK.concat([["cash", "現金類"], ["other", "其他"]]).map(([k, zh]) => {
    const m = q.markets[k];
    return h("tr", {}, h("td", {}, zh), h("td", { class: "n" }, npPct(m.long_pct), h("span", { class: "sub" }, npUsd(m.long))),
      h("td", { class: "n" }, npPct(m.short_pct), h("span", { class: "sub" }, npUsd(m.short))),
      h("td", { class: "n" }, fin(m.long_pct) ? npSigned(m.long_pct - m.short_pct, 1) : "—"));
  });
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data np-tbl" },
    h("thead", {}, h("tr", {}, h("th", {}, "市場"), h("th", { class: "n" }, "多"), h("th", { class: "n" }, "空"), h("th", { class: "n" }, "淨"))), h("tbody", {}, rows)));
}

function npTop(list, side) {
  if (!list.length) return h("p", { class: "muted" }, side === "short" ? "這一季沒有空的部位。" : "沒有");
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data np-tbl" },
    h("thead", {}, h("tr", {}, h("th", { class: "n" }, "#"), h("th", {}, side === "short" ? "空的部位" : "多的部位"), h("th", { class: "n" }, "名目"), h("th", { class: "n" }, "占淨資產"))),
    h("tbody", {}, list.map((t, k) => h("tr", {}, h("td", { class: "n" }, String(k + 1)),
      h("td", {}, t.name, h("span", { class: "sub" }, [...new Set([t.label, (NP_MK.find(([m]) => m === t.market) || [0, t.market === "cash" ? "現金類" : "其他"])[1], t.cur, t.country, t.fund].filter(Boolean))].join("・"))),
      h("td", { class: "n" }, npUsd(t.usd)), h("td", { class: "n" }, npPct(t.pct, 1)))))));
}

function npCurrencies(list) {
  if (!list.length) return h("p", { class: "muted" }, "沒有外幣部位。");
  const mx = Math.max(...list.map((c) => Math.abs(c.pct || 0)), 0.001);
  return h("div", { class: "np-bars" }, list.map((c) => h("div", { class: "np-bar" },
    h("span", { class: "np-bl" }, c.cur),
    h("span", { class: "np-bt" }, h("i", { class: (c.net || 0) >= 0 ? "pos" : "neg", style: `width:${(50 * Math.abs(c.pct || 0) / mx).toFixed(1)}%` })),
    h("span", { class: "np-bv" }, npSigned(c.pct, 1)))));
}

function npFundList(I) {
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data np-tbl np-funds" },
    h("thead", {}, h("tr", {}, h("th", {}, "基金"), h("th", {}, "申報主體／series"), h("th", {}, "狀態"))),
    h("tbody", {}, I.funds.map((f) => h("tr", {},
      h("td", {}, f.name, h("span", { class: "sub" }, `${f.ticker || "—"}・${f.role}`)),
      h("td", {}, `${f.trust}（CIK ${f.trust_cik}）`, h("span", { class: "sub" }, f.series ? `series ${f.series}${f.verified ? "（已用 N-PORT 表頭核對）" : "（待核對）"}` : "series 待解析")),
      h("td", {}, f.status, h("span", { class: "sub" }, `依據：${f.basis}`)))))));
}

function npDraw(host, D, key) {
  const I = (D.institutions || []).find((x) => x.key === key);
  if (!I || !I.funds.length) {
    return host.replaceChildren(h("p", { class: "np-none" }, h("b", {}, "這家沒有公開完整持股的美國註冊基金。"), " ", (I && I.none_note) || ""));
  }
  const withData = I.funds.filter((f) => (f.quarters || []).some((q) => !q.error));
  if (!withData.length) {
    return host.replaceChildren(npLimits(D, I),
      h("p", { class: "np-lead" }, D.fetched ? "已向 SEC 抓過，但這家的基金都沒有通過名稱核對或沒有 2019 年以後的申報。"
        : "N-PORT 還沒抓（要手動執行 python3 -m gfd.nport --refresh，需要聯絡方式）。下面是事前寫死的基金清單。"),
      npFundList(I));
  }
  const opts = [["__all", `全部 ${withData.length} 檔加總`]].concat(withData.map((f) => [f.name, f.name]));
  let cur = store.get("np:" + key, "__all");
  if (!opts.some(([k]) => k === cur)) cur = "__all";
  const box = h("div");
  const draw = () => {
    const fund = withData.find((f) => f.name === cur);
    const qs = fund ? fund.quarters.filter((q) => !q.error) : I.family;
    const q = qs[qs.length - 1];
    let topL, topS, curs, bonds = null, unconv = 0, nFunds;
    if (fund) {
      topL = q.top_long; topS = q.top_short; curs = q.currencies; bonds = q.bonds; unconv = q.unconverted; nFunds = 1;
    } else {
      const same = withData.map((f) => [f, f.quarters.find((x) => x.q === q.q && !x.error)]).filter(([, x]) => x);
      const tag = (f, list) => list.map((t) => Object.assign({}, t, { fund: f.name, pct: fin(t.usd) && q.nav ? t.usd / q.nav : null }));
      topL = same.flatMap(([f, x]) => tag(f, x.top_long)).sort((a, b) => b.usd - a.usd).slice(0, 10);
      topS = same.flatMap(([f, x]) => tag(f, x.top_short)).sort((a, b) => b.usd - a.usd).slice(0, 10);
      curs = q.currencies; unconv = same.reduce((s, [, x]) => s + (x.unconverted || 0), 0); nFunds = q.n_funds;
    }
    const gross = NP_MK.reduce((s, [k]) => s + (q.markets[k].long_pct || 0) + (q.markets[k].short_pct || 0), 0);
    const short = NP_MK.reduce((s, [k]) => s + (q.markets[k].short_pct || 0), 0);
    box.replaceChildren(
      h("p", { class: "np-lead" }, `${q.q}${fund ? `（期間 ${q.report}、受理號 ${q.acc}）` : `（${nFunds} 檔：${q.funds.join("、")}）`}：四大市場名目合計 `,
        h("b", { class: "num" }, npPct(gross)), " 的淨資產，其中空的部位 ", h("b", { class: "num" }, npPct(short)), "。",
        qs.length < 4 ? h("span", { class: "np-few" }, `只有 ${qs.length} 季資料，看不出趨勢。`) : null),
      unconv ? h("p", { class: "note np-unconv" }, `這一季有 ${unconv} 筆衍生品缺匯率、沒換成美元，不在比例裡。`) : null,
      npChart(qs, `${fund ? fund.name : I.label + " 全部基金"}：四大市場多空名目占淨資產，${qs[0].q}～${q.q}`),
      statTiles([
        { label: `${q.q} 淨資產`, value: npUsd(q.nav), sub: fund ? `${q.n_holdings} 筆持股` : `${nFunds} 檔相加` },
        { label: "四大市場名目 ÷ 淨資產", value: npPct(gross), sub: "多＋空，不含現金類" },
        { label: "空的部位 ÷ 淨資產", value: npPct(short), sub: "名目，不是風險" },
      ]),
      h("h4", { class: "sub-h" }, `${q.q} 四大市場多空（占淨資產）`), npMarketTable(q),
      h("h4", { class: "sub-h" }, "最大 10 筆多"), npTop(topL, "long"),
      h("h4", { class: "sub-h" }, "最大 10 筆空"), npTop(topS, "short"),
      h("h4", { class: "sub-h" }, "幣別淨曝險（做多＋、做空−，占淨資產）"), npCurrencies(curs || []),
      h("p", { class: "note" }, D.rules.currency),
      bonds ? moreBox("債券：國家與到期年數", h("p", {}, `債券市值 ${npUsd(bonds.value)}；市值加權到期 ${fin(bonds.maturity_years) ? bonds.maturity_years.toFixed(1) + " 年" : "—"}（到期年數不是存續期間）`,
        fin(bonds.duration_from_dv01) ? `；基金自報 DV01 ${npUsd(bonds.dv01)}，換算組合存續期間約 ${bonds.duration_from_dv01.toFixed(1)} 年` : "；基金沒有申報 DV01"),
        bonds.countries.length ? h("p", {}, "國家：" + bonds.countries.map((c) => `${c.country} ${npPct(c.share)}`).join("、")) : null) : null,
      moreBox("怎麼算的", h("ul", {}, Object.values(D.rules).map((t) => h("li", {}, t)), h("li", {}, D.pre2019))),
      moreBox(`基金清單與依據（${I.funds.length} 檔）`, npFundList(I)));
  };
  host.replaceChildren(npLimits(D, I),
    opts.length > 2 ? h("div", { class: "chips np-chips", role: "group", "aria-label": "基金" }, h("span", { class: "lab" }, "基金"),
      opts.map(([k, text]) => h("button", { class: "chip", type: "button", "aria-pressed": String(k === cur),
        onclick: (e) => { cur = k; store.set("np:" + key, k); e.currentTarget.parentElement.querySelectorAll(".chip").forEach((b) => b.setAttribute("aria-pressed", String(b === e.currentTarget))); draw(); } }, text))) : null,
    box);
  draw();
}

window.PROF_EXTRA_SECTIONS = window.PROF_EXTRA_SECTIONS || [];
window.PROF_EXTRA_SECTIONS.push({
  id: "nport", title: "公開基金的完整部位（N-PORT）：債券、外匯、期貨、空單", order: 20,
  render(host, ctx) {
    const go = () => {
      const D = GFD.nport;
      if (!D) return host.replaceChildren(h("p", { class: "empty" }, "N-PORT 資料還沒有產出（python3 gfd.py analyze 會寫 data/nport/site.json）。"));
      npDraw(host, D, ctx && ctx.key);
    };
    if (dataReady("nport")) return go();
    host.replaceChildren(loadingNote("載入 N-PORT 資料中…"));
    needData("nport").then(go, (err) => host.replaceChildren(loadFailed(err, () => this.render(host, ctx))));
  },
});
