CREATE TABLE IF NOT EXISTS recommendation_batches (
    id TEXT PRIMARY KEY, owner_qq_id TEXT NOT NULL,
    created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,
    payload_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_recommendation_batches_owner
ON recommendation_batches(owner_qq_id,created_at);
CREATE TABLE IF NOT EXISTS recommendation_feedback (
    owner_qq_id TEXT NOT NULL, batch_id TEXT NOT NULL
        REFERENCES recommendation_batches(id) ON DELETE CASCADE,
    problem_key TEXT NOT NULL, kind TEXT NOT NULL
        CHECK(kind IN ('too_hard','too_easy','skip','useful')),
    updated_at INTEGER NOT NULL, sequence INTEGER NOT NULL,
    PRIMARY KEY(owner_qq_id,batch_id,problem_key)
);
CREATE INDEX IF NOT EXISTS idx_recommendation_feedback_owner
ON recommendation_feedback(owner_qq_id,updated_at);
