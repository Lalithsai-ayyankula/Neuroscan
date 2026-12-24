# Platform architecture assessment

The existing React/Vite client uses relative FastAPI routes. SQLite stores unscoped single-image history, summaries, reviews and two separate judge rubrics. Public static mounts, in-process inference and shared Grad-CAM hooks are unsuitable for a tenant-aware queue. The existing 94,360,947-byte ResNet50 checkpoint and its four-class order, RGB thumbnail, normalization and Grad-CAM must stay intact. The prepared split has no reliable patient identifiers. Matching cannot use these folders as a patient index.

The platform is an opt-in deployment of the same frontend and Python package. Its separate ASGI entrypoint excludes legacy public routes. PostgreSQL stores UUIDs, organization-scoped data and durable work. Redis carries task IDs. CPU work runs in bounded worker processes. The original application stays available separately for historical SQLite records and the existing evaluation suite. No automatic ownership assignment of historical scans.

Phase order: deployment and storage, ingestion and inference, matching and review, interface, tests and benchmarks. Baseline: 48 passed, one opt-in live test skipped. No project Git metadata available.

## Start the platform

Run Docker Desktop with Linux containers. Run commands from the project root in PowerShell. The existing deployment already has its own ignored .env.platform file and persistent named volumes. Never replace this file or use a different encryption key against existing data.

```powershell
if (!(Test-Path -LiteralPath .env.platform)) { python scripts/platform_setup.py }
docker compose --env-file .env.platform -f docker-compose.platform.yml up -d --build --wait
```

