"""網頁測試共用（2026-12-06，規格 Y＋規格 W）：「四大市場熱錢合成線」那張卡（web/js/23-cot.js 的 cotChart）的探針與比對。
tests/test_cot_tab.py 用：COT_Y 是放進探針的一段 JS（function cotY，做完呼叫 views()），check_all()／check_persist() 用 docs/data/cot.json 算期望值逐項比對。

這張卡有兩種看法：綜整（四條線一張圖，可只看一個市場）與分開（四張小圖，一張一個市場），三種縱軸：金額（億美元，預設）／z 分數／淨部位占未平倉 %。
探針照下面的順序操作並在每一步拍一張「快照」：
  預設（綜整・金額・對沖基金口徑・全期）→ 十字線三週（含算不出金額的一週、滿 1 萬億的一週）／觸控／鍵盤 → 逐一只看一個市場 → 回全部 →
  點編號、點直帶、鍵盤 Enter／空白鍵選段 → 事件開關 → z（十字線，含 z 還沒開始的一週）→ 占比 → 分開（十字線在三張不同的圖上、點編號、點直帶）→ z →
  金額（每張小圖自己的 Y 範圍）→ 大型投機客口徑（線開始前的空白處小字）→ 回綜整（小字改寫在讀數格）→ 只看商品 → 分開・z → 10 年（Home 鍵）→ 5 年 →
  回綜整（Home 鍵）→ 金額 → 只看債券。
  2026-12-07 補三張：占比＋只看股票、z＋只看股票（縱軸名稱的文字與位置）、大型投機客口徑＋占比＋只看商品。共 25 張。
另外三次「重新載入」：把第一次跑完時 localStorage 裡的 gfd:cot:* 原樣種回去再開一次頁面，看它記不記得看法、縱軸（新鍵 gfd:cot:yaxis）、只看哪個市場、事件開關；
以及只種舊鍵 gfd:cot:mode（擁有者的瀏覽器存過「占比」）→ 要被忽略，看到的仍是金額。check_nousd()：資料沒有金額鍵的副本 → 沒有「金額」那顆鈕、退回 z、不報錯。

2026-12-07 規格 HS1：預設改成「四張小圖・金額・對沖基金口徑・全期・聯準會色帶關」，順序 股票→債券→外匯→商品；看法記在新鍵 gfd:cot:look（舊鍵 gfd:cot:view 不再讀），
聯準會色帶記在 gfd:cot:fed。探針先拍預設（四張小圖）、記下「進階」預設關著再打開它，然後按「疊成一張」，從上面那串原本的操作開始（上面的「預設」從此指疊成一張那張）。
另加：每張小圖標題列一句結論逐字對資料（含 13 週前比較、null 不寫）、0 線上下塗色在正確一側、「0＝賭漲賭跌一樣多」只在第一張、右上角「這張最大約 ±N 億美元」、
橫軸「年份」、聯準會色帶開／關兩張快照。用詞全部改白話（賭漲／賭跌），比對的字串跟著改。

快照比對（每一張）：幾張圖、每張幾條線、線是哪個市場與顏色；每條線逐點的 x＝那一週的日期、y＝那一週的值（用 svg 上標的座標換算）；
Y 範圍四張圖相同、包住資料而且不多留；刻度文字＝格式化的刻度值、格線在刻度值的位置、0 那條線比別的粗並寫著「0＝平常／0＝多空相等」；
灰色直帶數＝期間內的段數、左右邊＝段前 4 週／段內低點；編號 1…N 在直帶正上方；聯準會色帶；年份刻度；事件圓點；標題列的最新值與白話；
切換鈕的字與按下狀態；沒有「事件」「段」兩個孤立小字；卡片裡沒有東西超出視窗右邊；圖上的字對比 ≥ 4.5。
規格 W 另外比：兩軸名稱（縱軸隨模式換、在圖內、不壓刻度；橫軸「時間（年）」恰好一個）；金額模式債券線＝usd.bond_split 的美債期貨、讀數附聯邦基金；
分開＋金額每張圖自己的 Y 範圍；刻度千分位；滿 1 萬億加「約 … 兆美元」；「0＝…」不壓在線上（放不下就寫在圖例）；線開始前空白處的小字日期對 usd.first；
圖下方常駐灰字只在金額模式、不落入 89-limfold.js 的選擇器；「這張圖怎麼讀」的金額段逐句等於資料（rules／caveats／note／sources／27 列表）。
說明文字（usd.rules、usd.caveats…）一律和資料逐句比，不把句子寫死在這裡（後端會微調措辭）。
2026-12-07（小瑕疵收尾）另外比：
  圖上的字（0＝…、方向字、空白處小字）用「字框 × 每一段線」判斷有沒有被線穿過（不只看線的端點）、彼此不疊、不壓刻度；「0＝…」緊貼 0 線，
  沒畫在圖上的那張圖要真的是左端上下兩個位置都被線擋住；方向字沒畫的要真的是靠邊那個角落被擋住。探針的 sweep() 另外把全部狀態
  （2 種看法 × 2 個口徑 × 3 種縱軸 × 3 種期間 ×「全部＋四個市場」＝綜整 90 個狀態＋分開 72 張小圖）掃一遍，只量字框、線與 0 線的位置（check_sweep）。
  圖上方「縱軸＝…」那句兩個方向都要寫（往上＝…、往下＝…）。字型晚到（document.fonts 的 loadingdone）時字寬變了要重畫一次、沒變不重畫。
  線：對卡片底色的對比 ≥ 3.0；四條線一樣粗；債券線亮色主題不是 --s3 且對比 ≥ 3.5、暗色主題＝--s3；讀數色塊、市場鈕色塊和線同色；只看債券時也一樣。
  「聯邦基金期貨另計：…（約 … 兆美元）」括號那一段只佔一行。手機（≤560px）縱軸鈕寫「金額（億美元）」、另兩顆短名、控制列不多一行以上。
  「這張圖怎麼讀」的 27 個標的：手機是每個標的一塊直排（沒有表頭、不橫捲、欄名來自 data-th），桌機是表格；文字逐格對資料（check_how_usd）。
  標的熱度表的「金額」欄（check_heat）：27 列逐格＝now[].usd（千分位、小數 1 位、正負號，null「—」）、排在淨部位後面、表下灰字＝算法＋usd.rules 的那一句、
  不落入 89-limfold.js 的選擇器、整頁不橫捲；沒有金額鍵的副本沒有這一欄也沒有灰字。
2026-12-07（第二輪，補驗收者點出的缺口）：
  「0＝…」盡量畫在圖上：sweep() 對每一張沒有畫「0＝…」的圖，沿著 0 線自己找一遍（不用頁面的找法：把每一段線切到 0 線上面／下面那一條橫帶裡，
  看橫帶裡有沒有一段夠寬、沒有任何線經過的空白）。找得到＝0 線旁明明放得下、不壓線卻沒畫 → 失敗（check_sweep）。
  「夠寬」取得比頁面嚴：字寬＋頁面的搜尋間隔 ZERO_STEP＋左右各 ZERO_PAD，橫帶的高度也比字高多留 10px，所以只要這裡找得到，頁面每 8px 試一次一定試得到其中一個位置
  （把「沿 0 線每 8px 找空位」拿掉、只試左右兩端時，會在這裡失敗）。前提（字的高度、頁面量的字寬和這裡量的差不多）不成立時另外報錯，不會默默放過。
  標的熱度「看數字」的摘要：有金額欄時寫「…（淨部位）、金額（億美元）、和自己 3 年比…」，沒有金額鍵的副本不寫「金額」（check_heat）。
"""
import copy
import datetime
import json
import pathlib
import re
from decimal import ROUND_HALF_UP, Decimal

# 2026-12-07（規格 HS1，高中生看得懂）：白話改寫——標題列的方向短句、0 線標籤、方向字、兩軸名稱、切換鈕的字都換了；預設看法改成「四張小圖」。
# 改前：UP＝「往上＝做多外幣（做空美元）」…、ZERO＝「0＝多空金額相等／0＝平常／0＝多空相等」、ARROW＝「↑ 淨多單」…、YNAME＝「淨部位金額（億美元）」…、XNAME＝「時間（年）」
UP = {"fx": "↑賭美元跌（外幣漲）／↓賭美元漲（外幣跌）", "bond": "↑賭債券漲（利率跌）／↓賭債券跌（利率漲）", "equity": "↑賭股票漲／↓賭股票跌", "commodity": "↑賭商品漲／↓賭商品跌"}      # 規格寫死的四句
BET = {"fx": ["賭美元跌（外幣漲）", "賭美元漲（外幣跌）"], "bond": ["賭債券漲", "賭債券跌"], "equity": ["賭漲", "賭跌"], "commodity": ["賭漲", "賭跌"]}      # 一句結論與白話裡的方向詞
ORDER = ["equity", "bond", "fx", "commodity"]          # 規格 HS1：四個市場的順序（股票→債券→外匯→商品）
TITLE = "大戶在四個市場是賭漲還是賭跌？賭多大？"
SUB = "線在 0 上面＝賭漲的錢比較多；在 0 下面＝賭跌的錢比較多。離 0 越遠，賭得越大。"
KEEP_CMP = "四個市場的金額不能互相比大小，只能各自和過去比。"
USD_NOTE = "金額＝淨口數 × 一口的合約規模 × 當時價格，是這些合約代表的總值（名目金額），不是保證金，也不是流進流出的錢。債券用面額。各市場金額只適合自己和自己的過去比。"
COLOR = {"fx": "var(--s1)", "bond": "var(--cot-bond, var(--s3))", "equity": "var(--s2)", "commodity": "var(--s7)"}                         # 23-cot.js 的 COT_LINE_COLOR（債券：這張卡自己的綠）
LINE_MIN, BOND_LIGHT_MIN = 3.0, 3.5     # 線對卡片底色的最低對比；亮色主題的債券線（2026-12-07 起這張卡改用較深的綠，不再靠加粗）
ZERO = {"usd": "0＝賭漲賭跌一樣多", "z": "0＝和平常一樣", "pos": "0＝賭漲賭跌一樣多"}
ARROW = {"usd": ["↑ 賭漲的多", "↓ 賭跌的多"], "z": ["↑ 比平常偏賭漲", "↓ 比平常偏賭跌"], "pos": ["↑ 賭漲的多", "↓ 賭跌的多"]}
YNAME = {"usd": "賭漲減賭跌（億美元）", "z": "和自己平常比（z 分數）", "pos": "占全部合約的比例（%）"}       # 縱軸名稱（規格 HS1）
YSHORT = {"usd": "賭漲減賭跌（億美元）", "z": "和平常比", "pos": "占全部合約（%）"}                         # 分開看的小圖放不下整句，用短的
XNAME = "年份"
AXIS_UNIT = {"usd": "億美元", "z": "z 分數", "pos": "%"}
BOND_USD, FF_USD = "債券（美債期貨）", "短期利率期貨另外算"
MODE_BTN = {"usd": "金額（億美元）", "z": "和自己平常比（z 分數）", "pos": "占全部合約的比例（%）"}
MODE_BTN_NARROW = {"usd": "金額（億美元）", "z": "和自己平常比", "pos": "占全部合約的比例"}       # 手機（≤560px）：括號裡的補充不顯示，只有金額帶單位
PAD_FREE = 2.5                 # 「這個位置放不放得下字」：頁面在字框四周留 2px，這裡多留一點，才不會把頁面認定放不下的位置當成放得下
ZERO_STEP, ZERO_PAD = 8, 3     # 沿 0 線找「0＝…」放不放得下：頁面每 8px 試一個位置（README「圖上的字不壓線」）；這裡要的空白＝字寬＋8＋左右各 3（再多 1px，邊界不算）
ZERO_A, ZERO_D, ZERO_DW = (7, 15), 5, 2    # 上面那個算法成立的前提：「0＝…」的字基線以上 7～15px、以下 ≤ 5px（11px 字級）；頁面用畫布量的字寬和這裡用 getBBox 量的差 ≤ 2px


def ctl(usd_ok=True):
    """切換鈕（規格 HS1）：預設看得到的只有「期間」「看法」兩組；「縱軸」「統計哪一群人」在預設關閉的「進階」裡（探針量之前先把進階打開）。"""
    modes = [MODE_BTN[k] for k in ("usd", "z", "pos") if usd_ok or k != "usd"]
    return ["期間:全期|10 年|5 年", "看法:四張小圖|疊成一張", "縱軸:" + "|".join(modes), "統計哪一群人:對沖基金（2006 起）|大型投機客（1995 起）"]


def ctl_shown(usd_ok=True, narrow=False):
    """切換鈕畫面上看得到的字（不含空白）：桌機全部帶括號；手機只有「金額（億美元）」帶。"""
    if not narrow:
        return [x.replace(" ", "") for x in ctl(usd_ok)]
    modes = [MODE_BTN_NARROW[k] for k in ("usd", "z", "pos") if usd_ok or k != "usd"]
    return ["期間:全期|10年|5年", "看法:四張小圖|疊成一張", "縱軸:" + "|".join(modes), "統計哪一群人:對沖基金|大型投機客"]


def seg_in_box(x1, y1, x2, y2, b):
    """線段 (x1,y1)→(x2,y2) 有沒有經過方框 b＝(x0, y0, x1, y1)（Liang–Barsky）。"""
    t0, t1 = 0.0, 1.0
    dx, dy = x2 - x1, y2 - y1
    for pp, q in ((-dx, x1 - b[0]), (dx, b[2] - x1), (-dy, y1 - b[1]), (dy, b[3] - y1)):
        if pp == 0:
            if q < 0:
                return False
            continue
        r = q / pp
        if pp < 0:
            if r > t1:
                return False
            t0 = max(t0, r)
        else:
            if r < t0:
                return False
            t1 = min(t1, r)
    return True


def segs_of(svg):
    """一張圖上所有線的線段（單獨一個點的也算一段）。"""
    out = []
    for p in svg["paths"]:
        for run in parse_path(p["d"]):
            out += [(a[0], a[1], b[0], b[1]) for a, b in zip(run, run[1:])] or [(run[0][0], run[0][1], run[0][0], run[0][1])]
    return out


def box_hits(segs, b, pad=0.0):
    bb = (b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad)
    return sum(1 for g in segs if not (max(g[0], g[2]) < bb[0] or min(g[0], g[2]) > bb[2]) and seg_in_box(g[0], g[1], g[2], g[3], bb))


def rbox(r):
    return (r["x0"], r["y0"], r["x1"], r["y1"])


def boxes_touch(a, b, px=0.0, py=0.0):
    return a[0] < b[2] + px and b[0] < a[2] + px and a[1] < b[3] + py and b[1] < a[3] + py


def lim_sel():
    """89-limfold.js 會自動收合的選擇器（常駐灰字不可落入）。讀原始檔，不寫死。"""
    js = (pathlib.Path(__file__).resolve().parent.parent / "web" / "js" / "89-limfold.js").read_text(encoding="utf-8")
    m = re.search(r'const LIMFOLD_SEL = "([^"]+)";', js)
    if not m:
        raise SystemExit("web/js/89-limfold.js 裡找不到 LIMFOLD_SEL")
    return m.group(1)


def strip_usd(S):
    """拿掉金額鍵的副本（＝規格 Z 之前的 site.json；後端金額那一段出錯時也長這樣）。"""
    S2 = copy.deepcopy(S)
    S2.pop("usd", None)
    S2["weekly"].pop("usd", None)
    if S2.get("long"):
        S2["long"]["weekly"].pop("usd", None)
    for x in S2.get("now") or []:
        x.pop("usd", None)
    return S2


HINT = "點圖上方的編號或灰色直帶，看那一次大跌的說明和當週四個市場的數字。"
OLD_SUB = "每條線＝一個市場內各標的的平均；z 分數 0＝和自己過去 3 年平均一樣，+1＝比平常多做多一個標準差。灰底＝危機段（段前 4 週到段內低點），底下色帶＝聯準會升／降息循環，點上排標記看說明。"
OV_HEAD = "兩個口徑：大型投機客（CFTC 舊口徑「非商業」，1995 起）和對沖基金（Leveraged Funds／Managed Money，2006 起）不是同一群人，兩條線並存、沒有接在一起。"
BMIN, FMIN = 2.5, 2.0          # 直帶、聯準會色帶最窄的寬度（px）
PH = {("all", False): 300, ("all", True): 220, ("split", False): 130, ("split", True): 120}       # 圖高：桌機／手機（寬 < 560）；規格 HS1 起四張小圖是預設，加高
TOL = 0.011                    # 座標寫到小數兩位

