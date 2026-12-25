-- What a curriculum is counted by on the map (plan M4 A1): the subject, grades, stages and school forms of each
-- specification, told by rules without a model (app/domain/facets.py) or set by hand. Written as its document is
-- frozen, and by hand before and after: a statement about a document that changes no more, not a part of it, so
-- the triggers of 0022 do not hold it. Its values are of our own lists, never the document's words. Reading
-- reckons a draft's anew (app/db/facets.py): what is stored of one is what was set by hand, and the rest as it
-- was then. An image that does not know the table freezes without it: the row is written later.

-- what says a fact: set by hand, a value confirmed in the second layer, the specification's words, the
-- register's seed, nothing (app/domain/facets.py, Basis)
CREATE DOMAIN facet_basis AS text CHECK (VALUE IN ('human', 'value', 'wording', 'register', 'none'));

CREATE TABLE specification_facet (
    specification_id uuid PRIMARY KEY,
    document_id uuid NOT NULL,
    subject_key text CHECK (subject_key ~ '^[a-z][a-z-]{1,39}$'),  -- app/domain/subjects.py
    grade_from smallint CHECK (grade_from BETWEEN 0 AND 13),
    grade_to smallint CHECK (grade_to BETWEEN 0 AND 13),
    stages text[] NOT NULL DEFAULT '{}' CHECK (stages <@ ARRAY[
        'early', 'primary', 'lower_secondary', 'upper_secondary', 'vocational', 'higher', 'continuing'
    ]::text[]),
    school_forms text[] NOT NULL DEFAULT '{}',  -- app/domain/school_forms.py
    -- each fact has its own
    subject_basis facet_basis NOT NULL,
    grades_basis facet_basis NOT NULL,
    stages_basis facet_basis NOT NULL,
    forms_basis facet_basis NOT NULL,
    -- the facts of which what is known says different things
    disagrees text[] NOT NULL DEFAULT '{}'
        CHECK (disagrees <@ ARRAY['subject', 'grades', 'school_forms']::text[]),
    rule_version integer NOT NULL CHECK (rule_version >= 1),  -- app/domain/map_rules.py
    revision integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
    CONSTRAINT specification_facet_grades
        CHECK ((grade_from IS NULL) = (grade_to IS NULL) AND grade_from <= grade_to),
    FOREIGN KEY (document_id, specification_id) REFERENCES specification (document_id, id) ON DELETE CASCADE
);
CREATE INDEX specification_facet_cell ON specification_facet (subject_key, document_id);
