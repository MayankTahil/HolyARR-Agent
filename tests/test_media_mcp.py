#!/usr/bin/env python3
"""Offline tests for the fork MCP surfaces (trailers, needs_decision,
decide): shared detection helper, fetch_trailer batch preference/fallback,
wizard MCP-key group fallback, and media_check informational lines.

All network calls are faked; no credentials, no live services.
"""
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

STOCK_TOOLS = {"search_titles", "library_lookup", "calendar", "downloads",
               "my_asks", "health", "ask_for_title"}
FORK_TOOLS = STOCK_TOOLS | {"trailers", "needs_decision", "decide"}


def load_module(name, relpath):
    path = os.path.join(REPO, relpath)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeResp:
    def __init__(self, payload):
        self.payload = payload if isinstance(payload, bytes) \
            else json.dumps(payload).encode()

    def read(self):
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def mcp_probe_responder(tool_names):
    """Fake urlopen answering initialize + tools/list with the given names."""
    def fake(req, timeout=None):
        body = json.loads(req.data.decode())
        if body["method"] == "initialize":
            return FakeResp({"jsonrpc": "2.0", "id": 1, "result": {}})
        if body["method"] == "tools/list":
            return FakeResp({"jsonrpc": "2.0", "id": 2, "result": {
                "tools": [{"name": n} for n in tool_names]}})
        raise AssertionError(body["method"])
    return fake


# ---------------------------------------------------------------------------
# scripts/holyarrs_mcp.py — detection

class HelperDetectionTest(unittest.TestCase):
    def setUp(self):
        self.helper = load_module("holyarrs_mcp", "scripts/holyarrs_mcp.py")
        self.helper._cached_tools = None

    def test_fork_build_detected(self):
        with mock.patch("urllib.request.urlopen",
                        mcp_probe_responder(sorted(FORK_TOOLS))):
            self.assertTrue(self.helper.has_tool("trailers"))
            self.assertTrue(self.helper.has_tool("needs_decision"))
            self.assertTrue(self.helper.has_tool("decide"))
            self.assertTrue(self.helper.has_tool("search_titles"))

    def test_stock_build_absent(self):
        with mock.patch("urllib.request.urlopen",
                        mcp_probe_responder(sorted(STOCK_TOOLS))):
            self.assertFalse(self.helper.has_tool("trailers"))
            self.assertFalse(self.helper.has_tool("decide"))
            self.assertTrue(self.helper.has_tool("search_titles"))

    def test_failed_probe_means_absent_never_raises(self):
        def broken(req, timeout=None):
            raise ConnectionError("refused")
        with mock.patch("urllib.request.urlopen", broken):
            self.assertIsNone(self.helper.mcp_tools())
            self.assertFalse(self.helper.has_tool("trailers"))
            # a second call is cached as absent, not re-probed
            self.assertFalse(self.helper.has_tool("trailers"))

    def test_probe_cached_per_process(self):
        hits = {"n": 0}
        responder = mcp_probe_responder(sorted(FORK_TOOLS))

        def counting(req, timeout=None):
            hits["n"] += 1
            return responder(req, timeout)

        with mock.patch("urllib.request.urlopen", counting):
            self.assertTrue(self.helper.has_tool("trailers"))
            self.assertTrue(self.helper.has_tool("decide"))
        self.assertEqual(hits["n"], 2)  # initialize + tools/list, once

    def test_mcp_call_parses_text_content(self):
        payload = {"results": [{"tmdb_id": 7, "found": True,
                                "mp4_url": "http://fake/7.mp4"}]}
        def fake(req, timeout=None):
            body = json.loads(req.data.decode())
            self.assertEqual(body["method"], "tools/call")
            self.assertEqual(body["params"]["name"], "trailers")
            return FakeResp({"jsonrpc": "2.0", "id": 3, "result": {
                "content": [{"type": "text", "text": json.dumps(payload)}]}})
        with mock.patch("urllib.request.urlopen", fake):
            self.assertEqual(self.helper.mcp_call("trailers", {"titles": []}),
                             payload)

    def test_mcp_call_raises_on_protocol_error(self):
        def fake(req, timeout=None):
            return FakeResp({"jsonrpc": "2.0", "id": 3,
                             "error": {"code": -32000, "message": "nope"}})
        with mock.patch("urllib.request.urlopen", fake):
            with self.assertRaises(RuntimeError):
                self.helper.mcp_call("trailers", {})


# ---------------------------------------------------------------------------
# fetch_trailer.py — batch preference + per-title fallback

