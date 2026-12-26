-- What the search in the wording of curricula compares (plan M4 A5; app/db/section_words.py): of each section of
-- a frozen document the stems of its title, and of its title and its statements, as others are shown them.
-- Written as the document is frozen, and anew for a later state of the rules (app/domain/map_rules.py): a
-- statement about a document that changes no more, not a part of it, so the triggers of 0022 do not hold it.
-- An image that does not know the table freezes without it: python -m app.db.map_rules writes it later.
--
-- The words of a wording are wording, whoever may read it, and stand here whatever the rights of the entry are:
-- a query asks for a document's rows once the reader's right to it is found (app/db/wording_search.py). So the
-- primary key is the one index: none finds a word over all documents.
CREATE TABLE section_words (
    document_id uuid NOT NULL,
    node_id uuid NOT NULL,
    title_words tsvector NOT NULL,
    words tsvector NOT NULL,  -- of its title and its statements, without positions
    PRIMARY KEY (document_id, node_id),
    FOREIGN KEY (document_id, node_id) REFERENCES node (document_id, id) ON DELETE CASCADE
);
