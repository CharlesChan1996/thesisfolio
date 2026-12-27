const tokenMeta = document.querySelector('meta[name="thesisfolio-token"]');
const TOKEN = tokenMeta ? tokenMeta.content : '';
const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

let state = null;
let materials = null;
let sessions = [];
let selectedRefs = new Map();
let lastSeq = 0;
let currentSessionKey = null;
let running = false;
let sending = false;
let streamingEl = null;
let streamingTextEl = null;
let streamingThinkingEl = null;
let pendingDialogId = null;
let pendingDialogKind = 'confirm';
let lastSubmitted = null;
let es = null;
let sseRetry = null;
let toastTimer = null;

async function api(path, { method = 'GET', body } = {}) {
  const headers = { 'x-thesisfolio-token': TOKEN };
  if (body !== undefined) headers['content-type'] = 'application/json';
  const res = await fetch(path, {
    method, headers, cache: 'no-store',
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await res.text();
  let data = {};
  try { data = text ? JSON.parse(text) : {}; } catch { data = {}; }
  if (!res.ok) {
    const msg = data?.error?.message || `请求失败（${res.status}）`;
    const err = new Error(msg);
    err.code = data?.error?.code || 'http_error';
    err.status = res.status;
    throw err;
  }
  return data;
}

function fmtTime(value, { seconds = false } = {}) {
  if (value === null || value === undefined || value === '') return '';
  let d;
  if (typeof value === 'number') d = new Date(value);
  else d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value).replace('T', ' ').replace(/\+08:00$/, '').slice(0, seconds ? 19 : 16);
  const parts = new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', ...(seconds ? { second: '2-digit' } : {}), hour12: false,
  }).formatToParts(d).reduce((acc, p) => { acc[p.type] = p.value; return acc; }, {});
  const base = `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}`;
  return seconds ? `${base}:${parts.second}` : base;
}

function toast(message, level = 'info') {
  const el = $('toast');
  if (!el) return;
  el.textContent = String(message || '');
  el.className = `toast ${level === 'info' ? '' : level}`;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 4500);
}

function showStatus(text, cls = '') {
  const el = $('run-status');
  if (!el) return;
  el.className = `run-status ${cls}`.trim();
  el.textContent = text || '';
}

function setSystemNotice(message, level = 'error') {
  const el = $('system-notice');
  el.hidden = !message;
  el.className = `banner ${level}`;
  el.textContent = message || '';
}

function draftKey() { return `thesisfolio-workbench-draft-${currentSessionKey || 'none'}`; }
function saveDraft() { try { localStorage.setItem(draftKey(), $('prompt').value); } catch { /* ignore */ } }
function loadDraft() { try { $('prompt').value = localStorage.getItem(draftKey()) || ''; autoResize(); } catch { /* ignore */ } }

function autoResize() {
  const ta = $('prompt');
  ta.style.height = 'auto';
  ta.style.height = `${Math.min(150, Math.max(38, ta.scrollHeight))}px`;
}

function clearStreaming() {
  streamingEl = null;
  streamingTextEl = null;
  streamingThinkingEl = null;
}

function ensureStreamingBubble() {
  const ov = $('empty-overview');
  if (ov) ov.remove();
  if (streamingEl && document.body.contains(streamingEl)) return streamingEl;
  const wrap = document.createElement('article');
  wrap.className = 'msg assistant';
  wrap.innerHTML = `<div class="msg-head"><span class="msg-role">研究助手</span><span class="muted">生成中…</span></div>
    <div class="msg-bubble"><div class="msg-text"></div><details class="thinking-box" hidden><summary>思考过程（折叠）</summary><pre></pre></details></div>`;
  streamingEl = wrap;
  streamingTextEl = wrap.querySelector('.msg-text');
  streamingThinkingEl = wrap.querySelector('.thinking-box pre');
  $('transcript').appendChild(wrap);
  streamingEl.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  return wrap;
}

function appendTextBlock(container, text) {
  const clean = String(text ?? '').replace(/\r\n/g, '\n');
  for (const para of clean.split(/\n{2,}/)) {
    if (!para.trim()) continue;
    const p = document.createElement('p');
    p.className = 'msg-text';
    p.textContent = para;
    container.appendChild(p);
  }
}

