// thesisfolio watchlist panel card for Pi Web (self-contained, no imports; sandboxed frame, no network).
type QuoteRow = { code?: string; name?: string; price?: number; change_pct?: number; change?: number; source?: string; time?: string };
type Props = { rows?: QuoteRow[]; updated?: string; error?: string };
type Card = {
  el: HTMLElement;
  props: Props | (() => Props);
  send(message: unknown): void;
  theme?: Record<string, string>;
};

const CSS = `
.wl { display: flex; flex-direction: column; gap: 8px; font-size: 13px; color: var(--text, #ddd); }
.wl-head { display: flex; align-items: center; gap: 8px; }
.wl-title { font-weight: 600; font-size: 14px; }
.wl-meta { color: var(--text-muted, #999); font-size: 11px; flex: 1; }
.wl table { width: 100%; border-collapse: collapse; }
.wl th, .wl td { padding: 4px 6px; border-bottom: 1px solid var(--border, #333); text-align: right; white-space: nowrap; }
.wl th:first-child, .wl td:first-child { text-align: left; }
.wl th { color: var(--text-muted, #999); font-weight: 500; font-size: 11px; }
.wl .up { color: #e5484d; }
.wl .down { color: #30a46c; }
.wl .flat { color: var(--text-muted, #999); }
.wl input { background: var(--bg, #111); color: var(--text, #ddd); border: 1px solid var(--border, #333); border-radius: 6px; padding: 4px 8px; font: inherit; flex: 1; min-width: 80px; }
.wl button { font: inherit; font-size: 12px; color: var(--text, #ddd); background: var(--bg-panel, #1a1a1a); border: 1px solid var(--border, #333); border-radius: 6px; padding: 3px 8px; cursor: pointer; }
.wl button:hover { border-color: var(--accent, #6cf); }
.wl .err { color: #e5484d; font-size: 12px; }
.wl .empty { color: var(--text-muted, #999); padding: 8px 0; }
`;

export default function watchlistCard(card: Card) {
  const getProps = (): Props => (typeof card.props === "function" ? card.props() : card.props) || {};
  const el = card.el;
  el.innerHTML = `<style>${CSS}</style><div class="wl">
    <div class="wl-head"><span class="wl-title">自选行情</span><span class="wl-meta" data-k="meta"></span>
      <button data-act="refresh">刷新</button></div>
    <div data-k="err" class="err"></div>
    <div data-k="table"></div>
    <div class="wl-head"><input data-k="input" placeholder="输入代码：600519 / 000300 / RB0，多个用逗号分隔" />
      <button data-act="add">添加</button></div>
  </div>`;
  const q = (k: string) => el.querySelector(`[data-k="${k}"]`) as HTMLElement;
  const esc = (s: unknown) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c] as string));

  function clsOf(v?: number) { if (v == null || !isFinite(v)) return "flat"; return v > 0 ? "up" : v < 0 ? "down" : "flat"; }
  function fmt(v?: number) { return v == null || !isFinite(v) ? "-" : (Math.abs(v) >= 1000 ? v.toFixed(1) : v.toFixed(2)); }

  function render() {
    const p = getProps();
    q("meta").textContent = p.updated ? `更新 ${p.updated}` : "加载中…";
    q("err").textContent = p.error ? `错误：${p.error}` : "";
    const rows = p.rows || [];
    if (!rows.length) { q("table").innerHTML = `<div class="empty">还没有自选，输入代码添加（如 600519 贵州茅台 / 000300 沪深300 / RB0 螺纹钢）</div>`; return; }
    q("table").innerHTML = `<table><thead><tr><th>代码</th><th>名称</th><th>最新</th><th>涨跌幅</th><th></th></tr></thead><tbody>` +
      rows.map((r) => `<tr><td>${esc(r.code)}</td><td>${esc(r.name || "")}</td><td>${fmt(r.price)}</td>
        <td class="${clsOf(r.change_pct)}">${r.change_pct == null ? "-" : (r.change_pct > 0 ? "+" : "") + r.change_pct.toFixed(2) + "%"}</td>
        <td><button data-analyze="${esc(r.code)}">分析</button> <button data-remove="${esc(r.code)}">删</button></td></tr>`).join("") +
      `</tbody></table>`;
  }

  const add = () => {
    const v = (q("input") as HTMLInputElement).value.trim();
    if (!v) return;
    for (const code of v.split(/[,，\s]+/).filter(Boolean)) card.send({ type: "add", code });
    (q("input") as HTMLInputElement).value = "";
    card.send({ type: "refresh" });
  };

  el.addEventListener("click", (ev) => {
    const t = (ev.target as HTMLElement).closest("[data-act],[data-remove],[data-analyze]") as HTMLElement | null;
    if (!t) return;
    if (t.dataset.act === "refresh") card.send({ type: "refresh" });
    else if (t.dataset.act === "add") add();
    else if (t.dataset.remove) { card.send({ type: "remove", code: t.dataset.remove }); }
    else if (t.dataset.analyze) { card.send({ type: "analyze", code: t.dataset.analyze }); }
  });
  el.addEventListener("keydown", (ev) => {
    if ((ev.target as HTMLElement).getAttribute("data-k") === "input" && (ev as KeyboardEvent).key === "Enter") add();
  });

  render();
  return { update() { render(); }, dispose() {} };
}
