# MediScan AI: A Safety-First Multimodal AI System for Liver Health Analysis

A full-stack mini-project (React + FastAPI + MongoDB Atlas) that helps users **understand** liver-related
lab reports and scans. It is an **information tool, not a diagnostic system**.

> **Core safety principle:** *the deterministic rules engine decides whether a value is LOW / WITHIN / HIGH.
> The language model (Gemini) only explains results that were already validated, and every AI model output
> shows its confidence and experimental status.*

---

## 1. Architecture

```
User ─► React web app ─► Selection interface (5 options) ─► Upload ─► FastAPI
                                                                        │
             ┌───────────── SELECTION-BASED ROUTING (type chosen BEFORE upload) ─────────────┐
             ▼                  ▼                  ▼                 ▼                 ▼
   Pipeline 1          Pipeline 2          Pipeline 3         Pipeline 4         Pipeline 5
   Blood Test          Liver Function Test Ultrasound         CT Scan            MRI Scan
   PyMuPDF / OCR       PyMuPDF / OCR       image check        image / DICOM      image / DICOM
   → parameters        → liver markers     → crop → gray      → modality check   → modality check
   → unit standard.    → unit standard.    → resize → norm    → HU → resample    → T1/T2 select
   → blood_test.json   → lft.json rules    → US model         → window → CT model → z-score → MRI model
     range validation    range validation  → class + conf.    → class + conf.    → class + conf.
                         └► Random Forest   └──────── low-confidence flag + visual highlight ────────┘
                            (experimental)
             └──────────────────────────────┬───────────────────────────────────────────────┘
                                            ▼  Results integration
          AI Explanation & Safety layer: Gemini explains validated results only → safety filter
          (or deterministic template) · confidence · uncertainty · disclaimers
                                            ▼
          Unified results dashboard: flags · confidence · evidence / visual highlights · summaries
          · history & trends · PDF report          ◄──►  MongoDB Atlas (users · results · history)
```

Requirement numbers below follow the Phase 1 presentation (FR1–FR16).

| Requirement | Where |
|---|---|
| FR1 registration & login | `backend/app/routers/auth.py`, PBKDF2 hashing + JWT (`core/security.py`) |
| FR2 select one of five analysis types | `routers/meta.py` (`options`: Pipelines 1–5); `frontend/src/pages/Analyze.jsx` (upload locked until chosen) |
| FR3 upload reports and images / DICOM | `services/file_validation.py` (PDF/JPG/PNG reports; PNG/JPG, `.dcm` series or ZIP for CT/MRI) |
| FR4 reject files that don't match the type | extension **and** magic-byte checks (`file_validation.py`); DICOM Modality tag mismatch → `modality_mismatch`, and pages or blank pictures → `not_a_scan` (`imaging/preprocess.py`); images unlike the ultrasound training scans → rejected or marked inconclusive (`imaging/pipeline.py`); LFT/Blood-test cross-check |
| FR5 extract names, values, units, ranges | `services/lab/extraction.py` (PyMuPDF words / Tesseract / EasyOCR, with bounding boxes) + `parser.py` |
| FR6 standardize units | `services/lab/units.py` + `conversions` in `app/config/*.json` (supported units only) |
| FR7 validate with separate Blood / LFT configs | `services/lab/rules.py`; `app/config/blood_test.json` and `lft.json` |
| FR8 flag missing / unreadable values | `rules.py`: MISSING / UNREADABLE / UNSUPPORTED_UNIT / NO_REFERENCE — never guessed |
| FR9 preprocess ultrasound, CT, MRI | `services/imaging/preprocess.py` (one function per modality, shared with training) |
| FR10 run the model for the selected modality | `services/imaging/pipeline.py` (`PIPELINES`: 3 Ultrasound, 4 CT, 5 MRI) + `models.py` (separate weights) |
| FR11 confidence & uncertainty indicators | threshold + low-confidence warnings (`pipeline.py`), `components/ConfidenceMeter.jsx` |
| FR12 visual highlights where supported | lab: evidence boxes on the original report (`EvidenceViewer.jsx`); imaging: occlusion-sensitivity map (`imaging/highlight.py`, `GET /api/analyses/{id}/highlight.png`, `ImagingCard.jsx`, PDF) |
| FR13 plain-language explanation of validated results | `services/explanation/service.py` (Gemini, grounded JSON) + `safety.py` + `fallback.py` |
| FR14 unified dashboard | `pages/Results.jsx` (flags, range chart, evidence, models, explanation, disclaimer) |
| FR15 history per user | `db/repository.py` (Atlas or local, every query scoped by `user_id`), `pages/History.jsx` + trends |
| FR16 downloadable PDF report | `services/report_pdf.py`, `GET /api/analyses/{id}/export.pdf` |

Extra (beyond the presentation): an experimental **Random Forest** on LFT markers (ILPD-structured,
`ml_pipelines/random_forest/train_rf.py`, `services/rf/predictor.py`), always labelled experimental.

