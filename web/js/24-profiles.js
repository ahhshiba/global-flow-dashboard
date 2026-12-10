"use strict";
/* 分頁：機構檔案（2026-11-23，gfd/inst13f_profiles.py）
   10 家機構＋波克夏（2026-11-26 會議指定的對照）各一頁：(a) 一句話看懂（策略類型、四大市場格子、13F 看得到／看不到）；(b) 13F 美股多頭部位的投資習性（逐年小折線＋固定門檻的白話描述）；
   (c) 常客標的；(d) 最新一季持股與季對季變化（含 PUT／CALL 前 10）；［掛件段落］；(e) 公開大事時間軸。限制常駐在最上面。
   資料＝GFD.profiles（延後載入鍵 profiles；公開版 docs/data/profiles.json）。純 SVG。

   掛點（給別的資料源用，例：具名空單揭露、N-PORT 基金持股）：
     window.PROF_EXTRA_SECTIONS.push({ id, title, order, render(host, ctx) })
     ctx＝{ key（機構 key，和 13F 相同）, label, profile（這家的 profiles.json 資料）, site（整份 GFD.profiles） }
     每家頁面在「最新一季持股」之後、「公開大事」之前依 order（小的在前）各畫成一張卡；render 可以回傳節點或直接畫進 host；
     render 丟例外只影響那一張卡。沒有任何掛件時不顯示。 */
window.PROF_EXTRA_SECTIONS = window.PROF_EXTRA_SECTIONS || [];

const profPct = (v, d = 0) => (fin(v) ? `${(100 * v).toFixed(d)}%` : "—");
const profUsd = (v) => (typeof i13Usd === "function" ? i13Usd(v) : fin(v) ? `$${(v / 1e6).toFixed(0)}M` : "—");

/* ── 2026-12-07 擁有者：「最新占比 0% 的細小類別拿掉」 ──
   只寫一行的小項目（主卡的微量格／常數格／選擇權只剩一行、配置卡各來源的類別列、產業列）最新一期「顯示出來」是 0 → 不列出。
   判斷用畫面上會顯示的文字（各處沿用自己的格式函式），所以 0.003% 顯示成「0.00%」也算 0；傳幾個字就要每一個都是 0（例：N-PORT 的多、空、淨）。
   有折線的一般格不走這裡（歷史有內容，最新是 0 也照畫）。只是不列出：合計、分母、其他項目的占比都不重算。 */
function profZero(...texts) {
  return texts.length > 0 && texts.every((t) => /^[−-]?\$?0(?:\.0+)?[%KMB]?$/.test(String(t).trim()));
}

/* ── 2026-12-07 擁有者：「以收合為主」——這個分頁裡每一句「看到什麼：…」先收起來 ──
   profSeeFold(p)：把那一句包進預設關閉的 <details class="prof-seefold">，摘要「看到什麼」（原句開頭粗體字若還有別的字，放進括號，例：「看到什麼（N-PORT 公開基金）」）；
   原句一個字都不改，只是點開才看得到；開頭那個和摘要重複的「看到什麼：」只藏畫面（文字還在，讀屏照念）。
   這個檔與 25-alloc.js、26-five.js 畫的時候直接呼叫；別的檔畫進這個分頁的（掛件 27-hfagg.js、75-instscale.js 與稽核橫條 76-audit.js）由 profSeeWatch 看著分頁、畫出來就包。
   只管 #tab-profiles 裡面，別的分頁的「看到什麼」照舊常駐。 */
const PROF_SEE_RE = /看到什麼：$/;
const PROF_SEE_TXT = "看到什麼：";
/* 那一句開頭的「看到什麼：」：粗體字（多數）或純文字（稽核橫條）；不是這種句子回 null。split＝純文字時把開頭那幾個字切成一個 span（文字不變） */
function profSeeLead(p, split) {
  const f = p.firstChild;
  if (!f) return null;
  if (f.nodeType === 1 && f.tagName === "B" && PROF_SEE_RE.test(f.textContent)) return f;
  if (f.nodeType !== 3 || f.textContent.indexOf(PROF_SEE_TXT) !== 0) return null;
  if (!split) return f;
  const lead = h("span", {}, PROF_SEE_TXT);
  f.textContent = f.textContent.slice(PROF_SEE_TXT.length);
  p.insertBefore(lead, f);
  return lead;
}
function profSeeFold(p) {
  if (!p || (p.parentElement && p.parentElement.closest("details.prof-seefold")) || !profSeeLead(p, false)) return p;
  const lead = profSeeLead(p, true);
  const pre = lead.textContent.replace(PROF_SEE_RE, "").replace(/[，、：:\s]+$/, "");
  lead.classList.add("prof-see-dup");
  const d = h("details", { class: "prof-seefold" }, h("summary", {}, pre ? `看到什麼（${pre}）` : "看到什麼"));
  if (p.parentNode) p.parentNode.insertBefore(d, p);
  d.append(p);
  return d;
}
function profSeeScan(root) {
  if (!root || root.nodeType !== 1) return;
  if (root.tagName === "P" && profSeeLead(root, false)) profSeeFold(root);
  root.querySelectorAll("p").forEach((e) => { if (profSeeLead(e, false)) profSeeFold(e); });
}
const profSeeRecs = (recs) => { for (const r of recs) for (const n of r.addedNodes) profSeeScan(n); };
const PROF_SEE_MO = window.MutationObserver ? new MutationObserver(profSeeRecs) : null;
function profSeeWatch(root) {
  profSeeScan(root);
  if (PROF_SEE_MO) PROF_SEE_MO.observe(root, { childList: true, subtree: true });
}
// 觀察者在這一段程式跑完後才收；同一段程式裡剛畫完就要找收合的人（測試探針）先呼叫這個，馬上包好
window.profSeeFlush = () => { if (PROF_SEE_MO) profSeeRecs(PROF_SEE_MO.takeRecords()); };

/* 小折線：pts＝[{x 年, v, hollow（非第 4 季）}]；y 軸從 0 起（看得出規模），標最大值與頭尾年份 */
function profMini(host, pts, fmt, label) {
  const ok = pts.filter((p) => fin(p.v));
  if (!ok.length) { host.replaceChildren(h("p", { class: "muted" }, "沒有資料")); return; }
  const W = Math.max(160, host.clientWidth || 240), H = 74, ml = 4, mr = 4, mt = 14, mb = 16, pw = W - ml - mr, ph = H - mt - mb;
  const x0 = ok[0].x, x1 = ok[ok.length - 1].x, hi = Math.max(...ok.map((p) => p.v)) || 1;
  const X = (x) => ml + ((x - x0) / ((x1 - x0) || 1)) * pw, Y = (v) => mt + (1 - v / hi) * ph;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", class: "prof-mini",
    "aria-label": `${label}：${x0}～${x1}，最高 ${fmt(hi)}，最後 ${fmt(ok[ok.length - 1].v)}` });
  svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(0), y2: Y(0), class: "prof-axis" }));
  let d = "", prev = null;
  for (const p of ok) { d += `${prev != null && p.x === prev + 1 ? "L" : "M"}${X(p.x).toFixed(1)},${Y(p.v).toFixed(1)}`; prev = p.x; }
  svg.append(sv("path", { d, class: "prof-line" }));
  for (const p of ok) svg.append(sv("circle", { cx: X(p.x), cy: Y(p.v), r: 2.2, class: p.hollow ? "prof-dot hollow" : "prof-dot" }));
  svg.append(sv("text", { x: ml, y: 10, class: "prof-ax" }, `最高 ${fmt(hi)}`),
    sv("text", { x: ml, y: H - 3, class: "prof-ax xtime" }, String(x0)), sv("text", { x: ml + pw, y: H - 3, "text-anchor": "end", class: "prof-ax xtime" }, String(x1)));
  host.replaceChildren(svg);
}
function profMiniBox(title, value, desc, pts, fmt) {
  const plot = h("div", { class: "prof-mini-c" });
  const box = h("div", { class: "prof-mini-b" }, h("div", { class: "prof-mini-h" }, h("span", {}, title), h("b", {}, value)),
    desc ? h("p", { class: "prof-mini-d" }, ...emNums(desc)) : null, plot);
  profMini(plot, pts, fmt, title);            // 先用預設寬度畫一次（卡片還沒放進頁面時量不到寬度），量到寬度後 mount 會重畫
  mount(plot, () => profMini(plot, pts, fmt, title));
  return box;
}

