# CareRoute — AI Healthcare Navigation & Hospital Triage Platform

CareRoute is a full-stack, conversational AI patient triage and appointment navigation application. Patients chat naturally in English or Hindi, a deterministic clinical safety layer screens for emergencies before any AI runs, and appointments are booked with strict one-source-only doctor routing (General Physicians from Excel, Specialists from SQLite/PostgreSQL).

> **Medical Disclaimer:** CareRoute is a healthcare navigation assistant, **not** a medical diagnosis tool. In any life-threatening emergency, call **112** or ambulance **108** immediately.

---

## Key Features

- **Conversation-First Patient UI:** Clean, responsive React 18 interface (`http://127.0.0.1:5173`) with streaming AI responses, English/Hindi support, Light/Dark mode, and a slide-over Care Summary & appointment booking drawer.
- **Deterministic Emergency Safety Guard:** `EmergencySafetyChecker` detects red-flag symptoms before AI orchestration and immediately displays emergency instructions.
- **Dual AI Provider Support (Gemini + OpenAI):** Uses tool-calling orchestration (`/api/converse/stream`) with strict server-side `PolicyControlledToolGateway` enforcement.
- **100 Pre-Seeded Sample Doctors:**
  - **100 General Physicians** in `backend/data/gp_doctors.xlsx`
  - **100 Specialists** automatically seeded into the database (`specialists` table) on first startup
- **Staff & Admin Portal (`/admin` and `/staff`):** Separate authenticated portal with role-based access control (`STAFF` / `ADMIN`), 5-attempt account lockout, paginated Audit Logs, Specialist directory CRUD, Staff account management, and AI token/latency telemetry.
- **Automated Data Retention & Migrations:** Configurable `DATA_RETENTION_DAYS` purge (`RetentionService`), Alembic schema migrations (`backend/alembic/`), and `psycopg` v3 PostgreSQL support.

---

## Running Locally on a Brand-New Laptop (Step-by-Step for Beginners)

Follow these steps in order. You do **not** need prior command-line experience—just copy and paste the commands one by one.

### Step 0: Install Required Software (One-Time Setup)

Install these three free tools on your laptop:

