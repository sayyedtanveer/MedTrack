  -- Client history archive only; preserves existing business records.
  -- Run once if client_history_files does not already exist.
  -- For Alembic-managed databases use alembic upgrade head instead.
  BEGIN;
  CREATE TABLE client_history_files (
      id UUID NOT NULL, 
      tenant_id UUID NOT NULL, 
      client_id UUID NOT NULL, 
      sales_order_id UUID, 
      source_file_id UUID, 
      title VARCHAR(255) NOT NULL, 
      product_name VARCHAR(255) NOT NULL, 
      order_reference VARCHAR(100) NOT NULL, 
      historical_year INTEGER, 
      revision VARCHAR(20) NOT NULL, 
      reusable BOOLEAN NOT NULL, 
      file_name VARCHAR(255) NOT NULL, 
      content_type VARCHAR(100) NOT NULL, 
      file_size_bytes INTEGER NOT NULL, 
      storage_path VARCHAR(500) NOT NULL, 
      dedup_key VARCHAR(64) NOT NULL, 
      created_by UUID NOT NULL, 
      updated_by UUID NOT NULL, 
      created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
      updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
      is_deleted BOOLEAN NOT NULL, 
      deleted_at TIMESTAMP WITH TIME ZONE, 
      PRIMARY KEY (id), 
      CONSTRAINT ck_client_history_file_size CHECK (file_size_bytes > 0), 
      CONSTRAINT ck_client_history_year CHECK (historical_year IS NULL OR historical_year BETWEEN 1900 AND 9999), 
      FOREIGN KEY(client_id) REFERENCES sales_clients (id) ON DELETE RESTRICT, 
      FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT, 
      FOREIGN KEY(sales_order_id) REFERENCES sales_orders (id) ON DELETE RESTRICT, 
      FOREIGN KEY(source_file_id) REFERENCES client_history_files (id) ON DELETE RESTRICT, 
      FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE RESTRICT, 
      FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE RESTRICT, 
      CONSTRAINT uq_client_history_file_content UNIQUE (tenant_id, client_id, dedup_key)
  );

  CREATE INDEX ix_client_history_files_client ON client_history_files (tenant_id, client_id, is_deleted);

  CREATE INDEX ix_client_history_files_created ON client_history_files (created_at);

  CREATE INDEX ix_client_history_files_created_by ON client_history_files (created_by);

  CREATE INDEX ix_client_history_files_order ON client_history_files (sales_order_id);

  CREATE INDEX ix_client_history_files_source ON client_history_files (source_file_id);

  CREATE INDEX ix_client_history_files_updated_by ON client_history_files (updated_by);


  COMMIT;
