#!/usr/bin/env node
/**
 * v0.4.1 验收自动化：真实 Pi SDK + 本地 mock OpenAI-compatible 模型（离线、不耗 API）。
 *
 * 覆盖：
 * - 样例 A 周报（来源与发布时间）经本地资料引用进入 Pi 会话，流式回答
 * - 停止第二次回答、会话重启恢复
 * - bash 工具调用确认、模型失败与恢复
 * - 无模型/断网可读本地资料
 * - 同会话双写保护（只读）与旧会话副本（分支/工具结果/缺失附件/不兼容版本）
 * - 能力列表（工具/技能/旧面板命令/MCP）与本地请求安全校验
 */
import http from 'node:http';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { startWorkbenchServer } from './server.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..');

function parseArgs(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i++) {
    if (!argv[i].startsWith('--')) continue;
    const k = argv[i].slice(2);
    const v = argv[i + 1];
    if (v !== undefined && !v.startsWith('--')) { out[k] = v; i++; } else out[k] = true;
  }
  return out;
}

const args = parseArgs(process.argv.slice(2));
function pickSdk() {
  const candidates = [
    args['pi-sdk'], process.env.THESISFOLIO_PI_SDK, process.env.PI_SDK_PATH,
    path.join(ROOT, 'runtime', 'pi-web', 'node_modules', '@earendil-works', 'pi-coding-agent', 'dist', 'index.js'),
    path.join(os.homedir(), 'Documents', 'Pi-Web-windows-x64', 'Pi Web', 'payload', 'app', 'node_modules', '@earendil-works', 'pi-coding-agent', 'dist', 'index.js'),
  ].filter(Boolean);
  return candidates.find((p) => fs.existsSync(p)) || candidates[candidates.length - 1];
}
function pickPython() {
  const candidates = [
    args.python, process.env.THESISFOLIO_PYTHON, process.env.QS_PYTHON,
    path.join(ROOT, 'python', process.platform === 'win32' ? 'python.exe' : path.join('bin', 'python3')),
    process.env.LOCALAPPDATA ? path.join(process.env.LOCALAPPDATA, 'QuantStudio', 'python', 'python.exe') : '',
    'python',
  ].filter(Boolean);
  return candidates.find((p) => p === 'python' || fs.existsSync(p)) || 'python';
}
const sdkPath = pickSdk();
const python = pickPython();

if (!sdkPath || !fs.existsSync(sdkPath)) {
  console.error(`[FAIL] 找不到 Pi SDK：${sdkPath || '(未定位)'}。请通过 --pi-sdk 或 THESISFOLIO_PI_SDK 指定 dist/index.js。`);
  process.exit(2);
}

