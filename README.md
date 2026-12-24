# Brain MRI Review Assistant v2

An authenticated, SQLite-backed AI-powered **decision-support prototype** for brain MRI review workflows. Upgraded with JWT + HttpOnly cookie authentication, Role-Based Access Control (RBAC), multi-image batch upload and batched PyTorch inference, an advanced interactive MRI viewer (zoom, display brightness/contrast, fullscreen, Grad-CAM), `react-markdown` Groq summaries with deterministic + cross-model LLM-judge evaluation, simulated human verification & override tracking, persistent analysis history, and downloadable **PDF reports**.

> **Important Safety Disclaimer:** This application is an educational hackathon **assistant**, not a medical device or clinical diagnostic system. A **Not Flagged** prediction does **not** guarantee medical normality. All accounts are fictional demo accounts, and all human reviews are **simulated**. Raw MRI images are **never** sent to Groq — only structured prediction metadata is shared.

---

## 1. Key Features (v2)

- **Secure Authentication & RBAC (v3):** SQLite + SQLAlchemy ORM with non-destructive migrations, `bcrypt` password hashing, short-lived PyJWT HS256 **access tokens** + rotating DB-backed **refresh tokens** (`refresh_sessions` table with reuse detection and `Remember Me` persistence) in HttpOnly cookies (`SameSite=lax`, `Secure` enforced in production), double-submit `X-CSRF-Token` validation (with in-memory CSRF token fallback for cross-port dev), server-side logout/token revocation, sliding-window login and password-reset rate limiting, dynamic `full_name`/`username`/`email`/initials display everywhere (zero hardcoded demo user placeholders), cross-tab session sync, and `BroadcastChannel` logout sync.
  - **Forgot / Reset Password:** Single-use SHA-256 hashed tokens (`password_reset_tokens` table, 15-min expiry), anti-enumeration generic responses, rate limiting, and **development-only** local email outbox (`backend/storage/dev_email_outbox/`) or optional local Mailpit (`SMTP_HOST`). Raw reset tokens are **never** returned in public API responses and dev outbox endpoints return `404` when `APP_ENV=production`.
  - **Profile & Account Settings (`/profile`, `/settings`):** Edit `full_name`, `username`, and `email` (requires `current_password`, uniqueness validated, role immutable), change password (revokes all other active sessions), and immediately updates Navbar, Sidebar, and Dashboard.
  - **Reviewer** (default on registration; self-assigning admin is blocked on backend): uploads/analyzes MRI batches, views own history, generates summaries, records simulated reviews, downloads PDFs.
  - **Administrator**: manages accounts, views aggregate app statistics & settings.
- **Multi-Image Batch Upload:** Single image, multiple images (up to `50`), drag-and-drop multiple, folder upload (`webkitdirectory`), ZIP archive upload (zip-slip, file count, uncompressed size, and unsupported-file protection), DICOM, and NIfTI (`.nii` / `.nii.gz`). SHA-256 duplicate detection skips duplicates automatically.
- **Honest Batch vs Series Terminology:** Never generates fake slices from a single JPG. Unrelated multi-image uploads are labeled **MRI Image Batch**; **MRI Slice Series** is used only for verified single volumetric scans (NIfTI / multi-frame DICOM / single-`SeriesInstanceUID` DICOM ZIP).
- **Batched PyTorch Inference:** Trained model loads **once** at FastAPI startup; `predict_batch` processes images in chunks with per-image failure isolation (`Analysis Failed`) and Grad-CAM overlays.
- **Exact Status Labels:** `Potentially Abnormal` (red), `Uncertain` (yellow), `Not Flagged` (green/neutral — not a guarantee of normality), `Analysis Failed` (gray), plus combined **Requires Human Review** (`Abnormal + Uncertain`).
- **Advanced MRI Image Viewer:** Central stage, thumbnail sidebar, Prev/Next buttons, slider, keyboard arrows, Zoom In/Out/Reset, Fullscreen, display-only Brightness & Contrast sliders (never alters inference input), Grad-CAM toggle, 6 prediction filters, Recharts distribution bar chart, and image-level results table.
- **Groq Structured Summary (`react-markdown` + `remark-gfm`):** Renders headings, bold text, bullets, and GFM tables cleanly. Supports deterministic fidelity checks + separate cross-model Groq judge (`GROQ_JUDGE_MODEL`) + Python template fallback.
- **Simulated Human Verification & Override:** Both overall session and individual-image reviews with 7 decision options (`Pending Review`, `Agree — Needs Further Review`, `Agree — Appears Unremarkable`, `Disagree — Potential False Positive`, `Disagree — Potential Missed Abnormality`, `Inconclusive — Requires Expert Review`, `Recommend Follow-Up Imaging`). Original AI predictions are preserved separately in SQLite.
- **Persistent Analysis History:** Search, date filters, review status filter, pagination, View, Download PDF, and Delete with confirmation dialog (strictly scoped to owner unless admin).
- **Downloadable PDF Reports:** Generated dynamically via ReportLab and labeled `"Educational & Simulated AI-Assisted Review Report — Not a Clinical Report"`.

