-- Offline PostgreSQL SQL for Alembic revision 20261228_1900.
-- Requires a database at revision 20261207_1300.
-- Use this script or the Alembic revision for the approved deployment.

BEGIN;

LOCK TABLE alembic_version IN SHARE ROW EXCLUSIVE MODE;

DO $$
BEGIN
    IF (SELECT count(*) FROM alembic_version) <> 1
       OR NOT EXISTS (SELECT 1 FROM alembic_version WHERE version_num = '20261207_1300') THEN
        RAISE EXCEPTION 'Assistant schema requires Alembic revision 20261207_1300';
    END IF;
END;
$$;

-- Running upgrade 20261207_1300 -> 20261228_1900

CREATE TABLE assistant_records (
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    tenant_id UUID NOT NULL,
    kind VARCHAR(24) NOT NULL,
    scope VARCHAR(36) NOT NULL,
    key VARCHAR(320) NOT NULL,
    payload JSON NOT NULL,
    is_deleted BOOLEAN DEFAULT false NOT NULL,
    deleted_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_by UUID NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_by UUID NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT,
    FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE RESTRICT,
    FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT uq_assistant_record UNIQUE (tenant_id, kind, scope, key)
);

CREATE INDEX ix_assistant_records_created_at ON assistant_records (created_at);

CREATE INDEX ix_assistant_records_created_by ON assistant_records (created_by);

CREATE INDEX ix_assistant_records_kind ON assistant_records (kind);

CREATE INDEX ix_assistant_records_tenant_active ON assistant_records (tenant_id, is_deleted);

CREATE INDEX ix_assistant_records_updated_by ON assistant_records (updated_by);

UPDATE alembic_version SET version_num='20261228_1900' WHERE alembic_version.version_num = '20261207_1300';

COMMIT;
