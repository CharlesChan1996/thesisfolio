const TOKEN = document.querySelector('meta[name="thesisfolio-token"]')?.content || '';
const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const TABS = ['data', 'news', 'market', 'research'];

// ---------------- global state ----------------
let state = null;
let workspace = null;
let workspaceStatus = { loading: false, loaded: false, error: '' };
let sessions = [];
let activeTab = 'research';
let currentSessionKey = null;
let lastSeq = 0;
let running = false;
let sending = false;
let es = null;
let sseRetryTimer = null;
let pendingDialogId = null;
let pendingDialogKind = 'confirm';
let lastSubmitted = null;
let toastTimer = null;

// draft (per Pi session/question)
let refs = [];
let suppressed = new Set();

// tab state
const view = {
  data: { query: '', filter: 'all', selectedId: null, scrollY: 0, focus: null },
  news: { query: '', filter: 'all', selectedId: null, scrollY: 0, listScroll: 0, readerScroll: 0, focus: null },
  market: { query: '', symbol: null, period: 'd', window: null, scrollY: 0, listScroll: 0, focus: null },
  research: { mode: 'overview', scrollY: 0, focus: null, drawerOpen: false },
};
let klineData = null;
let klineLoading = false;
let klineError = '';
let klineToken = 0;
const klineCache = new Map();
let chartGeo = null;
let chartDrag = null;
let returnContext = null;
let newQuestionInFlight = false;
let pendingUserEvent = null;

// ---------------- basic utils ----------------
async function api(path, { method = 'GET', body } = {}) {
  const headers = { 'x-thesisfolio-token': TOKEN };
  if (body !== undefined) headers['content-type'] = 'application/json';
  const res = await fetch(path, { method, headers, cache: 'no-store', body: body === undefined ? undefined : JSON.stringify(body) });
  const text = await res.text();
  let data = {};
  try { data = text ? JSON.parse(text) : {}; } catch { data = {}; }
  if (!res.ok) {
    const err = new Error(data?.error?.message || `请求失败（${res.status}）`);
    err.code = data?.error?.code || 'http_error';
    err.status = res.status;
    throw err;
  }
  return data;
}

function fmtParts(value, { seconds = false } = {}) {
  if (value === null || value === undefined || value === '') return null;
  const d = new Date(typeof value === 'number' ? value : value);
  if (Number.isNaN(d.getTime())) return null;
  return new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', ...(seconds ? { second: '2-digit' } : {}), hour12: false,
  }).formatToParts(d).reduce((a, p) => { a[p.type] = p.value; return a; }, {});
}
function fmtTime(value, opts = {}) {
  const p = fmtParts(value, opts);
  if (!p) return value ? String(value).replace('T', ' ') : '';
  const base = `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}`;
  return opts.seconds ? `${base}:${p.second}` : base;
}
function fmtShort(value, { seconds = false } = {}) {
  const p = fmtParts(value, { seconds });
  if (!p) return value ? String(value).slice(0, 16).replace('T', ' ') : '';
  return seconds ? `${p.month}-${p.day} ${p.hour}:${p.minute}:${p.second}` : `${p.month}-${p.day} ${p.hour}:${p.minute}`;
}
function fmtClock(value) {
  const p = fmtParts(value);
  return p ? `${p.hour}:${p.minute}` : '—';
}
function fmtDateOnly(value) {
  const p = fmtParts(value);
  return p ? `${p.year}-${p.month}-${p.day}` : '';
}
function fmtNum(n, digits) {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return '-';
  const x = Number(n);
  if (digits !== undefined) return x.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits });
  const abs = Math.abs(x);
  const d = abs >= 1000 ? 0 : abs >= 100 ? 1 : abs >= 10 ? 2 : 3;
  return x.toLocaleString('en-US', { maximumFractionDigits: d });
}
function pctText(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '-';
  const n = Number(v);
  return `${n > 0 ? '+' : ''}${n.toFixed(2)}%`;
}
function pctClass(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return 'flat';
  const n = Number(v);
  return n > 0 ? 'up' : n < 0 ? 'down' : 'flat';
}
function toast(message, level = 'info') {
  const el = $('toast');
  if (!el) return;
  el.textContent = String(message || '');
  el.className = `toast ${level === 'info' ? '' : level}`;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 4200);
}
function debounce(fn, ms) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }
function escapeReg(s) { return String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }

function sparklineSvg(values, { width = 72, height = 28, strokeWidth = 1.6 } = {}) {
  const v = (values || []).map(Number).filter((x) => Number.isFinite(x));
  if (v.length < 2) return `<svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" aria-hidden="true"></svg>`;
  const min = Math.min(...v), max = Math.max(...v), span = max - min || 1;
  const pts = v.map((x, i) => {
    const px = 2 + (i / (v.length - 1)) * (width - 4);
    const py = 3 + (1 - (x - min) / span) * (height - 6);
    return `${px.toFixed(1)},${py.toFixed(1)}`;
  }).join(' ');
  const color = v[v.length - 1] >= v[0] ? 'var(--bull-bright)' : 'var(--bear-bright)';
  return `<svg class="watch-spark" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" fill="none" aria-hidden="true"><polyline points="${pts}" stroke="${color}" stroke-width="${strokeWidth}" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
}

// ---------------- draft & references ----------------
function draftStorageKey() { return currentSessionKey ? `thesisfolio-v042-draft-${currentSessionKey}` : ''; }
function stripRefForStorage(r) {
  const out = { ...r };
  delete out.data;
  delete out.previewUrl;
  if (out.kind === 'attachment' && out.text) out.text = String(out.text).slice(0, 4000);
  return out;
}
function saveDraftBundle() {
  if (!currentSessionKey) return;
  try {
    const bundle = {
      text: $('prompt').value || '',
      refs: refs.map(stripRefForStorage),
      suppressed: [...suppressed],
    };
    localStorage.setItem(draftStorageKey(), JSON.stringify(bundle));
  } catch { /* storage unavailable */ }
}
function loadDraftBundle() {
  refs = [];
  suppressed = new Set();
  let text = '';
  if (currentSessionKey) {
    try {
      const raw = localStorage.getItem(draftStorageKey());
      if (raw) {
        const b = JSON.parse(raw);
        if (typeof b.text === 'string') text = b.text;
        if (Array.isArray(b.refs)) refs = b.refs.filter((r) => r && r.key && r.kind);
        if (Array.isArray(b.suppressed)) suppressed = new Set(b.suppressed.map(String));
      }
    } catch { /* ignore broken storage */ }
  }
  const ta = $('prompt');
  if (ta) { ta.value = text; autoResize(); }
  renderRefChips();
}
function addOrUpdateRef(ref, { auto = false, group = null, explicit = false } = {}) {
  if (!ref || !ref.key) return;
  if (auto && suppressed.has(ref.key)) return;
  if (explicit) suppressed.delete(ref.key);
  if (auto && group) refs = refs.filter((r) => !(r.auto && r.autoGroup === group));
  refs = refs.filter((r) => r.key !== ref.key);
  refs.push({ ...ref, auto, autoGroup: auto ? group : null });
  renderRefChips();
  saveDraftBundle();
}
function setAutoRef(group, ref) {
  if (!ref) return;
  if (suppressed.has(ref.key)) {
    refs = refs.filter((r) => !(r.auto && r.autoGroup === group));
    renderRefChips();
    saveDraftBundle();
    return;
  }
  addOrUpdateRef(ref, { auto: true, group });
}
function removeRef(key) {
  const found = refs.find((r) => r.key === key);
  if (!found) return;
  if (found.auto) suppressed.add(key);
  refs = refs.filter((r) => r.key !== key);
  renderRefChips();
  saveDraftBundle();
}
function clearRefsAfterSend() {
  // 清空当前问题的可见引用，但保留“已移除”标记：同一对象不会因浏览/切页被自动补回。
  refs = [];
  renderRefChips();
  saveDraftBundle();
}
function renderRefChips() {
  const box = $('ref-chips');
  if (!box) return;
  if (!refs.length) { box.innerHTML = ''; return; }
  box.innerHTML = refs.map((r) => {
    const kindLabel = r.kind === 'chart' ? '图表' : r.kind === 'url' ? '网址' : r.kind === 'attachment' ? '附件' : r.kind === 'news' || r.kind === 'material' ? '资料' : '参考';
    const meta = r.kind === 'chart' && r.visible_range ? ` · ${r.visible_range}` : (r.source ? ` · ${r.source}` : '');
    const title = `${r.title || r.url || r.name || r.key}${meta}`;
    return `<span class="ref-chip" title="${esc(title)}"><span class="ref-kind">${kindLabel}</span><span class="ref-label">${esc(title)}</span><button type="button" data-remove-ref="${esc(r.key)}" aria-label="移除引用">×</button></span>`;
  }).join('');
}
function refToApi(r) {
  if (r.kind === 'chart') return { kind: 'chart', symbol: r.symbol, interval: r.interval, start: r.start || undefined, end: r.end || undefined };
  if (r.kind === 'url') return { kind: 'url', url: r.url };
  if (r.kind === 'attachment') return { kind: 'attachment', name: r.name, mime: r.mime, text: r.text || '' };
  return { kind: 'material', id: r.id };
}
function collectImagesFromRefs() {
  return refs.filter((r) => r.kind === 'attachment' && /^image\//i.test(r.mime || '') && r.data)
    .map((r) => ({ data: r.data, mimeType: r.mime }));
}

// ---------------- session / pi state ----------------
function applyState(nextState, { reloadDraftOnChange = true } = {}) {
  const prevKey = currentSessionKey;
  const nextKey = nextState?.session?.key || null;
  state = nextState;
  lastSeq = Math.max(lastSeq, state.seq || 0);
  running = !!state.running;
  if (prevKey !== nextKey) {
    currentSessionKey = nextKey;
    if (reloadDraftOnChange) loadDraftBundle();
  }
  renderBanners();
  updateControls();
  updateComposerSession();
  if (activeTab === 'research') renderResearchScreen();
  else renderResearchDrawer();
}
async function refreshState({ initial = false } = {}) {
  if (!initial && currentSessionKey) saveDraftBundle();
  const data = await api('/api/state');
  applyState(data);
}

async function refreshSessions() {
  try {
    const data = await api('/api/sessions');
    sessions = data.sessions || [];
    renderResearchDrawer();
  } catch (e) { toast(`会话列表失败：${e.message}`, 'error'); }
}

function renderBanners() {
  const ro = !!state?.session?.readOnly;
  const noModel = !state?.model && !ro;
  const parts = [];
  if (ro) {
    parts.push(`<div class="banner warn">只读模式：${esc(state.session.readOnlyReason || '当前会话无法写入')} <a href="${esc(state.app?.legacyUrl || '#')}" target="_blank" rel="noreferrer">返回旧版工作台</a></div>`);
  }
  if (noModel) {
    parts.push(`<div class="banner info">未配置可用模型${state?.modelFallback ? `：${esc(String(state.modelFallback).split('\n')[0])}` : ''}。仍可阅读本地资料、行情与数据。</div>`);
  }
  const html = parts.join('');
  for (const id of ['research-banners', 'banners']) {
    const el = $(id);
    if (el) { el.innerHTML = html; el.hidden = !html; }
  }
}
function updateComposerSession() {
  const el = $('composer-session');
  if (!el) return;
  if (!state?.session) { el.textContent = ''; return; }
  const bits = [];
  if (state.session.id) bits.push(`会话 ${state.session.id.slice(0, 8)}`);
  if (state.session.branchPoints) bits.push(`分支 ${state.session.branchPoints}`);
  if (state.session.readOnly) bits.push('只读');
  el.textContent = bits.join(' · ');
}
function updateControls() {
  const readOnly = !!state?.session?.readOnly;
  const busy = running || sending;
  $('send-btn').disabled = readOnly || busy;
  $('stop-btn').hidden = !running;
  $('send-btn').hidden = running;
  updateComposerSession();
}
async function switchSession(key) {
  if (!key || key === currentSessionKey) return;
  saveDraftBundle();
  try {
    await api('/api/sessions/open', { method: 'POST', body: { key } });
    await refreshState();
    await refreshSessions();
    view.research.mode = (state?.messages || []).length ? 'thread' : 'overview';
    closeResearchDrawer();
    if (activeTab !== 'research') await switchTab('research');
    else renderResearchScreen();
    toast('已切换研究问题，并恢复该问题的草稿');
  } catch (e) { toast(e.message, 'error'); }
}
async function newQuestion() {
  if (newQuestionInFlight) return;
  newQuestionInFlight = true;
  saveDraftBundle();
  try {
    await api('/api/sessions/new', { method: 'POST', body: {} });
    await refreshState();
    await refreshSessions();
    view.research.mode = 'overview';
    closeResearchDrawer();
    if (activeTab !== 'research') await switchTab('research');
    else renderResearchScreen();
    showComposerStatus('');
  } catch (e) { toast(e.message, 'error'); }
  finally { newQuestionInFlight = false; }
}

// ---------------- workspace (four-screen data) ----------------
async function loadWorkspace({ fresh = false } = {}) {
  if (workspaceStatus.loading) return;
  workspaceStatus.loading = true;
  workspaceStatus.error = '';
  renderActiveScreen();
  try {
    const data = await api(`/api/workspace${fresh ? '?fresh=1' : ''}`);
    workspace = data;
    workspaceStatus.loaded = true;
    workspaceStatus.loading = false;
    // restore/initialize selections; do not auto-attach references until a screen is viewed
    ensureNewsSelection();
    ensureMarketSelection();
    renderNewsScreen();
    renderCatalog();
    renderMarketScreen();
    renderResearchScreen();
    if (activeTab === 'market') await ensureKlineForMarket();
    if (activeTab === 'news') syncAutoNewsRef();
    if (activeTab === 'research') renderResearchScreen();
  } catch (e) {
    workspaceStatus.loading = false;
    workspaceStatus.error = e.message;
    renderActiveScreen();
  }
}
function latestNewsItems() { return workspace?.news?.items || []; }
function findNews(id) { return latestNewsItems().find((n) => String(n.id) === String(id)); }

function ensureNewsSelection() {
  const items = latestNewsItems();
  if (view.news.selectedId && items.some((n) => String(n.id) === String(view.news.selectedId))) return;
  const fromLatest = workspace?.overview?.latest_change;
  if (fromLatest && items.some((n) => String(n.id) === String(fromLatest.id))) view.news.selectedId = fromLatest.id;
  else view.news.selectedId = items[0]?.id || null;
}
function ensureMarketSelection() {
  const rows = workspace?.market?.rows || [];
  if (view.market.symbol && rows.some((r) => r.code === view.market.symbol)) return;
  if (view.market.symbol && !rows.length) return;
  const preferred = workspace?.market?.selected;
  view.market.symbol = rows.find((r) => r.code === preferred)?.code || rows.find((r) => r.price !== null)?.code || rows[0]?.code || view.market.symbol || null;
}
function isNewsFollowed(item) {
  const rows = workspace?.market?.rows || [];
  if (!rows.length) return false;
  const hay = `${item.title || ''} ${item.content || ''}`;
  const sym = String(item.metadata?.market?.symbol || '').toUpperCase();
  if (sym && rows.some((r) => String(r.code).toUpperCase() === sym)) return true;
  return rows.some((r) => (r.code && hay.toUpperCase().includes(String(r.code).toUpperCase())) || (r.name && r.name.length > 1 && hay.includes(r.name)));
}
function linkedSymbolForNews(item) {
  const sym = String(item.metadata?.market?.symbol || '').trim();
  if (sym) return sym;
  const rows = workspace?.market?.rows || [];
  const hay = `${item.title || ''} ${item.content || ''}`;
  const hit = rows.find((r) => (r.code && hay.toUpperCase().includes(String(r.code).toUpperCase())) || (r.name && hay.includes(r.name)));
  return hit?.code || null;
}

// ---------------- data screen ----------------
function catalogIcon(row) {
  if (row.kind === 'dataset') {
    return `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M6 4v3M6 17v3M6 7h12M18 4v3M18 17v3M18 7v10M6 7v10"/><rect x="4.5" y="9" width="3" height="6" rx="0.6"/><rect x="16.5" y="10" width="3" height="5" rx="0.6"/></svg>`;
  }
  return `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M6 3h9l3 3v15H6z"/><path d="M9 11h6M9 15h6M9 7h3"/></svg>`;
}
function filteredCatalog() {
  const rows = workspace?.catalog || [];
  const q = view.data.query.trim().toLowerCase();
  return rows.filter((r) => {
    if (view.data.filter === 'acquired' && !r.acquired) return false;
    if (view.data.filter === 'mine' && !r.mine) return false;
    if (!q) return true;
    return (r.search_text || `${r.name || ''} ${r.source || ''} ${r.symbol || ''}`).toLowerCase().includes(q);
  });
}
function renderCatalog() {
  const tbody = $('catalog-tbody');
  if (!tbody) return;
  const tableWrap = tbody.closest('.table-scroll');
  if (workspaceStatus.loading && !workspaceStatus.loaded) {
    tbody.innerHTML = `<tr><td colspan="6" class="table-state" aria-live="polite">加载本地数据目录…</td></tr>` + Array.from({ length: 4 }).map(() => `<tr><td colspan="6" class="table-state"><div class="skeleton-line" style="width:${40 + Math.random() * 35}%"></div></td></tr>`).join('');
    return;
  }
  if (workspaceStatus.error) {
    tbody.innerHTML = `<tr><td colspan="6" class="table-state error">数据目录加载失败：${esc(workspaceStatus.error)}<br><button class="pill-btn" type="button" data-retry-workspace>重试</button></td></tr>`;
    return;
  }
  const rows = filteredCatalog();
  if (!rows.length) {
    const msg = (workspace?.catalog || []).length ? '没有符合当前搜索/筛选的数据集' : '本地暂无数据；可在旧版数据导入向导导入行情，或在研究库录入资料';
    tbody.innerHTML = `<tr><td colspan="6" class="table-state">${esc(msg)}</td></tr>`;
    return;
  }
  tbody.innerHTML = rows.map((r) => {
    const latest = r.latest ? (r.latest.length <= 10 ? r.latest : fmtShort(r.latest)) : '—';
    const sel = String(r.id) === String(view.data.selectedId);
    return `<tr class="catalog-row${sel ? ' selected' : ''}" data-catalog-id="${esc(r.id)}" tabindex="0" role="button" aria-label="打开数据详情：${esc(r.name)}">
      <td><div class="catalog-name">${catalogIcon(r)}<span>${esc(r.name)}</span></div></td>
      <td><div class="catalog-source"><span>${esc(r.source)}</span>${r.verified ? `<svg class="verified-dot" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-label="已验证来源"><circle cx="12" cy="12" r="9"/><path d="m8 12 2.6 2.6L16 9"/></svg>` : ''}${r.simulated ? ' <span class="badge-sim">样例</span>' : ''}</div></td>
      <td class="catalog-mono">${esc(r.coverage || '—')}</td>
      <td>${esc(r.frequency || '—')}</td>
      <td class="catalog-mono">${esc(latest || '—')}</td>
      <td class="catalog-status">${esc(r.status || '—')}</td>
    </tr>`;
  }).join('');
  if (tableWrap && view.data.selectedId) restoreCatalogFocus();
}
function restoreCatalogFocus() {
  const row = document.querySelector(`.catalog-row[data-catalog-id="${CSS.escape(String(view.data.selectedId))}"]`);
  if (row && view.data.focus === 'catalog') row.focus({ preventScroll: true });
}

