/* 沙盤推演的「推演紀錄」檢視（2026-10-13）：把沙盤推演帳本（gfd/scenario_ledger.py）的每一筆推論畫成流程圖，比試算表直覺。
   使用者說「用系統級的流程圖來表達原因」「要不試試看也做成網頁版比較直覺」。
   資料：scenario.sc_ledger.rows.events／rows.assets（逐列）、batch_list、chains、stats、codes（摘要，跟著沙盤推演那包延後下載，和預測帳本同一包）。
   版面（數字先、說明點開；會改變結論的限制常駐，不收進點開）：
   開頭一行（批數、未到期、已結算筆數）→ 常駐可信度（回測示範輸給「永遠猜最常見結果」；已結算 > 0 時改顯示各面與綜合的命中率對照基準）
   → 篩選（類型、期間、狀態、批次，記在 localStorage）→ 事件卡（傳導鏈流程圖）與資產卡（四面 → 投票 → 判斷 → 幅度的決策流程圖）
   → 下載（沿用 69-ledger.js 的 scLedgerLinks）。卡片預設收成一列摘要，點開才畫流程圖；每一區的第一張預設展開。
   事件的流程圖節點取自事件列的 flow 文字（「鏈：日圓套利平倉｜日本利率上升 ✓ → 日圓轉強 ✓ → 美股下跌 ◎ 30%（平常 38%） → …」，
   gfd/scenario_ledger.py 的 parse_flow 用同一個文法並有自測）；flow 缺時退回該批的傳導鏈現況（chains），再沒有就只列事實。
   對錯標記（✓／✗／不判）用 accent／warn／灰，不用紅綠：台股慣例紅漲綠跌，紅綠會被讀成好壞。 */

const RC_FILTER_KEY = "rcFilter";
const RC_DEFAULT = { type: "all", h: "all", status: "all", batch: "all" };
const RC_GROUP_ORDER = ["比平常更可能", "比平常更不可能", "差距不到 5 點", "無資料"];
const RC_EV_VIEW = { "比平常更可能": ["pill-up", "↑ 比平常更可能"], "比平常更不可能": ["pill-down", "↓ 比平常更不可能"], "差距不到 5 點": ["fc-flat", "＝ 差不多"], "無資料": ["fc-flat", "無資料"] };
const RC_JUDGE = { "漲": ["up", "▲", "pill-up"], "跌": ["down", "▼", "pill-down"], "持平": ["flat", "—", "fc-flat"] };
const RC_FACES = [["macro", "總經面"], ["chain", "產業鏈面"], ["analog", "歷史類比面"], ["level", "位階面"]];
const RC_MARK = { "✓": "on", "◎": "here", "○": "off" };
const RC_STATE_WORD = { on: "已成立", here: "本筆推演", off: "還沒" };
const RC_SEG = /^(.*) ([✓◎○])(?: (-?[\d.]+)%（平常 (-?[\d.]+)%）)?$/;
const RC_WAVE = /^下一波訊號：(.*?) → (.*) ◎(?: (-?[\d.]+)%（平常 (-?[\d.]+)%）)?$/;
const RC_DONE = "已結算";

const rcTx = (v) => (fin(v) ? String(+v.toFixed(2)) : "—");          // 30 → "30"、37.5 → "37.5"（和 flow 文字、簡表同一種寫法）
const rcPct = (v) => (fin(v) ? `${rcTx(v)}%` : "—");
const rcSg = (v) => fmtSigned(v, 2, "%");
const rcJ = (j) => RC_JUDGE[j] || null;

const rcData = (S) => {
  const L = S && S.sc_ledger;
  return L && L.rows && Array.isArray(L.rows.events) && Array.isArray(L.rows.assets) && (L.rows.events.length || L.rows.assets.length) ? L : null;
};

