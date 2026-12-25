"""Who reads a document, who edits it, and how much of its wording a reader is told (plan M4v A1): two rules
and a level, each in one place, for every query of the first layer.

``DOCUMENT_EDITABLE`` is its owner's and the editors' (Redaktion, Admin): for each query that finds what is
to be changed, or what is work in progress. ``DOCUMENT_READABLE`` is every account's beside them once the
document is published (table publication): for what is read alone. Which of the two a query asks is to be seen
by its name; where it is in doubt, it is the first. Both, and ``WORDING``, are parts of a query that names the
document ``d`` and binds ``Reader.binds()`` (app/db/source_queries.py).
"""

from typing import Literal

# how much of a wording: all of it, to be quoted from, or that there is one
Level = Literal["full", "quote", "hidden"]
DOCUMENT_EDITABLE = "(d.owner_id = %(me)s OR %(all)s)"
# IN, not EXISTS: the planner puts an EXISTS in a list at one look-up a document, dear enough for JIT
DOCUMENT_READABLE = f"({DOCUMENT_EDITABLE} OR d.id IN (SELECT p.document_id FROM publication p))"  # noqa: S608 - fixed parts
# the level the reader is told the wording at: whole to who may edit it, else as the rights of its entry allow
# now - the entry's, not the document's copy of them, which nothing changes after it was made
WORDING = f"""(CASE WHEN {DOCUMENT_EDITABLE} THEN 'full' ELSE (
    SELECT wording_level(r.rights_status, %(verbatim)s) FROM source r WHERE r.id = d.source_id) END)"""  # noqa: S608 - fixed parts
