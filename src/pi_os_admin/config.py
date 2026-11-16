"""Validated JSON configuration; secrets live outside the checkout."""
import json
import os
import re
import secrets
from pathlib import Path
from urllib.parse import urlparse


def home():
    return Path(os.environ.get("PI_OS_ADMIN_HOME", "~/.local/share/pi-os-admin")).expanduser().resolve()


def defaults():
    return {
        "model": {"base_url": "http://127.0.0.1:8000/v1", "id": "Qwen/Qwen3.8-27B-FP8",
                  "api_key": "local-model", "context_window": 49152, "max_tokens": 8192},
        "memory": {"port": 7431, "token": secrets.token_urlsafe(32)},
        "letta": {"enabled": False, "base_url": "http://127.0.0.1:4500/v1",
                  "agent_id": "", "api_key": secrets.token_urlsafe(32)},
        "graph": {"enabled": False, "uri": "bolt://127.0.0.1:7687", "user": "neo4j",
                  "password": secrets.token_urlsafe(24), "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
                  "embedding_revision": "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"},
        "inference": {"gpu_memory_utilization": 0.65, "max_num_seqs": 2,
                      "extra_args": ["--enable-auto-tool-choice", "--tool-call-parser", "qwen3_coder",
                                     "--reasoning-parser", "qwen3"]},
    }


def save(config, root=None):
    root = Path(root or home())
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = root / "config.json.tmp"
    with open(temp, "w", encoding="utf-8") as stream:
        os.chmod(temp, 0o600)
        json.dump(config, stream, indent=2)
        stream.write("\n")
    temp.replace(root / "config.json")


def load(root=None):
    root = Path(root or home())
    config = json.loads((root / "config.json").read_text())
    for key in ("model", "letta"):
        url = urlparse(config[key]["base_url"])
        if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password:
            raise ValueError(f"{key}.base_url must be an HTTP(S) URL without embedded credentials")
    if not 1024 <= int(config["memory"]["port"]) <= 65535:
        raise ValueError("memory.port must be between 1024 and 65535")
    if len(config["memory"]["token"]) < 24:
        raise ValueError("memory.token must have at least 24 characters")
    if not 1024 <= config["model"]["max_tokens"] < config["model"]["context_window"]:
        raise ValueError("max_tokens must be >= 1024 and smaller than context_window")
    if not 0.1 <= config["inference"]["gpu_memory_utilization"] <= 0.9:
        raise ValueError("inference GPU allocation must be between 0.1 and 0.9")
    if not 1 <= config["inference"]["max_num_seqs"] <= 32:
        raise ValueError("max_num_seqs must be between 1 and 32")
    if not isinstance(config["inference"]["extra_args"], list) or not all(
        isinstance(x, str) for x in config["inference"]["extra_args"]
    ):
        raise ValueError("inference.extra_args must be a list of arguments")
    return config


def project_name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", value):
        raise ValueError("project must contain 1–64 letters, digits, dots, underscores, or hyphens")
    return value