function renderContentBlocks(container, blocks, meta = {}) {
  const content = Array.isArray(blocks) ? blocks : [];
  let hasVisible = false;
  for (const part of content) {
    if (!part || typeof part !== 'object') continue;
    if (part.type === 'text' && String(part.text || '').trim()) {
      appendTextBlock(container, part.text);
      hasVisible = true;
    } else if (part.type === 'thinking' && String(part.text || '').trim()) {
      const det = document.createElement('details');
      det.className = 'thinking-box';
      const sum = document.createElement('summary');
      sum.textContent = '思考过程（折叠）';
      const pre = document.createElement('pre');
      pre.textContent = part.text;
      det.append(sum, pre);
      container.appendChild(det);
    } else if (part.type === 'toolCall') {
      const det = document.createElement('details');
      det.className = 'tool-call-block';
      const sum = document.createElement('summary');
      sum.textContent = `工具调用：${part.name || 'unknown'}`;
      const pre = document.createElement('pre');
      pre.textContent = JSON.stringify(part.arguments ?? {}, null, 2);
      det.append(sum, pre);
      container.appendChild(det);
    } else if (part.type === 'image') {
      if (part.missing || !part.dataUrl) {
        const ph = document.createElement('div');
        ph.className = 'missing-attachment';
        ph.textContent = `附件缺失（${part.mimeType || '图片'} 无可显示内容，只保留原引用）`;
        container.appendChild(ph);
        hasVisible = true;
      } else {
        const img = document.createElement('img');
        img.src = part.dataUrl;
        img.alt = '会话图片附件';
        container.appendChild(img);
        hasVisible = true;
      }
    }
  }
  if (!hasVisible && !container.querySelector('.missing-attachment, img')) {
    const p = document.createElement('p');
    p.className = 'msg-text muted';
    p.textContent = meta.emptyText || '（无文本内容）';
    container.appendChild(p);
  }
}

function splitUserReferenceText(text) {
  const raw = String(text ?? '');
  if (!raw.startsWith('[本地参考资料]') || !raw.includes('[用户问题]')) return { question: raw, refs: '' };
  const idx = raw.lastIndexOf('[用户问题]');
  return { refs: raw.slice(0, idx).trim(), question: raw.slice(idx + '[用户问题]'.length).trim() };
}

function renderMessageElement(msg) {
  const role = msg.role || 'unknown';
  const el = document.createElement('article');
  el.className = `msg ${role}`;
  if (role === 'system') return null;

  if (role === 'user') {
    const { question, refs } = splitUserReferenceText(msg.content?.filter((p) => p.type === 'text').map((p) => p.text).join('\n') || '');
    const head = document.createElement('div');
    head.className = 'msg-head';
    head.innerHTML = `<span class="msg-role">我</span><span class="muted">${esc(fmtTime(msg.timestamp))}</span>`;
    const bubble = document.createElement('div');
    bubble.className = 'msg-bubble';
    if (refs) {
      const det = document.createElement('details');
      det.className = 'tool-call-block';
      det.innerHTML = '<summary>当时引用的本地资料（折叠）</summary>';
      const pre = document.createElement('pre');
      pre.textContent = refs;
      det.appendChild(pre);
      bubble.appendChild(det);
    }
    const txt = document.createElement('div');
    appendTextBlock(txt, question);
    bubble.appendChild(txt);
    for (const part of msg.content || []) {
      if (part.type === 'image') {
        if (part.missing || !part.dataUrl) {
          const ph = document.createElement('div');
          ph.className = 'missing-attachment';
          ph.textContent = `附件缺失（${part.mimeType || '图片'} 无可显示内容，只保留原引用）`;
          bubble.appendChild(ph);
        } else {
          const img = document.createElement('img');
          img.src = part.dataUrl; img.alt = '用户图片附件';
          bubble.appendChild(img);
        }
      }
    }
    el.append(head, bubble);
    return el;
  }

  if (role === 'toolResult' || role === 'tool') {
    const det = document.createElement('details');
    det.className = 'tool-log';
    const sum = document.createElement('summary');
    sum.innerHTML = `<span class="tool-name">${esc(msg.toolName || 'tool')}</span><span class="muted">${esc(fmtTime(msg.timestamp, { seconds: true }))}</span><span class="${msg.isError ? 'tool-err' : 'muted'}">${msg.isError ? '工具返回错误' : '历史工具结果（折叠）'}</span>`;
    det.appendChild(sum);
    const body = document.createElement('div');
    renderContentBlocks(body, msg.content, { emptyText: '（工具无文本输出）' });
    det.appendChild(body);
    el.appendChild(det);
    return el;
  }

  const head = document.createElement('div');
  head.className = 'msg-head';
  const modelLabel = msg.model ? `${msg.provider || ''}/${msg.model}` : '';
  head.innerHTML = `<span class="msg-role">${role === 'assistant' ? '研究助手' : esc(role)}</span><span class="muted">${esc(modelLabel)}</span><span class="muted">${esc(fmtTime(msg.timestamp))}</span>`;
  const bubble = document.createElement('div');
  bubble.className = 'msg-bubble';
  renderContentBlocks(bubble, msg.content, { emptyText: msg.stopReason === 'aborted' ? '（已停止）' : '（无文本内容）' });
  if (msg.stopReason === 'aborted') {
    const stopped = document.createElement('div');
    stopped.className = 'msg-stopped';
    stopped.textContent = '已停止';
    bubble.appendChild(stopped);
  }
  if (msg.errorMessage && msg.stopReason !== 'aborted') {
    const err = document.createElement('div');
    err.className = 'msg-error';
    err.textContent = `失败：${msg.errorMessage}`;
    bubble.appendChild(err);
  }
  el.append(head, bubble);
  return el;
}

