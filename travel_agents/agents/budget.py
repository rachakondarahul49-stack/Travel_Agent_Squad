"""Budget & Expense Estimator. Owner: Sriharsha (issue #4).

Job: estimate the full trip cost, compare it with the budget, and if it is over,
suggest concrete swaps with the money each one saves.

Reads: the chosen way to travel (transport agent; best flight if it did not run),
       best hotel, itinerary from earlier agents; state.request
       (budget_inr, travelers, nights); state.preferences.hotel_class
Returns: AgentResult(data=BudgetReport)

How: a deterministic calculator (same status rules as budget_estimator/:
OVER_BUDGET / WITHIN_BUDGET with the difference). Money is never computed by
the LLM. Suggestions are computed from the other agents' alternatives.
"""
from __future__ import annotations

from travel_agents.agents import transport
from travel_agents.contracts import AgentResult, BudgetReport, Status, TransportOption, TripState

NAME = "budget"
FOOD_PER_PERSON_DAY = {"budget": 600, "mid": 1200, "luxury": 2500}
LOCAL_TRANSPORT_PER_DAY = 900  # cabs/autos for the group


def calculate_total(*parts: float) -> float:
    return round(sum(parts), 2)
def format_inr(amount: float) -> str:
    value = str(int(round(abs(amount))))
    if len(value) > 3:
        last_three = value[-3:]
        remaining = value[:-3]
        groups = []
        while remaining:
            groups.insert(0, remaining[-2:])
            remaining = remaining[:-2]
        value = ",".join(groups) + "," + last_three
    return f"₹{'-' if amount < 0 else ''}{value}"


def estimate_budget(total: float, budget: float | None) -> tuple[str, float]:
    if budget is None:
        return "NO_BUDGET", 0.0
    if total > budget:
        return "OVER_BUDGET", round(total - budget, 2)
    return "WITHIN_BUDGET", round(budget - total, 2)


def describe(o: TransportOption) -> str:
    """'the train 12345 Hyderabad–Goa Express (3A)' / 'the IndiGo flight 6E-123' / 'the VRL Travels bus'."""
    if o.mode == "train":
        return f"the train {o.service_no} {o.service_name} ({o.travel_class.split()[0]})"
    if o.mode == "bus":
        return f"the {o.operator} {o.service_name} bus"
    return f"the {o.operator} flight {o.service_no}"


def run(state: TripState) -> AgentResult:
    req, prefs = state.request, state.preferences
    flights, hotels, days = state.data("flights"), state.data("hotels"), state.data("itinerary")
    options = state.data("transport")  # flights, trains and buses, the pick first
    if not options and flights:
        options = [transport.from_flight(f) for f in flights]
    errors = [f"missing {n} results, cost counted as 0" for n, v in
              (("transport", options), ("hotels", hotels), ("itinerary", days)) if not v]

    pax, nights, n_days = req.travelers, req.nights, (req.end_date - req.start_date).days + 1
    rooms = (pax + 1) // 2
    chosen = options[0] if options else None
    flight = chosen.price_inr * 2 * pax if chosen else 0.0  # round trip, same fare assumed for return
    hotel = hotels[0].price_per_night_inr * nights * rooms if hotels else 0.0
    activities = sum(d.est_cost_inr for d in days) * pax if days else 0.0
    other = FOOD_PER_PERSON_DAY.get(prefs.hotel_class, 1200) * pax * n_days + LOCAL_TRANSPORT_PER_DAY * n_days

    total = calculate_total(flight, hotel, activities, other)
    status, diff = estimate_budget(total, req.budget_inr)

    tips: list[str] = []
    if status == "OVER_BUDGET":
        if chosen and len(options) > 1:
            cheap = min(options, key=lambda o: o.price_inr)
            save = (chosen.price_inr - cheap.price_inr) * 2 * pax
            if save > 0:
                tips.append(f"Take {describe(cheap)} instead: saves {format_inr(save)}")
        if hotels and len(hotels) > 1:
            cheap = min(hotels, key=lambda h: h.price_per_night_inr)
            save = (hotels[0].price_per_night_inr - cheap.price_per_night_inr) * nights * rooms
            if save > 0:
                tips.append(f"Stay at {cheap.name} instead: saves {format_inr(save)}")
        if days:
            priciest = max((d for d in days), key=lambda d: d.est_cost_inr)
            if priciest.est_cost_inr > 0:
                tips.append(f"Trim paid activities on day {priciest.day}: saves up to {format_inr(priciest.est_cost_inr * pax)}")
        if prefs.hotel_class == "luxury":
            tips.append("Switch to a mid-range hotel class")
        if not tips:
            tips.append("Shorten the trip by a day or raise the budget")

    report = BudgetReport(flight_inr=flight, transport_mode=chosen.mode if chosen else "flight", hotel_inr=hotel, activities_inr=activities, food_transport_inr=other,
                          total_inr=total, budget_inr=req.budget_inr, status=status, difference_inr=diff,
                          suggestions=tips)
    return AgentResult(agent=NAME, status=Status.PARTIAL if errors else Status.OK, data=report, errors=errors)
