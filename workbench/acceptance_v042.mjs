#!/usr/bin/env node
/**
 * v0.4.2 验收：四屏布局、全局草稿、引用与返回（真实 Pi SDK + 本地 mock 模型 + 无头浏览器）。
 * 用法：node workbench/acceptance_v042.mjs [--report fixtures/v0.4.2/acceptance_report.json] [--no-browser]
 */
import http from 'node:http';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn, execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { startWorkbenchServer } from './server.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..');
const args = parseArgs(process.argv.slice(2));
function parseArgs(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i++) {
    if (!argv[i].startsWith('--')) continue;
    const k = argv[i].slice(2); const v = argv[i + 1];
    if (v !== undefined && !v.startsWith('--')) { out[k] = v; i++; } else out[k] = true;
  }
  return out;
}
function pickSdk() {
  return [args['pi-sdk'], process.env.THESISFOLIO_PI_SDK, process.env.PI_SDK_PATH,
    path.join(ROOT, 'runtime', 'pi-web', 'node_modules', '@earendil-works', 'pi-coding-agent', 'dist', 'index.js'),
    path.join(os.homedir(), 'Documents', 'Pi-Web-windows-x64', 'Pi Web', 'payload', 'app', 'node_modules', '@earendil-works', 'pi-coding-agent', 'dist', 'index.js')].filter(Boolean).find((p) => fs.existsSync(p));
}
function pickPython() {
  return [args.python, process.env.THESISFOLIO_PYTHON, process.env.QS_PYTHON,
    path.join(ROOT, 'python', process.platform === 'win32' ? 'python.exe' : path.join('bin', 'python3')),
    process.env.LOCALAPPDATA ? path.join(process.env.LOCALAPPDATA, 'QuantStudio', 'python', 'python.exe') : '',
    'python'].filter(Boolean).find((p) => p === 'python' || fs.existsSync(p)) || 'python';
}
function pickChrome() {
  return [args.chrome, process.env.CHROME_PATH,
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].filter(Boolean).find((p) => fs.existsSync(p));
}
const sdkPath = pickSdk();
const python = pickPython();
const chromePath = pickChrome();
const browserEnabled = !args['no-browser'] && !!chromePath;
if (!sdkPath) { console.error('[FAIL] 未找到 Pi SDK，请通过 --pi-sdk 或 THESISFOLIO_PI_SDK 指定'); process.exit(2); }

const results = [];
function check(name, ok, detail = '') {
  results.push({ name, ok: !!ok, detail: String(detail ?? '').slice(0, 700) });
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? ` — ${String(detail).slice(0, 220)}` : ''}`);
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
function copyDir(src, dst) { fs.mkdirSync(path.dirname(dst), { recursive: true }); fs.cpSync(src, dst, { recursive: true }); }

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'thesisfolio-v042-'));
const agentDir = path.join(tmp, 'agent'), dataDir = path.join(tmp, 'data'), researchDir = path.join(tmp, 'research'), sessionDir = path.join(tmp, 'sessions');
fs.mkdirSync(path.join(agentDir, 'packages'), { recursive: true });
fs.mkdirSync(sessionDir, { recursive: true });
copyDir(path.join(ROOT, 'pi', 'thesisfolio'), path.join(agentDir, 'packages', 'thesisfolio'));
execFileSync(python, ['-X', 'utf8', path.join(ROOT, 'scripts', 'workbench_data.py'), 'seed-demo'], {
  cwd: ROOT, env: { ...process.env, THESISFOLIO_DATA_DIR: dataDir, THESISFOLIO_RESEARCH_DIR: researchDir, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' }, timeout: 60000,
});

// ---------------- mock OpenAI-compatible model ----------------
const mockRequests = [];
const mockServer = http.createServer((req, res) => {
  let body = '';
  req.on('data', (c) => { body += c; });
  req.on('end', () => {
    if (!String(req.url).includes('/chat/completions')) { res.writeHead(404); res.end(); return; }
    let payload = {}; try { payload = JSON.parse(body || '{}'); } catch { /* ignore */ }
    const msgs = Array.isArray(payload.messages) ? payload.messages : [];
    const lastUser = [...msgs].reverse().find((m) => m.role === 'user');
    const userText = typeof lastUser?.content === 'string' ? lastUser.content : (Array.isArray(lastUser?.content) ? lastUser.content.map((p) => p.text || '').join('') : '');
    mockRequests.push(userText);
    const question = (userText.split('[用户问题]').pop() || '').trim();
    const hasNews = userText.includes('国家粮油信息中心') || userText.includes('本周大豆到港预估下调');
    const hasChart = userText.includes('行情图表') && userText.includes('M0');
    let reply;
    if (question.includes('到港预估变化')) reply = '根据本地资料《本周大豆到港预估下调 8 万吨》，预估由 180 万吨下调至 172 万吨（减少 8 万吨）。来源：国家粮油信息中心 / 港口周报，发布时间 2026-12-18 15:20。简报对应豆粕主连 M0 收盘 2864 元/吨。';
    else if (question.includes('只根据图表')) reply = '只根据图表回答：豆粕主连 M0 日线区间为 2026-12-14 至 2026-12-18，最新收盘 2864 元/吨。';
    else reply = `已收到引用（新闻：${hasNews ? '有' : '无'}；图表：${hasChart ? '有' : '无'}）。`;
    res.writeHead(200, { 'content-type': 'text/event-stream; charset=utf-8', 'cache-control': 'no-cache' });
    const send = (delta, finish = null) => { if (!res.destroyed) res.write(`data: ${JSON.stringify({ id: 'chatcmpl-mock', object: 'chat.completion.chunk', created: Math.floor(Date.now() / 1000), model: 'mock-chat', choices: [{ index: 0, delta, finish_reason: finish }] })}\n\n`); };
    const chunks = reply.match(/[\s\S]{1,6}/g) || [reply];
    send({ role: 'assistant', content: '' });
    let i = 0;
    const timer = setInterval(() => {
      if (res.destroyed) { clearInterval(timer); return; }
      if (i >= chunks.length) { clearInterval(timer); send({}, 'stop'); res.write('data: [DONE]\n\n'); res.end(); return; }
      send({ content: chunks[i++] });
    }, 8);
    res.on('close', () => clearInterval(timer));
  });
});
await new Promise((r) => mockServer.listen(0, '127.0.0.1', r));
const mockPort = mockServer.address().port;
fs.writeFileSync(path.join(agentDir, 'settings.json'), JSON.stringify({ defaultProvider: 'mock', defaultModel: 'mock-chat', packages: ['./packages/thesisfolio'], retry: { enabled: false } }, null, 2));
fs.writeFileSync(path.join(agentDir, 'models.json'), JSON.stringify({ providers: { mock: { baseUrl: `http://127.0.0.1:${mockPort}/v1`, api: 'openai-completions', apiKey: 'mock-key', models: [{ id: 'mock-chat', name: 'Mock Chat', reasoning: false, input: ['text'], cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 }, contextWindow: 128000, maxTokens: 4096 }] } } }, null, 2));

