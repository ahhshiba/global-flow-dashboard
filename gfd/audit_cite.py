"""數字稽核 E：知識檔的出處（2026-11-26，規格 K）。

離線：每一條有 quote（原文摘錄）的敘述，把 text（與 value）裡的每個數字抽出來，換算單位後看是否出現在同一條 quote 裡
（4 位數年份也可以對 as_of 或網址裡的年份；月份可以對 quote 裡的英文月份名）。
  通過＝每個數字都找得到；不符＝至少一個數字在 quote 裡找不到（逐一列出，常見是推算出來的數字或 quote 只摘了一部分——要人看）。
  結構化欄位（usd_bn 規模、return_pct 報酬）一定要在 quote 裡找得到，找不到也算不符。
  比對的容許誤差事前寫死：敘述的數字四捨五入到它自己顯示的位數後相等（例：1,450 億＝145 billion；約 18 億＝1.8 billion），正負號不比（「跌 37%」對 lost 37 percent）。
連線（--online，手動）：抓 url（通用 User-Agent，不送個資；每個網域兩次請求至少隔 2 秒；PDF 用 pdftotext 轉文字），
  quote 用 " / "、"..."、"…" 切成幾段，每段去掉空白差異後要出現在網頁文字裡。403／驗證碼／逾時＝打不開（無法驗證），不重試。
"""
import collections
import html
import json
import re
import subprocess
import tempfile
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request