/* ── 流程文字 → 節點 ── */
function rcParseFlow(flow) {
  if (typeof flow !== "string") return null;
  const num = (x) => (x == null ? null : Number(x));
  const w = RC_WAVE.exec(flow);
  if (w) return { label: "下一波訊號", wave: true, nodes: [{ name: w[1], mark: "✓", prob: null, base: null }, { name: w[2], mark: "◎", prob: num(w[3]), base: num(w[4]) }] };
  const i = flow.indexOf("｜");
  if (!flow.startsWith("鏈：") || i < 0) return null;
  const nodes = [];
  for (const seg of flow.slice(i + 1).split(" → ")) {
    const s = RC_SEG.exec(seg);
    if (!s) return null;
    nodes.push({ name: s[1], mark: s[2], prob: num(s[3]), base: num(s[4]) });
  }
  return { label: flow.slice(2, i), wave: false, nodes };
}
// 事件列的流程：先用自己的 flow；沒有就退回該批的傳導鏈現況（◎ 在那裡只代表「可能發生的下一步」，改成只有這一列的事件是 ◎）
function rcEventFlow(r, L) {
  const p = rcParseFlow(r.flow);
  if (p && p.nodes.length) return Object.assign(p, { src: "flow" });
  const c = ((L.chains && L.chains[r.batch]) || []).find((x) => x && x.name === r.chain);
  if (!c) return null;
  const nodes = [];
  for (const seg of String(c.flow).split(" → ")) {
    const s = RC_SEG.exec(seg);
    if (!s) return null;
    nodes.push({ name: s[1], mark: s[2] === "✓" ? "✓" : s[1] === r.plain ? "◎" : "○", prob: null, base: null });
  }
  const me = nodes.find((n) => n.mark === "◎");
  if (!me) return null;
  me.prob = fin(r.prob) ? r.prob : null;
  me.base = fin(r.base) ? r.base : null;
  return { label: c.name, wave: false, nodes, src: "chains" };
}

/* ── 篩選 ── */
function rcLoadFilter(L) {
  const f = Object.assign({}, RC_DEFAULT, store.get(RC_FILTER_KEY, {}) || {});
  const ids = (L.batch_list || []).map((b) => b.id);
  if (!["all", "event", "asset"].includes(f.type)) f.type = "all";
  if (![ "all", 3, 6, 12 ].includes(f.h)) f.h = "all";
  if (!["all", "pending", "done"].includes(f.status)) f.status = "all";
  if (f.batch !== "all" && !ids.includes(f.batch)) f.batch = "all";
  return f;
}
const rcHz = (r) => (r.H != null ? r.H : r.h);
const rcDone = (r) => r.status === RC_DONE;
function rcMatch(f, r) {
  if (f.h !== "all" && rcHz(r) !== f.h) return false;
  if (f.status === "pending" && rcDone(r)) return false;
  if (f.status === "done" && !rcDone(r)) return false;
  if (f.batch !== "all" && r.batch !== f.batch) return false;
  return true;
}

/* ── 對錯標記：✓ accent、✗ warn、不判 灰（不用紅綠） ── */
function rcOk(w) {
  if (!w) return null;
  const [cls, t] = w === "對" ? ["ok", "✓"] : w === "錯" ? ["bad", "✗"] : ["na", "不判"];
  return h("span", { class: `rc-ok ${cls}`, title: w === "不判" ? "這一面沒有訊號，不判對錯" : `這一面判斷${w}`, "aria-label": w === "不判" ? "不判" : `判斷${w}` }, t);
}

/* ── 事件：傳導鏈流程圖 ── */
function rcFlowEl(r, L) {
  const fl = rcEventFlow(r, L);
  if (!fl) return h("p", { class: "muted rc-noflow" }, "這一筆沒有記錄傳導鏈流程。");
  const tone = r.group === "比平常更可能" ? "up" : r.group === "比平常更不可能" ? "down" : "";
  const kids = [];
  fl.nodes.forEach((n, i) => {
    const st = RC_MARK[n.mark] || "off";
    if (i) kids.push(h("li", { class: "rc-ar", "aria-hidden": "true" }));
    kids.push(h("li", { class: `rc-node ${st}`, "data-state": st, "data-mark": n.mark },
      h("span", { class: "rc-nh" }, h("span", { class: "rc-mk", "aria-hidden": "true" }, n.mark), h("span", { class: "rc-st" }, RC_STATE_WORD[st])),
      h("span", { class: "rc-nm" }, n.name),
      st === "here" && fin(n.prob) ? h("span", { class: "rc-pv" }, h("b", { class: tone }, rcPct(n.prob)), h("span", { class: "rc-pb" }, fin(n.base) ? `平常 ${rcPct(n.base)}` : "")) : null));
  });
  return h("div", { class: "rc-flowbox" },
    h("div", { class: "rc-cap" }, h("b", {}, fl.wave ? "下一波訊號" : `傳導鏈：${fl.label}`), h("span", { class: "rc-legend" },
      h("span", { class: "rc-lg on" }, "✓ 已成立"), h("span", { class: "rc-lg here" }, "◎ 本筆推演"), h("span", { class: "rc-lg off" }, "○ 還沒"))),
    h("ol", { class: "rc-flow", "aria-label": `${fl.label}的傳導流程，${fl.nodes.length} 個節點` }, kids));
}

