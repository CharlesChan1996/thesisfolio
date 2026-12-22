// thesisfolio: /data right-panel card — data lake status + update + open import wizard.
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import { execFile, spawn } from "node:child_process";
import { promisify } from "node:util";
import path from "node:path";
import { findRoot, pythonOf, runQuantApi } from "./quant-tools";

const execFileAsync = promisify(execFile);

export type DataProps = { rows: any[]; total: number; totalRows: number; running: string; message: string; updated: string };
type CardMessage = { type: "refresh" } | { type: "update" } | { type: "wizard" };

class TuiData {
  constructor(private readonly props: () => DataProps) {}
  render(): string[] {
    const p = this.props();
    const lines = ["数据湖", p.updated ? `更新：${p.updated}` : "", `数据集 ${p.total} 个 / ${p.totalRows} 行`, p.running ? `运行中：${p.running}` : "", p.message];
    for (const r of p.rows.slice(0, 40)) lines.push(`${r.market} ${r.symbol} ${r.interval} ${r.count} ${r.start} ~ ${r.end}`);
    return lines.filter(Boolean);
  }
  invalidate(): void {}
}

export default function dataPanel(pi: ExtensionAPI) {
  let redraw: (() => void) | null = null;
  let rows: any[] = [];
  let total = 0, totalRows = 0, running = "", message = "", updated = "";
  let ctxRef: ExtensionContext | null = null;

  const props = (): DataProps => ({ rows: [...rows], total, totalRows, running, message, updated });

  const refresh = async (ctx: ExtensionContext) => {
    try {
      const data = JSON.parse(await runQuantApi(ctx, ["overview"]));
      rows = Array.isArray(data.datasets) ? data.datasets : [];
      total = Number(data.total || rows.length);
      totalRows = Number(data.total_rows || 0);
      updated = new Date().toLocaleTimeString();
    } catch (e) {
      message = "读取状态失败：" + String(e).slice(0, 200);
    }
    redraw?.();
  };

  const updateAll = async (ctx: ExtensionContext) => {
    if (running) return;
    running = "update";
    message = "正在增量更新已下载数据…";
    redraw?.();
    try {
      const root = findRoot(ctx.cwd);
      const py = pythonOf(root);
      const env = { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8", TQDM_DISABLE: "1" };
      const { stdout } = await execFileAsync(py, ["-X", "utf8", path.join(root, "scripts", "data_import.py"), "update"],
        { cwd: root, env, timeout: 900000, maxBuffer: 32 * 1024 * 1024, windowsHide: true });
      message = String(stdout || "").trim().split(/\r?\n/).slice(-5).join(" | ").slice(0, 500) || "更新完成";
    } catch (e) {
      message = "更新失败：" + String(e).slice(0, 200);
    }
    running = "";
    await refresh(ctx);
  };

  const openWizard = (ctx: ExtensionContext) => {
    const root = findRoot(ctx.cwd);
    const py = pythonOf(root);
    const child = spawn(py, ["-X", "utf8", path.join(root, "scripts", "data_wizard.py")],
      { cwd: root, detached: true, stdio: "ignore", env: { ...process.env, PYTHONUTF8: "1", TQDM_DISABLE: "1" } });
    child.unref();
    message = "已打开数据导入向导窗口";
    redraw?.();
  };

  pi.registerCommand("data", {
    description: "打开数据湖面板（数据状态 / 增量更新 / 数据导入向导）",
    handler: async (_args, ctx) => {
      if (ctx.mode !== "tui") {
        ctx.ui.notify("data 需要在交互会话中使用", "warning");
        return;
      }
      ctxRef = ctx;
      await refresh(ctx);
      await ctx.ui.custom<void>((tui, _theme, _kb, _done) => {
        redraw = () => tui.requestRender();
        pi.events.emit("pi-web/v1/claim-ui", {
          entry: "./web/data-card.ts",
          placement: "panel",
          props: () => props(),
          onMessage: async (message: CardMessage) => {
            if (!ctxRef) return;
            if (message.type === "refresh") await refresh(ctxRef);
            else if (message.type === "update") await updateAll(ctxRef);
            else if (message.type === "wizard") openWizard(ctxRef);
          },
        });
        return new TuiData(props) as any;
      });
      redraw = null;
      ctxRef = null;
    },
  });
}
