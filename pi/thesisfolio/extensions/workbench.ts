// thesisfolio: default-installed right-side multi-tab workbench (pi-web claim-ui panel).
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import { execFile, spawn } from "node:child_process";
import { promisify } from "node:util";
import path from "node:path";
import { findRoot, pythonOf, runQuantApi } from "./quant-tools";
import { runResearch } from "./research";

const execFileAsync = promisify(execFile);

type TabDef = { name: string; title: string; dataArgs: string[]; intervalMs: number; description: string };
const TABS: TabDef[] = [
  { name: "today", title: "今日", dataArgs: ["today"], intervalMs: 20000, description: "打开今日研究面板（重点行情 + 待复核 + 最近动态）" },
  { name: "watchlist", title: "自选", dataArgs: ["watchlist"], intervalMs: 20000, description: "打开自选面板（分组行情 + sparkline + K线）" },
  { name: "research", title: "研究", dataArgs: ["research"], intervalMs: 60000, description: "打开研究面板（观点/版本/证据/预测/实验）" },
  { name: "notes", title: "交易笔记", dataArgs: ["notes"], intervalMs: 60000, description: "打开交易笔记面板（笔记/决策/机会时间线）" },
  { name: "news", title: "新闻", dataArgs: ["news"], intervalMs: 60000, description: "打开新闻面板（新闻/公告/宏观/事件流）" },
  { name: "review", title: "复盘", dataArgs: ["review"], intervalMs: 60000, description: "打开复盘面板（stats/outcome/复盘）" },
  { name: "data", title: "数据", dataArgs: ["data"], intervalMs: 60000, description: "打开数据面板（数据集/更新/导入向导）" },
];

