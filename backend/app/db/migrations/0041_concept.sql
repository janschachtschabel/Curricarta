-- The concepts (plan M3b B1; cur-kern.ttl, cur:ContentConcept, cur:CompetencyConcept, cur:AreaConcept): what
-- documents speak of, named once over all of them. A concept is proposed in a document (home_document_id) and
-- goes with it; confirmed by the editors it is everyone's: it has its IRI, <base>concept/<uuid>, and no document
-- any more. A rejected proposal stays, so that it is not made again (cv:rev_rejected). Merging is a reference
-- (merged_into_id), and what names the merged concept is never rewritten: merge_id names the operation, whose
-- merges are taken back together. No row of these is a row of the document: a frozen document's concepts
-- change, so no trigger keeps them (0022).
-- Here: what a concept must have, one concept a label - of a document's among the proposals, of all among the
-- confirmed -, no ring, an IRI that stays, and that no concept is made of, or merged into, another document's
-- proposal, which would keep that document from being deleted; nor does one document's proposal lie under
-- another's. A confirmed concept may lie under a proposal, or above one: that goes with the proposal.
CREATE TABLE concept (
    id uuid PRIMARY KEY,
    kind text NOT NULL DEFAULT 'concept' CHECK (kind = 'concept'),
    concept_class text NOT NULL CHECK (concept_class IN ('content', 'competency', 'area')),
    pref_label text NOT NULL CHECK (has_text(pref_label) AND length(pref_label) <= 500),
    language text NOT NULL DEFAULT 'de'
        CHECK (language ~ '^[a-z]{2,3}(-[A-Za-z0-9]{1,8})*$' AND length(language) <= 35),
    -- the label as labels are compared (app/domain/concepts.py). In bytes: an index takes no row over 2,704
    label_key text NOT NULL CHECK (has_text(label_key) AND octet_length(label_key) <= 2000),
    qualifier text NOT NULL DEFAULT '' CHECK (length(qualifier) <= 100),  -- tells homonyms apart
    definition text CHECK (has_text(definition) AND length(definition) <= 5000),
    granularity_scheme text
        CHECK (granularity_scheme = 'https://w3id.org/wlo/curriculum/vocab#ContentGranularities'),
    granularity_iri text,
    operator_iri text REFERENCES vocab_concept (iri),  -- a competency's: what is done (a lemma, below)
    content_concept_id uuid REFERENCES concept (id),  -- and with what (cur:content)
    -- the proposal a confirmed competency was of, where the content it names since took that one's place: a
    -- merge taken back tells by it which do not get their content back
    replaced_content_id uuid REFERENCES concept (id) ON DELETE SET NULL,
    origin_scheme text NOT NULL CHECK (origin_scheme = 'https://w3id.org/wlo/curriculum/vocab#Origins'),
    origin_iri text NOT NULL,
    rule_id text CHECK (has_text(rule_id) AND length(rule_id) <= 200),
    method_scheme text NOT NULL CHECK (method_scheme = 'https://w3id.org/wlo/curriculum/vocab#Methods'),
    method_iri text NOT NULL,
    review_status_scheme text NOT NULL
        CHECK (review_status_scheme = 'https://w3id.org/wlo/curriculum/vocab#ReviewStatuses'),
    review_status_iri text NOT NULL,
    confidence numeric CHECK (confidence >= 0 AND confidence <= 1),  -- NaN sorts above 1
    home_document_id uuid REFERENCES document (id) ON DELETE CASCADE,
    -- not with the document, as a node names its run (0014): a confirmed concept has none and outlives the run
    run_id uuid REFERENCES extraction_run (id) ON DELETE SET NULL,
    merged_into_id uuid REFERENCES concept (id),
    merge_id uuid,
    iri text UNIQUE CHECK (iri ~ '^https?://' AND length(iri) <= 2000),
    revision integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (id, kind) REFERENCES entity (id, kind),
    FOREIGN KEY (granularity_scheme, granularity_iri) REFERENCES vocab_concept (scheme_iri, iri),
    FOREIGN KEY (origin_scheme, origin_iri) REFERENCES vocab_concept (scheme_iri, iri),
    FOREIGN KEY (method_scheme, method_iri) REFERENCES vocab_concept (scheme_iri, iri),
    FOREIGN KEY (review_status_scheme, review_status_iri) REFERENCES vocab_concept (scheme_iri, iri),
    -- confirmed, named and of no document: all three or none
    CONSTRAINT concept_confirmed_is_general CHECK (
        (review_status_iri = 'https://w3id.org/wlo/curriculum/vocab#rev_confirmed') = (iri IS NOT NULL)
        AND (iri IS NOT NULL) = (home_document_id IS NULL)
    ),
    CONSTRAINT concept_competency_has_its_parts CHECK (
        num_nonnulls(operator_iri, content_concept_id) = CASE concept_class WHEN 'competency' THEN 2 ELSE 0 END
    ),
    CONSTRAINT concept_replaced_content_of_confirmed
        CHECK (replaced_content_id IS NULL OR (concept_class = 'competency' AND iri IS NOT NULL)),
    CONSTRAINT concept_granularity_named CHECK ((granularity_scheme IS NULL) = (granularity_iri IS NULL)),
    CONSTRAINT concept_granularity_of_content CHECK (granularity_iri IS NULL OR concept_class = 'content'),
    -- a qualifier nobody sees would make two concepts of one label
    CONSTRAINT concept_qualifier_trimmed
        CHECK (qualifier = btrim(qualifier) AND (qualifier = '' OR has_text(qualifier))),
    CONSTRAINT concept_no_self_merge CHECK (merged_into_id <> id),
    CONSTRAINT concept_merge_id_of_a_merge CHECK (merge_id IS NULL OR merged_into_id IS NOT NULL),
    CONSTRAINT concept_rule_named
        CHECK ((origin_iri = 'https://w3id.org/wlo/curriculum/vocab#orig_rule') = (rule_id IS NOT NULL))
);
-- One confirmed concept a label; a merged one leaves its label to others
CREATE UNIQUE INDEX concept_one_confirmed_label ON concept (concept_class, language, label_key, qualifier)
    WHERE concept_class <> 'competency' AND home_document_id IS NULL AND merged_into_id IS NULL;
