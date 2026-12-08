#!/usr/bin/env python3
"""網頁測試（2026-12-07，第二輪）：正式環境真正會走到的暗色路徑——不設 data-theme，只有系統暗色。

為什麼要有這支：這個站沒有主題切換鈕，使用者看到暗色只有一條路：瀏覽器／系統設成暗色 → `@media (prefers-color-scheme: dark)`
裡 `:root:not([data-theme="light"]) …` 那一組規則。可是其他網頁測試一律在 <html> 上設 data-theme="dark"，走的是另一組
`:root[data-theme="dark"] …`。兩組規則要成對寫，少了 @media 那一條，全部測試照樣通過、正式環境的暗色卻是錯的
（第一輪獨立驗收：把 web/app.css 裡 .cot-c1 的 @media 暗色規則拿掉，測試全過）。

檢查兩件事：
  1. 靜態（一定做）：web/app.css 與建好的兩個頁面（dashboard.html、docs/index.html 內嵌的樣式）裡，`:root[data-theme="dark"] X { … }`
     與 `@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) X { … } }` 一對一、宣告完全相同（X＝空白、.cot-c1、.vz-fig…），
     而且 .cot-c1 那一對存在、內容是 --cot-bond: var(--s3)。
  2. 動態（無頭瀏覽器能模擬系統暗色時；用 --blink-settings=preferredColorScheme=0，不設 data-theme）：file／http × 390／1280 開「熱錢部位」，
     - matchMedia("(prefers-color-scheme: dark)") 成立、<html> 沒有 data-theme、頁面底色是暗的；
     - 四大市場熱錢合成線的債券線顏色＝全站代幣 --s3 算出來的顏色＝--cot-bond，不是亮色主題那個較深的綠；讀數色塊、市場鈕色塊同色；對卡片底色對比 ≥ 3；
     - 根元素上每一個暗色代幣（:root[data-theme="dark"] 那一塊宣告的全部自訂屬性）的值，和「強制 data-theme="dark"」那次載入的值逐一相同。
     另外三次對照載入（file・1280）：系統亮色不設 data-theme → 亮色、債券線是較深的綠；系統暗色＋data-theme="light" → 仍是亮色；
     系統亮色＋data-theme="dark" → 暗色（取代幣的對照值）。
     瀏覽器不認那個旗標（matchMedia 不成立）時，動態部分不算失敗、印出「只做了靜態檢查」，由第 1 項守著。

用法：python3 tests/test_dark_media.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import argparse
import functools
import html as H
import http.server
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402    （只借 find_chrome、_Quiet、ROOT；不用它的探針）

LINE_MIN = 3.0                 # 線對卡片底色的最低對比（同 tests/cot_chart_js.py）
DARK_FLAG = "--blink-settings=preferredColorScheme=0"       # Blink 的 PreferredColorScheme：0＝dark、1＝light
LIGHT_FLAG = "--blink-settings=preferredColorScheme=1"
MEDIA_PRE = ':root:not([data-theme="light"])'
ATTR_PRE = ':root[data-theme="dark"]'

PROBE = r"""<script>
(function () {
  var errs = [];
  window.addEventListener("error", function (e) { errs.push("error: " + (e.message || e.type) + " @" + (e.filename || "") + ":" + (e.lineno || "")); }, true);
  window.addEventListener("unhandledrejection", function (e) { errs.push("rejection: " + ((e.reason && e.reason.message) || e.reason)); });
  var THEME = __THEME__, TOKS = __TOKS__;
  if (THEME) document.documentElement.setAttribute("data-theme", THEME);      // 沒給就完全不設（正式環境的樣子）
  try { localStorage.clear(); } catch (e) {}
  try { history.replaceState(null, "", "#cot"); } catch (e) { location.hash = "#cot"; }
  document.addEventListener("DOMContentLoaded", function () { document.documentElement.classList.remove("gfd-locked"); });
  function lum(c) {
    var m = (c || "").match(/rgba?\(([^)]+)\)/); if (!m) return null;
    var p = m[1].split(",").map(function (x) { return parseFloat(x); });
    var f = function (v) { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return { L: 0.2126 * f(p[0]) + 0.7152 * f(p[1]) + 0.0722 * f(p[2]), a: p.length > 3 ? p[3] : 1 };
  }
  function bgOf(el) { for (var e = el; e; e = e.parentElement) { var l = lum(getComputedStyle(e).backgroundColor); if (l && l.a > 0.5) return l.L; } return lum(getComputedStyle(document.body).backgroundColor).L; }
  function ratio(a, b) { var x = Math.max(a, b), y = Math.min(a, b); return (x + 0.05) / (y + 0.05); }
  function line() { var tab = document.getElementById("tab-cot"); return tab && !tab.hidden ? tab.querySelector('.cot-plot path.cot-line[data-m="bond"]') : null; }
  function finish() {
    var root = document.documentElement, p = line(), card = p ? p.closest(".card") : null;
    // 一個 CSS 顏色值在這張卡裡實際算出來是什麼顏色（var(--s3)、var(--cot-bond) 都在卡片裡面解析）
    function col(v) { if (!card) return null; var e = document.createElement("i"); e.style.color = v; card.appendChild(e); var c = getComputedStyle(e).color; card.removeChild(e); return c; }
    function bg(sel) { var e = card && card.querySelector(sel); return e ? getComputedStyle(e).backgroundColor : null; }
    var out = { errs: errs, w: window.innerWidth, mm: matchMedia("(prefers-color-scheme: dark)").matches, attr: root.getAttribute("data-theme"),
      bodyL: lum(getComputedStyle(document.body).backgroundColor).L, card: !!card, c1: !!(card && card.classList.contains("cot-c1")),
      bond: p ? getComputedStyle(p).stroke : null, s3: col("var(--s3)"), cotBond: col("var(--cot-bond)"),
      swCell: bg('.cot-cell[data-m="bond"] .cot-sw'), swBtn: bg('.cot-solo .chip[data-m="bond"] .cot-sw'), view: card && card.querySelector(".cot-wrap") ? card.querySelector(".cot-wrap").dataset.view : null,
      contrast: p && lum(getComputedStyle(p).stroke) ? ratio(lum(getComputedStyle(p).stroke).L, bgOf(card)) : null, toks: {} };
    var cs = getComputedStyle(root);
    TOKS.forEach(function (k) { out.toks[k] = cs.getPropertyValue(k).trim(); });
    var pre = document.createElement("pre"); pre.id = "__probe"; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  var t0 = Date.now();
  function poll() { if (line() || Date.now() - t0 > 20000) setTimeout(finish, 300); else setTimeout(poll, 100); }      // 等的是「債券線畫出來」這個狀態，不是固定時間
  window.addEventListener("load", function () { setTimeout(poll, 50); });
})();
</script>
"""


# ───────────────────────── 靜態：兩組暗色規則要成對 ─────────────────────────

def _blocks(css):
    """最外層的 (前導文字, 大括號裡的內容)。"""
    out, depth, start, pre0 = [], 0, 0, 0
    for i, ch in enumerate(css):
        if ch == "{":
            if depth == 0:
                pre, start = css[pre0:i].strip(), i + 1
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                out.append((pre, css[start:i]))
                pre0 = i + 1
    return out


def _decls(body):
    out = {}
    for part in body.split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip()] = re.sub(r"\s+", " ", v.strip())
    return out


def dark_rules(css):
    """回傳 (系統暗色那一組, data-theme="dark" 那一組)：各是 {選擇器去掉開頭之後剩下的部分: {屬性: 值}}。"""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    media, attr = {}, {}

    def take(pre, body, head, into):
        for sel in pre.split(","):
            sel = re.sub(r"\s+", " ", sel.strip())
            if sel.startswith(head):
                into.setdefault(sel[len(head):].strip(), {}).update(_decls(body))
    for pre, body in _blocks(css):
        if pre.startswith("@media"):
            if re.sub(r"\s+", "", pre) == "@media(prefers-color-scheme:dark)":
                for p2, b2 in _blocks(body):
                    take(p2, b2, MEDIA_PRE, media)
        elif not pre.startswith("@"):
            take(pre, body, ATTR_PRE, attr)
    return media, attr


def light_bond(css):
    """亮色主題這張卡自己的債券綠（.cot-c1 { --cot-bond: #rrggbb }）→ "rgb(r, g, b)"。"""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    m = re.search(r"(?:^|})\s*\.cot-c1\s*\{[^}]*--cot-bond:\s*#([0-9a-fA-F]{6})\s*;?[^}]*\}", css)
    if not m:
        return None
    x = m.group(1)
    return "rgb(%d, %d, %d)" % (int(x[0:2], 16), int(x[2:4], 16), int(x[4:6], 16))


def check_static(name, css):
    """一份樣式裡兩組暗色規則的檢查；回傳 (失敗訊息, 暗色代幣名稱)。"""
    f = []
    media, attr = dark_rules(css)
    show = lambda k: "根元素" if k == "" else k     # noqa: E731
    for k in sorted(set(media) | set(attr)):
        if k not in media:
            f.append(f"{name}：「{show(k)}」只有 :root[data-theme=\"dark\"] 那一條暗色規則，少了 @media (prefers-color-scheme: dark) 裡 :root:not([data-theme=\"light\"]) 的那一條（正式環境的暗色只走這一條）")
        elif k not in attr:
            f.append(f"{name}：「{show(k)}」只有 @media (prefers-color-scheme: dark) 那一條暗色規則，少了 :root[data-theme=\"dark\"] 的那一條")
        elif media[k] != attr[k]:
            diff = sorted(p for p in set(media[k]) | set(attr[k]) if media[k].get(p) != attr[k].get(p))
            f.append(f"{name}：「{show(k)}」兩條暗色規則的內容不一樣：{[(p, media[k].get(p), attr[k].get(p)) for p in diff[:4]]}")
    for side, d in (("@media (prefers-color-scheme: dark)", media), (':root[data-theme="dark"]', attr)):
        if d.get(".cot-c1") != {"--cot-bond": "var(--s3)"}:
            f.append(f"{name}：{side} 那一組裡沒有「.cot-c1 {{ --cot-bond: var(--s3); }}」（熱錢合成線債券線的暗色）：{d.get('.cot-c1')}")
        if "--s3" not in (d.get("") or {}):
            f.append(f"{name}：{side} 那一組裡沒有根元素的暗色代幣（--s3…）")
    toks = sorted(k for k in (attr.get("") or {}) if k.startswith("--"))
    return f, toks


def page_css(html):
    return "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", html, flags=re.S))


