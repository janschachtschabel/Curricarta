-- The area a node lies in (plan M3c E1; cur-kern.ttl, cur:inArea, cur:AreaConcept): a third relation of the links
-- to concepts (0042), of a node by its title to an area concept (0041). At the node alone: its statements and
-- what lies under it inherit the area by the tree. An image that knows the two others only goes on writing them:
-- what it writes fits as before. It cannot read the third: a node with such a row gets no answer for its concepts,
-- and its export names a confirmed area as cur:mentions (docs/uebergabe/sicherung.md, "Rollback").
ALTER TABLE concept_link
    DROP CONSTRAINT concept_link_relation_check,
    ADD CONSTRAINT concept_link_relation_check CHECK (relation IN ('mentions', 'expresses', 'inArea')),
    ADD CONSTRAINT concept_link_in_area_of_node CHECK (relation <> 'inArea' OR node_id IS NOT NULL);

-- As in 0042, an area what a node is in
CREATE OR REPLACE FUNCTION concept_link_fits() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    unfit text;
BEGIN
    SELECT CASE
        WHEN c.concept_class <> CASE NEW.relation
            WHEN 'mentions' THEN 'content' WHEN 'expresses' THEN 'competency' WHEN 'inArea' THEN 'area'
            END THEN 'class'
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
