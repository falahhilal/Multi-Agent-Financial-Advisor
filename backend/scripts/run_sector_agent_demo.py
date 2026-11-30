from datetime import date, datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

# Load .env from the FYP root directory, outside backend.
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

from app.agents.sector import SectorAnalysisAgent
from app.schemas.sector import CompanySnapshot, SectorAgentInput
from app.schemas.common import SourceCitation


AS_OF_DATE = date(2026, 11, 29)

# These are fictional demo companies, not real PSX market data.
demo_companies = [
    ("BANK-DEMO", "Demo Commercial Bank", "Commercial Banks", "SRC-BANK"),
    ("OIL-DEMO", "Demo Energy Company", "Oil & Gas Exploration", "SRC-OIL"),
    ("CEMENT-DEMO", "Demo Cement Company", "Cement", "SRC-CEMENT"),
    ("FERT-DEMO", "Demo Fertilizer Company", "Fertilizer", "SRC-FERT"),
    ("TECH-DEMO", "Demo Technology Company", "Technology & Communication", "SRC-TECH"),
    ("TEXTILE-DEMO", "Demo Textile Company", "Textile", "SRC-TEXTILE"),
]

companies = [
    CompanySnapshot(
        ticker=ticker,
        company_name=name,
        sector=sector,
        source_citation_ids=[source_id],
    )
    for ticker, name, sector, source_id in demo_companies
]

citations = [
    SourceCitation(
        source_id=source_id,
        source_name=f"Synthetic FYP-I demo evidence for {name}",
        retrieved_at=datetime.now(timezone.utc),
    )
    for _, name, _, source_id in demo_companies
]

agent_input = SectorAgentInput(
    as_of_date=AS_OF_DATE,
    companies=companies,
    source_citations=citations,
)

print("Initializing Groq-powered Sector Agent...")
agent = SectorAnalysisAgent.from_groq_env()

print("Running six-sector analysis...")
result = agent.run(agent_input)

print("\n========== SECTOR AGENT RESULT ==========\n")
print(result.model_dump_json(indent=2))
print("\n========== DEMO COMPLETE ==========")
print("Note: All company evidence is synthetic, not real PSX data.")
