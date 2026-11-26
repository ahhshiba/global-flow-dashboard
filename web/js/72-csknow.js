/* 事件研究分頁的三段知識整理（2026-11-21，gfd/csknow.py；資料在延後載入鍵 casestudy 的 knowledge 欄＝data/casestudy/knowledge.json）：
   - scope "event"：機制鏈（只有有機制檔的事件才畫，目前是雷曼）——因果鏈、常見誤解、研究假說、當時的市場訊號
   - scope "page"：大型機構 20 年策略檔案（每家一張卡，四大市場小格子，點開看逐年大事與出處）
   - scope "page"：超額報酬拆解清單（常駐）
   外部數字一律顯示出處等級；會改變結論的限制常駐（不放進點開）。掛點見 71-casestudy.js 的 cesExtras。 */
window.CS_EXTRA_SECTIONS = window.CS_EXTRA_SECTIONS || [];

const CK_Q = { high: "出處：高", medium: "出處：中", low: "出處：低", unverified: "UNVERIFIED" };
const ckKnow = (ctx) => ((ctx && ctx.site) || {}).knowledge || null;
function ckQ(q) { return h("span", { class: `ck-q ck-q-${q || "unverified"}`, title: ({ high: "官方／法院／監理機關／原始文件", medium: "主要媒體或可信的二手整理", low: "維基、部落格或轉載", unverified: "查不到可靠出處" })[q] || "" }, CK_Q[q] || q); }
/* 2026-11-26 規格 L：有 derived（推算算式）就接「（推算：2008 − 1975 = 33）」；有 more（另一個出處）就多列連結與等級，原文放 title。 */
function ckExtra(x) {
  const out = [];
  if (x && x.derived) out.push(h("span", { class: "ck-derived" }, `（推算：${x.derived.replace(/\s-\s/g, " − ").replace(/\*/g, "×").replace(/\//g, "÷")}）`));
  if (x && x.more && x.more.length) out.push(h("span", { class: "ck-more" }, "另見：",
    ...x.more.flatMap((m, k) => [k ? "；" : "", ckQ(m.source_quality), " ", h("a", { href: m.url, target: "_blank", rel: "noopener", title: `原文：“${m.quote}”` }, m.source || `出處 ${k + 2}`)])));
  return out;
}
function ckSrc(x, label) {
  if (!x || !x.url) return [ckQ("unverified")];
  return [ckQ(x.source_quality), " ", h("a", { href: x.url, target: "_blank", rel: "noopener" }, label || x.source || "出處"), ...ckExtra(x)];
}
function ckQuote(x) {
  if (!x || !x.quote) return null;
  const more = (x.more || []).map((m, k) => `；${m.source || `出處 ${k + 2}`}原文：“${m.quote}”`).join("");
  return h("span", { class: "ck-quote" }, `原文：“${x.quote}”${more}`);
}
function ckMissing() { return h("p", { class: "empty" }, "這個版本還沒有這一段的資料（先跑 python3 gfd.py analyze 或 python3 -m gfd.csknow --build，再 build）。"); }

