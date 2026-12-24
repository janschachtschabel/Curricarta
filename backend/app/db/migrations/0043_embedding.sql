-- The vectors the search for candidates compares (plan M3b B3, V5; app/db/embeddings.py): of what is linked -
-- objects of decompositions, titles of topics, content statements - and of the concepts, one a subject, model
-- and version of it. Reckoned from texts kept elsewhere and reckoned anew at any time: no trigger keeps those
-- of a frozen document (0022), and no draft copy takes them. The text is not here, only its hash: a vector of
-- a text its subject no longer has is due again. Whoever reads a vector joins the living row it is of, so one
-- left behind is never seen; the sweep takes it (sweep_vectors)
CREATE TABLE embedding (
    -- an entity's row is never taken away: a vector goes with its document, or with the sweep
    subject_id uuid NOT NULL REFERENCES entity (id),
    document_id uuid REFERENCES document (id) ON DELETE CASCADE,  -- the subject's; none of a confirmed concept
    model text NOT NULL CHECK (has_text(model) AND length(model) <= 100),
    model_version text NOT NULL CHECK (has_text(model_version) AND length(model_version) <= 200),
    dimensions integer NOT NULL CHECK (dimensions >= 1),
    -- SHA-256 of the text as it was embedded, not of a wording (cur:textHash): that joins texts whose vectors
    -- differ
    text_hash text NOT NULL CHECK (text_hash ~ '^[0-9a-f]{64}$'),
    vector halfvec,  -- none where the model knows no part of the text: done, and compared with nothing
    made_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (subject_id, model, model_version),
    CONSTRAINT embedding_has_its_dimensions CHECK (vector IS NULL OR vector_dims(vector) = dimensions),
    -- a zero vector's cosine distance is NaN, which sorts anywhere: what has no direction has no vector
    CONSTRAINT embedding_has_a_direction CHECK (l2_norm(vector) > 0),
    -- of the model embedding_of_everyone holds: a longer one would be refused only as its proposal is confirmed
    CONSTRAINT embedding_fits_the_index CHECK (model <> 'm2v' OR dimensions <= 1000)
);
CREATE INDEX embedding_of_document ON embedding (document_id) WHERE document_id IS NOT NULL;
-- The confirmed concepts' of the model whose vectors a search compares one and all (app/db/candidates.py),
-- themselves in the index: in the table they lie scattered among the other documents', which are many more. No
-- index by nearness (plan M3b V5). Of that model alone, whose vectors are short: an index takes no row over
-- 2,704 bytes, some 1,300 dimensions (embedding_fits_the_index)
CREATE INDEX embedding_of_everyone ON embedding (model_version) INCLUDE (subject_id, vector)
    WHERE model = 'm2v' AND document_id IS NULL AND vector IS NOT NULL;

-- A proposal confirmed is everyone's (0041), and so are its vectors: left with the document that proposed it
-- they would go with that, and the concept would be found by its words alone until it is embedded again
CREATE FUNCTION embedding_follows_concept() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    UPDATE embedding SET document_id = NEW.home_document_id WHERE subject_id = NEW.id;
    RETURN NULL;
END
$$;
CREATE TRIGGER embedding_follows_concept AFTER UPDATE OF home_document_id ON concept
    FOR EACH ROW WHEN (NEW.home_document_id IS DISTINCT FROM OLD.home_document_id)
    EXECUTE FUNCTION embedding_follows_concept();
