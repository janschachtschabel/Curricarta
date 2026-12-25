-- A batch of sources, prepared and then extracted step by step (plan M4v B2): the state of each source stands here,
-- and the beat of the workers (app/batches/beat.py) takes it on from what it finds - its file, its conversion, its
-- document -, so whatever stops in between goes on by itself. The lists of states are app/domain/batches.py's. New
-- tables alone: an image that does not know them starts nothing of a batch and changes nothing of it.
CREATE TABLE batch (
    id uuid PRIMARY KEY,
    account_id uuid NOT NULL REFERENCES account (id),  -- who started it: its jobs run, and are paid for, as this one's
    title text NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
    request_key uuid NOT NULL,  -- the request's own, chosen by who sends it: repeated, it makes no second batch
    request_digest bytea NOT NULL CHECK (octet_length(request_digest) = 32),  -- SHA-256 of what it asked for
    state text NOT NULL DEFAULT 'preparing'
        CHECK (state IN ('preparing', 'ready', 'running', 'held', 'done', 'cancelled')),
    held_code text CHECK (held_code IN ('cap_reached', 'no_budget', 'price_changed', 'model_failing')),
    cap_tokens bigint CHECK (cap_tokens > 0),  -- set by the release, weighed tokens; none: nothing may be spent
    released_for text,  -- the provider, the model and its weights as released: batch_item.price of its sources
    released_by uuid REFERENCES account (id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    beat_at timestamptz,  -- when the beat last started a job of it: the batch waiting longest goes first
    CHECK ((state = 'held') = (held_code IS NOT NULL)),
    CHECK (state NOT IN ('running', 'held') OR cap_tokens IS NOT NULL),
    UNIQUE (account_id, request_key)
);
CREATE INDEX batch_released_by ON batch (released_by) WHERE released_by IS NOT NULL;

CREATE TABLE batch_item (
    batch_id uuid NOT NULL REFERENCES batch (id) ON DELETE CASCADE,
    position integer NOT NULL CHECK (position >= 1),
    source_id uuid REFERENCES source (id) ON DELETE SET NULL,
    sector text NOT NULL,
    regions text[] NOT NULL DEFAULT '{}',
    state text NOT NULL DEFAULT 'waiting' CHECK (state IN (
        'waiting', 'fetching', 'converting', 'reckoning', 'prepared', 'extracting', 'done', 'failed', 'skipped'
    )),
    code text CHECK (length(code) <= 60),  -- why it failed, was skipped or waits
    begun boolean NOT NULL DEFAULT false,  -- a document was made for it: without one, somebody deleted that
    -- it ended by the model: one of those in a row, or put back to wait with its batch (app/db/batch_by_model.py)
    by_model text CHECK (by_model IN ('counted', 'put_back')),
    wait_until timestamptz,  -- its host rests until then
    rests integer NOT NULL DEFAULT 0,  -- how often it did
    conversion_id uuid REFERENCES conversion (id) ON DELETE SET NULL,
    document_id uuid REFERENCES document (id) ON DELETE SET NULL,
    job_id uuid,  -- the open step's; no key: retention takes jobs
    expected_tokens bigint,
    unfavourable_tokens bigint,
    room_tokens bigint,  -- held beside for the requests asked at once
    whole_tokens bigint,  -- of the figures: what a job begun anew reads of the document before the cache holds it
    price text,  -- the provider, the model and its weights: what a token of the figures costs
    reckoned_for text,  -- the price, answer cap, window, units at once, vocabulary release
    reckoned_at timestamptz,
    changed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (batch_id, position),
    UNIQUE (batch_id, source_id)
);
CREATE INDEX batch_item_source ON batch_item (source_id) WHERE source_id IS NOT NULL;
CREATE INDEX batch_item_conversion ON batch_item (conversion_id) WHERE conversion_id IS NOT NULL;
CREATE INDEX batch_item_document ON batch_item (document_id) WHERE document_id IS NOT NULL;
-- the few steps with a job of their own, counted before each start
CREATE INDEX batch_item_job ON batch_item (job_id) WHERE job_id IS NOT NULL;

-- The extractions a batch pays for, each attempt of an item: a reservation finds its batch by its job
CREATE TABLE batch_job (
    job_id uuid PRIMARY KEY,  -- no key: retention takes jobs, what they spent stays
    batch_id uuid NOT NULL,
    position integer NOT NULL,
    FOREIGN KEY (batch_id, position) REFERENCES batch_item ON DELETE CASCADE
);
CREATE INDEX batch_job_batch ON batch_job (batch_id);
-- Whether a conversion was read already is asked of each source, in every beat and for each page
CREATE INDEX document_conversion ON document (conversion_id);
CREATE INDEX llm_usage_job ON llm_usage (job_id) WHERE job_id IS NOT NULL;
