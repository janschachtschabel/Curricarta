"""What deploy/docker-compose.converter.yml promises, read off the file (plan M1 3b): laid over the
service's Compose file, it adds Docling's conversions - the converter, a worker of the converter's image
taking them alone, its models from a volume, read-only, fetched once by a service run by hand - and has
the API offer Docling first. Without it the API offers pdfplumber alone, and no Docling job waits for a
worker that is not there. Under a profile of its own it holds the embedder as well (plan M3b D3), a worker of
the same image for embed.run alone: whoever does not ask for the profile gets nothing new."""

import re
from typing import Any

import pytest

from app.conversion.job import DOCLING_KIND
from app.conversion.models import MODELS_DIR
from app.core.settings import Settings
from app.jobs.worker import RELEASE_WAIT_S
from app.pipeline.interpretation import EMBED_KIND
from tests.deploy.files import COMPOSE, CONVERTER, DEPLOY, INTERPRETATION, ROOT, TMP, embedder_start_s
from tests.deploy.test_compose import SHUTDOWN_RESERVE_S, _seconds

TEXT = (DEPLOY / "docker-compose.converter.yml").read_text(encoding="utf-8")
SERVICES: dict[str, Any] = CONVERTER["services"]
OURS = ["converter", "models", "embedder", "embedding-models"]
# The workers of the converter's image, and the services that fetch their models
WORKERS = ["converter", "embedder"]
FETCHES = ["models", "embedding-models"]


def test_no_variable_of_the_developers_environment_is_read() -> None:
    assert not re.search(r"\$\{?[A-Za-z_]", TEXT)


@pytest.mark.parametrize("name", SERVICES)
def test_no_variable_passes_through_from_the_shell_or_a_file(name: str) -> None:
    service = SERVICES[name]

    assert "env_file" not in service
    environment = service.get("environment", {})
    assert isinstance(environment, dict), "a list may name a variable without its value"
    assert all(isinstance(value, str) and value for value in environment.values()), environment


def test_it_brings_no_secret_or_port_of_its_own() -> None:
    # its workers read the service's secrets, as files, by their names in the base file
    assert "secrets" not in CONVERTER
    assert not any(service.get("ports") for service in SERVICES.values())
    for name in WORKERS:
        assert SERVICES[name]["environment"]["DATABASE_URL_FILE"].startswith("/run/secrets/"), name


@pytest.mark.parametrize("name", WORKERS)
def test_a_stopping_worker_may_finish_its_job_before_docker_kills_it(name: str) -> None:
    worker = SERVICES[name]
    default = Settings.model_fields["job_shutdown_grace_s"].default
    grace = float(worker["environment"].get("JOB_SHUTDOWN_GRACE_S", default))

    # the worker's stop, but neither a conversion nor an embedding asks the language model: no reservation is
    # handed back, the wait for hand-backs ends at once
    assert _seconds(worker["stop_grace_period"]) >= grace + RELEASE_WAIT_S + SHUTDOWN_RESERVE_S


def test_the_converter_is_set_up_as_the_service_s_other_workers_are() -> None:
    # anchors do not cross files: what the base file gives its services, the converter repeats - a setting
    # added there and not here would leave the converter without it
    app = COMPOSE["x-app"]

    assert set(SERVICES["converter"]["secrets"]) == set(app["secrets"])
    assert app["environment"].items() <= SERVICES["converter"]["environment"].items()


def test_the_embedder_holds_no_model_key() -> None:
    # the database and the store are all it reaches: what the converter has, less the pepper, which only the
    # API asks for (docs/uebergabe/konfiguration.md)
    embedder, converter = SERVICES["embedder"], SERVICES["converter"]
    shared = {
        name: value
        for name, value in COMPOSE["x-app"]["environment"].items()
        if name != "API_KEY_PEPPER_FILE"
    }

    assert set(embedder["secrets"]) == set(converter["secrets"]) - {"api_key_pepper"}
    assert shared.items() <= embedder["environment"].items()
    assert not [name for name in embedder["environment"] if "OPENAI" in name or "PEPPER" in name]


@pytest.mark.parametrize("name", FETCHES)
def test_a_fetch_of_models_holds_no_secret(name: str) -> None:
    # they alone ask Hugging Face and GitHub: the database's address and the store's keys stay away
    assert "secrets" not in SERVICES[name]
    assert not [variable for variable in SERVICES[name]["environment"] if variable.endswith("_FILE")]


