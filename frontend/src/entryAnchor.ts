// Where the document's page shows an entry of its editor sections (plan M3a L; DocumentScope.vue, DocumentRules.vue,
// AssessmentItem.vue): its heading takes the keyboard by this id, which a finding on it leads to (DocumentFindings.vue).

/** The id of the heading of the specification, rule or assessment `id`. */
export const entryAnchor = (id: string): string => `entry-${id}`;
