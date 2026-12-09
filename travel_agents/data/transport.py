"""Reference data for the simulated train and bus search (transport agent).

Fares are modelled on published Indian Railways and intercity bus fares
(late 2026): a fixed part plus a per-km rate. They are close enough to compare
modes realistically, but they are NOT live fares.
"""

# Rail and road routes are longer than the straight line between two cities.
RAIL_DETOUR = 1.30
ROAD_DETOUR = 1.35
MAX_BUS_KM = 1300  # longer than this, nobody sells a direct bus ticket

# Indian Railways classes: (label, fixed part, Rs per km)
TRAIN_CLASSES = {
    "SL": ("Sleeper", 40, 0.40),
    "3E": ("AC 3 Economy", 120, 0.95),
    "3A": ("AC 3 Tier", 140, 1.05),
    "2A": ("AC 2 Tier", 200, 1.50),
    "1A": ("AC First Class", 350, 2.55),
    "CC": ("AC Chair Car", 150, 1.60),
    "EC": ("Executive Chair Car", 250, 3.10),
}

# Train types: average speed (km/h), number prefix, classes, distance window (rail km), fare multiplier.
# Premium trains include catering and a higher base fare, hence the multiplier.
TRAIN_TYPES = {
    "Express": dict(speed=52, prefix=("1",), classes=("SL", "3A", "2A"), km=(0, 9999), fare=1.0),
    "Superfast Express": dict(speed=62, prefix=("12", "22"), classes=("SL", "3E", "3A", "2A", "1A"), km=(250, 9999), fare=1.08),
    "Duronto Express": dict(speed=72, prefix=("122",), classes=("SL", "3A", "2A"), km=(900, 9999), fare=1.35),
    "Rajdhani Express": dict(speed=78, prefix=("124", "224"), classes=("3A", "2A", "1A"), km=(700, 9999), fare=1.65,
                             needs="Delhi"),
    "Shatabdi Express": dict(speed=70, prefix=("120",), classes=("CC", "EC"), km=(150, 650), fare=1.2),
    "Vande Bharat Express": dict(speed=82, prefix=("20", "226"), classes=("CC", "EC"), km=(200, 800), fare=1.55),
}

# Class picked for each hotel_class preference (first one the train has).
TRAIN_CLASS_FOR = {
    "budget": ("SL", "3E", "CC", "3A"),
    "mid": ("3A", "3E", "CC", "2A"),
    "luxury": ("2A", "1A", "EC", "3A"),
}

# Bus types: (label, Rs per km, berths?)
BUS_TYPES = {
    "AC Sleeper (2+1)": (2.10, True),
    "Volvo Multi-Axle AC Semi-Sleeper (2+2)": (1.85, False),
    "Non-AC Sleeper (2+1)": (1.35, True),
    "Non-AC Seater (2+2)": (0.95, False),
}
BUS_TYPES_FOR = {
    "budget": ("Non-AC Sleeper (2+1)", "Non-AC Seater (2+2)", "AC Sleeper (2+1)"),
    "mid": ("AC Sleeper (2+1)", "Volvo Multi-Axle AC Semi-Sleeper (2+2)", "Non-AC Sleeper (2+1)"),
    "luxury": ("AC Sleeper (2+1)", "Volvo Multi-Axle AC Semi-Sleeper (2+2)"),
}
BUS_SPEED_KMH = 48  # includes meal and rest stops

STATE_BUS = {
    "Telangana": "TGSRTC", "Karnataka": "KSRTC", "Kerala": "KSRTC Kerala", "Maharashtra": "MSRTC",
    "Goa": "Kadamba (KTCL)", "Rajasthan": "RSRTC", "Tamil Nadu": "SETC", "Uttar Pradesh": "UPSRTC",
}
PRIVATE_BUS = ["VRL Travels", "SRS Travels", "Orange Tours & Travels", "IntrCity SmartBus", "zingbus", "Neeta Tours"]

# Extra time and cost to get from the city to the airport/station and through check-in.
ACCESS_MIN = {"flight": 165, "train": 60, "bus": 45}
ACCESS_INR = {"flight": 600, "train": 150, "bus": 150}  # per person, used only for ranking

# Indian Railways opens reservations 60 days before the journey (since Nov 2024).
TRAIN_BOOKING_WINDOW_DAYS = 60