/* 跳到事件研究分頁的 13F 段落並選好這家（原本策略檔案卡上的「看 13F」） */
function profGo13f(key) {
  store.set("i13:inst", key);
  window.scView = "casestudy";
  const sc = document.getElementById("tab-scenario");
  if (sc) sc.replaceChildren();
  const btn = document.getElementById("t-scenario");
  if (btn) btn.click();
  const t0 = Date.now();
  (function wait() {
    const c = Array.prototype.find.call(document.querySelectorAll("#tab-scenario .ces-extra"), (x) => /^大型對沖基金公開持股/.test((x.querySelector("h3") || {}).textContent || ""));
    if (c) return jumpTo(c);
    if (Date.now() - t0 < 15000) setTimeout(wait, 150);
  })();
}
/* 從別的分頁打開某一家（事件研究的連結卡用） */
function profOpen(key) {
  store.set("prof:inst", key);
  const t = document.getElementById("tab-profiles");
  if (t) t.replaceChildren();
  const b = document.getElementById("t-profiles");
  if (b) b.click();
  if (t) jumpTo(t, false);
}

function profSrc(x, label) {
  return typeof ckSrc === "function" ? ckSrc(x, label) : (x && x.url ? [h("a", { href: x.url, target: "_blank", rel: "noopener" }, label || "出處")] : ["UNVERIFIED"]);
}

/* (a) 一句話看懂 */
function profBrief(P, x) {
  const K = x.know;
  const c = card({ title: "一句話看懂", span: 12 });
  const names = x.habits.filter((t) => ["npos", "top10", "turn_n", "hold"].includes(t.id)).map((t) => t.label);
  c.body.append(h("p", { class: "prof-one" }, h("b", {}, x.label), "：", K ? K.kind.text : (x.style || ""), "。",
    h("span", { class: "prof-one-13f" }, `13F 美股多頭部位上看起來：${names.join("、")}。`)));
  if (K) {
    c.body.append(h("p", { class: "ck-kind" }, "策略類型出處：", ...profSrc(K.kind, "官網")),
      h("div", { class: "ck-mk4", role: "list", "aria-label": "四大市場重心" }, (P.markets || []).map((m) => {
        const cell = K.markets[m.id] || { level: "unverified" };
        return h("div", { class: `ck-cell ck-l-${cell.level}`, role: "listitem", title: cell.note || "" },
          h("span", { class: "ck-cl" }, m.label), h("b", {}, (P.levels || {})[cell.level] || cell.level));
      })),
      h("p", { class: "note prof-tight" }, P.know_note || ""),
      h("p", { class: "ck-line" }, h("b", {}, "槓桿與工具："), K.leverage.text, " ", ...profSrc(K.leverage, "來源")));
  } else c.body.append(h("p", { class: "muted" }, "這個版本沒有 institutions.toml 的策略檔案（先跑 python3 gfd.py analyze）。"));
  c.body.append(
    h("div", { class: "prof-see" },
      h("p", {}, h("b", {}, "13F 看得到："), "美國上市股票、ETF、部分可轉債與股票選擇權的多頭部位（季末快照）。"),
      h("p", {}, h("b", {}, "13F 看不到："), "債券、外匯、期貨、交換、空單、槓桿、現金、海外股票。"),
      K ? h("p", {}, h("b", {}, "這一家："), K.thirteenf, " ", h("span", { class: "tag" }, "依 SEC 規則推論")) : null),
    h("p", { class: "note prof-tight" }, "熱錢部位（CFTC 期貨持倉）只分類別（Leveraged Funds、Managed Money），沒有個別機構，不能拿來看這一家；",
      h("button", { class: "linkish", type: "button", onclick: () => { const b = document.getElementById("t-cot"); if (b) b.click(); } }, "看「熱錢部位」分頁"), "。"),
    h("div", { class: "prof-acts" }, h("button", { class: "tool", type: "button", onclick: () => profGo13f(x.key) }, "看 13F 逐年表（事件研究分頁）"),
      h("span", { class: "muted" }, `13F 有資料 ${x.coverage.have} 年（${x.first}～${x.last}）${x.coverage.skipped.length ? `；略過或缺 ${x.coverage.skipped.length} 年` : ""}`)));
  if (x.coverage.skipped.length) c.body.append(moreBox(`略過的年份（${x.coverage.skipped.length}）`, h("ul", { class: "hg-list" }, x.coverage.skipped.map((s) => h("li", {}, `${s.year}：${s.why}`)))));
  return c.el;
}

/* (b) 投資習性 */
function profHabits(P, x) {
  const M = x.med, Y = x.years;
  const c = card({ title: "投資習性（13F 美股多頭部位）", span: 12,
    sub: `只看年底（第 4 季）申報：${M.n_years} 年；年底比年底 ${M.n_pairs} 組。每一句描述都是下面寫死的門檻套在中位數上，不是人工形容。空心點＝不是第 4 季（當年最後一份），不算進中位數。` });
  if (x.small) c.body.append(h("p", { class: "cs-warn prof-persist" }, h("b", {}, "樣本少："), `只有 ${M.n_pairs} 組年底比年底（少於 ${P.min_pairs} 組），中位數容易被一兩年左右。`));
  c.body.append(h("ul", { class: "prof-habits" }, x.habits.map((t) => h("li", {}, h("span", { class: "tag sec" }, t.label), " ", ...emNums(t.text)))));
  const pts = (f) => Y.map((r) => ({ x: r.year, v: f(r), hollow: r.not_q4 }));
  const hb = Object.fromEntries(x.habits.map((t) => [t.id, t]));
  const minis = h("div", { class: "prof-minis" },
    profMiniBox("持股檔數", fin(M.npos) ? fmtNum(M.npos, 0) : "—", "逐年持股檔數（不含選擇權）", pts((r) => r.n_pos), (v) => fmtNum(v, 0)),
    profMiniBox("前 10 大集中度", profPct(M.top10), "前 10 大 ÷ 股票部位市值", pts((r) => r.top10), (v) => profPct(v)),
    profMiniBox("檔數換手", profPct(M.turn_n), "（新進＋出清）÷ 前一年檔數；換代碼不算", pts((r) => (r.pq4 ? null : r.turn_n)), (v) => profPct(v)),
    profMiniBox("市值換手", profPct(M.turn_v), `½ × Σ|股數變化×每股市值| ÷ 兩年平均市值；「分割不確定」的 ${fmtNum(Y.reduce((a, r) => a + (r.n_unsure || 0), 0), 0)} 檔次不算`, pts((r) => (r.pq4 ? null : r.turn_v)), (v) => profPct(v)),
    profMiniBox("選擇權名目占比", profPct(M.opt, 1), "選擇權名目 ÷ 申報總市值（名目不是權利金）", pts((r) => r.opt), (v) => profPct(v, 1)));
  c.body.append(minis);
  // 持有年數分布
  const tot = x.runs_dist.reduce((a, b) => a + b.n, 0) || 1, mx = Math.max(...x.runs_dist.map((b) => b.n)) || 1;
  c.body.append(h("h4", { class: "sub-h" }, `連續持有年數：中位數 ${fin(M.hold) ? M.hold : "—"} 年（${fmtNum(M.n_runs, 0)} 段持有）`),
    h("ul", { class: "prof-dist", "aria-label": "連續持有年數分布" }, x.runs_dist.map((b) => h("li", {},
      h("span", { class: "prof-dl" }, b.label), h("span", { class: "prof-bar" }, h("i", { style: `width:${(100 * b.n / mx).toFixed(1)}%` })),
      h("span", { class: "prof-dn" }, `${fmtNum(b.n, 0)}（${profPct(b.n / tot)}）`)))),
    h("p", { class: "note prof-tight" }, ...emNums(`最新一份申報的股票部位裡，以市值計 ${profPct(M.long5)} 已經連續持有 5 年以上。`
      + "每一段＝一檔股票連續出現在年度申報裡的年數；中間有一年沒出現（或那年機構沒有可用的申報）就重新起算；最早一年與最新一年的持有被資料起訖截斷，實際可能更久。")));
  // 產業傾向逐年
  const secAvg = {};
  for (const r of Y.filter((r) => !r.not_q4)) for (const [k, v] of Object.entries(r.sectors)) secAvg[k] = (secAvg[k] || 0) + v;
  const cols = Object.entries(secAvg).filter(([k]) => k !== "未分類").sort((a, b) => b[1] - a[1]).slice(0, 4).map(([k]) => k);
  c.body.append(h("h4", { class: "sub-h" }, `產業傾向逐年（SIC；${hb.sector ? hb.sector.text : ""}）`),
    h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-sec" },
      h("thead", {}, h("tr", {}, h("th", {}, "年"), ...cols.map((k) => h("th", { class: "n" }, k)), h("th", { class: "n" }, "未分類"))),
      h("tbody", {}, Y.slice().reverse().map((r) => h("tr", { class: r.not_q4 ? "prof-nq4" : null },
        h("td", {}, String(r.year), r.not_q4 ? h("span", { class: "sub" }, `${r.report}（非第 4 季）`) : null),
        ...cols.map((k) => h("td", { class: "n" }, profPct(r.sectors[k]))), h("td", { class: "n" }, profPct(r.sectors["未分類"]))))))));
  c.body.append(h("div", { class: "prof-rules" }, h("b", {}, "描述規則（門檻固定）："),
    h("ul", {}, P.rules.map((r) => h("li", {}, `${r.label}：${r.text}`)), h("li", {}, `疑似換代碼：${P.recode_rule}`))));
  return c.el;
}

