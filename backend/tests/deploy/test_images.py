"""What the images promise the operators (T6), read off their build files.

The build itself runs in CI and in the Compose check; these keep the promises from slipping
out of the files in between: bases pinned, no root, a health check that really asks, no data
or secrets in the build context.
"""

import inspect
import os
import re
import subprocess
import sys

import pytest
from pydantic_ai import _display

from app.api.security_headers import SECURITY_HEADERS
from app.conversion.models import MODELS_DIR
from app.llm.schema import SCHEMA_DIR
from app.pipeline.shacl_child import MEM_DIR
from app.sources.research_t1 import RESEARCH
from app.vocab.loader import MODEL_DIRS
from tests.deploy.files import COMPOSE, ROOT, final_stage

API = (ROOT / "deploy" / "api.Dockerfile").read_text(encoding="utf-8")
WEB = (ROOT / "deploy" / "web.Dockerfile").read_text(encoding="utf-8")
NGINX = (ROOT / "deploy" / "nginx.conf").read_text(encoding="utf-8")
# The API's part of the web server: none in the image, the proxy in Compose
API_OFF = (ROOT / "deploy" / "nginx-api-off.conf").read_text(encoding="utf-8")
API_PROXY = (ROOT / "deploy" / "nginx-api.conf").read_text(encoding="utf-8")
API_PART = "/etc/nginx/curricarta/api.conf"
IGNORED = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
VITE = (ROOT / "frontend" / "vite.config.ts").read_text(encoding="utf-8")


def _directives(config: str) -> list[str]:
    return [line.strip() for line in config.splitlines() if line.strip() and not line.strip().startswith("#")]


def _outside_bases(dockerfile: str) -> list[str]:
    """The bases a build pulls: a FROM naming a stage of the file - by a build argument too
    ("venv-${VENV}") - pulls nothing."""
    stages = re.findall(r"(?m)^FROM \S+ AS (\S+)$", dockerfile)
    outside = []
    for base in re.findall(r"(?m)^FROM (\S+)", dockerfile):
        form = ".+".join(re.escape(part) for part in re.split(r"\$\{[A-Z_]+\}", base))
        if not any(re.fullmatch(form, stage) for stage in stages):
            outside.append(base)
    return outside


@pytest.mark.parametrize("dockerfile", [API, WEB], ids=["api", "web"])
def test_every_base_is_pinned_by_digest(dockerfile: str) -> None:
    bases = _outside_bases(dockerfile)

    assert bases
    assert all(re.search(r"@sha256:[0-9a-f]{64}$", base) for base in bases), bases


def test_a_stage_named_by_a_build_argument_pulls_nothing_and_another_base_does() -> None:
    # the guard on the reader: an unpinned base is not taken for a stage
    pinned = "x@sha256:" + "0" * 64
    file = f"ARG V=a\nFROM {pinned} AS venv-a\nFROM venv-${{V}} AS venv\nFROM python:3.13 AS run\n"

    assert _outside_bases(file) == [pinned, "python:3.13"]


def test_the_image_carries_the_api_s_venv_unless_built_for_the_converter() -> None:
    # CI and Compose build without arguments: the API's image; the converter's with VENV=convert (plan M1 3b)
    assert re.search(r"(?m)^ARG VENV=api$", API.split("\nFROM ", 1)[0])
    assert re.search(r"(?m)^FROM venv-\$\{VENV\} AS venv$", API)
    assert re.search(r"(?m)^COPY --from=venv /opt/venv /opt/venv$", final_stage(API))


def test_the_converter_s_venv_installs_only_hashed_wheels_from_its_export() -> None:
    stage = re.search(r"(?ms)^FROM \S+ AS venv-convert$.*?(?=^FROM )", API)

    assert stage is not None
    assert "requirements-convert.txt" in stage.group(0)
    assert "--require-hashes" in stage.group(0) and "--only-binary=:all:" in stage.group(0)
    # torch's CPU builds are on PyTorch's index alone (uv.lock, tool.uv.index pytorch-cpu)
    assert "--extra-index-url https://download.pytorch.org/whl/cpu" in stage.group(0)


def test_no_model_is_baked_into_the_image_and_none_is_fetched_at_run_time() -> None:
    # the models come from a volume (MODELS_DIR), fetched once by python -m app.conversion.fetch_models
    final = final_stage(API)

    assert not [line for line in final.splitlines() if line.startswith("COPY") and "model" in line.lower()]
    assert re.search(r"HF_HUB_OFFLINE=1", final)


def test_easyocr_writes_its_folder_on_the_tmpfs_the_read_only_root_leaves() -> None:
    # it makes ~/.EasyOCR at its start, and the service's user has no home: Docling's OCR would not load
    assert re.search(r"EASYOCR_MODULE_PATH=/tmp/\S+", final_stage(API))