function renderTranscript() {
  const box = $('transcript');
  const messages = state?.messages || [];
  clearStreaming();
  if (!messages.length) {
    box.innerHTML = `<div class="empty-overview" id="empty-overview">
      <p class="eyebrow">内部试用 · 本地证据优先</p>
      <h1>从本地资料开始一次可追溯的研究问答</h1>
      <p class="lead">在左侧打开或引用本地资料，在底部提出问题。回答会经 Pi SDK 流式返回；中间工具日志默认折叠，结果保留模型与时间信息。未配置模型或断网时，仍可阅读本地资料和行情。</p>
      <div class="overview-grid">
        <div class="mini-card"><b>本地证据</b><span id="overview-materials">读取中…</span></div>
        <div class="mini-card"><b>本地行情</b><span id="overview-market">读取中…</span></div>
        <div class="mini-card"><b>可用能力</b><span id="overview-capabilities">读取中…</span></div>
      </div>
      <div class="hint-row">
        <span class="chip">样例 A：豆粕到港周报（仅在演示/验收数据中显示）</span>
        <span class="chip">停止后状态保留</span>
        <span class="chip">关闭重开可继续最近会话</span>
      </div>
    </div>`;
    updateOverview();
    return;
  }
  box.innerHTML = '';
  for (const msg of messages) {
    const el = renderMessageElement(msg);
    if (el) box.appendChild(el);
  }
  box.scrollTop = box.scrollHeight;
}

function updateOverview() {
  const items = materials?.items || [];
  const o = $('overview-materials');
  if (o) o.textContent = items.length ? `${items.length} 条本地资料；最近：${items[0].title || items[0].id}` : '本地暂无资料；可查看已有研究库';
  const m = $('overview-market');
  if (m) m.textContent = (materials?.watchlist || []).length
    ? `自选 ${materials.watchlist.length} 项；数据湖 ${materials.dataset_count ?? 0} 个数据集`
    : `数据湖 ${materials?.dataset_count ?? 0} 个数据集`;
  const c = $('overview-capabilities');
  if (c) c.textContent = state?.capabilities
    ? `${state.capabilities.tools?.length || 0} 项工具 · ${state.capabilities.skills?.length || 0} 个技能 · ${state.capabilities.commands?.length || 0} 个命令`
    : '读取中…';
}

function renderBanners() {
  const ro = $('readonly-banner');
  if (state?.session?.readOnly) {
    ro.hidden = false;
    ro.innerHTML = `只读模式：${esc(state.session.readOnlyReason || '当前会话无法写入')}
      <span class="banner-actions"><a class="pill-btn" href="${esc(state.app?.legacyUrl || '#')}" target="_blank" rel="noreferrer">返回旧版工作台</a></span>`;
  } else ro.hidden = true;

  const mb = $('model-banner');
  if (!state?.model && !state?.session?.readOnly) {
    mb.hidden = false;
    mb.innerHTML = `未配置可用模型${state?.modelFallback ? `：${esc(String(state.modelFallback).split('\n')[0])}` : ''}。仍可阅读本地资料、本地行情与能力列表；配置模型后再提问。`;
  } else mb.hidden = true;
}

function updateControls() {
  const readOnly = !!state?.session?.readOnly;
  const canSend = !readOnly && !running && !sending;
  $('send-btn').disabled = !canSend;
  $('stop-btn').hidden = !running;
  $('new-session').disabled = false;
  $('session-select').disabled = false;
  const meta = $('session-meta');
  if (state?.session) {
    const bits = [];
    if (state.session.id) bits.push(state.session.id.slice(0, 8));
    if (state.session.branchPoints) bits.push(`分支 ${state.session.branchPoints}`);
    if (state.session.compatibilityNote) bits.push(state.session.compatibilityNote);
    meta.textContent = bits.join(' · ');
  } else meta.textContent = '';
}

function renderRefChips() {
  const box = $('ref-chips');
  box.innerHTML = '';
  for (const [id, ref] of selectedRefs) {
    const chip = document.createElement('span');
    chip.className = 'ref-chip';
    chip.innerHTML = `<span title="${esc(ref.title)}">${esc(ref.title || id)}</span>`;
    const rm = document.createElement('button');
    rm.type = 'button'; rm.title = '移除引用'; rm.textContent = '×';
    rm.addEventListener('click', () => toggleRef(id));
    chip.appendChild(rm);
    box.appendChild(chip);
  }
  renderMaterials();
}

function toggleRef(id) {
  const item = (materials?.items || []).find((x) => x.id === id);
  if (!item) return;
  if (selectedRefs.has(id)) selectedRefs.delete(id);
  else selectedRefs.set(id, { ...item, content: item.content || item.summary || '' });
  renderRefChips();
}

