<div align="center">

# NeuroScan AI

**Brain MRI classification, report comparison and human review in one workspace**

[Quick start](#quick-start) · [Guided demo](#guided-demo) · [Model performance](#model-performance) · [Architecture](#architecture) · [Developer guide](#developer-guide)

</div>

**When an MRI prediction and a written report disagree, what evidence should a reviewer check?** NeuroScan AI brings the original image, model probabilities, Grad-CAM overlay and extracted report fields together. Reviewers can trace a discrepancy back to its sources and record a decision.

> [!IMPORTANT]
> **Research prototype.** Use synthetic or de-identified examples only. The classifier processes individual 2D images. It cannot diagnose a patient, segment a lesion or replace radiologist interpretation.

## What you can do

| Workspace | Review task |
| --- | --- |
| **Worklist** | Track completed analyses, prediction distribution and review progress. |
| **Single MRI & Bulk MRI** | Inspect four class probabilities and compare the original image with Grad-CAM. |
| **Bulk reports** | Extract structured fields from CSV, XLSX, DOCX and PDF files. Inspect OCR output for scanned pages. |
| **NeuroSync** | Compare linked records, inspect conflicting values and open both sources. |
| **Human review** | Resolve ambiguous matches, defer cases and document decisions. |
| **Clinical Intelligence** | Ask questions about available evidence with an optional local language model. |
| **Processing & Model performance** | Inspect job attempts, retry failures and compare classifier results on held-out images. |

## Quick start

Use **Docker Desktop with Linux containers**, **Docker Compose**, **Python 3.11** and **Git**. The commands below use PowerShell and assume a new installation.

### 1. Clone the repository

```powershell
git clone https://github.com/Lalithsai-ayyankula/Neuroscan.git
cd Neuroscan
```

### 2. Prepare the model files

The platform mounts two local files read-only. **Neither file is included in Git.** Place a trusted, compatible checkpoint and its matching evaluation report at these paths, or [train and evaluate from source](#train-and-evaluate-from-source).

| Local path | Used by |
| --- | --- |
| `artifacts/model.pt` | ResNet50 inference and Grad-CAM |
| `reports/classification_metrics.json` | Held-out performance dashboard |

<details>
<summary><strong>Optional — enable local language features before first launch</strong></summary>

Install [Ollama](https://ollama.com/download), open it on the Docker Desktop host and run these commands in the same PowerShell session as the launch command.

```powershell
ollama pull qwen2.5:1.5b
$env:PLATFORM_LOCAL_LLM = "1"
$env:PLATFORM_MODEL = "qwen2.5:1.5b"
```

The workers use `http://host.docker.internal:11434/api/chat`. Core MRI classification and manual review work with local language features disabled.

</details>

### 3. Launch the workspace

```powershell
foreach ($file in "artifacts/model.pt", "reports/classification_metrics.json") {
    if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing file: $file" }
}
if (!(Test-Path -LiteralPath .env.platform)) { python scripts/platform_setup.py }
docker compose --env-file .env.platform -f docker-compose.platform.yml up -d --build --wait
docker compose --env-file .env.platform -f docker-compose.platform.yml ps
```

Open **[NeuroScan AI on localhost:8090](http://localhost:8090/worklist)**. On first initialization, sign in as `admin` with the `ADMIN_PASSWORD` stored in your local `.env.platform`.

> [!WARNING]
> Keep `.env.platform` private and backed up. Replacing its storage key can make existing encrypted files unreadable. Never commit credentials, medical records or reviewer exports.

## Guided demo

Use the [synthetic report and manifest examples](PLATFORM.md#demonstration-workflow) and a de-identified test image. Save the two example tables as separate CSV files.

1. **Import the report.** In **Bulk reports**, upload the report CSV. Inspect the extracted study ID and date.
2. **Link the image.** Set the manifest filename to match the image exactly. In **Bulk MRI**, upload the image and manifest together. Keep the shared study ID and the deliberately different dates.
3. **Inspect the evidence.** Wait for processing to finish, then open **Studies**. Compare the original image, probability distribution and Grad-CAM overlay. The overlay highlights influential regions without establishing tumour boundaries.
4. **Investigate the mismatch.** Open **NeuroSync** and compare the two study dates against their sources. If the list is empty, check that both jobs completed and that the study IDs match exactly. Matching records with no detected differences may produce no entry.
5. **Record a decision.** In **Human review**, add a comment and resolve or defer the item. Return to **Worklist** to check review progress.

## Model performance

The original ResNet50 checkpoint was evaluated on **829 held-out images**. Both accuracy figures below use the same predictions and ground-truth labels.

| Evaluation | Correct | Accuracy | What counts as correct |
| --- | ---: | ---: | --- |
| **Four-class** | 739 / 829 | **89.14%** | Exact match for glioma, meningioma, no tumor or pituitary |
| **Binary** | 809 / 829 | **97.59%** | Match after grouping all three tumour categories together |

Of the 90 four-class errors, 70 confused one tumour category with another. Grouping the categories removes those 70 errors without changing the model or applying another threshold.

<details>
<summary><strong>Confusion matrix and experimental comparison</strong></summary>

Rows show the dataset label. Columns show the predicted class.

| Actual / Predicted | Glioma | Meningioma | No tumor | Pituitary |
| --- | ---: | ---: | ---: | ---: |
| Glioma | **173** | 22 | 2 | 1 |
| Meningioma | 13 | **169** | 13 | 5 |
| No tumor | 1 | 1 | **211** | 1 |
| Pituitary | 5 | 24 | 2 | **186** |

With tumour as the positive group, the binary counts are 598 true positives, 211 true negatives, 3 false positives and 17 false negatives. Sensitivity is **97.24%** and specificity is **98.60%**.

The [saved model comparison](frontend/src/headComparison.json) also records an experimental classifier head with 754 correct predictions (90.95%). It improved overall accuracy but correctly classified fewer no-tumor images (204 versus 211). The original checkpoint remains the baseline.

</details>

**Dataset limitations.** The [source dataset](https://github.com/Sanvitha174/Mars-Shot-X-Dataset-) contained 5,712 training JPEGs. Preparation removes exact byte duplicates and uses a 70/15/15 image split with seed 42. Patient identifiers were unavailable, so patient-level independence cannot be established. Near-duplicates may remain. These results do not establish clinical performance.

## Architecture

```mermaid
flowchart LR
    UI["React workspace"] --> Gateway["Nginx · port 8090"]
    Gateway --> API["FastAPI"]
    API --> DB[("PostgreSQL")]
    DB --> Dispatch["Dispatcher"]
    Dispatch --> Redis[("Redis")]
    Redis --> Workers["Celery workers"]
    Workers --> MRI["ResNet50 + Grad-CAM"]
    Workers --> Reports["Report extraction + OCR"]
    Workers -. optional .-> Ollama["Local Ollama"]
    Workers --> DB
```

PostgreSQL stores organization-scoped records and job state. Redis carries task IDs. Workers process MRI images, extract report fields and compare records in the background. See the [platform guide](PLATFORM.md) for access roles, storage, job controls and API routes.

## Developer guide

### Train and evaluate from source

Use a **fresh checkout** for training. Preparation replaces generated splits, training writes `artifacts/model.pt` and evaluation replaces the local metrics and prediction files. Preserve any existing checkpoint before running these commands.

```powershell
git clone https://github.com/Sanvitha174/Mars-Shot-X-Dataset-.git data/raw
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/prepare_data.py
.\.venv\Scripts\python.exe scripts/train.py
.\.venv\Scripts\python.exe scripts/evaluate.py
```

The preparation script expects `data/raw/Training/` with `glioma`, `meningioma`, `notumor` and `pituitary` subfolders. Training uses ImageNet transfer learning, 224 × 224 RGB inputs, cross-entropy loss and AdamW. Validation selects the checkpoint. Retraining can produce different results.

| Output | Contents |
| --- | --- |
| `data/prepared_manifest.json` | Split and duplicate audit |
| `artifacts/training_history.json` | Training and validation history |
| `reports/classification_metrics.json` | Four-class and binary metrics |
| `reports/test_predictions.csv` | Individual predictions and ground-truth labels |

Return to [launch the workspace](#3-launch-the-workspace) once the files are ready.

### Frontend checks

Use Node.js 24 and run from the repository root.

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend run build
```

### Single-image research tools

<details>
<summary><strong>Local development, summary generation and judge verification</strong></summary>

The following tools use the separate SQLite research app. Its history is independent of the authenticated platform on port 8090. Keep this unauthenticated app on loopback and use synthetic or de-identified inputs only.

After installing the Python dependencies in a virtual environment and running the frontend installation above, start the API and Vite in separate terminals at the repository root.

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

```powershell
npm.cmd --prefix frontend run dev
```

Open the local URL printed by Vite. The [API documentation](http://127.0.0.1:8000/docs) is available while the backend runs.

#### Summary quality and evaluation

From Analysis History, open a report and choose **Run quality check**. This uses two Ollama calls for a seven-criterion summary check and individual warning assessments. A failed request produces no quality score. The separate five-criterion benchmark is available in Model Evaluation.

| Endpoint | Purpose |
| --- | --- |
| `POST /api/evaluation/run-classification` | Recompute metrics using the prepared test split |
| `POST /api/evaluation/run-summary-judge` | Evaluate stored summaries with the configured provider |
| `POST /api/evaluation/human-validation` | Save independent scores and comments |
| `GET /api/evaluation/summary` | Inspect averages, failures and disagreements |
| `GET /api/evaluation/report` | Download the combined evaluation report |


#### AI-written review summaries

New uploads request the observation, recommendation and limitations from local Ollama. The application preserves the exact classifier values in the header. Ollama receives the top class and rounded class probabilities, without images or filenames. The summary model uses `OLLAMA_SUMMARY_MODEL`, then `OLLAMA_MODEL`, then `qwen2.5:1.5b`. Install and pull the model as described below. The judge provider setting is independent. Both tasks use `OLLAMA_ENDPOINT`, so keep it pointed at a trusted local server.

Saved analyses retain their original wording. Check Summary source for the generation model or a template label. Missing service, timeout, rejected output or isolated verification mode uses the template fallback. Automated checks cannot guarantee factual accuracy. Review the text against the model output. If generation and judging share a model, scores are self-evaluations.

#### Optional local Ollama judge

Activate the virtual environment with `.\.venv\Scripts\Activate.ps1` in each research shell. Install [Ollama](https://ollama.com/download) and open the application. If the service is stopped, run `ollama serve` in a separate terminal. Use the following PowerShell commands in the project root. Skip the pull if the model already appears in `ollama list`.

```powershell
ollama pull qwen2.5:1.5b
ollama list
$env:LLM_JUDGE_PROVIDER = "ollama"
$env:OLLAMA_ENDPOINT = "http://127.0.0.1:11434/api/chat"
$env:OLLAMA_MODEL = "qwen2.5:1.5b"
python scripts/verify_judge.py --summary-id (Read-Host "Stored analysis ID")
python -m uvicorn backend.app.main:app --reload
```

For new installations start the backend, analyse an image and run the verification command in a shell with the same environment. In the frontend open Model Evaluation and check the configured provider before running the batch. Each run appends records. The dashboard uses the latest result per summary. Human reviewer submissions are counted separately.

The endpoint is the full native chat URL and defaults to the loopback address above. Use a trusted local model and endpoint. Ollama receives the generated summary and model evidence without the image or external API key. NeuroScan sends the existing rubric with a [JSON schema](https://docs.ollama.com/capabilities/structured-outputs) and validates all five scores, their sum, issues and reasoning. Connection and read timeouts are 5 and 120 seconds. Missing models, failed requests and invalid responses produce a marked deterministic fallback with an error. The verification command fails unless a new valid Ollama judgment is stored.

No Ollama installation is required for normal deterministic use. Set `$env:LLM_JUDGE_PROVIDER = "deterministic"` and restart the backend to force it. Remove the provider override to restore automatic external or deterministic selection.

Two stored summaries were evaluated locally with qwen2.5:1.5b. Both validated at 25/25. This small integration check establishes neither judge reliability nor clinical accuracy.

#### Verify one external judge request

Clear any local override with `Remove-Item Env:LLM_JUDGE_PROVIDER -ErrorAction SilentlyContinue`.

External verification remains pending. Set LLM_JUDGE_ENDPOINT, LLM_JUDGE_MODEL and LLM_JUDGE_API_KEY privately in the backend and verification shells. Use a trusted HTTPS chat completions endpoint. The provider receives summary text, the analysis ID and classifier outputs. The image stays local. Keep keys out of frontend environment files and shell history. With the local backend running against the same database, select a de-identified generated summary.

```powershell
$api = "http://127.0.0.1:8000/api"
Invoke-RestMethod "$api/analyses" | Select-Object id,predicted_class
$id = Read-Host "Selected analysis ID"
python scripts/verify_judge.py --summary-id $id
Remove-Item Env:LLM_JUDGE_API_KEY
```

Only a newly persisted external_llm record passes. Missing configuration stops before submission. A request failure, timeout or invalid response saves a deterministic_fallback row with a failure marker and exits unsuccessfully. The CLI shares the application's judge code and sends one summary. The dashboard batch action processes all summaries. Avoid sending private data.

#### Independent reviewer protocol

1. Use the same selected analysis IDs for each reviewer. Record their judgment IDs and keep the judge unchanged during review.
2. In Model Evaluation, find each ID under Human reviewer evaluation. Enter a reviewer pseudonym. Keep the rubric collapsed while scoring. Compare the summary to the displayed output. Give 0 for absent or wholly inadequate, 3 for partly satisfactory and 5 for fully satisfactory, using intermediate integers for partial differences.
3. Rate accuracy, completeness, freedom from invented findings, clarity and cautious wording. Enter comments, attest only to your own independent assessment, then save once per selected judgment. Open the rubric after submission. Without attestation the submission is unverified.
4. Download the independent reviewer report or run the command below. Only attested, judgment-linked submissions qualify. Identity is self-declared. Test mode overrides attestation. Only external LLM pairs contribute to human_llm_mae. Local Ollama pairs contribute separately to human_ollama_mae. Zero eligible pairs gives null. The general report includes all origins.

```powershell
Invoke-WebRequest http://127.0.0.1:8000/api/evaluation/reviewer-report -OutFile reviewer-report.json
```

No genuine reviewer submissions were available at audit time. Human versus LLM agreement remains unevaluated.

</details>
