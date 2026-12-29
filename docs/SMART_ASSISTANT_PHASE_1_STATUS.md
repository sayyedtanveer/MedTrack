# MedTrack Smart Assistant Phase 1

The Smart Assistant is available in the authenticated tenant workspace. Supplier and client portals use separate authorization boundaries. The command service runs locally with a registered action catalog, multilingual phrase normalization, and a multinomial Naive Bayes classifier.

## Status

| Requirement | Status | Implementation and evidence |
| --- | --- | --- |
| Global launcher, text input, structured responses, clarification, and navigation | COMPLETE AND VERIFIED | The tenant layout mounts the assistant across internal pages. Signed-in browser checks exercised the launcher on the dashboard, transaction detail pages, and Assistant Management. A 390 × 844 viewport check confirmed the dialog and command field fit the mobile viewport. Component tests cover clarification, form handoff, errors, and retry. |
| Browser microphone and speech recognition | COMPLETE AND VERIFIED | With speech models provisioned, the browser captures up to ten seconds of microphone input and MedTrack transcribes it on its own server. At 390 × 844, the signed-in preview opened the microphone, completed a live recording, and populated the editable command field. The authenticated API also transcribed a public speech recording and returned no command for silence. Component tests verify that transcription never automatically submits the command. |
| Browser voice playback | COMPLETE AND VERIFIED | With **Read replies aloud** enabled, the signed-in browser completed playback of the stock-search reply and displayed **Finished reading reply.** The completion came from the browser's synthesis callback. The test session could not capture speaker audio independently. Component tests also verify Hindi synthesis wiring. |
| Dynamic action registry and intent recognition | COMPLETE AND VERIFIED | Registered ERP actions provide module vocabulary. The assistant combines operations, modules, and record references at runtime. Everyday commands work without setting up command patterns, synonyms, or a tenant model. Naive Bayes ranks authorized choices when a command needs clarification. |
| English, Hindi, Hinglish, and dynamic entity extraction | COMPLETE AND VERIFIED | The interpreter handles different word orders, short typos in module names, common Hindi particles, names that contain ERP vocabulary, and spoken-style document codes such as `PO 204`. It preserves quoted record names and excludes requests that explicitly negate or ask for an unsupported mutation. |
| Global ERP search and actual business data | COMPLETE AND VERIFIED | Search covers sales orders, customers, materials, work orders, purchase orders, inspections, customer invoices, products, BOMs, deliveries, suppliers, goods receipts, RFQs, material requests, supplier invoices, design documents, and dies. Reports and MRP open their existing modules. Sales and procurement tests verify search before pagination, authorization, and exclusion of deleted and other-tenant records. The signed-in API test verifies searches for suppliers, receipts, RFQs, material requests, and supplier invoices against seeded records. Product searches fall back to finished-goods inventory for users outside Product Master roles. The actions listed in the registry define the search scope. |
| Context-aware follow-ups | COMPLETE AND VERIFIED | The panel carries the previous authorized search action and term. The command service supports pronouns, record identifiers, and follow-up search terms. |
| Adaptive learning and persistent patterns | COMPLETE AND VERIFIED | The application saves an unknown command with its authorized choices. A remembered confirmation also handles courtesy variants such as “Could you … for me?” without training a tenant model. Integration tests verify persistence across app restart and continue to enforce permissions and tenant scope. |
| Sales questions using each tenant’s catalog | COMPLETE AND VERIFIED | The assistant resolves category names, products, variants, and finished goods from the signed-in tenant’s own catalog. New catalog data is used on the next request and close spellings such as “footware” can resolve to Footwear. Booked sales use eligible sales lines before tax and order-level discounts. The browser check verifies the result and a month follow-up. The integration test uses separate industry catalogs and verifies tenant isolation and sales permissions. |
| Traditional machine learning, training, and versioning | COMPLETE AND VERIFIED | Tenant training persists classifier feature counts with a version ID. New clarification requests use the latest tenant model. |
| Assistant Management | COMPLETE AND VERIFIED | The signed-in browser opened the settings screen from the launcher, found the unfamiliar command in the review queue, and trained a Naive Bayes version that appeared as active. Component and API tests cover knowledge edits, approvals, model training, and access through the existing RBAC write permission. |
| Knowledge base and synonyms | COMPLETE AND VERIFIED | Tenant administrators can save and archive articles, synonyms, and patterns. These entries are consumed by the command service. |
| Unrecognized command management | COMPLETE AND VERIFIED | Administrators can approve a phrase as tenant knowledge or dismiss it. Personal confirmation remains scoped to the originating user. |
| Guided sales, purchase, and work orders | COMPLETE AND VERIFIED | Named commands resolve authorized customers, suppliers, and product variants, then preselect the chosen record in the standard ERP form. The signed-in browser reviewed, created, and reopened all three order types on the isolated preview database. It showed an urgent sales draft with a saved line, a purchase draft with a subtotal of 24.00, and a work order with a BOM requirement of 4 EA and 128 EA available before submission. The API test independently verifies persistence through the existing handlers. |
| Work order help, next steps, and live progress | COMPLETE AND VERIFIED | [SmartAssistant](../frontend/src/modules/assistant/components/SmartAssistant.tsx) passes the open work order to [the command API](../backend/app/interfaces/api/v1/routes/assistant.py). [Work order guidance](../frontend/src/modules/assistant/services/workOrderGuidance.ts) reads `GET /work-orders/{id}` and `GET /work-orders/{id}/progress` through existing tenant-scoped routes and uses the guidance from the work order screen. The isolated web preview verified the creation-form link and reported `WO-20261229-0001` as planned, with 0 of 2 produced and Release Work Order as the next step. API tests cover replying with an order number and manufacturing permissions. This feature uses the existing work order and job card tables. |
| ERP workflow help | COMPLETE AND VERIFIED | [Workflow help](../frontend/src/modules/assistant/services/workflowHelp.ts) explains the supported MedTrack workflows and links to their existing screens. The [command API](../backend/app/interfaces/api/v1/routes/assistant.py) limits topics to actions permitted for the signed-in role. The browser verified the BOM activation guide and its link to the BOM list. |
| Product BOM versions, materials, and standard cost | COMPLETE AND VERIFIED | [BOM details](../frontend/src/modules/assistant/services/bomDetails.ts) reads `GET /products/{product_id}/boms`, `GET /boms/{id}`, `GET /boms/{id}/tree`, and `GET /boms/{id}/cost`. It uses the existing BOM, component, and standard-cost records. The browser verified both versions for demo variant `VALVE-DEMO-024` and the follow-up “uska costing” returned active version 1 with 2 EA of Brass Rod at a standard cost of 16.00 INR per product unit. Incomplete costing shows the missing inputs. BOM reads enforce manufacturing permissions and the current tenant. |
| Security, permissions, and tenant isolation | COMPLETE AND VERIFIED | Authenticated tenant and user claims scope assistant storage. Every resolver and confirmation re-evaluates authorized actions. Integration tests verify that another tenant or user cannot confirm the request, revoked permissions block reuse, and the existing purchase order endpoint still rejects an invalid supplier. |
| PostgreSQL Assistant migration and runtime | COMPLETE AND VERIFIED | Alembic revision `20261228_1900` and the standalone SQL both ran on isolated PostgreSQL 17.5 test databases. The API verified learning after recreating the application, model versioning, tenant isolation, permission revocation, business validation, and sales, purchase, and work order persistence. |
| PostgreSQL upgrade from a blank database | BLOCKED | The historical `add_prod_indexes` migration tries to index `delivery_orders` before it exists. The Assistant-specific tests used a schema built from the existing models and stamped at the documented prerequisite revision `20261207_1300`. |
| Live database rollout | BLOCKED | Release remains pending. The live database was untouched during testing. |

