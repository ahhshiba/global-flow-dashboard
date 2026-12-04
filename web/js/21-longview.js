/* 分頁：時間軸（2026-12-04，規格 U；gfd/longview.py）
   三段：① 四大市場 1990 年起的月資料 ② 1980 年起重大事件依影響市值排序 ③ 台股 1990 年至今。
   資料＝GFD.longview（延後載入鍵 longview；公開版 docs/data/longview.json；結構見 README「時間軸分頁」一節）。
   目前只有後端：這裡先放佔位文字，畫面（多列時間軸 lngPanels、事件表、台股四列）由前端實作補上。
   這個檔案的頂層名稱一律用 lng／LNG 前綴，樣式一律 .lng- 前綴。 */
TABS.long = lazyTab("long", (root) => {
  const S = GFD.longview;
  if (!S || !S.months || !S.months.length) {
    root.replaceChildren(tabHead("時間軸：四大市場、重大事件、台股"),
      h("p", { class: "empty" }, "時間軸還沒有資料（先執行 python3 -m gfd.longview --build，或 python3 gfd.py analyze）。"));
    return;
  }
  root.replaceChildren(tabHead("時間軸：四大市場、重大事件、台股"), h("p", { class: "empty" }, "前端尚未完成"));
});
