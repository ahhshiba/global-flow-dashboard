// 橘色的限制／注意框一律先收起來（2026-12-05 擁有者：「這種橘色的東西都先隱藏」）。
// 不改各分頁的畫法：任何分頁畫出 LIMFOLD_SEL 的框時，自動包進一個預設關閉的 <details class="lim-fold">，點開才看得到全文。
// 收的框：限制框（.cs-warn、.ces-warn、.ne-notes、.lng-limits）、有不符時的數字稽核橫條（.aud-bar.aud-warn）、
//   橘色的可信度／範圍說明（.sc-banner.t-meh，含預測帳本的 .fc-banner）、推論的效果大小（.it-effect）、
//   事件研究的常見誤解（.ck-mis）、機構檔案 N-PORT 最後一季檔數變少（.pf5-late）、時間軸外資年度估計警語（.lng-ann-w，目前新版沒有畫）。
// 不收的例外（橘色但要馬上看到）：
//   .run-alert：資料更新失敗時才出現的即時警示——收起來就等於沒告訴讀者「這頁的數字今天沒更新」。
//   .i13-warn：機構檔案 13F 資料沒抓完／過期的即時警示，同理。
const LIMFOLD_SEL = ".cs-warn, .ces-warn, .ne-notes, .lng-limits, .aud-bar.aud-warn, .sc-banner.t-meh, .it-effect, .ck-mis, .pf5-late, .lng-ann-w";
const LIMFOLD_HEAD_MAX = 24;   // 框開頭的粗體字／小標超過這個長度（整段都是粗體）就不當摘要
const LIMFOLD_CUT = 14;        // 沒有粗體小標時，摘要取框文字前 14 個字加「…」

// 框最前面的粗體字／小標（句子中間強調的數字不算）；沒有就回 null
function limFoldHead(el) {
  let first = null;
  for (const n of el.childNodes) {
    if (n.nodeType === 3 && !n.textContent.trim()) continue;
    first = n;
    break;
  }
  if (!first || first.nodeType !== 1 || !/^(B|STRONG|H3|H4|H5)$/.test(first.tagName)) return null;
  const t = first.textContent.replace(/（常駐）/g, "").replace(/[：:]\s*$/, "").trim();
  return t && t.length <= LIMFOLD_HEAD_MAX ? { el: first, text: t } : null;
}

// 摘要：框自己指定的（data-lim-label）＞ 框開頭的粗體字 ＞ 框文字前 14 字加「…」（去掉空白、換行）
function limFoldLabel(el) {
  if (el.dataset && el.dataset.limLabel) return el.dataset.limLabel;
  const hd = limFoldHead(el);
  if (hd) return hd.text;
  const ch = Array.from(el.textContent.replace(/（常駐）/g, "").replace(/\s+/g, ""));
  if (!ch.length) return "限制與注意事項";
  return ch.length <= LIMFOLD_CUT ? ch.join("") : ch.slice(0, LIMFOLD_CUT).join("") + "…";
}

function limFoldOne(el) {
  if (!el.parentNode || el.closest("details.lim-fold") || el.closest("summary")) return;
  const d = document.createElement("details");
  d.className = "lim-fold";
  // 框本身若是格線的一格（span-*），外層要接手那一格的寬度
  for (const c of Array.from(el.classList)) if (/^span-/.test(c)) d.classList.add(c);
  if (el.hidden) d.hidden = true;
  const s = document.createElement("summary");
  s.textContent = limFoldLabel(el);
  // 摘要就是框開頭的粗體字時，點開後框裡那個粗體字不再顯示一次（只藏畫面，文字還在，讀屏照念）
  if (!(el.dataset && el.dataset.limLabel)) {
    const hd = limFoldHead(el);
    if (hd) hd.el.classList.add("lim-fold-dup");
  }
  el.parentNode.insertBefore(d, el);
  d.append(s, el);
}

function limFoldScan(root) {
  if (!root || root.nodeType !== 1) return;
  if (root.matches && root.matches(LIMFOLD_SEL)) limFoldOne(root);
  root.querySelectorAll && root.querySelectorAll(LIMFOLD_SEL).forEach(limFoldOne);
}

// 分頁的程式若把框本身拿走或搬到別處，留下的空收合（只剩摘要）一併拿掉
function limFoldPrune(d) {
  if (d && d.matches && d.matches("details.lim-fold") && !d.querySelector(LIMFOLD_SEL)) d.remove();
}

function limFoldRecs(recs) {
  for (const r of recs) {
    if (r.removedNodes.length) limFoldPrune(r.target);
    for (const n of r.addedNodes) limFoldScan(n);
  }
}

function limFoldStart() {
  limFoldScan(document.body);
  if (!window.MutationObserver) return;
  const mo = new MutationObserver(limFoldRecs);
  mo.observe(document.body, { childList: true, subtree: true });
  // 觀察者在這一段程式跑完後才收；同一段程式裡剛畫完就要找框的人（測試探針）先呼叫這個，馬上包好
  window.limFoldFlush = () => limFoldRecs(mo.takeRecords());
}

if (document.body) limFoldStart();
else document.addEventListener("DOMContentLoaded", limFoldStart);
