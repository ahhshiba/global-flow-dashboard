/* 啟動：分頁切換、報價帶、資料時間戳 */

// 資料過期／部分步驟失敗提醒（2026-11-09：11-02～11-09 排程因例外停更一週卻沒人發現）。
// 依內嵌的頁面產出時間 GFD.built_at 在瀏覽器端算：排程掛掉時頁面不會重建，只能由看的人那端判斷。放在最前面、自己包 try，
// 後面任何分頁壞掉都不影響它。GFD_STALE_HOURS 超過就提醒；GFD.run_status.failed 是這次更新失敗的步驟（gfd.py all 寫入）。
const GFD_STALE_HOURS = 30;
const GFD_STEP_LABEL = { history: "抓歷史資料", analyze: "重算分析", daily: "匯入鉅亨每日", news: "時事分析", build: "產出網頁", hedge_ledger: "避險帳本", casestudy: "事件研究", twmarket: "台股資金面", cot: "熱錢部位", profiles: "機構檔案", longview: "時間軸" };
function gfdRunAlert(now) {
  const el = document.getElementById("run-alert");
  if (!el) return;
  const msgs = [];
  const built = Date.parse(GFD.built_at || "");
  const fmt = (iso) => String(iso || "").replace("T", " ").slice(5, 16);
  if (isFinite(built)) {
    const hrs = ((now === undefined ? Date.now() : now) - built) / 3600000;
    if (hrs > GFD_STALE_HOURS) {
      const days = Math.floor(hrs / 24);
      msgs.push(`資料最後更新 ${fmt(GFD.built_at)}，${days >= 2 ? `已 ${days} 天` : "已超過一天"}沒有更新。`);
    }
  }
  const rs = GFD.run_status;
  if (rs && rs.failed && rs.failed.length) {
    const names = rs.failed.map((s) => GFD_STEP_LABEL[s] || s).join("、");
    const ana = GFD.analysis && GFD.analysis.generated_at ? `（分析結果產出於 ${fmt(GFD.analysis.generated_at)}）` : "";
    msgs.push(`這次更新有部分步驟失敗：${names}；相關內容沿用上一次的結果${rs.failed.includes("analyze") ? ana : ""}。`);
  }
  el.replaceChildren(...msgs.map((m) => { const p = document.createElement("p"); p.textContent = m; return p; }));
  el.hidden = !msgs.length;
}
try { gfdRunAlert(); } catch (e) { console.error(e); }

