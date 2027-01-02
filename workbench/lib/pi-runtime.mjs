import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFile, spawn } from 'node:child_process';
import { promisify } from 'node:util';
import { pathToFileURL } from 'node:url';
import { sha1, truncate, parseJsonl, readSessionHeader, pidAlive, sumChildren, ensureDir } from './util.mjs';
import { serializeMessage, parseReadOnlySession } from './session-snapshot.mjs';

const execFileAsync = promisify(execFile);

export const PANEL_COMMANDS = new Set(['today', 'watchlist', 'research', 'notes', 'news', 'review', 'data']);
export const DANGEROUS_TOOLS = new Set(['bash', 'powershell', 'write', 'edit']);
const MAX_PROMPT_CHARS = 30000;
const MAX_REF_CHARS = 10000;

export class WorkbenchError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export async function resolvePiSdk({ root, sdkPath }) {
  const candidates = [];
  if (sdkPath) candidates.push(sdkPath);
  if (process.env.THESISFOLIO_PI_SDK) candidates.push(process.env.THESISFOLIO_PI_SDK);
  if (process.env.PI_SDK_PATH) candidates.push(process.env.PI_SDK_PATH);
  if (root) candidates.push(path.join(root, 'runtime', 'pi-web', 'node_modules', '@earendil-works', 'pi-coding-agent', 'dist', 'index.js'));
  candidates.push(path.join(process.cwd(), 'node_modules', '@earendil-works', 'pi-coding-agent', 'dist', 'index.js'));
  try {
    const home = os.homedir();
    const local = process.env.LOCALAPPDATA || '';
    const bases = [path.join(home, 'Documents'), path.join(home, 'Downloads'), home, ...(local ? [path.join(local, 'Programs'), local] : [])];
    for (const base of bases) {
      let names = [];
      try { names = fs.readdirSync(base, { withFileTypes: true }).filter((d) => d.isDirectory() && d.name.toLowerCase().startsWith('pi-web')).map((d) => d.name); } catch { /* ignore */ }
      for (const name of names) {
        const d = path.join(base, name);
        candidates.push(path.join(d, 'Pi Web', 'payload', 'app', 'node_modules', '@earendil-works', 'pi-coding-agent', 'dist', 'index.js'));
        candidates.push(path.join(d, 'payload', 'app', 'node_modules', '@earendil-works', 'pi-coding-agent', 'dist', 'index.js'));
      }
    }
  } catch { /* ignore */ }
  for (const c of candidates) {
    if (!c) continue;
    const resolved = path.resolve(c);
    if (fs.existsSync(resolved)) {
      return await import(pathToFileURL(resolved).href);
    }
  }
  throw new Error('找不到 Pi SDK（@earendil-works/pi-coding-agent）。安装包应使用 runtime/pi-web/node_modules；开发环境可设置 THESISFOLIO_PI_SDK 指向 dist/index.js。');
}

function pythonFallback(root) {
  const env = process.env.THESISFOLIO_PYTHON || process.env.QS_PYTHON;
  if (env) return env;
  const win = path.join(root, 'python', 'python.exe');
  if (process.platform === 'win32' && fs.existsSync(win)) return win;
  const nix = path.join(root, 'python', 'bin', 'python3');
  if (fs.existsSync(nix)) return nix;
  return process.platform === 'win32' ? 'python' : 'python3';
}

function sseToolArgs(args) {
  try { return truncate(JSON.stringify(args ?? {}), 600); }
  catch { return '{}'; }
}

export class PiRuntime {
  constructor(options = {}) {
    this.root = path.resolve(options.root || process.cwd());
    this.cwd = path.resolve(options.cwd || this.root);
    this.agentDir = path.resolve(options.agentDir || process.env.PI_CODING_AGENT_DIR || path.join(this.root, 'pi-agent'));
    this.sessionDir = options.sessionDir ? path.resolve(options.sessionDir) : (process.env.PI_CODING_AGENT_SESSION_DIR || undefined);
    this.dataDir = path.resolve(options.dataDir || process.env.THESISFOLIO_DATA_DIR || path.join(this.root, 'data'));
    this.researchDir = path.resolve(options.researchDir || process.env.THESISFOLIO_RESEARCH_DIR || path.join(this.root, 'research'));
    this.python = options.python || pythonFallback(this.root);
    this.sdkPath = options.sdkPath || null;
    this.extraExtensionPaths = options.extraExtensionPaths || [];
    this.legacyUrl = options.legacyUrl || process.env.THESISFOLIO_LEGACY_URL || 'http://127.0.0.1:30141';
    this.requireToolConfirm = options.requireToolConfirm !== false;
    this.useMcp = options.mcp;
    this.listeners = new Set();
    this.events = [];
    this.seq = 0;
    this.pendingDialogs = new Map();
    this.requests = new Map();
    this.extensionErrors = [];
    this.runtimeNotices = [];
    this.packageNotices = [];
    this.active = null;
    this.sessionInfos = new Map();
    this.sdk = null;
    this.resourceLoader = null;
    this.mcpConfig = null;
    this._workspaceCache = { ts: 0, data: null };
    this._klineCache = new Map();
  }

