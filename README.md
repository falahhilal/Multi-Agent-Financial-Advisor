# Multi-Agent Financial Advisor

## Requirements

- Python 3.12
- Node.js 20 LTS and npm
- Access to the private Hugging Face dataset `fyp-psx-advisor/fyp-data`
- A Groq API key
- Prepared project data under `data/`

## Backend setup

Run from the repository root in PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r backend\requirements.txt
Copy-Item backend\.env.example .env
```

Open the root `.env` file and set `GROQ_API_KEY`, `GROQ_MODEL`, and `HF_TOKEN`. The template supplies the project's default model. Keep this file private and never commit credentials.

The live recommendation pipeline requires these local macro files:

- `data/macro/brent/processed/brent.parquet`
- `data/macro/fx/processed/fx.parquet`
- `data/macro/inflation/processed/inflation.parquet`
- `data/macro/money_supply/processed/money_supply.parquet`
- `data/macro/reserves/processed/reserves.parquet`
- `data/macro/tbill_auctions/processed/tbill_auctions.parquet`
- `data/macro/us_dollar_index/processed/us_dollar_index.parquet`
- `data/macro/us_effr/processed/us_effr.parquet`
- `data/macro/us_treasury_yields/processed/us_treasury_yields.parquet`

It also requires the built Chroma vector store at `data/rag/chroma`, with the `macro_sbp` collection. These files are not included in Git. Obtain the prepared data and vector store from the project team. News tags are downloaded from the private Hugging Face dataset when needed.

## Run the backend

Open a terminal:

```powershell
cd backend
..\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

The API runs at `http://127.0.0.1:8000`. Check `http://127.0.0.1:8000/api/v1/health`.

## Frontend setup and run

Open a second terminal:

```powershell
cd frontend
npm ci
Copy-Item .env.example .env.local
npm run dev
```

Make sure `frontend/.env.local` contains:

```env
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
NEXT_PUBLIC_DEMO_MODE=false
```

## Open the app

Open `http://localhost:3000` in your browser. Keep both terminals running.