/* (c) 常客標的 */
function profRegulars(P, x) {
  const c = card({ title: "常客標的", span: 12, sub: "前 10 大出現次數以年底申報計（換代碼接續算同一檔）；持有最久＝連續出現在年度申報裡的年數。" });
  // 圖（S2 組）：兩張排序橫條，長條長度＝次數／年數（從 0 起），數字標在尾端；原本的兩張表退到「看數字」
  const mxN = Math.max(1, ...x.regulars.map((t) => t.n)), mxY = Math.max(1, ...x.longest.map((t) => t.years));
  const vRegs = vizBars(x.regulars.map((t, i) => ({ rank: i + 1, label: t.name, sub: `${t.first}～${t.last}`, v: t.n, text: `${t.n} 次・${profPct(t.avg_w, 1)}`,
    tip: () => vizTipHtml(t.name, [{ c: VIZ.one, n: "前 10 大出現次數", v: `${t.n} 次` }, { c: VIZ.one, n: "平均權重", v: profPct(t.avg_w, 1) }, { c: VIZ.one, n: "出現年份", v: `${t.first}～${t.last}` }]) })),
    { id: "reg-n", max: mxN, vw: 104, stack: true, label: "前 10 大出現最多次的標的（長條＝次數，標籤＝次數・平均權重）" });
  const vLong = vizBars(x.longest.map((t, i) => ({ rank: i + 1, label: t.name, sub: `${t.first}～${t.last}${t.ongoing ? "（現在還有）" : ""}${t.left_cens ? "；資料起點就有" : ""}`, v: t.years,
    text: `${t.years} 年・${t.value != null ? profUsd(t.value) : "—"}`,
    tip: () => vizTipHtml(t.name, [{ c: VIZ.one, n: "連續年數", v: `${t.years} 年` }, { c: VIZ.one, n: "最新市值", v: t.value != null ? profUsd(t.value) : "—" }, { c: VIZ.one, n: "期間", v: `${t.first}～${t.last}` }],
      `${t.ongoing ? "現在還有" : ""}${t.left_cens ? (t.ongoing ? "；" : "") + "資料起點就有（實際可能更久）" : ""}`) })),
    { id: "reg-years", max: mxY, vw: 112, stack: true, label: "連續持有最久的標的（長條＝連續年數，標籤＝年數・最新市值）" });
  c.body.append(vizHow("每條長條從 0 起，越長＝前 10 大出現的次數（左）／連續持有的年數（右）越多；標籤是原表的數字。滑過看細節。"),
    h("div", { class: "prof-two viz-two" },
      h("div", {}, h("h4", { class: "sub-h" }, "前 10 大出現最多次"), vRegs),
      h("div", {}, h("h4", { class: "sub-h" }, "連續持有最久"), vLong)),
    vizNumbers(h("div", { class: "prof-two" },
    h("div", {}, h("h4", { class: "sub-h" }, "前 10 大出現最多次"), h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-reg" },
      h("thead", {}, h("tr", {}, h("th", {}, "標的"), h("th", { class: "n" }, "次數"), h("th", { class: "n" }, "平均權重"))),
      h("tbody", {}, x.regulars.map((t) => h("tr", {}, h("td", {}, t.name, h("span", { class: "sub" }, `${t.first}～${t.last}`)),
        h("td", { class: "n" }, String(t.n)), h("td", { class: "n" }, profPct(t.avg_w, 1)))))))),
    h("div", {}, h("h4", { class: "sub-h" }, "連續持有最久"), h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-long" },
      h("thead", {}, h("tr", {}, h("th", {}, "標的"), h("th", { class: "n" }, "連續年數"), h("th", { class: "n" }, "最新市值"))),
      h("tbody", {}, x.longest.map((t) => h("tr", {}, h("td", {}, t.name, h("span", { class: "sub" }, `${t.first}～${t.last}${t.ongoing ? "（現在還有）" : ""}${t.left_cens ? "；資料起點就有" : ""}`)),
        h("td", { class: "n" }, String(t.years)), h("td", { class: "n" }, t.value != null ? profUsd(t.value) : "—"))))))))));
  const rows = x.years.filter((r) => r.vs != null).slice().reverse();
  c.body.append(h("h4", { class: "sub-h" }, "每年最大的新進與出清（年底比前一年底；疑似換代碼不算）"),
    h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-big" },
      h("thead", {}, h("tr", {}, h("th", {}, "年"), h("th", {}, "最大新進"), h("th", {}, "最大出清"), h("th", { class: "n" }, "換代碼"))),
      h("tbody", {}, rows.map((r) => h("tr", {}, h("td", {}, String(r.year), r.not_q4 || r.pq4 ? h("span", { class: "sub" }, "含非第 4 季") : null),
        h("td", {}, r.big_new ? [r.big_new.name, h("span", { class: "sub" }, profUsd(r.big_new.value))] : "—"),
        h("td", {}, r.big_exit ? [r.big_exit.name, h("span", { class: "sub" }, `去年 ${profUsd(r.big_exit.value)}`)] : "—"),
        h("td", { class: "n" }, (r.recode || []).length ? String(r.recode.length) : "—")))))));
  return c.el;
}

function profChgTable(rows, kind) {
  if (!rows.length) return h("p", { class: "muted" }, "沒有");
  const val = (t) => (kind === "new" ? t.value : kind === "exit" ? -t.prev_value : t.delta);
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-q" }, h("tbody", {}, rows.map((t) => h("tr", {},
    h("td", {}, t.name, t.split ? h("span", { class: "sub" }, `已調整 ${t.split >= 1 ? t.split : "1/" + Math.round(1 / t.split)} 倍分割`) : null),
    h("td", { class: "n" }, `${val(t) >= 0 ? "+" : "−"}${profUsd(Math.abs(val(t)))}`))))));
}
/* 圖（S2 組）：加碼／減碼／新進／出清四張排序橫條，共用同一條刻度（長度可以互相比）；紅＝增持（加碼、新進）、藍＝減持（減碼、出清），
   金額＝表裡的數字（加碼減碼＝股數變化 × 本季每股市值、新進算本季市值、出清算上季市值）。 */
function profChgViz(q) {
  const KS = [["add", "加碼"], ["cut", "減碼"], ["new", "新進"], ["exit", "出清"]];
  const val = (t, kind) => (kind === "new" ? t.value : kind === "exit" ? -t.prev_value : t.delta);
  const txt = (v) => `${v >= 0 ? "+" : "−"}${profUsd(Math.abs(v))}`;
  const mx = Math.max(1, ...KS.flatMap(([k]) => q[k].map((t) => Math.abs(val(t, k)))));
  const lists = KS.map(([k, zh]) => h("div", {}, h("h4", { class: "sub-h" }, `${zh}前 ${q[k].length}（共 ${fmtNum(q.counts[k], 0)} 檔）`),
    q[k].length ? vizBars(q[k].map((t) => ({ label: t.name, sub: t.split ? `已調整 ${t.split >= 1 ? t.split : "1/" + Math.round(1 / t.split)} 倍分割` : null, v: Math.abs(val(t, k)), text: txt(val(t, k)),
      color: val(t, k) >= 0 ? VIZ.up : VIZ.dn,
      tip: () => vizTipHtml(t.name, [{ c: val(t, k) >= 0 ? VIZ.up : VIZ.dn, n: `${zh}金額`, v: txt(val(t, k)) }].concat(k === "add" || k === "cut" ? [{ c: VIZ.one, n: "本季市值", v: profUsd(t.value) }, { c: VIZ.one, n: "上季市值", v: profUsd(t.prev_value) }] : []),
        t.split ? `已調整 ${t.split >= 1 ? t.split : "1/" + Math.round(1 / t.split)} 倍分割` : "") })),
      { id: `chg-${k}`, max: mx, vw: 88, stack: true, label: `${zh}前 ${q[k].length}` }) : h("p", { class: "muted" }, "沒有")));
  return h("div", { class: "viz viz-chg", "data-viz": "chg", "data-series": 2 },
    vizHow("四張清單共用同一條刻度（長條從 0 起，越長＝金額越大），所以加碼和減碼可以直接比長短；金額寫在長條尾端。"),
    vizLegend([{ label: "增持（加碼、新進）", color: VIZ.up }, { label: "減持（減碼、出清）", color: VIZ.dn }]),
    h("div", { class: "prof-four viz-four" }, lists));
}