COT_Y = r"""
  function cotY() {
    var CFG = __COT_CFG__;
    var tab = document.getElementById("tab-cot"), host = tab && tab.querySelector(".cot-plot"), card = host && host.closest(".card");
    var R = window.__cotY = { ok: false, persist: !!CFG.persist };
    // 規格 HS1：整個分頁的「進階」點開處（details.plain-adv）預設都關著——先記下來（test_cot_tab.py 的 views() 之後會全部打開再查裡面的內容）
    window.__advClosed0 = tab ? Array.prototype.map.call(tab.querySelectorAll("details.plain-adv"), function (d) { return [d.firstElementChild ? d.firstElementChild.textContent : "", d.open]; }) : [];
    function q(s, r) { return (r || card).querySelector(s); }
    function qa(s, r) { return Array.prototype.slice.call((r || card).querySelectorAll(s)); }
    function txt(e) { return e ? e.textContent : null; }
    function num(e, a) { return e ? parseFloat(e.getAttribute(a)) : null; }
    function day(iso) { return Date.parse(iso + "T00:00:00Z") / 864e5; }
    function svgs() { return qa("svg.cot-mp"); }
    function stored() { var o = {}; for (var i = 0; i < localStorage.length; i++) { var k = localStorage.key(i); if (k.indexOf("gfd:cot:") === 0) o[k] = localStorage.getItem(k); } return o; }
    function shown(e) { return !!e && e.getClientRects().length > 0 && (typeof e.checkVisibility !== "function" || e.checkVisibility({ contentVisibilityAuto: true, visibilityProperty: true })); }
    // 一段字排成幾行（Range 的各個字框有幾個不同的上緣）
    function lines(e) { if (!e || !e.textContent) return 0; var r = document.createRange(); r.selectNodeContents(e); var tops = []; Array.prototype.forEach.call(r.getClientRects(), function (b) { if (b.width > 0 && !tops.some(function (t) { return Math.abs(t - b.top) < 3; })) tops.push(b.top); }); return tops.length; }
    function bgc(e) { return e ? getComputedStyle(e).backgroundColor : null; }
    // 規格 HS1：聯邦基金另計收在標題列預設關閉的點開處（details.cot-ff）——量的時候暫時打開（量排成幾行），量完照原樣關回去
    function cells() { return qa(".cot-cell").map(function (c) { var sw = q(".cot-sw", c), x = q(".cot-cell-x", c), g = q(".cot-cell-gap", c), xb = q(".cot-cell-xbig", c), ff = q("details.cot-ff", c);
      var ffOpen = ff ? ff.open : null; if (ff) ff.open = true;
      var o = { m: c.dataset.m,
      xbig: xb && shown(xb) ? xb.textContent : null, xbigLines: xb && shown(xb) ? lines(xb) : 0, swc: bgc(sw), nm: txt(q(".cot-cell-nm", c)), up: txt(q(".cot-cell-up", c)), d: txt(q(".cot-cell-d", c)),
      v: txt(q(".cot-cell-v", c)), big: txt(q(".cot-cell-big", c)), w: txt(q(".cot-cell-w", c)), x: x && shown(x) ? x.textContent : null, gap: g && shown(g) ? g.textContent : null,
      say: txt(q(".cot-cell-say", c)), scale: txt(q(".cot-cell-scale", c)), ff: ff ? [txt(ff.firstElementChild), ffOpen, !!(x && ff.contains(x)), txt(q(".cot-ff-lead", ff))] : null,
      sw: sw ? sw.style.background : "", inPanel: !!c.closest(".cot-panel"), vis: c.getClientRects().length > 0 };
      if (ff) ff.open = ffOpen; return o; }); }
    function crossOf(s) { var l = q("line.cot-x", s); return { vis: l.getAttribute("visibility"), x: num(l, "x1"),
      dots: qa("circle.cot-dot", s).map(function (c) { return { vis: c.getAttribute("visibility"), cx: num(c, "cx"), cy: num(c, "cy") }; }) }; }
    function state() { return { when: txt(q(".cot-when")), cells: cells(), cross: svgs().map(crossOf) }; }
    function contrast(el, prop) { var c = lum(getComputedStyle(el)[prop]); return c ? ratio(c.L, bgOf(card)) : null; }
    // 文字在自己那張 svg 裡的位置（畫面像素，相對 svg 左上角；svg 沒有縮放所以＝svg 座標）
    function rel(el, s) { var a = el.getBoundingClientRect(), b = s.getBoundingClientRect(); return { x0: a.left - b.left, y0: a.top - b.top, x1: a.right - b.left, y1: a.bottom - b.top, w: a.width, h: a.height }; }
    function pts(s) { var out = []; qa("path.cot-line", s).forEach(function (p) { (p.getAttribute("d") || "").replace(/[ML](-?[\d.]+),(-?[\d.]+)/g, function (_, x, y) { out.push([+x, +y]); return ""; }); }); return out; }
    // 在可以自己橫捲的容器裡（例：「這張圖怎麼讀」裡的表格外框；關著的 details 內容在 Chrome 仍有版面）
    function inScroll(e) { for (var p = e.parentElement; p && p !== card; p = p.parentElement) { var ox = getComputedStyle(p).overflowX; if (ox === "auto" || ox === "scroll" || ox === "hidden") return true; } return false; }
    function snap() {
      var w = q(".cot-wrap"), evb = q(".cot-ev-toggle"), mn = q(".cot-money-note"), fdb = q(".cot-fed-toggle");
      var o = { view: w.dataset.view, mode: w.dataset.mode, basis: w.dataset.basis, solo: w.dataset.solo, i0: +w.dataset.i0, n: +w.dataset.n, iw: window.innerWidth, fed: w.dataset.fed,
        fedBtn: fdb ? [fdb.textContent, fdb.getAttribute("aria-pressed"), !!fdb.closest("details.cot-adv")] : null, evInAdv: evb ? !!evb.closest("details.cot-adv") : null,
        soloInAdv: qa(".cot-solo").every(function (e) { return !!e.closest("details.cot-adv"); }),
        advCtl: qa("details.cot-adv .cot-ctl .chips").map(function (g) { return g.getAttribute("aria-label"); }),
        pressed: qa(".cot-ctl .chip[aria-pressed=true]").map(function (b) { return b.dataset.g + "=" + b.dataset.k; }).sort(),
        ctl: qa(".cot-ctl .chips").map(function (g) { return g.getAttribute("aria-label") + ":" + qa(".chip", g).map(txt).join("|"); }),
        soloBtns: qa(".cot-solo .chip").map(function (b) { var sw = q(".cot-sw", b); return [b.dataset.m, b.textContent, b.getAttribute("aria-pressed"), sw ? sw.style.background : ""]; }),
        soloSwc: qa(".cot-solo .chip").map(function (b) { return [b.dataset.m, bgc(q(".cot-sw", b))]; }),
        // 切換鈕畫面上看得到的字（手機上括號裡的補充不顯示，只有「金額（億美元）」留著）與排成幾行
        ctlShown: qa(".cot-ctl .chips").map(function (g) { return g.getAttribute("aria-label") + ":" + qa(".chip", g).map(function (b) { return b.innerText.replace(/\s+/g, ""); }).join("|"); }),
        ctlRows: qa(".cot-ctl .chips").map(function (g) { var tops = []; qa(".chip", g).forEach(function (b) { var t = Math.round(b.getBoundingClientRect().top); if (tops.indexOf(t) < 0) tops.push(t); }); return tops.length; }),
        when: txt(q(".cot-when")), axis: txt(q(".cot-axis-t")), axisX: txt(q(".cot-axis-x")), gapAll: txt(q(".cot-gap-all")), cap: txt(q(".cot-cap-t")), evBtn: evb ? [evb.textContent, evb.getAttribute("aria-pressed")] : null,
        cells: cells(), legend: qa(".cot-key > span").map(txt), legendZero: txt(q(".cot-key > .cot-key-zero")), info: txt(q(".tw-info")), store: stored(),
        note: mn ? { t: mn.textContent, vis: shown(mn), inDetails: !!mn.closest("details"), lim: mn.matches(CFG.limSel) || !!mn.closest(CFG.limSel) || !!mn.querySelector(CFG.limSel),
          afterStack: mn.previousElementSibling === q(".cot-cap") && q(".cot-cap").previousElementSibling === q(".cot-stack"), keep: mn.classList.contains("plain-keep"), c: contrast(mn, "color"), right: mn.getBoundingClientRect().right } : null,
        notes: qa(".cot-money-note").length,
        panels: qa(".cot-stack > .cot-panel").map(function (p) { return [p.dataset.m, !!(p.firstElementChild && p.firstElementChild.classList.contains("cot-cell")), !!q("svg.cot-mp", p)]; }),
        over: qa("*").filter(function (e) { var r = e.getBoundingClientRect(); return r.width && r.right > window.innerWidth + 1 && !inScroll(e); }).map(function (e) { return e.tagName + "." + (e.getAttribute("class") || ""); }).slice(0, 5),
        sw: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth), cw: document.documentElement.clientWidth };
      var tc = 99;
      qa("svg.cot-mp text").forEach(function (t) { if (t.closest('.cot-segmark[aria-pressed="true"]')) return; var c = contrast(t, "fill"); if (c != null && c < tc) tc = c; });
      o.minText = tc;
      o.xnames = qa("text.cot-xname").length;
      o.svgs = svgs().map(function (s) {
        var vb = s.viewBox.baseVal, r = s.getBoundingClientRect(), P = pts(s);
        return { m: s.dataset.m, ml: num(s, "data-ml"), pw: num(s, "data-pw"), oy: num(s, "data-oy"), ph: num(s, "data-ph"), y0: num(s, "data-y0"), y1: num(s, "data-y1"), d0: num(s, "data-d0"), d1: num(s, "data-d1"),
          W: vb.width, H: vb.height, bw: r.width, bh: r.height, left: r.left, right: r.right,
          paths: qa("path.cot-line", s).map(function (p) { var cs = getComputedStyle(p); return { m: p.dataset.m, d: p.getAttribute("d"), stroke: p.style.stroke, color: cs.stroke, sw: parseFloat(cs.strokeWidth), op: parseFloat(cs.opacity), c: contrast(p, "stroke") }; }),
          ticks: qa("text.cot-tk", s).map(function (t) { return { v: num(t, "data-v"), t: t.textContent, r: rel(t, s) }; }),
          grid: qa("line.cot-grid, line.cot-zero", s).map(function (l) { return { v: num(l, "data-v"), y: num(l, "y1"), x1: num(l, "x1"), x2: num(l, "x2"), zero: l.classList.contains("cot-zero"), sw: parseFloat(getComputedStyle(l).strokeWidth) }; }),
          zeroT: qa("text.cot-zero-t", s).map(txt), dir: qa("text.cot-dir", s).map(txt),
          // 「0＝…」的字框裡有幾個線上的點（字框上下各縮 2px、左右各縮 1px＝字實際有墨的範圍）：應該是 0
          zero: qa("text.cot-zero-t", s).map(function (t) { var b = rel(t, s); return { t: t.textContent, r: b, hit: P.filter(function (p) { return p[0] >= b.x0 + 1 && p[0] <= b.x1 - 1 && p[1] >= b.y0 + 2 && p[1] <= b.y1 - 2; }).length }; }),
          dirs: qa("text.cot-dir", s).map(function (t) { return { t: t.textContent, d: t.getAttribute("data-dir"), y: num(t, "y"), r: rel(t, s) }; }),
          yname: qa("text.cot-yname", s).map(function (t) { return { t: t.textContent, r: rel(t, s) }; }),
          xname: qa("text.cot-xname", s).map(function (t) { return { t: t.textContent, r: rel(t, s) }; }),
          yearR: qa("text.cot-yr", s).map(function (t) { return rel(t, s); }),
          gaps: qa("text.cot-gap", s).map(function (t) { return { m: t.getAttribute("data-m"), t: t.textContent, r: rel(t, s), rows: t.querySelectorAll("tspan").length }; }),
          bands: qa("rect.cot-band", s).map(function (b) { return { id: b.dataset.id, x: num(b, "x"), w: num(b, "width"), y: num(b, "y"), h: num(b, "height"), on: b.classList.contains("cot-band-on") }; }),
          fed: qa("rect.cot-fed", s).map(function (b) { return { dir: b.classList.contains("cot-fed-up") ? "up" : b.classList.contains("cot-fed-down") ? "down" : "?", x: num(b, "x"), w: num(b, "width") }; }),
          fedT: qa("text.cot-fed-t", s).map(txt),
          years: qa("text.cot-yr", s).map(function (t) { return [+t.textContent, num(t, "x")]; }),
          marks: qa(".cot-segmark", s).map(function (g) { var lb = g.querySelector("text.cot-bandlab"); return { id: g.dataset.id, k: g.dataset.k, t: txt(g.querySelector("text")), x: num(g.querySelector("circle"), "cx"), on: g.getAttribute("aria-pressed"), role: g.getAttribute("role"), tab: g.getAttribute("tabindex"),
            lab: lb ? lb.textContent : null, labR: lb ? rel(lb, s) : null, cr: rel(g.querySelector("circle"), s) }; }),
          // 規格 HS1：一張圖一條線時 0 線上下塗色（上＝賭漲色、下＝賭跌色）
          fills: qa("path.cot-fill", s).map(function (p) { var cs = getComputedStyle(p); return { up: p.classList.contains("cot-fill-up"), dn: p.classList.contains("cot-fill-dn"), m: p.dataset.m, d: p.getAttribute("d"),
            y0: num(p, "data-y0"), y1: num(p, "data-y1"), clip: p.getAttribute("clip-path"), fill: cs.fill, op: parseFloat(cs.opacity), pe: cs.pointerEvents }; }),
          evs: qa(".cot-mark", s).map(function (g) { return { id: g.dataset.id, x: num(g.querySelector("circle"), "cx"), on: g.getAttribute("aria-pressed") }; }),
          orphan: qa("text", s).filter(function (t) { return /^(事件|段)$/.test(t.textContent.trim()); }).length,
          cross: crossOf(s) };
      });
      return o;
    }
    function xy(s, px) { var r = s.getBoundingClientRect(), vb = s.viewBox.baseVal; return [r.left + px * r.width / vb.width, r.top + (num(s, "data-oy") + 12) * r.height / vb.height]; }
    function pxOf(s, iso) { return num(s, "data-ml") + (day(iso) - num(s, "data-d0")) / (num(s, "data-d1") - num(s, "data-d0")) * num(s, "data-pw"); }
    function ptr(type, pi, px, kind) { var s = svgs()[pi], c = xy(s, px); s.querySelector(".hit").dispatchEvent(new PointerEvent(type, { bubbles: true, clientX: c[0], clientY: c[1], pointerType: kind || "mouse" })); }
    function hover(pi, iso) { ptr("pointermove", pi, pxOf(svgs()[pi], iso)); var o = state(); o.date = iso; o.panel = pi; return o; }
    function leave(pi) { ptr("pointerleave", pi, 0); return state(); }
    // 點一下（MouseEvent 的座標會被瀏覽器取成整數）：回傳實際點到的 x（svg 座標），期望的那一週由它換算
    function clickAt(pi, px) { var s = svgs()[pi], c = xy(s, px), ev = new MouseEvent("click", { bubbles: true, clientX: c[0], clientY: c[1] }), r = s.getBoundingClientRect();
      s.querySelector(".hit").dispatchEvent(ev); return (ev.clientX - r.left) * s.viewBox.baseVal.width / r.width; }
    function press(g, k) { var b = q('.cot-ctl .chip[data-g="' + g + '"][data-k="' + k + '"]'); if (!b) throw new Error("找不到切換鈕 " + g + "=" + k); b.click(); }
    function soloTo(m) { var b = q('.cot-solo .chip[data-m="' + m + '"]'); if (!b) throw new Error("找不到市場鈕 " + m); b.click(); }
    function click(el) { if (!el) throw new Error("找不到要點的東西"); el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }
    function key(el, k) { if (!el) throw new Error("找不到要按鍵的東西"); var ev = new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }); el.dispatchEvent(ev); return ev.defaultPrevented; }
    function sel() { return { info: txt(q(".tw-info")), hasM: !!q(".tw-info .tw-info-m"), bandsOn: svgs().map(function (s) { return qa("rect.cot-band-on", s).map(function (b) { return b.dataset.id; }); }),
      marksOn: qa('.cot-segmark[aria-pressed="true"]').map(function (g) { return g.dataset.id; }), evsOn: qa('.cot-mark[aria-pressed="true"]').map(function (g) { return g.dataset.id; }), state: state() }; }
    function bandPx(pi, id) { var b = q('rect.cot-band[data-id="' + id + '"]', svgs()[pi]); if (!b) throw new Error("找不到直帶 " + id); return num(b, "x") + num(b, "width") / 2; }
    // 鍵盤 Home：回傳按完之後圖上方（綜整）或第一張小圖標題列（分開）的日期字，然後讓焦點離開
    function home() { var st = q(".cot-stack"), pd = key(st, "Home"), w = txt(q(".cot-when")) || txt(q(".cot-cell-d")), vis = svgs()[0].querySelector("line.cot-x").getAttribute("visibility");
      st.dispatchEvent(new FocusEvent("blur")); return [w, pd, vis]; }
    // 圖上的字有多寬多高（放一個同 class 的字進第一張圖量完拿掉）：沒畫在圖上的字，比對時用它算「原本該放的位置」
    function textSize(cls, s) { var g = svgs()[0], t = document.createElementNS("http://www.w3.org/2000/svg", "text"); t.setAttribute("class", cls); t.textContent = s; g.appendChild(t); var b = t.getBBox(); g.removeChild(t); return [b.width, b.height]; }
    // 線段有沒有經過方框（Liang–Barsky；和頁面上的 cotSegInBox 各寫各的）
    function segBox(x1, y1, x2, y2, b) { var t0 = 0, t1 = 1, dx = x2 - x1, dy = y2 - y1, P = [-dx, dx, -dy, dy], Q = [x1 - b[0], b[2] - x1, y1 - b[1], b[3] - y1];
      for (var i = 0; i < 4; i++) { if (P[i] === 0) { if (Q[i] < 0) return false; continue; } var r = Q[i] / P[i]; if (P[i] < 0) { if (r > t1) return false; if (r > t0) t0 = r; } else { if (r < t0) return false; if (r < t1) t1 = r; } }
      return true; }
    function segsOf(s) { var out = []; qa("path.cot-line", s).forEach(function (p) { var prev = null; (p.getAttribute("d") || "").replace(/([ML])(-?[\d.]+),(-?[\d.]+)/g, function (_, c, x, y) { var pt = [+x, +y]; out.push(c === "L" && prev ? [prev[0], prev[1], pt[0], pt[1]] : [pt[0], pt[1], pt[0], pt[1]]); prev = pt; return ""; }); }); return out; }
    function boxOf(t, s) { var r = rel(t, s); return [r.x0, r.y0, r.x1, r.y1]; }
    function hitN(S, b) { var n = 0; for (var i = 0; i < S.length; i++) if (segBox(S[i][0], S[i][1], S[i][2], S[i][3], b)) n++; return n; }
    function olap(a, b) { return a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3]; }
    // 一段線落在橫帶 y0～y1 裡的那一截，橫向佔哪一段 x（不在橫帶裡＝null）
    function clipX(g, y0, y1) {
      var xa = g[0], ya = g[1], xb = g[2], yb = g[3];
      if ((ya < y0 && yb < y0) || (ya > y1 && yb > y1)) return null;
      if (ya === yb) return [Math.min(xa, xb), Math.max(xa, xb)];
      var t0 = (y0 - ya) / (yb - ya), t1 = (y1 - ya) / (yb - ya), lo = Math.max(0, Math.min(t0, t1)), hi = Math.min(1, Math.max(t0, t1));
      if (lo > hi) return null;
      var p = xa + lo * (xb - xa), r = xa + hi * (xb - xa);
      return [Math.min(p, r), Math.max(p, r)];
    }
    // 「0＝…」這幾個字實際多寬、基線上下各多高（放一個同 class 的字進圖裡量；另外記下頁面自己用畫布量的字寬，給 check_sweep 對前提）
    var zmCache = {};
    function zeroM(mode) {
      if (zmCache[mode]) return zmCache[mode];
      var g = svgs()[0], t = document.createElementNS("http://www.w3.org/2000/svg", "text"), s = CFG.zeroText[mode];
      t.setAttribute("class", "cot-zero-t"); t.setAttribute("x", "0"); t.setAttribute("y", "0"); t.textContent = s; g.appendChild(t);
      var b = t.getBBox(); g.removeChild(t);
      return (zmCache[mode] = { w: b.width, a: -b.y, d: b.y + b.height, pw: typeof cotTextM === "function" ? cotTextM(s, 11, 600).w : null });
    }
    // 沿 0 線找空白（和頁面各寫各的）：0 線上面、下面各一條橫帶（比字高多 10px、跨過 0 線 2px），把每一段線切進橫帶、收成一段段被佔住的 x，
    // 中間有沒有一段比「字寬＋搜尋間隔＋左右留白」還寬的空白（繪圖區左右各讓 4px）。回傳 [[上面或下面, 空白的左, 右]…]
    function zeroRoom(S, zy, ml, pw, oy, ph, zm) {
      var need = zm.w + CFG.zeroStep + 2 * CFG.zeroPad + 1, L = ml + 4, Rt = ml + pw - 4, hgt = zm.a + zm.d + 10, out = [];
      [["上面", zy - hgt, zy + 2], ["下面", zy - 2, zy + hgt]].forEach(function (z) {
        if (z[1] < oy || z[2] > oy + ph || Rt - L <= need) return;
        var iv = [];
        S.forEach(function (g) { var c = clipX(g, z[1], z[2]); if (c && c[1] >= L && c[0] <= Rt) iv.push(c); });
        iv.sort(function (a, b) { return a[0] - b[0]; });
        var cur = L, hit = null;
        for (var i = 0; i < iv.length && !hit; i++) { if (iv[i][0] - cur > need) hit = [cur, iv[i][0]]; if (iv[i][1] > cur) cur = iv[i][1]; }
        if (!hit && Rt - cur > need) hit = [cur, Rt];
        if (hit) out.push([z[0], hit[0], hit[1]]);
      });
      return out;
    }
    // 全部狀態掃一遍（兩種看法 × 兩個口徑 × 三種縱軸 × 三種期間 ×〔全部＋四個市場〕）：圖上的字（方向字、0＝…、空白處小字）的字框不可碰到任何一段線、不可互相疊、不可壓刻度；
    // 沒有畫「0＝…」的圖，0 線旁要真的沒有放得下、不壓線的位置（zeroRoom）
    function sweep() {
      var out = { n: 0, dirs: 0, zeros: 0, gaps: 0, bad: [], znone: 0, zmiss: [], zm: {} };
      ["all", "split"].forEach(function (view) { press("view", view);
        ["tff", "long"].forEach(function (basis) { press("basis", basis);
          CFG.modes.forEach(function (mode) { press("mode", mode);
            ["all", "10", "5"].forEach(function (yrs) { press("yrs", yrs);
              (view === "all" ? ["all"].concat(CFG.markets) : ["-"]).forEach(function (solo) {
                if (view === "all") soloTo(solo);
                svgs().forEach(function (s, si) {
                  var S = segsOf(s), k = [view, basis, mode, yrs, solo, s.dataset.m].join("/"), boxes = [], tk = qa("text.cot-tk", s).map(function (t) { return boxOf(t, s); });
                  var zy = num(q("line.cot-zero", s), "y1"), ml = +s.dataset.ml, pw = +s.dataset.pw, oy = +s.dataset.oy, ph = +s.dataset.ph;
                  out.n++;
                  // 規格 HS1：四張小圖的「0＝…」只在第一張標一次（四張的 0 意思一樣），第二～四張刻意不畫，不算「退回圖例」——只查第一張（合併第二輪時調整）
                  if (view === "split" && si > 0) { out.zskip = (out.zskip || 0) + 1; if (q("text.cot-zero-t", s)) out.bad.push(k + "：四張小圖的第 " + (si + 1) + " 張也畫了「0＝…」（只在第一張標一次）"); }
                  else if (!q("text.cot-zero-t", s) && zy != null && !isNaN(zy)) {
                    var zm = out.zm[mode] = zeroM(mode), rooms = zeroRoom(S, zy, ml, pw, oy, ph, zm);
                    out.znone++;
                    if (rooms.length) out.zmiss.push(k + "：0 線" + rooms.map(function (r) { return r[0] + " x " + r[1].toFixed(0) + "～" + r[2].toFixed(0); }).join("、") + " 沒有線經過（字寬 " + zm.w.toFixed(0) + "px）");
                  }
                  qa("text.cot-dir, text.cot-zero-t, text.cot-gap", s).forEach(function (t) {
                    var b = boxOf(t, s), kind = t.classList.contains("cot-dir") ? "方向字" : t.classList.contains("cot-zero-t") ? "0 標籤" : "空白處小字", h = hitN(S, b);
                    if (kind === "方向字") out.dirs++; else if (kind === "0 標籤") out.zeros++; else out.gaps++;
                    if (h) out.bad.push(k + "：" + kind + "「" + t.textContent + "」的字框碰到 " + h + " 段線");
                    if (boxes.some(function (o) { return olap(o, b); })) out.bad.push(k + "：" + kind + "「" + t.textContent + "」和圖上別的字疊在一起");
                    if (tk.some(function (o) { return olap(o, b); })) out.bad.push(k + "：" + kind + "「" + t.textContent + "」壓到刻度數字");
                    if (b[0] < ml - 0.5 || b[2] > ml + pw + 0.5 || b[1] < oy - 2 || b[3] > oy + ph + 2) out.bad.push(k + "：" + kind + "「" + t.textContent + "」超出繪圖區");
                    // 和 0 那條線的關係：「↑」整個在 0 線上面、「↓」整個在下面；「0＝…」緊貼 0 線（不壓在上面）；空白處小字不壓 0 線
                    if (zy != null && !isNaN(zy)) {
                      var up = b[3] <= zy + 0.5, dn = b[1] >= zy - 0.5;
                      if (kind === "方向字" && !(t.dataset.dir === "up" ? up : dn)) out.bad.push(k + "：方向字「" + t.textContent + "」跑到 0 線的另一邊（字框 y " + b[1].toFixed(0) + "～" + b[3].toFixed(0) + "、0 線在 " + zy.toFixed(0) + "）");
                      if (kind === "0 標籤" && !((up || dn) && Math.min(Math.abs(zy - b[3]), Math.abs(b[1] - zy)) <= 4)) out.bad.push(k + "：「" + t.textContent + "」沒有緊貼 0 線（字框 y " + b[1].toFixed(0) + "～" + b[3].toFixed(0) + "、0 線在 " + zy.toFixed(0) + "）");
                      if (kind === "空白處小字" && !(up || dn)) out.bad.push(k + "：空白處小字壓在 0 線上");
                    }
                    boxes.push(b);
                  });
                });
              });
            });
          });
        });
      });
      return out;
    }
    function run() {
      R.title = txt(q("h3")); R.sub = txt(q(".card-sub")); R.note = txt(q(":scope > .note"));
      // 「進階」：預設關著、摘要是一句完整的話；裡面有縱軸、統計哪一群人、事件、升降息（只看一個市場在疊成一張時才有）。之後的量測都在打開的狀態下做
      var adv = q("details.cot-adv");
      R.adv0 = adv ? { open: adv.open, summary: txt(adv.firstElementChild), cls: adv.className } : null;
      if (adv) adv.open = true;
      R.s3 = (function () { var e = document.createElement("i"); e.style.color = "var(--s3)"; card.appendChild(e); var c = getComputedStyle(e).color; card.removeChild(e); return c; })();
      R.tsize = {}; CFG.sizeTexts.forEach(function (x) { R.tsize[x[1]] = textSize(x[0], x[1]); });
      R.init = snap();
      R.initHint = txt(q(".tw-info"));
      var how = q("details.cot-how");
      R.how = { exists: !!how };
      if (how) {
        R.how.open0 = how.open; R.how.summary = txt(how.firstElementChild); R.how.inFold = !!how.parentElement.closest("details"); R.how.text = how.textContent;
        R.how.shown0 = qa(".more-b > *", how).some(shown);
        how.open = true;
        R.how.shown1 = qa(".more-b > *", how).every(shown) && qa(".more-b > *", how).length;
        // 金額怎麼算：後端給的規則、限制、債券拆兩條的說明、來源、27 個標的的表（點開之後量：整頁不可橫捲，表格自己可以）
        var tw = q(".cot-usd-tbl", how);
        R.how.usd = { has: !!q(".cot-usd-rules", how), heads: qa("h4", how).map(txt), rules: qa(".cot-usd-rules > li", how).map(txt), caveats: qa(".cot-usd-caveats > li", how).map(txt),
          split: txt(q(".cot-usd-split", how)), src: txt(q(".cot-usd-src", how)), th: qa(".cot-usd-sizes thead th", how).map(txt),
          rows: qa(".cot-usd-sizes tbody tr", how).map(function (tr) { return qa("td", tr).map(txt); }),
          // 版面（點開之後量）：每一列四格各在哪裡、是不是表格的格子、手機上寫在每一行前面的欄名、表頭看不看得到、外框需不需要橫捲
          lay: qa(".cot-usd-sizes tbody tr", how).map(function (tr) { var b = tr.getBoundingClientRect(); return { h: b.height, tds: qa("td", tr).map(function (td) { var r = td.getBoundingClientRect(), cs = getComputedStyle(td), bf = getComputedStyle(td, "::before").content;
            return { l: r.left, t: r.top, r: r.right, b: r.bottom, disp: cs.display, pos: cs.position, th: td.getAttribute("data-th"), before: bf === "none" || bf === "normal" ? "" : bf.replace(/^"|"$/g, "") }; }) }; }),
          theadShown: shown(q(".cot-usd-sizes thead", how)), wrapSW: tw ? tw.scrollWidth : null, wrapCW: tw ? tw.clientWidth : null, wrapLeft: tw ? tw.getBoundingClientRect().left : null,
          rowsShown: qa(".cot-usd-sizes tbody tr", how).filter(shown).length,
          sw: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth), cw: document.documentElement.clientWidth,
          wrapRight: tw ? tw.getBoundingClientRect().right : null, wrapOx: tw ? getComputedStyle(tw).overflowX : null, iw: window.innerWidth,
          lim: !!how.querySelector(CFG.limSel) };
        how.open = false;
      }
      // 標的熱度表（在「看數字」點開處裡）：金額欄逐列、表下那一行灰字；點開之後整頁不可橫捲
      R.heat = (function () {
        var box = tab.querySelector("[data-viz=cot-heat]"), t = box && box.querySelector("table.cot-heat"), det = t && t.closest("details");
        if (!t) return null;
        var was = det ? det.open : true; if (det) det.open = true;
        var nt = box.querySelector(".cot-heat-usd-note"), wrap = t.closest(".tbl-wrap"), ths = Array.prototype.slice.call(t.querySelectorAll("thead th"));
        // 「看數字：…」那一行摘要（表格外面那個 <details> 的 summary）：寫了哪幾欄、是不是收著、看不看得到
        var sm = det ? det.querySelector(":scope > summary") : null;
        var o = { sum: sm ? sm.textContent : null, sumShown: shown(sm), sumOpen0: was, sumLines: sm ? lines(sm) : null,
          th: ths.map(function (x) { return x.textContent; }), usdCol: ths.findIndex(function (x) { return x.classList.contains("cot-heat-usd"); }),
          grp: Array.prototype.map.call(t.querySelectorAll("tbody tr.cot-grp th"), function (x) { return x.getAttribute("colspan"); }),
          rows: Array.prototype.map.call(t.querySelectorAll("tbody tr:not(.cot-grp)"), function (tr) { var c = tr.querySelector("td.cot-heat-usd"); return { id: tr.getAttribute("data-id"), n: tr.children.length, usd: c ? c.textContent : null, idx: c ? Array.prototype.indexOf.call(tr.children, c) : -1,
            vis: c ? shown(c) : false, nowrap: c ? lines(c) === 1 : null, right: c ? c.getBoundingClientRect().right : null }; }),
          note: nt ? nt.textContent : null, noteShown: shown(nt), noteLim: nt ? (nt.matches(CFG.limSel) || !!nt.closest(CFG.limSel)) : null, noteC: nt ? contrast(nt, "color") : null, noteRight: nt ? nt.getBoundingClientRect().right : null,
          wrapOx: wrap ? getComputedStyle(wrap).overflowX : null, wrapRight: wrap ? wrap.getBoundingClientRect().right : null, wrapCW: wrap ? wrap.clientWidth : null,
          sw: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth), cw: document.documentElement.clientWidth, iw: window.innerWidth };
        if (det) det.open = was;
        return o;
      })();
      // null、顯示出來是 0、千分位（真實資料裡沒有 null 與 0）：改一份資料問頁面上的 cotHeat（23-cot.js 的函式是全域的）
      R.heatFmt = typeof cotHeat === "function" && typeof GFD !== "undefined" && GFD.cot && GFD.cot.usd ? (function () {
        var S2 = JSON.parse(JSON.stringify(GFD.cot)), ids = S2.now.slice(0, 4).map(function (x) { return x.id; });
        S2.now[0].usd = null; S2.now[1].usd = 0.04; S2.now[2].usd = -1234.56; S2.now[3].usd = 0.05;
        var el = cotHeat(S2); return ids.map(function (id) { return txt(el.querySelector('tr[data-id="' + id + '"] td.cot-heat-usd')); }); })() : null;
      R.outside = (function () { var c = card.cloneNode(true); Array.prototype.forEach.call(c.querySelectorAll("details"), function (d) { d.remove(); }); return c.textContent; })();
      if (CFG.persist) return;
      // 預設是四張小圖；底下原本的整套操作從「疊成一張」開始（規格 HS1 之前的預設）
      press("view", "all");
      R.initAll = snap();
      // 金額的格式（真實資料裡沒有「顯示出來剛好是 0.0」的週，直接拿幾個數字問頁面上的格式化函式；23-cot.js 的函式是全域的）
      R.fmt = typeof cotValText === "function" && typeof cotWord === "function" && typeof cotUsdBig === "function"
        ? CFG.fmtVals.map(function (v) { return [cotValText(v, "usd"), cotUsdBig(v), cotWord(v, "usd", false)]; }) : null;
      // 十字線：綜整圖（金額）上三週（算不出金額的一週、滿 1 萬億的一週、最近）、移開
      R.hov0 = CFG.hovUsd.map(function (d) { return hover(0, d); });
      R.leave0 = leave(0);
      // 觸控：滑過不動、點一下把直線放在那一週、離開焦點回到最新
      ptr("pointermove", 0, pxOf(svgs()[0], CFG.hovTff[1]), "touch");
      R.touchMove = state();
      var cpx = clickAt(0, pxOf(svgs()[0], CFG.hovTff[1]));
      R.touchClick = state(); R.touchClick.px = cpx;
      var stack = q(".cot-stack");
      stack.dispatchEvent(new FocusEvent("blur"));
      R.touchBlur = state();
      // 鍵盤
      R.kbd = ["ArrowLeft", "PageUp", "Home", "ArrowRight", "End", "PageDown"].map(function (k) {
        var ev = new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }); stack.dispatchEvent(ev); return [k, txt(q(".cot-when")), ev.defaultPrevented, svgs()[0].querySelector("line.cot-x").getAttribute("visibility")]; });
      stack.dispatchEvent(new FocusEvent("blur"));
      R.kbdBlur = txt(q(".cot-when"));
      R.stackAttr = [stack.getAttribute("tabindex"), stack.getAttribute("role"), stack.getAttribute("aria-label")];
      // 只看一個市場
      R.solo = {}; R.soloHov = {}; R.soloStore = {};
      CFG.markets.forEach(function (m) { soloTo(m); R.solo[m] = snap(); R.soloStore[m] = localStorage.getItem("gfd:cot:solo"); R.soloHov[m] = hover(0, CFG.hovUsd[1]); leave(0); });
      soloTo("all");
      R.soloBack = snap();
      // 點編號、點直帶
      click(q('.cot-segmark[data-k="' + CFG.markK + '"]'));
      R.mark = sel();
      clickAt(0, bandPx(0, CFG.bandId));
      R.band = sel();
      leave(0);
      // 編號用鍵盤選：Enter、空白鍵（別的鍵不選）
      R.keyOther = key(q('.cot-segmark[data-k="' + CFG.keyK[0] + '"]'), "a"); R.markOther = sel();
      R.keyEnter = key(q('.cot-segmark[data-k="' + CFG.keyK[0] + '"]'), "Enter"); R.markEnter = sel();
      R.keySpace = key(q('.cot-segmark[data-k="' + CFG.keyK[1] + '"]'), " "); R.markSpace = sel();
      // 事件開關
      click(q(".cot-ev-toggle"));
      R.evOn = snap();
      click(qa(".cot-mark")[CFG.evIdx]);
      R.evSel = sel();
      click(q(".cot-ev-toggle"));
      R.evOff = snap();
      click(q(".cot-ev-toggle"));
      // 升息／降息色帶（進階裡的開關，預設關）：打開畫在最下面那張圖、圖例多兩格；關掉就不畫
      click(q(".cot-fed-toggle"));
      R.fedOn = snap();
      click(q(".cot-fed-toggle"));
      R.fedOff = snap();
      // z 分數（事件開著）
      press("mode", "z");
      R.z = snap();
      R.storeZ = stored();
      R.zHov = CFG.hovTff.map(function (d) { return hover(0, d); });
      leave(0);
      // 占比
      press("mode", "pos");
      R.pos = snap();
      R.posHov = hover(0, CFG.hovTff[1]);
      leave(0);
      // 占比／z 分數＋只看一個市場（縱軸名稱的文字與位置；方向字不壓線）
      soloTo("equity");
      R.posSolo = snap();
      press("mode", "z");
      R.zSolo = snap();
      press("mode", "pos");
      soloTo("all");
      // 分開：四張小圖
      press("view", "split");
      R.split = snap();
      R.storeSplit = stored();
      R.hovS = [hover(0, CFG.hovTff[0]), hover(2, CFG.hovTff[1]), hover(3, CFG.hovTff[2])];
      R.leaveS = leave(3);
      click(q('.cot-segmark[data-k="' + CFG.markK2 + '"]'));
      R.markS = sel();
      clickAt(2, bandPx(2, CFG.bandId));
      R.bandS = sel();
      leave(2);
      press("mode", "z");
      R.splitZ = snap();
      // 分開・金額：每張小圖自己的 Y 範圍
      press("mode", "usd");
      R.splitUsd = snap();
      R.infoUsd = sel();
      R.hovSU = [hover(1, CFG.hovUsd[0]), hover(3, CFG.hovUsd[1])];
      leave(3);
      // 大型投機客口徑・金額：外匯、商品的線比較晚才開始（空白處的小字）
      press("basis", "long");
      R.splitLongUsd = snap();
      R.hovLU = [hover(0, CFG.hovLong[0]), hover(2, CFG.hovLong[1])];
      leave(2);
      press("view", "all");
      R.allLongUsd = snap();
      soloTo("commodity");
      R.soloLongCom = snap();
      press("mode", "pos");
      R.soloLongComPos = snap();
      press("mode", "usd");
      soloTo("all");
      press("view", "split");
      press("mode", "z");
      R.splitLong = snap();
      R.hovL = [hover(1, CFG.hovLong[0]), hover(3, CFG.hovLong[1])];
      leave(3);
      press("yrs", "10");
      R.split10 = snap();
      R.home10 = home();
      press("yrs", "5");
      R.split5 = snap();
      press("view", "all");
      R.all5 = snap();
      R.home5 = home();
      press("mode", "usd");
      R.all5usd = snap();
      soloTo("bond");
      R.fin = snap();
      // 最後：全部狀態掃一遍（會動到切換鈕與 localStorage，所以放在最後；上面的 R.fin.store 已經記下來了）
      R.sweep = sweep();
      // 字型晚到（loadingdone）：量到的字寬沒變就不重畫（圖還是同一個 svg），變了才重畫一次並記下新的字寬
      R.font = (function () { var plot = q(".cot-plot"), a = svgs()[0], sig = plot._fsig; document.fonts.dispatchEvent(new Event("loadingdone")); var same = svgs()[0] === a;
        plot._fsig = "x"; document.fonts.dispatchEvent(new Event("loadingdone")); return { had: typeof sig === "string" && sig.length > 0, same: same, redrawn: svgs()[0] !== a, sig: plot._fsig === sig }; })();
    }
    if (card) { try { run(); R.ok = true; } catch (e) { R.err = String((e && e.stack) || e); } } else R.err = "找不到合成線那張卡（.cot-plot）";
    return views();
  }
"""


