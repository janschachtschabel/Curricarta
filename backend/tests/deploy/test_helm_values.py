"""deploy/helm-values.example.yaml: what T6 can rely on when they build the chart from it."""

import ipaddress
import re
from typing import cast

import pytest

from app.api.internal import READY_TIMEOUT_S
from app.conversion.job import DOCLING_KIND
from app.conversion.models import MODELS_DIR
from app.core.settings import Settings
from app.embedding import base as embedding
from app.jobs import handlers
from app.jobs.context import JobContext
from app.pipeline.interpretation import EMBED_KIND
from tests.deploy.files import HELM as VALUES
from tests.deploy.files import INTERPRETATION, ROOT, embedder_start_s, uploads_at_once_mib
from tests.deploy.test_compose import BESIDE_THE_GRACE_S

# The pods that run python -m app.jobs.worker, each taking the kinds its WORKER_KINDS names
WORKERS = ["worker", "converter", "workerConvert", "workerCheck", "embedder"]


def mebibytes(quantity: str) -> int:
    match = re.fullmatch(r"(\d+)(Mi|Gi)", quantity)
    assert match, quantity
    return int(match.group(1)) * (1024 if match.group(2) == "Gi" else 1)


@pytest.mark.parametrize(
    ("part", "name"),
    [("image", "curricarta"), ("webImage", "curricarta-web"), ("convertImage", "curricarta-convert")],
)
def test_no_image_is_taken_by_a_tag_someone_can_move(part: str, name: str) -> None:
    # the names .github/workflows/release.yml pushes: X.Y.Z from a version tag, sha-<12> for each run
    image = VALUES[part]

    assert re.fullmatch(rf"ghcr\.io/[^/]+/{name}", image["repository"]), image
    assert re.fullmatch(r"\d+\.\d+\.\d+|sha-[0-9a-f]{12}", image["tag"]), image
    # the place for the digest production takes the image by; empty in the example
    assert re.fullmatch(r"(sha256:[0-9a-f]{64})?", image["digest"]), image
    assert "latest" not in str(image)


def test_the_probes_ask_the_internal_port() -> None:
    probes = VALUES["api"]["probes"]

    assert {probe["port"] for probe in probes.values()} == {9000}
    assert probes["readiness"]["path"] == "/ready"
    assert probes["liveness"]["path"] == "/health"


def test_readiness_waits_longer_than_ready_itself() -> None:
    # /ready waits for a pool connection and then for its query, each up to READY_TIMEOUT_S; a
    # probe that gives up sooner takes a slow database for a dead pod
    assert VALUES["api"]["probes"]["readiness"]["timeoutSeconds"] >= 2 * READY_TIMEOUT_S + 1


def test_no_container_runs_as_root_or_with_capabilities() -> None:
    pod = VALUES["podSecurityContext"]
    container = VALUES["containerSecurityContext"]

    assert pod["runAsNonRoot"] is True
    assert pod["runAsUser"] == 10001
    # a claim is mounted as it is, often as root's: the group is what lets the fetches write theirs
    assert pod["fsGroup"] == pod["runAsGroup"] == 10001
    assert container["readOnlyRootFilesystem"] is True
    assert container["capabilities"]["drop"] == ["ALL"]
    assert container["allowPrivilegeEscalation"] is False


@pytest.mark.parametrize("part", ["api", *WORKERS, "migrate", "vocab", "retention", "authorityLoad"])
def test_secrets_are_named_never_given(part: str) -> None:
    secrets = VALUES[part]["secrets"]

    assert set(secrets) == {"existingSecret", "keys"}
    assert all(isinstance(key, str) and key.isupper() for key in secrets["keys"])
    assert not {"DATABASE_URL", "API_KEY_PEPPER", "OPENAI_API_KEY"} & set(VALUES[part].get("env", {}))


def test_the_ingress_never_opens_the_internal_port() -> None:
    ingress = VALUES["ingress"]

    assert ingress["routes"]
    assert all(route["servicePort"] not in (9000, "internal") for route in ingress["routes"])