/* (d) 最新一季 */
function profQuarter(P, x) {
  const q = x.quarter;
  const c = card({ title: "最新一季持股", span: 12,
    sub: q ? `最新一份 13F：申報期間 ${q.report}（${q.filed} 申報，季末後約 45 天公布）；股票部位 ${profUsd(q.equity)}、${fmtNum(q.n_pos, 0)} 檔；申報總市值（含選擇權名目）${profUsd(q.total)}。` : null });
  if (!q) { c.body.append(h("p", { class: "empty" }, "快取裡沒有可以解析的最新申報。")); return c.el; }
  // 圖（S2 組）：前 20 大排序橫條，長條＝權重（占 13F 股票部位，從 0 起），尾端＝市值・權重；產業寫在名稱下面。原表退到「看數字」
  const vTop = vizBars(q.top.map((t, i) => ({ rank: i + 1, label: t.name, sub: [t.prn ? "債券／可轉債（PRN）" : "", t.sector].filter(Boolean).join("・"), v: t.weight, text: `${profUsd(t.value)}・${profPct(t.weight, 1)}`,
    tip: () => vizTipHtml(`${i + 1}　${t.name}`, [{ c: VIZ.one, n: "市值", v: profUsd(t.value) }, { c: VIZ.one, n: "權重（占 13F 股票部位）", v: profPct(t.weight, 1) }, { c: VIZ.one, n: "產業", v: t.sector }], t.prn ? "債券／可轉債（PRN）" : "") })),
    { id: "top20", vw: 118, label: "最新一季持股前 20 大（長條＝占 13F 股票部位的權重）" });
  c.body.append(h("h4", { class: "sub-h" }, "前 20 大（股票與可轉債，不含選擇權）"),
    vizHow("每條長條從 0 起，長度＝這檔占這家 13F 股票部位的權重（越長越重）；尾端數字是市值・權重，名稱下面小字是產業。滑過看細節。"), vTop,
    vizNumbers(h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-top" },
    h("thead", {}, h("tr", {}, h("th", { class: "n" }, "#"), h("th", {}, "標的"), h("th", { class: "n" }, "市值"), h("th", { class: "n" }, "權重"), h("th", {}, "產業"))),
    h("tbody", {}, q.top.map((t, i) => h("tr", {}, h("td", { class: "n" }, String(i + 1)), h("td", {}, t.name, t.prn ? h("span", { class: "sub" }, "債券／可轉債（PRN）") : null),
      h("td", { class: "n" }, profUsd(t.value)), h("td", { class: "n" }, profPct(t.weight, 1)), h("td", {}, t.sector))))))));
  // 選擇權
  if (q.opt_n.PUT || q.opt_n.CALL) {
    const ot = (kind) => h("div", {}, h("h4", { class: "sub-h" }, `${kind} 前 10（名目市值；共 ${q.opt_n[kind]} 檔、${profUsd(q.opt_total[kind])}）`),
      q.opts[kind].length ? h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-opt" }, h("tbody", {}, q.opts[kind].map((t) => h("tr", {}, h("td", {}, t.name),
        h("td", { class: "n" }, profUsd(t.value))))))) : h("p", { class: "muted" }, "沒有"));
    c.body.append(h("p", { class: "cs-warn prof-persist" }, h("b", {}, "選擇權："), "PUT 不一定是看空，可能是避險（例如持有股票同時買 PUT 保護）；CALL 也可能是賣出部位的另一邊。",
      "市值是標的股票的名目價值，不是權利金，也看不出買方或賣方。"), h("div", { class: "prof-two" }, ot("PUT"), ot("CALL")));
  } else c.body.append(h("p", { class: "note prof-tight" }, "這一季沒有申報選擇權部位。"));
  // 季對季
  if (q.prev_report) {
    c.body.append(h("h4", { class: "sub-h" }, `和上一份比：${q.prev_report} → ${q.report}${q.gap !== 1 ? `（相隔 ${q.gap} 季，快取裡沒有中間那一季）` : ""}`),
      h("p", { class: "cs-warn prof-persist" }, "季末對季末的快照：中間買賣看不到；量化與多經理人平台換手高，單季變化參考價值有限。金額＝股數變化 × 本季每股市值（已排除偵測到的分割），新進算本季市值、出清算上季市值。"),
      profChgViz(q),
      vizNumbers(h("div", { class: "prof-four" }, [["add", "加碼"], ["cut", "減碼"], ["new", "新進"], ["exit", "出清"]].map(([k, zh]) =>
        h("div", {}, h("h4", { class: "sub-h" }, `${zh}前 ${q[k].length}（共 ${fmtNum(q.counts[k], 0)} 檔）`), profChgTable(q[k], k))))));
    if ((q.counts.unsure || 0) > 0) {
      c.body.append(h("h4", { class: "sub-h" }, `分割倍數不確定，不算買賣（${q.counts.unsure} 檔）`),
        h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-un" }, h("tbody", {}, (q.unsure || []).map((t) => h("tr", {},
          h("td", {}, t.name, h("span", { class: "sub" }, `股數比 ${fmtNum(t.ratio, 2)}；每股市值變化大到像分割，但股數比對不上分割倍數`)),
          h("td", { class: "n" }, profUsd(t.value))))))));
    }
    if (q.recode.length) {
      const rt = (rows) => h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-rc" }, h("tbody", {}, rows.map((p) => h("tr", {},
        h("td", {}, `${p.old} → ${p.new}`, h("span", { class: "sub" }, `${p.cusip_old} → ${p.cusip_new}；${p.why}；股數比 ${fmtNum(p.ratio, 2)}`)),
        h("td", { class: "n" }, profUsd(p.value)))))));
      c.body.append(...vizKids(h("h4", { class: "sub-h" }, `疑似換代碼，不算買賣（${q.recode.length} 檔）`), rt(q.recode.slice(0, 8)),
        q.recode.length > 8 ? moreBox(`其餘 ${q.recode.length - 8} 檔`, rt(q.recode.slice(8))) : null));   // 2026-12-03：append 不略過 null（原本 ≤ 8 檔時會印出字面 null）
    }
  }
  return c.el;
}

function profExtras(P, x) {
  const list = (window.PROF_EXTRA_SECTIONS || []).filter((s) => s && typeof s.render === "function")
    .slice().sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
  return list.map((s) => {
    const c = card({ title: s.title || s.id || "其他", span: 12 });
    c.el.classList.add("prof-extra");
    c.el.dataset.extra = s.id || "";
    try {
      const node = s.render(c.body, { key: x.key, label: x.label, profile: x, site: P });
      if (node && node.nodeType) c.body.append(node);
    } catch (err) {
      c.body.replaceChildren(h("p", { class: "empty" }, `這一段繪製失敗：${err.message}`));
      console.warn(err);
    }
    return c.el;
  });
}

/* (e) 公開大事 */
function profEvents(P, x) {
  const K = x.know;
  const c = card({ title: "公開大事時間軸", span: 12, sub: "settings/knowledge/institutions.toml 的公開大事；每條附出處等級（高＝官方／法院／原始文件，中＝主要媒體，低＝轉載），查不到的標 UNVERIFIED。新聞報的年度報酬多半引知情人士，不是基金正式文件。" });
  if (!K || !K.events.length) { c.body.append(h("p", { class: "muted" }, "沒有資料。")); return c.el; }
  c.body.append(h("ol", { class: "prof-ev" }, K.events.map((e) => h("li", {}, h("b", { class: "ck-yr" }, e.year), h("span", {}, e.text),
    h("span", { class: "ck-meta" }, ...profSrc(e, "出處"))))));
  if (K.pending && K.pending.length) c.body.append(moreBox(`待查（UNVERIFIED，${K.pending.length} 條；沒有寫進上面）`, h("ul", { class: "hg-list" }, K.pending.map((p) => h("li", {}, p.text)))));
  return c.el;
}


/* ── 2026-11-26：產業比重折線（SIC）、主動買賣 vs 股價漲跌、科技股大跌時怎麼跑、波克夏整體資產配置、focus 清單 ──
   擁有者會議：「不用花時間做漂亮網頁；圖表簡單（橫軸時間、縱軸比例）」。每張圖旁邊一句規則產生的「看到什麼」（gfd/inst13f_profiles.py）。 */
const PROF_SEC_COLOR = { "ETF／基金": "var(--s12)", "科技": "var(--s1)", "通訊與網路媒體": "var(--s7)", "非必需消費": "var(--s2)", "必需消費": "var(--s4)",
  "醫療": "var(--s3)", "金融": "var(--s10)", "工業": "var(--s9)", "能源": "var(--s8)", "原物料": "var(--s6)", "公用事業": "var(--s11)", "房地產": "var(--s5)", "未分類": "var(--muted)" };
const profPP = (v) => (fin(v) ? `${v >= 0 ? "+" : "−"}${Math.abs(100 * v).toFixed(1)}` : "—");

