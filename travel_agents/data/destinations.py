"""Destination knowledge base: the source documents for RAG and the city list
used by flights, hotels and weather.

Each attraction: (name, tags, cost per person in INR, hours, description).
Add a city by adding an entry here; tests check every entry is complete.
"""

CITIES = {
    "Goa": {
        "lat": 15.38, "lon": 73.84, "airport": "GOI", "state": "Goa",
        "areas": ["Calangute", "Panaji", "Anjuna", "Colva"],
        "rainy_months": [6, 7, 8, 9], "hot_months": [4, 5],
        "attractions": [
            ("Baga and Calangute Beach", ["beach", "nightlife"], 0, 3, "Lively North Goa beaches with water sports, shacks and sunset views."),
            ("Fort Aguada", ["history", "views"], 50, 2, "17th-century Portuguese fort and lighthouse overlooking the Arabian Sea."),
            ("Old Goa Churches", ["history", "temple", "culture"], 0, 3, "UNESCO-listed Basilica of Bom Jesus and Se Cathedral."),
            ("Dudhsagar Falls", ["nature", "trek"], 1500, 6, "Four-tiered waterfall on the Goa-Karnataka border, reached by jeep safari."),
            ("Anjuna Flea Market", ["shopping", "food"], 300, 3, "Wednesday market with handicrafts, clothes and street food."),
            ("Fontainhas Latin Quarter", ["culture", "history", "food"], 0, 2, "Colourful Portuguese-era houses and cafes in Panaji."),
            ("Palolem Beach", ["beach", "nature"], 0, 4, "Calm crescent beach in South Goa, good for kayaking."),
            ("Spice Plantation Tour", ["nature", "food"], 600, 3, "Guided spice farm walk in Ponda with a Goan lunch."),
        ],
        "food": "Try fish curry rice, bebinca and veg xacuti; many shacks have veg menus.",
        "safety": "Swim only at lifeguard-flagged beaches; avoid isolated beaches at night.",
    },
    "Jaipur": {
        "lat": 26.91, "lon": 75.79, "airport": "JAI", "state": "Rajasthan",
        "areas": ["MI Road", "C-Scheme", "Old City", "Amer"],
        "rainy_months": [7, 8], "hot_months": [4, 5, 6],
        "attractions": [
            ("Amer Fort", ["history", "views"], 200, 3, "Hilltop Rajput fort with mirror palace and elephant gate."),
            ("Hawa Mahal", ["history", "culture"], 50, 1, "Pink sandstone 'Palace of Winds' with 953 windows."),
            ("City Palace", ["history", "culture"], 300, 2, "Royal residence with museums of textiles and arms."),
            ("Jantar Mantar", ["history", "science"], 50, 1, "UNESCO-listed 18th-century astronomical instruments."),
            ("Johari and Bapu Bazaar", ["shopping", "food"], 500, 3, "Markets for jewellery, block-print textiles and street snacks."),
            ("Nahargarh Fort Sunset", ["views", "history"], 200, 2, "Fort on the Aravalli ridge with sunset views over the city."),
            ("Chokhi Dhani", ["culture", "food"], 1100, 4, "Village-themed evening with Rajasthani thali and folk dance."),
        ],
        "food": "Dal baati churma, pyaaz kachori and ghewar; most food is vegetarian.",
        "safety": "Agree on auto fares first; carry water in summer.",
    },
    "Delhi": {
        "lat": 28.61, "lon": 77.21, "airport": "DEL", "state": "Delhi",
        "areas": ["Connaught Place", "Karol Bagh", "Paharganj", "Aerocity"],
        "rainy_months": [7, 8], "hot_months": [4, 5, 6],
        "attractions": [
            ("Red Fort", ["history"], 50, 2, "Mughal fort and UNESCO site in Old Delhi."),
            ("Chandni Chowk Food Walk", ["food", "shopping"], 400, 3, "Parathas, jalebi and chaat in the old city lanes."),
            ("Qutub Minar", ["history"], 50, 2, "73-metre victory tower from 1193."),
            ("Humayun's Tomb", ["history", "culture"], 50, 2, "Garden tomb that inspired the Taj Mahal."),
            ("India Gate and Kartavya Path", ["history", "views"], 0, 1, "War memorial and evening walk."),
            ("Akshardham Temple", ["temple", "culture"], 0, 3, "Vast carved temple complex with evening water show."),
            ("Lodhi Garden", ["nature"], 0, 1, "Park with 15th-century tombs, good for morning walks."),
        ],
        "food": "Chole bhature, parathas, chaat; plenty of pure-veg places.",
        "safety": "Use prepaid taxis or metro; air quality is poor in Nov-Jan.",
    },
    "Mumbai": {
        "lat": 19.08, "lon": 72.88, "airport": "BOM", "state": "Maharashtra",
        "areas": ["Colaba", "Bandra", "Andheri", "Juhu"],
        "rainy_months": [6, 7, 8, 9], "hot_months": [4, 5],
        "attractions": [
            ("Gateway of India", ["history", "views"], 0, 1, "Colonial-era arch on the Colaba waterfront."),
            ("Elephanta Caves", ["history", "temple"], 600, 5, "Rock-cut Shiva cave temples on an island, by ferry."),
            ("Marine Drive", ["views"], 0, 1, "Seafront promenade, best at sunset."),
            ("Chhatrapati Shivaji Terminus", ["history"], 0, 1, "UNESCO-listed Victorian Gothic railway station."),
            ("Juhu Beach", ["beach", "food"], 200, 2, "City beach famous for pav bhaji and street food."),
            ("Colaba Causeway", ["shopping"], 500, 2, "Street market for clothes and souvenirs."),
            ("Sanjay Gandhi National Park", ["nature", "trek"], 100, 4, "Forest park with the ancient Kanheri Caves."),
        ],
        "food": "Vada pav, pav bhaji and Parsi cafes.",
        "safety": "Avoid local trains at peak hours with luggage; expect flooding in July.",
    },
    "Hyderabad": {
        "lat": 17.39, "lon": 78.49, "airport": "HYD", "state": "Telangana",
        "areas": ["Banjara Hills", "Hitech City", "Charminar", "Begumpet"],
        "rainy_months": [7, 8, 9], "hot_months": [4, 5],
        "attractions": [
            ("Charminar and Laad Bazaar", ["history", "shopping"], 50, 2, "16th-century monument and bangle market."),
            ("Golconda Fort", ["history", "views"], 50, 3, "Fort with acoustic design and evening light show."),
            ("Ramoji Film City", ["culture"], 1500, 7, "Large film studio complex with tours and shows."),
            ("Salar Jung Museum", ["history", "culture"], 50, 2, "One of India's largest private art collections."),
            ("Hussain Sagar and Lumbini Park", ["views", "nature"], 100, 2, "Lake with Buddha statue and boat rides."),
            ("Chowmahalla Palace", ["history"], 80, 2, "Palace of the Nizams with vintage cars."),
        ],
        "food": "Biryani, haleem (in Ramzan) and Irani chai; veg biryani is common.",
        "safety": "Old City lanes are crowded; keep valuables close.",
    },
    "Bengaluru": {
        "lat": 12.97, "lon": 77.59, "airport": "BLR", "state": "Karnataka",
        "areas": ["MG Road", "Indiranagar", "Koramangala", "Whitefield"],
        "rainy_months": [9, 10], "hot_months": [4],
        "attractions": [
            ("Lalbagh Botanical Garden", ["nature"], 30, 2, "Garden with a glass house and 3000-million-year-old rock."),
            ("Bangalore Palace", ["history"], 300, 2, "Tudor-style palace of the Wodeyars."),
            ("Cubbon Park", ["nature"], 0, 1, "Green lung of the city, good for walks."),
            ("Nandi Hills Sunrise", ["views", "nature", "trek"], 200, 5, "Hill fort 60 km away, famous for sunrise above clouds."),
            ("VV Puram Food Street", ["food"], 300, 2, "Evening street of South Indian snacks, all vegetarian."),
            ("ISKCON Temple", ["temple", "culture"], 0, 2, "Large hilltop temple complex."),
        ],
        "food": "Masala dosa, filter coffee and bisi bele bath.",
        "safety": "Traffic is heavy; plan extra travel time.",
    },
    "Kochi": {
        "lat": 9.93, "lon": 76.27, "airport": "COK", "state": "Kerala",
        "areas": ["Fort Kochi", "Ernakulam", "Marine Drive", "Kakkanad"],
        "rainy_months": [6, 7, 8, 10], "hot_months": [3, 4],
        "attractions": [
            ("Chinese Fishing Nets", ["views", "culture"], 0, 1, "Iconic cantilevered nets on the Fort Kochi shore."),
            ("Mattancherry Palace and Jew Town", ["history", "shopping"], 50, 3, "Dutch Palace murals, synagogue and antique shops."),
            ("Kathakali Performance", ["culture"], 400, 2, "Classical Kerala dance-drama with make-up demo."),
            ("Alleppey Backwater Day Cruise", ["nature"], 2000, 7, "Houseboat or shikara through backwater canals."),
            ("Cherai Beach", ["beach"], 0, 3, "Quiet beach between sea and backwaters."),
            ("Kerala Folklore Museum", ["culture", "history"], 200, 2, "Museum of Kerala art and architecture."),
        ],
        "food": "Appam with stew, sadya on banana leaf and seafood.",
        "safety": "Heavy monsoon rain June-August; check boat operator licences.",
    },
    "Udaipur": {
        "lat": 24.59, "lon": 73.71, "airport": "UDR", "state": "Rajasthan",
        "areas": ["Lake Pichola", "Fateh Sagar", "Old City", "Hiran Magri"],
        "rainy_months": [7, 8], "hot_months": [4, 5, 6],
        "attractions": [
            ("City Palace Udaipur", ["history", "views"], 300, 3, "Palace complex on Lake Pichola."),
            ("Lake Pichola Boat Ride", ["views", "nature"], 500, 1, "Sunset boat ride past Jag Mandir."),
            ("Sajjangarh Monsoon Palace", ["views", "history"], 150, 2, "Hilltop palace with panoramic sunset views."),
            ("Bagore Ki Haveli Dance Show", ["culture"], 150, 1, "Evening Rajasthani folk dance in an old haveli."),
            ("Saheliyon Ki Bari", ["nature", "history"], 50, 1, "Garden of fountains and marble elephants."),
            ("Hathi Pol Bazaar", ["shopping"], 500, 2, "Miniature paintings and handicrafts."),
        ],
        "food": "Dal baati, gatte ki sabzi and rooftop lake-view cafes.",
        "safety": "Lake ghats can be slippery; summer afternoons are very hot.",
    },
    "Varanasi": {
        "lat": 25.32, "lon": 82.97, "airport": "VNS", "state": "Uttar Pradesh",
        "areas": ["Assi Ghat", "Dashashwamedh", "Godowlia", "Cantonment"],
        "rainy_months": [7, 8], "hot_months": [4, 5, 6],
        "attractions": [
            ("Ganga Aarti at Dashashwamedh Ghat", ["temple", "culture"], 0, 2, "Evening fire ritual on the Ganges."),
            ("Sunrise Boat Ride", ["views", "culture"], 500, 2, "Boat along the ghats at dawn."),
            ("Kashi Vishwanath Temple", ["temple"], 0, 2, "One of the holiest Shiva temples."),
            ("Sarnath", ["history", "temple"], 50, 3, "Where the Buddha gave his first sermon."),
            ("Banaras Silk Weavers", ["shopping", "culture"], 0, 2, "Visit weaving workshops for Banarasi sarees."),
            ("Kachori Gali Food Walk", ["food"], 200, 2, "Kachori sabzi, lassi and malaiyyo."),
        ],
        "food": "Mostly vegetarian: kachori, chaat, Banarasi paan and lassi.",
        "safety": "Narrow lanes are crowded; ignore touts offering guides at the ghats.",
    },
    "Chennai": {
        "lat": 13.08, "lon": 80.27, "airport": "MAA", "state": "Tamil Nadu",
        "areas": ["T Nagar", "Mylapore", "Egmore", "Besant Nagar"],
        "rainy_months": [10, 11, 12], "hot_months": [4, 5, 6],
        "attractions": [
            ("Marina Beach", ["beach", "views"], 0, 2, "One of the world's longest urban beaches."),
            ("Kapaleeshwarar Temple", ["temple", "culture"], 0, 1, "Dravidian temple in Mylapore."),
            ("Mahabalipuram Shore Temple", ["history", "beach"], 600, 6, "UNESCO rock-cut monuments, day trip by road."),
            ("Government Museum Egmore", ["history"], 15, 2, "Bronze gallery and archaeology collections."),
            ("DakshinaChitra", ["culture"], 250, 3, "Living museum of South Indian homes and crafts."),
            ("Mylapore Food Walk", ["food"], 300, 2, "Filter coffee, idli and sundal."),
        ],
        "food": "Idli, dosa, filter coffee and meals on banana leaf.",
        "safety": "Northeast monsoon brings heavy rain Oct-Dec.",
    },
}

AIRLINES = [("IndiGo", "6E"), ("Air India", "AI"), ("Akasa Air", "QP"), ("SpiceJet", "SG"), ("Air India Express", "IX")]

HOTEL_BRANDS = {
    "budget": ["Treebo", "FabHotel", "Zostel", "OYO Townhouse"],
    "mid": ["Lemon Tree", "Ginger", "Holiday Inn Express", "Fortune"],
    "luxury": ["Taj", "ITC", "Oberoi", "Marriott"],
}
HOTEL_BASE_PRICE = {"budget": 1500, "mid": 3800, "luxury": 11000}


def find_city(name: str) -> str | None:
    """Case-insensitive lookup; returns the canonical city name."""
    key = (name or "").strip().lower()
    aliases = {"bangalore": "Bengaluru", "bombay": "Mumbai", "madras": "Chennai", "cochin": "Kochi",
               "banaras": "Varanasi", "benares": "Varanasi", "new delhi": "Delhi"}
    if key in aliases:
        return aliases[key]
    for city in CITIES:
        if city.lower() == key:
            return city
    return None