const results = [];
function check(name, ok, detail = '') {
  results.push({ name, ok: !!ok, detail: detail === undefined ? '' : String(detail).slice(0, 600) });
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? ` — ${String(detail).slice(0, 220)}` : ''}`);
}
function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }
function sha256File(p) { return crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex'); }
function copyDir(src, dst) { fs.mkdirSync(path.dirname(dst), { recursive: true }); fs.cpSync(src, dst, { recursive: true }); }

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'thesisfolio-v041-'));

function makeAgentDir(name, { withModel = true, baseUrl = '', brokenPackage = false } = {}) {
  const dir = path.join(tmp, name);
  copyDir(path.join(ROOT, 'pi', 'thesisfolio'), path.join(dir, 'packages', 'thesisfolio'));
  const settings = {
    defaultProvider: withModel ? 'mock' : 'deepseek',
    defaultModel: withModel ? 'mock-chat' : 'deepseek-flash',
    packages: ['./packages/thesisfolio', ...(brokenPackage ? ['./packages/does-not-exist'] : [])],
    retry: { enabled: false },
  };
  fs.writeFileSync(path.join(dir, 'settings.json'), JSON.stringify(settings, null, 2), 'utf8');
  if (withModel) {
    fs.writeFileSync(path.join(dir, 'models.json'), JSON.stringify({
      providers: {
        mock: {
          baseUrl: `${baseUrl}/v1`, api: 'openai-completions', apiKey: 'mock-key',
          models: [{ id: 'mock-chat', name: 'Mock Chat', reasoning: false, input: ['text'], cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 }, contextWindow: 128000, maxTokens: 4096 }],
        },
      },
    }, null, 2), 'utf8');
  }
  return dir;
}

function seedProfile(dataDir, researchDir) {
  const py = python;
  const out = execFileSync(py, ['-X', 'utf8', path.join(ROOT, 'scripts', 'workbench_data.py'), 'seed-demo'], {
    cwd: ROOT,
    env: { ...process.env, THESISFOLIO_DATA_DIR: dataDir, THESISFOLIO_RESEARCH_DIR: researchDir, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
    encoding: 'utf8',
    timeout: 60000,
  });
  return JSON.parse(out);
}

// ---------------- Mock OpenAI-compatible model ----------------
let mockRequests = 0;
const mockServer = http.createServer((req, res) => {
  let body = '';
  req.on('data', (c) => { body += c; });
  req.on('end', () => {
    if (!String(req.url).includes('/chat/completions')) { res.writeHead(404); res.end(); return; }
    mockRequests += 1;
    let payload = {};
    try { payload = JSON.parse(body || '{}'); } catch { /* ignore */ }
    const msgs = Array.isArray(payload.messages) ? payload.messages : [];
    const lastUser = [...msgs].reverse().find((m) => m.role === 'user');
    const userText = typeof lastUser?.content === 'string'
      ? lastUser.content
      : (Array.isArray(lastUser?.content) ? lastUser.content.map((p) => p.text || '').join('') : '');
    const lastUserIdx = msgs.map((m) => m.role).lastIndexOf('user');
    const recentTools = msgs.slice(lastUserIdx + 1).filter((m) => m.role === 'tool');
    const lastTool = recentTools.length ? recentTools[recentTools.length - 1] : null;
    const toolText = lastTool ? (typeof lastTool.content === 'string' ? lastTool.content : JSON.stringify(lastTool.content)) : '';
    const allRecentToolText = recentTools.map((m) => typeof m.content === 'string' ? m.content : JSON.stringify(m.content)).join('\n');

    if (userText.includes('失败重试验收')) {
      res.writeHead(500, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ error: { message: 'mock upstream failure for acceptance' } }));
      return;
    }

    res.writeHead(200, { 'content-type': 'text/event-stream; charset=utf-8', 'cache-control': 'no-cache' });
    const sendChunk = (delta, finish = null) => {
      if (!res.destroyed) res.write(`data: ${JSON.stringify({ id: 'chatcmpl-mock', object: 'chat.completion.chunk', created: Math.floor(Date.now() / 1000), model: 'mock-chat', choices: [{ index: 0, delta, finish_reason: finish }] })}\n\n`);
    };
    const finish = (finishReason = 'stop') => { sendChunk({}, finishReason); if (!res.destroyed) { res.write('data: [DONE]\n\n'); res.end(); } };

    // Bash tool confirmation flow
    if (userText.includes('工具确认验收')) {
      if (!lastTool) {
        sendChunk({ role: 'assistant', content: null, tool_calls: [{ index: 0, id: 'call_confirm_1', type: 'function', function: { name: 'bash', arguments: '' } }] });
        sendChunk({ tool_calls: [{ index: 0, function: { arguments: JSON.stringify({ command: 'echo confirm-ok' }) } }] });
        finish('tool_calls');
        return;
      }
      const reply = toolText.includes('confirm-ok') ? `工具确认已允许，执行结果包含 confirm-ok。` : `工具调用被拒绝或未执行：${toolText.slice(0, 120)}`;
      const chunks = reply.match(/[\s\S]{1,5}/g) || [reply];
      let i = 0;
      sendChunk({ role: 'assistant', content: '' });
      const timer = setInterval(() => {
        if (res.destroyed) { clearInterval(timer); return; }
        if (i >= chunks.length) { clearInterval(timer); finish(); return; }
        sendChunk({ content: chunks[i++] });
      }, 10);
      res.on('close', () => clearInterval(timer));
      return;
    }

    // Existing market/research tools acceptance
    if (userText.includes('已有工具验收')) {
      if (!recentTools.length) {
        sendChunk({ role: 'assistant', content: null, tool_calls: [
          { index: 0, id: 'call_tool_market', type: 'function', function: { name: 'market_data_status', arguments: '{}' } },
          { index: 1, id: 'call_tool_research', type: 'function', function: { name: 'research_query', arguments: JSON.stringify({ text: '大豆到港', limit: 5 }) } },
        ] });
        finish('tool_calls');
        return;
      }
      const okMarket = allRecentToolText.includes('M0') || allRecentToolText.includes('symbol');
      const okResearch = allRecentToolText.includes('OB-0001') || allRecentToolText.includes('大豆');
      const reply = `已有工具验收完成：数据湖${okMarket ? '读取成功' : '已返回'}，研究查询${okResearch ? '命中本地记录' : '已返回'}。`;
      const chunks = reply.match(/[\s\S]{1,6}/g) || [reply];
      let i = 0;
      sendChunk({ role: 'assistant', content: '' });
      const timer = setInterval(() => {
        if (res.destroyed) { clearInterval(timer); return; }
        if (i >= chunks.length) { clearInterval(timer); finish(); return; }
        sendChunk({ content: chunks[i++] });
      }, 10);
      res.on('close', () => clearInterval(timer));
      return;
    }

    // Slow answer for stop acceptance
    if (userText.includes('停止验收')) {
      const reply = '这是一段用于停止验收的慢回答，会在取消后保留已停止状态。'.repeat(8);
      const chunks = reply.match(/[\s\S]{1,3}/g) || [reply];
      let i = 0;
      sendChunk({ role: 'assistant', content: '' });
      const timer = setInterval(() => {
        if (res.destroyed) { clearInterval(timer); return; }
        if (i >= chunks.length) { clearInterval(timer); finish(); return; }
        sendChunk({ content: chunks[i++] });
      }, 120);
      res.on('close', () => clearInterval(timer));
      return;
    }

    const source = (userText.match(/来源：([^\n]+)/) || [])[1] || '未知来源';
    const published = (userText.match(/发布时间：([^\n]+)/) || [])[1] || '未知时间';
    const firstSeen = (userText.match(/首次获取：([^\n]+)/) || [])[1] || '未知';
    const title = (userText.match(/标题：([^\n]+)/) || [])[1] || '本地资料';
    const reply = userText.includes('这份周报什么时候发布')
      ? `根据本地资料《${title}》，这份周报由${source}于 ${published.replace('T', ' ')} 发布，首次获取时间 ${firstSeen.replace('T', ' ')}。`
      : `已收到并处理：${userText.split('[用户问题]').pop().trim().slice(0, 60)}。`;
    const chunks = reply.match(/[\s\S]{1,6}/g) || [reply];
    let i = 0;
    sendChunk({ role: 'assistant', content: '' });
    const timer = setInterval(() => {
      if (res.destroyed) { clearInterval(timer); return; }
      if (i >= chunks.length) { clearInterval(timer); finish(); return; }
      sendChunk({ content: chunks[i++] });
    }, 12);
    res.on('close', () => clearInterval(timer));
  });
});
await new Promise((resolve) => mockServer.listen(0, '127.0.0.1', resolve));
const mockPort = mockServer.address().port;
const mockBase = `http://127.0.0.1:${mockPort}`;