## 2. Directory layout

```
backend/            FastAPI app
  app/config/       blood_test.json, lft.json  (aliases, units, conversions, default ranges)
  app/core/         settings, security, dependencies
  app/db/           MongoDB Atlas + local JSON repositories (same interface)
  app/routers/      auth, meta/health, analyses/trends/export/evidence
  app/services/     lab/, imaging/, rf/, explanation/, report_pdf.py, trends.py
  tests/            pytest suite (rules, parser, safety filter, full API flow)
frontend/           React (Vite) + Recharts
ml_pipelines/
  fixtures/         generate_fixtures.py  -> sample_data/ (synthetic reports, US image, CT/MRI DICOM)
  random_forest/    train_rf.py, make_synthetic_ilpd.py
  imaging/          train_imaging_cnn.py (patient-level split), prepare_datasets.py (Byra / LiTS / CHAOS)
  artifacts/        trained models (rf_model.joblib, *_cnn.pt) + metrics JSON
sample_data/        synthetic test files (fictitious, safe to share)
```

## 3. Setup and run (Windows / PowerShell)

Prerequisites: **Python 3.12+** (developed on 3.13) and **Node.js 18+**. `requirements.txt` pins exact versions,
because the saved Random Forest only loads with the scikit-learn version that made it.

### Easiest: the launcher
Double-click **`Launch MediScan.bat`** in the project root. The launcher window:
- **Start**: runs any missing setup steps (venv, pip and npm packages, sample files, Random Forest), starts the
  backend (port 8000) and frontend (port 5173), and opens the browser once both answer.
- shows live status for both servers and which components are active (database, OCR, Gemini, models), plus a log.
- **Stop** (or closing the window) stops only the servers the launcher started.
- **Run setup** re-installs or updates packages. **Open app** and **API docs** open the browser.

The launcher is plain Python/tkinter (`launcher/mediscan_launcher.py`), so it works before anything else is installed.

### Manual

```powershell
# Backend
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env          # optional: edit to add MongoDB Atlas URI / Gemini key
cd ..

# Optional: the trained ultrasound CNN needs PyTorch
backend\.venv\Scripts\python -m pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu

# Only if they are missing: synthetic sample files and the Random Forest
backend\.venv\Scripts\python ml_pipelines\fixtures\generate_fixtures.py
backend\.venv\Scripts\python ml_pipelines\random_forest\train_rf.py

# Start the API  (http://localhost:8000/docs)
cd backend
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

In a second terminal:

```powershell
cd frontend
npm install
npm run dev                      # http://localhost:5173
```

Register an account, choose one of the five analysis types, then upload a file from `sample_data/`.
For an ultrasound demo use `Real_Sample_Reports/03_Ultrasound/test_patients/`: the model has never seen those patients.

### What works with zero configuration

| Feature | Without extra setup | To enable fully |
|---|---|---|
| Database | local JSON file `backend/storage/db.json` | set `MONGODB_URI` (Atlas) in `backend/.env` |
| Explanations | deterministic templates | set `GEMINI_API_KEY` |
| Digital PDF lab reports | ✅ PyMuPDF | — |
| Scanned PDFs / JPG / PNG reports | clear error message | install [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) (set `TESSERACT_CMD` if not on PATH) or `pip install easyocr` |
| Random Forest | ✅ trained on ILPD (real public data) | — |
| Ultrasound CNN | **demo baseline** heuristic if PyTorch is missing | install PyTorch; the trained weights are in `ml_pipelines/artifacts` |
| CT and MRI CNNs | **demo baseline** heuristic (flagged "DEMO MODE" everywhere) | train with `ml_pipelines/imaging` |

`GET /api/health` (and the **Models** page) shows which components are active.

### MongoDB Atlas
Create a free cluster, add a database user, allow your IP, and put the connection string in `backend/.env`:
`MONGODB_URI=mongodb+srv://<user>:<password>@<cluster>.mongodb.net/?retryWrites=true&w=majority`.
Collections `users` and `analyses` and their indexes are created automatically. Every analysis query is scoped by `user_id`.

### Gemini
Copy `backend/.env.example` to `backend/.env`, create a key at https://aistudio.google.com/apikey and set `GEMINI_API_KEY`.
The default model is `gemini-3.8-flash`, because Google no longer offers the 2.5 models to new projects. Restart the
backend, run one analysis, and check that the explanation is tagged "AI-written" and not "Template".

## 4. Training the models with real data

**Random Forest (ILPD):** the Indian Liver Patient Dataset (UCI ML Repository, id 225) is in `ml_pipelines/data/ilpd.csv`:
```powershell
backend\.venv\Scripts\python ml_pipelines\random_forest\train_rf.py --data ml_pipelines\data\ilpd.csv
```
It cleans the data, does a stratified 70/15/15 split, median imputation (fitted on train only), importance-based
feature selection, a small validation grid search, and then reports held-out **accuracy, precision, recall, F1,
ROC-AUC, confusion matrix and feature importance**, plus 5x5 cross-validation (`ml_pipelines/artifacts/rf_metrics.json`). The target is the dataset's own label, never the range flags.