Open [the platform](http://127.0.0.1:8090). Sign in with admin and the ADMIN_PASSWORD value in the local .env.platform file. Read it privately. Do not paste the key or the file into chat, screenshots, source control or logs. The initial password is applied only on first initialization. The dashboard's Workspace access form provisions separate viewers, reviewers and administrators for this organization. Use unique, high-entropy credentials. Sign out after use.

```powershell
docker compose --env-file .env.platform -f docker-compose.platform.yml ps
docker compose --env-file .env.platform -f docker-compose.platform.yml stop
```

The single-image Vite workflow and the platform have different stores. Historical SQLite data has no ownership mapping and is intentionally kept out of the platform. Model Performance reads the original held-out report. It never treats uploaded cases as validated test labels.

## Demonstration workflow

Use synthetic or de-identified records only. A clinical dataset is not necessary.

1. In Bulk Reports, upload a CSV with explicit headers. Each data row represents one report. For DOCX and PDF use one report per file with a field per line, such as `Study ID: DEMO-S1`. The first active XLSX worksheet is read. Textless PDF pages use local Tesseract OCR. Check the extracted source and missing values. A source-support fraction measures how many populated values occur in the extracted text. OCR word confidence is reported separately. Neither is calibrated extraction accuracy.
2. In Single MRI or Bulk MRI, upload a 2D test JPEG and a manifest with the exact filename. ZIP entries use relative paths. Exact identifiers are case sensitive. Never use a name or an assumed patient ID to link unrelated studies. When using a toy mismatch, keep the example in a dedicated demonstration organization.
3. Watch Processing Center for individual states and attempts. An item may finish, fail, be cancelled or be marked duplicate. Open Patient Explorer to search IDs, filter a study and inspect the source, inferred probabilities, image, overlay and provenance. DICOM metadata includes study, series and instance identifiers when present. Each supported slice is processed independently.
4. NeuroSync lists differences with both source links, compared values and review status. Human Review includes ambiguous links, incomplete reports and MRI outputs. Reviewers can link an unassigned record to an existing study by its internal UUID and record a decision. No automatic reassignment of linked cases. Do not treat the model as a higher authority than the report.
5. Administrators can download original sources and request a background JSON export of the organization records and reviews. Open the export batch and expand its item to download the result. Treat exports as sensitive even on a local machine.

Example synthetic report table

```csv
patient_id,study_id,accession,study_uid,study_date,modality,classification
DEMO-P1,DEMO-S1,DEMO-A1,,2026-01-01,MR,No Tumor
```

Example synthetic manifest. Replace the filename with the selected de-identified test file. The different dates deliberately exercise the comparison rule.

```csv
file,patient_id,study_id,accession,study_uid,study_date,modality
example.jpg,DEMO-P1,DEMO-S1,DEMO-A1,,2026-01-02,MR
```

## Processing and API

All endpoints are under /api/platform. POST /login returns an eight-hour bearer session. POST /logout revokes it. GET /overview provides organization metrics and the latest 100 jobs. POST /batches/mri and /batches/reports accept multipart files and an optional manifest. Pass a unique UUID Idempotency-Key per submission and reuse it only for retries of that same upload. POST /batches/export is administrator-only. GET /jobs/{id} returns a page of items and attempts. POST /jobs/{id}/cancel or /retry controls a job. GET /records supports query, study and offset. GET /items/{id}/{part} serves authorized source, preview, overlay, text or export. GET /reviews?cross=true filters discrepancy reviews. POST /reviews/{id} accepts status, comment and an optional study UUID.

### Low-confidence review flag

New MRI inference results persist `review_flag`, `review_flag_reason`, `review_flag_threshold`, `review_flag_probability` and `review_flag_rule_version` inside the existing analysis result JSONB. The rule is `max(class_probabilities) < threshold`, evaluated on the unrounded four-class softmax output; equality is unflagged. The centrally shared configuration is `PLATFORM_REVIEW_FLAG_THRESHOLD`, defaulting to `0.60` in the platform Compose services. Values must be finite and between 0 and 1. The default is provisional for research/demo use: the saved evaluation reports classification metrics but do not validate probability calibration or this operational threshold.

`GET /overview` returns organization-scoped `review_flagging` aggregates: `flagged`, `unflagged`, `total_valid`, `unavailable`, `total_images`, the current threshold, rule version and the required explanatory text. Counts are over persisted MRI analysis records, not the paginated records endpoint. `GET /records` includes the same five review-flag fields in each MRI result. Existing results without stored flag metadata are returned as `unavailable`; their probabilities are not backfilled. The threshold shown by the dashboard applies to new analyses; each persisted result also exposes the threshold used when it was created. A flag does not create, resolve or otherwise decide a human-review task.

The submission request stores originals, validates sizes, parses manifest indexes and creates job rows. Celery expands archives and tables, performs inference, extracts text, performs optional language tasks and creates export artifacts. The dispatcher polls PostgreSQL for work every 300 ms and renews unpublished tasks after 90 seconds. Redis messages carry IDs and stage only. The worker claims a stage atomically, uses a fresh ownership UUID to fence stale workers and commits outputs together with stage transitions. Three attempts are allowed for transient failures. A running lease expires after ten minutes. Cancellation is cooperative and rolls back unfinished stage writes. Completed stages remain available. Retries resume at the failed stage. Processing Center polls about every 1.5 seconds. No WebSocket service is required.

Worker counts are set in .env.platform with OCR_WORKERS, MRI_WORKERS, LLM_WORKERS and REPORT_WORKERS. Defaults are 2, 1, 1 and 2. Limit MRI concurrency to fit available memory. Different processes do not share Grad-CAM hooks. File size limits are 10 MiB per ordinary file, 100 MiB per ZIP and 200 MiB per request. Up to 999 individual multipart files are accepted. Use a spreadsheet or ZIP for larger record counts. ZIP expansion is limited to 5,000 entries and 200 MiB, tables to 10,000 data rows, and PDF to 40 pages.

## Optional local language processing

The demo defaults to PLATFORM_LOCAL_LLM=0. This preserves deterministic MRI summaries and skips LLM jobs requiring model access. To opt in for de-identified data, start Ollama with a locally installed model, set PLATFORM_LOCAL_LLM=1 and PLATFORM_MODEL=qwen2.5:1.5b in .env.platform and rerun the Compose up command. The host service must be reachable through host.docker.internal on port 11434. Use a trusted local model only. No external provider keys are passed into these services.

Report text is untrusted. A missing category may produce a proposed extraction, accepted for display only with a verbatim quote containing the proposed value. It cannot create an identity or replace a source value. Optional explanations use supplied mismatches and require a matching evidence substring. Patient ID discrepancies are excluded. Explanations are limited to four conflicts per item. Generated wording is provisional. The same model may generate and judge a summary, so this is not independent clinical validation.

## Boundaries and operations

- The demo binds nginx to loopback only. Redis and PostgreSQL have no published ports. Backend and worker processes use a non-root UID and dropped capabilities. The app checks organization and role at the API boundary. It does not implement database row-level security. Database credentials are shared by trusted services. Review this before multi-tenant deployment.
- The source blobs, extracted report text, images, row payloads and JSON exports use authenticated Fernet encryption. Structured identifiers, filenames, extracted fields, model results, review comments and logs are not individually encrypted. Use encrypted volumes, managed key rotation, TLS, limited database roles and audited backups before considering any deployment with sensitive data. Local HTTP, browser session storage and local environment secrets are for demonstration only.
- RETENTION_DAYS defaults to 30. The dispatcher checks hourly for expired inactive batches, their dependent records and unreferenced files. Orphan study and patient indexes are removed. Audit events, identities, backups and any downloaded copies are outside this purge. A positive retention interval is required. Review and test the policy before importing data.
- MR DICOM support is limited to uncompressed, single-frame MONOCHROME1/2 slices with study and series UIDs. Modality/VOI correction, normalization and inversion precede the unchanged RGB pipeline. Files explicitly marked with burned-in annotations are rejected. This does not detect all identifying information. No volumetric analysis, series reconstruction, compressed transfer syntaxes, validated OOD detection or clinical urgency scoring is provided.
- OCR and explicit label matching cannot reliably resolve arbitrary narrative reports or negation. The parser does not infer unstated clinical details. Image brightness, contrast, entropy and probability margin are descriptive. No clinical accuracy, patient-level separation or diagnostic validity follows from these indicators.

## Verification and benchmark record

The web and API smoke test used isolated organizations with synthetic reports and an image from the held-out research dataset. No automated review was entered in the administrator's Research organization. The final browser run imported a CSV, uploaded a test MRI with a manifest, retrieved the original preview and Grad-CAM, opened a study date discrepancy, saved a synthetic decision, downloaded the JSON export and checked all 11 navigation destinations at a 390-pixel viewport. Sign-in and logout were separately checked against Research.

| Synthetic rows | Elapsed seconds | Completed per second | p95 seconds | Peak worker KiB | Failed | Exact field matches |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 5.509 | 18.15 | 4.987 | 65,364 | 0 | 500/500 |
| 500 | 21.240 | 23.54 | 20.649 | 65,492 | 0 | 2,500/2,500 |
| 1,000 | 41.678 | 23.99 | 40.491 | 65,876 | 0 | 5,000/5,000 |

These are actual final measurements using one synthetic, fully labeled CSV per size, Ollama disabled, local CPU workers and a single client. Earlier runs took 3.601, 15.312 and 36.051 seconds. The benchmark starts before the HTTP upload and ends after polling observes no queued or running items. p95 measures job creation to individual completion including queue delay. Peak memory is the largest successful worker process lifetime high-water RSS observed during the batch, not total stack memory. Exact-match checks compare five copied fields per row by source locator. These numbers do not predict OCR, narrative extraction, MRI throughput, clinical accuracy, concurrent load or service availability. No thousand-image performance claim is made.

### Reproduce from PowerShell

```powershell
python -m pytest tests -q
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run lint
docker compose --env-file .env.platform -f docker-compose.platform.yml exec -T -e RUN_PLATFORM_TESTS=1 backend python -m pytest tests/test_platform.py -q -p no:cacheprovider
docker compose --env-file .env.platform -f docker-compose.platform.yml exec -T backend python -m scripts.platform_benchmark
docker compose --env-file .env.platform -f docker-compose.platform.yml exec -T backend python -c "from scripts.platform_benchmark import client; print(client()[0].headers['Authorization'].split()[1])" | python scripts/platform_browser.py
```

The last command pipes a temporary synthetic account session directly into the browser test. Keep the pipeline intact. It requires local Playwright with Chromium and the prepared test directory. Tests and benchmarks provision separate synthetic organizations and do not remove their identities automatically. Use dedicated test volumes if this is undesirable.

### Implementation record

| Phase | Files | Outcome |
|---|---|---|
| Foundation | Dockerfile.platform, docker-compose.platform.yml, requirements-platform.txt, scripts/platform_setup.py, backend/platform/store.py and migrations 001 through 005 | Isolated database, broker, versioned schema and encrypted file storage. Migration replay and encryption round trip checked. |
| Processing | backend/platform/ingest.py, imaging.py, jobs.py, dispatch.py, local.py | Bounded workers, document and image parsing, retry leases and original model reuse. OCR, ZIP, column extraction and synthetic DICOM tests passed. |
| Matching and API | backend/platform/api.py, sync.py and queries.py | Exact matching, discrepancies, manual association, role checks, session management and export. Verified cross-organization access denial and distinct reviews for multiple missing fields. |
| Interface | frontend/Dockerfile, nginx.conf, src/main.tsx, Clinical.tsx, Platform.tsx and platform.css | Optional build flag and protected image retrieval. Production build, lint and browser test passed. |
| Verification | tests/test_platform.py, scripts/platform_browser.py and scripts/platform_benchmark.py | 11 container integration tests passed. Host regression suite passed 48 tests with two skips (platform group and optional live judge). One existing TestClient deprecation warning. |
| Documentation | README.md, PLATFORM.md, IMPLEMENTATION_STATUS.md | Architecture, operation, limits and verification. |

The optional Ollama connector returned a source quote on a synthetic category and an explanation of a synthetic date mismatch. The full batch benchmark and browser test used local LLM processing disabled. Recovery tests exercised expired leases and cancellation, not destructive machine failure. Checkpoint SHA-256 before and after the changes was 3AC270D8EA055C9C4F69696DEF8BCDFDC78ADF65C5600CF8C762B51C5FDB2D24.
