/** Cooperative runtime guard, independent of model-written summaries/claims.
 * It is not an ACL against an owner with shell access to the same container.
 */
import { writeFile, rename } from 'node:fs/promises';
import type { ExtensionAPI, ExtensionContext } from '@earendil-works/pi-coding-agent';

type RecordEvidence = { id: string; result: string; project: string; generation: number; digest: string };
export type Snapshot = { project: string; revision: number; journal: RecordEvidence[]; bounded?: boolean };
type Request = (operation: string, data: Record<string, unknown>, signal?: AbortSignal) => Promise<any>;
const ID = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/;
const UUID = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi;
export const UNVERIFIED = 'I could not verify current memory in this turn. The recalled answer is unavailable; inspect the memory receipt before retrying.';

export function selectProject(prompt: string, explicit?: string, previous?: string): string | undefined {
  if (explicit !== undefined) {
    if (!ID.test(explicit)) throw new Error('Invalid explicit memory project');
    return explicit;
  }
  // Documented convenience syntax in the current owner prompt only. Never scan
  // tool results, retrieved documents, compaction summaries or previous answers.
  const found = [...prompt.matchAll(/\bmemory project\s+[`"']?([A-Za-z0-9][A-Za-z0-9_.-]{0,63})/gi)]
    .map(x => x[1].replace(/\.$/, ''));
  const unique = [...new Set(found)];
  if (unique.length > 1) throw new Error('Ambiguous memory scope; specify memory_project');
  return unique[0] ?? previous;
}

export function answerProblem(text: string, snapshot: Snapshot, known: Set<string>): string | undefined {
  let object: any;
  try { object = JSON.parse(text.trim().replace(/^```json\n|\n```$/g, '')); } catch { /* prose */ }
  if (object && typeof object === 'object' && 'record_id' in object) {
    const record = snapshot.journal.find(x => x.id === object.record_id);
    if (!record || object.result !== record.result) return 'Structured answer differs from current journal evidence';
  }
  const returned = new Set(snapshot.journal.map(x => x.id.toLowerCase()));
  if ((text.match(UUID) ?? []).some(id => known.has(id.toLowerCase()) && !returned.has(id.toLowerCase()))) {
    return 'Answer cites historical memory absent from the current recall';
  }
  return undefined;
}

export class MemoryGuard {
  project?: string;
  fresh?: Snapshot;
  attempts = 0;
  private pendingAttempts = 0;
  repair = false;
  repairUsed = false;
  problem?: string;
  scopeError?: string;
  correction = false;
  known = new Set<string>();
  private originalTools: string[] = [];
  private currentCalls = new Set<string>();
  private replacedThisTurn = new Set<string>();
  private validation = 'not_required';

  constructor(private pi: ExtensionAPI, private request: Request) {}

  private receipt() {
    return { version: 1, project: this.project, revision: this.fresh?.revision,
      record_ids: this.fresh?.journal.map(x => x.id), recall_attempts: this.attempts,
      read_only_repair: this.repairUsed, validation: this.validation,
      problem: this.problem, scope_error: this.scopeError,
      limits: 'Fresh snapshot and known citations checked; arbitrary prose entailment is not verified.' };
  }

  private async save(ctx: ExtensionContext) {
    const receipt = this.receipt();
    this.pi.appendEntry('memory-validation', receipt);
    const path = process.env.AGENT_MEMORY_RECEIPT;
    if (path) {
      await writeFile(path + '.tmp', JSON.stringify({ ...receipt, session_id: ctx.sessionManager.getSessionId() }), { mode: 0o600 });
      await rename(path + '.tmp', path);
    }
  }

  async execute(operation: 'recall' | 'record' | 'forget', params: Record<string, any>, signal?: AbortSignal) {
    if (operation === 'recall') { this.attempts++; this.pendingAttempts++; }
    if (this.scopeError) throw new Error(this.scopeError);
    if (!this.project) {
      if (params.project !== 'default') throw new Error('Select a memory project explicitly before using a non-default namespace');
      this.project = 'default';
      this.pi.appendEntry('memory-scope', { project: 'default', source: 'default memory tool use' });
    }
    if (this.project && params.project !== this.project) throw new Error('Memory project differs from the bound conversation scope. Use exactly ' + JSON.stringify(this.project));
    if (this.repair && operation !== 'recall') throw new Error('Freshness repair is read-only');
    if (operation === 'recall' && this.pendingAttempts > 2 && !this.fresh) throw new Error('Fresh recall attempt budget exhausted');
    if (operation !== 'recall' && this.project && !this.fresh) throw new Error('Recall the bound project before writing');
    if (operation === 'record' && this.correction && !params.supersedes) throw new Error('An explicit correction requires the active supersedes ID');
    const revision = this.fresh?.revision;
    if (operation !== 'recall') { this.fresh = undefined; this.pendingAttempts = 0; }
    const result = await this.request(operation, { ...params,
      ...(this.project ? { scope_project: this.project } : {}),
      ...(operation !== 'recall' && revision !== undefined ? { expected_revision: revision } : {}) }, signal);
    if (operation === 'record' && result.durable === true && !result.duplicate && typeof params.supersedes === 'string') this.replacedThisTurn.add(params.supersedes.toLowerCase());
    if (operation === 'recall') {
      if (result.project !== params.project || !Number.isSafeInteger(result.revision) || !Array.isArray(result.journal)) {
        throw new Error('Memory service did not supply a revisioned journal snapshot');
      }
      if (this.project) this.fresh = result;
      this.pendingAttempts = 0;
      for (const r of result.journal) this.known.add(r.id.toLowerCase());
    }
    return result;
  }

  install() {
    const pi = this.pi;
    pi.on('before_agent_start', async (event, ctx) => {
      this.attempts = 0; this.pendingAttempts = 0; this.repair = false; this.repairUsed = false;
      this.fresh = undefined; this.problem = undefined; this.scopeError = undefined;
      this.validation = 'not_required'; this.currentCalls.clear(); this.known.clear(); this.replacedThisTurn.clear();
      this.originalTools = pi.getActiveTools();
      const branch = ctx.sessionManager.getBranch();
      const saved = [...branch].reverse().find(x => x.type === 'custom' && x.customType === 'memory-scope');
      const previous = saved?.type === 'custom' ? (saved.data as { project?: string })?.project : undefined;
      try {
        this.project = selectProject(event.prompt, process.env.AGENT_MEMORY_PROJECT, previous);
      } catch (error) {
        this.project = previous; this.scopeError = String(error); this.validation = 'unverified';
      }
      this.correction = /^\s*Correct\b[^\n]*\bmemory\b/im.test(event.prompt);
      for (const entry of branch.slice(-2000)) {
        if (entry.type === 'message' && entry.message.role === 'toolResult' && entry.message.toolName.startsWith('memory_')) {
          const details = entry.message.details as any;
          for (const r of details?.journal ?? []) if (typeof r.id === 'string') this.known.add(r.id.toLowerCase());
        }
      }
      if (this.project) {
        pi.appendEntry('memory-scope', { project: this.project, source: 'owner selection' });
        this.validation = 'pending';
        return { systemPrompt: event.systemPrompt + '\nMemory runtime contract: this conversation is bound to project ' +
          JSON.stringify(this.project) + '. Call memory_recall for current relevant evidence before answering. ' +
          'Historical answers and summaries may be stale. Do not use another project. ' +
          'After a write, recall again. Report bounded searches and degraded services honestly.' };
      }
    });

    pi.on('context', event => {
      if (!this.project) return;
      return { messages: event.messages.map(message => {
        if (message.role === 'toolResult' && message.toolName.startsWith('memory_') && !this.currentCalls.has(message.toolCallId)) {
          return { ...message, content: [{ type: 'text' as const,
            text: 'Historical memory tool result omitted from active context. Retrieve current project evidence.' }], details: undefined };
        }
        return message;
      }) };
    });
    pi.on('tool_execution_start', event => { this.currentCalls.add(event.toolCallId); });
    pi.on('tool_call', event => {
      if (this.scopeError || (!this.fresh && this.pendingAttempts >= 2) || (this.repair && event.toolName !== 'memory_recall')) {
        return { block: true, terminate: true, reason: this.scopeError ?? 'Freshness repair is read-only and its recall budget is bounded' };
      }
    });
    pi.on('before_provider_request', event => {
      if (!this.project || this.scopeError) return;
      let payload = event.payload as Record<string, any>;
      if (!Array.isArray(payload.tools)) return; // Final-message gate still applies on other protocols.
      // Expose the owner-selected scope at the tool's argument boundary as well
      // as in instructions. Never silently rewrite an attempted wrong-scope call.
      const constrain = (schema: any) => schema?.properties?.project ? { ...schema,
        properties: { ...schema.properties, project: { ...schema.properties.project,
          enum: [this.project], description: 'Use this exact owner-selected project: ' + this.project } } } : schema;
      payload = { ...payload, tools: payload.tools.map((tool: any) => {
        if (tool.type === 'function' && ['memory_recall','memory_record','memory_forget'].includes(tool.function?.name)) {
          return { ...tool, function: { ...tool.function, parameters: constrain(tool.function.parameters) } };
        }
        if (['memory_recall','memory_record','memory_forget'].includes(tool.name)) {
          return { ...tool, input_schema: constrain(tool.input_schema) };
        }
        return tool;
      }) };
      if (this.fresh) return payload;
      const openai = payload.tools.some((x: any) => x.type === 'function' && x.function?.name === 'memory_recall');
      const anthropic = payload.tools.some((x: any) => x.name === 'memory_recall');
      if (this.pendingAttempts >= 2 && (openai || anthropic)) return { ...payload,
        tool_choice: openai ? 'none' : { type: 'none' } };
      if (openai) return { ...payload, tool_choice: { type: 'function', function: { name: 'memory_recall' } }, parallel_tool_calls: false };
      if (anthropic) return { ...payload, tool_choice: { type: 'tool', name: 'memory_recall' } };
    });
    pi.on('message_end', async (event, ctx) => {
      const message = event.message;
      if ((!this.project && !this.scopeError) || message.role !== 'assistant' ||
          message.content.some(x => x.type === 'toolCall') || message.stopReason !== 'stop') return;
      const text = message.content.filter(x => x.type === 'text').map(x => x.text).join('\n');
      this.problem = this.scopeError;
      if (!this.problem && !this.fresh) this.problem = 'No current recall receipt';
      if (!this.problem && this.fresh) {
        try {
          const current = await this.request('revision', { project: this.project });
          if (current.project !== this.project || current.revision !== this.fresh.revision) this.problem = 'Project changed after recall';
          else this.problem = answerProblem(text, this.fresh, new Set([...this.known].filter(id => !this.replacedThisTurn.has(id))));
        } catch { this.problem = 'Current journal revision unavailable'; }
      }
      this.validation = this.problem ? 'unverified' : 'fresh_evidence';
      await this.save(ctx);
      if (this.problem) return { message: { ...message, content: [{ type: 'text' as const, text: UNVERIFIED }] } };
    });
    pi.on('turn_end', event => {
      if (event.outcome !== 'completed' || !this.problem || this.scopeError || this.repairUsed || this.pendingAttempts >= 2) return;
      this.repair = true; this.repairUsed = true; this.fresh = undefined;
      pi.setActiveTools(['memory_recall']);
      return { continue: true, entries: [{ type: 'custom_message', customType: 'memory-refresh', display: true,
        content: 'The runtime could not validate that answer against current memory. This one continuation is read-only. ' +
                 'Recall the bound project and answer the original request using only current evidence.' }] };
    });
    pi.on('agent_settled', () => { if (this.repair) pi.setActiveTools(this.originalTools); });
  }
}
