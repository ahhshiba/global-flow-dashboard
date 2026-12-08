"use strict";
/* 高中生看得懂的共用元件（2026-12-07，規格 HS1）。擁有者：「讓圖表易懂程度為高中生能理解」。
   目標讀者：沒學過金融的台灣高中生，只看預設畫面、不點開任何東西、不用人講解，五秒內知道每張圖在回答什麼。
   本檔在 10-core.js 之後、各分頁之前載入（gfd/build.py 照檔名排序串接）；全域名稱一律 plain 開頭，CSS class 一律 .plain- 開頭。
   這一批只有「熱錢部位」分頁（23-cot.js、23v-viz.js、27-hfagg.js）在用；其他分頁之後再接。

   - plainTakeaway(text | nodes, asOf, lead)：卡片標題正下方一行「現在：…」（lead 可換開頭，講歷史的卡用）＋灰色小字「資料到 YYYY-MM-DD」。內容缺（空字串、null、
     或句子裡出現 null／undefined／NaN 這種程式字）時整行不顯示（回傳 null，h() 會略過）。
   - plainKeep(text)：常駐一行灰字（會改變結論的限制）。不是橘色框、class 不落入 89-limfold.js 的 LIMFOLD_SEL，不會被自動收合。
   - plainAdvanced(summaryText, ...children)：預設關閉的「進階」點開處；摘要是呼叫端寫好的完整短句（不從內文截字）。
   - PLAIN_TERMS／plainTerm(原名, seen)：白話詞彙對照。同一張卡第一次出現寫「白話（原名）」，之後只寫白話（seen＝這張卡自己的 Set）。
     plainTermNode(原名, seen)：同上但回傳 <span>，滑過提示＝原名；名詞分頁（80-glossary.js，GFD.glossary）有同名條目時附上它的一句解釋。 */

const PLAIN_TERMS = {
  "淨部位": "賭漲減賭跌的差額",
  "淨多單": "賭漲的多",
  "淨空單": "賭跌的多",
  "做多": "賭漲",
  "做空": "賭跌",
  "未平倉": "還沒結清的合約",
  "占未平倉": "占全部合約的比例",
  "z 分數": "和自己平常比",
  "3 年百分位": "在過去 3 年裡排第幾（0～100）",
  "擁擠": "大家擠在同一邊",
  "口徑": "統計的是哪一群人",
  "對沖基金": "短線大戶",
  "大型投機客": "範圍較廣的一群大戶",
  "名目金額": "合約代表的總值（不是實際拿出來的錢）",
  "保證金": "實際押進去的錢",
  "基差交易": "買現貨同時賣期貨的套利",
  "殖利率": "債券利息率",
  "聯邦基金": "美國短期利率",
  "危機段": "股市大跌的時期",
  "修正段": "股市中型下跌的時期",
  "升息循環": "美國央行連續調高利率的時期",
  "降息循環": "美國央行連續調低利率的時期",
  "Form PF": "對沖基金向美國主管機關的合計申報",
  "資產管理": "退休基金、共同基金這類長期資金",
};

/* 原名 → 白話。seen：這張卡自己的 Set（記得哪些詞已經出現過）；不給就每次都寫「白話（原名）」。沒收錄的詞原樣回傳 */
function plainTerm(name, seen) {
  const p = PLAIN_TERMS[name];
  if (!p) return name;
  if (seen && seen.has(name)) return p;
  if (seen) seen.add(name);
  return `${p}（${name}）`;
}
/* 名詞分頁（GFD.glossary.entries）裡和原名同名的條目：有就回傳它的一句解釋 */
function plainGloss(name) {
  const G = typeof GFD !== "undefined" && GFD.glossary;
  const e = G && Array.isArray(G.entries) ? G.entries.find((x) => x.term === name || (x.term || "").split("（")[0] === name) : null;
  return e ? e.short : null;
}
function plainTermNode(name, seen) {
  const g = plainGloss(name);
  return h("span", { class: "plain-term", title: g ? `${name}：${g}` : name }, plainTerm(name, seen));
}

/* 句子裡不可以出現程式字（資料缺的時候整行不顯示，不寫出 null／undefined／NaN） */
const PLAIN_BAD = /\b(null|undefined|NaN)\b|Infinity/;
const plainText = (x) => [].concat(x).map((n) => (n == null || n === false ? "" : n.nodeType ? n.textContent : String(n))).join("");

/* lead：開頭那幾個字（預設「現在：」）。講歷史統計的卡（例：平時走向、危機）不可以叫「現在」，改寫「這 32 年來：」「過去 13 次中型下跌：」（驗收第 2 輪）；
   lead 本身缺或有程式字就退回「現在：」不用——呼叫端應自己組好 */
function plainTakeaway(content, asOf, lead) {
  if (content == null || content === false) return null;
  const t = plainText(content).trim();
  if (!t || PLAIN_BAD.test(t)) return null;
  const when = typeof asOf === "string" && /^\d{4}-\d{2}(-\d{2})?$/.test(asOf) ? asOf : null;
  const k = typeof lead === "string" && lead.trim() && !PLAIN_BAD.test(lead) ? lead : "現在：";
  return h("p", { class: "plain-take" }, h("span", { class: "plain-take-k" }, k),
    h("span", { class: "plain-take-t" }, ...[].concat(content)),
    when ? h("span", { class: "plain-asof" }, `資料到 ${when}`) : null);
}

function plainKeep(text) {
  if (text == null || text === false) return null;
  const t = plainText(text).trim();
  if (!t || PLAIN_BAD.test(t)) return null;
  return h("p", { class: "plain-keep" }, ...[].concat(text));
}

function plainAdvanced(summaryText, ...children) {
  return h("details", { class: "plain-adv" }, h("summary", {}, summaryText), h("div", { class: "plain-adv-b" }, ...children));
}
