"""Weather & Local Info Agent. Owner: Bhavya (issue #6).

Reads: state.request (destination, start_date)
Returns: AgentResult(data=list[Alert])
"""
from travel_agents.contracts import AgentResult, Alert, TripState

NAME = "weather"


def run(state: TripState) -> AgentResult:
    # MOCK: replace with a weather API + visa/safety data source.
    month = state.request.start_date.month
    alerts = []
    if month in (6, 7, 8, 9):
        alerts.append(Alert(kind="weather", message="Monsoon season: pack an umbrella and expect delays."))
    elif month in (4, 5):
        alerts.append(Alert(kind="weather", message="Peak summer: carry sunscreen and stay hydrated."))
    else:
        alerts.append(Alert(kind="weather", message="Pleasant weather expected."))
    return AgentResult(agent=NAME, data=alerts, is_mock=True)