---

## 2. Dataset Source & Limitations

**Only** the provided public dataset is used:
- `https://github.com/Sanvitha174/Mars-Shot-X-Dataset-` (`Training/{glioma, meningioma, notumor, pituitary}`, `5,712` `.jpg` images total, no README/license/Testing folder, no patient IDs or 3D scan metadata).
- Local verified stratified subset: `1,200` `.jpg` images (`300` per class), deduplicated via SHA-256 to **`1,193` unique valid images** (`835` train / `179` val / `179` unseen test).
- Exact SHA-256 overlap check across splits: **`0` train/val, `0` train/test, `0` val/test overlaps**.

---

## 3. Environment Variables

### Backend (`backend/.env.example` → `backend/.env`)

```env
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
GROQ_JUDGE_MODEL=qwen/qwen3.8-27b

JWT_SECRET_KEY=replace_with_secure_random_secret
ACCESS_TOKEN_EXPIRE_MINUTES=30
COOKIE_SECURE=false
COOKIE_SAMESITE=lax

DATABASE_URL=sqlite:///./brain_mri.db
FRONTEND_URL=http://localhost:5173
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173

MAX_UPLOAD_FILES=50
MAX_FILE_SIZE_MB=10
MAX_TOTAL_UPLOAD_MB=150
MAX_ZIP_EXTRACT_MB=200

FLAG_THRESHOLD=0.50
UNCERTAIN_LOW=0.40
UNCERTAIN_HIGH=0.65
```

Generate a strong local `JWT_SECRET_KEY`:
```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### Frontend (`frontend/.env.example` → `frontend/.env`)
```env
VITE_API_BASE_URL=http://localhost:8000
```

> Never commit `.env`, `*.db`, `private_uploads/`, `data/`, or trained `.pt` weights.

---

## 4. Installation & Database Setup

```powershell
# Backend
cd backend
python -m pip install -r requirements.txt
copy .env.example .env

# Optional: create a local Administrator demo account (prompts securely for password)
python app/seed_admin.py --username admin.demo --display-name "Demo Admin" --email admin.demo@example.invalid

# Frontend
cd ../frontend
npm install
copy .env.example .env
```

The SQLite database (`backend/brain_mri.db`) and all tables (`users`, `revoked_tokens`, `app_settings`, `analysis_sessions`, `image_predictions`, `ai_summaries`, `human_reviews`, `summary_evaluations`) are created automatically on backend startup.

---

## 5. Starting the Application

**Terminal 1 — Backend (FastAPI):**
```powershell
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 — Frontend (React + Vite):**
```powershell
cd frontend
npm run dev
```