/* ── 機制鏈（scope "event"） ── */
function ckFact(f) {
  return h("li", { class: "ck-fact" }, h("b", { class: "ck-val" }, f.value), h("span", {}, f.text),
    h("span", { class: "ck-meta" }, `${f.as_of}・`, ...ckSrc(f)),
    moreBox("原文摘錄", h("p", { class: "ck-quote" }, `“${f.quote}”`), ...(f.more || []).map((m, k) => h("p", { class: "ck-quote" }, `${m.source || `出處 ${k + 2}`}：“${m.quote}”`))));
}
function ckChart(M) {
  const C = M.chart || {};
  const spx = C["^GSPC"], xlf = C.XLF, vix = C["^VIX"];
  if (!spx || !vix) return null;
  const host = h("div", { class: "chart ck-chart" });
  const t = (d) => Date.parse(d + "T00:00:00Z");
  const draw = () => {
    const W = Math.max(280, host.clientWidth || 600), H1 = 170, H2 = 90, gap = 22, ml = 40, mr = 10, mt = 18, mb = 22, H = mt + H1 + gap + H2 + mb;
    const x0 = t(spx.pts[0][0]), x1 = t(spx.pts[spx.pts.length - 1][0]), pw = W - ml - mr;
    const X = (d) => ml + ((t(d) - x0) / (x1 - x0 || 1)) * pw;
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", "aria-label": "2006 下半年到 2009 上半年：S&P 500、美國金融股（起點＝100）與 VIX，標出鏈上的時點" });
    const idx = (S) => S.pts.map(([d, v]) => [d, (v / S.pts[0][1]) * 100]);
    const top = [[idx(spx), "var(--s1)", "S&P 500"], ...(xlf ? [[idx(xlf), "var(--s2)", "美國金融股"]] : [])];
    const all = top.flatMap(([p]) => p.map((q) => q[1]));
    const tk = linTicks(Math.min(...all), Math.max(...all), 4), Y1 = (v) => mt + (1 - (v - tk.min) / (tk.max - tk.min || 1)) * H1;
    const vk = linTicks(0, Math.max(...vix.pts.map((q) => q[1])), 3), y2o = mt + H1 + gap, Y2 = (v) => y2o + (1 - v / (vk.max || 1)) * H2;
    for (const v of tk.ticks) svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y1(v), y2: Y1(v), class: "ck-grid" }), sv("text", { x: ml - 5, y: Y1(v) + 3.5, "text-anchor": "end" }, fmtNum(v, 0)));
    for (const v of vk.ticks) svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y2(v), y2: Y2(v), class: "ck-grid" }), sv("text", { x: ml - 5, y: Y2(v) + 3.5, "text-anchor": "end" }, fmtNum(v, 0)));
    for (const y of [2007, 2008, 2009]) { const xx = X(`${y}-01-01`); svg.append(sv("text", { x: xx, y: H - 6, "text-anchor": "middle" }, String(y))); }
    (M.signals || []).forEach((s, k) => {
      const xx = X(s.date);
      svg.append(sv("line", { x1: xx, x2: xx, y1: mt - 4, y2: y2o + H2, class: "ck-mark" }),
        sv("text", { x: xx, y: mt - 7, "text-anchor": "middle", class: "ck-mk" }, String(k + 1)));
    });
    for (const [p, color] of top) svg.append(sv("path", { d: p.map(([d, v], i) => `${i ? "L" : "M"}${X(d).toFixed(1)},${Y1(v).toFixed(1)}`).join(""), style: `fill:none;stroke:${color};stroke-width:1.8` }));
    svg.append(sv("path", { d: vix.pts.map(([d, v], i) => `${i ? "L" : "M"}${X(d).toFixed(1)},${Y2(v).toFixed(1)}`).join(""), style: "fill:none;stroke:var(--s8);stroke-width:1.6" }));
    svg.append(sv("text", { x: ml + 4, y: y2o - 5, class: "ck-ax" }, "VIX（點）"));
    host.replaceChildren(svg);
  };
  mount(host, draw);
  return h("div", {}, h("div", { class: "i13-legend ck-legend" }, h("span", { class: "ck-lg ck-lg1" }, "S&P 500（起點＝100）"), xlf ? h("span", { class: "ck-lg ck-lg2" }, "美國金融股（起點＝100）") : null,
    h("span", { class: "ck-lg ck-lg8" }, "VIX"), h("span", { class: "ck-lg ck-lgm" }, "編號＝下面表格的時點")), host);
}
function ckFmt(v, unit, signed) {
  if (!fin(v)) return "—";
  if (unit === "bp") return signed ? fmtSigned(v, 0, "bp") : `${fmtNum(v, 2)}%`;
  if (unit === "pt") return signed ? fmtSigned(v, 1, " 點") : fmtNum(v, 1);
  return signed ? fmtSigned(v, 1, "%") : fmtNum(v, v >= 100 ? 0 : 2);
}
function ckSignals(M) {
  const rows = M.market || [];
  const parts = [h("p", { class: "cs-warn ck-persist" }, h("b", {}, "只描述，不代表可預測："), M.signal_note)];
  parts.push(h("ol", { class: "ck-sig" }, (M.signals || []).map((s) => h("li", {}, h("b", {}, `${s.date} ${s.label}`), h("span", {}, s.what), h("span", { class: "ck-meta" }, ...ckSrc(s))))));
  const ch = ckChart(M);
  if (ch) parts.push(ch);
  if (rows.length) {
    const heads = rows[0].cells.map((c) => c.label);
    parts.push(h("div", { class: "tbl-wrap" }, h("table", { class: "data ck-mkt" },
      h("thead", {}, h("tr", {}, h("th", {}, "時點"), ...heads.map((x) => h("th", { class: "n" }, x)))),
      h("tbody", {}, rows.map((r, k) => h("tr", {}, h("td", {}, `${k + 1}. ${r.date}`, h("span", { class: "sub" }, r.label)),
        ...r.cells.map((c) => h("td", { class: "n" }, c.level == null ? "—" : [ckFmt(c.level, c.unit, false),
          h("span", { class: "sub" }, `隔日 ${ckFmt(c.next, c.unit, true)}`),
          c.since_prev != null ? h("span", { class: "sub" }, `比上一時點 ${ckFmt(c.since_prev, c.unit, true)}`) : null,
          c.proxy ? h("span", { class: "sub" }, `代理：${c.proxy.name}`) : null]))))))));
    parts.push(h("p", { class: "note" }, "數字＝時點日之前最後一個收盤（殖利率是 %、變動是 bp；VIX 是點；價格變動是簡單報酬 %）。資料來源同事件研究的日線（data/raw/daily_cascade.json）。"));
  } else parts.push(h("p", { class: "muted" }, "這個版本沒有日線資料，市場訊號表沒有算。"));
  return parts;
}
function ckMechanism(M) {
  const box = h("div", { class: "ck" });
  const steps = M.steps.map((s, k) => h("li", { class: "ck-step" },
    h("div", { class: "ck-sh" }, h("span", { class: "ck-n" }, String(k + 1)), h("h4", {}, s.title)),
    h("p", { class: "ck-plain" }, s.plain), h("ul", { class: "ck-facts" }, s.facts.map(ckFact))));
  const Mi = M.misconception, F = Mi.fisher;
  box.append(
    h("p", { class: "ck-lead" }, M.lead),
    h("p", { class: "cs-warn ck-persist" }, h("b", {}, "數字口徑不一："), M.caveat),
    h("ol", { class: "ck-chain", "aria-label": "因果鏈" }, steps),
    h("section", { class: "ck-mis" }, h("h4", {}, Mi.title), h("p", {}, Mi.plain),
      h("ul", { class: "ck-facts" }, Mi.facts.map(ckFact)),
      h("p", { class: "ck-fisher" }, h("b", {}, F.text), h("span", { class: "ck-meta" }, ...ckSrc(F)), ckQuote(F))),
    ...(M.hypotheses && M.hypotheses.length ? [h("h4", { class: "sub-h" }, "研究假說（不是事實，要另外檢驗）"),
      h("ul", { class: "ck-hyp" }, M.hypotheses.map((x) => h("li", {}, h("span", { class: "tag" }, "研究假說"), " ", x.replace(/^研究假說：/, ""))))] : []),
    h("h4", { class: "sub-h" }, "當時的市場訊號"), ...ckSignals(M),
    M.pending && M.pending.length ? moreBox(`待查清單（${M.pending.length} 條：查不到或還沒開原頁，沒有寫進上面）`, h("ul", { class: "hg-list" }, M.pending.map((p) => h("li", {}, p.text)))) : null,
    h("p", { class: "note" }, `內容在 ${M.file}（研究團隊可以直接改，格式錯會報錯、不會靜默略過）；Markdown：python3 -m gfd.casestudy --mechanism ${M.id} --md。`));
  return box;
}
window.CS_EXTRA_SECTIONS.push({
  id: "csknow-mech", title: "機制鏈：次級房貸怎麼變成全球金融危機", scope: "event",
  when: (ctx) => { const K = ckKnow(ctx); return !!(K && K.mech && ctx.event && K.mech[ctx.event.id]); },
  render: (host, ctx) => ckMechanism(ckKnow(ctx).mech[ctx.event.id]),
});

