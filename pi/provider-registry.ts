import { readFileSync } from "node:fs";
import { join } from "node:path";
export interface ProviderDefinition { id:string; label:string; tool:string; service:string; method:string; }
export const providers = JSON.parse(readFileSync(process.env.AGENT_REPOSITORY ? join(process.env.AGENT_REPOSITORY,"pi/providers.json") : new URL("./providers.json",import.meta.url),"utf8")) as ProviderDefinition[];
if (providers.some(p=>!/^([a-z][a-z0-9-]{0,31})$/.test(p.id)||!/^([a-z][a-z0-9_]{0,63})$/.test(p.tool)) || new Set(providers.map(p=>p.id)).size!==providers.length) throw new Error("Invalid provider registry");
