-- Die Master and work-order die snapshots only. Run once.
-- Existing client, inventory and work-order records are preserved.
-- Alternatively use Alembic revision 536751cb60d3 on a correctly tracked database.
BEGIN;
CREATE TABLE manufacturing_dies (
    code VARCHAR(50) NOT NULL, 
    description VARCHAR(1000) NOT NULL, 
    id1 NUMERIC(18, 3), 
    id2 NUMERIC(18, 3), 
    length NUMERIC(18, 3), 
    raw_model VARCHAR(255) NOT NULL, 
    price NUMERIC(18, 2) NOT NULL, 
    glass_size VARCHAR(100) NOT NULL, 
    is_active BOOLEAN NOT NULL, 
    image_path VARCHAR(500), 
    image_name VARCHAR(255), 
    image_type VARCHAR(100), 
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    created_by UUID NOT NULL, 
    updated_by UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    is_deleted BOOLEAN NOT NULL, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_die_nonnegative CHECK (price >= 0 AND (id1 IS NULL OR id1 >= 0) AND (id2 IS NULL OR id2 >= 0) AND (length IS NULL OR length >= 0)), 
    FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT, 
    FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE RESTRICT, 
    FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE RESTRICT, 
    CONSTRAINT uq_die_tenant_code UNIQUE (tenant_id, code)
);

CREATE INDEX ix_die_active ON manufacturing_dies (is_active) WHERE is_deleted = false;

CREATE INDEX ix_die_tenant_deleted ON manufacturing_dies (tenant_id, is_deleted);

CREATE INDEX ix_manufacturing_dies_created_at ON manufacturing_dies (created_at);

CREATE INDEX ix_manufacturing_dies_created_by ON manufacturing_dies (created_by);

CREATE INDEX ix_manufacturing_dies_tenant_id ON manufacturing_dies (tenant_id);

CREATE INDEX ix_manufacturing_dies_updated_by ON manufacturing_dies (updated_by);

CREATE TABLE work_order_dies (
    work_order_id UUID NOT NULL, 
    die_id UUID NOT NULL, 
    specification JSON NOT NULL, 
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    created_by UUID NOT NULL, 
    updated_by UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    is_deleted BOOLEAN NOT NULL, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    PRIMARY KEY (id), 
    FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT, 
    FOREIGN KEY(die_id) REFERENCES manufacturing_dies (id) ON DELETE RESTRICT, 
    FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE RESTRICT, 
    FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE RESTRICT, 
    FOREIGN KEY(work_order_id) REFERENCES work_orders (id) ON DELETE RESTRICT, 
    CONSTRAINT uq_work_order_die UNIQUE (tenant_id, work_order_id, die_id)
);

CREATE INDEX ix_work_order_die_tenant_deleted ON work_order_dies (tenant_id, is_deleted);

CREATE INDEX ix_work_order_dies_created_at ON work_order_dies (created_at);

CREATE INDEX ix_work_order_dies_created_by ON work_order_dies (created_by);

CREATE INDEX ix_work_order_dies_die_id ON work_order_dies (die_id);

CREATE INDEX ix_work_order_dies_tenant_id ON work_order_dies (tenant_id);

CREATE INDEX ix_work_order_dies_updated_by ON work_order_dies (updated_by);

CREATE INDEX ix_work_order_dies_work_order_id ON work_order_dies (work_order_id);


COMMIT;