/* 折線圖：series＝[{ key, label, color, dash, pts:[{x, v}] }]；橫軸年、縱軸比例（0 起）。圖例是按鈕，點了開關那條線（狀態存在 hidden Set）。 */
function profLines(host, series, opts = {}) {
  const hidden = new Set(opts.hidden || []);
  const plot = h("div", { class: "chart prof-lc" });
  const legend = h("div", { class: "prof-lg", role: "group", "aria-label": `${opts.label || "折線"}：點圖例開關線` });
  const draw = () => {
    const vis = series.filter((s) => !hidden.has(s.key));
    const all = series.flatMap((s) => s.pts).filter((p) => fin(p.v));
    if (!all.length) { plot.replaceChildren(h("p", { class: "muted" }, "沒有資料")); return; }
    const W = Math.max(280, plot.clientWidth || 600), H = opts.height || 220, ml = 40, mr = 10, mt = 10, mb = 24, pw = W - ml - mr, ph = H - mt - mb;
    const xs = all.map((p) => p.x), x0 = Math.min(...xs), x1 = Math.max(...xs);
    const top = Math.max(opts.cap === null ? 0 : 0.05, ...vis.flatMap((s) => s.pts).filter((p) => fin(p.v)).map((p) => p.v));
    const t = linTicks(0, opts.cap === null ? (top || 1) : Math.min(opts.cap || 1, top), 4);   // cap：縱軸上限（預設 100%；null＝不設限，例：名目可超過 100%、金額）
    const yfmt = opts.yfmt || ((v) => `${Math.round(100 * v)}%`), stp = opts.step || 1;
    const X = (x) => ml + ((x - x0) / ((x1 - x0) || 1)) * pw, Y = (v) => mt + (1 - v / (t.max || 1)) * ph;
    // 點帶季別（p.q，例：N-PORT）時，說明與橫軸用季別（2025Q2）而不是小數年份（2025.25）
    const pq = [...new Map(all.filter((p) => p.q).sort((a, b) => a.x - b.x).map((p) => [p.x, p.q])).entries()];
    const xName = (x) => (pq.find((e) => e[0] === x) || [0, String(x)])[1];
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", class: "prof-lines",
      "aria-label": `${opts.label || "折線"}：${xName(x0)}～${xName(x1)}；顯示 ${vis.map((s) => s.label).join("、") || "（全部關掉）"}` });
    for (const v of t.ticks) svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(v), y2: Y(v), class: "prof-grid" }), sv("text", { x: ml - 5, y: Y(v) + 3.5, "text-anchor": "end" }, yfmt(v)));
    const step = Math.max(1, Math.ceil((x1 - x0) / Math.max(2, Math.floor(pw / 56))));
    const yrs = [];
    for (let x = Math.ceil(x0 - 1e-9); x <= x1 + 1e-9; x += step) yrs.push(x);
    if (yrs.length < 2 && pq.length >= 2) {      // 2026-12-10：期間短到放不下兩個年份（只有幾季）就標季別，太擠就隔幾個標一個
      const every = Math.max(1, Math.ceil(pq.length / Math.max(2, Math.floor(pw / 58))));
      pq.forEach(([x, q], i) => { if (i % every === 0) svg.append(xtText(X(x), H - 6, q, W)); });
    } else for (const x of yrs) svg.append(xtText(X(x), H - 6, String(x), W));
    for (const s of vis) {
      let d = "", prev = null;
      for (const p of s.pts) { if (!fin(p.v)) { prev = null; continue; } d += `${prev != null && Math.abs(p.x - prev - stp) < 1e-6 ? "L" : "M"}${X(p.x).toFixed(1)},${Y(p.v).toFixed(1)}`; prev = p.x; }
      svg.append(sv("path", { d, class: "prof-lc-line", style: `stroke:${s.color}${s.dash ? ";stroke-dasharray:" + s.dash : ""}`, "data-key": s.key }));
      for (const p of s.pts) if (fin(p.v)) svg.append(sv("circle", { cx: X(p.x), cy: Y(p.v), r: 2.2, style: `fill:${s.color}` }));
    }
    plot.replaceChildren(svg);
  };
  legend.append(...series.map((s) => {
    const b = h("button", { class: "prof-lg-b", type: "button", "aria-pressed": String(!hidden.has(s.key)) },
      h("i", { style: `background:${s.color}` }), s.label);
    b.onclick = () => { hidden.has(s.key) ? hidden.delete(s.key) : hidden.add(s.key); b.setAttribute("aria-pressed", String(!hidden.has(s.key))); draw(); };
    return b;
  }));
  draw();
  mount(plot, draw);
  return h("div", { class: "prof-lwrap" }, legend, plot);
}

function profBasis(P) {
  const B = P.sector_basis || {};
  return h("p", { class: "cs-warn prof-persist prof-basis" }, h("b", {}, "產業分類："), B.text || "",
    B.has_sic === false ? h("b", {}, " 這個版本還沒抓 SIC 代碼（python3 -m gfd.sic --refresh），目前全部是名稱關鍵字粗分，未分類偏高。") : null);
}

/* 產業比重逐年（每家） */
function profSectors(P, x) {
  const c = card({ title: "產業比重逐年（13F 股票部位）", span: 12,
    sub: "橫軸年（年底申報）、縱軸占 13F 股票部位市值（不含選擇權）。點圖例開關線；預設顯示平均比重最高的 5 個產業與未分類。" });
  const Y = x.years.filter((r) => !r.not_q4);
  c.body.append(profBasis(P));
  if (Y.length < 2) { c.body.append(h("p", { class: "empty" }, (x.lines && x.lines.sector) || "沒有年底資料。")); return c.el; }
  const avg = {};
  for (const r of Y) for (const [k, v] of Object.entries(r.sectors)) avg[k] = (avg[k] || 0) + v / Y.length;
  const keys = Object.keys(PROF_SEC_COLOR).filter((k) => k in avg && k !== "ETF／基金");
  const top = keys.filter((k) => k !== "未分類").sort((a, b) => avg[b] - avg[a]).slice(0, 5);
  const ser = keys.map((k) => ({ key: k, label: k, color: PROF_SEC_COLOR[k], dash: k === "未分類" ? "4 3" : null, pts: Y.map((r) => ({ x: r.year, v: r.sectors[k] || 0 })) }));
  c.body.append(profSeeFold(h("p", { class: "prof-see-line" }, h("b", {}, "看到什麼："), ...emNums(x.lines.sector))),
    profLines(null, ser, { label: `${x.label} 產業比重`, hidden: keys.filter((k) => k !== "未分類" && !top.includes(k)) }));
  const last = Y[Y.length - 1], src = last.src || {};
  c.body.append(h("p", { class: "note prof-tight" }, ...emNums(`${last.year} 年：SIC 代碼對到 ${profPct((src.sic || 0) + (src.override || 0))} 的市值（其中覆寫表 ${profPct(src.override || 0, 1)}）、`
    + `ETF 關鍵字 ${profPct(src.etf || 0)}、名稱關鍵字 ${profPct(src.keyword || 0)}、未分類 ${profPct(src.none || 0)}。`)));
  // ETF vs 個股
  const ser2 = [{ key: "etf", label: "ETF／基金", color: "var(--s12)", pts: Y.map((r) => ({ x: r.year, v: r.sectors["ETF／基金"] || 0 })) },
    { key: "single", label: "個股", color: "var(--s1)", pts: Y.map((r) => ({ x: r.year, v: 1 - (r.sectors["ETF／基金"] || 0) })) }];
  c.body.append(h("h4", { class: "sub-h" }, "ETF／基金 vs 個股"), profSeeFold(h("p", { class: "prof-see-line" }, h("b", {}, "看到什麼："), ...emNums(x.lines.etf || ""))),
    profLines(null, ser2, { label: `${x.label} ETF 與個股`, height: 170 }));
  const conf = Y.filter((r) => r.confidential).map((r) => r.year);
  if (conf.length) c.body.append(h("p", { class: "cs-warn prof-persist" }, h("b", {}, "機密另報："), `${conf.join("、")} 年的原始申報註明部分持股以機密方式另報（之後的修正申報 13F-HR/A 不取），那幾年的比重不含那些持股。`));
  return c.el;
}

/* 圖（S2 組）：每個產業一列，橘＝主動買賣、藍＝股價漲跌（雙向橫條，中線＝0），灰色細條＝比重變化（dw，兩塊相加）；刻度上限沿用原表小圖的算法 */
function profDecompViz(list, mx) {
  const body = list.map(([k, v]) => {
    const flow = `${v.flow >= 0 ? "+" : "−"}${profUsd(Math.abs(v.flow))}`;
    return vizRow({ label: k, sub: `${profPct(v.w0, 1)} → ${profPct(v.w1, 1)}`, aria: `${k}：比重變化 ${profPP(v.dw)} 個百分點（主動買賣 ${profPP(v.active)}、股價漲跌 ${profPP(v.price)}）`,
      cells: [vizDivCell([{ v: v.active, text: profPP(v.active), color: VIZ.act }, { v: v.price, text: profPP(v.price), color: VIZ.px }, { v: v.dw, text: profPP(v.dw), color: "var(--ink-2)", thin: true, nolabel: true }], mx),
        h("div", { class: "viz-tot" }, h("b", {}, profPP(v.dw)), h("span", { class: "viz-sub" }, "變化"))],
      tip: () => vizTipHtml(k, [{ c: "var(--ink-2)", n: "比重變化（百分點）", v: profPP(v.dw) }, { c: VIZ.act, n: "主動買賣（百分點）", v: profPP(v.active) }, { c: VIZ.px, n: "股價漲跌（百分點）", v: profPP(v.price) },
        { c: VIZ.one, n: "比重", v: `${profPct(v.w0, 1)} → ${profPct(v.w1, 1)}` }, { c: VIZ.one, n: "淨買賣金額", v: flow }], `占前一年 ${profPP(v.flow_pct)}%`) });
  });
  return vizRove(h("div", { class: "viz viz-chart viz-dec", "data-viz": "decomp", "data-series": 3, role: "group", "aria-label": "各產業比重變化：主動買賣與股價漲跌" }, ...body));
}