function apiClient(url, token) {
  const headers = { 'x-thesisfolio-token': token };
  return {
    async get(p) { const r = await fetch(`${url}${p}`, { headers }); return { status: r.status, data: await r.json().catch(() => ({})) }; },
    async post(p, body = {}) { const r = await fetch(`${url}${p}`, { method: 'POST', headers: { ...headers, 'content-type': 'application/json' }, body: JSON.stringify(body) }); return { status: r.status, data: await r.json().catch(() => ({})) }; },
  };
}

// ---------------- CDP browser helper ----------------
class BrowserPage {
  constructor(proc, ws) { this.proc = proc; this.ws = ws; this.id = 0; this.pending = new Map(); this.errors = []; this.consoleErrors = []; }
  static async launch(chromePath, userDataDir, width = 1440, height = 1024) {
    fs.rmSync(userDataDir, { recursive: true, force: true });
    const proc = spawn(chromePath, ['--headless=new', '--disable-gpu', '--no-sandbox', '--remote-debugging-port=0', `--user-data-dir=${userDataDir}`, `--window-size=${width},${height}`, 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
    let buf = '';
    const wsUrl = await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error(`Chrome 启动超时：${buf}`)), 15000);
      proc.stderr.on('data', (d) => { buf += d; const m = buf.match(/DevTools listening on (ws:\/\/[^\s]+)/); if (m) { clearTimeout(timer); resolve(m[1]); } });
      proc.on('exit', (c) => reject(new Error(`Chrome 退出 ${c}：${buf}`)));
    });
    const ws = new WebSocket(wsUrl);
    await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
    const page = new BrowserPage(proc, ws);
    await new Promise((resolve) => { ws.onmessage = (e) => page._onMessage(JSON.parse(e.data)); ws.onopen = resolve; resolve(); });
    const target = await page.send('Target.createTarget', { url: 'about:blank' });
    const att = await page.send('Target.attachToTarget', { targetId: target.result.targetId, flatten: true });
    page.sid = att.result.sessionId;
    await page.send('Page.enable', {}, page.sid);
    await page.send('Runtime.enable', {}, page.sid);
    await page.send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false }, page.sid);
    return page;
  }
  _onMessage(m) {
    if (m.id && this.pending.has(m.id)) { const { resolve } = this.pending.get(m.id); this.pending.delete(m.id); resolve(m); return; }
    if (m.method === 'Runtime.exceptionThrown') this.errors.push(m.params?.exceptionDetails?.exception?.description || m.params?.exceptionDetails?.text || 'exception');
    if (m.method === 'Runtime.consoleAPICalled' && m.params?.type === 'error') this.consoleErrors.push(m.params.args.map((a) => a.value || a.description).join(' '));
    if (m.method === 'Fetch.requestPaused' && typeof this.fetchHandler === 'function') { try { this.fetchHandler(m.params); } catch { /* ignore */ } }
  }
  send(method, params = {}, sid = this.sid) { return new Promise((resolve) => { const id = ++this.id; this.pending.set(id, { resolve }); this.ws.send(JSON.stringify({ id, method, params, ...(sid ? { sessionId: sid } : {}) })); }); }
  async eval(expr) {
    const r = await this.send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
    if (r.result?.exceptionDetails) throw new Error(r.result.exceptionDetails.exception?.description || r.result.exceptionDetails.text);
    return r.result?.result?.value;
  }
  async waitFor(expr, timeout = 10000, interval = 80) {
    const deadline = Date.now() + timeout;
    let last;
    while (Date.now() < deadline) {
      try { last = await this.eval(expr); if (last) return last; } catch (e) { last = e.message; }
      await sleep(interval);
    }
    throw new Error(`等待条件超时：${expr.slice(0, 140)}（最后值：${String(last)}）`);
  }
  async goto(url) { await this.send('Page.navigate', { url }, this.sid); await sleep(300); }
  async screenshot(file) { const r = await this.send('Page.captureScreenshot', { format: 'png' }, this.sid); if (r.result?.data) fs.writeFileSync(file, Buffer.from(r.result.data, 'base64')); }
  async close() { try { this.ws.close(); } catch { /* ignore */ } try { this.proc.kill(); } catch { /* ignore */ } }
}