function apiClient(url, token) {
  const headers = { 'x-thesisfolio-token': token };
  return {
    url, token,
    async get(p) {
      const res = await fetch(`${url}${p}`, { headers });
      const data = await res.json().catch(() => ({}));
      return { status: res.status, data };
    },
    async post(p, body = {}, extraHeaders = {}) {
      const res = await fetch(`${url}${p}`, { method: 'POST', headers: { ...headers, 'content-type': 'application/json', ...extraHeaders }, body: JSON.stringify(body) });
      const data = await res.json().catch(() => ({}));
      return { status: res.status, data };
    },
  };
}

function connectSse(url, token) {
  const controller = new AbortController();
  const events = [];
  let closed = false;
  (async () => {
    try {
      const res = await fetch(`${url}/api/events?token=${encodeURIComponent(token)}&after=0`, { signal: controller.signal, headers: { accept: 'text/event-stream' } });
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = '';
      while (!closed) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        let idx;
        while ((idx = buf.indexOf('\n\n')) >= 0) {
          const block = buf.slice(0, idx);
          buf = buf.slice(idx + 2);
          const m = block.match(/^data: (.*)$/m);
          if (m) {
            try { events.push(JSON.parse(m[1])); } catch { /* ignore */ }
          }
        }
      }
    } catch { /* stopped */ }
  })();
  const waitFor = async (predicate, timeoutMs = 8000, fromIndex = 0) => {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      for (let i = fromIndex; i < events.length; i++) {
        if (predicate(events[i])) return events[i];
      }
      await sleep(30);
    }
    return null;
  };
  return { events, waitFor, stop() { closed = true; controller.abort(); } };
}

const report = { startedAt: new Date().toISOString(), node: process.version, checks: results };