# ── 格式（照 web/js/10-core.js 的 fmtSigned／fmtAxis 與 23-cot.js 的 cotUsdNum／cotUsdBig／cotUsdTick）──
def fin(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def tofixed(v, d):
    return str(Decimal(abs(v)).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP))


def fsigned(v, d=1, suf=""):
    t = tofixed(v, d)
    return ("±" if float(t) == 0 else "+" if v > 0 else "−") + t + suf


def usd_num(v):
    """金額：千分位、小數 1 位；顯示出來是 0 的不帶正負號（規格：「0.0 億美元」）。"""
    t = Decimal(tofixed(v, 1))
    return ("" if t == 0 else "+" if v > 0 else "−") + f"{t:,.1f}"


def usd_amt(v):
    return usd_num(v) + " 億美元" if fin(v) else "—"


def usd_big(v):
    """絕對值滿 1 萬億：加括號換算成兆。"""
    return f"（約 {tofixed(abs(v) / 10000, 2)} 兆美元）" if fin(v) and abs(v) >= 10000 else ""


def usd_tick(v):
    a = abs(v)
    t = f"{a:,.0f}" if float(a).is_integer() else f"{Decimal(tofixed(a, 1)):,.1f}"
    return ("−" if v < 0 else "") + t


def val_text(v, mode):
    if mode == "usd":
        return usd_amt(v)
    return "—" if not fin(v) else fsigned(v, 2 if mode == "z" else 1, "" if mode == "z" else "%")


def word(v, mode, early, m=None):
    """值後面的白話：只看正負號（規格 HS1：正→「賭漲的多」、負→「賭跌的多」，外匯、債券用自己的方向詞；z：比平常偏…；顯示出來是 0 → 一樣多）。"""
    if not fin(v):
        return "這一週算不出金額" if mode == "usd" else "還沒滿 3 年歷史" if mode == "z" and early else ""
    zero = float(tofixed(v, 2 if mode == "z" else 1)) == 0
    up, dn = BET.get(m, ["賭漲", "賭跌"])
    if mode == "z":
        return "和平常一樣" if zero else f"比平常偏{up}" if v > 0 else f"比平常偏{dn}"
    return "賭漲賭跌一樣多" if zero else f"{up}的多" if v > 0 else f"{dn}的多"