function renderMaterials() {
  const box = $('materials-list');
  if (!box) return;
  const items = materials?.items || [];
  if (!items.length) {
    box.innerHTML = `<div class="muted small">本地暂无资料。可查看已有研究库，或在有数据后刷新；空库不会显示样例占位。</div>`;
    return;
  }
  box.innerHTML = '';
  for (const item of items) {
    const selected = selectedRefs.has(item.id);
    const card = document.createElement('div');
    card.className = `material-card${selected ? ' selected' : ''}`;
    card.tabIndex = 0;
    card.setAttribute('role', 'button');
    card.innerHTML = `<div class="material-title">${esc(item.title || item.id)}</div>
      <div class="material-meta">
        <span class="material-kind">${esc(item.type === 'observation' ? (item.kind || 'news') : item.type)}</span>
        ${item.simulated ? '<span class="material-kind">样例</span>' : ''}
        <span>${esc(item.source || '未知来源')}</span>
      </div>
      <div class="material-meta">
        <span>发布 ${esc(fmtTime(item.published_at, { seconds: true }) || '未知')}</span>
        <span>首次获取 ${esc(fmtTime(item.first_seen_at, { seconds: true }) || '未知')}</span>
      </div>
      <div class="material-actions">
        <button type="button" class="pill-btn ${selected ? 'active' : ''}" data-act="ref">${selected ? '已引用' : '引用'}</button>
        <button type="button" class="pill-btn" data-act="open">查看原件</button>
      </div>`;
    const open = () => openMaterialDrawer(item.id);
    card.addEventListener('click', (e) => { if (!e.target.closest('[data-act]')) open(); });
    card.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); } });
    card.querySelector('[data-act="ref"]').addEventListener('click', (e) => { e.stopPropagation(); toggleRef(item.id); });
    card.querySelector('[data-act="open"]').addEventListener('click', (e) => { e.stopPropagation(); open(); });
    box.appendChild(card);
  }
}

function openMaterialDrawer(id) {
  const item = (materials?.items || []).find((x) => x.id === id);
  if (!item) return;
  $('drawer-title').textContent = '本地资料 · 原件';
  const metaRows = [
    ['ID', item.id], ['类型', `${item.type}${item.kind ? ' / ' + item.kind : ''}`],
    ['标题', item.title || ''], ['来源', item.source || '未知'],
    ['发布', fmtTime(item.published_at, { seconds: true }) || '未知'],
    ['首次获取', fmtTime(item.first_seen_at, { seconds: true }) || '未知'],
    ['链接', item.url || ''], ['原件位置', item.raw_path || ''],
  ];
  const refs = item.type === 'event' ? (item.observation_count ? [`关联观察：${item.observation_count} 条`] : []) : [];
  $('drawer-body').innerHTML = `<div class="muted small">${item.simulated ? '样例数据（模拟 / 脱敏）' : '本地只读资料'}</div>
    <table class="kv">${metaRows.map(([k, v]) => `<tr><th>${esc(k)}</th><td>${esc(v || '-')}</td></tr>`).join('')}</table>
    ${refs.length ? `<p class="muted small">${esc(refs.join('；'))}</p>` : ''}
    <h3>原件内容</h3><pre>${esc(item.content || item.summary || '（无正文）')}</pre>
    <div class="row" style="margin-top:10px"><button id="drawer-ref-btn" class="primary-btn" type="button">${selectedRefs.has(id) ? '取消引用' : '引用到提问'}</button></div>`;
  $('drawer-ref-btn').addEventListener('click', () => { toggleRef(id); openMaterialDrawer(id); });
  showDrawer();
}

function showDrawer() {
  $('drawer').hidden = false;
  $('drawer-backdrop').hidden = false;
}
function closeDrawer() {
  $('drawer').hidden = true;
  $('drawer-backdrop').hidden = true;
}

function openCapabilitiesDrawer() {
  const cap = state?.capabilities || {};
  $('drawer-title').textContent = '实际可用能力';
  const tools = cap.tools || [];
  const skills = cap.skills || [];
  const panelCmds = cap.panelCommands || [];
  const reusableCmds = cap.reusableCommands || [];
  const mcp = cap.mcp || {};
  $('drawer-body').innerHTML = `
    <div class="muted small">Pi ${esc(cap.piVersion || '未知版本')} · 模型 ${esc(cap.model ? `${cap.model.provider}/${cap.model.id}` : '未配置')}</div>
    ${cap.modelFallback ? `<p class="banner info">${esc(String(cap.modelFallback).split('\n')[0])}</p>` : ''}
    <h3>工具（${tools.length}，含加载技能）</h3>
    <ul>${tools.filter((t) => !String(t.name).startsWith('skill:')).map((t) => `<li><span class="cap-tool"><b>${esc(t.name)}</b><span class="cap-badge ${t.active ? 'on' : 'off'}">${t.active ? '已启用' : '未启用'}</span><span class="muted small">${esc(t.description || '')}</span></span></li>`).join('') || '<li class="muted">无</li>'}</ul>
    <h3>技能（${skills.length}）</h3>
    <ul>${skills.map((s) => `<li><b>${esc(s.name)}</b> <span class="muted small">${esc(s.description || '')}</span></li>`).join('') || '<li class="muted">无</li>'}</ul>
    <h3>可复用命令（${reusableCmds.length}）</h3>
    <ul>${reusableCmds.map((c) => `<li><b>/${esc(c.name)}</b> <span class="muted small">${esc(c.description || '')}</span></li>`).join('') || '<li class="muted">无额外命令</li>'}</ul>
    <h3>旧面板命令（${panelCmds.length}，暂不在新工作台执行）</h3>
    <ul>${panelCmds.map((c) => `<li><b>/${esc(c.name)}</b> <span class="cap-badge off">依赖旧面板</span> <span class="muted small">${esc(c.note || '')}</span></li>`).join('') || '<li class="muted">无</li>'}</ul>
    <h3>MCP</h3>
    <p class="muted small">${mcp.configured ? `已配置：${esc((mcp.servers || []).join('、') || '无服务器')}${mcp.enabled === false ? '（未启用）' : ''}` : '未配置 mcp.json；不影响本地工具与研究查询。'}${mcp.note ? ` ${esc(mcp.note)}` : ''}${mcp.error ? ` 错误：${esc(mcp.error)}` : ''}</p>
    ${(cap.errors || []).length ? `<h3>加载警告/错误（其它能力仍可用）</h3><ul>${cap.errors.map((e) => `<li>${esc(e)}</li>`).join('')}</ul>` : ''}
    ${(cap.warnings || []).length ? `<h3>提示</h3><ul>${cap.warnings.map((e) => `<li>${esc(e)}</li>`).join('')}</ul>` : ''}`;
  showDrawer();
}

