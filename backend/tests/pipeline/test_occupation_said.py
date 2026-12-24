"""Which occupation each specification names, for many names in a child process
(app/pipeline/occupation_said.py; plan M3c F1). Every name and code is invented."""

from pathlib import Path

import pytest

from app.core.child import ChildLog
from app.domain.occupation import Named, OccupationName, Open
from app.pipeline import occupation_said
from app.pipeline.occupation_said import ComparisonFailed, occupations_said
from tests.support import make_settings

pytestmark = pytest.mark.anyio
FALTER, KNICKER = OccupationName("99998", "Glimmerfalter/in"), OccupationName("99999", "Glimmerknicker/in")
TEXTS = [("Technik", "Plan Glimmerfalterin"), ("Falter",), ("Glimmerfalter, Glimmerknicker",), ()]
SAID = [Named(FALTER, "Glimmerfalterin"), None, Open((FALTER, KNICKER)), None]


async def test_few_names_are_compared_here(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(occupation_said, "run_in_child", None)

    assert await occupations_said(make_settings(), TEXTS, [FALTER, KNICKER]) == SAID
    assert await occupations_said(make_settings(), TEXTS, []) == [None] * 4


@pytest.mark.parametrize("many", ["FEW_NAMES", "FEW_TEXTS"])
async def test_many_are_in_a_child_with_the_same_answer(many: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(occupation_said, many, 1)
    monkeypatch.setattr(occupation_said, "_compared", None)  # not here

    assert await occupations_said(make_settings(), TEXTS, [FALTER, KNICKER]) == SAID


async def test_a_child_that_breaks_says_its_kind_alone(
    tmp_path: Path,
) -> None:
    told = ChildLog("INFO", "text", "-")
    (tmp_path / "crashed.txt").write_text("KeyError", encoding="utf-8")
    with pytest.raises(ComparisonFailed, match="raised KeyError"):
        occupation_said._outcome(told, 1, tmp_path)
    (tmp_path / "crashed.txt").unlink()
    with pytest.raises(ComparisonFailed, match="exit code -9"):
        occupation_said._outcome(told, -9, tmp_path)


async def test_a_comparison_that_takes_too_long_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(occupation_said, "FEW_NAMES", 0)
    monkeypatch.setattr(occupation_said, "DEADLINE_S", 0.0)

    with pytest.raises(ComparisonFailed, match="took longer"):
        await occupations_said(make_settings(), TEXTS, [FALTER])
