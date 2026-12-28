// thesisfolio workbench panel card for Pi Web (self-contained; sandboxed iframe; no imports/network).
type Props = {
  tab?: string;
  title?: string;
  data?: any;
  detail?: any;
  kline?: any;
  updated?: string;
  error?: string;
  loading?: boolean;
};
type Card = {
  el: HTMLElement;
  props: Props | (() => Props);
  send(message: unknown): void;
  theme?: Record<string, string>;
};

const TAB_TITLES: Record<string, string> = {
  today: "今日", watchlist: "自选", research: "研究", notes: "交易笔记",
  news: "新闻", review: "复盘", data: "数据",
};

const CSS = `
.wb { display:flex; flex-direction:column; gap:10px; font-size:13px; color:var(--text,#1f1b16); padding:2px 0 12px; }
.wb-head { display:flex; align-items:center; gap:8px; padding-bottom:8px; border-bottom:1px solid var(--border,#e6dfd2); }
.wb-title { font-size:18px; font-weight:700; letter-spacing:.5px; }
.wb-meta { color:var(--text-muted,#8a8175); font-size:11px; flex:1; }
.wb button { font:inherit; font-size:12px; color:var(--text,#1f1b16); background:var(--bg-panel,#fbf8f2); border:1px solid var(--border,#e6dfd2); border-radius:8px; padding:4px 9px; cursor:pointer; }
.wb button:hover { border-color:var(--accent,#b85c38); }
.wb button.primary { background:var(--accent,#b85c38); color:#fff; border-color:var(--accent,#b85c38); }
.wb input, .wb select { font:inherit; font-size:12px; color:var(--text,#1f1b16); background:var(--bg,#f6f1e7); border:1px solid var(--border,#e6dfd2); border-radius:8px; padding:5px 8px; min-width:60px; box-sizing:border-box; }
.wb input:focus, .wb select:focus { outline:none; border-color:var(--accent,#b85c38); }
.wb .row { display:flex; align-items:center; gap:6px; flex-wrap:wrap; }
.wb .grow { flex:1; min-width:120px; }
.wb .muted { color:var(--text-muted,#8a8175); font-size:11px; }
.wb .section { font-size:11px; color:var(--text-muted,#8a8175); letter-spacing:.4px; margin-top:4px; display:flex; align-items:center; gap:6px; }
.wb .section b { color:var(--text,#1f1b16); font-size:12px; font-weight:600; letter-spacing:0; }
.wb .carousel { display:flex; gap:8px; overflow-x:auto; padding:2px 0 6px; scroll-snap-type:x proximity; }
.wb .mcard { min-width:112px; max-width:140px; flex:0 0 auto; scroll-snap-align:start; border:1px solid var(--border,#e6dfd2); border-radius:12px; padding:9px 10px; background:var(--bg-panel,#fbf8f2); display:flex; flex-direction:column; gap:2px; }
.wb .mcard .nm { font-size:12px; font-weight:600; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.wb .mcard .px { font-size:15px; font-variant-numeric:tabular-nums; }
.wb .mcard .pct { font-size:12px; font-variant-numeric:tabular-nums; }
.wb .mcard .spark { height:20px; margin-top:2px; }
.wb .mcard .acts { display:flex; gap:4px; margin-top:4px; }
.wb .mcard button { font-size:10px; padding:2px 5px; border-radius:6px; }
.wb .up { color:#d94b3d; }
.wb .down { color:#2e9e6a; }
.wb .flat { color:var(--text-muted,#8a8175); }
.wb .card { border:1px solid var(--border,#e6dfd2); border-radius:12px; padding:10px 12px; background:var(--bg-panel,#fbf8f2); display:flex; flex-direction:column; gap:5px; }
.wb .card .top { display:flex; align-items:center; gap:6px; }
.wb .pill { display:inline-block; font-size:10px; padding:1px 7px; border-radius:999px; border:1px solid var(--border,#e6dfd2); background:var(--bg,#f6f1e7); color:var(--text-muted,#8a8175); white-space:nowrap; }
.wb .pill.event { color:#8a5a12; background:#f7ecd2; border-color:#ecd9ad; }
.wb .pill.thesis { color:#35528a; background:#e9eef9; border-color:#ccd8ee; }
.wb .pill.review { color:#236b4a; background:#e4f2ea; border-color:#bfe0cf; }
.wb .pill.news { color:#5d554a; }
.wb .pill.warn { color:#9a4b2a; background:#fbe9df; border-color:#efc9b6; }
.wb .card .ttl { font-size:13px; font-weight:600; line-height:1.35; }
.wb .card .body { font-size:12px; color:var(--text-muted,#5d554a); line-height:1.45; white-space:pre-wrap; word-break:break-word; }
.wb .card .link { font-size:12px; color:var(--accent,#b85c38); cursor:pointer; align-self:flex-start; }
.wb .timeline { display:flex; flex-direction:column; gap:8px; }
.wb .empty { color:var(--text-muted,#8a8175); font-size:12px; padding:12px 4px; text-align:center; }
.wb .err { color:#c0392b; font-size:12px; }
.wb .table { width:100%; border-collapse:collapse; font-size:12px; }
.wb .table th, .wb .table td { padding:4px 5px; border-bottom:1px solid var(--border,#e6dfd2); text-align:left; white-space:nowrap; }
.wb .table th { color:var(--text-muted,#8a8175); font-weight:500; font-size:11px; }
.wb .table td.num { text-align:right; font-variant-numeric:tabular-nums; }
.wb .stats { display:grid; grid-template-columns:repeat(auto-fit,minmax(90px,1fr)); gap:8px; }
.wb .stat { border:1px solid var(--border,#e6dfd2); border-radius:10px; padding:8px 10px; background:var(--bg-panel,#fbf8f2); }
.wb .stat .v { font-size:18px; font-weight:700; font-variant-numeric:tabular-nums; }
.wb .stat .k { font-size:10px; color:var(--text-muted,#8a8175); }
.wb .kline-box { border:1px solid var(--border,#e6dfd2); border-radius:12px; padding:10px; background:var(--bg-panel,#fbf8f2); }
.wb .kline-box svg { width:100%; height:auto; display:block; }
.wb pre { white-space:pre-wrap; word-break:break-word; font-size:11px; background:var(--bg,#f6f1e7); border:1px solid var(--border,#e6dfd2); border-radius:8px; padding:8px; max-height:260px; overflow:auto; }
.wb .chips { display:flex; gap:5px; flex-wrap:wrap; }
.wb .chip { font-size:11px; padding:3px 8px; border:1px solid var(--border,#e6dfd2); border-radius:999px; cursor:pointer; background:var(--bg-panel,#fbf8f2); }
.wb .chip.on { background:var(--accent,#b85c38); color:#fff; border-color:var(--accent,#b85c38); }
.wb .quick { display:flex; gap:6px; flex-wrap:wrap; }
.wb .quick input { flex:1; min-width:140px; }
.wb .hover-tip { position:relative; }
`;

