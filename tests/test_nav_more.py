#!/usr/bin/env python3
"""網頁測試（2026-11-28）：最上面分頁列的「更多 ▾」收納（settings/nav.toml、gfd/build.py nav_html、web/js/90-boot.js、web/app.css 尾端）。
file／http 兩種模式 × 390／1280 寬 × 亮／暗色，每組開兩次頁面（探針做法與 tests/test_news_tab.py 相同，共用它的 find_chrome／inject／run_chrome）：
  menu   從 #overview 開：常駐鈕剛好是 settings/nav.toml 的 primary 且順序對、16 顆分頁鈕的 id／data-tab／role／aria-controls 都沒變；
         「更多」預設收起、裡面 8 顆看不到；點開後看得到兩組小標與 8 顆（在視窗內、文字對比 ≥ 4.5）；Esc、點外面、焦點走出去都會收起；
         點「債市」→ #bond、面板收起、「更多」鈕文字含「債市」且是選中狀態、底線指示在「更多」下面；切回「總覽」→ 「更多 ▾」恢復；
         網址 #vol／上一頁；左右鍵只在常駐鈕之間繞（不會跑進「更多」）、面板打開時方向鍵在面板裡走（只移動焦點）；
         鉅亨每日的未讀小圓點鏡射到「更多」鈕上
  direct 直接以 #vol 開頁：「更多：VIX」選中、底線在它下面、面板收起
  兩種都要：沒有 JS 錯誤、整頁沒有橫向捲動、「更多」鈕在視窗內（手機上也不用橫捲才看得到）、亮暗主題真的生效
期望的排法寫在本檔 EXPECT_*，要和 settings/nav.toml 一致（改設定時兩邊一起改；本檔最前面會先比對，不一致直接失敗）。

用法：python3 tests/test_nav_more.py [--root 專案根目錄]     # 先 python3 gfd.py build && python3 gfd.py build --public
  GFD_CHROME=/path/to/chrome 指定瀏覽器
結束碼：0 全部通過、1 有失敗、2 沒有瀏覽器或沒有建好的頁面（沒有測）。
"""
import argparse
import functools
import http.server
import json
import pathlib
import re
import shutil
import sys
import tempfile
import threading
import tomllib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXPECT_ROW = ["overview", "long", "cot", "profiles", "infer", "scenario", "news", "glossary"]
EXPECT_MORE = ["fx", "bond", "equity", "twmarket", "commodity", "flow", "vol", "daily"]
EXPECT_HEADS = ["各市場（重點已在總覽）", "新聞"]
LABELS = {"overview": "總覽", "long": "時間軸", "fx": "匯市", "bond": "債市", "equity": "股市", "twmarket": "台股", "cot": "熱錢部位", "profiles": "機構檔案",
          "infer": "推論", "commodity": "商品", "flow": "現金流", "vol": "VIX", "scenario": "沙盤推演", "daily": "鉅亨每日", "news": "時事", "glossary": "FAQ"}
SCENARIOS = (("menu", "overview"), ("direct", "vol"))

