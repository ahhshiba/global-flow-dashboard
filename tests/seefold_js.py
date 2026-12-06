"""網頁測試共用（2026-12-07）：機構檔案分頁的「看到什麼：…」改成「預設收起」之後的檢查。

擁有者 2026-12-07：「以收合為主」。這個分頁裡每一句「看到什麼：…」由 web/js/24-profiles.js 的 profSeeFold
包進預設關閉的 <details class="prof-seefold">，摘要「看到什麼」（原句開頭若是「N-PORT 公開基金，看到什麼：」，
摘要是「看到什麼（N-PORT 公開基金）」）。原句一個字都不改；開頭那個和摘要重複的「…看到什麼：」只在畫面上藏起來
（.prof-see-dup，文字還在）。別的檔畫進這個分頁的句子（27-hfagg 的 .hf-seen、75-instscale 的 .is-see、
76-audit 的 .aud-seen）由同一支函式用 MutationObserver 收。別的分頁的「看到什麼」照舊常駐。

做法比照 tests/limfold_js.py。各探針把 JS 放進 <script> 裡用：

  seeFlush()        先讓 24-profiles.js 把剛畫出的句子包好（seeFold 會自動呼叫；MutationObserver 要等這段程式跑完才收）
  seeFold(p)        句子外面那一層 details.prof-seefold（沒有就是 null）
  seeClosed(p)      句子收在 prof-seefold 裡，而且探針第一次看到時是關著的（seeOpenAll 打開前會先記下來）
  seeLabelOk(p)     摘要文字對（「看到什麼」或「看到什麼（開頭多出來的字）」），而且句子開頭那段「…看到什麼：」有 .prof-see-dup、只有這一個
  seeShown(p)       上面都成立，點開後句子看得到（會把那個 prof-seefold 打開），而且 .prof-see-dup 點開後在畫面上看不到
  seeText(p)        點開後讀到的整句（textContent；含開頭的「看到什麼：」，和改動前逐字相同）
  seeAll(root)      root 裡所有「看到什麼：…」句子（不靠 class 找：文字以「…看到什麼：」開頭的最內層 <p>／<div>／<li>）
  seeOpenAll(root)  打開 root 裡所有 prof-seefold；打開前先記下「原本是關的」

原本檢查的內容（句子、字數、逐句等於 JSON）一條都不丟，只是改成點開後再檢查。
"""

SEE_JS = r"""
  var SEE_RE = /^([^。：]{0,24})看到什麼：/;
  function seeFlush() { if (typeof window.profSeeFlush === "function") window.profSeeFlush(); }   // 剛點完、同一段程式裡就檢查時，先讓 24-profiles.js 包好
  function seeFold(p) { seeFlush(); var d = p && p.parentElement; return d && d.tagName === "DETAILS" && d.classList.contains("prof-seefold") && d.firstElementChild && d.firstElementChild.tagName === "SUMMARY" ? d : null; }
  function seeClosed(p) { var d = seeFold(p); return !!d && (d.getAttribute("data-see-closed") === "1" || (!d.open && d.getAttribute("data-see-closed") !== "0")); }
  function seeWant(p) {
    var m = SEE_RE.exec(p.textContent); if (!m) return null;
    var pre = m[1].replace(/[，、：:\s]+$/, "");
    return pre ? "看到什麼（" + pre + "）" : "看到什麼";
  }
  // 摘要對；句子開頭那段「…看到什麼：」是唯一的 .prof-see-dup，而且就在句子最前面
  function seeLabelOk(p) {
    var d = seeFold(p), want = seeWant(p); if (!d || !want || d.firstElementChild.textContent !== want) return false;
    var dups = p.querySelectorAll(".prof-see-dup"), m = SEE_RE.exec(p.textContent);
    return dups.length === 1 && dups[0] === p.firstElementChild && dups[0].textContent === m[0] && p.textContent.indexOf(m[0]) === 0;
  }
  function seeDupHidden(p) {
    var x = p.querySelector(".prof-see-dup"); if (!x) return false;
    var r = x.getBoundingClientRect(); return r.width <= 1 && r.height <= 1;
  }
  function seeShown(p) {
    var d = seeFold(p); if (!d || !seeClosed(p) || !seeLabelOk(p)) return false;
    if (d.querySelectorAll(":scope > *").length !== 2) return false;          // 一個收合只收一句
    if (!d.open) { d.setAttribute("data-see-closed", "1"); d.open = true; }
    return p.getClientRects().length > 0 && seeDupHidden(p);
  }
  function seeText(p) { return seeShown(p) ? p.textContent : ""; }
  function seeAll(root) {
    seeFlush();
    return Array.prototype.filter.call((root || document).querySelectorAll("p, div, li"), function (e) {
      if (!SEE_RE.test(e.textContent)) return false;
      return !Array.prototype.some.call(e.querySelectorAll("p, div, li"), function (k) { return SEE_RE.test(k.textContent); });
    });
  }
  function seeOpenAll(root) {
    seeFlush();
    Array.prototype.forEach.call((root || document).querySelectorAll("details.prof-seefold"), function (d) {
      if (!d.hasAttribute("data-see-closed")) d.setAttribute("data-see-closed", d.open ? "0" : "1");
      d.open = true;
    });
  }
"""


def with_see(probe):
    """把 SEE_JS 放進探針最前面的 (function () { 裡（探針都是 <script>\\n(function () { 開頭）；可以和 with_lim 疊著用。"""
    head = "<script>\n(function () {\n"
    if "function seeShown(" in probe:
        return probe
    if not probe.startswith(head):
        raise SystemExit("探針開頭不是 <script>(function () {，無法加入「看到什麼」收合的檢查函式")
    return head + SEE_JS + probe[len(head):]
