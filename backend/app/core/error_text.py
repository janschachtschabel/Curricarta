"""What a log line says of an error. Some libraries quote what they were given in an error's words: the
database the row it refused (DETAIL), pydantic the input, a model's client the answer, httpx the URL with its
query. Curriculum text and people's data would reach the log so: of these errors a line names the class and
the codes - by which an operator finds the constraint - and never the words. The words of every other error
stay: the app's own say what broke without quoting, the system's and a lost connection's name no data.

Without an import of the libraries: a child process that needs none of them logs through here too.
"""

import re
from collections.abc import Iterator

# by the package an error's class, or one it derives from, is defined in
_QUOTING = frozenset(
    ("psycopg", "pydantic_core", "pydantic_ai", "fastapi", "openai", "httpx", "httpx2", "httpcore",
     "httpcore2", "lxml", "rdflib", "pyparsing")
)  # fmt: skip
# of these the libraries' classes that tell of a connection, in the system's words
_OF_A_CONNECTION = frozenset(("OperationalError", "InterfaceError", "NetworkError", "TimeoutException"))
_FUNCTION = re.compile(r'PL/pgSQL function ([\w."]+)\(')


def codes(error: BaseException) -> str | None:
    """The codes that stand for the words of an error that may quote its input, "" where it has none;
    None for an error whose words may be told."""
    classes = [each for each in type(error).__mro__ if each.__module__.partition(".")[0] in _QUOTING]
    if not classes:
        return None
    try:
        state = getattr(error, "sqlstate", None)
        # psycopg gives a refusal of the server its state; without one the words are its own
        if state is None and any(each.__name__ in _OF_A_CONNECTION for each in classes):
            return None
        return ", ".join(_codes(error, state))
    except Exception:  # an error made by hand may lack what its class promises
        return ""


def _codes(error: BaseException, state: str | None) -> Iterator[str]:
    if state:
        yield state
    if (told := getattr(error, "diag", None)) is not None:
        for kind in ("constraint", "table", "column"):
            if name := getattr(told, f"{kind}_name", None):
                yield f"{kind} {name}"
        # a trigger's refusal names no constraint; of the context the name alone, it quotes values too
        if found := _FUNCTION.search(told.context or ""):
            yield f"function {found[1]}"
    status = getattr(error, "status_code", None) or getattr(
        getattr(error, "response", None), "status_code", None
    )
    if isinstance(status, int):
        yield str(status)
    if type(error).__module__.startswith("pydantic_core") and hasattr(error, "title"):
        yield str(error.title)
        kinds = error.errors(include_url=False, include_context=False, include_input=False)  # type: ignore[attr-defined]
        yield from sorted({str(each["type"]) for each in kinds})


def words(error: BaseException) -> str:
    """What may be told of ``error`` beside its class: its codes, or its words."""
    if (found := codes(error)) is not None:
        return found
    try:
        return str(error)
    except Exception:  # an error's own code: a line without its words is better than none
        return "<no words>"


def said(error: BaseException) -> str:
    """``error`` in one line: its class, and what may be told of it."""
    told = " ".join(words(error).split())
    return type(error).__name__ + (f": {told}" if told else "")


def one_line(error: BaseException) -> str:
    """The end of a line that says what stopped: the error's words where they may be told, else ``said``."""
    return (" ".join(words(error).split()) if codes(error) is None else "") or said(error)


def chain(error: BaseException) -> list[BaseException]:
    """``error`` with all a traceback of it shows: causes, contexts and the members of groups, each once."""
    found: dict[int, BaseException] = {}
    waiting: list[BaseException | None] = [error]
    while waiting:
        each = waiting.pop()
        if each is None or id(each) in found:
            continue
        found[id(each)] = each
        waiting += [each.__cause__, each.__context__]
        if isinstance(each, BaseExceptionGroup):
            waiting += each.exceptions
    return list(found.values())


def tellable(error: BaseException) -> BaseException:
    """A likeness of ``error`` whose traceback has the same classes, links and frames, and says of each
    error what ``words`` does. Notes, whose text is anyone's, are counted."""
    made: dict[int, BaseException] = {}

    def like(each: BaseException) -> BaseException:
        if id(each) not in made:
            kind, text = type(each), words(each)
            names = {
                "__module__": kind.__module__,
                "__qualname__": kind.__qualname__,
                "__str__": lambda _: text,
            }
            if isinstance(each, BaseExceptionGroup):
                members = [like(member) for member in each.exceptions]
                made[id(each)] = type(kind.__name__, (BaseExceptionGroup,), names)("", members)
            else:
                made[id(each)] = type(kind.__name__, (Exception,), names)()
        return made[id(each)]

    links = chain(error)
    for each in links:
        copy = like(each)
        copy.__traceback__ = each.__traceback__
        if notes := getattr(each, "__notes__", None):
            copy.add_note(f"({len(notes)} note{'s' if len(notes) != 1 else ''} left out)")
    for each in links:
        copy = made[id(each)]
        copy.__cause__ = None if each.__cause__ is None else made[id(each.__cause__)]
        copy.__context__ = None if each.__context__ is None else made[id(each.__context__)]
        copy.__suppress_context__ = each.__suppress_context__
    return made[id(error)]
