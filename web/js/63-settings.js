/* 推演總結的「目前設定」小卡（2026-10-17）：沙盤推演的知識庫（觸發訊號、傳導鏈、歷史事件）與判斷規則改從設定檔讀
   （settings/，gfd/settings.py），不改程式就能調。這張卡顯示這次推演用的設定版本、生效日、主要規則數字、知識庫筆數、
   AI 判讀面開關、模型與上次呼叫狀態。資料在 scenario.settings（analysis.json），由 gfd/settings.py 的 summary() 產生。 */

// 設定檔裡的白話名稱與「比平常更可能」門檻覆蓋 64-story.js 的預設（預設和設定檔相同時什麼都不變）；載入沙盤推演資料時呼叫
function scSyncSettings(S) {
  const T = S && S.settings;
  if (!T) return;
  if (T.plain) Object.assign(SC_PLAIN, T.plain);
  if (T.chain_plain) Object.assign(SC_CHAIN_PLAIN, T.chain_plain);
  if (T.chain_why) Object.assign(SC_CHAIN_WHY, T.chain_why);
  if (T.rules && fin(T.rules.lift_gap)) ST_GAP = T.rules.lift_gap;
}

// 規則數字的寫法：整數不帶小數點，其他照原樣（0.43）
const scSetNum = (v) => (fin(v) ? String(v) : "—");

// AI 判讀面上次呼叫（gfd/ai_face.py 的呼叫紀錄 data/ai_face/<批次>.json 最近一批的最後一次）：批次、狀態、回答格數、時間、耗時、模型
function scAiLast(AI) {
  const L = AI && AI.last;
  if (!L) return `AI 判讀面上次呼叫：沒有紀錄（${AI && AI.enabled ? "已開啟，下一個新批次建立時呼叫" : "目前關閉"}）`;
  const at = typeof L.at === "string" ? L.at.slice(0, 16).replace("T", " ") : "—";
  const cells = fin(L.answered) && fin(L.cells) ? `（回答 ${L.answered}／${L.cells} 格）` : "";
  return `AI 判讀面上次呼叫：${L.batch || "—"}・${L.status || "—"}${cells}・${at}` + (fin(L.elapsed_sec) ? `・${fmtNum(L.elapsed_sec, 0)} 秒` : "")
    + (L.model ? `・模型 ${L.model}` : "");
}

function scSettingsCard(S) {
  const T = S && S.settings;
  if (!T) return null;
  const R = T.rules || {}, N = T.counts || {}, AI = T.ai_face || {};
  const c = card({ title: "目前設定", span: 12,
    sub: "沙盤推演用的知識庫（觸發訊號、傳導鏈、歷史事件）與判斷規則都寫在設定檔（settings/），改設定不必改程式，下一次排程自動套用；"
      + "每一筆推演都記下當時的設定版本，到期對答案時不同版本分開算。" });
  c.el.classList.add("sc-settings");
  c.el.dataset.version = T.version || "";
  if (T.fallback) {
    c.body.append(h("p", { class: "sc-banner t-meh sc-set-warn" }, h("b", {}, "設定檔有錯："),
      `這次用的是${T.source_label || "上一版"}。${(T.warnings || [])[0] || ""}`));
  }
  const kchip = (cls, label, value, sub) => h("span", { class: `kchip ${cls}` }, h("span", { class: "k-l" }, label), h("b", {}, value),
    sub ? h("span", { class: "k-s" }, sub) : null);
  c.body.append(
    h("p", { class: "sc-set-head" }, "設定版本 ", h("b", { class: "sc-set-ver" }, T.version || "—"),
      T.since ? h("span", { class: "muted" }, `・${T.since} 起生效`) : null,
      h("span", { class: "muted sc-set-src" }, `・${T.source_label || ""}`)),
    h("div", { class: "kchips sc-set-rules" },
      kchip("sc-set-flat", "持平帶", `±${scSetNum(R.flat_k)}σ`, "σ＝該資產 h 個月報酬的標準差"),
      kchip("sc-set-prob", "判漲／跌的機率門檻", `${scSetNum(R.prob_th)}%`, "P漲或 P跌達到才判漲／跌"),
      kchip("sc-set-gap", "比平常更可能／更不可能", `${scSetNum(R.lift_gap)} 個百分點`, "校準後機率和平常的差距"),
      kchip("sc-set-min", "相似時點、位階至少", `${scSetNum(R.min_episodes)} 段`, "少於就判無訊號"),
      kchip("sc-set-lam", "收縮強度 λ", scSetNum(R.lam), "越大期望值越保守"),
      kchip("sc-set-sim", "相似時點", `重疊 ≥ ${fin(R.sim_thr) ? fmtNum(R.sim_thr * 100, 0) : "—"}%`, `列最像的 ${scSetNum(R.similar_top)} 個`)),
    h("div", { class: "kchips sc-set-kb" },
      kchip("sc-set-trig", "觸發訊號", `${scSetNum(N.triggers)} 個`, null),
      kchip("sc-set-chain", "傳導鏈", `${scSetNum(N.chains)} 條`, null),
      kchip("sc-set-event", "歷史事件", `${scSetNum(N.events)} 個`, `${scSetNum(N.categories)} 類`),
      N.manual ? kchip("sc-set-manual", "人工新增", `${N.manual} 筆`, "網頁紀錄表的提案") : null,
      kchip("sc-set-ai", "AI 判讀面", AI.enabled ? "開啟" : "關閉",
        `模型 ${AI.model || "—"}・${AI.include_in_vote ? "參加四面投票" : "只記錄、不投票"}`)),
    h("p", { class: "note sc-set-ai-last", "data-status": (AI.last && AI.last.status) || "" }, scAiLast(AI)),
    h("p", { class: "note sc-set-doc" }, "怎麼調整：改 settings/ 底下的設定檔，先執行 ", h("code", {}, "python3 -m gfd.settings --check"),
      " 確認（印出版本、驗證結果、和目前生效版本差在哪）；改錯時排程照常、整份退回上一版。說明見 ",
      GFD.public ? h("span", {}, "專案 README「怎麼調整沙盤推演」") : h("a", { href: "README.md", target: "_blank", rel: "noopener" }, "README「怎麼調整沙盤推演」"),
      "。"));
  return c;
}
