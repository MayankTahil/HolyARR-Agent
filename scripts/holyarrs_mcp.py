#!/usr/bin/env python3
"""Shared HolyArrs MCP probe: JSON-RPC initialize + tools/list (+ tools/call).

Used by scripts/media_check.py (host) and the media-curator's
fetch_trailer.py (agent container) to detect the fork-added MCP surfaces —
`trailers`, `needs_decision`, `decide` — that stock HolyArrs 1.3.13 does
not have. The agent prefers those surfaces when present and falls back to
its stock paths when absent.

Detection semantics (by design):
  * Presence is by tool *name* in the tools/list result.
  * The tools/list result is cached per process; the probe runs at most
    once per process.
  * A failed probe (wrong key, service down, stock build) means "absent" —
    it is never an error surfaced to the owner and never raises.

Stdlib only; no dependencies beyond the environment:
  HOLYARRS_URL      (default http://holyarrs:6262)
  HOLYARRS_MCP_KEY  (the AI key; Bearer-authorized on /api/v1/mcp)
"""
import json
import os
import urllib.request
import urllib.error

# The fork-added surfaces. Keep this the single source of truth for their
# names: media_check reports them, fetch_trailer probes for `trailers`,
# and the skills name them in prose.
NEW_TOOLS = ("trailers", "needs_decision", "decide")

# Per-process cache: None = not probed yet, set (possibly empty) = probed.
_cached_tools = None


def _endpoint(base=None, key=None):
    base = (base or os.environ.get("HOLYARRS_URL", "http://holyarrs:6262")).rstrip("/")
    key = key if key is not None else os.environ.get("HOLYARRS_MCP_KEY", "")
    return base + "/api/v1/mcp", key


def _rpc(url, key, method_id, method, params, timeout):
    body = {"jsonrpc": "2.0", "id": method_id, "method": method, "params": params}
    req = urllib.request.Request(
        url, method="POST",
        headers={"Authorization": "Bearer " + key,
                 "Content-Type": "application/json",
                 "Accept": "application/json, text/event-stream"},
        data=json.dumps(body).encode())
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode()
        return json.loads(raw) if raw else {}


def mcp_tools(base=None, key=None, timeout=10):
    """Probe initialize + tools/list. Returns the set of tool names, or
    None when the probe failed (wrong key, service down, any transport
    error). Never raises."""
    try:
        url, key = _endpoint(base, key)
        _rpc(url, key, 1, "initialize",
             {"protocolVersion": "2025-03-26", "capabilities": {},
              "clientInfo": {"name": "media-agent", "version": "1.0"}},
             timeout)
        data = _rpc(url, key, 2, "tools/list", {}, timeout)
    except Exception:
        return None
    tools = data.get("result", {}).get("tools", [])
    if not isinstance(tools, list):
        return None
    return {t.get("name") for t in tools if isinstance(t, dict) and t.get("name")}


def cached_tools(base=None, key=None, timeout=10):
    """The probed tool set, cached per process. A failed probe is cached as
    the empty set — "absent" — so a down or stock build is probed once and
    never retried within this process."""
    global _cached_tools
    if _cached_tools is None:
        _cached_tools = mcp_tools(base=base, key=key, timeout=timeout) or set()
    return _cached_tools


def has_tool(name, base=None, key=None, timeout=10):
    """True when the named MCP tool is present on this HolyArrs build."""
    return name in cached_tools(base=base, key=key, timeout=timeout)


def mcp_call(tool, arguments, base=None, key=None, timeout=60):
    """Call one MCP tool (tools/call) and return its parsed result.

    Unlike the probe, this one raises on transport or protocol failure —
    the caller decides how to degrade (fetch_trailer falls back to the
    stock path per title)."""
    url, key = _endpoint(base, key)
    data = _rpc(url, key, 3, "tools/call",
                {"name": tool, "arguments": arguments}, timeout)
    if isinstance(data, dict) and data.get("error"):
        raise RuntimeError(f"MCP {tool} error: {data['error']}")
    result = data.get("result") if isinstance(data, dict) else data
    if isinstance(result, dict):
        # MCP tools/call commonly wraps JSON in a text content part.
        content = result.get("content")
        if isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("type") == "text" and part.get("text"):
                    try:
                        return json.loads(part["text"])
                    except ValueError:
                        return part["text"]
        structured = result.get("structuredContent")
        if isinstance(structured, (dict, list)):
            return structured
    return result