(function boot() {
  const tabBtns = [...document.querySelectorAll('.tabs [role="tab"]')];
  const ids = tabBtns.map((b) => b.dataset.tab);
  const tabBar = document.querySelector(".tabs"), ink = document.querySelector(".tab-ink");
  // 分頁列的排法由 settings/nav.toml 決定（gfd/build.py 排進頁面）：常駐的分頁在 .tabs-row，收起來的在「更多 ▾」面板（#tabs-panel）裡。
  // 面板裡的分頁鈕跟常駐的一樣是 role="tab"、id／data-tab 不變，所以切分頁的程式不用分辨；沒有「更多」（全部常駐）時 moreBtn／panel 是 null。
  const rowEl = document.querySelector(".tabs-row") || tabBar;
  const moreBtn = document.getElementById("t-more"), panel = document.getElementById("tabs-panel");
  const moreWrap = moreBtn ? moreBtn.closest(".tab-more-wrap") : null;
  const inPanel = (b) => !!panel && panel.contains(b);
  const rowBtns = tabBtns.filter((b) => !inPanel(b)), panelBtns = tabBtns.filter(inPanel);
  const btnOf = (id) => tabBtns.find((x) => x.dataset.tab === id);
  const labelOf = (b) => [...b.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join("").trim();
  let current = null, viaKeyboard = false, moreOpen = false;

  // 選中分頁下方的指示條：只用 transform 移動與伸縮（不觸發版面重排）。
  // 位置用畫面座標算（指示條在 .tabs 裡、不跟 .tabs-row 一起捲）：選中的分頁在「更多」裡就移到「更多」鈕下面；常駐分頁被捲出可視範圍的部分裁掉。
  function placeInk(animate) {
    const b = btnOf(current);
    if (!b || !ink) return;
    const t = moreBtn && inPanel(b) ? moreBtn : b;
    const base = tabBar.getBoundingClientRect(), r = t.getBoundingClientRect();
    let l = r.left - base.left + 12, rt = r.right - base.left - 12;
    if (t !== moreBtn && rowEl !== tabBar) {
      const w = rowEl.getBoundingClientRect();
      l = Math.max(l, w.left - base.left);
      rt = Math.min(rt, w.right - base.left);
    }
    ink.classList.toggle("no-anim", !animate);
    ink.style.transform = `translateX(${l}px) scaleX(${Math.max(0.01, (rt - l) / 100)})`;
  }

  // 「更多」鈕：目前的分頁在面板裡時顯示成選中（更多：債市 ▾）；面板裡有未讀小圓點時把圓點鏡射一顆在「更多」上
  function syncMore() {
    if (!moreBtn) return;
    const b = btnOf(current), inside = !!b && inPanel(b);
    moreBtn.classList.toggle("is-current", inside);
    if (inside) moreBtn.setAttribute("aria-current", "true"); else moreBtn.removeAttribute("aria-current");
    moreBtn.querySelector(".tab-more-text").textContent = inside ? `更多：${labelOf(b)}` : "更多";
  }
  function syncMoreDot() {
    const dot = document.getElementById("more-dot");
    if (dot && panel) dot.hidden = !panel.querySelector(".tab-dot:not([hidden])");
  }
  // 打開／收起面板；收起時焦點還在面板裡就交還給「更多」鈕（鍵盤使用者不會掉到頁首）
  function setMore(on, giveBack) {
    if (!moreBtn || !panel) return;
    const had = panel.contains(document.activeElement);
    moreOpen = on;
    panel.hidden = !on;
    moreBtn.setAttribute("aria-expanded", String(on));
    if (!on && giveBack && had) moreBtn.focus();
  }

  function render(id) {
    const root = document.getElementById("tab-" + id);
    hideTip();
    const redo = () => { const y = window.scrollY; render(id); window.scrollTo(0, y); };
    try {
      TABS[id](root, redo);
      addToc(root);                 // 要等資料的分頁會在資料到了、畫完之後再補（lazyTab）
    } catch (err) {
      root.replaceChildren(h("p", { class: "empty" }, `這個分頁繪製失敗：${err.message}`));
      console.error(err);
    }
    root.dataset.range = state.range;
  }

  function show(id) {
    let hashKeep = null;
    if (isScView(id) && id !== "summary") {   // 2026-10-02 事件衝擊、傳導鏈、訊號劇本併進沙盤推演：舊連結打開對應檢視
      window.scView = id;
      hashKeep = id;
      id = "scenario";
      const g = document.getElementById("tab-scenario");
      if (g) g.replaceChildren();
    }
    if (id === "research") {        // 「30 年關聯」併進總覽（2026-10-02）：舊連結打開總覽並展開關聯熱圖
      window.ovOpen = "heat";
      id = "overview";
      const o = document.getElementById("tab-overview");
      if (o) o.replaceChildren();
    }
    if (id === "faq") {             // FAQ 併進名詞解釋分頁（2026-10-01）、分頁現在就叫 FAQ：舊連結照樣打得開
      id = "glossary";
      const g = document.getElementById("tab-glossary");
      if (g) g.replaceChildren();
    }
    if (!ids.includes(id)) id = "overview";
    current = id;
    for (const b of tabBtns) {
      const on = b.dataset.tab === id;
      b.setAttribute("aria-selected", String(on));
      b.tabIndex = on || inPanel(b) ? 0 : -1;     // 面板裡的鈕全部能用 Tab 走到（面板收起時它們不在畫面上）
    }
    syncMore();
    setMore(false, true);
    const first = ink && !ink.style.transform;
    for (const sec of document.querySelectorAll(".tab")) {
      sec.hidden = sec.id !== "tab-" + id;
      // 鍵盤切換一秒可能按好幾次：不做進場動畫（動畫會讓連續操作變慢）
      sec.classList.toggle("instant", viaKeyboard);
    }
    viaKeyboard = false;
    placeInk(!first);
    const btn = btnOf(id);
    if (btn && !inPanel(btn) && rowEl.scrollWidth > rowEl.clientWidth) {
      const left = btn.offsetLeft - (rowEl.clientWidth - btn.offsetWidth) / 2;
      const calm = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
      rowEl.scrollTo({ left: Math.max(0, left), behavior: first || calm ? "auto" : "smooth" });
    }
    const root = document.getElementById("tab-" + id);
    if (root.dataset.range !== state.range || !root.childElementCount) render(id);
    store.set("tab", id);
    // 沙盤推演的網址用目前檢視（#cascade 等），其他分頁用分頁 id
    const want = hashKeep || (id === "scenario" && window.scCurrentView ? scViewHash(window.scCurrentView) : id);
    if (location.hash.slice(1) !== want) {
      try { history.replaceState(null, "", "#" + want); } catch (e) { /* 沙箱 iframe 可能不允許改網址 */ }
    }
  }

  tabBtns.forEach((b) => {
    b.addEventListener("click", () => show(b.dataset.tab));
    // 要另外下載資料的分頁（沙盤推演、鉅亨每日）：滑過或按下就先開始下載，點下去時多半已經到了
    // 沙盤推演：先下載會打開的那個檢視的資料（記住的檢視，沒有就是推演總結）
    const needsOf = (tab) => (tab === "scenario"
      ? [SC_VIEW_NEEDS[window.scCurrentView || store.get("scView", "summary")] || "scenario"].filter((k) => TAB_NEEDS[k] || k === "scenario")
      : TAB_NEEDS[tab]);
    const needs = needsOf(b.dataset.tab);
    if (needs && !needs.every(dataReady)) {
      const go = () => prefetch(needsOf(b.dataset.tab) || []);
      b.addEventListener("pointerenter", go, { once: true });
      b.addEventListener("pointerdown", go, { once: true });
      b.addEventListener("focus", go, { once: true });
    }
    b.addEventListener("keydown", (e) => {
      // 左右鍵只在同一排走：常駐鈕之間（走到哪切到哪）、面板裡的鈕之間（只移動焦點，Enter／空白鍵才切過去）
      const panelBtn = inPanel(b), group = panelBtn ? panelBtns : rowBtns;
      const d = (panelBtn ? { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 } : { ArrowRight: 1, ArrowLeft: -1 })[e.key];
      if (!d) return;
      e.preventDefault();
      const next = group[(group.indexOf(b) + d + group.length) % group.length];
      next.focus();
      if (panelBtn) return;
      viaKeyboard = true;
      show(next.dataset.tab);
    });
  });
  if (moreBtn && panel) {
    moreBtn.addEventListener("click", () => setMore(!moreOpen, false));
    moreBtn.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") {          // 往下進面板（目前的分頁在面板裡就停在它）
        e.preventDefault();
        setMore(true, false);
        (panelBtns.find((x) => x.dataset.tab === current) || panelBtns[0]).focus();
      } else if (e.key === "ArrowLeft" && rowBtns.length) {
        e.preventDefault();
        rowBtns[rowBtns.length - 1].focus();
      } else if (e.key === "ArrowRight" && rowBtns.length) {
        e.preventDefault();
        rowBtns[0].focus();
      }
    });
    // 點面板外面、按 Esc、焦點用 Tab 走出去 → 收起
    document.addEventListener("click", (e) => { if (moreOpen && !e.target.closest(".tab-more-wrap")) setMore(false, false); });
    document.addEventListener("keydown", (e) => { if (moreOpen && e.key === "Escape") { e.preventDefault(); setMore(false, true); } });
    document.addEventListener("focusin", (e) => { if (moreOpen && moreWrap && !moreWrap.contains(e.target)) setMore(false, false); });
    if (window.MutationObserver) new MutationObserver(syncMoreDot).observe(panel, { subtree: true, attributes: true, attributeFilter: ["hidden"] });
    syncMoreDot();
  }
  if (rowEl !== tabBar) {                   // 常駐分頁列橫捲時，指示條跟著（畫面座標）
    let inkTick = false;
    rowEl.addEventListener("scroll", () => { if (!inkTick) { inkTick = true; requestAnimationFrame(() => { inkTick = false; placeInk(false); }); } }, { passive: true });
  }
  window.addEventListener("hashchange", () => {
    const id = location.hash.slice(1);
    if (!id) return;
    // 網址上的 #scenario＝推演總結（分享出去的連結要打開同一個畫面）；已經在沙盤推演的其他檢視時也要切回來
    if (id === "scenario" && (current !== "scenario" || window.scCurrentView !== "summary")) {
      window.scView = "summary";
      const g = document.getElementById("tab-scenario");
      if (g) g.replaceChildren();
      show(id);
    } else if (id !== current) show(id);
  });
  // 從別的分頁跳過來（例：名詞解釋 → 事件衝擊的某個事件）：先讓 prep 寫好選擇，再強制重畫目標分頁
  window.gotoTab = (id, prep) => {
    if (prep) prep();
    const root = document.getElementById("tab-" + id);
    if (root) root.replaceChildren();
    show(id);
    window.scrollTo(0, 0);
  };

  window.addEventListener("resize", () => placeInk(false));
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => placeInk(false));
  // 字型樣式表改成不擋繪製，字型可能在 fonts.ready 之後才到：每批字型載完都重新對齊分頁指示條
  if (document.fonts && document.fonts.addEventListener) document.fonts.addEventListener("loadingdone", () => placeInk(false));

  // 市場氣候：報頭上的風險偏好代理指數（點一下回總覽）
  const CM = A.composite, climate = document.getElementById("climate");
  if (CM && climate) {
    const tone = CM.latest > 0.5 ? "up" : CM.latest < -0.5 ? "down" : "neutral";
    climate.append(h("button", { class: `climate-btn t-${tone}`, type: "button",
      title: `風險偏好代理指數 ${fmtSigned(CM.latest, 2)}（截至 ${CM.latest_at}，1995 年以來第 ${fmtNum(CM.percentile, 0)} 百分位）。點一下看總覽`,
      onclick: () => show("overview") },
      h("span", { class: "c-lab" }, "市場氣候"),
      h("span", { class: "c-state" }, CM.state),
      h("span", { class: "c-val" }, fmtSigned(CM.latest, 2)),
      sparkline(CM.values.slice(-36), { w: 72, h: 20, color: "currentColor", t0: MONTHS[MONTHS.length - 36].slice(0, 4), t1: MONTHS[MONTHS.length - 1].slice(0, 4) })));
  }

  // 報頭時間戳
  const latest = GFD.latest;      // 最新一天的收盤與重點則數（完整每日資料在鉅亨每日分頁才載入）
  // 每組時間戳包一個 <div>（dl 允許），手機上才能整組換行；年份省略（就是今年）
  const stamp = (dt, dd) => [h("div", {}, h("dt", {}, dt), h("dd", {}, dd))];
  document.getElementById("span-range").textContent = `${MONTHS[0]} → ${A.complete_end}`;
  document.getElementById("stamps").append(
    ...stamp("歷史資料", (A.fetched_at || "—").replace("T", " ").slice(5, 16)),
    ...stamp("鉅亨每日", latest ? latest.date.slice(5) : "尚未匯入"),
    ...stamp("頁面產出", GFD.built_at.replace("T", " ").slice(5, 16)));

  // 報價跑馬燈：最新一天的全部非個股報價＋台積電；內容複製一份接在後面做無縫循環
  const tape = document.getElementById("tape");
  if (latest) {
    const quotes = latest.quotes.filter((q) => !/^(美股|台股|港股)龍頭$/.test(q.group) || q.symbol === "TWS:2330:STOCK");
    const item = (q) => {
      const isBp = q.unit === "bp";
      return h("span", { class: "tape-item" },
        h("span", { class: "t-name" }, q.name),
        h("span", { class: "t-val" }, isBp ? q.close.toFixed(3) + "%" : fmtNum(q.close)),
        h("span", { class: dirClass(q.chg) }, `${arrow(q.chg)}${fmtSigned(q.chg, isBp ? 1 : 2, isBp ? "bp" : "%")}`),
        q.flag ? h("span", { class: "t-flag" }, `${Math.abs(q.z).toFixed(1)}σ`) : null,
        q.asof !== latest.date ? h("span", { class: "t-date", title: "這個市場最後一次收盤的日期" }, q.asof.slice(5)) : null);
    };
    const seq = () => h("div", { class: "tape-seq" }, quotes.map(item));
    const clone = seq();
    clone.setAttribute("aria-hidden", "true");
    const track = h("div", { class: "tape-track" }, seq(), clone);
    let paused = store.get("tapePaused", false);
    const btn = h("button", { class: "tape-btn", type: "button" });
    const setPaused = (p) => {
      paused = p;
      tape.classList.toggle("is-paused", p);
      btn.textContent = p ? "▶ 播放" : "❚❚ 暫停";
      btn.setAttribute("aria-label", p ? "播放報價跑馬燈" : "暫停報價跑馬燈");
      store.set("tapePaused", p);
    };
    btn.addEventListener("click", () => setPaused(!paused));
    tape.append(h("span", { class: "tape-date", title: "各市場最近一次已收盤的價格；日期不同的標在數字後面" }, `最新收盤・${latest.date.slice(5)}`), h("div", { class: "tape-view" }, track), btn);
    setPaused(paused);
    requestAnimationFrame(() => {
      const w = track.firstChild.getBoundingClientRect().width;
      tape.style.setProperty("--tape-dur", `${Math.max(30, Math.round(w / 55))}s`);  // 約每秒 55px
    });
    if (latest.highlights) { document.getElementById("daily-dot").hidden = false; syncMoreDot(); }   // 鉅亨每日被收進「更多」時，圓點也鏡射在「更多」上
  } else {
    tape.hidden = true;
  }

  const foot = document.getElementById("foot");
  if (GFD.public) foot.append(h("span", {}, "公開示範版：新聞只列標題與原文連結（摘要請看鉅亨網原文）；資料每天自動更新。"));
  foot.append(
    h("span", {}, "資料來源：Yahoo Finance、台灣中央銀行、世界銀行（API 與 Pink Sheet）、日本財務省、美國財政部 TIC、SEC EDGAR、FinMind、鉅亨網。"),
    h("span", {}, "紅漲綠跌為台灣行情慣例。所有統計皆為歷史樣本內描述，僅供研究參考，不構成投資建議。"),
    h("span", {}, "更新：在專案資料夾執行 python3 gfd.py all（歷史資料超過 7 天才會重抓）。"));

  if (location.hash.slice(1) === "scenario") window.scView = "summary";   // 網址指定 #scenario＝推演總結
  show(location.hash.slice(1) || store.get("tab", "overview"));

  // 「回到本頁目錄」浮動鈕：捲過目錄很遠才出現（長分頁在手機上動輒上萬像素）
  const tocTop = h("button", { class: "toc-top off", type: "button", "aria-label": "回到本頁目錄", tabindex: -1 }, "↑ 本頁目錄");
  document.body.append(tocTop);
  // 有檢視切換的分頁（沙盤推演），目錄在目前的檢視容器裡
  const currentToc = () => { const r = document.getElementById("tab-" + current); return r && r.querySelector(":scope > .toc, :scope > .view-root > .toc"); };
  tocTop.addEventListener("click", () => { const t = currentToc(); if (t) jumpTo(t, false); });
  let tocTick = false;
  const syncTocTop = () => {
    tocTick = false;
    const t = currentToc();
    const on = !!t && t.getBoundingClientRect().bottom < -innerHeight * 0.8;
    tocTop.classList.toggle("off", !on);
    tocTop.tabIndex = on ? 0 : -1;
  };
  window.addEventListener("scroll", () => { if (!tocTick) { tocTick = true; requestAnimationFrame(syncTocTop); } }, { passive: true });

  // 觸控裝置沒有「滑鼠停留」：有 title 說明的文字（不是按鈕）點一下就用提示框顯示，再點一次或捲動就收起
  let tipFor = null;
  document.addEventListener("click", (e) => {
    if (!(window.matchMedia && matchMedia("(hover: none)").matches)) return;
    const el = e.target.closest("[title]");
    const usable = el && el.title && !el.closest("button, a, input, select, label, [role=button], .tape-track, svg");
    if (!usable || tipFor === el) { if (tipFor) { hideTip(); tipFor = null; } return; }
    const r = el.getBoundingClientRect();
    showTip(`<div class="tip-note">${esc(el.title)}</div>`, r.left, r.bottom - 6);
    // 上方放得下就放在文字上方，不要蓋住下面的數字（例如 KPI 名稱下面就是收盤價）
    const tb = tipEl.getBoundingClientRect();
    if (r.top - tb.height - 6 >= 8) tipEl.style.top = `${r.top - tb.height - 6}px`;
    tipFor = el;
  });
  window.addEventListener("scroll", () => { if (tipFor) { hideTip(); tipFor = null; } }, { passive: true });

  // 公開版：頁面畫好、瀏覽器閒下來之後，在背景先下載幾個分頁的資料（事件衝擊、訊號劇本、沙盤推演、最新一天每日，gzip 後約 450 KB），之後切過去就不用等。
  // 完整日線與全部每日（較大、較少用）不預先下載；省流量模式或 2G／3G 連線也不預先下載。
  const conn = navigator.connection;
  const frugal = conn && (conn.saveData || /(^|-)(2g|3g)$/.test(conn.effectiveType || ""));
  const remote = Object.values(TAB_NEEDS).flat().filter((k) => LAZY[k] && LAZY[k][0] !== "#");
  if (remote.length && !frugal) {
    const idle = window.requestIdleCallback || ((fn) => setTimeout(fn, 1500));
    const warm = () => idle(() => prefetch(remote), { timeout: 4000 });
    if (document.readyState === "complete") warm(); else window.addEventListener("load", warm, { once: true });
  }
})();
