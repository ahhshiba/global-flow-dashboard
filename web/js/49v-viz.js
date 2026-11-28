/* S3 沙盤推演圖表輔助（2026-11-28）。
   只把頁面已經有的數字換一種畫法（純 SVG，沿用 10-core.js 的 sv／linTicks／showTip／mount／moreBox），不新增任何統計量、不改任何數字；
   圖上與提示框的數值一律由呼叫端用原表同一個格式化函式產生（這裡只負責畫）。
   檔名 49v- 是為了排在 50-chains.js 之前（gfd/build.py 依檔名排序組 JS；函式宣告本來就會提升，排前面只是保險）。

   scvFrame ：每張圖的外框，順序固定＝怎麼讀（上）→ 圖 → 圖例 → 看到什麼 → 看數字（點開；原本的表照舊放這裡）。data-viz 是測試與稽核用的定位屬性。
   scvChart ：一列一個項目的「點＋範圍」圖（點圖、啞鈴、範圍條、橫條都用這一個函式，見 scvRows）；寬度跟著容器重畫。
   scvLegend：圖例（≥ 2 個系列一定有；形狀＋顏色，不單靠顏色）。 */

// 字寬估計（中日韓字約一個字號寬、英數約 0.58）：標籤放不下時截短，完整名稱在提示框
const scvTextW = (s, fs = 11.5) => { let w = 0; for (const ch of String(s)) w += ch.charCodeAt(0) > 255 ? fs : fs * 0.58; return w; };
function scvFit(s, maxW, fs = 11.5) {
  s = String(s);
  if (scvTextW(s, fs) <= maxW) return s;
  let out = "";
  for (const ch of s) { if (scvTextW(out + ch + "…", fs) > maxW) break; out += ch; }
  return out + "…";
}

// 標記：dot 實心圓、ring 空心圓、diamond 菱形、tick 直線；2px 表面色外圈讓重疊時還分得開（paint-order 讓外圈畫在底下，不吃掉標記本身）
function scvMark(g, shape, x, y, color, r = 5) {
  if (shape === "tick") g.append(sv("rect", { x: x - 1.5, y: y - r - 3, width: 3, height: 2 * r + 6, rx: 1, style: `fill:${color}` }));
  else if (shape === "diamond") {
    const d = r * 1.3;
    g.append(sv("path", { d: `M${x},${y - d}L${x + d},${y}L${x},${y + d}L${x - d},${y}Z`, style: `fill:${color};stroke:var(--surface);stroke-width:3;paint-order:stroke;stroke-linejoin:round` }));
  } else if (shape === "ring") g.append(sv("circle", { cx: x, cy: y, r, style: `fill:var(--surface);stroke:${color};stroke-width:2.2` }));
  else g.append(sv("circle", { cx: x, cy: y, r, style: `fill:${color};stroke:var(--surface);stroke-width:3;paint-order:stroke` }));
}

/* 一列一個項目的圖。o：
   rows   [{ head:"組標題" } | { label, val?, bands?:[{lo,hi,color,h?,base?}], dots?:[{v,key|shape,color,r?,z?}], stem?:bool, tip():html, aria, nodata?:"尚無資料" }]
   series { key:{ name, color, shape } }（dots 用 key 查形狀與顏色）
   domain [最小,最大]（會取整到好看的刻度、兩端各留 3% 空；exact:true 照原樣；nopad:true 不留空＝從 0 長出來的橫條用）、fmt(v)＝刻度文字、axisTitle＝橫軸說明、refs:[{x,label,rows?:[i0,i1]}]＝垂直參考線
   labelW 標籤欄寬、rightW 右側數值欄寬（窄螢幕＝手機：標籤改放在條的上面、數值靠右同一行，不截字）、rowH 列高、aria＝整張圖的文字說明 */
