"""最小的 xlsx 寫入器（2026-10-11，預測帳本每週檔案用）：只用標準庫 zipfile＋手寫 XML，不依賴 openpyxl
（cron 用系統 python3，沒有也不能裝第三方套件）。

支援：數字、文字（inlineStr）、公式（可帶快取值）、固定幾種儲存格樣式、欄寬、凍結窗格、自動篩選；
workbook.xml 設 <calcPr fullCalcOnLoad="1"/>，打開時重算公式。
輸出是決定性的：zip 內固定時間戳、固定檔案順序、固定屬性，同內容 → 同位元組（內容沒變就不必重寫檔案）。

用法：
    data = workbook([dict(name="分頁", rows=[["標題", ...], [1.5, ("文字", "sys"), Formula("A2*2"), None]],
                          widths=[12, 20], freeze=(1, 0), autofilter=True), ...])
儲存格：None＝空白；數字或文字＝預設樣式；(值, 樣式名)＝指定樣式（值可以是 None：只有樣式的空白格）；Formula(...)＝公式。
"""
import io
import math
import re
import zipfile

# 樣式名 → cellXfs 的序號。字型：0 一般、1 粗體；底色：2 淺灰（系統欄）、3 淺黃（人工欄）、4 標題灰；數字格式 164＝0.00、1＝0
_XF = [  # (樣式名, fontId, fillId, numFmtId, 對齊：False＝預設、True＝自動換行並靠上、"top"＝只靠上)
    ("default", 0, 0, 0, False),
    ("head", 1, 4, 0, True),            # 粗體標題（系統欄）
    ("head_manual", 1, 3, 0, True),     # 粗體標題（人工欄，淺黃底）
    ("sys", 0, 2, 0, False),            # 系統欄：淺灰底
    ("sys_num2", 0, 2, 164, False),     # 系統欄的百分比／百分點：兩位小數
    ("sys_int", 0, 2, 1, False),
    ("manual", 0, 3, 0, False),         # 人工欄：淺黃底
    ("num2", 0, 0, 164, False),
    ("int", 0, 0, 1, False),
    ("wrap", 0, 0, 0, True),            # 長文字：自動換行、靠上
    ("bold", 1, 0, 0, False),
    # 2026-10-13 新增（沙盤推演簡表：原因欄很高，同一列其他格要靠上對齊才好讀）。只能接在最後面：前面的序號被別的檔案用著。
    ("top", 0, 0, 0, "top"),            # 靠上對齊（不換行）
    ("top_num2", 0, 0, 164, "top"),
    ("top_int", 0, 0, 1, "top"),
    ("top_sys", 0, 2, 0, "top"),
    ("top_sys_num2", 0, 2, 164, "top"),
    ("manual_wrap", 0, 3, 0, True),     # 人工欄：淺黃底、自動換行（人填長文字）
    ("sys_wrap", 0, 2, 0, True),        # 系統欄：淺灰底、自動換行
    # 2026-10-13 第二批（沙盤推演簡表視覺化：漲紅跌綠、持平灰；字型 2～6 與底色 5 也接在原本後面）。同樣只能接在最後面。
    ("head_blue", 1, 5, 0, True),       # 粗體標題：淺藍底（簡表的一般標題欄；人工欄標題仍用 head_manual 淺黃底）
    ("up", 2, 0, 0, True),              # 紅字粗體（漲／比平常更可能／正差距），自動換行並靠上
    ("down", 3, 0, 0, True),            # 綠字粗體（跌／比平常更不可能／負差距）
    ("flat", 4, 0, 0, True),            # 灰字（持平／差不多／無訊號）
    ("up_num2", 5, 0, 164, "top"),      # 紅色數字（正報酬）：兩位小數
    ("down_num2", 6, 0, 164, "top"),    # 綠色數字（負報酬）
]
STYLE = {x[0]: i for i, x in enumerate(_XF)}
# 字型：0 一般、1 粗體、2 紅粗、3 綠粗、4 灰、5 紅、6 綠（顏色：漲紅跌綠是台股慣例，和網站一致）
_FONTS = ['<font><sz val="11"/><name val="Calibri"/><family val="2"/></font>',
          '<font><b/><sz val="11"/><name val="Calibri"/><family val="2"/></font>'] + [
    f'<font>{b}<sz val="11"/><color rgb="{rgb}"/><name val="Calibri"/><family val="2"/></font>'
    for b, rgb in (("<b/>", "FFC62828"), ("<b/>", "FF2E7D32"), ("", "FF757575"), ("", "FFC62828"), ("", "FF2E7D32"))]
