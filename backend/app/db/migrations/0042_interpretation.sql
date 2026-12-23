-- What N1 reads of a document's statements, titles and content (plan M3b B2; cur-kern.ttl, cur:Decomposition,
-- cur:mentions, cur:expresses): a statement's decompositions, and the links of a decomposition, a node or a
-- statement to the concepts (0041). It lies beside the document and is none of its rows: N1 runs again and the
-- editors review it after the document is frozen, so no trigger keeps it (0022), no draft copy takes it with
-- the rows (app/db/interpretation_copy.py does, where it still fits), and neither X5 nor the Kern export reads
-- it. Every row says in ``text_hash`` what it was read from; what reads otherwise by now is out of date.
-- Here: what a row must have, and that it fits as it is written. What changes after - a statement's kind or
-- addressees by an editor of the draft, a concept confirmed, rejected or merged - is refused nowhere for the
-- sake of a row here: the row stays as it is, and its readers ask whether it still applies
-- (app/db/interpretations.py).

-- One thing a statement asks for: an action on an object, under a condition, in the statement's own words
CREATE TABLE decomposition (
    id uuid PRIMARY KEY,
    kind text NOT NULL DEFAULT 'decomposition' CHECK (kind = 'decomposition'),
    document_id uuid NOT NULL REFERENCES document (id) ON DELETE CASCADE,
    statement_id uuid NOT NULL,
    position integer NOT NULL CHECK (position >= 1),  -- among the statement's, from 1
    text_hash text NOT NULL CHECK (text_hash ~ '^[0-9a-f]{64}$'),  -- the statement's, as it was read
    action_text text NOT NULL CHECK (has_text(action_text) AND length(action_text) <= 20000),
    operator_iri text REFERENCES vocab_concept (iri),  -- its lemma (trigger below); none where not known
    object_text text CHECK (has_text(object_text) AND length(object_text) <= 20000),
    condition_text text CHECK (has_text(condition_text) AND length(condition_text) <= 20000),
    quality_criterion text CHECK (has_text(quality_criterion) AND length(quality_criterion) <= 20000),
    development_qualifier text CHECK (has_text(development_qualifier) AND length(development_qualifier) <= 20000),
    autonomy_scheme text CHECK (autonomy_scheme = 'https://w3id.org/wlo/curriculum/vocab#Autonomies'),
    autonomy_iri text,
    knowledge_type_scheme text
        CHECK (knowledge_type_scheme = 'https://w3id.org/wlo/curriculum/vocab#KnowledgeTypes'),
    knowledge_type_iri text,
    competence_dimension_iri text REFERENCES vocab_concept (iri),  -- of a competency model (trigger below)
    -- what the check back found (app/domain/interpretation.py)
    checks text[] NOT NULL DEFAULT '{}' CONSTRAINT decomposition_checks_check CHECK (
        checks <@ ARRAY['object_not_verbatim', 'action_not_verbatim', 'part_not_verbatim', 'lemma_unknown']
    ),
    origin_scheme text NOT NULL CHECK (origin_scheme = 'https://w3id.org/wlo/curriculum/vocab#Origins'),
    origin_iri text NOT NULL,
    review_status_scheme text NOT NULL
        CHECK (review_status_scheme = 'https://w3id.org/wlo/curriculum/vocab#ReviewStatuses'),
    review_status_iri text NOT NULL,
    confidence numeric CHECK (confidence >= 0 AND confidence <= 1),  -- NaN sorts above 1
    run_id uuid,  -- the run that made it; a run taken away leaves what it made
    revision integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (document_id, id),  -- a link names the decomposition with the document
    CONSTRAINT decomposition_place UNIQUE (statement_id, position),
    FOREIGN KEY (document_id, statement_id) REFERENCES statement (document_id, id) ON DELETE CASCADE,
    FOREIGN KEY (document_id, run_id) REFERENCES extraction_run (document_id, id) ON DELETE SET NULL (run_id),
    FOREIGN KEY (id, kind) REFERENCES entity (id, kind),
    FOREIGN KEY (autonomy_scheme, autonomy_iri) REFERENCES vocab_concept (scheme_iri, iri),
    FOREIGN KEY (knowledge_type_scheme, knowledge_type_iri) REFERENCES vocab_concept (scheme_iri, iri),
    FOREIGN KEY (origin_scheme, origin_iri) REFERENCES vocab_concept (scheme_iri, iri),
    FOREIGN KEY (review_status_scheme, review_status_iri) REFERENCES vocab_concept (scheme_iri, iri),
    CONSTRAINT decomposition_autonomy_named CHECK ((autonomy_scheme IS NULL) = (autonomy_iri IS NULL)),
    CONSTRAINT decomposition_knowledge_type_named
        CHECK ((knowledge_type_scheme IS NULL) = (knowledge_type_iri IS NULL))
);
CREATE INDEX decomposition_of_run ON decomposition (run_id) WHERE run_id IS NOT NULL;

