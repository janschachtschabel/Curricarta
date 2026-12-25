-- A fifth source of authority data (plan M3d B1; app/authority/wikipedia.py): of the German Wikipedia's articles
-- the item, the title and the introduction, as entries of a kind of their own. Shown beside a link to the item,
-- they are nothing to link to: the systems of an alignment (0045) stay three, and the entries have no labels,
-- which only what is searched has.
-- Each check is wider than the one before it: the rows there pass, and an image without this source works on
-- beside it
ALTER TABLE authority_release
    DROP CONSTRAINT authority_release_source_check,
    ADD CONSTRAINT authority_release_source_check
        CHECK (source IN ('wikidata', 'gnd', 'esco', 'kldb', 'wikipedia'));
ALTER TABLE authority_source
    DROP CONSTRAINT authority_source_source_check,
    ADD CONSTRAINT authority_source_source_check
        CHECK (source IN ('wikidata', 'gnd', 'esco', 'kldb', 'wikipedia'));
ALTER TABLE authority_entry
    DROP CONSTRAINT authority_entry_kind_check,
    ADD CONSTRAINT authority_entry_kind_check
        CHECK (kind IN ('item', 'subject', 'place', 'skill', 'occupation', 'isco', 'kldb', 'article'));