def test_no_agent_run_prints_the_library_s_banner_into_an_operator_s_output() -> None:
    # pydantic-ai shows a banner on stderr at a process's first agent run where stderr is a terminal
    # (docker compose exec without -T): a command's words for the operator would carry it; the library
    # reads the variable's presence
    assert re.search(r"(?m)^\s+PYDANTIC_AI_NO_BANNER=1\b", final_stage(API))
    assert "'PYDANTIC_AI_NO_BANNER' in os.environ" in inspect.getsource(_display._banner_suppressed)


def test_the_folder_of_the_authority_data_belongs_to_the_service_s_user() -> None:
    # as the models' below: Compose's volume takes its owner, and the fetch, run as 10001, writes it
    assert re.search(r"install -d -o 10001 -g 10001 (\S+ )*/authority( |$)", final_stage(API), re.M)


def test_the_models_folder_is_the_engine_s_and_belongs_to_the_service_s_user() -> None:
    # an empty named volume takes the folder's owner on its first mount: the fetch, run as 10001, may write it
    assert re.search(
        rf"install -d -o 10001 -g 10001 (\S+ )*{re.escape(MODELS_DIR.as_posix())}( |$)",
        final_stage(API),
        re.M,
    )


def test_the_api_runs_as_user_10001() -> None:
    # the last USER counts: a USER root after it would run the service as root
    assert re.findall(r"(?m)^USER (\S+)$", final_stage(API))[-1] == "10001"


def test_the_api_listens_beyond_the_container_on_both_ports() -> None:
    final = final_stage(API)

    assert re.search(r"HOST=0\.0\.0\.0", final)
    assert re.search(r"(?m)^EXPOSE 8000 9000$", final)


def test_the_api_health_check_sends_a_get_to_the_internal_port() -> None:
    # wget --spider sends HEAD, which /health answers with 405: the container would never be healthy
    check = re.search(r"(?ms)^HEALTHCHECK .*?(?=^\S)", final_stage(API) + "\nEND")

    assert check is not None
    assert "urlopen" in check.group(0) and "/health" in check.group(0)
    assert "INTERNAL_PORT" in check.group(0)
    assert "--spider" not in check.group(0)


def test_the_api_installs_only_hashed_wheels_from_the_lock_export() -> None:
    assert "requirements-api.txt" in API
    assert "--require-hashes" in API
    assert "--only-binary=:all:" in API


def test_the_image_carries_the_revision_it_was_built_from() -> None:
    # after the last COPY and RUN: a new revision rebuilds no layer before it
    final = final_stage(API)
    lines = _directives(final)
    argument = lines.index("ARG REVISION=unknown")
    variable = lines.index("ENV CURRICARTA_REVISION=$REVISION")
    assert argument < variable
    assert all(not line.startswith(("COPY ", "RUN ")) for line in lines[argument:])
    # and the code reads it as the build info's revision (app/__init__.py), in a child process:
    # this one's package was imported already
    said = subprocess.run(
        [sys.executable, "-c", "import app; print(app.__revision__)"],
        capture_output=True,
        text=True,
        env={**os.environ, "CURRICARTA_REVISION": "0123abcd"},
        cwd=ROOT / "backend",
        check=True,
    )
    assert said.stdout.strip() == "0123abcd"


def test_the_api_carries_its_code_and_the_ontology_it_reads_nothing_else() -> None:
    # ontology/ also holds examples, tools and the research assignments; the service reads MODEL_DIRS
    # and the stages' output schemas, the register is seeded from the lands' research
    # (python -m app.sources.research_t1), a MEM export is checked by the MEM shapes (plan M2)
    copies = re.findall(r"(?m)^COPY (?:--\S+ )*(\S+)", final_stage(API))
    ontology = sorted(source.removeprefix("ontology/") for source in copies if source.startswith("ontology"))

    assert "backend/app" in copies
    assert ontology == sorted([*MODEL_DIRS, SCHEMA_DIR, RESEARCH, MEM_DIR])
    # of data/ only the published seed the register is seeded from (python -m app.sources.seed),
    # where the command looks for it: /srv/data/seed beside /srv/backend
    assert [source for source in copies if source.startswith("data")] == ["data/seed"]
    assert re.search(r"(?m)^COPY data/seed /srv/data/seed$", final_stage(API))
    assert not [source for source in copies if re.search(r"tests|docs|\.env", source)]


def test_the_build_context_lets_in_the_seed_data_alone() -> None:
    # data/ holds local run data (the store): out; its published seed: in
    assert IGNORED.index("!data/seed") > IGNORED.index("data")


