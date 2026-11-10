"""沙盤推演帳本（2026-10-12）：把沙盤推演的推論記成只增不改的帳本，到期由系統自動對答案，並自動診斷「問題出在哪一面」。

做法（規格見 SPEC_scenario_ledger；像看一檔股票的幾個面向再綜合判斷，只是換成總經與產業的角度）：
1. 批次：每個新的資料月份（沙盤推演的 asof）建一批，編號 SC-<asof>，只建一次。預測欄位寫入後永不修改，結果欄位到期才寫。
2. 資產推演（31 個資產 × 3／6／12 個月）：四面各自給一個預估值與判斷（漲／持平／跌／無訊號），有訊號的面投票得到綜合判斷；
   另記幅度推演（平常＋集成超額）與 80% 結果區間。
   - 持平帶＝±0.43×σ_h，σ_h＝該資產到起算月為止所有已知的 h 個月報酬的標準差（常態下漲／持平／跌各約三分之一）。
   - 機率制判斷（2026-10-12 第二版）：預估值是「條件平均」，幾乎都落在 ±0.43σ_h 內，直接套持平帶幾乎都判持平。改成假設實際報酬
     ~ 常態(m＝該面預估值, s＝σ_h)，算 P漲＝P(r > +帶)、P跌＝P(r < −帶)、P持平＝其餘；P漲 ≥ 40% → 漲、P跌 ≥ 40% → 跌、否則持平
     （約 |m| > 0.18σ_h 才判漲／跌）。總經、歷史類比、位階三面與幅度推演都用這一套；產業鏈面沒有幅度，維持機率差規則。
   - 綜合判斷＝有訊號的面投票（平手→持平）；另記綜合機率＝有機率的面三類機率等權平均，與它的機率判斷（同 40% 規則）。
   - 80% 結果區間＝預測報酬＋(歷史 h 期報酬第 10／90 百分位 − 歷史平均)，歷史和 σ_h 同一份樣本；ridge 自助法的區間另放「模型平均值區間」，不是結果區間。
   - 總經面＝平常＋校準後的模型超額（39 個總經訊號的 ridge 迴歸；沒有校準值用原始值並註明「未校準」）。
   - 產業鏈面＝這個資產在傳導鏈的「未成立、上游已成立」節點（或跨鏈下一波訊號）比平常更可能／更不可能發生；方向從觸發條件的定義讀。
   - 歷史類比面＝相似時點之後的中位報酬（確切標的的 similar；沒有確切標的的資產用 平常＋相似時點中位超額）。
   - 位階面＝目前 10 年位階那一組的歷史中位報酬（確切標的的 lowbase；3 個月沿用 6 個月的表，和 targets.py 同口徑）。
3. 事件推演（「可能會發生什麼」的每個候選節點 × 6／12 個月）：記錄機率、平常、分組；到期看事件有沒有發生、Brier。
4. 到期對答案：實際報酬用和模型目標完全相同的定義與序列（chains.forward：第 t 個月月底之後 h 個月的對數報酬×100，
   月均價序列從下個月的均價算起；scenario.py 的 F 就是它）；事件是否發生用 scenario.py 的 _masks（同一套觸發判斷）。
5. 輸出：data/scenario/ 的 ledger.json（＋ledger.prev.json）、scenario_assets.csv、scenario_events.csv、scenario_stats.csv、
   scenario_rules.csv、scenario_columns.csv；每週 xlsx（gfd/forecast.py）加四個分頁；build --public 複製 CSV 到 docs/data/。
6. 簡表（2026-10-13）：data/scenario/scenario_simple.xlsx＝事件推演、資產推演、說明三個分頁，值直接寫進儲存格（沒有公式、沒有條件式格式、不連別的檔），
   原因拆成短欄位、每格一眼看懂：符號加顏色（▲ 漲紅粗體、▼ 跌綠粗體、— 持平灰字；↑ 比平常更可能紅、↓ 更不可能綠、＝ 差不多灰；台股慣例漲紅跌綠，和網站一致），
   後面黃底欄給人工填真實結果、灰底欄是到期後系統填的結果（simple_xlsx／write_simple）。另出 scenario_simple.csv（同欄位同內容，事件區在前、資產區在後，第一欄是類型；上傳 Google 的備援）。
   每次 update 之後重產（決定性、內容沒變不重寫、原子寫入）；它出錯只記警告，不影響帳本與其他輸出；build --public 複製到 docs/data/。
"""
import copy
import csv
import datetime as dt
import io
import json
import math
import os
import pathlib
import re
import shutil
import sys
import tempfile
import time
import traceback

import numpy as np

from . import ai_face as AIF
from . import chains as CH
from . import facecorr as FCR
from . import hmm as HMM
from . import config as C
from . import forecast as FC
from . import playbook as PB
from . import rangerisk as RR
from . import scenario as SC
from . import settings as ST
from . import shrink as SHR
from . import vol as VOL

ROOT = pathlib.Path(__file__).resolve().parent.parent
SDIR = ROOT / "data" / "scenario"
TPE = dt.timezone(dt.timedelta(hours=8))
VERSION = "sc1"
HORIZONS = (3, 6, 12)               # 資產推演的期間（月）
EV_HORIZONS = (6, 12)               # 事件推演的期限（月）
# 以下五個是判斷規則的程式預設；2026-10-17 起實際用的值從 settings/scenario.toml 的 [ledger]（與 [chain].lift_gap）讀（_rule），
# 每一列記建立時的設定版本（settings_version），到期對答案用那一版的規則與觸發定義（設定檔上線前建立的列＝程式預設）。
FLAT_K = 0.43                       # 持平帶＝±FLAT_K×σ_h（常態下 P(|z|≤0.43)≈1/3）
GAP = C.SCENARIO_LIFT_GAP           # 機率和平常差 ≥ 5 個百分點才算「比平常更可能／更不可能」
MIN_EPIS = 3                        # 相似時點、位階：至少 3 段才算有訊號（和 targets._verdict 相同）
FLAT_MISS_K = 2                     # FLAT_MISS：預測持平但 |實際| < 2 個持平帶
PROB_TH = 40.0                      # 機率制判斷：P漲 ≥ 40% → 漲、P跌 ≥ 40% → 跌（常態、帶＝0.43σ 時約 |m| > 0.18σ）
BRIER_UNIFORM = round(2 / 3, 4)     # 三類各 1/3 的多類 Brier：(1/3−1)²＋2×(1/3)²＝2/3
UP, FLAT, DOWN, NONE = "漲", "持平", "跌", "無訊號"
CLASSES = (UP, FLAT, DOWN)
PENDING, DONE = "未到期", "已結算"
OK_T, BAD_T, NA_T = "對", "錯", "不判"
FACES = (("macro", "總經面"), ("chain", "產業鏈面"), ("analog", "歷史類比面"), ("level", "位階面"))
G_MORE, G_LESS, G_NEAR, G_NONE = "比平常更可能", "比平常更不可能", "差距不到 5 點", "無資料"   # G_NEAR 是預設門檻 5 的寫法；實際寫入用 g_near()
WEEKLY_TABS = ["沙盤推演-資產", "沙盤推演-事件", "沙盤推演-統計", "沙盤推演-規則"]
CSV_FILES = ("scenario_assets.csv", "scenario_events.csv", "scenario_stats.csv", "scenario_rules.csv", "scenario_columns.csv")
SIMPLE_FILE = "scenario_simple.xlsx"                       # 簡表（給人工填真實結果）；公開版原樣複製到 docs/data/
SIMPLE_CSV = "scenario_simple.csv"                         # 同一份簡表攤平成一張表（事件與資產各一列）：上傳 Google 試算表用（純文字最不容易傳錯）
SIMPLE_TABS = ["事件推演", "資產推演", "流程圖", "說明"]
SIMPLE_MAX_BYTES = 17000                                    # 簡表 xlsx 的體積目標：base64 約 2.3 萬字元以內才能一次貼進 Google 上傳（3.1 萬以上必失敗）

# 診斷代碼（資產推演）：代碼 → 白話定義（{FM}、{G} 等是規則數字的位置，輸出時依設定版本填入，見 _rp／_tt）
ASSET_CODES = {
    "OK": "綜合判斷對",
    "FACE_SPLIT": "綜合判斷錯，但有面判對（投票方式或權重的問題）",
    "ALL_WRONG": "有訊號的面全部判錯（四面都沒看到；四面都沒有訊號時也算）",
    "CHAIN_BROKEN": "產業鏈面判錯，且它依賴的事件到期時沒有發生（傳導鏈在那一步斷了）",
    "FLAT_MISS": "預測持平但實際漲／跌且 |實際| < {FM} 個持平帶（幅度判斷偏保守）；或預測漲／跌但實際持平（幅度高估）",
    "MAG_ONLY": "綜合判斷對，但實際落在 80% 結果區間外（幅度錯）",
}
# 診斷代碼（事件推演）
EVENT_CODES = {
    "OK": "和提示一致（比平常更可能且發生，或比平常更不可能且沒發生）",
    "CHAIN_BROKEN": "比平常更可能但沒有發生，且前導事件到期時已不成立（傳導鏈在前一步斷了）",
    "TOO_EARLY_OR_WRONG": "比平常更可能但沒有發生，前導事件到期時仍成立（還沒傳導到，或推論錯了）",
    "MISSED": "比平常更不可能但發生了（漏看）",
    "NA": "差距不到 {G} 點或沒有機率資料：不判對錯，只計 Brier",
}

# ── 欄位（單一來源：CSV、xlsx、欄位說明都由這裡產生）。每欄＝(鍵, 標題, 格式 txt／f2／int, 誰填, 單位, 定義) ──
# 欄數一旦公開就固定（試算表靠欄位字母）：只能在最後面加欄，不能改順序。
_P = "%（對數報酬×100），2 位小數"
_PP = "%，2 位小數"
_PJ = "漲／持平／跌／無訊號"


def _pcols(k, nm, what):
    """一面的三個機率欄：假設實際報酬 ~ 常態(m＝{what}, s＝σ_h)。"""
    return [(f"pu_{k}", f"{nm} P漲%", "f2", "系統", _PP, f"P(實際 > +持平帶)，m＝{what}、s＝σ_h 的常態"),
            (f"pf_{k}", f"{nm} P持平%", "f2", "系統", _PP, "100 − P漲 − P跌"),
            (f"pd_{k}", f"{nm} P跌%", "f2", "系統", _PP, f"P(實際 < −持平帶)，m＝{what}、s＝σ_h 的常態")]


_JP = "P漲 ≥ {TH}% → 漲；P跌 ≥ {TH}% → 跌；否則持平（約 |預估| > {M}σ_h 才判漲／跌）"     # {TH}、{M}：見 _rp
ASSET_COLS = [
    ("id", "推演編號", "txt", "系統", "文字", "SC-<資料月份>-<序列代號>-H<期間>，唯一"),
    ("batch", "批次", "txt", "系統", "文字", "SC-<資料月份>；每個資料月份只建一批"),
    ("created", "建立日期", "txt", "系統", "YYYY-MM-DD", "系統寫入這一批的日期（台北時間）"),
    ("asof", "資料月份", "txt", "系統", "YYYY-MM", "沙盤推演的資料月份（亮燈訊號的最新資料月）"),
    ("start", "起算月份", "txt", "系統", "YYYY-MM", "報酬從這個月月底起算（建批時最後一個完整月）"),
    ("h", "期間（月）", "int", "系統", "整數", "3、6 或 12 個月"),
    ("due", "到期月份", "txt", "系統", "YYYY-MM", "起算月份＋期間；月均價序列（世界銀行、央行月均匯率）再多一個月，和模型目標同口徑"),
    ("name", "資產", "txt", "系統", "文字", "資產名稱"),
    ("sid", "序列代號", "txt", "系統", "文字", "本站月資料序列代號"),
    ("base", "平常%", "f2", "系統", _P, "這個資產歷史上所有 h 個月報酬的平均（沙盤推演的 base）"),
    ("sigma", "σ_h%", "f2", "系統", _P, "到起算月為止已經知道結果的所有 h 個月報酬（同模型目標）的樣本標準差"),
    ("sigma_n", "σ_h 樣本數", "int", "系統", "整數（月）", "算 σ_h 用了幾個 h 個月報酬（重疊樣本）"),
    ("band", "持平帶%（±）", "f2", "系統", _P, "{K}×σ_h（用 2 位小數的 σ_h 算）；實際報酬 > +帶＝漲、< −帶＝跌、其餘持平"),
    ("f_macro", "總經面 預估%", "f2", "系統", _P, "平常＋模型超額（校準後；沒有校準值用原始值）"),
    *_pcols("macro", "總經面", "總經面預估"),
    ("j_macro", "總經面 判斷", "txt", "系統", _PJ, _JP + "；模型沒有值＝無訊號"),
    ("n_macro", "總經面 依據", "txt", "系統", "文字", "校準後／未校準，以及模型超額與平常"),
    ("f_chain", "產業鏈面 機率減平常（百分點）", "f2", "系統", "百分點", "用到的事件：機率−平常"),
    ("j_chain", "產業鏈面 判斷", "txt", "系統", _PJ,
     "機率−平常 ≥ {G} → 事件方向（觸發條件 ≥ 為漲、≤ 為跌）；≤ −{G} → 持平；其餘或沒有對應事件 → 無訊號（沒有幅度，不給機率）"),
    ("chain_name", "產業鏈面 鏈", "txt", "系統", "文字", "用到的傳導鏈（白話）；跨鏈下一波寫「跨鏈下一波」"),
    ("chain_event", "產業鏈面 事件", "txt", "系統", "文字", "用到的事件（白話名稱）"),
    ("chain_trigger", "產業鏈面 觸發代碼", "txt", "系統", "文字", "事件的觸發代碼（scenario.py 的訊號 id）"),
    ("chain_prob", "產業鏈面 機率%", "f2", "系統", "%", "校準後（往平常收縮）的機率；3／6 個月用 6 個月內、12 個月用 12 個月內；下一波訊號是原始機率"),
    ("chain_base", "產業鏈面 平常%", "f2", "系統", "%", "不看訊號、隨便挑一個月，同一期限內發生的比例"),
    ("f_analog", "歷史類比面 預估%", "f2", "系統", _P, "相似時點之後 h 個月的中位報酬；沒有確切標的的資產用 平常＋相似時點中位超額"),
    *_pcols("analog", "歷史類比面", "歷史類比面預估"),
    ("j_analog", "歷史類比面 判斷", "txt", "系統", _PJ, _JP + "；相似時點少於 {N} 段＝無訊號"),
    ("n_analog", "歷史類比面 依據", "txt", "系統", "文字", "相似時點段數與月數，或改用 平常＋相似時點超額"),
    ("f_level", "位階面 預估%", "f2", "系統", _P, "目前 10 年位階那一組的歷史中位報酬（3 個月沿用 6 個月的表）"),
    *_pcols("level", "位階面", "位階面預估"),
    ("j_level", "位階面 判斷", "txt", "系統", _PJ, _JP + "；沒有位階資料或該組少於 {N} 段＝無訊號"),
    ("n_level", "位階面 依據", "txt", "系統", "文字", "目前位階、組別與該組段數"),
    ("comp", "綜合判斷", "txt", "系統", "漲／持平／跌", "有訊號的面投票，最多票的類別；平手或全部無訊號＝持平"),
    ("v_up", "漲票數", "int", "系統", "整數", "判漲的面數"),
    ("v_flat", "持平票數", "int", "系統", "整數", "判持平的面數"),
    ("v_down", "跌票數", "int", "系統", "整數", "判跌的面數"),
    ("agree", "一致度", "txt", "系統", "文字", "例「3／4 面同向」（勝出票數／有訊號的面數）；平手或全部無訊號照寫"),
    ("cp_up", "綜合機率 P漲%", "f2", "系統", _PP, "有機率的面（總經、歷史類比、位階中有訊號者）P漲的等權平均"),
    ("cp_flat", "綜合機率 P持平%", "f2", "系統", _PP, "同上，P持平的等權平均"),
    ("cp_down", "綜合機率 P跌%", "f2", "系統", _PP, "同上，P跌的等權平均"),
    ("cp_n", "綜合機率面數", "int", "系統", "整數", "綜合機率平均了幾個面（0＝三面都無訊號，機率欄空白）"),
    ("cp_j", "綜合機率判斷", "txt", "系統", _PJ, "綜合機率套同一個 {TH}% 規則；三面都無訊號＝無訊號"),
    ("pred", "預測報酬%", "f2", "系統", _P, "平常＋集成超額（校準後；沒有校準值用原始值）"),
    ("pred_src", "預測報酬依據", "txt", "系統", "文字", "校準後集成／未校準集成"),
    *_pcols("mag", "幅度推演", "預測報酬"),
    ("mag", "幅度推演分類", "txt", "系統", "漲／持平／跌", "預測報酬的三個機率套 {TH}% 規則"),
    ("lo", "80% 結果區間下緣%", "f2", "系統", _P,
     "預測報酬 ＋（歷史 h 個月報酬的第 10 百分位 − 歷史平均）；歷史和 σ_h 同一份樣本（t ≤ 起算月−h−lag）"),
    ("hi", "80% 結果區間上緣%", "f2", "系統", _P, "預測報酬 ＋（第 90 百分位 − 歷史平均）"),
    ("mlo", "模型平均值區間下緣%", "f2", "系統", _P, "平常＋模型超額自助法第 10 百分位：模型平均值的不確定，不是結果區間，不用來對答案"),
    ("mhi", "模型平均值區間上緣%", "f2", "系統", _P, "平常＋模型超額自助法第 90 百分位（同上，只供參考）"),
    ("reason", "判斷原因", "txt", "系統", "文字", "白話一到三句：四面、投票、綜合機率、幅度"),
    # ── 以下是到期才由系統填的結果欄 ──
    ("status", "狀態", "txt", "系統（到期）", "未到期／已結算", "到期月份的資料可用時結算"),
    ("settled_on", "結算日期", "txt", "系統（到期）", "YYYY-MM-DD", "系統寫入結果的那天"),
    ("actual", "實際報酬%", "f2", "系統（到期）", _P, "和模型目標同一個定義與序列（chains.forward）"),
    ("actual_cls", "實際分類", "txt", "系統（到期）", "漲／持平／跌", "實際報酬套同一列的持平帶"),
    ("comp_ok", "綜合判斷對錯", "txt", "系統（到期）", "對／錯", "綜合判斷（投票）＝實際分類 → 對"),
    ("cp_ok", "綜合機率判斷對錯", "txt", "系統（到期）", "對／錯／不判", "綜合機率判斷＝實際分類 → 對；無訊號 → 不判"),
    ("cp_brier", "綜合機率 Brier", "f2", "系統（到期）", "0～2，4 位小數以內",
     "多類 Brier＝Σ(機率÷100 − 實際 0／1)²（三類加總）；「三類各 1/3」的基準恆為 0.6667"),
    ("mag_ok", "幅度推演對錯", "txt", "系統（到期）", "對／錯", "幅度推演分類＝實際分類 → 對"),
    ("mag_err", "幅度誤差（百分點）", "f2", "系統（到期）", "百分點", "實際報酬 − 預測報酬"),
    ("in_band", "落在 80% 結果區間", "txt", "系統（到期）", "是／否", "結果區間下緣 ≤ 實際報酬 ≤ 上緣（理想約 80%）"),
    ("ok_macro", "總經面對錯", "txt", "系統（到期）", "對／錯／不判", "判斷＝實際分類 → 對；無訊號 → 不判"),
    ("ok_chain", "產業鏈面對錯", "txt", "系統（到期）", "對／錯／不判", "同上"),
    ("ok_analog", "歷史類比面對錯", "txt", "系統（到期）", "對／錯／不判", "同上"),
    ("ok_level", "位階面對錯", "txt", "系統（到期）", "對／錯／不判", "同上"),
    ("chain_hit", "產業鏈事件是否發生", "txt", "系統（到期）", "是／否／空白",
     "產業鏈面有訊號時：它依賴的事件在起算月之後到 起算月＋期間 內有沒有成立（scenario.py 的觸發判斷）"),
    ("codes", "問題代碼", "txt", "系統（到期）", "代碼，以 | 分隔", "OK、FACE_SPLIT、ALL_WRONG、CHAIN_BROKEN、FLAT_MISS、MAG_ONLY（定義見規則表）"),
    ("diag", "問題出在哪", "txt", "系統（到期）", "文字，以；分隔", "每個成立的代碼一句白話"),
    # ── 2026-10-17 起加在最後面（欄數已公開，只能往後加）：建立時的設定版本，寫入後不改 ──
    ("settings_version", "設定版本", "txt", "系統", "文字",
     "建這一批時生效的設定版本（S-＋設定內容雜湊前 8 碼；data/settings/history/<版本>.json 有完整內容）；空白＝設定檔上線前建立，規則＝程式預設"),
    # ── 2026-10-17 起再加在最後面：AI 判讀面（第五面，gfd/ai_face.py）。關閉時（預設）這幾欄留空、AI 狀態寫「關閉」；建批前的列全部空白 ──
    ("pu_ai", "AI面 P漲%", "f2", "系統", _PP, "AI 判讀面給的 P漲（三個機率和不是 100 時等比例調整成 100，2 位小數）；AI 看不到其他四面的結果"),
    ("pf_ai", "AI面 P持平%", "f2", "系統", _PP, "100 − P漲 − P跌（同上）"),
    ("pd_ai", "AI面 P跌%", "f2", "系統", _PP, "AI 判讀面給的 P跌（同上）"),
    ("j_ai", "AI面 判斷", "txt", "系統", _PJ, _JP.split("（")[0] + "（同一個規則）；AI 不可用或沒有回答這一格＝無訊號；關閉＝空白"),
    ("ai_reason", "AI面 原因", "txt", "系統", "文字", "AI 給的一句原因（原文，最多 200 字）"),
    ("ai_vote", "AI面 是否參與投票", "txt", "系統", "是／否",
     "是＝這一列的綜合判斷、票數、一致度與綜合機率都含 AI 判讀面（有訊號時；[ai_face].include_in_vote）；否＝只記錄、照樣到期對答案"),
    ("ai_model", "AI 模型", "txt", "系統", "文字", "建批時呼叫的模型（[ai_face].model）"),
    ("ai_status", "AI 狀態", "txt", "系統", "文字",
     "成功／成功（這一格沒有回答）／不可用：原因（未登入、逾時、結束碼、不是 JSON、回報錯誤、缺 structured_output…）／關閉；呼叫紀錄在 data/ai_face/<批次>.json"),
    ("ok_ai", "AI面 對錯", "txt", "系統（到期）", "對／錯／不判", "AI 面判斷＝實際分類 → 對；無訊號 → 不判；關閉 → 空白"),
    ("ai_brier", "AI面 Brier", "f2", "系統（到期）", "0～2，4 位小數以內", "AI 面三個機率的多類 Brier＝Σ(機率÷100 − 實際 0／1)²；基準「三類各 1/3」恆為 0.6667"),
    # ── 2026-11-10 起再加在最後面：方法升級第一期（持平帶中心、GARCH 波動、RPS 與氣候基準、影子結果）。這一天以前建立的列預測欄空白 ──
    ("band_c", "持平帶中心%", "f2", "系統", _P, "持平帶的中心（[ledger].band_center）：zero＝0（現行）；normal＝歷史 h 個月報酬的中位數。實際 > 中心＋帶＝漲、< 中心−帶＝跌"),
    ("vol_model", "波動模型", "txt", "系統", "hist／garch", "σ_h 用哪一種（[vol].model）：hist＝歷史 σ_h；garch＝歷史 σ_h × GARCH(1,1) 的波動倍數（估計失敗時退回 hist，這一欄寫 hist）"),
    ("sh_med", "影子：歷史中位報酬%", "f2", "系統", _P, "和 σ_h 同一份樣本的中位數（band_center＝normal 時的中心）；不論開關都記，到期算影子成績"),
    ("sh_sig_hist", "影子：歷史 σ_h%", "f2", "系統", _P, "歷史 σ_h（vol＝hist 時用的值）"),
    ("sh_sig_garch", "影子：GARCH σ_h%", "f2", "系統", _P, "歷史 σ_h × GARCH 倍數（√(未來 h 個月的預測變異 ÷ 長期平均變異)）；估計失敗空白"),
    ("sh_garch", "影子：GARCH 估計", "txt", "系統", "文字", "用日線或月報酬、樣本數、α、β、倍數；失敗寫原因"),
    ("rps", "綜合機率 RPS", "f2", "系統（到期）", "0～1，4 位小數以內",
     "有序三類（跌＜持平＜漲）的 RPS＝[(F跌−O跌)²＋(F跌＋F持平−O跌−O持平)²]÷2，F＝綜合機率÷100、O＝實際 0／1；越低越好"),
    ("rps_clim", "氣候基準 RPS", "f2", "系統（到期）", "0～1，4 位小數以內",
     "氣候基準＝起算月以前已知結果的所有 h 個月報酬（和 σ_h 同一份樣本），用這一列的持平帶分成三類的頻率；同一個 RPS 公式"),
    ("sh_rps_zh", "影子 RPS：中心 0／歷史 σ", "f2", "系統（到期）", "0～1", "四組方法各自重算綜合機率（同一份各面預估、同一個公式）的 RPS；zh＝現行方法"),
    ("sh_rps_nh", "影子 RPS：中位數中心／歷史 σ", "f2", "系統（到期）", "0～1", "同上；band_center＝normal"),
    ("sh_rps_zg", "影子 RPS：中心 0／GARCH σ", "f2", "系統（到期）", "0～1", "同上；vol＝garch（GARCH 失敗的列用歷史 σ）"),
    ("sh_rps_ng", "影子 RPS：中位數中心／GARCH σ", "f2", "系統（到期）", "0～1", "同上；兩者都開"),
    ("sh_rpsc_zh", "影子氣候 RPS：中心 0／歷史 σ", "f2", "系統（到期）", "0～1", "同一組方法的持平帶下的氣候基準 RPS（RPSS＝1 − RPS ÷ 氣候 RPS）"),
    ("sh_rpsc_nh", "影子氣候 RPS：中位數中心／歷史 σ", "f2", "系統（到期）", "0～1", "同上"),
    ("sh_rpsc_zg", "影子氣候 RPS：中心 0／GARCH σ", "f2", "系統（到期）", "0～1", "同上"),
    ("sh_rpsc_ng", "影子氣候 RPS：中位數中心／GARCH σ", "f2", "系統（到期）", "0～1", "同上"),
    ("sh_in80_h", "影子：落在 80% 區間（歷史 σ）", "txt", "系統（到期）", "是／否", "預測報酬＋歷史第 10／90 百分位離差"),
    ("sh_in80_g", "影子：落在 80% 區間（GARCH）", "txt", "系統（到期）", "是／否", "預測報酬＋歷史離差 × GARCH 倍數"),
    # ── 2026-11-10 起再加在最後面：方法升級第二期（狀態面 HMM、獨立資訊投票權重）。不論開關都記（影子）；這一天以前建立的列空白 ──
    ("f_hmm", "狀態面 預估%", "f2", "系統", _P, "依現在的市場狀態機率（HMM 濾波機率）加權，各狀態下歷史 h 個月報酬的平均"),
    ("pu_hmm", "狀態面 P漲%", "f2", "系統", _PP, "Σ 狀態機率 × 該狀態下歷史 h 個月報酬 > 中心＋持平帶 的比例（歷史起算月依當時的濾波機率加權）"),
    ("pf_hmm", "狀態面 P持平%", "f2", "系統", _PP, "100 − P漲 − P跌"),
    ("pd_hmm", "狀態面 P跌%", "f2", "系統", _PP, "同 P漲，< 中心−持平帶 的比例"),
    ("j_hmm", "狀態面 判斷", "txt", "系統", _PJ, _JP.split("（")[0] + "（同一個規則）；HMM 沒有估計或某個狀態的歷史樣本 < 12 個月＝無訊號"),
    ("n_hmm", "狀態面 依據", "txt", "系統", "文字", "現在動盪狀態的機率、各狀態的歷史樣本（濾波機率加總）"),
    ("hmm_on", "狀態面 角色", "txt", "系統", "關閉／只記錄／投票",
     "[hmm].enabled、include_in_vote：關閉＝只當影子記錄（不寫進原因、不投票）；只記錄＝寫進原因與統計；投票＝參加投票與綜合機率"),
    ("vote_w", "投票權重", "txt", "系統", "文字", "等權（[vote].weighting＝equal，現行）；pca＝依面與面的相關給的獨立資訊權重（只用起算月以前的各面訊號）"),
    ("sh_w_pca", "影子：獨立資訊權重", "txt", "系統", "文字", "不論開關都記：各面權重（平均 1）與有效獨立意見數；歷史不足時寫原因"),
    ("sh_neff", "影子：有效獨立意見數", "f2", "系統", "個", "n² ÷ (1ᵀR1)：投票的 n 面彼此相關，平均起來約等於幾個獨立意見"),
    ("sh_cpu_pca", "影子：加權綜合 P漲%", "f2", "系統", _PP, "有機率的面依獨立資訊權重加權平均（權重在有訊號的面之間正規化）"),
    ("sh_cpf_pca", "影子：加權綜合 P持平%", "f2", "系統", _PP, "同上"),
    ("sh_cpd_pca", "影子：加權綜合 P跌%", "f2", "系統", _PP, "同上"),
    ("ok_hmm", "狀態面對錯", "txt", "系統（到期）", "對／錯／不判", "判斷＝實際分類 → 對；無訊號 → 不判"),
    ("sh_rps_hmm", "影子 RPS：狀態面", "f2", "系統（到期）", "0～1", "狀態面自己的三類機率的 RPS（和氣候 RPS 比＝它有沒有資訊）"),
    ("sh_rps_hmmv", "影子 RPS：綜合含狀態面", "f2", "系統（到期）", "0～1", "狀態面也參加綜合機率（等權）時的 RPS"),
    ("sh_rps_pca", "影子 RPS：獨立資訊加權", "f2", "系統（到期）", "0～1", "加權綜合機率的 RPS"),
    # ── 2026-11-10 起再加在最後面：方法升級第四期（綜合機率往氣候基準收縮，gfd/shrink.py）。不論開關都記（影子）；這一天以前建立的列空白 ──
    ("shr_mode", "收縮開關", "txt", "系統", "off／adaptive",
     "[shrink].mode：off＝綜合機率照舊（收縮只當影子）；adaptive＝綜合機率、綜合機率判斷改用收縮後（下面的影子欄就是正式值）"),
    ("sh_w_shr", "影子：收縮權重 w", "f2", "系統", "0～1",
     "cp'＝(1−w)×收縮前綜合機率＋w×氣候機率；w＝起算月以前已到期的歷史列在 0、0.05、…、1 裡平均 RPS 最小的（併列取大）；已到期起算月 < 36 個 → 0.5"),
    ("sh_wn_shr", "影子：w 的依據", "txt", "系統", "文字", "用了幾個已到期起算月與幾列；不足或缺歷史檔時寫原因"),
    ("sh_clu", "影子：氣候 P漲%", "f2", "系統", _PP, "起算月以前已知結果的 h 個月報酬（和 σ_h 同一份樣本），用這一列的持平帶分類的頻率（時點資料）"),
    ("sh_clf", "影子：氣候 P持平%", "f2", "系統", _PP, "同上"),
    ("sh_cld", "影子：氣候 P跌%", "f2", "系統", _PP, "同上"),
    ("sh_cpu0", "影子：收縮前綜合 P漲%", "f2", "系統", _PP, "收縮前的綜合機率（off 時＝綜合機率 P漲）"),
    ("sh_cpf0", "影子：收縮前綜合 P持平%", "f2", "系統", _PP, "同上"),
    ("sh_cpd0", "影子：收縮前綜合 P跌%", "f2", "系統", _PP, "同上"),
    ("sh_cpu_shr", "影子：收縮後綜合 P漲%", "f2", "系統", _PP, "(1−w)×收縮前＋w×氣候，2 位小數；P持平＝100−P漲−P跌"),
    ("sh_cpf_shr", "影子：收縮後綜合 P持平%", "f2", "系統", _PP, "同上"),
    ("sh_cpd_shr", "影子：收縮後綜合 P跌%", "f2", "系統", _PP, "同上"),
    ("sh_j_shr", "影子：收縮後判斷", "txt", "系統", _PJ, _JP.split("（")[0] + "（同一個規則，套在收縮後的機率）"),
    ("sh_rps_shr", "影子 RPS：收縮後", "f2", "系統（到期）", "0～1", "收縮後綜合機率的 RPS（和「綜合機率 RPS」「氣候基準 RPS」比）"),
    # ── 2026-11-10 起再加在最後面：方法升級第五期（可能範圍＋風險高低，gfd/rangerisk.py）。不論開關都記五個區間方法（影子）；這一天以前建立的列空白 ──
    ("rng_method", "範圍方法", "txt", "系統", "off／A～E",
     "[range].method：off＝現行（範圍欄＝A）；A 現行、B 無條件歷史區間、C GARCH、D EWMA、E 依過去實際落點校準（定義見 README「方法升級第五期」）"),
    ("rlo80", "可能範圍 80% 下緣%", "f2", "系統", _P, "採用的範圍方法的第 10 百分位（off 時＝A）"),
    ("rhi80", "可能範圍 80% 上緣%", "f2", "系統", _P, "採用的範圍方法的第 90 百分位"),
    ("rlo50", "可能範圍 50% 下緣%", "f2", "系統", _P, "採用的範圍方法的第 25 百分位"),
    ("rhi50", "可能範圍 50% 上緣%", "f2", "系統", _P, "採用的範圍方法的第 75 百分位"),
    ("risk_ratio", "風險比", "f2", "系統", "倍（CSV 2 位小數，帳本 3 位）",
     "EWMA 波動倍數＝√(EWMA 變異 ÷ 長期變異)：日報酬 λ 0.94（最近 2520 個，至少 750）、沒有日線用月報酬 λ 0.9（至少 120）；只用起算月月底以前；不夠＝空白"),
    ("risk_lvl", "風險分級", "txt", "系統", "高／正常／低", "風險比 ≥ 1.25 高、≤ 0.8 低、其餘正常（門檻事前定死）；不論 [range].risk_levels 都記"),
    *[(f"sh_q{q}_{m.lower()}", f"影子：{m} 第 {q} 百分位%", "f2", "系統", _P,
       {"A": "A 現行：預測報酬＋（歷史 h 個月報酬的分位數 − 歷史平均）；[vol].model＝garch 時離差乘 GARCH 倍數",
        "B": "B 無條件歷史區間：歷史 h 個月報酬（和 σ_h 同一份樣本）的分位數",
        "C": "C GARCH：預測報酬＋歷史離差 × GARCH 倍數（估計失敗＝歷史離差）",
        "D": "D EWMA：預測報酬＋歷史離差 × 風險比（風險比空白＝歷史離差）",
        "E": "E 校準：預測報酬＋過去標準化殘差的分位數 × 歷史 σ_h（只用到期月 ≤ 起算月的已結算列；不足 36 個起算月＝歷史離差）"}[m] if q == 10 else "同上")
      for m in ("A", "B", "C", "D", "E") for q in (10, 25, 75, 90)],
    ("sh_ewma", "影子：EWMA 估計", "txt", "系統", "文字", "日報酬或月報酬、樣本數、λ、倍數；不夠時寫原因"),
    ("sh_conf", "影子：校準（E）依據", "txt", "系統", "文字", "用了幾個已到期起算月與幾列、z 的 10／90 分位；不足時寫原因"),
    ("p_crash", "大跌機率%", "f2", "系統", _PP, "實際報酬 < B 的第 10 百分位的機率：歷史 h 個月報酬依風險比放大／縮小離差後低於該門檻的比例（風險比 1 時約 10%）"),
    ("r_in80", "落在可能範圍（80%）", "txt", "系統（到期）", "是／否", "80% 下緣 ≤ 實際報酬 ≤ 上緣（理想約 80%）"),
    ("r_in50", "落在可能範圍（50%）", "txt", "系統（到期）", "是／否", "50% 下緣 ≤ 實際報酬 ≤ 上緣（理想約 50%）"),
    ("r_is80", "區間分數（80%）", "f2", "系統（到期）", "百分點", "Winkler 區間分數＝寬度＋10×超出的距離（α＝0.2）；越小越好"),
    ("r_pin", "分位數損失", "f2", "系統（到期）", "百分點", "10／25／75／90 分位的 pinball loss 平均；越小越好"),
    ("crash", "大跌事件", "txt", "系統（到期）", "是／否", "實際報酬 < B 的第 10 百分位"),
    ("crash_brier", "大跌 Brier", "f2", "系統（到期）", "0～1，4 位小數以內", "(大跌機率÷100 − 實際 0／1)²；氣候基準＝固定 10%"),
]
EVENT_COLS = [
    ("id", "推演編號", "txt", "系統", "文字", "SC-<資料月份>-E-<觸發代碼>-H<期限>，唯一"),
    ("batch", "批次", "txt", "系統", "文字", "SC-<資料月份>"),
    ("created", "建立日期", "txt", "系統", "YYYY-MM-DD", "系統寫入這一批的日期"),
    ("asof", "資料月份", "txt", "系統", "YYYY-MM", "沙盤推演的資料月份"),
    ("start", "起算月份", "txt", "系統", "YYYY-MM", "從這個月之後開始看事件有沒有發生"),
    ("H", "期限（月）", "int", "系統", "整數", "6 或 12 個月"),
    ("due", "到期月份", "txt", "系統", "YYYY-MM", "起算月份＋期限"),
    ("group", "分組", "txt", "系統", "文字", "比平常更可能（差距 ≥ {G}）／比平常更不可能（≤ −{G}）／差距不到 {G} 點／無資料；全部記錄"),
    ("plain", "事件", "txt", "系統", "文字", "白話名稱（和網頁「可能會發生什麼」相同）"),
    ("label", "事件（門檻原文）", "txt", "系統", "文字", "傳導鏈節點的原文"),
    ("trigger", "觸發代碼", "txt", "系統", "文字", "scenario.py 的訊號 id"),
    ("sid", "序列代號", "txt", "系統", "文字", "觸發條件用的序列"),
    ("cond", "觸發條件", "txt", "系統", "文字", "變換 比較 門檻，例 chg3 <= -3.0（chgN＝N 個月變動：價格 % 對數、殖利率 bp；level＝水準）"),
    ("chain", "鏈", "txt", "系統", "文字", "所在的傳導鏈（白話）；同一事件在多條鏈只留和平常差最多的那條"),
    ("after", "前導事件", "txt", "系統", "文字", "上游已成立的那一層（白話）"),
    ("prob", "機率%", "f2", "系統", "%", "校準後（往平常收縮）的機率；沒有校準值用原始值"),
    ("prob_src", "機率依據", "txt", "系統", "文字", "校準後／原始"),
    ("prob_raw", "原始機率%", "f2", "系統", "%", "上游亮、這層沒亮的歷史月份，期限內真的發生的比例"),
    ("base", "平常%", "f2", "系統", "%", "不看訊號、隨便挑一個月，期限內發生的比例"),
    ("gap", "差距（百分點）", "f2", "系統", "百分點", "機率 − 平常"),
    ("n_episodes", "段數", "int", "系統", "整數", "上游亮、這層沒亮的歷史段數（6 個月的樣本；12 個月期限的列留白，資料沒有提供）"),
    ("n_months", "月數", "int", "系統", "整數", "同上的月數"),
    ("wait", "中位等待月", "f2", "系統", "月", "真的發生時通常在第幾個月"),
    ("status", "狀態", "txt", "系統（到期）", "未到期／已結算", "到期月份的資料可用時結算"),
    ("settled_on", "結算日期", "txt", "系統（到期）", "YYYY-MM-DD", "系統寫入結果的那天"),
    ("happened", "是否發生", "txt", "系統（到期）", "是／否", "起算月之後到到期月份內，觸發條件至少一個月成立（scenario.py 的 _masks）"),
    ("hit_month", "發生月份", "txt", "系統（到期）", "YYYY-MM", "第一個成立的月份"),
    ("brier", "Brier", "f2", "系統（到期）", "0～1，4 位小數以內", "(機率÷100 − 實際 0／1)²"),
    ("brier_base", "平常 Brier", "f2", "系統（到期）", "0～1", "(平常÷100 − 實際 0／1)²"),
    ("up_alive", "前導事件到期時仍成立", "txt", "系統（到期）", "是／否",
     "到期月份往前 3 個月內（含到期月）前導條件至少一個月成立（和傳導鏈的分段規則相同：熄超過 3 個月才算這一段結束）"),
    ("codes", "問題代碼", "txt", "系統（到期）", "代碼", "OK、CHAIN_BROKEN、TOO_EARLY_OR_WRONG、MISSED、NA（定義見規則表）"),
    ("diag", "問題出在哪", "txt", "系統（到期）", "文字", "白話一句"),
    ("settings_version", "設定版本", "txt", "系統", "文字",
     "建這一批時生效的設定版本（同資產推演）；空白＝設定檔上線前建立，規則＝程式預設"),
    ("ai_prob", "AI 機率%", "f2", "系統", "%", "AI 判讀面給這個事件在期限內發生的機率（選填，AI 沒給就空白）；只記錄，不參與分組與對答案"),
    ("ai_reason", "AI 原因", "txt", "系統", "文字", "AI 給的一句原因（選填）"),
]
CONF_HEAD = [f"預測{a}→實際{b}" for a in CLASSES for b in CLASSES]
BASE_STATS_COLS = (["區塊", "期間", "對象", "判定數／次數", "命中數", "命中率%", "三類隨機基準%", "最常見類別基準%", "命中率減最常見類別（百分點）"]
                   + CONF_HEAD + ["平均幅度誤差（百分點）", "平均絕對誤差（百分點）", "落在 80% 結果區間比例%", "多類 Brier（平均）",
                                  "三類各 1/3 基準 Brier", "事件發生率%", "平均機率%",
                                  "平均 Brier", "平常 Brier", "技巧分數（1−Brier÷平常 Brier）", "已建立列數", "已結算列數", "提醒"])
# 2026-10-17 起最後面加「設定版本」：「全部」＝所有列合計（原本那一份，列的位置不變），之後每個設定版本各一份（只算那個版本建立的列）
STATS_ALL = "全部"
LEGACY_VERSION = "設定檔上線前"
LATE_COLS = ("settings_version",)                   # 後來才加在最後面的欄：欄位說明（scenario_columns.csv）也放在最後面，舊列的位置不動
AI_A_PRED = ("pu_ai", "pf_ai", "pd_ai", "j_ai", "ai_reason", "ai_vote", "ai_model", "ai_status")   # AI 判讀面：建批時寫入的預測欄（之後不改）
AI_A_RES = ("ok_ai", "ai_brier")                     # AI 判讀面：到期才填的結果欄
AI_E_PRED = ("ai_prob", "ai_reason")                 # 事件列的 AI 欄（建批時寫入）
AI_COL_KEYS = {"資產": set(AI_A_PRED + AI_A_RES), "事件": set(AI_E_PRED)}   # 欄位說明放在設定版本那幾列之後
# 方法升級第一期（2026-11-10）：建批時寫入的預測欄（影子的原料）與到期才填的結果欄；欄位說明放在最後面（AI 那幾列之後）
METHOD_A_PRED = ("band_c", "vol_model", "sh_med", "sh_sig_hist", "sh_sig_garch", "sh_garch")
SH_VARIANTS = (("zh", "zero", "hist"), ("nh", "normal", "hist"), ("zg", "zero", "garch"), ("ng", "normal", "garch"))
METHOD_A_RES = (("rps", "rps_clim") + tuple(f"sh_rps_{k}" for k, _c, _v in SH_VARIANTS) + tuple(f"sh_rpsc_{k}" for k, _c, _v in SH_VARIANTS)
                + ("sh_in80_h", "sh_in80_g"))
METHOD2_A_PRED = ("f_hmm", "pu_hmm", "pf_hmm", "pd_hmm", "j_hmm", "n_hmm", "hmm_on", "vote_w", "sh_w_pca", "sh_neff", "sh_cpu_pca", "sh_cpf_pca", "sh_cpd_pca")
METHOD2_A_RES = ("ok_hmm", "sh_rps_hmm", "sh_rps_hmmv", "sh_rps_pca")
METHOD3_A_PRED = ("shr_mode", "sh_w_shr", "sh_wn_shr", "sh_clu", "sh_clf", "sh_cld", "sh_cpu0", "sh_cpf0", "sh_cpd0",
                  "sh_cpu_shr", "sh_cpf_shr", "sh_cpd_shr", "sh_j_shr")
METHOD3_A_RES = ("sh_rps_shr",)
METHOD5_A_PRED = (("rng_method", "rlo80", "rhi80", "rlo50", "rhi50", "risk_ratio", "risk_lvl")
                  + tuple(f"sh_q{q}_{m}" for m in "abcde" for q in RR.QS) + ("sh_ewma", "sh_conf", "p_crash"))
METHOD5_A_RES = ("r_in80", "r_in50", "r_is80", "r_pin", "crash", "crash_brier")
HMM_FACE = ("hmm", "狀態面")
HMM_OFF, HMM_REC, HMM_VOTE = "關閉", "只記錄", "投票"
W_EQUAL = "等權"
METHOD_COL_KEYS = set(METHOD_A_PRED + METHOD_A_RES + METHOD2_A_PRED + METHOD2_A_RES + METHOD3_A_PRED + METHOD3_A_RES + METHOD5_A_PRED + METHOD5_A_RES)
METHOD_STATS_COLS = ["RPS（平均）", "氣候基準 RPS（平均）", "RPSS（對氣候基準）", "有效樣本數（判定數÷期間月數）"]
STATS_COLS = BASE_STATS_COLS + ["設定版本"] + METHOD_STATS_COLS     # 2026-11-10 起最後面再加 RPS 四欄
AI_FACE = ("ai", AIF.FACE_NAME)                      # 第五面：開啟時參加診斷（FACE_SPLIT／ALL_WRONG 的「哪一面對」）、統計另加一列
STAT_OBJS = (("comp", "綜合判斷（投票）"), ("cprob", "綜合機率判斷"), ("macro", "總經面"), ("chain", "產業鏈面"), ("analog", "歷史類比面"), ("level", "位階面"), ("mag", "幅度推演"))
A_PRED = [c[0] for c in ASSET_COLS[:ASSET_COLS.index(next(c for c in ASSET_COLS if c[0] == "status"))]] + list(LATE_COLS) + list(AI_A_PRED) + list(METHOD_A_PRED) + list(METHOD2_A_PRED) + list(METHOD3_A_PRED) + list(METHOD5_A_PRED)   # 設定版本、AI 欄、方法欄是建立時寫入的預測欄
A_RES = [c[0] for c in ASSET_COLS if c[0] not in A_PRED]
E_PRED = [c[0] for c in EVENT_COLS[:EVENT_COLS.index(next(c for c in EVENT_COLS if c[0] == "status"))]] + list(LATE_COLS) + list(AI_E_PRED)
E_RES = [c[0] for c in EVENT_COLS if c[0] not in E_PRED]
A_EXTRA = ("lag", "chain_dir", "chain_window")      # 帳本裡有、CSV 沒有的預測欄（同樣寫入後不改）
E_EXTRA = ("lag", "after_trigger", "dir", "flow")
FILL_ONCE = ("flow",)                               # 事後才補的預測欄（事件的整條傳導鏈流程，2026-10-13 起）：舊列是空的才能補一次，有值就不能改
WAVE_CHAIN = "跨鏈下一波"


# ───────────────────────── 小工具 ─────────────────────────

def _r2(x):
    if x is None:
        return None
    x = float(x)
    if not np.isfinite(x):
        return None
    r = round(x, 2)
    return r + 0.0 if r == 0 else r


def _madd(m, k):
    """YYYY-MM 加 k 個月。"""
    t = int(m[:4]) * 12 + int(m[5:7]) - 1 + k
    return f"{t // 12:04d}-{t % 12 + 1:02d}"


def _sg(v, nd=2):
    return "—" if v is None else f"{v:+.{nd}f}"


def _rule(k, st=None):
    """判斷規則的值（settings/scenario.toml 的 [ledger]；"gap"＝[chain].lift_gap）。st＝某一版的設定（到期對答案用建立時那版），預設＝目前生效的。"""
    st = st or ST.cur()
    return st.chain["lift_gap"] if k == "gap" else st.ledger[k]


def _nt(x):
    """規則數字的寫法：整數值不帶小數點（40.0 → 40），其餘照原樣（0.43）。"""
    x = float(x)
    return str(int(x)) if x.is_integer() else f"{x:g}"


def _mthr(k, th):
    """機率門檻換算成預估值門檻（σ_h 的倍數）：1 − Φ(k − m) ＝ th%，m ＝ k − Φ⁻¹(1 − th%)（二分法求反函數）。"""
    q, lo, hi = 1 - th / 100, -10.0, 10.0
    for _ in range(100):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if _phi(mid) < q else (lo, mid)
    return k - (lo + hi) / 2


def _rp(st=None):
    """規則文字裡的數字（欄位說明、規則表、診斷代碼、簡表說明）：依設定版本填入；程式預設時＝0.43、40、0.18、5、3、2、0.25。"""
    st = st or ST.cur()
    k, th = st.ledger["flat_k"], st.ledger["prob_th"]
    return dict(K=_nt(k), TH=_nt(th), M=f"{_mthr(k, th):.2f}", G=_nt(st.chain["lift_gap"]), N=_nt(st.ledger["min_episodes"]),
                FM=_nt(st.ledger["flat_miss_k"]), SIM=_nt(st.model["sim_thr"]), NT=str(len(st.triggers)))


def _tt(text, P=None):
    """填入規則數字（只有含 {K}、{TH} 這類位置的文字才會變）。"""
    return text.format(**(P or _rp())) if "{" in text else text


def asset_codes(st=None):
    P = _rp(st)
    return {k: _tt(v, P) for k, v in ASSET_CODES.items()}


def event_codes(st=None):
    P = _rp(st)
    return {k: _tt(v, P) for k, v in EVENT_CODES.items()}


def g_near(st=None):
    """事件推演「差距不到門檻」那一組的寫法（門檻＝[chain].lift_gap；預設 5 → 「差距不到 5 點」，和舊列相同）。"""
    return f"差距不到 {_nt(_rule('gap', st))} 點"


def _is_near(group):
    return isinstance(group, str) and group.startswith("差距不到 ") and group.endswith(" 點")


def cls(r, band, c=0.0):
    """漲／持平／跌：r > 中心＋帶 → 漲；r < 中心−帶 → 跌；其餘持平（等於邊界算持平）。r 或帶缺 → 無訊號。c＝持平帶中心（預設 0＝現行）。"""
    if r is None or band is None:
        return NONE
    return UP if r > c + band else DOWN if r < c - band else FLAT


def plain(tid, label):
    """觸發代碼的白話名稱（settings/knowledge/triggers.toml 的 plain；程式預設＝config.SCENARIO_PLAIN）。"""
    return (ST.cur().plain.get(tid) or [label])[0] if tid else label


def chain_plain(cid, name):
    """傳導鏈的白話名稱（settings/knowledge/chains.toml 的 plain；程式預設＝config.SCENARIO_CHAIN_PLAIN）。"""
    return ST.cur().chain_plain.get(cid, name)


def trig_dir(t):
    """觸發條件的方向（從定義讀，不從中文字猜）：chgN 且比較是 >= → 漲；<= → 跌；水準（level）不是報酬方向 → None。"""
    if not t or not str(t.get("op", "")).startswith("chg"):
        return None
    return UP if t["cmp"] == ">=" else DOWN if t["cmp"] == "<=" else None


def tb_summary(n=6):
    """例外的 traceback 摘要（最後幾行），給警告用。"""
    lines = [x for x in traceback.format_exc().strip().splitlines() if x.strip()]
    return " ⏎ ".join(lines[-n:])


# ───────────────────────── 持平帶與四面 ─────────────────────────

def hist_h(g, sid, kind, h, T):
    """第 T 個月月底已經知道結果的所有 h 個月報酬（chains.forward，和模型目標同一個定義與序列）。
    只用 t ≤ T − h − lag（月均價序列 lag＝1），所以就算 g 有更晚的資料也不偷看。"""
    f = CH.forward(g, sid, h, kind)
    last = T - h - CH.lag_of(sid)
    if last < 0:
        return np.array([])
    v = f[:last + 1]
    return v[np.isfinite(v)]


def sigma_h(g, sid, kind, h, T):
    """σ_h：hist_h 的樣本標準差（至少 24 個樣本）。回傳 (σ, 樣本數)。"""
    v = hist_h(g, sid, kind, h, T)
    if len(v) < 24:
        return None, int(len(v))
    return float(np.std(v, ddof=1)), int(len(v))


def outcome_spread(g, sid, kind, h, T):
    """80% 結果區間的寬度：歷史 h 個月報酬（和 σ_h 同一份樣本）的 (第 10 百分位 − 平均, 第 90 百分位 − 平均)，2 位小數。"""
    v = hist_h(g, sid, kind, h, T)
    if len(v) < 24:
        return None, None
    mu = float(v.mean())
    return _r2(float(np.percentile(v, 10)) - mu), _r2(float(np.percentile(v, 90)) - mu)


def _phi(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def probs3(m, s, band, c=0.0):
    """假設實際報酬 ~ 常態(m, s)：(P漲, P持平, P跌)，%、2 位小數；P漲＝P(r > 中心＋帶)、P跌＝P(r < 中心−帶)、P持平＝100−兩者。缺值 → None。
    c＝持平帶中心（預設 0：c＋帶、c−帶 和 帶、−帶 在浮點數上完全相同，現行結果一位元都不變）。"""
    if m is None or s is None or band is None or s <= 0:
        return None
    pu = _r2(100 * (1 - _phi((c + band - m) / s)))
    pd = _r2(100 * _phi((c - band - m) / s))
    return pu, _r2(100 - pu - pd), pd


def rps3(p, act):
    """有序三類（跌＜持平＜漲）的 RPS（ranked probability score）：[(F1−O1)²＋(F2−O2)²]÷2，F1＝P跌、F2＝P跌＋P持平（÷100），O 是實際的累積 0／1。
    0＝完全對、1＝最錯；4 位小數。機率缺或實際不是三類之一 → None。"""
    if p is None or any(x is None for x in p) or act not in CLASSES:
        return None
    pu, pf, pd = (float(x) / 100 for x in p)
    o1, o2 = {DOWN: (1.0, 1.0), FLAT: (0.0, 1.0), UP: (0.0, 0.0)}[act]
    return round(((pd - o1) ** 2 + (pd + pf - o2) ** 2) / 2, 4)


def climate_probs(g, sid, kind, h, T, band, c=0.0):
    """氣候基準（時點資料）：起算月以前已知結果的所有 h 個月報酬（hist_h，和 σ_h 同一份樣本），用同一個持平帶（中心 c）分三類的頻率。
    回 (P漲, P持平, P跌)（%、2 位小數）；樣本 < 24 或沒有帶 → None。"""
    if band is None:
        return None
    v = hist_h(g, sid, kind, h, T)
    if len(v) < 24:
        return None
    pu = _r2(100 * float(np.mean(v > c + band)))
    pd = _r2(100 * float(np.mean(v < c - band)))
    return pu, _r2(100 - pu - pd), pd


def pjudge(p):
    """40% 規則（用 2 位小數的機率）：P漲 ≥ 40 → 漲；P跌 ≥ 40 → 跌；否則持平。兩者都 ≥ 40（帶＝0.43σ 時不會發生）取大者。沒有機率 → 無訊號。"""
    if p is None:
        return NONE
    pu, _pf, pd = p
    th = _rule("prob_th")
    if pu >= th and pu >= pd:
        return UP
    if pd >= th:
        return DOWN
    return FLAT


def _with_p(d, sig, band, c=0.0):
    """一面的結果補上三類機率與機率制判斷。"""
    d["p"] = probs3(d.get("est"), sig, band, c)
    d["j"] = pjudge(d["p"])
    return d


def _chain_cands(S, tmap, sid, h):
    """這個資產（觸發條件用的序列＝sid）在傳導鏈「未成立、上游已成立」的節點，以及跨鏈下一波（3、6 個月才用，它只有 6 個月內的機率）。"""
    out = []
    for p in S.get("paths") or []:
        for n in p.get("nodes") or []:
            if n.get("triggered") or not n.get("after"):
                continue
            t = tmap.get(n.get("trigger"))
            if not t or t["sid"] != sid:
                continue
            if h == 12:
                prob = n.get("prob12_adj") if n.get("prob12_adj") is not None else n.get("prob12")
                base, win = n.get("base12"), 12
            else:
                prob = n.get("prob_adj") if n.get("prob_adj") is not None else n.get("prob")
                base, win = n.get("base"), S.get("within", C.CHAIN_WITHIN)
            if prob is None or base is None:
                continue
            out.append(dict(chain=chain_plain(p.get("id"), p.get("name", "")), trigger=t["id"], event=plain(t["id"], n.get("label")),
                            prob=float(prob), base=float(base), window=win, t=t))
    if h != 12:
        for w in S.get("wave") or []:
            t = tmap.get(w.get("id"))
            if not t or t["sid"] != sid or w.get("prob") is None or w.get("base") is None:
                continue
            out.append(dict(chain="跨鏈下一波", trigger=t["id"], event=plain(t["id"], w.get("label")), prob=float(w["prob"]),
                            base=float(w["base"]), window=S.get("within", C.CHAIN_WITHIN), t=t))
    return out


def face_macro(r, sig, band, c=0.0):
    base = r.get("base")
    if base is None or (r.get("cal") is None and r.get("ev") is None):
        return dict(est=None, p=None, j=NONE, note="模型沒有值")
    cal = r.get("cal") is not None
    ex = r["cal"] if cal else r["ev"]
    est = _r2(base + ex)
    return _with_p(dict(est=est, note=f"{'校準後' if cal else '未校準'}：平常 {_sg(base)}% ＋ 模型超額 {_sg(ex)}%"), sig, band, c)


def face_chain(S, tmap, sid, h):
    cands = _chain_cands(S, tmap, sid, h)
    if not cands:
        return dict(est=None, j=NONE, chain_name=None, chain_event=None, chain_trigger=None, chain_prob=None, chain_base=None,
                    chain_dir=None, chain_window=None, note="沒有對應的傳導鏈節點或下一波訊號")
    c = max(cands, key=lambda x: abs(x["prob"] - x["base"]))          # 同樣大取先出現的（穩定）
    gap = _r2(c["prob"] - c["base"])
    d = trig_dir(c["t"])
    G = _rule("gap")
    if gap >= G and d:
        j = d
    elif gap <= -G:
        j = FLAT                                                        # 這個方向的大波動比平常更不可能發生 → 持平
    else:
        j = NONE
    return dict(est=gap, j=j, chain_name=c["chain"], chain_event=c["event"], chain_trigger=c["trigger"], chain_prob=_r2(c["prob"]),
                chain_base=_r2(c["base"]), chain_dir=d, chain_window=c["window"])


def _tg_entry(S, sid):
    """確切標的裡的這個資產；只有反向那一筆（例 fx_usdjpy~inv）時回 (資料, True)。"""
    tg = ((S.get("targets") or {}).get("assets")) or {}
    if sid in tg:
        return tg[sid], False
    if f"{sid}~inv" in tg:
        return tg[f"{sid}~inv"], True
    return None, False


def face_analog(S, r, sid, h, sig, band, c=0.0):
    ent, inv = _tg_entry(S, sid)
    if ent and ent.get("similar") is not None:
        s = (ent.get("similar") or {}).get(str(h))
        mn = _rule("min_episodes")
        if not s or s.get("median") is None or (s.get("n_episodes") or 0) < mn:
            k = (s or {}).get("n_episodes") or 0
            return dict(est=None, p=None, j=NONE, note=f"相似時點只有 {k} 段（少於 {mn} 段）")
        est = _r2(-s["median"] if inv else s["median"])                 # 反向那一筆的中位數取負號＝原序列的中位數
        return _with_p(dict(est=est, note=f"相似時點 {s['n_episodes']} 段（{s.get('n')} 個月）之後 {h} 個月的中位報酬"), sig, band, c)
    if r.get("knn") is not None and r.get("base") is not None:
        est = _r2(r["base"] + r["knn"])
        return _with_p(dict(est=est, note=f"沒有確切標的資料：平常 {_sg(r['base'])}% ＋ 相似時點中位超額 {_sg(r['knn'])}%"), sig, band, c)
    return dict(est=None, p=None, j=NONE, note="沒有相似時點資料")


def face_level(S, sid, h, sig, band, lowbase_fn=None, c=0.0):
    ent, inv = _tg_entry(S, sid)
    lb = None
    if ent is not None:
        lb = ent.get("lowbase")
        if inv and lowbase_fn is not None:
            lb = lowbase_fn(sid)                                         # 只有反向那一筆：用 targets 同一個函式重算原序列（不反向）
        elif inv:
            lb = None
    if not lb or not lb.get("bucket"):
        return dict(est=None, p=None, j=NONE, note="沒有位階資料")
    hh = "6" if h == 3 else str(h)
    blk = (lb.get("hist") or {}).get(hh) or {}
    row = next((b for b in blk.get("buckets") or [] if b.get("bucket") == lb["bucket"]), None)
    mn = _rule("min_episodes")
    if not row or row.get("median") is None or (row.get("n_episodes") or 0) < mn:
        return dict(est=None, p=None, j=NONE, note=f"10 年位階 {lb.get('pct')}%（{lb['bucket']}）這一組只有 {(row or {}).get('n_episodes') or 0} 段（少於 {mn} 段）")
    est = _r2(row["median"])
    return _with_p(dict(est=est, note=f"10 年位階 {lb.get('pct')}%（{lb['bucket']}），這一組歷史 {row['n_episodes']} 段之後 {hh} 個月的中位報酬"
                                 + ("（3 個月沿用 6 個月的表）" if h == 3 else "")), sig, band, c)


def face_hmm(g, sid, kind, h, T, band, c, hs):
    """狀態面（gfd/hmm.py）：hs＝這一批的 HMM 估計（state_at；None＝沒有估計）。"""
    if hs is None:
        return dict(est=None, p=None, j=NONE, note="沒有 HMM 估計（S&P 500 月資料不足）")
    o = HMM.face_probs(CH.forward(g, sid, h, kind), T - h - CH.lag_of(sid), hs["filt"], T, band, c)
    if o is None:
        return dict(est=None, p=None, j=NONE, note="狀態面樣本不足（某個狀態的歷史少於 12 個月）")
    pu, pd = _r2(o[0]), _r2(o[1])
    p = (pu, _r2(100 - pu - pd), pd)
    return dict(est=_r2(o[2]), p=p, j=pjudge(p), note=o[3])


_NFACE = {1: "一面", 2: "兩面", 3: "三面", 4: "四面", 5: "五面", 6: "六面"}


def vote_weighted(js, ws, faces="四面"):
    """加權投票（[vote].weighting＝pca）：每個類別的得分＝判這一類的面的權重和；最高者勝，平手（差 < 1e-9）或全部無訊號 → 持平。
    回傳形狀同 vote（票數仍是面數）。"""
    cnt = {c: sum(1 for j in js if j == c) for c in CLASSES}
    sc = {c: sum(w for j, w in zip(js, ws) if j == c) for c in CLASSES}
    n = sum(cnt.values())
    if not n:
        return FLAT, 0, 0, 0, f"{faces}都沒有訊號", f"{faces}都沒有訊號，綜合記為持平"
    top = max(sc.values())
    win = [c for c in CLASSES if abs(sc[c] - top) < 1e-9]
    txt = "、".join(f"{c} {cnt[c]}（權重 {sc[c]:.2f}）" for c in CLASSES if cnt[c])
    if len(win) > 1:
        return FLAT, cnt[UP], cnt[FLAT], cnt[DOWN], f"加權平手（{txt}）", f"加權投票 {txt} 平手，綜合記為持平"
    tot = sum(sc.values())
    return (win[0], cnt[UP], cnt[FLAT], cnt[DOWN], f"{cnt[win[0]]}／{n} 面同向（權重 {top:.2f}／{tot:.2f}）",
            f"加權投票 {txt}，綜合判斷{win[0]}（權重 {top:.2f}／{tot:.2f}）")


def vote(js, faces="四面"):
    """有訊號的面投票。回 (綜合, 漲票, 持平票, 跌票, 一致度, 說明)。平手或全部無訊號 → 持平。faces＝面數的寫法（AI 判讀面參加投票時是「五面」）。"""
    cnt = {c: sum(1 for j in js if j == c) for c in CLASSES}
    n = sum(cnt.values())
    if not n:
        return FLAT, 0, 0, 0, f"{faces}都沒有訊號", f"{faces}都沒有訊號，綜合記為持平"
    top = max(cnt.values())
    win = [c for c in CLASSES if cnt[c] == top]
    txt = "、".join(f"{c} {cnt[c]}" for c in CLASSES if cnt[c])
    if len(win) > 1:
        return FLAT, cnt[UP], cnt[FLAT], cnt[DOWN], f"平手（{txt}）", f"投票 {txt} 平手，綜合記為持平"
    return win[0], cnt[UP], cnt[FLAT], cnt[DOWN], f"{top}／{n} 面同向", f"投票 {txt}，綜合判斷{win[0]}（{top}／{n} 面同向）"


# ───────────────────────── 建批 ─────────────────────────

def _universe(S):
    have = {r["sid"] for h in HORIZONS for r in (S.get("assets") or {}).get(str(h)) or []}
    return [s for s in C.PLAYBOOK_UNIVERSE if s in have] + sorted(have - set(C.PLAYBOOK_UNIVERSE))


def comp_probs(faces):
    """綜合機率：有機率的面（總經、歷史類比、位階中有訊號者）三類機率等權平均，2 位小數。回 (機率或 None, 面數)。"""
    ps = [f["p"] for f in faces if f.get("p") is not None]
    if not ps:
        return None, 0
    return tuple(_r2(sum(p[k] for p in ps) / len(ps)) for k in range(3)), len(ps)


def load_daily(path=None, log=print):
    """GARCH 用的日線：data/raw/daily_cascade.json（事件衝擊的日線）→ {本站序列代號: (日期清單, 收盤清單)}（config.SCENARIO_CASCADE_SID 對應）。
    讀不到 → None（GARCH 全部改用月報酬）。只在正式排程（build）與歷史重播讀；自我測試不讀。"""
    path = pathlib.Path(path) if path else ROOT / "data" / "raw" / "daily_cascade.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        log(f"[sc_ledger] 注意：讀不到 GARCH 用的日線 {path.name}（{type(e).__name__}），GARCH 改用月報酬")
        return None
    out = {}
    for code, sid in C.SCENARIO_CASCADE_SID.items():
        d = (raw.get("series") or {}).get(code) or {}
        if d.get("dates") and d.get("closes") and len(d["dates"]) == len(d["closes"]):
            out[sid] = (list(d["dates"]), list(d["closes"]))
    return out


_GARCH_FITS = {}


def _garch_fit(g, series, sid, T, daily):
    """這個資產在第 T 個月月底的 GARCH(1,1) 估計（只用 T 月月底以前的資料）。日線優先、沒有就月報酬。回 (參數或 None, 是否日線, 說明)。同一行程內快取。"""
    kind = series[sid]["kind"]
    asof = g.months[T]
    use_d = bool(daily and sid in daily)
    if use_d:
        dates, closes = daily[sid]
        px = [float(x) for d, x in zip(dates, closes) if d[:7] <= asof and x is not None and math.isfinite(float(x)) and (kind == "yield" or float(x) > 0)]
    else:
        a = g.arr[sid][:T + 1]
        px = [float(x) for x in a if np.isfinite(x) and (kind == "yield" or x > 0)]
    if kind == "yield":
        rets = [100 * (b - a) for a, b in zip(px, px[1:])]
    else:
        rets = [100 * math.log(b / a) for a, b in zip(px, px[1:])]
    key = (sid, asof, use_d, hash(tuple(rets)))                     # 快取鍵含報酬本身：同一個月份、不同資料（偷看檢查、自我測試）不會拿到舊的估計
    if key in _GARCH_FITS:
        return _GARCH_FITS[key]
    lim = VOL.DAILY_MIN if use_d else VOL.MONTHLY_MIN
    if len(rets) < lim:
        res = (None, use_d, f"{'日' if use_d else '月'}報酬只有 {len(rets)} 個（至少 {lim}）")
    else:
        par, why = VOL.fit(rets[-VOL.DAILY_WINDOW:] if use_d else rets)
        res = (par, use_d, why or f"{'日線' if use_d else '月報酬'} n={par['n']} α={par['alpha']:.3f} β={par['beta']:.3f}")
    if len(_GARCH_FITS) > 5000:
        _GARCH_FITS.clear()
    _GARCH_FITS[key] = res
    return res


def band_ctx(g, series, sid, h, start, st=None, daily=None):
    """這一列的 σ_h、持平帶與中心（方法開關見 settings 的 [ledger].band_center、[vol].model；預設＝現行：中心 0、歷史 σ_h），
    以及兩個開關的「影子」原料（不論開關都算：歷史中位數、歷史 σ_h、GARCH σ_h）。全部只用起算月以前的資料。"""
    st = st or ST.cur()
    kind = series[sid]["kind"]
    T = g.pos[start]
    sig0, n = sigma_h(g, sid, kind, h, T)
    sh = _r2(sig0)
    v = hist_h(g, sid, kind, h, T)
    med = _r2(float(np.median(v))) if len(v) >= 24 else None
    q, gnote = None, "σ_h 樣本不足"
    if sig0 is not None:
        try:
            par, use_d, gnote = _garch_fit(g, series, sid, T, daily)
            if par is not None:
                u = VOL.DAYS_PER_MONTH if use_d else 1
                lag = CH.lag_of(sid)
                q = VOL.ratio(par, lag * u, (h + lag) * u)
                gnote = f"{gnote} 倍數 {q:.3f}" if q is not None else gnote + "；預測變異不是正數"
        except Exception as e:                                      # noqa: BLE001  GARCH 出錯只讓影子沒有 GARCH，不影響現行方法
            q, gnote = None, f"估計出錯（{type(e).__name__}）"
    sg = _r2(sig0 * q) if q is not None else None
    use_g = st.methods.get("vol") == "garch" and sg is not None
    sig = sg if use_g else sh
    c = med if st.methods.get("band_center") == "normal" and med is not None else 0.0
    band = _r2(_rule("flat_k", st) * sig) if sig is not None else None
    return dict(sig=sig, n=n, band=band, c=c, vol="garch" if use_g else "hist", q=(sg / sh) if use_g else None,   # 區間的倍數用 2 位小數的 σ 相除（影子重算才對得上）
                sh_med=med, sh_sig_hist=sh, sh_sig_garch=sg, sh_q=q, sh_garch=gnote if q is not None else ("失敗：" + gnote + "（退回歷史 σ_h）"))


def band_of(g, series, sid, h, start, daily=None):
    """σ_h（2 位小數）、樣本數、持平帶（建批前先算給 AI 判讀面的 prompt；asset_row 用同一個 band_ctx）。"""
    b = band_ctx(g, series, sid, h, start, daily=daily)
    return b["sig"], b["n"], b["band"]


_EWMA_FITS = {}


def _ewma_fit(g, series, sid, T, daily):
    """風險比（EWMA 波動倍數，第五期）：只用第 T 個月月底以前的資料。日線（和 GARCH 同一份）有 ≥ 750 個報酬就用日線、λ 0.94，
    否則用月資料、λ 0.9（gfd/rangerisk.py）。回 (倍數或 None, 說明)。同一行程內快取（鍵含價格本身）。"""
    kind = series[sid]["kind"]
    asof = g.months[T]
    ok = lambda x: x is not None and math.isfinite(float(x)) and (kind == "yield" or float(x) > 0)     # noqa: E731
    pxd = [float(x) for d, x in zip(*daily[sid]) if d[:7] <= asof and ok(x)] if daily and sid in daily else []
    use_d = len(pxd) - 1 >= RR.DAILY_MIN
    px = pxd if use_d else [float(x) for x in g.arr[sid][:T + 1] if np.isfinite(x) and (kind == "yield" or x > 0)]
    key = (sid, asof, use_d, hash(tuple(px)))
    if key not in _EWMA_FITS:
        if len(_EWMA_FITS) > 5000:
            _EWMA_FITS.clear()
        _EWMA_FITS[key] = RR.ewma_from_prices(px, kind, use_d)
    return _EWMA_FITS[key]


def range_ctx(g, series, sid, h, T, pred, bc, daily=None, conf=None, st=None):
    """第五期的欄：五個區間方法的 10／25／75／90 分位（影子）、採用的方法的 80%／50% 範圍、風險比與分級、大跌機率。全部只用起算月以前。
    bc＝band_ctx 的結果（歷史 σ_h、GARCH σ_h、現行倍數）；conf＝這一批這個期間的校準估計（rangerisk.ConfHistory.estimate；None＝沒有歷史）。"""
    st = st or ST.cur()
    v = hist_h(g, sid, series[sid]["kind"], h, T)
    try:
        qe, enote = _ewma_fit(g, series, sid, T, daily)
    except Exception as e:                                          # noqa: BLE001  EWMA 出錯只讓 D 與風險比空白
        qe, enote = None, f"估計出錯（{type(e).__name__}）"
    sh, sg = bc["sh_sig_hist"], bc["sh_sig_garch"]
    ce = conf or dict(z=None, note="沒有已結算的歷史列，退回歷史離差")
    iv, _fb = RR.intervals(pred, v, sh, q_cur=bc["q"], q_garch=(sg / sh) if sg is not None and sh else None, q_ewma=qe, z=ce["z"])
    m = st.methods.get("range") or "off"
    use = iv["A" if m == "off" else m]
    rr = round(qe, 3) if qe is not None else None
    out = dict(rng_method=m, rlo80=use[0] if use else None, rhi80=use[3] if use else None, rlo50=use[1] if use else None, rhi50=use[2] if use else None,
               risk_ratio=rr, risk_lvl=RR.risk_level(rr))
    for M in RR.METHODS:
        for i, q in enumerate(RR.QS):
            out[f"sh_q{q}_{M.lower()}"] = iv[M][i] if iv[M] else None
    out.update(sh_ewma=enote if qe is not None else "不夠：" + enote + "（D 退回歷史離差）", sh_conf=ce["note"], p_crash=RR.crash_prob(v, rr))
    return out


def ai_fields(ai, sid, h):
    """一列的 AI 判讀面欄位與它在投票裡的角色。ai＝ai_face.Result（None 或關閉＝關閉）。
    回 (欄位 dict, 判斷（關閉時 None）, 機率或 None, 是否參加投票)。"""
    if ai is None or not ai.enabled:
        return dict(pu_ai=None, pf_ai=None, pd_ai=None, j_ai=None, ai_reason=None, ai_vote=None, ai_model=None, ai_status=AIF.OFF), None, None, False
    c = ai.cell(sid, h) if ai.ok else None
    p = c["p"] if c else None
    j = pjudge(p) if p else NONE
    status = ai.status if not ai.ok else (AIF.OK_S if c else AIF.OK_S + "（這一格沒有回答）")
    reason = c["reason"] if c else ("AI 沒有回答這一格" if ai.ok else None)
    return (dict(pu_ai=p[0] if p else None, pf_ai=p[1] if p else None, pd_ai=p[2] if p else None, j_ai=j, ai_reason=reason,
                 ai_vote="是" if ai.include else "否", ai_model=ai.model, ai_status=status), j, p, ai.include)


def _spread_for(d10, d90, q):
    """80% 結果區間的離差：歷史第 10／90 百分位 − 平均；GARCH（q＝倍數）時乘上倍數（2 位小數）。"""
    if q is None or d10 is None or d90 is None:
        return d10, d90
    return _r2(d10 * q), _r2(d90 * q)


def _weights_txt(fw):
    return "、".join(f"{FCR.NAMES[k]} {v:.2f}" for k, v in fw["w"].items())


def asset_row(g, series, S, tmap, sid, h, r, head, lowbase_fn=None, ai=None, daily=None, hs=None, fw=None, shr=None, conf=None):
    """hs＝這一批的 HMM 估計（狀態面）；fw＝這一批的獨立資訊權重（facecorr.History.weights；None＝沒有歷史）；
    shr＝這一批這個期間的收縮權重估計（shrink.History.estimate；None＝沒有歷史，w＝0.5）。"""
    kind = series[sid]["kind"]
    lag = CH.lag_of(sid)
    T = g.pos[head["start"]]
    bc = band_ctx(g, series, sid, h, head["start"], daily=daily)
    sig, n, band, c = bc["sig"], bc["n"], bc["band"], bc["c"]
    fk = _rule("flat_k")
    fm = face_macro(r, sig, band, c)
    fc = face_chain(S, tmap, sid, h)
    fa = face_analog(S, r, sid, h, sig, band, c)
    fl = face_level(S, sid, h, sig, band, lowbase_fn, c)
    af, aj, ap, a_in = ai_fields(ai, sid, h)
    meth = ST.cur().methods
    fh = face_hmm(g, sid, kind, h, T, band, c, hs)                    # 狀態面：不論開關都算（影子）
    h_on = bool(meth.get("hmm"))
    h_in = h_on and bool(meth.get("hmm_vote"))
    vf_ = [("macro", fm), ("chain", fc), ("analog", fa), ("level", fl)] + ([("hmm", fh)] if h_in else [])
    js = [f["j"] for _k, f in vf_] + ([aj] if a_in else [])
    pf_ = [(k, f) for k, f in vf_ if k != "chain"] + ([("ai", dict(p=ap))] if a_in and ap else [])
    wmap = (fw or {}).get("w")
    wl = (lambda keys: [wmap.get(k, 1.0) if k != "ai" else 1.0 for k in keys]) if wmap else None   # AI 判讀面沒有歷史訊號：給平均權重 1
    use_w = meth.get("vote_w") == "pca" and wl is not None
    if use_w:
        comp, vu, vf, vd, agree, vtxt = vote_weighted(js, wl([k for k, _f in vf_] + (["ai"] if a_in else [])), _NFACE[len(js)])
        pw = [(f["p"], w) for (k, f), w in zip(pf_, wl([k for k, _f in pf_])) if f.get("p") is not None]
        cp = FCR.wavg([p_ for p_, _w in pw], [w for _p, w in pw])
        cpn = len(pw) if cp else 0
        vtxt += f"（{fw['note']}）"
    else:
        comp, vu, vf, vd, agree, vtxt = vote(js, _NFACE[len(js)])
        cp, cpn = comp_probs([f for _k, f in pf_])
    shr = shr or dict(w=SHR.W_DEFAULT, note=f"沒有已結算的歷史列，w 用 {SHR.W_DEFAULT}")   # 收縮（第四期）：不論開關都算影子
    clim = climate_probs(g, sid, kind, h, T, band, c)
    cp0 = cp
    cps = SHR.mix(cp0, clim, shr["w"])
    shr_on = meth.get("shrink") == "adaptive"
    if shr_on:
        cp = cps
    cpj = pjudge(cp)
    if wl is not None:                                                  # 影子：獨立資訊加權的綜合機率（不論開關）
        pw = [(f["p"], w) for (k, f), w in zip(pf_, wl([k for k, _f in pf_])) if f.get("p") is not None]
        sh_cp = FCR.wavg([p_ for p_, _w in pw], [w for _p, w in pw])
    else:
        sh_cp = None
    vote_w = W_EQUAL if meth.get("vote_w") != "pca" else ("pca：" + _weights_txt(fw) if use_w else f"{W_EQUAL}（pca 沒有權重：{(fw or {}).get('note') or '沒有各面訊號的歷史'}）")
    cal = r.get("ens_cal") is not None
    ens = r.get("ens_cal") if cal else r.get("ens")
    base = r.get("base")
    pred = _r2(base + ens) if base is not None and ens is not None else None
    pm = probs3(pred, sig, band, c)
    mag = pjudge(pm)
    d10, d90 = _spread_for(*outcome_spread(g, sid, kind, h, T), bc["q"])
    lo = _r2(pred + d10) if pred is not None and d10 is not None else None
    hi = _r2(pred + d90) if pred is not None and d90 is not None else None
    mlo = _r2(base + r["lo"]) if base is not None and r.get("lo") is not None else None
    mhi = _r2(base + r["hi"]) if base is not None and r.get("hi") is not None else None
    pt = lambda p: f"P漲 {p[0]:.0f}%／P跌 {p[2]:.0f}%" if p else "沒有機率"   # noqa: E731
    face_txt = lambda name, f: f"{name} {_sg(f['est'])}%（{pt(f['p'])} → {f['j']}）" if f["est"] is not None else f"{name} 無訊號"   # noqa: E731
    ch_txt = (f"產業鏈面「{fc['chain_event']}」機率 {fc['chain_prob']:.0f}%、平常 {fc['chain_base']:.0f}%（{fc['j']}）"
              if fc["chain_trigger"] else "產業鏈面 無訊號")
    ai_txt = ""
    if h_on:                                                             # 狀態面開啟時寫進原因（關閉時文字和原本一字不差）
        ai_txt += f"、{face_txt('狀態面', fh)}" + ("" if h_in else "（只記錄、不投票）")
    if aj is not None:                                                   # AI 判讀面開啟時多一面（關閉時原因文字和沒有這一面時相同）
        ai_txt += (f"、AI 判讀面 {pt(ap)} → {aj}" if ap else "、AI 判讀面 無訊號") + ("" if a_in else "（只記錄、不投票）")
    btxt = (f"持平帶 ±{band:.2f}%（σ_h {sig:.2f}%×{fk}）" if c == 0.0 and bc["vol"] == "hist" else                 # 現行方法：文字和原本一字不差
            f"持平帶 {c:+.2f}% ±{band:.2f}%（中心＝歷史中位報酬）" if bc["vol"] == "hist" else
            f"持平帶 {'' if c == 0.0 else f'{c:+.2f}% '}±{band:.2f}%（σ_h {sig:.2f}%＝歷史 {bc['sh_sig_hist']:.2f}%×GARCH 倍數 {bc['q']:.2f}，×{fk}）") \
        if band is not None else None
    reason = (f"{face_txt('總經面', fm)}、{ch_txt}、{face_txt('歷史類比面', fa)}、{face_txt('位階面', fl)}{ai_txt}；"
              f"{btxt}，各面假設實際報酬是以預估值為中心、σ_h 為標準差的常態。"
              if band is not None else "σ_h 樣本不足，沒有持平帶。") + \
        f"{vtxt}；綜合機率 {pt(cp)}（{cpn} 面平均" + (f"，往歷史頻率收縮 w＝{shr['w']:.2f}" if shr_on and cp is not None and clim is not None else "") + f"）→ {cpj}。幅度推演：預測報酬 {_sg(pred)}%（{pt(pm)} → {mag}），80% 結果區間 {_sg(lo)}～{_sg(hi)}%。"
    P = lambda p, i: p[i] if p else None   # noqa: E731
    return dict(
        id=f"{head['batch']}-{sid}-H{h}", batch=head["batch"], created=head["created"], asof=head["asof"], start=head["start"], h=h,
        due=_madd(head["start"], h + lag), name=r.get("name") or series[sid].get("name"), sid=sid, base=_r2(base), sigma=sig, sigma_n=n, band=band,
        f_macro=fm["est"], pu_macro=P(fm["p"], 0), pf_macro=P(fm["p"], 1), pd_macro=P(fm["p"], 2), j_macro=fm["j"], n_macro=fm["note"],
        f_chain=fc["est"], j_chain=fc["j"], chain_name=fc["chain_name"], chain_event=fc["chain_event"], chain_trigger=fc["chain_trigger"],
        chain_prob=fc["chain_prob"], chain_base=fc["chain_base"],
        f_analog=fa["est"], pu_analog=P(fa["p"], 0), pf_analog=P(fa["p"], 1), pd_analog=P(fa["p"], 2), j_analog=fa["j"], n_analog=fa["note"],
        f_level=fl["est"], pu_level=P(fl["p"], 0), pf_level=P(fl["p"], 1), pd_level=P(fl["p"], 2), j_level=fl["j"], n_level=fl["note"],
        comp=comp, v_up=vu, v_flat=vf, v_down=vd, agree=agree, cp_up=P(cp, 0), cp_flat=P(cp, 1), cp_down=P(cp, 2), cp_n=cpn, cp_j=cpj,
        pred=pred, pred_src="校準後集成" if cal else "未校準集成", pu_mag=P(pm, 0), pf_mag=P(pm, 1), pd_mag=P(pm, 2), mag=mag,
        lo=lo, hi=hi, mlo=mlo, mhi=mhi, reason=reason, lag=lag, chain_dir=fc["chain_dir"], chain_window=fc["chain_window"],
        settings_version=head.get("settings_version"), **af,
        band_c=c if band is not None else None, vol_model=bc["vol"], sh_med=bc["sh_med"], sh_sig_hist=bc["sh_sig_hist"], sh_sig_garch=bc["sh_sig_garch"],
        sh_garch=bc["sh_garch"],
        f_hmm=fh["est"], pu_hmm=P(fh["p"], 0), pf_hmm=P(fh["p"], 1), pd_hmm=P(fh["p"], 2), j_hmm=fh["j"], n_hmm=fh["note"],
        hmm_on=HMM_VOTE if h_in else HMM_REC if h_on else HMM_OFF, vote_w=vote_w,
        sh_w_pca=(_weights_txt(fw) if wl is not None else (fw or {}).get("note") or "沒有各面訊號的歷史"),
        sh_neff=(fw or {}).get("neff"), sh_cpu_pca=P(sh_cp, 0), sh_cpf_pca=P(sh_cp, 1), sh_cpd_pca=P(sh_cp, 2),
        shr_mode="adaptive" if shr_on else "off", sh_w_shr=shr["w"], sh_wn_shr=shr["note"], sh_clu=P(clim, 0), sh_clf=P(clim, 1), sh_cld=P(clim, 2),
        sh_cpu0=P(cp0, 0), sh_cpf0=P(cp0, 1), sh_cpd0=P(cp0, 2), sh_cpu_shr=P(cps, 0), sh_cpf_shr=P(cps, 1), sh_cpd_shr=P(cps, 2), sh_j_shr=pjudge(cps),
        **range_ctx(g, series, sid, h, T, pred, bc, daily, conf),
        status=PENDING, **{k: None for k in A_RES if k != "status"})


def event_cands(S):
    """「可能會發生什麼」的候選：所有鏈中未成立、有機率與平常的節點；同一個觸發代碼只留 |校準後機率−平常| 最大的（同網頁 storyNext）。"""
    by = {}
    for p in S.get("paths") or []:
        for n in p.get("nodes") or []:
            if n.get("triggered") or n.get("prob") is None or n.get("base") is None:
                continue
            key = n.get("trigger") or n.get("label")
            pa = n["prob_adj"] if n.get("prob_adj") is not None else n["prob"]
            lift = pa - n["base"]
            if key not in by or abs(lift) > abs(by[key][2]):
                by[key] = (p, n, lift)
    return list(by.values())


def _node_name(m):
    """傳導鏈節點的白話名（plain()：設定檔的白話名稱；沒有就用原文）。"""
    return plain(m.get("trigger"), m.get("label"))


def _event_flow(p, n, prob, base):
    """事件推演的流程（整條傳導鏈，由上游到下游）：已成立的節點 ✓、這一列推演的節點 ◎（附這個期限的機率與平常）、還沒的 ○。
    例「鏈：肥料到糧價｜歐洲天然氣大漲 ✓ → 肥料（尿素）大漲 ◎ 47%（平常 36%） → 農產品上漲 ○ → …」。建批當時的狀態，寫入後不改。"""
    segs = []
    for m in p.get("nodes") or []:
        if m is n:
            segs.append(f"{_node_name(m)} ◎" + (f" {_tx(prob)}%（平常 {_tx(base)}%）" if prob is not None and base is not None else ""))
        else:
            segs.append(f"{_node_name(m)} {'✓' if m.get('triggered') else '○'}")
    return f"鏈：{chain_plain(p.get('id'), p.get('name', ''))}｜" + " → ".join(segs)


def _wave_flow(r):
    """跨鏈下一波訊號來的事件沒有鏈：寫「下一波訊號：前導 → 事件 ◎ 機率（平常）」。"""
    return (f"下一波訊號：{r.get('after') or '—'} → {r.get('plain') or r.get('label')} ◎"
            + (f" {_tx(r['prob'])}%（平常 {_tx(r['base'])}%）" if r.get("prob") is not None and r.get("base") is not None else ""))


FLOW_SEG_RE = re.compile(r"^(.*) ([✓◎○])(?: (-?[\d.]+)%（平常 (-?[\d.]+)%）)?$")
WAVE_FLOW_RE = re.compile(r"^下一波訊號：(.*?) → (.*) ◎(?: (-?[\d.]+)%（平常 (-?[\d.]+)%）)?$")


def parse_flow(flow):
    """事件列 flow 文字 → (標籤, 節點清單)；每個節點 dict(name, mark, prob, base)（prob／base 只有 ◎ 節點才可能有）。格式不符回 None。
    自我測試用這個函式檢查所有列都解析得開，並比對節點數與 ◎ 的位置。
    例「鏈：肥料到糧價｜歐洲天然氣大漲 ✓ → 肥料（尿素）大漲 ◎ 47%（平常 36%） → 農產品上漲 ○」；跨鏈下一波「下一波訊號：前導 → 事件 ◎ 40%（平常 30%）」（前導視為已成立）。"""
    if not isinstance(flow, str):
        return None
    m = WAVE_FLOW_RE.match(flow)
    if m:
        pf = lambda x: None if x is None else float(x)   # noqa: E731
        return "下一波訊號", [dict(name=m.group(1), mark="✓", prob=None, base=None), dict(name=m.group(2), mark="◎", prob=pf(m.group(3)), base=pf(m.group(4)))]
    if not flow.startswith("鏈：") or "｜" not in flow:
        return None
    head, body = flow[2:].split("｜", 1)
    nodes = []
    for seg in body.split(" → "):
        sm = FLOW_SEG_RE.match(seg)
        if not sm:
            return None
        nodes.append(dict(name=sm.group(1), mark=sm.group(2), prob=None if sm.group(3) is None else float(sm.group(3)),
                          base=None if sm.group(4) is None else float(sm.group(4))))
    return head, nodes


def chains_overview(S):
    """這一批每條傳導鏈的現況（流程圖分頁用）：✓ 已成立、◎ 上游已成立且有機率（事件推演的對象）、○ 還沒。"""
    out = []
    for p in S.get("paths") or []:
        segs = []
        for m in p.get("nodes") or []:
            cand = not m.get("triggered") and m.get("prob") is not None and m.get("base") is not None
            segs.append(f"{_node_name(m)} {'✓' if m.get('triggered') else '◎' if cand else '○'}")
        out.append(dict(id=p.get("id"), name=chain_plain(p.get("id"), p.get("name", "")), flow=" → ".join(segs)))
    return out


def _fill_flows(led, S):
    """只補缺的、有值不改：這一批（資料月份＝現在的沙盤推演）的傳導鏈現況，以及事件列缺的 flow（用現在的 paths 補一次）。回傳 (補了幾列事件, 補了幾批現況)。"""
    asof = S.get("asof")
    nf = nc = 0
    if asof and f"SC-{asof}" in {b["id"] for b in led["batches"]} and f"SC-{asof}" not in (led.get("chains") or {}):
        led.setdefault("chains", {})[f"SC-{asof}"] = chains_overview(S)
        nc = 1
    cmap = {(n.get("trigger") or n.get("label")): (p, n) for p, n, _l in event_cands(S)}
    for r in led["events"]:
        if r.get("flow") or r.get("asof") != asof:
            continue
        pn = cmap.get(r.get("trigger") or r.get("label"))
        if r.get("chain") in (None, "", WAVE_CHAIN):
            r["flow"] = _wave_flow(r)
            nf += 1
        elif pn and chain_plain(pn[0].get("id"), pn[0].get("name", "")) == r.get("chain"):
            r["flow"] = _event_flow(pn[0], pn[1], r.get("prob"), r.get("base"))
            nf += 1
    return nf, nc


def event_rows(S, tmap, head, ai=None):
    out = []
    cands = event_cands(S)
    for H in EV_HORIZONS:
        for p, n, _lift in cands:
            tid = n.get("trigger")
            t = tmap.get(tid)
            up = next((m for m in p.get("nodes") or [] if m.get("label") == n.get("after")), None) or {}
            if H == 12:
                raw, adj, base, wait = n.get("prob12"), n.get("prob12_adj"), n.get("base12"), n.get("wait12")
                ne, nm = None, None
            else:
                raw, adj, base, wait = n.get("prob"), n.get("prob_adj"), n.get("base"), n.get("wait")
                ne, nm = n.get("n_episodes"), n.get("n_months")
            prob = adj if adj is not None else raw
            gap = _r2(prob - base) if prob is not None and base is not None else None
            G = _rule("gap")
            group = G_NONE if gap is None else G_MORE if gap >= G else G_LESS if gap <= -G else g_near()
            lag = CH.lag_of(t["sid"]) if t else 0
            out.append(dict(
                id=f"{head['batch']}-E-{tid or n.get('label')}-H{H}", batch=head["batch"], created=head["created"], asof=head["asof"],
                start=head["start"], H=H, due=_madd(head["start"], H), group=group, plain=plain(tid, n.get("label")), label=n.get("label"),
                trigger=tid, sid=t["sid"] if t else n.get("sid"), cond=f"{t['op']} {t['cmp']} {t['thr']}" if t else None,
                chain=chain_plain(p.get("id"), p.get("name", "")), after=plain(up.get("trigger"), n.get("after")),
                prob=_r2(prob), prob_src=None if prob is None else "校準後" if adj is not None else "原始", prob_raw=_r2(raw), base=_r2(base),
                gap=gap, n_episodes=ne, n_months=nm, wait=_r2(wait), lag=lag, after_trigger=up.get("trigger"), dir=trig_dir(t),
                flow=_event_flow(p, n, _r2(prob), _r2(base)), settings_version=head.get("settings_version"),
                **_ai_event(ai, tid or n.get("label"), H), status=PENDING, **{k: None for k in E_RES if k != "status"}))
    return out


def _ai_event(ai, key, H):
    """事件列的 AI 欄（選填）：AI 有給這個候選事件、這個期限的機率才寫；關閉或沒給＝空白。"""
    e = ai.events.get((key, H)) if ai is not None and ai.ok else None
    return dict(ai_prob=e["p"] if e else None, ai_reason=e["reason"] if e else None)


def _ai_inputs(g, series, S, head, recs_by_h, daily=None):
    """給 AI 判讀面的 prompt：這一批每一格的持平帶（和 asset_row 同一個函式）、事件候選（只給平常機率，不給條件機率）、傳導鏈現況。"""
    cells = []
    for h, sid, r in recs_by_h:
        sig, _n, band = band_of(g, series, sid, h, head["start"], daily)
        cells.append(dict(sid=sid, name=r.get("name") or series[sid].get("name"), h=h, band=band, sigma=sig, base=_r2(r.get("base"))))
    cands = []
    for H in EV_HORIZONS:
        for p, n, _l in event_cands(S):
            tid = n.get("trigger")
            base = n.get("base12") if H == 12 else n.get("base")
            cands.append(dict(trigger=tid or n.get("label"), plain=plain(tid, n.get("label")), label=n.get("label"), H=H,
                              base=float(base) if base is not None else None))
    return cells, cands, chains_overview(S)


def batch_hmm(g, daily, log=print):
    """這一批的 HMM 估計（只用起算月以前）；任何錯誤都只讓狀態面沒有訊號。"""
    try:
        return HMM.state_at(g, g.end, daily)
    except Exception as e:                                          # noqa: BLE001
        log(f"[sc_ledger] 注意：HMM 估計失敗（{type(e).__name__}: {e}），這一批的狀態面沒有訊號")
        return None


def vote_faces(st=None):
    """投票的面（獨立資訊權重要算的那幾面）：四面＋（狀態面參加投票時）狀態面。"""
    m = (st or ST.cur()).methods
    return ("macro", "chain", "analog", "level") + (("hmm",) if m.get("hmm") and m.get("hmm_vote") else ())


def make_batch(g, series, S, tmap, today, log=print, lowbase_fn=None, ai_dir=None, daily=None, face_hist=None, shr_hist=None, rng_hist=None):
    """一批：31 資產 × 3／6／12 個月、候選事件 × 6／12 個月。起算月＝建批時最後一個完整月（g.end）。
    face_hist＝各面訊號的歷史（facecorr.History；投票權重只用起算月以前的列；None＝沒有歷史，權重影子空白）。
    shr_hist＝收縮的歷史（shrink.History；w 只用到期月 ≤ 起算月的列；None＝沒有歷史，w＝0.5）。"""
    start = g.months[g.end]
    if S["asof"] != start:
        log(f"[sc_ledger] 注意：資料月份 {S['asof']} 和最後一個完整月 {start} 不同；報酬從 {start} 月底起算（不偷看）")
    head = dict(batch=f"SC-{S['asof']}", created=today.isoformat(), asof=S["asof"], start=start, settings_version=ST.cur().version)
    todo = []
    for h in HORIZONS:
        recs = {r["sid"]: r for r in (S.get("assets") or {}).get(str(h)) or []}
        for sid in _universe(S):
            if sid in recs and sid in series and sid in g.arr:
                todo.append((h, sid, recs[sid]))
    ai = AIF.off()
    if todo and ST.cur().ai_face.get("enabled"):
        # AI 判讀面（第五面）：這一批只呼叫一次；它的任何失敗都只讓這一面沒有訊號（for_batch 不丟例外）
        try:
            cells, cands, chains = _ai_inputs(g, series, S, head, todo, daily)
        except Exception as e:                                      # noqa: BLE001
            log(f"[sc_ledger] 警告：AI 判讀面的輸入整理失敗，這一批沒有 AI 訊號：{type(e).__name__}: {e}")
            ai = AIF.Result(True, AIF.NA_PREFIX + f"程式錯誤（{type(e).__name__}）", ST.cur().ai_face["model"], bool(ST.cur().ai_face["include_in_vote"]))
        else:
            ai = AIF.for_batch(g, series, S, head, cells, cands, chains, today=today, log=log, rec_dir=ai_dir)
    hs = batch_hmm(g, daily, log) if todo else None
    fw = None
    if todo and face_hist is not None:
        try:
            fw = face_hist.weights(start, vote_faces())
        except Exception as e:                                      # noqa: BLE001
            log(f"[sc_ledger] 注意：獨立資訊權重計算失敗（{type(e).__name__}: {e}），這一批用等權")
    shr = {}
    if todo and shr_hist is not None:
        try:
            shr = {h: shr_hist.estimate(start, h) for h in HORIZONS}
        except Exception as e:                                      # noqa: BLE001
            log(f"[sc_ledger] 注意：收縮權重估計失敗（{type(e).__name__}: {e}），這一批 w＝{SHR.W_DEFAULT}")
            shr = {}
    conf = {}
    if todo and rng_hist is not None:                                   # 第五期：區間校準（E）只用到期月 ≤ 起算月的已結算列
        try:
            conf = {h: rng_hist.estimate(start, h) for h in HORIZONS}
        except Exception as e:                                      # noqa: BLE001
            log(f"[sc_ledger] 注意：區間校準估計失敗（{type(e).__name__}: {e}），這一批 E 退回歷史離差")
            conf = {}
    arows = [asset_row(g, series, S, tmap, sid, h, r, head, lowbase_fn, ai, daily, hs, fw, shr.get(h), conf.get(h)) for h, sid, r in todo]
    erows = event_rows(S, tmap, head, ai)
    binfo = dict(id=head["batch"], asof=S["asof"], start=start, created=head["created"], n_assets=len(arows), n_events=len(erows),
                 settings_version=head["settings_version"], ai=ai.batch_info())
    return binfo, arows, erows


# ───────────────────────── 到期對答案 ─────────────────────────

def _okj(j, actual_cls):
    return NA_T if j == NONE else OK_T if j == actual_cls else BAD_T


def diag_asset(row, actual, act_cls, chain_hit, events_txt="", fm=None):
    """回 (代碼清單, 白話清單)。多個成立時全部列出。fm＝FLAT_MISS 的倍數（該列建立時那一版的 [ledger].flat_miss_k；None＝目前生效的）。"""
    fm = _rule("flat_miss_k") if fm is None else fm
    codes, txt = [], []
    faces = list(FACES) + ([AI_FACE] if row.get("j_ai") is not None else [])    # AI 判讀面開啟的列：第五面也算進「哪一面對」
    nf = "五面" if len(faces) == 5 else "四面"
    oks = {k: _okj(row[f"j_{k}"], act_cls) for k, _ in faces}
    right = row["comp"] == act_cls
    if right:
        codes.append("OK")
        txt.append("綜合判斷對")
    else:
        good = [nm for k, nm in faces if oks[k] == OK_T]
        if good:
            codes.append("FACE_SPLIT")
            txt.append(f"綜合判斷錯，但{'、'.join(good)}判對：投票方式或權重的問題"
                       + ("（AI 判讀面這一列沒有參加投票）" if oks.get("ai") == OK_T and row.get("ai_vote") != "是" else ""))
        else:
            codes.append("ALL_WRONG")
            sig = [nm for k, nm in faces if oks[k] != NA_T]
            txt.append((f"有訊號的{'、'.join(sig)}全部判錯" if sig else f"{nf}都沒有訊號（綜合記為持平），實際是{act_cls}")
                       + f"：{nf}都沒看到" + (f"；期間內事件衝擊有記錄的事件：{events_txt}" if events_txt else ""))
    if oks["chain"] == BAD_T and chain_hit == "否":
        codes.append("CHAIN_BROKEN")
        txt.append(f"產業鏈面判錯，它依賴的「{row.get('chain_event')}」到期時沒有發生：傳導鏈在那一步斷了")
    band = row.get("band")
    if row["comp"] == FLAT and act_cls in (UP, DOWN) and band is not None and abs(actual - (row.get("band_c") or 0.0)) < fm * band:
        codes.append("FLAT_MISS")
        txt.append(f"預測持平但實際{act_cls} {_sg(actual)}%，只超出持平帶一點（|實際| 小於 {fm} 倍持平帶 {fm * band:.2f}%）：幅度判斷偏保守")
    elif row["comp"] in (UP, DOWN) and act_cls == FLAT:
        codes.append("FLAT_MISS")
        txt.append(f"預測{row['comp']}但實際持平（{_sg(actual)}%）：幅度高估")
    if right and row.get("lo") is not None and row.get("hi") is not None and not (row["lo"] <= actual <= row["hi"]):
        codes.append("MAG_ONLY")
        txt.append(f"方向對，但實際 {_sg(actual)}% 落在 80% 結果區間 {_sg(row['lo'])}～{_sg(row['hi'])}% 外：幅度錯")
    return codes, txt, oks


def diag_event(group, happened, up_alive, after=""):
    if group == G_MORE:
        if happened:
            return "OK", "比平常更可能，也真的發生了"
        if not up_alive:
            return "CHAIN_BROKEN", f"比平常更可能但沒有發生，前導事件「{after}」到期時已不成立：傳導鏈在前一步就斷了"
        return "TOO_EARLY_OR_WRONG", f"比平常更可能但沒有發生，前導事件「{after}」到期時仍成立：可能還沒傳導到，或推論錯了"
    if group == G_LESS:
        return ("MISSED", "比平常更不可能但發生了：漏看") if happened else ("OK", "比平常更不可能，也真的沒有發生")
    return "NA", (f"{group}，不判對錯（只計 Brier）" if _is_near(group) else "沒有機率資料，不判對錯")


def _mask(g, series, t):
    """scenario.py 自己的觸發判斷（_masks：chains.transform＋trigger_mask，未完成的當月不算）。"""
    return SC._masks(g, series, [t], g.end)[:, 0]


def _events_between(ev_list, a, b):
    """事件衝擊有記錄、日期在 (a 月, b 月] 的事件。"""
    return "、".join(f"{n}（{d}）" for d, n in ev_list if a < d[:7] <= b)


def brier3(p, act):
    """多類 Brier：Σ(機率÷100 − 實際 0／1)²（漲、持平、跌三類加總），4 位小數。機率缺 → None。"""
    if p is None or any(x is None for x in p):
        return None
    return round(sum((x / 100 - (1.0 if c == act else 0.0)) ** 2 for x, c in zip(p, CLASSES)), 4)


def _ver_ctx(ver, series, cache, log=print):
    """某一版設定的 (觸發代碼 → 定義, 設定物件)：到期對答案用該列建立時那一版（空白＝設定檔上線前＝程式預設）；
    history 查不到就用目前生效的並記一行注意。"""
    ver = ver or ""
    if ver not in cache:
        st = ST.for_version(ver)
        if st is None:
            log(f"[sc_ledger] 注意：找不到設定版本 {ver} 的紀錄（data/settings/history/{ver}.json），這個版本的列用目前生效的設定對答案")
            st = ST.cur()
        cache[ver] = ({t["id"]: dict(t) for t in st.triggers if t["sid"] in series}, st)
    return cache[ver]


def settle_asset(row, g, series, tmap, ev_list, today, st=None):
    """到期月份的資料可用時結算（同一個 chains.forward，第 T 個月的值變成有限值就是資料到了）。已結算不重算。回傳有沒有結算。"""
    if row["status"] == DONE or row["sid"] not in series or row["sid"] not in g.arr or row["start"] not in g.pos:
        return False
    T = g.pos[row["start"]]
    f = CH.forward(g, row["sid"], row["h"], series[row["sid"]]["kind"])
    if T >= len(f) or not np.isfinite(f[T]):
        return False
    actual = _r2(f[T])
    act = cls(actual, row["band"], row.get("band_c") or 0.0)
    if act == NONE:
        return False
    chain_hit = None
    if row["j_chain"] != NONE and tmap.get(row.get("chain_trigger")):
        m = _mask(g, series, tmap[row["chain_trigger"]])
        chain_hit = "是" if m[T + 1:T + 1 + row["h"]].any() else "否"
    codes, txt, oks = diag_asset(row, actual, act, chain_hit, _events_between(ev_list, row["start"], row["due"]),
                                 fm=_rule("flat_miss_k", st) if st is not None else None)
    cpb = brier3((row.get("cp_up"), row.get("cp_flat"), row.get("cp_down")), act)
    row.update(status=DONE, settled_on=today.isoformat(), actual=actual, actual_cls=act, comp_ok=OK_T if row["comp"] == act else BAD_T,
               cp_ok=_okj(row.get("cp_j", NONE), act), cp_brier=cpb,
               mag_ok=OK_T if row["mag"] == act else BAD_T, mag_err=_r2(actual - row["pred"]) if row.get("pred") is not None else None,
               in_band=None if row.get("lo") is None or row.get("hi") is None else ("是" if row["lo"] <= actual <= row["hi"] else "否"),
               ok_macro=oks["macro"], ok_chain=oks["chain"], ok_analog=oks["analog"], ok_level=oks["level"], chain_hit=chain_hit,
               codes="|".join(codes), diag="；".join(txt))
    if row.get("j_ai") is not None:                                     # AI 判讀面開啟的列才有（關閉＝空白）
        row.update(ok_ai=oks["ai"], ai_brier=brier3((row.get("pu_ai"), row.get("pf_ai"), row.get("pd_ai")), act))
    kind = series[row["sid"]]["kind"]
    row.update(rps=rps3((row.get("cp_up"), row.get("cp_flat"), row.get("cp_down")), act),
               rps_clim=rps3(climate_probs(g, row["sid"], kind, row["h"], T, row["band"], row.get("band_c") or 0.0), act))
    if row.get("sh_sig_hist") is not None:                              # 2026-11-10 以後建立的列才有影子原料
        row.update(shadow_scores(row, g, kind, T, actual, st or ST.cur()))
    if "j_hmm" in row:                                                  # 第二期（2026-11-10）以後建立的列
        row.update(shadow_scores2(row, act))
    if "sh_j_shr" in row:                                               # 第四期（2026-11-10）以後建立的列：收縮後綜合機率的 RPS
        row.update(sh_rps_shr=rps3((row.get("sh_cpu_shr"), row.get("sh_cpf_shr"), row.get("sh_cpd_shr")), act))
    if "rng_method" in row:                                             # 第五期（2026-11-10）以後建立的列：可能範圍與大跌事件
        row.update(range_scores(row, actual))
    return True


def range_scores(row, actual):
    """第五期的結果欄：採用的範圍方法的 80%／50% 是否涵蓋、80% 區間分數、分位數損失；大跌事件（< B 的第 10 百分位）與 Brier。"""
    inb = lambda lo, hi: None if lo is None or hi is None else ("是" if lo <= actual <= hi else "否")     # noqa: E731
    qv = (row.get("rlo80"), row.get("rlo50"), row.get("rhi50"), row.get("rhi80"))
    isc = RR.interval_score(row.get("rlo80"), row.get("rhi80"), actual, 0.2)
    pin = RR.pinball(qv, actual)
    thr = row.get("sh_q10_b")
    crash = None if thr is None else ("是" if actual < thr else "否")
    pc = row.get("p_crash")
    return dict(r_in80=inb(row.get("rlo80"), row.get("rhi80")), r_in50=inb(row.get("rlo50"), row.get("rhi50")),
                r_is80=None if isc is None else round(isc, 4), r_pin=None if pin is None else round(pin, 4), crash=crash,
                crash_brier=None if crash is None or pc is None else round((pc / 100 - (crash == "是")) ** 2, 4))


def shadow_scores2(row, act):
    """第二期的影子成績：狀態面自己的 RPS、狀態面也參加綜合機率（等權）的 RPS、獨立資訊加權綜合機率的 RPS。"""
    trip = lambda k: (row.get(f"pu_{k}"), row.get(f"pf_{k}"), row.get(f"pd_{k}"))   # noqa: E731
    faces = [dict(p=trip(k) if row.get(f"pu_{k}") is not None else None) for k in ("macro", "analog", "level", "hmm")]
    if row.get("ai_vote") == "是" and row.get("pu_ai") is not None:
        faces.append(dict(p=trip("ai")))
    hv = comp_probs(faces)[0]
    return dict(ok_hmm=_okj(row.get("j_hmm") or NONE, act), sh_rps_hmm=rps3(trip("hmm"), act), sh_rps_hmmv=rps3(hv, act),
                sh_rps_pca=rps3((row.get("sh_cpu_pca"), row.get("sh_cpf_pca"), row.get("sh_cpd_pca")), act))


def shadow_cp(row, sig, band, c):
    """用這一列記下的各面預估（總經、歷史類比、位階；AI 判讀面有投票時它自己的機率），在另一組 σ／持平帶／中心下重算綜合機率。
    和 asset_row 同一個 probs3 與 comp_probs（面的順序也相同）：對這一列自己的方法重算，結果和 cp_up／cp_flat／cp_down 一模一樣（自我測試檢查）。"""
    faces = [dict(p=probs3(row.get(f"f_{k}"), sig, band, c)) for k in ("macro", "analog", "level")]
    if row.get("ai_vote") == "是" and row.get("pu_ai") is not None:
        faces.append(dict(p=(row["pu_ai"], row["pf_ai"], row["pd_ai"])))
    return comp_probs(faces)[0]


def shadow_scores(row, g, kind, T, actual, st):
    """四組方法（中心 0／中位數 × 歷史 σ／GARCH σ）的影子成績：綜合機率 RPS、氣候基準 RPS、80% 區間是否涵蓋。
    原料是建批時記下的 sh_*（時點資料）；GARCH 失敗的列，GARCH 組退回歷史 σ（和開關打開時的行為相同）。"""
    fk = _rule("flat_k", st)
    sh, sg, med = row["sh_sig_hist"], row.get("sh_sig_garch"), row.get("sh_med")
    out = {}
    for key, cm, vm in SH_VARIANTS:
        sig = sg if vm == "garch" and sg is not None else sh
        c = med if cm == "normal" and med is not None else 0.0
        band = _r2(fk * sig)
        act = cls(actual, band, c)
        out[f"sh_rps_{key}"] = rps3(shadow_cp(row, sig, band, c), act)
        out[f"sh_rpsc_{key}"] = rps3(climate_probs(g, row["sid"], kind, row["h"], T, band, c), act)
    d10, d90 = outcome_spread(g, row["sid"], kind, row["h"], T)
    pred = row.get("pred")
    for key, q in (("h", None), ("g", (sg / sh) if sg is not None and sh else None)):
        a, b = _spread_for(d10, d90, q)
        out[f"sh_in80_{key}"] = None if pred is None or a is None else ("是" if _r2(pred + a) <= actual <= _r2(pred + b) else "否")
    return out


def settle_event(row, g, series, tmap, today):
    if row["status"] == DONE or row["start"] not in g.pos:
        return False
    t = tmap.get(row.get("trigger"))
    if not t:
        return False
    T, H = g.pos[row["start"]], row["H"]
    if g.end < T + H:
        return False
    vals = CH.transform(g, t["sid"], t["op"], series[t["sid"]]["kind"])
    if vals is None or not np.isfinite(vals[T + H]):
        return False                                                    # 到期月份的資料還沒到
    m = _mask(g, series, t)
    win = m[T + 1:T + H + 1]
    happened = bool(win.any())
    hit_month = g.months[T + 1 + int(np.argmax(win))] if happened else None
    ut = tmap.get(row.get("after_trigger"))
    up_alive = None
    if ut:
        um = _mask(g, series, ut)
        up_alive = bool(um[max(0, T + H - CH.GAP):T + H + 1].any())
    y = 1.0 if happened else 0.0
    code, txt = diag_event(row["group"], happened, up_alive if up_alive is not None else True, row.get("after") or "")
    row.update(status=DONE, settled_on=today.isoformat(), happened="是" if happened else "否", hit_month=hit_month,
               brier=round((row["prob"] / 100 - y) ** 2, 4) if row.get("prob") is not None else None,
               brier_base=round((row["base"] / 100 - y) ** 2, 4) if row.get("base") is not None else None,
               up_alive=None if up_alive is None else ("是" if up_alive else "否"), codes=code, diag=txt)
    return True


# ───────────────────────── 統計 ─────────────────────────

def _rate(a, b):
    return _r2(100 * a / b) if b else None


def _mean(v):
    return _r2(sum(v) / len(v)) if v else None


def has_ai(led):
    """帳本裡有沒有 AI 判讀面開啟時建立的列（有才在統計加 AI 判讀面那幾列、規則表加 AI 的規則；從來沒開過時產出和沒有這一面時相同）。"""
    return any(r.get("ai_status") not in (None, "", AIF.OFF) for r in led.get("assets") or [])


def has_hmm(led):
    """帳本裡有沒有狀態面開啟（只記錄或投票）時建立的列（有才在統計最後面加狀態面那幾列；從來沒開過時產出不變）。"""
    return any(r.get("hmm_on") in (HMM_REC, HMM_VOTE) for r in led.get("assets") or [])


def stats_rows(led):
    """scenario_stats.csv 的列：先是「全部」一份（原本的列，位置不變），再依設定版本（帳本裡出現的順序）各一份；最後一欄＝設定版本。
    帳本有 AI 判讀面的列時，每一份最後面多 3 列（AI 判讀面 3／6／12 個月；加在最後面，原本的列位置不動）。"""
    wa = has_ai(led)
    nb = len(BASE_STATS_COLS)
    tag = lambda row, v: row[:nb] + [v] + row[nb:]          # noqa: E731  設定版本放在原本的最後一欄，2026-11-10 的 RPS 四欄接在它後面
    out = [tag(row, STATS_ALL) for row in _stats_block(led, with_ai=wa)]
    vers = []
    for r in (led.get("assets") or []) + (led.get("events") or []):
        v = r.get("settings_version") or ""
        if v not in vers:
            vers.append(v)
    for v in vers:
        sub = dict(led, assets=[r for r in led.get("assets") or [] if (r.get("settings_version") or "") == v],
                   events=[r for r in led.get("events") or [] if (r.get("settings_version") or "") == v])
        out += [tag(row, v or LEGACY_VERSION) for row in _stats_block(sub, ST.for_version(v) or ST.cur(), with_ai=wa)]
    return out


def _face_stats(A, objs):
    """資產推演的統計列：每個期間 × 每個對象（STAT_OBJS 或 AI 判讀面）一列。"""
    out = []
    for h in HORIZONS:
        allh = [r for r in A if r["h"] == h]
        done = [r for r in allh if r["status"] == DONE]
        for key, nm in objs:
            pkey = None                                    # 這個對象有三類機率時，機率欄的字首
            if key == "comp":
                rs, pk, ok_k, err = done, "comp", "comp_ok", lambda r: r.get("mag_err")
            elif key == "cprob":
                rs, pk, ok_k, err, pkey = [r for r in done if r.get("cp_j", NONE) != NONE], "cp_j", "cp_ok", (lambda r: None), "cp"
            elif key == "hmm":
                rs = [r for r in done if r.get("j_hmm") not in (NONE, None)]
                pk, ok_k, pkey = "j_hmm", "ok_hmm", "hmm"
                err = lambda r: None if r.get("f_hmm") is None else _r2(r["actual"] - r["f_hmm"])     # noqa: E731
            elif key == "mag":
                rs, pk, ok_k, err, pkey = done, "mag", "mag_ok", (lambda r: r.get("mag_err")), "mag"
            else:
                rs = [r for r in done if r.get(f"j_{key}") not in (NONE, None)]
                pk, ok_k = f"j_{key}", f"ok_{key}"
                err = (lambda r, k=key: None if r.get(f"f_{k}") is None else _r2(r["actual"] - r[f"f_{k}"])) if key not in ("chain", "ai") else (lambda r: None)
                pkey = key if key != "chain" else None
            n = len(rs)
            hit = sum(1 for r in rs if r[ok_k] == OK_T)
            maj = _rate(max((sum(1 for r in rs if r["actual_cls"] == c) for c in CLASSES), default=0), n)
            hr = _rate(hit, n)
            conf = [sum(1 for r in rs if r[pk] == a and r["actual_cls"] == b) for a in CLASSES for b in CLASSES]
            errs = [e for e in (err(r) for r in rs) if e is not None]
            band = _rate(sum(1 for r in rs if r.get("in_band") == "是"), sum(1 for r in rs if r.get("in_band") in ("是", "否"))) \
                if key in ("comp", "mag") else None
            if pkey == "cp":
                trip = lambda r: (r.get("cp_up"), r.get("cp_flat"), r.get("cp_down"))   # noqa: E731
            elif pkey:
                trip = lambda r, k=pkey: (r.get(f"pu_{k}"), r.get(f"pf_{k}"), r.get(f"pd_{k}"))   # noqa: E731
            bs = [b for b in (brier3(trip(r), r["actual_cls"]) for r in rs) if b is not None] if pkey else []
            brier = round(sum(bs) / len(bs), 4) if bs else None
            # RPS 與氣候基準（2026-11-10）：有三類機率、而且到期時算過氣候基準的列
            rp = [(rps3(trip(r), r["actual_cls"]), r.get("rps_clim")) for r in rs] if pkey else []
            rp = [(a, b) for a, b in rp if a is not None and b is not None]
            ra, rc = (sum(a for a, _ in rp) / len(rp), sum(b for _, b in rp) / len(rp)) if rp else (None, None)
            extra = [None if ra is None else round(ra, 4), None if rc is None else round(rc, 4),
                     None if ra is None or not rc else round(1 - ra / rc, 4), round(n / h, 1) if n else None]
            out.append(["資產推演", f"{h} 個月", nm, n, hit, hr, 33.33 if n else None, maj,
                        _r2(hr - maj) if hr is not None and maj is not None else None] + conf
                       + [_mean(errs), _mean([abs(e) for e in errs]), band, brier, BRIER_UNIFORM if bs else None,
                          None, None, None, None, None, len(allh), len(done),
                          "判定數 < 30 勿過度解讀" if n < 30 else ""] + extra)
    return out


def _stats_block(led, st=None, with_ai=False):
    """一份統計（固定順序：資產 3／6／12 × 七個對象 → 事件 6／12 → 問題代碼 → （with_ai）AI 判讀面 3／6／12）。值是原始型別；欄＝BASE_STATS_COLS。
    st＝代碼說明用哪一版的規則數字。"""
    out = []
    A, E = led.get("assets") or [], led.get("events") or []
    out += _face_stats(A, STAT_OBJS)
    for H in EV_HORIZONS:
        allh = [r for r in E if r["H"] == H]
        done = [r for r in allh if r["status"] == DONE]
        jd = [r for r in done if r["group"] in (G_MORE, G_LESS)]
        hit = sum(1 for r in jd if r["codes"] == "OK")
        sc = [r for r in done if r.get("brier") is not None and r.get("brier_base") is not None]
        b, bb = (sum(r["brier"] for r in sc) / len(sc), sum(r["brier_base"] for r in sc) / len(sc)) if sc else (None, None)
        out.append(["事件推演", f"{H} 個月", "事件（比平常更可能／更不可能才判對錯）", len(jd), hit, _rate(hit, len(jd)), None, None, None]
                   + [None] * 9 + [None, None, None, None, None, _rate(sum(1 for r in sc if r["happened"] == "是"), len(sc)),
                                   _mean([r["prob"] for r in sc]), None if b is None else round(b, 4), None if bb is None else round(bb, 4),
                                   None if b is None or not bb else _r2(1 - b / bb), len(allh), len(done),
                                   "判定數 < 30 勿過度解讀" if len(jd) < 30 else ""] + [None] * len(METHOD_STATS_COLS))
    for blk, rows, codes in (("問題代碼（資產推演）", A, asset_codes(st)), ("問題代碼（事件推演）", E, event_codes(st))):
        done = [r for r in rows if r["status"] == DONE]
        for code, desc in codes.items():
            k = sum(1 for r in done if code in (r.get("codes") or "").split("|"))
            out.append([blk, "全部", f"{code}：{desc}", k] + [None] * (len(BASE_STATS_COLS) - 7) + [None, len(done), ""] + [None] * len(METHOD_STATS_COLS))
    if with_ai:
        out += _face_stats(A, (AI_FACE,))
    if has_hmm(led):
        out += _face_stats(A, (HMM_FACE,))
    return out


# ───────────────────────── 規則與欄位說明（單一來源） ─────────────────────────

def _L(a, b=None, cols=None, tab="資產"):
    """規則表「輸出到哪一欄」：由欄位常數算欄字母（欄位順序改了也不會寫錯）。"""
    keys = [c[0] for c in (cols or ASSET_COLS)]
    la = FC._col(keys.index(a))
    return f"{tab}!{la}" if b is None else f"{tab}!{la}～{FC._col(keys.index(b))}"


def rules_rows(st=None, with_ai=None):
    """規則表（scenario_rules.csv、每週 xlsx 的規則分頁）：數字依設定版本填入（_rp）；最後一欄＝這份規則對應的設定版本。
    with_ai＝加上 AI 判讀面的規則（AI-1～AI-4，接在最後面）；None＝目前設定開著 AI 判讀面才加（帳本有 AI 列時呼叫端傳 True）。"""
    st = st or ST.cur()
    if with_ai is None:
        with_ai = bool(st.ai_face.get("enabled"))
    P = _rp(st)
    v = VERSION
    R = [
        ["SC-0", "批次", "建批節奏", "每個新的資料月份（沙盤推演的 asof）建一批，編號 SC-<資料月份>；同一個月份重跑不重複建。預測欄位寫入後永不修改，結果欄位到期才寫。",
         "每月一批", "是", "資產!B、事件!B", "沙盤推演的模型數字只在資料月份換月時變", v],
        ["SC-1", "持平帶", "σ_h 與持平帶", "σ_h＝該資產到起算月為止已經知道結果的所有 h 個月報酬（chains.forward，和模型目標同一個定義與序列；t ≤ 起算月−h−lag）的樣本標準差；"
         "持平帶＝{K}×σ_h（σ_h 先取 2 位小數）。實際報酬 > +持平帶 → 漲；< −持平帶 → 跌；其餘（含剛好等於邊界）→ 持平。", "{K}；σ_h 至少 24 個樣本", "是",
         _L("sigma", "band") + "、" + _L("actual_cls"), "{THIRD}", v],
        ["SC-2", "分類", "機率制判斷（{TH}% 規則）", "總經、歷史類比、位階三面與幅度推演：預估值是「條件平均」，直接套持平帶幾乎都會落在帶內、判成持平，"
         "所以改成假設實際報酬 ~ 常態（平均＝該面預估值 m、標準差＝σ_h），P漲＝P(r > +帶)＝1−Φ((帶−m)/σ_h)、P跌＝P(r < −帶)＝Φ((−帶−m)/σ_h)、P持平＝100−P漲−P跌"
         "（%，2 位小數）。P漲 ≥ {TH}% → 漲；P跌 ≥ {TH}% → 跌；否則持平。{M0}；帶＝{K}σ_h 時，P漲 ≥ {TH}% 等於 m ≥ 約 {M}σ_h"
         "（1−Φ({K}−{M})≈{TH}%），跌的一側對稱。常態只是近似，報酬的厚尾與偏態會讓機率失準。", "{TH}%；常態；約 {M}σ_h", "是",
         "各面 P漲／P持平／P跌與判斷、" + _L("pu_mag", "mag"), "", v],
        ["F-1", "四面", "總經面", "預估＝平常＋校準後的模型超額（{NT} 個總經訊號的 ridge 迴歸，沙盤推演的 cal）；沒有校準值用原始值（ev）並在依據欄註明「未校準」。判斷用 SC-2。",
         "", "是", _L("f_macro", "n_macro"), "沙盤推演：校準斜率＝樣本外實際超額約是模型值的幾倍", v],
        ["F-2", "四面", "產業鏈面", "這個資產（觸發條件用的序列＝它）在傳導鏈「未成立、上游已成立」的節點；3、6 個月另含跨鏈下一波訊號。"
         "取 |機率−平常| 最大者：≥ {G} 個百分點 → 事件方向（觸發條件的比較是 ≥ 為漲、≤ 為跌，從定義讀）；≤ −{G} → 持平（這個方向的大波動比平常更不可能）；其餘 → 無訊號。"
         "3、6 個月用 6 個月內的機率，12 個月用 12 個月內的機率；機率用校準後（往平常收縮），下一波訊號用原始機率。這一面沒有幅度，不給三類機率、不進綜合機率。",
         "差距 {G} 個百分點", "是", _L("f_chain", "chain_base"), "傳導鏈可信度計分板：「更可能」提示實際發生率比平常高幾個百分點", v],
        ["F-3", "四面", "歷史類比面", "預估＝相似時點（亮燈組合和現在重疊 ≥ {SIM} 的歷史月份）之後 h 個月的中位報酬（確切標的的 similar）；"
         "少於 {N} 段 → 無訊號。沒有確切標的的資產用 平常＋相似時點中位超額（沙盤推演的 knn）。只有反向標的（例日圓）時中位數取負號。判斷用 SC-2。",
         "相似度 {SIM}；至少 {N} 段", "是", _L("f_analog", "n_analog"), "targets.py 同口徑", v],
        ["F-4", "四面", "位階面", "預估＝目前 10 年位階所在那一組（五組）的歷史中位報酬（確切標的的 lowbase）；3 個月沿用 6 個月的表（和 targets.py 相同）；"
         "該組少於 {N} 段或沒有位階資料 → 無訊號。只有反向標的時用 targets.py 同一個函式重算原序列。判斷用 SC-2。", "五組；至少 {N} 段", "是",
         _L("f_level", "n_level"), "targets.py 同口徑", v],
        ["V-1", "綜合", "投票", "有訊號的面各投一票，最多票的類別勝出；平手或四面都無訊號 → 持平（判斷原因寫明）。一致度＝勝出票數／有訊號的面數。",
         "", "是", _L("comp", "agree"), "", v],
        ["V-2", "綜合", "綜合機率", "有機率的面（總經、歷史類比、位階中有訊號者）的 P漲、P持平、P跌各自等權平均（2 位小數）；機率判斷套 SC-2 的 {TH}% 規則；"
         "三面都無訊號 → 機率欄空白、機率判斷記無訊號。到期記多類 Brier＝Σ(機率÷100−實際 0／1)²，基準「三類各 1/3」的 Brier 恆為 0.6667。",
         "{TH}%；等權", "是", _L("cp_up", "cp_j") + "、" + _L("cp_ok", "cp_brier"), "", v],
        ["M-1", "綜合", "幅度推演與 80% 結果區間", "預測報酬＝平常＋集成超額（ens_cal；沒有就用 ens 並註明「未校準集成」）；幅度推演分類＝以預測報酬為 m、σ_h 為標準差套 SC-2。"
         "80% 結果區間＝預測報酬＋(歷史 h 個月報酬的第 10 百分位 − 歷史平均)～預測報酬＋(第 90 百分位 − 歷史平均)，歷史和 σ_h 同一份樣本（t ≤ 起算月−h−lag，"
         "numpy 線性內插百分位，差值先取 2 位小數）；理想上約 80% 的實際報酬落在區間內。另記模型平均值區間（平常＋ridge 模型超額自助法第 10／90 百分位），"
         "那是模型平均值的不確定、不是結果區間，不用來對答案。", "第 10／90 百分位", "是", _L("pred", "mhi"), "", v],
        ["R-1", "到期", "對答案", "到期月份（起算月份＋期間；月均價序列再多一個月）的資料可用時，實際報酬＝chains.forward 在起算月的值（第 t 個月月底之後 h 個月的對數報酬×100；"
         "月均價序列從下個月的均價算起）——和模型目標 scenario.py 的 F 同一個函式、同一份序列。實際分類用同一列的持平帶（SC-1）。已結算的列不重算。",
         "", "否", _L("status", "diag"), "", v],
        ["R-2", "到期", "四面對錯", "各面判斷＝實際分類 → 對；不同 → 錯；無訊號 → 不判。產業鏈面有訊號時另記它依賴的事件在起算月之後到 起算月＋期間 內有沒有成立。",
         "", "否", _L("ok_macro", "chain_hit"), "", v],
    ]
    for code, desc in ASSET_CODES.items():
        R.append([f"D-{code}", "診斷", code, desc + "。多個成立時全部列出（代碼以 | 分隔、白話以；分隔）。", "{FM} 個持平帶" if code == "FLAT_MISS" else "",
                  "否", _L("codes", "diag"), "", v])
    R += [
        ["E-1", "事件", "候選", "所有傳導鏈中未成立、上游已成立、有機率與平常的節點；同一個觸發代碼出現在多條鏈只留 |校準後機率−平常| 最大的（和網頁「可能會發生什麼」相同）；"
         "全部記錄，不只網頁顯示的幾個。每個候選 × 6／12 個月各一列。分組：差距 ≥ {G} 比平常更可能、≤ −{G} 比平常更不可能、其餘差距不到 {G} 點。",
         "差距 {G} 個百分點", "是", _L("id", "wait", EVENT_COLS, "事件"), "", v],
        ["E-2", "事件", "對答案", "到期月份的資料可用時：起算月之後到到期月份內，觸發條件（scenario.py 的 _masks）至少一個月成立＝發生；"
         "Brier＝(機率÷100−實際)²，平常 Brier＝(平常÷100−實際)²；前導事件到期月份往前 3 個月內至少一個月成立＝仍成立。", "", "否",
         _L("status", "diag", EVENT_COLS, "事件"), "", v],
    ]
    for code, desc in EVENT_CODES.items():
        R.append([f"ED-{code}", "診斷", code, desc + "。", "", "否", _L("codes", "diag", EVENT_COLS, "事件"), "", v])
    R.append(["S-1", "統計", "命中率與基準", "每個期間 × 對象（綜合判斷（投票）、綜合機率判斷、四面、幅度推演）：判定數、命中率、三類隨機基準 33.33%、"
              "最常見類別基準（已結算列中實際最常見類別的比例）、命中率減最常見類別、3×3 混淆矩陣、平均幅度誤差與平均絕對誤差（實際−預估）、落在 80% 結果區間比例、"
              "有三類機率的對象另算多類 Brier 的平均與「三類各 1/3」基準 Brier（0.6667）；事件：發生率、平均機率、平均 Brier、平常 Brier、"
              "技巧分數＝1−Brier÷平常 Brier。判定數 < 30 註明勿過度解讀。", "", "否", "統計!全部", "", v])
    if with_ai:
        ai = st.ai_face
        A = lambda a, b=None: _L(a, b)   # noqa: E731
        R += [
            ["AI-1", "AI 判讀面", "呼叫與輸入",
             "settings/scenario.toml 的 [ai_face].enabled 為 true 時，每個新的資料月份建批時呼叫一次這台機器已登入的 Claude Code（claude -p，headless；"
             f"模型＝[ai_face].model，目前 {ai['model']}；最多等 {ai['timeout_sec']} 秒）。prompt＝settings/prompts/ai_face.md 填入：資料月份、期間、"
             "每個資產每個期間的持平帶與歷史平均、亮著的訊號、傳導鏈現況（✓◎○）、最像現在的歷史月份、10 年位階、起算月月底以前最近 "
             f"{ai['news_days']} 天的新聞標題（最多 {ai['news_max_items']} 則，重點優先）、從事件庫檢索最像現在的 {ai['rag_events_k']} 個歷史事件"
             "（事件當月亮著的觸發訊號和現在的 Jaccard，同分看事件類別與新聞關鍵字；附之後 3／6／12 個月主要資產的報酬）。不給其他四面的結果。",
             f"每批一次；{ai['model']}", "是", A("pu_ai", "ai_status"), "呼叫紀錄 data/ai_face/<批次>.json（prompt 原文、回傳、耗時、usage、total_cost_usd），只增不改", v],
            ["AI-2", "AI 判讀面", "回答與判斷",
             "AI 對每一格給 P漲／P持平／P跌（加總 100）與一句原因：和不是 100 → 等比例調整（2 位小數）；缺的格 → 無訊號；不認得的資產或期間 → 略過並記警告。"
             "判斷用 SC-2 同一個 {TH}% 規則。呼叫失敗（未登入、逾時、結束碼不是 0、不是 JSON、回報錯誤、缺 structured_output）→ 這一批的 AI 面全部無訊號、"
             "AI 狀態寫「不可用：原因」，其他四面照常；失敗不重試。同一批已有成功紀錄 → 沿用、不再呼叫。",
             "{TH}%", "是", A("pu_ai", "ai_status"), "", v],
            ["AI-3", "AI 判讀面", "投票與綜合機率",
             f"[ai_face].include_in_vote 為 true（目前 {'true' if ai['include_in_vote'] else 'false'}）且 AI 這一格有訊號 → 和其他四面一樣一票（四面都沒有訊號的寫法變成五面），"
             "它的三個機率也納入綜合機率的等權平均（綜合機率面數多 1）；false → 只記錄，不投票、不進綜合機率。AI 面是否參與投票記在每一列。",
             "一票；等權", "是", A("comp", "agree") + "、" + A("cp_up", "cp_n") + "、" + A("ai_vote"), "", v],
            ["AI-4", "AI 判讀面", "到期對答案與統計",
             "到期時 AI 面判斷＝實際分類 → 對；無訊號 → 不判；多類 Brier＝Σ(機率÷100−實際 0／1)²。FACE_SPLIT 與 ALL_WRONG 的「哪一面對」包含 AI 判讀面"
             "（沒有參加投票的列另外註明）。統計每一份最後面多「AI 判讀面」3／6／12 個月三列（命中率、最常見類別基準、混淆矩陣、多類 Brier 與 1/3 基準）。"
             "看它有沒有幫助：同一期間比 AI 判讀面和總經面等的命中率減最常見類別、Brier 是否低於 0.6667 與其他面；判定數 < 30 勿過度解讀。",
             "", "否", A("ok_ai", "ai_brier"), "", v],
        ]
    M = st.methods                                          # 方法開關（2026-11-10）：打開時才加規則列（預設＝現行，規則表和原本相同）
    if M.get("band_center") == "normal":
        R.append(["MX-1", "方法", "持平帶中心（[ledger].band_center = normal）",
                  "持平帶的中心＝這個資產這個期間的歷史 h 個月報酬中位數（和 σ_h 同一份樣本，t ≤ 起算月−h−lag），不是 0：實際 > 中心＋帶 → 漲、< 中心−帶 → 跌；"
                  "各面與幅度推演的 P漲＝P(r > 中心＋帶)、P跌＝P(r < 中心−帶)。中心記在「持平帶中心%」欄；樣本不足時用 0。", "中位數", "是",
                  _L("band_c") + "、" + _L("actual_cls"), "影子欄四組方法都記", v])
    if M.get("vol") == "garch":
        R.append(["MX-2", "方法", "GARCH(1,1) 波動（[vol].model = garch）",
                  "σ_h＝歷史 σ_h × √(GARCH 預測的未來 h 個月變異 ÷ GARCH 長期平均的 h 個月變異)：日線（事件衝擊用的日線，只用起算月月底以前、最近 10 年）優先，"
                  "沒有日線用月報酬；高斯 MLE、ω>0、α,β≥0、α+β<1。持平帶寬度、各面三類機率與 80% 結果區間（離差 × 同一個倍數）都用它。估計失敗退回歷史 σ_h（波動模型欄寫 hist）。",
                  "GARCH(1,1)", "是", _L("sigma", "band") + "、" + _L("vol_model"), "影子欄四組方法都記", v])
    k = st.ledger["flat_k"]
    pf, pu = 100 * (2 * _phi(k) - 1), 100 * (1 - _phi(k))
    third = abs(pf - 100 / 3) < 1
    P = dict(P, THIRD=f"常態下 P(|z| ≤ {P['K']}) ≈ 1/3：漲、持平、跌各約三分之一" if third
             else f"常態下 P(|z| ≤ {P['K']}) ≈ {pf:.0f}%：持平約 {pf:.0f}%、漲與跌各約 {pu:.0f}%",
             M0="m＝0 時三類各約 33%（持平）" if third else f"m＝0 時 P持平 約 {pf:.0f}%、P漲與 P跌 各約 {pu:.0f}%（持平）")
    return [[_tt(c, P) if isinstance(c, str) else c for c in row] + [st.version] for row in R]


def columns_rows(st=None):
    """欄位說明（scenario_columns.csv）：原本的列順序不變；2026-10-17 起加在最後面的欄（設定版本）的說明也放在最後面。"""
    P = _rp(st)
    out, late, ai, meth, meth2, meth3, meth5 = [], [], [], [], [], [], []
    m2 = set(METHOD2_A_PRED + METHOD2_A_RES)
    m3 = set(METHOD3_A_PRED + METHOD3_A_RES)
    m5 = set(METHOD5_A_PRED + METHOD5_A_RES)
    for tab, cols in (("資產", ASSET_COLS), ("事件", EVENT_COLS)):
        for i, (k, head, _f, who, unit, df) in enumerate(cols):
            dst = (ai if k in AI_COL_KEYS[tab] else late if k in LATE_COLS else meth5 if tab == "資產" and k in m5 else meth3 if tab == "資產" and k in m3 else meth2 if tab == "資產" and k in m2
                   else meth if tab == "資產" and k in METHOD_COL_KEYS else out)
            dst.append([f"{tab}!{FC._col(i)}", head, _tt(df, P), unit, "到期對答案" if who.endswith("（到期）") else "推演", who])
    for i, head in enumerate(BASE_STATS_COLS):
        out.append([f"統計!{FC._col(i)}", head, "見規則 S-1", "", "統計", "系統"])
    late.append([f"統計!{FC._col(len(BASE_STATS_COLS))}", STATS_COLS[len(BASE_STATS_COLS)],
                 f"「{STATS_ALL}」＝所有列合計（原本那一份）；其後每個設定版本各一份，只算那個版本建立的列（{LEGACY_VERSION}＝空白版本的列）", "文字", "統計", "系統"])
    for i, head in enumerate(METHOD_STATS_COLS):
        meth.append([f"統計!{FC._col(len(BASE_STATS_COLS) + 1 + i)}", head,
                     ["有三類機率的對象：rps3(該對象的機率, 實際分類) 的平均（綜合判斷（投票）與產業鏈面沒有機率，空白）",
                      "同一批列的氣候基準 RPS 平均（到期時用起算月以前的歷史頻率算）",
                      "1 − RPS ÷ 氣候基準 RPS；> 0＝比「照歷史頻率猜」好",
                      "重疊期間折算：每 h 個月才算一個獨立樣本（資產之間的相關沒有再折算）"][i], "", "統計", "系統"])
    return out + late + ai + meth + meth2 + meth3 + meth5   # 第五期（2026-11-10）的欄放在最最最後； 第四期（2026-11-10）的欄放在最最後；第二期（2026-11-10）的欄再放在最後；AI 判讀面的欄（2026-10-17 第二部分）再放在設定版本那幾列之後；方法升級的欄（2026-11-10）放最後：舊列的位置都不動


# ───────────────────────── 帳本與 CSV ─────────────────────────

def _fmt(f, v):
    if v is None or v == "":
        return ""
    if f == "f2":
        return f"{float(v):.2f}"
    if f == "int":
        return str(int(v))
    return str(v)


def _stat_fmt(i, v):
    if v is None or v == "":
        return ""
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return f"{v:.4f}".rstrip("0").rstrip(".") if "Brier" in STATS_COLS[i] or "RPS" in STATS_COLS[i] else f"{v:.2f}"
    return str(v)


def assets_csv_text(led):
    return FC._csv([c[1] for c in ASSET_COLS], ([_fmt(c[2], r.get(c[0])) for c in ASSET_COLS] for r in led["assets"]))


def events_csv_text(led):
    return FC._csv([c[1] for c in EVENT_COLS], ([_fmt(c[2], r.get(c[0])) for c in EVENT_COLS] for r in led["events"]))


def stats_csv_text(led):
    return FC._csv(STATS_COLS, ([_stat_fmt(i, v) for i, v in enumerate(row)] for row in stats_rows(led)))


RULES_HEADER = FC.RULES_HEADER + ["設定版本"]          # 2026-10-17 起最後面加一欄：這份規則對應的設定版本


def rules_csv_text(with_ai=None):
    return FC._csv(RULES_HEADER, rules_rows(with_ai=with_ai))


def columns_csv_text():
    return FC._csv(FC.COLUMNS_HEADER, columns_rows())


def _load_ledger(path):
    if not path.exists():
        # 帳本不見但備份還在＝有東西出錯了：不能默默重建（會換掉已記錄的推演），要人工把 ledger.prev.json 改回來
        if path.with_name("ledger.prev.json").exists():
            raise FileNotFoundError(f"{path} 不見了但 ledger.prev.json 還在：請確認後把備份改名回 ledger.json，不自動重建")
        return dict(version=VERSION, batches=[], assets=[], events=[])
    led = json.loads(path.read_text(encoding="utf-8"))     # 壞檔就讓它報錯：不能在壞檔上覆寫
    if not all(isinstance(led.get(k), list) for k in ("batches", "assets", "events")):
        raise ValueError(f"{path} 格式不對（沒有 batches／assets／events）")
    return led


def _write_ledger(path, led):
    if path.exists():
        shutil.copy2(path, path.with_name("ledger.prev.json"))
    head = json.dumps({k: v for k, v in led.items() if k not in ("assets", "events")}, ensure_ascii=False, separators=(",", ":"))
    rows = lambda key: ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in led[key])   # noqa: E731
    FC._atomic_write(path, head[:-1] + ',"assets":[\n' + rows("assets") + '\n],"events":[\n' + rows("events") + "\n]}\n")


def check_append_only(old, led):
    """寫檔前的最後防線：舊列的預測欄位一個字都不能變、列的位置不能動；已結算的列連結果欄位也不能變；批次清單只能在後面加。"""
    if led["batches"][:len(old["batches"])] != old["batches"]:
        raise RuntimeError("沙盤推演帳本的批次清單被改動，拒絕寫入")
    for bid, v in (old.get("chains") or {}).items():
        if (led.get("chains") or {}).get(bid) != v:
            raise RuntimeError(f"沙盤推演帳本的傳導鏈現況（{bid}）被改動，拒絕寫入")
    for key, pred, res in (("assets", A_PRED + list(A_EXTRA), A_RES), ("events", E_PRED + list(E_EXTRA), E_RES)):
        o_rows, n_rows = old[key], led[key]
        if len(n_rows) < len(o_rows):
            raise RuntimeError(f"沙盤推演帳本 {key} 列數變少，拒絕寫入")
        for i, o in enumerate(o_rows):
            r = n_rows[i]
            for k in pred:
                if k in FILL_ONCE and not o.get(k):
                    continue                                    # 舊列沒有（空的）才允許補一次；補了之後就不能再改
                if o.get(k) != r.get(k):
                    raise RuntimeError(f"沙盤推演帳本 {key} 第 {i + 1} 列（{o.get('id')}）的 {k} 被改動，拒絕寫入")
            if o.get("status") == DONE and any(o.get(k) != r.get(k) for k in res):
                raise RuntimeError(f"沙盤推演帳本 {key} 第 {i + 1} 列（{o.get('id')}）已結算卻被改動，拒絕寫入")


def _csv_ids(path):
    if not path.exists():
        return None
    rd = csv.reader(io.StringIO(path.read_text(encoding="utf-8")))
    next(rd, None)
    return [x[0] for x in rd if x]


def clim_fn(g, series):
    """收縮的歷史列沒有記氣候機率時重算（只用那一列起算月以前的資料：hist_h 只取 ≤ 起算月 − h − lag）。"""
    def f(r):
        sid = r.get("sid")
        if sid not in series or sid not in g.arr or r.get("start") not in g.pos or r.get("band") is None:
            return None
        return climate_probs(g, sid, series[sid]["kind"], r["h"], g.pos[r["start"]], r["band"], r.get("band_c") or 0.0)
    return f


def update(g, series, scen, cascade, today, dirpath, log=print, lowbase_fn=None, ai_dir=None, daily_fn=None, face_sig=None, shr_path=None, rng_path=None):
    """主流程：（新資料月份時）建一批 → 到期對答案 → 寫帳本與五份 CSV。scen＝None 時只對答案。
    daily_fn＝讀 GARCH 日線的函式（只在要建新批時呼叫；None＝GARCH 一律用月報酬，自我測試用）。"""
    dirpath.mkdir(parents=True, exist_ok=True)
    trig = PB._triggers(series)
    tmap = {t["id"]: t for t in trig}
    ev_list = sorted((e["date"], e["name"]) for e in (cascade or {}).get("events", []) if e.get("date"))
    with FC._flock(dirpath / ".lock"):
        lp = dirpath / "ledger.json"
        led = _load_ledger(lp)
        old = copy.deepcopy(led)
        new_batch = None
        if scen and scen.get("asof") and scen.get("assets"):
            bid = f"SC-{scen['asof']}"
            if bid not in {b["id"] for b in led["batches"]}:
                daily = None
                if daily_fn is not None:
                    try:
                        daily = daily_fn()
                    except Exception as e:                      # noqa: BLE001  日線讀不到：GARCH 改用月報酬，其他照常
                        log(f"[sc_ledger] 注意：GARCH 日線讀取失敗（{type(e).__name__}），改用月報酬")
                fh = None
                try:
                    if face_sig is not None:
                        fh = FCR.load(face_sig, ledger_rows=led["assets"], log=log)        # 獨立資訊權重的歷史：重播的各面訊號＋帳本已建立的列
                except Exception as e:                          # noqa: BLE001
                    log(f"[sc_ledger] 注意：各面訊號的歷史讀不到（{type(e).__name__}），投票權重的影子空白")
                shh = None
                if shr_path is not None:                        # 收縮的歷史：重播 base 的列＋帳本已結算的列；缺檔 → 警告、w＝0.5（不讓建批失敗）
                    try:
                        shh, _w = SHR.load(shr_path, ledger_rows=led["assets"], clim_fn=clim_fn(g, series), log=log)
                    except Exception as e:                      # noqa: BLE001
                        log(f"[sc_ledger] 警告：收縮的歷史讀不到（{type(e).__name__}），這一批 w＝{SHR.W_DEFAULT}")
                rh = None
                if rng_path is not None:                        # 區間校準（E，第五期）的歷史：同一份重播 base 的列＋帳本已結算的列；缺檔 → 警告、E 退回
                    try:
                        rh, _w = RR.load(rng_path, ledger_rows=led["assets"], log=log)
                    except Exception as e:                      # noqa: BLE001
                        log(f"[sc_ledger] 警告：區間校準的歷史讀不到（{type(e).__name__}），這一批 E 退回歷史離差")
                binfo, arows, erows = make_batch(g, series, scen, tmap, today, log=log, lowbase_fn=lowbase_fn, ai_dir=ai_dir, daily=daily, face_hist=fh,
                                                 shr_hist=shh, rng_hist=rh)
                if arows:
                    led["batches"].append(binfo)
                    led["assets"].extend(arows)
                    led["events"].extend(erows)
                    new_batch = binfo
        nf, nc = _fill_flows(led, scen) if scen and scen.get("asof") and scen.get("paths") else (0, 0)
        vc = {}
        ctx = lambda r: _ver_ctx(r.get("settings_version"), series, vc, log)   # noqa: E731
        sa = sum(settle_asset(r, g, series, ctx(r)[0], ev_list, today, ctx(r)[1]) for r in led["assets"] if r["status"] != DONE)
        se = sum(settle_event(r, g, series, ctx(r)[0], today) for r in led["events"] if r["status"] != DONE)
        check_append_only(old, led)
        # CSV 只能在最後新增列：舊檔的編號欄必須是新內容的前段（寫帳本之前先檢查，免得帳本寫了、CSV 卡住）
        for name, rows in (("scenario_assets.csv", led["assets"]), ("scenario_events.csv", led["events"])):
            ids = _csv_ids(dirpath / name)
            if ids is not None and ids != [r["id"] for r in rows][:len(ids)]:
                raise RuntimeError(f"{name} 的舊列會被改動（只能在最後新增），拒絕寫入")
        if new_batch or sa or se or nf or nc or not lp.exists():
            led["version"] = VERSION
            led["updated"] = dt.datetime.now(TPE).isoformat(timespec="seconds")
            _write_ledger(lp, led)
        for name, body in (("scenario_assets.csv", assets_csv_text(led)), ("scenario_events.csv", events_csv_text(led)),
                           ("scenario_stats.csv", stats_csv_text(led)), ("scenario_rules.csv", rules_csv_text(True if has_ai(led) else None)),
                           ("scenario_columns.csv", columns_csv_text())):
            f = dirpath / name
            if not f.exists() or f.read_text(encoding="utf-8") != body:
                FC._atomic_write(f, body)
        write_simple(dirpath, led, log=log)         # 簡表（xlsx）：每次都重產（內容沒變不重寫）；出錯只記警告，不影響上面已寫好的帳本與 CSV
    log(f"[sc_ledger] 帳本 {len(led['batches'])} 批、資產推演 {len(led['assets'])} 列、事件推演 {len(led['events'])} 列"
        + (f"（新增 {new_batch['id']}：資產 {new_batch['n_assets']}、事件 {new_batch['n_events']}）" if new_batch else "（本次沒有新批）")
        + f"；本次到期對答案 資產 {sa}、事件 {se}" + (f"；補流程 事件 {nf}、傳導鏈現況 {nc}" if nf or nc else ""))
    return dict(led=led, new_batch=new_batch, settled_assets=sa, settled_events=se)


METHODS_CARD = "methods_card.json"


def methods_card(path, log=print):
    """網頁「方法成績」小卡的資料（gfd/replay.py 寫的 data/replay/methods_card.json）。不存在 → None；壞檔只記注意。"""
    if not path.exists():
        return None
    try:
        card = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(card, dict) or not isinstance(card.get("rows"), list):
            raise ValueError("沒有 rows")
        return card
    except (OSError, ValueError) as e:
        log(f"[sc_ledger] 注意：方法成績 {path.name} 讀不到（{e}），網頁不顯示這張卡")
        return None


RANGE_NOTE_B = "範圍＝這個資產歷史上常見的漲跌範圍，不會隨最近的情況調寬調窄（試過，反而更不準）。標「風險比平常高」時要打折看：過去這種時候約十次只有六到七次落在範圍內，標「低」約八到九次。高風險多半出現在 2008、2020、2022 這類全面動盪的時候。"


def range_live(g, series, scen, led, log=print, rng_path=None, daily=None):
    """網頁「可能範圍」卡（第五期）：現在（最後一個完整月月底）每個資產 × 3／6／12 個月的範圍與風險，和建批同一個 range_ctx。
    方向（綜合判斷、綜合機率）取帳本最新一批同資產同期間的列（降為點開後的細節）。只在 [range].method ≠ off 時呼叫。"""
    st = ST.cur()
    m, show = st.methods.get("range"), bool(st.methods.get("risk_show"))
    start = g.months[g.end]
    T = g.end
    if daily is None:
        daily = load_daily(log=log)
    rh, _w = RR.load(rng_path, ledger_rows=led["assets"], log=log) if m == "E" else (None, None)
    last = led["batches"][-1]["id"] if led["batches"] else None
    lrows = {(r["sid"], r["h"]): r for r in led["assets"] if r["batch"] == last}
    rows = []
    for h in HORIZONS:
        recs = {r["sid"]: r for r in (scen.get("assets") or {}).get(str(h)) or []}
        conf = rh.estimate(start, h) if rh is not None else None
        for sid in _universe(scen):
            r = recs.get(sid)
            if r is None or sid not in series or sid not in g.arr:
                continue
            kind = series[sid]["kind"]
            sig0, _n = sigma_h(g, sid, kind, h, T)
            sh = _r2(sig0)
            bc = dict(sh_sig_hist=sh, sh_sig_garch=None, q=None)
            if m == "C" and sig0 is not None:                             # GARCH 只在採用 C 時才估（每次排程都估 31 個資產太久）
                bc = dict(band_ctx(g, series, sid, h, start, daily=daily), q=None)
            cal = r.get("ens_cal") is not None
            ens = r.get("ens_cal") if cal else r.get("ens")
            pred = _r2(r["base"] + ens) if r.get("base") is not None and ens is not None else None
            x = range_ctx(g, series, sid, h, T, pred, bc, daily, conf, st)
            lr = lrows.get((sid, h)) or {}
            rows.append(dict(sid=sid, name=r.get("name") or series[sid].get("name"), h=h, lo80=x["rlo80"], hi80=x["rhi80"], lo50=x["rlo50"], hi50=x["rhi50"],
                             risk=x["risk_lvl"] if show else None, ratio=x["risk_ratio"] if show else None,
                             mult=RR.vol_target(x["risk_ratio"]) if show else None, p_crash=x["p_crash"] if show else None,
                             comp=lr.get("comp"), cp_j=lr.get("cp_j"), cp=[lr.get("cp_up"), lr.get("cp_flat"), lr.get("cp_down")] if lr else None))
    return dict(method=m, method_name=RR.NAMES.get(m, m), risk_shown=show, start=start, batch=last, rows=rows,
                note=RANGE_NOTE_B if m == "B" else None)


def summarize(led):
    last = led["batches"][-1] if led["batches"] else None
    return dict(
        version=VERSION, batches=len(led["batches"]), batch=last and last["id"], asof=last and last["asof"], start=last and last["start"],
        created=last and last["created"], n_assets=sum(1 for r in led["assets"] if last and r["batch"] == last["id"]),
        n_events=sum(1 for r in led["events"] if last and r["batch"] == last["id"]),
        settled_assets=sum(1 for r in led["assets"] if r["status"] == DONE), settled_events=sum(1 for r in led["events"] if r["status"] == DONE),
        csv=[dict(kind="資產推演", path="data/scenario_assets.csv"), dict(kind="事件推演", path="data/scenario_events.csv"),
             dict(kind="統計", path="data/scenario_stats.csv"), dict(kind="規則", path="data/scenario_rules.csv")],
        columns_csv="data/scenario_columns.csv", local_dir="data/scenario/")


def build(g, series, scen, cascade=None, log=print, today=None, dirpath=None):
    """analysis.run() 呼叫：更新帳本與 CSV，回傳給網頁的摘要。出錯就丟例外，由呼叫端記警告。"""
    from . import targets as TG
    today = today or dt.datetime.now(TPE).date()
    lowbase_fn = lambda sid: TG._lowbase_hist(g, sid, series[sid]["kind"], False)     # noqa: E731
    res = update(g, series, scen, cascade, today, dirpath or SDIR, log=log, lowbase_fn=lowbase_fn, daily_fn=lambda: load_daily(log=log),
                 face_sig=(dirpath or SDIR).parent / "replay" / FCR.SIG_FILE.name,
                 shr_path=(dirpath or SDIR).parent / "replay" / SHR.HIST_FILE.parent.name / SHR.HIST_FILE.name,
                 rng_path=(dirpath or SDIR).parent / "replay" / RR.HIST_FILE.parent.name / RR.HIST_FILE.name)
    out = summarize(res["led"])
    d = dirpath or SDIR
    if ST.cur().methods.get("range", "off") != "off":     # 第五期：網頁「可能範圍」卡（開關 off＝現行，不放這一包）
        try:
            out["range"] = range_live(g, series, scen, res["led"], log=log, rng_path=d.parent / "replay" / RR.HIST_FILE.parent.name / RR.HIST_FILE.name)
        except Exception as e:                                          # noqa: BLE001  可能範圍卡出錯只讓卡片不顯示
            log(f"[sc_ledger] 警告：可能範圍卡失敗，這次不顯示：{type(e).__name__}: {e}｜{tb_summary()}")
    card = methods_card(d.parent / "replay" / METHODS_CARD, log=log)   # 方法成績（歷史重播，gfd/replay.py --compare --card 產生）；沒有這個檔就不放
    if card:
        out["methods_card"] = card
    if (d / SIMPLE_FILE).exists():            # 簡表產生失敗又沒有舊檔時不放，網頁就不顯示下載
        out["simple_xlsx"] = dict(kind="簡表", path="data/" + SIMPLE_FILE)
        # 每批一份（新到舊）：只列檔案真的存在的批次；網頁下載區「全部批次」一顆＋每批一顆
        out["simple_batches"] = [dict(batch=b["id"], path="data/" + simple_batch_file(b["id"])) for b in reversed(res["led"]["batches"])
                                 if (d / simple_batch_file(b["id"])).exists()]
    json.dumps(out, ensure_ascii=False)
    return out


# ───────────────────────── 每週 xlsx 的四個分頁（gfd/forecast.py 呼叫） ─────────────────────────

def _xl_rows(cols, rows):
    out = [[(c[1], "head") for c in cols]]
    for r in rows:
        line = []
        for k, _h, f, *_ in cols:
            v = r.get(k)
            if v is None or v == "":
                line.append(None)
            elif f == "f2":
                line.append((float(_fmt("f2", v)), "num2"))
            elif f == "int":
                line.append((int(v), "int"))
            else:
                line.append(str(v))
        out.append(line)
    return out


def tabs_for_week(led, wk):
    """一個 ISO 週的四個分頁：當週有效批次（該週星期日以前建立的最新一批）的列＋所有已結算列。"""
    y, w = int(wk[:4]), int(wk.split("W")[1])
    sunday = dt.date.fromisocalendar(y, w, 7).isoformat()
    eff = [b for b in led["batches"] if b["created"] <= sunday]
    bid = eff[-1]["id"] if eff else None
    pick = lambda rows: [r for r in rows if r["batch"] == bid or r["status"] == DONE]   # noqa: E731
    raw4 = {i for i, c in enumerate(STATS_COLS) if "Brier" in c or "RPS" in c}      # Brier、RPS 保留 4 位小數，不套兩位小數格式
    stats = [[(h, "head") for h in STATS_COLS]] + [[(v, "num2") if isinstance(v, float) and i not in raw4 else v for i, v in enumerate(row)]
                                                    for row in stats_rows(led)]
    rules = [[(h, "head") for h in RULES_HEADER]] + [[c if i not in (3, 7) else (c, "wrap") for i, c in enumerate(x)]
                                                      for x in rules_rows(with_ai=True if has_ai(led) else None)]
    return [
        dict(name=WEEKLY_TABS[0], rows=_xl_rows(ASSET_COLS, pick(led["assets"])),
             widths=[24 if c[0] == "id" else 60 if c[0] in ("reason", "diag") else 40 if c[0] in ("ai_reason", "ai_status") else 30 if c[0].startswith("n_") else 10
                     for c in ASSET_COLS],
             freeze=(1, 1), autofilter=True),
        dict(name=WEEKLY_TABS[1], rows=_xl_rows(EVENT_COLS, pick(led["events"])), widths=[30] + [10] * 30 + [50, 12, 10, 40], freeze=(1, 1), autofilter=True),
        dict(name=WEEKLY_TABS[2], rows=stats, widths=[18, 10, 30] + [10] * (len(BASE_STATS_COLS) - 4) + [22, 12], freeze=(1, 3)),
        dict(name=WEEKLY_TABS[3], rows=rules, widths=[10, 6, 14, 80, 18, 10, 16, 40, 6, 12], freeze=(1, 0)),
    ]


def weekly_tabs(wk, dirpath=None):
    """給 forecast 的每週 xlsx：讀帳本（唯讀；寫入是原子替換，不必上鎖）。帳本還不存在 → None（只有原本 6 個分頁）。"""
    lp = (dirpath or SDIR) / "ledger.json"
    if not lp.exists():
        return None
    return tabs_for_week(_load_ledger(lp), wk)


# ───────────────────────── 簡表 xlsx（給人工填真實結果；2026-10-13，同日改成視覺化版＋流程欄＋每批一份） ─────────────────────────
# 原則：值直接寫進儲存格（沒有公式、沒有條件式格式、不連別的檔，Google 試算表上傳後不會出現 #REF!）；原因拆成短欄位，每格一眼看懂：
# 符號加顏色（▲ 漲紅粗體、▼ 跌綠粗體、— 持平灰字；台股慣例漲紅跌綠，和網站一致），顏色是每一格各自指定的樣式，不是條件式格式；
# 「流程」欄用純文字把這一列從輸入到結論的路徑寫出來（事件：整條傳導鏈 ✓ ◎ ○；資產：四面 → 投票 → 判斷 → 預測），「流程圖」分頁畫整個系統的決策流程；
# 後面黃底欄給人工填真實結果，灰底欄是到期後系統自動填的結果（未到期留空）。列只往後增加、舊列的位置不動（見 _sorted_events／_sorted_assets 的排序鍵）。
# 檔案有兩種：scenario_simple.xlsx＝全部批次（給網站，大小不限）；scenario_simple_<批次>.xlsx＝只放該批次的列（上傳 Google 用，要夠小：
# 目標 ≤ 17,000 bytes，base64 約 2.3 萬字元以內才能一次貼進去）。完整欄位在 scenario_assets.csv、scenario_events.csv 與每週 xlsx。

_M, _SYS = "【人工填】", "系統結果："
# (鍵, 標題, 欄寬, 誰填)：誰填 ""＝預測欄（建批時寫入）、"man"＝人工欄（淺黃底）、"sys"＝系統結果欄（淺灰底，到期才填）
SIMPLE_EVENT_COLS = [
    ("event", "事件", 18, ""), ("view", "推演", 20, ""), ("prob", "機率%", 9, ""), ("base", "平常%", 9, ""), ("gap", "差距（點）", 10, ""),
    ("H", "期限（月）", 8, ""), ("created", "建立日期", 12, ""), ("due", "到期月份", 10, ""), ("after", "前導事件（已成立）", 22, ""), ("chain", "鏈", 16, ""),
    ("label", "門檻（原文）", 30, ""), ("nep", "歷史段數", 8, ""), ("wait", "中位等待（月）", 9, ""), ("flow", "流程", 60, ""),
    ("m1", _M + "真實結果（有發生／沒發生）", 18, "man"), ("m2", _M + "實際情況（幅度、發生月份）", 26, "man"), ("m3", _M + "沒發生的話問題出在哪", 22, "man"),
    ("m4", _M + "填寫人／日期", 16, "man"), ("s1", _SYS + "是否發生", 14, "sys"), ("s2", _SYS + "發生月份", 14, "sys"),
]
SIMPLE_ASSET_COLS = [
    ("asset", "資產", 18, ""), ("h", "期間（月）", 8, ""), ("created", "建立日期", 12, ""), ("due", "到期月份", 10, ""), ("comp", "判斷", 11, ""),
    ("pred", "預測報酬%", 10, ""), ("interval", "80% 區間", 20, ""), ("f_macro", "總經面", 22, ""), ("f_chain", "產業鏈面", 22, ""), ("f_analog", "歷史類比面", 22, ""),
    ("f_level", "位階面", 22, ""), ("f_ai", "AI 判讀面", 22, ""), ("vote", "投票（漲／平／跌）", 10, ""), ("flow", "流程", 60, ""),
    ("m1", _M + "真實結果（漲／持平／跌）", 18, "man"), ("m2", _M + "實際漲跌%", 14, "man"), ("m3", _M + "判斷錯的話問題出在哪一面", 24, "man"),
    ("m4", _M + "填寫人／日期", 16, "man"), ("s1", _SYS + "實際報酬%", 14, "sys"), ("s2", _SYS + "實際分類", 14, "sys"),
]
# 精簡版（每批檔放不進 17,000 bytes 時才開）：流程欄已含四面符號與數字、投票、前導事件與鏈，所以拿掉資產的四面短欄與投票欄、事件的前導事件與鏈；
# 判斷／預測報酬／推演／差距這幾格的顏色保留。
SIMPLE_SLIM = True
SIMPLE_SLIM_DROP = ("after", "chain", "f_macro", "f_chain", "f_analog", "f_level", "f_ai", "vote")
# 空白的人工欄與系統結果欄不寫儲存格元素，改用整欄預設樣式（淺黃／淺灰底）：省下約 700 個空白格元素（約 2 KB）；有值的格仍各自指定樣式
SIMPLE_COLSTYLE = True
_EV_COLSTYLE = dict(m1="manual_wrap", m2="manual_wrap", m3="manual_wrap", m4="manual_wrap", s1="top_sys", s2="top_sys")
_AS_COLSTYLE = dict(m1="manual_wrap", m2="manual_wrap", m3="manual_wrap", m4="manual_wrap", s1="top_sys_num2", s2="top_sys")
SIMPLE_HEAD_HEIGHT = 48                       # 標題列列高（點）：最長的標題換成 3 行也放得下
_GROUP_ORDER = {G_MORE: 0, G_LESS: 1, G_NEAR: 2, G_NONE: 3}
_TONE = {UP: ("up", "▲"), DOWN: ("down", "▼"), FLAT: ("flat", "—")}          # 判斷 → (樣式名, 符號)：漲紅粗、跌綠粗、持平灰
_EV_TONE = {G_MORE: ("up", "↑ 比平常更可能"), G_LESS: ("down", "↓ 比平常更不可能"), G_NEAR: ("flat", "＝ 差不多"), G_NONE: ("flat", "無資料")}
SIMPLE_README = [                    # 圖例一行＋說明一行（整份 xlsx 要夠小：說明每多一行約多 150～200 bytes）
    "圖例：▲ 漲、↑ 比平常更可能＝紅粗體；▼ 跌、↓ 比平常更不可能＝綠粗體；— 持平、＝ 差不多、無訊號＝灰字。"
    "黃底欄（標題有【人工填】）給人工填真實結果；灰底欄由系統到期後自動填，未到期留空。"
    "系統每天重產、只在最後面增加列；Google 副本不會自動更新，新批次要重新上傳，人工填的內容貼回同一列。",
    "持平＝實際報酬在 ±{K} 個標準差內；機率比平常高／低 {G} 點以上＝↑／↓，不到 {G} 點＝「＝ 差不多」；流程欄＝這一列的推演路徑（✓ 已成立、◎ 本列推演、○ 還沒），"
    "整體見「流程圖」分頁；到期月份是月資料口徑，通常到期月結束後的下個月才有結果；歷史統計與機率估計，不是投資建議。",
]
SIMPLE_BATCH_RE = re.compile(r"^scenario_simple_(SC-\d{4}-\d{2})\.(xlsx|csv)$")      # 每批檔的命名樣式（清舊檔時只認這個）


def simple_batch_file(bid, ext="xlsx"):
    return f"scenario_simple_{bid}.{ext}"


def _tx(v):
    """數字 → 去掉尾端 0 的文字（30.0 → 30、37.5 → 37.5）。"""
    return f"{float(v):.2f}".rstrip("0").rstrip(".")


def _sg2(v):
    """帶正負號的兩位小數（負號用 −，和說明裡的區間寫法相同）。"""
    v = round(float(v), 2)
    return ("−" if v < 0 else "+") + f"{abs(v):.2f}"


def _sgt(v):
    """帶正負號、去掉尾端 0（−8、+2.5；0 不帶號）。"""
    v = round(float(v), 2)
    return "0" if v == 0 else ("−" if v < 0 else "+") + _tx(abs(v))


def _interval(r):
    """80% 結果區間的文字：「−6.69%～+10.56%」；缺一端就留空。"""
    lo, hi = r.get("lo"), r.get("hi")
    return None if lo is None or hi is None else f"{_sg2(lo)}%～{_sg2(hi)}%"


def _n2(v, style="top_num2"):
    """數字格（兩位小數）；缺值＝只有樣式的空白格。"""
    return (None, style) if v is None else (float(_fmt("f2", v)), style)


def _judge_cell(j):
    """判斷格：「▲ 漲」紅字粗體、「▼ 跌」綠字粗體、「— 持平」灰字。"""
    t = _TONE.get(j)
    return (f"{t[1]} {j}", t[0]) if t else (j or None, "top")


def _face_cell(est, j):
    """總經／類比／位階面：「▲ +2.76%」「▼ −1.20%」「— +0.30%」（符號與顏色照該面的判斷）；沒有預估或無訊號＝灰字「無訊號」。"""
    t = _TONE.get(j)
    return (f"{t[1]} {_sg2(est)}%", t[0]) if est is not None and t else ("無訊號", "flat")


def _chain_cell(r):
    """產業鏈面：「— 美股下跌 30%（平常 38%）」（符號照產業鏈判斷）；有事件但無訊號＝灰字「無訊號（科技股下跌 45%／平常 49%）」；沒有事件＝「無訊號」。"""
    ev, p, b = r.get("chain_event"), r.get("chain_prob"), r.get("chain_base")
    if not ev or p is None or b is None:
        return ("無訊號", "flat")
    t = _TONE.get(r.get("j_chain"))
    return (f"{t[1]} {ev} {_tx(p)}%（平常 {_tx(b)}%）", t[0]) if t else (f"無訊號（{ev} {_tx(p)}%／平常 {_tx(b)}%）", "flat")


def _gap_cell(g):
    """差距（點）：帶正負號的文字（+9／−8），正紅負綠、零灰。"""
    if g is None:
        return (None, "top")
    g = round(float(g), 2)
    return (_sgt(g), "up" if g > 0 else "down" if g < 0 else "flat")


def _pred_cell(v):
    """預測報酬%：數字格，正紅負綠（零不上色）。"""
    if v is None:
        return (None, "top_num2")
    v = float(_fmt("f2", v))
    return (v, "up_num2" if v > 0 else "down_num2" if v < 0 else "top_num2")


def _ai_seg(r):
    """AI 判讀面的短寫法：「AI ▲ 62%」（符號＝AI 面判斷、數字＝那個方向的機率；持平用 P持平）；不投票的列加「（不投票）」；
    開啟但沒有訊號＝「AI 無訊號」；關閉（或建批時還沒有這一面）＝None（流程欄和沒有這一面時相同）。"""
    j = r.get("j_ai")
    if j is None:
        return None
    t = _TONE.get(j)
    p = {UP: r.get("pu_ai"), DOWN: r.get("pd_ai"), FLAT: r.get("pf_ai")}.get(j)
    seg = f"AI {t[1]} {p:.0f}%" if t and p is not None else "AI 無訊號"
    return seg + ("（不投票）" if t and r.get("ai_vote") == "否" else "")


def _ai_cell(r):
    """簡表「AI 判讀面」短欄（完整欄位版才有）：符號與顏色照 AI 面判斷；關閉＝空白。"""
    seg = _ai_seg(r)
    if seg is None:
        return (None, "top")
    t = _TONE.get(r.get("j_ai"))
    return (seg[3:] if t else "無訊號", t[0] if t else "flat")


def _asset_flow(r):
    """資產推演的流程（純文字）：「總經 ▲ +2.76% → 產業鏈 — 美股下跌 30%／平常 38% → 類比 ▲ +4.00% → 位階 ▲ +5.50% ⇒ 投票 3／1／0 ⇒ ▲ 漲 ⇒
    預測 +2.74%（80% 區間 −6.69～+10.56）」；沒有訊號的面寫「無訊號」。AI 判讀面開啟的列在位階後面多一段「→ AI ▲ 62%」。"""
    def face(name, est, j):
        t = _TONE.get(j)
        return f"{name} {t[1]} {_sg2(est)}%" if est is not None and t else f"{name} 無訊號"
    ev, p, b, t = r.get("chain_event"), r.get("chain_prob"), r.get("chain_base"), _TONE.get(r.get("j_chain"))
    chain = f"產業鏈 {t[1]} {ev} {_tx(p)}%／平常 {_tx(b)}%" if ev and p is not None and b is not None and t else "產業鏈 無訊號"
    lo, hi = r.get("lo"), r.get("hi")
    pred = (f"預測 {_sg2(r['pred'])}%" if r.get("pred") is not None else "預測 無") + (f"（80% 區間 {_sg2(lo)}～{_sg2(hi)}）" if lo is not None and hi is not None else "")
    segs = [face("總經", r.get("f_macro"), r.get("j_macro")), chain, face("類比", r.get("f_analog"), r.get("j_analog")),
            face("位階", r.get("f_level"), r.get("j_level"))]
    if _ai_seg(r):
        segs.append(_ai_seg(r))
    return (" → ".join(segs)
            + f" ⇒ 投票 {r.get('v_up') or 0}／{r.get('v_flat') or 0}／{r.get('v_down') or 0} ⇒ {_judge_cell(r.get('comp'))[0]} ⇒ {pred}")


def _i(v):
    return None if v is None else int(v)


def _blank_omit(cell, colstyle):
    """空白的人工欄／系統結果欄：整欄預設樣式已經有底色，就不寫儲存格元素（None）；有值的格照寫。"""
    return {k: (None if SIMPLE_COLSTYLE and k in colstyle and v[0] is None else v) for k, v in cell.items()}


def _col_styles(cols, colstyle, slim=None):
    return {i: colstyle[c[0]] for i, c in enumerate(_cols(cols, slim)) if SIMPLE_COLSTYLE and c[0] in colstyle}


def _cols(cols, slim=None):
    """欄位清單（精簡版拿掉 SIMPLE_SLIM_DROP 的欄）。"""
    return [c for c in cols if not (SIMPLE_SLIM if slim is None else slim) or c[0] not in SIMPLE_SLIM_DROP]


def _simple_head(cols):
    return [(c[1], "head_manual" if c[3] == "man" else "head_blue") for c in cols]


def _sorted_events(led):
    """依 批次、分組（更可能→更不可能→差距不到 5 點→無資料）、事件、期限 排序；鍵都是寫入後不會改的預測欄位，舊列的位置不會動。"""
    return sorted(led["events"], key=lambda r: (r.get("batch") or "", _GROUP_ORDER.get(G_NEAR if _is_near(r.get("group")) else r.get("group"), 9), r.get("plain") or r.get("label") or "",
                                                r.get("H") or 0, r.get("id") or ""))


def _sorted_assets(led):
    """依 批次、期間、資產 排序；資產的先後照帳本裡第一次出現的順序（沙盤推演的資產清單順序：美股、商品、匯率…），不照名稱筆劃。"""
    rank = {}
    for r in led["assets"]:
        rank.setdefault(r.get("sid"), len(rank))
    return sorted(led["assets"], key=lambda r: (r.get("batch") or "", r.get("h") or 0, rank[r.get("sid")], r.get("id") or ""))


def _simple_event_rows(led, slim=None):
    cols = _cols(SIMPLE_EVENT_COLS, slim)
    out = [_simple_head(cols)]
    for r in _sorted_events(led):
        tone, txt = _EV_TONE.get(G_NEAR if _is_near(r.get("group")) else r.get("group"), ("flat", r.get("group")))
        cell = dict(
            event=(r.get("plain") or r.get("label"), "wrap"), view=(txt, tone), prob=_n2(r.get("prob")), base=_n2(r.get("base")), gap=_gap_cell(r.get("gap")),
            H=(_i(r.get("H")), "top_int"), created=(r.get("created"), "top"), due=(r.get("due"), "top"), after=(r.get("after"), "wrap"), chain=(r.get("chain"), "wrap"),
            label=(r.get("label"), "wrap"), nep=(_i(r.get("n_episodes")), "top_int"), wait=_n2(r.get("wait"), "top"), flow=(r.get("flow"), "wrap"),
            m1=(None, "manual_wrap"), m2=(None, "manual_wrap"), m3=(None, "manual_wrap"), m4=(None, "manual_wrap"),
            s1=(r.get("happened"), "top_sys"), s2=(r.get("hit_month"), "top_sys"))
        cell = _blank_omit(cell, _EV_COLSTYLE)
        out.append([cell[c[0]] for c in cols])
    return out


def _simple_asset_rows(led, slim=None):
    cols = _cols(SIMPLE_ASSET_COLS, slim)
    out = [_simple_head(cols)]
    for r in _sorted_assets(led):
        cell = dict(
            asset=(r.get("name"), "wrap"), h=(_i(r.get("h")), "top_int"), created=(r.get("created"), "top"), due=(r.get("due"), "top"), comp=_judge_cell(r.get("comp")),
            pred=_pred_cell(r.get("pred")), interval=(_interval(r), "top"), f_macro=_face_cell(r.get("f_macro"), r.get("j_macro")), f_chain=_chain_cell(r),
            f_analog=_face_cell(r.get("f_analog"), r.get("j_analog")), f_level=_face_cell(r.get("f_level"), r.get("j_level")), f_ai=_ai_cell(r),
            vote=(f"{r.get('v_up') or 0}／{r.get('v_flat') or 0}／{r.get('v_down') or 0}", "top"), flow=(_asset_flow(r), "wrap"),
            m1=(None, "manual_wrap"), m2=(None, "manual_wrap"), m3=(None, "manual_wrap"), m4=(None, "manual_wrap"),
            s1=_n2(r.get("actual"), "top_sys_num2"), s2=(r.get("actual_cls"), "top_sys"))
        cell = _blank_omit(cell, _AS_COLSTYLE)
        out.append([cell[c[0]] for c in cols])
    return out


ASSET_CODES_SHORT = {      # 流程圖分頁用的短定義（全文在 ASSET_CODES；自我測試檢查代碼一致）
    "OK": "綜合判斷對", "FACE_SPLIT": "判斷錯，但有面判對", "ALL_WRONG": "有訊號的面全錯",
    "CHAIN_BROKEN": "產業鏈面錯，且它依賴的事件沒發生（鏈斷了）", "FLAT_MISS": "預測持平卻明顯漲跌，或相反（幅度偏差）",
    "MAG_ONLY": "判斷對，但落在 80% 區間外"}
EVENT_CODES_SHORT = {
    "OK": "和提示一致", "CHAIN_BROKEN": "更可能卻沒發生，前導事件已不成立", "TOO_EARLY_OR_WRONG": "更可能卻沒發生，前導仍成立（還沒傳導到或推論錯）",
    "MISSED": "更不可能卻發生了（漏看）", "NA": "差距不到 {G} 點，不判對錯"}


def _flow_rows(chains, bid, P=None):
    """「流程圖」分頁：純文字、每步一列，用 ↓ 與 → 畫。一、系統決策流程（資產推演）；二、這一批的傳導鏈現況；三、事件推演怎麼對答案。
    診斷代碼來自 ASSET_CODES／EVENT_CODES 的短定義；傳導鏈現況來自帳本的 chains（建批時存的）。"""
    P = P or _rp()
    sec = lambda t: [(t, "head_blue")]       # noqa: E731
    step = lambda t: [(_tt(t, P), "wrap")]   # noqa: E731  規則數字依設定版本填入（_rp）
    down = [("　　↓", "top")]
    rows = [sec("一、系統決策流程（資產推演）"),
            step("資料：月資料（月底價、月均價）＋總經訊號"), down,
            step("├ 總經面：模型預估% → σ_h 常態算 P漲／P跌 → ≥ {TH}% 判該方向，否則持平"),
            step("├ 產業鏈面：鏈上節點的機率 → 比平常高／低 {G} 點以上 → 事件方向／持平，其餘無訊號"),
            step("├ 歷史類比面：相似時點的中位報酬 → 同一套常態與 {TH}% 規則（少於 {N} 段無訊號）"),
            step("└ 位階面：10 年位階那組的中位報酬 → 同一套規則（少於 {N} 段無訊號）"), down,
            step("投票：有訊號的面各一票，多數＝判斷（平手＝持平）"), down,
            step("綜合判斷＋幅度：▲ 漲／▼ 跌／— 持平、預測報酬、80% 結果區間"), down,
            step("到期（月資料，到期月＋1 個月才有）"), down,
            step("實際報酬 → 實際分類（持平帶 ±{K}σ）→ 對錯 → 問題出在哪一面（代碼）：")]
    rows += [step(f"　{code}：{txt}") for code, txt in ASSET_CODES_SHORT.items()]
    rows.append(sec(f"二、傳導鏈現況（{bid or '—'}）"))
    rows += [[(f"{c.get('name')}｜{c.get('flow')}", "wrap")] for c in (chains or [])] or [step("（這一批沒有記錄傳導鏈現況）")]
    rows.append(step("✓＝已成立；◎＝上游已成立、下一步可能發生（事件推演的對象）；○＝還沒到"))
    rows += [sec("三、事件推演怎麼對答案"),
             step("到期前事件是否發生（觸發條件至少一個月成立）"), down,
             step("Brier＝（機率 − 實際 0／1）² → 問題代碼：")]
    rows += [step(f"　{code}：{txt}") for code, txt in EVENT_CODES_SHORT.items()]
    return rows


def _batch_view(led, bid):
    """只留一個批次的帳本檢視（每批檔用）：該批的事件與資產列＋該批的傳導鏈現況。"""
    return dict(batches=[b for b in led["batches"] if b["id"] == bid], assets=[r for r in led["assets"] if r.get("batch") == bid],
                events=[r for r in led["events"] if r.get("batch") == bid], chains=led.get("chains") or {})


def simple_xlsx(led, batch=None, slim=None):
    """簡表 → xlsx 位元組。batch＝None：全部批次；batch＝批次編號：只放該批的列（每批檔，上傳 Google 用）。
    決定性：同一份帳本內容 → 同位元組（不放產生時間）。分頁：事件推演、資產推演、流程圖、說明。"""
    from . import xlsx as X
    v = led if batch is None else _batch_view(led, batch)
    bid = batch or (v["batches"][-1]["id"] if v.get("batches") else None)
    ev, asx = _simple_event_rows(v, slim), _simple_asset_rows(v, slim)
    # 規則數字：每批檔用那一批建立時的設定版本，全部批次那份用目前生效的
    bver = next((b.get("settings_version") for b in v.get("batches") or [] if b["id"] == batch), None) if batch else None
    P = _rp((ST.for_version(bver) if bver else None) or ST.cur())
    widths = lambda cols: [c[2] for c in _cols(cols, slim)]   # noqa: E731
    return X.workbook([
        dict(name=SIMPLE_TABS[0], rows=ev, widths=widths(SIMPLE_EVENT_COLS), freeze=(1, 1), autofilter=True, heights={1: SIMPLE_HEAD_HEIGHT},
             col_styles=_col_styles(SIMPLE_EVENT_COLS, _EV_COLSTYLE, slim)),
        dict(name=SIMPLE_TABS[1], rows=asx, widths=widths(SIMPLE_ASSET_COLS), freeze=(1, 1), autofilter=True, heights={1: SIMPLE_HEAD_HEIGHT},
             col_styles=_col_styles(SIMPLE_ASSET_COLS, _AS_COLSTYLE, slim)),
        dict(name=SIMPLE_TABS[2], rows=_flow_rows((v.get("chains") or {}).get(bid) if bid else None, bid, P), widths=[110]),
        dict(name=SIMPLE_TABS[3], rows=[[("沙盤推演簡表：說明", "head_blue")]] + [[(_tt(t, P), "wrap")] for t in SIMPLE_README], widths=[120]),
    ], level=9)                                 # deflate 最高等級：同內容仍是同位元組，檔案比預設小約 4%（要貼進 Google 上傳）


def _atomic_write_bytes(path, data):
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _csv_cell(c):
    v, st = c if c is not None else (None, "")
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.2f}" if st.endswith("num2") else _tx(v)
    return str(v)


def simple_flat_rows(led, batch=None, slim=None):
    """簡表攤平成一張表（CSV，上傳 Google 的備援）：第一欄是類型；先事件區（標題列＋每個事件一列）再資產區（標題列＋每個資產一列），
    欄位與內容和兩個分頁相同（▲▼—↑↓＝ 符號照寫，顏色寫不進 CSV）；每列補空白到同寬，人工欄留空。batch＝批次編號時只放該批。"""
    v = led if batch is None else _batch_view(led, batch)
    width = 1 + max(len(_cols(SIMPLE_EVENT_COLS, slim)), len(_cols(SIMPLE_ASSET_COLS, slim)))
    out = []
    for kind, rows in (("事件", _simple_event_rows(v, slim)), ("資產", _simple_asset_rows(v, slim))):
        out.append(["類型"] + [c[0] for c in rows[0]])
        out += [[kind] + [_csv_cell(c) for c in r] for r in rows[1:]]
    return [row + [""] * (width - len(row)) for row in out]


def simple_csv_text(led, batch=None, slim=None):
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(simple_flat_rows(led, batch, slim))
    return buf.getvalue()


def write_simple(dirpath, led, log=print):
    """寫簡表：scenario_simple.xlsx／.csv（全部批次，給網站）＋每個批次各一份 scenario_simple_<批次>.xlsx／.csv（只放該批的列，上傳 Google 用）。
    內容沒變不重寫、原子寫入；帳本裡已沒有的批次的舊檔會清掉（只清這個命名樣式）。每批的 xlsx 超過 SIMPLE_MAX_BYTES 時記一行「注意」（全部批次那份不檢查）。
    出任何例外只記警告並回 False，不影響帳本與其他輸出。"""
    try:
        d = pathlib.Path(dirpath)
        files = [(SIMPLE_FILE, simple_xlsx(led)), (SIMPLE_CSV, simple_csv_text(led).encode("utf-8"))]
        for b in led["batches"]:
            files += [(simple_batch_file(b["id"]), simple_xlsx(led, b["id"])), (simple_batch_file(b["id"], "csv"), simple_csv_text(led, b["id"]).encode("utf-8"))]
        for name, data in files:
            f = d / name
            if not (f.exists() and f.read_bytes() == data):
                _atomic_write_bytes(f, data)
            if name.endswith(".xlsx") and name != SIMPLE_FILE and len(data) > SIMPLE_MAX_BYTES:
                log(f"[sc_ledger] 注意：每批簡表 {name} 有 {len(data):,} bytes，超過 {SIMPLE_MAX_BYTES:,}（base64 約 {len(data) * 4 // 3 // 1000} 千字元），"
                    "一次貼進 Google 上傳可能失敗；請改傳 CSV 或打開 SIMPLE_SLIM")
        keep = {n for n, _ in files}
        for f in d.iterdir():
            if SIMPLE_BATCH_RE.match(f.name) and f.name not in keep:
                f.unlink()
        return True
    except Exception as e:  # noqa: BLE001  簡表只是附加產出：失敗不能讓帳本、CSV、網頁摘要跟著失敗
        log(f"[sc_ledger] 警告：沙盤推演簡表（{SIMPLE_FILE}）產生失敗，這次略過（其他產出不受影響）：{type(e).__name__}: {e}")
        return False


# ───────────────────────── 自我測試（合成資料） ─────────────────────────

class _G:
    """測試用的月格（和 analysis.Grid 同樣的欄位：months、end、pos、arr）。"""

    def __init__(self, months, arr, end):
        self.months, self.arr, self.end = months, arr, end
        self.pos = {m: i for i, m in enumerate(months)}


def _js_objects():
    """讀 web/js/64-story.js 的 SC_PLAIN、SC_CHAIN_PLAIN、SC_CHAIN_WHY（逐字）。"""
    src = (ROOT / "web" / "js" / "64-story.js").read_text(encoding="utf-8")
    out = {}
    for name in ("SC_PLAIN", "SC_CHAIN_PLAIN", "SC_CHAIN_WHY"):
        m = re.search(r"const " + name + r" = \{(.*?)\n?\};", src, re.S)
        out[name] = {k: json.loads(v) for k, v in re.findall(r'(\w+):\s*(\[[^\]]*\]|"(?:[^"\\]|\\.)*")', m.group(1))} if m else None
    return out


def _synth_world(n_months=380, seed=3):
    """合成月資料：美股（一般序列）、黃金與日圓（月均價序列，lag 1）；回 (月份, 價格表, series)。"""
    rng = np.random.default_rng(seed)
    months = [_madd("1995-01", i) for i in range(n_months)]
    arr = {}
    for k, sid in enumerate(("eq_spx", "c_gold", "fx_usdjpy")):
        arr[sid] = 100 * np.exp(np.cumsum(0.004 + 0.045 * rng.standard_normal(n_months)))
    series = {"eq_spx": dict(kind="price", name="S&P 500"), "c_gold": dict(kind="price", name="黃金"),
              "fx_usdjpy": dict(kind="price", name="美元/日圓")}
    return months, arr, series


def _synth_scen(asof, **over):
    """合成的沙盤推演摘要（只放帳本用得到的鍵）。"""
    row = lambda sid, name, **k: dict(dict(sid=sid, name=name, ev=1.0, cal=0.5, knn=0.3, ens=0.8, ens_cal=0.4, base=1.0, lo=-2.0, hi=3.0), **k)  # noqa: E731
    S = dict(asof=asof, within=6,
             assets={str(h): [row("eq_spx", "S&P 500"), row("c_gold", "黃金"), row("fx_usdjpy", "美元/日圓")] for h in HORIZONS},
             paths=[dict(id="carry", name="日圓套利平倉", nodes=[
                 dict(label="日圓 3 個月升值 ≥ 2%", trigger="carry_jpy", sid="fx_usdjpy", triggered=True),
                 dict(label="S&P 500 3 個月跌 ≥ 3%", trigger="carry_spx", sid="eq_spx", triggered=False, after="日圓 3 個月升值 ≥ 2%",
                      prob=40.0, prob_adj=45.0, base=30.0, prob12=60.0, prob12_adj=58.0, base12=50.0, wait=3.0, wait12=4.0, n_episodes=12, n_months=40)])],
             wave=[], targets=dict(assets={}))
    S.update(over)
    return S


def _xl_read(data):
    """自我測試用：只用標準庫把 xlsx 位元組讀回來（不靠任何第三方套件）。
    回傳 (分頁字典, 樣式序號 → 底色, 樣式序號 → (是否粗體, 字色))。分頁字典依分頁順序；每個分頁 = dict(rows=[{欄序號: (值, 樣式序號)}], widths={欄序號: 寬},
    heights={列號: 列高}, colstyle={欄序號: 整欄預設樣式序號}, pane=(xSplit, ySplit), filt=是否有自動篩選, cf=有沒有條件式格式, wrap={樣式序號: 是否自動換行}, top={樣式序號: 是否靠上})。
    字串是文字、數字是 float。"""
    import xml.etree.ElementTree as ET
    import zipfile
    m = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    z = zipfile.ZipFile(io.BytesIO(data))
    names = [e.get("name") for e in ET.fromstring(z.read("xl/workbook.xml")).find(m + "sheets")]
    st = ET.fromstring(z.read("xl/styles.xml"))
    fills = []
    for f in st.find(m + "fills"):
        fg = f.find(m + "patternFill").find(m + "fgColor")
        fills.append(None if fg is None else fg.get("rgb"))
    fonts = []
    for f in st.find(m + "fonts"):
        col = f.find(m + "color")
        fonts.append((f.find(m + "b") is not None, None if col is None else col.get("rgb")))
    xfs = list(st.find(m + "cellXfs"))
    fill_of = {i: fills[int(x.get("fillId"))] for i, x in enumerate(xfs)}
    font_of = {i: fonts[int(x.get("fontId"))] for i, x in enumerate(xfs)}
    top_of = {i: (x.find(m + "alignment") is not None and x.find(m + "alignment").get("vertical") == "top") for i, x in enumerate(xfs)}
    wrap_of = {i: (x.find(m + "alignment") is not None and x.find(m + "alignment").get("wrapText") == "1") for i, x in enumerate(xfs)}

    def colidx(ref):
        n = 0
        for ch in re.match(r"[A-Z]+", ref).group(0):
            n = n * 26 + ord(ch) - 64
        return n - 1
    out = {}
    for i, nm in enumerate(names, start=1):
        sh = ET.fromstring(z.read(f"xl/worksheets/sheet{i}.xml"))
        rows, heights = [], {}
        for r in sh.find(m + "sheetData"):
            if r.get("ht"):
                heights[int(r.get("r"))] = float(r.get("ht"))
            cells = {}
            for c in r:
                t, v = c.get("t"), c.find(m + "v")
                if t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(m + "t"))
                elif v is not None:
                    val = float(v.text)
                else:
                    val = None
                cells[colidx(c.get("r"))] = (val, int(c.get("s", "0")))
            rows.append(cells)
        pane = sh.find(m + "sheetViews").find(m + "sheetView").find(m + "pane")
        cols = sh.find(m + "cols")
        out[nm] = dict(rows=rows, colstyle={int(c.get("min")) - 1: int(c.get("style")) for c in (cols if cols is not None else []) if c.get("style")}, pane=None if pane is None else (int(pane.get("xSplit", "0")), int(pane.get("ySplit", "0"))),
                       widths={int(c.get("min")) - 1: float(c.get("width")) for c in (cols if cols is not None else [])},
                       heights=heights, filt=sh.find(m + "autoFilter") is not None, cf=sh.find(m + "conditionalFormatting") is not None,
                       wrap=wrap_of, top=top_of)
    return out, fill_of, font_of


def _selftest():
    ok = []

    def check(name, cond, info=""):
        ok.append((name, bool(cond)))
        print(("  PASS " if cond else "  FAIL ") + name + (f"  {info}" if info and not cond else ""))

    t0 = time.time()
    quiet = lambda *_a, **_k: None   # noqa: E731
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="sc_selftest_"))
    AIF.seal(tmp / "sealed")          # 封閉（2026-11-09）：設定＝程式預設（現行 [ai_face].enabled＝true 也不吃）、claude 執行檔與 AI 紀錄目錄導到暫存、偵測到真的 claude 就中止
    try:
        # (a) 持平帶分類邊界
        check("(a) 分類邊界：等於 +帶／−帶 是持平、超過 0.01 才是漲／跌；帶或值缺 → 無訊號",
              cls(2.15, 2.15) == FLAT and cls(2.16, 2.15) == UP and cls(-2.15, 2.15) == FLAT and cls(-2.16, 2.15) == DOWN
              and cls(0.0, 2.15) == FLAT and cls(None, 2.15) == NONE and cls(1.0, None) == NONE)
        check("(a) 0.43 的由來：標準常態 P(|z| ≤ 0.43) 約三分之一（0.33±0.01）",
              abs(float(np.mean(np.abs(np.random.default_rng(1).standard_normal(200000)) <= FLAT_K)) - 1 / 3) < 0.01)

        months, arr, series = _synth_world()
        E = 300
        g = _G(months, {k: v.copy() for k, v in arr.items()}, E)
        # (b) σ_h 不偷看、和模型目標同一個定義
        sig, n = sigma_h(g, "eq_spx", "price", 6, E)
        a = arr["eq_spx"]
        hand = [100 * np.log(a[t + 6] / a[t]) for t in range(0, E - 6 + 1)]
        check("(b) σ_h＝t ≤ T−h 的 h 個月對數報酬×100 的樣本標準差（手算對照）", abs(sig - float(np.std(hand, ddof=1))) < 1e-9 and n == len(hand), f"{sig} {n}")
        sig_g, n_g = sigma_h(g, "c_gold", "price", 6, E)
        ag = arr["c_gold"]
        hand_g = [100 * np.log(ag[t + 1 + 6] / ag[t + 1]) for t in range(0, E - 6 - 1 + 1)]
        check("(b) σ_h 月均價序列（lag 1）：從下個月的均價算起、樣本少一個月", abs(sig_g - float(np.std(hand_g, ddof=1))) < 1e-9 and n_g == len(hand_g))
        g_future = _G(months, {k: v.copy() for k, v in arr.items()}, len(months) - 1)       # 有更晚的資料
        arr_mess = {k: v.copy() for k, v in arr.items()}
        arr_mess["eq_spx"][E + 1:] *= np.exp(np.random.default_rng(9).standard_normal(len(months) - E - 1))
        g_mess = _G(months, arr_mess, len(months) - 1)
        check("(b) σ_h 不偷看：起算月之後的資料存在或被換成亂數，σ_h 都不變",
              sigma_h(g_future, "eq_spx", "price", 6, E) == (sig, n) == sigma_h(g_mess, "eq_spx", "price", 6, E))

        trig = PB._triggers(series)
        tmap = {t["id"]: t for t in trig}
        # (c) 四面方向
        # 機率制判斷：常態(m, σ)、帶＝0.43σ；P漲 ≥ 40 → 漲
        p0 = probs3(0.0, 10.0, 4.3)
        hand = lambda m, s_, b_: (round(100 * (1 - 0.5 * (1 + math.erf((b_ - m) / s_ / math.sqrt(2)))), 2),   # noqa: E731
                                  round(100 * 0.5 * (1 + math.erf((-b_ - m) / s_ / math.sqrt(2))), 2))
        check("(a2) 機率：m＝0 三類各約 33%（P漲＝P跌＝33.36、P持平 33.28）→ 持平；P漲、P跌和手算 1−Φ((帶−m)/σ)、Φ((−帶−m)/σ) 相同；三類加總 100",
              p0[0] == p0[2] == hand(0.0, 10.0, 4.3)[0] and abs(sum(p0) - 100) < 0.011 and pjudge(p0) == FLAT
              and probs3(3.0, 10.0, 4.3)[::2] == hand(3.0, 10.0, 4.3), str(p0))
        check("(a2) 40% 規則的門檻約 0.18σ：m＝0.18σ → P漲 40.13 → 漲；m＝0.17σ → 39.74 → 持平；跌的一側對稱；沒有機率 → 無訊號",
              pjudge(probs3(1.8, 10.0, 4.3)) == UP and probs3(1.8, 10.0, 4.3)[0] >= 40 and pjudge(probs3(1.7, 10.0, 4.3)) == FLAT
              and pjudge(probs3(-1.8, 10.0, 4.3)) == DOWN and pjudge(probs3(-1.7, 10.0, 4.3)) == FLAT and pjudge(None) == NONE
              and probs3(None, 10.0, 4.3) is None, str((probs3(1.8, 10.0, 4.3), probs3(1.7, 10.0, 4.3))))
        band, sg = 2.0, 4.65                                              # 帶＝0.43×4.65≈2；0.18σ≈0.84
        fm = [face_macro(dict(base=1.0, cal=c, ev=9.0), sg, band)["j"] for c in (2.0, -1.0, -4.0)]
        check("(c) 總經面：平常＋校準後超額 3／0／−3 → 漲／持平／跌（機率制）；ev、cal 都沒有 → 無訊號；沒有 cal 用 ev 並註明未校準；預估 1.0（約 0.22σ）→ 漲（舊規則會判持平）",
              fm == [UP, FLAT, DOWN] and face_macro(dict(base=1.0, cal=None, ev=None), sg, band)["j"] == NONE
              and "未校準" in face_macro(dict(base=1.0, cal=None, ev=5.0), sg, band)["note"] and face_macro(dict(base=1.0, cal=None, ev=5.0), sg, band)["est"] == 6.0
              and face_macro(dict(base=1.0, cal=0.0), sg, band)["j"] == UP and cls(1.0, band) == FLAT
              and face_macro(dict(base=1.0, cal=2.0), sg, band)["p"] == probs3(3.0, sg, band))
        S0 = _synth_scen(months[E])
        fc_up = face_chain(S0, tmap, "eq_spx", 6)
        check("(c) 產業鏈面：carry_spx（eq_spx chg3 <= -3）校準後 45 對平常 30 → 差 15 → 跌（方向從觸發定義讀）",
              fc_up["j"] == DOWN and fc_up["est"] == 15.0 and fc_up["chain_prob"] == 45.0 and fc_up["chain_trigger"] == "carry_spx", str(fc_up))
        tmap_flip = dict(tmap, carry_spx=dict(tmap["carry_spx"], cmp=">="))
        check("(c) 產業鏈面：同一筆資料把觸發定義的比較改成 >= → 漲（證明方向來自定義、不是中文字）",
              face_chain(S0, tmap_flip, "eq_spx", 6)["j"] == UP)
        S_less = _synth_scen(months[E])
        S_less["paths"][0]["nodes"][1].update(prob_adj=20.0)
        S_near = _synth_scen(months[E])
        S_near["paths"][0]["nodes"][1].update(prob_adj=33.0)
        check("(c) 產業鏈面：差 −10 → 持平；差 3 → 無訊號；沒有對應節點的資產 → 無訊號；12 個月用 prob12_adj 對 base12（差 8 → 跌）",
              face_chain(S_less, tmap, "eq_spx", 6)["j"] == FLAT and face_chain(S_near, tmap, "eq_spx", 6)["j"] == NONE
              and face_chain(S0, tmap, "c_gold", 6)["j"] == NONE and face_chain(S0, tmap, "eq_spx", 12)["est"] == 8.0
              and face_chain(S0, tmap, "eq_spx", 12)["j"] == DOWN)
        S_w = _synth_scen(months[E], paths=[], wave=[dict(id="inflation_gold", label="黃金 6 個月漲 ≥ 5%", prob=70.0, base=50.0)])
        check("(c) 產業鏈面：跨鏈下一波（inflation_gold，c_gold chg6 >= 5，差 20）→ 3、6 個月判漲；12 個月不用下一波 → 無訊號",
              face_chain(S_w, tmap, "c_gold", 3)["j"] == UP and face_chain(S_w, tmap, "c_gold", 6)["chain_name"] == "跨鏈下一波"
              and face_chain(S_w, tmap, "c_gold", 12)["j"] == NONE)
        sim = lambda med, ne: dict(similar={"6": dict(median=med, n_episodes=ne, n=30)}, lowbase=None)   # noqa: E731
        fa = [face_analog(dict(targets=dict(assets={"eq_spx": sim(m, 5)})), {}, "eq_spx", 6, sg, band)["j"] for m in (3.0, 0.5, -3.0)]
        check("(c) 歷史類比面：相似時點中位數 → 漲／持平／跌；少於 3 段 → 無訊號；沒有確切標的 → 平常＋knn；反向標的取負號",
              fa == [UP, FLAT, DOWN] and face_analog(dict(targets=dict(assets={"eq_spx": sim(3.0, 2)})), {}, "eq_spx", 6, sg, band)["j"] == NONE
              and face_analog(dict(targets=dict(assets={})), dict(base=1.0, knn=2.5), "eq_spx", 6, sg, band)["est"] == 3.5
              and face_analog(dict(targets=dict(assets={})), dict(base=None, knn=None), "eq_spx", 6, sg, band)["j"] == NONE
              and face_analog(dict(targets=dict(assets={"fx_usdjpy~inv": sim(-3.0, 5)})), {}, "fx_usdjpy", 6, sg, band)["est"] == 3.0)
        lb = lambda med, ne: dict(lowbase=dict(pct=12, bucket="最低 20%", hist={"6": dict(buckets=[dict(bucket="最低 20%", median=med, n_episodes=ne)]),   # noqa: E731
                                                                                  "12": dict(buckets=[dict(bucket="最低 20%", median=-med, n_episodes=ne)])}))
        fl = [face_level(dict(targets=dict(assets={"eq_spx": lb(m, 4)})), "eq_spx", 6, sg, band)["j"] for m in (5.0, 0.5, -5.0)]
        check("(c) 位階面：目前組別的中位報酬 → 漲／持平／跌；3 個月沿用 6 個月的表；該組少於 3 段或沒有位階 → 無訊號",
              fl == [UP, FLAT, DOWN] and face_level(dict(targets=dict(assets={"eq_spx": lb(5.0, 4)})), "eq_spx", 3, sg, band)["est"] == 5.0
              and face_level(dict(targets=dict(assets={"eq_spx": lb(5.0, 4)})), "eq_spx", 12, sg, band)["j"] == DOWN
              and face_level(dict(targets=dict(assets={"eq_spx": lb(5.0, 2)})), "eq_spx", 6, sg, band)["j"] == NONE
              and face_level(dict(targets=dict(assets={})), "eq_spx", 6, sg, band)["j"] == NONE)
        # (d) 投票
        v1, v2, v3 = vote([UP, UP, DOWN, NONE]), vote([UP, DOWN, NONE, NONE]), vote([NONE] * 4)
        check("(d) 投票：漲 2 跌 1 → 漲、一致度 2／3；漲 1 跌 1 平手 → 持平並寫明平手；全部無訊號 → 持平並寫明",
              v1[0] == UP and v1[4] == "2／3 面同向" and v2[0] == FLAT and "平手" in v2[4] and "平手" in v2[5]
              and v3[0] == FLAT and "沒有訊號" in v3[5] and v3[1:4] == (0, 0, 0))

        # (e) 帳本：建批、重跑不重建、到期對答案
        D = tmp / "d"
        g_now = _G(months, {k: v.copy() for k, v in arr.items()}, E)
        S1 = _synth_scen(months[E])
        today = dt.date(2026, 10, 12)
        r1 = update(g_now, series, S1, None, today, D, log=quiet)
        led1 = json.loads((D / "ledger.json").read_text(encoding="utf-8"))
        check("(e) 第一批：SC-<asof>、資產 3 × 3 期間＝9 列、事件 1 個候選 × 2 期限＝2 列、全部未到期",
              r1["new_batch"]["id"] == f"SC-{months[E]}" and len(led1["assets"]) == 9 and len(led1["events"]) == 2
              and all(x["status"] == PENDING for x in led1["assets"] + led1["events"]), str(r1["new_batch"]))
        files1 = {n: (D / n).read_bytes() for n in CSV_FILES + ("ledger.json",)}
        r2 = update(g_now, series, S1, None, today, D, log=quiet)
        check("(e) 同一個資料月份重跑：不重複建批、帳本與五份 CSV 位元組不變",
              r2["new_batch"] is None and all((D / n).read_bytes() == b for n, b in files1.items()))
        check("(e) CSV：UTF-8 無 BOM、標題列＝欄位常數、資產 136 欄、事件 35 欄（2026-10-17 起第 77／33 欄＝設定版本，其後是 AI 判讀面 10／2 欄；2026-11-10 起資產再加方法 18 欄、第二期 17 欄、第四期 14 欄、第五期 36 欄）、% 欄兩位小數",
              not files1["scenario_assets.csv"].startswith(b"\xef\xbb\xbf")
              and files1["scenario_assets.csv"].decode().splitlines()[0].split(",") == [c[1] for c in ASSET_COLS]
              and len(ASSET_COLS) == 172 and len(EVENT_COLS) == 35 and ASSET_COLS[76][0] == EVENT_COLS[32][0] == "settings_version"
              and [c[0] for c in ASSET_COLS[77:87]] == list(AI_A_PRED + AI_A_RES) and [c[0] for c in EVENT_COLS[33:]] == list(AI_E_PRED)
              and [c[0] for c in ASSET_COLS[87:105]] == list(METHOD_A_PRED + METHOD_A_RES)
              and [c[0] for c in ASSET_COLS[105:122]] == list(METHOD2_A_PRED + METHOD2_A_RES)
              and [c[0] for c in ASSET_COLS[122:136]] == list(METHOD3_A_PRED + METHOD3_A_RES)
              and [c[0] for c in ASSET_COLS[136:]] == list(METHOD5_A_PRED + METHOD5_A_RES)
              and re.fullmatch(r"-?\d+\.\d\d", files1["scenario_assets.csv"].decode().splitlines()[1].split(",")[9]) is not None)
        # 到期：資料往後走 12 個月（再多 1 個月給月均價序列）
        g_later = _G(months, {k: v.copy() for k, v in arr.items()}, E + 13)
        update(g_later, series, None, None, dt.date(2027, 11, 5), D, log=quiet)
        led2 = json.loads((D / "ledger.json").read_text(encoding="utf-8"))
        row_spx = next(x for x in led2["assets"] if x["sid"] == "eq_spx" and x["h"] == 6)
        row_gold = next(x for x in led2["assets"] if x["sid"] == "c_gold" and x["h"] == 12)
        hand_spx = _r2(100 * np.log(arr["eq_spx"][E + 6] / arr["eq_spx"][E]))
        hand_gold = _r2(100 * np.log(arr["c_gold"][E + 1 + 12] / arr["c_gold"][E + 1]))
        f_model = np.vstack([CH.forward(g_later, s, 6, "price") for s in ("eq_spx",)]).T      # scenario.py:659 同一個寫法產生的序列
        check("(f) 到期報酬＝模型目標同一個函式（chains.forward）在起算月的值，並和手算對數報酬一致（一般序列與月均價序列各一筆）",
              row_spx["status"] == DONE and row_spx["actual"] == hand_spx == _r2(f_model[E, 0]) and row_gold["actual"] == hand_gold,
              f"{row_spx['actual']} {hand_spx} {row_gold['actual']} {hand_gold}")
        check("(f) 結算欄位齊全：實際分類、綜合／幅度對錯、幅度誤差、80% 區間、四面對錯、問題代碼",
              all(row_spx.get(k) not in (None, "") for k in ("actual_cls", "comp_ok", "mag_ok", "mag_err", "in_band", "ok_macro", "codes", "diag", "settled_on"))
              and row_spx["actual_cls"] == cls(row_spx["actual"], row_spx["band"]))
        r0 = next(x for x in led1["assets"] if x["sid"] == "eq_spx" and x["h"] == 6)
        hv = [100 * np.log(arr["eq_spx"][t + 6] / arr["eq_spx"][t]) for t in range(0, E - 6 + 1)]
        mu_h = float(np.mean(hv))
        check("(f2) 80% 結果區間＝預測報酬＋(歷史第 10／90 百分位 − 歷史平均)，歷史＝σ_h 同一份樣本（手算）；模型平均值區間＝平常＋自助法 lo／hi 另放",
              r0["lo"] == _r2(r0["pred"] + _r2(float(np.percentile(hv, 10)) - mu_h)) and r0["hi"] == _r2(r0["pred"] + _r2(float(np.percentile(hv, 90)) - mu_h))
              and r0["mlo"] == _r2(1.0 - 2.0) and r0["mhi"] == _r2(1.0 + 3.0) and r0["lo"] < r0["pred"] < r0["hi"], str((r0["lo"], r0["pred"], r0["hi"])))
        fp = [(r0[f"pu_{k}"], r0[f"pf_{k}"], r0[f"pd_{k}"]) for k in ("macro", "analog", "level") if r0[f"pu_{k}"] is not None]
        check("(f2) 綜合機率＝有機率的面三類機率等權平均、面數；機率判斷套 40% 規則；幅度推演＝預測報酬套同一套機率",
              (r0["cp_up"], r0["cp_flat"], r0["cp_down"]) == tuple(_r2(sum(p_[i] for p_ in fp) / len(fp)) for i in range(3)) and r0["cp_n"] == len(fp)
              and r0["cp_j"] == pjudge((r0["cp_up"], r0["cp_flat"], r0["cp_down"])) and (r0["pu_mag"], r0["pf_mag"], r0["pd_mag"]) == probs3(r0["pred"], r0["sigma"], r0["band"])
              and r0["mag"] == pjudge(probs3(r0["pred"], r0["sigma"], r0["band"])), str(fp))
        check("(f2) 結算：綜合機率 Brier＝Σ(p−o)²（手算）、機率判斷對錯",
              row_spx["cp_brier"] == round(sum((p_ / 100 - (1.0 if c_ == row_spx["actual_cls"] else 0.0)) ** 2
                                               for p_, c_ in zip((row_spx["cp_up"], row_spx["cp_flat"], row_spx["cp_down"]), CLASSES)), 4)
              and row_spx["cp_ok"] == (OK_T if row_spx["cp_j"] == row_spx["actual_cls"] else BAD_T) and brier3((100.0, 0.0, 0.0), UP) == 0.0
              and brier3((100 / 3, 100 / 3, 100 / 3), FLAT) == BRIER_UNIFORM)
        # 資料未到不結算：月均價序列 12 個月要到 E+13
        g_short = _G(months, {k: v.copy() for k, v in arr.items()}, E + 12)
        D2 = tmp / "d2"
        update(g_now, series, S1, None, today, D2, log=quiet)
        update(g_short, series, None, None, dt.date(2027, 10, 5), D2, log=quiet)
        led_s = json.loads((D2 / "ledger.json").read_text(encoding="utf-8"))
        st = {(x["sid"], x["h"]): x["status"] for x in led_s["assets"]}
        check("(f) 資料未到不結算：end＝起算月＋12 時，黃金（月均價，要 +13）12 個月仍未到期，美股 12 個月已結算",
              st[("c_gold", 12)] == PENDING and st[("eq_spx", 12)] == DONE, str(st))
        # 已結算不重算：之後資料被改，結果不變
        arr_rev = {k: v.copy() for k, v in arr.items()}
        arr_rev["eq_spx"] = arr_rev["eq_spx"] * 1.5 ** np.arange(len(months))
        update(_G(months, arr_rev, E + 14), series, None, None, dt.date(2027, 12, 5), D, log=quiet)
        led3 = json.loads((D / "ledger.json").read_text(encoding="utf-8"))
        check("(f) 已結算不重算：之後序列被改，已結算列的結果欄位一字不變",
              all(a_ == b_ for a_, b_ in zip(led2["assets"], led3["assets"]) if a_["status"] == DONE))
        # 預測欄不可被改（寫入防線）
        bad = copy.deepcopy(led3)
        bad["assets"][0]["f_macro"] = 99.0
        try:
            check_append_only(led3, bad)
            g1 = False
        except RuntimeError:
            g1 = True
        bad2 = copy.deepcopy(led3)
        done_i = next(i for i, x in enumerate(bad2["assets"]) if x["status"] == DONE)
        bad2["assets"][done_i]["actual"] = 0.0
        try:
            check_append_only(led3, bad2)
            g2 = False
        except RuntimeError:
            g2 = True
        bad3 = copy.deepcopy(led3)
        bad3["assets"].pop()
        try:
            check_append_only(led3, bad3)
            g3 = False
        except RuntimeError:
            g3 = True
        check("(f) 寫入防線：改預測欄、改已結算列的結果、刪列 → 都拒絕", g1 and g2 and g3)

        # (g) 事件：用 scenario.py 的 _masks；Brier
        calls = []
        orig = SC._masks

        def spy(*a, **k):
            calls.append(1)
            return orig(*a, **k)
        SC._masks = spy
        try:
            D3 = tmp / "d3"
            update(g_now, series, S1, None, today, D3, log=quiet)
            update(g_later, series, None, None, dt.date(2027, 11, 5), D3, log=quiet)
        finally:
            SC._masks = orig
        led_e = json.loads((D3 / "ledger.json").read_text(encoding="utf-8"))
        ev6 = next(x for x in led_e["events"] if x["H"] == 6)
        t_spx = tmap["carry_spx"]
        m_hand = CH.trigger_mask(CH.transform(g_later, "eq_spx", "chg3", "price"), t_spx["cmp"], t_spx["thr"], g_later.end)
        y6 = bool(m_hand[E + 1:E + 7].any())
        check("(g) 事件是否發生：呼叫 scenario.py 的 _masks（攔截到呼叫），結果＝同一套 transform／trigger_mask 手算",
              len(calls) > 0 and ev6["status"] == DONE and ev6["happened"] == ("是" if y6 else "否"), f"{len(calls)} {ev6['happened']} {y6}")
        check("(g) Brier＝(機率÷100−實際)²、平常 Brier＝(平常÷100−實際)²（4 位小數）",
              ev6["brier"] == round((ev6["prob"] / 100 - (1.0 if y6 else 0.0)) ** 2, 4)
              and ev6["brier_base"] == round((ev6["base"] / 100 - (1.0 if y6 else 0.0)) ** 2, 4) and ev6["prob"] == 45.0 and ev6["prob_src"] == "校準後")
        check("(g) 事件列：分組（差 15 → 比平常更可能）、白話名稱（config.SCENARIO_PLAIN）、前導事件白話、條件從觸發定義",
              ev6["group"] == G_MORE and ev6["plain"] == "美股下跌" and ev6["after"] == "日圓轉強" and ev6["cond"] == "chg3 <= -3.0"
              and ev6["chain"] == "日圓套利平倉" and ev6["due"] == _madd(months[E], 6))

        # (h) 診斷代碼：每一類至少一個案例
        base_row = dict(comp=UP, j_macro=UP, j_chain=NONE, j_analog=FLAT, j_level=NONE, band=2.0, lo=1.0, hi=6.0, chain_event="X")
        c_ok = diag_asset(base_row, 3.0, UP, None)[0]
        c_mag = diag_asset(base_row, 9.0, UP, None)[0]
        c_split = diag_asset(base_row, 1.0, FLAT, None)[0]
        c_all = diag_asset(dict(base_row, j_analog=UP), -5.0, DOWN, None, "某事件（2026-11-02）")
        c_chain = diag_asset(dict(base_row, comp=DOWN, j_macro=DOWN, j_chain=DOWN, j_analog=DOWN), 5.0, UP, "否")[0]
        c_flat = diag_asset(dict(base_row, comp=FLAT, j_macro=FLAT, j_analog=FLAT), 3.0, UP, None)[0]
        c_flat_big = diag_asset(dict(base_row, comp=FLAT, j_macro=FLAT, j_analog=FLAT), 5.0, UP, None)[0]
        c_none = diag_asset(dict(base_row, comp=FLAT, j_macro=NONE, j_analog=NONE), 5.0, UP, None)
        check("(h) 資產診斷：OK；OK|MAG_ONLY（方向對、區間外）；FACE_SPLIT|FLAT_MISS（預測漲實際持平、有面判對）",
              c_ok == ["OK"] and c_mag == ["OK", "MAG_ONLY"] and c_split == ["FACE_SPLIT", "FLAT_MISS"], f"{c_ok} {c_mag} {c_split}")
        check("(h) 資產診斷：ALL_WRONG（附期間事件）；ALL_WRONG|CHAIN_BROKEN（鏈面錯且依賴事件沒發生）；FLAT_MISS 只在 |實際| < 2 個帶",
              c_all[0] == ["ALL_WRONG"] and "某事件" in c_all[1][0] and c_chain == ["ALL_WRONG", "CHAIN_BROKEN"]
              and c_flat == ["ALL_WRONG", "FLAT_MISS"] and c_flat_big == ["ALL_WRONG"] and c_none[0] == ["ALL_WRONG"] and "四面都沒有訊號" in c_none[1][0],
              f"{c_all[0]} {c_chain} {c_flat} {c_flat_big} {c_none[0]}")
        ev_codes = [diag_event(G_MORE, True, True)[0], diag_event(G_MORE, False, False)[0], diag_event(G_MORE, False, True)[0],
                    diag_event(G_LESS, True, True)[0], diag_event(G_LESS, False, True)[0], diag_event(G_NEAR, True, True)[0]]
        check("(h) 事件診斷：OK、CHAIN_BROKEN、TOO_EARLY_OR_WRONG、MISSED、OK、NA",
              ev_codes == ["OK", "CHAIN_BROKEN", "TOO_EARLY_OR_WRONG", "MISSED", "OK", "NA"], str(ev_codes))

        # (i) 帳本：缺但備份在 → 拒絕；CSV 列順序穩定（新批在後）
        D4 = tmp / "d4"
        shutil.copytree(D, D4)
        (D4 / "ledger.json").unlink()
        before = {n: (D4 / n).read_bytes() for n in CSV_FILES}
        try:
            update(g_now, series, S1, None, today, D4, log=quiet)
            g4 = False
        except FileNotFoundError:
            g4 = not (D4 / "ledger.json").exists() and all((D4 / n).read_bytes() == b for n, b in before.items())
        check("(i) 帳本不見但 ledger.prev.json 還在 → 拒絕重建（不寫任何檔）", g4)
        ids_old = [x["id"] for x in led3["assets"]]
        S2 = _synth_scen(months[E + 14])
        update(_G(months, {k: v.copy() for k, v in arr.items()}, E + 14), series, S2, None, dt.date(2027, 12, 6), D, log=quiet)
        led4 = json.loads((D / "ledger.json").read_text(encoding="utf-8"))
        csv_ids = _csv_ids(D / "scenario_assets.csv")
        check("(i) 新資料月份 → 新批接在最後；CSV 舊列順序不變（編號欄前段＝舊帳本）",
              [x["id"] for x in led4["assets"]][:len(ids_old)] == ids_old and len(led4["batches"]) == 2 and csv_ids[:len(ids_old)] == ids_old
              and len(csv_ids) == len(led4["assets"]))
        (D / "scenario_assets.csv").write_text((D / "scenario_assets.csv").read_text(encoding="utf-8").replace(ids_old[0], "X" + ids_old[0], 1), encoding="utf-8")
        lb_before = (D / "ledger.json").read_bytes()
        try:
            update(_G(months, {k: v.copy() for k, v in arr.items()}, E + 15), series, None, None, dt.date(2028, 1, 6), D, log=quiet)
            g5 = False
        except RuntimeError:
            g5 = (D / "ledger.json").read_bytes() == lb_before
        check("(i) CSV 舊列被動過 → 拒絕寫入，而且帳本沒有先被寫", g5)

        # (j) 統計、規則、欄位說明
        sr = stats_rows(led4)
        nv4 = len({x.get("settings_version") or "" for x in led4["assets"] + led4["events"]})
        iv = len(BASE_STATS_COLS)                    # 設定版本那一欄（2026-11-10 起後面還有 RPS 四欄）
        nov = lambda x: x[:iv] + x[iv + 1:]           # noqa: E731
        check("(j) 統計：「全部」固定 21＋2＋11 列，之後每個設定版本各 34 列（設定版本欄＝全部／版本，後面是 RPS 四欄）、每列欄數＝標題；判定數 < 30 有提醒；混淆矩陣加總＝判定數",
              len(sr) == 34 * (1 + nv4) and all(len(x) == len(STATS_COLS) for x in sr) and sr[0][iv - 1] == "判定數 < 30 勿過度解讀"
              and all(x[iv] == STATS_ALL for x in sr[:34]) and all(x[iv] == ST.cur().version for x in sr[34:])
              and [nov(x) for x in sr[34:68]] == [nov(x) for x in sr[:34]] and all(sum(x[9:18]) == x[3] for x in sr[:21]), str(len(sr)))
        ib, iu = STATS_COLS.index("多類 Brier（平均）"), STATS_COLS.index("三類各 1/3 基準 Brier")
        row_cp = next(x for x in sr if x[1] == "6 個月" and x[2] == "綜合機率判斷")
        done6 = [x for x in led4["assets"] if x["h"] == 6 and x["status"] == DONE and x["cp_j"] != NONE]
        hand_b = round(sum(sum((p_ / 100 - (1.0 if c_ == x["actual_cls"] else 0.0)) ** 2 for p_, c_ in zip((x["cp_up"], x["cp_flat"], x["cp_down"]), CLASSES))
                           for x in done6) / len(done6), 4)
        check("(j) 統計：綜合機率判斷一列的多類 Brier＝逐列 Σ(p−o)² 的平均（手算）、1/3 基準＝0.6667、命中數＝機率判斷對的列；投票那一列沒有 Brier",
              row_cp[ib] == hand_b and row_cp[iu] == 0.6667 and row_cp[4] == sum(1 for x in done6 if x["cp_ok"] == OK_T)
              and next(x for x in sr if x[1] == "6 個月" and x[2] == "綜合判斷（投票）")[ib] is None, f"{row_cp[ib]} {hand_b}")
        rr = rules_rows()
        check("(j) 規則表：每一個診斷代碼都有定義列、欄數＝forecast_rules 同表頭；欄位說明涵蓋資產 76、事件 32、統計全部欄",
              all(len(x) == len(RULES_HEADER) == len(FC.RULES_HEADER) + 1 for x in rr) and {f"D-{c}" for c in ASSET_CODES} <= {x[0] for x in rr}
              and {f"ED-{c}" for c in EVENT_CODES} <= {x[0] for x in rr}
              and len(columns_rows()) == len(ASSET_COLS) + len(EVENT_COLS) + len(STATS_COLS))
        allt = assets_csv_text(led4) + events_csv_text(led4) + stats_csv_text(led4) + rules_csv_text() + columns_csv_text()
        check("(j) 輸出文字客觀敘述：沒有「課堂」「老師」", not re.search("課堂|老師", allt))

        # (k) 每週分頁
        b2 = next(b for b in led4["batches"] if b["id"] == f"SC-{months[E + 14]}")
        yy, ww, _ = dt.date.fromisoformat(b2["created"]).isocalendar()
        wk2 = f"{yy}-W{ww:02d}"
        tabs = tabs_for_week(led4, wk2)
        tabs_early = tabs_for_week(led4, "2026-W41")
        check("(k) 每週分頁：四個分頁名稱與順序；當週有效批次＝該週星期日以前最新的一批＋所有已結算列；建批以前的週只有已結算列",
              [t["name"] for t in tabs] == WEEKLY_TABS and len(tabs[0]["rows"]) - 1 == sum(1 for x in led4["assets"] if x["batch"] == b2["id"] or x["status"] == DONE)
              and len(tabs_early[0]["rows"]) - 1 == sum(1 for x in led4["assets"] if x["status"] == DONE)
              and [c[0] for c in tabs[0]["rows"][0]] == [c[1] for c in ASSET_COLS])
        from . import xlsx as X
        xa = X.workbook(tabs)
        check("(k) 每週分頁可寫成 xlsx 且決定性（同內容兩次位元組相同）", xa == X.workbook(tabs_for_week(json.loads(json.dumps(led4)), wk2)))

        # (l) 白話名稱：Python（config）與網頁（64-story.js）逐字相同
        js = _js_objects()
        check("(l) 白話名稱單一來源：config.SCENARIO_PLAIN／CHAIN_PLAIN／CHAIN_WHY 和 64-story.js 的 SC_PLAIN／SC_CHAIN_PLAIN／SC_CHAIN_WHY 逐字相同",
              js["SC_PLAIN"] == C.SCENARIO_PLAIN and js["SC_CHAIN_PLAIN"] == C.SCENARIO_CHAIN_PLAIN and js["SC_CHAIN_WHY"] == C.SCENARIO_CHAIN_WHY
              and len(C.SCENARIO_PLAIN) >= 39)

        # (n) 事件列 flow 文字的解析（parse_flow；簡表與流程圖分頁用的同一份文法）
        pf_all = [parse_flow(x.get("flow")) for x in led4["events"]]
        check("(n) 每一列事件的 flow 都解析得開；節點數＝flow 裡「 → 」分段數；剛好一個 ◎ 且那個節點名＝該列事件的白話名；◎ 節點的機率與平常＝該列的機率與平常",
              all(p_ is not None for p_ in pf_all) and all(len(p_[1]) == len(x["flow"].split("｜", 1)[1].split(" → ")) for p_, x in zip(pf_all, led4["events"]))
              and all(sum(1 for n_ in p_[1] if n_["mark"] == "◎") == 1 for p_ in pf_all)
              and all(next(n_ for n_ in p_[1] if n_["mark"] == "◎")["name"] == x["plain"] for p_, x in zip(pf_all, led4["events"]))
              and all(next(n_ for n_ in p_[1] if n_["mark"] == "◎")["prob"] == x["prob"] and next(n_ for n_ in p_[1] if n_["mark"] == "◎")["base"] == x["base"]
                      for p_, x in zip(pf_all, led4["events"]) if x.get("prob") is not None and x.get("base") is not None),
              str([x["flow"] for x, p_ in zip(led4["events"], pf_all) if p_ is None][:2]))
        wv = parse_flow(_wave_flow(dict(after="前導事件", plain="下一波事件", prob=40.0, base=30.0)))
        check("(n) 跨鏈下一波的 flow（下一波訊號：前導 → 事件 ◎ 機率（平常））也解析得開，前導視為已成立；不符格式的文字回 None",
              wv == ("下一波訊號", [dict(name="前導事件", mark="✓", prob=None, base=None), dict(name="下一波事件", mark="◎", prob=40.0, base=30.0)])
              and parse_flow("亂寫") is None and parse_flow(None) is None and parse_flow("鏈：甲｜乙 ?") is None)

        # (m) 簡表 xlsx（scenario_simple.xlsx）：值直接寫進儲存格；原因拆成短欄位、符號加顏色；流程欄與流程圖分頁；全部批次一份＋每批一份
        from . import xlsx as X
        sx = simple_xlsx(led4)
        sx_full = simple_xlsx(led4, slim=False)                # 完整欄位版（精簡版開著時，內容與格式的逐格檢查都拿這份）
        sheets, fill_of, font_of = _xl_read(sx)
        sheets_f, _fo, _fn = _xl_read(sx_full)
        ev_head_full = ["事件", "推演", "機率%", "平常%", "差距（點）", "期限（月）", "建立日期", "到期月份", "前導事件（已成立）", "鏈", "門檻（原文）", "歷史段數", "中位等待（月）", "流程",
                        "【人工填】真實結果（有發生／沒發生）", "【人工填】實際情況（幅度、發生月份）", "【人工填】沒發生的話問題出在哪", "【人工填】填寫人／日期",
                        "系統結果：是否發生", "系統結果：發生月份"]
        as_head_full = ["資產", "期間（月）", "建立日期", "到期月份", "判斷", "預測報酬%", "80% 區間", "總經面", "產業鏈面", "歷史類比面", "位階面", "AI 判讀面", "投票（漲／平／跌）", "流程",
                        "【人工填】真實結果（漲／持平／跌）", "【人工填】實際漲跌%", "【人工填】判斷錯的話問題出在哪一面", "【人工填】填寫人／日期",
                        "系統結果：實際報酬%", "系統結果：實際分類"]
        slim_drop = {"前導事件（已成立）", "鏈", "總經面", "產業鏈面", "歷史類比面", "位階面", "AI 判讀面", "投票（漲／平／跌）"}
        ev_head = [t for t in ev_head_full if not (SIMPLE_SLIM and t in slim_drop)]
        as_head = [t for t in as_head_full if not (SIMPLE_SLIM and t in slim_drop)]
        S_EV, S_AS, S_FL, S_RD = (sheets[n] for n in ("事件推演", "資產推演", "流程圖", "說明"))
        F_EV, F_AS = sheets_f["事件推演"], sheets_f["資產推演"]
        val = lambda row, i: row.get(i, (None, 0))[0]   # noqa: E731
        sty = lambda row, i: row.get(i, (None, 0))[1]   # noqa: E731
        ci = lambda sh, title: next(i for i, c in sh["rows"][0].items() if c[0] == title)   # noqa: E731  標題 → 欄序號
        cv = lambda sh, row, title: val(row, ci(sh, title))   # noqa: E731
        fill_at = lambda sh, row, i: fill_of[row[i][1] if i in row else sh["colstyle"].get(i, 0)]   # noqa: E731  沒有儲存格元素時用整欄預設樣式
        RED, GRN, GRY_T, BLUE, YEL, GRY = "FFC62828", "FF2E7D32", "FF757575", "FFDDEBF7", "FFFFF2CC", "FFF2F2F2"
        check("(m) 簡表：分頁名稱與順序＝事件推演、資產推演、流程圖、說明；第 1 列是標題（照規格；精簡版拿掉前導事件、鏈、四面與投票欄，流程欄都保留）",
              list(sheets) == SIMPLE_TABS == ["事件推演", "資產推演", "流程圖", "說明"] and [val(S_EV["rows"][0], i) for i in range(len(ev_head))] == ev_head
              and [val(S_AS["rows"][0], i) for i in range(len(as_head))] == as_head and len(S_EV["rows"][0]) == len(ev_head) and len(S_AS["rows"][0]) == len(as_head)
              and [c[1] for c in _cols(SIMPLE_EVENT_COLS)] == ev_head and [c[1] for c in _cols(SIMPLE_ASSET_COLS)] == as_head
              and "流程" in ev_head and "流程" in as_head and ci(S_EV, "流程") < ci(S_EV, "【人工填】真實結果（有發生／沒發生）") and ci(S_AS, "流程") < ci(S_AS, "【人工填】真實結果（漲／持平／跌）")
              and [val(F_EV["rows"][0], i) for i in range(20)] == ev_head_full and [val(F_AS["rows"][0], i) for i in range(20)] == as_head_full)
        ev_by = {(x["plain"], x["H"], x["created"]): x for x in led4["events"]}
        as_by = {(x["name"], x["h"], x["created"]): x for x in led4["assets"]}
        ev_key = lambda sh, r: (cv(sh, r, "事件"), int(cv(sh, r, "期限（月）")), cv(sh, r, "建立日期"))   # noqa: E731
        as_key = lambda sh, r: (cv(sh, r, "資產"), int(cv(sh, r, "期間（月）")), cv(sh, r, "建立日期"))   # noqa: E731
        check("(m) 簡表：列數＝帳本列數（事件推演 events、資產推演 assets，每列一筆、不多不少），每列都對得到帳本的一列（事件＋期限＋建立日期、資產＋期間＋建立日期）",
              len(S_EV["rows"]) - 1 == len(led4["events"]) == len(ev_by) and len(S_AS["rows"]) - 1 == len(led4["assets"]) == len(as_by)
              and {ev_key(S_EV, r) for r in S_EV["rows"][1:]} == set(ev_by) and {as_key(S_AS, r) for r in S_AS["rows"][1:]} == set(as_by))
        led4_rt = json.loads(json.dumps(led4))
        D6 = tmp / "d6"
        D6.mkdir()
        bids = [b["id"] for b in led4["batches"]]
        names6 = [SIMPLE_FILE, SIMPLE_CSV] + [simple_batch_file(b, e) for b in bids for e in ("xlsx", "csv")]
        w1 = write_simple(D6, led4, log=quiet)
        st1 = [(D6 / n).stat() for n in names6]
        w2 = write_simple(D6, led4_rt, log=quiet)
        st2 = [(D6 / n).stat() for n in names6]
        check("(m) 簡表：決定性（同帳本兩次、深拷貝與 JSON 往返後位元組都相同）；內容沒變不重寫（全部批次與每批的 xlsx、csv 第二次寫入的 inode 與修改時間都不變）；寫出的檔＝simple_xlsx／simple_csv_text；沒有殘留暫存檔",
              len(bids) == 2 and sx == simple_xlsx(led4) == simple_xlsx(copy.deepcopy(led4)) == simple_xlsx(led4_rt) and simple_csv_text(led4) == simple_csv_text(led4_rt)
              and all(simple_xlsx(led4, b) == simple_xlsx(led4_rt, b) and simple_csv_text(led4, b) == simple_csv_text(led4_rt, b) for b in bids)
              and w1 is True and w2 is True and (D6 / SIMPLE_FILE).read_bytes() == sx and (D6 / SIMPLE_CSV).read_text(encoding="utf-8") == simple_csv_text(led4)
              and all((D6 / simple_batch_file(b)).read_bytes() == simple_xlsx(led4, b) and (D6 / simple_batch_file(b, "csv")).read_text(encoding="utf-8") == simple_csv_text(led4, b) for b in bids)
              and [(x.st_ino, x.st_mtime_ns) for x in st1] == [(x.st_ino, x.st_mtime_ns) for x in st2] and not list(D6.glob("*.tmp")))
        with open(D6 / SIMPLE_FILE, "wb") as fh:
            fh.write(b"old")
        with open(D6 / simple_batch_file(bids[0]), "wb") as fh:
            fh.write(b"old")
        write_simple(D6, led4, log=quiet)
        check("(m) 簡表：檔案內容不同時會被換成新的（原子替換，全部批次與每批都一樣）",
              (D6 / SIMPLE_FILE).read_bytes() == sx and (D6 / simple_batch_file(bids[0])).read_bytes() == simple_xlsx(led4, bids[0]) and not list(D6.glob("*.tmp")))
        # 已結算列的系統欄有值、未到期列為空（用標題找欄）
        ev_done = [r for r in S_EV["rows"][1:] if ev_by[ev_key(S_EV, r)]["status"] == DONE]
        ev_pend = [r for r in S_EV["rows"][1:] if ev_by[ev_key(S_EV, r)]["status"] == PENDING]
        as_done = [r for r in S_AS["rows"][1:] if as_by[as_key(S_AS, r)]["status"] == DONE]
        as_pend = [r for r in S_AS["rows"][1:] if as_by[as_key(S_AS, r)]["status"] == PENDING]
        ev_s, as_s = ["系統結果：是否發生", "系統結果：發生月份"], ["系統結果：實際報酬%", "系統結果：實際分類"]
        check("(m) 簡表：已結算列的系統結果欄有值（事件：是否發生、發生月份；資產：實際報酬、實際分類，數值＝帳本），未到期列的系統結果欄全是空白",
              ev_done and ev_pend and as_done and as_pend
              and all(cv(S_EV, r, ev_s[0]) == ev_by[ev_key(S_EV, r)]["happened"] and cv(S_EV, r, ev_s[0]) in ("是", "否") and cv(S_EV, r, ev_s[1]) == ev_by[ev_key(S_EV, r)]["hit_month"] for r in ev_done)
              and all(cv(S_AS, r, as_s[0]) == as_by[as_key(S_AS, r)]["actual"] and isinstance(cv(S_AS, r, as_s[0]), float) and cv(S_AS, r, as_s[1]) == as_by[as_key(S_AS, r)]["actual_cls"]
                      and cv(S_AS, r, as_s[1]) in (UP, FLAT, DOWN) for r in as_done)
              and all(cv(S_EV, r, t) is None for r in ev_pend for t in ev_s) and all(cv(S_AS, r, t) is None for r in as_pend for t in as_s),
              f"{len(ev_done)} {len(ev_pend)} {len(as_done)} {len(as_pend)}")
        # 每格內容＝帳本（符號、數字、文字；不靠產品程式的格式函式，期望值在這裡獨立算）。完整欄位版逐格檢查
        SYM = {UP: "▲", DOWN: "▼", FLAT: "—"}
        sg = lambda v: ("−" if round(v, 2) < 0 else "+") + f"{abs(round(v, 2)):.2f}"   # noqa: E731
        tx = lambda v: f"{v:.2f}".rstrip("0").rstrip(".")   # noqa: E731
        exp_face = lambda est, j: "無訊號" if est is None or j not in SYM else f"{SYM[j]} {sg(est)}%"   # noqa: E731

        def exp_chain(x):
            if not x["chain_event"] or x["chain_prob"] is None or x["chain_base"] is None:
                return "無訊號"
            p_, b_ = tx(x["chain_prob"]), tx(x["chain_base"])
            return f"{SYM[x['j_chain']]} {x['chain_event']} {p_}%（平常 {b_}%）" if x["j_chain"] in SYM else f"無訊號（{x['chain_event']} {p_}%／平常 {b_}%）"
        gv = lambda sh, r, t: val(r, ci(sh, t))   # noqa: E731
        ev_ok = all(gv(F_EV, r, "事件") == x["plain"] and gv(F_EV, r, "推演") == {G_MORE: "↑ 比平常更可能", G_LESS: "↓ 比平常更不可能", G_NEAR: "＝ 差不多", G_NONE: "無資料"}[x["group"]]
                    and gv(F_EV, r, "機率%") == x["prob"] and gv(F_EV, r, "平常%") == x["base"]
                    and gv(F_EV, r, "差距（點）") == ("0" if x["gap"] == 0 else ("−" if x["gap"] < 0 else "+") + f"{abs(x['gap']):g}")
                    and gv(F_EV, r, "期限（月）") == x["H"] and gv(F_EV, r, "建立日期") == x["created"] and gv(F_EV, r, "到期月份") == x["due"]
                    and gv(F_EV, r, "前導事件（已成立）") == x["after"] and gv(F_EV, r, "鏈") == x["chain"] and gv(F_EV, r, "門檻（原文）") == x["label"]
                    and gv(F_EV, r, "歷史段數") == x["n_episodes"] and gv(F_EV, r, "中位等待（月）") == x["wait"] and gv(F_EV, r, "流程") == x["flow"]
                    for r in F_EV["rows"][1:] for x in [ev_by[ev_key(F_EV, r)]])
        as_ok = all(gv(F_AS, r, "資產") == x["name"] and gv(F_AS, r, "期間（月）") == x["h"] and gv(F_AS, r, "建立日期") == x["created"] and gv(F_AS, r, "到期月份") == x["due"]
                    and gv(F_AS, r, "判斷") == f"{SYM[x['comp']]} {x['comp']}" and gv(F_AS, r, "預測報酬%") == x["pred"] and gv(F_AS, r, "80% 區間") == f"{sg(x['lo'])}%～{sg(x['hi'])}%"
                    and gv(F_AS, r, "總經面") == exp_face(x["f_macro"], x["j_macro"]) and gv(F_AS, r, "產業鏈面") == exp_chain(x)
                    and gv(F_AS, r, "歷史類比面") == exp_face(x["f_analog"], x["j_analog"]) and gv(F_AS, r, "位階面") == exp_face(x["f_level"], x["j_level"])
                    and gv(F_AS, r, "投票（漲／平／跌）") == f"{x['v_up']}／{x['v_flat']}／{x['v_down']}"
                    for r in F_AS["rows"][1:] for x in [as_by[as_key(F_AS, r)]])
        check("(m) 簡表：事件每格＝帳本（事件、推演符號文字、機率、平常、差距、期限、建立日期、到期月份、前導事件、鏈、門檻原文、歷史段數、中位等待、流程；12 個月沒有段數就空白）",
              ev_ok and any(gv(F_EV, r, "歷史段數") is None for r in F_EV["rows"][1:]) and any(gv(F_EV, r, "歷史段數") is not None for r in F_EV["rows"][1:]))
        check("(m) 簡表：資產每格＝帳本（判斷「▲ 漲」、預測報酬、80% 區間「−x.xx%～+y.yy%」、四面各格的符號與數字、產業鏈格、投票「a／b／c」）", as_ok)
        # 流程欄：事件＝整條傳導鏈（✓ ◎ ○），◎ 的節點＝該列事件、機率與平常接在後面；資產＝四面符號 → 投票 → 判斷 → 預測
        flow_ev_ok = True
        for r in S_EV["rows"][1:]:
            x, fl = ev_by[ev_key(S_EV, r)], cv(S_EV, r, "流程")
            segs = fl.split("｜", 1)[1].split(" → ")
            flow_ev_ok &= (fl == x["flow"] and fl.startswith(f"鏈：{x['chain']}｜") and sum("◎" in sg_ for sg_ in segs) == 1
                           and any(sg_ == f"{x['plain']} ◎ {tx(x['prob'])}%（平常 {tx(x['base'])}%）" for sg_ in segs)
                           and all(re.fullmatch(r".+ [✓○]", sg_) for sg_ in segs if "◎" not in sg_))
        mk_p = lambda **k: dict(dict(id="p", name="某鏈", nodes=[dict(label="甲 3 個月升 ≥ 2%", trigger="carry_jpy", triggered=True), dict(label="乙", trigger="carry_spx"),   # noqa: E731
                                                                  dict(label="丙節點", trigger="x1"), dict(label="丁節點", trigger="x2", triggered=True)]), **k)
        p_demo = mk_p()
        fl_demo = _event_flow(p_demo, p_demo["nodes"][1], 47.0, 36.0)
        fl_demo0 = _event_flow(p_demo, p_demo["nodes"][2], None, None)
        check("(m) 簡表：事件流程欄——整條鏈由上游到下游，已成立 ✓、本列 ◎（機率與平常在後面）、還沒 ○；◎ 的節點＝該列事件；每列都對得上帳本的 flow；句型（✓ ◎ ○ 都出現）",
              flow_ev_ok and fl_demo == "鏈：某鏈｜日圓轉強 ✓ → 美股下跌 ◎ 47%（平常 36%） → 丙節點 ○ → 丁節點 ✓"
              and fl_demo0 == "鏈：某鏈｜日圓轉強 ✓ → 美股下跌 ○ → 丙節點 ◎ → 丁節點 ✓"
              and all(k in fl_demo for k in "✓◎○") and _wave_flow(dict(after="前導", plain="事件", prob=40.0, base=30.0)) == "下一波訊號：前導 → 事件 ◎ 40%（平常 30%）"
              and _wave_flow(dict(after=None, plain="事件", label="x", prob=None, base=None)) == "下一波訊號：— → 事件 ◎", f"{fl_demo}｜{fl_demo0}")
        as_flow_ok = True
        for r in S_AS["rows"][1:]:
            x, fl = as_by[as_key(S_AS, r)], cv(S_AS, r, "流程")
            pred = f"預測 {sg(x['pred'])}%（80% 區間 {sg(x['lo'])}～{sg(x['hi'])}）"
            chain = f"產業鏈 {SYM[x['j_chain']]} {x['chain_event']} {tx(x['chain_prob'])}%／平常 {tx(x['chain_base'])}%" if x["j_chain"] in SYM and x["chain_event"] else "產業鏈 無訊號"
            face = lambda n_, e_, j_: f"{n_} {SYM[j_]} {sg(e_)}%" if e_ is not None and j_ in SYM else f"{n_} 無訊號"   # noqa: E731
            exp = (f"{face('總經', x['f_macro'], x['j_macro'])} → {chain} → {face('類比', x['f_analog'], x['j_analog'])} → {face('位階', x['f_level'], x['j_level'])}"
                   f" ⇒ 投票 {x['v_up']}／{x['v_flat']}／{x['v_down']} ⇒ {SYM[x['comp']]} {x['comp']} ⇒ {pred}")
            as_flow_ok &= fl == exp and " ⇒ " in fl and fl.count("⇒") == 3
        check("(m) 簡表：資產流程欄——「總經 ▲ +2.76% → 產業鏈 — 美股下跌 30%／平常 38% → 類比 … → 位階 … ⇒ 投票 3／1／0 ⇒ ▲ 漲 ⇒ 預測 +2.74%（80% 區間 −6.69～+10.56）」，每列都符合；無訊號的面寫「無訊號」",
              as_flow_ok and any("無訊號" in cv(S_AS, r, "流程") for r in S_AS["rows"][1:]))
        # 補流程：只補缺的、有值不改；資料月份不同不補；check_append_only 允許空→有值、不允許有值被改
        S_cur = _synth_scen(months[E])
        led_f = copy.deepcopy(led4)
        b1 = next(b for b in led_f["batches"] if b["asof"] == months[E])
        keep_flow = {x["id"]: x["flow"] for x in led_f["events"]}
        evs1 = [x for x in led_f["events"] if x["batch"] == b1["id"]]
        evs2 = [x for x in led_f["events"] if x["batch"] != b1["id"]]
        evs1[0]["flow"] = None
        evs1[1]["flow"] = "手動寫的流程（不能被改）"
        evs2[0]["flow"] = None
        led_f.pop("chains", None)
        old_f = copy.deepcopy(led_f)
        nf_, nc_ = _fill_flows(led_f, S_cur)
        chains_ok = led_f["chains"][b1["id"]] == chains_overview(S_cur) and list(led_f["chains"]) == [b1["id"]]
        check_append_only(old_f, led_f)
        nf2, nc2 = _fill_flows(led_f, S_cur)
        bad_f = copy.deepcopy(led_f)
        bad_f["events"][0]["flow"] = "被改過的流程"
        try:
            check_append_only(led_f, bad_f)
            g_bad = False
        except RuntimeError:
            g_bad = True
        bad_c = copy.deepcopy(led_f)
        bad_c["chains"][b1["id"]][0]["flow"] = "改過"
        try:
            check_append_only(led_f, bad_c)
            g_bad_c = False
        except RuntimeError:
            g_bad_c = True
        check("(m) 簡表：補流程只補缺的（缺 flow 的事件列用現在的 paths 補一次、有值不改、資料月份不同不補），傳導鏈現況只補缺的批次；check_append_only 允許空→有值、不允許有值被改；補完再補一次不動",
              nf_ == 1 and nc_ == 1 and led_f["events"][led_f["events"].index(evs1[0])]["flow"] == keep_flow[evs1[0]["id"]] and evs1[1]["flow"] == "手動寫的流程（不能被改）"
              and evs2[0]["flow"] is None and chains_ok and (nf2, nc2) == (0, 0) and g_bad and g_bad_c
              and _fill_flows(dict(batches=[], events=copy.deepcopy(led4["events"])), _synth_scen("2099-01")) == (0, 0), f"{nf_} {nc_} {nf2} {nc2}")
        # update()：舊帳本（沒有 flow、沒有傳導鏈現況）遇到同資料月份的沙盤推演 → 補上並寫回帳本；之後不再變
        D9 = tmp / "d9"
        update(g_now, series, S1, None, today, D9, log=quiet)
        lj = json.loads((D9 / "ledger.json").read_text(encoding="utf-8"))
        flows_orig = [x["flow"] for x in lj["events"]]
        for x in lj["events"]:
            x.pop("flow")
        lj.pop("chains")
        _write_ledger(D9 / "ledger.json", lj)
        logs9 = []
        update(g_now, series, S1, None, today, D9, log=logs9.append)
        lj2 = json.loads((D9 / "ledger.json").read_text(encoding="utf-8"))
        lb = (D9 / "ledger.json").read_bytes()
        update(g_now, series, S1, None, today, D9, log=quiet)
        check("(m) 簡表：update() 對沒有 flow 的舊帳本補一次（事件流程與傳導鏈現況寫回 ledger.json，日誌記「補流程」），再跑一次帳本位元組不變；簡表隨之有流程",
              [x["flow"] for x in lj2["events"]] == flows_orig and lj2["chains"] == {b["id"]: chains_overview(S1) for b in lj2["batches"]}
              and any("補流程" in x for x in logs9) and (D9 / "ledger.json").read_bytes() == lb
              and all(cv(sh9, r, "流程") for sh9 in [_xl_read((D9 / SIMPLE_FILE).read_bytes())[0]["事件推演"]] for r in sh9["rows"][1:]))
        # 每一種類別的符號與顏色：用一份涵蓋所有類別的合成帳本，寫成 xlsx 再讀回來，查儲存格的字型（粗體、字色）。完整欄位版
        ev_row = lambda **k: dict(dict(id="V", batch="SC-2026-09", group=G_MORE, plain="事件", label="門檻原文", H=6, created="2026-10-12", due="2027-03", prob=50.0, base=40.0,  # noqa: E731
                                       gap=10.0, after="前導", chain="鏈", n_episodes=5, n_months=9, wait=2.0, status=PENDING, happened=None, hit_month=None, flow=None), **k)
        as_row = lambda i, **k: dict(dict(id=f"A{i}", batch="SC-2026-09", sid=f"s{i}", name=f"資產{i}", h=3, created="2026-10-12", due="2026-12", comp=UP, pred=2.0, lo=-1.0, hi=5.0,  # noqa: E731
                                          f_macro=1.0, j_macro=UP, f_analog=-1.0, j_analog=DOWN, f_level=0.3, j_level=FLAT, chain_event=None, chain_prob=None, chain_base=None,
                                          j_chain=NONE, v_up=1, v_flat=1, v_down=1, status=PENDING, actual=None, actual_cls=None), **k)
        chains5 = [dict(id=c_, name=n_, flow=f"{n_}的節點甲 ✓ → {n_}的節點乙 ◎ → {n_}的節點丙 ○") for c_, n_ in
                   (("carry", "日圓套利平倉"), ("inflation", "通膨"), ("fertilizer", "肥料到糧價"), ("cycle", "景氣擴張"), ("china", "中國轉弱"))]
        led_v = dict(batches=[dict(id="SC-2026-09", asof="2026-09")], chains={"SC-2026-09": chains5}, events=[
            ev_row(plain="甲", group=G_MORE, gap=9.0), ev_row(plain="乙", group=G_LESS, gap=-8.0, H=12, n_episodes=None, wait=3.5), ev_row(plain="丙", group=G_NEAR, gap=0.0),
            ev_row(plain="丁", group=G_NONE, prob=None, base=None, gap=None, wait=None, n_episodes=None), ev_row(plain="戊", group=G_NEAR, gap=2.5)],
            assets=[as_row(1, comp=UP, pred=2.74, chain_event="美股下跌", chain_prob=30.0, chain_base=38.0, j_chain=FLAT),
                    as_row(2, comp=DOWN, pred=-1.5, f_macro=None, j_macro=NONE, f_level=None, j_level=NONE, chain_event="科技股下跌", chain_prob=45.0, chain_base=49.0, j_chain=NONE),
                    as_row(3, comp=FLAT, pred=0.0, f_macro=-0.2, j_macro=FLAT, f_analog=None, j_analog=NONE, chain_event="黃金上漲", chain_prob=77.0, chain_base=75.0, j_chain=UP),
                    as_row(4, comp=UP, pred=None, lo=None, hi=None, chain_event="美元走強", chain_prob=62.5, chain_base=50.0, j_chain=DOWN, status=DONE, actual=-3.14, actual_cls=DOWN)])
        sh_v, _f, _t = _xl_read(simple_xlsx(led_v, slim=False))
        VE, VA = sh_v["事件推演"]["rows"], sh_v["資產推演"]["rows"]
        BOLD_RED, BOLD_GRN, GRAY_F, RED_F, GRN_F = (True, RED), (True, GRN), (False, GRY_T), (False, RED), (False, GRN)
        F = lambda row, i: font_of[sty(row, i)]   # noqa: E731
        check("(m) 簡表：事件的推演格——「↑ 比平常更可能」紅字粗體、「↓ 比平常更不可能」綠字粗體、「＝ 差不多」灰字、無資料灰字；差距帶正負號（+9／−8／+2.5／0），正紅負綠、零灰，缺值空白",
              [val(r, 1) for r in VE[1:]] == ["↑ 比平常更可能", "↓ 比平常更不可能", "＝ 差不多", "＝ 差不多", "無資料"]
              and [F(r, 1) for r in VE[1:]] == [BOLD_RED, BOLD_GRN, GRAY_F, GRAY_F, GRAY_F]
              and [val(r, 4) for r in VE[1:]] == ["+9", "−8", "0", "+2.5", None] and [F(r, 4) for r in VE[1:5]] == [BOLD_RED, BOLD_GRN, GRAY_F, BOLD_RED]
              and val(VE[2], 11) is None and val(VE[2], 12) == 3.5 and val(VE[5], 2) is None and val(VE[5], 3) is None,
              str([(val(r, 1), val(r, 4)) for r in VE[1:]]))
        check("(m) 簡表：資產的判斷格——「▲ 漲」紅字粗體、「▼ 跌」綠字粗體、「— 持平」灰字；預測報酬為數字：正紅、負綠、零不上色、缺值空白",
              [val(r, 4) for r in VA[1:]] == ["▲ 漲", "▼ 跌", "— 持平", "▲ 漲"] and [F(r, 4) for r in VA[1:]] == [BOLD_RED, BOLD_GRN, GRAY_F, BOLD_RED]
              and [val(r, 5) for r in VA[1:]] == [2.74, -1.5, 0.0, None] and [F(r, 5) for r in VA[1:4]] == [RED_F, GRN_F, (False, None)]
              and [val(r, 6) for r in VA[1:]] == ["−1.00%～+5.00%", "−1.00%～+5.00%", "−1.00%～+5.00%", None])
        check("(m) 簡表：資產的各面格——總經／類比／位階「▲ +1.00%」紅粗、「▼ −1.00%」綠粗、「— +0.30%」灰，無訊號灰字「無訊號」；符號與顏色照該面的判斷，不照數字正負",
              [val(r, 7) for r in VA[1:]] == ["▲ +1.00%", "無訊號", "— −0.20%", "▲ +1.00%"] and [F(r, 7) for r in VA[1:]] == [BOLD_RED, GRAY_F, GRAY_F, BOLD_RED]
              and [val(r, 9) for r in VA[1:]] == ["▼ −1.00%", "▼ −1.00%", "無訊號", "▼ −1.00%"] and [F(r, 9) for r in VA[1:]] == [BOLD_GRN, BOLD_GRN, GRAY_F, BOLD_GRN]
              and [val(r, 10) for r in VA[1:]] == ["— +0.30%", "無訊號", "— +0.30%", "— +0.30%"] and [F(r, 10) for r in VA[1:]] == [GRAY_F] * 4
              and [val(r, 12) for r in VA[1:]] == ["1／1／1"] * 4 and [val(r, 11) for r in VA[1:]] == [None] * 4, str([val(r, 7) for r in VA[1:]]))
        check("(m) 簡表：產業鏈面格——「— 美股下跌 30%（平常 38%）」符號照產業鏈判斷（持平灰、漲紅粗、跌綠粗）；有事件但無訊號＝灰字「無訊號（科技股下跌 45%／平常 49%）」；沒有事件＝灰字「無訊號」",
              [val(r, 8) for r in VA[1:]] == ["— 美股下跌 30%（平常 38%）", "無訊號（科技股下跌 45%／平常 49%）", "▲ 黃金上漲 77%（平常 75%）", "▼ 美元走強 62.5%（平常 50%）"]
              and [F(r, 8) for r in VA[1:]] == [GRAY_F, GRAY_F, BOLD_RED, BOLD_GRN]
              and _chain_cell(as_row(9)) == ("無訊號", "flat") and _chain_cell(as_row(9, chain_event="X", chain_prob=None, chain_base=1.0, j_chain=UP)) == ("無訊號", "flat"))
        check("(m) 簡表：已結算的資產列系統欄有實際報酬與實際分類（灰底），其他空白；樣式表裡 up 紅粗、down 綠粗、flat 灰、up_num2 紅、down_num2 綠",
              val(VA[4], 18) == -3.14 and val(VA[4], 19) == DOWN and all(val(r, 18) is None and val(r, 19) is None for r in VA[1:4])
              and font_of[X.STYLE["up"]] == BOLD_RED and font_of[X.STYLE["down"]] == BOLD_GRN and font_of[X.STYLE["flat"]] == GRAY_F
              and font_of[X.STYLE["up_num2"]] == RED_F and font_of[X.STYLE["down_num2"]] == GRN_F and font_of[X.STYLE["top_num2"]] == (False, None))
        sym_font = {"▲": BOLD_RED, "↑": BOLD_RED, "▼": BOLD_GRN, "↓": BOLD_GRN, "—": GRAY_F, "＝": GRAY_F, "無": GRAY_F}
        sym_ok = all(F(r, i) == sym_font[str(val(r, i))[0]] for rows_, cols_ in ((F_EV["rows"][1:], (1,)), (VE[1:], (1,)), (F_AS["rows"][1:], (4, 7, 8, 9, 10)), (VA[1:], (4, 7, 8, 9, 10)))
                     for r in rows_ for i in cols_ if val(r, i) is not None)
        check("(m) 簡表：每一格的符號都對應到相同的字型（▲↑ 紅粗、▼↓ 綠粗、—＝無訊號 灰），整份帳本（含涵蓋所有類別的合成帳本）逐格檢查", sym_ok)
        # 格式：底色（含整欄預設樣式）、凍結、篩選、欄寬、列高、換行
        fl = lambda sh, i: {fill_at(sh, r, i) for r in sh["rows"][1:]}   # noqa: E731
        man_ev = [ci(S_EV, t) for t in ev_head if t.startswith("【人工填】")]
        sys_ev = [ci(S_EV, t) for t in ev_head if t.startswith("系統結果：")]
        man_as = [ci(S_AS, t) for t in as_head if t.startswith("【人工填】")]
        sys_as = [ci(S_AS, t) for t in as_head if t.startswith("系統結果：")]
        pre_ev, pre_as = [i for i in range(len(ev_head)) if i not in man_ev + sys_ev], [i for i in range(len(as_head)) if i not in man_as + sys_as]
        check("(m) 簡表：標題列粗體、淺藍底（人工欄標題淺黃底）；人工欄整欄淺黃底（4 欄）、系統結果欄整欄淺灰底（事件 2 欄、資產 2 欄）、預測欄沒有底色；空白的人工欄與系統欄用整欄預設樣式（不寫空白格）",
              all(font_of[sty(S_EV["rows"][0], i)][0] and fill_of[sty(S_EV["rows"][0], i)] == (YEL if i in man_ev else BLUE) for i in range(len(ev_head)))
              and all(font_of[sty(S_AS["rows"][0], i)][0] and fill_of[sty(S_AS["rows"][0], i)] == (YEL if i in man_as else BLUE) for i in range(len(as_head)))
              and len(man_ev) == len(man_as) == 4 and len(sys_ev) == len(sys_as) == 2
              and all(fl(S_EV, i) == {YEL} for i in man_ev) and all(fl(S_AS, i) == {YEL} for i in man_as)
              and all(fl(S_EV, i) == {GRY} for i in sys_ev) and all(fl(S_AS, i) == {GRY} for i in sys_as)
              and all(fl(S_EV, i) == {None} for i in pre_ev) and all(fl(S_AS, i) == {None} for i in pre_as)
              and all(val(r, i) is None for r in S_EV["rows"][1:] for i in man_ev) and all(val(r, i) is None for r in S_AS["rows"][1:] for i in man_as)
              and all(i in S_EV["colstyle"] for i in man_ev + sys_ev) and all(i in S_AS["colstyle"] for i in man_as + sys_as)
              and all(i not in r for r in S_EV["rows"][1:] for i in man_ev) and all(i not in r for r in S_AS["rows"][1:] for i in man_as))
        check("(m) 簡表：凍結第 1 列與第 1 欄、自動篩選；標題列列高 48、標題與長文字欄自動換行、全部靠上對齊；欄寬：事件／資產 18、各面 22、門檻 30、流程 60、人工欄 14～26；沒有條件式格式",
              S_EV["pane"] == (1, 1) and S_AS["pane"] == (1, 1) and S_EV["filt"] and S_AS["filt"] and S_FL["pane"] is None and S_RD["pane"] is None
              and S_EV["heights"] == {1: 48.0} and S_AS["heights"] == {1: 48.0}
              and F_EV["widths"][ci(F_EV, "事件")] == 18 and F_AS["widths"][ci(F_AS, "資產")] == 18 and [F_AS["widths"][ci(F_AS, t)] for t in ("總經面", "產業鏈面", "歷史類比面", "位階面")] == [22] * 4
              and F_EV["widths"][ci(F_EV, "門檻（原文）")] == 30 and S_EV["widths"][ci(S_EV, "流程")] == 60 and S_AS["widths"][ci(S_AS, "流程")] == 60
              and all(14 <= S_EV["widths"][i] <= 26 for i in man_ev) and all(14 <= S_AS["widths"][i] <= 26 for i in man_as)
              and all(S_EV["wrap"][c[1]] for c in S_EV["rows"][0].values()) and all(S_AS["wrap"][c[1]] for c in S_AS["rows"][0].values())
              and all(S_EV["wrap"][r[ci(S_EV, "流程")][1]] for r in S_EV["rows"][1:]) and all(S_AS["wrap"][r[ci(S_AS, "流程")][1]] for r in S_AS["rows"][1:])
              and all(S_AS["wrap"][r[ci(S_AS, t)][1]] for r in S_AS["rows"][1:] for t in ("資產", "判斷")) and all(S_EV["wrap"][r[ci(S_EV, t)][1]] for r in S_EV["rows"][1:] for t in ("事件", "推演", "門檻（原文）"))
              and all(S_EV["top"][c[1]] for r in S_EV["rows"] for c in r.values()) and all(S_AS["top"][c[1]] for r in S_AS["rows"] for c in r.values())
              and all(S_EV["top"][i] for i in S_EV["colstyle"].values()) and all(S_AS["top"][i] for i in S_AS["colstyle"].values())
              and not any(sh_["cf"] for sh_ in sheets.values()))
        check("(m) 簡表：數字欄是數字（事件的機率%、平常%、期限、歷史段數、中位等待；資產的期間、預測報酬%、實際報酬%），% 欄兩位小數；差距、判斷與各面格是文字",
              all(isinstance(cv(S_EV, r, "機率%"), float) and isinstance(cv(S_EV, r, "平常%"), float) and isinstance(cv(S_EV, r, "期限（月）"), float) and round(cv(S_EV, r, "機率%"), 2) == cv(S_EV, r, "機率%")
                  for r in S_EV["rows"][1:])
              and all(isinstance(cv(S_AS, r, "期間（月）"), float) and isinstance(cv(S_AS, r, "預測報酬%"), float) and round(cv(S_AS, r, "預測報酬%"), 2) == cv(S_AS, r, "預測報酬%") for r in S_AS["rows"][1:])
              and all(isinstance(cv(S_EV, r, "差距（點）"), str) and isinstance(cv(S_EV, r, "推演"), str) for r in S_EV["rows"][1:])
              and all(isinstance(cv(S_AS, r, "判斷"), str) and isinstance(cv(S_AS, r, "流程"), str) for r in S_AS["rows"][1:]))
        # 排序：批次 → 分組 → 事件 → 期限；批次 → 期間 → 資產
        sid_rank = {}
        for x in led4["assets"]:
            sid_rank.setdefault(x["sid"], len(sid_rank))
        gord = {"比平常更可能": 0, "比平常更不可能": 1, "差距不到 5 點": 2, "無資料": 3}
        exp_ev = sorted(ev_by, key=lambda k: (ev_by[k]["batch"], gord[ev_by[k]["group"]], k[0], k[1], ev_by[k]["id"]))
        exp_as = sorted(as_by, key=lambda k: (as_by[k]["batch"], k[1], sid_rank[as_by[k]["sid"]], as_by[k]["id"]))
        check("(m) 簡表：事件依 批次→分組（更可能→更不可能→差距不到 5 點）→事件→期限；資產依 批次→期間→資產（帳本裡的資產順序）排序；第一批的列都在第二批前面（新批只會接在後面）",
              [ev_key(S_EV, r) for r in S_EV["rows"][1:]] == exp_ev and [as_key(S_AS, r) for r in S_AS["rows"][1:]] == exp_as
              and [as_by[as_key(S_AS, r)]["batch"] for r in S_AS["rows"][1:]] == sorted(as_by[as_key(S_AS, r)]["batch"] for r in S_AS["rows"][1:])
              and len({as_by[as_key(S_AS, r)]["batch"] for r in S_AS["rows"][1:]}) == 2)
        mix = dict(batches=[], assets=[], events=[dict(id=f"X-{i}", batch=b, group=g_, plain=p_, H=H_, label=p_, created=("2026-11-10" if b == "SC-2026-10" else "2026-10-12"),
                                                  prob=50.0, base=40.0, gap=10.0)
                                                  for i, (b, g_, p_, H_) in enumerate([("SC-2026-10", G_MORE, "甲", 6), ("SC-2026-09", G_NONE, "乙", 6), ("SC-2026-09", G_NEAR, "乙", 12),
                                                                                      ("SC-2026-09", G_LESS, "丙", 6), ("SC-2026-09", G_MORE, "丙", 12), ("SC-2026-09", G_MORE, "丙", 6),
                                                                                      ("SC-2026-09", G_MORE, "甲", 6)])])
        mh = _simple_event_rows(mix, slim=False)[0]
        mi = {c[0]: i for i, c in enumerate(mh)}
        order = [(r[mi["事件"]][0], r[mi["期限（月）"]][0], r[mi["建立日期"]][0]) for r in _simple_event_rows(mix, slim=False)[1:]]
        check("(m) 簡表：排序鍵（混合批次與分組的合成帳本）：批次 → 分組（更可能、更不可能、差距不到 5 點、無資料）→ 事件 → 期限（6 在 12 前）",
              order == [("丙", 6, "2026-10-12"), ("丙", 12, "2026-10-12"), ("甲", 6, "2026-10-12"), ("丙", 6, "2026-10-12"), ("乙", 12, "2026-10-12"), ("乙", 6, "2026-10-12"),
                        ("甲", 6, "2026-11-10")], str(order))
        # 流程圖分頁（在說明前面）：系統決策流程、五條傳導鏈現況、事件怎麼對答案；六個資產診斷代碼與事件診斷代碼、五條鏈名
        sh_v2, _f2, _t2 = _xl_read(simple_xlsx(led_v))
        FLV = [val(r, 0) for r in sh_v2["流程圖"]["rows"]]
        flv_txt = "\n".join(FLV)
        check("(m) 簡表：「流程圖」分頁在「說明」前面，純文字、每步一列、用 ↓ 與 → 畫；含六個資產診斷代碼、事件診斷代碼、五條傳導鏈名（鏈名後面是節點 ✓ → ◎ → ○ 的流程）、✓◎○ 的意思；短定義的代碼和 ASSET_CODES／EVENT_CODES 一致",
              list(sheets).index("流程圖") == list(sheets).index("說明") - 1 and all(c_ in flv_txt for c_ in ASSET_CODES) and all(c_ in flv_txt for c_ in EVENT_CODES)
              and set(ASSET_CODES_SHORT) == set(ASSET_CODES) and set(EVENT_CODES_SHORT) == set(EVENT_CODES)
              and all(any(t.startswith(f"{c_['name']}｜") and c_["flow"] in t for t in FLV) for c_ in chains5)
              and flv_txt.count("↓") >= 5 and flv_txt.count("→") >= 8 and "一、" in flv_txt and "二、" in flv_txt and "三、" in flv_txt
              and all(k in flv_txt for k in ("總經面", "產業鏈面", "歷史類比面", "位階面", "投票", "實際分類", "Brier", "✓＝已成立", "◎", "○＝還沒到"))
              and not re.search("課堂|老師|學員", flv_txt) and all(S_FL["wrap"][r[0][1]] or True for r in S_FL["rows"]))
        flow_txt_real = [val(r, 0) for r in S_FL["rows"]]
        check("(m) 簡表：流程圖的傳導鏈現況＝帳本 chains 裡這一批的現況（每批檔用該批的）；沒有現況時寫「這一批沒有記錄傳導鏈現況」；全部批次的檔用最後一批",
              any(t.startswith("日圓套利平倉｜") and "✓" in t and "◎" in t for t in flow_txt_real) and f"二、傳導鏈現況（{bids[-1]}）" in flow_txt_real
              and any("這一批沒有記錄傳導鏈現況" in (val(r, 0) or "") for r in _xl_read(simple_xlsx(dict(led4, chains={})))[0]["流程圖"]["rows"])
              and f"二、傳導鏈現況（{bids[0]}）" in [val(r, 0) for r in _xl_read(simple_xlsx(led4, bids[0]))[0]["流程圖"]["rows"]])
        # 說明分頁
        rd = [val(r, 0) for r in S_RD["rows"]]
        all_txt = " ".join(str(val(r, i)) for sh_ in sheets.values() for r in sh_["rows"] for i in r)
        sheet_xml = {n: __import__("zipfile").ZipFile(io.BytesIO(sx)).read(f"xl/worksheets/sheet{i}.xml") for i, n in enumerate(SIMPLE_TABS, start=1)}
        check("(m) 簡表：說明分頁 標題＋圖例一行＋其餘不超過 5 行（共 2～6 行），每行自動換行；圖例有 ▲▼—、紅綠灰、黃底灰底、Google 副本要重新上傳；全檔沒有公式、沒有條件式格式、沒有「課堂」「老師」「學員」",
              rd[0] == "沙盤推演簡表：說明" and 2 <= len(rd) - 1 <= 6 and all(isinstance(t, str) and t.strip() for t in rd) and all(S_RD["wrap"][r[0][1]] for r in S_RD["rows"][1:])
              and all(k in rd[1] for k in ("圖例", "▲", "▼", "—", "紅", "綠", "灰", "黃底", "灰底", "Google", "重新上傳")) and "0.43" in " ".join(rd) and "流程" in " ".join(rd)
              and not re.search("課堂|老師|學員", all_txt) and all(b"<f>" not in x and b"conditionalFormatting" not in x for x in sheet_xml.values()))
        # CSV：事件區（標題列＋事件）→ 資產區（標題列＋資產），第一欄是類型，每列同寬，內容與分頁相同
        flat = list(csv.reader(io.StringIO(simple_csv_text(led4))))
        n_ev, n_as = len(led4["events"]), len(led4["assets"])
        ev_rows, as_rows = flat[1:1 + n_ev], flat[2 + n_ev:]
        wid = 1 + max(len(ev_head), len(as_head))
        check(f"(m) 簡表 CSV：第一欄是類型；事件區（標題列＋事件）在前、資產區（標題列＋資產）在後，列數＝2＋事件＋資產、每列同寬；標題與兩個分頁相同",
              flat[0] == ["類型"] + ev_head + [""] * (wid - 1 - len(ev_head)) and flat[1 + n_ev] == ["類型"] + as_head + [""] * (wid - 1 - len(as_head))
              and len(flat) == 2 + n_ev + n_as and all(len(x) == wid for x in flat)
              and [x[0] for x in ev_rows] == ["事件"] * n_ev and [x[0] for x in as_rows] == ["資產"] * n_as)

        def csv_eq(rows, sh, heads, kinds):
            ok_ = True
            for x, r in zip(rows, sh["rows"][1:]):
                exp_ = []
                for i, t in enumerate(heads):
                    v_ = val(r, i)
                    exp_.append("" if v_ is None else f"{v_:.2f}" if kinds.get(t) == 2 else str(int(v_)) if kinds.get(t) == 0 else tx(v_) if isinstance(v_, float) else v_)
                ok_ &= x[1:1 + len(heads)] == exp_
            return ok_
        ev_kind = {"機率%": 2, "平常%": 2, "期限（月）": 0, "歷史段數": 0}
        as_kind = {"期間（月）": 0, "預測報酬%": 2, "系統結果：實際報酬%": 2}
        check("(m) 簡表 CSV：每列內容＝分頁（符號照寫、數字兩位小數、流程欄照寫、人工欄空白、已結算列的系統欄有值）；寫出的檔＝simple_csv_text",
              csv_eq(ev_rows, S_EV, ev_head, ev_kind) and csv_eq(as_rows, S_AS, as_head, as_kind)
              and any(x[1 + ci(S_EV, ev_s[0])] in ("是", "否") for x in ev_rows) and any(x[1 + ci(S_AS, as_s[1])] in (UP, FLAT, DOWN) for x in as_rows)
              and any("▲" in "".join(x) or "▼" in "".join(x) for x in as_rows) and all(x[1 + ci(S_EV, "流程")] for x in ev_rows) and all(x[1 + ci(S_AS, "流程")] for x in as_rows)
              and all(x[1 + i] == "" for x in ev_rows for i in man_ev) and all(x[1 + i] == "" for x in as_rows for i in man_as)
              and (D6 / SIMPLE_CSV).read_text(encoding="utf-8") == simple_csv_text(led4))
        flat_v = list(csv.reader(io.StringIO(simple_csv_text(led_v, slim=False))))
        check("(m) 簡表 CSV：涵蓋所有類別的合成帳本——推演與判斷的符號、差距帶號、各面格與產業鏈格文字照寫（顏色靠符號辨識）",
              [x[2] for x in flat_v[1:6]] == ["↑ 比平常更可能", "↓ 比平常更不可能", "＝ 差不多", "＝ 差不多", "無資料"] and [x[5] for x in flat_v[1:6]] == ["+9", "−8", "0", "+2.5", ""]
              and [x[5] for x in flat_v[7:]] == ["▲ 漲", "▼ 跌", "— 持平", "▲ 漲"] and [x[9] for x in flat_v[7:]] == ["— 美股下跌 30%（平常 38%）", "無訊號（科技股下跌 45%／平常 49%）",
                                                                                                                  "▲ 黃金上漲 77%（平常 75%）", "▼ 美元走強 62.5%（平常 50%）"]
              and [x[8] for x in flat_v[7:]] == ["▲ +1.00%", "無訊號", "— −0.20%", "▲ +1.00%"])
        # 每批一份：只放該批的列、三個分頁格式和全部批次版一樣、體積、不重寫、清舊檔、命名
        bx = {b: _xl_read(simple_xlsx(led4, b))[0] for b in bids}
        same_fmt = all([bx[b][n]["rows"][0] == sheets[n]["rows"][0] for n in ("事件推演", "資產推演")] == [True, True] and list(bx[b]) == list(sheets)
                       and all(bx[b][n]["widths"] == sheets[n]["widths"] and bx[b][n]["pane"] == sheets[n]["pane"] and bx[b][n]["filt"] == sheets[n]["filt"]
                               and bx[b][n]["heights"] == sheets[n]["heights"] and bx[b][n]["colstyle"] == sheets[n]["colstyle"] for n in sheets) for b in bids)
        rows_b = {b: ([r for r in bx[b]["事件推演"]["rows"][1:]], [r for r in bx[b]["資產推演"]["rows"][1:]]) for b in bids}
        check("(m) 每批檔：列數＝該批的列數（兩批加起來＝全部批次）、列內容都屬於該批（建立日期）、已結算的系統結果也在；三個以上分頁的標題、欄寬、凍結、篩選、列高、整欄樣式和全部批次版完全相同；說明分頁相同",
              all(len(rows_b[b][0]) == sum(1 for x in led4["events"] if x["batch"] == b) and len(rows_b[b][1]) == sum(1 for x in led4["assets"] if x["batch"] == b) for b in bids)
              and sum(len(rows_b[b][0]) for b in bids) == n_ev and sum(len(rows_b[b][1]) for b in bids) == n_as and same_fmt
              and all({cv(bx[b]["事件推演"], r, "建立日期") for r in rows_b[b][0]} == {next(x["created"] for x in led4["batches"] if x["id"] == b)} for b in bids)
              and sum(1 for b in bids for r in rows_b[b][1] if cv(bx[b]["資產推演"], r, "系統結果：實際分類") is not None) == len(as_done)
              and [val(r, 0) for r in bx[bids[0]]["說明"]["rows"]] == rd, f"{[(len(rows_b[b][0]), len(rows_b[b][1])) for b in bids]}")
        check("(m) 每批檔：xlsx 位元組 ≤ 17,000（合成帳本）；檔名 scenario_simple_<批次>.xlsx／.csv 放在帳本旁邊；每批 CSV 只有該批的列、第一欄是類型",
              all(len(simple_xlsx(led4, b)) <= SIMPLE_MAX_BYTES for b in bids) and simple_batch_file(bids[0]) == f"scenario_simple_{bids[0]}.xlsx"
              and simple_batch_file(bids[0], "csv") == f"scenario_simple_{bids[0]}.csv" and all(SIMPLE_BATCH_RE.match(simple_batch_file(b, e)) for b in bids for e in ("xlsx", "csv"))
              and not SIMPLE_BATCH_RE.match(SIMPLE_FILE) and not SIMPLE_BATCH_RE.match(SIMPLE_CSV)
              and all(len(list(csv.reader(io.StringIO(simple_csv_text(led4, b))))) == 2 + len(rows_b[b][0]) + len(rows_b[b][1]) for b in bids)
              and all([x[0] for x in csv.reader(io.StringIO(simple_csv_text(led4, b)))][1:1 + len(rows_b[b][0])] == ["事件"] * len(rows_b[b][0]) for b in bids))
        # 清舊檔：帳本裡已沒有的批次的檔會清掉，只清自己的命名樣式
        (D6 / "scenario_simple_SC-2099-01.xlsx").write_bytes(b"stale")
        (D6 / "scenario_simple_SC-2099-01.csv").write_text("stale", encoding="utf-8")
        (D6 / "scenario_simple_notes.txt").write_text("別人的檔", encoding="utf-8")
        (D6 / "scenario_simple_SC-2099-01.xlsx.bak").write_bytes(b"x")
        write_simple(D6, led4, log=quiet)
        left = sorted(p_.name for p_ in D6.iterdir())
        check("(m) 每批檔：帳本裡已沒有的批次的舊檔（xlsx 與 csv）被清掉，只清 scenario_simple_SC-YYYY-MM.(xlsx|csv) 這個樣式（別的檔與 .bak 不動）；現有批次的檔還在",
              "scenario_simple_SC-2099-01.xlsx" not in left and "scenario_simple_SC-2099-01.csv" not in left and "scenario_simple_notes.txt" in left
              and "scenario_simple_SC-2099-01.xlsx.bak" in left and sorted(names6) == [n for n in left if n in names6] and all(n in left for n in names6))
        # 體積注意：只對每批檔檢查；全部批次的檔不檢查
        big = dict(batches=[dict(id="SC-2026-09", asof="2026-09")], events=[], chains={}, assets=[as_row(i, name=f"資產項目編號{i}" * 3, chain_event="很長很長的事件名稱" * 4, chain_prob=30.0 + i % 7,
                                                                                                         chain_base=40.0 + i % 11, j_chain=FLAT, f_macro=i / 7, f_analog=-i / 9,
                                                                                                         f_level=i / 13, pred=i / 5, lo=-i / 3, hi=i / 2) for i in range(1500)])
        logs_big, logs_small = [], []
        D8 = tmp / "d8"
        D8.mkdir()
        write_simple(D8, big, log=logs_big.append)
        write_simple(D8, led4, log=logs_small.append)
        check("(m) 體積上限：每批的 xlsx 超過 17,000 bytes 時 write_simple 記一行「注意」（照樣寫檔）；全部批次的檔不檢查；一般大小不記",
              len(simple_xlsx(big)) > SIMPLE_MAX_BYTES and len(simple_xlsx(big, "SC-2026-09")) > SIMPLE_MAX_BYTES and SIMPLE_MAX_BYTES == 17000
              and sum("注意" in x and "17,000" in x for x in logs_big) == 1 and any("scenario_simple_SC-2026-09.xlsx" in x for x in logs_big)
              and not any("scenario_simple.xlsx" in x for x in logs_big) and not logs_small, f"{len(simple_xlsx(big))} {logs_big}")
        # 第三方套件
        banned = "open" + "pyxl"
        src_files = [pathlib.Path(__file__), pathlib.Path(__file__).with_name("xlsx.py")]
        from . import build as BD
        check("(m) 每批檔的命名樣式：build.py（公開版複製與清舊檔）和 scenario_ledger.py 用同一個樣式", BD.SCENARIO_BATCH_RE.pattern == SIMPLE_BATCH_RE.pattern
              and BD.SCENARIO_SIMPLE == (SIMPLE_FILE, SIMPLE_CSV))
        check("(m) 簡表：產品程式碼（scenario_ledger.py、xlsx.py）不用第三方試算表套件，行程裡也沒載入過",
              not any(re.search(rf"^\s*(import|from)\s+{banned}", f.read_text(encoding="utf-8"), re.M) for f in src_files) and banned not in sys.modules)
        # 失敗隔離
        logs = []
        w_bad = write_simple(tmp / "不存在的資料夾", led4, log=logs.append)
        w_bad2 = write_simple(D6, dict(events=None, assets=[]), log=logs.append)
        D7 = tmp / "d7"
        orig_sx, logs2 = globals()["simple_xlsx"], []

        def boom(_led):
            raise RuntimeError("故意失敗")
        globals()["simple_xlsx"] = boom
        try:
            r7 = update(g_now, series, S1, None, today, D7, log=logs2.append)
        finally:
            globals()["simple_xlsx"] = orig_sx
        check("(m) 簡表：產生失敗只記警告、回 False，不丟例外；update() 照樣寫完帳本與五份 CSV、回傳結果（不影響其他產出）",
              w_bad is False and w_bad2 is False and sum("警告" in x for x in logs) == 2 and (D6 / SIMPLE_FILE).read_bytes() == sx
              and not (D7 / SIMPLE_FILE).exists() and (D7 / "ledger.json").exists() and all((D7 / n).exists() for n in CSV_FILES)
              and r7["new_batch"] and any("簡表" in x and "警告" in x for x in logs2), str(logs2))
        update(g_now, series, S1, None, today, D7, log=quiet)
        check("(m) 簡表：update() 每次都產生簡表（失敗後的下一次補上），位置在帳本旁邊（data/scenario/scenario_simple.xlsx），內容＝simple_xlsx(帳本)；帳本與 CSV 的寫入順序不變",
              (D7 / SIMPLE_FILE).read_bytes() == simple_xlsx(json.loads((D7 / "ledger.json").read_text(encoding="utf-8")))
              and (D / SIMPLE_FILE).read_bytes() == sx and SDIR.name == "scenario")

        # (n) 設定版本（2026-10-17）：每列記建立時的版本；到期對答案用那一版的規則與觸發定義；統計分版本；舊列的版本不能改
        cur = ST.cur()
        Dn = tmp / "dn"
        update(_G(months, {k: v.copy() for k, v in arr.items()}, E), series, _synth_scen(months[E]), None, today, Dn, log=quiet)
        ln = json.loads((Dn / "ledger.json").read_text(encoding="utf-8"))
        check("(n) 新批次：批次與每一列都記目前生效的設定版本（settings_version）、CSV 最後一欄是它",
              ln["batches"][-1]["settings_version"] == cur.version and all(r["settings_version"] == cur.version for r in ln["assets"] + ln["events"])
              and all(x[76] == cur.version and x[-1] == "" for x in list(csv.reader(io.StringIO((Dn / "scenario_assets.csv").read_text(encoding="utf-8"))))[1:]))
        tampered = copy.deepcopy(ln)
        tampered["assets"][0]["settings_version"] = "S-ffffffff"
        try:
            check_append_only(ln, tampered)
            guarded = False
        except RuntimeError as e:
            guarded = "settings_version" in str(e)
        check("(n) 寫入防線：舊列的設定版本被改 → 拒絕寫入", guarded)
        # 一個舊版本：flat_miss_k＝0.1、carry_spx 門檻 −50（3 個月跌 50% 以上，合成資料不會發生）。這些列到期要照它對答案，不是照目前生效的
        norm_v = copy.deepcopy(cur.norm)
        norm_v["rules"]["ledger"]["flat_miss_k"] = 0.1
        for t_ in norm_v["knowledge"]["triggers"]:
            if t_["id"] == "carry_spx":
                t_["thr"] = -50.0
        old_st = ST.Settings(norm_v, "file")
        ST._HIST_CACHE[old_st.version] = old_st
        for name, ver in (("old", old_st.version), ("cur", cur.version), ("lost", "S-00000000")):
            d_ = tmp / f"dn_{name}"
            shutil.copytree(Dn, d_)
            lv = json.loads((d_ / "ledger.json").read_text(encoding="utf-8"))
            for r_ in lv["assets"] + lv["events"]:
                r_["settings_version"] = ver
            lv["batches"][-1]["settings_version"] = ver
            _write_ledger(d_ / "ledger.json", lv)
        logs_n = []
        g_n = _G(months, {k: v.copy() for k, v in arr.items()}, E + 13)
        for name in ("old", "cur", "lost"):
            update(g_n, series, None, None, dt.date(2027, 11, 5), tmp / f"dn_{name}", log=logs_n.append)
        lo_, lc_, ll_ = (json.loads((tmp / f"dn_{n}" / "ledger.json").read_text(encoding="utf-8")) for n in ("old", "cur", "lost"))
        ev_o = [r_ for r_ in lo_["events"] if r_["trigger"] == "carry_spx" and r_["status"] == DONE]
        ev_c = [r_ for r_ in lc_["events"] if r_["trigger"] == "carry_spx" and r_["status"] == DONE]
        m_cur = _mask(g_n, series, tmap["carry_spx"])
        T_ = g_n.pos[ev_c[0]["start"]] if ev_c else 0
        happened_cur = ["是" if m_cur[T_ + 1:T_ + r_["H"] + 1].any() else "否" for r_ in ev_c]
        check("(n) 到期對答案用建立時那一版的觸發定義：舊版本（carry_spx 門檻 −50）的事件列判「沒發生」；目前版本照目前的定義（和直接算 _masks 相同）",
              ev_o and all(r_["happened"] == "否" for r_ in ev_o) and [r_["happened"] for r_ in ev_c] == happened_cur and "是" in happened_cur,
              str(([r_["happened"] for r_ in ev_o], happened_cur)))
        fm_o = [r_ for r_ in lo_["assets"] if r_["status"] == DONE and "FLAT_MISS" in (r_["codes"] or "") and r_["comp"] == FLAT]
        fm_c = [r_ for r_ in lc_["assets"] if r_["status"] == DONE and "FLAT_MISS" in (r_["codes"] or "") and r_["comp"] == FLAT]
        check("(n) 到期診斷用建立時那一版的規則：舊版本 flat_miss_k＝0.1 → FLAT_MISS（預測持平那一種）只在 |實際| < 0.1×持平帶時成立",
              all(abs(r_["actual"]) < 0.1 * r_["band"] for r_ in fm_o) and len(fm_o) <= len(fm_c), str((len(fm_o), len(fm_c))))
        check("(n) history 查不到的版本：記一行注意、改用目前生效的設定對答案（不丟例外）",
              any("S-00000000" in x and "注意" in x for x in logs_n) and [r_["happened"] for r_ in ll_["events"] if r_["trigger"] == "carry_spx" and r_["status"] == DONE] == happened_cur)
        both = dict(ln, assets=lo_["assets"] + lc_["assets"], events=lo_["events"] + lc_["events"])
        srv = stats_rows(both)
        check("(n) 統計：全部一份＋每個版本一份（照帳本出現的順序），最後一欄是版本；各版本的判定數加總＝全部",
              [x[len(BASE_STATS_COLS)] for x in srv[::34]] == [STATS_ALL, old_st.version, cur.version] and len(srv) == 3 * 34
              and all(srv[i][3] == srv[34 + i][3] + srv[68 + i][3] for i in range(21)))
        ST._HIST_CACHE.pop(old_st.version, None)
        P_ = _rp(old_st)
        cs_ = {r_[0]: r_[1:] for r_ in columns_rows()}
        n_ai = len(AI_A_PRED + AI_A_RES + AI_E_PRED)
        n_m2 = len(METHOD2_A_PRED) + len(METHOD2_A_RES)              # 第二期的欄（2026-11-10）放在最後
        n_m3 = len(METHOD3_A_PRED) + len(METHOD3_A_RES)              # 第四期的欄（2026-11-10）放在最最後
        n_m5 = len(METHOD5_A_PRED) + len(METHOD5_A_RES)              # 第五期的欄（2026-11-10）放在最最最後
        n_m = len(METHOD_COL_KEYS) - n_m2 - n_m3 - n_m5 + len(METHOD_STATS_COLS)   # 第一期的欄放在 AI 那幾列之後
        cr_ = columns_rows()[:-n_m - n_m2 - n_m3 - n_m5]
        check("(n) 規則數字依版本填入：舊版本的 FLAT_MISS 定義寫 0.1 個持平帶、目前的寫 2；g_near 跟著 lift_gap；欄位說明：設定版本 3 列在 AI 判讀面 12 列之前、都在最後面",
              "0.1 個持平帶" in asset_codes(old_st)["FLAT_MISS"] and "2 個持平帶" in asset_codes()["FLAT_MISS"] and P_["K"] == "0.43" and P_["M"] == "0.18"
              and g_near() == G_NEAR and [x[1] for x in cr_[-n_ai - 3:-n_ai]] == ["設定版本"] * 3 and n_ai == 12
              and [x[1] for x in cr_[-n_ai:]] == [c[1] for c in ASSET_COLS[77:87]] + [c[1] for c in EVENT_COLS[33:]] and cs_
              and [x[1] for x in columns_rows()[-n_m - n_m2 - n_m3 - n_m5:-n_m2 - n_m3 - n_m5]] == [c[1] for c in ASSET_COLS[87:105]] + METHOD_STATS_COLS
              and [x[1] for x in columns_rows()[-n_m2 - n_m3 - n_m5:-n_m3 - n_m5]] == [c[1] for c in ASSET_COLS[105:122]]
              and [x[1] for x in columns_rows()[-n_m3 - n_m5:-n_m5]] == [c[1] for c in ASSET_COLS[122:136]]
              and [x[1] for x in columns_rows()[-n_m5:]] == [c[1] for c in ASSET_COLS[136:]])

        # (o) AI 判讀面（第五面，2026-10-17）：假的 claude 執行檔（絕不呼叫真的）；設定用暫時的設定物件（開啟／關閉、投票／不投票）
        import hashlib
        base_st = ST.cur()
        fake = AIF.write_fake(tmp / "fake_claude")
        env_keys = (AIF.BIN_ENV, "FAKE_AI_MODE", "FAKE_AI_ANSWER", "FAKE_AI_LOG", "FAKE_AI_SLEEP")
        env_old = {k_: os.environ.get(k_) for k_ in env_keys}
        bin_old, daily_old = AIF.CLAUDE_BIN, AIF.DAILY_DIR

        def ai_st(**kw):
            n_ = copy.deepcopy(base_st.norm)
            n_["ai_face"].update(dict(enabled=True, timeout_sec=10), **kw)
            return ST.Settings(n_, "file")

        def run_ai(name, st_, mode="ok", scen=None, end=E, today_=today):
            ST._ACTIVE = st_
            os.environ["FAKE_AI_MODE"] = mode
            d_ = tmp / f"ai_{name}"
            logs_ = []
            r_ = update(_G(months, {k_: v_.copy() for k_, v_ in arr.items()}, end), series, scen or S_ai, None, today_, d_, log=logs_.append,
                        ai_dir=tmp / f"ai_{name}_rec")
            return d_, json.loads((d_ / "ledger.json").read_text(encoding="utf-8")), logs_, r_
        try:
            AIF.CLAUDE_BIN = str(fake)                       # 就算環境變數沒生效也只會叫到假的
            ans = tmp / "ai_answer.json"
            flog = tmp / "fake_ai.log"
            os.environ.update({AIF.BIN_ENV: str(fake), "FAKE_AI_ANSWER": str(ans), "FAKE_AI_LOG": str(flog), "FAKE_AI_SLEEP": "30"})
            # 新聞：起算月月底前後各有幾天（月底之後的不能進 prompt）
            dd = tmp / "daily"
            dd.mkdir()
            m_end = AIF._month_end(months[E])
            for i_ in range(-40, 6):
                day_ = m_end + dt.timedelta(days=i_)
                news_ = [dict(id=f"n{i_}_{j_}", title=f"新聞{day_.isoformat()}第{j_}則" + ("（月底後）" if i_ > 0 else ""), score=j_ * 3 + (i_ % 3),
                              highlight=(j_ == 2), keywords=["黃金", "日圓"], ts=1000 * (i_ + 100) + j_) for j_ in range(3)]
                (dd / f"{day_.isoformat()}.json").write_text(json.dumps(dict(news=news_), ensure_ascii=False), encoding="utf-8")
            AIF.DAILY_DIR = dd
            # 其他四面的輸入放「不會自然出現」的數字：prompt 裡不能有它們（也不能有它們算出來的各面預估）
            sent = lambda sid, name: dict(sid=sid, name=name, ev=7.777, cal=6.666, knn=5.555, ens=4.444, ens_cal=3.333, base=1.0, lo=-2.0, hi=3.0)   # noqa: E731
            S_ai = _synth_scen(months[E], assets={str(h_): [sent("eq_spx", "S&P 500"), sent("c_gold", "黃金"), sent("fx_usdjpy", "美元/日圓")] for h_ in HORIZONS},
                               active=[dict(id="carry_jpy", label="日圓 3 個月升值 ≥ 2%", current=-2.5, current_at=months[E], run=3, episodes=7, why="測試用")],
                               similar=[dict(m=months[200], jaccard=0.5, shared=["日圓 3 個月升值 ≥ 2%"])],
                               targets=dict(assets={"eq_spx": dict(similar={str(h_): dict(median=9.876, n_episodes=5, n=30) for h_ in HORIZONS},
                                                                   lowbase=dict(pct=12, bucket="最低 20%", hist={"6": dict(buckets=[dict(bucket="最低 20%", median=8.765, n_episodes=4)]),
                                                                                                           "12": dict(buckets=[dict(bucket="最低 20%", median=8.765, n_episodes=4)])}))}))
            S_ai["paths"][0]["nodes"][1].update(prob=41.37, prob_adj=46.83, prob12=61.29, prob12_adj=58.71, base=30.0, base12=50.0)
            answer = dict(assets=[dict(sid="eq_spx", h=3, p_up=62, p_flat=20, p_down=18, reason="日圓走強"),
                                  dict(sid="eq_spx", h=6, p_up=30, p_flat=30, p_down=20, reason="和不是 100"),
                                  dict(sid="eq_spx", h=12, p_up=10, p_flat=20, p_down=70, reason="下跌"),
                                  dict(sid="c_gold", h=3, p_up=50, p_flat=30, p_down=20, reason="黃金"),
                                  dict(sid="c_gold", h=6, p_up=34, p_flat=33, p_down=33, reason="不確定"),
                                  dict(sid="c_gold", h=12, p_up=45, p_flat=30, p_down=25, reason="黃金長線"),
                                  dict(sid="fx_usdjpy", h=3, p_up=20, p_flat=30, p_down=50, reason="日圓"),
                                  dict(sid="fx_usdjpy", h=6, p_up=20, p_flat=30, p_down=50, reason="日圓"),
                                  dict(sid="zz_unknown", h=3, p_up=50, p_flat=25, p_down=25, reason="不認得")],        # fx_usdjpy 12 個月缺
                          events=[dict(trigger="carry_spx", H=6, p=55.5, reason="鏈已走到日圓")])
            ans.write_text(json.dumps(answer, ensure_ascii=False), encoding="utf-8")
            d_off, l_off, _lg, _r = run_ai("off", base_st)
            d_on, l_on, lg_on, r_on = run_ai("on", ai_st(include_in_vote=True))
            d_nv, l_nv, _lg2, _r2_ = run_ai("novote", ai_st(include_in_vote=False))
            by = lambda led_, sid, h_: next(x for x in led_["assets"] if x["sid"] == sid and x["h"] == h_)   # noqa: E731
            a_on, a_off, a_nv = by(l_on, "eq_spx", 3), by(l_off, "eq_spx", 3), by(l_nv, "eq_spx", 3)
            check("(o) 關閉（預設）：新批次的 AI 欄全部空白、AI 狀態「關閉」、批次記 ai＝關閉；四面、投票、綜合機率、原因文字和沒有這一面時相同",
                  all(all(x.get(k_) is None for k_ in AI_A_PRED if k_ != "ai_status") and x["ai_status"] == "關閉" for x in l_off["assets"])
                  and all(x.get("ai_prob") is None and x.get("ai_reason") is None for x in l_off["events"]) and l_off["batches"][-1]["ai"] == dict(status="關閉")
                  and "AI" not in a_off["reason"] and "四面" not in a_off["agree"] and not has_ai(l_off) and len(stats_rows(l_off)) == 34 * 2
                  and not any(x[0].startswith("AI-") for x in rules_rows(base_st)) and any(x[0] == "AI-1" for x in rules_rows(ai_st())))
            rec_on = json.loads((tmp / "ai_on_rec" / f"SC-{months[E]}.json").read_text(encoding="utf-8"))
            c_on = rec_on["calls"][0]
            check("(o) 開啟＋成功：每一格寫入 AI 機率（等比例調整成 100）、判斷（40% 規則）、原因、模型、狀態「成功」；缺的格 → 無訊號並註明；事件列記 AI 機率與原因",
                  (a_on["pu_ai"], a_on["pf_ai"], a_on["pd_ai"]) == (62.0, 20.0, 18.0) and a_on["j_ai"] == UP and a_on["ai_reason"] == "日圓走強"
                  and a_on["ai_model"] == "sonnet" and a_on["ai_status"] == "成功" and a_on["ai_vote"] == "是"
                  and (by(l_on, "eq_spx", 6)["pu_ai"], by(l_on, "eq_spx", 6)["pf_ai"], by(l_on, "eq_spx", 6)["pd_ai"]) == (37.5, 37.5, 25.0)
                  and by(l_on, "eq_spx", 6)["j_ai"] == FLAT and by(l_on, "eq_spx", 12)["j_ai"] == DOWN and by(l_on, "c_gold", 12)["j_ai"] == UP
                  and by(l_on, "fx_usdjpy", 12)["j_ai"] == NONE and by(l_on, "fx_usdjpy", 12)["ai_status"] == "成功（這一格沒有回答）"
                  and next(x for x in l_on["events"] if x["H"] == 6)["ai_prob"] == 55.5 and next(x for x in l_on["events"] if x["H"] == 12)["ai_prob"] is None
                  and l_on["batches"][-1]["ai"]["status"] == "成功" and l_on["batches"][-1]["ai"]["answered"] == 8 and l_on["batches"][-1]["ai"]["missing"] == 1
                  and l_on["batches"][-1]["ai"]["rescaled"] == 1 and c_on["normalized"]["unknown"] == 1, str({k_: a_on.get(k_) for k_ in AI_A_PRED}))
            four = ("f_macro", "j_macro", "f_chain", "j_chain", "f_analog", "j_analog", "f_level", "j_level", "pu_macro", "pu_analog", "pu_level", "pred", "mag", "lo", "hi")
            same4 = all(by(l_on, x["sid"], x["h"])[k_] == x[k_] == by(l_nv, x["sid"], x["h"])[k_] for x in l_off["assets"] for k_ in four)
            js_on = [a_on[f"j_{k_}"] for k_ in ("macro", "chain", "analog", "level", "ai")]
            cnt_on = {c_: sum(1 for j_ in js_on if j_ == c_) for c_ in CLASSES}
            ps_on = [(a_on[f"pu_{k_}"], a_on[f"pf_{k_}"], a_on[f"pd_{k_}"]) for k_ in ("macro", "analog", "level", "ai") if a_on[f"pu_{k_}"] is not None]
            check("(o) 參加投票（include_in_vote＝true）：其他四面一字不變；AI 面一票（票數＝五面手算）、綜合機率納入 AI 的三個機率（面數＋1、等權平均手算）、原因多一段「AI 判讀面」",
                  same4 and (a_on["v_up"], a_on["v_flat"], a_on["v_down"]) == (cnt_on[UP], cnt_on[FLAT], cnt_on[DOWN])
                  and a_on["v_up"] + a_on["v_flat"] + a_on["v_down"] == a_off["v_up"] + a_off["v_flat"] + a_off["v_down"] + 1
                  and a_on["cp_n"] == a_off["cp_n"] + 1 and (a_on["cp_up"], a_on["cp_flat"], a_on["cp_down"]) == tuple(_r2(sum(p_[i_] for p_ in ps_on) / len(ps_on)) for i_ in range(3))
                  and "AI 判讀面 P漲 62%／P跌 18% → 漲" in a_on["reason"] and "不投票" not in a_on["reason"], str((a_on["v_up"], a_on["v_flat"], a_on["v_down"], cnt_on)))
            check("(o) 不參加投票（include_in_vote＝false）：AI 欄照樣寫入、AI面是否參與投票＝否；票數、綜合判斷、綜合機率＝關閉時（四面）；原因註明只記錄、不投票",
                  a_nv["pu_ai"] == 62.0 and a_nv["ai_vote"] == "否" and all(by(l_nv, x["sid"], x["h"])[k_] == x[k_] for x in l_off["assets"]
                                                                              for k_ in ("comp", "v_up", "v_flat", "v_down", "agree", "cp_up", "cp_flat", "cp_down", "cp_n", "cp_j"))
                  and "（只記錄、不投票）" in a_nv["reason"])
            prompt = c_on["prompt"]
            bad_num = ["7.777", "7.78", "6.666", "6.67", "7.67", "5.555", "5.56", "6.56", "4.444", "4.44", "3.333", "3.33", "4.33", "9.876", "9.88", "8.765", "8.77",
                       "41.37", "46.83", "61.29", "58.71", "16.83", "8.71"]
            bad_word = ["總經面", "產業鏈面", "歷史類比面", "位階面", "綜合判斷", "綜合機率", "預測報酬", "模型超額"]
            check("(o) prompt：十個佔位符全部替換（沒有殘留）、有資料月份與每個資產代號；不含其他四面的數字（模型超額、相似時點與位階的中位數、條件機率、各面預估）或判斷字樣",
                  not re.search(r"(?<!\{)\{(" + "|".join(ST.PLACEHOLDERS) + r")\}(?!\})", prompt) and months[E] in prompt
                  and all(f"- {s_}｜" in prompt for s_ in ("eq_spx", "c_gold", "fx_usdjpy")) and not [b_ for b_ in bad_num if b_ in prompt]
                  and not [w_ for w_ in bad_word if w_ in prompt] and "平常 6 個月內 30%" in prompt and "carry_spx｜美股下跌" in prompt,
                  str(([b_ for b_ in bad_num if b_ in prompt], [w_ for w_ in bad_word if w_ in prompt])))
            nw = c_on["context"]["news"]
            cut_ = AIF._month_end(months[E])
            check("(o) 新聞只取起算月月底以前、最近 news_days 天、最多 news_max_items 則（預設 31 天／120 則），重點優先：月底後的新聞一則都沒有",
                  c_on["context"]["news_cut"] == min(today, cut_).isoformat() and len(nw) == min(120, 31 * 3) and "（月底後）" not in prompt
                  and all((cut_ - dt.timedelta(days=30)).isoformat() <= x["date"] <= cut_.isoformat() for x in nw)
                  and sum(1 for x in nw if x["highlight"]) == 31, str((len(nw), c_on["context"]["news_cut"])))
            st_small = ai_st(news_days=10, news_max_items=5, rag_events_k=3)
            picked, cutd, nfile = AIF.news_items(months[E], today, 10, 5, dd)
            check("(o) 新聞參數：news_days＝10、news_max_items＝5 → 只讀 10 個檔、取 5 則，重點新聞（★）全部排在前面被選中",
                  nfile == 10 and len(picked) == 5 and all(x["highlight"] for x in picked) and all(x["date"] >= (cutd - dt.timedelta(days=9)).isoformat() for x in picked))
            # RAG：k 筆、依 Jaccard 由高到低；同分看事件類別；附之後報酬（chains.forward）
            from . import playbook as PB_
            trig_ = PB_._triggers(series)
            ids_ = [t_["id"] for t_ in trig_]
            Xs = SC._masks(g_now, series, trig_, g_now.end)
            now_ = {"carry_jpy"}
            jac_hand = {}
            for t_ in range(24, E - 12):
                lit_ = {ids_[j_] for j_ in range(len(ids_)) if Xs[t_, j_]}
                jac_hand[t_] = len(lit_ & now_) / len(lit_ | now_) if lit_ | now_ else 0.0
            pick_t = sorted(jac_hand, key=lambda t_: (-jac_hand[t_], t_))
            t_hi = next(t_ for t_ in pick_t if jac_hand[t_] == 1.0)
            t_mid = next(t_ for t_ in pick_t if 0 < jac_hand[t_] < 1)
            t_zero = next(t_ for t_ in pick_t if jac_hand[t_] == 0)
            n_ev = copy.deepcopy(st_small.norm)
            n_ev["knowledge"]["events"] = [dict(id="e_zero", date=f"{months[t_zero]}-15", cat="geo", name="無關事件", note=""),
                                           dict(id="e_mid", date=f"{months[t_mid]}-15", cat="geo", name="中等事件", note=""),
                                           dict(id="e_hi_geo", date=f"{months[t_hi]}-10", cat="geo", name="最像事件甲", note=""),
                                           dict(id="e_hi_cat", date=f"{months[t_hi]}-05", cat="crash", name="最像事件乙", note="")]
            for t_ in n_ev["knowledge"]["triggers"]:
                if t_["id"] == "carry_jpy":
                    t_["event_types"] = ["crash"]
            st_ev = ST.Settings(n_ev, "file")
            ST._ACTIVE = st_ev
            rag_, pool_ = AIF.rag_events(g_now, series, dict(active=[dict(id="carry_jpy")]), st_ev, [], 3)
            spx_f = CH.forward(g_now, "eq_spx", 6, "price")
            check("(o) RAG：取 k＝3 筆、依相似度（當月亮燈集合和現在的 Jaccard，手算）由高到低；同分時事件類別對得上現在亮燈訊號的在前；附之後 3／6／12 個月報酬＝chains.forward",
                  [e_["id"] for e_ in rag_] == ["e_hi_cat", "e_hi_geo", "e_mid"] and pool_ == 4
                  and [e_["jaccard"] for e_ in rag_] == [1.0, 1.0, round(jac_hand[t_mid], 4)] and rag_[0]["cat_hit"] == 1 and rag_[1]["cat_hit"] == 0
                  and rag_[0]["after"]["eq_spx"][1] == _r2(spx_f[t_hi]) and rag_[0]["lit"] == ["carry_jpy"]
                  and AIF.rag_events(g_now, series, dict(active=[dict(id="carry_jpy")]), st_ev, [], 0) == ([], 0),
                  str([(e_["id"], e_["jaccard"], e_["cat_hit"]) for e_ in rag_]))
            ST._ACTIVE = ai_st()
            vals_, info_ = AIF.context(g_now, series, S_ai, dict(batch="SC-x", asof=months[E], start=months[E], created=today.isoformat()),
                                       [dict(sid="eq_spx", name="S&P 500", h=3, band=2.0, sigma=4.65, base=1.0)], [], [], ST._ACTIVE, today, dd)
            check("(o) prompt 的歷史事件區：設定的 rag_events_k（預設 6）筆、每筆有日期、名稱、類別、重疊程度、當時亮的訊號、之後 3／6／12 個月報酬",
                  len(info_["rag"]) == 6 and vals_["events"].count("之後 3／6／12 個月的報酬") == 6 and vals_["events"].count("當時亮著的訊號") == 6
                  and all(e_["date"] in vals_["events"] and e_["name"] in vals_["events"] for e_ in info_["rag"]))
            # 同一批不重複呼叫；紀錄只增不改
            n_calls = lambda: sum(1 for x in flog.read_text(encoding="utf-8").splitlines() if '"-p"' in x)   # noqa: E731
            before_n = n_calls()
            rp_ = tmp / "ai_on_rec" / f"SC-{months[E]}.json"
            sha_ = hashlib.sha256(rp_.read_bytes()).hexdigest()
            ST._ACTIVE = ai_st(include_in_vote=True)
            update(_G(months, {k_: v_.copy() for k_, v_ in arr.items()}, E), series, S_ai, None, today, d_on, log=quiet, ai_dir=tmp / "ai_on_rec")
            check("(o) 同一個資料月份重跑：不重複建批、不再呼叫 claude（假執行檔沒有新的 -p 呼叫）、呼叫紀錄 sha256 不變、只有一筆呼叫紀錄",
                  n_calls() == before_n and hashlib.sha256(rp_.read_bytes()).hexdigest() == sha_ and len(json.loads(rp_.read_text(encoding="utf-8"))["calls"]) == 1)
            shutil.copytree(tmp / "ai_on_rec", tmp / "ai_reuse_rec")
            ST._ACTIVE = ai_st(include_in_vote=True)
            lg_re = []
            update(_G(months, {k_: v_.copy() for k_, v_ in arr.items()}, E), series, S_ai, None, today, tmp / "ai_reuse", log=lg_re.append, ai_dir=tmp / "ai_reuse_rec")
            l_re = json.loads((tmp / "ai_reuse" / "ledger.json").read_text(encoding="utf-8"))
            check("(o) 同一批已有成功的呼叫紀錄（例如上次帳本沒寫成）→ 沿用、不再呼叫；AI 欄和第一次相同",
                  n_calls() == before_n and any("沿用" in x for x in lg_re) and [{k_: x.get(k_) for k_ in AI_A_PRED} for x in l_re["assets"]]
                  == [{k_: x.get(k_) for k_ in AI_A_PRED} for x in l_on["assets"]])
            # 故障：exit≠0、非 JSON、is_error、逾時、缺 structured_output、未登入 → 不可用、其他四面照常、update 正常回傳
            fails = {}
            for mode in ("exit1", "notjson", "iserror", "timeout", "nostructured", "noauth"):
                dfx, lfx, lgx, rfx = run_ai("f_" + mode, ai_st(include_in_vote=True), mode)
                recx = json.loads((tmp / f"ai_f_{mode}_rec" / f"SC-{months[E]}.json").read_text(encoding="utf-8"))
                fails[mode] = (lfx, lgx, rfx, recx)
            want = dict(exit1="結束碼 3", notjson="不是 JSON", iserror="回報錯誤", timeout="逾時", nostructured="缺 structured_output", noauth="未登入")
            check("(o) 故障注入（exit≠0、非 JSON、is_error、逾時、缺 structured_output、未登入）：update 正常回傳、建了批；每一列 AI 狀態「不可用：原因」、AI 判斷無訊號、機率空白",
                  all(f_[2]["new_batch"] and all(x["ai_status"].startswith("不可用：") and want[m_] in x["ai_status"] and x["j_ai"] == NONE and x["pu_ai"] is None
                                                 for x in f_[0]["assets"]) for m_, f_ in fails.items()),
                  str({m_: f_[0]["assets"][0]["ai_status"] for m_, f_ in fails.items()}))
            check("(o) 故障時其他四面照常：四面欄位與關閉時一字不變；投票只有四面有訊號（AI 無訊號不算票）；每次都有一筆呼叫紀錄（不重試）、log 有警告",
                  all(by(f_[0], x["sid"], x["h"])[k_] == x[k_] for f_ in fails.values() for x in l_off["assets"]
                      for k_ in four + ("comp", "v_up", "v_flat", "v_down", "cp_up", "cp_n"))
                  and all(len(f_[3]["calls"]) == 1 and not f_[3]["calls"][0]["ok"] for f_ in fails.values())
                  and all(any("沒有訊號" in x for x in f_[1]) for f_ in fails.values()))
            # 到期對答案：AI 對錯與 Brier；統計多 AI 判讀面三列；FACE_SPLIT 的「哪一面對」包含 AI 面
            ST._ACTIVE = ai_st(include_in_vote=True)
            update(_G(months, {k_: v_.copy() for k_, v_ in arr.items()}, E + 13), series, None, None, dt.date(2027, 11, 5), d_on, log=quiet, ai_dir=tmp / "ai_on_rec")
            l_set = json.loads((d_on / "ledger.json").read_text(encoding="utf-8"))
            dn_ai = [x for x in l_set["assets"] if x["status"] == DONE]
            check("(o) 到期：AI面 對錯＝判斷對實際分類（無訊號 → 不判）、AI面 Brier＝Σ(p−o)²（手算）",
                  dn_ai and all(x["ok_ai"] == _okj(x["j_ai"], x["actual_cls"]) for x in dn_ai)
                  and all(x["ai_brier"] == (None if x["pu_ai"] is None else round(sum((p_ / 100 - (1.0 if c_ == x["actual_cls"] else 0.0)) ** 2
                                                                                       for p_, c_ in zip((x["pu_ai"], x["pf_ai"], x["pd_ai"]), CLASSES)), 4)) for x in dn_ai)
                  and any(x["ok_ai"] == NA_T for x in dn_ai))
            sr_ai = stats_rows(l_set)
            ai_rows = [x for x in sr_ai if x[2] == "AI 判讀面"]
            ib_ = STATS_COLS.index("多類 Brier（平均）")
            d6 = [x for x in dn_ai if x["h"] == 6 and x["j_ai"] != NONE]
            check("(o) 統計：每一份（全部＋各設定版本）最後面多「AI 判讀面」3／6／12 個月三列（原本 34 列的位置不動）；判定數、命中數、多類 Brier＝手算；規則表多 AI-1～AI-4",
                  len(sr_ai) == 37 * 2 and [x[2] for x in sr_ai[34:37]] == ["AI 判讀面"] * 3 and len(ai_rows) == 6 and has_ai(l_set)
                  and [x[:-1] for x in sr_ai[:34]] == [x[:-1] for x in stats_rows(dict(l_set, assets=[dict(x, ai_status="關閉") for x in l_set["assets"]]))[:34]]
                  and ai_rows[1][3] == len(d6) and ai_rows[1][4] == sum(1 for x in d6 if x["ok_ai"] == OK_T)
                  and ai_rows[1][ib_] == (round(sum(x["ai_brier"] for x in d6) / len(d6), 4) if d6 else None)
                  and [x[0] for x in rules_rows(with_ai=True)][-4:] == ["AI-1", "AI-2", "AI-3", "AI-4"]
                  and "AI-1" in (d_on / "scenario_rules.csv").read_text(encoding="utf-8"), str(len(sr_ai)))
            row_d = dict(comp=UP, j_macro=UP, j_chain=NONE, j_analog=UP, j_level=NONE, j_ai=DOWN, ai_vote="是", band=2.0, lo=1.0, hi=6.0, chain_event="X")
            c_fs = diag_asset(row_d, -5.0, DOWN, None)
            c_fs_nv = diag_asset(dict(row_d, ai_vote="否"), -5.0, DOWN, None)
            c_aw = diag_asset(dict(row_d, j_ai=UP), -5.0, DOWN, None)
            c_none5 = diag_asset(dict(row_d, comp=FLAT, j_macro=NONE, j_analog=NONE, j_ai=NONE), 5.0, UP, None)
            check("(o) 診斷：只有 AI 面判對 → FACE_SPLIT 且寫出「AI 判讀面判對」（沒投票的列另外註明）；AI 也錯 → ALL_WRONG「五面都沒看到」；五面都沒有訊號照寫；關閉的列照舊寫四面",
                  c_fs[0] == ["FACE_SPLIT"] and "AI 判讀面判對" in c_fs[1][0] and "沒有參加投票" not in c_fs[1][0] and "沒有參加投票" in c_fs_nv[1][0]
                  and c_aw[0] == ["ALL_WRONG"] and "AI 判讀面" in c_aw[1][0] and "五面都沒看到" in c_aw[1][0] and "五面都沒有訊號" in c_none5[1][0]
                  and c_fs[2]["ai"] == OK_T and "四面都沒看到" in diag_asset(dict(row_d, j_ai=None), -5.0, DOWN, None)[1][0], str((c_fs, c_aw[1])))
            sim_ = simple_csv_text(l_on)
            f_on = _asset_flow(a_on)
            check("(o) 簡表：資產「流程」欄在位階後面多「AI ▲ 62%」一段（不投票的列加「（不投票）」、AI 無訊號寫「AI 無訊號」）；關閉的列流程欄和原本相同；完整欄位版多一欄「AI 判讀面」",
                  " → AI ▲ 62% ⇒ 投票" in f_on and "AI ▲ 62%" in sim_ and "AI ▲ 62%（不投票）" in _asset_flow(a_nv)
                  and "AI 無訊號" in _asset_flow(by(l_on, "fx_usdjpy", 12)) and "AI" not in _asset_flow(a_off)
                  and _ai_cell(a_on) == ("▲ 62%", "up") and _ai_cell(a_off) == (None, "top") and "AI 判讀面" in [c_[1] for c_ in SIMPLE_ASSET_COLS])
            check("(o) CSV：資產列最後 10 欄＝AI 欄（成功列有值、關閉列只有狀態「關閉」）；事件列最後 2 欄＝AI 機率與原因；欄位說明涵蓋全部新欄",
                  list(csv.reader(io.StringIO((d_on / "scenario_assets.csv").read_text(encoding="utf-8"))))[1][77:85] == ["62.00", "20.00", "18.00", UP, "日圓走強", "是", "sonnet", "成功"]
                  and list(csv.reader(io.StringIO((d_off / "scenario_assets.csv").read_text(encoding="utf-8"))))[1][77:87] == [""] * 7 + ["關閉", "", ""]
                  and len(columns_rows()) == len(ASSET_COLS) + len(EVENT_COLS) + len(STATS_COLS))
        finally:
            ST._ACTIVE = base_st
            AIF.CLAUDE_BIN, AIF.DAILY_DIR = bin_old, daily_old
            for k_, v_ in env_old.items():
                if v_ is None:
                    os.environ.pop(k_, None)
                else:
                    os.environ[k_] = v_

        # (p) 方法升級第一期（2026-11-10）：RPS、氣候基準、持平帶中心、GARCH、影子欄；設定用暫時的設定物件（程式預設＋覆寫），不讀現行開關
        base_st = ST.cur()
        try:
            st_def = ST.Settings(ST.default_norm(), "file")
            st_ng = ST.Settings(ST.overlay(ST.default_norm(), {"ledger": {"band_center": "normal"}, "vol": {"model": "garch"}}), "file")
            rng_ = np.random.default_rng(5)
            trip_ = [(float(m_), float(s_), float(b_)) for m_, s_, b_ in zip(rng_.normal(0, 5, 50), rng_.uniform(1, 20, 50), rng_.uniform(0.5, 9, 50))]
            check("(p) 中心 0 和原本一位元都不差：probs3(m, s, 帶) ＝ probs3(m, s, 帶, 0.0)、cls 同；中心 c 時等於把 m 減掉 c",
                  all(probs3(m_, s_, b_) == probs3(m_, s_, b_, 0.0) and cls(m_, b_) == cls(m_, b_, 0.0) for m_, s_, b_ in trip_)
                  and all(abs(a_ - b_) <= 0.011 for a_, b_ in zip(probs3(3.0, 10.0, 4.3, 1.0), probs3(2.0, 10.0, 4.3)))
                  and cls(5.31, 4.3, 1.0) == UP and cls(5.2, 4.3, 1.0) == FLAT and cls(-3.2, 4.3, 1.0) == FLAT and cls(-3.31, 4.3, 1.0) == DOWN)
            check("(p) RPS 手算：(漲50, 持平30, 跌20) 實際漲 → (0.2²＋0.5²)/2＝0.145、實際跌 → (0.8²＋0.5²)/2＝0.445；完全對 → 0；缺機率 → None",
                  rps3((50, 30, 20), UP) == 0.145 and rps3((50, 30, 20), DOWN) == 0.445 and rps3((0, 0, 100), DOWN) == 0.0 and rps3((100, 0, 0), UP) == 0.0
                  and rps3((None, 30, 20), UP) is None and rps3((50, 30, 20), NONE) is None)
            vv = hist_h(g, "eq_spx", "price", 6, E)
            cp_hand = (round(100 * float(np.mean(vv > 1.0 + 4.0)), 2), None, round(100 * float(np.mean(vv < 1.0 - 4.0)), 2))
            cl_ = climate_probs(g, "eq_spx", "price", 6, E, 4.0, 1.0)
            check("(p) 氣候基準：hist_h（和 σ_h 同一份樣本）用同一個帶與中心分三類的頻率；偷看檢查：起算月之後換成亂數 → 不變；帶缺 → None",
                  cl_[0] == cp_hand[0] and cl_[2] == cp_hand[2] and abs(sum(cl_) - 100) < 0.011
                  and climate_probs(g_mess, "eq_spx", "price", 6, E, 4.0, 1.0) == cl_ == climate_probs(g_future, "eq_spx", "price", 6, E, 4.0, 1.0)
                  and climate_probs(g, "eq_spx", "price", 6, E, None) is None)
            ST._ACTIVE = st_def
            bc0 = band_ctx(g, series, "eq_spx", 6, months[E])
            s0_, n0_ = sigma_h(g, "eq_spx", "price", 6, E)
            check("(p) band_ctx 預設＝原本的 band_of：σ_h（2 位小數）、樣本數、帶＝0.43×σ_h、中心 0、hist；影子原料照算（中位數、GARCH 月報酬）",
                  (bc0["sig"], bc0["n"], bc0["band"], bc0["c"], bc0["vol"]) == (_r2(s0_), n0_, _r2(0.43 * _r2(s0_)), 0.0, "hist")
                  and bc0["sh_med"] == _r2(float(np.median(vv))) and bc0["sh_sig_garch"] is not None and "月報酬" in bc0["sh_garch"], str(bc0))
            # 日線 GARCH：合成日線；起算月之後換成亂數 → 估計不變（只用起算月月底以前）
            drng = np.random.default_rng(11)
            d0 = dt.date(1995, 1, 2)
            ddates = [(d0 + dt.timedelta(days=i)).isoformat() for i in range(9000)]
            dpx = list(100 * np.exp(np.cumsum(0.01 * drng.standard_normal(9000))))
            cut = months[E]
            dmess = [x * (3 if d_[:7] > cut else 1) * (1 + 0.5 * drng.random()) ** (d_[:7] > cut) for d_, x in zip(ddates, dpx)]
            _GARCH_FITS.clear()
            bd1 = band_ctx(g, series, "eq_spx", 6, months[E], daily={"eq_spx": (ddates, dpx)})
            _GARCH_FITS.clear()
            bd2 = band_ctx(g, series, "eq_spx", 6, months[E], daily={"eq_spx": (ddates, dmess)})
            check("(p) GARCH 日線：有日線的資產用日線（最近 10 年）；偷看檢查：起算月之後的日線換成亂數 → GARCH σ_h 與說明完全相同",
                  "日線 n=2520" in bd1["sh_garch"] and bd1["sh_sig_garch"] == bd2["sh_sig_garch"] and bd1["sh_garch"] == bd2["sh_garch"], str((bd1["sh_garch"], bd2["sh_garch"])))
            # 預設設定建一批 → 到期 → RPS、影子
            Dp = tmp / "methods_def"
            Sp = _synth_scen(months[E])
            update(_G(months, {k: v.copy() for k, v in arr.items()}, E), series, Sp, None, dt.date(2026, 11, 10), Dp, log=quiet)
            lp0 = json.loads((Dp / "ledger.json").read_text(encoding="utf-8"))
            a0 = lp0["assets"]
            check("(p) 預設設定的新批：中心 0、hist、影子原料有值；影子重算綜合機率（同一個 probs3／comp_probs）＝這一列的綜合機率",
                  all(r_["band_c"] == 0.0 and r_["vol_model"] == "hist" and r_["sh_sig_hist"] == r_["sigma"] and r_["sh_med"] is not None for r_ in a0)
                  and all(shadow_cp(r_, r_["sigma"], r_["band"], 0.0) == ((r_["cp_up"], r_["cp_flat"], r_["cp_down"]) if r_["cp_up"] is not None else None) for r_ in a0)
                  and "GARCH" not in "".join(r_["reason"] for r_ in a0) and "MX-1" not in (Dp / "scenario_rules.csv").read_text(encoding="utf-8"))
            update(_G(months, {k: v.copy() for k, v in arr.items()}, E + 13), series, None, None, dt.date(2027, 11, 10), Dp, log=quiet)
            a1 = json.loads((Dp / "ledger.json").read_text(encoding="utf-8"))["assets"]
            dn_ = [r_ for r_ in a1 if r_["status"] == DONE]
            check("(p) 到期：rps＝rps3(綜合機率, 實際)、氣候 RPS 有值；影子的現行組（zh）＝這一列自己的 rps、氣候 RPS、80% 區間是否涵蓋",
                  len(dn_) == 9 and all(r_["rps"] == rps3((r_["cp_up"], r_["cp_flat"], r_["cp_down"]), r_["actual_cls"]) and r_["rps_clim"] is not None
                                       and r_["sh_rps_zh"] == r_["rps"] and r_["sh_rpsc_zh"] == r_["rps_clim"] and r_["sh_in80_h"] == r_["in_band"] for r_ in dn_),
                  str([(r_["rps"], r_["sh_rps_zh"], r_["in_band"], r_["sh_in80_h"]) for r_ in dn_[:3]]))
            srp = stats_rows(json.loads((Dp / "ledger.json").read_text(encoding="utf-8")))
            i_r = STATS_COLS.index("RPSS（對氣候基準）")
            row6 = next(x for x in srp if x[1] == "6 個月" and x[2] == "綜合機率判斷" and x[len(BASE_STATS_COLS)] == STATS_ALL)
            d6 = [r_ for r_ in dn_ if r_["h"] == 6 and r_["cp_j"] != NONE]
            hand_rpss = round(1 - (sum(r_["rps"] for r_ in d6) / len(d6)) / (sum(r_["rps_clim"] for r_ in d6) / len(d6)), 4) if d6 else None
            check("(p) 統計：RPS 四欄接在設定版本後面；綜合機率 6 個月的 RPSS＝1 − 平均 RPS ÷ 平均氣候 RPS（手算）；有效樣本＝判定數÷6",
                  STATS_COLS[len(BASE_STATS_COLS) + 1:] == METHOD_STATS_COLS and row6[i_r] == hand_rpss and row6[-1] == round(len(d6) / 6, 1)
                  and "RPSS（對氣候基準）" in (Dp / "scenario_stats.csv").read_text(encoding="utf-8").splitlines()[0], str((row6[i_r], hand_rpss)))
            # 兩個開關都開：中心＝中位數、σ＝GARCH；影子的 ng 組＝這一列自己的成績
            ST._ACTIVE = st_ng
            Dq = tmp / "methods_ng"
            update(_G(months, {k: v.copy() for k, v in arr.items()}, E), series, Sp, None, dt.date(2026, 11, 10), Dq, log=quiet)
            b0 = json.loads((Dq / "ledger.json").read_text(encoding="utf-8"))["assets"]
            pair = [(x, y) for x in a0 for y in b0 if x["id"] == y["id"]]
            check("(p) 開啟 normal＋garch 的新批：中心＝歷史中位數、σ_h＝GARCH σ_h、持平帶跟著變、80% 區間離差乘 GARCH 倍數；原因寫明；規則表多 MX-1、MX-2",
                  len(pair) == 9 and all(y["band_c"] == y["sh_med"] and y["vol_model"] == "garch" and y["sigma"] == y["sh_sig_garch"]
                                         and y["band"] == _r2(0.43 * y["sigma"]) and y["sh_sig_hist"] == x["sigma"] for x, y in pair)
                  and all(y["lo"] == _r2(y["pred"] + _r2((x["lo"] - x["pred"] if False else outcome_spread(g, y["sid"], "price", y["h"], E)[0]) * y["sh_sig_garch"] / y["sh_sig_hist"]))
                          for x, y in pair if y["pred"] is not None)
                  and all("GARCH 倍數" in y["reason"] for _x, y in pair)
                  and all(t_ in (Dq / "scenario_rules.csv").read_text(encoding="utf-8") for t_ in ("MX-1", "MX-2")) and st_ng.version != st_def.version)
            update(_G(months, {k: v.copy() for k, v in arr.items()}, E + 13), series, None, None, dt.date(2027, 11, 10), Dq, log=quiet)
            b1 = [r_ for r_ in json.loads((Dq / "ledger.json").read_text(encoding="utf-8"))["assets"] if r_["status"] == DONE]
            a1m = {r_["id"]: r_ for r_ in dn_}
            check("(p) 開啟後到期：實際分類以中位數為中心；這一列的 rps／氣候 RPS／區間涵蓋＝影子 ng 組；兩份帳本的四組影子成績完全相同（影子不受開關影響）",
                  len(b1) == 9 and all(r_["actual_cls"] == cls(r_["actual"], r_["band"], r_["band_c"]) and r_["rps"] == r_["sh_rps_ng"]
                                       and r_["rps_clim"] == r_["sh_rpsc_ng"] and r_["in_band"] == r_["sh_in80_g"] for r_ in b1)
                  and all(all(r_[k_] == a1m[r_["id"]][k_] for k_ in METHOD_A_RES if k_.startswith("sh_")) for r_ in b1),
                  str([(r_["rps"], r_["sh_rps_ng"], r_["in_band"], r_["sh_in80_g"]) for r_ in b1[:3]]))
            # GARCH 失敗 → 退回歷史 σ_h（樣本不足：只給 100 個月的資料）
            ST._ACTIVE = ST.Settings(ST.overlay(ST.default_norm(), {"vol": {"model": "garch"}}), "file")
            arr_s = {k: v.copy() for k, v in arr.items()}
            for k_ in arr_s:
                arr_s[k_][:E - 110] = np.nan
            bf = band_ctx(_G(months, arr_s, E), series, "eq_spx", 3, months[E])
            check("(p) GARCH 估計失敗（月報酬不到 120 個）→ σ_h 退回歷史、波動模型寫 hist、影子說明寫失敗原因",
                  bf["vol"] == "hist" and bf["sig"] == bf["sh_sig_hist"] and bf["sh_sig_garch"] is None and bf["sh_garch"].startswith("失敗："), str(bf))
            card_p = tmp / "card.json"
            card_p.write_text(json.dumps(dict(rows=[dict(name="x")])), encoding="utf-8")
            (tmp / "bad.json").write_text("{", encoding="utf-8")
            check("(p) 方法成績卡：檔案有 rows 才放、沒有檔案或壞檔 → None（壞檔只記注意）",
                  methods_card(card_p) == dict(rows=[dict(name="x")]) and methods_card(tmp / "none.json") is None and methods_card(tmp / "bad.json", log=quiet) is None)
            # (q) 第二期（2026-11-10）：狀態面 HMM、獨立資訊投票權重
            ST._ACTIVE = st_def
            trip3 = lambda r_, k_: (r_[f"pu_{k_}"], r_[f"pf_{k_}"], r_[f"pd_{k_}"]) if r_.get(f"pu_{k_}") is not None else None   # noqa: E731
            check("(q) 預設設定：狀態面只當影子（角色「關閉」、原因沒有狀態面、票數與綜合機率＝四面）；投票權重「等權」；狀態面機率有算出來",
                  all(r_["hmm_on"] == HMM_OFF and r_["vote_w"] == W_EQUAL and "狀態面" not in r_["reason"] and r_["sh_w_pca"] == "沒有各面訊號的歷史" for r_ in a0)
                  and any(r_["pu_hmm"] is not None for r_ in a0) and not has_hmm(lp0) and len(stats_rows(lp0)) == 34 * 2)
            st_hv = ST.Settings(ST.overlay(ST.default_norm(), {"hmm": {"enabled": True, "include_in_vote": True}}), "file")
            ST._ACTIVE = st_hv
            Dr = tmp / "methods_hmm"
            update(_G(months, {k: v.copy() for k, v in arr.items()}, E), series, Sp, None, dt.date(2026, 11, 10), Dr, log=quiet)
            lr = json.loads((Dr / "ledger.json").read_text(encoding="utf-8"))
            pr_ = [(x, y) for x in a0 for y in lr["assets"] if x["id"] == y["id"]]
            check("(q) 狀態面參加投票：其他四面一字不變、狀態面機率和影子相同；綜合機率＝四個機率面等權平均（手算）；原因多一段狀態面；統計最後多 3 列",
                  len(pr_) == 9 and all(all(x[k_] == y[k_] for k_ in ("f_macro", "pu_macro", "j_macro", "j_chain", "pu_analog", "pu_level", "pu_hmm", "j_hmm")) for x, y in pr_)
                  and all(y["hmm_on"] == HMM_VOTE and "狀態面" in y["reason"] for _x, y in pr_)
                  and all(((y["cp_up"], y["cp_flat"], y["cp_down"]) if y["cp_up"] is not None else None)
                          == comp_probs([dict(p=trip3(y, k_)) for k_ in ("macro", "analog", "level", "hmm")])[0] for _x, y in pr_)
                  and any(y["cp_n"] == x["cp_n"] + 1 for x, y in pr_) and has_hmm(lr) and len(stats_rows(lr)) == 37 * 2)
            update(_G(months, {k: v.copy() for k, v in arr.items()}, E + 13), series, None, None, dt.date(2027, 11, 10), Dr, log=quiet)
            r1 = {r_["id"]: r_ for r_ in json.loads((Dr / "ledger.json").read_text(encoding="utf-8"))["assets"]}
            a1x = {r_["id"]: r_ for r_ in a1}
            check("(q) 到期：狀態面對錯、自己的 RPS；投票那份的 rps＝預設那份的影子「綜合含狀態面」RPS（影子可信）",
                  all(r1[i_]["rps"] == a1x[i_]["sh_rps_hmmv"] and r1[i_]["sh_rps_hmm"] == a1x[i_]["sh_rps_hmm"]
                      and r1[i_]["ok_hmm"] == _okj(r1[i_]["j_hmm"], r1[i_]["actual_cls"]) for i_ in r1 if r1[i_]["status"] == DONE)
                  and sum(r_["status"] == DONE for r_ in r1.values()) == 9)
            # 獨立資訊權重：合成的各面訊號歷史（總經≈類比）
            hrng = np.random.default_rng(9)
            items_ = []
            for i_ in range(60):
                z_ = hrng.normal(size=20)
                for j_ in range(20):
                    items_.append([months[E - 70 + i_], dict(macro=20 * z_[j_], analog=20 * z_[j_] + hrng.normal(), level=20 * hrng.normal(),
                                                             chain=float(np.sign(hrng.normal())), hmm=10 * hrng.normal())])
            Hf = FCR.History(items_)
            trig_ = {t_["id"]: t_ for t_ in PB._triggers(series)}
            ST._ACTIVE = st_def
            _b, qa, _e = make_batch(_G(months, {k: v.copy() for k, v in arr.items()}, E), series, Sp, trig_, dt.date(2026, 11, 10), log=quiet, face_hist=Hf)
            st_pca = ST.Settings(ST.overlay(ST.default_norm(), {"vote": {"weighting": "pca"}}), "file")
            ST._ACTIVE = st_pca
            _b, qb, _e = make_batch(_G(months, {k: v.copy() for k, v in arr.items()}, E), series, Sp, trig_, dt.date(2026, 11, 10), log=quiet, face_hist=Hf)
            wq = Hf.weights(months[E], ("macro", "chain", "analog", "level"))["w"]
            hand = lambda y: FCR.wavg([trip3(y, k_) for k_ in ("macro", "analog", "level") if trip3(y, k_)], [wq[k_] for k_ in ("macro", "analog", "level") if trip3(y, k_)])   # noqa: E731
            check("(q) pca 權重：總經與類比（幾乎一樣）權重低於位階；綜合機率＝加權平均（手算）；預設那批的影子加權機率＝開啟那批的綜合機率；投票權重欄寫 pca",
                  wq["macro"] < wq["level"] and wq["analog"] < wq["level"]
                  and all(((y["cp_up"], y["cp_flat"], y["cp_down"]) if y["cp_up"] is not None else None) == hand(y) for y in qb)
                  and all((x["sh_cpu_pca"], x["sh_cpd_pca"]) == (y["cp_up"], y["cp_down"]) and x["vote_w"] == W_EQUAL and y["vote_w"].startswith("pca：") for x, y in zip(qa, qb))
                  and all("獨立資訊權重" in y["reason"] for y in qb), str([(y["cp_up"], hand(y)) for y in qb[:2]]))
            check("(q) 加權投票：權重和最高的類別勝、平手 → 持平；票數仍是面數",
                  vote_weighted([UP, DOWN, DOWN], [2.5, 1.0, 1.0])[:4] == (UP, 1, 0, 2) and vote_weighted([UP, DOWN], [1.0, 1.0])[0] == FLAT
                  and vote_weighted([NONE, NONE], [1.0, 1.0])[0] == FLAT)
            # 偷看檢查（狀態面＋pca 都開）：起算月之後的月資料換成亂數、各面訊號歷史起算月以後換成垃圾 → 預測欄完全相同
            st_all = ST.Settings(ST.overlay(ST.default_norm(), {"hmm": {"enabled": True, "include_in_vote": True}, "vote": {"weighting": "pca"}}), "file")
            ST._ACTIVE = st_all
            HMM._FITS.clear()
            _b, la, _e = make_batch(_G(months, {k: v.copy() for k, v in arr.items()}, E), series, Sp, trig_, dt.date(2026, 11, 10), log=quiet, face_hist=Hf)
            junk_i = [x if x[0] < months[E] else [x[0], dict(macro=99.0, analog=-99.0, level=1.0, chain=1.0, hmm=-5.0)] for x in items_]
            junk_i += [[months[E + 3], dict(macro=50.0, analog=50.0, level=-50.0, chain=-1.0, hmm=3.0)]] * 300
            gm_ = _G(months, {k: v.copy() for k, v in arr_mess.items()}, len(months) - 1)
            gm_.end = E
            HMM._FITS.clear()
            _b, lb, _e = make_batch(gm_, series, Sp, trig_, dt.date(2026, 11, 10), log=quiet, face_hist=FCR.History(junk_i))
            dif = [(x["id"], k_) for x, y in zip(la, lb) for k_ in A_PRED if x.get(k_) != y.get(k_)]
            check("(q) 偷看檢查（狀態面投票＋pca）：起算月之後的資料與各面訊號換成垃圾 → 每一列的預測欄完全相同",
                  len(la) == 9 and not dif and all(y["hmm_on"] == HMM_VOTE and y["vote_w"].startswith("pca：") for y in la), str(dif[:4]))
            # (r) 第四期（2026-11-10）：綜合機率往氣候基準收縮（gfd/shrink.py）
            ST._ACTIVE = st_def
            cpt = lambda r_, k_: tuple(r_[x_] for x_ in k_) if r_[k_[0]] is not None else None   # noqa: E731
            K_CP, K_CP0, K_SHR, K_CL = ("cp_up", "cp_flat", "cp_down"), ("sh_cpu0", "sh_cpf0", "sh_cpd0"), ("sh_cpu_shr", "sh_cpf_shr", "sh_cpd_shr"), ("sh_clu", "sh_clf", "sh_cld")
            srng = np.random.default_rng(11)
            sitems = []
            for i_ in range(80):
                for h_ in HORIZONS:
                    for _j in range(9):
                        st_m = months[E - 120 + i_]
                        u_ = float(srng.uniform(10, 60))
                        sitems.append((st_m, _madd(st_m, h_), h_, (u_, 20.0, 80.0 - u_), (45.0, 30.0, 25.0), [UP, FLAT, DOWN][int(srng.integers(3))]))
            Hs = SHR.History(sitems)
            _b, ra, _e = make_batch(_G(months, {k: v.copy() for k, v in arr.items()}, E), series, Sp, trig_, dt.date(2026, 11, 10), log=quiet, shr_hist=Hs)
            _b, rn, _e = make_batch(_G(months, {k: v.copy() for k, v in arr.items()}, E), series, Sp, trig_, dt.date(2026, 11, 10), log=quiet)
            wq_ = {h_: Hs.estimate(months[E], h_)["w"] for h_ in HORIZONS}
            check("(r) 預設（off）：綜合機率＝收縮前（影子）、原因沒有收縮；影子＝mix(收縮前, 氣候, w)、判斷＝40% 規則；w＝歷史估計（有估）",
                  all(r_["shr_mode"] == "off" and cpt(r_, K_CP) == cpt(r_, K_CP0) and "收縮" not in r_["reason"] and r_["sh_w_shr"] == wq_[r_["h"]]
                      and cpt(r_, K_SHR) == SHR.mix(cpt(r_, K_CP0), cpt(r_, K_CL), r_["sh_w_shr"]) and r_["sh_j_shr"] == pjudge(cpt(r_, K_SHR)) for r_ in ra)
                  and any(r_["sh_clu"] is not None for r_ in ra) and all(r_["sh_wn_shr"].startswith("依 ") for r_ in ra), str([(r_["sh_w_shr"], r_["sh_wn_shr"]) for r_ in ra[:2]]))
            check("(r) 沒有收縮的歷史 → w＝0.5、依據寫原因；其他欄和有歷史時一樣（收縮只影響影子）",
                  all(r_["sh_w_shr"] == 0.5 and "沒有已結算的歷史列" in r_["sh_wn_shr"] for r_ in rn)
                  and all(x[k_] == y[k_] for x, y in zip(ra, rn) for k_ in A_PRED if k_ not in METHOD3_A_PRED))
            st_shr = ST.Settings(ST.overlay(ST.default_norm(), {"shrink": {"mode": "adaptive"}}), "file")
            ST._ACTIVE = st_shr
            _b, rb, _e = make_batch(_G(months, {k: v.copy() for k, v in arr.items()}, E), series, Sp, trig_, dt.date(2026, 11, 10), log=quiet, shr_hist=Hs)
            same_k = [k_ for k_ in A_PRED if k_ not in METHOD3_A_PRED + ("cp_up", "cp_flat", "cp_down", "cp_j", "reason", "settings_version")]
            check("(r) adaptive：綜合機率＝預設那批的影子收縮後機率、判斷＝影子判斷、原因寫 w；其他預測欄一字不變；影子欄和預設那批相同（除了開關）",
                  all(cpt(y, K_CP) == cpt(x, K_SHR) and y["cp_j"] == x["sh_j_shr"] and y["shr_mode"] == "adaptive"
                      and all(x[k_] == y[k_] for k_ in same_k) and all(x[k_] == y[k_] for k_ in METHOD3_A_PRED if k_ != "shr_mode") for x, y in zip(ra, rb))
                  and all(f"往歷史頻率收縮 w＝{y['sh_w_shr']:.2f}" in y["reason"] for y in rb if y["cp_up"] is not None and y["sh_clu"] is not None)
                  and st_shr.version != st_def.version)
            Ds0, Ds1 = tmp / "shr_off", tmp / "shr_on"
            ST._ACTIVE = st_def
            msgs_ = []
            update(_G(months, {k: v.copy() for k, v in arr.items()}, E), series, Sp, None, dt.date(2026, 11, 10), Ds0, log=msgs_.append, shr_path=tmp / "no_such_rows.json.gz")
            ST._ACTIVE = st_shr
            update(_G(months, {k: v.copy() for k, v in arr.items()}, E), series, Sp, None, dt.date(2026, 11, 10), Ds1, log=quiet, shr_path=tmp / "no_such_rows.json.gz")
            ST._ACTIVE = st_def
            for D_ in (Ds0, Ds1):
                update(_G(months, {k: v.copy() for k, v in arr.items()}, E + 13), series, None, None, dt.date(2027, 11, 10), D_, log=quiet)
            s0 = {r_["id"]: r_ for r_ in json.loads((Ds0 / "ledger.json").read_text(encoding="utf-8"))["assets"]}
            s1 = {r_["id"]: r_ for r_ in json.loads((Ds1 / "ledger.json").read_text(encoding="utf-8"))["assets"]}
            check("(r) 正式排程缺 data/replay/base/rows.json.gz → 記警告、照常建批、w＝0.5",
                  any("[shrink] 警告" in m_ for m_ in msgs_) and len(s0) == 9 and all(r_["sh_w_shr"] == 0.5 for r_ in s0.values()), str(msgs_[:3]))
            check("(r) 到期：影子 RPS＝rps3(收縮後, 實際)；adaptive 那份的 rps＝off 那份的影子 RPS（影子可信）",
                  all(s0[i_]["sh_rps_shr"] == rps3(cpt(s0[i_], K_SHR), s0[i_]["actual_cls"]) and s1[i_]["rps"] == s0[i_]["sh_rps_shr"]
                      for i_ in s0 if s0[i_]["status"] == DONE) and sum(r_["status"] == DONE for r_ in s0.values()) == 9)
            cols_ = (Ds0 / "scenario_assets.csv").read_text(encoding="utf-8").splitlines()[0].split(",")
            check("(r) CSV 第 123～136 欄＝第四期的欄（第五期接在後面）", cols_[122:136] == [c[1] for c in ASSET_COLS[122:136]] and ASSET_COLS[135][0] == "sh_rps_shr")
            # 偷看檢查（收縮開）：起算月之後的月資料換成垃圾、收縮歷史裡到期月 > t 的列換成垃圾 → 預測欄完全相同
            ST._ACTIVE = st_shr
            junk_s = [x if x[1] <= months[E] else (x[0], x[1], x[2], (0.0, 0.0, 100.0), (100.0, 0.0, 0.0), UP) for x in sitems]
            junk_s += [(months[E - 1], months[E + 2], 3, (0.0, 0.0, 100.0), (100.0, 0.0, 0.0), UP)] * 400
            gm2 = _G(months, {k: v.copy() for k, v in arr_mess.items()}, len(months) - 1)
            gm2.end = E
            HMM._FITS.clear()
            _b, lc, _e = make_batch(gm2, series, Sp, trig_, dt.date(2026, 11, 10), log=quiet, shr_hist=SHR.History(junk_s))
            dif_s = [(x["id"], k_) for x, y in zip(rb, lc) for k_ in A_PRED if x.get(k_) != y.get(k_)]
            check("(r) 偷看檢查（收縮開）：起算月之後的資料、到期月 > t 的收縮歷史列換成垃圾 → 每一列的預測欄完全相同", len(rb) == 9 and not dif_s, str(dif_s[:4]))
            # (s) 第五期（2026-11-10）：可能範圍＋風險高低（gfd/rangerisk.py）
            ST._ACTIVE = st_def
            Q4 = lambda r_, m_: tuple(r_[f"sh_q{q_}_{m_}"] for q_ in RR.QS)     # noqa: E731
            check("(s) 預設（off）：範圍欄＝A＝帳本原本的 80% 區間（lo／hi）；風險分級＝門檻套風險比；五組影子都有、由小到大",
                  all(r_["rng_method"] == "off" and r_["rlo80"] == r_["sh_q10_a"] == r_["lo"] and r_["rhi80"] == r_["sh_q90_a"] == r_["hi"]
                      and (r_["rlo50"], r_["rhi50"]) == (r_["sh_q25_a"], r_["sh_q75_a"]) and r_["risk_ratio"] is not None
                      and r_["risk_lvl"] == RR.risk_level(r_["risk_ratio"]) and all(Q4(r_, m_) == tuple(sorted(Q4(r_, m_))) for m_ in "abcde")
                      and Q4(r_, "e") == Q4(r_, "a") and "沒有已結算的歷史列" in r_["sh_conf"] for r_ in ra), str([(r_["lo"], r_["sh_q10_a"], r_["sh_conf"]) for r_ in ra[:2]]))
            zrng = np.random.default_rng(12)
            zitems = [(months[E - 100 + i_], _madd(months[E - 100 + i_], h_), h_, float(zrng.normal(0, 1.3))) for i_ in range(90) for h_ in HORIZONS for _j in range(5)]
            Hz = RR.ConfHistory(zitems)
            st_e = ST.Settings(ST.overlay(ST.default_norm(), {"range": {"method": "E", "risk_levels": True}}), "file")
            ST._ACTIVE = st_e
            _b, re_, _e = make_batch(_G(months, {k: v.copy() for k, v in arr.items()}, E), series, Sp, trig_, dt.date(2026, 11, 10), log=quiet, rng_hist=Hz)
            zq = {h_: Hz.estimate(months[E], h_)["z"] for h_ in HORIZONS}
            same5 = [k_ for k_ in A_PRED if k_ not in ("rng_method", "rlo80", "rhi80", "rlo50", "rhi50", "sh_q10_e", "sh_q25_e", "sh_q75_e", "sh_q90_e", "sh_conf", "settings_version")]
            check("(s) E 開：範圍欄＝pred＋z 分位×歷史 σ_h（z 只用到期月 ≤ 起算月的列）；其他預測欄和預設那批一字不差；新版本",
                  all(y["rng_method"] == "E" and (y["rlo80"], y["rlo50"], y["rhi50"], y["rhi80"]) == Q4(y, "e")
                      == tuple(_r2(y["pred"] + zq[y["h"]][q_] * y["sh_sig_hist"]) for q_ in RR.QS) and y["sh_conf"].startswith("依 ")
                      and all(x[k_] == y[k_] for k_ in same5) for x, y in zip(rn, re_)) and st_e.version != st_def.version, str([y["sh_conf"] for y in re_[:2]]))
            junk_z = [x if x[1] <= months[E] else (x[0], x[1], x[2], 99.0) for x in zitems] + [(months[E - 1], months[E + 2], 3, -77.0)] * 300
            gm3 = _G(months, {k: v.copy() for k, v in arr_mess.items()}, len(months) - 1)
            gm3.end = E
            _b, rj, _e = make_batch(gm3, series, Sp, trig_, dt.date(2026, 11, 10), log=quiet, rng_hist=RR.ConfHistory(junk_z))
            dif_z = [(x["id"], k_) for x, y in zip(re_, rj) for k_ in A_PRED if x.get(k_) != y.get(k_)]
            check("(s) 偷看檢查（E＋EWMA）：起算月之後的月資料、到期月 > t 的校準歷史換成垃圾 → 每一列的預測欄完全相同（含五組影子、風險比）",
                  len(re_) == 9 and not dif_z, str(dif_z[:4]))
            drng = np.random.default_rng(13)
            dd_ = [f"{m_}-{d_:02d}" for m_ in months for d_ in (5, 12, 19, 26)]
            gd = {"eq_spx": (dd_, list(100 * np.exp(np.cumsum(drng.normal(0, 0.01, len(dd_))))))}
            dmess = {sid_: (ds_, [c_ * (3.0 if d_[:7] > months[E] else 1.0) for d_, c_ in zip(ds_, cs_)]) for sid_, (ds_, cs_) in gd.items()}
            e1_, e2_ = _ewma_fit(_G(months, arr, E), series, "eq_spx", E, gd), _ewma_fit(_G(months, arr, E), series, "eq_spx", E, dmess)
            check("(s) EWMA 日線偷看檢查：起算月之後的日線換成垃圾 → 風險比不變（≥ 750 個日報酬時用日線、λ 0.94）",
                  e1_ == e2_ and e1_[0] is not None and "日報酬" in e1_[1] and "λ=0.94" in e1_[1], str((e1_, e2_)))
            st_b = ST.Settings(ST.overlay(ST.default_norm(), {"range": {"method": "B"}}), "file")
            ST._ACTIVE = st_b
            _b, rB, _e = make_batch(_G(months, {k: v.copy() for k, v in arr.items()}, E), series, Sp, trig_, dt.date(2026, 11, 10), log=quiet)
            check("(s) B 開：範圍欄＝無條件歷史分位數（不含預測報酬）；B 的 80% 區間包住歷史 h 個月報酬約 80%",
                  all((y["rlo80"], y["rlo50"], y["rhi50"], y["rhi80"]) == Q4(y, "b") and y["rng_method"] == "B" for y in rB)
                  and all(0.75 <= np.mean((hist_h(_G(months, arr, E), y["sid"], series[y["sid"]]["kind"], y["h"], E) >= y["rlo80"] - 0.005)
                                          & (hist_h(_G(months, arr, E), y["sid"], series[y["sid"]]["kind"], y["h"], E) <= y["rhi80"] + 0.005)) <= 0.85 for y in rB))
            Dr0 = tmp / "rng_off"
            ST._ACTIVE = st_e
            msgs5 = []
            update(_G(months, {k: v.copy() for k, v in arr.items()}, E), series, Sp, None, dt.date(2026, 11, 10), Dr0, log=msgs5.append, rng_path=tmp / "no_such_rows.json.gz")
            ST._ACTIVE = st_def
            update(_G(months, {k: v.copy() for k, v in arr.items()}, E + 13), series, None, None, dt.date(2027, 11, 10), Dr0, log=quiet)
            led5 = json.loads((Dr0 / "ledger.json").read_text(encoding="utf-8"))
            d5 = [r_ for r_ in led5["assets"] if r_["status"] == DONE]
            check("(s) 正式排程缺校準歷史 → 記警告、照常建批、E 退回歷史離差",
                  any("[rangerisk] 警告" in m_ for m_ in msgs5) and len(led5["assets"]) == 9 and all("沒有已結算" in r_["sh_conf"] or "至少" in r_["sh_conf"] for r_ in led5["assets"]))
            check("(s) 到期：落在範圍＝下緣 ≤ 實際 ≤ 上緣；區間分數、分位數損失＝rangerisk 手算；大跌＝實際 < B 第 10 百分位；Brier＝(機率÷100−0／1)²",
                  len(d5) == 9 and all(r_["r_in80"] == ("是" if r_["rlo80"] <= r_["actual"] <= r_["rhi80"] else "否")
                                       and r_["r_in50"] == ("是" if r_["rlo50"] <= r_["actual"] <= r_["rhi50"] else "否")
                                       and r_["r_is80"] == round(RR.interval_score(r_["rlo80"], r_["rhi80"], r_["actual"], 0.2), 4)
                                       and r_["r_pin"] == round(RR.pinball((r_["rlo80"], r_["rlo50"], r_["rhi50"], r_["rhi80"]), r_["actual"]), 4)
                                       and r_["crash"] == ("是" if r_["actual"] < r_["sh_q10_b"] else "否")
                                       and r_["crash_brier"] == round((r_["p_crash"] / 100 - (r_["crash"] == "是")) ** 2, 4) for r_ in d5))
            ST._ACTIVE = st_b
            led_b = dict(led5, batches=[dict(id="SC-X")], assets=[dict(r_, batch="SC-X") for r_ in rB])
            lv = range_live(_G(months, {k: v.copy() for k, v in arr.items()}, E), series, Sp, led_b, log=quiet, daily={})
            st_bk = ST.Settings(ST.overlay(ST.default_norm(), {"range": {"method": "B", "risk_levels": True}}), "file")
            ST._ACTIVE = st_bk
            lk = range_live(_G(months, {k: v.copy() for k, v in arr.items()}, E), series, Sp, led_b, log=quiet, daily={})
            mp = {(y["sid"], y["h"]): y for y in rB}
            check("(s) 網頁可能範圍卡（現在＝最後一個完整月）：B 的範圍＝同一個月建批的列；分級沒開 → 不給風險、倍數；開了 → 倍數＝min(1.5, 1÷風險比)；方向取帳本最新一批；B 有白話說明",
                  len(lv["rows"]) == 9 and all((x["lo80"], x["hi80"]) == (mp[(x["sid"], x["h"])]["rlo80"], mp[(x["sid"], x["h"])]["rhi80"]) and x["risk"] is None and x["mult"] is None
                                               and x["cp_j"] == mp[(x["sid"], x["h"])]["cp_j"] for x in lv["rows"])
                  and lv["note"] == RANGE_NOTE_B and not lv["risk_shown"] and lk["risk_shown"]
                  and all(x["risk"] == mp[(x["sid"], x["h"])]["risk_lvl"] and x["mult"] == RR.vol_target(x["ratio"]) for x in lk["rows"]), str(lv["rows"][:1]))
        finally:
            ST._ACTIVE = base_st
            _GARCH_FITS.clear()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, c in ok if not c]
    print(f"（{time.time() - t0:.1f} 秒）")
    if bad:
        print(f"SCENARIO LEDGER SELF-TEST FAILED：{len(bad)}/{len(ok)} 項失敗")
        return 1
    print(f"SCENARIO LEDGER SELF-TEST PASSED（{len(ok)} 項）")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    print("用法：python3 -m gfd.scenario_ledger --selftest")
    sys.exit(2)