# ───────────────────────── 動態：模擬系統暗色 ─────────────────────────

def run_chrome(chrome, url, width, profile, flag):
    args = [chrome, "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", f"--window-size={width},1400", f"--user-data-dir={profile}",
            "--virtual-time-budget=30000", "--run-all-compositor-stages-before-draw", flag, "--dump-dom", url]
    r = subprocess.run(args, capture_output=True, text=True, timeout=180)
    m = re.search(r'<pre id="__probe">(.*?)</pre>', r.stdout, re.S)
    if not m:
        return None, (r.stderr or "")[-600:]
    return json.loads(H.unescape(m.group(1))), None


def inject(html, theme, toks):
    probe = PROBE.replace("__THEME__", json.dumps(theme)).replace("__TOKS__", json.dumps(toks))
    m = re.search(r"<head>\s*(<meta charset=\"utf-8\">)?", html)
    if not m:
        raise SystemExit("頁面沒有 <head>，無法注入探針")
    return html[:m.end()] + "\n" + probe + html[m.end():]


def judge(res, want_dark, want_mm, want_attr, light_rgb, ref_toks=None):
    """一次載入的判斷。want_dark＝這次應該是暗色；ref_toks＝強制 data-theme="dark" 那次量到的代幣（給系統暗色那幾次比）。"""
    f = []
    if res["errs"]:
        f.append(f"JS 錯誤：{res['errs'][:2]}")
    if not res["card"] or not res["c1"] or not res["bond"]:
        return f + [f"沒有找到熱錢合成線的債券線（卡片 {res['card']}、.cot-c1 {res['c1']}、線 {res['bond']}）"]
    if res["mm"] is not want_mm or res["attr"] != want_attr:
        f.append(f"載入條件不對：matchMedia(prefers-color-scheme: dark)＝{res['mm']}（應 {want_mm}）、<html data-theme>＝{res['attr']!r}（應 {want_attr!r}）")
    if want_dark and res["bodyL"] > 0.2:
        f.append(f"應該是暗色，頁面底色卻是亮的（亮度 {res['bodyL']:.3f}）")
    if not want_dark and res["bodyL"] < 0.5:
        f.append(f"應該是亮色，頁面底色卻是暗的（亮度 {res['bodyL']:.3f}）")
    if want_dark:
        if not (res["bond"] == res["s3"] == res["cotBond"]) or res["bond"] == light_rgb:
            f.append(f"暗色的債券線應該＝--s3（{res['s3']}）：線 {res['bond']}、--cot-bond {res['cotBond']}（亮色主題那個較深的綠是 {light_rgb}）")
    else:
        if res["bond"] != light_rgb or res["bond"] == res["s3"] or res["cotBond"] != light_rgb:
            f.append(f"亮色的債券線應該是這張卡自己較深的綠 {light_rgb}、不是 --s3（{res['s3']}）：線 {res['bond']}、--cot-bond {res['cotBond']}")
    # 規格 HS1（合併時調整）：預設看法是四張小圖（view＝split），「只看一個市場」的鈕只在疊成一張時才有 → 那時市場鈕色塊不存在、不比
    btn_ok = res["swBtn"] == res["bond"] or (res["swBtn"] is None and res.get("view") == "split")
    if res["swCell"] != res["bond"] or not btn_ok:
        f.append(f"讀數色塊（{res['swCell']}）、市場鈕色塊（{res['swBtn']}；看法 {res.get('view')}）要和債券線（{res['bond']}）同色")
    if not res["contrast"] or res["contrast"] < LINE_MIN:
        f.append(f"債券線對卡片底色的對比 {res['contrast']}（應 ≥ {LINE_MIN}）")
    if ref_toks is not None:
        diff = sorted(k for k in ref_toks if res["toks"].get(k) != ref_toks[k])
        if diff or not ref_toks:
            f.append(f"系統暗色下根元素的暗色代幣和 data-theme=\"dark\" 不一樣（{len(diff)}／{len(ref_toks)} 個）：{[(k, res['toks'].get(k), ref_toks[k]) for k in diff[:4]]}")
    return f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT), help="專案根目錄（要有建好的 dashboard.html 與 docs/）")
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    local, pub, css_p = root / "dashboard.html", root / "docs" / "index.html", root / "web" / "app.css"
    if not local.exists() or not pub.exists():
        print(f"SKIP：{root} 沒有建好的 dashboard.html 或 docs/index.html（先 python3 gfd.py build && python3 gfd.py build --public）")
        return 2
    src_local, src_pub, css = local.read_text(encoding="utf-8"), pub.read_text(encoding="utf-8"), css_p.read_text(encoding="utf-8")
    fails = []
    # 1. 靜態
    toks = []
    for name, text in (("web/app.css", css), ("dashboard.html 內嵌的樣式", page_css(src_local)), ("docs/index.html 內嵌的樣式", page_css(src_pub))):
        f, tk = check_static(name, text)
        media, attr = dark_rules(text)
        print(("  PASS " if not f else "  FAIL ") + f"靜態 {name}：系統暗色那一組 {len(media)} 條、data-theme=\"dark\" 那一組 {len(attr)} 條（{'、'.join(k or '根元素' for k in sorted(attr))}）、根元素暗色代幣 {len(tk)} 個"
              + ("" if not f else "  ← " + "；".join(f)))
        fails += f
        toks = toks or tk
    light_rgb = light_bond(page_css(src_local))
    if not light_rgb:
        fails.append("找不到亮色主題的「.cot-c1 { --cot-bond: #… }」（測試的前提）")
    # 2. 動態
    chrome = T.find_chrome()
    if not chrome:
        print("SKIP：找不到無頭 Chromium（設 GFD_CHROME 或安裝 Playwright 的 chromium_headless_shell）；靜態檢查" + ("通過" if not fails else "失敗"))
        return 1 if fails else 2
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_webtest_"))
    srv = None
    try:
        site = tmp / "site"
        shutil.copytree(root / "docs", site)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(T._Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        n = [0]

        def load(mode, theme, width, flag):
            n[0] += 1
            if mode == "file":
                page = tmp / f"local_{n[0]}.html"
                page.write_text(inject(src_local, theme, toks), encoding="utf-8")
                url = page.as_uri()
            else:
                page = site / f"probe_{n[0]}.html"
                page.write_text(inject(src_pub, theme, toks), encoding="utf-8")
                url = f"http://127.0.0.1:{port}/{page.name}"
            return run_chrome(chrome, url, width, tmp / f"prof_{n[0]}", flag)

        def report(name, res, err, f):
            if res is None:
                f = ["瀏覽器沒有回傳探針結果：" + (err or "")]
            print(("  PASS " if not f else "  FAIL ") + name + ("" if res is None else f"：系統暗色 {res['mm']}、data-theme {res['attr']!r}、底色亮度 {res['bodyL']:.3f}、債券線 {res['bond']}、--s3 {res['s3']}、對比 {res['contrast'] and round(res['contrast'], 2)}")
                  + ("" if not f else "  ← " + "；".join(f)))
            fails.extend(f"{name}：{x}" for x in f)
        # 對照：強制 data-theme="dark"（系統亮色）→ 暗色，代幣的對照值
        ref, err = load("file", "dark", 1280, LIGHT_FLAG)
        report('對照 file 1280px 系統亮色＋data-theme="dark"', ref, err, judge(ref, True, False, "dark", light_rgb) if ref else [])
        ref_toks = ref["toks"] if ref else {}
        # 先看這個瀏覽器認不認模擬系統暗色的旗標
        first, err = load("file", None, 1280, DARK_FLAG)
        if first is not None and first["mm"] is not True:
            print(f"  NOTE 這個無頭瀏覽器不認 {DARK_FLAG}（matchMedia 不成立）：沒辦法模擬系統暗色，動態部分沒有測，只做了靜態檢查（兩組暗色規則成對）。")
        else:
            report("file 1280px 系統暗色、不設 data-theme", first, err, judge(first, True, True, None, light_rgb, ref_toks) if first else [])
            for mode, width in (("file", 390), ("http", 1280), ("http", 390)):
                res, err = load(mode, None, width, DARK_FLAG)
                report(f"{mode} {width}px 系統暗色、不設 data-theme", res, err, judge(res, True, True, None, light_rgb, ref_toks) if res else [])
            res, err = load("file", None, 1280, LIGHT_FLAG)
            report("對照 file 1280px 系統亮色、不設 data-theme", res, err, judge(res, False, False, None, light_rgb) if res else [])
            res, err = load("file", "light", 1280, DARK_FLAG)
            report('對照 file 1280px 系統暗色＋data-theme="light"', res, err, judge(res, False, True, "light", light_rgb) if res else [])
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    print("DARK MEDIA WEB TEST", "PASSED" if not fails else f"FAILED（{len(fails)} 項）")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
