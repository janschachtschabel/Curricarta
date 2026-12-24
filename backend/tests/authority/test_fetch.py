"""The dumps of authority data (plan M3c B1): pinned by size and SHA-256, fetched or copied by the operator
into one folder (python -m app.authority.fetch). A transport stands in for the net here."""

import pytest

from app.authority.files import DumpFile


@pytest.mark.parametrize(
    "path", ["", ".", "..", "../gnd.ttl.gz", "gnd/../../x", "/etc/x", "C:/x", "C:x", "gnd\\..\\x"]
)
def test_a_path_that_leads_out_of_the_folder_is_no_dump_file(path: str) -> None:
    with pytest.raises(ValueError, match="inside the folder"):
        DumpFile(path, 1, "0" * 64, None)


def test_a_path_of_folders_is_kept_as_it_is_written() -> None:
    assert DumpFile("esco/de/skills.csv", 1, "0" * 64, None).path == "esco/de/skills.csv"