function rcEventFacts(r) {
  const kv = (l, v) => (v == null || v === "" ? null : h("div", { class: "rc-kv" }, h("span", { class: "rc-kl" }, l), h("b", {}, v)));
  return h("div", { class: "rc-facts" },
    kv("期限", `${r.H} 個月內`), kv("到期月份", r.due), kv("前導事件", r.after), kv("門檻原文", r.label),
    kv("歷史段數", fin(r.n_episodes) ? `${r.n_episodes} 段${fin(r.n_months) ? `（${r.n_months} 個月）` : ""}` : "—"),
    kv("中位等待", fin(r.wait) ? `第 ${rcTx(r.wait)} 個月` : "—"));
}
function rcCodeChips(codes, defs) {
  return h("span", { class: "rc-codes" }, String(codes || "").split("|").filter(Boolean).map((c) =>
    h("span", { class: `rc-code${c === "OK" ? " ok" : c === "NA" ? " na" : " bad"}`, "data-code": c, title: (defs && defs[c]) || "" }, c)));
}
function rcEventResult(r, L) {
  if (!rcDone(r)) return h("p", { class: "rc-pending" }, `未到期：${r.due} 之後系統自動對答案，結果會顯示在這裡。`);
  const happened = r.happened === "是";
  return h("div", { class: "rc-result" },
    h("div", { class: "rc-rline" }, h("span", { class: "rc-rl" }, "到期結果"),
      h("span", { class: `pill ${happened ? "pill-neutral" : "fc-flat"} rc-happened` }, happened ? "有發生" : "沒發生"),
      happened && r.hit_month ? h("span", { class: "rc-rm" }, `發生月份 ${r.hit_month}`) : null,
      rcCodeChips(r.codes, (L.codes || {}).events)),
    r.diag ? h("p", { class: "rc-diag" }, h("b", {}, "問題出在哪："), r.diag) : null);
}
function rcEventDetail(r, L) {
  return h("div", { class: "rc-detail" }, rcFlowEl(r, L), rcEventFacts(r), rcEventResult(r, L));
}

