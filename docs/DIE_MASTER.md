# Die Master and creation-time work-order resources

**Manufacturing → Die Master** stores reusable dies independently of clients and materials. The form follows the supplied legacy Die Chart screenshots: Code, Description, ID1, ID2, Length, Raw Model, Price and Glass Size. An optional photo/chart accepts JPEG, PNG, WebP or PDF up to the configured upload limit (10 MB by default). Files use existing private Cloudinary storage. Codes are uppercased and unique per tenant. ID1, ID2 and Length retain their original labels and measurement convention; their physical meanings and units have not been inferred from the screenshots. Numeric dimensions support up to three decimal places. Price is reference information and does not create accounting entries.

Search by code, description, ID1, ID2, length, raw model or glass size. Administrators can add a die from this master or inline while creating a work order; users with manufacturing read permission can view/search it. No legacy die records were imported automatically, including the sample D-491: the screenshots show reference data, not authorization to create operational records.

## Work-order flow

1. Open **Work Orders → New** and enter the normal product, BOM and schedule.
2. Under **Designs, Documents & Dies**, administrators can search Design Library and select approved document revisions. Confirm permission to use those designs for the order/client. Selected revisions appear in the order's existing Documents tab after saving. Print display defaults on; ZIP-package inclusion defaults off, and existing document controls can change these flags later.
3. Search/select one or more dies. **Add Die** saves a reusable master record and selects it in the form. This master record is saved independently; cancelling work-order creation does not delete it.
4. Create the work order. Both document links and die snapshots are validated and attached during the work-order creation transaction. Invalid or foreign-tenant selections prevent the order from being committed. Requests are limited to 50 documents and 50 dies, and duplicate IDs are deduplicated.
5. Open the saved order's **Documents** tab. **Linked Dies** displays the captured die specifications. The same die may be reused across work orders; assigning it does not consume inventory or reserve physical tool availability.

The die specifications are captured in `work_order_dies.specification` so later master changes cannot rewrite the order's recorded dimensions. Die photo/chart access is authenticated and tenant-scoped. Client History continues to show actual work-order document attachments; it is not a global die catalog.

## Database installation

This change adds only `manufacturing_dies` and `work_order_dies`, with tenant/user/work-order foreign keys, indexes, audit columns and soft-delete fields. Existing manufacturing tables are not altered.

For manually maintained databases, review and run **`scripts/database/20261128_die_master.sql` once**, after the earlier Client History setup if using that page. For correctly tracked Alembic databases, use `alembic upgrade head` instead: revision `536751cb60d3` follows `b48e3ec0b670`. Do not run both installation methods or stamp unrelated migrations. The agent has not applied the migration to the user's local or production database. Restart the backend and refresh the frontend after installation if needed.

## Verification and limits

Tests cover field validation, duplicate codes, search, tenant isolation, mocked photo/chart upload, permission confirmation, complete selection validation, deduplication, saved snapshots and rollback of work-order links. Frontend tests cover selecting both resources before creation and preserving selection across search changes. The frontend production build passes. Migration upgrade/downgrade was tested on an isolated database and PostgreSQL SQL was generated from the migration. The create form and Add Die dialog were inspected in the running local UI. Live die persistence awaits database installation; real Cloudinary file transfer has not been tested.
