// 橘色的限制／注意框一律先收起來（2026-12-05 擁有者：「這種橘色的東西都先隱藏」）。
// 不改各分頁的畫法：任何分頁畫出 LIMFOLD_SEL 的框時，自動包進一個預設關閉的 <details class="lim-fold">，
// 摘要取框開頭的粗體字或小標（例「先看限制（會改變結論）」），點開才看得到全文。
// 資料沒抓完之類的即時警示（.run-alert、.i13-warn）不收，那是要馬上看到的。
const LIMFOLD_SEL = ".cs-warn, .ces-warn, .ne-notes, .lng-limits";
const LIMFOLD_DEFAULT = "限制與注意事項";

// 摘要：只取「框最前面」的粗體字／小標（句子中間強調的數字不算），太長（整段都是粗體）就用通用名稱
function limFoldLabel(el) {
  let first = null;
  for (const n of el.childNodes) {
    if (n.nodeType === 3 && !n.textContent.trim()) continue;
    first = n;
    break;
  }
  if (!first || first.nodeType !== 1 || !/^(B|STRONG|H3|H4|H5)$/.test(first.tagName)) return LIMFOLD_DEFAULT;
  const t = first.textContent.replace(/（常駐）/g, "").replace(/[：:]\s*$/, "").trim();
  return t && t.length <= 24 ? t : LIMFOLD_DEFAULT;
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