@pytest.mark.parametrize("part", WORKERS)
def test_a_stuck_worker_is_restarted_by_its_liveness_probe(part: str) -> None:
    # /health answers only while the worker's loop turns; the worker sits behind no Service, so
    # it has no readiness probe
    probes = VALUES[part]["probes"]

    # the embedder has a startup probe beside it (below)
    assert set(probes) - ({"startup"} if part == "embedder" else set()) == {"liveness"}
    assert probes["liveness"]["port"] == 9000
    assert probes["liveness"]["path"] == "/health"


@pytest.mark.parametrize("part", WORKERS)
def test_every_worker_class_may_finish_its_job_before_it_is_killed(part: str) -> None:
    worker = VALUES[part]
    default = Settings.model_fields["job_shutdown_grace_s"].default
    grace = float({**VALUES["env"], **worker["env"]}.get("JOB_SHUTDOWN_GRACE_S", default))

    assert worker["terminationGracePeriodSeconds"] >= grace + BESIDE_THE_GRACE_S


def test_every_job_kind_has_a_worker_that_takes_it(monkeypatch: pytest.MonkeyPatch) -> None:
    # the kinds the code has handlers for, Docling's and the embedding's among them (the converter's image has
    # both): a kind no WORKER_KINDS names would wait for good, and an empty one would take every kind
    monkeypatch.setattr(handlers, "find_spec", lambda name: object() if name == "docling" else None)
    monkeypatch.setattr(embedding, "installed", lambda: True)
    kinds = set(handlers.make_handlers(cast(JobContext, object())))
    taken = [VALUES[part]["env"]["WORKER_KINDS"].split(",") for part in WORKERS]

    assert all(taken) and set().union(*taken) == kinds


def test_the_converter_takes_docling_s_conversions_alone_with_its_models_read_only() -> None:
    converter = VALUES["converter"]

    assert converter["image"] == "convertImage"
    assert converter["command"] == ["python", "-m", "app.jobs.worker"]
    assert converter["env"]["WORKER_KINDS"] == DOCLING_KIND
    assert converter["env"]["CONVERT_TIMEOUT_S"] == "3600"
    assert converter["volumes"]["models"] == {
        "mountPath": MODELS_DIR.as_posix(),
        "readOnly": True,
        "existingClaim": "curricarta-models",
        "size": "2Gi",
    }
    assert converter["resources"] == {
        "requests": {"cpu": "2", "memory": "3Gi"},
        "limits": {"cpu": "4", "memory": "6Gi"},
    }
    assert converter["tmpEmptyDir"] == {"mountPath": "/tmp", "sizeLimit": "1Gi"}  # noqa: S108 - the pod's path
    assert converter["probes"] == VALUES["worker"]["probes"]
    # the API and a batch's worker offer Docling first: its conversions wait for the converter
    assert VALUES["env"]["CONVERSION_ENGINES"] == "docling,pdfplumber"


def test_the_interpretation_is_off_until_it_is_switched_on_for_every_part() -> None:
    # env is every container's: the API, the workers and the embedder read the same two values there, in the
    # example as comments. Under one part alone the others would not know of the step, or of its models
    text = (ROOT / "deploy" / "helm-values.example.yaml").read_text(encoding="utf-8")
    everywhere = text.split("\nenv:", 1)[1].split("\npodSpec:", 1)[0]

    assert VALUES["embedder"]["enabled"] is False
    for name in INTERPRETATION:
        assert name not in VALUES["env"]
        assert re.search(rf"(?m)^  # {name}: ", everywhere), name
        assert not [
            part
            for part, values in VALUES.items()
            if isinstance(values, dict) and name in values.get("env", {})
        ]


def test_the_embedder_takes_the_embedding_alone_with_its_models_read_only() -> None:
    embedder = VALUES["embedder"]

    assert embedder["image"] == "convertImage"
    assert embedder["command"] == ["python", "-m", "app.jobs.worker"]
    assert embedder["env"]["WORKER_KINDS"] == EMBED_KIND
    # the claim the converter reads, which holds both models' folders
    assert embedder["volumes"] == VALUES["converter"]["volumes"]
    assert {"requests", "limits"} <= set(embedder["resources"])


def test_the_embedder_is_not_restarted_while_it_reads_its_models() -> None:
    # it hashes their files before /health answers: until the startup probe has passed once, liveness does not
    # count
    startup = VALUES["embedder"]["probes"]["startup"]

    assert (startup["port"], startup["path"]) == (9000, "/health")
    assert startup["periodSeconds"] * startup["failureThreshold"] >= embedder_start_s()


