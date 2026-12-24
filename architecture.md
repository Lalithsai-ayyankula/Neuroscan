# NeuroScan AI Architecture

```text
React / TypeScript / Vite
        |
        v
FastAPI REST API
        |
        +-- Image validation and preprocessing
        +-- SQLite persistence
        |
        v
ResNet50 transfer-learning classifier
        |
        +-- Four-class probabilities
        +-- Grad-CAM (layer4)
        |
        v
Ollama narrative with fixed classifier facts and labelled template fallback
        |
        v
Human review workflow

Held-out test split
        |
        v
Sklearn classification and binary abnormality metrics

Generated summaries
        |
        v
Optional external LLM judge / deterministic fallback
        |
        v
Human validation + agreement analysis
```