function openSettingsDrawer() {
  const app = state?.app || {};
  const cap = state?.capabilities || {};
  $('drawer-title').textContent = '本地运行信息';
  $('drawer-body').innerHTML = `
    <table class="kv">
      <tr><th>版本</th><td>${esc(app.version || '')}（内部试用，旧版仍为默认入口）</td></tr>
      <tr><th>本机地址</th><td>127.0.0.1（仅本机可访问，请求校验来源与令牌）</td></tr>
      <tr><th>工作区</th><td>${esc(state?.runtime?.cwd || app.rootLabel || '')}</td></tr>
      <tr><th>Pi 配置目录</th><td>${esc(state?.runtime?.agentDir || '')}</td></tr>
      <tr><th>数据目录</th><td>${esc(state?.runtime?.dataDir || '')}</td></tr>
      <tr><th>研究目录</th><td>${esc(state?.runtime?.researchDir || '')}</td></tr>
      <tr><th>Pi SDK</th><td>${esc(cap.piVersion || '')}</td></tr>
      <tr><th>模型</th><td>${esc(cap.model ? `${cap.model.provider}/${cap.model.id}` : '未配置')}</td></tr>
      <tr><th>前端密钥</th><td>前端不接触 API Key；仅使用一次性本地令牌访问允许的本地接口</td></tr>
      <tr><th>旧版入口</th><td><a href="${esc(app.legacyUrl || '#')}" target="_blank" rel="noreferrer">${esc(app.legacyUrl || '')}</a></td></tr>
    </table>
    <h3>试用边界</h3>
    <ul>
      <li>本版只验证研究页真实会话、本地资料、停止/恢复与回退。</li>
      <li>数据/新闻/行情三屏将在 v0.4.2 接入；旧面板命令仍属于旧工作台。</li>
      <li>本地资料只读；同一会话被其他窗口占用时自动只读，不写原文件。</li>
    </ul>`;
  showDrawer();
}

function renderLocalMarket() {
  const box = $('local-market');
  if (!box) return;
  const wl = materials?.watchlist || [];
  const ds = materials?.datasets || [];
  const parts = [];
  if (wl.length) {
    parts.push(wl.map((r) => `<div class="market-row"><div><div class="sym">${esc(r.name && r.name !== r.code ? `${r.name} ${r.code}` : r.code)}</div><div class="market-meta">${esc(r.date || '')}${r.source ? ` · ${esc(r.source)}` : ''}</div></div><div class="px">${r.close !== undefined ? esc(r.close) : '-'}</div></div>`).join(''));
  } else {
    parts.push('<div class="muted small">本地没有自选行情；仍可阅读资料。</div>');
  }
  parts.push(`<div class="market-meta">数据湖数据集：${esc(materials?.dataset_count ?? ds.length)} 个</div>`);
  if (ds.length) {
    parts.push(`<details><summary class="muted small">查看数据集</summary><ul class="muted small">${ds.slice(0, 8).map((d) => `<li>${esc(d.symbol)}.${esc(d.exchange)} ${esc(d.interval)} · ${esc(d.count)} 行 · ${esc(d.source || '未知')}</li>`).join('')}</ul></details>`);
  }
  box.innerHTML = parts.join('');
}

async function refreshSessions() {
  try {
    const data = await api('/api/sessions');
    sessions = data.sessions || [];
    renderSessions();
  } catch (e) {
    toast(`会话列表失败：${e.message}`, 'error');
  }
}