1. **Git:** [https://git-scm.com/downloads](https://git-scm.com/downloads) (accept default options during install)
2. **Python (3.11 or newer, e.g., 3.12):** [https://www.python.org/downloads/](https://www.python.org/downloads/)
   - **IMPORTANT on Windows:** On the first screen of the Python installer, check the box **"Add python.exe to PATH"** before clicking Install!
3. **Node.js (LTS version 18 or 20+):** [https://nodejs.org/](https://nodejs.org/) (accept default options)
4. **An AI API Key** (free tier works):
   - **Google Gemini (Recommended):** Get a free key at [https://aistudio.google.com/apikey](https://aistudio.google.com/apikey)
   - *(Optional)* **OpenAI:** Get a key at [https://platform.openai.com/api-keys](https://platform.openai.com/api-keys)

---

### Step 1: Download the Project

Open **PowerShell** (on Windows, press the Windows key, type `PowerShell`, and press Enter) or **Terminal** (on macOS/Linux), then run:

```bash
git clone https://github.com/aryan25798/HealthCare_Chatbot.git
cd HealthCare_Chatbot
```

---

### Step 2: Set Up the Backend (Python & FastAPI)

Stay in the `HealthCare_Chatbot` folder and run the commands for your operating system:

#### On Windows (PowerShell):
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

> **If Windows shows a red "running scripts is disabled" error** when running `Activate.ps1`, run this once and then retry `.\.venv\Scripts\Activate.ps1`:
> ```powershell
> Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
> ```

#### On macOS / Linux (Terminal):
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
pip install -r requirements.txt
```

---

### Step 3: Create the Backend `.env` Configuration File

Inside the `backend/` folder, create a file named `.env` (you can create it in VS Code, Notepad, or via terminal) and paste the following inside it:

```env
APP_ENV=development
LLM_ENABLED=true
AI_PROVIDER=gemini
GEMINI_MODEL=gemini-2.5-flash
GEMINI_API_KEY=PASTE_YOUR_GEMINI_API_KEY_HERE

# Optional: only needed if you switch AI_PROVIDER=openai
OPENAI_MODEL=gpt-4o-mini
OPENAI_API_KEY=

# Local SQLite database (auto-created on startup)
DATABASE_URL=sqlite:///./data/triage.db
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
DATA_RETENTION_DAYS=90
```

Replace `PASTE_YOUR_GEMINI_API_KEY_HERE` with your actual Gemini API key and save the file as `backend/.env`.

---

### Step 4: Create Your Admin Login Account

Make sure you are still inside the `backend/` folder with your `.venv` activated, then run:

#### On Windows (PowerShell):
```powershell
.\.venv\Scripts\python.exe scripts/create_staff_user.py --username admin --full-name "Hospital Admin" --password "ChangeMe123!" --role ADMIN
```

#### On macOS / Linux (Terminal):
```bash
python scripts/create_staff_user.py --username admin --full-name "Hospital Admin" --password "ChangeMe123!" --role ADMIN
```

*(You can change `ChangeMe123!` to any password of at least 8 characters.)*

---

### Step 5: Start the Backend Server

Still inside `backend/` with `.venv` activated, start the API server:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Wait until you see:
```text
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8000
```

On this first startup, the backend automatically creates `backend/data/triage.db`, seeds **100 specialists** into the database, and verifies the **100 General Physicians** in `backend/data/gp_doctors.xlsx`.

**Leave this terminal window open!**

---

### Step 6: Set Up & Start the Frontend (React + Vite)

Open a **second, new** PowerShell / Terminal window, navigate into the `HealthCare_Chatbot/frontend` folder, install packages, and start the web app:

```bash
cd HealthCare_Chatbot/frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

Wait until you see:
```text
VITE v5.x.x  ready in ... ms
➜  Local:   http://127.0.0.1:5173/
```

**Leave this second terminal window open too!**

---

### Step 7: Open CareRoute in Your Browser

- **Patient Chat Interface:** Open [http://127.0.0.1:5173](http://127.0.0.1:5173)
- **Staff & Admin Portal:** Open [http://127.0.0.1:5173/admin](http://127.0.0.1:5173/admin) and sign in with the `admin` username and password you created in Step 4.
- **API Health Check:** Open [http://127.0.0.1:8000/ready](http://127.0.0.1:8000/ready) (should show `{"status":"ready","database":"ok"}`).

---

## Running Automated Tests

To verify everything works on your machine:

### Backend Tests (91 tests)
```bash
cd backend
.\.venv\Scripts\python.exe -m pytest -v     # Windows
# OR: python -m pytest -v                   # macOS/Linux
```

### Frontend Tests & Production Build
```bash
cd frontend
npm test
npm run build
```

---

## Troubleshooting for First-Time Users

| Problem | Solution |
|---|---|
| `python is not recognized` on Windows | Re-run the Python installer and check **"Add python.exe to PATH"**, then open a new PowerShell window. |
| `Activate.ps1 cannot be loaded` on Windows | Run `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned` in PowerShell. |
| `Provider Notice: ... not configured` in chat | Check `backend/.env` and ensure `GEMINI_API_KEY` has your valid key, then restart `uvicorn`. |
| Port `8000` or `5173` already in use | Close any old terminal windows running the app or change `--port` to another number. |
| `/admin` login fails | Make sure you ran Step 4 (`create_staff_user.py`) and restarted the backend if needed. |

---

## Cloud Deployment (Render + Neon PostgreSQL)

- **Database:** Create a free PostgreSQL database on [Neon](https://neon.tech), copy the connection string, and change `postgresql://` to `postgresql+psycopg://`.
- **Backend:** Deploy `backend/` as a Docker Web Service on [Render](https://render.com) (using `render.yaml` / `backend/Dockerfile`) with `DATABASE_URL`, `GEMINI_API_KEY`, and `CORS_ORIGINS`. On first boot, all **100 specialists** and **100 GPs** are seeded automatically.
- **Frontend:** Deploy `frontend/` as a Render Static Site (`npm install && npm run build`, publish `dist`), set `VITE_API_BASE_URL` to your Render backend URL, and add a `/* -> /index.html` rewrite rule.
- **Create Cloud Admin:** In Render Backend → **Shell**, run:
  ```bash
  python scripts/create_staff_user.py --username admin --full-name "Hospital Admin" --password "<strong-password>" --role ADMIN
  ```