def test_the_web_image_serves_the_built_spa_as_its_unprivileged_user() -> None:
    final = final_stage(WEB)

    # the unprivileged build runs as 101; the plain nginx image would run as root
    assert re.match(r"nginxinc/nginx-unprivileged:\S+@sha256:", final)
    assert not re.search(r"(?m)^USER ", final)
    assert "frontend/dist" in final
    assert "nginx.conf" in final


def test_nginx_falls_back_to_the_spa() -> None:
    assert re.search(r"try_files \$uri \$uri/ /index\.html;", NGINX)


def test_the_image_names_no_api_host_and_answers_the_api_paths_with_404() -> None:
    # A host named in proxy_pass is resolved once, at start: nginx stops when it is missing (a
    # cluster's Service is rarely named "api"), and keeps the old address of a replica made anew
    assert "proxy_pass" not in NGINX
    assert f"include {API_PART};" in NGINX
    assert re.search(rf"(?m)^COPY deploy/nginx-api-off\.conf {re.escape(API_PART)}$", WEB)
    assert re.search(r"location /api/ \{\s*return 404;\s*\}", API_OFF)
    assert re.search(r"location = /openapi\.json \{\s*return 404;\s*\}", API_OFF)


def test_compose_puts_the_proxy_in_place_of_the_image_s_default() -> None:
    assert f"./nginx-api.conf:{API_PART}:ro" in COMPOSE["services"]["web"]["volumes"]


def test_compose_asks_docker_for_the_api_s_address_at_each_request() -> None:
    assert re.search(r"(?m)^resolver 127\.0\.0\.11 ", API_PROXY)
    assert "set $api http://api:8000;" in API_PROXY
    # every pass goes through the variable, a fixed host anywhere would be resolved at start again
    assert re.findall(r"proxy_pass (\S+);", API_PROXY) == ["$api", "$api"]
    assert "location /api/ {" in API_PROXY
    assert "location = /openapi.json {" in API_PROXY


def test_the_web_server_states_the_client_rather_than_appending_to_what_it_sent() -> None:
    # Appended, a client's own X-Forwarded-For would name its address: the API trusts this server
    assert "proxy_set_header X-Forwarded-For $remote_addr;" in API_PROXY
    assert "$proxy_add_x_forwarded_for" not in API_PROXY


def test_the_proxy_headers_hold_for_both_api_locations() -> None:
    # set at the file's top level, the server's; a location with one of its own would drop them
    top_level = [line for line in API_PROXY.splitlines() if line.startswith("proxy_set_header ")]

    assert {line.split()[1] for line in top_level} == {"Host", "X-Forwarded-For", "X-Forwarded-Proto"}
    # with its port: FastAPI's redirect for a trailing slash builds its URL from Host ($host has none)
    assert "proxy_set_header Host $http_host;" in API_PROXY
    assert len([line for line in _directives(API_PROXY) if line.startswith("proxy_set_header")]) == 3


@pytest.mark.parametrize("header", SECURITY_HEADERS)
def test_the_api_s_security_headers_are_not_sent_twice(header: str) -> None:
    # the API sets them itself for a cluster; behind this server its own are sent, once
    assert f"proxy_hide_header {header};" in API_PROXY


@pytest.mark.parametrize(
    "header",
    ["X-Content-Type-Options", "Content-Security-Policy", "Referrer-Policy", "X-Frame-Options"],
)
def test_nginx_sends_the_security_headers_on_every_answer(header: str) -> None:
    # set once for the server and never again below: a location with an add_header of its own
    # would silently drop all of the server's
    assert re.search(rf"add_header {header} .+ always;", NGINX)
    in_server = [line for line in NGINX.splitlines() if re.match(r"    add_header ", line)]
    assert len([line for line in _directives(NGINX) if line.startswith("add_header")]) == len(in_server)
    assert not [line for line in _directives(API_OFF + API_PROXY) if line.startswith("add_header")]


def test_nginx_listens_on_ipv4_only() -> None:
    # A node booted without IPv6 refuses a [::] listener, and nginx would not start
    assert re.findall(r"(?m)^\s*listen (.+);", NGINX) == ["8080"]


def test_the_build_inlines_no_font_the_policy_would_block() -> None:
    # font-src 'self' blocks a data: font; Vite inlines assets below 4 KiB, a font subset among them
    assert "font-src 'self';" in NGINX
    assert re.search(r"assetsInlineLimit: 0\b", VITE)


def test_nginx_names_no_version() -> None:
    assert "server_tokens off;" in NGINX


@pytest.mark.parametrize(
    "pattern",
    [
        ".git",
        "**/.venv",
        "**/node_modules",
        "**/__pycache__",
        "backend/tests",
        "**/.env*",
        "data",
        ".worktrees",
        "deploy/secrets",
    ],
)
def test_the_build_context_leaves_out(pattern: str) -> None:
    assert pattern in IGNORED
