-- Sales Order Docs & Design and Die associations. Safe to run on manually maintained databases.
BEGIN;

CREATE TABLE IF NOT EXISTS sales_order_documents (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    sales_order_id UUID NOT NULL,
    revision_id UUID NOT NULL,
    show_on_wo BOOLEAN NOT NULL DEFAULT true,
    is_print_package_included BOOLEAN NOT NULL DEFAULT false,
    created_by UUID NOT NULL,
    updated_by UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    is_deleted BOOLEAN NOT NULL DEFAULT false,
    deleted_at TIMESTAMP WITH TIME ZONE,
    PRIMARY KEY (id),
    FOREIGN KEY (tenant_id) REFERENCES tenants (id) ON DELETE RESTRICT,
    FOREIGN KEY (sales_order_id) REFERENCES sales_orders (id) ON DELETE CASCADE,
    FOREIGN KEY (revision_id) REFERENCES document_revisions (id) ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE RESTRICT,
    FOREIGN KEY (updated_by) REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT uq_sales_order_document UNIQUE (tenant_id, sales_order_id, revision_id)
);

CREATE INDEX IF NOT EXISTS ix_sales_order_documents_tenant_deleted ON sales_order_documents (tenant_id, is_deleted);
CREATE INDEX IF NOT EXISTS ix_sales_order_documents_order ON sales_order_documents (sales_order_id);
CREATE INDEX IF NOT EXISTS ix_sales_order_documents_revision ON sales_order_documents (revision_id);

CREATE TABLE IF NOT EXISTS sales_order_dies (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    sales_order_id UUID NOT NULL,
    die_id UUID NOT NULL,
    specification JSON NOT NULL,
    created_by UUID NOT NULL,
    updated_by UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    is_deleted BOOLEAN NOT NULL DEFAULT false,
    deleted_at TIMESTAMP WITH TIME ZONE,
    PRIMARY KEY (id),
    FOREIGN KEY (tenant_id) REFERENCES tenants (id) ON DELETE RESTRICT,
    FOREIGN KEY (sales_order_id) REFERENCES sales_orders (id) ON DELETE CASCADE,
    FOREIGN KEY (die_id) REFERENCES manufacturing_dies (id) ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE RESTRICT,
    FOREIGN KEY (updated_by) REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT uq_sales_order_die UNIQUE (tenant_id, sales_order_id, die_id)
);

CREATE INDEX IF NOT EXISTS ix_sales_order_dies_tenant_deleted ON sales_order_dies (tenant_id, is_deleted);
CREATE INDEX IF NOT EXISTS ix_sales_order_dies_order ON sales_order_dies (sales_order_id);
CREATE INDEX IF NOT EXISTS ix_sales_order_dies_die ON sales_order_dies (die_id);

COMMIT;