/* ── 資產：決策流程圖（四面 → 投票 → 判斷 → 幅度；已結算再接「實際」） ── */
function rcFace(r, key, name) {
  const j = r["j_" + key], tone = rcJ(j), ok = rcDone(r) ? rcOk(r["ok_" + key]) : null;
  const none = !tone;                              // 無訊號（或沒有這一面）
  let est = null, note = r["n_" + key] || null;
  if (key === "chain") {
    const ev = r.chain_event;
    est = ev && fin(r.chain_prob) ? h("span", { class: "rc-ev" }, h("b", {}, ev), ` ${rcPct(r.chain_prob)}（平常 ${rcPct(r.chain_base)}）`) : null;
    note = ev && fin(r.f_chain) ? `${r.chain_name ? `鏈：${r.chain_name}・` : ""}機率比平常${r.f_chain >= 0 ? "高" : "低"} ${rcTx(Math.abs(r.f_chain))} 點${none ? "，差距不到 5 點" : ""}` : "這個資產在傳導鏈上沒有對應的事件";
  } else if (fin(r["f_" + key])) {
    est = h("span", { class: `rc-est ${tone ? tone[0] : "flat"}` }, rcSg(r["f_" + key]));
  }
  return h("div", { class: `rc-face ${none ? "none" : tone[0]}`, "data-face": key, "data-j": j || "無訊號" },
    h("div", { class: "rc-fh" }, h("span", { class: "rc-fn" }, name), ok),
    h("div", { class: "rc-fv" }, none ? h("span", { class: "rc-sg flat" }, "無訊號") : h("span", { class: `rc-sg ${tone[0]}` }, `${tone[1]} ${j}`), est),
    note ? h("div", { class: "rc-fnote" }, note) : null);
}
function rcStrip(r) {
  if (!fin(r.lo) || !fin(r.hi)) return null;
  const band = fin(r.band) ? r.band : null, act = rcDone(r) && fin(r.actual) ? r.actual : null;
  const pts = [r.lo, r.hi, 0, r.pred, band == null ? null : -band, band, act].filter(fin);
  let a = Math.min(...pts), b = Math.max(...pts);
  const pad = (b - a) * 0.07 || 1;
  a -= pad; b += pad;
  const x = (v) => ((v - a) / (b - a)) * 100;
  const at = (v) => `left:${x(v).toFixed(2)}%`;
  return h("div", { class: "rc-strip", role: "img",
    "aria-label": `80% 結果區間 ${rcSg(r.lo)}～${rcSg(r.hi)}，預測 ${fin(r.pred) ? rcSg(r.pred) : "—"}${band == null ? "" : `，持平帶 ±${rcTx(band)}%`}${act == null ? "" : `，實際 ${rcSg(act)}`}` },
    band == null ? null : h("i", { class: "rc-s-flat", style: `left:${x(-band).toFixed(2)}%;width:${(x(band) - x(-band)).toFixed(2)}%`, title: `持平帶 ±${rcTx(band)}%` }),
    h("i", { class: "rc-s-range", style: `left:${x(r.lo).toFixed(2)}%;width:${(x(r.hi) - x(r.lo)).toFixed(2)}%`, title: "80% 結果區間" }),
    h("i", { class: "rc-s-zero", style: at(0) }),
    fin(r.pred) ? h("i", { class: "rc-s-pred", style: at(r.pred), title: `預測 ${rcSg(r.pred)}` }) : null,
    act == null ? null : h("i", { class: `rc-s-act ${r.in_band === "是" ? "in" : "out"}`, style: at(act), title: `實際 ${rcSg(act)}` }));
}
function rcDecision(r) {
  const J = rcJ(r.comp), done = rcDone(r);
  const ar = (cls) => h("div", { class: `rc-ar${cls ? " " + cls : ""}`, "aria-hidden": "true" });
  const faces = h("div", { class: "rc-faces", role: "group", "aria-label": "四個面的判斷" }, RC_FACES.map(([k, nm]) => rcFace(r, k, nm)));
  const votes = h("div", { class: "rc-box rc-vote", "data-up": r.v_up ?? 0, "data-flat": r.v_flat ?? 0, "data-down": r.v_down ?? 0 },
    h("div", { class: "rc-bh" }, "投票"),
    h("div", { class: "rc-votes" }, h("span", { class: "up" }, "漲 ", h("b", {}, r.v_up ?? 0)), h("span", { class: "flat" }, "平 ", h("b", {}, r.v_flat ?? 0)), h("span", { class: "down" }, "跌 ", h("b", {}, r.v_down ?? 0))),
    r.agree ? h("div", { class: "rc-bn" }, r.agree) : null);
  const cp = fin(r.cp_up) || fin(r.cp_down)
    ? `綜合機率 P漲 ${rcPct(r.cp_up)}／P跌 ${rcPct(r.cp_down)}${r.cp_n ? `（${r.cp_n} 面平均）` : ""}${rcJ(r.cp_j) ? ` → ${r.cp_j}` : ""}` : null;
  const judge = h("div", { class: "rc-box rc-judge", "data-j": r.comp || "" },
    h("div", { class: "rc-bh" }, "綜合判斷", done ? rcOk(r.comp_ok) : null),
    h("div", { class: "rc-jv" }, J ? h("span", { class: `pill ${J[2]}` }, `${J[1]} ${r.comp}`) : h("span", { class: "muted" }, "—")),
    cp ? h("div", { class: "rc-bn" }, cp) : null);
  const mag = h("div", { class: "rc-box rc-mag" },
    h("div", { class: "rc-bh" }, "幅度"),
    h("div", { class: `rc-mv ${fin(r.pred) ? (r.pred > 0 ? "up" : r.pred < 0 ? "down" : "flat") : "flat"}` }, fin(r.pred) ? rcSg(r.pred) : "—", h("span", { class: "rc-mu" }, " 預測")),
    fin(r.lo) && fin(r.hi) ? h("div", { class: "rc-bn" }, `80% 區間 ${rcSg(r.lo)}～${rcSg(r.hi)}`) : null,
    rcStrip(r),
    fin(r.band) ? h("div", { class: "rc-bn" }, `持平帶 ±${rcTx(r.band)}%`) : null);
  return h("div", { class: "rc-decbox" },
    h("div", { class: "rc-dec" }, faces, ar("merge"), votes, ar(), judge, ar(), mag),
    done ? rcActual(r) : null);
}
function rcActual(r) {
  const A = rcJ(r.actual_cls), yes = (v) => (v === "是" ? "是" : v === "否" ? "否" : "—");
  return h("div", { class: "rc-actrow" },
    h("div", { class: "rc-ar down", "aria-hidden": "true" }),
    h("div", { class: "rc-box rc-actual", "data-cls": r.actual_cls || "" },
      h("div", { class: "rc-bh" }, "實際（到期）"),
      h("div", { class: "rc-av" }, fin(r.actual) ? h("b", { class: A ? A[0] : "flat" }, rcSg(r.actual)) : "—",
        A ? h("span", { class: `pill ${A[2]}` }, `${A[1]} ${r.actual_cls}`) : null,
        h("span", { class: "rc-judged" }, "綜合判斷", rcOk(r.comp_ok))),
      h("div", { class: "rc-bn" }, `落在 80% 結果區間：${yes(r.in_band)}${r.chain_hit ? `・產業鏈事件${r.chain_hit === "是" ? "有發生" : "沒發生"}` : ""}`)));
}
function rcAssetFacts(r) {
  const kv = (l, v) => (v == null || v === "" ? null : h("div", { class: "rc-kv" }, h("span", { class: "rc-kl" }, l), h("b", {}, v)));
  return h("div", { class: "rc-facts" },
    kv("期間", `${r.h} 個月`), kv("到期月份", r.due), kv("平常", fin(r.base) ? rcSg(r.base) : null),
    kv("持平帶", fin(r.band) ? `±${rcTx(r.band)}%${fin(r.sigma) ? `（σ ${rcTx(r.sigma)}%×0.43）` : ""}` : null));
}
function rcAssetResult(r, L) {
  if (!rcDone(r)) return h("p", { class: "rc-pending" }, `未到期：${r.due} 之後系統自動對答案，四面各自的對錯與問題出在哪一面會顯示在這裡。`);
  return h("div", { class: "rc-result" },
    h("div", { class: "rc-rline" }, h("span", { class: "rc-rl" }, "問題代碼"), rcCodeChips(r.codes, (L.codes || {}).assets)),
    r.diag ? h("p", { class: "rc-diag" }, h("b", {}, "問題出在哪："), r.diag) : null);
}
function rcAssetDetail(r, L) {
  return h("div", { class: "rc-detail" }, rcDecision(r), rcAssetFacts(r), rcAssetResult(r, L));
}

