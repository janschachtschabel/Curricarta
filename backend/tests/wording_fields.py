"""What a text of a document is, to who does not edit it (plan M4v A2): of each field of the API's answers
that may hold a text (``Model.field``, tests/answer_models.py) and of each text column of a document
(``table.column``) whether it is

- ``WORDING``: the document's own words, or made of them - told where the rights of its entry let them be told
  whole, else null or an empty list, in the query (app/db/access.py, ``WORDING``);
- ``STRUCTURE``: what a document and its rows are called, numbered, counted and classed by, and what is of no
  document - told with its row; of a register entry what it is, what its file is called
  and how that came: told to whoever sees the entry;
- ``WORKING_STATE``: how it was read and stands with its editors, and what the editors or an account alone are
  shown - told to no one else.

A new one is in none and fails the tests that ask (tests/api/test_wording_guards.py) until somebody has
said which. In doubt it is wording."""

from typing import Final


def _of(named: dict[str, str]) -> frozenset[str]:
    return frozenset(f"{holder}.{name}" for holder, names in named.items() for name in names.split())


WORDING: Final = _of({
    # of the answers
    "AssessmentOut": "label",
    "Block": "text",
    "Cell": "text",
    "ContextOut": "institution_text target_group_text",
    "DecompositionOut": "action_text condition_text development_qualifier object_text quality_criterion",
    "ExcerptPieceOut": "text",  # of a section found (plan M4 A5)
    "OccupationLinkOut": "mention_text",
    "RuleOut": "option_texts verbatim",
    "SpecificationOut": "field_text",
    "StatementOut.fields": """
        codeText contextText exampleText lead_in levelText purposeText referenceMarker timeText verbatim
    """,
    "StatementOut": "text_hash",
    "TrainedSpecificationOut": "field_text",
    "assessments.TargetOut": "label",
    "document_tree.AnchorOut": "quote",
    "interpretation_rows.LinkOut": "mention_text",
    "rule_answers.LinkOut": "label",
    # of the columns
    "anchor": "quote",
    "applicability_context": "institution_text target_group_text",
    "assessment": "label",
    "concept_link": "mention_text",
    "conversion": "markdown",
    "decomposition": "action_text condition_text development_qualifier object_text quality_criterion",
    "document_block": "cells text",
    "document_measure": "key",  # of a marker, as the document writes it (plan M4 A3)
    "frame_part": "content",
    "occupation_link": "mention_text",
    "section_words": "words",  # the stems of a section's wording (plan M4 A5)
    "specification": "field_text",
    "statement": "details lead_in text_hash verbatim",
})  # fmt: skip
STRUCTURE: Final = _of({
    # of the answers
    "AccessNoteOut": "categories text url",
    "AcquisitionOut": "chain received_name",
    "AlignmentOut": "origin relation review_status",
    "AssessmentOut": "assessment_kind iri origin parent_kind review_status",
    "Block": "id",
    "Cell": "id",
    "ConceptAlignmentOut": "origin relation review_status",
    "ConceptAlignmentsOut": "definition label qualifier",
    "ConceptBrief": "label language qualifier",
    "ConceptHitOut": "broader label language qualifier",
    "ConceptNameOut": "label language",
    "ConceptOut": "definition granularity iri label labels language operator_iri origin qualifier",
    "ContextOut": "formality origin review_status sector",
    "ContinuedOut": "id",
    "ConversionOut": "printed_pages",
    "CoverageCell": "region",
    "CoverageLine": "subject",
    "CoverageOut": "sector",
    "CurrentOut": "edition iri",
    "DecompositionOut": "autonomy competence_dimension knowledge_type operator_iri origin review_status",
    "DocumentOccupationsOut": "directory",
    "DocumentOut": "document_type_iri edition iri issuer origin_url regions sector title",
    "DocumentPageOut": "printed_page",
    "EntryOut": "code description id kind label version",
    "FacetsOut": "school_forms subject",
    "FieldOut": "key",
    "FormOut": "groups profile sector",
    "FoundDocumentOut": "edition issuer regions sector title",
    "FoundNameOut": "code name version",
    "Info": "name version",
    "IntroductionOut": "license license_url text title url",  # of an article, never of a document
    "KindOut": "iri label",
    "KnownPlan": "country subjects title url",  # an entry of no account, as in the register
    "LevelOut": "competence_dimension dimension level level_to origin relation review_status",
    "LevelRuleOut": "dimensions unless",
    "MemPlanOut": "attribution class_iri graph iri land_iri licence region school_types subjects title",
    "NodeOut.fields": "code function node_type obligation original_title",
    "NodeOut": "iri origin review_status",
    "OccupationLinkOut": "origin review_status",
    "OccupationOut": "code version",
    "PageOut": "printed_page",
    "PlacementOut": "iri obligation origin review_status",
    "RuleOut": "amount_unit iri kind origin requirement_kind review_status",
    "SeedOut": "archive_url archived_at binding school_form stage subject subject_key",
    "SourceDetail": "country license rights_evidence sector title url",
    "SourceEntry": "country sector title url",
    "SourceFileOut": "mime name sha256",
    "SourceOut": "version",
    "SpecificationOut": "key spec_kind title type",
    "SpecificationPlaceOut": "title",
    "StatementInterpretationOut": "labels",
    "StatementOut.fields": "addressees obligation statement_kind subkind",
    "StatementOut": "iri origin review_status",
    "SupersededOut": "edition iri",
    "TimeSpanOut": "origin review_status time_kind time_relation",
    "TitlePieceOut": "text",  # of a section's title
    "TrainedSpecificationOut": "title",
    "ValueOut": "alt_labels broader definition delimitation dimension examples group iri label notation note",
    "VariantOut": "key label variant_kind",
    "VariantPlaceOut": "label",
    "WorkOut": "iri region short_title title",
    "WorkloadOut": "origin review_status unit workload_kind",
    "alignment_answers.TargetOut": "iri label version",
    "assessments.ChoiceOut": "kind label",
    "assessments.TargetOut": "kind",
    "document_tree.AnchorOut": "blocks match_kind printed_page",
    "interpretation_rows.LinkOut": "method origin review_status",
    "rule_answers.AnchorOut": "blocks",
    "rule_answers.ChoiceOut": "iri label",
    "rule_answers.TargetOut": "label",
    # of the columns
    "anchor": "kind match_kind_iri match_kind_scheme printed_page",
    "applicability_context": """
        formality_iri formality_scheme kind origin_iri origin_scheme review_status_iri review_status_scheme
        sector_iri sector_scheme
    """,
    "assessment": """
        assessment_kind_iri assessment_kind_scheme iri kind origin_iri origin_scheme review_status_iri
        review_status_scheme
    """,
    "concept_link": """
        kind method_iri method_scheme origin_iri origin_scheme relation review_status_iri
        review_status_scheme
    """,
    "conversion": "kind printed_pages",
    "decomposition": """
        autonomy_iri autonomy_scheme checks competence_dimension_iri kind knowledge_type_iri
        knowledge_type_scheme operator_iri origin_iri origin_scheme review_status_iri review_status_scheme
    """,
    "document": """
        binding_iri binding_scheme document_type_iri draft_iri edition iri issued issuer kind legal_form_iri
        legal_form_scheme lifecycle_iri lifecycle_scheme regions rights_status sector_iri sector_scheme
        title valid_from valid_until
    """,
    "document_block": "block_id kind",
    "frame_part": "iri kind origin_iri origin_scheme part_kind review_status_iri review_status_scheme",
    "level_assignment": """
        competence_dimension_iri dimension_iri dimension_scheme kind level_iri level_to_iri origin_iri
        origin_scheme relation_iri relation_scheme review_status_iri review_status_scheme
    """,
    "document_measure": "measure",
    "node": """
        code extraction_depth_iri extraction_depth_scheme function_iri function_scheme iri kind
        node_type_iri obligation_iri obligation_scheme origin_iri origin_scheme original_title
        review_status_iri review_status_scheme scope_share_iri scope_share_scheme title_language
    """,
    "occupation_link": """
        kind method_iri method_scheme origin_iri origin_scheme review_status_iri review_status_scheme
    """,
    "placement": """
        iri kind obligation_iri obligation_scheme origin_iri origin_scheme review_status_iri
        review_status_scheme
    """,
    "publication": "audience",
    "rule_link": "role",
    "section_words": "title_words",
    "specification": "iri key kind spec_kind title",
    # values of our own lists, whatever words they were told from: no quotation (plan M4, V5)
    "specification_facet": "school_forms stages subject_key",
    "statement": """
        iri kind language obligation_iri obligation_scheme origin_iri origin_scheme review_status_iri
        review_status_scheme statement_kind_iri statement_kind_scheme subkind_iri
    """,
    "time_span": """
        kind origin_iri origin_scheme review_status_iri review_status_scheme time_kind_iri time_kind_scheme
        time_relation_iri time_relation_scheme
    """,
    "variant": "iri key kind label variant_kind_iri variant_kind_scheme",
    "workload": """
        kind origin_iri origin_scheme review_status_iri review_status_scheme unit_iri unit_scheme
        workload_kind_iri workload_kind_scheme
    """,
})  # fmt: skip
WORKING_STATE: Final = _of({
    # of the answers
    "AccountOut": "name roles",
    "AlignedConceptOut": "definition label qualifier",
    # a batch, all of it: its routes answer editors alone (app/api/batches.py)
    "BatchItemOut": "code regions sector source_title",
    "BatchDetail": "title",
    "BatchOut": "title",
    "ConversionOut": "engine_version error_code",
    "DecisionOut": "content cue decided_by evidence note",
    "ExtractionRef": "error_code kind",
    "FetchOut": "error_code",
    "FindingsOut": "repairable",
    "FocusOut": "holder_kind kind label",
    "HeldOut": "iri maps_to pattern regions role surface_form",
    "JobOut": "error_code kind",
    "KeyEntry": "label",
    "Me": "name roles",
    "MemOrigin": "attribution licence plan_iri",
    "NameOut": "code name",
    "OccupationOut": "name",
    "OtherDraftOut": "title",
    "OtherEditionOut": "edition title",
    "PartRunOut": "counts",
    "PassageOut": "action_text object_text",
    "PlaceOut": "block function title",
    "Progress": "code params",
    "ProposalGroupOut": "label operator_iri",
    "ProposedOut": "edition issuer",
    "ProposedWorkOut": "region short_title title",
    "ProposalPageOut": "documents granularities labels next",
    "ReviewCountsOut": "nodes statements",
    "ReviewCueOut": """
        examples iri kind maps_to notes pattern recognition_hints regions role sector sources surface_form
    """,
    "ReviewItemOut": "description",
    "ReviewOut": "labels",
    "ReviewPageOut": "labels next relations",
    "RunJobOut": "error_code kind",
    "StepOut": "error_code kind",
    "StratumOut": "regions sector",
    "ToSettleOut": "check_failed edition issued issuer regions rights_status sector title valid_from",
    "TermDecisionOut": "content decided_by maps_to note regions role sector term",
    "TermOut": "functions regions sector term",
    "TermsOut": "labels",
    "UnfinishedWorkOut": "short_title title",
    "UnitOut": "key path",
    "batch_answers.ProposalOut": "price",
    "concept_proposals.ProposalOut": "granularity label language origin qualifier",
    "conversions.FindingOut": "code params",
    "document_findings.FindingOut": "message message_lang path rule stage unit",
    "documents.RunOut": "failure stage",
    # of the columns
    "anchor": "section_path table_cell",
    "applicability_context": "rule_id",
    "assessment": "rule_id",
    "batch_item": "by_model code price reckoned_for regions sector state",
    "concept_link": "rule_id text_hash",
    "conversion": "engine engine_version error_code findings status",
    "decomposition": "text_hash",
    "document": """
        mem_attribution mem_class_iri mem_iri mem_land_iri mem_licence mem_school_types mem_subjects serials
    """,
    "document_profile": "new_terms table_schemas term_mappings",
    "embedding": "model model_version text_hash",
    "extraction_run": """
        kind model outcome profile_version prompt_version raw_response_key result stage_iri stage_scheme
    """,
    "extraction_unit": "checked_absent unit_key",
    "frame_part": "rule_id",
    "gold_sample": "frame kind label seed title_pages",
    "level_assignment": "rule_id",
    "node": "mem_classes mem_iri mem_properties rule_id",
    "occupation_link": "rule_id",
    "placement": "rule_id",
    "specification": "applicability",
    "specification_facet": """
        disagrees forms_basis grades_basis stages_basis subject_basis
    """,  # what it was told from, and that the sources differ: the editors' to settle
    "statement": "layout_markers mem_classes mem_iri mem_properties rule_id",
    "time_span": "rule_id",
    "validation_finding": "details message path rule severity",
    "workload": "rule_id",
})  # fmt: skip
