-- The alignments of confirmed concepts to authority data (plan M3c C1; cur-kern.ttl, cur:Alignment): a content
-- to Wikidata and the GND, a competency to ESCO. Each is a proposal until the editors confirm it; a rejected
-- one stays, so that it is not made again. The target's label and version are copied and no key leads to its
-- entry (0044): a new release takes no confirmed alignment away. What a merged concept has is read at its
-- target (app/db/alignments.py), never rewritten, so a merge taken back gives it back. No row is a document's:
-- no trigger keeps those of a frozen one (0022).

-- A run over the concepts that are due, by rule or by the model: no extraction_run, as it is of no document
CREATE TABLE alignment_run (
    id uuid PRIMARY KEY,
    kind text NOT NULL DEFAULT 'alignment_run' CHECK (kind = 'alignment_run'),
    job_id uuid REFERENCES job (id) ON DELETE SET NULL,
    attempt integer CHECK (attempt >= 1),
    model text CHECK (length(model) BETWEEN 1 AND 200),  -- none asked by the rules
    prompt_version text CHECK (length(prompt_version) BETWEEN 1 AND 100),
    raw_response_key text CHECK (length(raw_response_key) BETWEEN 1 AND 512),
    -- how it ended, as an extraction_run (0017): none while it runs, or where its attempt was cancelled
    outcome text CHECK (outcome IN ('done', 'failed', 'budget_exhausted')),
    result jsonb CHECK (jsonb_typeof(result) = 'object'),
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    FOREIGN KEY (id, kind) REFERENCES entity (id, kind),
    CONSTRAINT alignment_run_ends_with_its_outcome CHECK ((finished_at IS NULL) = (outcome IS NULL)),
    CONSTRAINT alignment_run_ends_after_its_start CHECK (finished_at >= started_at)
);
CREATE INDEX alignment_run_of_job ON alignment_run (job_id) WHERE job_id IS NOT NULL;

CREATE TABLE alignment (
    id uuid PRIMARY KEY,
    kind text NOT NULL DEFAULT 'alignment' CHECK (kind = 'alignment'),
    source_id uuid NOT NULL REFERENCES entity (id),
    system text NOT NULL CHECK (system IN ('wikidata', 'gnd', 'esco')),
    target_iri text NOT NULL CHECK (target_iri ~ '^https?://' AND length(target_iri) <= 2000),
    target_label text NOT NULL CHECK (has_text(target_label) AND length(target_label) <= 500),
    target_version text NOT NULL CHECK (has_text(target_version) AND length(target_version) <= 200),
    relation_scheme text NOT NULL
        CHECK (relation_scheme = 'https://w3id.org/wlo/curriculum/vocab#AlignmentRelations'),
    relation_iri text NOT NULL,
    origin_scheme text NOT NULL CHECK (origin_scheme = 'https://w3id.org/wlo/curriculum/vocab#Origins'),
    origin_iri text NOT NULL,
    rule_id text CHECK (has_text(rule_id) AND length(rule_id) <= 200),
    method_scheme text NOT NULL CHECK (method_scheme = 'https://w3id.org/wlo/curriculum/vocab#Methods'),
    method_iri text NOT NULL,
    review_status_scheme text NOT NULL
        CHECK (review_status_scheme = 'https://w3id.org/wlo/curriculum/vocab#ReviewStatuses'),
    review_status_iri text NOT NULL,
    confidence numeric CHECK (confidence >= 0 AND confidence <= 1),  -- NaN sorts above 1
    candidate_rank integer CHECK (candidate_rank >= 1),  -- among the candidates offered; none where none were
    rationale text CHECK (has_text(rationale) AND length(rationale) <= 5000),
    -- the role that decided, as role_grant lists them (0004): never a person's name (cur:reviewedBy)
    reviewed_by_role text CHECK (reviewed_by_role IN ('admin', 'redaktion', 'nutzer')),
    source_hash text NOT NULL CHECK (source_hash ~ '^[0-9a-f]{64}$'),  -- of label and qualifier, as read
    run_id uuid REFERENCES alignment_run (id) ON DELETE SET NULL,
    revision integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (id, kind) REFERENCES entity (id, kind),
    FOREIGN KEY (relation_scheme, relation_iri) REFERENCES vocab_concept (scheme_iri, iri),
    FOREIGN KEY (origin_scheme, origin_iri) REFERENCES vocab_concept (scheme_iri, iri),
    FOREIGN KEY (method_scheme, method_iri) REFERENCES vocab_concept (scheme_iri, iri),
    FOREIGN KEY (review_status_scheme, review_status_iri) REFERENCES vocab_concept (scheme_iri, iri),
    CONSTRAINT alignment_once UNIQUE (source_id, system, target_iri),
    CONSTRAINT alignment_rule_named
        CHECK ((origin_iri = 'https://w3id.org/wlo/curriculum/vocab#orig_rule') = (rule_id IS NOT NULL)),
    -- cur-shapes.ttl, AlignmentShape
    CONSTRAINT alignment_model_has_confidence
        CHECK (origin_iri <> 'https://w3id.org/wlo/curriculum/vocab#orig_model' OR confidence IS NOT NULL)
);
-- A concept is the same as one entry of a system at most. Of the row's own source alone: two concepts each
-- with its own may be merged into one, and the editors see both there
CREATE UNIQUE INDEX alignment_one_confirmed ON alignment (source_id, system)
    WHERE review_status_iri = 'https://w3id.org/wlo/curriculum/vocab#rev_confirmed'
        AND relation_iri = 'https://w3id.org/wlo/curriculum/vocab#rel_exactMatch';
CREATE INDEX alignment_of_run ON alignment (run_id) WHERE run_id IS NOT NULL;

-- What a concept was last looked up by in a system, so that nothing is asked, or paid for, twice: due again
-- once its label or the release is another
CREATE TABLE alignment_lookup (
    source_id uuid NOT NULL REFERENCES entity (id),
    system text NOT NULL CHECK (system IN ('wikidata', 'gnd', 'esco')),
    source_hash text NOT NULL CHECK (source_hash ~ '^[0-9a-f]{64}$'),
    release_id uuid NOT NULL,  -- no foreign key: a release goes once another took its place (0044)
    outcome text NOT NULL CHECK (outcome IN ('linked', 'open', 'none')),
    asked_model text CHECK (length(asked_model) BETWEEN 1 AND 200),
    asked_prompt text CHECK (length(asked_prompt) BETWEEN 1 AND 100),
    PRIMARY KEY (source_id, system),
    CONSTRAINT alignment_lookup_asked_by_both CHECK ((asked_model IS NULL) = (asked_prompt IS NULL))
);

-- What is aligned is a confirmed concept, which nothing takes away and which never is a proposal again (0041):
-- so this once true stays so. An area has no entry anywhere
CREATE FUNCTION alignment_fits() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT FROM concept WHERE id = NEW.source_id AND home_document_id IS NULL
            AND NEW.system = ANY (CASE concept_class
                WHEN 'content' THEN ARRAY['wikidata', 'gnd']
                WHEN 'competency' THEN ARRAY['esco']
                ELSE ARRAY[]::text[]
            END)
    ) THEN
        RAISE EXCEPTION '% is not aligned to %', NEW.source_id, NEW.system
            USING ERRCODE = 'check_violation', CONSTRAINT = 'alignment_fits';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER alignment_fits BEFORE INSERT OR UPDATE OF source_id, system ON alignment
    FOR EACH ROW EXECUTE FUNCTION alignment_fits();
