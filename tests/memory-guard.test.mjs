// Run after compiling extensions: node --test tests/memory-guard.test.mjs
// AGENT_TEST_COMPILED selects a temporary build directory, never deployed code.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { pathToFileURL } from 'node:url';
import { resolve } from 'node:path';
const { MemoryGuard, selectProject, UNVERIFIED } = await import(pathToFileURL(resolve(
  process.env.AGENT_TEST_COMPILED ?? 'private/test-extensions', 'lib/memory-guard.js')).href);
const old = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa';
const current = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb';
const snapshot = (id = current, revision = 2) => ({ project:'demo', revision,
  journal:[{id,result:id === current ? 'new' : 'old',project:'demo',generation:1,digest:'synthetic'}] });
const answer = text => ({ message:{role:'assistant',stopReason:'stop',content:[{type:'text',text}]} });

function harness(request = async (op) => op === 'revision' ? {project:'demo',revision:2} : snapshot(), branch = []) {
  const handlers = {}; const entries = []; let active = ['read','write','bash','memory_recall','memory_record'];
  const pi = { on:(name,fn) => {handlers[name]=fn;}, appendEntry:(type,data)=>entries.push({type,data}),
    getActiveTools:()=>active, setActiveTools:names=>{active=names;} };
  const ctx = { sessionManager:{getBranch:()=>branch,getSessionId:()=> 'synthetic-session'} };
  const guard = new MemoryGuard(pi,request); guard.install();
  return { guard,entries,ctx,fire:(name,event)=>handlers[name]?.(event,ctx),tools:()=>active };
}
const begin = h => h.fire('before_agent_start',{prompt:'Recall fixture in memory project demo.',systemPrompt:'Identity'});
const recall = h => h.guard.execute('recall',{project:'demo',query:'fixture'});
const openai = {payload:{tools:[{type:'function',function:{name:'memory_recall'}}]}};