-- One proposal a label in its document, the rejected and the merged ones among them: they are not made again
CREATE UNIQUE INDEX concept_one_proposed_label
    ON concept (home_document_id, concept_class, language, label_key, qualifier)
    WHERE concept_class <> 'competency' AND home_document_id IS NOT NULL;
-- A competency is its operator and its content, whatever its label; the confirmed ones, of no document, are one
-- group. The merged ones count, so a merge can always be taken back
CREATE UNIQUE INDEX concept_one_competency ON concept (home_document_id, operator_iri, content_concept_id)
    NULLS NOT DISTINCT WHERE concept_class = 'competency';
CREATE INDEX concept_of_document ON concept (home_document_id) WHERE home_document_id IS NOT NULL;
CREATE INDEX concept_of_run ON concept (run_id) WHERE run_id IS NOT NULL;
CREATE INDEX concept_of_content ON concept (content_concept_id) WHERE content_concept_id IS NOT NULL;
CREATE INDEX concept_of_replaced_content ON concept (replaced_content_id)
    WHERE replaced_content_id IS NOT NULL;
CREATE INDEX concept_of_target ON concept (merged_into_id) WHERE merged_into_id IS NOT NULL;
CREATE INDEX concept_of_merge ON concept (merge_id) WHERE merge_id IS NOT NULL;
-- the concepts of a label, and the editors' groups of proposals by it
CREATE INDEX concept_of_label_key ON concept (label_key);
-- the search for candidates (plan M3b E3): words in any form, and parts of words. Of what every document's
-- search looks through alone: proposals may be many more, each found by its own document only, which reads them
-- one by one (app/db/candidate_words.py) - with them here, most rows a word leads to were read for nothing.
-- What is new goes into the index at once: the list it waits in otherwise (fastupdate) is read whole for each
-- word until a vacuum
CREATE INDEX concept_pref_label_words ON concept USING gin (to_tsvector('german', pref_label))
    WITH (fastupdate = off) WHERE home_document_id IS NULL OR merged_into_id IS NOT NULL;
CREATE INDEX concept_pref_label_trigrams ON concept USING gin (pref_label gin_trgm_ops)
    WITH (fastupdate = off) WHERE home_document_id IS NULL OR merged_into_id IS NOT NULL;