CAT = "cite"
FILES = ["inst_scale.toml", "bridgewater_profile.toml", "berkshire_profile.toml", "crash_playbook.toml", "institutions.toml", "mechanisms/lehman08.toml"]
UA = "global-flow-dashboard research tool"
MONTHS = {m: i + 1 for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"])}
MONTHS.update({m[:3]: v for m, v in list(MONTHS.items())})
MONTHS["sept"] = 9
ZH_UNIT = {"兆": 1e12, "億": 1e8, "萬": 1e4}
EN_UNIT = {"trillion": 1e12, "tn": 1e12, "billion": 1e9, "bn": 1e9, "b": 1e9, "million": 1e6, "mn": 1e6, "m": 1e6, "mil": 1e6, "thousand": 1e3, "k": 1e3}
_ZNUM = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*(兆|億|萬|%|％|個百分點|bp)?")
_ENUM = re.compile(r"(?:(?<=US\$)|(?<=USD)|(?<![\w.]))\$?(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*(trillion|tn|billion|bn|b|million|mn|mil|m|thousand|k|percent|per cent|%|bp|basis points)?(?![a-z])", re.I)


def entries(know_dir):
    out = []
    for fn in FILES:
        p = know_dir / fn
        if not p.exists():
            continue
        d = tomllib.loads(p.read_text(encoding="utf-8"))

        def walk(o, path):
            if isinstance(o, dict):
                if o.get("quote"):
                    out.append(dict(file=fn, path=path, text=str(o.get("text") or ""), value=str(o.get("value") or ""), quote=str(o["quote"]),
                                    url=str(o.get("url") or ""), as_of=str(o.get("as_of") or o.get("year") or ""), derived=o.get("derived"),
                                    usd_bn=o.get("usd_bn"), return_pct=o.get("return_pct"), quality=o.get("source_quality"),
                                    more=[dict(url=str(m.get("url") or ""), quote=str(m.get("quote") or ""), source_quality=m.get("source_quality"))
                                          for m in (o.get("more") or []) if isinstance(m, dict)]))
                for k, v in o.items():
                    walk(v, f"{path}.{k}" if path else k)
            elif isinstance(o, list):
                for i, v in enumerate(o):
                    walk(v, f"{path}[{i}]")
        walk(d, "")
    return out


_ISO = re.compile(r"(?<!\d)((?:18|19|20)\d\d)-(\d\d)(?:-(\d\d))?(?!\d)")


def text_dates(s):
    """敘述裡的 ISO 日期（YYYY-MM 或 YYYY-MM-DD）→ [字串]；抽出來另外比（年月對 as_of、quote 的年份與月份名、網址）。"""
    return [m.group(0) for m in _ISO.finditer(s)]


def text_numbers(s):
    """敘述 → [(顯示字串, 數值（基本單位）, 容許誤差, 是否年份, 是否月份)]（ISO 日期先拿掉）。範圍「500～600 億」前一個數字沿用後面的單位。"""
    s = _ISO.sub(" ", s)
    ms = list(_ZNUM.finditer(s))
    out = []
    for k, m in enumerate(ms):
        unit = m.group(3)
        if unit is None and k + 1 < len(ms) and ms[k + 1].group(3) in ZH_UNIT and re.fullmatch(r"\s*[～~\-–到至]\s*", s[m.end():ms[k + 1].start()]):
            unit = ms[k + 1].group(3)
        whole = m.group(1).replace(",", "")
        dec = m.group(2) or ""
        v = float(whole + dec)
        mult = ZH_UNIT.get(unit, 1.0)
        nd = len(dec) - 1 if dec else 0
        after = s[m.end():m.end() + 2]
        is_year = unit is None and not dec and 1800 <= v <= 2100 and len(whole) == 4
        is_month = unit is None and not dec and after.lstrip().startswith("月")
        out.append((m.group(0).strip(), v * mult, 0.5 * 10 ** -nd * mult, is_year, is_month))
    return out


def quote_numbers(q):
    vals, months = [], set()
    for m in _ENUM.finditer(q):
        u = (m.group(3) or "").lower()
        v = float(m.group(1).replace(",", "") + (m.group(2) or ""))
        vals.append(v * EN_UNIT.get(u, 1.0))
        if not u and "," in m.group(1):
            vals.append(v * 1e6)                   # 財報表格的數字通常以百萬為單位（例 109,267＝1,092.67 億）
        if u in ("b", "m") and not q[m.start():m.end()].startswith("$"):
            vals.append(v)                     # 「5 m」可能只是 5 公尺／5 個月：兩種都收
    for m in _ZNUM.finditer(q):              # quote 偶爾是中文（例如中文出處）
        vals.append(float(m.group(1).replace(",", "") + (m.group(2) or "")) * ZH_UNIT.get(m.group(3), 1.0))
    for w in re.findall(r"[A-Za-z]+", q):
        if w.lower() in MONTHS:
            months.add(MONTHS[w.lower()])
    return vals, months


def _hint(n, nums):
    for a in nums:
        for b in nums:
            if a != b and abs(abs(a - b) - n) < 1e-9:
                return f"（{n:g} 可能是推算：{max(a, b):g} − {min(a, b):g}）"
    return ""


_EXPR_NUM = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")


def eval_derived(expr):
    """選用欄位 derived（例 "2008 − 1975 = 33"）：左邊只准數字、+ − × ÷ 與括號；真的算一遍，和右邊比（四捨五入到右邊的位數）。
    → (成立?, 左邊用到的數字, 右邊的值, 說明)。"""
    if "=" not in expr:
        return False, [], None, "算式沒有「=」"
    lhs, rhs = expr.rsplit("=", 1)
    rv = _EXPR_NUM.findall(rhs)
    if len(rv) != 1:
        return False, [], None, "算式右邊要剛好一個數字"
    nums = [float(x.replace(",", "")) for x in _EXPR_NUM.findall(lhs)]
    py = lhs.replace("−", "-").replace("–", "-").replace("×", "*").replace("x", "*").replace("÷", "/").replace("％", "").replace("%", "")
    py = _EXPR_NUM.sub(lambda m: m.group(0).replace(",", ""), py)
    if not re.fullmatch(r"[\d.\s+\-*/()]+", py):
        return False, nums, None, f"算式左邊有數字與運算符號以外的字：{lhs.strip()}"
    try:
        val = eval(py, {"__builtins__": {}}, {})       # 只剩數字與運算符號（上一行已檢查）
    except Exception as ex:  # noqa: BLE001
        return False, nums, None, f"算式算不出來：{ex}"
    r = float(rv[0].replace(",", ""))
    nd = len(rv[0].split(".")[1]) if "." in rv[0] else 0
    ok = abs(val - r) <= 0.5 * 10 ** -nd + 1e-9
    return ok, nums, r, ("" if ok else f"算式不成立：左邊算出 {val:g}，右邊寫 {rv[0]}")


CONST = (1.0, 100.0, 1000.0)      # 換算常數（百分比、千分位、基點）：derived 運算元裡出現時不必在原文找到


def check_offline(e, file_quotes=()):
    """→ (結果 pass／review／fail, 對不上的數字清單, 說明)。fail 只用在 derived 算式不成立。
    敘述的每個數字要在 quote ∪ more[].quote ∪ derived 的運算元與結果裡；derived 由這裡獨立再算一遍，運算元要在 quote／more 找得到
    （換算常數 1、100、1000 除外）；derived 的結果可以和敘述差一個單位級距（10³／10⁶／10⁹／10¹²，算式用出處的單位，例 billion）。"""
    qv, qm = quote_numbers(e["quote"])
    for m in e.get("more") or []:
        a, b = quote_numbers(m["quote"])
        qv = list(qv) + list(a)
        qm = set(qm) | set(b)
    dnote, dvals = [], []
    for expr in [x for x in re.split(r"[；;]\s*", str(e.get("derived") or "")) if x.strip()]:
        ok, nums, r, why = eval_derived(expr)
        if not ok:
            return "fail", [expr], f"derived「{expr}」{why}"
        bad = [n for n in nums if n not in CONST and not any(abs(n - q) <= 1e-9 * max(1, abs(q)) for q in qv)]
        if bad:
            return "review", [f"{n:g}" for n in bad], f"derived「{expr}」算式成立，但式中 {'、'.join(f'{n:g}' for n in bad)} 在 quote／more 找不到"
        dvals += [r * 10 ** k for k in (0, 3, 6, 9, 12)] + list(nums)
        dnote.append(f"derived「{expr}」獨立驗算成立、運算元都在原文")
    qv = list(qv) + dvals
    years = set(re.findall(r"(?<!\d)(1[89]\d\d|20\d\d)(?!\d)", e["as_of"] + " " + e["url"]))
    as_nums = {int(x) for x in re.findall(r"\d+", e["as_of"])}
    miss = []
    allnums = []
    for t in (e["text"], e["value"]):
        for disp, v, tol, is_year, is_month in text_numbers(t):
            allnums.append(v)
            if any(abs(abs(v) - abs(q)) <= tol + 1e-9 * max(1.0, abs(q)) for q in qv):
                continue
            if is_year and str(int(v)) in years:
                continue
            if is_month and (int(v) in qm or int(v) in as_nums):
                continue
            miss.append(disp)
        for d in text_dates(t):
            y, mo = d[:4], int(d[5:7])
            if (d[:7] in e["as_of"]) or (y in years and (mo in qm or str(mo) in e["url"] or d[:7].replace("-", "/") in e["url"])) or d in e["quote"]:
                continue
            miss.append(d)
    struct = []
    for f, mult in (("usd_bn", 1e9), ("return_pct", 1.0)):
        x = e.get(f)
        if x in (None, "", 0, 0.0):
            continue
        try:
            x = float(x)
        except (TypeError, ValueError):
            continue
        dec = len(str(x).split(".")[1].rstrip("0")) if "." in str(x) else 0
        tol = 0.5 * 10 ** -dec * mult
        if not any(abs(abs(x * mult) - abs(q)) <= tol + 1e-9 * abs(q) for q in qv):
            struct.append(f"{f}={x:g}")
    hints = "".join(_hint(float(re.sub(r"[^\d.]", "", m) or 0), allnums) for m in miss if re.sub(r"[^\d.]", "", m))
    if struct or miss:
        why = ("結構化欄位在原文找不到：" + "、".join(struct) + "；" if struct else "") + ("原文找不到的數字：" + "、".join(miss) if miss else "") + hints
        return "review", miss + struct, why
    return "pass", [], "；".join(dnote)


def audit(book, know_dir, log=print):
    n0 = len(book.rows)
    E = entries(know_dir)
    fq = {}
    for e in E:
        fq.setdefault(e["file"], []).extend(quote_numbers(e["quote"])[0])
    for e in E:
        sub = f"{e['file']}｜{e['path']}"
        res, miss, why = check_offline(e)
        page = (e["text"] + (f"｜value：{e['value']}" if e["value"] else ""))[:300]
        note = f"quote：{e['quote'][:240]}" + (f"｜{why}" if why else "")
        if not re.search(r"\d", e["text"] + e["value"]) and not any(e.get(f) for f in ("usd_bn", "return_pct")):
            book.passed(CAT, "敘述沒有數字（只核對連線）", page, None, subject=sub, source=e["url"], note=note, tol="—")
            continue
        tol = "四捨五入到敘述的位數後相等"
        if res == "pass":
            book.passed(CAT, "敘述的數字都出現在原文摘錄裡", page, "全部找得到", subject=sub, source=e["url"], note=note, tol=tol)
        elif res == "review":
            book.review(CAT, "敘述的數字都出現在原文摘錄裡", page, "找不到：" + "、".join(miss), subject=sub, source=e["url"], note=note, tol=tol)
        else:
            book.failed(CAT, "derived 算式成立", page, "；".join(miss), subject=sub, source=e["url"], note=note, tol="算式算一遍")
    log(f"[audit cite] 離線完成：{len(E)} 條、{len(book.rows) - n0} 筆")
    return E


def _norm_text(s):
    """比對前的文字正規化（修稽核自己的文字擷取，不是放寬）：HTML 實體、各式引號與破折號、PDF 斷行連字號合併、
    數字千分位裡的空白（1, 234 → 1,234）、壓縮空白、小寫。"""
    s = html.unescape(s)
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("—", "-").replace("–", "-").replace("\xa0", " ")
    s = s.replace("\u00ad", "").replace("ﬁ", "fi").replace("ﬂ", "fl")
    s = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", s)          # 斷行連字號
    s = re.sub(r"(\d),\s+(\d{3})\b", r"\1,\2", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def _strip_pages(txt):
    """PDF：去掉頁首頁尾（同一行在 3 頁以上重複出現、或只有頁碼的行）。"""
    pages = txt.split("\f")
    if len(pages) < 3:
        return txt
    cnt = collections.Counter(l.strip() for p in pages for l in set(p.splitlines()[:3] + p.splitlines()[-3:]) if l.strip())
    rep = {l for l, n in cnt.items() if n >= 3}
    keep = []
    for p in pages:
        keep.append("\n".join(l for l in p.splitlines() if l.strip() not in rep and not re.fullmatch(r"\s*\d{1,4}\s*", l)))
    return "\n".join(keep)


def _tokens(s):
    return re.findall(r"[a-z0-9]+", _norm_text(s))


def _fetch(url, last, timeout=30):
    host = urllib.parse.urlsplit(url).netloc
    wait = 2.0 - (time.monotonic() - last.get(host, -99))
    if wait > 0:
        time.sleep(wait)
    last[host] = time.monotonic()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/pdf,*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body, enc = r.read(), (r.headers.get("Content-Encoding") or "").lower()
        if body[:2] == b"\x1f\x8b" or "gzip" in enc:          # 有些伺服器沒被要求也回 gzip（kursiv、realclearmarkets）
            import gzip
            try:
                body = gzip.decompress(body)
            except OSError:
                pass
        return body, r.headers.get("Content-Type") or ""


def _pdf_texts(body):
    out = []
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(body)
        f.flush()
        for args in ([], ["-layout"]):
            out.append(subprocess.run(["pdftotext", "-q", *args, f.name, "-"], capture_output=True, timeout=180).stdout.decode("utf-8", "replace"))
    return out


def online(book, E, log=print, fetcher=None, cache_dir=None):
    """每個網址抓一次（同一網址多條共用；抓到的文字存 cache_dir，之後不重抓）。
    結果：找得到＝通過；網頁打不開＝無法驗證；PDF 正規化後字都在、只是順序不同（欄位順序）＝待人工核對；正規化後仍明確不在＝不符。"""
    import hashlib
    mem, last = {}, {}
    st = dict(n=0, ok=0, closed=0, mismatch=0, review=0, requests=0, cached=0)
    items = []
    for e in E:
        items.append((e, e["url"], e["quote"], ""))
        for j, m in enumerate(e.get("more") or []):
            items.append((e, m["url"], m["quote"], f"｜more[{j}]"))
    for e, url0, quote, tag in items:
        e = dict(e, quote=quote)
        url = url0.split(" ")[0]
        sub = f"{e['file']}｜{e['path']}{tag}"
        st["n"] += 1
        if not url.startswith("http"):
            book.unverifiable(CAT, "原文摘錄出現在網頁上", e["quote"][:200], "沒有網址", subject=sub)
            st["closed"] += 1
            continue
        if re.search(r"(^|\.)(sec\.gov|yahoo\.com|cftc\.gov)$", urllib.parse.urlsplit(url).netloc):
            book.unverifiable(CAT, "原文摘錄出現在網頁上", e["quote"][:200], "規定不連 SEC／Yahoo／CFTC，這條不抓", subject=sub, source=url)
            st["closed"] += 1
            continue
        if url not in mem:
            cp = (cache_dir / (hashlib.sha1(url.encode()).hexdigest()[:20] + ".json")) if cache_dir else None
            got = None
            if cp and cp.exists():
                try:
                    got = json.loads(cp.read_text(encoding="utf-8"))
                    t0 = "".join(got.get("texts") or [])[:20000]
                    if t0 and t0.count("\ufffd") > 0.01 * len(t0):     # 舊快取是沒解壓的 gzip（亂碼）：重抓
                        got = None
                    else:
                        st["cached"] += 1
                except ValueError:
                    got = None
            if got is None:
                try:
                    body, ctype = (fetcher or _fetch)(url, last)
                    st["requests"] += 1
                    if b"%PDF" in body[:1024] or "pdf" in ctype:
                        got = dict(pdf=True, texts=[_strip_pages(t) for t in _pdf_texts(body)], err=None)
                    else:
                        txt = body.decode("utf-8", "replace")
                        txt = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", txt)
                        txt = re.sub(r"<[^>]+>", " ", txt)
                        low = txt.lower()
                        if re.search(r"captcha|verify you are human|access denied|just a moment", low[:5000]) and len(low) < 20000:
                            got = dict(pdf=False, texts=[], err="回的是驗證碼或拒絕頁")
                        else:
                            got = dict(pdf=False, texts=[txt], err=None)
                except urllib.error.HTTPError as ex:
                    st["requests"] += 1
                    got = dict(pdf=False, texts=[], err=f"HTTP {ex.code}")
                except Exception as ex:  # noqa: BLE001
                    got = dict(pdf=False, texts=[], err=type(ex).__name__)
                if cp and not got["err"]:
                    cp.parent.mkdir(parents=True, exist_ok=True)
                    cp.write_text(json.dumps(dict(url=url, **got), ensure_ascii=False), encoding="utf-8")
            mem[url] = dict(got, norm=[_norm_text(t) for t in got["texts"]], toks=[set(_tokens(t)) for t in got["texts"]],
                            letters=[re.sub(r"[^a-z]", "", _norm_text(t)) for t in got["texts"]] if got.get("pdf") else [])
        G = mem[url]
        if G["err"]:
            book.unverifiable(CAT, "原文摘錄出現在網頁上", e["quote"][:200], f"網頁打不開（{G['err']}），不重試", subject=sub, source=url)
            st["closed"] += 1
            continue
        frags = [f for f in re.split(r"\s+/\s+|\.\.\.|…", e["quote"]) if len(_norm_text(f)) >= 8]
        miss = [f for f in frags if not any(_norm_text(f) in t for t in G["norm"])]
        if not miss:
            book.passed(CAT, "原文摘錄出現在網頁上", e["quote"][:200], "找得到", subject=sub, source=url, tol="正規化後逐段相同")
            st["ok"] += 1
            continue
        lett = [f for f in miss if G["pdf"] and len(re.sub(r"[^a-z]", "", _norm_text(f))) >= 12
                and any(re.sub(r"[^a-z]", "", _norm_text(f)) in L for L in G["letters"])]
        if G["pdf"] and len(lett) == len(miss):
            book.passed(CAT, "原文摘錄出現在網頁上", e["quote"][:200], "字母序列相符（PDF 數字字型抽不出）", subject=sub, source=url,
                        tol="正規化後逐段相同；PDF 抽不出數字時只比字母序列", note="字母序列相符（PDF 數字字型抽不出）：數字本身沒有在 PDF 文字裡核對到")
            st["ok"] += 1
            st["letters"] = st.get("letters", 0) + 1
            continue
        order = [f for f in miss if G["pdf"] and any(set(_tokens(f)) <= tk for tk in G["toks"])]
        if len(order) == len(miss):
            book.review(CAT, "原文摘錄出現在網頁上", e["quote"][:200], "PDF 裡每個字都在，但連續比對不到：" + "｜".join(m[:80] for m in miss), subject=sub, source=url,
                        tol="正規化後逐段相同", note="多半是 PDF 表格的欄位順序或版面（字都在、順序不同）；要人看")
            st["review"] += 1
        else:
            book.failed(CAT, "原文摘錄出現在網頁上", e["quote"][:200], "網頁上找不到：" + "｜".join(m[:80] for m in miss), subject=sub, source=url,
                        tol="正規化後逐段相同", note=("PDF" if G["pdf"] else "網頁") + "抓到了、正規化後仍找不到（有些字根本不在文字裡）；可能是網頁改版、付費牆或摘錄有改寫")
            st["mismatch"] += 1
    log(f"[audit cite] 連線完成：{st}")
    return st