test('explicit scope overrides shorthand; conflicting shorthand is rejected',()=>{
  assert.equal(selectProject('memory project first; memory project second','demo'),'demo');
  assert.throws(()=>selectProject('memory project first; memory project second'));
  assert.throws(()=>selectProject('', '../wrong'));
  assert.equal(selectProject('memory project `demo`.'), 'demo');
});
test('scope survives compacted context and requires a new retrieval',async()=>{
  const h=harness(undefined,[{type:'custom',customType:'memory-scope',data:{project:'demo'}}]);
  await h.fire('before_agent_start',{prompt:'What is the current value?',systemPrompt:'Identity'});
  assert.equal(h.guard.project,'demo');
  assert.equal(h.fire('before_provider_request',openai).tool_choice.function.name,'memory_recall');
  await recall(h);
  assert.equal(h.fire('before_provider_request',openai).tool_choice,undefined);
});
test('wrong-project write is rejected before any HTTP request',async()=>{
  let calls=0;const h=harness(async()=>{calls++;return snapshot();});await begin(h);
  await assert.rejects(h.guard.execute('record',{project:'other',result:'bad'}),/Use exactly "demo"/);
  assert.equal(calls,0);
});
test('mutation carries scope and expected revision, then invalidates the read',async()=>{
  let write;const h=harness(async(op,data)=>{if(op==='record'){write=data;return{id:current};}return snapshot();});
  await begin(h);await recall(h);await h.guard.execute('record',{project:'demo',result:'changed'});
  assert.equal(write.scope_project,'demo');assert.equal(write.expected_revision,2);
  assert.equal(h.fire('before_provider_request',openai).tool_choice.function.name,'memory_recall');
  await assert.rejects(h.guard.execute('record',{project:'demo'}),/Recall/);
  await recall(h);await h.guard.execute('record',{project:'demo',result:'third'});await recall(h);
  assert.equal(h.guard.attempts,3); // Successful sequential work is not capped at two reads.
});
test('explicit correction cannot silently append without supersedes',async()=>{
  const h=harness();await h.fire('before_agent_start',{prompt:'Correct existing memory in memory project demo.',systemPrompt:''});
  await recall(h);await assert.rejects(h.guard.execute('record',{project:'demo',result:'new'}),/supersedes/);
});
test('stale structured answer is withheld; one continuation is read-only',async()=>{
  const h=harness();await begin(h);await recall(h);
  const replaced=await h.fire('message_end',answer(JSON.stringify({record_id:old,result:'old'})));
  assert.equal(replaced.message.content[0].text,UNVERIFIED);
  const continuation=h.fire('turn_end',{outcome:'completed'});
  assert.equal(continuation.continue,true);assert.deepEqual(h.tools(),['memory_recall']);
  assert.equal(h.fire('tool_call',{toolName:'bash'}).block,true);
  await assert.rejects(h.guard.execute('record',{project:'demo'}),/read-only/);
  await recall(h);
  const good=await h.fire('message_end',answer(JSON.stringify({record_id:current,result:'new'})));
  assert.equal(good,undefined);
  assert.equal(h.entries.at(-1).data.validation,'fresh_evidence');
});
test('failed bounded repair cannot loop or restore write access before settlement',async()=>{
  const h=harness();await begin(h);await recall(h);
  await h.fire('message_end',answer(JSON.stringify({record_id:old,result:'old'})));
  h.fire('turn_end',{outcome:'completed'});await recall(h);
  await h.fire('message_end',answer(JSON.stringify({record_id:old,result:'old'})));
  assert.equal(h.fire('turn_end',{outcome:'completed'}),undefined);
  assert.deepEqual(h.tools(),['memory_recall']);h.fire('agent_settled',{});
  assert(h.tools().includes('write'));
});
test('journal changes after retrieval invalidate final acceptance',async()=>{
  const h=harness(async op=>op==='revision'?{project:'demo',revision:3}:snapshot());
  await begin(h);await recall(h);
  assert.equal((await h.fire('message_end',answer(JSON.stringify({record_id:current,result:'new'})))).message.content[0].text,UNVERIFIED);
});
test('unavailable journal fails explicitly after bounded read attempts',async()=>{
  const h=harness(async()=>{throw new Error('unavailable');});await begin(h);
  await assert.rejects(recall(h));await assert.rejects(recall(h));
  assert.equal(h.fire('before_provider_request',openai).tool_choice,'none');
  assert.equal((await h.fire('message_end',answer('I remember old'))).message.content[0].text,UNVERIFIED);
  assert.equal(h.fire('turn_end',{outcome:'completed'}),undefined);
});
test('unknown provider still cannot pass without a current receipt',async()=>{
  const h=harness();await begin(h);
  assert.equal(h.fire('before_provider_request',{payload:{}}),undefined);
  assert.equal((await h.fire('message_end',answer('new'))).message.content[0].text,UNVERIFIED);
});
test('context omits historical memory bodies while keeping current tool evidence',async()=>{
  const h=harness();await begin(h);h.fire('tool_execution_start',{toolCallId:'new'});
  const messages=['old','new'].map(id=>({role:'toolResult',toolName:'memory_recall',toolCallId:id,content:[{type:'text',text:id}]}));
  const result=h.fire('context',{messages}).messages;
  assert.match(result[0].content[0].text,/Historical/);assert.equal(result[1].content[0].text,'new');
});
test('scope errors block tool execution and return an unverified response',async()=>{
  const h=harness();await h.fire('before_agent_start',{prompt:'memory project first; memory project second',systemPrompt:''});
  assert.equal(h.fire('tool_call',{toolName:'memory_record'}).block,true);
  assert.equal((await h.fire('message_end',answer('done'))).message.content[0].text,UNVERIFIED);
  assert.equal(h.fire('turn_end',{outcome:'completed'}),undefined);
});
test('ordinary unbound file tasks do not acquire forced memory calls',async()=>{
  const h=harness();await h.fire('before_agent_start',{prompt:'Create a file',systemPrompt:''});
  assert.equal(h.fire('before_provider_request',openai),undefined);
  assert.equal(await h.fire('message_end',answer('done')),undefined);
});
test('first default memory use binds the session; model-selected non-default scope is refused',async()=>{
  let requests=0;const h=harness(async()=>{requests++;return{project:'default',revision:0,journal:[]};});
  await h.fire('before_agent_start',{prompt:'Remember this later',systemPrompt:''});
  await assert.rejects(h.guard.execute('record',{project:'invented'}),/explicitly/);
  assert.equal(requests,0);
  await assert.rejects(h.guard.execute('record',{project:'default'}),/Recall/);
  assert.equal(h.guard.project,'default');
  await h.guard.execute('recall',{project:'default',query:''});
  assert.equal(h.entries.find(e=>e.type==='memory-scope').data.project,'default');
});
test('exhausted recall disables tool selection without sending an invalid empty tools list',async()=>{
  const h=harness(async()=>{throw new Error('unavailable');});await begin(h);
  await assert.rejects(recall(h));await assert.rejects(recall(h));
  const payload=h.fire('before_provider_request',openai);
  assert.equal(payload.tool_choice,'none');assert.equal(payload.tools.length,1);
  assert.equal(h.fire('tool_call',{toolName:'bash'}).block,true);
});
test('a correction can mention its replaced record without being mistaken for stale recall',async()=>{
  const h=harness(async op=>op==='record'?{id:current,durable:true}:op==='revision'?{project:'demo',revision:2}:snapshot());
  await begin(h);await recall(h);
  await h.guard.execute('record',{project:'demo',result:'new',supersedes:old});await recall(h);
  h.guard.known.add(old);
  assert.equal(await h.fire('message_end',answer(`Replaced ${old} with ${current}; the new result is new.`)),undefined);
  assert.equal(h.entries.at(-1).data.validation,'fresh_evidence');
});
test('tool schemas expose the exact bound scope before and after recall without changing other tools',async()=>{
  const h=harness();await begin(h);
  const schema={type:'object',properties:{project:{type:'string'},query:{type:'string'}}};
  const tools=['memory_recall','memory_record','memory_forget','other'].map(name=>({type:'function',function:{name,parameters:schema}}));
  const constrained=h.fire('before_provider_request',{payload:{tools}});
  for (const tool of constrained.tools.slice(0,3)) assert.deepEqual(tool.function.parameters.properties.project.enum,['demo']);
  assert.equal(constrained.tools[3],tools[3]);assert.equal(schema.properties.project.enum,undefined);
  await assert.rejects(h.guard.execute('recall',{project:'dem',query:''}),/Use exactly "demo"/);
  await recall(h);
  const after=h.fire('before_provider_request',{payload:{tools}});
  assert.equal(after.tool_choice,undefined);assert.deepEqual(after.tools[1].function.parameters.properties.project.enum,['demo']);
  const anthropic=h.fire('before_provider_request',{payload:{tools:[{name:'memory_record',input_schema:schema}]}});
  assert.deepEqual(anthropic.tools[0].input_schema.properties.project.enum,['demo']);
});
