"""The countries a document is for (plan M4): those it names itself, else its work's; none where neither names
one. Every reading that asks for a country, or counts by it, asks this; the map's view (migration 0055) has it
written out, and tests/api/test_country_of_the_work.py asks them all of one document."""


def countries_of(document: str, work: str) -> str:
    """The countries of the row ``document``, whose work, where it has one, is the row ``work``: an array,
    never NULL."""
    return (
        f"(CASE WHEN cardinality({document}.regions) > 0 THEN {document}.regions"
        f" ELSE array_remove(ARRAY[{work}.region], NULL) END)"
    )