-- What is decomposed is a learning outcome, a development goal or a standard (cur-shapes.ttl,
-- DecompositionShape; app/domain/interpretation.py, DECOMPOSED_KINDS), its operator a lemma of the core's list
-- (as concept_fits, 0041), its dimension one of a competency model (as level_assignment_fits, 0035)
CREATE FUNCTION decomposition_fits() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    unfit text;
BEGIN
    SELECT CASE
        WHEN EXISTS (
            SELECT FROM statement WHERE id = NEW.statement_id AND statement_kind_iri NOT IN (
                'https://w3id.org/wlo/curriculum/vocab#kind_learningOutcome',
                'https://w3id.org/wlo/curriculum/vocab#kind_developmentGoal',
                'https://w3id.org/wlo/curriculum/vocab#kind_standard'
            )
        ) THEN 'kind'
        WHEN EXISTS (
            SELECT FROM vocab_concept WHERE iri = NEW.operator_iri
                AND scheme_iri <> 'https://w3id.org/wlo/curriculum/operator/Lemmas'
        ) THEN 'operator'
        WHEN EXISTS (
            SELECT FROM vocab_concept WHERE iri = NEW.competence_dimension_iri
                AND NOT 'https://w3id.org/wlo/curriculum/core#CompetenceDimension' = ANY (types)
        ) THEN 'competence_dimension'
    END INTO unfit;
    IF unfit IS NOT NULL THEN
        RAISE EXCEPTION 'decomposition %: its % does not fit', NEW.id, unfit
            USING ERRCODE = 'check_violation', CONSTRAINT = 'decomposition_' || unfit || '_fits';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER decomposition_fits
    BEFORE INSERT OR UPDATE OF statement_id, operator_iri, competence_dimension_iri ON decomposition
    FOR EACH ROW EXECUTE FUNCTION decomposition_fits();