def r_half(x, d):
    """JS 的 Number(x.toFixed(d))（x ≥ 0）。"""
    return float(tofixed(x, d))


def ff_sum(v):
    """債券小圖收起來的短期利率期貨摘要（第 2 輪驗收）：方向與金額由 bond_split.{口徑}.ff 最後一筆組出。
    正負號照後端：ff（30 天聯邦基金）orient=1、債券市場「做多…為正」，利率期貨價格＝100 − 利率 → 正＝賭短期利率跌。"""
    if not fin(v):
        return FF_USD + "（點開）"
    if Decimal(tofixed(abs(v), 1)) == 0:
        return "另外，短期利率期貨現在賭漲賭跌差不多一樣多（點開）"
    return f"另外，短期利率期貨現在{'賭短期利率跌' if v > 0 else '賭短期利率漲'}的多 {usd_num(abs(v)).lstrip('+')} 億美元（點開）"


def ff_lead(tot, date):
    """點開後的首句：和美債期貨分開算；兩者合計＝weekly.usd.bond（大型投機客口徑用 long.weekly.usd.bond）最後一筆的方向與金額。"""
    s = "這是賭未來幾個月短期利率的合約，和上面的美債期貨分開算"
    if not fin(tot):
        return s + "。"
    if Decimal(tofixed(abs(tot), 1)) == 0:
        return f"{s}；加起來看，債券這一類 {date} 賭漲賭跌差不多一樣多。"
    return f"{s}；加起來看，債券這一類 {date} 是{BET['bond'][0] if tot > 0 else BET['bond'][1]}的多 {usd_num(abs(tot)).lstrip('+')} 億美元。"


def say_text(D, m):
    """小圖標題列那一句（23-cot.js 的 cotSay）：最新一週和往前第 13 週兩個既有的值。全部由資料算，規格寫死的只有句型。"""
    vals, n = D.src[m], D.n
    v, p = vals[n - 1], (vals[n - 14] if n >= 14 else None)
    if not fin(v):
        return None
    up, dn = BET[m]
    d = 2 if D.mode == "z" else 1
    zero = r_half(abs(v), d) == 0
    fmt = (lambda x: usd_num(x)) if D.mode == "usd" else (lambda x: fsigned(x, d, "%" if D.mode == "pos" else ""))
    if D.mode == "z":
        a = D.act[m][n - 1] if D.act.get(m) else None
        # 驗收第 3 輪：「仍是」只在 z 方向和實際方向相反時寫；同方向或 z≈0 寫「實際上是」
        contra = fin(a) and not zero and (v > 0) != (a > 0)
        real = "" if not fin(a) else "；實際上賭漲賭跌差不多一樣多" if r_half(abs(a), d) == 0 else f"；實際上{'仍是' if contra else '是'}{up if a > 0 else dn}的多"
        return f"現在和自己過去 3 年平均差不多（{fmt(v)}）{real}" if zero else f"現在比自己過去 3 年平均偏{up if v > 0 else dn}（{fmt(v)}）{real}"
    side = up if v > 0 else dn
    absv = usd_num(abs(v)).lstrip("+") if D.mode == "usd" else tofixed(abs(v), 1)
    s = "現在賭漲賭跌差不多一樣多" if zero else f"現在{side}的多 {absv} 億美元" if D.mode == "usd" else f"現在{side}的多，每 100 份合約裡多 {absv} 份"
    if fin(p):
        sv = 0 if zero else (1 if v > 0 else -1)
        sp = 0 if r_half(abs(p), d) == 0 else (1 if p > 0 else -1)
        if sv == sp:
            av, ap = r_half(abs(v), d), r_half(abs(p), d)
            cmp = "，和 3 個月前一樣" if not sv or av == ap else "，比 3 個月前多" if av > ap else "，比 3 個月前少"
        elif not sp:
            cmp = "；3 個月前賭漲賭跌差不多一樣多"
        else:
            cmp = f"；3 個月前是{up if sp > 0 else dn}的多"
        s += f"{cmp}（{fmt(p)} → {fmt(v)}）"
    return s


def scale_text(D, m):
    """「這張最大約 ±N 億美元」（23-cot.js 的 cotScaleText）：期間內離 0 最遠的值取兩位有效數字。"""
    import math
    mx = max((abs(v) for v in D.src[m][D.i0:] if fin(v)), default=0)
    if not mx:
        return None
    k = 10 ** (math.floor(math.log10(mx)) - 1)
    r = math.floor(mx / k + 0.5) * k
    return f"這張最大約 ±{usd_tick(float(f'{r:.2g}'))} 億美元"


def fmt_axis(v):
    return f"{round(v, 2) + 0.0:g}"


def tick_text(v, mode):
    return usd_tick(v) if mode == "usd" else fmt_axis(v) + ("" if mode == "z" else "%")


def day(iso):
    if len(iso) == 7:
        iso += "-01"
    return (datetime.date.fromisoformat(iso) - datetime.date(1970, 1, 1)).days


def month_end(m):
    y, mo = int(m[:4]), int(m[5:7])
    nxt = datetime.date(y + (mo == 12), mo % 12 + 1, 1)
    return (nxt - datetime.timedelta(days=1) - datetime.date(1970, 1, 1)).days


def near(a, b, tol=TOL):
    return fin(a) and fin(b) and abs(a - b) <= tol


def overlap(a, b, pad=0.0):
    """兩個字框有沒有重疊（各縮 pad）。"""
    return a["x0"] + pad < b["x1"] - pad and b["x0"] + pad < a["x1"] - pad and a["y0"] + pad < b["y1"] - pad and b["y0"] + pad < a["y1"] - pad


class Data:
    """一種口徑、期間、模式下的期望值（全部由 cot.json 算）。金額模式的債券線＝usd.bond_split 的美債期貨（ust），聯邦基金（ff）另計。"""

    def __init__(self, S, basis, yrs, mode):
        self.S, self.basis, self.yrs, self.mode = S, basis, yrs, mode
        W8 = S["long"]["weekly"] if basis == "long" else S["weekly"]
        self.dates = W8["dates"]
        self.n = len(self.dates)
        self.xs = [day(d) for d in self.dates]
        self.last = self.xs[-1]
        self.i0 = 0
        if yrs != "all":
            frm = self.last - float(yrs) * 365.25
            self.i0 = next(i for i, x in enumerate(self.xs) if x >= frm)
        self.d0 = self.xs[self.i0]
        ids = [m["id"] for m in S["markets"]]
        self.markets = [m for m in ORDER if m in ids] + [m for m in ids if m not in ORDER]      # 規格 HS1：股票→債券→外匯→商品
        self.name = {m["id"]: m["name"] for m in S["markets"]}        # 市場鈕上的名字
        self.cname = dict(self.name)                                    # 讀數格／說明區的名字
        self.ff = None
        if mode == "usd":
            sp = S["usd"]["bond_split"][basis]
            self.src = dict(W8["usd"], bond=sp["ust"])
            self.ff = sp["ff"]
            self.bond_tot = W8["usd"]["bond"]      # 債券合計（美債期貨＋聯邦基金）：短期利率期貨點開處的首句用
            self.cname["bond"] = BOND_USD
        else:
            self.src = W8["comp" if mode == "z" else "pos"]
        # 「實際方向」的序列（z 模式那一句要同時講實際是賭漲還是賭跌的多）：有金額用金額（債券＝美債期貨），沒有用占比
        if S.get("usd") and W8.get("usd"):
            sp2 = S["usd"]["bond_split"][basis]
            self.act = dict(W8["usd"], bond=sp2["ust"])
        else:
            self.act = W8["pos"]
        self.first = {m: next((i for i, v in enumerate(self.src[m]) if fin(v)), -1) for m in self.markets}
        # 期間內的危機／修正段（照段前 4 週的日期排）、聯準會循環、事件
        self.segs = sorted([c for c in S["crisis"] if day(c["trough_rep"]) > self.d0 and day(c["pre_rep"]) < self.last], key=lambda c: day(c["pre_rep"]))
        self.fed = [f for f in S["fed"] if month_end(f["end"]) > self.d0 and day(f["start"]) < self.last]
        self.evs = [e for e in S["events"] if self.d0 <= day(e["date"]) <= self.last]

    def near(self, iso):
        """離這一天最近的那一週（平手取前面那週，同 23-cot.js 的 idxNear）：說明區用。"""
        d = day(iso)
        return min(range(self.n), key=lambda i: (abs(self.xs[i] - d), i))

    def idx(self, iso):
        """十字線用：同上，但不早於期間起點（23-cot.js 的 idxOf）。"""
        return max(self.i0, self.near(iso))

    def lohi(self, ms):
        vs = [v for m in ms for v in self.src[m][self.i0:] if fin(v)]
        return (min(vs + [0]), max(vs + [0])) if vs else (-1, 1)

    def cell(self, m, i):
        """讀數格那一週要有的字：值、兆換算（金額才有）、白話、聯邦基金另計（金額模式的債券才有）。"""
        v = self.src[m][i]
        out = dict(v=val_text(v, self.mode), w=word(v, self.mode, self.first[m] < 0 or i < self.first[m], m),
                   big=usd_big(v) if self.mode == "usd" else None, x=None)
        if self.mode == "usd" and m == "bond":
            out["x"] = f"{FF_USD}：{usd_amt(self.ff[i])}{usd_big(self.ff[i])}"
        return out

    def gap(self, m):
        """線開始之前的空白處要寫的那一行（期間一開始就有值、或占比模式：None）。金額的日期取 usd.first，z 取第一個有值的週。"""
        f = self.first[m]
        if f <= self.i0:
            return None
        if self.mode == "usd":
            return f"金額從 {self.S['usd']['first'][self.basis][m][:7]} 起（更早沒有價格資料）"
        if self.mode == "z":
            return f"z 分數要滿 3 年才有（{self.dates[f][:7]} 起）"
        return None


def parse_path(d):
    """'M1,2L3,4M5,6' → [[(1,2),(3,4)], [(5,6)]]"""
    segs = []
    for cmd, x, y in re.findall(r"([ML])(-?[\d.]+),(-?[\d.]+)", d or ""):
        if cmd == "M":
            segs.append([])
        segs[-1].append((float(x), float(y)))
    return segs