/* ── 卡片：一列摘要，點開才畫流程圖 ── */
function rcStatus(r) {
  if (!rcDone(r)) return h("span", { class: "pill rc-state fc-flat" }, "未到期");
  if (r.H != null) {                                // 事件：有發生／沒發生；顏色看是不是和當初的提示一致
    const cls = r.codes === "OK" ? "pill-ok" : r.codes === "NA" ? "pill-neutral" : "pill-meh";
    return h("span", { class: `pill rc-state ${cls}` }, r.happened === "是" ? "有發生" : "沒發生");
  }
  return h("span", { class: `pill rc-state ${r.comp_ok === "對" ? "pill-ok" : "pill-meh"}` }, `已結算・${r.comp_ok || "—"}`);
}
function rcCard(r, kind, L, open) {
  const ev = kind === "event";
  const view = ev ? RC_EV_VIEW[r.group] || RC_EV_VIEW["無資料"] : null;
  const J = ev ? null : rcJ(r.comp);
  const sum = h("summary", { class: "rc-sum" },
    h("span", { class: "rc-t" },
      h("span", { class: "rc-name" }, ev ? r.plain || r.label : r.name),
      h("span", { class: "rc-sub" }, ev ? `${r.chain || "—"}・${r.H} 個月內` : `${r.h} 個月`)),
    ev ? h("span", { class: `pill ${view[0]} rc-view` }, view[1])
      : h("span", { class: `pill ${J ? J[2] : "fc-flat"} rc-view` }, J ? `${J[1]} ${r.comp}` : "—"),
    ev ? h("span", { class: "rc-big" }, h("b", {}, rcPct(r.prob)), h("span", { class: "rc-bsub" }, `平常 ${rcPct(r.base)}`))
      : h("span", { class: "rc-big" }, h("b", { class: fin(r.pred) ? (r.pred > 0 ? "up" : r.pred < 0 ? "down" : "flat") : "flat" }, fin(r.pred) ? rcSg(r.pred) : "—"),
        h("span", { class: "rc-bsub" }, fin(r.lo) && fin(r.hi) ? `80% 區間 ${rcSg(r.lo)}～${rcSg(r.hi)}` : "")),
    h("span", { class: "rc-due" }, `到期 ${r.due}`),
    rcStatus(r));
  const det = h("details", { class: `rc-item ${ev ? "rc-ev" : "rc-as"}`, "data-id": r.id, open: !!open }, sum);
  let built = false;
  const build = () => { if (built) return; built = true; det.append(ev ? rcEventDetail(r, L) : rcAssetDetail(r, L)); };
  if (open) build();
  det.addEventListener("toggle", () => { if (det.open) build(); });
  return det;
}