-- What a decomposition, a node (by its title) or a statement (of content) is about, a content concept
-- (cur:mentions), and the competency a decomposition says (cur:expresses). A rejected link stays, so that it is
-- not made again. The concept it names is the one that was chosen: merged after, it is followed by the readers
-- (app/db/concepts.py, canonical), never rewritten, so a merge taken back gives the links back as they were
CREATE TABLE concept_link (
    id uuid PRIMARY KEY,
    kind text NOT NULL DEFAULT 'concept_link' CHECK (kind = 'concept_link'),
    -- its own way to the document, as the concepts a document proposed go with it at once (0041): both are
    -- gone before the key between them is looked at
    document_id uuid NOT NULL REFERENCES document (id) ON DELETE CASCADE,
    node_id uuid,
    statement_id uuid,
    decomposition_id uuid,
    relation text NOT NULL CHECK (relation IN ('mentions', 'expresses')),
    concept_id uuid NOT NULL REFERENCES concept (id),
    mention_text text CHECK (has_text(mention_text) AND length(mention_text) <= 20000),  -- the words that name it
    -- of what it was read from: the statement's, a decomposition's too, or the node's title's
    text_hash text NOT NULL CHECK (text_hash ~ '^[0-9a-f]{64}$'),
    origin_scheme text NOT NULL CHECK (origin_scheme = 'https://w3id.org/wlo/curriculum/vocab#Origins'),
    origin_iri text NOT NULL,
    rule_id text CHECK (has_text(rule_id) AND length(rule_id) <= 200),
    method_scheme text NOT NULL CHECK (method_scheme = 'https://w3id.org/wlo/curriculum/vocab#Methods'),
    method_iri text NOT NULL,
    review_status_scheme text NOT NULL
        CHECK (review_status_scheme = 'https://w3id.org/wlo/curriculum/vocab#ReviewStatuses'),
    review_status_iri text NOT NULL,
    confidence numeric CHECK (confidence >= 0 AND confidence <= 1),
    candidate_rank integer CHECK (candidate_rank >= 1),  -- among the candidates offered; none where it was not
    run_id uuid,
    revision integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT concept_link_once
        UNIQUE NULLS NOT DISTINCT (node_id, statement_id, decomposition_id, relation, concept_id),
    FOREIGN KEY (document_id, node_id) REFERENCES node (document_id, id) ON DELETE CASCADE,
    FOREIGN KEY (document_id, statement_id) REFERENCES statement (document_id, id) ON DELETE CASCADE,
    FOREIGN KEY (document_id, decomposition_id) REFERENCES decomposition (document_id, id) ON DELETE CASCADE,
    FOREIGN KEY (document_id, run_id) REFERENCES extraction_run (document_id, id) ON DELETE SET NULL (run_id),
    FOREIGN KEY (id, kind) REFERENCES entity (id, kind),
    FOREIGN KEY (origin_scheme, origin_iri) REFERENCES vocab_concept (scheme_iri, iri),
    FOREIGN KEY (method_scheme, method_iri) REFERENCES vocab_concept (scheme_iri, iri),
    FOREIGN KEY (review_status_scheme, review_status_iri) REFERENCES vocab_concept (scheme_iri, iri),
    CONSTRAINT concept_link_one_holder CHECK (num_nonnulls(node_id, statement_id, decomposition_id) = 1),
    CONSTRAINT concept_link_expresses_of_decomposition
        CHECK (relation <> 'expresses' OR decomposition_id IS NOT NULL),
    CONSTRAINT concept_link_rule_named
        CHECK ((origin_iri = 'https://w3id.org/wlo/curriculum/vocab#orig_rule') = (rule_id IS NOT NULL))
);
CREATE INDEX concept_link_of_document ON concept_link (document_id);
CREATE INDEX concept_link_of_statement ON concept_link (statement_id) WHERE statement_id IS NOT NULL;
CREATE INDEX concept_link_of_decomposition ON concept_link (decomposition_id) WHERE decomposition_id IS NOT NULL;
CREATE INDEX concept_link_of_concept ON concept_link (concept_id);
CREATE INDEX concept_link_of_run ON concept_link (run_id) WHERE run_id IS NOT NULL;

-- What is mentioned is a content concept, what is expressed a competency - of a statement that addresses
-- learners (cur-shapes.ttl, DecompositionShape) -, and either is confirmed or a proposal of the link's own
-- document: another's would tell that document's words, and keep it from being deleted. A proposal comes to be
-- everyone's and never another document's (0041), so this once true stays so
CREATE FUNCTION concept_link_fits() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    unfit text;
BEGIN
    SELECT CASE
        WHEN c.concept_class <> CASE NEW.relation
            WHEN 'mentions' THEN 'content' WHEN 'expresses' THEN 'competency' END THEN 'class'
        WHEN c.home_document_id <> NEW.document_id THEN 'home'
        WHEN NEW.relation = 'expresses' AND EXISTS (
            SELECT FROM decomposition d WHERE d.id = NEW.decomposition_id AND NOT EXISTS (
                SELECT FROM statement_addressee a WHERE a.statement_id = d.statement_id
                    AND a.addressee_iri = 'https://w3id.org/wlo/curriculum/vocab#addr_learner'
            )
        ) THEN 'addressee'
    END INTO unfit FROM concept c WHERE c.id = NEW.concept_id;
    IF unfit IS NOT NULL THEN
        RAISE EXCEPTION 'link % to concept %: the % does not fit', NEW.id, NEW.concept_id, unfit
            USING ERRCODE = 'check_violation', CONSTRAINT = 'concept_link_' || unfit || '_fits';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER concept_link_fits
    BEFORE INSERT OR UPDATE OF document_id, decomposition_id, relation, concept_id ON concept_link
    FOR EACH ROW EXECUTE FUNCTION concept_link_fits();
