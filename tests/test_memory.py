import concurrent.futures
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from pi_os_admin.adapters import request_json
from pi_os_admin.config import defaults, load, save
from pi_os_admin.memory import dispatch, server, run_worker
from pi_os_admin.store import Store


def episode(**changes):
    return {"project": "demo", "goal": "Restore service", "action": "Restart unit",
            "result": "Service recovered", "evidence": "Health probe returned 200",
            "lesson": "Check logs before retrying", "environment": "Ubuntu 24.04",
            "status": "verified", **changes}


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = Store(self.root / "memory.sqlite3")
        self.config = defaults()
        save(self.config, self.root)

    def tearDown(self):
        self.temp.cleanup()

    def test_atomic_idempotent_concurrent_record(self):
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda _: self.store.record(episode(request_key="retry-1"), ["letta", "graph"]), range(16)))
        self.assertEqual(len({r["id"] for r in results}), 1)
        self.assertEqual(sum(x["count"] for x in self.store.status()), 2)
        with self.assertRaises(ValueError):
            self.store.record(episode(request_key="retry-1", result="different"))

    def test_projects_are_separate(self):
        self.store.record(episode())
        self.assertEqual(self.store.recall("other", "service"), [])
        self.assertEqual(len(self.store.recall("demo", "service")), 1)
        with self.assertRaises(ValueError):
            self.store.recall("../secret", "service")

    def test_correction_hides_old_record_and_queues_removal(self):
        old = self.store.record(episode(), ["graph"])["id"]
        new = self.store.record(episode(supersedes=old, result="Correction: still unhealthy"), ["graph"])["id"]
        self.assertEqual([r["id"] for r in self.store.recall("demo", "", 10)], [new])
        with self.assertRaises(ValueError):
            self.store.record(episode(project="other", supersedes=new))

    def test_forget_removes_local_content_and_cancels_indexing(self):
        identity = self.store.record(episode(), ["letta", "graph"])["id"]
        self.store.forget("demo", identity, ["letta", "graph"])
        self.assertEqual(self.store.get(identity)["payload"], {})
        self.assertEqual(self.store.recall("demo", "service"), [])
        self.assertEqual(self.store.pending()["action"], "remove")

    def test_verified_requires_evidence(self):
        with self.assertRaises(ValueError):
            self.store.record(episode(evidence=""))
        self.assertTrue(self.store.record(episode(evidence="", status="hypothesis"))["durable"])

    def test_projection_failure_keeps_journal_and_retry(self):
        self.config["letta"].update(enabled=True, agent_id="memory-agent")
        save(self.config, self.root)
        self.store.record(episode(), ["letta"])
        with patch("pi_os_admin.adapters.project_letta", side_effect=TimeoutError()):
            run_worker(self.root, once=True)
        self.assertEqual(len(self.store.recall("demo", "service")), 1)
        self.assertIsNone(self.store.pending())  # backoff, not lost work
        self.assertEqual(self.store.status()[0]["status"], "pending")

    def test_disabled_graph_does_not_import_optional_dependency(self):
        result = dispatch(self.config, self.store, "recall", {"project": "demo", "query": "service"})
        self.assertEqual(result["journal"], [])
        self.assertEqual(result["warnings"], [])

    def test_api_auth_and_actual_record_recall(self):
        self.config["memory"]["port"] = 0
        instance = server(self.config, self.store)
        thread = threading.Thread(target=instance.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{instance.server_port}"
        token = self.config["memory"]["token"]
        try:
            with self.assertRaises(HTTPError) as error:
                request_json(url + "/healthz", "wrong")
            self.assertEqual(error.exception.code, 401)
            error.exception.close()
            result = request_json(url + "/v1/record", token, episode())
            recalled = request_json(url + "/v1/recall", token, {"project": "demo", "query": "service"})
            self.assertEqual(recalled["journal"][0]["id"], result["id"])
            with self.assertRaises(HTTPError) as invalid:
                request_json(url + "/v1/record", token, {"project": "demo"})
            self.assertEqual(invalid.exception.code, 400)
            invalid.exception.close()
        finally:
            instance.shutdown()
            instance.server_close()
            thread.join()

    def test_config_validation_and_secret_permissions(self):
        self.assertEqual((self.root / "config.json").stat().st_mode & 0o777, 0o600)
        self.config["model"]["base_url"] = "file:///etc/passwd"
        save(self.config, self.root)
        with self.assertRaises(ValueError):
            load(self.root)


if __name__ == "__main__":
    unittest.main()


class LettaProjectionTests(unittest.TestCase):
    def test_native_projection_requires_verified_receipt_and_valid_scope(self):
        from pi_os_admin.adapters import project_letta
        from subprocess import CompletedProcess
        config=defaults();config['letta'].update(enabled=True,agent_id='fixture-agent')
        experience={'id':'98f524d1-6f09-4467-875f-b806cb6e1710','project':'demo','payload':episode()}
        with patch('pi_os_admin.adapters.subprocess.run') as run:
            run.return_value=CompletedProcess([],0,'{"action":"add","verified":true}','')
            self.assertTrue(project_letta(config,experience,'add')['verified'])
            self.assertNotIn(config['letta']['api_key'],str(run.call_args.args))
            run.return_value=CompletedProcess([],0,'{"action":"add","verified":false}','')
            with self.assertRaisesRegex(ValueError,'verification'):project_letta(config,experience,'add')
            run.return_value=CompletedProcess([],1,'','private upstream data')
            with self.assertRaisesRegex(ValueError,'verification'):project_letta(config,experience,'remove')
            with self.assertRaises(ValueError):project_letta(config,{**experience,'project':'../other'},'add')

    def test_incomplete_graph_extraction_is_bounded_and_source_remains(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory)/'memory.sqlite3')
            identity=store.record(episode(),['graph'])['id']
            for attempt in range(3):
                with store.connect() as db:db.execute('UPDATE outbox SET due=0')
                store.finish(store.pending(),'IncompleteExtraction')
            self.assertIsNone(store.pending())
            self.assertEqual(store.projection_status('demo')[0]['status'],'incomplete')
            self.assertEqual(store.recall('demo','service')[0]['id'],identity)
            store.reindex(['graph'])
            self.assertIsNotNone(store.pending())

    def test_graph_warning_detection_is_scoped(self):
        import logging
        from pi_os_admin.graph import ExtractionWarnings, _extraction
        observer=ExtractionWarnings('one')
        record=logging.LogRecord('graphiti_core',30,'',0,'Target entity not found in nodes for edge relation',(),None)
        token=_extraction.set('other');observer.emit(record);self.assertEqual(observer.rejected,0)
        _extraction.reset(token)
        token=_extraction.set('one');observer.emit(record);self.assertEqual(observer.rejected,1)
        _extraction.reset(token)
