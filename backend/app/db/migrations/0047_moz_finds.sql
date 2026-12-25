-- One embedding model is left, moz (plan M3c H1): it finds the candidates itself, where it only put in order what
-- m2v had found. So the vectors m2v made are of no use, and the index a search reads every confirmed concept's
-- vector from (0043) holds moz's; the check that keeps a vector short enough for it goes along. An embedder of
-- the image before may write m2v's still: they are taken, stand in no index and are compared by nobody.
-- The table is locked whole by the first statement, before a row is deleted: the other way round it would wait
-- for a writer that waits for one of the rows
ALTER TABLE embedding
    DROP CONSTRAINT embedding_fits_the_index,
    ADD CONSTRAINT embedding_fits_the_index CHECK (model <> 'moz' OR dimensions <= 1000);
DROP INDEX embedding_of_everyone;
DELETE FROM embedding WHERE model = 'm2v';
CREATE INDEX embedding_of_everyone ON embedding (model_version) INCLUDE (subject_id, vector)
    WHERE model = 'moz' AND document_id IS NULL AND vector IS NOT NULL;
