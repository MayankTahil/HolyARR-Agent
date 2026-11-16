"""Optional Graphiti projection with local CPU embeddings and no cloud defaults."""
import asyncio
import json
import logging
from contextvars import ContextVar
import os
import re
import time
from datetime import datetime, timezone
from functools import lru_cache
from types import SimpleNamespace
from .model_settings import auxiliary_body
from .config import home
from .telemetry import emit

EXTRACTION_GUIDANCE = ('Extract each explicitly named endpoint of a relationship as an entity. '
    'Use consistent entity names in nodes and edges. Do not invent an entity or a relationship '
    'to fill a schema; an observation about one entity may have no relationships. '
    'An explicitly negated relationship still has named endpoints: extract both entities '
    'and preserve the negation in the relationship fact. Never turn a negative claim into an affirmative one.')
_extraction = ContextVar('astra_graph_extraction', default=None)


class IncompleteExtraction(ValueError):
    """The source is saved, but one or more extracted relations were discarded."""


def omitted_explicit_negation(payload,edges):
    # This narrow omission check does not claim general semantic completeness.
    text=json.dumps(payload,ensure_ascii=False)
    return not edges and bool(re.search(r"\b(?:does not|doesn't|never)\s+(?:use|depend on|call|connect to|store\b|send\b)",text,re.I))


class ExtractionWarnings(logging.Handler):
    def __init__(self, identity):
        super().__init__(); self.identity = identity; self.rejected = 0

    def emit(self, record):
        if _extraction.get() == self.identity and 'entity not found in nodes for edge' in record.getMessage().lower():
            self.rejected += 1


class CompletionDefaults:
    """Supply model-specific request defaults through Graphiti's client interface."""
    def __init__(self, completions, extra_body, token_field='max_tokens'):
        self.completions, self.extra_body, self.token_field = completions, extra_body, token_field

    async def create(self, **kwargs):
        if self.token_field == 'max_completion_tokens' and 'max_tokens' in kwargs:
            kwargs['max_completion_tokens'] = kwargs.pop('max_tokens')
        kwargs["extra_body"] = {**self.extra_body, **kwargs.get("extra_body", {})}
        # vLLM constrains JSON syntax, but does not insert schema descriptions
        # into the model's prompt. Supply their semantics as well as the grammar.
        schema = kwargs.get("response_format", {}).get("json_schema", {}).get("schema")
        if schema:
            messages = [dict(message) for message in kwargs["messages"]]
            messages[-1]["content"] += "\nReturn JSON matching this schema:\n" + json.dumps(schema)
            kwargs["messages"] = messages
        return await self.completions.create(**kwargs)


@lru_cache(maxsize=1)
def encoder(name, revision=None):
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(name, revision=revision, device="cpu", trust_remote_code=False)


def encode(config, data):
    started, cpu = time.perf_counter(), time.process_time()
    cold = encoder.cache_info().currsize == 0
    try:
        return encoder(config['graph']['embedding_model'], config['graph'].get('embedding_revision')).encode(data, normalize_embeddings=True)
    finally:
        emit(config, home(), 'embedding', seconds=time.perf_counter()-started,
             process_cpu_seconds=time.process_time()-cpu, cold=cold,
             items=1 if isinstance(data,str) else len(data))


