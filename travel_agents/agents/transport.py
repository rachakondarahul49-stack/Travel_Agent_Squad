"""Transport Comparison Agent (flight vs train vs bus). Owner: TL (Architecture & Integration).

Job: find trains and buses for the route, put them next to the flights the
flights agent found, and pick the best way to travel for this user.

Reads: state.request (origin, destination, start_date, travelers, budget_inr),
       state.preferences (travel_mode, hotel_class), flights results
Returns: AgentResult(data=list[TransportOption]); the first option is the pick

How: like flights, live train (IRCTC) and bus (redBus) data needs approved
partner access, so trains and buses come from a simulated timetable built from
real city distances and published fare rules (see data/transport.py). Results
are stable for the same inputs.

Ranking is door-to-door, not just ticket price:
  score = fare + getting to the airport/station + value of time x travel time
Time is worth more to a luxury traveller than to a budget one, and less when
the budget is tight. Hours spent asleep on an overnight train or bus count for
less, because they do not use up a day of the trip. If the user asked for a
mode ("by train"), that mode comes first and the others stay for comparison.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from travel_agents.agents.flights import distance_km
from travel_agents.contracts import AgentResult, FlightOption, Status, TransportOption, TripState
from travel_agents.data import transport as T
from travel_agents.data.destinations import CITIES, find_city
from travel_agents.util import seeded_rng

NAME = "transport"
MODES = ("flight", "train", "bus")
TIME_VALUE_INR_PER_MIN = {"budget": 1.0, "mid": 2.5, "luxury": 5.0}
MAX_PER_MODE = 3


# --------------------------------------------------------------------------
# Search (simulated)
# --------------------------------------------------------------------------
def _fmt(t: datetime) -> str:
    return t.strftime("%Y-%m-%d %H:%M")


def _is_overnight(dep: datetime, minutes: int) -> bool:
    return minutes >= 360 and night_minutes(dep, minutes) >= 180


def night_minutes(dep: datetime, minutes: int) -> int:
    """Minutes of the journey between 23:00 and 06:00 (time you would sleep anyway)."""
    total, t, end = 0, dep, dep + timedelta(minutes=minutes)
    while t < end:
        step = min(end, t + timedelta(minutes=30))
        if t.hour >= 23 or t.hour < 6:
            total += int((step - t).total_seconds() // 60)
        t = step
    return total


def _arrive_on_day_one(dep: datetime, minutes: int, day: date) -> datetime:
    """Overnight and multi-day services leave early enough to arrive on the trip's first day."""
    late_by = ((dep + timedelta(minutes=minutes)).date() - day).days
    return dep - timedelta(days=late_by) if late_by > 0 else dep


def _availability(rng, day: date, today: date) -> str:
    days_ahead = (day - today).days
    if days_ahead > T.TRAIN_BOOKING_WINDOW_DAYS:
        opens = day - timedelta(days=T.TRAIN_BOOKING_WINDOW_DAYS)
        return f"Booking opens {opens:%d %b}"
    crowd = 0.15 + (0.45 if days_ahead < 7 else 0.2 if days_ahead < 21 else 0.0) + (0.15 if day.weekday() >= 4 else 0)
    r = rng.random()
    if r > crowd:
        return f"AVAILABLE {rng.randint(8, 180)}"
    if r > crowd * 0.6:
        return f"RAC {rng.randint(1, 30)}"
    return f"WL {rng.randint(1, 120)}"