_STAMP = (1980, 1, 1, 0, 0, 0)          # zip 內固定時間戳（決定性輸出）

_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff￾￿]")   # XML 1.0 不允許的字元
_KEEP_SPACE = re.compile(r"^\s|\s$|[\n\t]|  ")                                    # 只有前後空白、換行、tab、連續空白才需要 xml:space="preserve"（其餘省掉，檔案小一點）
_XESC = re.compile(r"_(x[0-9A-Fa-f]{4})_")                                  # Excel 會把 _xHHHH_ 當跳脫，原文要先跳脫底線


class Formula:
    """公式（不含開頭的 =）；cached＝寫進檔案的快取值（文字），打開時 fullCalcOnLoad 會重算。"""
    __slots__ = ("expr", "cached")

    def __init__(self, expr, cached=""):
        self.expr = expr[1:] if expr.startswith("=") else expr
        self.cached = cached


def esc(s):
    """XML 跳脫：& < > " 與控制字元（直接拿掉），以及 Excel 的 _xHHHH_ 樣式。"""
    s = _XESC.sub(r"_x005F_\1_", _BAD.sub("", str(s)))
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def col_name(i):
    """0 起算的欄序號 → 欄名（0→A、26→AA）。"""
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return str(v)
    v = float(v)
    return repr(v) if math.isfinite(v) else None


def _cell(ref, v):
    style = None
    if isinstance(v, tuple):
        v, style = v
    s = f' s="{STYLE[style]}"' if style and STYLE[style] else ""
    if v is None or v == "":
        return f'<c r="{ref}"{s}/>' if s else ""
    if isinstance(v, Formula):
        return f'<c r="{ref}"{s} t="str"><f>{esc(v.expr)}</f><v>{esc(v.cached)}</v></c>'
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        n = _num(v)
        return f'<c r="{ref}"{s}><v>{n}</v></c>' if n is not None else (f'<c r="{ref}"{s}/>' if s else "")
    sp = ' xml:space="preserve"' if _KEEP_SPACE.search(str(v)) else ""
    return f'<c r="{ref}"{s} t="inlineStr"><is><t{sp}>{esc(v)}</t></is></c>'


def _sheet_xml(sh, selected):
    rows = sh.get("rows") or []
    ncol = max((len(r) for r in rows), default=1) or 1
    last = f"{col_name(ncol - 1)}{max(len(rows), 1)}"
    fr, fc = sh.get("freeze") or (0, 0)
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
           'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">',
           f'<dimension ref="A1:{last}"/>',
           '<sheetViews><sheetView workbookViewId="0"' + (' tabSelected="1"' if selected else "") + ">"]
    if fr or fc:
        tl = f"{col_name(fc)}{fr + 1}"
        pane = "bottomRight" if fr and fc else "bottomLeft" if fr else "topRight"
        split = (f' xSplit="{fc}"' if fc else "") + (f' ySplit="{fr}"' if fr else "")
        out.append(f'<pane{split} topLeftCell="{tl}" activePane="{pane}" state="frozen"/>'
                   f'<selection pane="{pane}" activeCell="{tl}" sqref="{tl}"/>')
    out.append('</sheetView></sheetViews><sheetFormatPr defaultRowHeight="15"/>')
    widths = sh.get("widths") or []
    cstyle = sh.get("col_styles") or {}       # {欄序號: 樣式名}：整欄的預設樣式（沒有儲存格元素的空白格會用這個樣式；省下大量空白格元素）
    ncols = max(len(widths), max(cstyle, default=-1) + 1)
    if ncols:
        out.append("<cols>" + "".join(
            f'<col min="{i + 1}" max="{i + 1}"' + (f' width="{widths[i]}" customWidth="1"' if i < len(widths) and widths[i] else "")
            + (f' style="{STYLE[cstyle[i]]}"' if i in cstyle else "") + "/>"
            for i in range(ncols) if (i < len(widths) and widths[i]) or i in cstyle) + "</cols>")
    out.append("<sheetData>")
    heights = sh.get("heights") or {}
    for ri, row in enumerate(rows, start=1):
        cells = "".join(_cell(f"{col_name(ci)}{ri}", v) for ci, v in enumerate(row))
        ht = f' ht="{heights[ri]}" customHeight="1"' if ri in heights else ""
        out.append(f'<row r="{ri}"{ht}>{cells}</row>')
    out.append("</sheetData>")
    if sh.get("autofilter") and rows:
        out.append(f'<autoFilter ref="A1:{last}"/>')
    out.append('<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/></worksheet>')
    return "".join(out), f"A1:{last}"


