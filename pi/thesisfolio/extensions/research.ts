// thesisfolio: research memory tools + /research panel + session reminders.
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import path from "node:path";
import { findRoot, pythonOf } from "./quant-tools";

const execFileAsync = promisify(execFile);

export async function runResearch(ctx: ExtensionContext, args: string[], timeoutMs = 60000): Promise<string> {
  const root = findRoot(ctx.cwd || process.cwd());
  const py = pythonOf(root);
  const env = { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8", TQDM_DISABLE: "1" };
  const { stdout, stderr } = await execFileAsync(
    py,
    ["-X", "utf8", path.join(root, "scripts", "research.py"), ...args],
    { cwd: root, env, timeout: timeoutMs, maxBuffer: 16 * 1024 * 1024, windowsHide: true },
  );
  const out = String(stdout || "").trim();
  const err = String(stderr || "").trim();
  return out || err || "(无输出)";
}

type PanelProps = {
  dueTheses: any[];
  duePredictions: any[];
  theses: any[];
  events: any[];
  updated: string;
  error: string;
};
type CardMessage = { type: "refresh" } | { type: "analyze"; topic: string };

class TuiResearch {
  constructor(private readonly props: () => PanelProps) {}
  render(): string[] {
    const p = this.props();
    const lines = [
      "研究记忆 /research",
      p.updated ? `更新：${p.updated}` : "",
      p.error ? `错误：${p.error}` : "",
      `待复查观点 ${p.dueTheses.length} · 到期预测 ${p.duePredictions.length} · 活跃观点 ${p.theses.length} · 事件 ${p.events.length}`,
    ];
    for (const t of p.theses.slice(0, 12)) {
      lines.push(`${t.id} [${t.status}] ${t.symbol || ""} ${t.title} 置信度 ${t.confidence ?? "-"}`);
    }
    return lines.filter((x) => x !== "");
  }
  invalidate(): void {}
}

export default function research(pi: ExtensionAPI) {
  let redraw: (() => void) | null = null;
  let rows: any[] = [];
  let dueTheses: any[] = [];
  let duePredictions: any[] = [];
  let events: any[] = [];
  let updated = "";
  let error = "";
  let currentCtx: ExtensionContext | null = null;

  const props = (): PanelProps => ({ dueTheses, duePredictions, theses: rows, events, updated, error });

  const refresh = async (ctx: ExtensionContext) => {
    try {
      error = "";
      const due = JSON.parse(await runResearch(ctx, ["due"]));
      dueTheses = Array.isArray(due.theses) ? due.theses : [];
      duePredictions = Array.isArray(due.predictions) ? due.predictions : [];
      const tl = JSON.parse(await runResearch(ctx, ["thesis_list", "--status", "active"]));
      rows = Array.isArray(tl.theses) ? tl.theses : [];
      const ev = JSON.parse(await runResearch(ctx, ["event_show", "--list"]));
      events = Array.isArray(ev.events) ? ev.events : [];
      updated = new Date().toLocaleTimeString();
    } catch (e) {
      error = String(e).slice(0, 300);
    }
    redraw?.();
  };

  pi.on("session_start", async (_event, ctx) => {
    try {
      const due = JSON.parse(await runResearch(ctx, ["due"], 20000));
      const nt = Array.isArray(due.theses) ? due.theses.length : 0;
      const np = Array.isArray(due.predictions) ? due.predictions.length : 0;
      if (nt + np > 0) {
        ctx.ui.notify(`thesisfolio 研究提醒：${nt} 条观点待复查，${np} 条预测到期`, "warning");
      }
    } catch {
      /* 新库/无 python 环境时静默 */
    }
  });

  pi.on("before_agent_start", async (event, ctx) => {
    // 0.4.8-04：只注入简短索引（ID/标题/用户原话），正文按需用 research_query/
    // research_records_search 取；不重复注入大段背景，不给固定结论选项。
    if (event.messageType !== "user" || !event.prompt || event.prompt.trim().length < 2) return;
    try {
      const raw = await runResearch(ctx, ["context", "--question", event.prompt.trim(), "--limit", "5"], 20000);
      const data = JSON.parse(raw);
      const parts: string[] = [];
      const questions = Array.isArray(data.questions) ? data.questions : [];
      for (const q of questions.slice(0, 3)) {
        const j = (q.judgments || []).slice(-1)[0];
        parts.push(`- 记录 ${q.id} ${q.question}${j ? `；用户原话：${j.text}` : ""}`);
      }
      const theses = Array.isArray(data.theses) ? data.theses : [];
      for (const t of theses.slice(0, 3)) parts.push(`- 观点 ${t.id} ${t.title} [${t.status}]`);
      if (!parts.length) return;
      parts.push("需要原件/区间时再按 ID 检索；区分用户原话、模型推断与原始事实。");
      return {
        message: {
          customType: "thesisfolio-research",
          content: "【thesisfolio 已保存研究记录（索引）】\n" + parts.join("\n"),
          display: true,
        },
      };
    } catch {
      return;
    }
  });

  pi.registerTool({
    name: "research_context",
    label: "研究上下文",
    description: "Search the local thesisfolio research memory (research.db) for prior theses/events/evidence related to a question, symbol or topic. Call this BEFORE answering a new research idea.",
    parameters: Type.Object({
      question: Type.Optional(Type.String({ description: "用户的新问题或想法" })),
      symbol: Type.Optional(Type.String({ description: "标的代码，如 JM/RB/600519" })),
      topic: Type.Optional(Type.String({ description: "主题，如 焦煤/美联储/厄尔尼诺" })),
      limit: Type.Optional(Type.Integer({ minimum: 1, maximum: 50 })),
    }),
    async execute(_id, params, _s, _u, ctx) {
      const args = ["context"];
      if (params.question) args.push("--question", params.question);
      if (params.symbol) args.push("--symbol", params.symbol);
      if (params.topic) args.push("--topic", params.topic);
      if (params.limit) args.push("--limit", String(params.limit));
      return { content: [{ type: "text", text: await runResearch(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "research_search",
    label: "研究检索",
    description: "Full-text search research.db observations/events/theses/evidence by keyword, category, symbol or topic.",
    parameters: Type.Object({
      query: Type.String(),
      kind: Type.Optional(Type.String({ description: "observation/event/thesis/evidence，可逗号分隔" })),
      symbol: Type.Optional(Type.String()),
      topic: Type.Optional(Type.String()),
      limit: Type.Optional(Type.Integer({ minimum: 1, maximum: 100 })),
    }),
    async execute(_id, params, _s, _u, ctx) {
      const args = ["search", params.query];
      for (const k of String(params.kind || "").split(/[,，\s]+/).filter(Boolean)) {
        args.push("--kind", k);
      }
      if (params.symbol) args.push("--symbol", params.symbol);
      if (params.topic) args.push("--topic", params.topic);
      if (params.limit) args.push("--limit", String(params.limit));
      return { content: [{ type: "text", text: await runResearch(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "research_ingest",
    label: "录入研究信息",
    description: "Store an observation (news/announcement/macro/weather/market/position/fundamental/note) into research.db. Use event_title to group reprints of the same event.",
    parameters: Type.Object({
      title: Type.String(),
      content: Type.String(),
      kind: Type.Optional(Type.String({ description: "auto/news/announcement/macro/weather/market/position/fundamental/note", default: "auto" })),
      source: Type.Optional(Type.String()),
      url: Type.Optional(Type.String()),
      published_at: Type.Optional(Type.String()),
      occurred_at: Type.Optional(Type.String()),
      event_title: Type.Optional(Type.String({ description: "同一事件的规范标题；相同/相似标题合并为一个 event" })),
    }),
    async execute(_id, params, _s, _u, ctx) {
      const args = ["ingest", "--kind", params.kind || "auto", "--title", params.title, "--content", params.content];
      if (params.source) args.push("--source", params.source);
      if (params.url) args.push("--url", params.url);
      if (params.published_at) args.push("--published-at", params.published_at);
      if (params.occurred_at) args.push("--occurred-at", params.occurred_at);
      if (params.event_title) args.push("--event-title", params.event_title);
      return { content: [{ type: "text", text: await runResearch(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "research_thesis_create",
    label: "创建观点",
    description: "Create a versioned research thesis in research.db. Requires title and falsify_if (falsifiable condition). Always confirm with the user before creating/revising.",
    parameters: Type.Object({
      title: Type.String(),
      falsify_if: Type.String(),
      symbol: Type.Optional(Type.String()),
      topic: Type.Optional(Type.String()),
      direction: Type.Optional(Type.String({ description: "long/short/neutral" })),
      confidence: Type.Optional(Type.Number({ minimum: 0, maximum: 100 })),
      horizon: Type.Optional(Type.String()),
      reverse_if: Type.Optional(Type.String()),
      next_review_at: Type.Optional(Type.String()),
      question: Type.Optional(Type.String()),
      parent_id: Type.Optional(Type.String()),
    }),
    async execute(_id, params, _s, _u, ctx) {
      const args = ["thesis_create", "--title", params.title, "--falsify-if", params.falsify_if];
      const map: [string, any, string][] = [
        ["symbol", params.symbol, "--symbol"], ["topic", params.topic, "--topic"],
        ["direction", params.direction, "--direction"], ["confidence", params.confidence, "--confidence"],
        ["horizon", params.horizon, "--horizon"], ["reverse_if", params.reverse_if, "--reverse-if"],
        ["next_review_at", params.next_review_at, "--next-review-at"], ["question", params.question, "--question"],
        ["parent_id", params.parent_id, "--parent-id"],
      ];
      for (const [, v, flag] of map) if (v !== undefined && v !== null && v !== "") args.push(flag, String(v));
      return { content: [{ type: "text", text: await runResearch(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "research_thesis_update",
    label: "修订观点",
    description: "Append a new version of an existing thesis (old versions are never overwritten). Requires reason. Ask the user to confirm before revising.",
    parameters: Type.Object({
      id: Type.String(),
      reason: Type.String(),
      title: Type.Optional(Type.String()),
      direction: Type.Optional(Type.String()),
      confidence: Type.Optional(Type.Number({ minimum: 0, maximum: 100 })),
      status: Type.Optional(Type.String()),
      falsify_if: Type.Optional(Type.String()),
      reverse_if: Type.Optional(Type.String()),
      next_review_at: Type.Optional(Type.String()),
      horizon: Type.Optional(Type.String()),
    }),
    async execute(_id, params, _s, _u, ctx) {
      const args = ["thesis_revise", "--id", params.id, "--reason", params.reason];
      const map: [string, any, string][] = [
        ["title", params.title, "--title"], ["direction", params.direction, "--direction"],
        ["confidence", params.confidence, "--confidence"], ["status", params.status, "--status"],
        ["falsify_if", params.falsify_if, "--falsify-if"], ["reverse_if", params.reverse_if, "--reverse-if"],
        ["next_review_at", params.next_review_at, "--next-review-at"], ["horizon", params.horizon, "--horizon"],
      ];
      for (const [, v, flag] of map) if (v !== undefined && v !== null && v !== "") args.push(flag, String(v));
      return { content: [{ type: "text", text: await runResearch(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "research_evidence_add",
    label: "添加证据",
    description: "Attach evidence (support/oppose/alternative) to a thesis or event. Content is snapshotted into research/raw with sha256.",
    parameters: Type.Object({
      stance: Type.String({ description: "support/oppose/alternative" }),
      title: Type.String(),
      thesis_id: Type.Optional(Type.String()),
      event_id: Type.Optional(Type.String()),
      url: Type.Optional(Type.String()),
      excerpt: Type.Optional(Type.String()),
      content: Type.Optional(Type.String()),
      published_at: Type.Optional(Type.String()),
    }),
    async execute(_id, params, _s, _u, ctx) {
      const args = ["evidence_add", "--stance", params.stance, "--title", params.title];
      if (params.thesis_id) args.push("--thesis", params.thesis_id);
      if (params.event_id) args.push("--event-id", params.event_id);
      if (params.url) args.push("--url", params.url);
      if (params.excerpt) args.push("--excerpt", params.excerpt);
      if (params.content) args.push("--content", params.content);
      if (params.published_at) args.push("--published-at", params.published_at);
      return { content: [{ type: "text", text: await runResearch(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "research_prediction_add",
    label: "添加预测",
    description: "Freeze a settleable prediction (baseline, direction, probability, target range, expiry, settlement rule). Only predictions the user explicitly asks to record count as user predictions (submitted_by_user=true with the user's own statement); model speculation is recorded as origin=model and excluded from trusted stats/calibration.",
    parameters: Type.Object({
      thesis_id: Type.Optional(Type.String()),
      symbol: Type.String(),
      direction: Type.String({ description: "long/short/neutral" }),
      expiry: Type.String(),
      interval: Type.Optional(Type.String({ description: "d/1m/5m... 默认 d" })),
      target_low: Type.Optional(Type.Number()),
      target_high: Type.Optional(Type.Number()),
      baseline_price: Type.Optional(Type.Number()),
      baseline_at: Type.Optional(Type.String()),
      settlement_rule: Type.Optional(Type.String()),
      statement: Type.Optional(Type.String({ description: "判断原话（用户明确提交时填用户原话）" })),
      probability: Type.Optional(Type.Number({ description: "方向事件明确概率 0-1（校准用）" })),
      submitted_by_user: Type.Optional(Type.Boolean({ description: "仅用户明确要求记录该可检验判断时为 true" })),
    }),
    async execute(_id, params, _s, _u, ctx) {
      const args = ["prediction_add", "--symbol", params.symbol,
        "--direction", params.direction, "--expiry", params.expiry,
        "--origin", params.submitted_by_user ? "user" : "model"];
      if (params.thesis_id) args.push("--thesis", params.thesis_id);
      const map: [any, string][] = [
        [params.interval, "--interval"], [params.target_low, "--target-low"], [params.target_high, "--target-high"],
        [params.baseline_price, "--baseline-price"], [params.baseline_at, "--baseline-at"],
        [params.settlement_rule, "--settlement-rule"], [params.statement, "--statement"],
        [params.probability, "--probability"],
      ];
      for (const [v, flag] of map) if (v !== undefined && v !== null && v !== "") args.push(flag, String(v));
      return { content: [{ type: "text", text: await runResearch(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "research_due",
    label: "到期复查",
    description: "List active theses due for review and open predictions past expiry.",
    parameters: Type.Object({ now: Type.Optional(Type.String()) }),
    async execute(_id, params, _s, _u, ctx) {
      const args = ["due"];
      if (params.now) args.push("--now", params.now);
      return { content: [{ type: "text", text: await runResearch(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "research_thesis_list",
    label: "观点列表",
    description: "List theses from research.db, optionally filtered by status/symbol/topic.",
    parameters: Type.Object({
      status: Type.Optional(Type.String()),
      symbol: Type.Optional(Type.String()),
      topic: Type.Optional(Type.String()),
    }),
    async execute(_id, params, _s, _u, ctx) {
      const args = ["thesis_list"];
      if (params.status) args.push("--status", params.status);
      if (params.symbol) args.push("--symbol", params.symbol);
      if (params.topic) args.push("--topic", params.topic);
      return { content: [{ type: "text", text: await runResearch(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "research_thesis_link",
    label: "关联父子观点",
    description: "Link a thesis to a parent thesis (or clear parent with empty parent_id), versioned with reason.",
    parameters: Type.Object({
      id: Type.String(),
      parent_id: Type.Optional(Type.String()),
      reason: Type.Optional(Type.String()),
    }),
    async execute(_id, params, _s, _u, ctx) {
      const args = ["thesis_link", "--id", params.id];
      if (params.parent_id) args.push("--parent-id", params.parent_id);
      if (params.reason) args.push("--reason", params.reason);
      return { content: [{ type: "text", text: await runResearch(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "research_link_add",
    label: "添加关联",
    description: "Add a free-form typed link between thesis/event/evidence/topic/run/asset.",
    parameters: Type.Object({
      from_type: Type.String(), from_id: Type.String(),
      to_type: Type.String(), to_id: Type.String(),
      relation: Type.String(), note: Type.Optional(Type.String()),
    }),
    async execute(_id, params, _s, _u, ctx) {
      const args = ["link_add", "--from-type", params.from_type, "--from-id", params.from_id,
        "--to-type", params.to_type, "--to-id", params.to_id, "--relation", params.relation];
      if (params.note) args.push("--note", params.note);
      return { content: [{ type: "text", text: await runResearch(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "research_experiment_create",
    label: "记录研究实验",
    description: "Record a research experiment/run in research.db. Fields are light and model-led: spec/result are free JSON strings; data manifest/fingerprint can be attached. No fixed template.",
    parameters: Type.Object({
      name: Type.String(),
      thesis_id: Type.Optional(Type.String()),
      goal: Type.Optional(Type.String()),
      variant: Type.Optional(Type.String()),
      spec: Type.Optional(Type.String({ description: "自由 JSON 字符串（模型自行决定内容）" })),
      status: Type.Optional(Type.String()),
      command: Type.Optional(Type.String()),
      config_path: Type.Optional(Type.String()),
      data_manifest: Type.Optional(Type.String({ description: "数据 manifest JSON 字符串（可选）" })),
      data_fingerprint: Type.Optional(Type.String()),
      result: Type.Optional(Type.String({ description: "结果 JSON 字符串（可选）" })),
      artifact_path: Type.Optional(Type.String()),
    }),
    async execute(_id, params, _s, _u, ctx) {
      const args = ["experiment_create", "--name", params.name];
      for (const [v, flag] of [
        [params.thesis_id, "--thesis"], [params.goal, "--goal"], [params.variant, "--variant"],
        [params.spec, "--spec"], [params.status, "--status"], [params.command, "--command"],
        [params.config_path, "--config-path"], [params.data_manifest, "--data-manifest"],
        [params.data_fingerprint, "--data-fingerprint"], [params.result, "--result"],
        [params.artifact_path, "--artifact-path"],
      ] as [any, string][]) if (v !== undefined && v !== null && v !== "") args.push(flag, String(v));
      return { content: [{ type: "text", text: await runResearch(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "research_experiment_update",
    label: "更新研究实验",
    description: "Update a recorded experiment's status/result/artifact/spec.",
    parameters: Type.Object({
      id: Type.String(),
      status: Type.Optional(Type.String()),
      result: Type.Optional(Type.String()),
      artifact_path: Type.Optional(Type.String()),
      spec: Type.Optional(Type.String()),
      goal: Type.Optional(Type.String()),
    }),
    async execute(_id, params, _s, _u, ctx) {
      const args = ["experiment_update", "--id", params.id];
      for (const [v, flag] of [
        [params.status, "--status"], [params.result, "--result"], [params.artifact_path, "--artifact-path"],
        [params.spec, "--spec"], [params.goal, "--goal"],
      ] as [any, string][]) if (v !== undefined && v !== null && v !== "") args.push(flag, String(v));
      return { content: [{ type: "text", text: await runResearch(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "research_experiment_list",
    label: "实验列表",
    description: "List recorded experiments, optionally filtered by thesis/status.",
    parameters: Type.Object({ thesis_id: Type.Optional(Type.String()), status: Type.Optional(Type.String()) }),
    async execute(_id, params, _s, _u, ctx) {
      const args = ["experiment_list"];
      if (params.thesis_id) args.push("--thesis", params.thesis_id);
      if (params.status) args.push("--status", params.status);
      return { content: [{ type: "text", text: await runResearch(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "research_experiment_compare",
    label: "比较实验",
    description: "Compare recorded experiments side by side by IDs.",
    parameters: Type.Object({ ids: Type.Array(Type.String(), { minItems: 1 }) }),
    async execute(_id, params, _s, _u, ctx) {
      return { content: [{ type: "text", text: await runResearch(ctx, ["experiment_compare", ...params.ids]) }] };
    },
  });

  pi.registerTool({
    name: "research_decision_add",
    label: "记录决策",
    description: "Record a free-form decision/judgment (optional thesis/opportunity, free role/stage/actor, choice, reason). Any number/roles allowed.",
    parameters: Type.Object({
      thesis_id: Type.Optional(Type.String()),
      opportunity_id: Type.Optional(Type.String()),
      role: Type.Optional(Type.String()),
      stage: Type.Optional(Type.String()),
      actor: Type.Optional(Type.String()),
      choice: Type.Optional(Type.String()),
      reason: Type.Optional(Type.String()),
      decided_at: Type.Optional(Type.String()),
    }),
    async execute(_id, params, _s, _u, ctx) {
      const args = ["decision_add"];
      for (const [v, flag] of [
        [params.thesis_id, "--thesis"], [params.opportunity_id, "--opportunity"], [params.role, "--role"],
        [params.stage, "--stage"], [params.actor, "--actor"], [params.choice, "--choice"],
        [params.reason, "--reason"], [params.decided_at, "--decided-at"],
      ] as [any, string][]) if (v !== undefined && v !== null && v !== "") args.push(flag, String(v));
      return { content: [{ type: "text", text: await runResearch(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "research_stats",
    label: "原始统计",
    description: "Return explainable prediction statistics: only user-submitted, verified predictions count; samples carry statement/probability/frozen groups/provenance, excluded lists every skipped sample with its reason, calibration covers explicit-probability decidable samples only, and small samples return raw records with limitations instead of an affirmative conclusion. Review suggestions require user adoption before they enter the user's judgments.",
    parameters: Type.Object({}),
    async execute(_id, _p, _s, _u, ctx) {
      return { content: [{ type: "text", text: await runResearch(ctx, ["stats"]) }] };
    },
  });

  pi.registerTool({
    name: "research_record",
    label: "统一记录",
    description: "Universal write primitive record(kind, payload). kind: observation/event/event_update/thesis/thesis_revise/evidence/prediction/decision/run/experiment/experiment_update/outcome/opportunity/link/monitor/question/judgment. Per-kind schema validation is enforced in Python; record(outcome) is always manual/unverified and cannot mark an outcome verified; old tools stay compatible.",
    parameters: Type.Object({
      kind: Type.String(),
      payload: Type.String({ description: "JSON object string for the kind" }),
    }),
    async execute(_id, params, _s, _u, ctx) {
      return { content: [{ type: "text", text: await runResearch(ctx, ["record", "--kind", params.kind, "--payload", params.payload]) }] };
    },
  });

  pi.registerTool({
    name: "research_judgment_save",
    label: "记下判断",
    description: "Save the user's exact judgment wording (记下这句话) under a research question, appending a new version. No form, falsify_if or prediction required. Only when the user asks to record it.",
    parameters: Type.Object({
      text: Type.String({ description: "用户判断原话" }),
      question_id: Type.Optional(Type.String({ description: "已有研究问题 ID（Q-…），没有则新建问题" })),
      question: Type.Optional(Type.String()),
      symbol: Type.Optional(Type.String()),
      topic: Type.Optional(Type.String()),
    }),
    async execute(_id, params, _s, _u, ctx) {
      const args = ["judgment_save", "--text", params.text];
      if (params.question_id) args.push("--question-id", params.question_id);
      if (params.question) args.push("--question", params.question);
      if (params.symbol) args.push("--symbol", params.symbol);
      if (params.topic) args.push("--topic", params.topic);
      return { content: [{ type: "text", text: await runResearch(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "research_records_search",
    label: "查找研究记录",
    description: "Find saved research records by keyword/symbol/topic/date and reopen the original wording, frozen citations and price range. Use after switching session or model; private attachments are not auto-attached.",
    parameters: Type.Object({
      keyword: Type.Optional(Type.String()),
      symbol: Type.Optional(Type.String()),
      topic: Type.Optional(Type.String()),
      start: Type.Optional(Type.String()),
      end: Type.Optional(Type.String()),
      limit: Type.Optional(Type.Integer({ minimum: 1, maximum: 50 })),
    }),
    async execute(_id, params, _s, _u, ctx) {
      const args = ["records_search"];
      if (params.keyword) args.push("--keyword", params.keyword);
      if (params.symbol) args.push("--symbol", params.symbol);
      if (params.topic) args.push("--topic", params.topic);
      if (params.start) args.push("--start", params.start);
      if (params.end) args.push("--end", params.end);
      if (params.limit) args.push("--limit", String(params.limit));
      return { content: [{ type: "text", text: await runResearch(ctx, args) }] };
    },
  });

  pi.registerTool({
    name: "research_query",
    label: "统一检索",
    description: "Universal query primitive query(text, filters). Returns search results, or a Research Brief with brief=true (equivalent to old context). Filters: kinds/symbol/topic/status/start/end.",
    parameters: Type.Object({
      text: Type.Optional(Type.String()),
      kinds: Type.Optional(Type.Array(Type.String(), { description: "observation/event/thesis/evidence/run/decision/opportunity" })),
      symbol: Type.Optional(Type.String()),
      topic: Type.Optional(Type.String()),
      status: Type.Optional(Type.String()),
      start: Type.Optional(Type.String()),
      end: Type.Optional(Type.String()),
      limit: Type.Optional(Type.Integer({ minimum: 1, maximum: 200 })),
      brief: Type.Optional(Type.Boolean()),
    }),
    async execute(_id, params, _s, _u, ctx) {
      const args = ["query"];
      if (params.text) args.push(params.text);
      for (const k of params.kinds || []) args.push("--kind", k);
      if (params.symbol) args.push("--symbol", params.symbol);
      if (params.topic) args.push("--topic", params.topic);
      if (params.status) args.push("--status", params.status);
      if (params.start) args.push("--start", params.start);
      if (params.end) args.push("--end", params.end);
      if (params.limit) args.push("--limit", String(params.limit));
      if (params.brief) args.push("--brief");
      return { content: [{ type: "text", text: await runResearch(ctx, args) }] };
    },
  });
}
