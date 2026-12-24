# NeuroScan AI

For the authenticated batch MRI and clinical report workspace, see [Platform deployment and verification](PLATFORM.md). The original single-image installation instructions below use separate local data.

NeuroScan AI is an educational, explainable brain MRI review prototype. It classifies 2D MRI images into four dataset categories and presents Grad-CAM output, a model-output-grounded summary, human review, and evaluation results. It is **not** a medical diagnostic system and does not replace a qualified radiologist.

## Dataset setup

The application inspected and cloned `https://github.com/Sanvitha174/Mars-Shot-X-Dataset-`. The repository contains 5,712 JPEG images in `Training/glioma`, `Training/meningioma`, `Training/notumor`, and `Training/pituitary`. No separate test directory was present and no patient-level metadata was found.

```powershell
python scripts/prepare_data.py
```

This creates an exact-byte-deduplicated fixed-seed split:

- Train: 70%
- Validation: 15%
- Held-out test: 15%
- Seed: 42

The training script reads train and validation only. No patient identifiers or image-to-patient mapping were found in the raw folders, filenames, manifest or JPEG metadata audit. Patient-level independence cannot be established. Audit details are written to `data/prepared_manifest.json`.

## Train

```powershell
python scripts/train.py
python scripts/evaluate.py
```

Training uses ResNet50 with ImageNet transfer learning, 224 x 224 RGB inputs, cross-entropy loss, AdamW, reproducible seeds, and CPU/GPU support. The best validation checkpoint is saved to `artifacts/model.pt`; history is saved to `artifacts/training_history.json`.

## Run backend

```powershell
python -m pip install -r requirements.txt
uvicorn backend.app.main:app --reload
```

API documentation is available at `http://127.0.0.1:8000/docs`.