def _styles_xml():
    fills = ['<fill><patternFill patternType="none"/></fill>', '<fill><patternFill patternType="gray125"/></fill>']
    for rgb in ("FFF2F2F2", "FFFFF2CC", "FFD9D9D9", "FFDDEBF7"):      # 2 淺灰、3 淺黃、4 標題灰、5 淺藍（接在原本後面）
        fills.append(f'<fill><patternFill patternType="solid"><fgColor rgb="{rgb}"/><bgColor indexed="64"/></patternFill></fill>')
    xfs = []
    for _name, font, fill, fmt, wrap in _XF:
        a = ' applyFont="1"' if font else ""
        a += ' applyFill="1"' if fill else ""
        a += ' applyNumberFormat="1"' if fmt else ""
        inner = ('<alignment wrapText="1" vertical="top"/>' if wrap is True else '<alignment vertical="top"/>') if wrap else ""
        a += ' applyAlignment="1"' if wrap else ""
        xfs.append(f'<xf numFmtId="{fmt}" fontId="{font}" fillId="{fill}" borderId="0" xfId="0"{a}>{inner}</xf>'
                   if inner else f'<xf numFmtId="{fmt}" fontId="{font}" fillId="{fill}" borderId="0" xfId="0"{a}/>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<numFmts count="1"><numFmt numFmtId="164" formatCode="0.00"/></numFmts>'
            f'<fonts count="{len(_FONTS)}">{"".join(_FONTS)}</fonts>'
            f'<fills count="{len(fills)}">{"".join(fills)}</fills>'
            '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            f'<cellXfs count="{len(xfs)}">{"".join(xfs)}</cellXfs>'
            '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
            '</styleSheet>')


def _check_name(name):
    if not name or len(name) > 31 or any(ch in name for ch in '[]:*?/\\') or name.startswith("'"):
        raise ValueError(f"分頁名稱不合法：{name!r}")
    return name


def workbook(sheets, level=6):
    """sheets：[dict(name, rows, widths?, freeze=(凍結列數, 凍結欄數)?, autofilter?, heights={列號: 列高（點）}?, col_styles={欄序號: 樣式名}?)]，第一個分頁是打開時的分頁。回傳 xlsx 位元組。
    level：zip 的 deflate 壓縮等級（預設 6；簡表要貼進 Google 上傳，體積要小，用 9）。同內容同等級 → 同位元組。"""
    if not sheets:
        raise ValueError("至少要一個分頁")
    names = [_check_name(s["name"]) for s in sheets]
    if len(set(names)) != len(names):
        raise ValueError("分頁名稱重複")
    files, defined = [], []
    for i, sh in enumerate(sheets):
        xml, ref = _sheet_xml(sh, i == 0)
        files.append((f"xl/worksheets/sheet{i + 1}.xml", xml))
        if sh.get("autofilter") and sh.get("rows"):
            a, b = ref.split(":")
            absref = "$" + re.sub(r"(\d+)", r"$\1", a) + ":$" + re.sub(r"(\d+)", r"$\1", b)
            qn = names[i].replace("'", "''")
            target = esc("'" + qn + "'!" + absref)
            defined.append(f'<definedName name="_xlnm._FilterDatabase" localSheetId="{i}" hidden="1">{target}</definedName>')
    n = len(sheets)
    ctypes = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
              '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              '<Default Extension="xml" ContentType="application/xml"/>'
              '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
              '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
              + "".join(f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" '
                        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(n))
              + "</Types>")
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/></Relationships>')
    wb = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
          '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
          '<bookViews><workbookView activeTab="0"/></bookViews><sheets>'
          + "".join(f'<sheet name="{esc(nm)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, nm in enumerate(names))
          + "</sheets>" + (f"<definedNames>{''.join(defined)}</definedNames>" if defined else "")
          + '<calcPr calcId="0" fullCalcOnLoad="1"/></workbook>')
    wrels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
             '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
             + "".join(f'<Relationship Id="rId{i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                       f'Target="worksheets/sheet{i + 1}.xml"/>' for i in range(n))
             + f'<Relationship Id="rId{n + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
               'Target="styles.xml"/></Relationships>')
    parts = [("[Content_Types].xml", ctypes), ("_rels/.rels", rels), ("xl/workbook.xml", wb),
             ("xl/_rels/workbook.xml.rels", wrels), ("xl/styles.xml", _styles_xml())] + files
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in parts:
            zi = zipfile.ZipInfo(name, date_time=_STAMP)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.create_system = 0
            zi.external_attr = 0
            z.writestr(zi, text.encode("utf-8"), compresslevel=level)
    return buf.getvalue()
