#!/usr/bin/env node
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { PiRuntime, WorkbenchError } from './lib/pi-runtime.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(process.env.THESISFOLIO_ROOT || path.join(__dirname, '..'));

function parseArgs(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (!a.startsWith('--')) continue;
    const key = a.slice(2);
    const next = argv[i + 1];
    if (next !== undefined && !next.startsWith('--')) { out[key] = next; i++; }
    else out[key] = true;
  }
  return out;
}

function sendJson(res, status, obj) {
  const body = JSON.stringify(obj);
  res.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'cache-control': 'no-store',
    'content-length': Buffer.byteLength(body),
  });
  res.end(body);
}

function safeEqual(a, b) {
  const ba = Buffer.from(String(a || ''));
  const bb = Buffer.from(String(b || ''));
  if (ba.length !== bb.length) return false;
  return crypto.timingSafeEqual(ba, bb);
}

async function readJsonBody(req, limit = 200 * 1024) {
  return await new Promise((resolve, reject) => {
    let size = 0;
    const chunks = [];
    req.on('data', (c) => {
      size += c.length;
      if (size > limit) {
        reject(new WorkbenchError(413, 'body_too_large', '请求体过大'));
        req.destroy();
        return;
      }
      chunks.push(c);
    });
    req.on('end', () => {
      if (!chunks.length) return resolve({});
      try {
        const raw = Buffer.concat(chunks).toString('utf8');
        if (!raw.trim()) return resolve({});
        const obj = JSON.parse(raw);
        if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return reject(new WorkbenchError(400, 'bad_json', '请求体必须是 JSON 对象'));
        resolve(obj);
      } catch {
        reject(new WorkbenchError(400, 'bad_json', '请求体不是合法 JSON'));
      }
    });
    req.on('error', reject);
  });
}