async function runUiData(ctx: ExtensionContext, args: string[], timeoutMs = 30000): Promise<string> {
  const root = findRoot(ctx.cwd || process.cwd());
  const py = pythonOf(root);
  const env = { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8", TQDM_DISABLE: "1" };
  const { stdout, stderr } = await execFileAsync(
    py, ["-X", "utf8", path.join(root, "scripts", "ui_data.py"), ...args],
    { cwd: root, env, timeout: timeoutMs, maxBuffer: 32 * 1024 * 1024, windowsHide: true },
  );
  const out = String(stdout || "").trim();
  const err = String(stderr || "").trim();
  return out || err || "(无输出)";
}

async function runScript(ctx: ExtensionContext, script: string, args: string[], timeoutMs = 600000): Promise<string> {
  const root = findRoot(ctx.cwd || process.cwd());
  const py = pythonOf(root);
  const env = { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8", TQDM_DISABLE: "1" };
  const { stdout, stderr } = await execFileAsync(
    py, ["-X", "utf8", path.join(root, "scripts", script), ...args],
    { cwd: root, env, timeout: timeoutMs, maxBuffer: 32 * 1024 * 1024, windowsHide: true },
  );
  return (String(stdout || "") + "\n" + String(stderr || "")).trim();
}

type WorkbenchProps = {
  tab: string; title: string; data: any; detail: any; kline: any;
  updated: string; error: string; loading: boolean;
};

class TuiWorkbench {
  constructor(private readonly props: () => WorkbenchProps) {}
  render(): string[] {
    const p = this.props();
    const d = p.data || {};
    const lines = [`研究面板 / ${p.title}`, p.updated ? `更新：${p.updated}` : "", p.error ? `错误：${p.error}` : ""];
    if (p.kline) lines.push(`K线：${p.kline.symbol || ""} ${p.kline.interval || ""} bars=${(p.kline.bars || []).length}`);
    else if (p.detail) lines.push(`详情：${p.detail.type || ""} ${p.detail.id || ""}`);
    else if (p.tab === "today") {
      lines.push(`行情 ${(d.market || []).length} · 待复查 ${(d.due_theses || []).length + (d.due_predictions || []).length} · 事件 ${(d.events || []).length}`);
      for (const x of (d.market || []).slice(0, 6)) lines.push(`${x.symbol} ${x.price ?? "-"} ${x.change_pct != null ? x.change_pct + "%" : ""}`);
    } else if (p.tab === "watchlist") lines.push(`自选 ${(d.watchlist || []).length} 项`);
    else if (p.tab === "research") lines.push(`观点 ${(d.theses || []).length} · 实验 ${(d.experiments || []).length} · 事件 ${(d.events || []).length}`);
    else if (p.tab === "notes") lines.push(`笔记/决策/机会 ${(d.items || []).length} 条`);
    else if (p.tab === "news") lines.push(`新闻 ${(d.news || []).length} · 事件 ${(d.events || []).length}`);
    else if (p.tab === "review") lines.push(`已验证结算 ${d.stats?.settled ?? 0} · 待核对 ${d.stats?.pending_review_count ?? 0} · 命中率 ${d.stats?.hit_rate != null ? (d.stats.hit_rate * 100).toFixed(1) + "%" : "-"}`);
    else if (p.tab === "data") lines.push(`数据集 ${(d.datasets || []).length} 个`);
    return lines.filter((x) => x !== "");
  }
  invalidate(): void {}
}

export default function workbench(pi: ExtensionAPI) {
  const registerTab = (def: TabDef) => {
    pi.registerCommand(def.name, {
      description: def.description,
      handler: async (_args, ctx) => {
        if (ctx.mode !== "tui") {
          ctx.ui.notify(`${def.name} 需要在交互会话中使用`, "warning");
          return;
        }
        const state: WorkbenchProps = { tab: def.name, title: def.title, data: null, detail: null, kline: null, updated: "", error: "", loading: true };
        let redraw: (() => void) | null = null;
        let timer: ReturnType<typeof setInterval> | null = null;

        const load = async (keepDetail: boolean) => {
          try {
            const raw = await runUiData(ctx, def.dataArgs);
            const parsed = JSON.parse(raw);
            state.data = parsed;
            if (!keepDetail) { state.detail = null; state.kline = null; }
            state.updated = new Date().toLocaleTimeString();
            state.error = "";
          } catch (e) {
            state.error = String(e).slice(0, 300);
          }
          state.loading = false;
          redraw?.();
        };

        await load(false);
        await ctx.ui.custom<void>((tui, _theme, _kb, _done) => {
          redraw = () => tui.requestRender();
          pi.events.emit("pi-web/v1/claim-ui", {
            entry: "./web/workbench-card.ts",
            placement: "panel",
            props: () => ({ ...state, data: state.data, detail: state.detail, kline: state.kline }),
            onMessage: async (message: any) => {
              if (!message || !message.type) return;
              try {
                if (message.type === "refresh") {
                  await load(!!(state.detail || state.kline));
                } else if (message.type === "analyze") {
                  const prompt = message.prompt || (message.symbol
                    ? `请结合本地数据湖（market_bars/market_quote）和研究记忆（research_context/research_query）分析 ${message.symbol} 的近期走势、关键价位与风险。`
                    : "请结合本地研究记忆（research_context）和最新数据，分析当前研究面板中的内容。");
                  pi.sendUserMessage?.(prompt);
                } else if (message.type === "send" && message.text) {
                  pi.sendUserMessage?.(String(message.text));
                } else if (message.type === "open_kline" && message.symbol) {
                  const raw = await runUiData(ctx, ["kline", String(message.symbol), "--interval", "d", "--limit", "120"]);
                  state.kline = JSON.parse(raw);
                  state.detail = null;
                  redraw?.();
                } else if (message.type === "close_kline") {
                  state.kline = null;
                  redraw?.();
                } else if (message.type === "detail" && message.dtype && message.id) {
                  const raw = await runUiData(ctx, ["detail", "--type", String(message.dtype), "--id", String(message.id)]);
                  state.detail = JSON.parse(raw);
                  state.kline = null;
                  redraw?.();
                } else if (message.type === "close_detail") {
                  state.detail = null;
                  redraw?.();
                } else if (message.type === "add_watch" && message.code) {
                  await runQuantApi(ctx, ["watchlist", "add", ...String(message.code).split(/[,，\s]+/).filter(Boolean)]);
                  if (state.tab === "watchlist" || state.tab === "today") await load(false);
                } else if (message.type === "remove_watch" && message.code) {
                  await runQuantApi(ctx, ["watchlist", "remove", String(message.code)]);
                  if (state.tab === "watchlist" || state.tab === "today") await load(false);
                } else if (message.type === "record_note" && message.text) {
                  const kind = String(message.kind || "note");
                  const text = String(message.text);
                  const payload = JSON.stringify({ kind, title: text.slice(0, 60), content: text, source: "workbench" });
                  await runResearch(ctx, ["record", "--kind", "observation", "--payload", payload]);
                  if (state.tab === "notes" || state.tab === "today") await load(false);
                } else if (message.type === "data_update") {
                  state.error = "";
                  await runScript(ctx, "data_import.py", ["update"]);
                  await load(false);
                } else if (message.type === "data_wizard") {
                  const root = findRoot(ctx.cwd || process.cwd());
                  const child = spawn(pythonOf(root), ["-X", "utf8", path.join(root, "scripts", "data_wizard.py")],
                    { cwd: root, detached: true, stdio: "ignore", env: { ...process.env, PYTHONUTF8: "1", TQDM_DISABLE: "1" } });
                  child.unref();
                  ctx.ui.notify("已打开数据导入向导", "info");
                }
              } catch (e) {
                state.error = String(e).slice(0, 300);
                redraw?.();
              }
            },
          });
          timer = setInterval(() => { if (!state.detail && !state.kline) void load(true); }, def.intervalMs);
          return new TuiWorkbench(() => state) as any;
        });
        if (timer) clearInterval(timer);
        redraw = null;
      },
    });
  };

  for (const def of TABS) registerTab(def);
}
