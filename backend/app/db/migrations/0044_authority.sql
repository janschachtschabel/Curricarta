-- Authority data (plan M3c A1, V1; app/db/authority.py): what Wikidata, GND, ESCO and KldB name, read from
-- their files and looked up here, never asked of them. A release is written whole beside the active one and
-- becomes it by a pointer (authority_source), in one transaction; the ones before go afterwards, in batches.
-- All of it can be loaded again. So nothing else names these rows: a link to an entry copies what it needs
-- (plan M3c V5), and a new release takes no confirmed link away. No row is a document's: no trigger keeps those
-- of a frozen one (0022).
CREATE TABLE authority_release (
    id uuid PRIMARY KEY,
    source text NOT NULL CHECK (source IN ('wikidata', 'gnd', 'esco', 'kldb')),
    version text NOT NULL CHECK (has_text(version) AND length(version) <= 200),
    released_on date NOT NULL,  -- when its files were made, not when they were loaded
    files_hash text NOT NULL CHECK (files_hash ~ '^[0-9a-f]{64}$'),  -- SHA-256 over the files' checksums
    entries integer NOT NULL CHECK (entries >= 0),
    loaded_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, source)  -- for the keys below: whose release it is
);

-- A source's row is made as it is first loaded, or as that fails: a backup may leave these tables' rows out
CREATE TABLE authority_source (
    source text PRIMARY KEY CHECK (source IN ('wikidata', 'gnd', 'esco', 'kldb')),
    active_release_id uuid,  -- none before the first load
    last_attempt_at timestamptz,
    last_outcome text CHECK (last_outcome IN ('loaded', 'unchanged', 'failed')),
    FOREIGN KEY (active_release_id, source) REFERENCES authority_release (id, source)
);

CREATE TABLE authority_entry (
    release_id uuid NOT NULL REFERENCES authority_release (id),
    id text NOT NULL CHECK (has_text(id) AND length(id) <= 500),  -- QID, GND number, ESCO IRI, ISCO, KldB code
    kind text NOT NULL
        CHECK (kind IN ('item', 'subject', 'place', 'skill', 'occupation', 'isco', 'kldb')),
    label text NOT NULL CHECK (has_text(label) AND length(label) <= 500),
    description text CHECK (has_text(description) AND length(description) <= 10000),
    code text CHECK (has_text(code) AND length(code) <= 100),
    same_as text CHECK (same_as ~ '^Q[1-9][0-9]{0,15}$'),  -- the Wikidata item a GND record names
    ambiguous boolean NOT NULL DEFAULT false,  -- a disambiguation page
    PRIMARY KEY (release_id, id)
);
CREATE INDEX authority_entry_of_item ON authority_entry (release_id, same_as);
CREATE INDEX authority_entry_of_code ON authority_entry (release_id, kind, code);

-- The names an entry is found by, its own among them. No foreign key to the entry: both are written by one
-- function in one transaction, and the check would look each of some millions up
CREATE TABLE authority_label (
    release_id uuid NOT NULL,
    entry_id text NOT NULL,
    source text NOT NULL,  -- the release's: an index sees no other table
    label text NOT NULL CHECK (has_text(label) AND length(label) <= 500),
    -- as labels are compared (app/domain/concepts.py), and that without a closing qualifier
    -- (app/domain/alignment.py). In bytes: an index takes no row over 2,704
    label_key text NOT NULL CHECK (has_text(label_key) AND octet_length(label_key) <= 2000),
    base_key text NOT NULL CHECK (has_text(base_key) AND octet_length(base_key) <= 2000),
    role text NOT NULL CHECK (role IN ('pref', 'alt')),
    FOREIGN KEY (release_id, source) REFERENCES authority_release (id, source)
);
CREATE INDEX authority_label_of_key ON authority_label (release_id, label_key);
CREATE INDEX authority_label_of_base ON authority_label (release_id, base_key);
-- Words in any form and parts of words, of the sources searched by them alone: Wikidata and GND have some
-- millions of labels, found by their key. No list of what is new (fastupdate): every search would read it
-- whole until a vacuum
CREATE INDEX authority_label_words ON authority_label USING gin (to_tsvector('german', label))
    WITH (fastupdate = off) WHERE source IN ('esco', 'kldb');
CREATE INDEX authority_label_trigrams ON authority_label USING gin (label gin_trgm_ops)
    WITH (fastupdate = off) WHERE source IN ('esco', 'kldb');

-- From a KldB code to the ISCO codes its key leads to, the main one first. No foreign key to the entries: the
-- ISCO groups come with ESCO's release
CREATE TABLE authority_relation (
    release_id uuid NOT NULL REFERENCES authority_release (id),
    from_id text NOT NULL CHECK (has_text(from_id) AND length(from_id) <= 500),
    to_id text NOT NULL CHECK (has_text(to_id) AND length(to_id) <= 500),
    rank integer NOT NULL CHECK (rank >= 1),
    PRIMARY KEY (release_id, from_id, to_id)
);
