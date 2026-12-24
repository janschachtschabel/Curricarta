"""What several of the deploy tests read: the repository's root, the deploy files parsed, and how a workflow,
a Dockerfile and the settings are read for the same question. No test changes what is parsed here."""

import re
import tomllib
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

from app.embedding.models import EMBEDDING_FILES
from tests.support import make_settings

ROOT = Path(__file__).resolve().parents[3]
DEPLOY = ROOT / "deploy"


def parsed(path: Path) -> dict[Any, Any]:
    """A YAML file's content."""
    content: dict[Any, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return content


COMPOSE: dict[str, Any] = parsed(DEPLOY / "docker-compose.yml")
# The converter's file, laid over the one above
CONVERTER: dict[str, Any] = parsed(DEPLOY / "docker-compose.converter.yml")
HELM: dict[str, Any] = parsed(DEPLOY / "helm-values.example.yaml")
PYPROJECT: dict[str, Any] = tomllib.loads((ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8"))
# What switches the interpretation on (app/core/settings_work.py): set for the API and every worker alike
INTERPRETATION = ("INTERPRETATION_ENABLED", "EMBEDDING_MODELS")
TMP = "/tmp"  # noqa: S108 - a path in the container, read off the file: no temporary file is made


def embedder_start_s() -> float:
    """How long an embedder may take until it answers /health: it reads and hashes every embedding
    model's files first, a megabyte a second from a slow volume, and half as long again for the rest."""
    return 1.5 * sum(file.size for files in EMBEDDING_FILES.values() for file in files) / 1_000_000


def triggers_of(workflow: dict[Any, Any]) -> dict[str, Any]:
    """What starts a workflow: PyYAML reads the key "on" as YAML 1.1 does, as True."""
    triggers: dict[str, Any] = workflow["on"] if "on" in workflow else workflow[True]
    return triggers


def runs_of(job: dict[str, Any]) -> list[str]:
    """The command of each step of a workflow's job, empty for a step that uses an action."""
    return [str(step.get("run", "")) for step in job["steps"]]


def final_stage(dockerfile: str) -> str:
    return re.split(r"(?m)^FROM ", dockerfile)[-1]


def uploads_at_once_mib() -> int:
    """What the uploads a replica takes at once hold in /tmp: each up to MAX_UPLOAD_MB and 1 MiB for its
    form."""
    settings = make_settings()
    return settings.max_concurrent_uploads * (settings.max_upload_mb + 1)
