-- When the publication of a document was last taken back (plan M4 A2): the editors' list tells it, so that nobody
-- who publishes many documents in a row shows again what somebody took back. The audit log knows it too, but is
-- deleted after its time; what it still holds is taken over. An image that does not know the table notes none.
CREATE TABLE publication_withdrawn (
    document_id uuid PRIMARY KEY REFERENCES document (id) ON DELETE CASCADE,
    withdrawn_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO publication_withdrawn (document_id, withdrawn_at)
SELECT d.id, max(a.at) FROM audit_log a JOIN document d ON a.subject = 'document:' || d.id
WHERE a.action = 'document.withdraw' GROUP BY d.id;
