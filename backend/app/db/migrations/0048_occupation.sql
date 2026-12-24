-- The occupations vocational documents train for (plan M3c F1; dock-education.ttl, cur:occupation): an entry of
-- the KldB, by its code and its name, and which specification of a document names it. An occupation is everyone's
-- from the start: its name is the public directory's, never the document's, and tells nothing of that. What the
-- editors review is the link. Name, code and version are copied and no key leads to the directory's entry (0044):
-- a new release without the code takes nothing away.
CREATE TABLE occupation (
    id uuid PRIMARY KEY,
    kind text NOT NULL DEFAULT 'occupation' CHECK (kind = 'occupation'),
    name text NOT NULL CHECK (has_text(name) AND length(name) <= 500),
    -- what its names have in common, whichever of its forms they are in (app/domain/occupation.py)
    label_key text NOT NULL CHECK (has_text(label_key) AND octet_length(label_key) <= 2000),
    kldb_code text NOT NULL CHECK (kldb_code ~ '^[0-9]{5}$'),
    kldb_version text NOT NULL CHECK (has_text(kldb_version) AND length(kldb_version) <= 200),
    -- given as a link to it is first confirmed; none before
    iri text UNIQUE CHECK (iri ~ '^https?://' AND length(iri) <= 2000),
    revision integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (id, kind) REFERENCES entity (id, kind),
    CONSTRAINT occupation_once UNIQUE (kldb_code, label_key)
);

CREATE FUNCTION occupation_iri_stays() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'occupation % keeps its IRI', OLD.id
        USING ERRCODE = 'check_violation', CONSTRAINT = 'occupation_iri_stays';
END
$$;
CREATE TRIGGER occupation_iri_stays BEFORE UPDATE OF iri ON occupation
    FOR EACH ROW WHEN (OLD.iri IS NOT NULL AND NEW.iri IS DISTINCT FROM OLD.iri)
    EXECUTE FUNCTION occupation_iri_stays();

-- It lies beside the document, as the links to concepts do (0042), and is none of its rows: no trigger keeps it
-- once the document is frozen (0022). A rejected link stays, so that it is not made again
CREATE TABLE occupation_link (
    id uuid PRIMARY KEY,
    kind text NOT NULL DEFAULT 'occupation_link' CHECK (kind = 'occupation_link'),
    document_id uuid NOT NULL REFERENCES document (id) ON DELETE CASCADE,
    specification_id uuid NOT NULL,
    occupation_id uuid NOT NULL REFERENCES occupation (id),
    mention_text text CHECK (has_text(mention_text) AND length(mention_text) <= 2000),  -- the words that name it
    origin_scheme text NOT NULL CHECK (origin_scheme = 'https://w3id.org/wlo/curriculum/vocab#Origins'),
    origin_iri text NOT NULL,
    rule_id text CHECK (has_text(rule_id) AND length(rule_id) <= 200),
    method_scheme text NOT NULL CHECK (method_scheme = 'https://w3id.org/wlo/curriculum/vocab#Methods'),
    method_iri text NOT NULL,
    review_status_scheme text NOT NULL
        CHECK (review_status_scheme = 'https://w3id.org/wlo/curriculum/vocab#ReviewStatuses'),
    review_status_iri text NOT NULL,
    confidence numeric CHECK (confidence >= 0 AND confidence <= 1),  -- NaN sorts above 1
    run_id uuid,  -- the run that made it; a run taken away leaves what it made
    revision integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT occupation_link_once UNIQUE (specification_id, occupation_id),
    FOREIGN KEY (document_id, specification_id) REFERENCES specification (document_id, id) ON DELETE CASCADE,
    FOREIGN KEY (document_id, run_id) REFERENCES extraction_run (document_id, id) ON DELETE SET NULL (run_id),
    FOREIGN KEY (id, kind) REFERENCES entity (id, kind),
    FOREIGN KEY (origin_scheme, origin_iri) REFERENCES vocab_concept (scheme_iri, iri),
    FOREIGN KEY (method_scheme, method_iri) REFERENCES vocab_concept (scheme_iri, iri),
    FOREIGN KEY (review_status_scheme, review_status_iri) REFERENCES vocab_concept (scheme_iri, iri),
    CONSTRAINT occupation_link_rule_named
        CHECK ((origin_iri = 'https://w3id.org/wlo/curriculum/vocab#orig_rule') = (rule_id IS NOT NULL))
);
CREATE INDEX occupation_link_of_document ON occupation_link (document_id);
CREATE INDEX occupation_link_of_occupation ON occupation_link (occupation_id);
CREATE INDEX occupation_link_of_run ON occupation_link (run_id) WHERE run_id IS NOT NULL;

-- As in 0045, and an occupation with its IRI, which it keeps, to ESCO
CREATE OR REPLACE FUNCTION alignment_fits() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT FROM concept WHERE id = NEW.source_id AND home_document_id IS NULL
            AND NEW.system = ANY (CASE concept_class
                WHEN 'content' THEN ARRAY['wikidata', 'gnd']
                WHEN 'competency' THEN ARRAY['esco']
                ELSE ARRAY[]::text[]
            END)
    ) AND NOT EXISTS (
        SELECT FROM occupation WHERE id = NEW.source_id AND iri IS NOT NULL AND NEW.system = 'esco'
    ) THEN
        RAISE EXCEPTION '% is not aligned to %', NEW.source_id, NEW.system
            USING ERRCODE = 'check_violation', CONSTRAINT = 'alignment_fits';
    END IF;
    RETURN NEW;
END
$$;
