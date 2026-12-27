import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

export function sha1(text) {
  return crypto.createHash('sha1').update(String(text)).digest('hex');
}

export function truncate(text, max = 240) {
  const s = String(text ?? '');
  return s.length > max ? s.slice(0, max) + '…' : s;
}

export function parseJsonl(file) {
  const lines = fs.readFileSync(file, 'utf8').split(/\r?\n/).filter((x) => x.trim());
  return lines.map((line, i) => {
    try { return JSON.parse(line); }
    catch (e) { throw new Error(`第 ${i + 1} 行不是合法 JSON：${e.message}`); }
  });
}

export function readSessionHeader(file) {
  const entries = parseJsonl(file);
  if (!entries.length || entries[0]?.type !== 'session') {
    throw new Error('缺少 session 头');
  }
  return entries[0];
}

export function pidAlive(pid) {
  if (!Number.isInteger(pid) || pid <= 0) return false;
  try {
    process.kill(pid, 0);
    return true;
  } catch (e) {
    return e?.code === 'EPERM';
  }
}

export function sumChildren(entries) {
  const children = new Map();
  for (const e of entries) {
    if (!e || e.type === 'session') continue;
    const p = e.parentId ?? null;
    if (!children.has(p)) children.set(p, []);
    children.get(p).push(e.id);
  }
  let branchPoints = 0;
  for (const [, ids] of children) {
    if (ids.length > 1) branchPoints += 1;
  }
  return { children, branchPoints };
}

export function activeBranch(entries) {
  const byId = new Map();
  let leaf = null;
  for (const e of entries) {
    if (!e || e.type === 'session') continue;
    byId.set(e.id, e);
    leaf = e.id;
  }
  const chain = [];
  let cur = leaf;
  const seen = new Set();
  while (cur && byId.has(cur) && !seen.has(cur)) {
    seen.add(cur);
    const e = byId.get(cur);
    chain.push(e);
    cur = e.parentId ?? null;
  }
  chain.reverse();
  return chain;
}

export function findSessionInfoCwd(entries) {
  return entries.find((e) => e?.type === 'session')?.cwd || '';
}

export function fileExists(p) {
  try { return fs.existsSync(p); } catch { return false; }
}

export function ensureDir(p) {
  fs.mkdirSync(p, { recursive: true });
}

export function writeJsonAtomic(file, obj) {
  const tmp = `${file}.${process.pid}.tmp`;
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(tmp, JSON.stringify(obj, null, 2), 'utf8');
  fs.renameSync(tmp, file);
}
