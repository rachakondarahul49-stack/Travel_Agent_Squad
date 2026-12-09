"""Budget & Expense Estimator. Owner: Sriharsha (issue #4).

Reads: cheapest flight, top hotel and itinerary costs from earlier agents,
       state.request (budget_inr, travelers, nights)
Returns: AgentResult(data=BudgetReport)

TODO(Sriharsha): move the logic from budget_estimator/ in here.
"""
from travel_agents.contracts import AgentResult, BudgetReport, Status, TripState

NAME = "budget"


def run(state: TripState) -> AgentResult:
    req = state.request
    flights, hotels, days = state.data("flights"), state.data("hotels"), state.data("itinerary")
    errors = [f"missing {name} results" for name, v in (("flights", flights), ("hotels", hotels), ("itinerary", days)) if not v]

    # Round trip for every traveler; one room per 2 travelers.
    flight = (flights[0].price_inr * 2 * req.travelers) if flights else 0.0
    rooms = (req.travelers + 1) // 2
    hotel = (hotels[0].price_per_night_inr * req.nights * rooms) if hotels else 0.0
    activities = sum(d.est_cost_inr for d in days) * req.travelers if days else 0.0
    total = flight + hotel + activities

    if req.budget_inr is None:
        status, diff, tips = "NO_BUDGET", 0.0, []
    elif total > req.budget_inr:
        status, diff = "OVER_BUDGET", total - req.budget_inr
        tips = ["Pick a cheaper hotel class", "Choose a flight with a stop", "Drop one paid activity per day"]
    else:
        status, diff, tips = "WITHIN_BUDGET", req.budget_inr - total, []

    report = BudgetReport(
        flight_inr=flight, hotel_inr=hotel, activities_inr=activities, total_inr=total,
        budget_inr=req.budget_inr, status=status, difference_inr=diff, suggestions=tips,
    )
    return AgentResult(agent=NAME, status=Status.PARTIAL if errors else Status.OK, data=report, errors=errors)
