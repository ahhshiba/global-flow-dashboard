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

/* 主句與限制欄用同一組基金：家級預設季（所有仍在申報的基金都有資料的最近一季）的檔數與淨資產 */
function npDefaultFam(I) { return (I.family || []).find((x) => x.q === I.default_q) || (I.family || [])[(I.family || []).length - 1] || null; }

function npLimits(D, I) {
  const F = npDefaultFam(I);
  const stopped = Object.entries(I.stopped || {});
  const lead = F
    ? `只是這 ${F.n_funds} 檔公開基金（${F.q} 淨資產合計 ${npUsd(F.nav)}），不是整家機構；名目本金不是風險；季末快照、晚 60 天公開。`
    : `只是這 ${I.funds.length} 檔公開基金，不是整家機構；名目本金不是風險；季末快照、晚 60 天公開。`;
  return h("div", { class: "ne-notes np-limits", role: "note" }, h("b", {}, "先看這裡："), " ", lead,
    h("ul", {}, (D.limits || []).map((t) => h("li", {}, t)),
      h("li", {}, "不同基金結算日不同，家級加總把同一日曆季的申報加在一起（例：5-31 與 6-30 都算 Q2、7-31 算 Q3）；預設看所有仍在申報的基金都有資料的最近一季。最後一份申報比同機構最新一份早 200 天以上（正常一季約 92 天），視為已停止申報（清算、合併或改名），不算現有基金。"),
      (I.unresolved || []).length ? h("li", { class: "np-unres" }, `清單 ${I.funds.length} 檔中 ${I.unresolved.length} 檔查不到（沒有通過 N-PORT 表頭名稱核對或找不到 series）：${I.unresolved.join("、")}，不在數字裡。`) : null,
      stopped.length ? h("li", {}, `已停止申報、不算現有基金：${stopped.map(([n, q]) => `${n}（最後一季 ${q}）`).join("、")}；它們以前的季別仍算在當季加總裡。`) : null));
}

/* 季別堆疊圖：0 以上＝多（四大市場疊起來），0 以下＝空；占淨資產 % */
function npChart(qs, label) {
  // 2026-12-10：依容器寬度畫（以前固定 720 寬再縮放，手機上季別字只剩約 5px）；季別標籤依寬度隔幾季標一個
  const plot = h("div", { class: "np-plot" });
  const draw = () => {
  const W = Math.max(280, Math.min(760, plot.clientWidth || 720)), H = W < 560 ? 220 : 260, ml = 48, mr = 10, mt = 12, mb = 30, pw = W - ml - mr, ph = H - mt - mb;
  const up = qs.map((q) => NP_MK.reduce((s, [k]) => s + (q.markets[k].long_pct || 0), 0));
  const dn = qs.map((q) => NP_MK.reduce((s, [k]) => s + (q.markets[k].short_pct || 0), 0));
  const top = Math.max(0.05, ...up), bot = Math.max(0.05, ...dn);
  const t = linTicks(-bot * 100, top * 100, 5);
  const V = (v) => mt + ((t.max - v * 100) / (t.max - t.min || 1)) * ph;
  const bw = Math.max(3, Math.min(34, (pw / qs.length) * 0.7));
  const X = (i) => ml + ((i + 0.5) / qs.length) * pw;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, class: "np-chart", role: "img", "aria-label": label });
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
  const step = pw / qs.length, every = Math.max(1, Math.ceil(58 / step));
  let lastX = -Infinity;
  qs.forEach((q, i) => {
    const isLast = i === qs.length - 1;
    // 最後一季靠右邊會改成右對齊（字往左移約半個字寬），所以要離前一個更遠才標
    if ((!isLast && i % every === 0) || (isLast && X(i) - lastX >= 84)) { svg.append(xtText(X(i), H - 10, q.q, W, { class: "lbl" })); lastX = X(i); }
  });
  svg.append(sv("text", { x: ml + 4, y: mt + 10, class: "lbl" }, "多 ↑"), sv("text", { x: ml + 4, y: mt + ph - 4, class: "lbl" }, "空 ↓"));
  plot.replaceChildren(svg);
  };
  draw();
  mount(plot, draw);
  const leg = h("div", { class: "np-legend" }, NP_MK.map(([k, zh]) => h("span", {}, h("i", { style: `background:${NP_COLOR[k]}` }), zh)),
    h("span", { class: "sub" }, "深色＝多、淡色＝空（往下）；高度＝名目 ÷ 淨資產"));
  return h("div", { class: "np-chart-wrap" }, plot, leg);
}