@pytest.mark.parametrize("name", OURS)
def test_its_services_run_without_privileges_on_a_read_only_root(name: str) -> None:
    service = SERVICES[name]

    assert service["read_only"] is True
    assert service["cap_drop"] == ["ALL"]
    assert "no-new-privileges:true" in service["security_opt"]
    assert service["image"] == "curricarta-convert:local"


def test_the_converter_s_image_is_built_with_docling_and_nothing_from_the_host() -> None:
    build = SERVICES["converter"]["build"]

    assert not {"secrets", "ssh"} & set(build)
    # a mapping of literal values: a list ("- VENV") would take the shell's VENV
    assert build["args"] == {"VENV": "convert"}
    assert build["dockerfile"] == "deploy/api.Dockerfile"


def test_the_converter_takes_docling_s_conversions_alone_with_the_time_they_take() -> None:
    converter = SERVICES["converter"]

    assert converter["command"] == ["python", "-m", "app.jobs.worker"]
    assert converter["environment"]["WORKER_KINDS"] == DOCLING_KIND
    # some 4 s a page on four cores: 800 pages (MAX_PDF_PAGES) take near an hour
    timeout = float(converter["environment"]["CONVERT_TIMEOUT_S"])
    limit = Settings.model_fields["convert_timeout_s"].metadata
    assert timeout >= 800 * 4 and all(getattr(bound, "le", timeout) >= timeout for bound in limit)
    assert converter["restart"] == "unless-stopped"
    # the API waits for its first healthy check: the image's every 30 s would hold up a start
    assert "test" not in converter["healthcheck"] and converter["healthcheck"]["interval"] == "5s"
    assert converter["depends_on"]["migrate"] == {"condition": "service_completed_successfully"}


def test_the_converter_reads_the_models_and_the_fetch_alone_writes_them() -> None:
    folder = MODELS_DIR.as_posix()

    assert SERVICES["converter"]["volumes"] == [f"models:{folder}:ro"]
    assert SERVICES["models"]["volumes"] == [f"models:{folder}"]
    assert "models" in CONVERTER["volumes"]


def test_the_models_are_fetched_once_by_hand_never_on_a_start() -> None:
    models = SERVICES["models"]

    assert models["profiles"] == ["models"]  # `up` leaves it; `run --rm models` runs it
    assert models["command"] == ["python", "-m", "app.conversion.fetch_models", MODELS_DIR.as_posix()]
    # the image keeps Hugging Face offline: the fetch alone may ask it
    assert models["environment"]["HF_HUB_OFFLINE"] == "0"
    # its root is read-only and the service's user has no home: Hugging Face's library keeps its refs, and
    # hf-xet its logs and chunks, under HF_HOME, which the tmpfs holds; plain downloads keep no chunks there
    assert models["environment"]["HF_HOME"].startswith(f"{TMP}/")
    assert TMP in [entry.split(":", 1)[0] for entry in models["tmpfs"]]
    assert models["environment"]["HF_HUB_DISABLE_XET"] == "1"
    assert "HF_HUB_OFFLINE" not in SERVICES["converter"]["environment"]
    assert models.get("restart", "no") == "no"


def test_the_interpretation_adds_nothing_where_nobody_asks_for_it() -> None:
    # an installation with these files starts what it started before: no further service, no other setting,
    # nothing that waits for the embedder. What it needs lies in volumes and secrets that were there
    asked_for = {"embedder": ["interpretation"], "embedding-models": ["embedding-models"]}
    profiles = {name: service["profiles"] for name, service in SERVICES.items() if "profiles" in service}

    assert profiles == {"models": ["models"], **asked_for}
    assert set(CONVERTER["volumes"]) == {"models"}
    for name, service in [*COMPOSE["services"].items(), *SERVICES.items()]:
        if name not in asked_for:
            assert not set(INTERPRETATION) & set(service.get("environment", {})), name
            assert not set(asked_for) & set(service.get("depends_on", {})), name


def test_the_embedder_takes_the_embedding_alone() -> None:
    embedder = SERVICES["embedder"]

    assert embedder["command"] == ["python", "-m", "app.jobs.worker"]
    assert embedder["environment"]["WORKER_KINDS"] == EMBED_KIND
    assert embedder["restart"] == "unless-stopped"
    assert embedder["depends_on"] == SERVICES["converter"]["depends_on"]