class FakeMCP:
    def __init__(self, tools, trailers_response=None, fail_call=False):
        self.tools = set(tools)
        self.trailers_response = trailers_response
        self.fail_call = fail_call
        self.calls = []

    def has_tool(self, name):
        return name in self.tools

    def mcp_call(self, tool, arguments):
        self.calls.append((tool, arguments))
        if self.fail_call:
            raise RuntimeError("mcp call failed")
        return self.trailers_response


def make_detail(youtube_id="abc123", kind="trailer"):
    return {"trailer": {"youtube_id": youtube_id, "kind": kind},
            "poster_url": ""}


def fake_ytdlp_run(cmd, **kwargs):
    out = cmd[cmd.index("-o") + 1]
    with open(out, "wb") as fh:
        fh.write(b"ytdlp-bytes")
    class Proc:
        returncode = 0
        stderr = ""
    return Proc()


class FetchTrailerBatchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fetch-trailer-test-")
        old_lib = os.environ.get("TRAILER_LIBRARY_PATH")
        os.environ["TRAILER_LIBRARY_PATH"] = self.tmp
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.addCleanup(self._restore_lib, old_lib)
        self.mod = load_module("fetch_trailer",
                               "pi/skills/media-curator/scripts/fetch_trailer.py")
        self.batch_path = os.path.join(self.tmp, "picks.json")

    def _restore_lib(self, old):
        if old is None:
            os.environ.pop("TRAILER_LIBRARY_PATH", None)
        else:
            os.environ["TRAILER_LIBRARY_PATH"] = old

    def write_batch(self, entries):
        with open(self.batch_path, "w") as fh:
            json.dump(entries, fh)

    def run_batch(self, entries):
        self.write_batch(entries)
        buf = io.StringIO()
        with mock.patch.object(self.mod, "subprocess") as sub, \
                redirect_stdout(buf):
            sub.run.side_effect = fake_ytdlp_run
            code = self.mod.run_batch(self.batch_path)
        lines = [json.loads(line) for line in buf.getvalue().splitlines()
                 if line.strip()]
        return code, lines

    def test_mcp_present_downloads_mp4(self):
        self.mod.MCP = FakeMCP(FORK_TOOLS, trailers_response={
            "results": [
                {"tmdb_id": 111, "found": True,
                 "mp4_url": "http://fake/111.mp4"},
                {"tmdb_id": 222, "found": True,
                 "mp4_url": "http://fake/222.mp4"},
            ]})

        def fake_urlopen(req, timeout=None):
            self.assertTrue(req.full_url.startswith("http://fake/"))
            return FakeResp(b"mcp-mp4-bytes")

        with mock.patch("urllib.request.urlopen", fake_urlopen):
            code, lines = self.run_batch([
                {"kind": "movie", "tmdb_id": 111, "title": "Dune", "year": 2026},
                {"kind": "show", "tmdb_id": 222, "title": "House M.D.", "year": 2004},
            ])
        self.assertEqual(code, 0)
        self.assertEqual(len(lines), 2)
        for line in lines:
            self.assertTrue(line["ok"])
            self.assertEqual(line["source"], "mcp")
            self.assertTrue(os.path.isfile(line["file"]))
            with open(line["file"], "rb") as fh:
                self.assertEqual(fh.read(), b"mcp-mp4-bytes")
        self.assertEqual(os.path.basename(lines[0]["file"]), "Dune-2026.mp4")
        self.assertEqual(os.path.basename(lines[1]["file"]), "House-M-D-2004.mp4")
        # one batched MCP call, both titles in it
        self.assertEqual(len(self.mod.MCP.calls), 1)
        tool, args = self.mod.MCP.calls[0]
        self.assertEqual(tool, "trailers")
        self.assertEqual(sorted(t["tmdb_id"] for t in args["titles"]), [111, 222])

    def test_mcp_present_missing_mp4_falls_back_per_title(self):
        self.mod.MCP = FakeMCP(FORK_TOOLS, trailers_response={
            "results": [
                {"tmdb_id": 111, "found": True,
                 "mp4_url": "http://fake/111.mp4"},
                {"tmdb_id": 222, "found": False, "error": "no trailer on file"},
            ]})
        self.mod.holyarrs_get = lambda path: make_detail()

        def fake_urlopen(req, timeout=None):
            return FakeResp(b"mcp-mp4-bytes")

        with mock.patch("urllib.request.urlopen", fake_urlopen):
            code, lines = self.run_batch([
                {"kind": "movie", "tmdb_id": 111, "title": "Dune", "year": 2026,
                 "holyarrs_id": "901"},
                {"kind": "show", "tmdb_id": 222, "title": "House M.D.", "year": 2004,
                 "holyarrs_id": "902"},
            ])
        self.assertEqual(code, 0)
        self.assertEqual(lines[0]["source"], "mcp")
        self.assertEqual(lines[1]["source"], "ytdlp")
        self.assertTrue(os.path.isfile(lines[1]["file"]))
        with open(lines[1]["file"], "rb") as fh:
            self.assertEqual(fh.read(), b"ytdlp-bytes")

    def test_mcp_mp4_without_audio_falls_back_per_title(self):
        # A progressive mp4 with mp4_audio false would land in Jellyfin
        # silent; that title takes the yt-dlp path instead.
        self.mod.MCP = FakeMCP(FORK_TOOLS, trailers_response={
            "results": [
                {"tmdb_id": 111, "found": True,
                 "mp4_url": "http://fake/111.mp4", "mp4_audio": True},
                {"tmdb_id": 222, "found": True,
                 "mp4_url": "http://fake/222.mp4", "mp4_audio": False},
            ]})
        self.mod.holyarrs_get = lambda path: make_detail()

        def fake_urlopen(req, timeout=None):
            return FakeResp(b"mcp-mp4-bytes")

        with mock.patch("urllib.request.urlopen", fake_urlopen):
            code, lines = self.run_batch([
                {"kind": "movie", "tmdb_id": 111, "title": "Dune", "year": 2026,
                 "holyarrs_id": "901"},
                {"kind": "show", "tmdb_id": 222, "title": "House M.D.", "year": 2004,
                 "holyarrs_id": "902"},
            ])
        self.assertEqual(code, 0)
        self.assertEqual(lines[0]["source"], "mcp")
        self.assertEqual(lines[1]["source"], "ytdlp")
        with open(lines[1]["file"], "rb") as fh:
            self.assertEqual(fh.read(), b"ytdlp-bytes")

    def test_stock_build_takes_ytdlp_for_whole_batch(self):
        self.mod.MCP = None  # helper missing: stock behaviour
        self.mod.holyarrs_get = lambda path: make_detail()
        code, lines = self.run_batch([
            {"kind": "movie", "tmdb_id": 111, "title": "Dune", "year": 2026,
             "holyarrs_id": "901"},
            {"kind": "show", "tmdb_id": 222, "title": "House M.D.", "year": 2004,
             "holyarrs_id": "902"},
        ])
        self.assertEqual(code, 0)
        self.assertTrue(all(l["source"] == "ytdlp" for l in lines))
        self.assertTrue(all(l["ok"] for l in lines))

    def test_mcp_call_failure_degrades_to_stock_path(self):
        self.mod.MCP = FakeMCP(FORK_TOOLS, fail_call=True)
        self.mod.holyarrs_get = lambda path: make_detail()
        code, lines = self.run_batch([
            {"kind": "movie", "tmdb_id": 111, "title": "Dune", "year": 2026,
             "holyarrs_id": "901"},
        ])
        self.assertEqual(code, 0)
        self.assertEqual(lines[0]["source"], "ytdlp")

    def test_mp4_download_failure_falls_back_per_title(self):
        self.mod.MCP = FakeMCP(FORK_TOOLS, trailers_response={
            "results": [{"tmdb_id": 111, "found": True,
                         "mp4_url": "http://fake/111.mp4"}]})
        self.mod.holyarrs_get = lambda path: make_detail()

        def broken(req, timeout=None):
            raise ConnectionError("signed url expired")

        with mock.patch("urllib.request.urlopen", broken):
            code, lines = self.run_batch([
                {"kind": "movie", "tmdb_id": 111, "title": "Dune", "year": 2026,
                 "holyarrs_id": "901"},
            ])
        self.assertEqual(code, 0)
        self.assertEqual(lines[0]["source"], "ytdlp")

    def test_batch_chunks_at_40(self):
        self.mod.MCP = FakeMCP(FORK_TOOLS, trailers_response={"results": []})
        entries = [{"kind": "movie", "tmdb_id": i, "title": f"T{i}", "year": 2026}
                   for i in range(45)]
        code, lines = self.run_batch(entries)
        self.assertEqual(code, 0)
        self.assertEqual(len(self.mod.MCP.calls), 2)
        first, second = (len(a["titles"]) for _t, a in self.mod.MCP.calls)
        self.assertEqual((first, second), (40, 5))
        self.assertEqual(len(lines), 45)

    def test_bad_batch_file_is_a_run_failure(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = self.mod.run_batch(os.path.join(self.tmp, "missing.json"))
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(buf.getvalue())["reason"], "bad-batch-file")