@pytest.mark.parametrize(
    ("part", "command"),
    [
        ("modelsFetch", ["app.conversion.fetch_models", MODELS_DIR.as_posix()]),
        ("embeddingModelsFetch", ["app.embedding.fetch_models", MODELS_DIR.as_posix()]),
    ],
)
def test_models_are_fetched_by_jobs_that_alone_may_ask_the_net_and_write_them(
    part: str, command: list[str]
) -> None:
    fetch = VALUES[part]
    fetches = {"modelsFetch", "embeddingModelsFetch"}
    others = [values for name, values in VALUES.items() if name not in fetches and isinstance(values, dict)]
    claim = VALUES["converter"]["volumes"]["models"]["existingClaim"]

    assert fetch["image"] == "convertImage"
    assert fetch["command"] == ["python", "-m", *command]
    # the root is read-only and the service's user has no home: Hugging Face's refs go to the pod's /tmp
    assert fetch["env"] == {"HF_HUB_OFFLINE": "0", "HF_HOME": "/tmp/huggingface", "HF_HUB_DISABLE_XET": "1"}  # noqa: S108
    assert fetch["volumes"]["models"] == {
        "mountPath": MODELS_DIR.as_posix(),
        "readOnly": False,
        "existingClaim": claim,
    }
    assert fetch["backoffLimit"] == 0 and fetch["activeDeadlineSeconds"] > 0
    assert "secrets" not in fetch
    # no other part asks Hugging Face or writes the models
    assert not [values for values in others if "HF_HUB_OFFLINE" in values.get("env", {})]
    assert not [
        values for values in others if values.get("volumes", {}).get("models", {}).get("readOnly") is False
    ]
    egress = VALUES["networkPolicy"]["egress"]
    assert part in egress and egress["converter"] == ["dns", "postgresql", "object-store"]


@pytest.mark.parametrize("part", ["converter", "workerConvert"])
def test_the_converter_holds_neither_the_pepper_nor_the_model_s_key(part: str) -> None:
    # it reads a file from the store and writes rows: the database and the store are all it reaches
    assert VALUES[part]["secrets"]["keys"] == ["DATABASE_URL", "S3_ACCESS_KEY", "S3_SECRET_KEY"]


def test_the_embedder_holds_no_model_key() -> None:
    # it reads texts and writes vectors, and like every worker opens the store as it starts
    assert VALUES["embedder"]["secrets"]["keys"] == ["DATABASE_URL", "S3_ACCESS_KEY", "S3_SECRET_KEY"]


def test_tmp_holds_the_uploads_a_replica_takes_at_once() -> None:
    # each upload's form lies in /tmp, up to MAX_UPLOAD_MB and 1 MiB for the form
    # (docs/uebergabe/konfiguration.md, Uploads)
    api_tmp = VALUES["api"].get("tmpEmptyDir", VALUES["tmpEmptyDir"])

    assert mebibytes(api_tmp["sizeLimit"]) >= uploads_at_once_mib()


def test_the_api_alone_cancels_a_statement_past_a_minute() -> None:
    # a worker's pool takes no statement timeout (app/db/pool.py): a value under a worker class would read as
    # a bound on its steps and bind nothing
    assert VALUES["api"]["env"]["DB_STATEMENT_TIMEOUT_S"] == "60"
    assert "DB_STATEMENT_TIMEOUT_S" not in VALUES["env"]
    assert not [part for part in WORKERS if "DB_STATEMENT_TIMEOUT_S" in VALUES[part].get("env", {})]


@pytest.mark.parametrize("setting", ["OPENAI_MODEL", "LLM_MAX_OUTPUT_TOKENS"])
@pytest.mark.parametrize("part", ["api", "worker"])
def test_the_model_and_its_limit_are_set_for_api_and_worker_alike(part: str, setting: str) -> None:
    # the API offers a repair, or the model's choice among entries, only where the workers would ask: a value
    # for one of them alone leaves the page offering none, or one that asks nothing
    shared = VALUES["env"]
    effective = {**shared, **VALUES[part].get("env", {})}

    assert effective.get(setting) == shared.get(setting)


