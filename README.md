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
| FR2 select one of five analysis types | `routers/meta.py` (`options`: Pipelines 1–5); `frontend/src/pages/Analyze.jsx` (the upload appears after choosing) |
| FR3 upload reports and images / DICOM | `services/file_validation.py` (PDF/JPG/PNG reports; PNG/JPG, `.dcm` series or ZIP for CT/MRI) |
| FR4 reject files that don't match the type | extension **and** magic-byte checks (`file_validation.py`); DICOM Modality tag mismatch → `modality_mismatch`, and pages or blank pictures → `not_a_scan` (`imaging/preprocess.py`); images unlike the ultrasound training scans → rejected or marked inconclusive (`imaging/pipeline.py`); LFT/Blood-test cross-check |
| FR5 extract names, values, units, ranges | `services/lab/extraction.py` (PyMuPDF words, or RapidOCR for pictures, with bounding boxes; tilted photos are levelled) + `parser.py` |
| FR6 standardize units | `services/lab/units.py` + `conversions` in `app/config/*.json` (supported units only) |
| FR7 validate with separate Blood / LFT configs | `services/lab/rules.py`; `app/config/blood_test.json` and `lft.json` |
| FR8 flag missing / unreadable values | `rules.py`: MISSING / UNREADABLE / UNSUPPORTED_UNIT / NO_REFERENCE — never guessed |
| FR9 preprocess ultrasound, CT, MRI | `services/imaging/preprocess.py` (one function per modality, shared with training) |
| FR10 run the model for the selected modality | `services/imaging/pipeline.py` (`PIPELINES`: 3 Ultrasound, 4 CT, 5 MRI) + `models.py` (separate weights) |
| FR11 confidence & uncertainty indicators | threshold + low-confidence warnings (`pipeline.py`), `components/ConfidenceMeter.jsx` |
| FR12 visual highlights where supported | lab: evidence boxes on the original report (`EvidenceViewer.jsx`); imaging: occlusion-sensitivity map (`imaging/highlight.py`, `GET /api/analyses/{id}/highlight.png`, `ImagingCard.jsx`, PDF) |
| FR13 plain-language explanation of validated results | `services/explanation/service.py` (Gemini, grounded JSON) + `safety.py` + `fallback.py` |
| FR14 unified dashboard | `pages/Results.jsx` (values with range and explanation, marked report page, models, disclaimer) |
| FR15 history per user | `db/repository.py` (Atlas or a local folder, every query scoped by `user_id`), `pages/History.jsx` + trends |
| FR16 downloadable PDF report | `services/report_pdf.py`, `GET /api/analyses/{id}/export.pdf` |

Extra (beyond the presentation): an experimental **Random Forest** on LFT markers (ILPD-structured,
`ml_pipelines/random_forest/train_rf.py`, `services/rf/predictor.py`), always labelled experimental.

## 2. Directory layout

```
vercel.json         how Vercel builds and connects the two parts below
frontend/           web app: React (Vite), Recharts for the two line charts
  public/samples/   the sample files behind "Use a sample"
backend/            API: FastAPI
  app/config/       blood_test.json, lft.json  (aliases, units, conversions, default ranges)
  app/core/         settings, security, dependencies
  app/db/           storage: MongoDB Atlas or a local folder (same interface), for users, results and files
  app/routers/      auth, meta/health, analyses/uploads/trends/export/evidence
  app/services/     lab/, imaging/, rf/, explanation/, report_pdf.py, trends.py
  models/           the trained models the app loads (rf_model.npz, ultrasound_cnn.onnx)
  tests/            pytest suite; every API test runs on both kinds of storage
ml_pipelines/       only for training
  fixtures/         generate_fixtures.py  -> sample_data/ (synthetic reports, US image, CT/MRI DICOM)
  random_forest/    train_rf.py, make_synthetic_ilpd.py
  imaging/          train_imaging_cnn.py (patient-level split), cnn.py, prepare_datasets.py (Byra / LiTS / CHAOS)
  artifacts/        what training saves (rf_model.joblib, *_cnn.pt) + metrics JSON
  export_for_app.py turns those into the small files in backend/models
sample_data/        synthetic test files (fictitious, safe to share)
```

The app does not need PyTorch or scikit-learn to run: `export_for_app.py` stores the network as an ONNX file and the forest
as plain number arrays, and both give the same answers as the originals.

## 3. Run it on your laptop (Windows / PowerShell)

Prerequisites: **Python 3.12+** (developed on 3.13) and **Node.js 18+**.

### Easiest: the launcher
Double-click **`Launch MediScan.bat`** in the project root. The launcher window:
- **Start**: runs any missing setup steps (venv, pip and npm packages, sample files), starts the backend (port 8000) and
  frontend (port 5173), and opens the browser once both answer.
- shows live status for both servers and which components are active (database, Gemini, models), plus a log.
- **Stop** (or closing the window) stops only the servers the launcher started.
- **Run setup** re-installs or updates packages. **Open app** and **API docs** open the browser.

