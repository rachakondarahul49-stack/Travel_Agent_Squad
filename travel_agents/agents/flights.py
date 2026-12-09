"""Flight Search & Booking Agent. Owner: Sathwika (issue #1).

Reads: state.request (origin, destination, start_date, travelers)
Returns: AgentResult(data=list[FlightOption]) sorted cheapest first
"""
from travel_agents.contracts import AgentResult, FlightOption, TripState

NAME = "flights"


def run(state: TripState) -> AgentResult:
    req = state.request
    # MOCK: replace with Amadeus/Skyscanner API or a mock dataset file.
    options = [
        FlightOption(airline="IndiGo", flight_no="6E-101", depart=f"{req.origin} 06:10", arrive=f"{req.destination} 07:40", price_inr=4500),
        FlightOption(airline="Air India", flight_no="AI-552", depart=f"{req.origin} 13:30", arrive=f"{req.destination} 15:05", price_inr=5200),
        FlightOption(airline="Akasa", flight_no="QP-1330", depart=f"{req.origin} 19:45", arrive=f"{req.destination} 22:50", price_inr=3900, stops=1),
    ]
    options.sort(key=lambda f: f.price_inr)
    return AgentResult(agent=NAME, data=options, is_mock=True)