/* ── 排序與分組 ── */
function rcSorted(L, kind, f) {
  const rank = new Map((L.batch_list || []).map((b, i) => [b.id, i]));
  const br = (r) => (rank.has(r.batch) ? rank.get(r.batch) : -1);
  const rows = (kind === "event" ? L.rows.events : L.rows.assets).filter((r) => rcMatch(f, r));
  if (kind === "event") {
    const go = (r) => { const i = RC_GROUP_ORDER.indexOf(r.group); return i < 0 ? 9 : i; };
    return rows.slice().sort((a, b) => br(b) - br(a) || go(a) - go(b) || Math.abs(b.gap || 0) - Math.abs(a.gap || 0) || a.H - b.H || (a.id < b.id ? -1 : 1));
  }
  const srank = new Map();
  L.rows.assets.forEach((r) => { if (!srank.has(r.sid)) srank.set(r.sid, srank.size); });
  return rows.slice().sort((a, b) => br(b) - br(a) || a.h - b.h || srank.get(a.sid) - srank.get(b.sid) || (a.id < b.id ? -1 : 1));
}
function rcGroups(rows, kind, multiBatch) {
  const out = [];
  for (const r of rows) {
    const key = `${r.batch}|${kind === "event" ? r.group : r.h}`;
    let g = out.find((x) => x.key === key);
    if (!g) out.push(g = { key, batch: r.batch, k: kind === "event" ? r.group : r.h, rows: [] });
    g.rows.push(r);
  }
  return out.map((g) => {
    const pre = multiBatch ? `${g.batch}・` : "";
    if (kind === "event") return Object.assign(g, { title: `${pre}${g.k || "無資料"}`, sub: `${g.rows.length} 筆` });
    const cnt = { 漲: 0, 持平: 0, 跌: 0 };
    g.rows.forEach((r) => { if (cnt[r.comp] != null) cnt[r.comp]++; });
    return Object.assign(g, { title: `${pre}${g.k} 個月`, sub: `${g.rows.length} 筆：漲 ${cnt["漲"]}・持平 ${cnt["持平"]}・跌 ${cnt["跌"]}` });
  });
}