## Run frontend

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`.

## Docker

```powershell
docker compose up --build
```

The frontend is exposed on port 8080 and the backend API on port 8000. The frontend reverse-proxies API and image requests to the backend.

## Results page quality assurance

From Analysis History open a report, then choose **Run quality check** in AI Quality Assurance. This uses two Ollama calls, a seven-criterion 1?5 summary rubric and individual assessments of the report warnings. No quality score is produced on failure. Read the [rubric, prompt references and reproduction guide](QUALITY_ASSURANCE.md). The existing five-criterion benchmark remains available on Evaluation Metrics.

## Evaluation

Run `POST /api/evaluation/run-classification` or `python scripts/evaluate.py`. Metrics are saved to `reports/classification_metrics.json`; per-image held-out predictions, false positives, and false negatives are saved to `reports/test_predictions.csv`.

Run `POST /api/evaluation/run-summary-judge` to evaluate generated summaries. With no provider selected and without `LLM_JUDGE_API_KEY` and `LLM_JUDGE_ENDPOINT`, the system uses a clearly marked deterministic local fallback. Optional OpenAI-compatible configuration:

```powershell
$env:LLM_JUDGE_API_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "Provider key" -AsSecureString)).Password
$env:LLM_JUDGE_ENDPOINT="https://api.example.com/v1/chat/completions"
$env:LLM_JUDGE_MODEL="model-name"
```

Human workflow decisions are available through `POST /api/reviews`. Summary rubric scores can be submitted through `POST /api/evaluation/human-validation` after a judge run; scores are validated to 0–5 and require an existing summary/judge result. `GET /api/evaluation/summary` reports criterion averages, judge failures, human-vs-judge mean absolute error, and disagreements (an absolute criterion difference of at least two points). `GET /api/evaluation/summaries` returns generated summaries with their latest judge results. The dashboard provides the manual score form and displays comparisons; human scores are never represented as verified until entered by a reviewer.

Download the combined JSON report from `GET /api/evaluation/report`. The classification-only report is available at `GET /api/evaluation/classification`; per-image predictions can be downloaded from `GET /api/evaluation/predictions.csv`.

The backend Docker image installs CPU-only PyTorch; use a host/PyTorch setup for GPU training. Run the backend API integration and unit tests with `python -m pytest tests -q`. Build and type-check the frontend with `cd frontend; npm run build`.

## Safety limitations

Use de-identified research examples on a trusted local machine. The prototype has no access controls. Upload validation checks image format and size only. Configuring an external judge sends the summary, analysis ID, prediction, confidence and probabilities to the configured provider. The image itself stays local.

- 2D image classification only
- No 3D MRI review or lesion segmentation
- Grad-CAM is an explanation of model influence, not tumour-boundary evidence
- Training/test leakage cannot be excluded across unlabelled near-duplicates; exact duplicates are audited and removed from prepared data
- A human radiologist must interpret the result

## Reviewing evaluation results

See [the implementation audit](IMPLEMENTATION_STATUS.md) for verification and outstanding limitations. To reuse the supplied checkpoint and data, skip preparation and training. Training writes to the checkpoint path. Install pytest and httpx separately for tests.

After analysis, open Model Evaluation and run the summary judge. The external response must contain five integer scores from 0 through 5, their exact total, an issues array of strings and a reasoning string. Invalid responses record a failure and use local scoring. Local accuracy counts matching template lines for ID, category, confidence, ordered probabilities and observation. Other local criteria use section and keyword heuristics. These scores measure template consistency and cannot establish clinical correctness.

Check stored probabilities against the summary, enter each score independently and add disagreement notes. The judge rubric starts collapsed. MAE averages absolute differences over five criteria per submission, then over submissions. Source-specific averages use the latest judgment per summary. Comparisons retain the judgment saved with each submission. Startup adds a nullable evaluation_id to human_validation. Older rows without a known judgment use the latest result for backward compatibility. Re-run the judge to update old summary scores. Older summaries may lack the status line.


## Reproducing the 23 December 2026 evaluation

Use the supplied checkpoint and prepared data. From the project root in PowerShell, after installing the backend requirements and frontend packages, run the following. Evaluation replaces the two classification reports.

```powershell
$env:OMP_NUM_THREADS="4"
python scripts/evaluate.py
python -m pip install pytest httpx playwright
python -m pytest tests -q
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run lint
```

| Target | Definition | Result |
|---|---|---|
| Four-class accuracy | Exact top class matches divided by all test images | 739/829 = 89.14% |
| Binary accuracy | Correct abnormal or No Tumor assignments divided by all test images | 809/829 = 97.59% |

Both use the same argmax and folder labels. The positive group combines glioma, meningioma and pituitary. There is no additional threshold. Of 90 four-class errors, 70 confuse two positive subtypes. The remaining 20 are 3 false positives and 17 false negatives. TP is 598 and TN is 211. Sensitivity is 97.24% and specificity is 98.60%. JSON accuracy is four-class and binary_abnormality.accuracy is binary. The CSV regression test recomputes the counts from true_class and predicted_class.

## AI-written review summaries

New uploads request the observation, recommendation and limitations from local Ollama. The application preserves the exact classifier values in the header. Ollama receives the top class and rounded class probabilities, without images or filenames. The summary model uses `OLLAMA_SUMMARY_MODEL`, then `OLLAMA_MODEL`, then `qwen2.5:1.5b`. Install and pull the model as described below. The judge provider setting is independent. Both tasks use `OLLAMA_ENDPOINT`, so keep it pointed at a trusted local server.

Saved analyses retain their original wording. Check Summary source for the generation model or a template label. Missing service, timeout, rejected output or isolated verification mode uses the template fallback. Automated checks cannot guarantee factual accuracy. Review the text against the model output. If generation and judging share a model, scores are self-evaluations.

## Optional local Ollama judge

Install [Ollama](https://ollama.com/download) and open the application. If the service is stopped, run `ollama serve` in a separate terminal. Use the following PowerShell commands in the project root. Skip the pull if the model already appears in `ollama list`.

```powershell
ollama pull qwen2.5:1.5b
ollama list
$env:LLM_JUDGE_PROVIDER = "ollama"
$env:OLLAMA_ENDPOINT = "http://127.0.0.1:11434/api/chat"
$env:OLLAMA_MODEL = "qwen2.5:1.5b"
python scripts/verify_judge.py --summary-id fcd630ea-7b69-48d4-8de0-b8a9d6eba8c0
python -m uvicorn backend.app.main:app --reload
```

Use an ID from your own analysis history if the sample is absent. For new installations start the backend, analyse an image and run the verification command in a shell with the same environment. In the frontend open Model Evaluation and check the configured provider before running the batch. Each run appends records. The dashboard uses the latest result per summary. Human reviewer submissions are counted separately.

The endpoint is the full native chat URL and defaults to the loopback address above. Use a trusted local model and endpoint. Ollama receives the generated summary and model evidence without the image or external API key. NeuroScan sends the existing rubric with a [JSON schema](https://docs.ollama.com/capabilities/structured-outputs) and validates all five scores, their sum, issues and reasoning. Connection and read timeouts are 5 and 120 seconds. Missing models, failed requests and invalid responses produce a marked deterministic fallback with an error. The verification command fails unless a new valid Ollama judgment is stored.

For Docker Desktop set `$env:OLLAMA_ENDPOINT = "http://host.docker.internal:11434/api/chat"` before starting Compose and ensure the host service is reachable from the container. The isolated browser verification stack deliberately forces deterministic scoring. No Ollama installation is required for normal deterministic use. Set `$env:LLM_JUDGE_PROVIDER = "deterministic"` and restart the backend to force it. Remove the provider override to restore automatic external or deterministic selection.

Two stored summaries were evaluated locally with qwen2.5:1.5b. Both validated at 25/25. This small integration check establishes neither judge reliability nor clinical accuracy.

## Verify one external judge request

Clear any local override with `Remove-Item Env:LLM_JUDGE_PROVIDER -ErrorAction SilentlyContinue`.

Live verification remains pending because all three environment variables were absent. Set them in the backend shell using the example above with your trusted HTTPS chat completions endpoint and actual model. Keep keys out of frontend environment files and shell history. With the local backend running against the same database, select a de-identified generated summary.

```powershell
$api = "http://127.0.0.1:8000/api"
Invoke-RestMethod "$api/analyses" | Select-Object id,predicted_class
$id = Read-Host "Selected analysis ID"
python scripts/verify_judge.py --summary-id $id
Remove-Item Env:LLM_JUDGE_API_KEY
```

Only a newly persisted external_llm record passes. Missing configuration stops before submission. A request failure, timeout or invalid response saves a deterministic_fallback row with a failure marker and exits unsuccessfully. The CLI shares the application's judge code and sends one summary. The dashboard batch action processes all summaries. Avoid sending private data.

## Independent reviewer protocol

1. Use the same selected analysis IDs for each reviewer. Two existing generated examples are fcd630ea-7b69-48d4-8de0-b8a9d6eba8c0 and f625ffef-2e47-427c-b54a-5f84409aae53. Record their judgment IDs and keep the judge unchanged during review.
2. In Model Evaluation, find each ID under Human reviewer evaluation. Enter a reviewer pseudonym. Keep the rubric collapsed while scoring. Compare the summary to the displayed output. Give 0 for absent or wholly inadequate, 3 for partly satisfactory and 5 for fully satisfactory, using intermediate integers for partial differences.
3. Rate accuracy, completeness, freedom from invented findings, clarity and cautious wording. Enter comments, attest only to your own independent assessment, then save once per selected judgment. Open the rubric after submission. Without attestation the submission is unverified.
4. Download the independent reviewer report or run the command below. Only attested, judgment-linked submissions qualify. Identity is self-declared. Test mode overrides attestation. Only external LLM pairs contribute to human_llm_mae. Local Ollama pairs contribute separately to human_ollama_mae. Zero eligible pairs gives null. The general report includes all origins.

```powershell
Invoke-WebRequest http://127.0.0.1:8000/api/evaluation/reviewer-report -OutFile reviewer-report.json
```

No genuine reviewer submissions were available at audit time. Human versus LLM agreement remains unevaluated.

## Docker browser verification

The isolated Compose stack passed with Docker Desktop, Compose v5.3.1 and Chromium. Use free ports 8000 and 8080 and Compose with support for !override. The verification overlay disables provider calls, uses container-local SQLite and uploads, and mounts prepared data, checkpoint and reports read-only. Run classification on the host first.

```powershell
python -m playwright install chromium
docker compose -p neuroscanverify -f docker-compose.yml -f docker-compose.verify.yml up -d --build --wait
python scripts/verify_browser.py
docker compose -p neuroscanverify -f docker-compose.yml -f docker-compose.verify.yml down
```