def test_the_database_and_the_object_store_can_be_the_operators() -> None:
    assert VALUES["postgresql"]["enabled"] is False
    assert VALUES["objectStorage"]["env"]["STORAGE_BACKEND"] == "s3"


def test_the_migration_runs_once_per_release_before_the_pods() -> None:
    migrate = VALUES["migrate"]

    assert migrate["command"] == ["python", "-m", "app.db.migrate"]
    assert "pre-upgrade" in migrate["hook"] and "pre-install" in migrate["hook"]


@pytest.mark.parametrize("part", ["migrate", "vocab"])
def test_a_one_off_job_runs_once_ends_in_time_and_makes_room_for_the_next(part: str) -> None:
    # A retried migration might run beside a stuck first one; a hook job left behind blocks the
    # next release's job of the same name
    job = VALUES[part]

    assert job["backoffLimit"] == 0
    assert job["activeDeadlineSeconds"] > 0
    assert job["hookDeletePolicy"] == "before-hook-creation"
    assert {"requests", "limits"} <= set(job["resources"])


def test_the_web_server_has_its_probes_resources_and_user() -> None:
    web = VALUES["web"]

    assert {probe["path"] for probe in web["probes"].values()} == {"/healthz"}
    assert {probe["port"] for probe in web["probes"].values()} == {8080}
    assert {"requests", "limits"} <= set(web["resources"])
    # the pod's 10001 is the API image's user; nginx-unprivileged runs as 101
    assert web["securityContext"]["runAsUser"] == 101


@pytest.mark.parametrize("part", ["api", "web"])
def test_a_drain_of_nodes_leaves_one_pod_serving(part: str) -> None:
    assert VALUES["podDisruptionBudget"][part] == {"minAvailable": 1}


PRIVATE_V4 = {"10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16"}
# with the prefixes that carry IPv4 inside IPv6 (NAT64, 6to4, Teredo): through them an IPv4
# address the first block refuses is reached all the same
PRIVATE_V6 = {"fc00::/7", "fe80::/10", "fec0::/10", "64:ff9b::/96", "2002::/16", "2001::/32"}


def test_the_worker_reaches_the_public_web_on_80_and_443_and_nothing_private() -> None:
    # source.fetch imports a file from an address an account names; without this entry the
    # policy blocked every import, and with 0.0.0.0/0 alone the cluster's own networks lay open
    [public] = [rule for rule in VALUES["networkPolicy"]["egress"]["worker"] if isinstance(rule, dict)]
    blocks = {block["ipBlock"]["cidr"]: block["ipBlock"]["except"] for block in public["to"]}

    assert public["name"] == "public-web"
    assert sorted(public["ports"]) == [80, 443]
    assert set(blocks) == {"0.0.0.0/0", "::/0"}
    for cidr, private in (("0.0.0.0/0", PRIVATE_V4), ("::/0", PRIVATE_V6)):
        networks = [entry for entry in blocks[cidr] if not entry.startswith("<")]
        placeholders = [entry for entry in blocks[cidr] if entry.startswith("<")]
        assert private <= set(networks)
        # an exception outside its block's family is refused by the API server
        assert {ipaddress.ip_network(entry).version for entry in networks} == {
            ipaddress.ip_network(cidr).version
        }
        assert placeholders, "the cluster's own networks go in by name of the operator"
    assert any(
        ipaddress.ip_address("169.254.169.254") in ipaddress.ip_network(entry)
        for entry in blocks["0.0.0.0/0"]
        if not entry.startswith("<")
    )


def test_the_sweep_runs_daily_never_two_at_once_and_ends_in_time() -> None:
    # python -m app.retention holds a session's lock against a second run; Forbid keeps a late one from
    # starting beside it, and the deadline ends one stuck on a lock or on the store
    sweep = VALUES["retention"]

    assert sweep["schedule"] == "17 3 * * *"
    assert sweep["command"] == ["python", "-m", "app.retention"]
    assert sweep["concurrencyPolicy"] == "Forbid"
    assert 0 < sweep["activeDeadlineSeconds"] < 24 * 3600
    assert sweep["backoffLimit"] == 0
    assert {"requests", "limits"} <= set(sweep["resources"])