## UI and service files

- The launcher and workflow handoffs live in [SmartAssistant.tsx](../frontend/src/modules/assistant/components/SmartAssistant.tsx), [DefaultLayout.tsx](../frontend/src/layouts/DefaultLayout.tsx), and [erpActions.ts](../frontend/src/modules/assistant/services/erpActions.ts).
- Browser speech lives in [useAssistantVoice.ts](../frontend/src/modules/assistant/hooks/useAssistantVoice.ts).
- Management UI and its HTTP client live in [AssistantManagementPage.tsx](../frontend/src/modules/assistant/pages/AssistantManagementPage.tsx) and [assistantApi.ts](../frontend/src/modules/assistant/services/assistantApi.ts).
- Natural command interpretation, clarification ranking, and action definitions live in [language.py](../backend/app/domain/assistant/language.py), [intent.py](../backend/app/domain/assistant/intent.py), and [registry.py](../backend/app/domain/assistant/registry.py).
- Tenant catalog grounding and booked sales totals live in [catalog_sales_report.py](../backend/app/application/finance/catalog_sales_report.py). Categories, products, orders, and currency come from the tenant’s existing ERP records.
- Command resolution, context, learning, and training live in [service.py](../backend/app/application/assistant/service.py). [assistant.py](../backend/app/interfaces/api/v1/routes/assistant.py) and [assistant_schemas.py](../backend/app/interfaces/api/v1/schemas/assistant_schemas.py) expose the API contracts.
- Persistence lives in [assistant_models.py](../backend/app/infrastructure/persistence/models/assistant_models.py) and [assistant_repository.py](../backend/app/infrastructure/persistence/repositories/assistant_repository.py).
- Guided creation reuses [SalesOrderFormPage.tsx](../frontend/src/modules/sales/pages/SalesOrderFormPage.tsx), [PurchaseOrdersPage.tsx](../frontend/src/modules/procurement/pages/PurchaseOrdersPage.tsx), and [WorkOrderCreatePage.tsx](../frontend/src/modules/work-orders/pages/WorkOrderCreatePage.tsx).

