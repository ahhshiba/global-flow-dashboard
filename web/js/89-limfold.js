// 橘色的限制／注意框一律先收起來（2026-12-05 擁有者：「這種橘色的東西都先隱藏」）。
// 不改各分頁的畫法：任何分頁畫出 LIMFOLD_SEL 的框時，自動包進一個預設關閉的 <details class="lim-fold">，
// 摘要取框裡開頭的粗體字（例「先看限制（會改變結論）」），點開才看得到全文。
// 資料沒抓完之類的即時警示（.run-alert、.i13-warn）不收，那是要馬上看到的。
const LIMFOLD_SEL = ".cs-warn, .ces-warn, .ne-notes, .lng-limits";

function limFoldLabel(el) {
  const b = el.querySelector(":scope > b, :scope > strong");
  const t = (b ? b.textContent : "").replace(/[：:]\s*$/, "").trim();
  return t || "限制與注意事項";
}

function limFoldOne(el) {
  if (!el.parentNode || el.closest("details.lim-fold") || el.closest("summary")) return;
  const d = document.createElement("details");
  d.className = "lim-fold";
  // 框本身若是格線的一格（span-*），外層要接手那一格的寬度
  for (const c of Array.from(el.classList)) if (/^span-/.test(c)) d.classList.add(c);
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

function limFoldStart() {
  limFoldScan(document.body);
  if (!window.MutationObserver) return;
  new MutationObserver((recs) => {
    for (const r of recs) for (const n of r.addedNodes) limFoldScan(n);
  }).observe(document.body, { childList: true, subtree: true });
}

if (document.body) limFoldStart();
else document.addEventListener("DOMContentLoaded", limFoldStart);
