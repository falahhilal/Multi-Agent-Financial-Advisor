# Multi-Agent Financial Advisor

## Requirements

- Python 3.12
- Node.js 20 LTS
- npm
- Access to the project's private Hugging Face dataset
- A Groq API key

## Backend setup

Run these commands from the repository root in PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r backend\requirements.txt
Copy-Item backend\.env.example .env
```

Open the root `.env` file and set:

- `GROQ_API_KEY`
- `GROQ_MODEL` (use the model configured for the project)
- `HF_TOKEN` (with access to `fyp-psx-advisor/fyp-data`)

Keep this file private. Do not commit API keys or tokens.

The live recommendation pipeline also requires the local macro Parquet files under `data/macro` and the built Chroma vector store under `data/rag/chroma`, including the `macro_sbp` collection. These data artifacts are not included in Git. Obtain the prepared data from the project team before running a live recommendation. News tags are downloaded from the private Hugging Face dataset when needed.

## Run the backend

Open a terminal, activate the virtual environment if it is not already active, and run:

```powershell
cd backend
uvicorn app.main:app --reload
```

The API runs at `http://127.0.0.1:8000`. Check `http://127.0.0.1:8000/api/v1/health`.

## Frontend setup

Open a second terminal:

```powershell
cd frontend
npm ci
Copy-Item .env.example .env.local
npm run dev
```

The frontend environment file should contain:

```env
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
NEXT_PUBLIC_DEMO_MODE=false
```

## Open the app

Open `http://localhost:3000` in your browser.

Keep both backend and frontend terminals running while using the app.