/* 這一季的類別列（圖和表同一份）：四大市場＋美元指數期貨（有部位才另列）＋現金類＋其他 */
function npMarketList(q) {
  const ux = q.markets.usdx;
  const extra = (ux && (ux.long || ux.short) ? [["usdx", "美元指數期貨（另列）"]] : []).concat([["cash", "現金類"], ["other", "其他"]]);
  return NP_MK.concat(extra).filter(([k]) => q.markets[k]);
}
const npNet = (m) => (fin(m.long_pct) ? npSigned(m.long_pct - m.short_pct, 1) : "—");
/* 2026-12-07 第二輪（擁有者：「最新占比 0% 的細小類別拿掉」，比照總資產配置卡）：這一季畫面上顯示為 0 的類別列不列出（profZero，24-profiles.js）。
   看的是表裡那一列會顯示的五個字——多的占比與金額、空的占比與金額、淨——每一個都是 0 才算（「多 0%（$9M）」這種有金額的照列）。
   只是不列出：上面那句名目合計、數字方塊、季別堆疊圖、這張圖的刻度都照舊用全部類別算，不重算；拿掉了哪些寫在「看數字」裡（.np-zero）。 */
const npRowZero = (m) => profZero(npPct(m.long_pct), npUsd(m.long), npPct(m.short_pct), npUsd(m.short), npNet(m));
const npZeroNote = (q) => {
  const gone = npMarketList(q).filter(([k]) => npRowZero(q.markets[k])).map(([, zh]) => zh);
  return gone.length ? h("p", { class: "note prof-tight np-zero" }, `這一季顯示為 0 的不列出（合計與其他數字不變）：${gone.join("、")}。`) : null;
};

/* 債券的國家（一行字）：占比顯示為 0% 的國家不列出，括號裡交代拿掉了哪些（2026-12-07 第二輪，profZero）；其他國家的占比不重算 */
function npBondCountries(list) {
  const zero = (c) => profZero(npPct(c.share)), keep = list.filter((c) => !zero(c)), gone = list.filter(zero).map((c) => c.country);
  return h("p", { class: "np-bc" }, "國家：" + (keep.length ? keep.map((c) => `${c.country} ${npPct(c.share)}`).join("、") : "每一國都顯示為 0%"),
    gone.length && keep.length ? h("span", { class: "np-zero-bc" }, `（顯示為 0% 的不列出：${gone.join("、")}）`) : null);
}

/* 圖（S2 組）：這一季各市場多空——每個市場一列，以 0 為中線：右邊紅＝多、左邊藍＝空（名目 ÷ 淨資產，沿用表裡的 npPct，可以超過 100%），最右是淨（多−空）。
   列和表同一份（含美元指數期貨、現金類、其他；顯示為 0 的不列，見 npRowZero）；刻度取各列多空的最大值。 */
function npMarketViz(q) {
  const list = npMarketList(q);
  const mx = Math.max(0.01, ...list.flatMap(([k]) => [q.markets[k].long_pct, q.markets[k].short_pct]).filter(fin));
  const body = list.filter(([k]) => !npRowZero(q.markets[k])).map(([k, zh]) => {
    const m = q.markets[k], net = npNet(m);
    return vizRow({ label: zh, aria: `${zh}：多 ${npPct(m.long_pct)}、空 ${npPct(m.short_pct)}、淨 ${net}`,
      cells: [vizDivCell([[{ v: -(m.short_pct || 0), text: npPct(m.short_pct), color: VIZ.dn, side: "neg" }, { v: m.long_pct || 0, text: npPct(m.long_pct), color: VIZ.up }]], mx, { vw: 50 }),
        h("div", { class: "viz-tot" }, h("b", {}, net), h("span", { class: "viz-sub" }, "淨"))],
      tip: () => vizTipHtml(zh, [{ c: VIZ.up, n: "多", v: `${npPct(m.long_pct)}（${npUsd(m.long)}）` }, { c: VIZ.dn, n: "空", v: `${npPct(m.short_pct)}（${npUsd(m.short)}）` }, { c: "var(--ink-2)", n: "淨（多−空）", v: net }], "名目 ÷ 淨資產") });
  });
  return vizRove(h("div", { class: "viz viz-chart viz-dec viz-np", "data-viz": "np-mk", "data-series": 2, role: "group", "aria-label": `${q.q} 各市場多空占淨資產` },
    ...(body.length ? body : [h("p", { class: "muted" }, "這一季每個類別都顯示為 0。")])));
}

function npMarketTable(q) {
  const rows = npMarketList(q).filter(([k]) => !npRowZero(q.markets[k])).map(([k, zh]) => {
    const m = q.markets[k];
    return h("tr", { "data-k": k }, h("td", {}, zh), h("td", { class: "n" }, npPct(m.long_pct), h("span", { class: "sub" }, npUsd(m.long))),
      h("td", { class: "n" }, npPct(m.short_pct), h("span", { class: "sub" }, npUsd(m.short))),
      h("td", { class: "n" }, npNet(m)));
  });
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data np-tbl np-mkt" },
    h("thead", {}, h("tr", {}, h("th", {}, "市場"), h("th", { class: "n" }, "多"), h("th", { class: "n" }, "空"), h("th", { class: "n" }, "淨"))), h("tbody", {}, rows)));
}