/* ── 常駐可信度與命中率對照 ── */
function rcCounts(L) {
  const all = L.rows.events.concat(L.rows.assets);
  const done = all.filter(rcDone).length, pend = all.length - done;
  const due = all.filter((r) => !rcDone(r) && r.due).map((r) => r.due).sort();
  return { batches: (L.batch_list || []).length || L.batches || 0, pend, done, total: all.length, first: due[0] || null,
    doneA: L.rows.assets.filter(rcDone).length, doneE: L.rows.events.filter(rcDone).length };
}
function rcStatsTable(L) {
  const S = L.stats || {}, objs = (S.assets && S.assets.objs) || [];
  const th = (t, n, title) => h("th", { class: n ? "n" : null, title: title || null }, t);
  const rows = objs.map((o) => {
    const worse = o.n && fin(o.rate) && fin(o.maj) && o.rate < o.maj;
    return h("tr", { "data-key": o.key },
      h("td", {}, h("b", {}, o.name), o.n && o.n < 30 ? h("span", { class: "fc-flag soft" }, "判定數 < 30 勿過度解讀") : null, worse ? h("span", { class: "fc-flag" }, "沒有贏過永遠猜最常見") : null),
      h("td", { class: "n rc-st-n" }, o.n ? String(o.n) : "—"),
      h("td", { class: "n rc-st-rate" }, o.n ? rcPct(o.rate) : "—"),
      h("td", { class: "n rc-st-maj" }, o.n ? rcPct(o.maj) : "—"),
      h("td", { class: "n rc-st-gap" }, o.n && fin(o.rate) && fin(o.maj) ? fmtSigned(o.rate - o.maj, 1) : "—"));
  });
  const E = S.events;
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data rc-stats" },
    h("thead", {}, h("tr", {}, th("資產推演（全部期間合併）"), th("判定數", 1, "有訊號的判定筆數（無訊號的面不算）"), th("命中率", 1),
      th("永遠猜最常見", 1, "把每一筆都猜成實際最常出現的那一類（漲／持平／跌）的命中率，是對照基準；命中率要贏過它才算有本事"), th("差（點）", 1))),
    h("tbody", {}, rows,
      E && E.n ? h("tr", { "data-key": "events" }, h("td", {}, h("b", {}, "事件推演（比平常更可能／更不可能）"),
        E.n < 30 ? h("span", { class: "fc-flag soft" }, "判定數 < 30 勿過度解讀") : null,
        fin(E.brier) && fin(E.brier_base) ? h("span", { class: "rc-sub" }, `Brier ${rcTx(E.brier)}，平常 ${rcTx(E.brier_base)}（越低越準）`) : null),
        h("td", { class: "n rc-st-n" }, String(E.n)), h("td", { class: "n rc-st-rate" }, rcPct(E.rate)), h("td", { class: "n" }, "—"), h("td", { class: "n" }, "—")) : null)));
}
function rcCredCard(L) {
  const N = rcCounts(L);
  const c = card({ title: "可信度（常駐）", span: 12 });
  c.el.classList.add("rc-cred");
  c.body.append(h("p", { class: "sc-banner t-meh rc-banner" }, h("b", {}, "先看這個："),
    "回測示範（一批、樣本極小）多數期間輸給「永遠猜最常見結果」，請把它當研究紀錄，不是投資建議。"));
  if (N.done > 0) {
    c.body.append(h("p", { class: "rc-stathead" }, h("b", {}, `已結算 ${N.done} 筆（資產 ${N.doneA}、事件 ${N.doneE}）：各面與綜合的命中率，對照「永遠猜最常見結果」`),
      "。每一列的判定數少，差距要對照隨機誤差；單一批次不能證明有沒有本事。"), rcStatsTable(L));
  } else {
    c.body.append(h("p", { class: "rc-nodone" }, `目前沒有已結算的筆數${N.first ? `（最早 ${N.first} 到期）` : ""}。到期後這裡會顯示各面與綜合的命中率，並對照「永遠猜最常見結果」。`));
  }
  return c;
}

/* ── 篩選列 ── */
function rcFilterBar(L, f, onChange) {
  const bar = h("div", { class: "rc-filter" });
  const batches = (L.batch_list || []).slice().reverse();
  const groups = [
    ["type", "類型", [["all", "全部"], ["event", "事件"], ["asset", "資產"]]],
    ["h", "期間", [["all", "全部"], [3, "3 個月"], [6, "6 個月"], [12, "12 個月"]]],
    ["status", "狀態", [["all", "全部"], ["pending", "未到期"], ["done", "已結算"]]],
    ["batch", "批次", [["all", "全部"], ...batches.map((b) => [b.id, b.id])]],
  ];
  const draw = () => bar.replaceChildren(...groups.map(([k, lab, opts]) => h("div", { class: "chips rc-fg", role: "group", "aria-label": lab, "data-g": k },
    h("span", { class: "lab" }, lab),
    ...opts.map(([v, t]) => h("button", { class: "chip", type: "button", "data-v": String(v), "aria-pressed": String(f[k] === v),
      onclick: () => { if (f[k] === v) return; f[k] = v; store.set(RC_FILTER_KEY, f); draw(); onChange(); } }, t)))));
  draw();
  return bar;
}