try {
  // ---------------- Main profile ----------------
  const dataDir = path.join(tmp, 'main-data');
  const researchDir = path.join(tmp, 'main-research');
  const sessionDir = path.join(tmp, 'main-sessions');
  fs.mkdirSync(sessionDir, { recursive: true });
  const seeded = seedProfile(dataDir, researchDir);
  check('样例 A 种子数据写入临时研究库（不触碰默认数据）', seeded.ok === true && seeded.bars?.count === 5 && seeded.observation_id, `${seeded.observation_id} / ${seeded.bars?.count} bars`);

  // baseline comparison (old v0.4.0 query path vs new local materials)
  const baselineStart = Date.now();
  const pyOut = execFileSync(python, ['-X', 'utf8', path.join(ROOT, 'scripts', 'ui_data.py'), 'data'], {
    cwd: ROOT, env: { ...process.env, THESISFOLIO_DATA_DIR: dataDir, THESISFOLIO_RESEARCH_DIR: researchDir, PYTHONUTF8: '1' }, encoding: 'utf8', timeout: 30000,
  });
  const oldData = JSON.parse(pyOut);
  const oldQueryStart = Date.now();
  const oldResearchOut = execFileSync(python, ['-X', 'utf8', path.join(ROOT, 'scripts', 'research.py'), 'query', '大豆到港'], {
    cwd: ROOT, env: { ...process.env, THESISFOLIO_DATA_DIR: dataDir, THESISFOLIO_RESEARCH_DIR: researchDir, PYTHONUTF8: '1' }, encoding: 'utf8', timeout: 30000,
  });
  const oldResearch = JSON.parse(oldResearchOut);
  report.baseline = {
    oldDataCommandMs: Date.now() - baselineStart,
    oldResearchQueryMs: Date.now() - oldQueryStart,
    oldDatasets: oldData.datasets?.length ?? 0,
    oldResearchMatches: oldResearch.results?.length ?? 0,
    note: 'v0.4.0 需要分别调用 ui_data.py data 与 research.py query，并人工衔接；新工作台一次 /api/materials 返回资料与行情。',
  };

  const agentDir = makeAgentDir('main-agent', { withModel: true, baseUrl: mockBase });
  const optsA = {
    root: ROOT, agentDir, sessionDir, dataDir, researchDir, python, sdkPath,
    port: 0, legacyUrl: 'http://127.0.0.1:30141',
  };
  let srvA = await startWorkbenchServer(optsA);
  let apiA = apiClient(srvA.url, srvA.token);
  let sseA = connectSse(srvA.url, srvA.token);

  const st0 = (await apiA.get('/api/state')).data;
  check('宿主可加载 Pi SDK 并自动创建/恢复会话', !!st0.session?.key && st0.session.readOnly === false, st0.session?.file);
  check('模型来自现有 Pi 设置（mock provider）', st0.model?.provider === 'mock' && st0.model?.id === 'mock-chat', JSON.stringify(st0.model));
  const toolNames = new Set((st0.capabilities?.tools || []).map((t) => t.name));
  check('复用 thesisfolio 扩展工具（行情 + 研究）', ['market_data_status', 'market_bars', 'research_query', 'research_record'].every((n) => toolNames.has(n)), `${toolNames.size} tools`);
  const panelNames = new Set((st0.capabilities?.panelCommands || []).map((c) => c.name));
  check('区分旧面板命令与可复用工具', ['today', 'watchlist', 'research', 'notes', 'news', 'review', 'data'].every((n) => panelNames.has(n)) && (st0.capabilities?.panelCommands || []).every((c) => c.panelDependent && !c.available), `${panelNames.size} panel commands`);
  check('能力列表说明 MCP 状态且不影响其它能力', !!st0.capabilities?.mcp && typeof st0.capabilities.mcp.configured === 'boolean', JSON.stringify(st0.capabilities?.mcp));

  const matsStart = Date.now();
  const mats = (await apiA.get('/api/materials')).data;
  report.baseline.newMaterialsMs = Date.now() - matsStart;
  const obs = (mats.items || []).find((x) => x.type === 'observation');
  const evt = (mats.items || []).find((x) => x.type === 'event');
  check('本地资料接口读取样例 A 原件与来源时间', !!obs && obs.source === '国家粮油信息中心 / 港口周报' && obs.published_at === '2026-12-18T15:20:00+08:00' && obs.first_seen_at === '2026-12-18T15:20:08+08:00' && obs.content.includes('172 万吨'), obs?.published_at);
  check('本地行情接口读取样例 M0 数据与自选', mats.watchlist?.[0]?.code === 'M0' && mats.watchlist?.[0]?.close === 2864 && mats.dataset_count === 1, `${mats.dataset_count} dataset`);
  check('样例资料标记为模拟，不会冒称线上来源', obs?.simulated === true && evt?.simulated === undefined, 'simulated flag on fixture observation');

  // security checks
  const noAuth = await fetch(`${srvA.url}/api/state`);
  check('API 缺少本地令牌被拒绝', noAuth.status === 401, `HTTP ${noAuth.status}`);
  const badOrigin = await fetch(`${srvA.url}/api/state`, { headers: { 'x-thesisfolio-token': srvA.token, origin: 'http://evil.example' } });
  check('跨源请求被拒绝', badOrigin.status === 403, `HTTP ${badOrigin.status}`);
  const html = await (await fetch(`${srvA.url}/`)).text();
  check('页面注入本地令牌且前端不包含密钥字段', html.includes(srvA.token) && !/api[_-]?key/i.test(html), 'token meta injected');
  const start0 = (await apiA.get('/api/state')).data;
  const beforeMsgCount = start0.messages.length;
  const missingModelResp = await apiA.post('/api/messages', { text: '   ', clientRequestId: 'bad-1' });
  check('空问题被拒绝且不写入消息', missingModelResp.status === 400 && (await apiA.get('/api/state')).data.messages.length === beforeMsgCount, `HTTP ${missingModelResp.status}`);

  // 1) Sample A question with local reference
  let mark = sseA.events.length;
  const rid1 = 'req-sample-a';
  const ask1 = await apiA.post('/api/messages', { text: '这份周报什么时候发布？', clientRequestId: rid1, refs: [obs.id] });
  check('提问被宿主接受', ask1.status === 202 && ask1.data.accepted === true, ask1.data.clientRequestId);
  const end1 = await sseA.waitFor((e) => e.type === 'run_end' && e.clientRequestId === rid1, 10000, mark);
  const evs1 = sseA.events.slice(mark);
  const st1 = (await apiA.get('/api/state')).data;
  const ans1 = [...st1.messages].reverse().find((m) => m.role === 'assistant');
  const ans1Text = (ans1?.content || []).filter((p) => p.type === 'text').map((p) => p.text).join('\n');
  check('Pi SDK 流式回答样例 A 并引用原件时间与出处', !!end1 && end1.status === 'done'
    && evs1.some((e) => e.type === 'assistant_delta') && ans1Text.includes('2026-12-18')
    && ans1Text.includes('15:20') && ans1Text.includes('15:20:08')
    && ans1Text.includes('国家粮油信息中心') && ans1Text.includes('港口周报'), ans1Text.slice(0, 180));
  check('回答保留模型来源与消息时间', ans1?.provider === 'mock' && ans1?.model === 'mock-chat' && !!ans1?.timestamp, `${ans1?.provider}/${ans1?.model}`);
  const userMsg1 = st1.messages.find((m) => m.role === 'user');
  const userText1 = (userMsg1?.content || []).filter((p) => p.type === 'text').map((p) => p.text).join('\n');
  check('发送时固定带入选中的本地证据引用', userText1.includes('[本地参考资料]') && userText1.includes(obs.id) && userText1.includes('发布时间：2026-12-18T15:20:00+08:00'), 'reference block in user message');
  const msgCountAfter1 = st1.messages.length;
  const dup1 = await apiA.post('/api/messages', { text: '这份周报什么时候发布？', clientRequestId: rid1, refs: [obs.id] });
  await sleep(150);
  const stDup = (await apiA.get('/api/state')).data;
  check('重复请求 ID 幂等：不重复执行已完成任务', dup1.status === 202 && dup1.data.duplicate === true && stDup.messages.length === msgCountAfter1, `messages=${stDup.messages.length}`);

  // 1b) Existing market tool + research query executed through real Pi SDK/extension
  mark = sseA.events.length;
  const ridTools = 'req-existing-tools';
  await apiA.post('/api/messages', { text: '已有工具验收：查数据湖状态并检索研究库的大豆到港资料', clientRequestId: ridTools, refs: [] });
  const endTools = await sseA.waitFor((e) => e.type === 'run_end' && e.clientRequestId === ridTools, 15000, mark);
  const toolEvents = sseA.events.slice(mark);
  const toolStarts = toolEvents.filter((e) => e.type === 'tool_start').map((e) => e.toolName);
  const toolEnds = toolEvents.filter((e) => e.type === 'tool_end');
  check('通过 Pi 会话实际调用已有行情工具与研究查询', !!endTools && endTools.status === 'done'
    && toolStarts.includes('market_data_status') && toolStarts.includes('research_query')
    && toolEnds.length >= 2 && toolEnds.every((e) => !e.isError), `starts=${toolStarts.join(',')}`);

  // 2) Stop second answer
  mark = sseA.events.length;
  const rid2 = 'req-stop';
  await apiA.post('/api/messages', { text: '停止验收：请慢慢回答这个较长的问题', clientRequestId: rid2, refs: [] });
  const firstDelta = await sseA.waitFor((e) => e.type === 'assistant_delta', 6000, mark);
  const abortResp = await apiA.post('/api/abort', {});
  const settle2 = await sseA.waitFor((e) => e.type === 'run_settled' && e.aborted, 8000, mark);
  await sleep(250);
  const st2 = (await apiA.get('/api/state')).data;
  const last2 = st2.messages[st2.messages.length - 1];
  check('第二次回答可停止，界面能收到已停止状态', !!firstDelta && abortResp.status === 200 && !!settle2 && st2.running === false && sseA.events.slice(mark).some((e) => e.type === 'run_aborted'), `last=${last2?.role}/${last2?.stopReason}`);
  check('停止后保留已停止的助手记录，不继续生成', st2.messages.some((m) => m.role === 'assistant' && m.stopReason === 'aborted'), st2.messages.length);

  // 3) Tool confirmation flow (bash guarded by host)
  mark = sseA.events.length;
  const rid3 = 'req-tool';
  await apiA.post('/api/messages', { text: '工具确认验收：请执行 echo confirm-ok', clientRequestId: rid3, refs: [] });
  const dialogEv = await sseA.waitFor((e) => e.type === 'dialog' && e.dialog?.kind === 'confirm', 8000, mark);
  const stDialog = (await apiA.get('/api/state')).data;
  check('危险工具调用触发前端确认框', !!dialogEv && stDialog.dialogs?.some((d) => d.id === dialogEv.dialog.id), dialogEv?.dialog?.title);
  let toolOk = false;
  if (dialogEv) {
    await apiA.post('/api/dialog', { id: dialogEv.dialog.id, approved: true });
    const toolEnd = await sseA.waitFor((e) => e.type === 'tool_end' && e.toolName === 'bash', 8000, mark);
    const end3 = await sseA.waitFor((e) => e.type === 'run_end' && e.clientRequestId === rid3, 10000, mark);
    const st3 = (await apiA.get('/api/state')).data;
    const last3 = [...st3.messages].reverse().find((m) => m.role === 'assistant');
    const text3 = (last3?.content || []).filter((p) => p.type === 'text').map((p) => p.text).join('\n');
    toolOk = !!toolEnd && !toolEnd.isError && String(toolEnd.summary || '').includes('confirm-ok') && !!end3 && end3.status === 'done' && text3.includes('confirm-ok');
    check('确认后工具真实执行并返回结果（默认折叠日志）', toolOk, toolEnd?.summary?.slice(0, 80));
  } else check('确认后工具真实执行并返回结果（默认折叠日志）', false, 'no dialog event');

  // 4) Failure keeps session usable + retry with new request id
  mark = sseA.events.length;
  const rid4 = 'req-fail';
  await apiA.post('/api/messages', { text: '失败重试验收：请返回错误', clientRequestId: rid4, refs: [] });
  const failEv = await sseA.waitFor((e) => e.type === 'run_error' && e.clientRequestId === rid4, 12000, mark);
  await sleep(200);
  const stFail = (await apiA.get('/api/state')).data;
  check('模型失败后展示错误状态且会话仍可用', !!failEv && stFail.running === false && stFail.session?.readOnly === false, failEv?.message?.slice(0, 90));
  mark = sseA.events.length;
  const rid4b = 'req-retry';
  await apiA.post('/api/messages', { text: '这份周报什么时候发布？', clientRequestId: rid4b, refs: [obs.id] });
  const end4b = await sseA.waitFor((e) => e.type === 'run_end' && e.clientRequestId === rid4b, 10000, mark);
  check('失败后可重试并成功继续同一会话', end4b?.status === 'done', end4b?.status);

  // 5) Close & reopen -> same session resumes, continue same topic
  const stBeforeClose = (await apiA.get('/api/state')).data;
  const sessionKeyBefore = stBeforeClose.session?.key;
  const msgBefore = stBeforeClose.messages.length;
  sseA.stop();
  await srvA.close();
  await sleep(200);
  srvA = await startWorkbenchServer(optsA);
  apiA = apiClient(srvA.url, srvA.token);
  sseA = connectSse(srvA.url, srvA.token);
  const stReopen = (await apiA.get('/api/state')).data;
  check('关闭工作台再打开可恢复同一会话', stReopen.session?.key === sessionKeyBefore && stReopen.messages.length === msgBefore, `${stReopen.session?.key} / ${stReopen.messages.length}`);
  mark = sseA.events.length;
  const rid5 = 'req-continue';
  await apiA.post('/api/messages', { text: '继续：这份周报来自哪个机构？', clientRequestId: rid5, refs: [obs.id] });
  const end5 = await sseA.waitFor((e) => e.type === 'run_end' && e.clientRequestId === rid5, 10000, mark);
  const stContinue = (await apiA.get('/api/state')).data;
  check('恢复后继续原话题，追加到同一会话', end5?.status === 'done' && stContinue.session?.key === sessionKeyBefore && stContinue.messages.length > msgBefore, `messages ${msgBefore} -> ${stContinue.messages.length}`);

  // 6) Lock conflict / read-only second writer
  await sleep(100);
  const sessionFile = stContinue.session.file;
  const srvB = await startWorkbenchServer({ ...optsA, port: 0 });
  const apiB = apiClient(srvB.url, srvB.token);
  const stB = (await apiB.get('/api/state')).data;
  const lockResp = await apiB.post('/api/messages', { text: '不应写入', clientRequestId: 'req-readonly', refs: [] });
  check('同一会话第二个窗口只读，避免双写', stB.session?.readOnly === true && lockResp.status === 409 && stB.messages.length > 0, stB.session?.readOnlyReason?.slice(0, 80));
  await srvB.close();
  sseA.stop();
  await srvA.close();

  // ---------------- Legacy sessions profile ----------------
  const legacyAgent = makeAgentDir('legacy-agent', { withModel: true, baseUrl: mockBase });
  const legacySessions = path.join(tmp, 'legacy-sessions');
  fs.mkdirSync(legacySessions, { recursive: true });
  const legacySrc = path.join(ROOT, 'fixtures', 'v0.4.1', 'sessions', 'legacy_v3.jsonl');
  const legacyText = fs.readFileSync(legacySrc, 'utf8').replaceAll('__CWD__', ROOT.replaceAll('\\', '\\\\'));
  const legacyV3 = path.join(legacySessions, 'legacy_v3.jsonl');
  fs.writeFileSync(legacyV3, legacyText, 'utf8');
  const legacyHash = sha256File(legacyV3);
  const v4File = path.join(legacySessions, 'legacy_v4.jsonl');
  fs.writeFileSync(v4File, JSON.stringify({ type: 'session', version: 4, id: '44444444-4444-4444-8444-444444444444', timestamp: '2026-12-16T08:00:00.000Z', cwd: ROOT }) + '\n'
    + JSON.stringify({ type: 'message', id: 'x1', parentId: null, timestamp: '2026-12-16T08:00:01.000Z', message: { role: 'user', content: '未来版本会话', timestamp: 1765872001000 } }) + '\n', 'utf8');
  const v4Hash = sha256File(v4File);
  const v2File = path.join(legacySessions, 'legacy_v2.jsonl');
  fs.writeFileSync(v2File, legacyText.replace('"version":3', '"version":2').replace('11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222'), 'utf8');
  const v2Hash = sha256File(v2File);

  const srvLegacy = await startWorkbenchServer({ root: ROOT, agentDir: legacyAgent, sessionDir: legacySessions, dataDir, researchDir, python, sdkPath, port: 0 });
  const apiLegacy = apiClient(srvLegacy.url, srvLegacy.token);
  const listLegacy = (await apiLegacy.get('/api/sessions')).data.sessions || [];
  const keyForId = (id) => listLegacy.find((s) => s.id === id)?.key;
  const keyV3 = keyForId('11111111-1111-4111-8111-111111111111');
  const keyV4 = keyForId('44444444-4444-4444-8444-444444444444');
  const keyV2 = keyForId('22222222-2222-4222-8222-222222222222');
  if (keyV3) await apiLegacy.post('/api/sessions/open', { key: keyV3 });
  const stV3 = (await apiLegacy.get('/api/state')).data;
  const flatV3 = JSON.stringify(stV3.messages);
  check('旧会话样本打开：展示分支、历史工具结果与缺失附件', !!keyV3 && stV3.session?.branchPoints >= 1
    && stV3.messages.some((m) => m.role === 'toolResult' && m.toolName === 'market_quote')
    && flatV3.includes('"missing":true') && sha256File(legacyV3) === legacyHash, `branchPoints=${stV3.session?.branchPoints}`);
  check('打开旧会话不改动原文件', sha256File(legacyV3) === legacyHash, 'sha256 unchanged');

  if (keyV4) await apiLegacy.post('/api/sessions/open', { key: keyV4 });
  const stV4 = (await apiLegacy.get('/api/state')).data;
  check('不兼容版本会话只读展示，不迁移不截断', !!keyV4 && stV4.session?.readOnly === true && /v4|版本/.test(stV4.session?.readOnlyReason || '') && sha256File(v4File) === v4Hash, stV4.session?.readOnlyReason?.slice(0, 80));

  if (keyV2) await apiLegacy.post('/api/sessions/open', { key: keyV2 });
  const stV2 = (await apiLegacy.get('/api/state')).data;
  check('旧版 v2 会话在副本打开，原文件保持不变', !!keyV2 && stV2.session?.readOnly === false && /副本/.test(stV2.session?.compatibilityNote || '') && sha256File(v2File) === v2Hash, stV2.session?.compatibilityNote);
  await srvLegacy.close();

  // ---------------- No-model / offline profile ----------------
  const nomodelAgent = makeAgentDir('nomodel-agent', { withModel: false, brokenPackage: true });
  fs.writeFileSync(path.join(nomodelAgent, 'mcp.json'), JSON.stringify({ mcpServers: { missing: { command: 'definitely-not-a-real-command-xyz', args: [] } } }), 'utf8');
  const noModelSessions = path.join(tmp, 'nomodel-sessions');
  fs.mkdirSync(noModelSessions, { recursive: true });
  const srvNoModel = await startWorkbenchServer({ root: ROOT, agentDir: nomodelAgent, sessionDir: noModelSessions, dataDir, researchDir, python, sdkPath, port: 0 });
  const apiNoModel = apiClient(srvNoModel.url, srvNoModel.token);
  const stNoModel = (await apiNoModel.get('/api/state')).data;
  const matsNoModel = (await apiNoModel.get('/api/materials')).data;
  const failNoModel = await apiNoModel.post('/api/messages', { text: '这份周报什么时候发布？', clientRequestId: 'req-nomodel', refs: [] });
  check('未配置模型时仍可阅读本地资料与行情', !stNoModel.model && (matsNoModel.items || []).some((x) => x.type === 'observation') && (matsNoModel.watchlist || []).length > 0, JSON.stringify(stNoModel.model));
  check('未配置模型时提问被明确拒绝，不伪造成回答', failNoModel.status === 400 && failNoModel.data.error?.code === 'model_unavailable', failNoModel.data.error?.message?.slice(0, 80));
  const capErrors = stNoModel.capabilities?.errors || [];
  check('缺失可选包只记录警告，其它工具仍加载', (stNoModel.capabilities?.tools || []).some((t) => t.name === 'market_data_status') && capErrors.some((e) => /does-not-exist/i.test(e)), `errors=${capErrors.length}`);
  check('缺失 MCP 命令只说明受影响能力，其余仍可用', (stNoModel.capabilities?.mcp?.unavailable || []).some((x) => /missing/.test(x)) && capErrors.some((e) => /MCP/.test(e)) && (stNoModel.capabilities?.tools || []).some((t) => t.name === 'research_query'), (stNoModel.capabilities?.mcp?.note || '').slice(0, 100));
  await srvNoModel.close();

  report.finishedAt = new Date().toISOString();
  report.passed = results.every((r) => r.ok);
  report.summary = `${results.filter((r) => r.ok).length}/${results.length} checks passed`;
  report.environment = { python: path.basename(python), mockRequests, piSdk: 'local Pi SDK' };
  if (args.report) fs.writeFileSync(String(args.report), JSON.stringify(report, null, 2), 'utf8');
  console.log(`\n${report.summary}`);
  console.log(`临时验收目录：${tmp}`);
  mockServer.close();
  process.exit(report.passed ? 0 : 1);
} catch (e) {
  report.finishedAt = new Date().toISOString();
  report.passed = false;
  report.error = e?.stack || String(e);
  if (args.report) {
    try { fs.writeFileSync(String(args.report), JSON.stringify(report, null, 2), 'utf8'); } catch { /* ignore */ }
  }
  console.error(`\n[FAIL] 验收异常：${e?.stack || e}`);
  mockServer.close();
  process.exit(1);
}