-- A concept's other names: another word for it (skos:altLabel), one to find it by alone (skos:hiddenLabel), one
-- that names it in some contexts only (cur:ambiguousLabel), and the words that speak for such a context
-- (cur:contextTerm) or against it (cur:counterTerm)
CREATE TABLE concept_label (
    concept_id uuid NOT NULL REFERENCES concept (id) ON DELETE CASCADE,
    label text NOT NULL CHECK (has_text(label) AND length(label) <= 500),
    language text NOT NULL DEFAULT 'de'
        CHECK (language ~ '^[a-z]{2,3}(-[A-Za-z0-9]{1,8})*$' AND length(language) <= 35),
    label_key text NOT NULL CHECK (has_text(label_key) AND octet_length(label_key) <= 2000),
    role text NOT NULL CHECK (role IN ('alt', 'hidden', 'ambiguous', 'context', 'counter')),
    -- whether the concept is confirmed or merged, as the indexes of its own label ask: an index sees no other
    -- table. Kept by the triggers below, given by nobody
    widely boolean NOT NULL DEFAULT false,
    PRIMARY KEY (concept_id, role, language, label)
);
CREATE INDEX concept_label_of_key ON concept_label (label_key);
CREATE INDEX concept_label_words ON concept_label USING gin (to_tsvector('german', label))
    WITH (fastupdate = off) WHERE widely;
CREATE INDEX concept_label_trigrams ON concept_label USING gin (label gin_trgm_ops)
    WITH (fastupdate = off) WHERE widely;

-- The concept is locked as it is read: confirmed or merged meanwhile, it would leave this name behind
CREATE FUNCTION concept_label_widely() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    SELECT home_document_id IS NULL OR merged_into_id IS NOT NULL INTO NEW.widely
    FROM concept WHERE id = NEW.concept_id FOR SHARE;
    NEW.widely := coalesce(NEW.widely, false);  -- there is no such concept: for the foreign key to say
    RETURN NEW;
END
$$;
CREATE TRIGGER concept_label_widely BEFORE INSERT OR UPDATE OF concept_id ON concept_label
    FOR EACH ROW EXECUTE FUNCTION concept_label_widely();

CREATE FUNCTION concept_labels_follow() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    UPDATE concept_label SET widely = NOT widely WHERE concept_id = NEW.id
        AND widely <> (NEW.home_document_id IS NULL OR NEW.merged_into_id IS NOT NULL);
    RETURN NULL;
END
$$;
CREATE TRIGGER concept_labels_follow AFTER UPDATE OF home_document_id, merged_into_id ON concept
    FOR EACH ROW EXECUTE FUNCTION concept_labels_follow();

-- What is broader than a concept (skos:broader), directly; it goes with either of the two
CREATE TABLE concept_broader (
    concept_id uuid NOT NULL REFERENCES concept (id) ON DELETE CASCADE,
    broader_id uuid NOT NULL REFERENCES concept (id) ON DELETE CASCADE,
    PRIMARY KEY (concept_id, broader_id),
    CONSTRAINT concept_broader_no_self CHECK (broader_id <> concept_id)
);
CREATE INDEX concept_broader_of_broader ON concept_broader (broader_id);

-- A competency's operator is a lemma of the core's list, its content a content concept; a concept merges into one
-- of its class. The concept it names is confirmed or a proposal of its own document: another document's would
-- keep that document from being deleted. So a competency is confirmed after its content, naming a content
-- that is confirmed, merged since or not (not a proposal merged into it), and a group's first is confirmed
-- before the others are merged into it. A proposal becomes general, never the other way round: what fitted
-- once goes on fitting
CREATE FUNCTION concept_fits() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    checked record;
BEGIN
    IF EXISTS (
        SELECT FROM vocab_concept WHERE iri = NEW.operator_iri
            AND scheme_iri <> 'https://w3id.org/wlo/curriculum/operator/Lemmas'
    ) THEN
        RAISE EXCEPTION '% is no operator lemma', NEW.operator_iri
            USING ERRCODE = 'check_violation', CONSTRAINT = 'concept_operator_fits';
    END IF;
    FOR checked IN
        SELECT * FROM (VALUES
            ('content', NEW.content_concept_id, 'content'),
            ('merge', NEW.merged_into_id, NEW.concept_class)
        ) AS c (name, id, class)
    LOOP
        IF EXISTS (
            SELECT FROM concept WHERE id = checked.id AND (
                concept_class <> checked.class
                OR (home_document_id IS NOT NULL AND home_document_id IS DISTINCT FROM NEW.home_document_id)
            )
        ) THEN
            RAISE EXCEPTION 'concept % cannot name concept % (%)', NEW.id, checked.id, checked.name
                USING ERRCODE = 'check_violation', CONSTRAINT = 'concept_' || checked.name || '_fits';
        END IF;
    END LOOP;
    RETURN NEW;
