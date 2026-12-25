-- The editors' list asks of every draft, every few seconds, whether a wording is left that X5 has not looked for
-- (plan M4 A2, app/db/standing.py): almost always none, and to find that out it read every anchor of all of them.
-- The index holds only those not looked for; an anchor leaves it with its check.
CREATE INDEX anchor_unchecked ON anchor (document_id) WHERE match_kind_iri IS NULL;