let srv = null, page = null, report = { checks: results };
try {
  srv = await startWorkbenchServer({ root: ROOT, agentDir, sessionDir, dataDir, researchDir, python, sdkPath, port: 0, legacyUrl: 'http://127.0.0.1:30141' });
  const api = apiClient(srv.url, srv.token);

  // ---------- API/data checks ----------
  const wsResp = await api.get('/api/workspace');
  const ws = wsResp.data;
  const latest = ws.overview?.latest_change;
  const m0 = (ws.market?.rows || []).find((r) => r.code === 'M0');
  check('四屏数据接口返回本地目录/新闻/行情/概览', wsResp.status === 200 && ws.catalog?.length === 73 && ws.news?.items?.length === 1 && !!m0 && ws.overview?.has_any === true, `catalog=${ws.catalog?.length}`);
  check('研究概览首条为真实资料且摘要去除元数据头', latest?.title === '本周大豆到港预估下调 8 万吨' && String(latest?.summary || '').startsWith('据国家粮油信息中心') && !String(latest?.summary || '').includes('发布时间：'), latest?.summary?.slice(0, 60));
  check('首条变化与重要新闻按同一原件去重', ws.overview?.news?.length === 0, `key_news=${ws.overview?.news?.length}`);
  check('行情数据为本地真实 M0 日线（价格/日期/单位/来源）', m0?.price === 2864 && m0?.date === '2026-12-18' && m0?.unit === '元/吨' && m0?.exchange_name === '大连商品交易所' && m0?.source_label === '本地样例（模拟）', JSON.stringify({ price: m0?.price, date: m0?.date, unit: m0?.unit }));
  const klineResp = await api.get('/api/kline?symbol=M0&interval=d');
  check('K 线接口返回真实日线且标注可用周期/单位/复权', klineResp.data?.bars?.length === 5 && klineResp.data.bars[4].close === 2864 && klineResp.data.available_intervals?.join(',') === 'd' && klineResp.data.unit === '元/吨' && klineResp.data.adjust === '', JSON.stringify({ count: klineResp.data?.bars?.length, available: klineResp.data?.available_intervals }));
  const dataTabHtml = await (await fetch(`${srv.url}/app.js`)).text();
  check('前端资源离线自包含（无 CDN/远程脚本）', !/https?:\/\/(cdn|fonts\.googleapis|fonts\.gstatic|unpkg|cdnjs)/i.test(dataTabHtml) && fs.existsSync(path.join(ROOT, 'workbench', 'public', 'assets', 'dusk-mountains.png')), 'local fonts fallback + bundled backdrop image');

  if (!browserEnabled) {
    check('无头浏览器四屏验收（未找到 Chrome/Edge，跳过）', true, 'skipped');
  } else {
    page = await BrowserPage.launch(chromePath, path.join(tmp, 'chrome'));
    await page.goto(`${srv.url}/#research`);
    await page.waitFor(`!!document.querySelector('.latest-panel') && !!document.querySelector('.market-card') && document.querySelectorAll('.tab').length===4`, 12000);
    await page.screenshot(path.join(tmp, '01-research.png'));

    // 1. shared shell + research overview
    const shell = await page.eval(`(()=>{const header=document.querySelector('.topbar').getBoundingClientRect(); const comp=document.querySelector('.composer').getBoundingClientRect(); return {hh:Math.round(header.height), tabs:[...document.querySelectorAll('.primary-tabs .tab')].map(b=>b.innerText), active:document.querySelector('.tab.active')?.innerText, compW:Math.round(document.querySelector('.composer-inner').getBoundingClientRect().width), compBottom:Math.round(window.innerHeight-comp.bottom), title:document.querySelector('.latest-title')?.innerText, summary:document.querySelector('.latest-summary')?.innerText, marketName:document.querySelector('.market-card-name')?.innerText, marketMeta:document.querySelector('.market-card-meta')?.innerText, keyNews:document.querySelector('#key-news-heading')?.parentElement?.nextElementSibling?.innerText?.trim()};})()`);
    check('统一外框：顶部 56px、四 Tab、默认研究页、底部 860px 输入区', shell.hh === 56 && shell.tabs.join(',') === '数据,新闻,行情,研究' && shell.active === '研究' && Math.round(shell.compW) === 860 && shell.compBottom >= 0 && shell.compBottom <= 30, JSON.stringify({ hh: shell.hh, compW: shell.compW, compBottom: shell.compBottom }));
    check('研究首页：最近更新有出处/时间，重要行情含日期与口径', shell.title === '本周大豆到港预估下调 8 万吨' && shell.summary.includes('据国家粮油信息中心') && shell.marketName.includes('豆粕主连') && shell.marketMeta.includes('2026-12-18') && shell.marketMeta.includes('元/吨'), `${shell.marketMeta}`);
    check('研究首页不重复展示首条新闻；无增量不编摘要', String(shell.keyNews || '').includes('暂无更多重要新闻'), shell.keyNews);

    // 2. Data screen: table, filter, drawer
    await page.eval(`document.getElementById('tab-data').click()`);
    await page.waitFor(`document.querySelectorAll('.catalog-row').length===73`, 6000);
    const dataInfo = await page.eval(`(()=>{document.getElementById('catalog-search').value='豆粕'; document.getElementById('catalog-search').dispatchEvent(new Event('input',{bubbles:true})); return {rows:document.querySelectorAll('.catalog-row').length, headers:[...document.querySelectorAll('.catalog-table th')].map(x=>x.innerText)};})()`);
    check('数据目录：六列目录、搜索过滤只筛不发消息', dataInfo.rows === 1 && dataInfo.headers.join(',') === '数据名称,来源,覆盖范围,更新频率,最近更新,状态', dataInfo.headers.join(','));
    await page.eval(`document.querySelector('.catalog-row').click()`);
    await page.waitFor(`!document.getElementById('drawer').hidden && !!document.querySelector('#drawer-sample table, #drawer-sample p')`, 6000);
    const drawerText = await page.eval(`document.getElementById('drawer-body').innerText`);
    check('数据详情抽屉展示真实样本/口径', drawerText.includes('最近样本') && drawerText.includes('2026-12-18') && drawerText.includes('2,864'), drawerText.slice(0, 80));
    await page.eval(`document.getElementById('drawer-close').click(); const s=document.getElementById('catalog-search'); s.value=''; s.dispatchEvent(new Event('input',{bubbles:true}));`);
    await page.eval(`document.getElementById('add-source-btn').click()`);
    const addSourceText = await page.eval(`document.getElementById('drawer-body').innerText`);
    check('添加来源抽屉（0.4.7：三种意图+未上线自动采集说明，未试取不报已保存）', addSourceText.includes('仅本次使用') && addSourceText.includes('每周帮我看') && addSourceText.includes('未上线自动采集') && !addSourceText.includes('已保存为来源'), addSourceText.slice(0, 60));
    await page.eval(`document.getElementById('drawer-close').click()`);
    await page.screenshot(path.join(tmp, '02-data.png'));

    // 3. News screen: list + reader + timeline; select + half draft
    await page.eval(`document.getElementById('tab-news').click()`);
    await page.waitFor(`document.querySelectorAll('.news-item').length===1 && !!document.querySelector('.article-title')`, 8000);
    const newsInfo = await page.eval(`({title:document.querySelector('.article-title')?.innerText, meta:document.querySelector('.article-meta')?.innerText, timeline:document.querySelector('.timeline')?.innerText, chips:[...document.querySelectorAll('#ref-chips .ref-label')].map(x=>x.innerText), related:!!document.querySelector('#news-mini-chart svg')})`);
    check('新闻页：列表/正文/来源/发布与首次获取/事件时间线', newsInfo.title === '本周大豆到港预估下调 8 万吨' && newsInfo.meta.includes('国家粮油信息中心') && newsInfo.meta.includes('15:20:00') && newsInfo.meta.includes('15:20:08') && newsInfo.timeline.includes('180 万吨') && newsInfo.timeline.includes('172 万吨') && newsInfo.timeline.includes('等待实际数据公布') && !newsInfo.timeline.includes('168'), newsInfo.meta);
    check('新闻与关联行情联动，当前对象进入全局引用', newsInfo.related === true && newsInfo.chips.some((x) => x.includes('本周大豆到港预估下调')), JSON.stringify(newsInfo.chips));
    await page.eval(`(()=>{const ta=document.getElementById('prompt'); ta.value='这份周报的到港预估变化是多少？'; ta.dispatchEvent(new Event('input',{bubbles:true}));})()`);
    await page.screenshot(path.join(tmp, '03-news.png'));

    // 4. Market screen: real chart, both refs preserved, period toggles honest
    await page.eval(`document.getElementById('tab-market').click()`);
    await page.waitFor(`!!document.querySelector('#market-svg') && document.querySelectorAll('#ref-chips .ref-chip').length===2`, 12000);
    const marketInfo = await page.eval(`(()=>{const svg=document.querySelector('#market-svg'); return {title:document.querySelector('#market-header h2')?.innerText, header:document.querySelector('#market-header')?.innerText.replace(/\\n/g,' | '), candles:svg.querySelectorAll('rect').length, refs:[...document.querySelectorAll('#ref-chips .ref-label')].map(x=>x.innerText), prompt:document.getElementById('prompt').value, activePeriod:document.querySelector('.period-btn.active')?.innerText, disabledPeriods:[...document.querySelectorAll('.period-btn:disabled')].map(x=>x.innerText), foot:document.getElementById('chart-foot')?.innerText.replace(/\\n/g,' '), marker:svg.textContent.includes('盘后')};})()`);
    check('行情页：真实 K 线/成交量/坐标/日期/口径/来源，切换后引用同时更新', marketInfo.title === '豆粕主连' && marketInfo.candles >= 10 && marketInfo.header.includes('2,864') && marketInfo.header.includes('2026-12-18') && marketInfo.header.includes('元/吨') && marketInfo.foot.includes('本地样例'), marketInfo.header);
    check('周期仅开放真实可用项，未接入周期如实禁用', marketInfo.activePeriod === '日线' && marketInfo.disabledPeriods.includes('分时') && marketInfo.disabledPeriods.includes('周线') && marketInfo.disabledPeriods.includes('月线'), marketInfo.disabledPeriods.join(','));
    check('新闻引用与图表引用同时保留，写了一半的草稿跨页不丢', marketInfo.refs.length === 2 && marketInfo.refs.some((x) => x.includes('本周大豆')) && marketInfo.refs.some((x) => x.includes('M0') && x.includes('日线')) && marketInfo.prompt === '这份周报的到港预估变化是多少？', JSON.stringify(marketInfo.refs));
    check('行情图包含真实时间的事件标记与盘后说明', marketInfo.marker === true, '15:20 盘后发布 marker');
    await page.screenshot(path.join(tmp, '04-market.png'));

    // chart range zoom + restore across tabs
    const beforeRange = await page.eval(`document.getElementById('chart-foot').innerText.slice(0,42)`);
    await page.eval(`(()=>{const svg=document.getElementById('market-svg'); const r=svg.getBoundingClientRect(); svg.dispatchEvent(new WheelEvent('wheel',{deltaY:-100,clientX:r.left+r.width/2,clientY:r.top+r.height/2,bubbles:true,cancelable:true}));})()`);
    await page.waitFor(`document.getElementById('chart-foot').innerText.includes('/5 根') && !document.getElementById('chart-foot').innerText.startsWith('2026-12-14 ~ 2026-12-18 · 5/5')`, 3000);
    const zoomRange = await page.eval(`document.getElementById('chart-foot').innerText.replace(/\\n/g,' ').slice(0,60)`);
    await page.eval(`document.getElementById('tab-news').click()`); await sleep(300);
    await page.eval(`document.getElementById('tab-market').click()`); await sleep(500);
    const restoredRange = await page.eval(`document.getElementById('chart-foot').innerText.replace(/\\n/g,' ').slice(0,60)`);
    check('切页返回恢复选中行与图表区间（滚轮缩放状态）', zoomRange !== beforeRange && restoredRange === zoomRange, `${beforeRange} -> ${zoomRange}`);
    // selected row restored
    const selectedRow = await page.eval(`document.querySelector('.watch-row.selected .watch-code')?.innerText`);
    check('切换页面返回时还原选中行与焦点状态', selectedRow === 'M0', selectedRow);

    // 5. Back to Research: draft preserved; send only once with both refs
    await page.eval(`document.getElementById('tab-research').click()`); await sleep(400);
    const beforeSendPrompt = await page.eval(`document.getElementById('prompt').value`);
    const reqBefore = mockRequests.length;
    await page.eval(`document.getElementById('send-btn').click()`);
    await page.waitFor(`document.querySelectorAll('#transcript .msg.assistant .msg-bubble').length>=1 && document.querySelector('#transcript .msg.assistant .msg-bubble').innerText.includes('预估由 180 万吨')`, 15000);
    await sleep(350);
    const afterSend = await page.eval(`(()=>{const ta=document.getElementById('prompt').value; return {ta, thread:!document.getElementById('research-thread').hidden, msgs:document.querySelectorAll('#transcript .msg').length, userRefs:document.querySelectorAll('#transcript .msg.user .msg-refs .ref-chip').length, answer:document.querySelector('#transcript .msg.assistant .msg-bubble')?.innerText, citations:[...document.querySelectorAll('.citation-link')].map(x=>x.innerText), status:document.getElementById('run-status')?.innerText};})()`);
    const promptFirst = mockRequests[reqBefore] || '';
    check('从行情页发送后进入研究对话，仅发送一次且同时发送新闻+图表引用', beforeSendPrompt === '这份周报的到港预估变化是多少？' && afterSend.ta === '' && afterSend.thread && mockRequests.length === reqBefore + 1 && promptFirst.includes('[本地参考资料]') && promptFirst.includes('国家粮油信息中心') && promptFirst.includes('行情图表') && promptFirst.includes('M0') && promptFirst.includes('2026-12-15 ~ 2026-12-18'), `requests +${mockRequests.length - reqBefore}`);
    check('回答显示来源/时间/模型，引用块保留并可点击定位原文或标的', afterSend.answer.includes('国家粮油信息中心') && afterSend.answer.includes('2026-12-18 15:20') && afterSend.userRefs === 2 && afterSend.citations.some((x) => x.includes('本周大豆')) && afterSend.citations.some((x) => x === 'M0'), afterSend.citations.join(' / ').slice(0, 120));
    await page.screenshot(path.join(tmp, '05-thread.png'));

    // 6. Citation jump + return to answer
    await page.eval(`document.querySelector('.citation-link[data-open-material]').click()`);
    await page.waitFor(`document.querySelector('.tab.active')?.id==='tab-news' && !document.getElementById('return-bar').hidden`, 5000);
    const citeNav = await page.eval(`({active:document.querySelector('.tab.active')?.id, article:document.querySelector('.article-title')?.innerText, ret:!document.getElementById('return-bar').hidden})`);
    await page.eval(`document.getElementById('return-btn').click()`);
    await page.waitFor(`document.querySelector('.tab.active')?.id==='tab-research' && !document.getElementById('research-thread').hidden && document.querySelector('#transcript .msg.assistant')`, 5000);
    const backNav = await page.eval(`({active:document.querySelector('.tab.active')?.id, thread:!document.getElementById('research-thread').hidden, ret:!document.getElementById('return-bar').hidden, ans:document.querySelector('#transcript .msg.assistant .msg-bubble')?.innerText.slice(0,40)})`);
    check('点回答中的原文可定位资料，返回原回答且不重发消息', citeNav.active === 'tab-news' && citeNav.article === '本周大豆到港预估下调 8 万吨' && backNav.active === 'tab-research' && backNav.thread && !backNav.ret && mockRequests.length === reqBefore + 1, JSON.stringify({ citeNav, backNav }));
    // click M0 citation -> market, return
    await page.eval(`document.querySelector('.citation-link[data-open-symbol]').click()`);
    await page.waitFor(`document.querySelector('.tab.active')?.id==='tab-market' && !document.getElementById('return-bar').hidden`, 8000);
    await page.eval(`document.getElementById('return-btn').click()`);
    await page.waitFor(`document.querySelector('.tab.active')?.id==='tab-research' && !document.getElementById('research-thread').hidden`, 4000);
    check('点回答中的标的可定位行情并返回原回答', true, 'M0 -> 行情 -> 返回原回答');

    // 7. Remove one reference, send another question; verify only kept ref sent; suppressed not re-added
    await page.eval(`document.getElementById('tab-news').click()`); await sleep(300);
    await page.eval(`document.querySelector('.news-item').click()`); await sleep(200);
    await page.eval(`document.getElementById('tab-market').click()`); await sleep(800);
    await page.waitFor(`document.querySelectorAll('#ref-chips .ref-chip').length===2`, 8000);
    await page.eval(`(()=>{const chip=[...document.querySelectorAll('#ref-chips .ref-chip')].find(c=>c.innerText.includes('本周大豆')); chip.querySelector('button').click();})()`);
    await sleep(200);
    const refsAfterRemove = await page.eval(`[...document.querySelectorAll('#ref-chips .ref-chip')].map(x=>x.innerText)`);
    await page.eval(`(()=>{const ta=document.getElementById('prompt'); ta.value='只根据图表再问一次'; ta.dispatchEvent(new Event('input',{bubbles:true}));})()`);
    const reqBefore2 = mockRequests.length;
    await page.eval(`document.getElementById('send-btn').click()`);
    await page.waitFor(`document.querySelectorAll('#transcript .msg.assistant .msg-bubble').length>=1 && [...document.querySelectorAll('#transcript .msg.assistant .msg-bubble')].pop().innerText.includes('只根据图表回答')`, 15000);
    await sleep(300);
    const promptSecond = mockRequests[reqBefore2] || '';
    const refsSent2 = await page.eval(`[...document.querySelectorAll('#transcript .msg.user .msg-refs .ref-chip')].slice(-1).map(x=>x.innerText)`);
    check('移除一项引用后发送另一问：只发送剩余引用', refsAfterRemove.length === 1 && refsAfterRemove[0].includes('M0') && mockRequests.length === reqBefore2 + 1 && promptSecond.includes('行情图表') && !promptSecond.includes('国家粮油信息中心') && !promptSecond.includes('本周大豆到港预估下调') && refsSent2.length === 1 && refsSent2[0].includes('M0'), `refs=${refsSent2.join(',')}`);
    // removed news shouldn't auto re-add when browsing news again
    await page.eval(`document.getElementById('tab-news').click()`); await sleep(500);
    await page.eval(`document.getElementById('tab-market').click()`); await sleep(600);
    const refsAfterBrowse = await page.eval(`[...document.querySelectorAll('#ref-chips .ref-chip')].map(x=>x.innerText)`);
    check('移除的引用不会因浏览其他对象自动补回', !refsAfterBrowse.some((x) => x.includes('本周大豆')), JSON.stringify(refsAfterBrowse));

    // 8. local search Enter only filters (never sends); Chinese IME Enter not send
    const reqBefore3 = mockRequests.length;
    await page.eval(`document.getElementById('tab-news').click()`); await sleep(300);
    await page.eval(`(()=>{const inp=document.getElementById('news-search'); inp.value='不存在'; inp.dispatchEvent(new Event('input',{bubbles:true})); inp.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));})()`);
    await sleep(300);
    const searchState = await page.eval(`({items:document.querySelectorAll('.news-item').length, empty:document.getElementById('news-list').innerText, reqs:0})`);
    check('局部搜索回车只筛选，不触发全局发送', searchState.items === 0 && searchState.empty.includes('没有符合') && mockRequests.length === reqBefore3, searchState.empty.slice(0, 50));
    await page.eval(`(()=>{const inp=document.getElementById('news-search'); inp.value=''; inp.dispatchEvent(new Event('input',{bubbles:true}));})()`);
    // IME composition Enter in composer should not send
    await page.eval(`(()=>{const ta=document.getElementById('prompt'); ta.value='中文选词测试'; const ev=new KeyboardEvent('keydown',{key:'Enter',isComposing:true,bubbles:true,cancelable:true}); ta.dispatchEvent(ev);})()`);
    await sleep(300);
    check('中文输入法选词回车不发送', mockRequests.length === reqBefore3, `requests=${mockRequests.length}`);
    // clear composer draft? keep for next
    await page.eval(`(()=>{const ta=document.getElementById('prompt'); ta.value=''; ta.dispatchEvent(new Event('input',{bubbles:true})); document.getElementById('tab-research').click();})()`);
    await sleep(400);

    // 9. Draft per research question + refresh isolation
    // ensure overview to access history drawer
    await page.eval(`if(!document.getElementById('back-to-overview-btn').hidden && !document.getElementById('research-thread').hidden) document.getElementById('back-to-overview-btn').click()`);
    await page.waitFor(`!!document.getElementById('history-btn')`, 5000);
    await page.eval(`(()=>{const ta=document.getElementById('prompt'); ta.value='A 问题草稿'; ta.dispatchEvent(new Event('input',{bubbles:true}));})()`);
    await page.eval(`document.getElementById('history-btn').click()`);
    await page.waitFor(`!document.getElementById('research-drawer').hidden`, 4000);
    const sessionInfo = await page.eval(`({count:document.querySelectorAll('.session-item').length, texts:[...document.querySelectorAll('.session-item')].map(x=>x.innerText.replace(/\\n/g,' | ')), records:document.querySelectorAll('.record-item').length})`);
    check('研究记录抽屉展示当前问题（Pi 会话）与本地长期记录', sessionInfo.count >= 1 && sessionInfo.records >= 1, `sessions=${sessionInfo.count}, records=${sessionInfo.records}`);
    await page.eval(`document.getElementById('new-question-btn').click()`);
    await page.waitFor(`document.getElementById('research-drawer').hidden && document.getElementById('prompt').value===''`, 8000);
    await page.eval(`(()=>{const ta=document.getElementById('prompt'); ta.value='B 问题草稿'; ta.dispatchEvent(new Event('input',{bubbles:true}));})()`);
    await sleep(300);
    await page.send('Page.reload', {}, page.sid);
    await sleep(600);
    await page.waitFor(`document.readyState==='complete' && !!document.querySelector('.latest-panel')`, 10000);
    await sleep(400);
    const afterReload = await page.eval(`({prompt:document.getElementById('prompt').value, active:document.querySelector('.tab.active')?.id, overview:!document.getElementById('research-overview').hidden})`);
    check('刷新后 B 问题只恢复 B 草稿，不把 A 草稿带入 B', afterReload.prompt === 'B 问题草稿' && afterReload.active === 'tab-research' && afterReload.overview, JSON.stringify(afterReload));
    // switch back to A via research drawer; A draft restored
    await page.eval(`document.getElementById('history-btn').click()`);
    await page.waitFor(`document.querySelectorAll('.session-item').length>=2`, 6000);
    await page.eval(`(()=>{const cur=document.querySelector('.session-item.current'); const other=[...document.querySelectorAll('.session-item')].find(x=>x!==cur); other.click();})()`);
    await page.waitFor(`document.getElementById('prompt').value==='A 问题草稿' && !document.getElementById('research-thread').hidden`, 8000);
    const aDraft = await page.eval(`({prompt:document.getElementById('prompt').value, active:!document.getElementById('research-thread').hidden})`);
    // switch back to B and ensure B draft restored
    await page.eval(`document.getElementById('back-to-overview-btn').click()`); await sleep(250);
    await page.eval(`document.getElementById('history-btn').click()`);
    await page.waitFor(`document.querySelectorAll('.session-item').length>=2`, 4000);
    await page.eval(`(()=>{const cur=document.querySelector('.session-item.current'); const other=[...document.querySelectorAll('.session-item')].find(x=>x!==cur); other.click();})()`);
    await page.waitFor(`document.getElementById('prompt').value==='B 问题草稿'`, 8000);
    const bDraft = await page.eval(`document.getElementById('prompt').value`);
    check('切换研究问题分别保存与恢复草稿（A ↔ B）', aDraft.prompt === 'A 问题草稿' && aDraft.active && bDraft === 'B 问题草稿', `${aDraft.prompt} / ${bDraft}`);

    // 9a. global input attachments: paste URL, text file, image fallback (no fake success)
    await page.eval(`(()=>{const ta=document.getElementById('prompt'); ta.value=''; ta.dispatchEvent(new Event('input',{bubbles:true})); document.querySelectorAll('#ref-chips [data-remove-ref]').forEach(b=>b.click());})()`);
    await sleep(250);
    await page.eval(`(()=>{const ta=document.getElementById('prompt'); const dt=new DataTransfer(); dt.setData('text/plain','https://example.com/intake-report'); const ev=new ClipboardEvent('paste',{clipboardData:dt,bubbles:true,cancelable:true}); ta.dispatchEvent(ev);})()`);
    await sleep(300);
    const urlRefs = await page.eval(`[...document.querySelectorAll('#ref-chips .ref-chip')].map(x=>x.innerText)`);
    check('粘贴网址成为可移除引用（不自动抓取页面）', urlRefs.length === 1 && urlRefs[0].includes('网址') && urlRefs[0].includes('example.com/intake-report'), JSON.stringify(urlRefs));
    await page.eval(`document.querySelectorAll('#ref-chips [data-remove-ref]').forEach(b=>b.click())`);
    await sleep(200);
    const txtFile = path.join(tmp, 'port-note.txt');
    fs.writeFileSync(txtFile, '港口库存 120 万吨\n这是文本文件引用测试。', 'utf8');
    const pngFile = path.join(tmp, 'shot.png');
    fs.writeFileSync(pngFile, Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p9sAAAAASUVORK5CYII=', 'base64'));
    const doc = await page.send('DOM.getDocument', {}, page.sid);
    const node = await page.send('DOM.querySelector', { nodeId: doc.result.root.nodeId, selector: '#file-input' }, page.sid);
    await page.send('DOM.setFileInputFiles', { nodeId: node.result.nodeId, files: [txtFile, pngFile] }, page.sid);
    await sleep(700);
    const fileRefs = await page.eval(`[...document.querySelectorAll('#ref-chips .ref-chip')].map(x=>x.innerText)`);
    check('文本附件可读取，图片在文本模型下只保留说明不发图片', fileRefs.some((x) => x.includes('port-note.txt') && !x.includes('图片未发送')) && fileRefs.some((x) => x.includes('shot.png') && x.includes('图片未发送')), JSON.stringify(fileRefs));
    await page.eval(`document.querySelectorAll('#ref-chips [data-remove-ref]').forEach(b=>b.click())`);
    await sleep(150);

    // 9b. responsive: 1366x768 notebook and narrow screen no horizontal overflow
    await page.eval(`document.getElementById('tab-research').click()`); await sleep(250);
    await page.send('Emulation.setDeviceMetricsOverride', { width: 1366, height: 768, deviceScaleFactor: 1, mobile: false }, page.sid);
    await sleep(300);
    const note = await page.eval(`({sw:document.documentElement.scrollWidth, iw:window.innerWidth, comp:!!document.getElementById('prompt'), tabs:getComputedStyle(document.querySelector('.primary-tabs')).display})`);
    await page.send('Emulation.setDeviceMetricsOverride', { width: 360, height: 780, deviceScaleFactor: 1, mobile: true }, page.sid);
    await sleep(300);
    const narrow = await page.eval(`({sw:document.documentElement.scrollWidth, iw:window.innerWidth, comp:!!document.getElementById('prompt'), tabs:getComputedStyle(document.querySelector('.primary-tabs')).display})`);
    check('1366×768 笔记本与 360px 窄屏主输入可用、无横向溢出', note.comp && narrow.comp && note.sw <= note.iw + 1 && narrow.sw <= narrow.iw + 1, JSON.stringify({ note, narrow }));
    await page.send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1024, deviceScaleFactor: 1, mobile: false }, page.sid);
    await sleep(200);

    // 10. Normal/empty data states + loading/error contract
    const errors = [...page.errors, ...page.consoleErrors].filter((x) => x && !/favicon/i.test(x));
    check('浏览器全程无未捕获异常/控制台错误', errors.length === 0, errors.slice(0, 3).join(' | '));
    // empty states with a fresh data dir (no seed) via separate server in browser
    const emptyData = path.join(tmp, 'empty-data'), emptyResearch = path.join(tmp, 'empty-research');
    const srvEmpty = await startWorkbenchServer({ root: ROOT, agentDir, sessionDir: path.join(tmp, 'empty-sessions'), dataDir: emptyData, researchDir: emptyResearch, python, sdkPath, port: 0 });
    await page.goto(`${srvEmpty.url}/#research`);
    await page.waitFor(`document.querySelector('.latest-title')?.innerText==='暂无本地更新'`, 8000);
    const emptyResearchText = await page.eval(`document.getElementById('research-overview').innerText`);
    await page.eval(`document.getElementById('tab-news').click()`); await sleep(300);
    const emptyNewsText = await page.eval(`document.getElementById('news-reader').innerText + ' ' + document.getElementById('news-list').innerText`);
    await page.eval(`document.getElementById('tab-market').click()`); await sleep(600);
    const emptyMarketText = await page.eval(`document.getElementById('watchlist-list').innerText + ' ' + document.getElementById('market-chart').innerText`);
    await page.eval(`document.getElementById('tab-data').click()`); await sleep(300);
    const emptyDataText = await page.eval(`document.getElementById('catalog-tbody').innerText`);
    check('空数据四屏显示明确空状态，不展示演示内容', emptyResearchText.includes('暂无本地更新') && emptyNewsText.includes('本地暂无新闻资料') && emptyMarketText.includes('本地自选为空') && emptyDataText.includes('候选（未验证）'), 'empty research/news/market/data');
    await srvEmpty.close();
    // loading + error + retry states via CDP Fetch interception (workspace API fails once)
    let pausedWorkspace = [];
    page.fetchHandler = (params) => { if (pausedWorkspace) pausedWorkspace.push(params.requestId); };
    await page.send('Fetch.enable', { patterns: [{ urlPattern: '*/api/workspace*', requestStage: 'Request' }] }, page.sid);
    await page.send('Page.navigate', { url: `${srv.url}/#data` }, page.sid);
    await sleep(700);
    const loadingState = await page.eval(`({catalog:document.getElementById('catalog-tbody').innerText, prompt:!!document.getElementById('prompt'), tabs:document.querySelectorAll('.tab').length})`);
    check('加载中显示占位且四 Tab/全局输入不被阻塞', loadingState.catalog.includes('加载本地数据目录') && loadingState.prompt && loadingState.tabs === 4, loadingState.catalog.slice(0, 40));
    const errBody = Buffer.from(JSON.stringify({ ok: false, error: { code: 'mock_error', message: '模拟数据加载失败' } }), 'utf8').toString('base64');
    for (const requestId of pausedWorkspace) {
      await page.send('Fetch.fulfillRequest', { requestId, responseCode: 500, responseHeaders: [{ name: 'content-type', value: 'application/json; charset=utf-8' }], body: errBody }, page.sid);
    }
    pausedWorkspace = null;
    await page.waitFor(`document.getElementById('catalog-tbody').innerText.includes('加载失败') && document.getElementById('catalog-tbody').innerText.includes('重试')`, 6000);
    const errText = await page.eval(`document.getElementById('catalog-tbody').innerText`);
    check('加载失败有明确错误态与重试入口，不冒充成功', errText.includes('模拟数据加载失败') && errText.includes('重试'), errText.replace(/\n/g, ' ').slice(0, 100));
    await page.send('Fetch.disable', {}, page.sid);
    page.fetchHandler = null;
    await page.eval(`document.querySelector('[data-retry-workspace]').click()`);
    await page.waitFor(`document.querySelectorAll('.catalog-row').length===73`, 12000);
    check('失败后点击重试可恢复，且保留主输入与其他 Tab', await page.eval(`!!document.getElementById('prompt') && document.querySelectorAll('.tab').length===4`), 'retry recovered');
  }

  // ---------- additional API refs / attachments / image fallback (v0.4.2-04) ----------
  {
    const refSessions = path.join(tmp, 'ref-sessions');
    fs.mkdirSync(refSessions, { recursive: true });
    const srvRef = await startWorkbenchServer({ root: ROOT, agentDir, sessionDir: refSessions, dataDir, researchDir, python, sdkPath, port: 0 });
    const apiRef = apiClient(srvRef.url, srvRef.token);
    const reqsBefore = mockRequests.length;
    const r = await apiRef.post('/api/messages', {
      text: '附件与网址测试', clientRequestId: 'req-refs-1',
      refs: [
        { kind: 'url', url: 'https://example.com/weekly-report' },
        { kind: 'attachment', name: 'port-notes.txt', mime: 'text/plain', text: '港口库存 100 万吨，测试文本附件。' },
      ],
    });
    const deadline = Date.now() + 12000;
    let stRef = null;
    while (Date.now() < deadline) {
      await sleep(180);
      stRef = (await apiRef.get('/api/state')).data;
      if (!stRef.running && (stRef.messages || []).some((m) => m.role === 'assistant')) break;
    }
    const lastPrompt = mockRequests[mockRequests.length - 1] || '';
    const refUserText = ((stRef?.messages || []).find((m) => m.role === 'user')?.content || []).filter((p) => p.type === 'text').map((p) => p.text).join('\n');
    check('粘贴网址与文本附件作为引用发送（不自动抓取网页，不伪造附件）', r.status === 202 && mockRequests.length === reqsBefore + 1 && lastPrompt.includes('用户粘贴网址（未自动抓取）') && lastPrompt.includes('https://example.com/weekly-report') && lastPrompt.includes('港口库存 100 万吨') && refUserText.includes('用户上传文本附件'), `status=${r.status}`);
    const rImg = await apiRef.post('/api/messages', { text: '图片模型不支持测试', clientRequestId: 'req-img-1', refs: [], images: [{ data: 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p9sAAAAASUVORK5CYII=', mimeType: 'image/png' }] });
    check('当前模型不支持图片时明确拒绝，不把演示/图片塞进请求', rImg.status === 400 && rImg.data?.error?.code === 'image_not_supported', rImg.data?.error?.message?.slice(0, 70));
    await srvRef.close();
  }

  report.finishedAt = new Date().toISOString();
  report.passed = results.every((r) => r.ok);
  report.summary = `${results.filter((r) => r.ok).length}/${results.length} checks passed`;
  report.environment = { python: path.basename(python), mockRequests: mockRequests.length, browser: browserEnabled ? path.basename(chromePath) : 'skipped' };
  if (args.report) fs.writeFileSync(String(args.report), JSON.stringify(report, null, 2), 'utf8');
  console.log(`\n${report.summary}`);
  if (page) await page.close();
  await srv.close(); mockServer.close();
  process.exit(report.passed ? 0 : 1);
} catch (e) {
  report.finishedAt = new Date().toISOString();
  report.passed = false;
  report.error = e?.stack || String(e);
  if (args.report) { try { fs.writeFileSync(String(args.report), JSON.stringify(report, null, 2), 'utf8'); } catch { /* ignore */ } }
  console.error(`\n[FAIL] 验收异常：${e?.stack || e}`);
  if (page) await page.close();
  try { if (srv) await srv.close(); } catch { /* ignore */ }
  mockServer.close();
  process.exit(1);
}