### Manual

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env          # optional: add a MongoDB Atlas URI or a Gemini key
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000     # API docs: http://localhost:8000/api/docs
```

In a second terminal:

```powershell
cd frontend
npm install
npm run dev                      # http://localhost:5173
```

Create an account, choose one of the five types, then use its sample or a file from `sample_data/`.
For more ultrasound pictures use `Real_Sample_Reports/03_Ultrasound/test_patients/`: the model has never seen those patients.

### What works without any settings

| Feature | Without settings | To change it |
|---|---|---|
| Storage | the folder `backend/storage` | set `MONGODB_URI` (Atlas) |
| Explanations | MediScan's standard wording | set `GEMINI_API_KEY`. If `GEMINI_MODEL` is busy, `GEMINI_BACKUP_MODEL` answers; if both fail, `GEMINI_MODEL` is tried once more, then the standard wording is used |
| PDF reports, photos and scans of reports | ✅ PyMuPDF, and RapidOCR for pictures (no extra program needed) | — |
| Random Forest and ultrasound model | ✅ trained on public data | train again, see section 5 |
| CT and MRI models | **demo formula**, labelled as a demo everywhere | train with `ml_pipelines/imaging` |

`GET /api/health` and the **Models** page show what is active.

## 4. Put it online with Vercel

The website and the API are deployed together from `vercel.json` ([Vercel Services](https://vercel.com/docs/services), a beta
feature that is available on every plan).

1. **Push the project to GitHub.** Create an empty **private** repository there, then in the project folder:
   ```powershell
   git remote add origin https://github.com/<you>/<repository>.git
   git push -u origin main
   ```
   `.gitignore` keeps `backend/storage` (accounts and uploads) and `.env` (keys) out of it.
2. **Import it in Vercel:** *Add New > Project*, choose the repository and keep the root directory. If a framework preset is
   asked for, choose **Services**. Deploy. The site opens, but says that it has no database yet.
3. **Connect a database:** in the Vercel project open *Storage*, add **MongoDB Atlas** and choose the free cluster in
   **Mumbai (ap-south-1)**. This adds `MONGODB_URI` to the project.
   Already have a cluster? Add `MONGODB_URI` yourself under *Settings > Environment Variables*, and allow `0.0.0.0/0` under
   *Network Access* in Atlas, because Vercel's servers have no fixed address.
4. **Move the server near the database:** *Settings > Functions > Function Regions*, choose **Mumbai (bom1)**.
5. `GEMINI_API_KEY` is optional, and better left out of a public site: Google's
   [terms](https://ai.google.dev/gemini-api/terms) let it use what is sent on the free tier, ask you not to send sensitive
   information there, and rule out medical advice. Without a key MediScan uses its own standard wording.
6. **Redeploy** (*Deployments > ... > Redeploy*), because settings only reach new deployments. Check `/api/health` on your
   address: it should say `"backend": "mongodb", "reachable": true`. Later, every `git push` deploys by itself.

Things that differ online:

| Vercel's rule | What MediScan does |
|---|---|
| A request may be at most 4.5 MB | larger uploads (CT and MRI series, big photos) are sent in parts of 4 MB and joined again, up to 120 MB |
| Nothing written to disk is kept | accounts, results, report files, login lock and login secret are in MongoDB |
| All Python packages together may be 500 MB | about 430 MB, without PyTorch and scikit-learn. Think before adding large packages |
| Servers sleep when nobody visits | the first visit after a while takes some seconds; the page says so |

The free Atlas cluster holds 512 MB. MediScan keeps lab reports, because the results page shows them, but not the scans
themselves: only the result and the highlighted slice. Deleting an analysis deletes its files.

**A public site collects other people's health data.** Keep it to samples and reports without names, tell visitors that it is a
student project (the sign-up form does), and do not advertise it as a medical service.

## 5. Training the models with real data

First install the training packages: `backend\.venv\Scripts\python -m pip install -r ml_pipelines\requirements.txt`.
Both scripts also write the file the app loads (`backend/models`), so restart the backend afterwards.

**Random Forest (ILPD):** the Indian Liver Patient Dataset (UCI ML Repository, id 225) is in `ml_pipelines/data/ilpd.csv`:
```powershell
backend\.venv\Scripts\python ml_pipelines\random_forest\train_rf.py --data ml_pipelines\data\ilpd.csv
```
It cleans the data, does a stratified 70/15/15 split, median imputation (fitted on train only), importance-based
feature selection, a small validation grid search, and then reports held-out **accuracy, precision, recall, F1,
ROC-AUC, confusion matrix and feature importance**, plus 5x5 cross-validation (`ml_pipelines/artifacts/rf_metrics.json`). The target is the dataset's own label, never the range flags.

**Imaging CNNs** (PyTorch):
```powershell
backend\.venv\Scripts\python ml_pipelines\imaging\prepare_datasets.py byra --src <byra .mat> --out ml_pipelines\data\ultrasound
backend\.venv\Scripts\python ml_pipelines\imaging\train_imaging_cnn.py --modality ultrasound --manifest ml_pipelines\data\ultrasound\manifest.csv --folds 5
```
`--folds 5` adds patient-level cross-validation (about 20 extra minutes on a CPU). Use `lits` → `--modality ct` and `chaos` → `--modality mri` the same way. Splits are **patient-level** (`GroupShuffleSplit`)
and training uses the exact backend preprocessing functions.

### How good are the models?

| Model | One held-out test split | Cross-validation | Always giving the common answer |
|---|---|---|---|
| Random Forest (ILPD) | 75.6% accuracy, ROC-AUC 0.78 | **67.2%** accuracy, ROC-AUC 0.73 | 71.2% |
| Ultrasound CNN (Byra) | 96.7% accuracy (9 patients) | **71.1%** accuracy, ROC-AUC 0.80; 39 of 55 patients right, 2 of 17 normal patients | 69.1% |

The cross-validation figures are the fairer estimate, so both models stay labelled experimental. A pre-trained network
and more normal patients are the most promising next steps for ultrasound.

## 6. Tests

```powershell
cd backend
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest -q
```
53 tests cover parsing variants, values marked High/Low, unit spellings, footnotes, report dates, deterministic flags and
boundaries, MISSING/UNREADABLE handling, default-vs-printed ranges, alias collisions (MCH/MCHC, Albumin/A-G ratio), the
LLM safety filter, the Gemini path (with a stand-in for the API), auth and login lock, user scoping, type-mismatch and
not-a-scan rejection, DICOM modality mismatch, ZIP bombs, the five analysis options, all three imaging pipelines with
their visual highlights, photographed and tilted reports, uploads in parts, evidence images, trends and PDF export.
The API tests run twice: with the local folder, and with an in-memory stand-in for MongoDB.

On the 14 real sample reports with supported tests, all 171 printed values are flagged correctly. These reports were used to
fix the parser, so try new ones as well.

## 7. API summary

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/auth/register`, `/api/auth/login` | JWT auth |
| GET | `/api/meta/categories` | the five analysis options and their allowed file types |
| POST | `/api/analyses` | multipart: `category`, `modality`, `age`, `sex`, `mri_sequence`, `files[]` |
| PUT | `/api/uploads/{upload_id}/{part}` | one part of a large upload; then POST `/api/analyses` with `upload_id` and `sent_files` instead of `files` |
| GET | `/api/analyses`, `/api/analyses/{id}` | history and full result |
| GET | `/api/analyses/{id}/export.pdf` | PDF report |
| GET | `/api/analyses/{id}/evidence/{page}` | report page (JPEG) for evidence highlighting |
| GET | `/api/analyses/{id}/highlight.png` | imaging: analysed slice + occlusion-sensitivity overlay |
| GET | `/api/trends/markers`, `/api/trends/{key}` | biomarker trends |
| GET | `/api/health`, `/api/ml/rf/metrics` | component status, RF evaluation |