function renderTypedSample(sample) {
  if (!sample || sample.state !== 'ok') {
    return `<p class="muted small">${esc(sample?.message || '暂无样本。')}</p>`;
  }
  const rows = sample.rows || [];
  if (sample.type === 'market') {
    const trend = (sample.trend || []).filter((x) => Number.isFinite(Number(x)));
    const spark = trend.length > 1 ? `<svg class="spark" viewBox="0 0 100 24" preserveAspectRatio="none" aria-label="趋势"><polyline points="${trend.map((v, i) => `${(i / (trend.length - 1) * 100).toFixed(1)},${(22 - (Number(v) - Math.min(...trend)) / Math.max(1e-9, Math.max(...trend) - Math.min(...trend)) * 20).toFixed(1)}`).join(' ')}" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>` : '';
    return `${spark}<table class="data-sample-table"><thead><tr><th>日期</th><th>开</th><th>高</th><th>低</th><th>收</th><th>量</th></tr></thead><tbody>${rows.map((b) => `<tr><td>${esc(b.date)}</td><td>${fmtNum(b.open)}</td><td>${fmtNum(b.high)}</td><td>${fmtNum(b.low)}</td><td>${fmtNum(b.close)}</td><td>${fmtNum(b.volume, 0)}</td></tr>`).join('')}</tbody></table>`;
  }
  if (sample.type === 'news' || sample.type === 'subscription') {
    return `<table class="data-sample-table"><thead><tr><th>标题</th><th>发布方</th><th>发布时间</th></tr></thead><tbody>${rows.map((r) => `<tr><td>${esc(r.title)}</td><td>${esc(r.publisher)}</td><td>${esc(fmtTime(r.published_at, { seconds: true }) || '未知')}</td></tr>`).join('')}</tbody></table>`;
  }
  const rev = { estimate: '预估', revised: '修订预估', actual: '实到' };
  return `<table class="data-sample-table"><thead><tr><th>观测期</th><th>数值</th><th>单位</th><th>修订</th><th>发布时间</th></tr></thead><tbody>${rows.map((r) => `<tr><td>${esc(r.period || '')}</td><td>${fmtNum(r.value)}</td><td>${esc(r.unit || '')}</td><td>${esc(rev[r.revision] || r.revision || '')}</td><td>${esc(fmtTime(r.published_at, { seconds: true }) || '未知')}</td></tr>`).join('')}</tbody></table>`;
}
let catalogDrawerSeq = 0;
async function openCatalogDrawer(id) {
  const seq = ++catalogDrawerSeq;
  const row = (workspace?.catalog || []).find((r) => String(r.id) === String(id));
  if (!row) return;
  view.data.selectedId = row.id;
  renderCatalog();
  if (row.kind === 'dataset') {
    $('drawer-title').textContent = '数据详情';
    $('drawer-body').innerHTML = `<div class="muted small">本地数据目录 · 只读</div>
      <table class="kv">
        <tr><th>名称</th><td>${esc(row.name)}</td></tr>
        <tr><th>来源</th><td>${esc(row.source)} ${row.simulated ? '<span class="badge-sim">模拟样例</span>' : ''}</td></tr>
        <tr><th>标的</th><td>${esc(row.symbol)}.${esc(row.exchange)} · ${esc(row.interval)}</td></tr>
        <tr><th>覆盖范围</th><td>${esc(row.coverage)}（${esc(row.count)} 根）</td></tr>
        <tr><th>最近更新</th><td>${esc(row.latest || '—')}</td></tr>
      </table>
      <h3>最近样本（最多 5 条）</h3><div id="drawer-sample">读取中…</div>
      <div class="drawer-actions"><button id="drawer-open-market" class="primary-btn" type="button">打开行情</button></div>`;
    showGenericDrawer();
    $('drawer-open-market').addEventListener('click', () => { closeGenericDrawer(); openMarket(pageCurrentSymbol(row.exchange ? `${row.symbol}.${row.exchange}` : row.symbol), row.interval, { attach: true }); });
    try {
      const k = await api(`/api/kline?symbol=${encodeURIComponent(row.exchange ? `${row.symbol}.${row.exchange}` : row.symbol)}&interval=${encodeURIComponent(row.interval)}&limit=5`);
      if (seq !== catalogDrawerSeq) return; // 连点：旧请求不覆盖新对象
      const box = $('drawer-sample');
      if (!box) return;
      const bars = (k.bars || []).slice(-5);
      box.innerHTML = bars.length
        ? `<table class="data-sample-table"><thead><tr><th>日期</th><th>开</th><th>高</th><th>低</th><th>收</th><th>量</th></tr></thead><tbody>${bars.map((b) => `<tr><td>${esc(b.date)}</td><td>${fmtNum(b.open)}</td><td>${fmtNum(b.high)}</td><td>${fmtNum(b.low)}</td><td>${fmtNum(b.close)}</td><td>${fmtNum(b.volume, 0)}</td></tr>`).join('')}</tbody></table><p class="muted small">共 ${k.count} 根；来源 ${esc(k.source_label || k.source)}；复权口径 ${esc(k.adjust || '不复权')}；单位 ${esc(k.unit || '未标注')}。</p>`
        : '<p class="muted small">没有本地样本。</p>';
    } catch (e) {
      if (seq !== catalogDrawerSeq) return;
      const box = $('drawer-sample'); if (box) box.innerHTML = `<p class="banner error">读取样本失败：${esc(e.message)}</p>`;
    }
  } else if (row.kind === 'definition') {
    $('drawer-title').textContent = '数据详情';
    $('drawer-body').innerHTML = `<div class="muted small">${esc(row.status)} · 定义版本 v${esc(row.definition_version ?? 1)}${row.data_version != null ? ` · 资料版本 v${esc(row.data_version)}` : ''}</div>
      <table class="kv">
        <tr><th>名称</th><td>${esc(row.name)}</td></tr>
        <tr><th>来源</th><td>${esc(row.source)}</td></tr>
        <tr><th>上游范围</th><td>${esc(row.coverage_upstream || '未标注')}</td></tr>
        <tr><th>本地范围</th><td>${esc(row.coverage_local || '尚未获取')}</td></tr>
        <tr><th>最新观测</th><td>${esc(row.latest_observation || '—')}</td></tr>
        <tr><th>最后成功获取</th><td>${esc(row.last_success_at ? fmtTime(row.last_success_at, { seconds: true }) : '—')}</td></tr>
        ${row.last_failure ? `<tr><th>最近失败</th><td>${esc(row.last_failure.reason || '')}（${esc(fmtTime(row.last_failure.at, { seconds: true }))}）</td></tr>` : ''}
        <tr><th>用途</th><td>${esc(row.description || '')}</td></tr>
      </table>
      <h3>真实样本（最多 5 条）</h3><div id="drawer-sample">读取中…</div>
      <div class="drawer-actions"><button id="drawer-primary" class="primary-btn" type="button">${esc(row.primary_action_label || '试取')}</button></div>`;
    showGenericDrawer();
    $('drawer-primary').addEventListener('click', () => {
      toast(row.definition_status === 'candidate'
        ? '候选来源需先试取对照样本后才标可用；试取入口在 v0.4.7 个人来源接入，当前不冒报成功'
        : '取数走统一入口 scripts/data_import.py fetch；界面内一键取数随 v0.4.5–0.4.8 逐屏接入');
    });
    try {
      const d = await api(`/api/dataset-sample?id=${encodeURIComponent(row.id)}`);
      if (seq !== catalogDrawerSeq) return; // 连点：旧请求不覆盖新对象
      const box = $('drawer-sample'); if (!box) return;
      box.innerHTML = renderTypedSample(d.sample);
    } catch (e) {
      if (seq !== catalogDrawerSeq) return;
      const box = $('drawer-sample'); if (box) box.innerHTML = `<p class="banner error">读取样本失败：${esc(e.message)}</p>`;
    }
  } else {
    const item = findNews(row.material_id);
    $('drawer-title').textContent = '资料原件 · 只读';
    $('drawer-body').innerHTML = `<div class="muted small">${row.simulated ? '模拟样例 · 不冒称线上已验证来源' : '本地研究资料'}</div>
      <table class="kv">
        <tr><th>标题</th><td>${esc(row.name)}</td></tr>
        <tr><th>来源</th><td>${esc(row.source)}</td></tr>
        <tr><th>发布时间</th><td>${esc(fmtTime(row.published_at, { seconds: true }) || '未知')}</td></tr>
        <tr><th>首次获取</th><td>${esc(fmtTime(row.first_seen_at, { seconds: true }) || '未知')}</td></tr>
        <tr><th>覆盖/类型</th><td>${esc(row.coverage)} · ${esc(row.frequency)}</td></tr>
        ${row.raw_path ? `<tr><th>原件位置</th><td>${esc(row.raw_path)}${row.simulated ? '' : ''}</td></tr>` : ''}
      </table>
      <h3>原件内容</h3><pre>${esc(item?.content || row.description || '（无正文）')}</pre>
      <div class="drawer-actions"><button id="drawer-ref-material" class="primary-btn" type="button">引用到提问</button>${item ? '<button id="drawer-open-news" class="outline-btn" type="button">在新闻中打开</button>' : ''}</div>`;
    showGenericDrawer();
    $('drawer-ref-material').addEventListener('click', () => {
      addOrUpdateRef({ key: `material:${row.material_id}`, kind: 'material', id: row.material_id, type: 'news', title: row.name, source: row.source, published_at: row.published_at || '' }, { explicit: true });
      toast('已引用到提问');
    });
    if (item) $('drawer-open-news').addEventListener('click', () => { closeGenericDrawer(); switchTab('news'); selectNews(item.id, { attach: false }); });
  }
}
function pageCurrentSymbol(sym) { return sym; }