/* 主動買賣 vs 股價漲跌（每家） */
function profDecomp(P, x) {
  const c = card({ title: "比重變化：主動買賣 vs 股價漲跌", span: 12,
    sub: "先分清楚比重變化是「買的」還是「漲的」。年底比前一年底；兩塊加總剛好等於比重變化。" });
  const rows = x.years.filter((r) => r.decomp && !r.not_q4 && !r.pq4);
  c.body.append(h("p", { class: "cs-warn prof-persist" }, h("b", {}, "怎麼拆："), P.decomp_rule || ""));
  if (!rows.length) { c.body.append(h("p", { class: "empty" }, "沒有連續兩年的年底申報，拆不出來。")); return c.el; }
  let year = rows[rows.length - 1].year;
  const box = h("div", {});
  const draw = () => {
    const r = rows.find((q) => q.year === year), D = r.decomp;
    const list = Object.entries(D.sectors).sort((a, b) => Math.abs(b[1].dw) - Math.abs(a[1].dw));
    const mx = Math.max(0.005, ...list.flatMap(([, v]) => [Math.abs(v.active), Math.abs(v.price), Math.abs(v.dw)]));
    const bar = (v, cls) => { const w = (50 * Math.min(1, Math.abs(v) / mx)).toFixed(1);
      return h("span", { class: "prof-db" }, h("i", { class: cls, style: v >= 0 ? `left:50%;width:${w}%` : `left:${(50 - w).toFixed(1)}%;width:${w}%` })); };
    box.replaceChildren(
      i13Select("年", rows.map((q) => [q.year, `${q.year}（比 ${q.vs}）`]), year, (k) => { year = k; draw(); }),
      profSeeFold(h("p", { class: "prof-see-line" }, h("b", {}, "看到什麼："), ...emNums(D.text || ""))),
      h("p", { class: "note prof-tight" }, ...emNums(`13F 股票部位 ${profUsd(D.v0)} → ${profUsd(D.v1)}；全部淨${D.flow >= 0 ? "買進" : "賣出"} ${profUsd(Math.abs(D.flow))}（占前一年 ${profPct(Math.abs(D.flow_pct || 0), 1)}）；`
        + `假設一整年都沒買賣，部位會變化 ${profPP(D.passive_ret)}%（股價漲跌）。`)),
      vizHow("每個產業一列（依變化幅度排序）。橘條＝主動買賣、藍條＝股價漲跌，下面的灰色細條＝兩塊相加＝比重變化（數字在最右邊）；往右＝比重變大、往左＝變小，單位百分點，尾端數字就是表裡的值。滑過看前後比重與淨買賣金額。"),
      vizLegend([{ label: "主動買賣", color: VIZ.act }, { label: "股價漲跌", color: VIZ.px }, { label: "比重變化（兩塊相加）", color: "var(--ink-2)" }]),
      profDecompViz(list, mx),
      h("p", { class: "note prof-tight" }, "單位：百分點（例：+2.0＝比重多 2 個百分點）。"),
      vizNumbers(h("div", { class: "prof-dleg" }, h("span", {}, h("i", { class: "prof-d-act" }), "主動買賣"), h("span", {}, h("i", { class: "prof-d-px" }), "股價漲跌"),
        h("span", { class: "muted" }, "（長條：左＝比重變小、右＝變大）")),
      h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-dec" },
        h("thead", {}, h("tr", {}, h("th", {}, "產業"), h("th", { class: "n" }, `${r.vs}→${r.year}`), h("th", { class: "n" }, "變化"), h("th", { class: "n" }, "主動買賣"),
          h("th", { class: "n" }, "股價漲跌"), h("th", { class: "prof-dbh" }, "圖"), h("th", { class: "n" }, "淨買賣金額"))),
        h("tbody", {}, list.map(([k, v]) => h("tr", {}, h("td", {}, k), h("td", { class: "n" }, `${profPct(v.w0, 1)} → ${profPct(v.w1, 1)}`),
          h("td", { class: "n" }, profPP(v.dw)), h("td", { class: "n" }, profPP(v.active)), h("td", { class: "n" }, profPP(v.price)),
          h("td", { class: "prof-dbc" }, bar(v.active, "prof-d-act"), bar(v.price, "prof-d-px")),
          h("td", { class: "n" }, `${v.flow >= 0 ? "+" : "−"}${profUsd(Math.abs(v.flow))}`, h("span", { class: "sub" }, `占前一年 ${profPP(v.flow_pct)}%`)))))))));
  };
  draw();
  c.body.append(box);
  const tx = rows.map((q) => q.decomp.text).filter(Boolean);
  if (tx.length > 1) c.body.append(moreBox(`每年一句（${tx.length} 年）`, h("ul", { class: "hg-list" }, tx.slice().reverse().map((t) => h("li", {}, t)))));
  return c.el;
}

/* 波克夏整體資產配置 */
function profAlloc(P, x) {
  const A = x.alloc;
  const c = card({ title: "波克夏整體資產配置（股票以外的配置）", span: 12,
    sub: "波克夏是少數整體輪廓公開的機構：10-K 年報的資產負債表。橫軸年、縱軸占「現金＋國庫券、債券、股票」三者合計。" });
  if (!A || !A.years.length) { c.body.append(h("p", { class: "empty" }, "還沒抓 SEC XBRL companyfacts（python3 -m gfd.sic --refresh，1 次請求）。")); return c.el; }
  const Y = A.years.filter((a) => fin(a.cash_pct));
  const CL = A.cash_label || "現金＋國庫券";
  const ser = [{ key: "cash", label: CL, color: "var(--s4)", pts: Y.map((a) => ({ x: a.year, v: a.cash_pct })) },
    { key: "bond", label: "債券", color: "var(--s10)", pts: Y.map((a) => ({ x: a.year, v: a.bond_pct })) },
    { key: "stock", label: "股票", color: "var(--s1)", pts: Y.map((a) => ({ x: a.year, v: a.stock_pct })) }];
  let see = "沒有同時有現金與股票的年份。";
  if (Y.length >= 2) {
    const hi = Y.reduce((m, a) => (a.cash_pct > m.cash_pct ? a : m)), f = Y[0], l = Y[Y.length - 1];
    see = `${CL}從 ${f.year} 年 ${profPct(f.cash_pct)} 到 ${l.year} 年 ${profPct(l.cash_pct)}（最高 ${hi.year} 年 ${profPct(hi.cash_pct)}）；股票 ${profPct(f.stock_pct)} → ${profPct(l.stock_pct)}。`;
  }
  c.body.append(...vizKids(A.warn ? h("p", { class: "cs-warn prof-persist" }, h("b", {}, "會改變結論的缺口："), A.warn.replace(/\*\*/g, "")) : null,
    profSeeFold(h("p", { class: "prof-see-line" }, h("b", {}, "看到什麼："), ...emNums(see))), profLines(null, ser, { label: "波克夏整體資產配置" }),
    h("p", { class: "cs-warn prof-persist" }, A.note),
    h("ul", { class: "hg-list" }, Object.keys(A.used).map((b) => h("li", {}, `${A.labels[b]}：${A.used[b].length ? A.used[b].join("、") : "找不到對應概念"}（${A.have[b].length ? `${A.have[b][0]}～${A.have[b][A.have[b].length - 1]}，${A.have[b].length} 年` : "沒有"}）`))),
    A.missing.length ? h("p", { class: "cs-warn prof-persist" }, `沒有對應概念的類別：${A.missing.map((b) => A.labels[b]).join("、")}；那一類算 0，比重會偏。`) : null));
  return c.el;
}