def test_the_embedder_and_the_other_services_are_switched_on_by_the_same_values() -> None:
    # the API and the workers take them from the base file's anchor, where they stand as comments; the
    # embedder, which runs only when it is asked for, has them set. Other models there than here, and a
    # search would wait for vectors nobody makes
    base = (DEPLOY / "docker-compose.yml").read_text(encoding="utf-8")
    anchor = base.split("environment: &app-env", 1)[1].split("\nservices:", 1)[0]
    embedder = SERVICES["embedder"]["environment"]

    assert embedder["INTERPRETATION_ENABLED"] == "true"
    assert embedder["EMBEDDING_MODELS"] == "moz"
    for name in INTERPRETATION:
        [offered] = re.findall(rf"(?m)^    # {name}: (.+)$", anchor)
        assert offered.strip('"') == embedder[name], name


def test_the_embedder_is_not_called_unhealthy_while_it_reads_its_models() -> None:
    # it hashes their files before /health answers
    healthcheck = SERVICES["embedder"]["healthcheck"]

    assert set(healthcheck) == {"start_period"}  # the check itself is the image's
    assert _seconds(healthcheck["start_period"]) >= embedder_start_s()


BOTH = "docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.converter.yml"
# An image built before the embedding came has no app.embedding, and one of an older state checks the files
# against its older list: the build comes first each time
SWITCH_ON = [
    f"{BOTH} build converter",
    f"{BOTH} run --rm embedding-models",
    f"{BOTH} --profile interpretation up -d",
]
# up, not start: a container kept from before runs on with the old image
UPDATE = [
    f"{BOTH} build converter",
    f"{BOTH} --profile interpretation stop embedder",
    f"{BOTH} run --rm embedding-models",
    f"{BOTH} --profile interpretation up -d --build",
]


def test_the_readme_names_the_steps_that_switch_the_embedder_on_and_update_it() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = readme[readme.index("Der Einbetter (`embedder`, Profil `interpretation`)") :].split("\n#", 1)[0]
    blocks = [block.splitlines() for block in re.findall(r"```bash\n(.*?)```", section, re.DOTALL)]

    assert blocks == [SWITCH_ON, UPDATE]
    # up starts the converter too, and the API waits for it: Docling's models are fetched before
    assert "run --rm models" in section.split("```bash", 1)[0]


def test_the_file_s_head_names_the_same_steps() -> None:
    head = TEXT.split("services:", 1)[0]
    commands = re.findall(r"(?m)^#   (docker compose .+)$", head)

    assert commands[-len(SWITCH_ON) :] == SWITCH_ON
    assert f"{BOTH} run --rm models" in commands[: -len(SWITCH_ON)]


def test_the_embedding_s_models_are_fetched_by_hand_as_docling_s_are() -> None:
    fetch, folder = SERVICES["embedding-models"], MODELS_DIR.as_posix()

    # beside Docling's in one volume: the embedder reads it, the fetch writes it
    assert SERVICES["embedder"]["volumes"] == [f"models:{folder}:ro"]
    assert fetch["volumes"] == [f"models:{folder}"]
    assert fetch["command"] == ["python", "-m", "app.embedding.fetch_models", folder]
    assert fetch["environment"] == SERVICES["models"]["environment"]
    assert TMP in [entry.split(":", 1)[0] for entry in fetch["tmpfs"]]
    assert "HF_HUB_OFFLINE" not in SERVICES["embedder"]["environment"]
    assert fetch.get("restart", "no") == "no"


def test_the_api_offers_docling_first_once_the_converter_runs() -> None:
    # started before the converter is healthy - its models missing, it ends at its start -, the API would
    # take Docling's conversions that no worker takes: `up` fails instead
    assert SERVICES["api"] == {
        "environment": {"CONVERSION_ENGINES": "docling,pdfplumber"},
        "depends_on": {"converter": {"condition": "service_healthy"}},
    }
    # the worker starts the conversions of the batches (app/batches/beat.py)
    assert SERVICES["worker"] == {"environment": SERVICES["api"]["environment"]}
    for name in ("api", "worker"):
        assert "CONVERSION_ENGINES" not in COMPOSE["services"][name]["environment"]