END
$$;
CREATE TRIGGER concept_fits
    BEFORE INSERT OR UPDATE OF concept_class, operator_iri, content_concept_id, merged_into_id, home_document_id
    ON concept FOR EACH ROW EXECUTE FUNCTION concept_fits();

-- An IRI once given stays, and names the same concept: so a confirmed concept is never a
-- proposal again
CREATE FUNCTION concept_iri_stays() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'concept % keeps its IRI', OLD.id
        USING ERRCODE = 'check_violation', CONSTRAINT = 'concept_iri_stays';
END
$$;
CREATE TRIGGER concept_iri_stays BEFORE UPDATE OF iri ON concept
    FOR EACH ROW WHEN (OLD.iri IS NOT NULL AND NEW.iri IS DISTINCT FROM OLD.iri)
    EXECUTE FUNCTION concept_iri_stays();

-- One document's proposal lies under none of another's: its readers would see the other's label. A confirmed
-- concept may lie on either side, as either of the two may be confirmed first
CREATE FUNCTION concept_broader_fits() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT FROM concept c JOIN concept b ON b.home_document_id <> c.home_document_id
        WHERE c.id = NEW.concept_id AND b.id = NEW.broader_id
    ) THEN
        RAISE EXCEPTION 'concept % and concept % are proposals of two documents', NEW.concept_id, NEW.broader_id
            USING ERRCODE = 'check_violation', CONSTRAINT = 'concept_broader_fits';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER concept_broader_fits BEFORE INSERT OR UPDATE ON concept_broader
    FOR EACH ROW EXECUTE FUNCTION concept_broader_fits();

-- The lock the writes that could close a ring between them share, held until their transaction ends: the
-- triggers below take it, and so does first whoever writes concepts or deletes a document with its proposals
-- (app/db/concepts.py, lock_concepts) - taken here, after a row's own lock, two of them could wait for each
-- other the other way round (as lock_node_tree, 0014). A tree's lock comes before it
CREATE FUNCTION lock_concepts() RETURNS void LANGUAGE sql AS $$
    SELECT pg_advisory_xact_lock(hashtextextended('concepts', 0))
$$;

-- No concept comes to be broader than itself, nor merged into itself, over others: looked for once the
-- statement has written all its rows, under the lock, in a snapshot that sees what the last holder wrote
CREATE FUNCTION concept_broader_without_ring() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM read_committed_alone('what is broader is written');
    PERFORM lock_concepts();
    IF EXISTS (
        WITH RECURSIVE up (id) AS (
            SELECT NEW.broader_id
            UNION
            SELECT b.broader_id FROM concept_broader b JOIN up ON b.concept_id = up.id
        )
        SELECT FROM up WHERE id = NEW.concept_id
    ) THEN
        RAISE EXCEPTION 'concept % would be broader than itself', NEW.concept_id
            USING ERRCODE = 'check_violation', CONSTRAINT = 'concept_broader_without_ring';
    END IF;
    RETURN NULL;
END
$$;
CREATE CONSTRAINT TRIGGER concept_broader_without_ring AFTER INSERT OR UPDATE ON concept_broader
    FOR EACH ROW EXECUTE FUNCTION concept_broader_without_ring();

CREATE FUNCTION concept_merge_without_ring() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM read_committed_alone('a concept is merged');
    PERFORM lock_concepts();
    IF EXISTS (
        WITH RECURSIVE up (id) AS (
            SELECT NEW.merged_into_id
            UNION
            SELECT c.merged_into_id FROM concept c JOIN up ON c.id = up.id WHERE c.merged_into_id IS NOT NULL
        )
        SELECT FROM up WHERE id = NEW.id
    ) THEN
        RAISE EXCEPTION 'concept % would be merged into itself', NEW.id
            USING ERRCODE = 'check_violation', CONSTRAINT = 'concept_merge_without_ring';
    END IF;
    RETURN NULL;
END
$$;
CREATE CONSTRAINT TRIGGER concept_merge_without_ring AFTER INSERT OR UPDATE OF merged_into_id ON concept
    FOR EACH ROW WHEN (NEW.merged_into_id IS NOT NULL) EXECUTE FUNCTION concept_merge_without_ring();
