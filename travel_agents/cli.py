"""Run one trip from the terminal:  python -m travel_agents.cli"""
import argparse
from datetime import date, timedelta

from dotenv import load_dotenv

from travel_agents.contracts import TripRequest
from travel_agents.graph import get_app
from travel_agents.service import decide, plan


def main() -> None:
    load_dotenv()
    p = argparse.ArgumentParser()
    p.add_argument("--origin", default="Hyderabad")
    p.add_argument("--destination", default="Goa")
    p.add_argument("--start", type=date.fromisoformat, default=date.today() + timedelta(days=30))
    p.add_argument("--days", type=int, default=3)
    p.add_argument("--travelers", type=int, default=2)
    p.add_argument("--budget", type=float, default=40000)
    p.add_argument("--message", default="Relaxed veg trip, love beaches and food")
    a = p.parse_args()

    req = TripRequest(origin=a.origin, destination=a.destination, start_date=a.start,
                      end_date=a.start + timedelta(days=a.days - 1), travelers=a.travelers,
                      budget_inr=a.budget, raw_message=a.message)
    app = get_app()
    out = plan(app, "cli-demo", req)
    print(out["answer"])
    if out["status"] == "AWAITING_APPROVAL" and input("\nBook this trip? [y/N] ").strip().lower() == "y":
        print(decide(app, "cli-demo", approved=True))


if __name__ == "__main__":
    main()