/* ── 紀錄卡（篩選＋事件區＋資產區） ── */
function rcRecordCard(L) {
  const f = rcLoadFilter(L);
  const c = card({ title: "推演紀錄", span: 12,
    sub: "每筆預設收成一列摘要，點開看流程圖；每一區的第一張預設展開。事件＝「可能會發生什麼」的每件事（看傳導鏈走到哪一步）；資產＝每個資產 × 3／6／12 個月（四個面各自判斷，投票綜合）。" });
  c.el.classList.add("rc-card");
  const count = h("p", { class: "fc-count rc-count", role: "status" });
  const host = h("div", { class: "rc-lists" });
  const multi = (L.batch_list || []).length > 1;
  const sec = (title, sub, groups, kind, L2) => h("section", { class: `rc-sec rc-sec-${kind}`, "data-kind": kind },
    h("h4", { class: "rc-sech" }, title, h("span", { class: "rc-secsub" }, sub)),
    ...groups.flatMap((g, gi) => [h("div", { class: "rc-grp", "data-k": String(g.k) }, h("b", {}, g.title), h("span", { class: "sub" }, g.sub)),
      ...g.rows.map((r, i) => rcCard(r, kind, L2, gi === 0 && i === 0))]));
  const redraw = () => {
    const evAll = f.type === "asset" ? [] : rcSorted(L, "event", f), asAll = f.type === "event" ? [] : rcSorted(L, "asset", f);
    const total = (f.type === "asset" ? 0 : L.rows.events.length) + (f.type === "event" ? 0 : L.rows.assets.length);
    count.textContent = `顯示 ${evAll.length + asAll.length}／${total} 筆（事件 ${evAll.length}、資產 ${asAll.length}）`;
    const kids = [];
    if (f.type !== "asset") kids.push(evAll.length ? sec(`事件推演（${evAll.length} 筆）`, "機率對照「平常」，主體是傳導鏈走到哪一步", rcGroups(evAll, "event", multi), "event", L)
      : h("p", { class: "empty rc-empty", "data-kind": "event" }, "沒有符合條件的事件。"));
    if (f.type !== "event") kids.push(asAll.length ? sec(`資產推演（${asAll.length} 筆）`, "四個面 → 投票 → 綜合判斷 → 幅度", rcGroups(asAll, "asset", multi), "asset", L)
      : h("p", { class: "empty rc-empty", "data-kind": "asset" }, "沒有符合條件的資產推演。"));
    host.replaceChildren(...kids);
  };
  c.body.append(rcFilterBar(L, f, redraw), count, host);
  redraw();
  return c;
}

/* ── 下載：沿用預測帳本的下載區（69-ledger.js 的 scLedgerLinks，精簡版）＋試算表一句話 ── */
function rcDownloadCard() {
  const c = card({ title: "下載", span: 12 });
  c.el.classList.add("rc-dl");
  c.body.append(scLedgerLinks(true) || h("p", { class: "muted" }, "尚未產生下載檔。"),
    h("p", { class: "note rc-dl-note" }, "真實結果的人工紀錄請用試算表（網站是靜態頁，無法儲存輸入）。"));
  return c;
}

const RECORD_VIEW = lazyTab("scenario", (root) => {
  const S = A.scenario, L = rcData(S);
  if (!L) {
    root.replaceChildren(tabHead("推演紀錄", null));
    root.append(h("p", { class: "empty" }, "尚未產生沙盤推演帳本的逐列資料，請執行 python3 gfd.py analyze"));
    return;
  }
  const N = rcCounts(L);
  const lead = `這是推演的紀錄：每個資料月份一批，到期後系統自動對答案。目前 ${N.batches} 批、${N.pend} 筆未到期、${N.done} 筆已結算。`;
  root.replaceChildren(tabHead("推演紀錄：每一筆推論怎麼來的，用流程圖看",
    "事件推演的主體是傳導鏈：已成立（✓）的節點、這一筆推演的節點（◎，附機率與平常）、還沒發生（○）的節點。資產推演的主體是決策流程：總經、產業鏈、歷史類比、位階四個面各自判斷漲／持平／跌，"
    + "有訊號的面投票得到綜合判斷，再接預測幅度與 80% 結果區間；到期後系統自動填實際結果，四個面各自標對（✓）錯（✗）不判，並寫出問題出在哪一面。"
    + "同一份內容也在簡表與 CSV（下載）。全部是歷史統計與機率估計，不是投資建議。", false, null, lead));
  const g = h("div", { class: "grid" });
  root.append(g);
  g.append(rcCredCard(L).el, rcRecordCard(L).el, rcDownloadCard().el);
});
