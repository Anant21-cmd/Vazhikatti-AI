# Vazhikatti — India Government Services & Document AI Agent

A local-first Python + Streamlit AI agent that helps Indian citizens discover **exact required documents, accepted alternatives, fees, eligibility, and step-by-step application procedures** for government services (Driving Licence, Passport, PAN Card, Voter ID, Aadhaar, State Income/Domicile/Caste Certificates, and Ration Card).

## Features
- **Grounded Knowledge Base (`data/services.json`)**: Prevents LLM hallucinations by grounding responses in structured, verified service checklists and official `.gov.in` links.
- **100% Local-First**:
  - Defaults to **Ollama** (local & free LLM).
  - Includes an **Offline Smart Guide** fallback so the app and interactive checklist work immediately even before Ollama is installed.
- **Provider-Agnostic Adapter (`src/llm_provider.py`)**: Easily switch between **Ollama**, **Google Gemini (Free Tier)**, and **Groq (Free Tier)** via `.env` or the UI sidebar.
- **Interactive Document Checklist**: Tick off documents you have, see accepted alternatives when a document is missing, and filter by age/state.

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