/* 科技股大跌：每一列的小字備註（表與圖共用同一句，限制不因為改成圖而消失） */
function profCrashSub(r) {
  return [`${r.y0}→${r.y1} 年底`, r.small ? "持股太少，不算進統計" : "", r.late ? `從 ${r.y0} 年底才有資料，錯過前一段跌幅` : "",
    r.missing.length ? `缺 ${r.missing.join("、")}` : "", r.unc1 >= 0.1 ? `未分類 ${profPct(r.unc1)}` : "",
    r.cash && r.cash.length ? `整體配置的${r.cash_label || "現金＋國庫券"} ${r.cash.map((q) => `${q.year} ${profPct(q.pct)}`).join(" → ")}` : "", r.cash_note || ""].filter(Boolean).join("；");
}

/* 圖（S2 組，2026-11-28）：每家一列＝啞鈴（科技＋通訊比重 前→後，0～100%）＋「比重變化拆兩塊」雙向橫條（主動買賣／股價漲跌，百分點）。
   持股太少（不算進統計）的列不畫圖、只留文字，免得 0%→100% 被讀成真的大動作；中間缺年份拆不出的列只畫啞鈴。數字都是表裡既有的。 */
function profCrashViz(C, rows, focus) {
  const ok = rows.filter((r) => !r.small && r.full);
  const mx = linTicks(0, 100 * Math.max(0.01, ...ok.flatMap((r) => [Math.abs(r.tech_active), Math.abs(r.tech_price)])), 2).max / 100;
  const tk = linTicks(0, 100 * Math.max(0.05, ...ok.flatMap((r) => [r.tech0, r.tech1])), 4), top = tk.max / 100, ticks = tk.ticks.map((v) => v / 100);   // 座標 0～top，top 由資料決定並標在軸上
  const head = h("div", { class: "viz-row viz-head", "aria-hidden": "true" }, h("div", {}), h("div", { class: "viz-cell" }, h("span", { class: "viz-cap" }, "科技＋通訊占 13F 股票部位"), vizDbAxis(top, ticks)),
    h("div", { class: "viz-cell" }, h("span", { class: "viz-cap" }, "比重變化拆兩塊（百分點）"), h("span", { class: "viz-cap viz-cap2" }, "← 比重變小　　比重變大 →")));
  const body = rows.map((r) => {
    const cell = (c, node) => h("div", { class: "viz-cell" }, h("span", { class: "viz-capm" }, c), node);
    const db = r.small ? vizNa("持股太少，不畫圖（不算進統計；數字在「看數字」）") : vizDumbbell(r.tech0, r.tech1, `${profPct(r.tech0)} → ${profPct(r.tech1)}`, top, ticks);
    const sp = r.small ? null : r.full ? vizDivCell([{ v: r.tech_active, text: profPP(r.tech_active), color: VIZ.act }, { v: r.tech_price, text: profPP(r.tech_price), color: VIZ.px }], mx)
      : vizNa("拆不出（中間缺年份）");
    return vizRow({ label: r.label, tag: focus.includes(r.key) ? "focus" : null, sub: profCrashSub(r), dim: r.small, aria: `${r.label}：科技＋通訊 ${profPct(r.tech0)} → ${profPct(r.tech1)}`,
      cells: [cell("科技＋通訊占 13F 股票部位", db), sp ? cell("比重變化拆兩塊（百分點）", sp) : null].filter(Boolean),
      tip: () => vizTipHtml(`${r.label}　${r.y0}→${r.y1} 年底`, [
        { c: VIZ.one, n: `科技＋通訊 ${r.y0} 年底`, v: profPct(r.tech0) }, { c: VIZ.one, n: `科技＋通訊 ${r.y1} 年底`, v: profPct(r.tech1) },
        ...(!r.small && r.full ? [{ c: VIZ.act, n: "主動買賣（百分點）", v: profPP(r.tech_active) }, { c: VIZ.px, n: "股價漲跌（百分點）", v: profPP(r.tech_price) }] : [])], profCrashSub(r)) });
  });
  return vizRove(h("div", { class: "viz viz-chart viz-crash", "data-viz": "crash", "data-series": 4, "data-period": C.id, role: "group", "aria-label": `${C.label}：科技＋通訊比重前→後與主動買賣、股價漲跌` }, head, ...body));
}

/* 科技股大跌時怎麼跑（跨機構，分頁最上面） */
function profCrash(P) {
  const c = card({ title: "科技股大跌時，機構的 13F 怎麼跑", span: 12,
    sub: "兩段科技股大跌：每家科技（＋通訊與網路媒體）比重前→後、其中主動賣了多少、主動買進最多的 3 個產業。focus 的機構排前面。" });
  c.el.classList.add("prof-crash");
  c.body.append(h("p", { class: "cs-warn prof-persist" }, h("b", {}, "限制："), P.crash_limit || ""), profBasis(P));
  const focus = P.focus || [];
  const rank = (k) => { const i = focus.indexOf(k); return i < 0 ? 99 : i; };
  for (const C of P.crash || []) {
    const ix = (P.crash_index || {})[C.id] || {};
    const idx = ["^NDX", "^GSPC"].filter((s) => ix[s]).map((s) => `${ix[s].name} ${ix[s].d0.slice(0, 4)} 年底 → ${ix[s].d1.slice(0, 4)} 年底 ${profPP(ix[s].chg)}%`);
    const rows = C.rows.slice().sort((a, b) => rank(a.key) - rank(b.key));
    c.body.append(h("h4", { class: "sub-h" }, C.label), h("p", { class: "note prof-tight" }, C.note, idx.length ? ` ${idx.join("；")}。` : "", ix["^NDX"] ? "" : "（系統沒有那斯達克日線，只列 S&P 500。）"),
      ...(rows.length ? [vizHow("每家一列。左：科技＋通訊占該家 13F 股票部位的比例（空心圓＝期初年底、實心圓＝期末年底，兩點的距離＝變了多少，軸範圍標在上面）；"
        + "右：同一個變化拆成主動買賣（橘）與股價漲跌（藍），單位百分點，往右＝比重變大、往左＝變小。"),
        vizLegend([{ label: "期初年底", kind: "ring", color: VIZ.one }, { label: "期末年底", kind: "dot", color: VIZ.one }, { label: "主動買賣", color: VIZ.act }, { label: "股價漲跌", color: VIZ.px }]),
        profCrashViz(C, rows, focus)] : []),
      profSeeFold(h("p", { class: "prof-see-line" }, h("b", {}, "看到什麼："), ...emNums(C.lead))),
      rows.length ? vizNumbers(h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-cr" },
        h("thead", {}, h("tr", {}, h("th", {}, "機構"), h("th", { class: "n" }, "科技＋通訊"), h("th", { class: "n" }, "主動"), h("th", { class: "n" }, "漲跌"),
          h("th", {}, "主動買進最多"), h("th", { class: "n" }, "13F 股票部位"), h("th", { class: "n" }, "ETF"))),
        h("tbody", {}, rows.map((r) => h("tr", { class: r.small ? "prof-nq4" : null },
          h("td", {}, r.label, focus.includes(r.key) ? h("span", { class: "tag" }, "focus") : null, h("span", { class: "sub" }, profCrashSub(r))),
          h("td", { class: "n" }, `${profPct(r.tech0)} → ${profPct(r.tech1)}`), h("td", { class: "n" }, r.full ? profPP(r.tech_active) : "拆不出"),
          h("td", { class: "n" }, r.full ? profPP(r.tech_price) : "—"),
          h("td", {}, r.buys.length ? r.buys.map((b) => `${b.sector} ${profPP(b.active)}`).join("、") : "—"),
          h("td", { class: "n" }, `${profUsd(r.eq0)} → ${profUsd(r.eq1)}`), h("td", { class: "n" }, `${profPct(r.etf0)} → ${profPct(r.etf1)}`))))))) : h("p", { class: "muted" }, "沒有機構有這一段的資料。"));
  }
  c.body.append(h("p", { class: "note prof-tight" }, "主動／漲跌單位是百分點（科技＋通訊的比重變化拆成兩塊）。多年段（2000～2002）＝逐年拆完再加總；中間缺年份的拆不出。"));
  return c.el;
}

function profPage(P, x) {
  // 2026-12-03 規格 T：五大市場卡改成分頁主卡（在收合區外面），這裡不再放
  if (!x.years.length) {
    const c = card({ title: "13F 資料", span: 12 });
    c.body.append(h("p", { class: "empty prof-nodata" }, `${x.label} 還沒有 13F 資料（快取裡沒有它的申報；主對話跑 python3 -m gfd.inst13f --refresh --only ${x.key} 之後重算）。`));
    const mix = typeof profMixCards === "function" ? profMixCards(P, x) : [];
    return [profBrief(P, x), ...mix, c.el, ...(x.key === "berkshire" && !mix.length ? [profAlloc(P, x)] : []), profEvents(P, x)];
  }
  // 2026-11-26（規格 J，25-alloc.js）：「一句話看懂」之後是總資產配置卡、持股明細（＋N-PORT 基金明細）、波克夏資產負債表（取代原本 companyfacts 的現金圖）
  const mix = typeof profMixCards === "function" ? profMixCards(P, x) : [];
  return [profBrief(P, x), ...mix, profHabits(P, x), profSectors(P, x), profDecomp(P, x),
    ...(x.key === "berkshire" && !mix.length ? [profAlloc(P, x)] : []), profRegulars(P, x), profQuarter(P, x), ...profExtras(P, x), profEvents(P, x)];
}

