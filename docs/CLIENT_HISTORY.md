# Client history and independent Design Library

## Navigation and workflow

**Manufacturing → Design Library** (`/design-library`) is the administrator's independent document archive. No client is required. **Sales → Clients → Client History** remains a read-only view of the selected client's details, orders, ordered products, actual linked files and invoices. There is no Bulk Upload or reuse action in Client History.

1. Open Design Library and choose **Bulk Upload**. Select up to 25 nonempty files, each at most 10 MB. Review each title, category, revision and reference before saving. Reference can contain product names, dimensions, old work/order numbers, years and search keywords.
2. Search the library by title, filename, category, document number, reference or linked work-order number. PDFs/images support preview; other supported files can be downloaded. PDF, images, Word, Excel, CSV and DWG/DXF/STEP files are supported.
3. Choose **Link to work order**, search/select a work-order number, confirm permission to use the design and choose PDF/package flags. The selected approved revision is linked without copying the file. Draft/obsolete revisions remain viewable but cannot be linked through the library.
4. Alternatively open **Work Order → Documents → Link from Library**, search a design and link it to that work order or one of its product lines. Existing **Upload Document** remains available for direct work-order uploads.
5. Once linked, the document appears in the work order's Documents tab and the related sales-order/client history. General library files and product/template-only references do not appear as that client's historical order attachments.

Uploads and links are administrator-only, tenant-scoped and audited. Duplicate uploads with identical content, filename and metadata are skipped. Retrying a batch skips saved/duplicate rows and retries failed ones. Only the approved revision selected is linked; changing library metadata does not alter historical revisions. Existing technical documents are searchable too; no document or client records are moved or deleted.

## Database and storage

Design Library reuses `technical_documents`, `document_revisions`, `file_attachments` and `document_associations`, including the existing work-order line and display flags. This change requires no additional migration. Storage uses the existing private Cloudinary configuration. Real Cloudinary uploads require deployment verification; automated tests use mocked storage.

The earlier Client History implementation requires `client_history_files`. If that earlier migration has already been applied, keep it: existing client archive files are preserved and remain visible for their client. For databases not yet set up, use Alembic revision `b48e3ec0b670` following `20261117_subcontract_stock_ops`, or review/run `scripts/database/20261128_client_history_archive.sql` once for a manually maintained database. Do not run both installation methods or stamp unrelated unapplied migrations. No database migration has been applied by the agent.

The library currently searches file metadata, not scanned drawing contents or image similarity. Include descriptive keywords in the reference to find twenty years of historical files reliably.

## Verification

Backend integration tests verify client/tenant isolation, administrator authorization, exact work-order attachment retrieval, duplicate uploads, storage failure cleanup, permission confirmation, duplicate-safe revision links and automatic visibility in the related client's history. Frontend tests cover CSV parsing from the earlier archive flow, client selection and permission-gated linking to a specific work-order line. The production frontend build passes. The standalone library, client-independent upload dialog and read-only client history were inspected in the local browser.