/* ── 大型機構 20 年策略檔案（scope "page"） ── */
function ckGo13f(key) {
  try { store.set("i13:inst", key); } catch (e) { /* 記不住也沒關係 */ }
  const card13 = Array.prototype.find.call(document.querySelectorAll(".ces-extra"), (c) => /^大型對沖基金公開持股/.test((c.querySelector("h3") || {}).textContent || ""));
  if (!card13) return;
  const inst = ((GFD.inst13f || {}).institutions || []).find((i) => i.key === key);   // 13F 段落的機構按鈕用名稱比對
  const b = inst && Array.prototype.find.call(card13.querySelectorAll(".i13-inst .chip"), (x) => x.textContent === inst.label);
  if (b) b.click();
  jumpTo(card13);
}
function ckInstCard(x, I) {
  const pend = (I.pending || []).filter((p) => p.inst === x.key);
  return h("article", { class: "ck-inst" },
    h("div", { class: "ck-ih" }, h("h4", {}, x.label), h("button", { class: "tool", type: "button", onclick: () => ckGo13f(x.key) }, "看 13F")),
    h("p", { class: "ck-kind" }, x.kind.text, " ", ...ckSrc(x.kind, "官網")),
    h("div", { class: "ck-mk4", role: "list", "aria-label": "四大市場重心" }, I.markets.map((m) => {
      const c = x.markets[m.id];
      return h("div", { class: `ck-cell ck-l-${c.level}`, role: "listitem", title: c.note },
        h("span", { class: "ck-cl" }, m.label), h("b", {}, I.levels[c.level]));
    })),
    h("p", { class: "ck-line" }, h("b", {}, "槓桿與工具："), x.leverage.text, " ", ...ckSrc(x.leverage, "來源")),
    h("p", { class: "ck-line" }, h("b", {}, "13F："), x.thirteenf, h("span", { class: "tag" }, "依 SEC 規則推論")),
    moreBox(`逐年大事與出處（${x.events.length} 條${pend.length ? `；待查 ${pend.length} 條` : ""}）`,
      h("ul", { class: "ck-ev" }, x.events.map((e) => h("li", {}, h("b", { class: "ck-yr" }, e.year), h("span", {}, e.text), h("span", { class: "ck-meta" }, ...ckSrc(e, "出處")), ckQuote(e)))),
      h("h5", {}, "四大市場格子的依據"),
      h("ul", { class: "ck-ev" }, I.markets.map((m) => { const c = x.markets[m.id]; return h("li", {}, h("b", { class: "ck-yr" }, m.label), h("span", {}, `${I.levels[c.level]}：${c.note}`), h("span", { class: "ck-meta" }, ...ckSrc(c, "出處"))); })),
      pend.length ? [h("h5", {}, "待查（UNVERIFIED）"), h("ul", { class: "hg-list" }, pend.map((p) => h("li", {}, p.text)))] : null));
}
function ckInstitutions(I) {
  const lv = Object.entries(I.levels).map(([k, v]) => h("span", { class: `ck-cell ck-l-${k} ck-key` }, v));
  return h("div", { class: "ck" },
    h("p", { class: "cs-warn ck-persist" }, h("b", {}, "先看這裡："), I.note, " 格子是「出處有沒有說」，不是我們估的比重；查不到的標 UNVERIFIED。"),
    h("div", { class: "ck-keys" }, h("span", { class: "lab" }, "格子："), lv),
    h("div", { class: "ck-insts" }, I.institutions.map((x) => ckInstCard(x, I))),
    h("p", { class: "note" }, "13F 只涵蓋美國上市股票（含 ETF）、部分可轉債與股票選擇權的多頭，不含空單 ", ...ckSrc(I.sec_13f, "SEC 13F 常見問答"),
      `。內容在 ${I.file}；Markdown：python3 -m gfd.casestudy --institutions --md。`));
}
/* 2026-11-23：策略檔案搬到「機構檔案」分頁（24-profiles.js，加上 13F 習性與標的）；這裡只留一行連結卡，不重複兩份。
   ckInstitutions／ckInstCard 留著給 Markdown 對照，不再畫在這裡。「看 13F」按鈕在機構檔案每家頁面上（profGo13f）。 */
