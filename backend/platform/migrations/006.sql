-- Private per-member conversations. A deleted study must never turn into a general thread.
CREATE TABLE clinical_threads (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org uuid NOT NULL,
    owner_id uuid NOT NULL,
    study uuid REFERENCES studies(id) ON DELETE CASCADE,
    flag uuid REFERENCES cross_validations(id) ON DELETE CASCADE,
    updated timestamptz NOT NULL DEFAULT clock_timestamp(),
    created timestamptz NOT NULL DEFAULT clock_timestamp(),
    revision integer NOT NULL DEFAULT 0 CHECK (revision >= 0),
    transcript bytea NOT NULL,
    FOREIGN KEY (org, owner_id) REFERENCES memberships(org, user_id) ON DELETE CASCADE,
    CHECK (flag IS NULL OR study IS NOT NULL)
);
CREATE INDEX clinical_recent ON clinical_threads(org,owner_id,updated DESC);
CREATE INDEX clinical_by_study ON clinical_threads(study);