def check_snap(f, tag, S, sn, view, mode, basis, yrs, solo="all", events=False, narrow=False, full=True, theme=None, usd_ok=True, tsize=None, s3=None, fed=False):
    """一張快照對資料。full＝False 時不逐點比線（只比結構與讀數）。theme、s3（全站代幣 --s3 算出來的顏色）有給時另外比債券線的顏色
    （亮色主題：這張卡自己較深的綠；暗色主題：--s3）。tsize＝圖上各種字的寬高（探針量的），用來算「沒畫在圖上的字原本該放的位置」。"""
    D = Data(S, basis, yrs, mode)
    e = lambda msg: f.append(f"{tag}：{msg}")     # noqa: E731
    if (sn["view"], sn["mode"], sn["basis"], sn["solo"]) != (view, mode, basis, solo if view == "all" else "all"):
        e(f"狀態 {(sn['view'], sn['mode'], sn['basis'], sn['solo'])}（應 {(view, mode, basis, solo)}）")
        return D
    if sn["i0"] != D.i0 or sn["n"] != D.n:
        e(f"期間起點／週數 {sn['i0']}／{sn['n']}（資料 {D.i0}／{D.n}）")
    want_pressed = sorted([f"view={view}", f"mode={mode}", f"yrs={yrs}", f"basis={basis}"])
    if sn["pressed"] != want_pressed:
        e(f"切換鈕按下的是 {sn['pressed']}（應 {want_pressed}）")
    if sn["ctl"] != ctl(usd_ok):
        e(f"切換鈕的字 {sn['ctl']}（應 {ctl(usd_ok)}：{'金額排第一' if usd_ok else '資料沒有金額時不該有「金額」那顆鈕'}）")
    # 畫面上看得到的字：手機上括號裡的補充不顯示，只有「金額（億美元）」帶單位；控制列最多比原本（四組各一行）多一行
    if sn["ctlShown"] != ctl_shown(usd_ok, narrow):
        e(f"切換鈕畫面上的字 {sn['ctlShown']}（應 {ctl_shown(usd_ok, narrow)}：{'手機上「金額」那顆要帶單位（億美元），其他兩顆用短名' if narrow else '桌機全部帶括號'}）")
    rows_ = sn["ctlRows"]
    if len(rows_) != 4 or sum(rows_) > (5 if narrow else 4) or max(rows_) > 2:
        e(f"控制列每一組排成 {rows_} 行（{'手機：四組合計最多 5 行' if narrow else '桌機：每組一行'}）")
    # 規格 HS1：「縱軸」「統計哪一群人」兩組、事件與升降息開關、只看一個市場都在「進階」點開處裡（不在預設的控制列）
    if sn.get("advCtl") != ["縱軸", "統計哪一群人"] or sn.get("evInAdv") is not True or not (sn.get("fedBtn") or [0, 0, False])[2] or not sn.get("soloInAdv"):
        e(f"進階點開處裡應有縱軸、統計哪一群人、事件、升降息、只看一個市場：{sn.get('advCtl')}、事件 {sn.get('evInAdv')}、升降息 {sn.get('fedBtn')}、市場鈕 {sn.get('soloInAdv')}")
    if sn.get("fed") != ("true" if fed else "false") or (sn.get("fedBtn") or [None, None])[:2] != ["顯示美國央行升息／降息時期", "true" if fed else "false"]:
        e(f"升降息色帶的開關 {sn.get('fedBtn')}、圖上 {sn.get('fed')}（應{'開' if fed else '關（預設）'}）")
    shown = D.markets if (view == "split" or solo == "all") else [solo]
    svgs = sn["svgs"]
    # 幾張圖、每張幾條線、是哪個市場、顏色
    want_panels = [[m] for m in D.markets] if view == "split" else [shown]
    got_panels = [[p["m"] for p in s["paths"]] for s in svgs]
    drawn = [[m for m in ms if any(fin(v) for v in D.src[m][D.i0:])] for ms in want_panels]      # 期間內完全沒有值的線不畫
    if got_panels != drawn:
        e(f"線 {got_panels}（應 {drawn}：{'一張圖一條線' if view == 'split' else '全部＝4 條、只看一個市場＝1 條'}）")
        return D
    if [s["m"] for s in svgs] != (D.markets if view == "split" else [solo]):
        e(f"圖的 data-m {[s['m'] for s in svgs]}")
    if [p[0] for p in sn["panels"]] != [s["m"] for s in svgs] or any(not p[2] or p[1] != (view == "split") for p in sn["panels"]):
        e(f"小圖的結構不對（分開時每張圖上面要有自己的標題列，綜整時沒有）：{sn['panels']}")
    cols, sws, ops, cons = {}, {}, {}, {}
    for s in svgs:
        for p in s["paths"]:
            if p["stroke"] != COLOR[p["m"]]:
                e(f"{D.name[p['m']]}的線顏色 {p['stroke']}（應 {COLOR[p['m']]}）")
            cols[p["m"]] = p["color"]
            sws[p["m"]] = p["sw"]
            ops[p["m"]] = p["op"]
            cons[p["m"]] = p["c"]
            if not (p["c"] and p["c"] >= LINE_MIN):
                e(f"{D.name[p['m']]}的線對背景的對比只有 {p['c']}（要 ≥ {LINE_MIN}）")
            if not (p["sw"] >= 1.3 and p["op"] >= 0.8):
                e(f"{D.name[p['m']]}的線太細或太淡（線寬 {p['sw']}、不透明度 {p['op']}）")
    if len(set(cols.values())) != len(cols):
        e(f"線的顏色有重複：{cols}")
    if view == "all" and solo != "all" and svgs[0]["paths"] and svgs[0]["paths"][0]["sw"] <= 1.7:
        e(f"只看一個市場時線要加粗（現在 {svgs[0]['paths'][0]['sw']}）")
    # 四條線一樣粗、一樣不透明（2026-12-07 起亮色主題的債券線不再靠加粗補對比）
    if len(set(sws.values())) > 1 or len(set(ops.values())) > 1:
        e(f"同一個畫面上的線應該一樣粗、一樣不透明：線寬 {sws}、不透明度 {ops}")
    # 債券線的顏色：亮色主題是這張卡自己較深的綠（不是全站代幣 --s3，對卡片底色 ≥ 3.5:1）；暗色主題就是 --s3。只看債券時也一樣
    if theme and s3 and "bond" in cols:
        if theme == "light" and (cols["bond"] == s3 or not (cons["bond"] and cons["bond"] >= BOND_LIGHT_MIN)):
            e(f"亮色主題債券線應該用比 --s3（{s3}）深的綠、對比 ≥ {BOND_LIGHT_MIN}：現在 {cols['bond']}、對比 {cons['bond']}")
        if theme == "dark" and cols["bond"] != s3:
            e(f"暗色主題債券線應該照舊用 --s3（{s3}）：現在 {cols['bond']}")
    # 色塊（讀數格、市場鈕）和線同一個顏色
    for where, pairs in (("讀數格", [(c["m"], c.get("swc")) for c in sn["cells"]]), ("市場鈕", [(m, c) for m, c in sn["soloSwc"] if m != "all"])):
        bad = {D.name[m]: (c, cols[m]) for m, c in pairs if m in cols and c != cols[m]}
        if bad:
            e(f"{where}的色塊和線的顏色不一樣：{bad}")
    # Y 範圍：包住畫出來的線、不多留（上下各不超過資料範圍的 10%）。z／占比：每張圖相同；金額＋分開：每張圖是自己那個市場的範圍
    own = view == "split" and mode == "usd"
    rng = [(s["y0"], s["y1"]) for s in svgs]
    if not own and len(set(rng)) != 1:
        e(f"各圖的 Y 範圍不一樣（z／占比要四張共用同一個）：{rng}")
    if own and len(set(rng)) < 2:
        e(f"金額＋分開：每張小圖應該用自己的 Y 範圍，現在都一樣 {rng[:1]}")
    for s, ms in zip(svgs, want_panels):
        lo, hi = D.lohi(ms if own else shown)
        span = (hi - lo) or 1
        if not (s["y0"] <= lo and s["y1"] >= hi and lo - s["y0"] <= 0.1 * span and s["y1"] - hi <= 0.1 * span):
            e(f"{s['m']} 圖的 Y 範圍 {s['y0']:.3f}～{s['y1']:.3f} 沒有貼著資料 {lo}～{hi}（{'、'.join(D.name[m] for m in (ms if own else shown))}）")
    want_ph = PH[(view, narrow)]
    zero_missing = 0
    for k, s in enumerate(svgs):
        st = f"{tag}・{D.name.get(s['m'], '綜整')}圖"
        ee = lambda msg, st=st: f.append(f"{st}：{msg}")     # noqa: E731
        ml, pw, oy, ph, y0, y1 = s["ml"], s["pw"], s["oy"], s["ph"], s["y0"], s["y1"]
        if ph != want_ph:
            ee(f"圖高 {ph}（應 {want_ph}）")
        if (ml, pw) != (svgs[0]["ml"], svgs[0]["pw"]) or s["W"] != svgs[0]["W"]:
            ee("左邊界或寬度和第一張圖不同（週對不齊）")
        if s["d0"] != D.d0 or s["d1"] != D.last:
            ee(f"X 軸頭尾 {s['d0']}～{s['d1']}（資料 {D.d0}～{D.last}）")
        if not (ml > 0 and pw > 0.6 * s["W"] and ml + pw <= s["W"] and oy + ph <= s["H"] and abs(s["bw"] - s["W"]) < 1.5):
            ee(f"圖的座標不合理（繪圖區至少占圖寬六成）：ml {ml}、pw {pw}、W {s['W']}、oy {oy}、ph {ph}、H {s['H']}、畫面寬 {s['bw']}")
        X = lambda d: ml + (d - D.d0) / ((D.last - D.d0) or 1) * pw     # noqa: E731
        Y = lambda v: oy + (1 - (v - y0) / ((y1 - y0) or 1)) * ph     # noqa: E731
        # 線：逐點（中途算不出來的週要斷開）
        if full:
            for p in s["paths"]:
                vals = D.src[p["m"]]
                want, run = [], None
                for i in range(D.i0, D.n):
                    if fin(vals[i]):
                        if run is None:
                            run = []
                            want.append(run)
                        run.append((X(D.xs[i]), Y(vals[i])))
                    else:
                        run = None
                got = parse_path(p["d"])
                if [len(r) for r in got] != [len(r) for r in want]:
                    ee(f"{D.name[p['m']]}的線 {sum(len(r) for r in got)} 點分 {len(got)} 段（資料 {sum(len(r) for r in want)} 點 {len(want)} 段；沒有值的週要斷開）")
                    continue
                bad = [(a, b) for rg, rw in zip(got, want) for a, b in zip(rg, rw) if not (near(a[0], b[0]) and near(a[1], b[1]))]
                if bad:
                    ee(f"{D.name[p['m']]}的線有 {len(bad)} 點的位置和資料對不上（例：畫在 {bad[0][0]}，應 ({bad[0][1][0]:.2f}, {bad[0][1][1]:.2f})）")
        # 刻度、格線、0 線
        tv = [t["v"] for t in s["ticks"]]
        if not (2 <= len(tv) <= (5 if view == "split" else 8)) or 0 not in tv or any(not (y0 <= v <= y1) for v in tv):
            ee(f"刻度 {tv}（小圖 2～5 個、大圖 2～8 個，要有 0，都在 Y 範圍內）")
        if len(tv) > 2 and len({round(b - a, 6) for a, b in zip(tv, tv[1:])}) != 1:
            ee(f"刻度不等距：{tv}")
        for t in s["ticks"]:
            if t["t"] != tick_text(t["v"], mode):
                ee(f"刻度 {t['v']} 寫成「{t['t']}」（應「{tick_text(t['v'], mode)}」：{'金額加千分位、不帶單位、不用 k 或科學記號' if mode == 'usd' else 'z 分數不加單位' if mode == 'z' else '占比要加 %'}）")
            if mode == "usd" and not re.fullmatch(r"−?\d{1,3}(,\d{3})*(\.\d)?", t["t"]):
                ee(f"金額刻度「{t['t']}」不是千分位數字")
            if t["r"]["x0"] < -0.5:
                ee(f"刻度「{t['t']}」被圖的左邊裁掉（x0 {t['r']['x0']:.1f}）")
        gv = sorted(g["v"] for g in s["grid"])
        if gv != sorted(tv):
            ee(f"格線 {gv} 和刻度 {sorted(tv)} 不一致")
        for g in s["grid"]:
            if not (near(g["y"], Y(g["v"])) and near(g["x1"], ml) and near(g["x2"], ml + pw)):
                ee(f"刻度 {g['v']} 的格線畫在 y={g['y']}（應 {Y(g['v']):.2f}）")
        zs = [g for g in s["grid"] if g["zero"]]
        others = [g["sw"] for g in s["grid"] if not g["zero"]]
        if len(zs) != 1 or zs[0]["v"] != 0 or (others and zs[0]["sw"] <= max(others)):
            ee(f"0 那條線要只有一條、比其他格線粗：{zs}／其他 {others[:3]}")
        # 「0＝…」：寫在圖上就要緊貼 0 線（上面或下面）、字框不碰到任何一段線；0 線旁邊找不到不壓線的位置的那張圖不寫（改寫在圖例，下面查）
        if s["zeroT"] not in ([ZERO[mode]], []):
            ee(f"0 線的標籤 {s['zeroT']}（應「{ZERO[mode]}」）")
        # 規格 HS1：四張小圖只在第一張寫「0＝…」（四張意思一樣，每張都寫是重複）
        z_here = view != "split" or k == 0
        if not z_here and s["zeroT"]:
            ee(f"四張小圖只在第一張寫「0＝…」，這張不該有：{s['zeroT']}")
        zero_missing += z_here and not s["zeroT"]
        segs = segs_of(s)
        zyl = zs[0]["y"] if zs else None
        for z in s["zero"]:
            zb = rbox(z["r"])
            nh = box_hits(segs, zb)
            if z["hit"] or nh:
                ee(f"「{z['t']}」壓在線上（字框碰到 {nh} 段線、框裡有 {z['hit']} 個線上的點）")
            if not (zb[0] >= ml and zb[2] <= ml + pw and zb[1] >= oy - 2 and zb[3] <= oy + ph + 2):
                ee(f"「{z['t']}」超出繪圖區：{z['r']}")
            if zyl is not None and not (min(abs(zb[3] - zyl), abs(zb[1] - zyl)) <= 4 and not (zb[1] < zyl < zb[3])):
                ee(f"「{z['t']}」沒有緊貼 0 那條線（字框 y {zb[1]:.0f}～{zb[3]:.0f}、線在 {zyl:.0f}）")
        # 沒寫在圖上：0 線左端的上面、下面這兩個最基本的位置應該真的放不下（壓到線或超出繪圖區）；不然就是沒有理由地退回圖例
        if z_here and not s["zero"] and zyl is not None and tsize:
            zw, zh = tsize[ZERO[mode]]
            spots = [("上面", (ml + 6, zyl - 2 - zh, ml + 6 + zw, zyl - 2)), ("下面", (ml + 6, zyl + 2, ml + 6 + zw, zyl + 2 + zh))]
            okp = [nm for nm, b in spots if b[1] >= oy and b[3] <= oy + ph and not box_hits(segs, b, PAD_FREE)]
            if okp:
                ee(f"「{ZERO[mode]}」沒有寫在圖上，但 0 線左端的{'、'.join(okp)}明明放得下（不壓線）")
        if s["orphan"]:
            ee("圖裡還有「事件」「段」這種孤立的小字")
        # 縱軸名稱：隨模式換、每張圖一個、在圖內（沒被裁掉）、在刻度數字左邊（不壓刻度、不進繪圖區）、對著這張圖的中間
        want_y = (YSHORT if view == "split" else YNAME)[mode]
        if [y["t"] for y in s["yname"]] != [want_y]:
            ee(f"縱軸名稱 {[y['t'] for y in s['yname']]}（應「{want_y}」）")
        else:
            yr = s["yname"][0]["r"]
            if not (yr["x0"] >= -0.5 and yr["y0"] >= oy - 1 and yr["y1"] <= oy + ph + 1 and yr["w"] >= 6 and yr["h"] >= 20):
                ee(f"縱軸名稱「{want_y}」被裁掉或超出這張圖的高度（字框 {yr}、圖 {oy}～{oy + ph}）")
            if yr["h"] <= yr["w"]:
                ee(f"縱軸名稱應該是直的（轉 90 度）：字框 {yr}")
            if abs((yr["y0"] + yr["y1"]) / 2 - (oy + ph / 2)) > 3:
                ee(f"縱軸名稱沒有對著圖的中間：字框 {yr}")
            hit = [t["t"] for t in s["ticks"] if overlap(yr, t["r"])]
            if hit or yr["x1"] > ml - 4:
                ee(f"縱軸名稱壓到刻度數字或繪圖區：壓到 {hit}、字框右緣 {yr['x1']:.1f}（繪圖區從 {ml} 開始）")
        # 灰色直帶
        want_ids = [c["id"] for c in D.segs]
        if [b["id"] for b in s["bands"]] != want_ids:
            ee(f"直帶 {len(s['bands'])} 條 {[b['id'] for b in s['bands']]}（期間內的段：{want_ids}）")
        else:
            for b, c in zip(s["bands"], D.segs):
                a, z = max(X(day(c["pre_rep"])), ml), min(X(day(c["trough_rep"])), ml + pw)
                ok = near(b["x"], a) and near(b["x"] + b["w"], z) if z - a >= BMIN else (near(b["w"], BMIN) and abs(b["x"] - a) <= BMIN + TOL)
                if not ok or not near(b["y"], oy) or not near(b["h"], ph):
                    ee(f"直帶 {c['name']} 畫在 x={b['x']:.2f}～{b['x'] + b['w']:.2f}（段前 4 週 {c['pre_rep']}＝{a:.2f}、低點 {c['trough_rep']}＝{z:.2f}）")
        # 編號與事件：只在最上面那張圖
        if k == 0:
            if [m["id"] for m in s["marks"]] != want_ids or [m["t"] for m in s["marks"]] != [str(i + 1) for i in range(len(want_ids))] or [m["k"] for m in s["marks"]] != [m["t"] for m in s["marks"]]:
                ee(f"編號 {[(m['t'], m['id']) for m in s['marks']]}（應照時間 1…{len(want_ids)}：{want_ids}）")
            elif len(s["bands"]) == len(s["marks"]):
                for m, b in zip(s["marks"], s["bands"]):
                    if not near(m["x"], b["x"] + b["w"] / 2) or m["role"] != "button" or m["tab"] != "0":
                        ee(f"編號 {m['t']} 不在直帶正上方或不能用鍵盤點：{m}")
            # 規格 HS1：編號右邊的短名（段名去掉開頭年份）：放得下才寫；寫了就要對、彼此不疊、不壓到別的編號
            segn = {c["id"]: re.sub(r"^\d{4}(?:[–-]\d{2,4})?\s*", "", c["name"]) for c in D.segs}
            labs = [m for m in s["marks"] if m.get("lab")]
            if any(m["lab"] != segn.get(m["id"]) for m in labs):
                ee(f"編號旁的短名不對：{[(m['lab'], segn.get(m['id'])) for m in labs if m['lab'] != segn.get(m['id'])][:3]}")
            for i_, a in enumerate(labs):
                ra = rbox(a["labR"])
                if ra[2] > ml + pw + 1 or any(overlap(a["labR"], b["labR"]) for b in labs[i_ + 1:]) or any(o is not a and overlap(a["labR"], o["cr"]) for o in s["marks"]):
                    ee(f"編號旁的短名「{a['lab']}」超出圖右邊、或和別的短名／編號疊在一起")
            if not narrow and yrs == "all" and len(labs) < 3:
                ee(f"桌機全期時編號旁的短名只有 {len(labs)} 個（放得下的應該寫出來）")
            want_ev = [f"{x['date']}|{x['name']}" for x in D.evs] if events else []
            if [x["id"] for x in s["evs"]] != want_ev:
                ee(f"事件圓點 {len(s['evs'])} 顆（{'開著，期間內事件 ' + str(len(D.evs)) + ' 個' if events else '預設不畫，應 0 顆'}）")
            else:
                for x, ev in zip(s["evs"], D.evs):
                    if not near(x["x"], X(day(ev["date"]))):
                        ee(f"事件 {ev['name']} 的圓點 x={x['x']}（應 {X(day(ev['date'])):.2f}）")
        elif s["marks"] or s["evs"]:
            ee("編號／事件圓點只該在最上面那張圖")
        # 聯準會色帶、年份、橫軸名稱：只在最下面那張圖
        if k == len(svgs) - 1:
            if [x["dir"] for x in s["fed"]] != ([x["dir"] for x in D.fed] if fed else []):
                ee(f"聯準會色帶 {[x['dir'] for x in s['fed']]}（期間內的循環 {[x['dir'] for x in D.fed]}）")
            else:
                for x, fd in zip(s["fed"], D.fed):
                    a, z = max(X(day(fd["start"])), ml), min(X(month_end(fd["end"])), ml + pw)
                    if not (near(x["x"], a) and near(x["w"], max(FMIN, z - a))):
                        ee(f"聯準會 {fd['start']}～{fd['end']} 的色帶 x={x['x']:.2f} 寬 {x['w']:.2f}（應 {a:.2f}、{max(FMIN, z - a):.2f}）")
            if s["fedT"] != (["聯準會"] if fed else []):
                ee(f"色帶左邊的標籤 {s['fedT']}（{'應「聯準會」' if fed else '升降息色帶預設關，不該有'}）")
            yrs_ = s["years"]
            if len(yrs_) < 2 or any(not near(x, X(day(f"{y}-01-01"))) for y, x in yrs_) or any(not (D.d0 <= day(f"{y}-01-01") <= D.last) for y, x in yrs_):
                ee(f"年份刻度不在那一年 1 月 1 日的位置：{yrs_[:4]}")
            # 橫軸名稱：「時間（年）」在年份刻度正下方置中、在圖內、不壓年份
            if [x["t"] for x in s["xname"]] != [XNAME]:
                ee(f"橫軸名稱 {[x['t'] for x in s['xname']]}（應「{XNAME}」，在最下面那張圖）")
            else:
                xr = s["xname"][0]["r"]
                yb = max((r["y1"] for r in s["yearR"]), default=0)
                if not (xr["y1"] <= s["H"] + 0.5 and xr["x0"] >= ml and xr["x1"] <= ml + pw and xr["y0"] >= oy + ph):
                    ee(f"橫軸名稱被裁掉或不在圖的下方：字框 {xr}（圖高 {s['H']}、繪圖區到 {oy + ph}）")
                if abs((xr["x0"] + xr["x1"]) / 2 - (ml + pw / 2)) > 2:
                    ee(f"橫軸名稱沒有置中：字框中心 {(xr['x0'] + xr['x1']) / 2:.1f}（繪圖區中心 {ml + pw / 2:.1f}）")
                if any(overlap(xr, r, 1.5) for r in s["yearR"]) or (xr["y0"] + xr["y1"]) / 2 <= yb - 3:
                    ee(f"橫軸名稱壓到年份刻度（應在年份正下方）：字框 {xr}、年份底 {yb:.1f}")
        else:
            # 2026-12-10 擁有者「都要加時間在橫軸」：上面幾張小圖也標年份（同一組刻度、在那一年 1 月 1 日）；聯準會色帶與橫軸名稱仍只在最下面那張
            if s["fed"] or s["fedT"] or s["xname"]:
                ee("聯準會色帶與橫軸名稱只該在最下面那張圖")
            yrs_ = s["years"]
            if len(yrs_) < 2 or any(not near(x, X(day(f"{y}-01-01"))) for y, x in yrs_) or any(not (D.d0 <= day(f"{y}-01-01") <= D.last) for y, x in yrs_):
                ee(f"上面幾張小圖的年份刻度缺少或不在那一年 1 月 1 日的位置：{yrs_[:4]}")
            elif any(r["y0"] < oy + ph or r["y1"] > s["H"] + 0.5 for r in s["yearR"]):
                ee(f"上面幾張小圖的年份要在圖框下方、不被裁掉：{s['yearR'][:2]}（圖框底 {oy + ph}、圖高 {s['H']}）")
        if s["cross"]["vis"] != "hidden" or any(d["vis"] != "hidden" for d in s["cross"]["dots"]):
            ee("沒有滑過時不該有十字線")
        # 規格 HS1：一張圖一條線（四張小圖、或只看一個市場）時，線和 0 線之間塗淡色：0 線上面用賭漲色、下面用賭跌色；四條線疊在一起時不塗
        fl = s.get("fills") or []
        single = len(s["paths"]) == 1
        if not single:
            if fl:
                ee(f"四條線疊在一起時不該塗色（{len(fl)} 塊）")
        elif zyl is not None:
            ups, dns = [x for x in fl if x["up"]], [x for x in fl if x["dn"]]
            if len(ups) != 1 or len(dns) != 1:
                ee(f"塗色應有上下各一塊：上 {len(ups)}、下 {len(dns)}")
            else:
                u, d_ = ups[0], dns[0]
                if not (near(u["y0"], oy) and near(u["y1"], zyl, 0.02) and near(d_["y0"], zyl, 0.02) and near(d_["y1"], oy + ph)):
                    ee(f"塗色的上下範圍不對：上 {u['y0']}～{u['y1']}、下 {d_['y0']}～{d_['y1']}（0 線 {zyl}、圖 {oy}～{oy + ph}）")
                if u["fill"] == d_["fill"] or not (0 < u["op"] < 0.5 and 0 < d_["op"] < 0.5) or u["pe"] != "none" or not u["clip"] or u["clip"] == d_["clip"]:
                    ee(f"塗色要上下不同色、半透明、不擋滑鼠、各自裁切：{u['fill']}／{d_['fill']}、{u['op']}、{u['pe']}、{u['clip']}／{d_['clip']}")
                # 塗色的形狀＝線的每一段圍到 0 線（每段頭尾各加一個 0 線上的點）
                if full and s["paths"]:
                    lr = parse_path(s["paths"][0]["d"])
                    fr = parse_path(u["d"])
                    okf = len(fr) == len(lr) and all(len(a) == len(b) + 2 and near(a[0][1], zyl, 0.02) and near(a[-1][1], zyl, 0.02) and near(a[0][0], b[0][0], 0.02) and near(a[-1][0], b[-1][0], 0.02)
                                                      and all(near(p[0], q[0], 0.02) and near(p[1], q[1], 0.02) for p, q in zip(a[1:-1], b)) for a, b in zip(fr, lr))
                    if not okf or u["d"] != d_["d"]:
                        ee(f"塗色的形狀和線對不上（{len(fr)} 段／線 {len(lr)} 段）")
        # 綜整圖的方向字：「↑ …」在 0 線上面、「↓ …」在 0 線下面（靠 0 線太近的那一個可以不畫）；小圖的標題列已經寫了「往上＝…」
        zy = zs[0]["y"] if zs else None
        if view == "all" and zy is not None:
            up = [d for d in s["dirs"] if d["d"] == "up"]
            dn = [d for d in s["dirs"] if d["d"] == "down"]
            if len(up) + len(dn) != len(s["dirs"]) or len(up) > 1 or len(dn) > 1:
                ee(f"綜整圖上的方向字 {[d['t'] for d in s['dirs']]}（應最多各一個「↑ …」「↓ …」）")
            # 方向字不可被線穿過（字框不碰到任何一段線）、在繪圖區內、不和「0＝…」疊在一起
            for d in s["dirs"]:
                db = rbox(d["r"])
                nh = box_hits(segs, db)
                if nh:
                    ee(f"方向字「{d['t']}」被線穿過（字框 x {db[0]:.0f}～{db[2]:.0f}、y {db[1]:.0f}～{db[3]:.0f} 碰到 {nh} 段線）")
                if not (db[0] >= ml and db[2] <= ml + pw and db[1] >= oy - 1 and db[3] <= oy + ph + 1):
                    ee(f"方向字「{d['t']}」超出繪圖區：{d['r']}")
                if any(boxes_touch(db, rbox(z["r"])) for z in s["zero"]):
                    ee(f"方向字「{d['t']}」和「0＝…」疊在一起")
            # 沒畫的那一個：靠邊左上角（↑）／左下角（↓）這個最基本的位置應該真的放不下——壓到線、碰到「0＝…」、或 0 線的那一邊根本沒有空間
            if tsize:
                zboxes = [rbox(z["r"]) for z in s["zero"]]
                for miss, key, k in ((not up, 0, "↑"), (not dn, 1, "↓")):
                    if not miss:
                        continue
                    dw, dh = tsize[ARROW[mode][key]]
                    yb = oy + 14 if key == 0 else oy + ph - 7           # 基線；字框＝基線上 13／16、下 3／16（同 23-cot.js 量到的字高）
                    b = (ml + 6, yb - dh * 13 / 16, ml + 6 + dw, yb + dh * 3 / 16)
                    room = b[3] <= zy - 2 if key == 0 else b[1] >= zy + 2
                    if room and not box_hits(segs, b, PAD_FREE) and not any(boxes_touch(b, z, 4, 2) for z in zboxes):
                        ee(f"綜整圖少了「{ARROW[mode][key]}」：{'左上角' if key == 0 else '左下角'}明明放得下（不壓線、不碰到別的字；0 線在 {zy:.0f}，圖 {oy}～{oy + ph}）")
            for d in up:
                if d["t"] != ARROW[mode][0] or not (d["y"] < zy and d["r"]["y1"] <= zy + 1):
                    ee(f"「{d['t']}」應是「{ARROW[mode][0]}」而且在 0 線（y={zy:.0f}）上面：y={d['y']}")
            for d in dn:
                if d["t"] != ARROW[mode][1] or not (d["y"] > zy and d["r"]["y0"] >= zy - 1):
                    ee(f"「{d['t']}」應是「{ARROW[mode][1]}」而且在 0 線（y={zy:.0f}）下面：y={d['y']}")
        elif view == "split" and s["dirs"]:
            ee("分開看的小圖不該有「↑／↓」方向字（標題列已經寫了）")
    # 橫軸名稱整張卡恰好一個
    if sn["xnames"] != 1:
        e(f"橫軸名稱「{XNAME}」應恰好一個（現在 {sn['xnames']} 個）")
    # 「0＝…」沒有寫在圖上的（壓到線）→ 圖例要寫「粗橫線：0＝…」；都寫在圖上就不重複
    want_lz = f"粗橫線：{ZERO[mode]}" if zero_missing else None
    if sn["legendZero"] != want_lz:
        e(f"圖例的 0 線說明 {sn['legendZero']!r}（應 {want_lz!r}：{zero_missing} 張圖的「0＝…」沒有寫在圖上）")
    if mode == "z" and yrs == "all" and basis == "tff" and not narrow and zero_missing:
        e("桌機的 z 分數圖左邊有三年空白，「0＝平常」應該寫在圖上（現在沒有）")
    # 線開始之前的空白：一行小字（日期對資料）。綜整四條線：四條一樣寫在圖上方一次，不一樣寫在各自的讀數格；一張圖一條線：寫在圖上的空白處，放不下才寫在讀數格
    gaps = {m: D.gap(m) for m in shown}
    svg_gap = {g["m"]: (g, s) for s in svgs for g in s["gaps"]}
    cell_gap = {c["m"]: c["gap"] for c in sn["cells"] if c.get("gap")}
    multi = view == "all" and solo == "all"
    same = multi and all(gaps.values()) and len(set(gaps.values())) == 1
    if (sn["gapAll"] or None) != (gaps[shown[0]] if same else None):
        e(f"圖上方的空白說明 {sn['gapAll']!r}（應 {gaps[shown[0]] if same else None!r}）")
    for m in shown:
        where = [w for w, has in (("圖上", m in svg_gap), ("讀數格", m in cell_gap)) if has]
        if not gaps[m] or same:
            if where:
                e(f"{D.name[m]}不該有空白處的小字（{where}）")
            continue
        got = svg_gap[m][0]["t"] if m in svg_gap else cell_gap.get(m)
        if len(where) != 1 or got != gaps[m] or (multi and where != ["讀數格"]):
            e(f"{D.name[m]}的線從 {D.dates[D.first[m]]} 才開始，空白處的小字 {got!r} 在 {where}（應「{gaps[m]}」，{'寫在讀數格' if multi else '圖上或讀數格擇一'}）")
        if m in svg_gap:
            g, s = svg_gap[m]
            x1 = s["ml"] + (D.xs[D.first[m]] - D.d0) / ((D.last - D.d0) or 1) * s["pw"]
            if not (g["r"]["x0"] >= s["ml"] and g["r"]["x1"] <= x1 + 1 and g["r"]["y0"] >= s["oy"] - 1 and g["r"]["y1"] <= s["oy"] + s["ph"] + 1):
                e(f"{D.name[m]}空白處的小字超出空白（字框 {g['r']}；線從 x={x1:.1f} 開始）")
            if any(overlap(g["r"], z["r"]) for z in s["zero"]) or any(overlap(g["r"], d["r"]) for d in s["dirs"]):
                e(f"{D.name[m]}空白處的小字和「0＝…」或方向字疊在一起（字框有重疊）")
            gz = next((x["y"] for x in s["grid"] if x["zero"]), None)
            if gz is not None and g["r"]["y0"] < gz < g["r"]["y1"]:
                e(f"{D.name[m]}空白處的小字壓在 0 那條線上")
        elif not multi and not narrow and (D.xs[D.first[m]] - D.d0) / ((D.last - D.d0) or 1) * svgs[0]["pw"] >= 300:
            e(f"{D.name[m]}的空白有 {(D.xs[D.first[m]] - D.d0) / ((D.last - D.d0) or 1) * svgs[0]['pw']:.0f}px 寬，小字應該寫在圖上的空白處（現在在讀數格）")
    # 讀數（標題列）：最新一週
    check_cells(f, tag, D, sn["cells"], sn.get("when"), view, shown, None)
    # 圖上方的說明、開關、圖例
    ax = sn["axis"] or ""
    if own:
        # 規格 HS1：四張小圖＋金額（預設）圖上方不放那句長說明——每張圖的刻度寫在自己的標題列「這張最大約 ±N 億美元」，縱軸名稱在圖上
        if sn["axis"] is not None:
            e(f"四張小圖＋金額時圖上方不該再有縱軸那句長說明：{ax!r}")
        bad_sc = {c["m"]: c.get("scale") for c in sn["cells"] if c.get("scale") != scale_text(D, c["m"])}
        if bad_sc:
            e(f"每張小圖的「這張最大約 ±N 億美元」不對：{ {m: (v, scale_text(D, m)) for m, v in bad_sc.items()} }")
    else:
        if AXIS_UNIT[mode] not in ax or "0＝" not in ax or "縱軸" not in ax:
            e(f"圖上方沒有寫清楚縱軸單位與 0 的意思：{sn['axis']!r}")
        if "往上＝" not in ax or "往下＝" not in ax:
            e(f"圖上方那句要把兩個方向都寫出來（往上＝…、往下＝…）：{sn['axis']!r}")
        if view == "split" and "同一個刻度" not in ax:
            e(f"四張小圖＋z／占比時圖上方要寫明四張用同一個刻度：{ax!r}")
        if any(c.get("scale") for c in sn["cells"]):
            e("不是四張小圖＋金額時不該有「這張最大約 ±N」")
    big_hint = mode == "usd" and view == "all" and solo == "all"
    if bool(sn["axisX"]) != big_hint or (big_hint and not all(x in sn["axisX"] for x in ("債券", "比其他市場大很多", "貼近 0", "四張小圖"))):
        e(f"「債券的金額比其他市場大很多…選四張小圖」那句只在金額＋疊成一張＋全部時出現：{sn['axisX']!r}")
    # 圖正下方常駐的一行灰字：金額模式才有；不是橘色限制框（不落入 89-limfold.js 的選擇器、不在任何點開處裡）
    nt = sn["note"]
    if mode != "usd":
        if nt or sn["notes"]:
            e(f"常駐灰字只該在金額模式出現：{nt and nt['t'][:30]!r}")
    elif not nt or sn["notes"] != 1:
        e(f"金額模式圖下方應有一行常駐灰字（現在 {sn['notes']} 個）")
    else:
        # 規格 HS1：常駐的是限制第 4 句（「金額＝淨口數 × …」那段搬進「這張圖怎麼讀」，check_all 查）。改前：查「金額＝、淨口數…」九個關鍵詞
        if nt["t"] != KEEP_CMP or not nt.get("keep") or not nt["vis"] or nt["inDetails"] or nt["lim"] or not nt["afterStack"] or not (nt["c"] and nt["c"] >= 4.5) or nt["right"] > sn["iw"] + 1:
            e(f"圖下方常駐灰字不對：{nt['t']!r}（應「{KEEP_CMP}」）、plain-keep {nt.get('keep')}、看得到 {nt['vis']}、在點開處裡 {nt['inDetails']}、落入限制框選擇器 {nt['lim']}、緊接在圖與圖說下方 {nt['afterStack']}、對比 {nt['c']}")
    nseg = len(D.segs)
    cap = sn["cap"] or ""
    want_cap = f"1～{nseg}＝股市大跌的時期（灰色直帶），點編號或灰帶看是哪一次" if nseg > 1 else "1＝股市大跌的時期（灰色直帶），點編號或灰帶看是哪一次" if nseg else "這段期間沒有股市大跌的時期"
    if not cap.startswith(want_cap):
        e(f"直帶編號那一行的說明不對：{cap!r}（應「{want_cap}」；期間內 {nseg} 段）")
    if ("事件" in cap) != bool(events):
        e(f"事件圓點的說明只在開著的時候出現：{cap!r}")
    if sn["evBtn"] != [f"顯示重大事件（{len(D.evs)} 個）", "true" if events else "false"]:
        e(f"事件開關 {sn['evBtn']}（應「顯示重大事件（{len(D.evs)} 個）」、{'開' if events else '關'}）")
    # 圖例（規格 HS1）：〔放不進圖上的 0 線說明〕＋〔一張圖一條線時：塗色兩格〕＋灰色直帶＋〔升降息打開時：三格〕；不列市場名（市場名在各圖標題列）
    fills_on = view == "split" or solo != "all"
    want_lg = ([f"粗橫線：{ZERO[mode]}"] if zero_missing else []) + (["0 線上面塗色＝賭漲的多（外匯：賭外幣漲、美元跌）", "0 線下面塗色＝賭跌的多（外匯：賭外幣跌、美元漲）"] if fills_on else []) \
        + ["灰色＝股市大跌的時期（大跌前一個月 → 最低那週）"] + (["美國央行（圖最下面那條色帶）：", "升息時期", "降息時期"] if fed else [])
    if sn["legend"] != want_lg:
        e(f"圖例 {sn['legend']}（應 {want_lg}）")
    if view == "all":
        want_btns = [["all", "全部", "true" if solo == "all" else "false", ""]] + [[m, D.name[m], "true" if solo == m else "false", COLOR[m]] for m in D.markets]
        if sn["soloBtns"] != want_btns:
            e(f"市場鈕 {sn['soloBtns']}（應 {want_btns}）")
    elif sn["soloBtns"]:
        e("分開看的時候不該有「只看一個市場」的鈕")
    if sn["over"] or sn["sw"] > sn["cw"] + 1:
        e(f"有東西超出視窗右邊：{sn['over']}（頁寬 {sn['sw']}／{sn['cw']}）")
    if not (sn["minText"] >= 4.5):
        e(f"圖上的字對比只有 {sn['minText']:.2f}（要 ≥ 4.5）")
    return D