Open `http://localhost:5173` (interactive API docs at `http://localhost:8000/docs`).

---

## 6. Actual Verified Evaluation Results (Strictly Separated)

### A. MRI Image Classification Metrics (`CUSTOM_CNN`, `179` unseen held-out test images)
- **All test samples included** (uncertain predictions are **not** silently excluded):
  - 4-Class Weighted Accuracy: **87.15%** | Precision: **87.60%** | Recall: **87.15%** | F1: **87.25%**
  - Binary Flagging (`non-notumor` vs `notumor`): Accuracy **97.21%**, Precision **97.79%**, Recall **98.52%**, F1 **98.15%**, **FP = 3**, **FN = 2**
- **Uncertainty analysis (`UNCERTAIN_HIGH = 0.65`):**
  - Potentially Abnormal: `91` | Uncertain: **`49` (27.37%)** | Not Flagged: `39`
  - **Requires Human Review (`Abnormal + Uncertain`):** **`140 / 179` (78.21%)**
  - Informational certain-subset accuracy (`n = 130`): `95.38%`
- **SHA-256 Split Overlap Check:** `0` train/val, `0` train/test, `0` val/test overlaps.

### B. LLM Summary Quality Evaluation (Text Fidelity & Safety ONLY — NOT Diagnostic Accuracy)
- Generator model: `openai/gpt-oss-120b`
- Separate independent judge model: **`qwen/qwen3.8-27b`**
- Evaluated across **`4` unseen test cases** (1-image, 4-image batch, 6-image batch, 8-image batch):
  - Deterministic checks passed: **`4 / 4` cases (`7 / 7` checks each)**
  - Mean judge scores (1–5): Accuracy **5.0**, Completeness **5.0**, No Invented Findings **5.0**, Clarity **5.0**, Cautious Wording **5.0** (Overall Mean **5.0 / 5**)

---

## 7. API Endpoints Summary

**Auth & Admin:** `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`, `POST /api/auth/refresh`, `GET /api/auth/me`, `POST /api/auth/change-password`, `GET /api/admin/users`, `POST /api/admin/users/{id}/toggle-active`, `GET /api/admin/stats`, `GET/PUT /api/admin/settings`

**Analyses & Reports (protected):** `GET /api/dashboard/stats`, `POST /api/upload/batch`, `POST /api/analyze/batch`, `GET /api/analysis/history`, `GET /api/analysis/{id}`, `GET /api/analysis/{id}/images`, `GET /api/analysis/{id}/images/{image_id}?gradcam=true`, `POST /api/analysis/{id}/summary`, `POST /api/analysis/{id}/review`, `GET /api/analysis/{id}/report` (PDF), `DELETE /api/analysis/{id}`

**Evaluation:** `GET /api/model/evaluation`, `POST /api/evaluation/summary`, `GET /api/dataset/samples`, `GET /api/health`

---

## 8. Running Tests

```powershell
# Multi-format loader regression tests
python backend/tests/test_loader.py

# Full auth v3 lifecycle (register, login username/email, Remember Me, refresh rotation,
# backend restart persistence, profile edit, forgot/reset password, expired/reused tokens,
# change password session revocation) + v2 MRI regression suite
python -m pytest -v backend/tests/test_auth_v3.py backend/tests/test_v2_suite.py

# Frontend production build check
npm --prefix frontend run build
```

---

## 9. Retraining / Re-Evaluating

```powershell
# Audit unseen test overlap & uncertainty without retraining
python backend/evaluation/audit_test_metrics.py

# Re-run multi-case cross-model Groq summary evaluation
python backend/evaluation/evaluate_summaries.py

# Full dataset download + ResNet50 transfer learning (when on fast network/GPU)
python backend/training/dataset_downloader.py --mode zip
python -u backend/train.py --backbone resnet50 --pretrained --epochs 10 --batch-size 32 --lr 0.0003 --image-size 224
```