function ckInstLink(ctx) {
  const K = ckKnow(ctx), I = K && K.institutions;
  return h("div", { class: "ck ck-moved" },
    h("p", {}, "10 家機構的策略檔案（策略類型、四大市場格子、公開大事與出處）已搬到", h("b", {}, "「機構檔案」分頁"),
      "，並加上從 13F 算的投資習性與常客標的。"),
    h("div", { class: "chips" }, h("span", { class: "lab" }, "打開"),
      ...((I && I.institutions) || []).map((x) => h("button", { class: "chip ck-go-prof", type: "button", onclick: () => profOpen(x.key) }, x.label)),
      I ? null : h("button", { class: "chip ck-go-prof", type: "button", onclick: () => profOpen("") }, "機構檔案")));
}
window.CS_EXTRA_SECTIONS.push({
  id: "csknow-inst", title: "大型機構策略檔案：已搬到「機構檔案」分頁", scope: "page",
  render: (host, ctx) => ckInstLink(ctx),
});

/* ── 超額報酬拆解清單（scope "page"，常駐） ── */
function ckChecklist(C) {
  return h("div", { class: "ck" },
    h("p", { class: "ck-lead" }, C.lead),
    h("p", { class: "cs-info ck-persist" }, C.baseline),
    h("ol", { class: "ck-xr" },
      h("li", { class: "ck-xh", "aria-hidden": "true" }, h("span", {}, "要問的問題"), h("span", {}, "為什麼會讓報酬變高"), h("span", {}, "怎麼查"), h("span", {}, "歷史例子")),
      C.items.map((it, k) => h("li", { class: "ck-xi" },
        h("div", { class: "ck-xq" }, h("span", { class: "ck-n" }, String(k + 1)), h("b", {}, it.q)),
        h("p", {}, h("span", { class: "ck-xl" }, "為什麼："), it.why),
        h("p", {}, h("span", { class: "ck-xl" }, "怎麼查："), it.how),
        h("ul", { class: "ck-xe" }, it.examples.map((e) => h("li", {}, h("span", {}, e.text), " ", ...ckSrc(e, "出處"), ckQuote(e))))))),
    h("p", { class: "note" }, `內容在 ${C.file}。多出來的報酬通常是承擔某種風險的代價；一項沒問到，不代表沒有。`));
}
window.CS_EXTRA_SECTIONS.push({
  id: "csknow-xr", title: "超額報酬拆解清單：報酬高於同幣別同期限水準時，依序問", scope: "page",
  render: (host, ctx) => { const K = ckKnow(ctx); return K && K.checklist ? ckChecklist(K.checklist) : ckMissing(); },
});
