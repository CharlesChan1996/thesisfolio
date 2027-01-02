// thesisfolio: market data tools backed by the bundled Python + Parquet data lake.
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import fs from "node:fs";
import path from "node:path";

const execFileAsync = promisify(execFile);

export function findRoot(cwd: string): string {
  let dir = path.resolve(cwd || ".");
  for (let i = 0; i < 5; i++) {
    if (fs.existsSync(path.join(dir, "scripts", "quant_api.py"))) {
      return dir;
    }
    const parent = path.dirname(dir);
    if (parent === dir) break;
    dir = parent;
  }
  return path.resolve(cwd || ".");
}

export function pythonOf(root: string): string {
  const envPython = process.env.THESISFOLIO_PYTHON || process.env.QS_PYTHON;
  if (envPython) return envPython;
  const bundled = process.platform === "win32"
    ? path.join(root, "python", "python.exe")
    : path.join(root, "python", "bin", "python3");
  if (fs.existsSync(bundled)) return bundled;
  return process.platform === "win32" ? "python" : "python3";
}

export async function runQuantApi(ctx: ExtensionContext, args: string[], timeoutMs = 120000): Promise<string> {
  const root = findRoot(ctx.cwd || process.cwd());
  const py = pythonOf(root);
  const env = { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8", TQDM_DISABLE: "1" };
  const { stdout, stderr } = await execFileAsync(
    py,
    ["-X", "utf8", path.join(root, "scripts", "quant_api.py"), ...args],
    { cwd: root, env, timeout: timeoutMs, maxBuffer: 32 * 1024 * 1024, windowsHide: true },
  );
  const out = String(stdout || "").trim();
  const err = String(stderr || "").trim();
  return out || err || "(无输出)";
}

export default function quantTools(pi: ExtensionAPI) {
  pi.registerTool({
    name: "market_data_status",
    label: "数据湖状态",
    description: "List datasets in the local thesisfolio Parquet data lake (data/bars): symbol, exchange, interval, rows, date range.",
    parameters: Type.Object({}),
    async execute(_id, _params, _signal, _onUpdate, ctx) {
      return { content: [{ type: "text", text: await runQuantApi(ctx, ["overview"]) }] };
    },
  });

  pi.registerTool({
    name: "market_bars",
    label: "行情K线",
    description: "Query OHLCV bars from the local Parquet data lake for a symbol (futures e.g. RB0, stocks e.g. 600519, index e.g. 000300, ETF e.g. 510300).",
    parameters: Type.Object({
      symbol: Type.String({ description: "标的代码：期货如 RB0/I0/JM0/RB2510，A股如 600519，指数如 000300，ETF 如 510300；同号代码须消歧，如 000001.SZSE（平安银行）/ 000001.SSE（上证指数），裸 000001 会返回 needs_choice" }),
      interval: Type.Optional(Type.String({ description: "周期：d（日线，默认）、1m、5m、15m、30m、60m", default: "d" })),
      start: Type.Optional(Type.String({ description: "开始日期 YYYY-MM-DD，可选" })),
      end: Type.Optional(Type.String({ description: "结束日期 YYYY-MM-DD，可选" })),
      limit: Type.Optional(Type.Integer({ description: "返回最近多少根K线，默认 30", default: 30, minimum: 1, maximum: 500 })),
    }),
    async execute(_id, params, _signal, _onUpdate, ctx) {
      const args = ["bars", params.symbol, "--interval", params.interval || "d", "--limit", String(params.limit || 30)];
      if (params.start) args.push("--start", params.start);
      if (params.end) args.push("--end", params.end);
      return { content: [{ type: "text", text: await runQuantApi(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "market_quote",
    label: "实时行情",
    description: "Get latest quotes for codes: A-share 6-digit (600519), index 6-digit (000300) or idx:000001, futures (RB0). Uses AKShare spot data with local-lake fallback.",
    parameters: Type.Object({
      symbols: Type.Array(Type.String(), { description: "代码列表，如 [\"600519\",\"000300\",\"RB0\"]", minItems: 1 }),
    }),
    async execute(_id, params, _signal, _onUpdate, ctx) {
      return { content: [{ type: "text", text: await runQuantApi(ctx, ["quote", ...params.symbols], 180000) }] };
    },
  });

  pi.registerTool({
    name: "dataset_catalog",
    label: "数据目录（渐进读取）",
    description: "Progressive dataset catalog shared with the data screen: without ref, returns summaries only (name/purpose/coverage/permission, searchable by Chinese name/alias/code/source); with ref (dataset ID, Chinese name, or alias — all resolve to the same dataset), returns fields, typed sample, requested range, definition/data versions, original locator and times. Candidates are not verified sources.",
    parameters: Type.Object({
      query: Type.Optional(Type.String({ description: "摘要层搜索词（名称/别名/代码/来源），可选" })),
      ref: Type.Optional(Type.String({ description: "数据集 ID、中文名或别名；给了就取详情层" })),
      start: Type.Optional(Type.String({ description: "详情区间开始 YYYY-MM-DD，可选" })),
      end: Type.Optional(Type.String({ description: "详情区间结束 YYYY-MM-DD，可选" })),
    }),
    async execute(_id, params, _signal, _onUpdate, ctx) {
      const args = params.ref
        ? ["dataset", params.ref, ...(params.start ? ["--start", params.start] : []), ...(params.end ? ["--end", params.end] : [])]
        : ["datasets", ...(params.query ? ["--query", params.query] : [])];
      return { content: [{ type: "text", text: await runQuantApi(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "market_catalog",
    label: "数据目录",
    description: "List commonly used futures main-continuous codes, index codes and ETF codes available from AKShare.",
    parameters: Type.Object({}),
    async execute(_id, _params, _signal, _onUpdate, ctx) {
      return { content: [{ type: "text", text: await runQuantApi(ctx, ["catalog"]) }] };
    },
  });
}