def search_trains(origin: str, destination: str, day: date, hotel_class: str = "mid",
                  today: date | None = None) -> list[TransportOption]:
    today = today or date.today()
    rng = seeded_rng("trains", origin, destination, day.isoformat())
    km = distance_km(origin, destination) * T.RAIL_DETOUR
    types = [t for t, d in T.TRAIN_TYPES.items()
             if d["km"][0] <= km <= d["km"][1] and d.get("needs") in (None, origin, destination)]
    count = 5 if km < 900 else 4 if km < 1600 else 3 if km < 2500 else 2
    wanted = T.TRAIN_CLASS_FOR.get(hotel_class, T.TRAIN_CLASS_FOR["mid"])

    options, used = [], set()
    for _ in range(count):
        kind = rng.choice(types)
        info = T.TRAIN_TYPES[kind]
        prefix = rng.choice(info["prefix"])
        number = prefix + "".join(str(rng.randint(0, 9)) for _ in range(5 - len(prefix)))
        if number in used:
            continue
        used.add(number)
        day_train = kind in ("Shatabdi Express", "Vande Bharat Express")
        start_min = rng.randrange(5 * 60 + 30, 15 * 60, 5) if day_train else rng.choice(
            [rng.randrange(5 * 60, 12 * 60, 5), rng.randrange(15 * 60, 23 * 60 + 30, 5), rng.randrange(17 * 60, 22 * 60, 5)])
        dep = datetime.combine(day, datetime.min.time()) + timedelta(minutes=start_min)
        minutes = int(km / info["speed"] * 60 * rng.uniform(0.95, 1.12))
        dep = _arrive_on_day_one(dep, minutes, day)
        cls = next((c for c in wanted if c in info["classes"]), info["classes"][0])
        label, fixed, per_km = T.TRAIN_CLASSES[cls]
        fare = (fixed + per_km * km) * info["fare"] * (1.0 if km > 300 else 1.1)
        options.append(TransportOption(
            mode="train", operator="Indian Railways", service_no=number,
            service_name=f"{origin}–{destination} {kind}", travel_class=f"{cls} ({label})",
            depart=_fmt(dep), arrive=_fmt(dep + timedelta(minutes=minutes)),
            duration_min=minutes, door_to_door_min=minutes + T.ACCESS_MIN["train"],
            price_inr=round(fare / 5) * 5, overnight=_is_overnight(dep, minutes),
            availability=_availability(rng, dep.date(), today),
        ))
    return options


def search_buses(origin: str, destination: str, day: date, hotel_class: str = "mid") -> list[TransportOption]:
    km = distance_km(origin, destination) * T.ROAD_DETOUR
    if km > T.MAX_BUS_KM:
        return []
    rng = seeded_rng("buses", origin, destination, day.isoformat())
    weekend = 1.2 if day.weekday() >= 4 else 1.0
    state_rtc = T.STATE_BUS.get(CITIES[origin]["state"])
    operators = ([state_rtc] if state_rtc else []) + rng.sample(T.PRIVATE_BUS, 3)
    wanted = T.BUS_TYPES_FOR.get(hotel_class, T.BUS_TYPES_FOR["mid"])

    options = []
    for i, op in enumerate(operators):
        kind = "Non-AC Seater (2+2)" if op == state_rtc and hotel_class == "budget" else wanted[i % len(wanted)]
        per_km, berths = T.BUS_TYPES[kind]
        # Most intercity buses leave in the evening and arrive next morning.
        minutes = int(km / T.BUS_SPEED_KMH * 60 * rng.uniform(0.95, 1.1))
        if rng.random() < 0.75 or km > 500:
            # Night bus: timed to arrive early next morning, leaving no later than 23:45.
            arrive_min = 24 * 60 + rng.randrange(5 * 60 + 30, 8 * 60, 15)
            start_min = min(max(arrive_min - minutes, 14 * 60), 23 * 60 + 45) // 15 * 15
        else:
            start_min = rng.randrange(6 * 60, 10 * 60, 15)
        dep = _arrive_on_day_one(datetime.combine(day, datetime.min.time()) + timedelta(minutes=start_min), minutes, day)
        fare = per_km * km * weekend * (0.9 if op == state_rtc else rng.uniform(0.95, 1.2))
        code = "".join(c for c in op if c.isupper())[:4] or op[:3].upper()
        options.append(TransportOption(
            mode="bus", operator=op, service_no=f"{code}-{rng.randint(1000, 9999)}", service_name=kind,
            travel_class="Sleeper berth" if berths else "Seat",
            depart=_fmt(dep), arrive=_fmt(dep + timedelta(minutes=minutes)),
            duration_min=minutes, door_to_door_min=minutes + T.ACCESS_MIN["bus"],
            price_inr=max(round(fare / 10) * 10, 250), overnight=_is_overnight(dep, minutes),
            availability=f"AVAILABLE {rng.randint(3, 30)}",
        ))
    return options