def test_the_sweep_holds_neither_the_pepper_nor_the_model_s_key() -> None:
    # the database and the store are all it reaches
    assert VALUES["retention"]["secrets"]["keys"] == ["DATABASE_URL", "S3_ACCESS_KEY", "S3_SECRET_KEY"]


def test_the_sweep_reaches_the_store_as_the_worker_does() -> None:
    # a sweep without the store lists nothing in it: it would forget every note and leave the objects for
    # good. The store's settings are every container's (objectStorage); none under the sweep overrides them
    assert not set(VALUES["objectStorage"]["env"]) & set(VALUES["retention"].get("env", {}))
    assert {"S3_ACCESS_KEY", "S3_SECRET_KEY"} <= set(VALUES["retention"]["secrets"]["keys"])


@pytest.mark.parametrize("part", ["api", *WORKERS])
def test_the_times_of_the_retention_reach_the_sweep(part: str) -> None:
    # set under the API or a worker class alone, a time - a 0 to keep everything - would not reach the sweep
    assert not [name for name in VALUES[part].get("env", {}) if name.startswith("RETENTION_")]


def test_the_authority_data_s_timer_is_suspended_and_never_runs_two_at_once() -> None:
    job = VALUES["authorityLoad"]

    assert job["suspend"] is True
    assert re.fullmatch(r"\d+ \d+ \d+ \* \*", job["schedule"])  # Kubernetes takes no CronJob without one
    assert job["concurrencyPolicy"] == "Forbid"
    # without it a CronJob that is resumed makes up a missed run at once, at whatever hour
    assert 0 < job["startingDeadlineSeconds"] <= 3600
    assert job["backoffLimit"] == 0
    assert job["activeDeadlineSeconds"] > 0


def test_the_authority_data_is_fetched_without_a_secret_before_it_is_loaded() -> None:
    job = VALUES["authorityLoad"]
    fetch = job["initContainer"]
    volume = job["volumes"]["authority"]

    # the same sources, named: one that is not complete ends the fetch with 1, and no source is loaded. So not
    # ESCO, whose files are copied by hand first, and not Wikipedia, whose introductions are optional
    sources = ["wikidata", "gnd", "kldb"]
    assert fetch["command"] == ["python", "-m", "app.authority.fetch", volume["mountPath"], *sources]
    assert job["command"] == ["python", "-m", "app.authority.load", volume["mountPath"], *sources]
    assert "secrets" not in fetch
    assert job["secrets"]["keys"] == ["DATABASE_URL"]
    # one claim, which outlives the pod - ESCO's files are copied there by hand -, written by the fetch alone
    assert volume["readOnly"] is True
    assert fetch["volumes"]["authority"] == {
        "mountPath": volume["mountPath"],
        "readOnly": False,
        "existingClaim": volume["existingClaim"],
    }


def test_the_introductions_are_taken_by_a_job_that_waits_for_its_day_and_holds_no_secret() -> None:
    job, claim = VALUES["authorityIntros"], VALUES["authorityLoad"]["volumes"]["authority"]
    fetch = VALUES["authorityLoad"]["initContainer"]

    # by hand and never by a timer: the day is to be named, and without one the command ends with 2
    assert job["suspend"] is True and "schedule" not in job
    assert job["command"][:4] == ["python", "-m", "app.authority.intros", claim["mountPath"]]
    assert "secrets" not in job
    assert job["volumes"] == fetch["volumes"]
    assert job["resources"]["limits"]["memory"] == "512Mi"  # Compose's (test_compose_limits.py)
    # of its exit codes 1 alone says that the same call may help
    assert job["backoffLimit"] > 0 and job["activeDeadlineSeconds"] > 0
    [rule] = job["podFailurePolicy"]["rules"]
    assert rule == {"action": "FailJob", "onExitCodes": {"operator": "In", "values": [2, 3]}}
    # room for two editions of the files and of the extract
    assert claim["size"] == "4Gi"


def test_the_authority_data_s_containers_have_the_limits_compose_gives_them() -> None:
    job = VALUES["authorityLoad"]

    assert {"requests", "limits"} <= set(job["resources"]) & set(job["initContainer"]["resources"])
    assert job["resources"]["limits"]["memory"] == "1Gi"
    assert job["initContainer"]["resources"] == VALUES["retention"]["resources"]
