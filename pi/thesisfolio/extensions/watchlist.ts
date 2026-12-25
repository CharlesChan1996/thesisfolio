// thesisfolio: /watchlist right-panel card + watchlist tools (data/watchlist.json via quant_api.py).
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";
import { runQuantApi } from "./quant-tools";

export type QuoteRow = { code: string; name?: string; price?: number; change_pct?: number; change?: number; source?: string; time?: string };
export type WatchlistProps = { rows: QuoteRow[]; updated: string; error: string };
type CardMessage =
  | { type: "add"; code: string }
  | { type: "remove"; code: string }
  | { type: "refresh" }
  | { type: "analyze"; code: string };

class TuiList {
  constructor(private readonly props: () => WatchlistProps) {}
  render(): string[] {
    const p = this.props();
    const lines = ["自选股 / 自选行情", p.updated ? `更新：${p.updated}` : "", p.error ? `错误：${p.error}` : ""];
    if (!p.rows.length) lines.push("（空）在卡片里输入代码添加，例如 600519 / 000300 / RB0");
    for (const r of p.rows) {
      lines.push(`${(r.code || "").padEnd(8)} ${(r.name || "").padEnd(8)} ${String(r.price ?? "")} ${r.change_pct != null ? r.change_pct + "%" : ""}`);
    }
    return lines.filter((x) => x !== "");
  }
  invalidate(): void {}
}

function parseList(s: string): string[] {
  try {
    const j = JSON.parse(s);
    return Array.isArray(j) ? j.map((x) => String(x && typeof x === "object" ? x.code : x)).filter(Boolean) : [];
  } catch {
    return [];
  }
}

export default function watchlist(pi: ExtensionAPI) {
  let redraw: (() => void) | null = null;
  let timer: ReturnType<typeof setInterval> | null = null;
  let rows: QuoteRow[] = [];
  let updated = "";
  let error = "";
  let currentCtx: ExtensionContext | null = null;

  const props = (): WatchlistProps => ({ rows: [...rows], updated, error });

  const refresh = async (ctx: ExtensionContext) => {
    try {
      error = "";
      const codes = parseList(await runQuantApi(ctx, ["watchlist", "list"]));
      if (!codes.length) {
        rows = [];
      } else {
        const qs = JSON.parse(await runQuantApi(ctx, ["watchlist", "quotes"], 180000));
        rows = (Array.isArray(qs) ? qs : []).map((q: any) => ({
          code: String(q.code ?? ""), name: String(q.name ?? ""), price: q.price, change_pct: q.change_pct,
          change: q.change, source: q.source, time: q.time,
        }));
      }
      updated = new Date().toLocaleTimeString();
    } catch (e) {
      error = String(e).slice(0, 300);
    }
    redraw?.();
  };

  const stop = () => {
    if (timer) clearInterval(timer);
    timer = null;
    redraw = null;
    currentCtx = null;
  };

  pi.registerTool({
    name: "watchlist_add",
    label: "加自选",
    description: "Add codes (stock 600519, index 000300, futures RB0) to the watchlist shown in the /watchlist panel.",
    parameters: Type.Object({ symbols: Type.Array(Type.String(), { minItems: 1 }) }),
    async execute(_id, params, _s, _u, ctx) {
      return { content: [{ type: "text", text: await runQuantApi(ctx, ["watchlist", "add", ...params.symbols]) }] };
    },
  });

  pi.registerTool({
    name: "watchlist_remove",
    label: "删自选",
    description: "Remove codes from the watchlist.",
    parameters: Type.Object({ symbols: Type.Array(Type.String(), { minItems: 1 }) }),
    async execute(_id, params, _s, _u, ctx) {
      return { content: [{ type: "text", text: await runQuantApi(ctx, ["watchlist", "remove", ...params.symbols]) }] };
    },
  });

  pi.registerTool({
    name: "watchlist_list",
    label: "自选列表",
    description: "List watchlist codes and their latest quotes.",
    parameters: Type.Object({}),
    async execute(_id, _p, _s, _u, ctx) {
      const codes = await runQuantApi(ctx, ["watchlist", "list"]);
      return { content: [{ type: "text", text: codes }] };
    },
  });
}
