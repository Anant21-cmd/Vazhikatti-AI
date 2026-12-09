# Vazhikatti — India Government Services & Document AI Agent

A local-first Python + Streamlit AI agent that helps Indian citizens discover **exact required documents, accepted alternatives, fees, eligibility, and step-by-step application procedures** for 11 government services (Driving Licence, Passport, PAN Card, Voter ID, Aadhaar, State Income/Domicile/Caste Certificates, Ration Card, Birth/Marriage Certificate, EPFO/UAN KYC, PM-KISAN, and National Scholarship Portal).

## Features
- **Grounded Knowledge Base (`data/services.json`)**: 11 verified Indian government services with official `.gov.in` links, age-based rules, and accepted document alternatives.
- **4-Tab Citizen Workbench (`src/toolkit.py`)**:
  - **Checklist + State Overlays + Printable CSC Pack**: All-India State/UT verifying officer & e-District overlays plus downloadable HTML pre-fill packs.
  - **Planner (Life-Event Family Roadmap & Doc Unblocker)**: Day-by-day household critical path (`Just Turned 18`, `Moved Cities`, `Newborn`, `Marriage`, `Senior 60+`) and shortest legal unlock-path solver.
  - **Shield & Check**: Fake-portal / fee-scam URL & SMS verifier plus 100% on-device Name/DOB mismatch checker and `Pillow` photo/signature compressor.
  - **Rescue Playbooks**: Step-by-step recovery guides for stuck or rejected applications.
- **Voice Input & 9 Indian Languages (`src/i18n.py`)**: Tamil-first UI localized across 9 Indian languages with inline mic dictation next to the chat send arrow, voice-to-checklist auto-ticking, and read-aloud support.
- **Local Login & Saved Progress (`src/auth.py`)**: Salted PBKDF2 SQLite accounts (`data/users.db`) saving language, State/UT, checklist progress, chat history, and roadmap state, plus 1-click Guest mode and optional PostgreSQL (`DATABASE_URL`) persistence for cloud deployments.
- **100% Local-First**:
  - Defaults to **Ollama** (local & free LLM) with an **Instant Verified Guide** offline mode, or switch to **Google Gemini** / **Groq** in Settings.

## Quick Start (Windows / PowerShell)

### One-Click Start (Easiest)
Double-click **`run_local.bat`** in `c:\AI FOR GOV` (or run `.\run_local.ps1` in PowerShell). It automatically starts Ollama (if not already running) and opens Vazhikatti at `http://localhost:8501`.

### Manual Setup & Run

### 1. Install Python dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Run the Streamlit App (works immediately in Offline mode)
```powershell
streamlit run app.py
```

### 3. Enable Local AI with Ollama (Free & Offline)
1. Install Ollama:
   ```powershell
   winget install Ollama.Ollama
   ```
2. Pull a fast local model (recommended 3B model for laptops):
   ```powershell
   ollama pull qwen2.5:3b
   ```
3. Make sure Ollama is running (`ollama serve` or open the Ollama tray app), then select **Ollama** in the Vazhikatti sidebar!

### 4. Optional: Switch to Free Cloud APIs Later
Copy `.env.example` to `.env` and add your free API key (`GEMINI_API_KEY` or `GROQ_API_KEY`), or paste it into the sidebar.

## Free 24/7 Cloud Deployment (Streamlit Community Cloud)
Deploy Vazhikatti to a public HTTPS URL (accessible from any phone anywhere, no PC needed):

1. **Get a Free AI API Key:**
   - **Google Gemini (Recommended, great Tamil/Hindi/Indian language support):** https://aistudio.google.com/apikey
   - **OR Groq:** https://console.groq.com/keys
2. **Push this folder to GitHub** (`.gitignore` already excludes `.venv`, `.env`, and secrets).
   ```powershell
   git init
   git add .
   git commit -m "Initial commit: Vazhikatti India Gov Document AI Agent"
   ```
   Create a new GitHub repository and push your `main` branch.
3. **Deploy on Streamlit Community Cloud:**
   - Sign in at https://share.streamlit.io with GitHub -> **Create app**.
   - Select your repository, branch `main`, and main file path `app.py`.
   - Click **Advanced settings -> Secrets** and paste (using your own key, see `.streamlit/secrets.toml.example`):
     ```toml
     LLM_PROVIDER = "gemini"
     GEMINI_API_KEY = "YOUR_FREE_KEY_HERE"
     GEMINI_MODEL = "gemini-2.5-flash"
     ```
   - Click **Deploy!** You'll get a permanent public URL like `https://your-app.streamlit.app`.

## Run Tests
```powershell
pytest
```