function renderSessions() {
  const sel = $('session-select');
  const current = state?.session?.key || null;
  const opts = [];
  for (const s of sessions) {
    const labelBits = [s.name || s.firstMessage || s.id?.slice(0, 8) || '新会话', fmtTime(s.modified)];
    if (s.locked) labelBits.push('被占用/只读');
    opts.push(`<option value="${esc(s.key)}" ${s.key === current ? 'selected' : ''}>${esc(labelBits.filter(Boolean).join(' · '))}</option>`);
  }
  if (current && !sessions.some((s) => s.key === current)) {
    opts.unshift(`<option value="${esc(current)}" selected>当前会话 · ${esc(state?.session?.id?.slice(0, 8) || '')}</option>`);
  }
  sel.innerHTML = opts.join('') || '<option value="">暂无会话</option>';
}

async function refreshState({ keepDraft = true } = {}) {
  const data = await api('/api/state');
  const prevKey = currentSessionKey;
  state = data;
  lastSeq = Math.max(lastSeq, state.seq || 0);
  currentSessionKey = state.session?.key || null;
  if (prevKey !== currentSessionKey) {
    selectedRefs.clear();
    if (!keepDraft) $('prompt').value = '';
    loadDraft();
    renderRefChips();
  }
  running = !!state.running;
  renderBanners();
  renderTranscript();
  renderSessions();
  updateControls();
  if (state.dialogs?.length) showDialog(state.dialogs[state.dialogs.length - 1]);
  updateOverview();
}

async function loadMaterials() {
  try {
    materials = await api('/api/materials');
    const valid = new Set((materials.items || []).map((x) => x.id));
    for (const id of [...selectedRefs.keys()]) if (!valid.has(id)) selectedRefs.delete(id);
    renderMaterials();
    renderLocalMarket();
    renderRefChips();
    updateOverview();
  } catch (e) {
    materials = { items: [], datasets: [], dataset_count: 0, watchlist: [], error: e.message };
    renderMaterials();
    renderLocalMarket();
    updateOverview();
  }
}

