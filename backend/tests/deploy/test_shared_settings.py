"""What the beat of the batches starts in a worker a route starts in the API (app/batches/beat.py; plan M4v
B2): each setting such a start reads must be the same for both, in every deploy file, and the operator is
told so."""

import inspect
import re
from typing import Any

import pytest

from app.api import document_access, source_content
from app.batches import beat, prepare, spend
from app.batches.beat import SHARED_SETTINGS
from app.core.settings import Settings
from app.pipeline import start
from app.sources import convert_start, fetch_start
from app.usage import admission
from tests.deploy.files import COMPOSE, CONVERTER, HELM, ROOT

# The sources of a start: the beat, what it calls, and what that asks of the settings
STARTS = (beat, prepare, spend, convert_start, fetch_start, start, document_access, source_content, admission)
# Read by a start, yet not shared:
OWN = {
    "batch_jobs_at_once",  # the beat's alone: no route reads it
    "public_access",  # asked for visitors alone; a batch runs as an account
    "extract_concurrency",  # the figures', which the workers alone reckon and compare
}


def under(environment: dict[str, Any], *more: dict[str, Any]) -> dict[str, Any]:
    """The variables of a container, a later part's over an earlier's."""
    merged = dict(environment)
    for part in more:
        merged |= part
    return merged


def environments() -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    """Per deployment the variables of the API and of the worker that takes extract.run."""
    base, over = COMPOSE["services"], CONVERTER["services"]
    assert "extract.run" in HELM["worker"]["env"]["WORKER_KINDS"]
    return {
        "compose": (base["api"]["environment"], base["worker"]["environment"]),
        "compose with the converter": (
            under(base["api"]["environment"], over["api"]["environment"]),
            under(base["worker"]["environment"], over.get("worker", {}).get("environment", {})),
        ),
        "helm": (under(HELM["env"], HELM["api"]["env"]), under(HELM["env"], HELM["worker"]["env"])),
    }


@pytest.mark.parametrize("deployment", ["compose", "compose with the converter", "helm"])
def test_the_beat_s_worker_has_the_settings_the_api_has(deployment: str) -> None:
    api, worker = environments()[deployment]

    for name in SHARED_SETTINGS:
        default = Settings.model_fields[name].default
        assert api.get(name.upper(), default) == worker.get(name.upper(), default), name


def fields_behind(name: str) -> set[str]:
    """The fields read by ``settings.<name>``: itself, or those a property puts together."""
    if name in Settings.model_fields:
        return {name}
    read = inspect.getattr_static(Settings, name)
    assert isinstance(read, property) and read.fget is not None, name
    found = set(re.findall(r"\bself\.(\w+)", inspect.getsource(read.fget)))
    return set().union(*(fields_behind(each) for each in found))


def test_every_setting_a_start_reads_is_shared() -> None:
    read = {
        field
        for module in STARTS
        for name in re.findall(
            r"\bsettings\.([a-z_]+)", re.sub(r"app\.core\.settings\b.*", "", inspect.getsource(module))
        )
        for field in fields_behind(name)
    }

    assert {"conversion_engines", "url_imports_per_minute"} <= read
    assert read - OWN <= set(SHARED_SETTINGS)
    assert read >= OWN  # an exception nobody reads any more goes


def test_the_shared_settings_are_told_to_the_operator() -> None:
    text = (ROOT / "docs" / "uebergabe" / "konfiguration.md").read_text(encoding="utf-8")
    cluster = text.split("## Für einen Cluster", 1)[1].split("\n## ", 1)[0]
    [paragraph] = [
        part for part in re.split(r"\n(?=- )", cluster) if part.startswith("- Was ein Start liest")
    ]
    compose = (ROOT / "deploy" / "docker-compose.yml").read_text(encoding="utf-8")
    anchor = compose.split("x-app: &app", 1)[1].split("\nservices:", 1)[0]
    helm = (ROOT / "deploy" / "helm-values.example.yaml").read_text(encoding="utf-8")
    everywhere = helm.split("\nenv:", 1)[1].split("\npodSpec:", 1)[0]

    for name in SHARED_SETTINGS:
        assert f"`{name.upper()}`" in paragraph, name
        assert name.upper() in anchor and name.upper() in everywhere, name
