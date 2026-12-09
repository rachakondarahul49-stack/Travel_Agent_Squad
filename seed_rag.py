"""Load the destination knowledge base into Supabase pgvector (run once).

Needs GEMINI_API_KEY and DATABASE_URL in .env.   Usage: python seed_rag.py
"""
import os

from dotenv import load_dotenv

load_dotenv()

from travel_agents.rag import PgVectorRetriever  # noqa: E402

if __name__ == "__main__":
    if not (os.getenv("GEMINI_API_KEY") and os.getenv("DATABASE_URL")):
        raise SystemExit("Set GEMINI_API_KEY and DATABASE_URL in .env first.")
    n = PgVectorRetriever(os.environ["DATABASE_URL"]).seed()
    print(f"Seeded {n} destination documents into destination_docs.")
