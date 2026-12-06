-- Preserve a missing suggested price as NULL for manual price audit records.
BEGIN;
ALTER TABLE price_override_records ALTER COLUMN suggested_price DROP NOT NULL;
COMMIT;