// ---------------- news screen ----------------
function stripReportHeader(content, item) {
  const lines = String(content || '').replace(/\r\n/g, '\n').split('\n');
  const drop = new Set(['']);
  const title = String(item?.title || '').trim();
  const source = String(item?.source || '').trim();
  while (lines.length) {
    const line = lines[0].trim();
    if (!line) { lines.shift(); continue; }
    if (line === title || line === source || /^发布时间[:：]/.test(line) || /^首次获取[:：]/.test(line) || /^标题[:：]/.test(line)) { lines.shift(); continue; }
    break;
  }
  return lines.join('\n').trim();
}
function filteredNews() {
  const items = latestNewsItems();
  const q = view.news.query.trim().toLowerCase();
  return items.filter((n) => {
    if (view.news.filter === 'watch' && !isNewsFollowed(n)) return false;
    if (!q) return true;
    return `${n.title || ''} ${n.source || ''} ${n.kind_label || ''} ${n.content || ''}`.toLowerCase().includes(q);
  });
}
function renderNewsScreen() {
  renderNewsList();
  renderNewsReader();
}
function renderNewsList() {
  const box = $('news-list');
  if (!box) return;
  const prevScroll = box.scrollTop || view.news.listScroll || 0;
  if (workspaceStatus.loading && !workspaceStatus.loaded) {
    box.innerHTML = `<div class="list-empty" aria-live="polite">加载本地资讯…</div>` + Array.from({ length: 3 }).map(() => `<div class="news-item"><div class="skeleton-line" style="width:42%"></div><div class="skeleton-line" style="width:88%"></div></div>`).join('');
    return;
  }
  if (workspaceStatus.error) {
    box.innerHTML = `<div class="list-empty">加载失败：${esc(workspaceStatus.error)}<br><button class="pill-btn" type="button" data-retry-workspace>重试</button></div>`;
    return;
  }
  const all = latestNewsItems();
  const rows = filteredNews();
  if (!all.length) {
    box.innerHTML = `<div class="list-empty">本地暂无新闻资料。<br>可在研究库录入，或等待 v0.4.6 接入公开新闻源；当前不会伪造示例新闻。</div>`;
    return;
  }
  if (!rows.length) {
    box.innerHTML = `<div class="list-empty">${all.length ? '没有符合当前搜索/筛选的资讯。<br>“关注”按当前自选标的筛选；持续跟踪在 v0.4.6 接入。' : '暂无资讯'}</div>`;
    return;
  }
  box.innerHTML = rows.map((n) => {
    const sel = String(n.id) === String(view.news.selectedId);
    const linked = linkedSymbolForNews(n);
    return `<button type="button" class="news-item${sel ? ' selected' : ''}" data-news-id="${esc(n.id)}" aria-current="${sel ? 'true' : 'false'}">
      <div class="news-item-top">
        <span class="meta">${(isNewsFollowed(n) ? '<span class="news-dot" aria-label="与自选相关"></span>' : '')}<span>${esc(fmtClock(n.published_at || n.first_seen_at))}</span><span>${esc(n.source || '未知来源')}</span></span>
        <span class="tag">${esc(linked ? `${linked}` : (n.kind_label || n.kind || '资讯'))}${n.simulated ? ' · 样例' : ''}</span>
      </div>
      <p class="news-item-title">${esc(n.title || n.id)}</p>
    </button>`;
  }).join('');
  box.scrollTop = prevScroll;
}
function renderNewsReader() {
  const box = $('news-reader');
  if (!box) return;
  const prevScroll = box.scrollTop || view.news.readerScroll || 0;
  if (workspaceStatus.loading && !workspaceStatus.loaded) {
    box.innerHTML = `<div class="article-header"><div class="skeleton-line" style="width:64%;height:28px"></div><div class="skeleton-line" style="width:40%"></div></div><div class="skeleton-line" style="width:95%"></div><div class="skeleton-line" style="width:82%"></div>`;
    return;
  }
  if (workspaceStatus.error) {
    box.innerHTML = `<div class="reader-empty"><b>新闻阅读区加载失败</b>${esc(workspaceStatus.error)}<div class="empty-actions"><button class="pill-btn" data-retry-workspace type="button">重试</button></div></div>`;
    return;
  }
  const item = findNews(view.news.selectedId);
  if (!item) {
    box.innerHTML = `<div class="reader-empty"><b>选择左侧一条资讯开始阅读</b>本地暂无新闻资料时，阅读区保持空状态，不会显示演示内容。</div>`;
    return;
  }
  const bodyClean = stripReportHeader(item.content, item);
  const paragraphs = bodyClean.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean);
  const linked = linkedSymbolForNews(item);
  const meta = item.metadata || {};
  const revisions = Array.isArray(meta.revisions) ? meta.revisions : [];
  const actual = meta.actual && typeof meta.actual === 'object' ? meta.actual : null;
  const bodyHtml = paragraphs.length
    ? paragraphs.map((p) => `<p>${esc(p)}</p>`).join('')
    : `<p class="muted">（原件只包含标题/元数据或正文为空；不编造摘要。）</p>`;
  box.innerHTML = `
    <header class="article-header">
      <div class="article-title-row">
        <h1 class="article-title">${esc(item.title || item.id)}</h1>
        <button id="news-track-btn" class="outline-btn" type="button" aria-pressed="false" title="持续跟踪在 v0.4.6 接入；当前仅可引用到提问">持续跟踪</button>
      </div>
      <div class="article-meta">
        <div class="article-meta-left">
          <span>${esc(item.source || '未知来源')}</span><span>·</span>
          <span>发布 ${esc(fmtTime(item.published_at, { seconds: true }) || '未知')}</span><span>·</span>
          <span>首次获取 ${esc(fmtTime(item.first_seen_at, { seconds: true }) || '未知')}</span>
          ${item.simulated ? '<span class="badge-sim">模拟样例</span>' : ''}
        </div>
        <button id="news-original-btn" class="text-btn" type="button" ${item.content || item.raw_path ? '' : 'disabled'}>查看原文</button>
      </div>
    </header>
    <div class="article-body">${bodyHtml}</div>
    ${linked ? `<section class="article-section" aria-labelledby="related-market-heading">
      <div class="article-section-head">
        <div class="related-title"><h2 id="related-market-heading" class="section-label">关联行情</h2><span class="related-name"></span></div>
        <div class="related-quote" id="news-related-quote"></div>
      </div>
      <div class="mini-chart-box" id="news-mini-chart"><div class="list-empty">读取本地行情…</div></div>
    </section>` : ''}
    ${(revisions.length || actual) ? `<section class="article-section" aria-labelledby="event-evolution-heading">
      <h2 id="event-evolution-heading" class="section-label">事件演变</h2>
      <ol class="timeline" id="news-timeline"></ol>
    </section>` : ''}`;
  box.scrollTop = prevScroll;
  if ($('news-track-btn')) $('news-track-btn').addEventListener('click', () => toast('持续跟踪在 v0.4.6 接入；当前可把该资料引用到提问，或前往行情查看关联标的。'));
  if ($('news-original-btn')) $('news-original-btn').addEventListener('click', () => openNewsOriginal(item));
  renderNewsTimeline(item);
  if (linked) updateNewsRelated(item, linked);
}
function renderNewsTimeline(item) {
  const ol = $('news-timeline');
  if (!ol) return;
  const meta = item.metadata || {};
  const revisions = Array.isArray(meta.revisions) ? meta.revisions.slice() : [];
  const actual = meta.actual && typeof meta.actual === 'object' ? meta.actual : null;
  revisions.sort((a, b) => String(a.published_at || '').localeCompare(String(b.published_at || '')));
  const rows = [];
  for (let i = 0; i < revisions.length; i++) {
    const r = revisions[i];
    const val = r.value !== undefined ? `${r.value}${r.unit ? ` ${r.unit}` : ''}` : '';
    let text = `${r.label || '预估'} ${val}`.trim();
    const delta = r.delta !== undefined ? Number(r.delta) : null;
    if (delta !== null && Number.isFinite(delta)) text += `（${delta > 0 ? '+' : ''}${delta}${r.unit ? ` ${r.unit}` : ''}）`;
    rows.push({ date: fmtDateOnly(r.published_at) || fmtTime(r.published_at), text, cls: i === revisions.length - 1 ? 'current' : '' });
  }
  if (actual) {
    const pending = String(actual.status || '').toLowerCase() === 'pending';
    const when = actual.publish_date || '';
    if (pending) {
      rows.push({ date: when ? `${when}（待公布）` : '后续', text: '等待实际数据公布（当前不显示未来值）', cls: 'pending', pending: true });
    } else if (actual.value !== undefined) {
      rows.push({ date: fmtDateOnly(actual.published_at || actual.publish_date) || '实际', text: `${actual.label || '实际'} ${actual.value}${actual.unit ? ` ${actual.unit}` : ''}`, cls: '' });
    }
  }
  if (!rows.length) { ol.innerHTML = '<li class="muted">暂无事件时间线记录</li>'; return; }
  ol.innerHTML = rows.map((r) => `<li class="${r.cls}"><span class="t-date">${esc(r.date)}</span><span class="t-text${r.pending ? ' pending' : ''}">${esc(r.text)}</span></li>`).join('');
}
async function updateNewsRelated(item, symbol) {
  const mini = $('news-mini-chart');
  const quote = $('news-related-quote');
  if (!mini) return;
  try {
    const k = await loadKlineData(symbol, 'd', 120);
    if (String(view.news.selectedId) !== String(item.id)) return;
    const row = (workspace?.market?.rows || []).find((r) => r.code === symbol);
    const last = k.bars?.[k.bars.length - 1];
    const prev = k.bars?.[k.bars.length - 2];
    const price = last ? last.close : row?.price;
    const changePct = last && prev && prev.close ? ((last.close - prev.close) / prev.close * 100) : row?.change_pct;
    const titleEl = document.querySelector('.related-name');
    if (titleEl) titleEl.textContent = `${row?.name || k.name || symbol} ${symbol}`;
    if (quote) quote.innerHTML = price !== null && price !== undefined
      ? `<span class="mono" style="font-size:13px">${fmtNum(price)}</span> <span class="mono ${pctClass(changePct)}" style="font-size:12px">${pctText(changePct)}</span>`
      : '<span class="muted small">暂无本地报价</span>';
    mini.innerHTML = drawNewsMiniChart(k, item);
  } catch (e) {
    if (String(view.news.selectedId) !== String(item.id)) return;
    mini.innerHTML = `<div class="list-empty">关联行情读取失败：${esc(e.message)}</div>`;
  }
}
function drawNewsMiniChart(k, item) {
  const bars = k.bars || [];
  if (!bars.length) return `<div class="list-empty">本地暂无 ${esc(k.symbol)} 行情；<button class="pill-btn" type="button" data-open-symbol="${esc(k.symbol)}">去行情查看</button></div>`;
  const W = 720, H = 104, left = 16, right = 704, top = 12, bottom = 84;
  const closes = bars.map((b) => b.close);
  const min = Math.min(...closes), max = Math.max(...closes), span = max - min || 1;
  const pts = closes.map((c, i) => {
    const x = left + (i / Math.max(1, closes.length - 1)) * (right - left);
    const y = top + (1 - (c - min) / span) * (bottom - top);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' ');
  const pub = item.published_at || item.first_seen_at || '';
  const pubDate = fmtDateOnly(pub);
  let idx = bars.findIndex((b) => b.date === pubDate);
  if (idx < 0) idx = bars.length - 1;
  const x = left + (idx / Math.max(1, closes.length - 1)) * (right - left);
  const y = top + (1 - (closes[idx] - min) / span) * (bottom - top);
  const p = fmtParts(pub);
  const afterClose = p && (Number(p.hour) > 15 || (Number(p.hour) === 15 && Number(p.minute) > 0));
  const label = `${fmtShort(pub).slice(-5)}${afterClose ? ' 盘后发布' : ' 发布'}`;
  const firstLabel = bars[0].date.slice(5), midLabel = bars[Math.floor((bars.length - 1) / 2)].date.slice(5), lastLabel = bars[bars.length - 1].date.slice(5);
  const nearRight = x > right - 130;
  const markerX = nearRight ? Math.max(left + 70, x - 8) : Math.min(x + 6, right - 82);
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(k.name)} 走势及资料发布标记">
    <line x1="0" y1="30" x2="${W}" y2="30" stroke="#2E3040" stroke-opacity=".5"/><line x1="0" y1="75" x2="${W}" y2="75" stroke="#2E3040" stroke-opacity=".5"/>
    <polyline points="${pts}" fill="none" stroke="${closes[closes.length - 1] >= closes[0] ? '#FF9E9E' : '#4ADE80'}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
    <line x1="${x.toFixed(1)}" y1="6" x2="${x.toFixed(1)}" y2="92" stroke="#A5B0FF" stroke-dasharray="3 3" stroke-width="1.2"/>
    <circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="4" fill="#A5B0FF"/>
    <text x="${markerX.toFixed(1)}" y="102" text-anchor="${nearRight ? 'end' : 'start'}" fill="#A5B0FF" font-family="Spline Sans Mono, monospace" font-size="10">${esc(label)}</text>
    <text x="${left}" y="102" fill="#A0A3B5" font-family="Spline Sans Mono, monospace" font-size="10">${esc(firstLabel)}</text>
    <text x="${W * 0.42}" y="102" text-anchor="middle" fill="#A0A3B5" font-family="Spline Sans Mono, monospace" font-size="10">${esc(midLabel)}</text>
    ${nearRight ? '' : `<text x="${right}" y="102" text-anchor="end" fill="#A0A3B5" font-family="Spline Sans Mono, monospace" font-size="10">${esc(lastLabel)}</text>`}
  </svg>`;
}
function openNewsOriginal(item) {
  $('drawer-title').textContent = '新闻原件 · 本地快照';
  $('drawer-body').innerHTML = `<div class="muted small">${item.simulated ? '模拟样例 · 离线资料' : '本地保存原件'}</div>
    <table class="kv">
      <tr><th>标题</th><td>${esc(item.title)}</td></tr>
      <tr><th>来源</th><td>${esc(item.source || '未知')}</td></tr>
      <tr><th>发布</th><td>${esc(fmtTime(item.published_at, { seconds: true }) || '未知')}</td></tr>
      <tr><th>首次获取</th><td>${esc(fmtTime(item.first_seen_at, { seconds: true }) || '未知')}</td></tr>
      <tr><th>链接</th><td>${esc(item.url || '—')}</td></tr>
      ${item.raw_path ? `<tr><th>原件位置</th><td>${esc(item.raw_path)}</td></tr>` : ''}
    </table>
    <h3>原件内容</h3><pre>${esc(item.content || '（无正文；只保留元数据）')}</pre>
    <div class="drawer-actions"><button id="drawer-ref-news" class="primary-btn" type="button">引用到提问</button></div>`;
  showGenericDrawer();
  $('drawer-ref-news').addEventListener('click', () => {
    addOrUpdateRef(newsRefForItem(item), { explicit: true });
    toast('已引用到提问');
  });
}
function newsRefForItem(item) {
  return {
    key: `news:${item.id}`, kind: 'news', id: item.id, type: 'news',
    title: item.title || item.id, source: item.source || '',
    published_at: item.published_at || '', first_seen_at: item.first_seen_at || '',
  };
}
function syncAutoNewsRef() {
  const item = findNews(view.news.selectedId);
  if (item) setAutoRef('news', newsRefForItem(item));
}
function selectNews(id, { attach = true, user = true, switchScreen = false } = {}) {
  if (!findNews(id)) return;
  view.news.selectedId = id;
  if (switchScreen && activeTab !== 'news') {
    switchTab('news', { selectNewsId: id, attachNews: attach });
    return;
  }
  renderNewsList();
  renderNewsReader();
  if (attach) syncAutoNewsRef();
}

// ---------------- market screen ----------------
function renderWatchList() {
  const box = $('watchlist-list');
  if (!box) return;
  const prevScroll = box.scrollTop || view.market.listScroll || 0;
  if (workspaceStatus.loading && !workspaceStatus.loaded) {
    box.innerHTML = `<div class="list-empty" aria-live="polite">加载本地自选…</div>` + Array.from({ length: 4 }).map(() => `<div class="watch-row"><div class="skeleton-line" style="width:60%"></div><div class="skeleton-line" style="width:28%"></div></div>`).join('');
    return;
  }
  if (workspaceStatus.error) {
    box.innerHTML = `<div class="list-empty">行情列表加载失败：${esc(workspaceStatus.error)}<br><button class="pill-btn" data-retry-workspace type="button">重试</button></div>`;
    return;
  }
  const all = workspace?.market?.rows || [];
  if (!all.length) {
    box.innerHTML = `<div class="list-empty">本地自选为空。<br>自选添加与管理在 v0.4.5 完善；当前不会展示演示标的。</div>`;
    return;
  }
  const q = view.market.query.trim().toLowerCase();
  const rows = all.filter((r) => !q || `${r.code} ${r.name} ${r.exchange_name}`.toLowerCase().includes(q));
  if (!rows.length) { box.innerHTML = `<div class="list-empty">没有符合搜索的自选标的</div>`; return; }
  box.innerHTML = rows.map((r) => {
    const sel = r.code === view.market.symbol;
    return `<button type="button" class="watch-row${sel ? ' selected' : ''}" data-symbol="${esc(r.code)}" aria-current="${sel ? 'true' : 'false'}">
      <div class="watch-name-col"><span class="watch-name">${esc(r.name || r.code)}</span><span class="watch-code">${esc(r.code)}</span></div>
      <div class="watch-right">
        ${sparklineSvg(r.spark, { width: 44, height: 20, strokeWidth: 1.4 })}
        <div class="watch-num"><span class="watch-price">${r.price !== null ? fmtNum(r.price) : '-'}</span><span class="watch-change ${pctClass(r.change_pct)}">${pctText(r.change_pct)}</span></div>
      </div>
    </button>`;
  }).join('');
  box.scrollTop = prevScroll;
}
function periodSpec() {
  return [
    { key: '1m', label: '分时', title: '分时在 v0.4.5 接入' },
    { key: '5m', label: '5分', title: '5分钟在 v0.4.5 接入' },
    { key: '15m', label: '15分', title: '15分钟在 v0.4.5 接入' },
    { key: '60m', label: '60分', title: '60分钟在 v0.4.5 接入' },
    { key: 'd', label: '日线', title: '日线' },
    { key: 'w', label: '周线', title: '周线聚合在 v0.4.5 接入' },
    { key: 'm', label: '月线', title: '月线聚合在 v0.4.5 接入' },
  ];
}
async function loadKlineData(symbol, interval = 'd', limit = 400) {
  const key = `${String(symbol).toUpperCase()}|${interval}`;
  const cached = klineCache.get(key);
  if (cached && Date.now() - cached.ts < 4000) return cached.data;
  const data = await api(`/api/kline?symbol=${encodeURIComponent(symbol)}&interval=${encodeURIComponent(interval)}&limit=${limit}`);
  klineCache.set(key, { ts: Date.now(), data });
  return data;
}
function resetMarketWindow(bars) {
  if (!bars || !bars.length) { view.market.window = null; return; }
  const start = Math.max(0, bars.length - 120);
  view.market.window = { start, end: bars.length - 1 };
}
function clampMarketWindow(bars) {
  if (!bars.length) { view.market.window = null; return null; }
  let w = view.market.window;
  if (bars.length === 1) { view.market.window = { start: 0, end: 0 }; return view.market.window; }
  if (!w || !Number.isFinite(w.start) || !Number.isFinite(w.end)) { resetMarketWindow(bars); w = view.market.window; }
  w.start = Math.max(0, Math.min(bars.length - 1, Math.floor(w.start)));
  w.end = Math.max(0, Math.min(bars.length - 1, Math.floor(w.end)));
  if (w.end <= w.start) { w.start = Math.max(0, w.end - 1); if (w.end === 0) w.end = Math.min(bars.length - 1, 1); }
  view.market.window = w;
  return w;
}
async function ensureKlineForMarket({ syncRef = true } = {}) {
  const symbol = view.market.symbol;
  if (!symbol) { klineData = null; klineLoading = false; klineError = ''; renderMarketScreen(); return; }
  const interval = view.market.period || 'd';
  const token = ++klineToken;
  klineLoading = true;
  klineError = '';
  klineData = null;
  renderMarketScreen();
  try {
    const data = await loadKlineData(symbol, interval, 400);
    if (token !== klineToken) return;
    klineData = data;
    klineLoading = false;
    klineError = '';
    if (!data.bars || !data.bars.length) {
      view.market.window = null;
    } else {
      clampMarketWindow(data.bars);
    }
    renderMarketScreen();
    if (syncRef) syncChartRef();
  } catch (e) {
    if (token !== klineToken) return;
    klineLoading = false;
    klineData = null;
    klineError = e.message;
    renderMarketScreen();
  }
}
async function openMarket(symbol, interval = null, { attach = true, fromCitation = false } = {}) {
  const rows = workspace?.market?.rows || [];
  const row = rows.find((r) => r.code === symbol);
  const sym = row?.code || symbol;
  view.market.symbol = sym;
  if (interval && ['d', '1m', '5m', '15m', '30m', '60m'].includes(interval)) view.market.period = interval;
  view.market.window = null;
  if (fromCitation) {
    if (!returnContext) saveReturnContext('thread');
    await switchTab('market', { keepReturn: true, attachChart: false });
  } else {
    await switchTab('market', { attachChart: attach });
  }
}
function updateChartFoot() {
  const foot = $('chart-foot');
  if (!foot) return;
  const k = klineData;
  if (!k || !k.bars || !k.bars.length) { foot.innerHTML = ''; return; }
  const w = view.market.window || { start: 0, end: k.bars.length - 1 };
  const first = k.bars[w.start], lastBar = k.bars[w.end];
  const sim = !!k.simulated;
  foot.innerHTML = `<span>${esc(first?.date || '')} ~ ${esc(lastBar?.date || '')} · ${Math.min(w.end, k.bars.length - 1) - w.start + 1}/${k.bars.length} 根 · 滚轮缩放 · 拖动平移 · 双击重置</span>
    <span class="legend">${sim ? '<span class="badge-sim">样例数据</span>' : ''}<span>来源：${esc(k.source_label || k.source || '未知')}</span><span>复权：${esc(k.adjust || '不复权')}</span><span>单位：${esc(k.unit || '未标注')}</span></span>`;
}
function renderMarketScreen() {
  renderWatchList();
  const header = $('market-header');
  const periods = $('market-periods');
  const chart = $('market-chart');
  const foot = $('chart-foot');
  const sourceLabel = $('chart-source-label');
  if (!header || !chart) return;
  const row = (workspace?.market?.rows || []).find((r) => r.code === view.market.symbol) || null;
  const k = klineData && [klineData.symbol, klineData.vt_symbol].some((v) => String(v || '').toUpperCase() === String(view.market.symbol || '').toUpperCase()) ? klineData : null;
  const name = k?.name || row?.name || view.market.symbol || '选择标的';
  const exchangeName = k?.exchange_name || row?.exchange_name || '';
  const last = k?.bars?.[k.bars.length - 1] || null;
  const prev = k?.bars?.[k.bars.length - 2] || null;
  const price = last ? last.close : (row?.price ?? null);
  const changePct = last && prev && prev.close ? ((last.close - prev.close) / prev.close * 100) : (row?.change_pct ?? null);
  const unit = k?.unit || row?.unit || '';
  const sourceText = k?.source_label || row?.source_label || '';
  const sim = !!(k?.simulated ?? row?.simulated);
  const dateMeta = row?.time || (last ? `截至 ${last.date} 收盘` : '');
  header.innerHTML = `<div class="market-title-row"><h2>${esc(name)}</h2><span class="market-code">${esc(k?.symbol || view.market.symbol || '')}</span><span class="market-exchange">${esc(exchangeName || '交易所未知')}</span></div>
    <div class="market-quote">
      <span class="market-price">${price !== null && price !== undefined ? fmtNum(price) : '-'}</span>
      <span class="market-change ${pctClass(changePct)}">${pctText(changePct)}</span>
      <span class="market-quote-meta">${esc([dateMeta, unit || '单位未标注', k ? `复权 ${k.adjust || '不复权'}` : ''].filter(Boolean).join(' · '))}</span>
      ${sim ? '<span class="badge-sim">本地样例</span>' : ''}
    </div>`;
  const available = new Set(k?.available_intervals || row?.intervals || []);
  periods.innerHTML = periodSpec().map((p) => {
    const isActive = view.market.period === p.key;
    const can = p.key === 'd' ? (available.has('d') || isActive) : available.has(p.key);
    return `<button type="button" role="tab" class="period-btn${isActive ? ' active' : ''}" data-period="${p.key}" aria-selected="${isActive}" ${can ? '' : 'disabled'} title="${esc(can ? p.title : p.title)}">${p.label}</button>`;
  }).join('');
  if (sourceLabel) sourceLabel.textContent = `来源：${k ? (k.source_label || k.source || '本地数据湖') : (sourceText || '待读取')}`;
  if (klineLoading) {
    chart.innerHTML = `<div class="chart-empty"><b>读取本地 K 线…</b>${esc(name)} ${esc(view.market.period === 'd' ? '日线' : view.market.period)}</div>`;
    if (foot) foot.innerHTML = '';
    chartGeo = null;
    return;
  }
  if (klineError) {
    chart.innerHTML = `<div class="chart-empty"><b>行情加载失败</b>${esc(klineError)}<div class="empty-actions"><button class="pill-btn" type="button" data-retry-kline>重试</button></div></div>`;
    if (foot) foot.innerHTML = '';
    chartGeo = null;
    return;
  }
  if (!k || !k.bars || !k.bars.length) {
    chart.innerHTML = `<div class="chart-empty"><b>暂无本地 K 线数据</b>${esc(name)} ${esc(view.market.period)} 没有本地记录；取数与导出在 v0.4.3 接入。<div class="empty-actions"><button class="pill-btn" type="button" data-goto-data>查看数据目录</button></div></div>`;
    if (foot) foot.innerHTML = '';
    chartGeo = null;
    return;
  }
  drawMarketChart(k);
  updateChartFoot();
}
function drawMarketChart(k) {
  const box = $('market-chart');
  const bars = k.bars || [];
  const w = clampMarketWindow(bars);
  if (!w) { box.innerHTML = ''; return; }
  const visible = bars.slice(w.start, w.end + 1);
  const W = 960, H = 430, padL = 16, padR = 64, padT = 18, padB = 34, volH = 78, gap = 12;
  const plotL = padL, plotR = W - padR, plotT = padT, plotB = H - padB - volH - gap, volTop = plotB + gap, volBot = H - padB;
  const hi = Math.max(...visible.map((b) => b.high), ...visible.map((b) => b.close));
  const lo = Math.min(...visible.map((b) => b.low), ...visible.map((b) => b.close));
  const span = hi - lo || Math.max(1, hi * 0.01);
  const yOf = (v) => plotT + (1 - (v - lo) / span) * (plotB - plotT);
  const n = visible.length;
  const step = (plotR - plotL) / Math.max(1, n);
  const xOf = (i) => plotL + (i + 0.5) * step;
  const bodyW = Math.max(2, Math.min(14, step * 0.62));
  const maxVol = Math.max(...visible.map((b) => b.volume || 0), 1);
  const grid = [0, 0.25, 0.5, 0.75, 1].map((f) => {
    const y = plotT + f * (plotB - plotT);
    const val = hi - f * span;
    return `<line x1="${plotL}" y1="${y.toFixed(1)}" x2="${plotR}" y2="${y.toFixed(1)}" stroke="#2E3040" stroke-opacity=".55" stroke-width="1"/><text x="${plotR + 8}" y="${(y + 4).toFixed(1)}" fill="#A0A3B5" font-family="Spline Sans Mono, monospace" font-size="10">${fmtNum(val)}</text>`;
  }).join('');
  // MA5/MA10 from full bars for continuity
  const maLine = (period) => {
    const pts = [];
    for (let i = w.start; i <= w.end; i++) {
      if (i < period - 1) continue;
      let sum = 0;
      for (let j = i - period + 1; j <= i; j++) sum += bars[j].close;
      pts.push(`${xOf(i - w.start).toFixed(1)},${yOf(sum / period).toFixed(1)}`);
    }
    return pts.length > 1 ? `<polyline points="${pts.join(' ')}" fill="none" stroke="#9EA2B8" stroke-width="1.1" stroke-opacity=".75" stroke-linejoin="round"/>` : '';
  };
  const candles = visible.map((b, i) => {
    const up = b.close >= b.open;
    const color = up ? '#FF7E86' : '#4ADE80';
    const cx = xOf(i);
    const yOpen = yOf(b.open), yClose = yOf(b.close), yHigh = yOf(b.high), yLow = yOf(b.low);
    const yTop = Math.min(yOpen, yClose), h = Math.max(1, Math.abs(yClose - yOpen));
    const vh = ((b.volume || 0) / maxVol) * (volBot - volTop);
    return `<g><line x1="${cx.toFixed(1)}" y1="${yHigh.toFixed(1)}" x2="${cx.toFixed(1)}" y2="${yLow.toFixed(1)}" stroke="${color}" stroke-width="1"/><rect x="${(cx - bodyW / 2).toFixed(1)}" y="${yTop.toFixed(1)}" width="${bodyW.toFixed(1)}" height="${h.toFixed(1)}" fill="${up ? '#FF7E86' : color}" fill-opacity="${up ? '0.82' : '0.55'}" stroke="${color}" stroke-width="0.8"/><rect x="${(cx - bodyW / 2).toFixed(1)}" y="${(volBot - vh).toFixed(1)}" width="${bodyW.toFixed(1)}" height="${Math.max(1, vh).toFixed(1)}" fill="${color}" fill-opacity=".45"/></g>`;
  }).join('');
  const labels = [];
  const tickCount = Math.min(5, n);
  for (let t = 0; t < tickCount; t++) {
    const i = Math.round((t / Math.max(1, tickCount - 1)) * (n - 1));
    labels.push(`<text x="${xOf(i).toFixed(1)}" y="${H - 10}" text-anchor="middle" fill="#A0A3B5" font-family="Spline Sans Mono, monospace" font-size="10">${esc(visible[i].date.slice(5))}</text>`);
  }
  // news/event markers from workspace materials linked to this symbol
  const markers = [];
  for (const item of latestNewsItems()) {
    if (String(item.metadata?.market?.symbol || '').toUpperCase() !== String(k.symbol).toUpperCase()) continue;
    const pub = item.published_at || item.first_seen_at || '';
    const date = fmtDateOnly(pub);
    const idx = bars.findIndex((b) => b.date === date);
    if (idx < w.start || idx > w.end) continue;
    const cx = xOf(idx - w.start);
    const p = fmtParts(pub);
    const afterClose = p && (Number(p.hour) > 15 || (Number(p.hour) === 15 && Number(p.minute) > 0));
    const label = `${fmtClock(pub)}${afterClose ? ' 盘后' : ''} 发布`;
    markers.push(`<line x1="${cx.toFixed(1)}" y1="${plotT}" x2="${cx.toFixed(1)}" y2="${volBot}" stroke="#A5B0FF" stroke-dasharray="3 3" stroke-width="1.2"/><circle cx="${cx.toFixed(1)}" cy="${plotT}" r="4" fill="#A5B0FF"/><text x="${Math.min(cx + 6, plotR - 70).toFixed(1)}" y="${plotT - 5}" fill="#A5B0FF" font-family="Spline Sans Mono, monospace" font-size="10">${esc(label)}</text>`);
  }
  box.innerHTML = `<div class="chart-svg-wrap"><svg id="market-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="${esc(k.name)} ${esc(k.symbol)} K 线图">
    ${grid}
    ${maLine(5)}${maLine(10)}
    <g>${candles}</g>
    ${markers.join('')}
    <g id="chart-crosshair" style="display:none"><line id="cross-x" x1="0" y1="${plotT}" x2="0" y2="${volBot}" stroke="#A5B0FF" stroke-opacity=".55" stroke-width="1"/><line id="cross-y" x1="${plotL}" y1="0" x2="${plotR}" y2="0" stroke="#A5B0FF" stroke-opacity=".35" stroke-width="1"/></g>
    ${labels.join('')}
    <text x="${plotL}" y="${H - 10}" fill="#A0A3B5" font-family="Spline Sans Mono, monospace" font-size="10">MA5 / MA10</text>
  </svg><div id="chart-hover" class="chart-hover" hidden></div></div>`;
  chartGeo = { bars, w, W, H, plotL, plotR, plotT, plotB, volTop, volBot, xOf, step, n };
  updateChartFoot();
  bindChartInteractions();
}
function bindChartInteractions() {
  const svg = $('market-svg');
  const wrap = svg?.closest('.chart-svg-wrap');
  const hover = $('chart-hover');
  if (!svg || !wrap || !chartGeo) return;
  const toIndex = (clientX) => {
    const rect = svg.getBoundingClientRect();
    const x = ((clientX - rect.left) / rect.width) * chartGeo.W;
    const rel = Math.floor((x - chartGeo.plotL) / chartGeo.step);
    return Math.max(0, Math.min(chartGeo.n - 1, rel));
  };
  const showHover = (clientX, clientY) => {
    if (!hover || !chartGeo) return;
    const i = toIndex(clientX);
    const b = chartGeo.bars[chartGeo.w.start + i];
    if (!b) return;
    const cx = chartGeo.xOf(i);
    const c = $('chart-crosshair'); if (c) c.style.display = '';
    const lx = $('cross-x'), ly = $('cross-y');
    if (lx) { lx.setAttribute('x1', cx); lx.setAttribute('x2', cx); }
    if (ly) { ly.setAttribute('y1', 0); ly.setAttribute('y2', chartGeo.volBot); }
    const rect = svg.getBoundingClientRect();
    const leftPx = Math.min(rect.width - 190, Math.max(8, (cx / chartGeo.W) * rect.width + 12));
    hover.innerHTML = `<b>${esc(b.date)}</b>  开 ${fmtNum(b.open)}  高 ${fmtNum(b.high)}<br>低 ${fmtNum(b.low)}  收 ${fmtNum(b.close)}  量 ${fmtNum(b.volume, 0)}`;
    hover.style.left = `${leftPx}px`;
    hover.style.top = '12px';
    hover.hidden = false;
  };
  svg.addEventListener('mousemove', (e) => {
    if (chartDrag) {
      const rect = svg.getBoundingClientRect();
      const deltaPx = e.clientX - chartDrag.startX;
      const deltaIdx = Math.round((deltaPx / rect.width) * chartGeo.W / Math.max(0.001, chartGeo.step));
      const len = chartGeo.w.end - chartGeo.w.start;
      let start = chartDrag.startStart - deltaIdx;
      start = Math.max(0, Math.min(chartGeo.bars.length - 1 - len, start));
      view.market.window = { start, end: start + len };
      drawMarketChart(klineData);
      if (mathDebouncedRef()) syncChartRef();
      return;
    }
    showHover(e.clientX, e.clientY);
  });
  svg.addEventListener('mouseleave', () => {
    const c = $('chart-crosshair'); if (c) c.style.display = 'none';
    if (hover) hover.hidden = true;
  });
  svg.addEventListener('mousedown', (e) => {
    if (e.button !== 0) return;
    chartDrag = { startX: e.clientX, startStart: chartGeo.w.start, len: chartGeo.w.end - chartGeo.w.start };
    svg.style.cursor = 'grabbing';
  });
  window.onmouseup = () => { if (chartDrag) { chartDrag = null; const s = $('market-svg'); if (s) s.style.cursor = 'grab'; } };
  svg.style.cursor = 'grab';
  svg.addEventListener('wheel', (e) => {
    e.preventDefault();
    if (!chartGeo || chartGeo.bars.length < 2) return;
    const rect = svg.getBoundingClientRect();
    const x = ((e.clientX - rect.left) / rect.width) * chartGeo.W;
    const anchor = Math.max(0, Math.min(chartGeo.n - 1, (x - chartGeo.plotL) / chartGeo.step));
    const w = { ...chartGeo.w };
    const len = w.end - w.start + 1;
    const factor = e.deltaY > 0 ? 1.35 : 0.74;
    const newLen = Math.max(2, Math.min(chartGeo.bars.length, Math.round(len * factor)));
    if (newLen === len) return;
    const centerIdx = w.start + anchor;
    let start = Math.round(centerIdx - anchor * (newLen - 1) / Math.max(1, len - 1));
    start = Math.max(0, Math.min(chartGeo.bars.length - newLen, start));
    view.market.window = { start, end: start + newLen - 1 };
    drawMarketChart(klineData);
    if (mathDebouncedRef()) syncChartRef();
  }, { passive: false });
  svg.addEventListener('dblclick', () => {
    if (!klineData?.bars?.length) return;
    resetMarketWindow(klineData.bars);
    drawMarketChart(klineData);
    if (mathDebouncedRef()) syncChartRef();
  });
}
const mathDebouncedRef = () => true;
function syncChartRef() {
  if (activeTab !== 'market') return;
  const k = klineData;
  if (!k || !k.bars?.length) {
    refs = refs.filter((r) => !(r.auto && r.autoGroup === 'market'));
    renderRefChips(); saveDraftBundle();
    return;
  }
  const w = clampMarketWindow(k.bars);
  const first = k.bars[w.start], last = k.bars[w.end];
  const ref = {
    key: `chart:${k.vt_symbol || k.symbol}:${k.interval}`,
    kind: 'chart', symbol: k.vt_symbol || k.symbol, interval: k.interval,
    title: `${k.name || k.symbol} ${k.symbol} · ${k.interval_label || k.interval}`,
    period: k.interval_label || k.interval,
    start: first.date, end: last.date,
    visible_range: `${first.date} ~ ${last.date}`,
    source: k.source_label || k.source || '本地数据湖',
    unit: k.unit || '',
  };
  setAutoRef('market', ref);
}

// ---------------- research screen ----------------
function renderActiveScreen() {
  if (activeTab === 'data') renderCatalog();
  else if (activeTab === 'news') renderNewsScreen();
  else if (activeTab === 'market') renderMarketScreen();
  else renderResearchScreen();
}
function renderResearchScreen() {
  const overview = $('research-overview');
  const thread = $('research-thread');
  if (!overview || !thread) return;
  renderBanners();
  if (view.research.mode === 'thread') {
    overview.hidden = true;
    thread.hidden = false;
    renderThread();
  } else {
    thread.hidden = true;
    overview.hidden = false;
    renderOverview();
  }
  if (view.research.drawerOpen) renderResearchDrawer();
}
function renderOverview() {
  const box = $('research-overview');
  if (!box) return;
  const prevScroll = window.scrollY || view.research.scrollY || 0;
  if (workspaceStatus.loading && !workspaceStatus.loaded) {
    box.innerHTML = `<div class="research-overview"><div class="panel skeleton-panel" aria-live="polite"><div class="muted small">加载本地研究概览…</div><div class="skeleton-line" style="width:76%;height:26px"></div><div class="skeleton-line" style="width:88%"></div></div><div class="panel skeleton-panel"><div class="skeleton-line" style="width:100%;height:64px"></div></div><div class="panel skeleton-panel"><div class="skeleton-line" style="width:100%;height:88px"></div></div></div>`;
    return;
  }
  if (workspaceStatus.error) {
    box.innerHTML = `<div class="research-overview"><div class="panel empty-panel"><b>研究首页加载失败</b>${esc(workspaceStatus.error)}<div class="empty-actions"><button class="pill-btn" type="button" data-retry-workspace>重试</button></div></div></div>`;
    return;
  }
  const ov = workspace?.overview || {};
  const latest = ov.latest_change;
  const msgs = state?.messages || [];
  const markets = ov.markets || [];
  const news = ov.news || [];
  const latestHtml = latest ? `
    <div class="latest-content">
      <h2 class="latest-title">${esc(latest.title || latest.id)}</h2>
      ${latest.summary ? `<p class="latest-summary">${esc(latest.summary)}</p>` : ''}
      <div class="latest-meta">
        <span>${esc(fmtShort(latest.published_at || latest.first_seen_at) || '时间未知')}</span><span>·</span>
        <span>${esc(latest.source || '来源未知')}</span>
        ${latest.simulated ? '<span class="badge-sim">模拟样例</span>' : ''}
      </div>
    </div>
    <div class="latest-actions"><button class="text-btn" type="button" data-open-news="${esc(latest.id)}">查看原件 / 详情</button>${latest.url && !String(latest.url).startsWith('fixture:') ? `<span class="muted small">${esc(latest.url)}</span>` : ''}</div>
  ` : `<div class="latest-content"><h2 class="latest-title">暂无本地更新</h2><p class="latest-summary muted">没有可展示的新变化时不编造摘要；可前往数据目录查看已有数据，或在研究库录入资料。</p></div>`;
  const continueHtml = msgs.length ? `<div class="continue-strip"><span>当前会话已有 ${msgs.length} 条消息，可继续原话题。</span><button class="pill-btn" type="button" data-continue-thread>继续当前研究</button></div>` : '';
  const marketHtml = markets.length ? `<div class="panel market-strip">${markets.map((m) => `
      <button type="button" class="market-card" data-open-market="${esc(m.code)}">
        <div class="market-card-main">
          <span class="market-card-name">${esc(m.name || m.code)}</span>
          <div class="market-card-price-row"><span class="market-card-price">${fmtNum(m.price)}</span><span class="market-card-change ${pctClass(m.change_pct)}">${pctText(m.change_pct)}</span></div>
          <span class="market-card-meta">${esc([m.date ? `${m.date} 收盘` : '最近更新未知', m.unit || '单位未标注', m.source_label || m.source || '来源未知'].join(' · '))}</span>
        </div>
        ${sparklineSvg(m.spark)}
      </button>`).join('')}</div>` : `<div class="panel empty-panel"><b>暂无关注的自选行情</b>首版按明确自选与已有记录展示；去行情页查看本地自选，若为空不会显示演示标的。<div class="empty-actions"><button class="pill-btn" type="button" data-goto-market>去行情</button><button class="pill-btn" type="button" data-goto-data>去数据目录</button></div></div>`;
  const newsHtml = news.length ? `<div class="panel news-rows">${news.map((n) => `
      <button type="button" class="news-row-btn" data-open-news="${esc(n.id)}">
        <span class="news-row-main"><span class="news-row-time">${esc(fmtClock(n.published_at || n.first_seen_at))}</span><span class="news-row-title">${esc(n.title || n.id)}</span></span>
        <span class="news-row-source">${esc(n.source || '')}${n.simulated ? ' · 样例' : ''}</span>
      </button>`).join('')}</div>` : `<div class="panel empty-panel">${latest ? '暂无更多重要新闻（首条变化已按原文去重，不重复展示同一原件）。' : '暂无重要新闻。'}</div>`;
  box.innerHTML = `<div class="research-overview">
    <section class="panel latest-panel" aria-labelledby="latest-heading">
      <div class="latest-head">
        <h2 id="latest-heading">最近更新</h2>
        <button id="history-btn" class="history-trigger" type="button" aria-haspopup="dialog">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/><path d="M12 7v5l3 2"/></svg>
          <span>研究记录</span>
        </button>
      </div>
      ${latestHtml}
      ${continueHtml}
    </section>
    <section class="overview-section" aria-labelledby="key-markets-heading">
      <div class="overview-section-head"><h2 id="key-markets-heading" class="section-head-h">重要行情</h2></div>
      ${marketHtml}
    </section>
    <section class="overview-section" aria-labelledby="key-news-heading">
      <div class="overview-section-head"><h2 id="key-news-heading" class="section-head-h">重要新闻</h2></div>
      ${newsHtml}
    </section>
  </div>`;
  if ($('history-btn')) $('history-btn').addEventListener('click', openResearchDrawer);
  box.querySelectorAll('[data-open-news]').forEach((el) => el.addEventListener('click', () => openNewsFromAnywhere(el.dataset.openNews)));
  box.querySelectorAll('[data-open-market]').forEach((el) => el.addEventListener('click', () => openMarket(el.dataset.openMarket, 'd', { fromCitation: false })));
  box.querySelectorAll('[data-continue-thread]').forEach((el) => el.addEventListener('click', () => { view.research.mode = 'thread'; renderResearchScreen(); window.scrollTo({ top: 0 }); }));
  box.querySelectorAll('[data-goto-market]').forEach((el) => el.addEventListener('click', () => switchTab('market')));
  box.querySelectorAll('[data-goto-data]').forEach((el) => el.addEventListener('click', () => switchTab('data')));
  if (prevScroll && view.research.mode === 'overview' && window.scrollY === 0) window.scrollTo({ top: prevScroll });
}
async function openNewsFromAnywhere(id) {
  if (!findNews(id)) {
    // maybe event/material not in news list; load materials/find
    const item = workspace?.overview?.latest_change;
    if (item && String(item.id) === String(id)) {
      switchTab('news');
      // latest change likely in news list; toast if not
      if (!findNews(id)) toast('该记录不在新闻列表中；可在数据目录查看本地资料');
      return;
    }
    toast('未找到对应的本地新闻资料');
    return;
  }
  switchTab('news');
  selectNews(id, { attach: true });
}
function openResearchDrawer() {
  view.research.drawerOpen = true;
  renderResearchDrawer();
  $('research-drawer').hidden = false;
  $('drawer-backdrop-2').hidden = false;
  $('drawer-backdrop-2').style.display = 'block';
}
function closeResearchDrawer() {
  view.research.drawerOpen = false;
  const d = $('research-drawer'); if (d) d.hidden = true;
  const b = $('drawer-backdrop-2'); if (b) { b.hidden = true; b.style.display = 'none'; }
}
function renderResearchDrawer() {
  const sl = $('session-list');
  const rl = $('research-records');
  if (sl) {
    if (!sessions.length) sl.innerHTML = '<div class="list-empty">暂无 Pi 会话</div>';
    else sl.innerHTML = sessions.map((s) => {
      const current = s.key === currentSessionKey;
      const title = s.name || s.firstMessage || `新研究问题 · ${String(s.id || '').slice(0, 8)}`;
      const meta = [fmtShort(s.modified), s.messageCount ? `${s.messageCount} 条消息` : '空会话', s.locked ? '被占用/只读' : ''].filter(Boolean).join(' · ');
      return `<button type="button" class="session-item${current ? ' current' : ''}" data-session-key="${esc(s.key)}">
        <span class="session-title">${esc(title)}</span>
        <span class="session-meta">${esc(meta)}</span>
      </button>`;
    }).join('');
    sl.querySelectorAll('[data-session-key]').forEach((btn) => btn.addEventListener('click', () => switchSession(btn.dataset.sessionKey)));
  }
  if (rl) {
    const rec = workspace?.overview?.records || {};
    const theses = rec.theses || [], events = rec.events || [];
    if (!theses.length && !events.length) { rl.innerHTML = '<div class="list-empty">暂无长期研究记录（研究库为空）</div>'; return; }
    const rows = [];
    for (const t of theses) rows.push({ kind: '观点', title: t.title || t.id, meta: `${t.symbol || ''}${t.topic ? ` · ${t.topic}` : ''} · ${t.status || ''} · ${fmtShort(t.updated_at)}`, data: t });
    for (const e of events) rows.push({ kind: '事件', title: e.title || e.id, meta: `${e.status || ''} · ${fmtShort(e.updated_at)}`, data: e });
    rl.innerHTML = rows.map((r, i) => `<button type="button" class="record-item" data-record-index="${i}">
      <span class="record-title"><span class="badge-sim" style="margin-right:6px">${esc(r.kind)}</span>${esc(r.title)}</span>
      <span class="session-meta">${esc(r.meta)}</span>
    </button>`).join('');
    rl.querySelectorAll('[data-record-index]').forEach((btn) => btn.addEventListener('click', () => openRecordDrawer(rows[Number(btn.dataset.recordIndex)])));
  }
}
function openRecordDrawer(record) {
  if (!record) return;
  $('drawer-title').textContent = `研究记录 · ${record.kind}`;
  const data = record.data || {};
  $('drawer-body').innerHTML = `<div class="muted small">本地研究库只读摘要（完整版本/证据管理在 v0.4.8 接入）</div>
    <table class="kv">${Object.entries(data).filter(([, v]) => v !== null && v !== undefined && v !== '').map(([k, v]) => `<tr><th>${esc(k)}</th><td>${esc(typeof v === 'object' ? JSON.stringify(v) : v)}</td></tr>`).join('')}</table>`;
  showGenericDrawer();
}

// thread / messages
function parseRefsText(refText) {
  const out = [];
  for (const block of String(refText || '').split(/\n---\s*\n?/)) {
    const lines = block.replace(/^\[本地参考资料\]\s*/, '').split('\n');
    const get = (label) => {
      const line = lines.find((l) => l.startsWith(`${label}：`));
      return line ? line.slice(label.length + 1).trim() : '';
    };
    const title = get('标题'); const id = get('资料 ID'); const type = get('类型'); const source = get('来源');
    if (title || id) out.push({ id, title: title || id, type, source, url: get('链接'), raw: block.trim() });
  }
  return out;
}
function splitUserRefText(text) {
  const raw = String(text ?? '');
  if (!raw.startsWith('[本地参考资料]') || !raw.includes('[用户问题]')) return { question: raw, refBlock: '' };
  const idx = raw.lastIndexOf('[用户问题]');
  return { refBlock: raw.slice(0, idx).trim(), question: raw.slice(idx + '[用户问题]'.length).trim() };
}
function buildCitationTokens() {
  const tokens = [];
  const seen = new Set();
  const push = (text, kind, value, title) => {
    const t = String(text || '').trim();
    if (t.length < 2 || seen.has(`${kind}:${t}`)) return;
    seen.add(`${kind}:${t}`);
    tokens.push({ text: t, kind, value, title: title || t });
  };
  for (const n of latestNewsItems()) {
    push(n.title, 'material', n.id, n.title);
    if (String(n.id).length >= 3) push(n.id, 'material', n.id, n.title);
    if (n.source && n.source.length >= 4) push(n.source, 'material', n.id, n.title);
  }
  for (const r of workspace?.market?.rows || []) {
    push(r.code, 'symbol', r.code, r.name || r.code);
    if (r.name && r.name.length >= 2) push(r.name, 'symbol', r.code, r.name);
  }
  return tokens.sort((a, b) => b.text.length - a.text.length);
}
function linkifyText(raw) {
  const text = String(raw ?? '');
  const tokens = buildCitationTokens();
  if (!tokens.length) return esc(text);
  const byText = new Map(tokens.map((t) => [t.text, t]));
  const re = new RegExp(tokens.map((t) => escapeReg(t.text)).join('|'), 'g');
  let out = '';
  let last = 0;
  let m;
  while ((m = re.exec(text))) {
    const token = byText.get(m[0]);
    if (!token) continue;
    // avoid matching inside longer ASCII identifiers
    if (token.kind === 'symbol' && /^[A-Za-z0-9]+$/.test(token.text)) {
      const before = text[m.index - 1] || '', after = text[m.index + token.text.length] || '';
      if (/[A-Za-z0-9]/.test(before) || /[A-Za-z0-9]/.test(after)) continue;
    }
    out += esc(text.slice(last, m.index));
    if (token.kind === 'material') out += `<button type="button" class="citation-link" data-open-material="${esc(token.value)}" title="打开资料：${esc(token.title)}">${esc(m[0])}</button>`;
    else out += `<button type="button" class="citation-link" data-open-symbol="${esc(token.value)}" title="打开行情：${esc(token.title)}">${esc(m[0])}</button>`;
    last = m.index + m[0].length;
  }
  out += esc(text.slice(last));
  return out;
}
function appendParagraphs(container, text, { linkify = false } = {}) {
  const clean = String(text ?? '').replace(/\r\n/g, '\n');
  for (const para of clean.split(/\n{2,}/)) {
    if (!para.trim()) continue;
    const p = document.createElement('p');
    if (linkify) p.innerHTML = linkifyText(para); else p.textContent = para;
    container.appendChild(p);
  }
}
function renderContentBlocks(container, blocks, meta = {}) {
  let hasVisible = false;
  for (const part of Array.isArray(blocks) ? blocks : []) {
    if (!part || typeof part !== 'object') continue;
    if (part.type === 'text' && String(part.text || '').trim()) {
      appendParagraphs(container, part.text, { linkify: !!meta.linkify });
      hasVisible = true;
    } else if (part.type === 'thinking' && String(part.text || '').trim()) {
      const det = document.createElement('details');
      det.innerHTML = '<summary>思考过程（折叠）</summary>';
      const pre = document.createElement('pre'); pre.textContent = part.text;
      det.appendChild(pre); container.appendChild(det);
    } else if (part.type === 'toolCall') {
      const det = document.createElement('details');
      det.innerHTML = `<summary>工具调用：${esc(part.name || 'unknown')}</summary>`;
      const pre = document.createElement('pre'); pre.textContent = JSON.stringify(part.arguments ?? {}, null, 2);
      det.appendChild(pre); container.appendChild(det);
    } else if (part.type === 'image') {
      if (part.missing || !part.dataUrl) {
        const ph = document.createElement('div');
        ph.className = 'missing-attachment';
        ph.textContent = `附件缺失（${part.mimeType || '图片'} 无可显示内容，只保留原引用）`;
        container.appendChild(ph); hasVisible = true;
      } else {
        const img = document.createElement('img'); img.src = part.dataUrl; img.alt = '会话图片附件'; container.appendChild(img); hasVisible = true;
      }
    }
  }
  if (!hasVisible && !container.querySelector('.missing-attachment, img')) {
    const p = document.createElement('p'); p.className = 'muted'; p.textContent = meta.emptyText || '（无文本内容）'; container.appendChild(p);
  }
}
function createUserSubmittedElement(ev) {
  const wrap = document.createElement('article');
  wrap.className = 'msg user';
  const head = document.createElement('div'); head.className = 'msg-head';
  head.innerHTML = `<span class="msg-role">我</span><span class="muted">${esc(fmtTime(ev.at))}</span>`;
  const bubble = document.createElement('div'); bubble.className = 'msg-bubble';
  if (ev.references?.length) {
    const chips = document.createElement('div'); chips.className = 'msg-refs';
    chips.innerHTML = ev.references.map((r) => `<span class="ref-chip" title="${esc(r.source || '')}"><span class="ref-kind">${r.kind === 'chart' ? '图表' : r.kind === 'url' ? '网址' : r.kind === 'attachment' ? '附件' : '资料'}</span><span class="ref-label">${esc(r.title || r.id)}${r.period ? ` · ${esc(r.period)}` : ''}</span></span>`).join('');
    bubble.appendChild(chips);
  }
  const txt = document.createElement('div'); appendParagraphs(txt, ev.text || ''); bubble.appendChild(txt);
  wrap.append(head, bubble);
  return wrap;
}
function stateHasUserText(text) {
  const needle = String(text || '').trim();
  if (!needle) return false;
  return (state?.messages || []).some((m) => {
    if (m.role !== 'user') return false;
    const raw = (m.content || []).filter((p) => p.type === 'text').map((p) => p.text).join('\n');
    const { question } = splitUserRefText(raw);
    return question.trim() === needle || raw.includes(needle);
  });
}
function renderMessageElement(msg) {
  if (!msg || msg.role === 'system') return null;
  const role = msg.role;
  const el = document.createElement('article');
  el.className = `msg ${role}`;
  if (role === 'user') {
    const textAll = (msg.content || []).filter((p) => p.type === 'text').map((p) => p.text).join('\n');
    const { question, refBlock } = splitUserRefText(textAll);
    const parsed = parseRefsText(refBlock);
    const head = document.createElement('div'); head.className = 'msg-head';
    head.innerHTML = `<span class="msg-role">我</span><span class="muted">${esc(fmtTime(msg.timestamp))}</span>`;
    const bubble = document.createElement('div'); bubble.className = 'msg-bubble';
    if (parsed.length) {
      const chips = document.createElement('div'); chips.className = 'msg-refs';
      chips.innerHTML = parsed.map((r) => `<span class="ref-chip" title="${esc(r.source || r.type || '')}"><span class="ref-kind">${esc(r.type?.includes('图表') || r.type?.includes('行情') ? '图表' : r.type?.includes('网址') ? '网址' : '资料')}</span><span class="ref-label">${esc(r.title)}</span></span>`).join('');
      bubble.appendChild(chips);
    }
    if (refBlock) {
      const det = document.createElement('details');
      det.innerHTML = '<summary>当时引用的本地资料（折叠）</summary>';
      const pre = document.createElement('pre'); pre.textContent = refBlock; det.appendChild(pre); bubble.appendChild(det);
    }
    const txt = document.createElement('div'); appendParagraphs(txt, question); bubble.appendChild(txt);
    for (const part of msg.content || []) {
      if (part.type === 'image') {
        if (part.missing || !part.dataUrl) { const ph = document.createElement('div'); ph.className = 'missing-attachment'; ph.textContent = `附件缺失（${part.mimeType || '图片'} 无可显示内容，只保留原引用）`; bubble.appendChild(ph); }
        else { const img = document.createElement('img'); img.src = part.dataUrl; img.alt = '用户图片附件'; bubble.appendChild(img); }
      }
    }
    el.append(head, bubble);
    return el;
  }
  if (role === 'toolResult' || role === 'tool') {
    const det = document.createElement('details'); det.className = 'tool-log';
    const sum = document.createElement('summary');
    sum.innerHTML = `<span class="tool-name">${esc(msg.toolName || 'tool')}</span><span class="muted">${esc(fmtTime(msg.timestamp, { seconds: true }))}</span><span class="${msg.isError ? 'tool-err' : 'muted'}">${msg.isError ? '工具返回错误' : '历史工具结果（折叠）'}</span>`;
    det.appendChild(sum);
    const body = document.createElement('div'); renderContentBlocks(body, msg.content, { emptyText: '（工具无文本输出）' }); det.appendChild(body);
    el.appendChild(det); return el;
  }
  const head = document.createElement('div'); head.className = 'msg-head';
  const modelLabel = msg.model ? `${msg.provider || ''}/${msg.model}` : '';
  head.innerHTML = `<span class="msg-role">${role === 'assistant' ? '研究助手' : esc(role)}</span><span class="muted">${esc(modelLabel)}</span><span class="muted">${esc(fmtTime(msg.timestamp))}</span>`;
  const bubble = document.createElement('div'); bubble.className = 'msg-bubble';
  renderContentBlocks(bubble, msg.content, { linkify: true, emptyText: msg.stopReason === 'aborted' ? '（已停止）' : '（无文本内容）' });
  if (msg.stopReason === 'aborted') { const st = document.createElement('div'); st.className = 'msg-stopped'; st.textContent = '已停止'; bubble.appendChild(st); }
  if (msg.errorMessage && msg.stopReason !== 'aborted') { const er = document.createElement('div'); er.className = 'msg-error'; er.textContent = `失败：${msg.errorMessage}`; bubble.appendChild(er); }
  el.append(head, bubble);
  return el;
}
function renderThread() {
  const box = $('transcript');
  if (!box) return;
  clearStreaming();
  const meta = $('thread-meta');
  if (meta) {
    if (state?.session) {
      const bits = [];
      if (state.session.id) bits.push(state.session.id.slice(0, 8));
      if (state.session.branchPoints) bits.push(`分支 ${state.session.branchPoints}`);
      if (state.session.readOnly) bits.push('只读');
      if (state.session.compatibilityNote) bits.push(state.session.compatibilityNote);
      meta.textContent = bits.length ? ` · ${bits.join(' · ')}` : '';
    } else meta.textContent = '';
  }
  const messages = state?.messages || [];
  if (pendingUserEvent && stateHasUserText(pendingUserEvent.text)) pendingUserEvent = null;
  const showPending = !!pendingUserEvent && !stateHasUserText(pendingUserEvent.text);
  if (!messages.length && !showPending) {
    box.innerHTML = `<div class="panel empty-panel"><b>还没有对话</b>在底部输入问题并发送；发送时只会使用当前可见的引用。你也可以点击“返回概览”继续阅读本地更新。</div>`;
    return;
  }
  box.innerHTML = '';
  for (const msg of messages) {
    const el = renderMessageElement(msg);
    if (el) box.appendChild(el);
  }
  if (showPending) box.appendChild(createUserSubmittedElement(pendingUserEvent));
}
function showComposerStatus(text, cls = '') {
  const el = $('run-status');
  if (!el) return;
  el.className = `run-status ${cls}`.trim();
  el.textContent = text || '';
}

// ---------------- streaming / transcript events ----------------
let streamingEl = null;
let streamingTextEl = null;
let streamingThinkingEl = null;
function clearStreaming() { streamingEl = null; streamingTextEl = null; streamingThinkingEl = null; }
function ensureStreamingBubble() {
  if (view.research.mode !== 'thread') { view.research.mode = 'thread'; renderResearchScreen(); }
  const empty = $('transcript')?.querySelector('.empty-panel'); if (empty) empty.remove();
  if (streamingEl && document.body.contains(streamingEl)) return streamingEl;
  const wrap = document.createElement('article');
  wrap.className = 'msg assistant';
  wrap.innerHTML = `<div class="msg-head"><span class="msg-role">研究助手</span><span class="muted">生成中…</span></div><div class="msg-bubble"><div class="msg-text"></div><details class="thinking-box" hidden><summary>思考过程（折叠）</summary><pre></pre></details></div>`;
  streamingEl = wrap;
  streamingTextEl = wrap.querySelector('.msg-text');
  streamingThinkingEl = wrap.querySelector('.thinking-box pre');
  $('transcript').appendChild(wrap);
  streamingEl.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  return wrap;
}
function appendStreamParagraph(container, text) {
  const p = document.createElement('p');
  p.textContent = text;
  container.appendChild(p);
}

// ---------------- citations / return ----------------
function saveReturnContext(fromMode) {
  returnContext = { tab: activeTab, scrollY: window.scrollY, focus: document.activeElement?.id || null, researchMode: fromMode || view.research.mode };
  $('return-bar').hidden = false;
  $('return-label').textContent = '已从回答打开资料；返回后恢复原回答位置。';
}
function clearReturnContext() {
  returnContext = null;
  $('return-bar').hidden = true;
  $('return-label').textContent = '';
}
async function returnFromCitation() {
  const ctx = returnContext;
  clearReturnContext();
  if (!ctx) return;
  await switchTab('research', { keepReturn: true });
  view.research.mode = ctx.researchMode === 'overview' ? 'overview' : 'thread';
  renderResearchScreen();
  requestAnimationFrame(() => {
    window.scrollTo({ top: ctx.scrollY || 0 });
    if (ctx.focus && $(ctx.focus)) $(ctx.focus).focus({ preventScroll: true });
  });
}
function openMaterialFromCitation(id) {
  saveReturnContext('thread');
  if (findNews(id)) {
    switchTab('news', { keepReturn: true, selectNewsId: id, attachNews: false });
  } else {
    openNewsFromAnywhere(id);
  }
}
function openSymbolFromCitation(symbol) {
  saveReturnContext('thread');
  openMarket(symbol, 'd', { attach: false, fromCitation: true });
}

// ---------------- tabs / state restore ----------------
function captureTabState(tab) {
  const v = view[tab];
  v.scrollY = window.scrollY || document.documentElement.scrollTop || 0;
  const ae = document.activeElement;
  if (ae && ae.id) v.focus = ae.id;
  if (tab === 'news') {
    const list = $('news-list'), reader = $('news-reader');
    if (list) v.listScroll = list.scrollTop;
    if (reader) v.readerScroll = reader.scrollTop;
  }
  if (tab === 'market') {
    const list = $('watchlist-list');
    if (list) v.listScroll = list.scrollTop;
  }
}
function restoreTabState(tab) {
  const v = view[tab];
  requestAnimationFrame(() => {
    if (v.scrollY) window.scrollTo({ top: v.scrollY });
    if (tab === 'news') {
      const list = $('news-list'), reader = $('news-reader');
      if (list && v.listScroll) list.scrollTop = v.listScroll;
      if (reader && v.readerScroll) reader.scrollTop = v.readerScroll;
    }
    if (tab === 'market') {
      const list = $('watchlist-list');
      if (list && v.listScroll) list.scrollTop = v.listScroll;
    }
    if (v.focus && $(v.focus)) $(v.focus).focus({ preventScroll: true });
  });
}
function setTabButtons(tab) {
  for (const t of TABS) {
    const btn = $(`tab-${t}`);
    if (!btn) continue;
    const on = t === tab;
    btn.classList.toggle('active', on);
    btn.setAttribute('aria-selected', on ? 'true' : 'false');
  }
}
function showScreen(tab) {
  for (const t of TABS) {
    const el = $(`screen-${t}`);
    if (el) el.hidden = t !== tab;
  }
}
async function switchTab(tab, opts = {}) {
  if (!TABS.includes(tab)) tab = 'research';
  const { keepReturn = false, selectNewsId = null, attachNews = true, attachChart = true, force = false } = opts;
  if (!keepReturn && returnContext) clearReturnContext();
  if (tab === activeTab && !force && !selectNewsId) {
    if (tab === 'news' && view.news.selectedId) syncAutoNewsRef();
    if (tab === 'market') await ensureKlineForMarket({ syncRef: attachChart });
    return;
  }
  captureTabState(activeTab);
  activeTab = tab;
  setTabButtons(tab);
  showScreen(tab);
  if (location.hash !== `#${tab}`) history.replaceState(null, '', `#${tab}`);
  if (!workspace && !workspaceStatus.loading) await loadWorkspace();
  if (tab === 'data') {
    renderCatalog();
    restoreTabState('data');
  } else if (tab === 'news') {
    if (selectNewsId) view.news.selectedId = selectNewsId;
    ensureNewsSelection();
    renderNewsScreen();
    if (attachNews) syncAutoNewsRef();
    restoreTabState('news');
  } else if (tab === 'market') {
    ensureMarketSelection();
    if (view.market.symbol) await ensureKlineForMarket({ syncRef: attachChart });
    else renderMarketScreen();
    restoreTabState('market');
  } else {
    renderResearchScreen();
    restoreTabState('research');
  }
}