PROBE = r"""<script>
(function () {
  var errs = window.__errs = [];
  window.addEventListener("error", function (e) { errs.push("error: " + (e.message || e.type) + " @" + (e.filename || "") + ":" + (e.lineno || "")); }, true);
  window.addEventListener("unhandledrejection", function (e) { errs.push("rejection: " + ((e.reason && e.reason.message) || e.reason)); });
  var ce = console.error;
  console.error = function () { errs.push("console.error: " + Array.prototype.map.call(arguments, String).join(" ")); return ce.apply(console, arguments); };
  document.documentElement.setAttribute("data-theme", "__THEME__");
  try { localStorage.clear(); } catch (e) {}
  try { history.replaceState(null, "", "#__HASH__"); } catch (e) { location.hash = "#__HASH__"; }
  document.addEventListener("DOMContentLoaded", function () { document.documentElement.classList.remove("gfd-locked"); });
  var SCEN = "__SCEN__";
  var EXPECT_ROW = __EXPECT_ROW__, EXPECT_MORE = __EXPECT_MORE__, EXPECT_HEADS = __EXPECT_HEADS__, LABELS = __LABELS__;
  var fails = [], facts = {};
  function ck(c, m) { if (!c) fails.push(m); }
  function $(id) { return document.getElementById(id); }
  function wait(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function norm(s) { return (s || "").replace(/\s+/g, " ").trim(); }
  function vis(el) { return !!el && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden"; }
  function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }
  function lum(c) {
    var m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null;
    var p = m[1].split(",").map(function (x) { return parseFloat(x); });
    var f = function (v) { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return { L: 0.2126 * f(p[0]) + 0.7152 * f(p[1]) + 0.0722 * f(p[2]), a: p.length > 3 ? p[3] : 1 };
  }
  function bgOf(el) {
    for (var e = el; e; e = e.parentElement) { var l = lum(getComputedStyle(e).backgroundColor); if (l && l.a > 0.5) return l.L; }
    return lum(getComputedStyle(document.body).backgroundColor).L;
  }
  function ratio(a, b) { var x = Math.max(a, b), y = Math.min(a, b); return (x + 0.05) / (y + 0.05); }
  function tabsAll() { return Array.prototype.slice.call(document.querySelectorAll('.tabs [role="tab"]')); }
  function rowTabs() { return tabsAll().filter(function (b) { return !b.closest("#tabs-panel"); }); }
  function panelTabs() { return tabsAll().filter(function (b) { return !!b.closest("#tabs-panel"); }); }
  function key(el, k) { el.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true })); }
  // 分頁列裡看得到的文字，對比都要 ≥ 4.5（一般文字標準；分頁列的字是主要操作，不用次要文字的 3.0）
  function contrast(when) {
    var els = document.querySelectorAll(".tabs *"), low = [], n = 0;
    for (var i = 0; i < els.length; i++) {
      var el = els[i];
      var own = Array.prototype.some.call(el.childNodes, function (x) { return x.nodeType === 3 && x.textContent.trim(); });
      if (!own || !vis(el)) continue;
      var fg = lum(getComputedStyle(el).color); if (!fg) continue;
      var r = ratio(fg.L, bgOf(el)); n++;
      if (r < __MIN_MAIN__) low.push(el.tagName + "." + el.className + " " + r.toFixed(2) + " 「" + norm(el.textContent).slice(0, 12) + "」");
    }
    ck(!low.length, when + "：分頁列文字對比不足 4.5：" + low.slice(0, 5).join("；"));
    ck(n > 0, when + "：沒有量到任何分頁列文字");
    facts["contrast_" + when] = n;
  }
  function inkSpan() {
    var ink = document.querySelector(".tab-ink"), m = ink && /translateX\(([-\d.e]+)px\) scaleX\(([-\d.e]+)\)/.exec(ink.style.transform);
    return m ? { l: parseFloat(m[1]), r: parseFloat(m[1]) + 100 * parseFloat(m[2]) } : null;
  }
  function inkUnder(el, what) {
    var s = inkSpan(), b = document.querySelector(".tabs").getBoundingClientRect(), r = el.getBoundingClientRect();
    ck(s && s.l >= r.left - b.left - 1 && s.r <= r.right - b.left + 1 && s.r - s.l > 8,
      "底線指示應在「" + what + "」下面（指示 " + (s ? Math.round(s.l) + "～" + Math.round(s.r) : "無") + "、按鈕 " + Math.round(r.left - b.left) + "～" + Math.round(r.right - b.left) + "）");
  }
  function shown(id) { return !$("tab-" + id).hidden && tabsAll().every(function (b) { return b.dataset.tab === id || $("tab-" + b.dataset.tab).hidden; }); }
  function inView(el, what) { var r = el.getBoundingClientRect(); ck(r.left >= -0.5 && r.right <= window.innerWidth + 0.5, what + "超出視窗（" + Math.round(r.left) + "～" + Math.round(r.right) + " / " + window.innerWidth + "）"); }

  async function menu() {
    var more = $("t-more"), panel = $("tabs-panel");
    ck(more && panel, "沒有「更多」鈕或面板");
    if (!(more && panel)) return;
    // 16 顆分頁鈕的 id／data-tab／role／aria-controls 一個都不能變（既有測試靠它們切分頁）
    var all = tabsAll();
    ck(all.length === 16, "分頁鈕應有 16 顆（現在 " + all.length + "）");
    Object.keys(LABELS).forEach(function (id) {
      var b = $("t-" + id);
      ck(b && b.getAttribute("role") === "tab" && b.dataset.tab === id && b.getAttribute("aria-controls") === "tab-" + id && $("tab-" + id) && norm(b.textContent) === LABELS[id],
        "分頁鈕 t-" + id + " 的 id／data-tab／role／aria-controls／名稱有變");
    });
    ck(same(rowTabs().map(function (b) { return b.dataset.tab; }), EXPECT_ROW), "常駐鈕應是 " + EXPECT_ROW.join("、") + "（現在 " + rowTabs().map(function (b) { return b.dataset.tab; }).join("、") + "）");
    ck(rowTabs().every(vis), "常駐鈕有看不到的");
    ck(same(panelTabs().map(function (b) { return b.dataset.tab; }), EXPECT_MORE), "「更多」裡應是 " + EXPECT_MORE.join("、"));
    ck(!more.hasAttribute("role") && more.getAttribute("aria-haspopup") === "true" && more.getAttribute("aria-controls") === "tabs-panel", "「更多」不是分頁：不能有 role，要有 aria-haspopup／aria-controls");
    ck(more.getAttribute("aria-expanded") === "false", "「更多」預設 aria-expanded 應是 false");
    ck(norm(more.textContent) === "更多 ▾", "「更多」預設文字應是「更多 ▾」（現在「" + norm(more.textContent) + "」）");
    ck(!more.hasAttribute("aria-current") && !more.classList.contains("is-current"), "總覽時「更多」不應是選中");
    ck(panel.hidden && !vis(panel), "面板預設應收起");
    ck(panelTabs().length === 8 && panelTabs().every(function (b) { return !vis(b); }), "收起時面板裡 8 顆都應看不到");
    ck(vis(more), "「更多」鈕看不到"); inView(more, "「更多」鈕");
    ck(shown("overview") && location.hash === "#overview", "一開始應該在總覽");
    inkUnder($("t-overview"), "總覽");
    contrast("收起");
    facts.rowRight = Math.round(rowTabs()[rowTabs().length - 1].getBoundingClientRect().right);

    // 點開
    more.click(); await wait(350);
    ck(more.getAttribute("aria-expanded") === "true" && !panel.hidden && vis(panel), "點「更多」後面板應展開");
    ck(panelTabs().every(vis), "展開後 8 顆都應看得到");
    var heads = Array.prototype.map.call(panel.querySelectorAll(".tabs-group-h"), function (h) { return norm(h.textContent); });
    ck(same(heads, EXPECT_HEADS) && Array.prototype.every.call(panel.querySelectorAll(".tabs-group-h"), vis), "面板應有兩組小標 " + EXPECT_HEADS.join("、") + "（現在 " + heads.join("、") + "）");
    ck(panelTabs().every(function (b) { return b.tabIndex === 0; }), "面板裡每顆都要能用 Tab 走到（tabIndex 0）");
    inView(panel, "面板");
    facts.panelW = Math.round(panel.getBoundingClientRect().width);
    if (window.innerWidth <= 720) ck(panel.getBoundingClientRect().width >= document.querySelector(".tabs").getBoundingClientRect().width - 2, "窄螢幕面板應整寬");
    var bar = document.querySelector(".tabs").getBoundingClientRect();
    ck(panel.getBoundingClientRect().top >= bar.bottom - 2, "面板應在分頁列下面（面板 top " + panel.getBoundingClientRect().top + "、列 bottom " + bar.bottom + "、transform " + getComputedStyle(panel).transform + "、opacity " + getComputedStyle(panel).opacity + "）");
    contrast("展開");
    // Esc 收起，焦點回到「更多」
    more.focus(); key(document.activeElement, "Escape"); await wait(60);
    ck(panel.hidden && more.getAttribute("aria-expanded") === "false", "按 Esc 應收起面板");
    ck(document.activeElement === more, "Esc 收起後焦點應回到「更多」");
    // 點外面收起
    more.click(); await wait(80);
    ck(!panel.hidden, "再點一次「更多」應展開");
    document.querySelector(".brand h1").click(); await wait(60);
    ck(panel.hidden && more.getAttribute("aria-expanded") === "false", "點面板外面應收起");
    // 再點「更多」一次＝收起（切換）
    more.click(); await wait(60); more.click(); await wait(60);
    ck(panel.hidden, "展開後再點「更多」應收起");
    // 焦點走出去收起
    more.click(); await wait(60); $("t-overview").focus(); await wait(60);
    ck(panel.hidden, "焦點移到面板外面應收起");

    // 點「債市」
    more.click(); await wait(100);
    $("t-bond").click(); await wait(500);
    ck(location.hash === "#bond" && shown("bond"), "點「債市」應切到 #bond（hash " + location.hash + "）");
    ck(panel.hidden && more.getAttribute("aria-expanded") === "false", "切過去後面板應收起");
    ck(norm(more.textContent).indexOf("債市") >= 0 && norm(more.textContent) === "更多：債市 ▾", "「更多」文字應是「更多：債市 ▾」（現在「" + norm(more.textContent) + "」）");
    ck(more.getAttribute("aria-current") === "true" && more.classList.contains("is-current"), "「更多」應是選中狀態");
    ck($("t-bond").getAttribute("aria-selected") === "true" && $("t-overview").getAttribute("aria-selected") === "false", "債市鈕 aria-selected 應是 true、總覽應是 false");
    inkUnder(more, "更多");
    inView(more, "「更多：債市」鈕");
    contrast("選中債市");
    // 回總覽
    $("t-overview").click(); await wait(500);
    ck(shown("overview") && norm(more.textContent) === "更多 ▾" && !more.hasAttribute("aria-current") && !more.classList.contains("is-current"), "切回總覽後「更多」應恢復成「更多 ▾」（現在「" + norm(more.textContent) + "」）");
    inkUnder($("t-overview"), "總覽");
    // 網址與上一頁
    location.hash = "#vol"; await wait(500);
    ck(shown("vol") && norm(more.textContent) === "更多：VIX ▾" && more.getAttribute("aria-current") === "true", "改網址 #vol 應切到 VIX 並顯示「更多：VIX ▾」（現在「" + norm(more.textContent) + "」）");
    inkUnder(more, "更多（#vol）");
    history.back(); await wait(500);
    ck(shown("overview") && norm(more.textContent) === "更多 ▾", "上一頁應回到總覽、「更多 ▾」恢復（hash " + location.hash + "、「" + norm(more.textContent) + "」）");
    location.hash = "#cot"; await wait(400);
    ck(shown("cot") && norm(more.textContent) === "更多 ▾", "改網址 #cot（常駐分頁）應切過去、「更多 ▾」不變");
    inkUnder($("t-cot"), "熱錢部位");

    // 鍵盤：左右鍵只在常駐鈕之間繞
    $("t-glossary").focus(); key($("t-glossary"), "ArrowRight"); await wait(300);
    ck(document.activeElement === $("t-overview") && shown("overview"), "最後一顆常駐鈕按右鍵應繞回「總覽」（不跑進「更多」）");
    key($("t-overview"), "ArrowLeft"); await wait(300);
    ck(document.activeElement === $("t-glossary") && shown("glossary"), "「總覽」按左鍵應繞到最後一顆常駐鈕「FAQ」");
    key($("t-glossary"), "ArrowRight"); await wait(200); key($("t-overview"), "ArrowRight"); await wait(300);
    ck(document.activeElement === $("t-long") && shown("long"), "常駐鈕按右鍵應走到下一顆（時間軸）並切過去");
    // 鍵盤：「更多」往下進面板、面板裡方向鍵只移動焦點
    more.focus(); key(more, "ArrowDown"); await wait(150);
    ck(!panel.hidden && panelTabs().indexOf(document.activeElement) === 0, "「更多」按下鍵應展開並把焦點放到面板第一顆");
    var hashBefore = location.hash;
    key(document.activeElement, "ArrowRight"); await wait(150);
    ck(document.activeElement === $("t-bond") && location.hash === hashBefore, "面板裡按右鍵應只把焦點移到下一顆（債市），不切分頁");
    key(document.activeElement, "ArrowLeft"); key(document.activeElement, "ArrowLeft"); await wait(100);
    ck(document.activeElement === $("t-daily"), "面板第一顆按左鍵應繞到最後一顆（鉅亨每日）");
    key(document.activeElement, "Escape"); await wait(100);
    ck(panel.hidden && document.activeElement === more, "面板裡按 Esc 應收起、焦點回「更多」");
    // 在面板裡按 Enter（原生按鈕＝click）會切過去並收起
    more.click(); await wait(80); $("t-flow").focus(); $("t-flow").click(); await wait(400);
    ck(shown("flow") && panel.hidden && norm(more.textContent) === "更多：現金流 ▾", "面板裡點「現金流」應切過去並收起");
    $("t-overview").click(); await wait(300);

    // 鉅亨每日的未讀小圓點鏡射到「更多」
    var dd = $("daily-dot"), md = $("more-dot");
    ck(dd && md, "找不到 #daily-dot 或 #more-dot");
    if (dd && md) {
      var orig = dd.hidden;
      dd.hidden = false; await wait(60);
      ck(vis(md), "鉅亨每日有未讀小圓點時，「更多」鈕上應有圓點");
      more.click(); await wait(100);
      ck(vis(dd), "面板裡「鉅亨每日」的小圓點應照舊顯示");
      more.click(); await wait(60);
      dd.hidden = true; await wait(60);
      ck(!vis(md), "沒有未讀時，「更多」鈕上不該有圓點");
      dd.hidden = orig; await wait(60);
      ck(vis(md) === !orig, "還原後圓點狀態應與 #daily-dot 一致");
    }
  }

  async function direct() {
    var more = $("t-more"), panel = $("tabs-panel");
    ck(more && panel, "沒有「更多」鈕或面板");
    if (!(more && panel)) return;
    ck(location.hash === "#vol" && shown("vol"), "直接開 #vol 應顯示 VIX 分頁（hash " + location.hash + "）");
    ck(norm(more.textContent) === "更多：VIX ▾" && more.getAttribute("aria-current") === "true" && more.classList.contains("is-current"), "直接開 #vol：「更多」應是「更多：VIX ▾」且選中（現在「" + norm(more.textContent) + "」）");
    ck(panel.hidden && more.getAttribute("aria-expanded") === "false", "直接開 #vol：面板應收起");
    ck($("t-vol").getAttribute("aria-selected") === "true", "VIX 鈕 aria-selected 應是 true");
    ck(same(rowTabs().map(function (b) { return b.dataset.tab; }), EXPECT_ROW) && rowTabs().every(vis), "直接開 #vol：常駐鈕仍是那 8 顆且看得到");
    ck(rowTabs().every(function (b) { return b.getAttribute("aria-selected") === "false"; }), "直接開 #vol：常駐鈕都不該是選中");
    inkUnder(more, "更多（#vol）"); inView(more, "「更多：VIX」鈕");
    contrast("直接開 vol");
  }

  async function run() {
    try { await (SCEN === "menu" ? menu() : direct()); } catch (e) { fails.push("探針例外：" + (e && e.stack || e)); }
    var out = { errs: errs, fails: fails, facts: facts, w: window.innerWidth,
      sw: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth), cw: document.documentElement.clientWidth,
      bodyL: lum(getComputedStyle(document.body).backgroundColor).L };
    var pre = document.createElement("pre"); pre.id = "__probe"; pre.textContent = JSON.stringify(out); document.body.appendChild(pre);
  }
  window.addEventListener("load", function () { setTimeout(run, 500); });
})();
</script>
"""