## API and database dependencies

| Endpoint | Purpose | Data dependency |
| --- | --- | --- |
| `POST /api/v1/assistant/commands` | Resolve a command and save clarification when needed | Tenant RBAC and `assistant_records` for saved knowledge, clarification, and active model |
| `GET /api/v1/assistant/voice` | List the speech languages installed on the MedTrack server | Tenant RBAC and the configured model directory |
| `POST /api/v1/assistant/voice/transcribe` | Convert a bounded 16 kHz mono PCM clip to an editable transcript | Tenant RBAC and installed Vosk models. Audio and standalone transcripts are processed in memory. |
| `POST /api/v1/assistant/clarifications/{id}` | Confirm a candidate and optionally remember the phrase | `assistant_records`, scoped to authenticated tenant and user |
| `GET /api/v1/assistant/admin` | View actions, knowledge, command review, and model versions | Tenant RBAC and `assistant_records` |
| `PUT /api/v1/assistant/admin/knowledge` | Save a tenant pattern, synonym, or knowledge article | `assistant_records` |
| `DELETE /api/v1/assistant/admin/knowledge` | Archive a tenant knowledge entry | `assistant_records` |
| `POST /api/v1/assistant/admin/unrecognized/{id}` | Approve a tenant pattern or dismiss a command | `assistant_records` |
| `POST /api/v1/assistant/admin/models` | Train and save a classifier version | Tenant patterns and synonyms in `assistant_records` |

| ERP feature | Frontend integration | Backend routes and existing database records |
| --- | --- | --- |
| Sales orders and customers | `erpActions.ts`, `SalesOrderFormPage.tsx` | `GET/POST /sales/orders`, `POST /sales/orders/{id}/lines`, `GET /sales/clients`. Sales orders, lines, and clients via the sales handlers. |
| Materials, products, and BOMs | `erpActions.ts` | `GET /inventory/materials`, `GET /products/templates`, `GET /products/variants`, `GET /products/{id}/boms`. Existing inventory, product, and BOM records. |
| Work orders | `WorkOrderCreatePage.tsx` | `GET/POST /work-orders`, `GET /work-orders/material-availability`. Work orders, BOM lines, and inventory. |
| Purchasing and suppliers | `PurchaseOrdersPage.tsx`, `SuppliersListPage.tsx` | `GET/POST /purchase-orders`, `GET /suppliers`, `GET /grn`, `GET /rfq`, `GET /material-requests`. Procurement records through the supply chain routes. |
| Quality and deliveries | `erpActions.ts`, `QualityModulePage.tsx` | `GET /quality/inspections`, `GET /deliveries`. Existing inspection and delivery records. |
| Customer and supplier invoices | `erpActions.ts`, `FinanceDashboardPage.tsx` | `GET /finance/invoices`, `GET /finance/supplier-invoices`. Invoice and supplier invoice records through the finance service. |
| Design Library and Die Master | `DesignLibraryPage.tsx`, `DieMasterPage.tsx` | `GET /design-library`, `GET /dies`. The services retain their existing role checks and tenant scopes. |

All paths in the tables are relative to `/api/v1`.

The [Alembic migration](../alembic/versions/20261228_1900_add_assistant_records.py) and [offline PostgreSQL SQL](../db_scripts/phase1_assistant_records.sql) add `assistant_records`. The table depends on the existing `tenants` and `users` tables. The PostgreSQL deployment must apply the schema before saved learning and management can run there. The local repository did not include a separate Phase 1 master specification, so this report follows the requirements in the continuation prompt.