function npTop(list, side) {
  if (!list.length) return h("p", { class: "muted" }, side === "short" ? "這一季沒有空的部位。" : "沒有");
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data np-tbl" },
    h("thead", {}, h("tr", {}, h("th", { class: "n" }, "#"), h("th", {}, side === "short" ? "空的部位" : "多的部位"), h("th", { class: "n" }, "名目"), h("th", { class: "n" }, "占淨資產"))),
    h("tbody", {}, list.map((t, k) => h("tr", {}, h("td", { class: "n" }, String(k + 1)),
      h("td", {}, t.name, h("span", { class: "sub" }, [...new Set([t.label, t.venue, (NP_MK.find(([m]) => m === t.market) || [0, { cash: "現金類", usdx: "美元指數" }[t.market] || "其他"])[1], t.cur, t.country, t.fund].filter(Boolean))].join("・"))),
      h("td", { class: "n" }, npUsd(t.usd)), h("td", { class: "n" }, npPct(t.pct, 1)))))));
}

/* 幣別淨曝險：一個幣別一行。2026-12-07 第二輪：顯示為 0（「0.0%」「−0.0%」，profZero）的幣別不列出，列表下面一句交代拿掉了哪些（.np-zero-cur）；
   長條的刻度照舊用全部幣別算（不重算）。 */
