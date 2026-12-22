// thesisfolio data lake panel card for Pi Web (self-contained, no imports).
type Row = { market?: string; symbol?: string; exchange?: string; interval?: string; count?: number; start?: string; end?: string; source?: string };
type Props = { rows?: Row[]; total?: number; totalRows?: number; running?: string; message?: string; updated?: string };
type Card = { el: HTMLElement; props: Props | (() => Props); send(message: unknown): void };

const CSS = `
.dp { display: flex; flex-direction: column; gap: 8px; font-size: 13px; color: var(--text, #ddd); }
.dp-head { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.dp-title { font-weight: 600; font-size: 14px; }
.dp-meta { color: var(--text-muted, #999); font-size: 11px; flex: 1; }
.dp button { font: inherit; font-size: 12px; color: var(--text, #ddd); background: var(--bg-panel, #1a1a1a); border: 1px solid var(--border, #333); border-radius: 6px; padding: 3px 8px; cursor: pointer; }
.dp button:hover { border-color: var(--accent, #6cf); }
.dp table { width: 100%; border-collapse: collapse; font-size: 12px; }
.dp th, .dp td { padding: 3px 5px; border-bottom: 1px solid var(--border, #333); text-align: left; white-space: nowrap; }
.dp th { color: var(--text-muted, #999); font-weight: 500; font-size: 11px; }
.dp td.num { text-align: right; }
.dp .msg { font-size: 12px; color: var(--text-muted, #999); word-break: break-all; }
`;

export default function dataCard(card: Card) {
  const getProps = (): Props => (typeof card.props === "function" ? card.props() : card.props) || {};
  const el = card.el;
  el.innerHTML = `<style>${CSS}</style><div class="dp">
    <div class="dp-head"><span class="dp-title">数据湖（Parquet）</span><span class="dp-meta" data-k="meta"></span></div>
    <div class="dp-head">
      <button data-act="wizard">打开数据导入向导</button>
      <button data-act="update">增量更新全部</button>
      <button data-act="refresh">刷新</button>
    </div>
    <div class="msg" data-k="msg"></div>
    <div data-k="table"></div>
  </div>`;
  const q = (k: string) => el.querySelector(`[data-k="${k}"]`) as HTMLElement;
  const esc = (s: unknown) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c] as string));

  function render() {
    const p = getProps();
    q("meta").textContent = `${p.total ?? 0} 个数据集 / ${(p.totalRows ?? 0).toLocaleString()} 行` + (p.updated ? ` · 更新 ${p.updated}` : "");
    q("msg").textContent = p.running ? `运行中：${p.running}…` : (p.message || "");
    const rows = p.rows || [];
    if (!rows.length) { q("table").innerHTML = `<div class="msg">还没有数据。点击「打开数据导入向导」选择市场/品种下载（AKShare，免 Key）。</div>`; return; }
    q("table").innerHTML = `<table><thead><tr><th>市场</th><th>代码</th><th>交易所</th><th>周期</th><th>行数</th><th>起始</th><th>截止</th></tr></thead><tbody>` +
      rows.map((r) => `<tr><td>${esc(r.market)}</td><td>${esc(r.symbol)}</td><td>${esc(r.exchange)}</td><td>${esc(r.interval)}</td>
        <td class="num">${esc(r.count)}</td><td>${esc((r.start || "").slice(0, 10))}</td><td>${esc((r.end || "").slice(0, 10))}</td></tr>`).join("") +
      `</tbody></table>`;
  }

  el.addEventListener("click", (ev) => {
    const t = (ev.target as HTMLElement).closest("[data-act]") as HTMLElement | null;
    if (t?.dataset.act) card.send({ type: t.dataset.act });
  });

  render();
  return { update() { render(); }, dispose() {} };
}