function scvRows(host, o) {
  const W = Math.max(280, host.clientWidth || 600), fs = 11.5;
  const stacked = W < (o.stackBelow || 520);
  const labW = stacked ? 0 : Math.min(o.labelW || 150, Math.round(W * 0.32));
  const rightW = stacked ? 0 : (o.rightW || 0);
  const padL = labW ? labW + 10 : 8, padR = rightW ? rightW + 10 : 12;
  const pw = Math.max(120, W - padL - padR);
  const pad = o.exact || o.nopad ? 0 : (o.domain[1] - o.domain[0]) * 0.03;          // 兩端各留一點空，點才不會貼在軸線上
  const t = linTicks(o.domain[0] - pad, o.domain[1] + pad, Math.max(2, Math.min(8, Math.floor(pw / 78))));
  const x0 = o.exact ? o.domain[0] : t.min, x1 = o.exact ? o.domain[1] : t.max;
  const ticks = (o.ticks || t.ticks).filter((v) => v >= x0 - 1e-9 && v <= x1 + 1e-9);
  const X = (v) => padL + (Math.min(x1, Math.max(x0, v)) - x0) / ((x1 - x0) || 1) * pw;
  const rowH = stacked ? (o.rowHStacked || 38) : (o.rowH || 26), headH = 26;
  const topH = (o.refs || []).some((r) => r.label) ? 26 : 8;
  let y = topH;
  const pos = o.rows.map((r) => { const hh = r.head != null ? headH : rowH; const p = { y0: y, h: hh, cy: r.head != null ? y + hh / 2 : (stacked ? y + 15 + (rowH - 15) / 2 : y + hh / 2) }; y += hh; return p; });
  const bodyEnd = y, axisH = 22 + (o.axisTitle ? 16 : 0), H = bodyEnd + axisH + 2;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", "aria-label": o.aria || "圖表" });
  // 格線（實線、很淡）與刻度
  for (const v of ticks) {
    svg.append(sv("line", { x1: X(v), x2: X(v), y1: topH - 2, y2: bodyEnd, style: "stroke:var(--grid);stroke-width:1" }));
    const tx = X(v);
    svg.append(sv("text", { x: tx, y: bodyEnd + 15, "text-anchor": tx > W - 16 ? "end" : tx < padL + 4 && padL > 20 ? "start" : "middle", class: "scv-xt" }, o.fmt ? o.fmt(v) : String(v)));
  }
  if (o.axisTitle) svg.append(sv("text", { x: padL + pw / 2, y: bodyEnd + 32, "text-anchor": "middle", class: "scv-axt" }, o.axisTitle));
  svg.append(sv("line", { x1: padL, x2: padL + pw, y1: bodyEnd, y2: bodyEnd, style: "stroke:var(--line-strong);stroke-width:1" }));
  // 參考線（例：0＝和平常一樣、50%＝理想值）
  for (const r of o.refs || []) {
    const ya = r.rows ? pos[r.rows[0]].y0 : topH - 2, yb = r.rows ? pos[r.rows[1]].y0 + pos[r.rows[1]].h : bodyEnd;
    svg.append(sv("line", { x1: X(r.x), x2: X(r.x), y1: ya, y2: yb, style: "stroke:var(--ink-2);stroke-width:1.5" }));
    if (r.label && !r.rows) {
      const rx = X(r.x);
      svg.append(sv("text", { x: rx, y: 14, "text-anchor": rx > W * 0.72 ? "end" : rx < W * 0.28 ? "start" : "middle", class: "scv-ref" }, r.label));
    }
  }
  const SER = o.series || {};
  o.rows.forEach((r, i) => {
    const p = pos[i];
    if (r.head != null) {
      svg.append(sv("text", { x: 0, y: p.cy + 4, class: "scv-head" }, r.head));
      return;
    }
    const bg = sv("rect", { x: 0, y: p.y0, width: W, height: p.h, rx: 4, class: "scv-bg", style: "fill:var(--accent-soft)", opacity: 0 });
    svg.append(bg);
    if (stacked) {
      svg.append(sv("text", { x: 2, y: p.y0 + 11, class: "lbl" }, scvFit(r.label, W - 4 - (r.val ? scvTextW(r.val, 12) + 10 : 0))));
      if (r.val) svg.append(sv("text", { x: W - 2, y: p.y0 + 11, "text-anchor": "end", class: "scv-val" }, r.val));
    } else {
      svg.append(sv("text", { x: 2, y: p.cy + 4, class: "lbl" }, scvFit(r.label, labW - 2)));
      if (r.val) svg.append(sv("text", { x: W - 2, y: p.cy + 4, "text-anchor": "end", class: "scv-val" }, r.val));
    }
    svg.append(sv("line", { x1: padL, x2: padL + pw, y1: p.cy, y2: p.cy, style: "stroke:var(--grid);stroke-width:1" }));
    if (r.nodata) {
      svg.append(sv("text", { x: padL + 6, y: p.cy + 4, class: "scv-nodata" }, `—　${r.nodata}`));
    } else {
      for (const b of r.bands || []) {
        if (!fin(b.lo) || !fin(b.hi)) continue;
        const bh = b.h || 10, xa = X(Math.min(b.lo, b.hi)), xb = X(Math.max(b.lo, b.hi)), w = Math.max(2, xb - xa);
        if (b.outline) {                                                  // 空心框（表面色填滿、框用系列色）：和實心橫條用形狀分得開，不靠相近的兩個淺色
          svg.append(sv("rect", { x: xa + 1, y: p.cy - bh / 2 + 1, width: Math.max(2, w - 2), height: bh - 2, rx: Math.min(4, bh / 2), style: `fill:var(--surface);stroke:${b.color};stroke-width:2` }));
        } else {
          svg.append(sv("rect", { x: xa, y: p.cy - bh / 2, width: w, height: bh, rx: Math.min(4, bh / 2), style: `fill:${b.color}` }));
          if (b.base) svg.append(sv("rect", { x: xa, y: p.cy - bh / 2, width: Math.min(5, w), height: bh, style: `fill:${b.color}` }));   // 從 0 長出來的橫條：基線那端是方的
        }
      }
      const dots = (r.dots || []).filter((d) => fin(d.v));
      if (r.stem && dots.length > 1) {
        const vs = dots.map((d) => d.v);
        svg.append(sv("line", { x1: X(Math.min(...vs)), x2: X(Math.max(...vs)), y1: p.cy, y2: p.cy, style: "stroke:var(--line-strong);stroke-width:2;stroke-linecap:round" }));
      }
      for (const d of dots.map((d, k) => [d, k]).sort((a, b) => (a[0].z || 0) - (b[0].z || 0) || a[1] - b[1]).map((a) => a[0])) {
        const s = SER[d.key] || {};
        scvMark(svg, d.shape || s.shape || "dot", X(d.v), p.cy, d.color || s.color || "var(--accent)", d.r || 5);
      }
    }
    const hit = sv("rect", { x: 0, y: p.y0, width: W, height: p.h, class: "hit", tabindex: 0, role: "img", "aria-label": r.aria || r.label });
    const show = (cx, cy) => { bg.setAttribute("opacity", 1); showTip(r.tip ? r.tip() : `<div class="tip-h">${esc(r.label)}</div>`, cx, cy); };
    const off = () => { bg.setAttribute("opacity", 0); hideTip(); };
    hit.addEventListener("pointermove", (e) => show(e.clientX, e.clientY));
    hit.addEventListener("pointerdown", (e) => show(e.clientX, e.clientY));
    hit.addEventListener("pointerleave", off);
    hit.addEventListener("focus", () => { const b = hit.getBoundingClientRect(); show(b.left + Math.min(b.width, 260), b.top + b.height); });
    hit.addEventListener("blur", off);
    svg.append(hit);
  });
  host.replaceChildren(svg);
}
function scvChart(o) {
  const host = h("div", { class: "chart scv-chart" });
  mount(host, () => scvRows(host, o));
  return host;
}