// ---------------- composer / send ----------------
function autoResize() {
  const ta = $('prompt');
  if (!ta) return;
  ta.style.height = 'auto';
  ta.style.height = `${Math.min(132, Math.max(32, ta.scrollHeight))}px`;
}
function renderComposerHint() {
  const h = $('composer-hint');
  if (h) h.textContent = '四屏共用一个草稿；发送时才把当前可见引用交给研究。';
}
async function sendPrompt() {
  if (sending || running) return;
  const text = $('prompt').value.trim();
  if (!text) { $('prompt').focus(); return; }
  if (state?.session?.readOnly) { toast(state.session.readOnlyReason || '当前会话只读', 'warning'); return; }
  const apiRefs = refs.map(refToApi);
  const images = collectImagesFromRefs();
  const rid = (crypto.randomUUID && crypto.randomUUID()) || `req-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  sending = true; updateControls();
  if (activeTab === 'research') showComposerStatus('正在发送…');
  try {
    const out = await api('/api/messages', { method: 'POST', body: { text, clientRequestId: rid, refs: apiRefs, images } });
    lastSubmitted = { text, refs: JSON.parse(JSON.stringify(refs.map(stripRefForStorage))), suppressed: [...suppressed] };
    if (out.duplicate) {
      sending = false; running = false; updateControls();
      await refreshState(); await refreshSessions();
      if (activeTab !== 'research') await switchTab('research');
      toast('已完成（重复请求不会再次执行）');
      return;
    }
    // accepted: clear text and refs, switch to research thread
    pendingUserEvent = {
      text,
      references: refs.map((r) => ({ kind: r.kind, id: r.id || r.key, title: r.title || r.url || r.name, source: r.source || '', period: r.period || '' })),
      at: new Date().toISOString(),
    };
    $('prompt').value = ''; autoResize();
    clearRefsAfterSend(); saveDraftBundle();
    sending = false; running = true;
    view.research.mode = 'thread';
    if (activeTab !== 'research') await switchTab('research');
    else renderResearchScreen();
    updateControls();
    showComposerStatus('等待回答…');
  } catch (e) {
    sending = false; running = false; updateControls();
    // keep draft and refs; if layout changed keep active screen
    toast(`发送失败：${e.message}`, 'error');
    if (activeTab === 'research') showComposerStatus(`发送失败：${e.message}`, 'error');
    saveDraftBundle();
  }
}
async function stopPrompt() {
  if (!running) return;
  if (activeTab === 'research') showComposerStatus('正在停止…');
  try { await api('/api/abort', { method: 'POST', body: {} }); }
  catch (e) { toast(`停止失败：${e.message}`, 'error'); if (activeTab === 'research') showComposerStatus(`停止失败：${e.message}`, 'error'); }
}
function handleUrlOrImagePaste(e) {
  const text = e.clipboardData?.getData('text/plain')?.trim() || '';
  const files = [...(e.clipboardData?.files || [])];
  const imageFile = files.find((f) => /^image\//i.test(f.type));
  if (imageFile) { e.preventDefault(); handleFileList([imageFile]); return; }
  if (text && /^https?:\/\/\S+$/i.test(text) && !text.includes('\n')) {
    e.preventDefault();
    addOrUpdateRef({ key: `url:${text}`, kind: 'url', url: text, title: `网址 ${text.replace(/^https?:\/\//, '').slice(0, 48)}` }, { explicit: true });
    toast('已把网址加入引用（不会自动抓取页面）');
  }
}
async function handleFileList(files) {
  for (const file of files) {
    const mime = file.type || '';
    const name = file.name || '附件';
    if (/^image\//i.test(mime)) {
      const supports = !!state?.model?.supportsImages;
      if (!supports) {
        addOrUpdateRef({ key: `attachment:${name}:${file.size}`, kind: 'attachment', name, mime, size: file.size, isImage: true, title: `${name}（图片未发送）`, source: '当前模型不支持图片' }, { explicit: true });
        toast('当前模型不支持图片输入；已只保留文件名，可改用文字描述或上传文本文件。', 'warning');
        continue;
      }
      if (file.size > 2 * 1024 * 1024 * 3) { toast('图片过大（超过约 3MB），请压缩或改用文字。', 'warning'); continue; }
      const dataUrl = await new Promise((resolve, reject) => { const fr = new FileReader(); fr.onload = () => resolve(String(fr.result || '')); fr.onerror = reject; fr.readAsDataURL(file); });
      const data = dataUrl.includes(',') ? dataUrl.slice(dataUrl.indexOf(',') + 1) : '';
      if (!data) { toast('读取图片失败', 'error'); continue; }
      addOrUpdateRef({ key: `attachment:${name}:${file.size}`, kind: 'attachment', name, mime, size: file.size, data, previewUrl: dataUrl, title: `${name} · 图片附件` }, { explicit: true });
    } else if (mime.startsWith('text/') || /\.(txt|md|csv|tsv|json)$/i.test(name) || !mime) {
      if (file.size > 1024 * 1024) { toast('文件过大（>1MB），请截取文本片段或使用文本说明。', 'warning'); continue; }
      let text = '';
      try { text = await file.text(); } catch { text = ''; }
      if (!text.trim()) { toast(`文件 ${name} 没有可读取的文本内容`, 'warning'); continue; }
      addOrUpdateRef({ key: `attachment:${name}:${file.size}`, kind: 'attachment', name, mime: mime || 'text/plain', size: file.size, text: text.slice(0, 8000), title: `${name} · 文本附件` }, { explicit: true });
    } else {
      addOrUpdateRef({ key: `attachment:${name}:${file.size}`, kind: 'attachment', name, mime: mime || 'application/octet-stream', size: file.size, title: `${name}（未解析）` }, { explicit: true });
      toast(`暂不解析 ${name} 的正文；已保留文件名作为引用，可改用文本/CSV。`, 'warning');
    }
  }
  renderRefChips(); saveDraftBundle();
}

// ---------------- dialogs ----------------
function showDialog(dialog) {
  if (!dialog) return;
  pendingDialogId = dialog.id;
  pendingDialogKind = dialog.kind || 'confirm';
  $('dialog-title').textContent = dialog.kind === 'confirm' ? (dialog.title || '确认工具调用') : dialog.kind === 'select' ? '请选择' : dialog.kind === 'editor' ? '编辑内容' : '请输入';
  const body = $('dialog-body');
  body.innerHTML = '';
  if (dialog.message) { const p = document.createElement('p'); p.textContent = dialog.message; body.appendChild(p); }
  if (dialog.kind === 'select') {
    const sel = document.createElement('select'); sel.id = 'dialog-input';
    for (const opt of dialog.options || []) { const o = document.createElement('option'); o.value = opt; o.textContent = opt; sel.appendChild(o); }
    body.appendChild(sel);
  } else if (dialog.kind === 'input') {
    const inp = document.createElement('input'); inp.id = 'dialog-input'; inp.type = 'text'; inp.placeholder = dialog.placeholder || ''; body.appendChild(inp);
  } else if (dialog.kind === 'editor') {
    const ta = document.createElement('textarea'); ta.id = 'dialog-input'; ta.value = dialog.value || ''; body.appendChild(ta);
  }
  $('dialog-ok').textContent = dialog.kind === 'confirm' ? '允许' : '确认';
  $('dialog-cancel').textContent = dialog.kind === 'confirm' ? '拒绝' : '取消';
  const dlg = $('dialog-modal');
  if (!dlg.open) dlg.showModal();
}
function hideDialog() {
  pendingDialogId = null;
  const dlg = $('dialog-modal'); if (dlg.open) dlg.close();
  $('dialog-body').innerHTML = '';
}
async function submitDialog(approved) {
  const id = pendingDialogId; if (!id) return;
  const kind = pendingDialogKind || 'confirm';
  let payload;
  if (kind === 'confirm') payload = { id, approved };
  else {
    const el = $('dialog-input');
    payload = { id, value: approved ? (el ? el.value : null) : null };
  }
  try { await api('/api/dialog', { method: 'POST', body: payload }); }
  catch (e) { toast(e.message, 'error'); }
  hideDialog();
}

// ---------------- generic drawer / settings ----------------
function showGenericDrawer() {
  $('drawer').hidden = false;
  $('drawer-backdrop').hidden = false;
}
function closeGenericDrawer() {
  $('drawer').hidden = true;
  $('drawer-backdrop').hidden = true;
}
function openSettingsDrawer() {
  const app = state?.app || {};
  const cap = state?.capabilities || {};
  const rt = state?.runtime || {};
  const toolRows = (cap.tools || []).filter((t) => !String(t.name).startsWith('skill:'));
  $('drawer-title').textContent = '设置';
  $('drawer-body').innerHTML = `
    <div class="muted small">模型与凭据由 Pi 管理；前端不显示也不保存 API Key。</div>
    <h3>模型与凭据</h3>
    <table class="kv">
      <tr><th>当前模型</th><td>${esc(cap.model ? `${cap.model.provider}/${cap.model.id}` : '未配置（仍可阅读本地资料）')}</td></tr>
      <tr><th>图片输入</th><td>${cap.model ? (cap.model.supportsImages ? '支持（按模型能力）' : '不支持；图片只保留文件名，需改用文字/文本文件') : '无模型'}</td></tr>
      <tr><th>Pi 版本</th><td>${esc(cap.piVersion || '')}</td></tr>
      <tr><th>凭据引用</th><td>${esc(rt.agentDir ? `${rt.agentDir}\\auth.json（由 Pi 读取，不在页面出现）` : '由 PI_CODING_AGENT_DIR 管理')}</td></tr>
    </table>
    <h3>数据位置</h3>
    <table class="kv">
      <tr><th>工作区</th><td>${esc(rt.cwd || app.rootLabel || '')}</td></tr>
      <tr><th>Pi 配置</th><td>${esc(rt.agentDir || '')}</td></tr>
      <tr><th>数据目录</th><td>${esc(rt.dataDir || '')}</td></tr>
      <tr><th>研究目录</th><td>${esc(rt.researchDir || '')}</td></tr>
      <tr><th>旧版入口</th><td><a href="${esc(app.legacyUrl || '#')}" target="_blank" rel="noreferrer">${esc(app.legacyUrl || '')}</a></td></tr>
    </table>
    <h3>偏好说明</h3>
    <ul>
      <li>四屏共用一个草稿；切换到其他 Tab 或返回概览不会丢。</li>
      <li>草稿与引用按研究问题（Pi 会话）分别保存在本机浏览器；刷新不会把 A 问题的草稿带入 B 问题。</li>
      <li>当前版本只离线读取本地数据；公开新闻源/持续跟踪/来源添加分别在 v0.4.6、v0.4.7 等版本接入。</li>
    </ul>
    <h3>实际可用能力（工具 ${toolRows.length} · 技能 ${(cap.skills || []).length} · 旧面板命令 ${(cap.panelCommands || []).length}）</h3>
    <details><summary class="muted small">展开工具、技能与命令列表</summary>
      <ul>${toolRows.map((t) => `<li><b>${esc(t.name)}</b> <span class="cap-badge" style="font-size:10px;color:${t.active ? 'var(--bear-bright)' : 'var(--on-surface-variant)'}">${t.active ? '已启用' : '未启用'}</span> <span class="muted small">${esc(t.description || '')}</span></li>`).join('')}</ul>
      <p class="muted small">旧面板命令（不在新工作台执行）：${(cap.panelCommands || []).map((c) => `/${esc(c.name)}`).join('、') || '无'}</p>
      <p class="muted small">MCP：${cap.mcp?.configured ? `${esc((cap.mcp.servers || []).join('、') || '无')}${cap.mcp.unavailable?.length ? `；不可用：${esc(cap.mcp.unavailable.join('、'))}` : ''}` : '未配置（不影响本地工具与研究查询）'}</p>
      ${(cap.errors || []).length ? `<p class="banner warn">${esc(cap.errors.join('；'))}</p>` : ''}
    </details>`;
  showGenericDrawer();
}

// ---------------- SSE ----------------
function connectSse() {
  if (sseRetryTimer) { clearTimeout(sseRetryTimer); sseRetryTimer = null; }
  if (es) { try { es.close(); } catch { /* ignore */ } es = null; }
  const url = `/api/events?token=${encodeURIComponent(TOKEN)}&after=${encodeURIComponent(String(lastSeq))}`;
  es = new EventSource(url);
  es.addEventListener('workbench', (e) => {
    let ev; try { ev = JSON.parse(e.data); } catch { return; }
    if (!ev || typeof ev.seq !== 'number' || ev.seq <= lastSeq) return;
    lastSeq = ev.seq;
    handleEvent(ev);
  });
  es.onerror = () => {
    try { es.close(); } catch { /* ignore */ }
    es = null;
    sseRetryTimer = setTimeout(async () => {
      try { await refreshState(); await refreshSessions(); } catch { /* ignore */ }
      connectSse();
    }, 1500);
  };
}
function handleEvent(ev) {
  switch (ev.type) {
    case 'state_changed':
      refreshState().then(refreshSessions).catch(() => {});
      break;
    case 'user_submitted': {
      pendingUserEvent = ev;
      view.research.mode = 'thread';
      if (activeTab === 'research') renderResearchScreen();
      break;
    }
    case 'run_start':
      running = true; sending = false;
      view.research.mode = 'thread';
      if (activeTab !== 'research') switchTab('research').catch(() => {});
      updateControls(); showComposerStatus('正在生成…');
      break;
    case 'assistant_delta': {
      const wrap = ensureStreamingBubble();
      streamingTextEl.textContent += ev.delta || '';
      wrap.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      break;
    }
    case 'thinking_delta': {
      const wrap = ensureStreamingBubble();
      const det = wrap.querySelector('.thinking-box'); if (det) det.hidden = false;
      if (streamingThinkingEl) streamingThinkingEl.textContent += ev.delta || '';
      break;
    }
    case 'tool_start': {
      if (activeTab !== 'research' || view.research.mode !== 'thread') break;
      const box = $('transcript'); if (!box) break;
      const det = document.createElement('details'); det.className = 'tool-log'; det.dataset.toolCallId = ev.toolCallId || '';
      det.innerHTML = `<summary><span class="tool-name">${esc(ev.toolName || 'tool')}</span><span class="muted">运行中…</span><span class="muted">${esc(fmtTime(ev.at, { seconds: true }))}</span></summary><pre>${esc(ev.args || '{}')}</pre>`;
      box.appendChild(det); det.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      break;
    }
    case 'tool_end': {
      const logs = [...document.querySelectorAll('.tool-log')];
      const det = logs.reverse().find((x) => x.dataset.toolCallId === (ev.toolCallId || '')) || logs[0];
      if (det) {
        const sum = det.querySelector('summary');
        sum.innerHTML = `<span class="tool-name">${esc(ev.toolName || 'tool')}</span><span class="${ev.isError ? 'tool-err' : 'muted'}">${ev.isError ? '工具失败' : '完成'}</span><span class="muted">${esc(fmtTime(ev.at, { seconds: true }))}</span>`;
        const pre = document.createElement('pre'); pre.textContent = ev.summary || '（无输出）'; det.appendChild(pre);
      }
      break;
    }
    case 'message': {
      const msg = ev.message; if (!msg) break;
      if (msg.role === 'assistant') {
        if (activeTab === 'research' && view.research.mode === 'thread') {
          const wrap = streamingEl && document.body.contains(streamingEl) ? streamingEl : null;
          if (wrap) {
            const bubble = wrap.querySelector('.msg-bubble'); bubble.innerHTML = '';
            renderContentBlocks(bubble, msg.content, { linkify: true, emptyText: msg.stopReason === 'aborted' ? '（已停止）' : '（无文本内容）' });
            if (msg.stopReason === 'aborted') { const st = document.createElement('div'); st.className = 'msg-stopped'; st.textContent = '已停止'; bubble.appendChild(st); }
            if (msg.errorMessage && msg.stopReason !== 'aborted') { const er = document.createElement('div'); er.className = 'msg-error'; er.textContent = `失败：${msg.errorMessage}`; bubble.appendChild(er); }
            wrap.querySelector('.msg-head').innerHTML = `<span class="msg-role">研究助手</span><span class="muted">${esc(msg.model ? `${msg.provider || ''}/${msg.model}` : '')}</span><span class="muted">${esc(fmtTime(msg.timestamp))}</span>`;
            clearStreaming();
          } else {
            const el = renderMessageElement(msg); if (el) $('transcript').appendChild(el);
          }
        }
      }
      break;
    }
    case 'run_agent_end':
      if (!ev.willRetry && activeTab === 'research') showComposerStatus('正在整理结果…');
      break;
    case 'retry':
      if (activeTab === 'research') showComposerStatus(`网络或模型重试中（第 ${ev.attempt}/${ev.maxAttempts} 次）…`);
      break;
    case 'run_settled':
      running = false; sending = false; updateControls();
      if (activeTab === 'research') showComposerStatus(ev.aborted ? '已停止' : '回答完成', ev.aborted ? 'stopped' : '');
      if (streamingEl && ev.aborted) {
        const bubble = streamingEl.querySelector('.msg-bubble');
        if (!bubble.querySelector('.msg-stopped')) { const d = document.createElement('div'); d.className = 'msg-stopped'; d.textContent = '已停止'; bubble.appendChild(d); }
      }
      break;
    case 'run_end':
      running = false; sending = false; updateControls();
      if (activeTab === 'research') {
        if (ev.status === 'aborted') showComposerStatus('已停止', 'stopped');
        else if (ev.status === 'failed') showComposerStatus('回答失败', 'error');
        else showComposerStatus('回答完成');
      }
      refreshSessions();
      refreshState().catch(() => {});
      break;
    case 'run_error': {
      running = false; sending = false; updateControls();
      const msg = ev.message || '请求失败';
      if (activeTab === 'research') showComposerStatus(`失败：${msg}`, 'error');
      toast(msg, 'error');
      // failure keeps draft / references; if already cleared, restore last submitted
      if (!$('prompt').value.trim() && lastSubmitted) {
        $('prompt').value = lastSubmitted.text || ''; autoResize(); saveDraftBundle();
        for (const r of lastSubmitted.refs || []) if (!refs.some((x) => x.key === r.key)) refs.push(r);
        for (const k of lastSubmitted.suppressed || []) suppressed.add(k);
        renderRefChips(); saveDraftBundle();
      }
      refreshState().catch(() => {});
      break;
    }
    case 'run_aborted':
      running = false; sending = false; updateControls();
      if (activeTab === 'research') showComposerStatus('已停止', 'stopped');
      break;
    case 'dialog':
      if (ev.dialog) showDialog(ev.dialog);
      break;
    case 'dialog_resolved':
      if (pendingDialogId === ev.dialogId) hideDialog();
      break;
    case 'notice':
      toast(ev.message || '', ev.level === 'error' ? 'error' : ev.level === 'warning' ? 'warning' : 'info');
      break;
    case 'extension_error':
      toast(`扩展错误：${ev.message}`, 'error');
      break;
    default: break;
  }
}

// ---------------- event wiring ----------------
function wire() {
  for (const t of TABS) {
    const btn = $(`tab-${t}`);
    if (btn) btn.addEventListener('click', () => switchTab(t));
  }
  $('brand-home').addEventListener('click', () => { view.research.mode = 'overview'; switchTab('research'); });
  $('settings-btn').addEventListener('click', openSettingsDrawer);
  $('return-btn').addEventListener('click', returnFromCitation);
  $('send-btn').addEventListener('click', sendPrompt);
  $('stop-btn').addEventListener('click', stopPrompt);
  $('prompt').addEventListener('input', () => { autoResize(); saveDraftBundle(); });
  $('prompt').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); sendPrompt(); }
  });
  $('prompt').addEventListener('paste', handleUrlOrImagePaste);
  $('attach-btn').addEventListener('click', (e) => { e.stopPropagation(); const m = $('attach-menu'); m.hidden = !m.hidden; });
  $('attach-file-btn').addEventListener('click', () => { $('attach-menu').hidden = true; $('file-input').click(); });
  $('file-input').addEventListener('change', async (e) => { const files = [...(e.target.files || [])]; e.target.value = ''; await handleFileList(files); });
  document.addEventListener('click', (e) => {
    if (!e.target.closest('#attach-menu') && !e.target.closest('#attach-btn')) { const m = $('attach-menu'); if (m) m.hidden = true; }
  });
  $('ref-chips').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-remove-ref]');
    if (btn) { e.stopPropagation(); removeRef(btn.dataset.removeRef); return; }
    const chip = e.target.closest('.ref-chip'); if (!chip) return;
    // click chip opens its source if possible (optional)
  });

  // data
  $('catalog-search').addEventListener('input', (e) => { view.data.query = e.target.value; renderCatalog(); });
  $('catalog-search').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); view.data.query = e.target.value; renderCatalog(); } });
  document.querySelectorAll('[data-catalog-filter]').forEach((btn) => btn.addEventListener('click', () => {
    view.data.filter = btn.dataset.catalogFilter;
    document.querySelectorAll('[data-catalog-filter]').forEach((b) => b.classList.toggle('active', b === btn));
    renderCatalog();
  }));
  $('add-source-btn').addEventListener('click', () => {
    $('drawer-title').textContent = '添加来源';
    $('drawer-body').innerHTML = `<div class="banner info">来源添加、试取与个人来源保存将在 v0.4.7 接入；当前为只读数据目录。</div>
      <p>你仍可以：</p><ul><li>查看左侧已有的本地数据集与资料样本；</li><li>继续使用旧版数据导入向导导入行情；</li><li>在研究库中记录笔记/资料后，在数据目录中只读查看。</li></ul>
      <div class="drawer-actions"><button class="outline-btn" type="button" id="drawer-close-2">关闭</button></div>`;
    showGenericDrawer();
    $('drawer-close-2').addEventListener('click', closeGenericDrawer);
  });
  $('catalog-tbody').addEventListener('click', (e) => {
    if (e.target.closest('[data-retry-workspace]')) { loadWorkspace({ fresh: true }); return; }
    const row = e.target.closest('[data-catalog-id]'); if (row) openCatalogDrawer(row.dataset.catalogId);
  });
  $('catalog-tbody').addEventListener('keydown', (e) => {
    const row = e.target.closest('[data-catalog-id]');
    if (row && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); openCatalogDrawer(row.dataset.catalogId); }
  });

  // news
  $('news-search').addEventListener('input', (e) => { view.news.query = e.target.value; renderNewsList(); });
  $('news-search').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); view.news.query = e.target.value; renderNewsList(); } });
  document.querySelectorAll('[data-news-filter]').forEach((btn) => btn.addEventListener('click', () => {
    view.news.filter = btn.dataset.newsFilter;
    document.querySelectorAll('[data-news-filter]').forEach((b) => b.classList.toggle('active', b === btn));
    renderNewsList();
  }));
  $('news-list').addEventListener('click', (e) => {
    const item = e.target.closest('[data-news-id]');
    if (item) selectNews(item.dataset.newsId, { attach: true });
  });
  $('news-reader').addEventListener('click', (e) => {
    if (e.target.closest('[data-open-symbol]')) openMarket(e.target.closest('[data-open-symbol]').dataset.openSymbol, 'd', { fromCitation: false });
  });

  // market
  $('watchlist-search').addEventListener('input', (e) => { view.market.query = e.target.value; renderWatchList(); });
  $('watchlist-search').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); view.market.query = e.target.value; renderWatchList(); } });
  $('add-watch-btn').addEventListener('click', () => toast('添加自选在 v0.4.5 完善；当前只读已有自选列表。'));
  $('watchlist-list').addEventListener('click', (e) => {
    const row = e.target.closest('[data-symbol]'); if (row) selectMarketSymbol(row.dataset.symbol);
  });
  $('market-periods').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-period]'); if (!btn || btn.disabled) return;
    view.market.period = btn.dataset.period; view.market.window = null; ensureKlineForMarket();
  });
  $('chart-tool-overlay').addEventListener('click', () => toast('叠加比较在 v0.4.4+ 接入；当前仅展示一条真实本地序列。'));
  $('chart-tool-indicator').addEventListener('click', () => toast('自定义指标在 v0.4.5 接入；当前图内仅显示 MA5/MA10 参考线。'));
  $('chart-tool-derived').addEventListener('click', () => toast('基差/期限结构/价差等衍生分析在 v0.6.1 按评审接入。'));
  $('market-chart').addEventListener('click', (e) => {
    if (e.target.closest('[data-retry-kline]')) ensureKlineForMarket();
    if (e.target.closest('[data-goto-data]')) switchTab('data');
  });

  // research
  $('back-to-overview-btn').addEventListener('click', () => { view.research.mode = 'overview'; renderResearchScreen(); window.scrollTo({ top: 0 }); });
  $('new-question-btn').addEventListener('click', newQuestion);
  $('close-research-drawer').addEventListener('click', closeResearchDrawer);
  $('drawer-backdrop-2').addEventListener('click', closeResearchDrawer);
  $('transcript').addEventListener('click', (e) => {
    const mat = e.target.closest('[data-open-material]'); if (mat) { openMaterialFromCitation(mat.dataset.openMaterial); return; }
    const sym = e.target.closest('[data-open-symbol]'); if (sym) { openSymbolFromCitation(sym.dataset.openSymbol); }
  });

  // generic drawer
  $('drawer-close').addEventListener('click', closeGenericDrawer);
  $('drawer-backdrop').addEventListener('click', closeGenericDrawer);

  // dialog
  $('dialog-ok').addEventListener('click', () => submitDialog(true));
  $('dialog-cancel').addEventListener('click', () => submitDialog(false));
  $('dialog-modal').addEventListener('cancel', (e) => { e.preventDefault(); submitDialog(false); });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      if (!$('drawer').hidden) closeGenericDrawer();
      else if (!$('research-drawer').hidden) closeResearchDrawer();
      else if ($('dialog-modal').open) submitDialog(false);
    }
  });
  // retry workspace buttons are re-rendered in various places
  document.addEventListener('click', (e) => {
    if (e.target.closest('[data-retry-workspace]')) loadWorkspace({ fresh: true });
  });
}