def from_flight(f: FlightOption) -> TransportOption:
    return TransportOption(
        mode="flight", operator=f.airline, service_no=f.flight_no,
        service_name="Non-stop" if f.stops == 0 else f"{f.stops} stop", travel_class="Economy",
        depart=f.depart, arrive=f.arrive, duration_min=f.duration_min,
        door_to_door_min=f.duration_min + T.ACCESS_MIN["flight"], price_inr=f.price_inr, stops=f.stops,
    )


# --------------------------------------------------------------------------
# Compare and pick
# --------------------------------------------------------------------------
def time_value(hotel_class: str, tight_budget: bool) -> float:
    v = TIME_VALUE_INR_PER_MIN.get(hotel_class, 2.5)
    return min(v, 1.0) if tight_budget else v


def has_berth(o: TransportOption) -> bool:
    if o.mode == "train":
        return not o.travel_class.startswith(("CC", "EC"))
    return o.mode == "bus" and "berth" in o.travel_class


def comfort_penalty(o: TransportOption, hotel_class: str) -> float:
    """Non-AC travel is fine on a budget trip, less so for mid-range and luxury travellers."""
    non_ac = o.service_name.startswith("Non-AC") or o.travel_class.startswith("SL")
    return {"mid": 250, "luxury": 700}.get(hotel_class, 0) if non_ac else 0


def score(o: TransportOption, value_per_min: float, trip_days: int = 3, hotel_class: str = "mid") -> float:
    """Lower is better. Rupees per person: fare + access + time lost."""
    dep = datetime.strptime(o.depart, "%Y-%m-%d %H:%M")
    asleep = night_minutes(dep, o.duration_min) if o.mode != "flight" else 0
    # Sleeping on a berth costs little daytime; dozing in a seat is only partly rest.
    lost_min = o.door_to_door_min - (0.7 if has_berth(o) else 0.3) * asleep
    s = o.price_inr + T.ACCESS_INR[o.mode] + value_per_min * lost_min + comfort_penalty(o, hotel_class)
    # Share of the trip's waking hours spent travelling there and back. Past a
    # quarter of the trip, every extra hour on board hurts much more.
    share = 2 * lost_min / (max(trip_days, 1) * 16 * 60)
    if share > 0.25:
        s += value_per_min * lost_min * (share - 0.25) * 4
    if o.mode == "flight":
        hour = int(o.depart[11:13])
        s += 400 if hour < 6 or hour >= 22 else 0
    arrive_hour = int(o.arrive[11:13])
    if arrive_hour < 5:
        s += value_per_min * 120 + 300  # arriving in the middle of the night
    if o.duration_min > 20 * 60:
        s += value_per_min * (o.duration_min - 20 * 60)  # a second day on board eats into a short trip
    if o.mode == "bus" and o.duration_min > 14 * 60:
        s += 800  # very long bus rides are tiring
    if o.availability.startswith("RAC"):
        s += 250
    elif o.availability.startswith("WL"):
        s += 1500 + 20 * int(o.availability.split()[1])  # may never confirm
    return s


def tight_budget(state: TripState, flights: list[TransportOption]) -> bool:
    """True when flying would eat more than 30% of the per-person budget."""
    req = state.request
    if not req.budget_inr or not flights:
        return False
    cheapest_round_trip = min(f.price_inr for f in flights) * 2
    return cheapest_round_trip > 0.30 * (req.budget_inr / req.travelers)


