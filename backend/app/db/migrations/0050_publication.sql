-- A document published to other accounts (plan M4v A1): who may read it beside its owner and the editors is this
-- table's to say, since a frozen document's own row changes no more (0022). What the reader is told of its wording
-- follows the rights of its entry (wording_level, below). An image that does not know the table shows a document to
-- its owner and the editors alone, as before: nothing here changes a table there was.
CREATE TABLE publication (
    document_id uuid PRIMARY KEY REFERENCES document (id) ON DELETE CASCADE,
    -- 'public' is no audience before visitors have queries and a database role of their own: until then nothing
    -- can be public, not by mistake either
    audience text NOT NULL CHECK (audience = 'accounts'),
    published_by uuid REFERENCES account (id) ON DELETE SET NULL,
    published_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX publication_of_account ON publication (published_by) WHERE published_by IS NOT NULL;

-- A frozen document alone, which stays as its readers saw it, and never an import from MEM-Schule, whose data are
-- not ours to hand on. A frozen document neither thaws nor becomes an import (keep_frozen_document), so what is
-- asked as the row is written holds as long as the row. An import is told as that first: it stays one
CREATE FUNCTION publication_fits() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    unfit text;
BEGIN
    SELECT CASE
        WHEN d.mem_iri IS NOT NULL THEN 'mem_import'
        WHEN d.frozen_at IS NULL THEN 'not_frozen'
    END INTO unfit FROM document d WHERE d.id = NEW.document_id;
    IF unfit IS NOT NULL THEN
        RAISE EXCEPTION 'document % is not published: %', NEW.document_id, unfit
            USING ERRCODE = 'check_violation', CONSTRAINT = unfit;
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER publication_fits BEFORE INSERT OR UPDATE ON publication
    FOR EACH ROW EXECUTE FUNCTION publication_fits();

-- How much of a wording others are told: the stricter of what the rights of its entry allow and what the service
-- is set to (THIRD_PARTY_VERBATIM). What is allowed is named; all else is hidden, a status or a setting not known
-- here and NULL too - "NOT IN" would be NULL for it and fall into the open branch
CREATE FUNCTION wording_level(rights text, setting text) RETURNS text IMMUTABLE LANGUAGE sql AS $$
    SELECT CASE
        WHEN setting = 'full' AND rights IN ('amtlich', 'offen_lizenziert') THEN 'full'
        WHEN setting IN ('full', 'quote') AND rights IN ('amtlich', 'offen_lizenziert', 'geschuetzt') THEN 'quote'
        ELSE 'hidden'
    END
$$;