// 圖例：形狀＋顏色＋名稱（文字用文字色，顏色只放在小標記上）
function scvLegend(items) {
  return h("div", { class: "scv-legend", role: "group", "aria-label": "圖例" }, items.map((it) =>
    h("span", { class: "scv-lg" }, h("i", { class: `scv-sw scv-${it.shape || "dot"}`, style: `--c:${it.color}`, "aria-hidden": "true" }), it.name)));
}

// 每張圖的外框：怎麼讀（上）→ 圖 → 圖例 → 看到什麼 → 看數字（點開）。read／see 可以是字串或節點陣列
function scvFrame({ id, read, see, legend, charts, num, numLabel = "看數字", sub }) {
  return h("figure", { class: "scv", "data-viz": id },
    sub ? h("h4", { class: "sub-h scv-sub" }, sub) : null,
    read ? h("p", { class: "scv-read" }, h("b", {}, "怎麼讀這張圖："), read) : null,
    ...charts,
    legend && legend.length ? scvLegend(legend) : null,
    see ? h("p", { class: "scv-see" }, h("b", {}, "看到什麼："), see) : null,
    num && num.length ? moreBox(numLabel, ...num) : null);
}

// 提示框一列（值在前、名稱在後；形狀以顏色小方塊代表）
const scvTip = (title, rows, note) => `<div class="tip-h">${esc(title)}</div>`
  + rows.filter(Boolean).map(([c, name, val]) => tipRow(c || "var(--muted)", name, val)).join("")
  + (note ? `<div class="tip-note">${esc(note)}</div>` : "");