def client(config):
    os.environ.setdefault("SEMAPHORE_LIMIT", "1")
    os.environ.setdefault("GRAPHITI_TELEMETRY_ENABLED", "false")
    from graphiti_core import Graphiti
    from graphiti_core.embedder.client import EmbedderClient
    from graphiti_core.cross_encoder.client import CrossEncoderClient
    from graphiti_core.llm_client.config import LLMConfig
    from graphiti_core.llm_client.openai_generic_client import OpenAIGenericClient
    from openai import AsyncOpenAI

    class CPUEmbedder(EmbedderClient):
        async def create(self, input_data):
            text = input_data if isinstance(input_data, str) else " ".join(input_data)
            return (await asyncio.to_thread(encode, config, text)).tolist()

        async def create_batch(self, input_data_list):
            return (await asyncio.to_thread(encode, config, input_data_list)).tolist()

    class CPURanker(CrossEncoderClient):
        async def rank(self, query, passages):
            if not passages:
                return []
            vectors = await CPUEmbedder().create_batch([query, *passages])
            scores = [(p, sum(a*b for a, b in zip(vectors[0], v))) for p, v in zip(passages, vectors[1:])]
            return sorted(scores, key=lambda item: item[1], reverse=True)

    graph, model = config["graph"], config["model"]
    transport = AsyncOpenAI(base_url=model["base_url"], api_key=model["api_key"])
    extra = graph.get("llm_extra_body", auxiliary_body(model))
    adapter = SimpleNamespace(chat=SimpleNamespace(completions=CompletionDefaults(transport.chat.completions, extra,
                              model.get('pi_compat', {}).get('maxTokensField', 'max_tokens'))),
                              close=transport.close)
    graph_model = graph.get('llm_model') or model['id']
    llm = OpenAIGenericClient(config=LLMConfig(model=graph_model, small_model=graph_model,
        base_url=model["base_url"], api_key=model["api_key"]), max_tokens=min(4096, model['max_tokens']), client=adapter)
    return Graphiti(graph["uri"], graph["user"], graph["password"], llm_client=llm,
                    embedder=CPUEmbedder(), cross_encoder=CPURanker())


async def project(config, experience, action):
    from graphiti_core.nodes import EpisodeType, EpisodicNode
    from graphiti_core.errors import NodeNotFoundError
    graph = client(config)
    logger = logging.getLogger('graphiti_core')
    observer = ExtractionWarnings(experience['id'])
    token = _extraction.set(experience['id'])
    logger.addHandler(observer)
    try:
        await graph.build_indices_and_constraints()
        # Delete an earlier partial/indexed episode before retrying the same stable ID.
        try:
            await EpisodicNode.get_by_uuid(graph.driver, experience["id"])
        except NodeNotFoundError:
            pass
        else:
            await graph.remove_episode(experience["id"])
        if action == "add":
            timestamp = datetime.fromtimestamp(experience["created"], timezone.utc)
            previous = await graph.retrieve_episodes(timestamp, group_ids=[experience["project"]])
            # In Graphiti 0.30, uuid selects an already-persisted episode rather
            # than assigning an ID to a new episode. Seed it before extraction.
            episode = EpisodicNode(uuid=experience["id"], name=experience["id"],
                group_id=experience["project"], source=EpisodeType.json,
                content=json.dumps(experience["payload"]),
                source_description="Pi-OS-Admin experience " + experience["id"],
                valid_at=timestamp)
            await episode.save(graph.driver)
            result = await graph.add_episode(name=experience["id"], uuid=experience["id"],
                episode_body=json.dumps(experience["payload"]), source=EpisodeType.json,
                source_description="Pi-OS-Admin experience " + experience["id"],
                reference_time=timestamp, previous_episode_uuids=[item.uuid for item in previous],
                group_id=experience["project"], custom_extraction_instructions=EXTRACTION_GUIDANCE)
            if observer.rejected or omitted_explicit_negation(experience['payload'],result.edges):
                raise IncompleteExtraction('Graph extraction discarded inconsistent relationships')
            return {'state':'indexed', 'relationships':len(result.edges), 'entities':len(result.nodes),
                    'coverage':'consistency_checked; semantic completeness not guaranteed'}
        return {'state':'removed'}
    finally:
        logger.removeHandler(observer)
        _extraction.reset(token)
        await graph.close()
        await graph.llm_client.client.close()


async def recall(config, project_name, query, limit):
    graph = client(config)
    try:
        edges = await graph.search(query, group_ids=[project_name], num_results=limit)
        return [{"fact": edge.fact, "id": edge.uuid, "experience_ids": edge.episodes,
                 "valid_at": str(edge.valid_at), "invalid_at": str(edge.invalid_at)} for edge in edges]
    finally:
        await graph.close()
        await graph.llm_client.client.close()