**Imaging CNNs** (PyTorch: `pip install -r backend/requirements-optional.txt`):
```powershell
backend\.venv\Scripts\python ml_pipelines\imaging\prepare_datasets.py byra --src <byra .mat> --out ml_pipelines\data\ultrasound
backend\.venv\Scripts\python ml_pipelines\imaging\train_imaging_cnn.py --modality ultrasound --manifest ml_pipelines\data\ultrasound\manifest.csv --folds 5
```
`--folds 5` adds patient-level cross-validation (about 20 extra minutes on a CPU). Use `lits` → `--modality ct` and `chaos` → `--modality mri` the same way. Splits are **patient-level** (`GroupShuffleSplit`)
and training uses the exact backend preprocessing functions. Restart the backend to load new weights.

### How good are the models?

| Model | One held-out test split | Cross-validation | Always giving the common answer |
|---|---|---|---|
| Random Forest (ILPD) | 75.6% accuracy, ROC-AUC 0.78 | **67.2%** accuracy, ROC-AUC 0.73 | 71.2% |
| Ultrasound CNN (Byra) | 96.7% accuracy (9 patients) | **71.1%** accuracy, ROC-AUC 0.80; 39 of 55 patients right, 2 of 17 normal patients | 69.1% |

The cross-validation figures are the fairer estimate, so both models stay labelled experimental. A pre-trained network
and more normal patients are the most promising next steps for ultrasound.

## 5. Tests

```powershell
cd backend
.\.venv\Scripts\python -m pytest -q
```
31 tests cover parsing variants, values marked High/Low, unit spellings, footnotes, report dates, deterministic flags and
boundaries, MISSING/UNREADABLE handling, default-vs-printed ranges, alias collisions (MCH/MCHC, Albumin/A-G ratio), the
LLM safety filter, the Gemini path (with a stand-in for the API), auth and login lock, user scoping, type-mismatch and
not-a-scan rejection, DICOM modality mismatch, ZIP bombs, the five analysis options, all three imaging pipelines with
their visual highlights, evidence images, trends and PDF export.

On the 14 real sample reports with supported tests, 168 of 171 printed values are flagged correctly, 3 (on the photographed
report) are marked unreadable and none is misread. These reports were used to fix the parser, so try new ones as well.

## 6. API summary

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/auth/register`, `/api/auth/login` | JWT auth |
| GET | `/api/meta/categories` | the five analysis options and their allowed file types |
| POST | `/api/analyses` | multipart: `category`, `modality`, `age`, `sex`, `mri_sequence`, `files[]` |
| GET | `/api/analyses`, `/api/analyses/{id}` | history and full result |
| GET | `/api/analyses/{id}/export.pdf` | PDF report |
| GET | `/api/analyses/{id}/evidence/{page}` | report page PNG for evidence highlighting |
| GET | `/api/analyses/{id}/highlight.png` | imaging: analysed slice + occlusion-sensitivity overlay |
| GET | `/api/trends/markers`, `/api/trends/{key}` | biomarker trends |
| GET | `/api/health`, `/api/ml/rf/metrics` | component status, RF evaluation |

## 7. Safety design (for the viva)

1. **Selection-first:** the user picks one of five types: Blood Test, LFT, Ultrasound, CT Scan or MRI Scan (Pipelines 1–5). Files are checked by extension *and* content, DICOM series by their Modality tag, and pictures for being a scan at all; mismatches are rejected, never re-routed.
2. **Deterministic flags:** `value < low → LOW`, `value > high → HIGH`, else `WITHIN`. The printed range wins; a documented default range is used only if none is printed (and labelled "default").
3. **No guessing:** missing tests → `MISSING`; unparseable or low-OCR-confidence values → `UNREADABLE`; unknown units → `UNSUPPORTED_UNIT`; implausible values, or an OCR-read range far from the usual one (likely a lost decimal point), are not flagged.
4. **Grounded LLM:** Gemini receives only validated JSON and returns text. Output is rejected (template used instead) if it names a disease, prescribes, mentions dosing, says no doctor is needed, gives a value any status other than its flag, or is incomplete.
5. **Model honesty:** imaging and RF outputs show confidence against a threshold, low-confidence and unfamiliar-image warnings, experimental tags, and loud DEMO / SYNTHETIC labels when no real model is trained. Imaging highlights show what the model reacted to (occlusion sensitivity), never a lesion boundary.
6. **Disclaimer** on every results page and in every PDF.
7. **Accounts:** PBKDF2 password hashes, five wrong passwords lock an account for 5 minutes, and uploads stay in `backend/storage/`, which must not be shared or committed.

*All files in `sample_data/` and `ml_pipelines/data/synthetic_ilpd.csv` are synthetic and fictitious.*