function npCurrencies(list) {
  if (!list.length) return h("p", { class: "muted" }, "沒有外幣部位。");
  const mx = Math.max(...list.map((c) => Math.abs(c.pct || 0)), 0.001);
  const zero = (c) => profZero(npSigned(c.pct, 1)), keep = list.filter((c) => !zero(c)), gone = list.filter(zero).map((c) => c.cur);
  return [keep.length ? h("div", { class: "np-bars" }, keep.map((c) => h("div", { class: "np-bar" },
    h("span", { class: "np-bl" }, c.cur),
    h("span", { class: "np-bt" }, h("i", { class: (c.net || 0) >= 0 ? "pos" : "neg", style: `width:${(50 * Math.abs(c.pct || 0) / mx).toFixed(1)}%` })),
    h("span", { class: "np-bv" }, npSigned(c.pct, 1)))))
    : h("p", { class: "muted" }, "每個幣別的淨曝險都顯示為 0.0%。"),
    gone.length && keep.length ? h("p", { class: "note prof-tight np-zero-cur" }, `淨曝險顯示為 0.0% 的幣別不列出：${gone.join("、")}。`) : null];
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
  const stoppedSet = I.stopped || {};
  const opts = [["__all", `全部加總（現有 ${(I.active || []).length || withData.length} 檔）`]].concat(withData.map((f) => [f.name, stoppedSet[f.name] ? `${f.name}（已停止申報）` : f.name]));
  let selQ = null;
  let cur = store.get("np:" + key, "__all");
  if (!opts.some(([k]) => k === cur)) cur = "__all";
  const box = h("div");
  const draw = () => {
    const fund = withData.find((f) => f.name === cur);
    const qs = fund ? fund.quarters.filter((q) => !q.error) : I.family;
    const dflt = fund ? qs[qs.length - 1].q : (I.default_q || qs[qs.length - 1].q);
    if (!qs.some((x) => x.q === selQ)) selQ = dflt;
    const q = qs.find((x) => x.q === selQ);
    const qSel = h("label", { class: "i13-pick np-pick" }, h("span", { class: "lab" }, "季"),
      h("select", { class: "i13-sel", "aria-label": "季", onchange: (e) => { selQ = e.target.value; draw(); } },
        qs.slice().reverse().map((x) => h("option", { value: x.q, selected: x.q === selQ ? "" : null },
          x.q + (fund ? `（${x.report}）` : `（${x.n_funds} 檔${(x.missing_active || []).length ? "，缺 " + x.missing_active.length + " 檔" : ""}）`) + (x.q === dflt ? "・預設" : "")))));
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
    const miss = fund ? [] : (q.missing_active || []);
    box.replaceChildren(...vizKids(qSel,
      h("p", { class: "np-lead" }, `${q.q}${fund ? `（期間 ${q.report}、受理號 ${q.acc}）` : `（${nFunds} 檔：${q.funds.map((n) => `${n} ${String(q.reports[n] || "").slice(5)}`).join("、")}；淨資產合計 ${npUsd(q.nav)}）`}：四大市場名目合計 `,
        h("b", { class: "num" }, npPct(gross)), " 的淨資產，其中空的部位 ", h("b", { class: "num" }, npPct(short)), "。",
        qs.length < 4 ? h("span", { class: "np-few" }, `只有 ${qs.length} 季資料，看不出趨勢。`) : null,
        miss.length ? h("span", { class: "np-few" }, `這一季還缺 ${miss.length} 檔現有基金（${miss.join("、")}，結算日不同、還沒申報），和其他季不能直接比。`) : null),
      unconv ? h("p", { class: "note np-unconv" }, `這一季有 ${unconv} 筆衍生品缺匯率、沒換成美元，不在比例裡。`) : null,
      npChart(qs, `${fund ? fund.name : I.label + " 全部基金"}：四大市場多空名目占淨資產，${qs[0].q}～${q.q}`),
      statTiles([
        { label: `${q.q} 淨資產`, value: npUsd(q.nav), sub: fund ? `${q.n_holdings} 筆持股` : `${nFunds} 檔相加` },
        { label: "四大市場名目 ÷ 淨資產", value: npPct(gross), sub: "多＋空，不含現金類" },
        { label: "空的部位 ÷ 淨資產", value: npPct(short), sub: "名目，不是風險" },
        bonds && fin(bonds.duration_from_dv01) ? { label: "存續期間（自報 DV01 換算）", value: `${bonds.dur_side} ${Math.abs(bonds.duration_from_dv01).toFixed(1)} 年`,
          sub: bonds.dv01_sign_mismatch ? "正負號和債券多空相反，可能是申報習慣" : (bonds.dur_side === "淨空" ? "利率上升會賺" : "利率上升會虧") } : null,
      ]),
      h("h4", { class: "sub-h" }, `${q.q} 四大市場多空（占淨資產）`),
      vizHow("每個市場一列，中線＝0：右邊紅＝多、左邊藍＝空，長度＝名目 ÷ 淨資產（可以超過 100%，期貨與交換用名目）；最右邊是淨（多−空）。名目不是風險。滑過看金額。"),
      vizLegend([{ label: "多（名目）", color: VIZ.up }, { label: "空（名目）", color: VIZ.dn }]),
      npMarketViz(q), vizNumbers(npMarketTable(q), npZeroNote(q)),
      h("h4", { class: "sub-h" }, "最大 10 筆多"), npTop(topL, "long"),
      h("h4", { class: "sub-h" }, "最大 10 筆空"), npTop(topS, "short"),
      h("h4", { class: "sub-h" }, "幣別淨曝險（做多＋、做空−，占淨資產）"), npCurrencies(curs || []),
      h("p", { class: "note" }, D.rules.currency),
      bonds ? moreBox("債券：國家與到期年數", h("p", {}, `債券市值 ${npUsd(bonds.value)}；市值加權到期 ${fin(bonds.maturity_years) ? bonds.maturity_years.toFixed(1) + " 年" : "—"}（到期年數不是存續期間）`,
        fin(bonds.duration_from_dv01) ? `；基金自報 DV01（利率升 1bp 的價值變化）${npUsd(bonds.dv01)}，換算${bonds.dur_side}存續期間約 ${Math.abs(bonds.duration_from_dv01).toFixed(1)} 年（${bonds.dur_side === "淨空" ? "利率上升會賺" : "利率上升會虧"}）` : "；基金沒有申報 DV01",
        bonds.dv01_sign_mismatch ? "。注意：DV01 的正負號和債券名目多空相反，可能是這檔基金的申報正負號習慣不同" : ""),
        bonds.countries.length ? npBondCountries(bonds.countries) : null) : null,
      moreBox("怎麼算的", h("ul", {}, Object.values(D.rules).map((t) => h("li", {}, t)), h("li", {}, D.pre2019))),
      moreBox(`基金清單與依據（${I.funds.length} 檔）`, npFundList(I))));
  };
  host.replaceChildren(...vizKids(npLimits(D, I),      // 2026-12-04 規格 T2：replaceChildren 不略過 null（只有一檔基金、沒有基金按鈕列時會印出字面 null），包一層 vizKids
    opts.length > 2 ? h("div", { class: "chips np-chips", role: "group", "aria-label": "基金" }, h("span", { class: "lab" }, "基金"),
      opts.map(([k, text]) => h("button", { class: "chip", type: "button", "aria-pressed": String(k === cur),
        onclick: (e) => { cur = k; selQ = null; store.set("np:" + key, k); e.currentTarget.parentElement.querySelectorAll(".chip").forEach((b) => b.setAttribute("aria-pressed", String(b === e.currentTarget))); draw(); } }, text))) : null,
    box));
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