def compare(options: list[TransportOption], value_per_min: float, preferred: str = "any",
            trip_days: int = 3, hotel_class: str = "mid") -> list[TransportOption]:
    """Rank all modes; keep the best few of each; the user's chosen mode goes first."""
    def key(o: TransportOption) -> float:
        return score(o, value_per_min, trip_days, hotel_class)

    ranked = sorted(options, key=key)
    kept: list[TransportOption] = []
    for mode in MODES:
        kept += [o for o in ranked if o.mode == mode][:MAX_PER_MODE]
    kept.sort(key=lambda o: (preferred in MODES and o.mode != preferred, key(o)))
    if not kept:
        return kept

    kept[0].highlights.append("Recommended")
    if preferred in MODES and kept[0].mode == preferred:
        kept[0].highlights.append(f"You asked to travel by {preferred}")
    min(kept, key=lambda o: o.price_inr).highlights.append("Cheapest")
    min(kept, key=lambda o: o.door_to_door_min).highlights.append("Fastest door to door")
    for mode in MODES:
        best = next((o for o in kept if o.mode == mode), None)
        if best and best is not kept[0]:
            best.highlights.append(f"Best {mode}")
    for o in kept:
        leaves = f"{datetime.strptime(o.depart[:10], '%Y-%m-%d'):%a %d %b}"
        morning = 5 <= int(o.arrive[11:13]) < 11
        if o.overnight and o.mode != "flight" and morning:
            o.highlights.append(f"Overnight: leaves {leaves} at {o.depart[11:]}, arrives the morning of day 1")
        elif o.depart[:10] < o.arrive[:10]:
            o.highlights.append(f"Leaves {leaves} so you arrive on day 1")
        elif o.overnight:
            o.highlights.append("Overnight journey")
        if int(o.arrive[11:13]) < 5:
            o.highlights.append(f"Arrives at {o.arrive[11:]}, in the middle of the night")
        if o.availability.startswith("WL"):
            o.highlights.append("Waitlisted: the ticket may not confirm")
    return kept


def run(state: TripState) -> AgentResult:
    req, prefs = state.request, state.preferences
    origin, dest = find_city(req.origin), find_city(req.destination)
    missing = [n for n, c in ((req.origin, origin), (req.destination, dest)) if c is None]
    if missing:
        return AgentResult(agent=NAME, status=Status.ERROR,
                           errors=[f"No transport data for: {', '.join(missing)}. Supported: {', '.join(CITIES)}"])
    if origin == dest:
        return AgentResult(agent=NAME, data=[], errors=["Origin and destination are the same city"])

    errors: list[str] = []
    flights = [from_flight(f) for f in state.data("flights") or []]
    if not flights:
        errors.append("No flight results to compare; showing trains and buses only")
    trains = search_trains(origin, dest, req.start_date, prefs.hotel_class)
    buses = search_buses(origin, dest, req.start_date, prefs.hotel_class)

    wanted = (prefs.travel_mode or "any").lower()
    by_mode = {"flight": flights, "train": trains, "bus": buses}
    if wanted in by_mode and not by_mode[wanted]:
        why = " (the route is too long for a direct bus)" if wanted == "bus" else ""
        errors.append(f"No {wanted} options on this route{why}; showing the other modes")

    tight = tight_budget(state, flights)
    trip_days = (req.end_date - req.start_date).days + 1
    options = compare(flights + trains + buses, time_value(prefs.hotel_class, tight), wanted, trip_days,
                      prefs.hotel_class)
    if tight and options and options[0].mode != "flight":
        options[0].highlights.append("Saves money on a tight budget")
    status = Status.PARTIAL if errors and options else Status.OK
    return AgentResult(agent=NAME, status=status, data=options, errors=errors, is_mock=True)