export async function startWorkbenchServer(options = {}) {
  const token = options.token || crypto.randomBytes(24).toString('hex');
  const publicDir = path.resolve(options.publicDir || path.join(__dirname, 'public'));
  const runtimeOptions = { ...options, root: options.root || ROOT };
  const runtime = options.runtime || new PiRuntime(runtimeOptions);
  if (!options.runtime) await runtime.init();

  const host = '127.0.0.1';
  const mime = {
    '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml', '.png': 'image/png', '.json': 'application/json; charset=utf-8',
  };
  let boundPort = null;
  const allowedHosts = () => new Set([`127.0.0.1:${boundPort}`, `localhost:${boundPort}`]);
  const allowedOrigins = () => new Set([`http://127.0.0.1:${boundPort}`, `http://localhost:${boundPort}`]);

  const checkRequest = (req, url, { needToken = true } = {}) => {
    const hostHeader = String(req.headers.host || '');
    if (!allowedHosts().has(hostHeader)) throw new WorkbenchError(403, 'bad_host', '拒绝非本机 Host 请求');
    const origin = req.headers.origin;
    if (origin && !allowedOrigins().has(String(origin))) throw new WorkbenchError(403, 'bad_origin', '拒绝跨源请求');
    if (needToken) {
      const header = req.headers['x-thesisfolio-token'];
      const query = url.searchParams.get('token');
      const supplied = header || query || '';
      if (!safeEqual(supplied, token)) throw new WorkbenchError(401, 'bad_token', '缺少或无效的本地工作台令牌');
    }
  };

  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url || '/', `http://${host}:${boundPort || 0}`);
    const pathname = decodeURIComponent(url.pathname);
    try {
      // launch health check is local-only and tokenless
      if (req.method === 'GET' && pathname === '/health') {
        const hostHeader = String(req.headers.host || '');
        if (boundPort && !allowedHosts().has(hostHeader)) throw new WorkbenchError(403, 'bad_host', '拒绝非本机 Host 请求');
        return sendJson(res, 200, { ok: true, app: 'thesisfolio-workbench', version: '0.4.9' });
      }

      if (req.method === 'GET' && (pathname === '/' || pathname === '/index.html')) {
        checkRequest(req, url, { needToken: false });
        const html = fs.readFileSync(path.join(publicDir, 'index.html'), 'utf8').replaceAll('__THESISFOLIO_TOKEN__', token);
        res.writeHead(200, {
          'content-type': 'text/html; charset=utf-8',
          'cache-control': 'no-store',
          'content-security-policy': "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
          'x-content-type-options': 'nosniff',
          'referrer-policy': 'no-referrer',
        });
        return res.end(html);
      }

      if (req.method === 'GET' && pathname.startsWith('/assets/')) {
        checkRequest(req, url, { needToken: false });
        const rel = pathname.slice('/assets/'.length);
        const target = path.resolve(publicDir, 'assets', rel);
        const assetsRoot = path.resolve(publicDir, 'assets');
        if (!target.startsWith(assetsRoot + path.sep)) throw new WorkbenchError(403, 'bad_path', '非法资源路径');
        if (!fs.existsSync(target) || !fs.statSync(target).isFile()) throw new WorkbenchError(404, 'not_found', '资源不存在');
        res.writeHead(200, { 'content-type': mime[path.extname(target)] || 'application/octet-stream', 'cache-control': 'public, max-age=300', 'x-content-type-options': 'nosniff' });
        return fs.createReadStream(target).pipe(res);
      }

      if (req.method === 'GET' && (pathname === '/app.js' || pathname === '/style.css')) {
        checkRequest(req, url, { needToken: false });
        const file = path.join(publicDir, pathname.slice(1));
        res.writeHead(200, { 'content-type': mime[path.extname(file)] || 'text/plain; charset=utf-8', 'cache-control': 'no-store', 'x-content-type-options': 'nosniff' });
        return fs.createReadStream(file).pipe(res);
      }

      if (!pathname.startsWith('/api/')) throw new WorkbenchError(404, 'not_found', '页面不存在');

      // All API requests are same-origin, local-host-only, and token-protected.
      checkRequest(req, url, { needToken: true });

      if (req.method === 'GET' && pathname === '/api/state') {
        return sendJson(res, 200, runtime.state());
      }
      if (req.method === 'GET' && pathname === '/api/sessions') {
        return sendJson(res, 200, { sessions: await runtime.listSessions(), current: runtime.active?.key || null });
      }
      if (req.method === 'GET' && pathname === '/api/materials') {
        return sendJson(res, 200, await runtime.materials(60));
      }
      if (req.method === 'GET' && pathname === '/api/workspace') {
        const fresh = url.searchParams.get('fresh') === '1';
        return sendJson(res, 200, await runtime.workspace(120, { fresh }));
      }
      if (req.method === 'GET' && pathname === '/api/kline') {
        const symbol = url.searchParams.get('symbol') || '';
        const interval = url.searchParams.get('interval') || 'd';
        const limit = Number(url.searchParams.get('limit') || 400);
        return sendJson(res, 200, await runtime.kline(symbol, interval, limit));
      }

      if (req.method === 'GET' && pathname === '/api/compare') {
        return sendJson(res, 200, await runtime.compare(
          url.searchParams.get('primary') || '',
          url.searchParams.get('secondary') || '',
          url.searchParams.get('interval') || 'd',
          Number(url.searchParams.get('limit') || 400),
          url.searchParams.get('mode') || 'normalized',
          url.searchParams.get('base_date') || ''));
      }

      if (req.method === 'GET' && pathname === '/api/instruments') {
        return sendJson(res, 200, await runtime.instruments(url.searchParams.get('q') || ''));
      }

      if (req.method === 'GET' && pathname === '/api/dataset-sample') {
        return sendJson(res, 200, await runtime.datasetSample(url.searchParams.get('id') || ''));
      }

      if (req.method === 'GET' && pathname === '/api/events') {
        const afterParam = url.searchParams.get('after') || req.headers['last-event-id'] || '0';
        res.writeHead(200, {
          'content-type': 'text/event-stream; charset=utf-8',
          'cache-control': 'no-store',
          'connection': 'keep-alive',
          'x-accel-buffering': 'no',
        });
        res.write(': connected\n\n');
        const replay = runtime.eventsAfter(Number(afterParam) || 0);
        for (const ev of replay) {
          res.write(`id: ${ev.seq}\nevent: workbench\ndata: ${JSON.stringify(ev)}\n\n`);
        }
        const unsub = runtime.onEvent((ev) => {
          try {
            res.write(`id: ${ev.seq}\nevent: workbench\ndata: ${JSON.stringify(ev)}\n\n`);
          } catch { /* client gone */ }
        });
        const hb = setInterval(() => { try { res.write(': ping\n\n'); } catch { /* ignore */ } }, 15000);
        const close = () => { clearInterval(hb); unsub(); };
        req.on('close', close);
        res.on('close', close);
        return;
      }

      if (req.method !== 'POST') throw new WorkbenchError(405, 'method_not_allowed', '不支持的请求方法');
      const ct = String(req.headers['content-type'] || '');
      if (!ct.toLowerCase().includes('application/json')) throw new WorkbenchError(415, 'bad_content_type', 'POST 必须使用 application/json');
      const body = await readJsonBody(req, pathname === '/api/source' ? 12 * 1024 * 1024 : undefined);

      if (pathname === '/api/messages') {
        const out = await runtime.submit({ text: body.text, clientRequestId: body.clientRequestId, refs: body.refs, images: body.images });
        return sendJson(res, 202, { ok: true, ...out });
      }
      if (pathname === '/api/watchlist') {
        return sendJson(res, 200, await runtime.watchlist(body.action, body.symbol, body.direction));
      }
      if (pathname === '/api/news-refresh') {
        return sendJson(res, 200, await runtime.newsRefresh(body.source));
      }
      if (pathname === '/api/news-follow') {
        return sendJson(res, 200, await runtime.newsFollow(body.action, body.target));
      }
      if (pathname === '/api/news-unmerge') {
        return sendJson(res, 200, await runtime.newsUnmerge(body.id));
      }
      if (pathname === '/api/research') {
        return sendJson(res, 200, await runtime.researchOp(body));
      }
      if (pathname === '/api/tracking') {
        return sendJson(res, 200, await runtime.trackingOp(body));
      }
      if (pathname === '/api/source') {
        return sendJson(res, 200, await runtime.sourceOp(body));
      }
      if (pathname === '/api/abort') {
        const out = await runtime.abort();
        return sendJson(res, 200, { ok: true, ...out });
      }
      if (pathname === '/api/dialog') {
        const out = runtime.resolveDialog(body.id, { approved: body.approved, value: body.value });
        return sendJson(res, 200, out);
      }
      if (pathname === '/api/sessions/new') {
        await runtime.newSession();
        return sendJson(res, 200, { ok: true, state: runtime.state() });
      }
      if (pathname === '/api/sessions/open') {
        await runtime.openSession(String(body.key || ''));
        return sendJson(res, 200, { ok: true, state: runtime.state() });
      }
      throw new WorkbenchError(404, 'not_found', '接口不存在');
    } catch (e) {
      if (res.headersSent) { try { res.end(); } catch { /* ignore */ } return; }
      if (e instanceof WorkbenchError) {
        return sendJson(res, e.status, { ok: false, error: { code: e.code, message: e.message } });
      }
      return sendJson(res, 500, { ok: false, error: { code: 'internal_error', message: String(e?.message || e) } });
    }
  });

  const listen = (port) => new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port, host, () => resolve(server.address().port));
  });
  boundPort = await listen(Number(options.port ?? process.env.THESISFOLIO_WORKBENCH_PORT ?? 0));

  if (options.portFile) {
    try {
      fs.mkdirSync(path.dirname(options.portFile), { recursive: true });
      fs.writeFileSync(options.portFile, JSON.stringify({ pid: process.pid, host, port: boundPort, startedAt: new Date().toISOString() }), 'utf8');
    } catch { /* ignore */ }
  }

  return {
    server,
    runtime,
    token,
    host,
    port: boundPort,
    url: `http://${host}:${boundPort}`,
    async close() {
      try { runtime.dispose(); } catch { /* ignore */ }
      try { server.closeAllConnections?.(); } catch { /* ignore */ }
      await new Promise((resolve) => server.close(() => resolve()));
      if (options.portFile) { try { fs.unlinkSync(options.portFile); } catch { /* ignore */ } }
    },
  };
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (isMain) {
  const args = parseArgs(process.argv.slice(2));
  const opts = {
    root: args.root || process.env.THESISFOLIO_ROOT || ROOT,
    agentDir: args['agent-dir'] || process.env.PI_CODING_AGENT_DIR,
    sessionDir: args['session-dir'] || process.env.PI_CODING_AGENT_SESSION_DIR,
    dataDir: args['data-dir'] || process.env.THESISFOLIO_DATA_DIR,
    researchDir: args['research-dir'] || process.env.THESISFOLIO_RESEARCH_DIR,
    python: args.python || process.env.THESISFOLIO_PYTHON,
    sdkPath: args['pi-sdk'] || process.env.THESISFOLIO_PI_SDK,
    port: args.port !== undefined ? Number(args.port) : (process.env.THESISFOLIO_WORKBENCH_PORT ? Number(process.env.THESISFOLIO_WORKBENCH_PORT) : 30161),
    portFile: args['port-file'] || process.env.THESISFOLIO_WORKBENCH_PORT_FILE || undefined,
    mcp: args['no-mcp'] ? false : undefined,
    requireToolConfirm: args['no-tool-confirm'] ? false : true,
    legacyUrl: args['legacy-url'] || process.env.THESISFOLIO_LEGACY_URL || undefined,
    extraExtensionPaths: args['extra-extension'] ? [path.resolve(args['extra-extension'])] : [],
  };
  const wb = await startWorkbenchServer(opts);
  console.log(`[thesisfolio workbench 0.4.9] ${wb.url}`);
  const stop = async () => { try { await wb.close(); } catch { /* ignore */ } process.exit(0); };
  process.on('SIGINT', stop);
  process.on('SIGTERM', stop);
}
