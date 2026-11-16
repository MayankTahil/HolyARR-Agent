import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock

from pi_os_admin.config import defaults
from pi_os_admin.model_settings import auxiliary_body, pi_model, output_budget, thinking_modes, default_thinking
from pi_os_admin.graph import CompletionDefaults
from pi_os_admin.telemetry import emit

REPO = Path(__file__).resolve().parents[1]


class RouterConfigurationTests(unittest.TestCase):
    def test_off_is_explicit_and_unknown_endpoints_keep_existing_behavior(self):
        cfg = defaults(); model = cfg['model']
        self.assertEqual(default_thinking(model, cfg), 'off')
        self.assertEqual(pi_model(model, 'off')['compat']['thinkingFormat'], 'qwen-chat-template')
        self.assertNotIn('compat', pi_model(model, 'low'))
        model['id'] = 'router-alias'
        self.assertEqual(thinking_modes(model), ['low', 'medium'])
        self.assertEqual(default_thinking(model, cfg), 'low')
        model['pi_compat'] = {'thinkingFormat':'chat-template', 'chatTemplateKwargs':{'enable_thinking':{'$var':'thinking.enabled'}}}
        self.assertEqual(default_thinking(model, cfg), 'off')
        cfg['workspace'] = {'default_thinking':'medium'}
        self.assertEqual(default_thinking(model, cfg), 'medium')

    def test_managed_defaults_and_explicit_alias_settings(self):
        model = defaults()['model']
        self.assertFalse(auxiliary_body(model)['chat_template_kwargs']['enable_thinking'])
        model.update(id='nvidia/qwen/qwen3.8-27b', auxiliary_extra_body={'reasoning_effort': 'none'})
        self.assertEqual(auxiliary_body(model), {'reasoning_effort': 'none'})
        model['auxiliary_extra_body'] = {}
        self.assertEqual(auxiliary_body(model), {})
        self.assertNotIn('api_key', pi_model(model))
        model['pi_compat'] = {'maxTokensField': 'max_completion_tokens'}
        self.assertEqual(output_budget(model, 1024), {'max_completion_tokens':1024})

    def test_opt_in_private_telemetry_does_not_serialize_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = {'model': {'api_key': 'synthetic-secret'}}
            emit(config, root, 'model_call', seconds=1)
            self.assertFalse((root/'performance.jsonl').exists())
            config['telemetry'] = True
            emit(config, root, 'model_call', seconds=1)
            path = root/'performance.jsonl'
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertNotIn('synthetic-secret', path.read_text())
            self.assertEqual(json.loads(path.read_text())['seconds'], 1)


class GraphRouterTests(unittest.IsolatedAsyncioTestCase):
    async def test_graph_uses_enforced_token_field_and_explicit_reasoning(self):
        upstream = AsyncMock()
        adapter = CompletionDefaults(upstream, {'reasoning_effort':'none'}, 'max_completion_tokens')
        await adapter.create(max_tokens=2048, messages=[{'role':'user','content':'Synthetic extraction'}])
        request = upstream.create.call_args.kwargs
        self.assertNotIn('max_tokens', request)
        self.assertEqual(request['max_completion_tokens'], 2048)
        self.assertEqual(request['extra_body'], {'reasoning_effort':'none'})
