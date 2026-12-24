"""What a title says as an area's label (app/db/area_work.py): the number of its section goes, no other."""

import pytest

from app.db.area_work import area_label


@pytest.mark.parametrize(
    ("title", "label"),
    [
        ("2.1 Urteilskompetenz", "Urteilskompetenz"),
        ("2.1. Urteilskompetenz", "Urteilskompetenz"),
        (" 3.1.2\n Urteils\N{SOFT HYPHEN}kompetenz", "Urteilskompetenz"),
        (
            "10.12 \N{LATIN CAPITAL LETTER U WITH DIAERESIS}ben",
            "\N{LATIN CAPITAL LETTER U WITH DIAERESIS}ben",
        ),
        ("Urteils-\nkompetenz  und mehr", "Urteilskompetenz und mehr"),
        ("1. Weltkrieg", "1. Weltkrieg"),
        ("2 Themen", "2 Themen"),
        ("2.1Themen", "2.1Themen"),
        ("2.1 (Themen)", "2.1 (Themen)"),
        ("2.1 3 Themen", "2.1 3 Themen"),
        ("2.1", "2.1"),
        ("Teil 2.1 Themen", "Teil 2.1 Themen"),
    ],
)
def test_the_number_of_a_section_goes(title: str, label: str) -> None:
    assert area_label(title) == label
