"""When numbers of the map say enough to be told as a share or a comparison (plan M4, V10)."""

import pytest

from app.domain.enough import Scope, Share, TooFew, alike, decided_enough, share


def test_a_share_is_told_from_thirty_on_alone() -> None:
    assert share(10, 29) == TooFew(10, 29)
    assert share(10, 30) == Share(10, 30)
    assert share(0, 0) == TooFew(0, 0)


@pytest.mark.parametrize(
    ("part", "whole", "percent"),
    [(0, 30, 0), (30, 30, 100), (15, 30, 50), (1, 1000, 1), (999, 1000, 99), (25, 1000, 3), (24, 1000, 2)],
)
def test_nothing_and_all_are_said_of_nothing_and_all_alone(part: int, whole: int, percent: int) -> None:
    told = share(part, whole)
    assert isinstance(told, Share)
    assert told.percent == percent


@pytest.mark.parametrize(("part", "whole"), [(-1, 30), (31, 30), (0, -1)])
def test_what_is_no_part_is_refused(part: int, whole: int) -> None:
    with pytest.raises(ValueError, match="no part"):
        share(part, whole)


def test_four_of_five_decided_are_enough() -> None:
    assert decided_enough(80, 100)
    assert not decided_enough(79, 100)
    assert decided_enough(4, 5)
    assert not decided_enough(0, 0), "a side that says nothing is no ground for what the other says alone"


def test_two_sides_are_alike_with_the_same_grades_and_the_same_form() -> None:
    five_to_ten = frozenset(range(5, 11))
    left = Scope(five_to_ten, frozenset({"gymnasium"}))

    assert alike(left, Scope(five_to_ten, frozenset({"gymnasium"})))
    assert not alike(left, Scope(five_to_ten - {10}, frozenset({"gymnasium"})))
    assert not alike(left, Scope(five_to_ten, frozenset({"realschule"})))
    # not known of both is the same, of one alone it is not
    assert alike(Scope(five_to_ten, None), Scope(five_to_ten, None))
    assert not alike(left, Scope(five_to_ten, None))
    assert not alike(left, Scope(None, frozenset({"gymnasium"})))
