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
    name: "holyarrs_needs_decision", label: "HolyArrs Needs a decision (REST)",
    description: "REST fallback: prefer the HolyArrs MCP needs_decision tool when it is available (newer builds); use this tool only when the MCP tool is absent. List HolyArrs slots waiting on Needs a decision — imports that could not finish on their own (why: ran_out, conflict, not_replaced, not_sent, link_refused, taken), each with the reason, the release involved, and whether a review file can be imported. Read this before holyarrs_decide; it is the import-side counterpart of the downloads tool's failure view.",
    parameters: Type.Object({}, { additionalProperties: false }),
    async execute(_id, _params, signal) {
      return textResult(await fetchJson(HOLYARRS(), "/api/v1/needs-decision", holyarrsHeaders(), undefined, signal));
    },
  }));

  pi.registerTool(defineTool({
    name: "holyarrs_decide", label: "Submit a HolyArrs download decision",
    description: "REST fallback: prefer the HolyArrs MCP decide tool when it is available (newer builds; there, stop is a two-call confirm — the first call returns a summary plus a confirm token, show the owner the summary and wait for their OK before the second call); use this tool only when the MCP tool is absent. Decide one Needs-a-decision slot. turn_down rejects the current release (bad release: unpack failure, corrupt file, wrong content) — HolyArrs then searches for the next-best release on its own; count it as the one re-search per title per incident. search queues a fresh search now (ran_out: nothing found yet). import imports the review file (only when the item lists import_file; replace overwrites an existing copy). stop stops looking for this title. Do not decide infrastructure failures (downloader unreachable, Usenet outage) — those resolve themselves. Check the downloads tool's StateReason first.",
    parameters: Type.Object({
      slot_id: Type.Number(),
      action: Type.Union([Type.Literal("search"), Type.Literal("turn_down"), Type.Literal("stop"), Type.Literal("import")]),
      pack: Type.Optional(Type.Boolean()),
      replace: Type.Optional(Type.Boolean()),
    }, { additionalProperties: false }),
    async execute(_id, params, signal) {
      const body: Record<string, unknown> = { action: params.action };
      if (params.pack !== undefined) body.pack = params.pack;
      if (params.replace !== undefined) body.replace = params.replace;
      return textResult(await fetchJson(HOLYARRS(), `/api/v1/needs-decision/${params.slot_id}/decide`, holyarrsHeaders(),
        { method: "POST", body: JSON.stringify(body) }, signal));
    },
  }));

  pi.registerTool(defineTool({
    name: "holyarrs_download_remove", label: "Remove a HolyArrs download",
    description: "Remove a download that failed before import. turn_down=true + search_again=true rejects the release and queues a re-pick — the download-level counterpart of holyarrs_decide for failures that never reached Needs a decision. Omitted flags fall back to HolyArrs' Settings > Downloaders defaults. One re-search per title per incident; a second failure of the same title is escalated to the owner, not retried.",
    parameters: Type.Object({
      download_id: Type.Number(),
      turn_down: Type.Optional(Type.Boolean()),
      search_again: Type.Optional(Type.Boolean()),
      delete_files: Type.Optional(Type.Boolean()),
    }, { additionalProperties: false }),
    async execute(_id, params, signal) {
      const body: Record<string, unknown> = {};
      if (params.turn_down !== undefined) body.turn_down = params.turn_down;
      if (params.search_again !== undefined) body.search_again = params.search_again;
      if (params.delete_files !== undefined) body.delete_files = params.delete_files;
      return textResult(await fetchJson(HOLYARRS(), `/api/v1/downloads/${params.download_id}/remove`, holyarrsHeaders(),
        { method: "POST", body: JSON.stringify(body) }, signal));
    },
  }));

  pi.registerTool(defineTool({
    name: "jellyfin_sessions", label: "Jellyfin sessions",
    description: "Connected Jellyfin clients. Only sessions with SupportsRemoteControl=true can be told to play something; a TV that is off or has the app closed does not appear as controllable.",
    parameters: Type.Object({}, { additionalProperties: false }),
    async execute(_id, _params, signal) {
      const sessions = await fetchJson(JELLYFIN(), "/Sessions", jellyfinHeaders(), undefined, signal) as Array<Record<string, unknown>>;
      return textResult(sessions.map(s => {
        const np = s.NowPlayingItem as Record<string, unknown> | undefined;
        const ps = s.PlayState as Record<string, unknown> | undefined;
        return {
          id: s.Id, client: s.Client, device: s.DeviceName, user: s.UserName,
          controllable: s.SupportsRemoteControl,
          now_playing: np ? {
            id: np.Id, name: np.Name, type: np.Type, series: np.SeriesName,
            season: np.ParentIndexNumber, episode: np.IndexNumber,
            position_seconds: Math.round(Number(ps?.PositionTicks ?? 0) / 10_000_000),
            runtime_seconds: Math.round(Number(np.RunTimeTicks ?? 0) / 10_000_000),
            paused: ps?.IsPaused ?? false,
          } : null,
        };
      }));
    },
  }));

  pi.registerTool(defineTool({
    name: "jellyfin_find", label: "Find items in Jellyfin",
    description: "Search the owner's Jellyfin libraries by name (movies, series, episodes) and return item IDs — the required step before playing or queueing anything the owner names in conversation. Use jellyfin_nextup instead when the owner names a series and wants to watch it.",
    parameters: Type.Object({
      term: Type.String(),
      types: Type.Optional(Type.String({ description: "Comma-separated IncludeItemTypes, default Movie,Series,Episode" })),
      limit: Type.Optional(Type.Integer({ minimum: 1, maximum: 50 })),
    }, { additionalProperties: false }),
    async execute(_id, params, signal) {
      const userId = process.env.JELLYFIN_USER_ID ?? "";
      if (!userId) throw new Error("JELLYFIN_USER_ID is not configured");
      const q = new URLSearchParams({
        SearchTerm: params.term, Recursive: "true",
        IncludeItemTypes: params.types ?? "Movie,Series,Episode",
        Limit: String(params.limit ?? 15),
        Fields: "Genres,ProductionYear,RunTimeTicks,UserData",
      });
      const data = await fetchJson(JELLYFIN(), `/Users/${userId}/Items?${q}`, jellyfinHeaders(), undefined, signal) as { Items?: Array<Record<string, unknown>> };
      return textResult((data.Items ?? []).map(i => ({
        id: i.Id, name: i.Name, type: i.Type, year: i.ProductionYear,
        series: i.SeriesName, season: i.ParentIndexNumber, episode: i.IndexNumber,
        played: (i.UserData as Record<string, unknown> | undefined)?.Played,
        position_ticks: (i.UserData as Record<string, unknown> | undefined)?.PlaybackPositionTicks,
      })));
    },
  }));

  pi.registerTool(defineTool({
    name: "jellyfin_play", label: "Play or queue items on a Jellyfin session",
    description: "Tell a controllable Jellyfin session to play library items by ID. command=PlayNow replaces the queue and starts now; PlayNext inserts right after the current item; PlayLast appends to the queue. Pass several item_ids to queue a run (e.g. a season's episodes in order). Works only for items that exist in a Jellyfin library — trailers must be materialized as library items first (see the media-curator skill). Never invent an item ID; resolve it with jellyfin_find, jellyfin_nextup, the trailer manifest, or a library lookup.",
    parameters: Type.Object({
      session_id: Type.String(),
      item_ids: Type.Array(Type.String(), { minItems: 1, maxItems: 100 }),
      command: Type.Optional(Type.Union([Type.Literal("PlayNow"), Type.Literal("PlayNext"), Type.Literal("PlayLast")])),
    }, { additionalProperties: false }),
    async execute(_id, params, signal) {
      const command = params.command ?? "PlayNow";
      await fetchJson(JELLYFIN(), `/Sessions/${params.session_id}/Playing?playCommand=${command}&itemIds=${params.item_ids.map(encodeURIComponent).join(",")}`,
        jellyfinHeaders(), { method: "POST" }, signal);
      return textResult({ command, items: params.item_ids, session: params.session_id });
    },
  }));

  pi.registerTool(defineTool({
    name: "jellyfin_control", label: "Control Jellyfin playback",
    description: "Transport control for the session that is playing: pause, resume (unpause), playpause toggle, stop, next, previous, seek (absolute position in seconds), rewind/fast-forward (client default step, usually 10s), and volume (0-100, via a general SetVolume command; not all clients honor it). Report honestly when a client ignores a command — the API accepts more than some clients implement.",
    parameters: Type.Object({
      session_id: Type.String(),
      action: Type.Union(["pause", "resume", "playpause", "stop", "next", "previous", "rewind", "fastforward", "seek", "volume"].map(x => Type.Literal(x))),
      seek_seconds: Type.Optional(Type.Number({ minimum: 0 })),
      volume: Type.Optional(Type.Integer({ minimum: 0, maximum: 100 })),
    }, { additionalProperties: false }),
    async execute(_id, params, signal) {
      const playstate: Record<string, string> = {
        pause: "Pause", resume: "Unpause", playpause: "PlayPause", stop: "Stop",
        next: "NextTrack", previous: "PreviousTrack", rewind: "Rewind", fastforward: "FastForward",
      };
      if (params.action === "volume") {
        if (params.volume === undefined) throw new Error("volume action needs a volume value");
        await fetchJson(JELLYFIN(), `/Sessions/${params.session_id}/Command`, jellyfinHeaders(),
          { method: "POST", body: JSON.stringify({ Name: "SetVolume", Arguments: { Volume: params.volume } }) }, signal);
        return textResult({ action: "volume", volume: params.volume, session: params.session_id });
      }
      if (params.action === "seek") {
        if (params.seek_seconds === undefined) throw new Error("seek action needs seek_seconds");
        const ticks = Math.round(params.seek_seconds * 10_000_000);
        await fetchJson(JELLYFIN(), `/Sessions/${params.session_id}/Playing/Seek?seekPositionTicks=${ticks}`,
          jellyfinHeaders(), { method: "POST" }, signal);
        return textResult({ action: "seek", seek_seconds: params.seek_seconds, session: params.session_id });
      }
      await fetchJson(JELLYFIN(), `/Sessions/${params.session_id}/Playing/${playstate[params.action]}`,
        jellyfinHeaders(), { method: "POST" }, signal);
      return textResult({ action: params.action, session: params.session_id });
    },
  }));

  pi.registerTool(defineTool({
    name: "jellyfin_nextup", label: "Next episode up for a series",
    description: "The next unwatched episode for a series (Jellyfin's Next Up logic, which respects what the owner has already played). Use whenever the owner names a show and wants to watch it: resolve the series with jellyfin_find, then this, then jellyfin_play. Optionally pass series_id to scope it; without one it returns the owner's global Next Up list.",
    parameters: Type.Object({
      series_id: Type.Optional(Type.String()),
      limit: Type.Optional(Type.Integer({ minimum: 1, maximum: 50 })),
    }, { additionalProperties: false }),
    async execute(_id, params, signal) {
      const userId = process.env.JELLYFIN_USER_ID ?? "";
      if (!userId) throw new Error("JELLYFIN_USER_ID is not configured");
      const q = new URLSearchParams({ UserId: userId, Limit: String(params.limit ?? 10), Fields: "SeriesName,IndexNumber,ParentIndexNumber" });
      if (params.series_id) q.set("SeriesId", params.series_id);
      const data = await fetchJson(JELLYFIN(), `/Shows/NextUp?${q}`, jellyfinHeaders(), undefined, signal) as { Items?: Array<Record<string, unknown>> };
      return textResult((data.Items ?? []).map(i => ({
        id: i.Id, series: i.SeriesName ?? i.Name, episode_name: i.Name,
        season: i.ParentIndexNumber, episode: i.IndexNumber,
      })));
    },
  }));

  pi.registerTool(defineTool({
    name: "jellyfin_episodes", label: "List a series' episodes",
    description: "Episodes of a series (optionally one season), in order, with played state — for queueing a season or a run of episodes with jellyfin_play (PlayNow with the IDs in order, or PlayLast to append).",
    parameters: Type.Object({
      series_id: Type.String(),
      season: Type.Optional(Type.Integer({ minimum: 0 })),
    }, { additionalProperties: false }),
    async execute(_id, params, signal) {
      const userId = process.env.JELLYFIN_USER_ID ?? "";
      if (!userId) throw new Error("JELLYFIN_USER_ID is not configured");
      const q = new URLSearchParams({ UserId: userId, Fields: "UserData" });
      if (params.season !== undefined) q.set("Season", String(params.season));
      const data = await fetchJson(JELLYFIN(), `/Shows/${params.series_id}/Episodes?${q}`, jellyfinHeaders(), undefined, signal) as { Items?: Array<Record<string, unknown>> };
      return textResult((data.Items ?? []).map(i => ({
        id: i.Id, name: i.Name, season: i.ParentIndexNumber, episode: i.IndexNumber,
        played: (i.UserData as Record<string, unknown> | undefined)?.Played,
      })));
    },
  }));

  pi.registerTool(defineTool({
    name: "jellyfin_resume", label: "Jellyfin resume list",
    description: "Items the owner started and did not finish, with resume positions — for 'continue where I left off'. Play one with jellyfin_play; Jellyfin clients resume from the stored position automatically.",
    parameters: Type.Object({
      limit: Type.Optional(Type.Integer({ minimum: 1, maximum: 50 })),
    }, { additionalProperties: false }),
    async execute(_id, params, signal) {
      const userId = process.env.JELLYFIN_USER_ID ?? "";
      if (!userId) throw new Error("JELLYFIN_USER_ID is not configured");
      const data = await fetchJson(JELLYFIN(), `/Users/${userId}/Items/Resume?Limit=${params.limit ?? 12}&Fields=RunTimeTicks,UserData`,
        jellyfinHeaders(), undefined, signal) as { Items?: Array<Record<string, unknown>> };
      return textResult((data.Items ?? []).map(i => ({
        id: i.Id, name: i.Name, type: i.Type, series: i.SeriesName,
        position_seconds: Math.round(Number((i.UserData as Record<string, unknown> | undefined)?.PlaybackPositionTicks ?? 0) / 10_000_000),
        runtime_seconds: Math.round(Number(i.RunTimeTicks ?? 0) / 10_000_000),
      })));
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