export default function workbenchCard(card: Card) {
  const getProps = (): Props => (typeof card.props === "function" ? card.props() : card.props) || {};
  const el = card.el;
  el.innerHTML = `<style>${CSS}</style><div class="wb" data-k="root"></div>`;
  const root = () => el.querySelector('[data-k="root"]') as HTMLElement;
  const esc = (s: unknown) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c] as string));
  const fmt = (v: any, d = 2) => (v == null || !isFinite(Number(v)) ? "-" : Number(v).toFixed(d));
  const pctTxt = (v: any) => (v == null || !isFinite(Number(v)) ? "-" : `${Number(v) > 0 ? "+" : ""}${Number(v).toFixed(2)}%`);
  const pctCls = (v: any) => (v == null || !isFinite(Number(v)) || Number(v) === 0 ? "flat" : Number(v) > 0 ? "up" : "down");
  const timeShort = (s: any) => {
    const t = String(s || "");
    if (!t) return "";
    const m = t.match(/^\d{4}-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/);
    return m ? (m[3] ? `${m[1]}-${m[2]} ${m[3]}:${m[4]}` : `${m[1]}-${m[2]}`) : t.slice(0, 16);
  };

  let watchFilter = "all";
  let watchQuery = "";
  let watchDraft = "";
  let noteDraft = "";
  let noteKind = "note";
  let newsQuery = "";
  let researchQuery = "";
  let focusKey = "";

  function sparkSvg(vals: any[], w = 84, h = 20): string {
    if (!vals || vals.length < 2) return "";
    const nums = vals.map(Number).filter((x) => isFinite(x));
    if (nums.length < 2) return "";
    const mn = Math.min(...nums), mx = Math.max(...nums), span = mx - mn || 1;
    const pts = nums.map((v, i) => `${(i / (nums.length - 1)) * w},${h - ((v - mn) / span) * (h - 3) - 1.5}`).join(" ");
    const cls = nums[nums.length - 1] >= nums[0] ? "up" : "down";
    return `<svg class="spark ${cls}" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><polyline fill="none" stroke="currentColor" stroke-width="1.5" points="${pts}"/></svg>`;
  }

  function candleSvg(bars: any[]): string {
    const list = (bars || []).slice(-120);
    if (!list.length) return `<div class="empty">数据湖没有该标的 K 线；请先在「数据」tab 导入数据。</div>`;
    const w = 560, h = 190, pad = 8, top = 8, bottom = 14;
    const highs = list.map((b) => Number(b.high)), lows = list.map((b) => Number(b.low));
    const mx = Math.max(...highs), mn = Math.min(...lows), span = mx - mn || 1;
    const cw = (w - pad * 2) / list.length;
    const bw = Math.max(1.5, cw * 0.62);
    const y = (v: number) => top + (mx - v) / span * (h - top - bottom);
    const parts: string[] = [`<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">`];
    parts.push(`<line x1="${pad}" y1="${y(mx)}" x2="${w - pad}" y2="${y(mx)}" stroke="currentColor" stroke-opacity=".12" stroke-width="1"/>`);
    parts.push(`<line x1="${pad}" y1="${y((mx + mn) / 2)}" x2="${w - pad}" y2="${y((mx + mn) / 2)}" stroke="currentColor" stroke-opacity=".08" stroke-width="1"/>`);
    parts.push(`<line x1="${pad}" y1="${y(mn)}" x2="${w - pad}" y2="${y(mn)}" stroke="currentColor" stroke-opacity=".12" stroke-width="1"/>`);
    list.forEach((b, i) => {
      const cx = pad + cw * i + cw / 2;
      const o = Number(b.open), c = Number(b.close), hi = Number(b.high), lo = Number(b.low);
      const col = c >= o ? "#d94b3d" : "#2e9e6a";
      parts.push(`<line x1="${cx}" y1="${y(hi)}" x2="${cx}" y2="${y(lo)}" stroke="${col}" stroke-width="1"/>`);
      const y1 = y(Math.max(o, c)), y2 = y(Math.min(o, c));
      parts.push(`<rect x="${cx - bw / 2}" y="${y1}" width="${bw}" height="${Math.max(1, y2 - y1)}" fill="${col}"/>`);
    });
    parts.push("</svg>");
    return parts.join("");
  }

  function header(p: Props, title: string, extra = ""): string {
    return `<div class="wb-head"><span class="wb-title">${esc(title)}</span>
      <span class="wb-meta">${p.updated ? `更新 ${esc(p.updated)}` : ""}${p.error ? ` · ${esc(p.error)}` : ""}</span>
      ${extra}
      <button data-act="refresh">刷新</button></div>`;
  }

  function marketCard(r: any, removable = false): string {
    const p = r.change_pct;
    return `<div class="mcard" data-open-kline="${esc(r.symbol || r.code)}">
      <div class="nm">${esc(r.name || r.symbol || r.code)}</div>
      <div class="px">${fmt(r.price)}</div>
      <div class="pct ${pctCls(p)}">${pctTxt(p)}</div>
      <div class="spark">${sparkSvg(r.spark || [])}</div>
      <div class="acts">
        <button data-open-kline="${esc(r.symbol || r.code)}">K线</button>
        <button data-analyze-symbol="${esc(r.symbol || r.code)}">分析</button>
        ${removable ? `<button data-remove-watch="${esc(r.code || r.symbol)}">删</button>` : ""}
      </div>
    </div>`;
  }

  function marketRow(rows: any[], removable = false): string {
    if (!rows || !rows.length) return `<div class="empty">还没有行情标的；在自选里输入代码（如 RB0 / 600519 / 000300），或先在数据 tab 导入数据。</div>`;
    return `<div class="carousel">${rows.map((r) => marketCard(r, removable)).join("")}</div>`;
  }

  function timelineCards(cards: any[]): string {
    if (!cards || !cards.length) return `<div class="empty">暂无动态。</div>`;
    return `<div class="timeline">${cards.map((c) => {
      const pillCls = c.kind === "event" ? "event" : c.kind === "thesis" ? "thesis" : c.kind === "review" ? "review" : "news";
      const act = c.action || {};
      return `<div class="card">
        <div class="top"><span class="pill ${pillCls}">${esc(c.pill || c.kind || "")}</span>
          <span class="muted">${esc(timeShort(c.at))}</span>${c.status ? `<span class="muted">${esc(c.status)}</span>` : ""}</div>
        <div class="ttl">${esc(c.title || "")}</div>
        ${act.type ? `<span class="link" data-detail-type="${esc(act.type)}" data-detail-id="${esc(act.target || c.id)}">${esc(act.label || "查看")} →</span>` : ""}
      </div>`;
    }).join("")}</div>`;
  }

  function renderToday(p: Props): string {
    const d = p.data || {};
    const dueT = d.due_theses || [], dueP = d.due_predictions || [], ev = d.events || [];
    let due = "";
    for (const t of dueT) due += `<div class="card"><div class="top"><span class="pill thesis">观点</span><span class="muted">${esc(t.id)}</span>
      <span class="muted">${esc(timeShort(t.next_review_at))}</span></div>
      <div class="ttl">${esc(t.title)}</div>
      <span class="link" data-detail-type="thesis" data-detail-id="${esc(t.id)}">查看版本历史 →</span></div>`;
    for (const pr of dueP) due += `<div class="card"><div class="top"><span class="pill warn">预测</span><span class="muted">${esc(pr.id)}</span>
      <span class="muted">${esc(pr.symbol)} ${esc(pr.direction)} · ${esc(timeShort(pr.expiry))}</span></div>
      <span class="link" data-detail-type="outcome" data-detail-id="${esc(pr.id)}">查看结算详情 →</span></div>`;
    return `${header(p, "今日", `<span class="pill">${d.counts?.unread || 0} 未读</span>`)}
      <div class="section"><b>自选 · 行情</b></div>${marketRow(d.market || [])}
      <div class="section"><b>今日要复核</b> <span class="muted">${dueT.length + dueP.length} 项</span></div>
      ${due || `<div class="empty">今天没有到期复查项。</div>`}
      <div class="section"><b>最近动态</b></div>${timelineCards(d.recent_timeline || [])}
      <div class="quick">
        <input data-k="quick-input" class="grow" placeholder="记录一个想法 / 问 AI…" value="${esc(noteDraft)}"/>
        <button data-act="quick-record">记录</button>
        <button class="primary" data-act="quick-send">问 AI</button>
      </div>`;
  }

  function renderWatchlist(p: Props): string {
    const all = (p.data?.watchlist) || [];
    const q = watchQuery.trim().toLowerCase();
    const rows = all.filter((r: any) => {
      if (watchFilter !== "all" && r.market !== watchFilter) return false;
      if (q && !(`${r.code} ${r.name}`.toLowerCase().includes(q))) return false;
      return true;
    });
    const filters = [["all", "全部"], ["futures", "期货"], ["stock", "A股"], ["index", "指数"], ["etf", "ETF"]]
      .map(([k, label]) => `<span class="chip ${watchFilter === k ? "on" : ""}" data-filter-market="${k}">${label}</span>`).join("");
    return `${header(p, "自选")}
      <div class="chips">${filters}</div>
      <div class="row"><input data-k="watch-search" class="grow" placeholder="搜索代码/名称" value="${esc(watchQuery)}"/></div>
      ${marketRow(rows, true)}
      <div class="row"><input data-k="watch-add" class="grow" placeholder="添加代码：600519 / 000300 / RB0，多个用逗号分隔" value="${esc(watchDraft)}"/>
        <button data-act="add-watch">添加</button></div>
      <div class="muted">共 ${all.length} 项 · 涨跌红涨绿跌；点击卡片可展开 K 线</div>`;
  }

  function renderResearch(p: Props): string {
    const d = p.data || {};
    const q = researchQuery.trim().toLowerCase();
    const theses = (d.theses || []).filter((t: any) => !q || `${t.id} ${t.title} ${t.symbol || ""} ${t.topic || ""}`.toLowerCase().includes(q));
    let cards = "";
    for (const t of theses) {
      const preds = (t.predictions || []).slice(0, 2).map((x: any) => `${esc(x.symbol || "")} ${esc(x.direction || "")} 到期 ${esc(timeShort(x.expiry))}${x.outcome ? ` · 已结算` : ""}`).join("；");
      cards += `<div class="card"><div class="top"><span class="pill thesis">${esc(t.status || "active")}</span><span class="muted">${esc(t.id)}</span>
        <span class="muted">${esc(t.symbol || "")} ${esc(t.topic || "")}</span></div>
        <div class="ttl">${esc(t.title)}</div>
        <div class="body">置信度 ${esc(t.confidence ?? "-")} · 版本 ${esc(t.version_count ?? 1)} · 可证伪：${esc(t.falsify_if || "")}${t.next_review_at ? ` · 复查 ${esc(timeShort(t.next_review_at))}` : ""}</div>
        ${preds ? `<div class="body">预测：${preds}</div>` : ""}
        <div class="row"><span class="link" data-detail-type="thesis" data-detail-id="${esc(t.id)}">查看版本历史 →</span>
          <button data-analyze-text="请结合研究记忆（research_query/context）分析观点 ${esc(t.id)}：${esc(t.title)}">分析</button></div></div>`;
    }
    let exps = "";
    for (const e of (d.experiments || []).slice(0, 10)) {
      exps += `<div class="card"><div class="top"><span class="pill">实验</span><span class="muted">${esc(e.id)}</span><span class="muted">${esc(e.status || "")}</span></div>
        <div class="ttl">${esc(e.name || "")}</div>${e.goal ? `<div class="body">${esc(e.goal)}</div>` : ""}
        <span class="link" data-detail-type="experiment" data-detail-id="${esc(e.id)}">查看实验 →</span></div>`;
    }
    return `${header(p, "研究")}
      <div class="row"><input data-k="research-search" class="grow" placeholder="搜索观点 ID/标题/标的/主题" value="${esc(researchQuery)}"/></div>
      <div class="section"><b>观点</b> <span class="muted">${theses.length} 条</span></div>
      ${cards || `<div class="empty">还没有观点；在对话里让 AI 记一条可证伪观点。</div>`}
      <div class="section"><b>实验 / run</b></div>${exps || `<div class="empty">暂无实验记录。</div>`}`;
  }

  function renderNotes(p: Props): string {
    const items = p.data?.items || [];
    const q = researchQuery.trim().toLowerCase();
    const filtered = items.filter((x: any) => !q || `${x.title} ${x.content || ""}`.toLowerCase().includes(q));
    const cards = filtered.map((x: any) => `<div class="card">
      <div class="top"><span class="pill ${x.kind === "decision" ? "thesis" : x.kind === "opportunity" ? "event" : "news"}">${esc(x.pill || x.kind)}</span>
        <span class="muted">${esc(timeShort(x.at))}</span>${x.symbol ? `<span class="muted">${esc(x.symbol)}</span>` : ""}</div>
      <div class="ttl">${esc(x.title || "")}</div>${x.content ? `<div class="body">${esc(x.content)}</div>` : ""}
      <span class="link" data-detail-type="${esc(x.action?.type || "observation")}" data-detail-id="${esc(x.action?.target || x.id)}">查看 →</span></div>`).join("");
    return `${header(p, "交易笔记")}
      <div class="quick"><input data-k="note-input" class="grow" placeholder="记一条交易笔记 / 想法…" value="${esc(noteDraft)}"/>
        <select data-k="note-kind"><option value="note" ${noteKind === "note" ? "selected" : ""}>笔记</option><option value="news" ${noteKind === "news" ? "selected" : ""}>观察</option><option value="note" ${noteKind === "note" ? "selected" : ""}>交易笔记</option></select>
        <button data-act="record-note">记录</button></div>
      <div class="row"><input data-k="notes-search" class="grow" placeholder="搜索笔记/决策/机会" value="${esc(researchQuery)}"/></div>
      <div class="timeline">${cards || `<div class="empty">还没有交易笔记；输入一条想法开始记录。</div>`}</div>`;
  }

  function renderNews(p: Props): string {
    const d = p.data || {};
    const q = newsQuery.trim().toLowerCase();
    const news = (d.news || []).filter((n: any) => !q || `${n.title || ""} ${n.content || ""} ${n.source || ""}`.toLowerCase().includes(q));
    const events = (d.events || []).filter((e: any) => !q || `${e.title || ""} ${e.summary || ""}`.toLowerCase().includes(q));
    let evHtml = events.slice(0, 6).map((e: any) => `<div class="card"><div class="top"><span class="pill event">事件</span><span class="pill">${esc(e.status || "")}</span><span class="muted">${esc(timeShort(e.updated_at || e.first_seen_at))}</span></div>
      <div class="ttl">${esc(e.title)}</div><span class="link" data-detail-type="event" data-detail-id="${esc(e.id)}">查看证据 →</span></div>`).join("");
    let newsHtml = news.slice(0, 30).map((n: any) => `<div class="card"><div class="top"><span class="pill news">${esc(n.kind || "news")}</span><span class="muted">${esc(n.source || "")}</span><span class="muted">${esc(timeShort(n.published_at || n.first_seen_at))}</span></div>
      <div class="ttl">${esc(n.title)}</div>${n.content ? `<div class="body">${esc(String(n.content).slice(0, 220))}</div>` : ""}
      <div class="row"><span class="link" data-detail-type="observation" data-detail-id="${esc(n.id)}">查看原文 →</span>
        <button data-analyze-text="请结合研究记忆（research_query）分析这条信息：${esc(n.title)}（${esc(n.id)}）">分析</button></div></div>`).join("");
    return `${header(p, "新闻")}
      <div class="row"><input data-k="news-search" class="grow" placeholder="搜索新闻/事件" value="${esc(newsQuery)}"/></div>
      <div class="section"><b>事件</b> <span class="muted">${events.length} 个</span></div>${evHtml || `<div class="empty">暂无事件。</div>`}
      <div class="section"><b>新闻 / 公告 / 观察</b> <span class="muted">${news.length} 条</span></div>${newsHtml || `<div class="empty">暂无新闻数据；可先在数据/观察源中导入或等待 v0.5 监控。</div>`}`;
  }

  function renderReview(p: Props): string {
    const d = p.data || {};
    const s = d.stats || {};
    const hit = s.hit_rate != null ? `${(Number(s.hit_rate) * 100).toFixed(1)}%` : "-";
    const groups = (obj: any) => obj && Object.keys(obj).length
      ? `<table class="table"><thead><tr><th>分组</th><th>样本</th><th>命中</th><th>命中率</th></tr></thead><tbody>` +
        Object.entries(obj).map(([k, v]: any) => `<tr><td>${esc(k)}</td><td class="num">${esc(v.n)}</td><td class="num">${esc(v.hits)}</td><td class="num">${v.hit_rate != null ? (Number(v.hit_rate) * 100).toFixed(1) + "%" : "-"}</td></tr>`).join("") +
        `</tbody></table>` : `<div class="empty">暂无已验证样本</div>`;
    let outcomes = (s.recent_outcomes || []).slice(0, 12).map((o: any) => `<div class="card"><div class="top"><span class="pill ${o.direction_hit ? "review" : "warn"}">${o.direction_hit ? "方向命中" : "未命中"}</span>
      <span class="muted">${esc(o.symbol || "")} ${esc(o.direction || "")} · ${esc(o.verification_label || "待核对")}</span><span class="muted">${esc(timeShort(o.settled_at))}</span></div>
      <div class="body">结算价 ${esc(o.price)} · 涨跌 ${esc(o.change_pct)}% ${o.max_adverse != null ? `· 最大不利 ${esc(o.max_adverse)}%` : ""}</div>
      <span class="link" data-detail-type="outcome" data-detail-id="${esc(o.prediction_id)}">查看结算详情 →</span></div>`).join("");
    return `${header(p, "复盘")}
      <div class="stats">
        <div class="stat"><div class="v">${esc(s.settled ?? 0)}</div><div class="k">已验证预测</div></div>
        <div class="stat"><div class="v">${esc(s.open ?? 0)}</div><div class="k">未平仓</div></div>
        <div class="stat"><div class="v">${esc(hit)}</div><div class="k">命中率</div></div>
      </div>
      <div class="row"><button class="primary" data-analyze-text="请读取 research.py stats 与最近 outcome，按 research-review skill 生成一份研究复盘，引用 thesis/prediction/outcome ID。">生成复盘</button></div>
      <div class="section"><b>按信心</b></div>${groups(s.by_confidence)}
      <div class="section"><b>按品种</b></div>${groups(s.by_symbol)}
      <div class="section"><b>最近结算</b></div>${outcomes || `<div class="empty">暂无结算结果；到期预测会通过 verify.py 结算。</div>`}`;
  }

  function renderData(p: Props): string {
    const rows = p.data?.datasets || [];
    const body = rows.length ? `<table class="table"><thead><tr><th>市场</th><th>代码</th><th>周期</th><th>行数</th><th>起止</th><th>source</th></tr></thead><tbody>` +
      rows.map((r: any) => `<tr><td>${esc(r.market)}</td><td>${esc(r.symbol)}<span class="muted">.${esc(r.exchange)}</span></td><td>${esc(r.interval)}</td>
        <td class="num">${esc(r.count)}</td><td>${esc(String(r.start || "").slice(0, 10))} ~ ${esc(String(r.end || "").slice(0, 10))}</td><td>${esc(r.source || "")}</td></tr>`).join("") + `</tbody></table>`
      : `<div class="empty">数据湖为空；打开数据导入向导用 AKShare 下载行情（免 Key）。</div>`;
    return `${header(p, "数据")}
      <div class="row"><button data-act="data-update">增量更新全部</button><button data-act="data-wizard">打开数据导入向导</button></div>
      ${body}`;
  }

  function renderDetail(p: Props): string {
    const d = p.detail || {};
    const obj = d.detail;
    return `${header(p, `详情 · ${d.type || ""}`, `<button data-act="close-detail">← 返回</button>`)}
      <div class="muted">${esc(d.id || "")}</div>
      ${obj ? `<pre>${esc(JSON.stringify(obj, null, 2))}</pre>` : `<div class="empty">没有找到对应记录。</div>`}`;
  }

  function renderKline(p: Props): string {
    const k = p.kline || {};
    const bars = k.bars || [];
    const last = bars.length ? bars[bars.length - 1] : null;
    return `${header(p, `K线 · ${k.symbol || ""}`, `<button data-act="close-kline">← 返回</button>`)}
      <div class="muted">${esc(k.interval || "d")} · ${bars.length} 根${k.source ? ` · ${esc(k.source)}` : ""}${last ? ` · 最新 ${esc(last.close)} (${esc(last.time)})` : ""}</div>
      <div class="kline-box">${candleSvg(bars)}</div>
      ${k.note ? `<div class="empty">${esc(k.note)}</div>` : ""}
      <div class="row"><button data-act="refresh">刷新</button></div>`;
  }

  function render() {
    const p = getProps();
    const tab = p.tab || "today";
    if (p.kline) { root().innerHTML = renderKline(p); return; }
    if (p.detail) { root().innerHTML = renderDetail(p); return; }
    let html = "";
    if (tab === "watchlist") html = renderWatchlist(p);
    else if (tab === "research") html = renderResearch(p);
    else if (tab === "notes") html = renderNotes(p);
    else if (tab === "news") html = renderNews(p);
    else if (tab === "review") html = renderReview(p);
    else if (tab === "data") html = renderData(p);
    else html = renderToday(p);
    root().innerHTML = html;
    if (focusKey) {
      const inp = root().querySelector(`[data-k="${focusKey}"]`) as HTMLInputElement | null;
      if (inp) { inp.focus(); try { inp.setSelectionRange(inp.value.length, inp.value.length); } catch { /* noop */ } }
      focusKey = "";
    }
  }

  el.addEventListener("click", (ev) => {
    const t = (ev.target as HTMLElement).closest("[data-act],[data-open-kline],[data-analyze-symbol],[data-analyze-text],[data-detail-type],[data-remove-watch],[data-filter-market]") as HTMLElement | null;
    if (!t) return;
    if (t.dataset.filterMarket) { watchFilter = t.dataset.filterMarket; render(); return; }
    if (t.dataset.removeWatch) { card.send({ type: "remove_watch", code: t.dataset.removeWatch }); return; }
    if (t.dataset.openKline) { card.send({ type: "open_kline", symbol: t.dataset.openKline }); return; }
    if (t.dataset.analyzeSymbol) { card.send({ type: "analyze", symbol: t.dataset.analyzeSymbol }); return; }
    if (t.dataset.analyzeText) { card.send({ type: "analyze", prompt: t.dataset.analyzeText }); return; }
    if (t.dataset.detailType && t.dataset.detailId) { card.send({ type: "detail", dtype: t.dataset.detailType, id: t.dataset.detailId }); return; }
    const act = t.dataset.act;
    if (!act) return;
    if (act === "refresh") card.send({ type: "refresh" });
    else if (act === "close-kline") card.send({ type: "close_kline" });
    else if (act === "close-detail") card.send({ type: "close_detail" });
    else if (act === "add-watch") {
      const v = ((root().querySelector('[data-k="watch-add"]') as HTMLInputElement | null)?.value || "").trim();
      if (v) { card.send({ type: "add_watch", code: v }); watchDraft = ""; }
    } else if (act === "quick-record" || act === "record-note") {
      const key = act === "quick-record" ? "quick-input" : "note-input";
      const v = ((root().querySelector(`[data-k="${key}"]`) as HTMLInputElement | null)?.value || noteDraft || "").trim();
      if (v) { card.send({ type: "record_note", kind: noteKind || "note", text: v }); noteDraft = ""; }
    } else if (act === "quick-send") {
      const v = ((root().querySelector('[data-k="quick-input"]') as HTMLInputElement | null)?.value || "").trim();
      if (v) { card.send({ type: "send", text: v }); noteDraft = ""; }
    } else if (act === "data-update") card.send({ type: "data_update" });
    else if (act === "data-wizard") card.send({ type: "data_wizard" });
  });

  el.addEventListener("input", (ev) => {
    const t = ev.target as HTMLElement;
    const k = t.getAttribute("data-k") || "";
    const val = (t as HTMLInputElement).value || "";
    if (k === "watch-search") { watchQuery = val; focusKey = k; render(); }
    else if (k === "watch-add") watchDraft = val;
    else if (k === "quick-input" || k === "note-input") noteDraft = val;
    else if (k === "note-kind") noteKind = val;
    else if (k === "news-search") { newsQuery = val; focusKey = k; render(); }
    else if (k === "research-search" || k === "notes-search") { researchQuery = val; focusKey = k; render(); }
  });
  el.addEventListener("keydown", (ev) => {
    const e = ev as KeyboardEvent;
    if (e.key !== "Enter") return;
    const t = e.target as HTMLElement;
    const k = t.getAttribute("data-k") || "";
    if (k === "watch-add") ((root().querySelector('[data-act="add-watch"]') as HTMLElement | null)?.click());
    else if (k === "quick-input") ((root().querySelector('[data-act="quick-record"]') as HTMLElement | null)?.click());
    else if (k === "note-input") ((root().querySelector('[data-act="record-note"]') as HTMLElement | null)?.click());
  });

  render();
  return { update() { render(); }, dispose() {} };
}