function connectSse() {
  if (sseRetry) { clearTimeout(sseRetry); sseRetry = null; }
  if (es) { try { es.close(); } catch { /* ignore */ } es = null; }
  const url = `/api/events?token=${encodeURIComponent(TOKEN)}&after=${encodeURIComponent(String(lastSeq))}`;
  es = new EventSource(url);
  es.addEventListener('workbench', (e) => {
    let ev;
    try { ev = JSON.parse(e.data); } catch { return; }
    if (!ev || typeof ev.seq !== 'number' || ev.seq <= lastSeq) return;
    lastSeq = ev.seq;
    handleEvent(ev);
  });
  es.onopen = () => { /* connected / reconnected */ };
  es.onerror = () => {
    try { es.close(); } catch { /* ignore */ }
    es = null;
    sseRetry = setTimeout(async () => {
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
      const ov = $('empty-overview'); if (ov) ov.remove();
      const wrap = document.createElement('article');
      wrap.className = 'msg user';
      const head = document.createElement('div');
      head.className = 'msg-head';
      head.innerHTML = `<span class="msg-role">我</span><span class="muted">${esc(fmtTime(ev.at, { seconds: true }))}</span>`;
      const bubble = document.createElement('div');
      bubble.className = 'msg-bubble';
      if (ev.references?.length) {
        const chips = document.createElement('div');
        chips.className = 'msg-refs';
        chips.innerHTML = ev.references.map((r) => `<span class="chip">${esc(r.title || r.id)} · ${esc(r.source || '')} · ${esc(fmtTime(r.published_at, { seconds: true }) || '未知')}</span>`).join('');
        bubble.appendChild(chips);
      }
      const txt = document.createElement('div');
      appendTextBlock(txt, ev.text || '');
      bubble.appendChild(txt);
      wrap.append(head, bubble);
      $('transcript').appendChild(wrap);
      wrap.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      break;
    }
    case 'run_start':
      running = true; sending = false;
      clearStreaming();
      updateControls();
      showStatus('正在生成…');
      break;
    case 'assistant_delta': {
      const wrap = ensureStreamingBubble();
      streamingTextEl.textContent += ev.delta || '';
      wrap.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      break;
    }
    case 'thinking_delta': {
      const wrap = ensureStreamingBubble();
      const det = wrap.querySelector('.thinking-box');
      if (det) det.hidden = false;
      if (streamingThinkingEl) streamingThinkingEl.textContent += ev.delta || '';
      break;
    }
    case 'toolcall_start':
    case 'toolcall_end':
      break;
    case 'tool_start': {
      const det = document.createElement('details');
      det.className = 'tool-log';
      det.dataset.toolCallId = ev.toolCallId || '';
      det.innerHTML = `<summary><span class="tool-name">${esc(ev.toolName || 'tool')}</span><span class="muted">运行中…</span><span class="muted">${esc(ev.source || '')}</span></summary><pre>${esc(ev.args || '{}')}</pre>`;
      $('transcript').appendChild(det);
      det.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      break;
    }
    case 'tool_end': {
      const logs = [...document.querySelectorAll('.tool-log')];
      const det = logs.reverse().find((x) => x.dataset.toolCallId === (ev.toolCallId || '')) || logs[0];
      if (det) {
        const sum = det.querySelector('summary');
        sum.innerHTML = `<span class="tool-name">${esc(ev.toolName || 'tool')}</span><span class="${ev.isError ? 'tool-err' : 'muted'}">${ev.isError ? '工具失败' : '完成'}</span><span class="muted">${esc(fmtTime(ev.at, { seconds: true }))}</span>`;
        const pre = document.createElement('pre');
        pre.textContent = ev.summary || '（无输出）';
        det.appendChild(pre);
      }
      break;
    }
    case 'message': {
      const msg = ev.message;
      if (!msg) break;
      if (msg.role === 'assistant') {
        const wrap = streamingEl && document.body.contains(streamingEl) ? streamingEl : null;
        if (wrap) {
          const bubble = wrap.querySelector('.msg-bubble');
          const oldThinking = wrap.querySelector('.thinking-box');
          bubble.innerHTML = '';
          renderContentBlocks(bubble, msg.content, { emptyText: msg.stopReason === 'aborted' ? '（已停止）' : '（无文本内容）' });
          if (msg.stopReason === 'aborted') {
            const st = document.createElement('div'); st.className = 'msg-stopped'; st.textContent = '已停止'; bubble.appendChild(st);
          }
          if (msg.errorMessage && msg.stopReason !== 'aborted') {
            const er = document.createElement('div'); er.className = 'msg-error'; er.textContent = `失败：${msg.errorMessage}`; bubble.appendChild(er);
          }
          wrap.querySelector('.msg-head').innerHTML = `<span class="msg-role">研究助手</span><span class="muted">${esc(msg.model ? `${msg.provider || ''}/${msg.model}` : '')}</span><span class="muted">${esc(fmtTime(msg.timestamp))}</span>`;
          clearStreaming();
        } else {
          const el = renderMessageElement(msg);
          if (el) $('transcript').appendChild(el);
        }
      }
      break;
    }
    case 'run_agent_end':
      if (!ev.willRetry) showStatus('正在整理结果…');
      break;
    case 'retry':
      showStatus(`网络或模型重试中（第 ${ev.attempt}/${ev.maxAttempts} 次）…`);
      break;
    case 'run_settled':
      running = false; sending = false;
      updateControls();
      if (ev.aborted) showStatus('已停止', 'stopped');
      else showStatus('回答完成');
      if (streamingEl) {
        const st = streamingEl.querySelector('.msg-stopped');
        if (ev.aborted && !st) {
          const bubble = streamingEl.querySelector('.msg-bubble');
          const d = document.createElement('div'); d.className = 'msg-stopped'; d.textContent = '已停止'; bubble.appendChild(d);
        }
      }
      break;
    case 'run_end':
      running = false; sending = false; updateControls();
      if (ev.status === 'aborted') showStatus('已停止', 'stopped');
      else if (ev.status === 'failed') showStatus('回答失败', 'error');
      else showStatus('回答完成');
      break;
    case 'run_error': {
      running = false; sending = false; updateControls();
      const msg = ev.message || '请求失败';
      showStatus(`失败：${msg}`, 'error');
      toast(msg, 'error');
      if (!$('prompt').value.trim() && lastSubmitted) {
        $('prompt').value = lastSubmitted.text || '';
        autoResize(); saveDraft();
        for (const id of lastSubmitted.refs || []) {
          const item = (materials?.items || []).find((x) => x.id === id);
          if (item) selectedRefs.set(id, { ...item, content: item.content || item.summary || '' });
        }
        renderRefChips();
      }
      break;
    }
    case 'run_aborted':
      running = false; sending = false; updateControls();
      showStatus('已停止', 'stopped');
      break;
    case 'dialog': {
      if (ev.dialog) showDialog(ev.dialog);
      break;
    }
    case 'dialog_resolved':
      if (pendingDialogId === ev.dialogId) hideDialog();
      break;
    case 'notice':
      toast(ev.message || '', ev.level === 'error' ? 'error' : ev.level === 'warning' ? 'warning' : 'info');
      break;
    case 'extension_error':
      toast(`扩展错误：${ev.message}`, 'error');
      break;
    default:
      break;
  }
}

function hideDialog() {
  pendingDialogId = null;
  const dlg = $('dialog-modal');
  if (dlg.open) dlg.close();
  $('dialog-body').innerHTML = '';
}

function showDialog(dialog) {
  if (!dialog) return;
  pendingDialogId = dialog.id;
  pendingDialogKind = dialog.kind || 'confirm';
  $('dialog-title').textContent = dialog.kind === 'confirm' ? (dialog.title || '确认工具调用') : dialog.kind === 'select' ? '请选择' : dialog.kind === 'editor' ? '编辑内容' : '请输入';
  $('dialog-message').textContent = dialog.message || (dialog.kind === 'confirm' ? '' : (dialog.title || ''));
  const body = $('dialog-body');
  body.innerHTML = '';
  if (dialog.kind === 'select') {
    const sel = document.createElement('select');
    sel.id = 'dialog-input';
    for (const opt of dialog.options || []) {
      const o = document.createElement('option');
      o.value = opt; o.textContent = opt;
      sel.appendChild(o);
    }
    body.appendChild(sel);
  } else if (dialog.kind === 'input') {
    const inp = document.createElement('input');
    inp.id = 'dialog-input'; inp.type = 'text'; inp.placeholder = dialog.placeholder || '';
    body.appendChild(inp);
  } else if (dialog.kind === 'editor') {
    const ta = document.createElement('textarea');
    ta.id = 'dialog-input'; ta.value = dialog.value || '';
    body.appendChild(ta);
  }
  $('dialog-ok').textContent = dialog.kind === 'confirm' ? '允许' : '确认';
  $('dialog-cancel').textContent = dialog.kind === 'confirm' ? '拒绝' : '取消';
  const dlg = $('dialog-modal');
  if (!dlg.open) dlg.showModal();
}

async function submitDialog(approved) {
  const id = pendingDialogId;
  if (!id) return;
  const kind = pendingDialogKind || 'confirm';
  let payload;
  if (kind === 'confirm') payload = { id, approved };
  else {
    if (!approved) payload = { id, value: null };
    else {
      const el = $('dialog-input');
      payload = { id, value: el ? el.value : null };
    }
  }
  try {
    await api('/api/dialog', { method: 'POST', body: payload });
    hideDialog();
  } catch (e) {
    toast(e.message, 'error');
    hideDialog();
  }
}

async function sendPrompt() {
  if (sending || running) return;
  const text = $('prompt').value.trim();
  if (!text) { $('prompt').focus(); return; }
  if (state?.session?.readOnly) { toast(state.session.readOnlyReason || '当前会话只读', 'warning'); return; }
  const refs = [...selectedRefs.keys()];
  const rid = (crypto.randomUUID && crypto.randomUUID()) || `req-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  sending = true; updateControls();
  showStatus('正在发送…');
  try {
    const out = await api('/api/messages', { method: 'POST', body: { text, clientRequestId: rid, refs } });
    lastSubmitted = { text, refs };
    if (out.duplicate) {
      sending = false;
      running = false;
      updateControls();
      await refreshState();
      await refreshSessions();
      showStatus('已完成（重复请求不会再次执行）');
      return;
    }
    $('prompt').value = '';
    autoResize(); saveDraft();
    selectedRefs.clear();
    renderRefChips();
    sending = false;
    running = true;
    updateControls();
    showStatus('等待回答…');
  } catch (e) {
    sending = false; running = false; updateControls();
    showStatus(`发送失败：${e.message}`, 'error');
    toast(e.message, 'error');
    lastSubmitted = { text, refs };
    // 保留草稿与引用；用户可直接修改后重试
    saveDraft();
  }
}

async function stopPrompt() {
  if (!running) return;
  showStatus('正在停止…');
  try {
    await api('/api/abort', { method: 'POST', body: {} });
  } catch (e) {
    showStatus(`停止失败：${e.message}`, 'error');
  }
}

async function switchSession(key) {
  if (!key || key === state?.session?.key) return;
  try {
    await api('/api/sessions/open', { method: 'POST', body: { key } });
    await refreshState({ keepDraft: false });
    await refreshSessions();
    showStatus('');
  } catch (e) {
    toast(e.message, 'error');
    renderSessions();
  }
}

async function newSession() {
  try {
    await api('/api/sessions/new', { method: 'POST', body: {} });
    await refreshState({ keepDraft: false });
    await refreshSessions();
    showStatus('');
  } catch (e) {
    toast(e.message, 'error');
  }
}

function wire() {
  $('send-btn').addEventListener('click', sendPrompt);
  $('stop-btn').addEventListener('click', stopPrompt);
  $('prompt').addEventListener('input', () => { autoResize(); saveDraft(); });
  $('prompt').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      sendPrompt();
    }
  });
  $('refresh-materials').addEventListener('click', loadMaterials);
  $('new-session').addEventListener('click', newSession);
  $('session-select').addEventListener('change', (e) => switchSession(e.target.value));
  $('capabilities-btn').addEventListener('click', openCapabilitiesDrawer);
  $('settings-btn').addEventListener('click', openSettingsDrawer);
  $('drawer-close').addEventListener('click', closeDrawer);
  $('drawer-backdrop').addEventListener('click', closeDrawer);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      if (!$('drawer').hidden) closeDrawer();
      else if ($('dialog-modal').open) submitDialog(false);
    }
  });
  $('dialog-ok').addEventListener('click', () => submitDialog(true));
  $('dialog-cancel').addEventListener('click', () => submitDialog(false));
  $('dialog-modal').addEventListener('cancel', (e) => { e.preventDefault(); submitDialog(false); });
}

async function boot() {
  wire();
  try {
    await refreshState();
    await Promise.all([refreshSessions(), loadMaterials()]);
    connectSse();
  } catch (e) {
    setSystemNotice(`工作台加载失败：${e.message}`);
    toast(e.message, 'error');
  }
}

boot();