async function boot() {
  wire();
  const hashTab = location.hash.replace(/^#/, '');
  activeTab = TABS.includes(hashTab) ? hashTab : 'research';
  setTabButtons(activeTab);
  showScreen(activeTab);
  try {
    await refreshState({ initial: true });
    await Promise.all([refreshSessions(), loadWorkspace()]);
    if (activeTab === 'news') {
      ensureNewsSelection(); renderNewsScreen(); syncAutoNewsRef();
    } else if (activeTab === 'market') {
      ensureMarketSelection();
      if (view.market.symbol) await ensureKlineForMarket();
      restoreTabState('market');
    } else if (activeTab === 'data') {
      renderCatalog(); restoreTabState('data');
    } else {
      renderResearchScreen(); restoreTabState('research');
    }
    connectSse();
  } catch (e) {
    toast(`工作台加载失败：${e.message}`, 'error');
    if (activeTab === 'research') {
      const box = $('research-overview'); if (box) box.innerHTML = `<div class="panel empty-panel"><b>工作台加载失败</b>${esc(e.message)}<div class="empty-actions"><button class="pill-btn" type="button" data-retry-workspace>重试</button></div></div>`;
    }
  }
}

// market selection helper
async function selectMarketSymbol(symbol) {
  if (!symbol) return;
  view.market.symbol = symbol;
  view.market.window = null;
  view.market.period = 'd';
  await ensureKlineForMarket();
}

boot();
