"""The fields of the API's answers that may hold a text, by name, and what an answer told in each: what the
tests of who is told what ask of (tests/wording_fields.py)."""

import types
from collections import Counter, defaultdict
from collections.abc import Iterator
from typing import Any, Literal, TypeAliasType, Union, get_args, get_origin

from fastapi import FastAPI
from fastapi.routing import iter_route_contexts
from pydantic import BaseModel

from app.vocab.forms import NODE_FIELDS, STATEMENT_FIELDS

# a field that is a dict of the editor's form: each of its keys is a field of its own
# read by a POST, since what is asked goes into no address (app/api/search.py)
SEARCH = "/api/v1/search"
FORMS = {"NodeOut.fields": NODE_FIELDS, "StatementOut.fields": STATEMENT_FIELDS}


def answers_of(app: FastAPI) -> dict[str, Any]:
    """The answer's type of each route of the app that is read alone and has one, by path."""
    return {
        str(route.path): model
        for route in iter_route_contexts(app.routes)
        if ("GET" in (route.methods or ()) or route.path == SEARCH)
        and (model := getattr(route, "response_model", None)) is not None
    }


def names_of(app: FastAPI) -> dict[type[BaseModel], str]:
    """Each model of those answers by its name, one of several of that name by its module's too."""
    found: dict[type[BaseModel], None] = {}
    for answer in answers_of(app).values():
        found |= dict.fromkeys(_models(answer))
    named = Counter(model.__name__ for model in found)
    return {
        model: model.__name__ if named[model.__name__] == 1
        else f"{model.__module__.rsplit('.', 1)[1]}.{model.__name__}"
        for model in found
    }  # fmt: skip


def text_fields(app: FastAPI) -> set[str]:
    """``Model.field`` for each field of those models that may hold a text no list of the code names."""
    found = set()
    for model, name in names_of(app).items():
        for field, info in model.model_fields.items():
            if form := FORMS.get(f"{name}.{field}"):
                found |= {f"{name}.{field}.{each.key}" for each in form}
            elif holds_text(info.annotation):
                found.add(f"{name}.{field}")
    return found


def told(app: FastAPI, path: str, answer: Any) -> dict[str, list[Any]]:
    """What the answer of the route ``path``, as JSON, says in each field of its models, by ``Model.field``:
    the values that are there - neither null nor empty."""
    names = names_of(app)
    said: defaultdict[str, list[Any]] = defaultdict(list)

    def walk(value: Any, annotation: Any) -> None:
        if value is None:
            return
        if isinstance(value, list):
            for each in value:
                walk(each, _inner(annotation))
        elif isinstance(value, dict) and (model := next(_named(annotation), None)) is not None:
            for field, info in model.model_fields.items():
                key, held = f"{names[model]}.{field}", value[field]
                for name, each in held.items() if key in FORMS else [("", held)]:
                    if each not in (None, "", [], {}):
                        said[f"{key}.{name}" if name else key].append(each)
                walk(held, info.annotation)

    walk(answer, answers_of(app)[path])
    return dict(said)


def holds_text(annotation: Any) -> bool:
    if annotation in (str, object, Any):
        return True
    if isinstance(annotation, TypeAliasType):
        return holds_text(annotation.__value__)
    if get_origin(annotation) is Literal:
        return False
    return any(holds_text(each) for each in get_args(annotation) if not isinstance(each, str))


def _models(annotation: Any, seen: set[Any] | None = None) -> Iterator[type[BaseModel]]:
    """The models in the annotation and in their fields, each once."""
    seen = set() if seen is None else seen
    for model in _named(annotation):
        if model not in seen:
            seen.add(model)
            yield model
            for info in model.model_fields.values():
                yield from _models(info.annotation, seen)


def _named(annotation: Any) -> Iterator[type[BaseModel]]:
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        yield annotation
    elif isinstance(annotation, TypeAliasType):
        yield from _named(annotation.__value__)
    else:
        for each in get_args(annotation):
            yield from _named(each)


def _inner(annotation: Any) -> Any:
    """What a list in the annotation is of, or a tuple of any length, which JSON writes as one."""
    if isinstance(annotation, TypeAliasType):
        return _inner(annotation.__value__)
    if get_origin(annotation) in (Union, types.UnionType):
        return next(filter(None, map(_inner, get_args(annotation))), None)
    return get_args(annotation)[0] if get_origin(annotation) in (list, tuple) else None
