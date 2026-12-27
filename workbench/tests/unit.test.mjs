import test from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import fs from 'node:fs';
import os from 'node:os';
import { fileURLToPath } from 'node:url';
import { parseReadOnlySession, serializeMessage } from '../lib/session-snapshot.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..', '..');

test('旧会话夹具可解析：分支、工具结果、缺失附件', () => {
  const snap = parseReadOnlySession(path.join(ROOT, 'fixtures', 'v0.4.1', 'sessions', 'legacy_v3.jsonl'));
  assert.equal(snap.version, 3);
  assert.ok(snap.branchPoints >= 1);
  assert.ok(snap.messages.some((m) => m.role === 'toolResult' && m.toolName === 'market_quote'));
  const user = snap.messages.find((m) => m.role === 'user');
  assert.ok(user.content.some((p) => p.type === 'image' && p.missing === true));
  assert.equal(snap.error, '');
});

test('不兼容高版本会话被标记为只读原因', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'thesisfolio-snap-'));
  const file = path.join(dir, 'v4.jsonl');
  fs.writeFileSync(file, JSON.stringify({ type: 'session', version: 4, id: 'v4', timestamp: '2026-01-01T00:00:00Z', cwd: '/' }) + '\n'
    + JSON.stringify({ type: 'message', id: 'm1', parentId: null, timestamp: '2026-01-01T00:00:01Z', message: { role: 'user', content: '未来', timestamp: 1 } }) + '\n');
  const snap = parseReadOnlySession(file);
  assert.equal(snap.incompatible, true);
  assert.match(snap.readOnlyReason, /v4|版本/);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('serializeMessage 将空图片标记为缺失附件，并保留工具字段', () => {
  const msg = serializeMessage({
    role: 'user', timestamp: 1,
    content: [{ type: 'text', text: '看附件' }, { type: 'image', mimeType: 'image/png', data: '' }],
  });
  assert.equal(msg.missingAttachments, 1);
  assert.equal(msg.content[1].missing, true);
  const tool = serializeMessage({
    role: 'toolResult', toolName: 'market_quote', toolCallId: 'c1', isError: false,
    content: [{ type: 'text', text: 'ok' }], timestamp: 2,
  });
  assert.equal(tool.toolName, 'market_quote');
  assert.equal(tool.content[0].text, 'ok');
});
