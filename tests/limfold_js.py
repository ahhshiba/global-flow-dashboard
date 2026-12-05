"""網頁測試共用（2026-12-05）：橘色限制框（.cs-warn／.ces-warn／.ne-notes／.lng-limits）改成「預設收起」之後的檢查。

以前的規則是「會改變結論的限制要常駐、不能藏進點開」；2026-12-05 擁有者改成「這種橘色的東西都先隱藏」，
由 web/js/89-limfold.js 把框包進預設關閉的 <details class="lim-fold">（摘要＝框開頭的粗體字或小標，沒有就是「限制與注意事項」）。
各探針把 JS 放進 <script> 裡用：

  limFold(e)        框外面那一層 details.lim-fold（沒有就是 null）
  limClosed(e)      框收在 lim-fold 裡，而且探針第一次看到時是關著的（limOpenAll 打開前會先記下來）
  limLabelOk(e)     摘要文字對：「限制與注意事項」或框開頭的粗體字／小標（去掉結尾冒號與「（常駐）」）
  limShown(e)       上面三條都成立、lim-fold 外面沒有別的 <details>（照舊：限制不能被別的收合藏住），點開後框看得到
                    （會把那個 lim-fold 打開）
  limShownIn(e, ok) 同上，但 lim-fold 外面允許 ok 這個選擇器的 <details>（例：機構檔案的 details.pf5-fold）
  limFlush()        先讓 89-limfold.js 把剛畫出的框包好（limFold 會自動呼叫；MutationObserver 要等這段程式跑完才收）
  limOpenAll(root)  打開 root 裡所有 <details>；lim-fold 打開前先記下「原本是關的」

原本檢查的內容（句子、數字、逐句等於 JSON）一條都不丟，只是改成點開後再檢查。
"""

LIM_JS = r"""
  var LIM_DEFAULT = "限制與注意事項";
  function limFlush() { if (typeof window.limFoldFlush === "function") window.limFoldFlush(); }   // 剛點完、同一段程式裡就檢查時，先讓 89-limfold.js 包好
  function limFold(e) { limFlush(); var d = e && e.parentElement; return d && d.tagName === "DETAILS" && d.classList.contains("lim-fold") && d.firstElementChild && d.firstElementChild.tagName === "SUMMARY" ? d : null; }
  function limClosed(e) { var d = limFold(e); return !!d && (d.getAttribute("data-lim-closed") === "1" || (!d.open && d.getAttribute("data-lim-closed") !== "0")); }
  function limWant(e) {
    var n = e.firstChild; while (n && n.nodeType === 3 && !n.textContent.trim()) n = n.nextSibling;
    if (!n || n.nodeType !== 1 || !/^(B|STRONG|H3|H4|H5)$/.test(n.tagName)) return LIM_DEFAULT;
    var t = n.textContent.replace(/（常駐）/g, "").replace(/[：:]\s*$/, "").trim();
    return t && t.length <= 24 ? t : LIM_DEFAULT;
  }
  function limLabelOk(e) { var d = limFold(e); return !!d && d.firstElementChild.textContent === limWant(e); }
  function limShownIn(e, ok) {
    var d = limFold(e); if (!d || !limClosed(e) || !limLabelOk(e)) return false;
    if (d.parentElement && d.parentElement.closest(ok ? "details:not(" + ok + ")" : "details")) return false;
    if (!d.open) { d.setAttribute("data-lim-closed", "1"); d.open = true; }
    return e.getClientRects().length > 0;
  }
  function limShown(e) { return limShownIn(e, null); }
  function limOpenAll(root) {
    limFlush();
    Array.prototype.forEach.call((root || document).querySelectorAll("details"), function (d) {
      if (d.classList.contains("lim-fold") && !d.hasAttribute("data-lim-closed")) d.setAttribute("data-lim-closed", d.open ? "0" : "1");
      d.open = true;
    });
  }
"""


def with_lim(probe):
    """把 LIM_JS 放進探針最前面的 (function () { 裡（探針都是 <script>\\n(function () { 開頭）。"""
    head = "<script>\n(function () {\n"
    if not probe.startswith(head) or "function limShown(" in probe:
        if "function limShown(" in probe:
            return probe
        raise SystemExit("探針開頭不是 <script>(function () {，無法加入限制框收合的檢查函式")
    return head + LIM_JS + probe[len(head):]
