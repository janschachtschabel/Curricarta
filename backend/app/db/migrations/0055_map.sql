-- What the map counts (plan M4 A3): the numbers of each frozen document, and the documents that are on it.
-- An image that does not know the table freezes without numbers: python -m app.db.map_rules writes them later.

-- Whether a document has a rejected node at all, under which nothing is shown to others: asked at each row a
-- query over many documents reads (app/db/access.py, row_shown). Few documents have one.
CREATE INDEX node_rejected ON node (document_id)
    WHERE review_status_iri = 'https://w3id.org/wlo/curriculum/vocab#rev_rejected';

-- The numbers of a document as others are shown it (app/db/document_measures.py), written as it is frozen, and
-- anew for a later state of the rules: a statement about a document that changes no more, not a part of it, so
-- the triggers of 0022 do not hold it. A document counted has its 'nodes', 'depth' and 'statements', be they
-- 0; a kind or a marker it has none of has no row. No sum over documents is kept.
CREATE TABLE document_measure (
    document_id uuid NOT NULL REFERENCES document (id) ON DELETE CASCADE,
    measure text NOT NULL CHECK (measure IN ('nodes', 'depth', 'statements', 'kind', 'marker')),
    -- a kind's IRI; a marker as the document writes it, which is wording. An index holds no longer one
    key text NOT NULL DEFAULT '' CHECK (octet_length(key) <= 2000),
    value integer NOT NULL CHECK (value >= 0),
    rule_version integer NOT NULL CHECK (rule_version >= 1),  -- app/domain/map_rules.py
    PRIMARY KEY (document_id, measure, key)
);

-- What is on the map, for every account alike: of each edition (an IRI) its highest published revision, so
-- that the one before counts again once that is taken back. ``superseded``: a document on the map says it
-- supersedes the edition, whichever of its revisions it names. Without a country of its own a document has
-- its work's, which a freeze asks for. It has no storage: what is taken back is off the map at once.
CREATE VIEW mapped_document AS
WITH latest AS (
    SELECT DISTINCT ON (d.iri)
        d.id, d.iri, d.title, d.regions, d.sector_iri, d.work_id, d.source_id, d.supersedes_id
    FROM publication p JOIN document d ON d.id = p.document_id ORDER BY d.iri, d.revision DESC
)
SELECT l.id, l.iri, l.title, l.sector_iri, l.work_id, l.source_id,
    CASE WHEN cardinality(l.regions) > 0 THEN l.regions ELSE ARRAY[w.region] END AS regions,
    EXISTS (SELECT FROM latest n JOIN document o ON o.id = n.supersedes_id WHERE o.iri = l.iri) AS superseded
FROM latest l JOIN work w ON w.id = l.work_id;