## 8. Safety design (for the viva)

1. **Selection-first:** the user picks one of five types: Blood Test, LFT, Ultrasound, CT Scan or MRI Scan (Pipelines 1–5). Files are checked by extension *and* content, DICOM series by their Modality tag, and pictures for being a scan at all; mismatches are rejected, never re-routed.
2. **Deterministic flags:** `value < low → LOW`, `value > high → HIGH`, else `WITHIN`. The printed range wins; a documented default range is used only if none is printed (and labelled "default").
3. **No guessing:** missing tests → `MISSING`; unparseable or low-OCR-confidence values → `UNREADABLE`; unknown units → `UNSUPPORTED_UNIT`; implausible values, or an OCR-read range far from the usual one (likely a lost decimal point), are not flagged.
4. **Grounded LLM:** Gemini receives only validated JSON and returns text. Output is rejected (template used instead) if it names a disease, prescribes, mentions dosing, says no doctor is needed or that a scan has no abnormalities, gives a value any status other than its flag, or is incomplete.
5. **Model honesty:** imaging and RF outputs show confidence against a threshold, low-confidence and unfamiliar-image warnings, experimental tags, and clear demo or synthetic-data labels when no real model is trained. Imaging highlights show what the model reacted to (occlusion sensitivity), never a lesion boundary.
6. **Disclaimer** on every results page and in every PDF.
7. **Accounts:** PBKDF2 password hashes, five wrong passwords lock an account for 5 minutes, and uploads are kept in MongoDB, or in `backend/storage/`, which must not be shared or committed.

*All files in `sample_data/` and `ml_pipelines/data/synthetic_ilpd.csv` are synthetic and fictitious. The ultrasound sample in the
app comes from Byra et al. 2018, [Dataset of B-mode fatty liver ultrasound images](https://zenodo.org/records/1009146),
CC BY 4.0. The typeface is Anek Latin (SIL Open Font License).*