def build_probe(scen, hash_):
    return (PROBE.replace("__SCEN__", scen).replace("__HASH__", hash_)
            .replace("__EXPECT_ROW__", json.dumps(EXPECT_ROW)).replace("__EXPECT_MORE__", json.dumps(EXPECT_MORE))
            .replace("__EXPECT_HEADS__", json.dumps(EXPECT_HEADS, ensure_ascii=False)).replace("__LABELS__", json.dumps(LABELS, ensure_ascii=False)))


def judge(res):
    fails = list(res.get("fails") or [])
    if res["errs"]:
        fails.append(f"JS 錯誤：{res['errs'][:3]}")
    if res["sw"] > res["cw"] + 1:
        fails.append(f"整頁有橫向捲動（scrollWidth {res['sw']} > {res['cw']}）")
    return fails


def check_settings():
    """本檔的期望要和 settings/nav.toml 一致；設定改了、測試沒跟著改就直接失敗（不要默默測舊的排法）。"""
    try:
        cfg = tomllib.loads((ROOT / "settings" / "nav.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return [f"讀不到 settings/nav.toml（{exc}）"]
    more = [t for g in cfg.get("more", []) for t in g["tabs"]]
    heads = [g["label"] for g in cfg.get("more", [])]
    bad = []
    if cfg.get("primary") != EXPECT_ROW:
        bad.append(f"primary {cfg.get('primary')} ≠ EXPECT_ROW")
    if more != EXPECT_MORE:
        bad.append(f"more {more} ≠ EXPECT_MORE")
    if heads != EXPECT_HEADS:
        bad.append(f"more 小標 {heads} ≠ EXPECT_HEADS")
    return bad


def check_layout(root):
    """build 端的保底（不用瀏覽器）：設定檔不存在／格式錯／primary 空 → 全部常駐；漏列的歸進最後一組；不認得與重複的 id 丟掉；全常駐時沒有「更多」。"""
    sys.path.insert(0, str(root))
    from gfd import build as B
    tpl = (root / "web" / "template.html").read_text(encoding="utf-8")
    ids = list(LABELS)
    bad = []
    warns = []

    def page(cfg_text):
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_navcfg_"))
        try:
            f = tmp / "nav.toml"
            if cfg_text is not None:
                f.write_text(cfg_text, encoding="utf-8")
            logs = []
            html = B.nav_html(tpl, cfg_path=f, log=logs.append)
            return html, logs
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def row_ids(html):
        m = html.split('<nav class="tabs"', 1)[1].split("</nav>", 1)[0]
        r = m.split('<div class="tabs-row">', 1)[1].split("</div>", 1)[0]
        return [x for x in re.findall(r'data-tab="(\w+)"', r)]

    for name, text, want_row, want_more, want_warn in (
        ("檔案不存在", None, ids, False, True),
        ("TOML 格式錯", "primary = [", ids, False, True),
        ("primary 空", 'primary = []\n[[more]]\nlabel = "x"\ntabs = ["fx"]\n', ids, False, True),
        ("primary 全是不認得的 id", 'primary = ["nope"]\n', ids, False, True),
        ("漏列／未知／重複", 'primary = ["overview", "overview", "ghost"]\n[[more]]\nlabel = "甲"\ntabs = ["fx", "overview", "fx"]\n', ["overview"], True, True),
        ("primary 已含全部", "primary = [" + ",".join(f'"{i}"' for i in ids) + "]\n", ids, False, False),
        ("只有重複的 id（其他都對）", "primary = [" + ",".join(f'"{i}"' for i in ids) + ',"fx","fx"]\n', ids, False, True),
    ):
        html, logs = page(text)
        got = row_ids(html)
        if got != want_row:
            bad.append(f"{name}：常駐鈕 {got} ≠ {want_row}")
        if ('id="t-more"' in html) != want_more:
            bad.append(f"{name}：「更多」鈕應{'有' if want_more else '沒有'}")
        if bool(logs) != want_warn or len(logs) > 1:
            bad.append(f"{name}：警告應{'剛好一行' if want_warn else '沒有'}（{logs}）")
        if len(re.findall(r'<button role="tab" id="t-', html)) != 16:
            bad.append(f"{name}：分頁鈕不是 16 顆")
        warns.append(logs)
        if name in ("漏列／未知／重複", "只有重複的 id（其他都對）") and (not logs or "重複" not in logs[0]):
            bad.append(f"{name}：重複的 id 要在警告裡提到（{logs}）")
        if name == "只有重複的 id（其他都對）" and logs and ("不認得" in logs[0] or "漏列" in logs[0] or "'fx'" not in logs[0]):
            bad.append(f"{name}：警告應只提到重複的 'fx'（{logs}）")
        if name == "漏列／未知／重複":
            panel = html.split('id="tabs-panel"', 1)[1]
            if panel.count('<div class="tabs-group">') != 1 or "ghost" not in logs[0] or "漏列" not in logs[0]:
                bad.append(f"{name}：應只剩一組、警告要提到 ghost 與漏列（{logs}）")
            if re.findall(r'data-tab="(\w+)"', panel) != ["fx"] + [i for i in ids if i not in ("overview", "fx")]:
                bad.append(f"{name}：面板內順序不對（組內原有的在前，漏列的依預設順序接在後面）")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT), help="專案根目錄（要有建好的 dashboard.html 與 docs/）")
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    chrome = T.find_chrome()
    if not chrome:
        print("SKIP：找不到無頭 Chromium（設 GFD_CHROME 或安裝 Playwright 的 chromium_headless_shell）")
        return 2
    local, pub = root / "dashboard.html", root / "docs" / "index.html"
    if not local.exists() or not pub.exists():
        print(f"SKIP：{root} 沒有建好的 dashboard.html 或 docs/index.html（先 python3 gfd.py build && python3 gfd.py build --public）")
        return 2
    bad_cfg = check_settings()
    if bad_cfg:
        print("NAV MORE WEB TEST FAILED：settings/nav.toml 與本檔的期望不一致：" + "；".join(bad_cfg))
        return 1
    bad_lay = check_layout(root)
    if bad_lay:
        print("NAV MORE WEB TEST FAILED：build 端的保底不對：" + "；".join(bad_lay))
        return 1
    print("  PASS build 端保底（設定檔不存在／格式錯／primary 空／漏列／未知／重複／全常駐）")
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_navtest_"))
    results, srv = [], None
    try:
        site = tmp / "site"
        shutil.copytree(root / "docs", site)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(T._Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        src_local, src_pub = local.read_text(encoding="utf-8"), pub.read_text(encoding="utf-8")
        for mode in ("file", "http"):
            for theme in T.THEMES:
                for scen, hash_ in SCENARIOS:
                    probe = build_probe(scen, hash_)
                    if mode == "file":
                        page = tmp / f"local_{scen}_{theme}.html"
                        page.write_text(T.inject(src_local, theme, probe), encoding="utf-8")
                        url = page.as_uri()
                    else:
                        page = site / f"probe_{scen}_{theme}.html"
                        page.write_text(T.inject(src_pub, theme, probe), encoding="utf-8")
                        url = f"http://127.0.0.1:{port}/{page.name}"
                    for w in T.WIDTHS:
                        res, err = T.run_chrome(chrome, url, w, tmp / f"prof_{mode}_{scen}_{theme}_{w}")
                        name = f"{mode} {w}px {theme} {scen}"
                        if res is None:
                            results.append((name, ["瀏覽器沒有回傳探針結果：" + (err or "")]))
                            print(f"  FAIL {name}：瀏覽器沒有回傳探針結果")
                            continue
                        f = judge(res)
                        if theme == "dark" and res["bodyL"] > 0.2:
                            f.append("暗色主題沒有生效（背景太亮）")
                        if theme == "light" and res["bodyL"] < 0.5:
                            f.append("亮色主題沒有生效（背景太暗）")
                        results.append((name, f))
                        fc = res.get("facts") or {}
                        print(("  PASS " if not f else "  FAIL ") + f"{name}：頁寬 {res['sw']}／{res['cw']}"
                              + (f"、面板寬 {fc.get('panelW')}" if fc.get("panelW") else "")
                              + ("" if not f else "  ← " + "；".join(f)))
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, f in results if f]
    if bad:
        print(f"NAV MORE WEB TEST FAILED（{len(bad)}／{len(results)}）：{bad}")
        return 1
    print(f"NAV MORE WEB TEST PASSED（{len(results)} 項：file／http × 390／1280 × 亮／暗 × menu／direct）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
