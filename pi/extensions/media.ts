import { Type } from "@earendil-works/pi-ai";
import { defineTool, type ExtensionAPI } from "@earendil-works/pi-coding-agent";

// Media fork extension: deterministic tools over the HolyArrs REST API and the
// Jellyfin API for everything the HolyArrs MCP endpoint does not cover
// (Explore rows, playback/session control, Jellyfin user data, backend health).
// No judgement lives here; the agent reasons, these tools only fetch and act.
// Keys come from the deployment environment and are never returned to the model.

const HOLYARRS = () => (process.env.HOLYARRS_URL ?? "http://holyarrs:6262").replace(/\/$/, "");
const JELLYFIN = () => (process.env.JELLYFIN_URL ?? "http://jellyfin:8096").replace(/\/$/, "");
const TIMEOUT = 15000;

async function fetchJson(base: string, path: string, headers: Record<string, string>, init?: RequestInit, signal?: AbortSignal) {
  const response = await fetch(`${base}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...headers, ...(init?.headers ?? {}) },
    signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(TIMEOUT)]) : AbortSignal.timeout(TIMEOUT),
  });
  const text = await response.text();
  let body: unknown = text;
  try { body = JSON.parse(text); } catch { /* keep raw text */ }
  if (!response.ok) throw new Error(`${base}${path} returned ${response.status}: ${typeof body === "string" ? body.slice(0, 400) : JSON.stringify(body).slice(0, 400)}`);
  return body;
}

const holyarrsHeaders = () => ({ "X-Api-Key": process.env.HOLYARRS_API_KEY ?? "" });
const jellyfinHeaders = () => ({ "X-Emby-Token": process.env.JELLYFIN_API_KEY ?? "" });

function textResult(value: unknown) {
  return { content: [{ type: "text" as const, text: JSON.stringify(value) }], details: value as Record<string, unknown> };
}

// --- backend status probe (cached) ---
type BackendStatus = {
  checked_at: string;
  holyarrs: { up: boolean; detail: string };
  jellyfin: { up: boolean; detail: string; controllable_sessions: number };
  overall: "ok" | "degraded" | "down";
};
let cached: { at: number; status: BackendStatus } | null = null;

async function probe(signal?: AbortSignal): Promise<BackendStatus> {
  if (cached && Date.now() - cached.at < 60_000) return cached.status;
  const status: BackendStatus = {
    checked_at: new Date().toISOString(),
    holyarrs: { up: false, detail: "unreached" },
    jellyfin: { up: false, detail: "unreached", controllable_sessions: 0 },
    overall: "down",
  };
  try {
    const health = await fetchJson(HOLYARRS(), "/api/v1/health", holyarrsHeaders(), undefined, signal) as Record<string, unknown>;
    status.holyarrs = { up: true, detail: String(health.status ?? health.state ?? "ok") };
  } catch (e) { status.holyarrs.detail = e instanceof Error ? e.message : String(e); }
  try {
    const info = await fetchJson(JELLYFIN(), "/System/Info/Public", {}, undefined, signal) as Record<string, unknown>;
    status.jellyfin.up = true;
    status.jellyfin.detail = `Jellyfin ${String(info.Version ?? "?")}`;
    try {
      const sessions = await fetchJson(JELLYFIN(), "/Sessions", jellyfinHeaders(), undefined, signal) as Array<Record<string, unknown>>;
      status.jellyfin.controllable_sessions = sessions.filter(s => s.SupportsRemoteControl).length;
    } catch { /* sessions need the API key; up-ness already established */ }
  } catch (e) { status.jellyfin.detail = e instanceof Error ? e.message : String(e); }
  status.overall = status.holyarrs.up && status.jellyfin.up ? "ok" : (status.holyarrs.up || status.jellyfin.up ? "degraded" : "down");
  cached = { at: Date.now(), status };
  return status;
}

export default function (pi: ExtensionAPI) {
  pi.registerTool(defineTool({
    name: "backend_status", label: "Check media backends",
    description: "Whether HolyArrs and Jellyfin are reachable right now, and how many Jellyfin TV sessions can be remote-controlled. Cached for 60 seconds. Call this before media actions; if HolyArrs is down, do not queue or promise anything, and if no controllable session exists, do not offer to play a title.",
    parameters: Type.Object({}, { additionalProperties: false }),
    async execute(_id, _params, signal) { return textResult(await probe(signal)); },
  }));

  pi.registerTool(defineTool({
    name: "holyarrs_explore", label: "HolyArrs Explore rows",
    description: "Discovery rows from HolyArrs for curation: kind=new (new releases), top (top titles), service-top (streaming charts; needs a service param like netflix), genre (needs a genre param), new-service (needs a service param). Returns raw HolyArrs JSON; some rows exist only in hosted-metadata mode, so an empty row is data, not an error.",
    parameters: Type.Object({
      kind: Type.Union([Type.Literal("new"), Type.Literal("top"), Type.Literal("service-top"), Type.Literal("genre"), Type.Literal("new-service")]),
      service: Type.Optional(Type.String()),
      genre: Type.Optional(Type.String()),
    }, { additionalProperties: false }),
    async execute(_id, params, signal) {
      const q = new URLSearchParams();
      if (params.service) q.set("service", params.service);
      if (params.genre) q.set("genre", params.genre);
      const path = `/api/v1/explore/${params.kind}${q.toString() ? `?${q}` : ""}`;
      return textResult(await fetchJson(HOLYARRS(), path, holyarrsHeaders(), undefined, signal));
    },
  }));

  pi.registerTool(defineTool({
    name: "holyarrs_asks", label: "HolyArrs requests (REST)",
    description: "The full request list over REST (the MCP my_asks tool shows only the agent user's own). Use for the completion watcher and for reconciling an ask's state after an MCP ask_for_title call.",
    parameters: Type.Object({}, { additionalProperties: false }),
    async execute(_id, _params, signal) {
      return textResult(await fetchJson(HOLYARRS(), "/api/v1/asks", holyarrsHeaders(), undefined, signal));
    },
  }));

  pi.registerTool(defineTool({
    name: "jellyfin_sessions", label: "Jellyfin sessions",
    description: "Connected Jellyfin clients. Only sessions with SupportsRemoteControl=true can be told to play something; a TV that is off or has the app closed does not appear as controllable.",
    parameters: Type.Object({}, { additionalProperties: false }),
    async execute(_id, _params, signal) {
      const sessions = await fetchJson(JELLYFIN(), "/Sessions", jellyfinHeaders(), undefined, signal) as Array<Record<string, unknown>>;
      return textResult(sessions.map(s => ({
        id: s.Id, client: s.Client, device: s.DeviceName, user: s.UserName,
        controllable: s.SupportsRemoteControl, now_playing: (s.NowPlayingItem as Record<string, unknown> | undefined)?.Name ?? null,
      })));
    },
  }));

  pi.registerTool(defineTool({
    name: "jellyfin_play", label: "Play an item on a Jellyfin session",
    description: "Tell a controllable Jellyfin session to play a library item by ID (playCommand PlayNow). Works only for items that exist in a Jellyfin library — trailers must be materialized as library items first (see the media-curator skill). Never invent an item ID; resolve it from the trailer manifest or a library lookup.",
    parameters: Type.Object({
      session_id: Type.String(),
      item_id: Type.String(),
    }, { additionalProperties: false }),
    async execute(_id, params, signal) {
      await fetchJson(JELLYFIN(), `/Sessions/${params.session_id}/Playing?playCommand=PlayNow&itemIds=${encodeURIComponent(params.item_id)}`,
        jellyfinHeaders(), { method: "POST" }, signal);
      return textResult({ played: params.item_id, session: params.session_id });
    },
  }));

  pi.registerTool(defineTool({
    name: "jellyfin_userdata", label: "Jellyfin watch history and favorites",
    description: "The owner's recent Jellyfin activity for the taste profile: items played, finished (Played=true), favorited or rated, newest first. Summarize into the taste profile; do not quote raw dumps at the owner.",
    parameters: Type.Object({
      limit: Type.Optional(Type.Integer({ minimum: 1, maximum: 200 })),
    }, { additionalProperties: false }),
    async execute(_id, params, signal) {
      const userId = process.env.JELLYFIN_USER_ID ?? "";
      if (!userId) throw new Error("JELLYFIN_USER_ID is not configured");
      const limit = params.limit ?? 50;
      const data = await fetchJson(JELLYFIN(),
        `/Users/${userId}/Items?Recursive=true&Filters=IsPlayed,IsFavorite&SortBy=DatePlayed&SortOrder=Descending&Limit=${limit}&Fields=Genres,People,Overview`,
        jellyfinHeaders(), undefined, signal) as { Items?: Array<Record<string, unknown>> };
      return textResult((data.Items ?? []).map(i => ({
        name: i.Name, year: i.ProductionYear, type: i.Type,
        genres: i.Genres, played: (i.UserData as Record<string, unknown> | undefined)?.Played,
        favorite: (i.UserData as Record<string, unknown> | undefined)?.IsFavorite,
        rating: (i.UserData as Record<string, unknown> | undefined)?.UserRating,
      })));
    },
  }));

  pi.registerTool(defineTool({
    name: "jellyfin_refresh", label: "Refresh a Jellyfin library",
    description: "Trigger a Jellyfin library scan (used after new trailer files are written to the Fresh Trailers library). HolyArrs already refreshes Jellyfin itself for downloaded media; this is only for agent-written files.",
    parameters: Type.Object({}, { additionalProperties: false }),
    async execute(_id, _params, signal) {
      await fetchJson(JELLYFIN(), "/Library/Refresh", jellyfinHeaders(), { method: "POST" }, signal);
      return textResult({ refresh: "started" });
    },
  }));
}