# ---------------------------------------------------------------------------
# media_setup.py — MCP key group fallback

class MediaSetupKeyMintTest(unittest.TestCase):
    def setUp(self):
        self.setup = load_module("media_setup", "scripts/media_setup.py")

    def key_calls(self, calls):
        return [c for c in calls if c[1] == "/auth/keys"]

    def test_control_groups_preferred(self):
        calls = []

        def holy_call(method, path, body=None):
            calls.append((method, path, body))
            if path == "/auth/ai-connect":
                return 200, {}, {}
            if path == "/auth/keys":
                return 200, {"key": "hak_" + "x" * 20}, {}
            return 200, {}, {}

        key, groups_set = self.setup.mint_mcp_key(holy_call)
        self.assertTrue(key)
        self.assertTrue(groups_set)
        calls = self.key_calls(calls)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][2]["mcp_groups"], ["see", "add", "control"])

    def test_control_rejected_falls_back_to_see_add(self):
        calls = []

        def holy_call(method, path, body=None):
            calls.append((method, path, body))
            if path == "/auth/ai-connect":
                return 200, {}, {}
            if path == "/auth/keys":
                groups = (body or {}).get("mcp_groups")
                if groups and "control" in groups:
                    return 400, {"error": "unknown mcp group: control"}, {}
                return 200, {"key": "hak_" + "y" * 20}, {}
            return 200, {}, {}

        key, groups_set = self.setup.mint_mcp_key(holy_call)
        self.assertTrue(key)
        self.assertTrue(groups_set)
        self.assertEqual(
            [c[2].get("mcp_groups") for c in self.key_calls(calls)],
            [["see", "add", "control"], ["see", "add"]])

    def test_all_group_lists_rejected_falls_back_to_no_groups(self):
        calls = []

        def holy_call(method, path, body=None):
            calls.append((method, path, body))
            if path == "/auth/ai-connect":
                return 200, {}, {}
            if path == "/auth/keys":
                if (body or {}).get("mcp_groups") is not None:
                    return 400, {"error": "unknown field: mcp_groups"}, {}
                return 200, {"key": "hak_" + "z" * 20}, {}
            return 200, {}, {}

        key, groups_set = self.setup.mint_mcp_key(holy_call)
        self.assertTrue(key)
        self.assertFalse(groups_set)  # caller adds the tighten-groups TODO
        self.assertEqual(len(self.key_calls(calls)), 3)

    def test_ai_connect_key_short_circuits(self):
        calls = []

        def holy_call(method, path, body=None):
            calls.append((method, path, body))
            if path == "/auth/ai-connect":
                return 200, {"key": "hak_" + "a" * 20}, {}
            return 200, {}, {}

        key, groups_set = self.setup.mint_mcp_key(holy_call)
        self.assertEqual(key, "hak_" + "a" * 20)
        self.assertFalse(groups_set)
        self.assertEqual(self.key_calls(calls), [])


# ---------------------------------------------------------------------------
# media_check.py — informational availability lines

class MediaCheckNewToolsTest(unittest.TestCase):
    def setUp(self):
        self.check = load_module("media_check", "scripts/media_check.py")
        self.check.results.clear()

    def test_new_tools_reported_informationally(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.check.report_new_tools({"trailers"})
        self.assertEqual(len(self.check.results), 3)
        by_label = {label: (mark, detail)
                    for mark, label, detail in self.check.results}
        for mark, _label, _detail in self.check.results:
            self.assertEqual(mark, "PASS")  # absence is never a failure
        self.assertIn("present", by_label["HolyArrs MCP 'trailers' tool"][1])
        self.assertIn("absent", by_label["HolyArrs MCP 'needs_decision' tool"][1])
        self.assertIn("absent", by_label["HolyArrs MCP 'decide' tool"][1])

    def test_new_tools_not_counted_as_review_extras(self):
        extras = (STOCK_TOOLS | {"trailers", "decide"}) \
            - self.check.EXPECTED_MCP_TOOLS \
            - set(self.check.holyarrs_mcp.NEW_TOOLS)
        self.assertEqual(extras, set())


if __name__ == "__main__":
    unittest.main()