def check_cells(f, tag, D, cells, when, view, shown, iso):
    """標題列／讀數：iso＝None 是最新一週，否則是十字線停的那一週。"""
    i = D.n - 1 if iso is None else D.idx(iso)
    label = f"最新一週 {D.dates[i]}" if iso is None else f"{D.dates[i]} 那週"
    if [c["m"] for c in cells] != shown:
        f.append(f"{tag}：讀數的市場 {[c['m'] for c in cells]}（應 {shown}）")
        return
    if view == "all" and when != label:
        f.append(f"{tag}：圖上方的日期「{when}」（應「{label}」）")
    for c in cells:
        want = dict(D.cell(c["m"], i), nm=D.cname[c["m"]], up=UP[c["m"]], d=label if view == "split" else None, sw=COLOR[c["m"]], inPanel=view == "split", vis=True)
        got = {k: c[k] for k in want}
        if got != want:
            diff = {k: (got[k], want[k]) for k in want if got[k] != want[k]}
            f.append(f"{tag}：{D.name[c['m']]}的讀數不對（資料 {D.dates[i]}＝{D.src[c['m']][i]}"
                     + (f"、聯邦基金 {D.ff[i]}" if D.ff and c["m"] == "bond" else "") + f"）：{ {k: f'現在 {a!r}，應 {b!r}' for k, (a, b) in diff.items()} }")
        # 規格 HS1：每張圖標題列一句「現在…，比 3 個月前…」（只在最新一週查；十字線不改這一句）
        if iso is None and c.get("say") != say_text(D, c["m"]):
            f.append(f"{tag}：{D.name[c['m']]}標題列那一句 {c.get('say')!r}（應 {say_text(D, c['m'])!r}）")
        # 聯邦基金另計收在預設關閉的點開處（摘要「聯邦基金期貨另計（點開）」）
        # 驗收第 2 輪：摘要由資料組出方向與金額（最後一週，十字線不改它）；點開首句講和美債期貨分開算、兩者合計
        want_ff = [ff_sum(D.ff[-1]), False, True, ff_lead(D.bond_tot[-1], D.dates[-1])] if D.ff and c["m"] == "bond" else None
        if c.get("ff") != want_ff:
            f.append(f"{tag}：聯邦基金另計的點開處 {c.get('ff')}（應 {want_ff}）")
        # 「聯邦基金期貨另計：… 億美元（約 1.31 兆美元）」：括號那段整段不斷行（放不下就整段換到下一行，不斷在「兆／美元」中間）
        xb = usd_big(D.ff[i]) if D.ff and c["m"] == "bond" else ""
        if (c.get("xbig") or "") != xb or (xb and c.get("xbigLines") != 1):
            f.append(f"{tag}：聯邦基金那一行的兆換算 {c.get('xbig')!r} 排成 {c.get('xbigLines')} 行（應「{xb}」、只佔一行）")


def check_hover(f, tag, D, hv, view, shown, svgs):
    """十字線停在 hv['date'] 那一週：讀數換成那一週、每張圖同一個 x 一條直線、每條線上一個點在那一週的值（各圖用自己的 Y 範圍）。"""
    check_cells(f, tag, D, hv["cells"], hv.get("when"), view, shown, hv["date"])
    i = D.idx(hv["date"])
    panels = [[m] for m in D.markets] if view == "split" else [shown]
    if len(hv["cross"]) != len(svgs):
        f.append(f"{tag}：十字線 {len(hv['cross'])} 條（圖 {len(svgs)} 張）")
        return
    for s, c, ms in zip(svgs, hv["cross"], panels):
        x = s["ml"] + (D.xs[i] - D.d0) / ((D.last - D.d0) or 1) * s["pw"]
        if c["vis"] != "visible" or not near(c["x"], x, 0.02):
            f.append(f"{tag}：{s['m']} 圖的十字線 {c['vis']} x={c['x']}（{D.dates[i]} 應在 {x:.2f}）")
        drawn = [m for m in ms if any(fin(v) for v in D.src[m][D.i0:])]
        if len(c["dots"]) != len(drawn):
            f.append(f"{tag}：{s['m']} 圖線上的點 {len(c['dots'])} 個（線 {len(drawn)} 條）")
            continue
        for d, m in zip(c["dots"], drawn):
            v = D.src[m][i]
            if not fin(v):
                if d["vis"] != "hidden":
                    f.append(f"{tag}：{D.name[m]}在 {D.dates[i]} 沒有值，線上不該有點")
                continue
            y = s["oy"] + (1 - (v - s["y0"]) / ((s["y1"] - s["y0"]) or 1)) * s["ph"]
            if d["vis"] != "visible" or not near(d["cx"], x, 0.02) or not near(d["cy"], y, 0.02):
                f.append(f"{tag}：{D.name[m]}線上的點在 ({d['cx']}, {d['cy']})（{D.dates[i]}＝{v} 應在 ({x:.2f}, {y:.2f})）")


def check_latest(f, tag, D, st, view, shown):
    """移開之後：讀數回到最新一週、十字線收起來。"""
    check_cells(f, tag, D, st["cells"], st.get("when"), view, shown, None)
    if any(c["vis"] != "hidden" or any(d["vis"] != "hidden" for d in c["dots"]) for c in st["cross"]):
        f.append(f"{tag}：十字線沒有收起來")


def info_want(D, c):
    """點一段之後說明區要有的字（23-cot.js showInfo）：段前 4 週的日期、段名、分類與起訖、S&P 高低點那句、說明、那一週四個市場的數字
    （金額模式顯示金額；債券用美債期貨，另附聯邦基金）。"""
    i = D.near(c["pre_rep"])
    RR = D.S.get("crisis_rules") or {}
    g_ = lambda k, d: f"{float(RR.get(k, d)):g}"     # noqa: E731（JS 把 30.0 寫成 30）
    grp = (f"股市大跌（跌 {g_('crisis_dd', 30)}% 以上）" if c.get("group") == "crisis"
           else f"股市中型下跌（跌 {g_('corr_dd', 10)}～{g_('crisis_dd', 30)}%）" if c.get("group") == "correction" else "股市大跌的時期")
    unit = "" if D.mode == "z" else " 個百分點"
    out = [c["pre_rep"], "股市大跌的時期", c["name"], f"{grp}・大跌前一個月 {c['pre_rep']} → 最低那週 {c['trough_rep']}", f"{D.dates[i]} 那週"]
    out += [x for x in (c.get("title_dates"), c.get("text")) if x]
    if D.mode == "usd":
        out += [D.cname[m] + usd_amt(D.src[m][i]) for m in D.markets] + [FF_USD + usd_amt(D.ff[i])]
    else:
        out += [D.name[m] + (fsigned(D.src[m][i], 2 if D.mode == "z" else 1) + unit if fin(D.src[m][i]) else "—") for m in D.markets]
    return out


def check_sel(f, tag, D, sl, c, n_svgs):
    miss = [x for x in info_want(D, c) if x not in (sl["info"] or "")]
    if miss or not sl["hasM"]:
        f.append(f"{tag}：點「{c['name']}」後說明區少了 {miss[:3]}（現在：{(sl['info'] or '')[:80]!r}）")
    if D.mode != "usd" and ("億美元" in (sl["info"] or "") or FF_USD in (sl["info"] or "")):
        f.append(f"{tag}：不是金額模式，說明區不該出現金額")
    if sl["bandsOn"] != [[c["id"]]] * n_svgs:
        f.append(f"{tag}：選到的直帶 {sl['bandsOn']}（應每張圖都只有 {c['id']} 換成強調色）")
    if sl["marksOn"] != [c["id"]] or sl["evsOn"]:
        f.append(f"{tag}：按下的編號 {sl['marksOn']}／事件 {sl['evsOn']}（應只有 {c['id']}）")