## Verification

[Assistant integration tests](../tests/integration/test_smart_assistant.py) use a disposable SQLite database and recreate the app and database engine between requests. [Frontend tests](../tests/unit/frontend/smartAssistant.test.tsx) cover the launcher, clarification, form handoff, errors, and browser speech wiring.

- All three assistant integration tests passed. A separate seeded SQLite check verified that sales search retrieves an older matching order before pagination and excludes a newer record from another tenant.
- The frontend suite passed 161 tests in 22 files. The production build and TypeScript checks passed. The local preview build uses the local API.
- MedTrack OpenAPI contains the command, administration, and voice operations. Alembic generated PostgreSQL SQL offline for revision `20261228_1900`.
- The full backend rerun passed 405 tests, with nine skipped and one expected failure. The test process used UTC to align the existing quotation-expiry fixtures with application dates.
- [Guided order and ERP search test](../tests/e2e/test_assistant_guided_transactions.py) signs in with a fixture account, checks assistant command extraction, then uses and reads back records from the standard ERP endpoints.
- The browser resolved English and Hinglish stock queries against seeded inventory. It also saved an unfamiliar phrase and recognized it on a subsequent request. The integration test verifies recognition after recreating the app and database engine, continued permission checks, and business validation.
- In the updated preview, `Brass Rod ka stock kitna bacha hai?` returned live inventory, and `Please draft a purcase order for Aurora Metals` resolved the supplier and opened the purchase-order guide. The new API test checks that everyday requests need no tenant setup and that revoking permission still blocks a matched action.
- A separate parser run checked the expected action and record name across 100,000 generated English, Hindi, and Hinglish command and record combinations. This measures coverage for generated permutations of the supported ERP requests.
- A separate PostgreSQL 17.5 instance verified live category discovery, sales totals, the monthly follow-up, and permission checks in two tenants. The browser preview answered “what is my footware sale” from its seeded Footwear orders. The live database was untouched.
- A disposable PostgreSQL 17.5 database also passed the ERP API checks for BOM versions, component quantities, missing and complete standard costs, manufacturing permissions, and tenant isolation.
- The isolated browser preview saved `SO-20261229-001`, `PO-20261229-0001`, and `WO-20261229-0001`. Its voice playback completed at the browser API level. The current voice preview bypasses the unavailable browser speech service by sending recordings to MedTrack's authenticated transcription endpoint.
- The PostgreSQL test cluster ran on loopback in a new data directory. The migration and standalone script were tested on separate databases. The standalone script advanced the revision, created seven indexes and three foreign keys, and rejected a second run from the wrong starting revision.

## Enable local voice transcription

Use the [model installer](../scripts/setup/install_assistant_voice_models.py) to provision the verified English and Hindi Vosk models and set the server environment variable `ASSISTANT_VOICE_MODEL_DIR` to that directory. Install the Python dependencies from `requirements.txt`. The speech engine runs on CPU in the MedTrack process and uses no external service at runtime.

```powershell
python scripts/setup/install_assistant_voice_models.py ./storage/assistant-voice
$env:ASSISTANT_VOICE_MODEL_DIR = (Resolve-Path ./storage/assistant-voice).Path
```

The web page needs HTTPS or localhost to request a microphone. Choose a language, start recording, then tap the microphone again when finished. The assistant fills the command field so you can review it before sending it.

## Isolated staging verification, 29 December 2026

- The local staging branch merges the pending assistant changes with main at `3ce4f88`. No production deployment or live database access was performed.
- Backend suite passed 435 tests, with 9 skipped and 1 expected failure. Frontend suite passed 182 tests in 27 files. TypeScript and the production frontend build passed.
- A fresh, loopback-only PostgreSQL 17.5 test database was stamped at the prerequisite revision and upgraded to `20261228_1900`. The assistant table was present afterward. This does not verify upgrading from an arbitrary older installation.
- The PostgreSQL guided-transaction test passed for persisted sales, purchase and work orders, BOM versions, component costs, permission denial and tenant isolation.
- In Chrome, microphone permission, recording, server transcription and insertion into the command field worked. Ambient audio produced an unrelated transcript, so spoken-command accuracy remains unverified. Browser speech synthesis reported completion for a reply. Physical speaker output was not independently verified.
- Verification used local staging. No hosted staging deployment was made.