/* 收合區裡的卡片數（不畫就能算，給收合區標題用）；和 profPage、profCrash、profCross 的組法對齊 */
function profFoldCount(P, x) {
  const mix = P.alloc_site && x.mix ? 2 + (x.key === "berkshire" && x.bs ? 1 : 0) + ((x.holdings_meta || {}).nport_funds ? 1 : 0) : 0;
  const alloc = x.key === "berkshire" && !mix ? 1 : 0;
  const ext = (window.PROF_EXTRA_SECTIONS || []).filter((s) => s && typeof s.render === "function").length;
  const page = x.years.length ? 1 + mix + 3 + alloc + 2 + ext + 1 : 1 + mix + 1 + alloc + 1;
  return page + (P.crash ? 1 : 0) + (P.alloc_site && typeof profCross === "function" ? 1 : 0);
}

/* 收合區自己的「本頁」目錄（原本在分頁頂端；卡片都收進來了，目錄跟著收進來） */
function profFoldToc(body) {
  const old = body.querySelector(":scope > .toc");
  if (old) old.remove();
  const list = () => [...body.querySelectorAll(".card")].filter((c) => !c.parentElement.closest(".card") && c.querySelector(":scope > .card-h h3"));
  const cards = list();
  if (cards.length < 4) return;
  body.prepend(h("nav", { class: "toc", "aria-label": "本頁目錄" }, h("span", { class: "lab" }, "本頁"),
    ...cards.map((c, i) => h("button", { class: "chip", type: "button", onclick: () => { const L = list(); const t = L[i] || L[L.length - 1]; if (t) jumpTo(t); } }, cardLabel(c)))));
}

/* 打開收合區（第一次打開才畫）；回傳收合區元素 */
function profFoldOpen() {
  const d = document.querySelector("#tab-profiles details.pf5-fold");
  if (!d) return null;
  if (!d.open) d.open = true;
  if (d._draw) d._draw();
  return d;
}
/* 跳到收合區裡的某張卡（別的卡、別的分頁的「跳過去」都走這裡）：先打開收合區再捲過去；圖表量完寬度會改高度，稍後再對一次 */
function profFoldGo(sel) {
  profFoldOpen();
  const el = typeof sel === "string" ? document.querySelector(`#tab-profiles ${sel}`) : sel;
  if (!el) return false;
  // 剛畫出來的收合區很長、圖表量完寬度還會改高度：用立即捲動（平滑捲動在這種情況會停在半路），稍後再對一次；位移算法同 jumpTo
  const go = () => { const bar = document.querySelector(".tabs"); window.scrollTo({ top: Math.max(0, el.getBoundingClientRect().top + window.scrollY - (bar ? bar.getBoundingClientRect().height : 0) - 12), behavior: "auto" }); };
  go();
  el.classList.remove("gl-flash"); void el.offsetWidth; el.classList.add("gl-flash");
  setTimeout(() => { if (el.isConnected) go(); }, 450);
  return true;
}

TABS.profiles = lazyTab("profiles", (root) => {
  const P = GFD.profiles;
  if (!P || !P.institutions || !P.institutions.length) {
    root.replaceChildren(tabHead("機構檔案：大型機構的投資習性與標的"),
      h("p", { class: "empty" }, "機構檔案還沒有資料（先跑 python3 -m gfd.inst13f --profiles，再 python3 gfd.py build）。"));
    return;
  }
  const k0 = ((P.focus || []).find((k) => P.institutions.some((x) => x.key === k))) || P.institutions[0].key;
  let key = store.get("prof:inst", k0);
  if (!P.institutions.some((x) => x.key === key)) key = k0;
  // 2026-12-03 規格 T：標題 → 機構選擇 →（數字稽核一行，76-audit.js 插在選擇列後面）→ 主卡「看得到的資產類別」→ 收合區（其餘原有內容，預設關、點開才畫）
  root.replaceChildren(tabHead("機構檔案：每家看得到的資產類別", "選一家機構；「看得到」＝公開申報裡至少有一期不是 0。"));
  // focus 清單（settings/inst_focus.toml）：直接有按鈕；其餘收在「其他機構」下拉（資料不刪）
  const focus = (P.focus || []).filter((k) => P.institutions.some((x) => x.key === k));
  const fx = focus.length ? P.institutions.filter((x) => focus.includes(x.key)).sort((a, b) => focus.indexOf(a.key) - focus.indexOf(b.key)) : P.institutions;
  const others = P.institutions.filter((x) => !fx.includes(x));
  const chips = h("div", { class: "chips prof-inst", role: "group", "aria-label": "機構" });
  const main = h("div", { class: "grid pf5-main" });
  const sum = h("summary", {});
  const fbody = h("div", { class: "pf5-fold-b" });
  const fold = h("details", { class: "pf5-fold" }, sum, fbody);
  let drawn = false;
  const cur = () => P.institutions.find((x) => x.key === key);
  // 收合區內容＝原本分頁上（主卡以外）的全部東西，順序不變：分頁說明、本頁目錄、稽核明細、先看限制、科技股大跌、跨機構總表、這家的卡片、資料版本
  const drawFold = () => {
    const x = cur();
    const page = h("div", { class: "grid prof-page" });
    page.replaceChildren(...profPage(P, x));
    const crossHost = h("div", { class: "grid prof-top-grid prof-cross-grid" });     // 跨機構總表（25-alloc.js）：點機構名稱切到那一家
    if (P.alloc_site && typeof profCross === "function") crossHost.replaceChildren(profCross(P, (k) => { pick(k); jumpTo(chips, false); }));
    fbody.replaceChildren(...vizKids(
      h("p", { class: "note pf5-fold-how" }, "習性數字全部由 SEC 13F 年度申報算出（gfd/inst13f_profiles.py），描述是固定門檻產生的；策略類型、四大市場格子與公開大事來自 settings/knowledge/institutions.toml（附出處等級）。"
        + "最上面是科技股大跌時各家怎麼跑；再來是上面選的這家機構：一句話、13F 美股多頭部位上的習性、產業比重與「買的 vs 漲的」、常客標的、最新一季持股與公開大事。"),
      typeof window.profAuditFull === "function" ? window.profAuditFull() : null,
      h("div", { class: "cs-warn prof-limits prof-persist" }, h("b", {}, "先看限制（會改變結論）："), h("ul", {}, P.limits.map((t) => h("li", {}, t)))),
      P.crash ? h("div", { class: "grid prof-top-grid" }, profCrash(P)) : null,
      P.alloc_site && typeof profCross === "function" ? crossHost : null,
      page,
      h("p", { class: "note" }, `資料版本 ${P.version}、產出 ${P.built}。Markdown 全文：python3 -m gfd.inst13f --profiles --md。`)));
    profFoldToc(fbody);
    drawn = true;
  };
  fold._draw = () => { if (!drawn) drawFold(); };
  fold.addEventListener("toggle", () => { if (fold.open && !drawn) drawFold(); });
  const pick = (k) => { if (k === key) return; key = k; store.set("prof:inst", key); draw(); };
  const draw = () => {
    const sel = others.length ? h("select", { class: "i13-sel prof-other", "aria-label": "其他機構", onchange: (e) => e.target.value && pick(e.target.value) },
      h("option", { value: "", selected: others.some((x) => x.key === key) ? null : "" }, `其他機構（${others.length}）`),
      others.map((x) => h("option", { value: x.key, selected: x.key === key ? "" : null }, x.label))) : null;
    chips.replaceChildren(h("span", { class: "lab" }, "機構"), ...fx.map((x) => h("button", { class: "chip", type: "button", "aria-pressed": String(x.key === key),
      onclick: () => pick(x.key) }, x.label)), sel ? h("label", { class: "i13-pick prof-other-l" }, sel) : null);
    const x = cur();
    const five = typeof profFiveCards === "function" ? profFiveCards(P, x) : [];
    main.replaceChildren(...(five.length ? five : [h("p", { class: "empty" }, `${x.label} 這個版本沒有資產類別資料（先跑 python3 gfd.py analyze）。`)]));
    sum.textContent = `更多資料：持股明細、空單、N-PORT 基金明細、投資習性、大事紀、跨機構比較（共 ${profFoldCount(P, x)} 張卡）`;
    drawn = false;                       // 換機構：收合區開著就重畫，關著就清空（下次打開才畫）
    if (fold.open) drawFold(); else fbody.replaceChildren();
  };
  root.append(chips, main, fold);
  profSeeWatch(root);                    // 別的檔畫進這個分頁的「看到什麼」（掛件、稽核橫條）畫出來就收起來；這個檔與 25／26 畫的已經直接包好
  draw();
});