def config(S, persist=False):
    """給探針的設定：要停十字線的週（z：第一週在 z 分數開始之前；金額：一週算不出金額、一週美債期貨滿 1 萬億）、要點的編號與直帶、要點的事件。"""
    T, L = S["weekly"]["dates"], S["long"]["weekly"]["dates"]
    D = Data(S, "tff", "all", "z")
    zf = max(D.first.values())
    texts = [["cot-zero-t", z] for z in ZERO.values()] + [["cot-dir", a] for a in dict.fromkeys(x for v in ARROW.values() for x in v)]
    out = dict(persist=persist, markets=D.markets, modes=["usd", "z", "pos"] if S.get("usd") else ["z", "pos"], sizeTexts=texts, hovTff=[T[max(1, zf - 20)], T[len(T) // 2 + 3], T[-9]], hovLong=[L[40], L[len(L) * 2 // 3]],
               markK=3, markK2=len(D.segs), keyK=[2, len(D.segs) - 1], bandId=D.segs[5]["id"], evIdx=len(D.evs) // 2, limSel=lim_sel(), fmtVals=FMT_VALS,
               zeroText=ZERO, zeroStep=ZERO_STEP, zeroPad=ZERO_PAD)
    if S.get("usd"):
        U = Data(S, "tff", "all", "usd")
        nul = next((i for i in range(U.first["fx"] + 1, U.n) if not fin(U.src["fx"][i])), 5)                  # 中途算不出金額的一週（2008-08-19）
        big = next((i for i in range(U.n - 10, 0, -1) if fin(U.src["bond"][i]) and abs(U.src["bond"][i]) >= 10000), U.n // 2)     # 美債期貨滿 1 萬億的一週
        out.update(hovUsd=[T[nul], T[big], T[-9]])
    else:
        out.update(hovUsd=out["hovTff"])
    return out


FMT_VALS = [0, 0.04, -0.04, 0.05, -1057.5, 345.0, 9999.94, 9999.96, 10000, -13142.9, -36080.1, None]
# 規格 W 寫死的例子（不是後端的句子）：值、兆換算、白話
FMT_SPEC = {0: ["0.0 億美元", "", "賭漲賭跌一樣多"], -1057.5: ["−1,057.5 億美元", "", "賭跌的多"], 345.0: ["+345.0 億美元", "", "賭漲的多"],
            -13142.9: ["−13,142.9 億美元", "（約 1.31 兆美元）", "賭跌的多"], None: ["—", "", "這一週算不出金額"]}


def check_fmt(f, R):
    """金額的格式化：千分位、小數 1 位、顯示出來是 0 的不帶正負號、滿 1 萬億加兆、白話只看正負號。"""
    got = R.get("fmt")
    if not got:
        f.append("探針拿不到頁面上的金額格式化函式（cotValText／cotUsdBig／cotWord 改名了？）")
        return
    for v, g in zip(FMT_VALS, got):
        want = [val_text(v, "usd"), usd_big(v), word(v, "usd", False)]
        if g != want or (v in FMT_SPEC and g != FMT_SPEC[v]):
            f.append(f"金額 {v} 的讀數寫成 {g}（應 {FMT_SPEC.get(v, want)}）")


def check_how_usd(f, S, H, narrow=False):
    """「這張圖怎麼讀」的金額段：規則、限制、債券拆兩條的說明、來源逐句等於資料；27 個標的的表逐列等於資料；手機上整頁不橫捲。
    2026-12-07：手機（≤560px）那張表改成每個標的一塊直排（標的名＋市場一行、一口是多少一行、用哪個價格一行），不需要橫捲；桌機維持表格。"""
    U, hu = S["usd"], H.get("usd") or {}
    if not hu.get("has"):
        f.append("「這張圖怎麼讀」沒有「金額怎麼算」那一段")
        return
    if not any("金額怎麼算" in (x or "") for x in hu["heads"]):
        f.append(f"「這張圖怎麼讀」少了「金額怎麼算」小標：{hu['heads']}")
    for label, got, want in (("usd.rules", hu["rules"], U["rules"]), ("usd.caveats", hu["caveats"], U["caveats"])):
        if got != want:
            bad = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
            f.append(f"「這張圖怎麼讀」的 {label} 和資料不是逐句相同：頁面 {len(got)} 句、資料 {len(want)} 句，第 {bad + 1} 句起不同"
                     f"（頁面 {(got[bad] if bad < len(got) else '')[:30]!r}／資料 {(want[bad] if bad < len(want) else '')[:30]!r}）")
    if hu["split"] != U["bond_split"]["note"]:
        f.append(f"「這張圖怎麼讀」的債券拆兩條說明不是 usd.bond_split.note 原文：{(hu['split'] or '')[:40]!r}")
    if hu["src"] != U["sources"]:
        f.append(f"「這張圖怎麼讀」的來源不是 usd.sources 原文：{(hu['src'] or '')[:40]!r}")
    mk = {m["id"]: m["name"] for m in S["markets"]}
    want_rows = [[x["name"], mk[x["m"]], x["size_text"], x["price_text"]] for x in U["sizes"]]
    if hu["rows"] != want_rows or hu["rowsShown"] != len(want_rows) or len(hu["th"]) != 4:
        bad = next((i for i, (a, b) in enumerate(zip(hu["rows"], want_rows)) if a != b), min(len(hu["rows"]), len(want_rows)))
        f.append(f"「一口是多少、用哪個價格」的表 {len(hu['rows'])} 列（看得到 {hu['rowsShown']}）、{len(hu['th'])} 欄（資料 {len(want_rows)} 個標的、應 4 欄：標的／市場／一口／價格），第 {bad + 1} 列起不同："
                 f"{hu['rows'][bad] if bad < len(hu['rows']) else None}")
    if hu["sw"] > hu["cw"] + 1 or (hu["wrapRight"] or 0) > hu["iw"] + 1 or hu["wrapOx"] not in ("auto", "scroll"):
        f.append(f"點開「這張圖怎麼讀」後整頁橫捲了（頁寬 {hu['sw']}／{hu['cw']}），或表格外框超出視窗（右緣 {hu['wrapRight']}、overflow-x {hu['wrapOx']}）")
    if hu["lim"]:
        f.append("「這張圖怎麼讀」裡有會被 89-limfold.js 收合的橘色框")
    lay = hu.get("lay") or []
    if len(lay) != len(want_rows) or any(len(r["tds"]) != 4 for r in lay):
        f.append(f"合約表的版面量不到（{len(lay)} 列）")
    elif narrow:
        bad = []
        right = (hu["wrapLeft"] or 0) + (hu["wrapCW"] or 0)
        for x, r in zip(S["usd"]["sizes"], lay):
            a, b, c, d = r["tds"]
            why = []
            if [a["disp"], b["disp"], c["disp"], d["disp"]] != ["inline", "inline", "block", "block"]:
                why.append(f"格子的排法 {[t['disp'] for t in r['tds']]}（應 標的、市場同一行；一口、價格各一行）")
            if abs(a["t"] - b["t"]) > 8 or b["l"] < a["r"] - 1:
                why.append("標的名和市場不在同一行")
            if not (c["t"] >= max(a["b"], b["b"]) - 3 and d["t"] >= c["b"] - 1):
                why.append("「一口是多少」「用哪個價格」沒有各自排在下一行")
            if any(t["r"] > right + 1 or t["l"] < (hu["wrapLeft"] or 0) - 1 for t in r["tds"]):
                why.append("有格子超出表格外框（要橫捲才看得到）")
            if any(t["pos"] != "static" for t in r["tds"]):
                why.append("格子還套著全站表格的「第一欄固定」")
            want_c = "" if x["size_text"].startswith("一口") else "一口是多少："
            if c["before"] != want_c or d["before"] != "用哪個價格：" or a["before"] or b["before"]:
                why.append(f"每一行前面的欄名 {[t['before'] for t in r['tds']]}（應 ['', '', {want_c!r}, '用哪個價格：']）")
            if why:
                bad.append(f"{x['name']}：{'；'.join(why)}")
        if bad:
            f.append(f"手機上合約表應該是每個標的一塊直排：{len(bad)} 列不對，例 {bad[:2]}")
        if hu["theadShown"] or (hu["wrapSW"] or 0) > (hu["wrapCW"] or 0) + 1:
            f.append(f"手機上合約表不該有表頭列（{hu['theadShown']}）、也不需要橫捲（內容寬 {hu['wrapSW']}／外框 {hu['wrapCW']}）")
    else:
        bad = [x["name"] for x, r in zip(S["usd"]["sizes"], lay)
               if any(t["disp"] != "table-cell" or t["before"] for t in r["tds"]) or max(t["t"] for t in r["tds"]) - min(t["t"] for t in r["tds"]) > 1
               or any(q["l"] < p["r"] - 1 for p, q in zip(r["tds"], r["tds"][1:]))]
        if bad or not hu["theadShown"]:
            f.append(f"桌機的合約表應該維持表格（四格並排、有表頭列）：表頭 {hu['theadShown']}、不對的列 {bad[:3]}")

    miss = [x[:24] for x in list(U["rules"]) + list(U["caveats"]) + [U["bond_split"]["note"], U["sources"]] if x not in H["text"]]
    if miss:
        f.append(f"「這張圖怎麼讀」少了金額說明的原文：{miss[:4]}")


def heat_sentence(S):
    """usd.rules 裡講「標的熱度表上單一標的的金額是原始方向…」的那一句（表下的灰字要照它寫）。"""
    hits = [t.strip() + "。" for r in S["usd"]["rules"] for t in r.split("。") if "標的熱度表" in t and "金額" in t]
    return hits


def check_heat(f, S, R, narrow, usd_ok=True, label="標的熱度表"):
    """標的熱度表的「金額（億美元）」欄：27 列逐格等於 now[].usd（千分位、小數 1 位、正負號；null 寫「—」），排在淨部位後面；
    表下一行灰字（算法＋usd.rules 裡講單一標的方向的那一句）；資料沒有金額鍵時沒有這一欄、沒有那行字；點開後整頁不橫捲。"""
    H = R.get("heat")
    e = lambda msg: f.append(f"{label}：{msg}")     # noqa: E731
    if not H:
        e("找不到表（[data-viz=cot-heat] table.cot-heat）")
        return
    want = [x for m in S["markets"] for x in S["now"] if x["m"] == m["id"]]
    if [r["id"] for r in H["rows"]] != [x["id"] for x in want]:
        e(f"列 {[r['id'] for r in H['rows']][:6]}…（資料 {len(want)} 個標的，依市場分組）")
        return
    if H["sw"] > H["cw"] + 1 or H["wrapOx"] not in ("auto", "scroll") or (H["wrapRight"] or 0) > H["iw"] + 1:
        e(f"點開「看數字」後整頁橫捲了（頁寬 {H['sw']}／{H['cw']}），或表格外框超出視窗（右緣 {H['wrapRight']}、overflow-x {H['wrapOx']}）")
    # 「看數字：…」的摘要要照表格實際的欄位寫（2026-12-07 第二輪）：有金額欄 → 淨部位後面寫「金額」；沒有金額鍵 → 不寫「金額」。標的數＝資料的列數；預設收著、看得到
    want_sum = f"看數字：{len(S['now'])} 個標的的賭漲減賭跌（淨部位）、{'金額（億美元）、' if usd_ok else ''}和自己 3 年比（百分位）、近 13 週變化、大型基金（資產管理）"  # HS1 白話、原名在括號
    if H.get("sum") != want_sum or not H.get("sumShown") or H.get("sumOpen0") is not False:
        e(f"「看數字」的摘要寫 {H.get('sum')!r}（應 {want_sum!r}；表格有{'' if usd_ok else '沒有'}金額欄）、看得到 {H.get('sumShown')}、一開始是打開的 {H.get('sumOpen0')}")
    if not usd_ok:
        if H["usdCol"] != -1 or len(H["th"]) != 5 or any(g != "5" for g in H["grp"]) or any(r["n"] != 5 or r["usd"] is not None for r in H["rows"]) or H["note"] is not None or any("億美元" in t for t in H["th"]):
            e(f"資料沒有金額鍵時不該有金額欄與說明：表頭 {H['th']}、說明 {H['note']!r}")
        return
    unit = S["usd"].get("unit") or "億美元"
    if H["usdCol"] != 2 or len(H["th"]) != 6 or H["th"][2] != "金額" + unit or any(g != "6" for g in H["grp"]):
        e(f"金額欄應該是第 3 欄（淨部位後面）、欄名「金額／{unit}」，分組列跨 6 欄：表頭 {H['th']}、分組列 colspan {sorted(set(H['grp']))}")
    bad = []
    for x, r in zip(want, H["rows"]):
        w = usd_num(x["usd"]) if fin(x.get("usd")) else "—"
        if r["usd"] != w or r["idx"] != 2 or r["n"] != 6 or not r["vis"] or not r["nowrap"]:
            bad.append(f"{x['id']}：寫 {r['usd']!r}（資料 {x.get('usd')}，應 {w!r}）、在第 {r['idx'] + 1} 格、看得到 {r['vis']}、沒有折行 {r['nowrap']}")
    if bad:
        e(f"金額欄 {len(bad)}／{len(want)} 列和 now[].usd 對不上：{bad[:3]}")
    if narrow and any((r["right"] or 0) > (H["wrapRight"] or 0) + 1 for r in H["rows"]):
        e("手機上金額欄要不必橫捲就看得到（現在在表格外框右邊外面）")
    hs = heat_sentence(S)
    if len(hs) != 1 or "原始方向" not in hs[0] or "多單比空單多為正" not in hs[0]:
        e(f"測試的前提不成立：usd.rules 裡應該恰好有一句講標的熱度表上單一標的金額的方向（原始方向、多單比空單多為正）：{hs}")
    else:
        nt = H["note"] or ""
        miss = [k for k in ("金額＝", "淨口數", "合約規模", "價格", unit, hs[0]) if k not in nt]
        if miss or not H["noteShown"] or H["noteLim"] or not (H["noteC"] and H["noteC"] >= 4.5) or (H["noteRight"] or 0) > H["iw"] + 1:
            e(f"表下的灰字不對：少了 {miss}、看得到 {H['noteShown']}、落入限制框選擇器 {H['noteLim']}、對比 {H['noteC']}：{nt!r}")
    # null 與顯示出來是 0 的金額（真實資料裡沒有）：拿改過的資料問頁面上的 cotHeat
    if R.get("heatFmt") != ["—", "0.0", "−1,234.6", "+0.1"]:
        e(f"金額欄的格式（null、0.04、−1234.56、0.05）寫成 {R.get('heatFmt')}（應 ['—', '0.0', '−1,234.6', '+0.1']）")


def check_all(res, S, width, theme=None):
    """第一次載入（localStorage 是空的）整套操作的比對。回傳失敗清單。"""
    R = res.get("cotY") or {}
    f = []
    narrow = width < 560
    if not R.get("ok"):         # 操作到一半就找不到要點的東西：除了說在哪裡停下，預設那張快照照樣比（通常就是原因）
        f.append("合成線探針沒有跑完：" + " ".join(str(R.get("err")).split())[:200])
        if R.get("init"):
            check_snap(f, "預設（四張小圖・金額）", S, R["init"], "split", "usd", "tff", "all", narrow=narrow, theme=theme)
        return f
    C = config(S)
    mk = C["markets"]
    kw = dict(narrow=narrow, theme=theme, tsize=R.get("tsize"), s3=R.get("s3"))
    if not R.get("tsize") or not R.get("s3"):
        f.append(f"探針沒有量到圖上字的大小或 --s3 的顏色：{R.get('tsize')}、{R.get('s3')}")
    # 卡片：問題標題＋一句怎麼讀（規格 HS1 寫死）；原本的定義收進預設關閉的「這張圖怎麼讀」，一個字不少。改前：副標 ≤ 40 字、講往上與灰色直帶
    if R["title"] != TITLE or R["sub"] != SUB or R["note"]:
        f.append(f"第一張圖的標題／說明：{R['title']!r}／{R['sub']!r}（應 {TITLE!r}／{SUB!r}）、註記 {R['note']!r}")
    # 進階點開處：預設關、摘要是完整的一句
    a0 = R.get("adv0") or {}
    if a0.get("open") is not False or a0.get("summary") != "進階：換縱軸、換統計的人群、只看一個市場、顯示重大事件與升降息時期" or "plain-adv" not in (a0.get("cls") or ""):
        f.append(f"第一張圖的「進階」要預設關閉、摘要是完整一句：{a0}")
    H = R["how"]
    old_note = (f"z 分數要有 3 年歷史才算，所以對沖基金口徑 {S['z_first']} 才開始、大型投機客口徑 {S['long']['z_first']} 才開始；"
                "各標的加入的時間不同（Ultra Bond 2010 起），平均的組成會變。")
    keep = [OLD_SUB, old_note, OV_HEAD] + [f"{m['name']}：{m['dir']}" for m in S["markets"]] + list(S["overlap"]["text"]) + ([USD_NOTE] if S.get("usd") else [])
    if not H.get("exists") or H.get("open0") or H.get("summary") != "這張圖怎麼讀" or H.get("inFold") or H.get("shown0") or not H.get("shown1"):
        f.append(f"「這張圖怎麼讀」要是預設關閉、點開看得到的點開處：{ {k: v for k, v in H.items() if k not in ('text', 'usd')} }")
    else:
        miss = [x for x in keep if x not in H["text"]]
        if miss:
            f.append(f"「這張圖怎麼讀」少了原本的字：{[x[:24] for x in miss]}")
        check_how_usd(f, S, H, narrow)
    check_heat(f, S, R, narrow)
    gone = [x[:20] for x in keep + list(S["usd"]["rules"]) + list(S["usd"]["caveats"]) if x in (R.get("outside") or "")]
    if gone:
        f.append(f"定義與金額的規則、限制應該收進點開處，卻常駐在卡片上：{gone[:4]}")
    # 預設（規格 HS1）：四張小圖・金額・對沖基金口徑・全期・事件關・升降息關
    check_snap(f, "預設（四張小圖・金額）", S, R["init"], "split", "usd", "tff", "all", **kw)
    if R.get("initHint") != HINT:
        f.append(f"還沒點任何東西時說明區應是提示：{R.get('initHint')!r}")
    if "gfd:cot:mode" in R["init"]["store"] or "gfd:cot:view" in R["init"]["store"]:
        f.append(f"不該再寫舊的 gfd:cot:mode／gfd:cot:view：{R['init']['store']}")
    # 換成疊成一張（之後的整套操作都從這裡開始）
    D = check_snap(f, "疊成一張（金額・全部）", S, R["initAll"], "all", "usd", "tff", "all", **kw)
    s0 = R["initAll"]["svgs"]
    if R["initAll"]["store"].get("gfd:cot:look") != '"all"':
        f.append(f"切到疊成一張要記進新的鍵 gfd:cot:look：{R['initAll']['store']}")
    if R["initAll"]["info"] != HINT:
        f.append(f"還沒點任何東西時說明區應是提示：{R['init']['info']!r}")
    if "gfd:cot:mode" in R["init"]["store"]:
        f.append("不該再寫舊的 gfd:cot:mode")
    check_fmt(f, R)
    for hv in R["hov0"]:
        check_hover(f, f"綜整金額十字線 {hv['date']}", D, hv, "all", mk, s0)
    # 這三週真的涵蓋到：一週外匯算不出金額、一週美債期貨滿 1 萬億、每一週都有聯邦基金另計
    i_n, i_b = D.idx(C["hovUsd"][0]), D.idx(C["hovUsd"][1])
    if R["hov0"] and R["hov0"][0]["cells"]:
        c0 = {c["m"]: c for c in R["hov0"][0]["cells"]}
        if not fin(D.src["fx"][i_n]) and (c0["fx"]["v"], c0["fx"]["w"]) != ("—", "這一週算不出金額"):
            f.append(f"{D.dates[i_n]} 外匯算不出金額，讀數應寫「—　這一週算不出金額」：{(c0['fx']['v'], c0['fx']['w'])}")
        c1 = {c["m"]: c for c in R["hov0"][1]["cells"]}
        if fin(D.src["bond"][i_b]) and abs(D.src["bond"][i_b]) >= 10000 and not re.fullmatch(r"（約 \d+\.\d\d 兆美元）", c1["bond"]["big"] or ""):
            f.append(f"{D.dates[i_b]} 美債期貨 {D.src['bond'][i_b]} 億美元滿 1 萬億，後面應加「（約 … 兆美元）」：{c1['bond']['big']!r}")
        if not all((c["x"] or "").startswith(FF_USD + "：") for c in (c0["bond"], c1["bond"])):
            f.append(f"金額模式債券那一格要附「{FF_USD}：…」：{c0['bond']['x']!r}")
    check_latest(f, "綜整移開之後", D, R["leave0"], "all", mk)
    check_latest(f, "觸控滑過（不該動）", D, R["touchMove"], "all", mk)
    if s0:      # 點到的 x（整數像素）換回日期，十字線要停在離它最近的那一週；而且就在想點的那一週附近（一個像素以內）
        dd = D.d0 + (R["touchClick"]["px"] - s0[0]["ml"]) / s0[0]["pw"] * (D.last - D.d0)
        ci = min(range(D.n), key=lambda i: (abs(D.xs[i] - dd), i))
        if abs(D.xs[ci] - day(C["hovTff"][1])) > (D.last - D.d0) / s0[0]["pw"] * 1.5 + 7:
            f.append(f"觸控點一下：點到的位置換算成 {D.dates[ci]}，離想點的 {C['hovTff'][1]} 太遠")
        check_hover(f, "觸控點一下", D, dict(R["touchClick"], date=D.dates[ci]), "all", mk, s0)
    check_latest(f, "觸控後焦點離開", D, R["touchBlur"], "all", mk)
    n = D.n
    want_k = [["ArrowLeft", n - 2], ["PageUp", n - 15], ["Home", 0], ["ArrowRight", 1], ["End", n - 1], ["PageDown", n - 1]]
    got_k = [[k, w] for k, w, pd, vis in R["kbd"] if pd and vis == "visible"]
    if got_k != [[k, f"{D.dates[i]} 那週"] for k, i in want_k] or R["kbdBlur"] != f"最新一週 {D.dates[-1]}":
        f.append(f"鍵盤逐週（←、PageUp 13 週、Home、→、End、PageDown）：{R['kbd']}、離開後 {R['kbdBlur']!r}")
    if R["stackAttr"][:2] != ["0", "group"] or "方向鍵" not in (R["stackAttr"][2] or ""):
        f.append(f"圖的外框要能用鍵盤聚焦並說明方向鍵：{R['stackAttr']}")
    # 只看一個市場
    for m in mk:
        Dm = check_snap(f, f"只看{D.name[m]}（金額）", S, R["solo"][m], "all", "usd", "tff", "all", solo=m, **kw)
        sm = R["solo"][m]["svgs"]
        if sm:
            check_hover(f, f"只看{D.name[m]}十字線", Dm, R["soloHov"][m], "all", [m], sm)
        if R["soloStore"][m] != json.dumps(m):
            f.append(f"只看{D.name[m]}沒有記進 gfd:cot:solo（{R['soloStore'][m]!r}）")
    # 只看一個市場時四個市場的線一樣粗（亮色主題的債券線不再特別加粗）
    solo_sw = {m: R["solo"][m]["svgs"][0]["paths"][0]["sw"] for m in mk if R["solo"][m]["svgs"] and R["solo"][m]["svgs"][0]["paths"]}
    if len(solo_sw) != len(mk) or len(set(solo_sw.values())) != 1:
        f.append(f"只看一個市場時，四個市場的線應該一樣粗：{solo_sw}")
    ranges = {m: (R["solo"][m]["svgs"][0]["y0"], R["solo"][m]["svgs"][0]["y1"]) for m in mk if R["solo"][m]["svgs"]}
    yy = (s0[0]["y0"], s0[0]["y1"]) if s0 else (0, 1)
    if len(set(ranges.values())) < len(ranges) or sum(r == yy for r in ranges.values()) > 1:
        f.append(f"只看一個市場時 Y 範圍沒有跟著換：{ranges}（全部 {yy}）")
    check_snap(f, "回到全部", S, R["soloBack"], "all", "usd", "tff", "all", full=False, **kw)
    # 點編號、點直帶
    check_sel(f, f"綜整點編號 {C['markK']}", D, R["mark"], D.segs[C["markK"] - 1], 1)
    cb = next(c for c in D.segs if c["id"] == C["bandId"])
    check_sel(f, "綜整點直帶", D, R["band"], cb, 1)
    if R["band"]["info"] == R["mark"]["info"]:
        f.append("點直帶之後說明區沒有換")
    w = (R["band"]["state"].get("when") or "")
    if not (re.fullmatch(r"\d{4}-\d{2}-\d{2} 那週", w) and cb["pre_rep"] <= w[:10] <= cb["trough_rep"]):
        f.append(f"點直帶時十字線應停在那一段裡的一週：{w!r}（{cb['pre_rep']}～{cb['trough_rep']}）")
    # 編號用鍵盤選：別的鍵不動、Enter 選第一個、空白鍵選第二個（都要擋掉預設動作，空白鍵才不會捲頁）
    if R["keyOther"] or R["markOther"]["info"] != R["band"]["info"]:
        f.append("在編號上按別的鍵（a）不該選段")
    if not R["keyEnter"] or not R["keySpace"]:
        f.append(f"在編號上按 Enter／空白鍵要擋掉預設動作：Enter {R['keyEnter']}、空白鍵 {R['keySpace']}")
    check_sel(f, f"編號 {C['keyK'][0]} 按 Enter", D, R["markEnter"], D.segs[C["keyK"][0] - 1], 1)
    check_sel(f, f"編號 {C['keyK'][1]} 按空白鍵", D, R["markSpace"], D.segs[C["keyK"][1] - 1], 1)
    # 事件開關
    check_snap(f, "事件打開", S, R["evOn"], "all", "usd", "tff", "all", events=True, full=False, **kw)
    ev = D.evs[C["evIdx"]]
    es = R["evSel"]
    if any(x not in (es["info"] or "") for x in (ev["date"], ev["name"], ev["cat"], "重大事件")) or es["evsOn"] != [f"{ev['date']}|{ev['name']}"] or es["marksOn"] or any(es["bandsOn"][0]):
        f.append(f"點事件圓點後說明區／選取狀態不對：{(es['info'] or '')[:60]!r}、{es['evsOn']}、{es['marksOn']}")
    check_snap(f, "事件關掉", S, R["evOff"], "all", "usd", "tff", "all", full=False, **kw)
    check_snap(f, "升降息色帶打開", S, R["fedOn"], "all", "usd", "tff", "all", events=True, full=False, fed=True, **kw)
    check_snap(f, "升降息色帶關掉", S, R["fedOff"], "all", "usd", "tff", "all", events=True, full=False, **kw)
    if R["fedOn"]["store"].get("gfd:cot:fed") != "true" or R["fedOff"]["store"].get("gfd:cot:fed") != "false":
        f.append("升降息開關沒有記進 gfd:cot:fed")
    if R["evOff"]["info"] != HINT:
        f.append(f"關掉事件後，原本選的事件已經不在圖上，說明區應回到提示：{R['evOff']['info'][:40]!r}")
    if R["evOn"]["store"].get("gfd:cot:events") != "true" or R["evOff"]["store"].get("gfd:cot:events") != "false":
        f.append("事件開關沒有記進 gfd:cot:events")
    # z 分數（事件開著）
    Dz0 = check_snap(f, "綜整・z", S, R["z"], "all", "z", "tff", "all", events=True, **kw)
    sz = R["z"]["svgs"]
    for hv in R["zHov"]:
        check_hover(f, f"綜整 z 十字線 {hv['date']}", Dz0, hv, "all", mk, sz)
    if R["zHov"] and R["zHov"][0]["cells"] and R["zHov"][0]["cells"][0]["v"] != "—":
        f.append("z 分數開始之前的那一週，值應寫「—」")
    if R["storeZ"].get("gfd:cot:yaxis") != '"z"' or "gfd:cot:mode" in R["storeZ"]:
        f.append(f"切到 z 分數要記進新的鍵 gfd:cot:yaxis（不寫舊的 gfd:cot:mode）：{R['storeZ']}")
    # 占比模式
    Dp = check_snap(f, "綜整・占比", S, R["pos"], "all", "pos", "tff", "all", events=True, **kw)
    sp = R["pos"]["svgs"]
    if sp:
        check_hover(f, "綜整占比十字線", Dp, R["posHov"], "all", mk, sp)
    # 占比／z 分數＋只看一個市場：縱軸名稱的文字與位置（check_snap 裡逐張比）、線加粗、方向字不壓線
    check_snap(f, "綜整・占比・只看股票", S, R["posSolo"], "all", "pos", "tff", "all", solo="equity", events=True, **kw)
    check_snap(f, "綜整・z・只看股票", S, R["zSolo"], "all", "z", "tff", "all", solo="equity", events=True, **kw)
    for label, sn_, md in (("占比", R["posSolo"], "pos"), ("z", R["zSolo"], "z")):
        yn = [y["t"] for s_ in sn_["svgs"] for y in s_["yname"]]
        if yn != [YNAME[md]] or YNAME[md] == YNAME["usd"]:
            f.append(f"綜整・{label}・只看股票：縱軸名稱 {yn}（應只有一個「{YNAME[md]}」）")
    # 分開：四張小圖
    Ds = check_snap(f, "分開・占比", S, R["split"], "split", "pos", "tff", "all", events=True, **kw)
    ss = R["split"]["svgs"]
    if len(ss) == 4:
        for hv in R["hovS"]:
            check_hover(f, f"分開十字線（滑第 {hv['panel'] + 1} 張圖）{hv['date']}", Ds, hv, "split", mk, ss)
        check_latest(f, "分開移開之後", Ds, R["leaveS"], "split", mk)
        check_sel(f, f"分開點編號 {C['markK2']}", Ds, R["markS"], Ds.segs[C["markK2"] - 1], 4)
        check_sel(f, "分開點直帶（第 3 張圖）", Ds, R["bandS"], cb, 4)
    Dz = check_snap(f, "分開・z", S, R["splitZ"], "split", "z", "tff", "all", events=True, **kw)
    if (R["splitZ"]["info"] or "") == (R["bandS"]["info"] or "") or any(x not in (R["splitZ"]["info"] or "") for x in info_want(Dz, cb)):
        f.append("換模式之後，說明區那一週的數字沒有跟著換成新模式")
    # 分開・金額：每張小圖自己的 Y 範圍；說明區換成金額（債券＝美債期貨，另附聯邦基金）
    Du = check_snap(f, "分開・金額", S, R["splitUsd"], "split", "usd", "tff", "all", events=True, **kw)
    su = R["splitUsd"]["svgs"]
    check_sel(f, "分開・金額的說明區", Du, R["infoUsd"], cb, 4)
    if len(su) == 4:
        for hv in R["hovSU"]:
            check_hover(f, f"分開金額十字線（滑第 {hv['panel'] + 1} 張圖）{hv['date']}", Du, hv, "split", mk, su)
    # 大型投機客口徑・金額：外匯、商品比較晚才有金額（空白處的小字，日期對 usd.first）
    Dlu = check_snap(f, "分開・金額・大型投機客口徑", S, R["splitLongUsd"], "split", "usd", "long", "all", events=True, **kw)
    slu = R["splitLongUsd"]["svgs"]
    if len(slu) == 4:
        for hv in R["hovLU"]:
            check_hover(f, f"大型投機客口徑金額十字線 {hv['date']}", Dlu, hv, "split", mk, slu)
    late = [m for m in mk if Dlu.gap(m)]
    if S["usd"]["first"]["long"]["fx"] > S["long"]["weekly"]["dates"][0] and "fx" not in late:
        f.append("測試的前提不成立：大型投機客口徑外匯金額應該比部位資料晚開始")
    check_snap(f, "綜整・金額・大型投機客口徑", S, R["allLongUsd"], "all", "usd", "long", "all", events=True, **kw)
    check_snap(f, "綜整・金額・大型投機客口徑・只看商品", S, R["soloLongCom"], "all", "usd", "long", "all", solo="commodity", events=True, **kw)
    check_snap(f, "綜整・占比・大型投機客口徑・只看商品", S, R["soloLongComPos"], "all", "pos", "long", "all", solo="commodity", events=True, **kw)
    Dl = check_snap(f, "分開・z・大型投機客口徑", S, R["splitLong"], "split", "z", "long", "all", events=True, **kw)
    sl = R["splitLong"]["svgs"]
    if len(sl) == 4:
        for hv in R["hovL"]:
            check_hover(f, f"大型投機客口徑十字線 {hv['date']}", Dl, hv, "split", mk, sl)
        if any(c["v"] != "—" or c["w"] != "還沒滿 3 年歷史" for c in R["hovL"][0]["cells"]):
            f.append(f"z 分數開始之前的那一週應寫「—　還沒滿 3 年歷史」：{[(c['v'], c['w']) for c in R['hovL'][0]['cells']]}")
    D10 = check_snap(f, "分開・10 年", S, R["split10"], "split", "z", "long", "10", events=True, **kw)
    D5 = check_snap(f, "分開・5 年", S, R["split5"], "split", "z", "long", "5", events=True, **kw)
    check_snap(f, "綜整・5 年", S, R["all5"], "all", "z", "long", "5", events=True, **kw)
    # 鍵盤 Home 在 10 年／5 年期間要停在期間的第一週（不是整份資料的第一週）
    for label, got, Dx in (("10 年", R["home10"], D10), ("5 年", R["home5"], D5)):
        want = f"{Dx.dates[Dx.i0]} 那週"
        if Dx.i0 <= 0 or got[0] != want or not got[1] or got[2] != "visible":
            f.append(f"期間 {label} 按 Home 應停在期間第一週「{want}」（i0={Dx.i0}）：{got}")
    check_snap(f, "綜整・5 年・金額", S, R["all5usd"], "all", "usd", "long", "5", events=True, **kw)
    check_snap(f, "綜整・5 年・金額・只看債券", S, R["fin"], "all", "usd", "long", "5", solo="bond", events=True, **kw)
    want_store = {"gfd:cot:look": '"all"', "gfd:cot:yaxis": '"usd"', "gfd:cot:basis": '"long"', "gfd:cot:range": '"5"', "gfd:cot:solo": '"bond"', "gfd:cot:events": "true", "gfd:cot:fed": "false"}
    if R["fin"]["store"] != want_store:
        f.append(f"最後記住的設定 {R['fin']['store']}（應 {want_store}）")
    if R["storeSplit"].get("gfd:cot:look") != '"split"' or R["storeSplit"].get("gfd:cot:yaxis") != '"pos"':
        f.append(f"切到分開・占比時沒有記進 gfd:cot:look／gfd:cot:yaxis：{R['storeSplit']}")
    check_sweep(f, R, mk)
    # 字型晚到：字寬沒變不重畫、變了重畫一次（圖上的字是照量到的字寬找位置的）
    if R.get("font") != {"had": True, "same": True, "redrawn": True, "sig": True}:
        f.append(f"字型載入完成（loadingdone）時：字寬沒變不該重畫、字寬變了要重畫一次並記下新的字寬：{R.get('font')}")
    return f


def check_sweep(f, R, mk, n_modes=3):
    """全部狀態掃一遍的結果：圖上的字（方向字、0＝…、空白處小字）沒有一個碰到線、互相疊、壓到刻度、超出繪圖區；
    「↑」整個在 0 線上面、「↓」整個在下面、「0＝…」緊貼 0 線、空白處小字不壓 0 線。
    狀態數＝綜整 2 口徑 × 縱軸 × 3 期間 × 5（全部＋四個市場）張圖＋分開 2 × 縱軸 × 3 × 4 張小圖。
    2026-12-07 第二輪：沒有畫「0＝…」的圖，0 線旁不可以有放得下、不壓線的空白（探針的 zeroRoom 自己沿 0 線找一遍；算法與前提見檔頭）。"""
    sw = R.get("sweep")
    want_n = 2 * n_modes * 3 * (1 + len(mk)) + 2 * n_modes * 3 * len(mk)
    if not sw or sw.get("n") != want_n:
        f.append(f"全部狀態掃一遍沒有跑完：{(sw or {}).get('n')} 張圖（應 {want_n}）")
        return
    if sw["bad"]:
        f.append(f"全部狀態掃一遍（{sw['n']} 張圖、方向字 {sw['dirs']} 個、0 標籤 {sw['zeros']} 個）：{len(sw['bad'])} 處圖上的字壓到線、互相疊、超出繪圖區或和 0 線的位置不對：{sw['bad'][:4]}")
    if sw["dirs"] < want_n // 4 or sw["zeros"] < want_n // 8:
        f.append(f"全部狀態掃一遍：圖上的方向字只有 {sw['dirs']} 個、0 標籤 {sw['zeros']} 個（{sw['n']} 張圖），少得不合理（整批沒畫？）")
    # 「0＝…」盡量畫在圖上：沒畫的每一張圖，0 線旁都要真的找不到夠寬、沒有線經過的空白
    # 規格 HS1：四張小圖只在第一張標「0＝…」，第二～四張（zskip）刻意不畫、不查空白
    want_skip = 2 * n_modes * 3 * (len(mk) - 1)
    if sw.get("znone") is None or sw["znone"] + sw["zeros"] + sw.get("zskip", 0) != sw["n"] or sw.get("zskip", 0) != want_skip:
        f.append(f"全部狀態掃一遍：每張圖的「0＝…」不是畫在圖上、就是沒畫、或是四張小圖的第二～四張（刻意只標第一張），三種加起來應該等於圖數："
                 f"畫了 {sw['zeros']}、沒畫 {sw.get('znone')}、小圖第二～四張 {sw.get('zskip', 0)}（應 {want_skip}）、共 {sw['n']} 張")
        return
    off = {m: z for m, z in (sw.get("zm") or {}).items()
           if not (ZERO_A[0] <= z["a"] <= ZERO_A[1] and 0 <= z["d"] <= ZERO_D and z["w"] > 0 and (z["pw"] is None or abs(z["pw"] - z["w"]) <= ZERO_DW))}
    if off:
        f.append(f"全部狀態掃一遍：「0＝…」字的大小超出這個檢查的前提（基線以上 {ZERO_A[0]}～{ZERO_A[1]}px、以下 ≤ {ZERO_D}px、頁面量的字寬 pw 和這裡量的 w 差 ≤ {ZERO_DW}px）："
                 f"{off}——字級或字型改了的話，tests/cot_chart_js.py 的 ZERO_A／ZERO_D／ZERO_DW 與 zeroRoom 的橫帶要跟著改")
    if sw.get("zmiss"):
        f.append(f"全部狀態掃一遍：{len(sw['zmiss'])}／{sw['znone']} 張沒有畫「0＝…」的圖，0 線旁明明有放得下、不壓線的空白（應該畫在圖上，不該退回圖例）：{sw['zmiss'][:4]}")


def check_persist(res, S, width, seed, theme=None):
    """把上一次的 localStorage 種回去重新載入：畫面要直接是記住的看法／縱軸／市場／事件開關（也對資料）。
    縱軸只認新鍵 gfd:cot:yaxis；只有舊鍵 gfd:cot:mode（擁有者的瀏覽器存過占比）時要被忽略，看到的是預設的金額。
    規格 HS1：看法只認新鍵 gfd:cot:look；舊鍵 gfd:cot:view（擁有者存過「綜整」）要被忽略，看到的是預設的四張小圖。"""
    R = res.get("cotY") or {}
    if not R.get("ok") or not R.get("persist"):
        return [f"重新載入的探針沒有跑完：{R.get('err')}"]
    g = lambda k, d: json.loads(seed.get("gfd:cot:" + k, json.dumps(d)))     # noqa: E731
    f = []
    check_snap(f, f"重新載入（記住 {g('look', 'split')}／{g('yaxis', 'usd')}／{g('solo', 'all')}／事件 {g('events', False)}）", S, R["init"], g("look", "split"), g("yaxis", "usd"), g("basis", "tff"), g("range", "all"),
               solo=g("solo", "all"), events=g("events", False), narrow=width < 560, theme=theme, tsize=R.get("tsize"), s3=R.get("s3"), fed=g("fed", False))
    return f


def check_nousd(res, S2, width, label, theme=None):
    """資料沒有金額鍵的副本（舊資料、或後端金額那一段出錯）：沒有「金額」那顆鈕、退回 z、沒有金額說明與常駐灰字、不報錯。S2＝strip_usd(S)。"""
    R = res.get("cotY") or {}
    f = []
    if res.get("errs"):
        f.append(f"{label}：JS 錯誤 {res['errs'][:2]}")
    if not R.get("ok") or not R.get("init"):
        return f + [f"{label}：探針沒有跑完：{R.get('err')}"]
    check_snap(f, label, S2, R["init"], "split", "z", "tff", "all", narrow=width < 560, theme=theme, usd_ok=False, tsize=R.get("tsize"), s3=R.get("s3"))
    check_heat(f, S2, R, width < 560, usd_ok=False, label=label + "・標的熱度表")
    H = R.get("how") or {}
    if (H.get("usd") or {}).get("has") or "金額怎麼算" in (H.get("text") or "") or "億美元" in (R.get("outside") or ""):
        f.append(f"{label}：資料沒有金額，卡片上不該出現金額的說明或「億美元」")
    return f