  onEvent(listener) {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  emit(type, payload = {}) {
    const ev = { seq: ++this.seq, ts: new Date().toISOString(), type, ...payload };
    this.events.push(ev);
    if (this.events.length > 3000) this.events.splice(0, this.events.length - 3000);
    for (const listener of [...this.listeners]) {
      try { listener(ev); } catch { /* listener 失败不影响宿主 */ }
    }
    return ev;
  }

  eventsAfter(after = 0) {
    const n = Number(after) || 0;
    return this.events.filter((e) => e.seq > n);
  }

  _setEnv() {
    process.env.PI_CODING_AGENT_DIR = this.agentDir;
    process.env.THESISFOLIO_ROOT = this.root;
    process.env.THESISFOLIO_PYTHON = this.python;
    process.env.THESISFOLIO_DATA_DIR = this.dataDir;
    process.env.THESISFOLIO_RESEARCH_DIR = this.researchDir;
    if (this.sessionDir) process.env.PI_CODING_AGENT_SESSION_DIR = this.sessionDir;
    process.env.PYTHONUTF8 = '1';
    process.env.PYTHONIOENCODING = 'utf-8';
  }

  async init() {
    this._setEnv();
    this.sdk = await resolvePiSdk({ root: this.root, sdkPath: this.sdkPath });
    const factories = [];
    if (this.requireToolConfirm) {
      factories.push((pi) => {
        pi.on('tool_call', async (event, ctx) => {
          if (!event?.toolName || !DANGEROUS_TOOLS.has(event.toolName)) return undefined;
          const ok = await ctx.ui.confirm(
            '确认工具调用',
            `研究助手请求使用 ${event.toolName}：${sseToolArgs(event.input ?? event.args)}`,
          );
          if (!ok) return { block: true, reason: '用户拒绝了本次工具调用' };
          return undefined;
        });
      });
    }

    const mcpPath = path.join(this.agentDir, 'mcp.json');
    let mcpEnabled = false;
    if (this.useMcp !== false && fs.existsSync(mcpPath)) {
      try {
        const cfg = JSON.parse(fs.readFileSync(mcpPath, 'utf8'));
        const serverMap = cfg?.mcpServers && typeof cfg.mcpServers === 'object' ? cfg.mcpServers : {};
        const servers = Object.keys(serverMap);
        const unavailable = [];
        for (const name of servers) {
          const command = serverMap[name]?.command;
          if (command && !this._commandExists(String(command))) {
            unavailable.push(`${name}（找不到命令：${command}）`);
          }
        }
        this.mcpConfig = { configured: true, path: 'mcp.json', servers, unavailable };
        if (unavailable.length) {
          this.mcpConfig.note = `部分 MCP 服务器当前不可用：${unavailable.join('、')}；其余本地工具与研究查询不受影响`;
          this.mcpConfig.warning = this.mcpConfig.note;
        }
        if (servers.length && typeof this.sdk.createMcpExtension === 'function') {
          factories.push(this.sdk.createMcpExtension());
          mcpEnabled = true;
        } else {
          this.mcpConfig = { ...this.mcpConfig, error: 'Pi SDK 未提供 MCP 扩展或配置为空' };
        }
      } catch (e) {
        this.mcpConfig = { configured: true, error: `mcp.json 无法解析：${e.message}`, servers: [] };
      }
    } else if (this.useMcp === false) {
      this.mcpConfig = { configured: fs.existsSync(mcpPath), enabled: false, note: 'MCP 已通过配置/参数禁用' };
    } else {
      this.mcpConfig = { configured: false, enabled: false, servers: [], note: '未配置 mcp.json；不影响本地工具与研究查询' };
    }
    if (this.mcpConfig && mcpEnabled) this.mcpConfig.enabled = true;
    this.packageNotices = this._missingPackageNotices();

    this.resourceLoader = new this.sdk.DefaultResourceLoader({
      cwd: this.cwd,
      agentDir: this.agentDir,
      extensionFactories: factories,
      additionalExtensionPaths: this.extraExtensionPaths,
    });
    try {
      await this.resourceLoader.reload();
    } catch (e) {
      this.runtimeNotices.push(`资源加载部分失败：${e.message}`);
    }

    this.uiContext = this._makeUiContext();
    const sessions = await this.listSessions();
    if (sessions.length) {
      const latest = sessions[0];
      await this.openSession(latest.key);
    } else {
      await this.newSession();
    }
    return this;
  }

  _makeUiContext() {
    const noop = () => {};
    return {
      select: (title, options, opts) => this._requestDialog({ kind: 'select', title, options: [...(options || [])], opts }),
      confirm: (title, message, opts) => this._requestDialog({ kind: 'confirm', title, message: String(message ?? ''), opts }),
      input: (title, placeholder, opts) => this._requestDialog({ kind: 'input', title, placeholder: placeholder || '', opts }),
      editor: (title, prefill) => this._requestDialog({ kind: 'editor', title, value: prefill || '', opts: {} }),
      notify: (message, type = 'info') => this.emit('notice', { level: type, message: String(message ?? ''), at: new Date().toISOString() }),
      onTerminalInput: () => () => {},
      setStatus: noop, setWorkingMessage: noop, setWorkingVisible: noop, setWorkingIndicator: noop,
      setHiddenThinkingLabel: noop, setWidget: noop, setFooter: noop, setHeader: noop, setTitle: noop,
      custom: async () => undefined,
      pasteToEditor: noop, setEditorText: noop, getEditorText: () => '',
    };
  }

  _requestDialog({ kind, title, message = '', options = [], placeholder = '', value = '', opts = {} }) {
    const id = `dlg-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
    return new Promise((resolve) => {
      let timer = null;
      const finish = (result, { silent = false } = {}) => {
        const entry = this.pendingDialogs.get(id);
        if (!entry) return;
        this.pendingDialogs.delete(id);
        if (timer) clearTimeout(timer);
        if (opts?.signal) opts.signal.removeEventListener?.('abort', onAbort);
        if (!silent) {
          this.emit('dialog_resolved', { dialogId: id, result: result === undefined ? null : result });
        }
        resolve(result);
      };
      const onAbort = () => finish(kind === 'confirm' ? false : undefined);
      if (opts?.signal) {
        if (opts.signal.aborted) return resolve(kind === 'confirm' ? false : undefined);
        opts.signal.addEventListener('abort', onAbort, { once: true });
      }
      if (opts?.timeout && Number(opts.timeout) > 0) {
        timer = setTimeout(() => finish(kind === 'confirm' ? false : undefined), Number(opts.timeout));
      }
      this.pendingDialogs.set(id, { id, kind, title, message, options, placeholder, value, finish, createdAt: new Date().toISOString() });
      this.emit('dialog', {
        dialog: { id, kind, title, message, options, placeholder, value, createdAt: new Date().toISOString() },
      });
    });
  }

  resolveDialog(id, payload = {}) {
    const entry = this.pendingDialogs.get(String(id || ''));
    if (!entry) throw new WorkbenchError(404, 'dialog_not_found', '该确认框已失效或已处理');
    if (entry.kind === 'confirm') {
      const result = payload.approved === true || payload.approved === 'true';
      entry.finish(result);
      return { ok: true };
    }
    if (entry.kind === 'select' || entry.kind === 'input' || entry.kind === 'editor') {
      const result = payload.value === undefined || payload.value === null ? undefined : String(payload.value);
      entry.finish(result);
      return { ok: true };
    }
    const result = payload.value === undefined || payload.value === null ? undefined : String(payload.value);
    entry.finish(result);
    return { ok: true };
  }

  _lockInfo(sessionPath) {
    const dir = path.join(this.dataDir, 'workbench', 'locks');
    const file = path.join(dir, `${sha1(path.resolve(sessionPath))}.lock`);
    return { dir, file };
  }

  _lockOwner(sessionPath) {
    const { file } = this._lockInfo(sessionPath);
    if (!fs.existsSync(file)) return null;
    try {
      const owner = JSON.parse(fs.readFileSync(file, 'utf8'));
      if (owner?.pid && pidAlive(Number(owner.pid))) return owner;
      return null;
    } catch {
      return null;
    }
  }

  isLocked(sessionPath) {
    return !!this._lockOwner(sessionPath);
  }

  _acquireLock(sessionPath) {
    const { dir, file } = this._lockInfo(sessionPath);
    ensureDir(dir);
    const payload = JSON.stringify({ pid: process.pid, startedAt: new Date().toISOString(), session: path.basename(sessionPath) });
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        const fd = fs.openSync(file, 'wx');
        fs.writeFileSync(fd, payload, 'utf8');
        fs.closeSync(fd);
        return { ok: true, file, release: () => this._releaseLockFile(file) };
      } catch (e) {
        if (e?.code !== 'EEXIST') return { ok: false, error: e.message };
        const owner = this._lockOwner(sessionPath);
        if (owner) return { ok: false, owner };
        try { fs.unlinkSync(file); } catch { /* ignore */ }
      }
    }
    return { ok: false, owner: this._lockOwner(sessionPath) };
  }

  _releaseLockFile(file) {
    try {
      if (!file || !fs.existsSync(file)) return;
      const owner = JSON.parse(fs.readFileSync(file, 'utf8'));
      if (owner?.pid === process.pid) fs.unlinkSync(file);
    } catch { /* ignore */ }
  }

  _releaseActive() {
    if (!this.active) return;
    const prev = this.active;
    this.active = null;
    try {
      for (const d of [...this.pendingDialogs.values()]) d.finish(d.kind === 'confirm' ? false : undefined, { silent: true });
      this.pendingDialogs.clear();
    } catch { /* ignore */ }
    try { prev.unsubscribe?.(); } catch { /* ignore */ }
    try { prev.session?.dispose(); } catch { /* ignore */ }
    try { prev.lock?.release?.(); } catch { /* ignore */ }
  }

  async listSessions() {
    let infos = [];
    try {
      infos = await this.sdk.SessionManager.list(this.cwd, this.sessionDir);
    } catch (e) {
      this.runtimeNotices.push(`会话列表读取失败：${e.message}`);
      infos = [];
    }
    this.sessionInfos = new Map();
    const out = [];
    for (const info of infos) {
      const key = sha1(path.resolve(info.path)).slice(0, 16);
      this.sessionInfos.set(key, info.path);
      const owner = this._lockOwner(info.path);
      out.push({
        key,
        id: info.id,
        name: info.name || '',
        firstMessage: truncate((() => {
          let fm = String(info.firstMessage || '').trim();
          if (fm.includes('[用户问题]')) fm = fm.split('[用户问题]').pop().trim();
          return fm;
        })(), 90),
        messageCount: info.messageCount || 0,
        cwd: info.cwd || '',
        created: info.created instanceof Date ? info.created.toISOString() : info.created,
        modified: info.modified instanceof Date ? info.modified.toISOString() : info.modified,
        locked: !!owner,
        current: this.active?.key === key,
        readOnly: !!owner || (this.active?.key === key ? !!this.active.readOnly : false),
      });
    }
    out.sort((a, b) => String(b.modified || '').localeCompare(String(a.modified || '')));
    return out;
  }

  _commandExists(command) {
    if (!command) return false;
    if (path.isAbsolute(command) || command.includes('/') || command.includes('\\')) return fs.existsSync(command);
    const pathDirs = String(process.env.PATH || '').split(path.delimiter).filter(Boolean);
    const exts = process.platform === 'win32'
      ? String(process.env.PATHEXT || '.COM;.EXE;.BAT;.CMD').split(';').filter(Boolean)
      : [''];
    for (const dir of pathDirs) {
      for (const ext of exts) {
        const candidate = path.join(dir, command + ext);
        try { if (fs.existsSync(candidate) && fs.statSync(candidate).isFile()) return true; } catch { /* ignore */ }
      }
      if (process.platform !== 'win32') {
        try { if (fs.existsSync(path.join(dir, command))) return true; } catch { /* ignore */ }
      }
    }
    return false;
  }

  _missingPackageNotices() {
    const notices = [];
    try {
      const settingsFile = path.join(this.agentDir, 'settings.json');
      if (!fs.existsSync(settingsFile)) return notices;
      const settings = JSON.parse(fs.readFileSync(settingsFile, 'utf8'));
      for (const pkg of Array.isArray(settings.packages) ? settings.packages : []) {
        let spec = pkg;
        if (spec && typeof spec === 'object') spec = spec.source || spec.path || spec.name || '';
        spec = String(spec || '').trim();
        if (!spec) continue;
        if (spec.startsWith('.') || path.isAbsolute(spec)) {
          const resolved = path.isAbsolute(spec) ? spec : path.resolve(this.agentDir, spec);
          if (!fs.existsSync(resolved)) {
            notices.push(`可选包缺失：${spec}（${resolved}）；其余扩展、工具与研究查询继续可用`);
          }
        }
      }
    } catch (e) {
      notices.push(`settings.json 读取提示：${e.message}`);
    }
    return notices;
  }

  _needsCompatCopy(sessionPath, version) {
    if (version < 3) return true;
    try {
      const entries = parseJsonl(sessionPath);
      return !entries.some((e) => e && e.type === 'thinking_level_change');
    } catch {
      return false;
    }
  }

  _modelInfo(session) {
    const m = session?.model;
    if (!m || !m.id || m.id === 'unknown' || m.provider === 'unknown') return null;
    return {
      provider: m.provider, id: m.id, name: m.name || m.id,
      supportsImages: Array.isArray(m.input) && m.input.includes('image'),
    };
  }

  _capabilities(session = null) {
    const tools = new Map();
    const commands = new Map();
    const errors = [];
    const warnings = [];
    let extResult = null;
    try { extResult = this.resourceLoader?.getExtensions?.() || null; } catch { /* ignore */ }
    for (const ext of extResult?.extensions || []) {
      for (const [name, reg] of ext.tools || []) {
        tools.set(name, {
          name,
          description: reg?.definition?.description || reg?.description || '',
          source: path.basename(ext.path || ''),
        });
      }
      for (const [name, reg] of ext.commands || []) {
        commands.set(name, {
          name,
          description: reg?.description || '',
          source: path.basename(ext.path || ''),
          panelDependent: PANEL_COMMANDS.has(name),
          available: !PANEL_COMMANDS.has(name),
          note: PANEL_COMMANDS.has(name) ? '依赖旧 pi-web 面板，新工作台 v0.4.2+ 再接入' : '',
        });
      }
    }
    if (extResult?.errors) errors.push(...extResult.errors.map((e) => `${path.basename(e.path || '')}: ${e.error}`));
    if (extResult?.warnings) warnings.push(...extResult.warnings.map((e) => `${path.basename(e.path || '')}: ${e.warning}`));
    try {
      const skillsResult = this.resourceLoader?.getSkills?.();
      for (const s of skillsResult?.skills || []) {
        tools.set(`skill:${s.name}`, { name: `skill:${s.name}`, description: s.description || '', source: 'skill', kind: 'skill' });
      }
    } catch { /* ignore */ }
    let activeNames = [];
    let model = null;
    let modelFallback = '';
    if (session) {
      try {
        for (const info of session.getAllTools?.() || []) {
          const name = info.name;
          if (!name) continue;
          tools.set(name, { ...(tools.get(name) || {}), name, description: info.description || tools.get(name)?.description || '', source: tools.get(name)?.source || 'builtin' });
        }
        activeNames = session.getActiveToolNames?.() || [];
        model = this._modelInfo(session);
      } catch { /* ignore */ }
    } else {
      activeNames = [...tools.keys()].filter((k) => !k.startsWith('skill:'));
    }
    const skillList = [...tools.entries()].filter(([k]) => k.startsWith('skill:')).map(([, v]) => ({
      name: v.name.replace(/^skill:/, ''), description: v.description,
    }));
    const toolList = [...tools.values()].filter((t) => t.kind !== 'skill').map((t) => ({
      ...t, active: activeNames.includes(t.name),
    }));
    const commandList = [...commands.values()].sort((a, b) => a.name.localeCompare(b.name));
    const panelCommands = commandList.filter((c) => c.panelDependent);
    const reusableCommands = commandList.filter((c) => !c.panelDependent);
    const mcp = { ...(this.mcpConfig || { configured: false, servers: [] }) };
    if (this.extensionErrors.length) mcp.errors = [...this.extensionErrors];
    if (mcp.error || (mcp.unavailable && mcp.unavailable.length)) errors.push(`MCP：${mcp.error || mcp.note}`);
    return {
      piVersion: this.sdk?.VERSION || '',
      model,
      modelFallback: modelFallback || this._lastModelFallback || (session && !model ? '未配置可用模型；请先在 pi-agent 中配置模型与凭据。' : ''),
      modelAvailable: !!model,
      tools: toolList.sort((a, b) => a.name.localeCompare(b.name)),
      skills: skillList,
      commands: commandList,
      panelCommands,
      reusableCommands,
      mcp,
      errors: [...new Set([...errors, ...this.runtimeNotices, ...this.extensionErrors, ...this.packageNotices])],
      warnings,
    };
  }

  _sessionMeta(session) {
    try {
      const entries = session.sessionManager.getEntries();
      const { branchPoints } = sumChildren(entries);
      return {
        branchPoints,
        entries: entries.length,
        name: session.sessionManager.getSessionName?.() || '',
      };
    } catch {
      return { branchPoints: 0, entries: 0, name: '' };
    }
  }

  async _bindNewAgent({ path: sessionPath, key, note = '', lock }) {
    const sm = this.sdk.SessionManager.open(sessionPath, this.sessionDir);
    const { session, modelFallbackMessage } = await this.sdk.createAgentSession({
      cwd: this.cwd,
      agentDir: this.agentDir,
      resourceLoader: this.resourceLoader,
      sessionManager: sm,
    });
    this._lastModelFallback = modelFallbackMessage || '';
    await session.bindExtensions({
      mode: 'rpc',
      uiContext: this.uiContext,
      abortHandler: () => { try { session.abort(); } catch { /* ignore */ } },
      onError: (err) => {
        const msg = err?.error || err?.message || String(err);
        this.extensionErrors.push(String(msg).slice(0, 300));
        this.emit('extension_error', { message: String(msg).slice(0, 300) });
      },
    });
    const app = {
      path: sessionPath,
      key,
      session,
      readOnly: false,
      readOnlyReason: '',
      compatibilityNote: note,
      lock,
      unsubscribe: session.subscribe((ev) => this._onSessionEvent(ev)),
      meta: this._sessionMeta(session),
    };
    this.active = app;
    this.emit('state_changed', { reason: 'session_opened', sessionKey: key });
    return app;
  }

  async _openReadOnly({ path: sessionPath, key, reason, snapshot = null, lock = null }) {
    const snap = snapshot || parseReadOnlySession(sessionPath, reason);
    const app = {
      path: sessionPath,
      key,
      session: null,
      readOnly: true,
      readOnlyReason: reason || snap.readOnlyReason || '只读模式',
      compatibilityNote: snap.incompatible ? `旧/不兼容会话：${snap.readOnlyReason}` : '',
      lock: null,
      snapshot: snap,
      unsubscribe: null,
      meta: { branchPoints: snap.branchPoints, entries: snap.entries, name: snap.name },
    };
    this.active = app;
    this.emit('state_changed', { reason: 'session_readonly', sessionKey: key });
    return app;
  }

  async newSession() {
    if (!this.sdk) throw new WorkbenchError(500, 'not_initialized', '宿主尚未初始化');
    this._releaseActive();
    const sm = this.sdk.SessionManager.create(this.cwd, this.sessionDir);
    const sessionPath = sm.getSessionFile();
    if (!sessionPath) throw new WorkbenchError(500, 'session_file_missing', '无法创建本地会话文件');
    // Pi 默认在首条用户消息后才创建会话文件；为了让空研究问题也能在会话列表/草稿切换中出现，
    // 这里先写入合法 session 头（仅新会话；不会触碰任何旧会话）。
    if (!fs.existsSync(sessionPath)) {
      try {
        ensureDir(path.dirname(sessionPath));
        const header = sm.getHeader() || { type: 'session', version: 3, id: sm.getSessionId(), timestamp: new Date().toISOString(), cwd: this.cwd };
        fs.writeFileSync(sessionPath, JSON.stringify(header) + '\n', { encoding: 'utf8', flag: 'wx' });
      } catch (e) {
        if (e?.code !== 'EEXIST') throw new WorkbenchError(500, 'session_create_failed', `无法创建本地会话文件：${e.message}`);
      }
    }
    const key = sha1(path.resolve(sessionPath)).slice(0, 16);
    const lock = this._acquireLock(sessionPath);
    if (!lock.ok) {
      const snap = parseReadOnlySession(sessionPath, '会话被占用');
      return this._openReadOnly({ path: sessionPath, key, reason: '无法获取会话写锁', snapshot: snap });
    }
    return this._bindNewAgent({ path: sessionPath, key, lock });
  }

  async openSession(key) {
    if (!this.sdk) throw new WorkbenchError(500, 'not_initialized', '宿主尚未初始化');
    if (!this.sessionInfos.size) await this.listSessions();
    const sessionPath = this.sessionInfos.get(String(key));
    if (!sessionPath) throw new WorkbenchError(404, 'session_not_found', '会话不存在或不在当前会话目录');
    if (this.active?.key === String(key) && !this.active.readOnly) return this.active;
    this._releaseActive();

    let header = null;
    let version = 1;
    try {
      header = readSessionHeader(sessionPath);
      version = header.version ?? 1;
    } catch (e) {
      return this._openReadOnly({ path: sessionPath, key: String(key), reason: `文件损坏或格式不兼容：${e.message}` });
    }
    if (version > 3) {
      return this._openReadOnly({ path: sessionPath, key: String(key), reason: `会话版本 v${version} 高于当前支撑版本 v3` });
    }

    const lock = this._acquireLock(sessionPath);
    if (!lock.ok) {
      const who = lock.owner ? `（PID ${lock.owner.pid}）` : '';
      return this._openReadOnly({
        path: sessionPath, key: String(key),
        reason: `同一会话已在另一个窗口/进程打开${who}；当前只读展示，不写入、不改动原文件`,
      });
    }

    let openPath = sessionPath;
    let openKey = String(key);
    let note = '';
    let activeLock = lock;
    if (this._needsCompatCopy(sessionPath, version)) {
      try {
        const copyDir = path.join(this.dataDir, 'workbench', 'compat-copies');
        ensureDir(copyDir);
        const base = path.basename(sessionPath, '.jsonl');
        openPath = path.join(copyDir, `${base}_v${version}_copy_${Date.now()}.jsonl`);
        fs.copyFileSync(sessionPath, openPath);
        openKey = sha1(path.resolve(openPath)).slice(0, 16);
        this.sessionInfos.set(openKey, openPath);
        note = version < 3
          ? `旧版 v${version} 会话已在副本打开；原文件未修改`
          : '旧会话缺少思考级别元数据，已在副本打开；原文件未修改';
        const copyLock = this._acquireLock(openPath);
        if (!copyLock.ok) {
          lock.release();
          return this._openReadOnly({ path: sessionPath, key: String(key), reason: '旧会话副本被占用，只读展示' });
        }
        activeLock = {
          release: () => { try { copyLock.release(); } catch { /* ignore */ } try { lock.release(); } catch { /* ignore */ } },
        };
      } catch (e) {
        lock.release();
        return this._openReadOnly({ path: sessionPath, key: String(key), reason: `旧会话副本创建失败：${e.message}` });
      }
    }

    try {
      return await this._bindNewAgent({ path: openPath, key: openKey, note, lock: activeLock });
    } catch (e) {
      activeLock.release();
      return this._openReadOnly({ path: openPath, key: openKey, reason: `Pi SDK 无法恢复该会话，已只读展示：${e.message}` });
    }
  }

  _onSessionEvent(ev) {
    if (!ev || typeof ev !== 'object') return;
    switch (ev.type) {
      case 'agent_start':
        this.emit('run_start', { sessionKey: this.active?.key || '' });
        break;
      case 'message_start':
        break;
      case 'message_update': {
        const ae = ev.assistantMessageEvent || {};
        if (ae.type === 'text_delta') this.emit('assistant_delta', { delta: ae.delta || '' });
        else if (ae.type === 'thinking_delta') this.emit('thinking_delta', { delta: ae.delta || '' });
        else if (ae.type === 'toolcall_start') this.emit('toolcall_start', { toolName: ae.toolName || '', toolCallId: ae.toolCallId || '' });
        else if (ae.type === 'toolcall_delta') this.emit('toolcall_delta', { delta: ae.delta || '' });
        else if (ae.type === 'toolcall_end') this.emit('toolcall_end', { toolName: ae.toolName || '', toolCallId: ae.toolCallId || '' });
        break;
      }
      case 'message_end': {
        const msg = serializeMessage(ev.message);
        if (msg) this.emit('message', { message: msg });
        break;
      }
      case 'tool_execution_start':
        this.emit('tool_start', {
          toolCallId: ev.toolCallId || '', toolName: ev.toolName || '',
          args: sseToolArgs(ev.args), at: new Date().toISOString(),
          source: `tool:${ev.toolName || 'unknown'}`,
        });
        break;
      case 'tool_execution_update':
        this.emit('tool_update', { toolCallId: ev.toolCallId || '', toolName: ev.toolName || '' });
        break;
      case 'tool_execution_end': {
        const result = ev.result;
        let summary = '';
        try {
          if (result && Array.isArray(result.content)) {
            summary = result.content.filter((c) => c?.type === 'text').map((c) => c.text).join('\n').slice(0, 2000);
          } else if (result !== undefined) summary = truncate(JSON.stringify(result), 2000);
        } catch { summary = ''; }
        this.emit('tool_end', {
          toolCallId: ev.toolCallId || '', toolName: ev.toolName || '',
          isError: !!ev.isError, summary, at: new Date().toISOString(),
        });
        break;
      }
      case 'agent_end':
        this.emit('run_agent_end', { willRetry: !!ev.willRetry });
        break;
      case 'agent_settled':
        this.emit('run_settled', { aborted: !!ev.aborted, at: new Date().toISOString() });
        break;
      case 'auto_retry_start':
        this.emit('retry', { attempt: ev.attempt, maxAttempts: ev.maxAttempts, delayMs: ev.delayMs, errorMessage: ev.errorMessage || '' });
        break;
      case 'auto_retry_end':
        this.emit('retry_end', { success: !!ev.success, finalError: ev.finalError || '' });
        break;
      case 'queue_update':
        this.emit('queue_update', { steering: [...(ev.steering || [])], followUp: [...(ev.followUp || [])] });
        break;
      default:
        break;
    }
  }

  async materials(limit = 60) {
    const args = ['-X', 'utf8', path.join(this.root, 'scripts', 'workbench_data.py'), 'materials', '--limit', String(limit)];
    const env = {
      ...process.env,
      THESISFOLIO_DATA_DIR: this.dataDir,
      THESISFOLIO_RESEARCH_DIR: this.researchDir,
      PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8',
    };
    try {
      const { stdout } = await execFileAsync(this.python, args, { cwd: this.root, env, timeout: 20000, maxBuffer: 16 * 1024 * 1024, windowsHide: true });
      const data = JSON.parse(String(stdout || '{}'));
      data.items = Array.isArray(data.items) ? data.items : [];
      data.datasets = Array.isArray(data.datasets) ? data.datasets : [];
      data.watchlist = Array.isArray(data.watchlist) ? data.watchlist : [];
      return data;
    } catch (e) {
      this.runtimeNotices.push(`本地资料读取失败：${e.message}`);
      return { updated_at: new Date().toISOString(), items: [], datasets: [], dataset_count: 0, watchlist: [], error: `本地资料读取失败：${e.message}` };
    }
  }

  async _runDataHelper(args, timeout = 25000) {
    const env = {
      ...process.env,
      THESISFOLIO_DATA_DIR: this.dataDir,
      THESISFOLIO_RESEARCH_DIR: this.researchDir,
      PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8',
    };
    try {
      const { stdout } = await execFileAsync(this.python, ['-X', 'utf8', path.join(this.root, 'scripts', 'workbench_data.py'), ...args], {
        cwd: this.root, env, timeout, maxBuffer: 32 * 1024 * 1024, windowsHide: true,
      });
      const data = JSON.parse(String(stdout || '{}'));
      if (data && data.error) throw new Error(data.error);
      return data;
    } catch (e) {
      throw new WorkbenchError(500, 'data_helper_failed', `本地数据查询失败：${e.message}`);
    }
  }

  async workspace(limit = 120, { fresh = false } = {}) {
    const now = Date.now();
    if (!fresh && this._workspaceCache.data && now - this._workspaceCache.ts < 4000) return this._workspaceCache.data;
    const data = await this._runDataHelper(['workspace', '--limit', String(limit)]);
    this._workspaceCache = { ts: now, data };
    return data;
  }

  async kline(symbol, interval = 'd', limit = 400) {
    const sym = String(symbol || '').trim();
    if (!/^[A-Za-z0-9:._-]{1,24}$/.test(sym)) throw new WorkbenchError(400, 'bad_symbol', '标的不合法');
    const iv = String(interval || 'd').trim();
    if (!/^(d|w|m|1m|5m|15m|30m|60m)$/.test(iv)) throw new WorkbenchError(400, 'bad_interval', '周期不合法');
    const lim = Math.max(1, Math.min(2000, Number(limit) || 400));
    const key = `${sym.toUpperCase()}|${iv}|${lim}`;
    const cached = this._klineCache.get(key);
    if (cached && Date.now() - cached.ts < 4000) return cached.data;
    const data = await this._runDataHelper(['kline', sym, '--interval', iv, '--limit', String(lim)]);
    this._klineCache.set(key, { ts: Date.now(), data });
    return data;
  }

  async compare(primary, secondary, interval = 'd', limit = 400, mode = 'normalized', baseDate = '') {
    const sym = (v) => {
      const t = String(v || '').trim();
      if (!/^[A-Za-z0-9:._-]{1,24}$/.test(t)) throw new WorkbenchError(400, 'bad_symbol', '标的不合法');
      return t;
    };
    const iv = String(interval || 'd').trim();
    if (!/^(d|w|m|1m|5m|15m|30m|60m)$/.test(iv)) throw new WorkbenchError(400, 'bad_interval', '周期不合法');
    const md = ['normalized', 'difference'].includes(String(mode)) ? String(mode) : null;
    if (!md) throw new WorkbenchError(400, 'bad_mode', '对照方式不合法');
    const lim = Math.max(1, Math.min(2000, Number(limit) || 400));
    const args = ['compare', sym(primary), sym(secondary), '--interval', iv,
      '--limit', String(lim), '--mode', md];
    const base = String(baseDate || '').trim();
    if (base) {
      if (!/^\d{4}-\d{2}-\d{2}([ ]\d{2}:\d{2})?$/.test(base)) {
        throw new WorkbenchError(400, 'bad_base_date', '基期不合法');
      }
      args.push('--base-date', base);
    }
    return this._runDataHelper(args);
  }

  async instruments(query) {
    const q = String(query || '').trim().slice(0, 40);
    if (!q) return { instruments: [] };
    return this._runDataHelper(['instruments', '--query', q]);
  }

  async watchlist(action, symbol, direction) {
    const act = String(action || '').trim();
    if (!['add', 'remove', 'move', 'list'].includes(act)) throw new WorkbenchError(400, 'bad_watchlist_action', '自选操作不合法');
    const sym = String(symbol || '').trim();
    if (act !== 'list' && !/^[A-Za-z0-9:._-]{1,24}$/.test(sym)) throw new WorkbenchError(400, 'bad_symbol', '标的不合法');
    const args = ['watchlist', act];
    if (sym) args.push(sym);
    if (act === 'move') args.push('--direction', String(direction > 0 ? 1 : -1));
    const data = await this._runDataHelper(args);
    this._workspaceCache = { ts: 0, data: null };
    return data;
  }

  async newsRefresh(source) {
    const src = ['all', 'cls', 'eia'].includes(String(source || 'all')) ? String(source || 'all') : null;
    if (!src) throw new WorkbenchError(400, 'bad_news_source', '新闻来源不合法');
    const data = await this._runDataHelper(['news-refresh', '--source', src], 60000);
    this._workspaceCache = { ts: 0, data: null };
    return data;
  }

  async newsFollow(action, target) {
    const act = String(action || '').trim();
    if (!['follow', 'unfollow', 'list'].includes(act)) throw new WorkbenchError(400, 'bad_news_follow', '关注操作不合法');
    const tgt = String(target || '').trim();
    if (act !== 'list' && !/^[A-Za-z0-9:._-]{1,32}$/.test(tgt)) throw new WorkbenchError(400, 'bad_material', '材料 ID 不合法');
    const args = ['news-follow', act];
    if (tgt) args.push(tgt);
    const data = await this._runDataHelper(args);
    this._workspaceCache = { ts: 0, data: null };
    return data;
  }

  async newsUnmerge(id) {
    const mid = String(id || '').trim();
    if (!/^[A-Za-z0-9:._-]{1,32}$/.test(mid)) throw new WorkbenchError(400, 'bad_material', '材料 ID 不合法');
    const data = await this._runDataHelper(['news-unmerge', mid]);
    this._workspaceCache = { ts: 0, data: null };
    return data;
  }

  async sourceOp(payload) {
    // 0.4.7 个人来源：payload 经 stdin 传给 workbench_data.py source-op，
    // 文件正文不进命令行；只允许已知 action。
    const action = String(payload?.action || 'preview');
    if (!['preview', 'register', 'undo', 'refetch', 'disable', 'restore'].includes(action)) {
      throw new WorkbenchError(400, 'bad_source_action', '来源操作不合法');
    }
    const env = {
      ...process.env,
      THESISFOLIO_DATA_DIR: this.dataDir,
      THESISFOLIO_RESEARCH_DIR: this.researchDir,
      PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8',
    };
    const data = await new Promise((resolve, reject) => {
      const child = spawn(this.python,
        ['-X', 'utf8', path.join(this.root, 'scripts', 'workbench_data.py'), 'source-op'],
        { cwd: this.root, env, windowsHide: true });
      let out = '', err = '';
      const timer = setTimeout(() => { child.kill(); reject(new Error('来源试取超时')); }, 60000);
      child.stdout.on('data', (d) => { out += d; });
      child.stderr.on('data', (d) => { err += d; });
      child.on('error', (e) => { clearTimeout(timer); reject(e); });
      child.on('close', () => {
        clearTimeout(timer);
        try { resolve(JSON.parse(out || '{}')); }
        catch { reject(new Error(err || out || '来源接口无输出')); }
      });
      child.stdin.end(JSON.stringify(payload || {}));
    });
    if (data && data.error) throw new WorkbenchError(500, 'source_op_failed', data.error);
    this._workspaceCache = { ts: 0, data: null };
    return data;
  }

  async _runStdinHelper(command, payload, timeoutMs = 30000) {
    const env = {
      ...process.env,
      THESISFOLIO_DATA_DIR: this.dataDir,
      THESISFOLIO_RESEARCH_DIR: this.researchDir,
      PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8',
    };
    const data = await new Promise((resolve, reject) => {
      const child = spawn(this.python,
        ['-X', 'utf8', path.join(this.root, 'scripts', 'workbench_data.py'), command],
        { cwd: this.root, env, windowsHide: true });
      let out = '', err = '';
      const timer = setTimeout(() => { child.kill(); reject(new Error('本地接口超时')); }, timeoutMs);
      child.stdout.on('data', (d) => { out += d; });
      child.stderr.on('data', (d) => { err += d; });
      child.on('error', (e) => { clearTimeout(timer); reject(e); });
      child.on('close', () => {
        clearTimeout(timer);
        try { resolve(JSON.parse(out || '{}')); }
        catch { reject(new Error(err || out || '本地接口无输出')); }
      });
      child.stdin.end(JSON.stringify(payload || {}));
    });
    if (data && data.error) throw new WorkbenchError(500, 'data_helper_failed', data.error);
    return data;
  }

  async researchOp(payload) {
    // 0.4.8 研究记录：冻结引用/保存判断/查找/导出，只允许已知 action。
    const action = String(payload?.action || 'search');
    if (!['freeze', 'complete', 'save_judgment', 'search', 'open', 'export',
          'recall', 'timing', 'clear_conversation'].includes(action)) {
      throw new WorkbenchError(400, 'bad_research_action', '研究记录操作不合法');
    }
    const data = await this._runStdinHelper('research-op', payload);
    this._workspaceCache = { ts: 0, data: null };
    return data;
  }

  async trackingOp(payload) {
    // 0.5.0 持续追踪：手动检查同一个问题，只允许已知 action。
    const action = String(payload?.action || 'list');
    if (!['create', 'list', 'detail', 'check', 'pause', 'resume', 'end',
          'add_object', 'remove_object', 'add_source', 'remove_source',
          'mark_read', 'save_judgment', 'stance', 'model_draft', 'compare',
          'unlink', 'resolve', 'legacy_list', 'legacy_enable', 'search',
          'chart', 'summary', 'context', 'export',
          'schedule_list', 'schedule_set', 'schedule_pause',
          'schedule_resume', 'schedule_remove', 'pause_all', 'resume_all',
          'run_due', 'source_disable', 'source_enable',
          'maintenance',
          'alerts_home', 'alert_list', 'alert_read', 'alert_snooze',
          'alert_mute', 'alert_unlink', 'rule_create', 'rule_list',
          'rule_disable', 'alert_settings', 'alert_feedback',
          'alert_evaluate',
          'history_start', 'history_detail', 'history_reveal',
          'history_exclude', 'history_add', 'history_search',
          'history_summary', 'history_export',
          'history_toggle'].includes(action)) {
      throw new WorkbenchError(400, 'bad_tracking_action', '追踪操作不合法');
    }
    const data = await this._runStdinHelper('tracking-op', payload, 60000);
    this._workspaceCache = { ts: 0, data: null };
    return data;
  }

  async datasetSample(id) {
    const dsId = String(id || '').trim();
    if (!/^[a-z][a-z0-9._-]{0,63}$/.test(dsId)) throw new WorkbenchError(400, 'bad_dataset', '数据集 ID 不合法');
    return this._runDataHelper(['dataset-sample', dsId]);
  }

  _buildPrompt(text, refs) {
    const lines = [];
    if (refs.length) {
      lines.push('[本地参考资料]');
      for (const r of refs) {
        const content = String(r.content ?? r.summary ?? '').slice(0, MAX_REF_CHARS);
        const kindLabel = r.kind === 'chart' ? '行情图表' : r.kind === 'url' ? '用户粘贴网址（未抓取）' : r.kind === 'attachment' ? '用户附件' : r.kind === 'story' ? '本地新闻/资料' : `${r.type || '资料'}${r.kind ? ` / ${r.kind}` : ''}`;
        lines.push(`资料 ID：${r.id}`);
        lines.push(`类型：${kindLabel}`);
        lines.push(`标题：${r.title || ''}`);
        lines.push(`来源：${r.source || '未知'}`);
        lines.push(`发布时间：${r.published_at || '未知'}`);
        if (r.first_seen_at) lines.push(`首次获取：${r.first_seen_at}`);
        if (r.period) lines.push(`周期：${r.period}`);
        if (r.visible_range) lines.push(`可见区间：${r.visible_range}`);
        if (r.unit) lines.push(`单位：${r.unit || '未标注'}`);
        if (r.timezone) lines.push(`时区：${r.timezone}`);
        if (r.data_version !== undefined && r.data_version !== null) lines.push(`数据版本：v${r.data_version}`);
        if (r.adjust !== undefined) lines.push(`复权口径：${r.adjust || '不复权'}`);
        if (r.url) lines.push(`链接：${r.url}`);
        if (r.raw_path) lines.push(`原件位置：${r.raw_path}`);
        lines.push('内容：');
        lines.push(content || '（无正文）');
        lines.push('---');
      }
      lines.push('');
    }
    lines.push('[用户问题]');
    lines.push(text);
    return lines.join('\n');
  }

  async _resolveRefs(rawRefs, images) {
    const list = Array.isArray(rawRefs) ? rawRefs : [];
    const resolved = [];
    const needMaterials = list.some((r) => typeof r === 'string' || (r && typeof r === 'object' && ['material', 'news', 'observation', 'evidence', 'event'].includes(String(r.kind || ''))));
    const chartList = list.filter((r) => r && typeof r === 'object' && ['chart', 'dataset'].includes(String(r.kind || '').toLowerCase()));
    const [mats, chartData] = await Promise.all([
      needMaterials ? this.materials() : Promise.resolve(null),
      Promise.all(chartList.map((r) => this.kline(String(r.symbol || '').trim(), String(r.interval || 'd').trim(), 400)
        .then((data) => ({ ok: true, data })).catch((e) => ({ ok: false, error: e })))),
    ]);
    const byId = new Map((mats?.items || []).map((m) => [String(m.id), m]));
    let chartCursor = 0;
    for (const raw of list) {
      let r = raw;
      if (typeof r === 'string') r = { kind: 'material', id: r };
      if (!r || typeof r !== 'object') continue;
      const kind = String(r.kind || '').toLowerCase();
      if (kind === 'chart' || kind === 'dataset') {
        const symbol = String(r.symbol || '').trim();
        const interval = String(r.interval || 'd').trim();
        const entry = chartData[chartCursor++];
        if (!entry || !entry.ok) throw (entry?.error || new WorkbenchError(500, 'data_helper_failed', '图表引用读取失败'));
        const data = entry.data;
        if (!data.bars || !data.bars.length) throw new WorkbenchError(400, 'reference_no_data', `图表引用没有本地数据：${symbol} ${interval}`);
        if (data.interval !== interval) throw new WorkbenchError(400, 'reference_interval_mismatch', `图表引用周期不一致：引用 ${interval}，读取到 ${data.interval}`);
        let bars = data.bars;
        if (r.start) bars = bars.filter((b) => (b.time || b.date) >= String(r.start).slice(0, 16));
        if (r.end) bars = bars.filter((b) => (b.time || b.date) <= String(r.end).slice(0, 16) || b.date <= String(r.end).slice(0, 10));
        if (!bars.length) throw new WorkbenchError(400, 'reference_empty_range', `图表引用区间没有数据：${symbol}`);
        const first = bars[0], last = bars[bars.length - 1];
        const hi = Math.max(...bars.map((b) => b.high));
        const lo = Math.min(...bars.map((b) => b.low));
        const content = [
          `标的：${data.name} ${data.symbol}（${data.exchange_name || data.exchange || '交易所未知'}）`,
          `周期：${data.interval_label || interval}；可见区间：${first.date} ~ ${last.date}（${bars.length} 根）`,
          `最新：${last.date} 收盘 ${last.close}（来源 ${data.source_label || data.source || '未知'}；复权口径 ${data.adjust || '不复权'}）`,
          `区间高/低：${hi} / ${lo}`,
          `单位：${data.unit || '未标注'}；时区：${data.timezone || 'Asia/Shanghai'}；数据版本：${data.data_version ?? '未知'}${data.derived_from ? `；由本地${data.derived_from}聚合` : ''}`,
          ...(r.data_version !== undefined && r.data_version !== null && data.data_version !== r.data_version
            ? [`注意：引用时数据版本 v${r.data_version} 与当前 v${data.data_version} 不同，当时快照：${JSON.stringify(r.snapshot || {})}`] : []),
        ].join('\n');
        resolved.push({
          kind: 'chart', id: `chart:${data.symbol}:${interval}`, title: `${data.name} ${data.symbol} · ${data.interval_label || interval}`,
          source: data.source_label || data.source || '本地数据湖', published_at: `${last.date} 收盘`,
          first_seen_at: data.updated_at || '', content, period: data.interval_label || interval,
          visible_range: `${first.date} ~ ${last.date}`, unit: data.unit || '未标注', adjust: data.adjust || '',
          url: '', raw_path: '', symbol: data.symbol, interval, _bars: bars,
          timezone: data.timezone || 'Asia/Shanghai', data_version: data.data_version ?? null,
          snapshot: r.snapshot || null,
        });
        continue;
      }
      if (kind === 'url') {
        const url = String(r.url || r.value || '').trim();
        if (!/^https?:\/\/[^\s]+$/i.test(url)) throw new WorkbenchError(400, 'bad_url', '网址格式不合法');
        resolved.push({
          kind: 'url', id: `url:${url}`, title: String(r.title || `网址 ${url.replace(/^https?:\/\//, '').slice(0, 48)}`),
          source: '用户粘贴网址（未自动抓取）', published_at: '', first_seen_at: new Date().toISOString(),
          content: `用户提供了网址，宿主未自动抓取页面内容。网址：${url}`, url, raw_path: '',
        });
        continue;
      }
      if (kind === 'attachment') {
        const name = String(r.name || '附件').slice(0, 120);
        const text = String(r.text || '').slice(0, MAX_REF_CHARS);
        const mime = String(r.mime || '').slice(0, 100);
        const isImage = /^image\//i.test(mime);
        if (isImage && !(images && images.length)) {
          resolved.push({
            kind: 'attachment', id: `attachment:${name}`, title: name,
            source: '用户附件（图片未发送）', published_at: '', first_seen_at: new Date().toISOString(),
            content: `用户选择了图片附件 ${name}，但本次请求未包含图片内容；请让用户改用文字描述或上传文本文件。`, url: '', raw_path: '',
          });
        } else {
          resolved.push({
            kind: 'attachment', id: `attachment:${name}`, title: name,
            source: '用户上传文本附件', published_at: '', first_seen_at: new Date().toISOString(),
            content: text ? `文件名：${name}（${mime || 'text/plain'}）\n${text}` : `用户附件：${name}（${mime || '未知类型'}）`,
            url: '', raw_path: '',
          });
        }
        continue;
      }
      // material/news/evidence/event by local research db id
      const mid = String(r.id || r.material_id || '');
      const m = byId.get(mid);
      if (!m) throw new WorkbenchError(400, 'unknown_reference', `引用的本地资料不存在：${mid || '(空)'}`);
      resolved.push({
        kind: 'story', id: String(m.id), title: m.title || '', source: m.source || '',
        published_at: m.published_at || '', first_seen_at: m.first_seen_at || '',
        url: m.url || '', raw_path: m.raw_path || '', content: m.content || m.summary || '',
        material_type: m.type, material_kind: m.kind || '',
      });
    }
    return resolved;
  }

  async submit({ text, clientRequestId, refs = [], images = [] }) {
    const rawText = String(text ?? '').trim();
    if (!rawText) throw new WorkbenchError(400, 'empty_message', '请输入问题或内容');
    if (rawText.length > MAX_PROMPT_CHARS) throw new WorkbenchError(400, 'message_too_long', '问题过长，请精简后再发送');
    const rid = String(clientRequestId || '').trim();
    if (!rid || rid.length > 100) throw new WorkbenchError(400, 'invalid_request_id', '缺少有效的请求 ID');
    const previous = this.requests.get(rid);
    if (previous) return { accepted: true, duplicate: true, clientRequestId: rid, status: previous.status };
    if (!this.active) throw new WorkbenchError(500, 'no_session', '没有可用会话');
    if (this.active.readOnly) throw new WorkbenchError(409, 'read_only', this.active.readOnlyReason || '当前会话只读，无法发送');
    const session = this.active.session;
    if (!this._modelInfo(session)) {
      throw new WorkbenchError(400, 'model_unavailable', '尚未配置可用模型；仍可阅读本地资料，配置模型后再提问。');
    }
    if (session.isStreaming) throw new WorkbenchError(409, 'busy', '当前回答仍在生成，请先停止或等待完成');
    const rec = { clientRequestId: rid, status: 'running', startedAt: new Date().toISOString(), error: '' };
    this.requests.set(rid, rec);

    const modelInfo = this._modelInfo(session);
    const cleanImages = [];
    if (Array.isArray(images) && images.length) {
      if (!modelInfo?.supportsImages) {
        this.requests.delete(rid);
        throw new WorkbenchError(400, 'image_not_supported', '当前模型不支持图片输入；请改用文字或文本文件。');
      }
      if (images.length > 4) { this.requests.delete(rid); throw new WorkbenchError(400, 'too_many_images', '图片附件最多 4 张'); }
      for (const img of images) {
        let data = String(img?.data || '');
        let mimeType = String(img?.mimeType || 'image/png').toLowerCase();
        const m = data.match(/^data:([^;]+);base64,(.*)$/s);
        if (m) { mimeType = m[1].toLowerCase(); data = m[2]; }
        if (!/^image\/(png|jpeg|jpg|webp)$/.test(mimeType) || !data) {
          this.requests.delete(rid); throw new WorkbenchError(400, 'bad_image', '只支持 PNG/JPEG/WebP 图片');
        }
        if (data.length > 4_500_000) { this.requests.delete(rid); throw new WorkbenchError(413, 'image_too_large', '单张图片过大'); }
        cleanImages.push({ type: 'image', data, mimeType: mimeType === 'image/jpg' ? 'image/jpeg' : mimeType });
      }
    }
    let promptText;
    let resolvedRefs = [];
    let questionId = null;
    try {
      resolvedRefs = await this._resolveRefs(refs, cleanImages);
      promptText = this._buildPrompt(rawText, resolvedRefs);
      // 0.4.8-02：冻结本次提问实际使用的引用；冻结失败如实提示，不冒报已保存。
      try {
        const frozen = await this.researchOp({
          action: 'freeze', question: rawText,
          session_ref: this.active?.session?.sessionId || this.active?.key || '',
          model: modelInfo ? `${modelInfo.provider || ''}/${modelInfo.id || ''}` : '',
          citations: resolvedRefs.map((r) => ({
            kind: r.kind, id: r.id, title: r.title, source: r.source,
            published_at: r.published_at, first_seen_at: r.first_seen_at,
            url: r.url, raw_path: r.raw_path, content: r.content,
            symbol: r.symbol, interval: r.interval, period: r.period,
            visible_range: r.visible_range, unit: r.unit, adjust: r.adjust,
            timezone: r.timezone, data_version: r.data_version,
            snapshot: r.snapshot || undefined,
            private: r.kind === 'attachment',
          })),
        });
        questionId = frozen?.question?.id || null;
        rec.questionId = questionId;
      } catch (e) {
        this.emit('notice', { level: 'warning', message: `引用冻结失败（回答仍继续，未保存为研究记录）：${e.message}` });
      }
      this.emit('user_submitted', {
        clientRequestId: rid, text: rawText, questionId, references: resolvedRefs.map((r) => ({
          id: r.id, kind: r.kind, type: r.material_type || r.kind, title: r.title, source: r.source,
          published_at: r.published_at, first_seen_at: r.first_seen_at, raw_path: r.raw_path || '',
          period: r.period || '', visible_range: r.visible_range || '', symbol: r.symbol || '', interval: r.interval || '',
        })), at: new Date().toISOString(),
      });
    } catch (e) {
      this.requests.delete(rid);
      throw e;
    }

    const completeRecord = async (status, answer = '') => {
      if (!questionId) return;
      try {
        await this.researchOp({ action: 'complete', id: questionId, status, answer,
          model: modelInfo ? `${modelInfo.provider || ''}/${modelInfo.id || ''}` : '' });
      } catch (e) {
        this.emit('notice', { level: 'warning', message: `研究记录收尾失败：${e.message}` });
      }
    };
    Promise.resolve()
      .then(() => session.prompt(promptText, cleanImages.length ? { images: cleanImages } : undefined))
      .then(async () => {
        const lastAssistant = [...session.messages].reverse().find((m) => m.role === 'assistant');
        const aborted = rec.status === 'aborted' || lastAssistant?.stopReason === 'aborted';
        if (aborted) {
          rec.status = 'aborted';
          rec.finishedAt = new Date().toISOString();
          await completeRecord('cancelled');  // 取消不产生已完成结论
          this.emit('run_end', { clientRequestId: rid, status: 'aborted', questionId });
          return;
        }
        if (lastAssistant && (lastAssistant.stopReason === 'error' || lastAssistant.errorMessage)) {
          rec.status = 'failed';
          rec.error = lastAssistant.errorMessage || '模型返回错误';
          rec.finishedAt = new Date().toISOString();
          await completeRecord('failed');  // 失败保留输入与证据，不产生结论
          this.emit('run_error', { clientRequestId: rid, status: 'failed', message: rec.error, questionId });
          return;
        }
        const answerText = (lastAssistant?.content || [])
          .filter((part) => part.type === 'text').map((part) => part.text).join('\n').trim();
        await completeRecord(answerText ? 'completed' : 'empty', answerText);
        rec.status = 'done';
        rec.finishedAt = new Date().toISOString();
        this.emit('run_end', { clientRequestId: rid, status: 'done', questionId });
      })
      .catch(async (err) => {
        if (rec.status === 'aborted') {
          rec.finishedAt = new Date().toISOString();
          await completeRecord('cancelled');
          this.emit('run_end', { clientRequestId: rid, status: 'aborted', questionId });
          return;
        }
        rec.status = 'failed';
        rec.error = err?.message || String(err);
        rec.finishedAt = new Date().toISOString();
        await completeRecord('failed');
        this.emit('run_error', { clientRequestId: rid, status: rec.status, message: rec.error, questionId });
      });
    return { accepted: true, duplicate: false, clientRequestId: rid, status: 'running' };
  }

  async abort() {
    if (!this.active) throw new WorkbenchError(500, 'no_session', '没有可用会话');
    if (this.active.readOnly || !this.active.session) return { ok: true, idle: true, readOnly: true };
    const session = this.active.session;
    if (!session.isStreaming) return { ok: true, idle: true };
    for (const rec of this.requests.values()) {
      if (rec.status === 'running') rec.status = 'aborted';
    }
    for (const d of [...this.pendingDialogs.values()]) d.finish(d.kind === 'confirm' ? false : undefined);
    this.pendingDialogs.clear();
    let timer;
    try {
      await Promise.race([
        session.abort(),
        new Promise((resolve) => { timer = setTimeout(resolve, 5000); }),
      ]);
    } catch (e) {
      this.emit('run_error', { message: `停止失败：${e.message}` });
    } finally {
      if (timer) clearTimeout(timer);
    }
    this.emit('run_aborted', { at: new Date().toISOString() });
    return { ok: true, idle: !session.isStreaming };
  }

  state() {
    const active = this.active;
    let messages = [];
    if (active?.readOnly) messages = active.snapshot?.messages || [];
    else if (active?.session) {
      messages = active.session.messages.map(serializeMessage).filter(Boolean);
    }
    const meta = active?.session ? this._sessionMeta(active.session) : active?.meta || { branchPoints: 0, entries: 0, name: '' };
    const capabilities = this._capabilities(active?.session || null);
    return {
      app: {
        name: 'thesisfolio', version: '0.4.2-trial', trial: true,
        rootLabel: path.basename(this.root), legacyUrl: this.legacyUrl,
      },
      runtime: {
        piVersion: this.sdk?.VERSION || '',
        cwd: this.cwd,
        agentDir: this.agentDir,
        dataDir: this.dataDir,
        researchDir: this.researchDir,
        sessionDir: this.sessionDir || '',
      },
      session: active ? {
        key: active.key,
        id: active.session?.sessionId || active.snapshot?.id || '',
        name: meta.name || active.session?.sessionName || active.snapshot?.name || '',
        file: path.basename(active.path),
        readOnly: !!active.readOnly,
        readOnlyReason: active.readOnlyReason || '',
        compatibilityNote: active.compatibilityNote || '',
        branchPoints: meta.branchPoints || 0,
        entries: meta.entries || 0,
        messageCount: messages.length,
        version: active.snapshot?.version ?? 3,
      } : null,
      messages,
      running: !!active?.session?.isStreaming,
      canPrompt: !!(active && !active.readOnly && this._modelInfo(active.session) && !active.session.isStreaming),
      model: capabilities.model,
      modelFallback: capabilities.modelFallback || '',
      capabilities,
      dialogs: [...this.pendingDialogs.values()].map((d) => ({
        id: d.id, kind: d.kind, title: d.title, message: d.message,
        options: d.options, placeholder: d.placeholder, value: d.value, createdAt: d.createdAt,
      })),
      seq: this.seq,
    };
  }

  dispose() {
    this._releaseActive();
    for (const d of [...this.pendingDialogs.values()]) d.finish(d.kind === 'confirm' ? false : undefined, { silent: true });
    this.pendingDialogs.clear();
    this.listeners.clear();
  }
}

export { parseReadOnlySession, serializeMessage };
