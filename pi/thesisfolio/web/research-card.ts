// thesisfolio research memory panel card for Pi Web (self-contained, no imports; sandboxed frame, no network).
type Props = {
  dueTheses?: any[];
  duePredictions?: any[];
  theses?: any[];
  events?: any[];
  updated?: string;
  error?: string;
};
type Card = {
  el: HTMLElement;
  props: Props | (() => Props);
  send(message: unknown): void;
  theme?: Record<string, string>;
};

const CSS = `
.rs { display: flex; flex-direction: column; gap: 8px; font-size: 13px; color: var(--text, #ddd); }
.rs-head { display: flex; align-items: center; gap: 8px; }
.rs-title { font-weight: 600; font-size: 14px; }
.rs-meta { color: var(--text-muted, #999); font-size: 11px; flex: 1; }
.rs button { font: inherit; font-size: 12px; color: var(--text, #ddd); background: var(--bg-panel, #1a1a1a); border: 1px solid var(--border, #333); border-radius: 6px; padding: 3px 8px; cursor: pointer; }
.rs button:hover { border-color: var(--accent, #6cf); }
.rs .err { color: #e5484d; font-size: 12px; }
.rs .sec { color: var(--text-muted, #999); font-size: 11px; margin-top: 4px; }
.rs .row { padding: 4px 0; border-bottom: 1px solid var(--border, #333); }
.rs .id { color: var(--accent, #6cf); font-family: monospace; margin-right: 4px; }
.rs .empty { color: var(--text-muted, #999); padding: 4px 0; }
`;

export default function researchCard(card: Card) {
  const getProps = (): Props => (typeof card.props === "function" ? card.props() : card.props) || {};
  const el = card.el;
  el.innerHTML = `<style>${CSS}</style><div class="rs">
    <div class="rs-head"><span class="rs-title">研究记忆</span><span class="rs-meta" data-k="meta"></span>
      <button data-act="refresh">刷新</button></div>
    <div data-k="err" class="err"></div>
    <div data-k="body"></div>
  </div>`;
  const q = (k: string) => el.querySelector(`[data-k="${k}"]`) as HTMLElement;
  const esc = (s: unknown) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c] as string));

  function render() {
    const p = getProps();
    const dueT = p.dueTheses || [], dueP = p.duePredictions || [], theses = p.theses || [], events = p.events || [];
    q("meta").textContent = (p.updated ? `更新 ${p.updated}` : "加载中…") +
      ` · 待复查 ${dueT.length} · 到期预测 ${dueP.length} · 活跃观点 ${theses.length} · 事件 ${events.length}`;
    q("err").textContent = p.error ? `错误：${p.error}` : "";
    let html = "";
    html += `<div class="sec">待复查 / 到期</div>`;
    if (!dueT.length && !dueP.length) html += `<div class="empty">暂无到期项</div>`;
    for (const t of dueT) html += `<div class="row"><span class="id">${esc(t.id)}</span>${esc(t.title)} <button data-analyze="${esc(t.title)}">分析</button></div>`;
    for (const x of dueP) html += `<div class="row"><span class="id">${esc(x.id)}</span>${esc(x.symbol)} ${esc(x.direction)} 到期 ${esc(x.expiry)}</div>`;
    html += `<div class="sec">活跃观点</div>`;
    if (!theses.length) html += `<div class="empty">还没有观点，在对话里让 AI 记录一条可证伪观点</div>`;
    for (const t of theses) html += `<div class="row"><span class="id">${esc(t.id)}</span>${esc(t.symbol || "")} ${esc(t.title)} <span class="rs-meta">置信度 ${esc(t.confidence ?? "-")}</span> <button data-analyze="${esc(t.title)}">分析</button></div>`;
    html += `<div class="sec">近期事件</div>`;
    if (!events.length) html += `<div class="empty">暂无事件</div>`;
    for (const e of events.slice(0, 15)) html += `<div class="row"><span class="id">${esc(e.id)}</span>${esc(e.title)} <span class="rs-meta">${esc(e.status)}</span></div>`;
    q("body").innerHTML = html;
  }

  el.addEventListener("click", (ev) => {
    const t = (ev.target as HTMLElement).closest("[data-act],[data-analyze]") as HTMLElement | null;
    if (!t) return;
    if (t.dataset.act === "refresh") card.send({ type: "refresh" });
    else if (t.dataset.analyze) card.send({ type: "analyze", topic: t.dataset.analyze });
  });

  render();
  return { update() { render(); }, dispose() {} };
}
