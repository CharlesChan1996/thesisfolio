import fs from 'node:fs';
import { activeBranch, parseJsonl, sumChildren, truncate } from './util.mjs';

function contentParts(content) {
  if (typeof content === 'string') return [{ type: 'text', text: content }];
  if (!Array.isArray(content)) return [];
  return content.map((part) => {
    if (!part || typeof part !== 'object') return { type: 'text', text: String(part ?? '') };
    if (part.type === 'text') return { type: 'text', text: String(part.text ?? '') };
    if (part.type === 'thinking') return { type: 'thinking', text: String(part.thinking ?? part.text ?? '') };
    if (part.type === 'toolCall') return { type: 'toolCall', id: part.id, name: part.name, arguments: part.arguments ?? {} };
    if (part.type === 'image') {
      const hasData = typeof part.data === 'string' && part.data.length > 0;
      return {
        type: 'image',
        mimeType: part.mimeType || 'image/*',
        missing: !hasData,
        ...(hasData ? { dataUrl: `data:${part.mimeType || 'image/png'};base64,${part.data}` } : {}),
      };
    }
    return { type: 'text', text: `[未识别内容：${part.type || 'unknown'}]` };
  });
}

export function serializeMessage(msg) {
  if (!msg || typeof msg !== 'object') return null;
  const role = msg.role || 'unknown';
  if (role === 'system') return null;
  const content = contentParts(msg.content);
  const base = {
    role,
    content,
    timestamp: msg.timestamp ?? null,
    provider: msg.provider,
    model: msg.model,
    stopReason: msg.stopReason,
    errorMessage: msg.errorMessage,
  };
  if (role === 'toolResult' || role === 'tool') {
    base.toolName = msg.toolName || msg.name || 'tool';
    base.toolCallId = msg.toolCallId;
    base.isError = !!msg.isError;
  }
  if (role === 'user') {
    const missing = content.filter((p) => p.type === 'image' && p.missing).length;
    base.missingAttachments = missing;
  }
  return base;
}

export function parseReadOnlySession(file, reason = '') {
  let header = null;
  let entries = [];
  let error = '';
  try {
    entries = parseJsonl(file);
    header = entries[0];
    if (!header || header.type !== 'session') throw new Error('缺少 session 头');
  } catch (e) {
    error = `无法解析会话文件：${e.message}`;
  }
  const version = header?.version ?? 1;
  const incompatible = !error && version > 3;
  const messageEntries = entries.filter((e) => e && e.type !== 'session');
  const { branchPoints } = sumChildren(messageEntries);
  const chain = activeBranch(entries);
  const messages = [];
  for (const e of chain) {
    if (e.type === 'message') {
      const m = serializeMessage(e.message);
      if (m) messages.push(m);
    }
  }
  const first = messages.find((m) => m.role === 'user');
  return {
    id: header?.id || '',
    sessionId: header?.id || '',
    cwd: header?.cwd || '',
    version,
    name: '',
    firstMessage: truncate(first ? first.content.filter((p) => p.type === 'text').map((p) => p.text).join(' ') : '', 80),
    branchPoints,
    entries: messageEntries.length,
    messages,
    error,
    incompatible,
    readOnlyReason: error || (incompatible ? `会话版本 v${version} 高于当前 Pi 支持版本 v3，只读展示` : reason),
  };
}
