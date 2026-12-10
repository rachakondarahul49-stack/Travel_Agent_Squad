"""Reply languages for the chat.

The user picks a language (English, Hindi or Telugu). Fixed chat messages are
translated here, so they work without Gemini. The orchestrator's plan summary
is rewritten by Gemini in that language (see ``graph.respond``); without a
Gemini key it stays in English. Place names, numbers and the dashboard labels
stay as they are.
"""
from __future__ import annotations

import json

LANGUAGES = ("English", "Hindi", "Telugu")
DEFAULT = "English"

# Native names, shown in the language picker.
NATIVE = {"English": "English", "Hindi": "हिन्दी (Hindi)", "Telugu": "తెలుగు (Telugu)"}

_TEXT: dict[str, dict[str, str]] = {
    "origin": {
        "English": "Which city are you travelling from?",
        "Hindi": "आप किस शहर से यात्रा कर रहे हैं?",
        "Telugu": "మీరు ఏ నగరం నుండి ప్రయాణిస్తున్నారు?",
    },
    "destination": {
        "English": "Where would you like to go?",
        "Hindi": "आप कहाँ जाना चाहेंगे?",
        "Telugu": "మీరు ఎక్కడికి వెళ్లాలనుకుంటున్నారు?",
    },
    "start_date": {
        "English": "When do you want to start the trip (for example 10 Jan)?",
        "Hindi": "आप यात्रा कब शुरू करना चाहते हैं (जैसे 10 Jan)?",
        "Telugu": "మీ ప్రయాణం ఎప్పుడు మొదలుపెట్టాలనుకుంటున్నారు (ఉదాహరణకు 10 Jan)?",
    },
    "ready": {
        "English": "Your plan for {where} is ready. 🎉",
        "Hindi": "{where} के लिए आपकी योजना तैयार है। 🎉",
        "Telugu": "{where} కోసం మీ ప్లాన్ సిద్ధంగా ఉంది. 🎉",
    },
    "updated": {
        "English": "I updated your plan for {where} and kept everything else the same.",
        "Hindi": "मैंने {where} की आपकी योजना बदल दी है, बाकी सब पहले जैसा है।",
        "Telugu": "{where} కోసం మీ ప్లాన్‌ను మార్చాను, మిగతావన్నీ అలాగే ఉన్నాయి.",
    },
    "changed": {
        "English": "Changed: {what}.",
        "Hindi": "बदलाव: {what}।",
        "Telugu": "మార్పులు: {what}.",
    },
    "total": {
        "English": "Estimated total: **{total}**",
        "Hindi": "अनुमानित कुल खर्च: **{total}**",
        "Telugu": "అంచనా మొత్తం ఖర్చు: **{total}**",
    },
    "within": {
        "English": ", within budget with {diff} to spare.",
        "Hindi": ", बजट के अंदर, {diff} बचेंगे।",
        "Telugu": ", బడ్జెట్‌లోనే ఉంది, {diff} మిగులుతుంది.",
    },
    "over": {
        "English": ", which is {diff} over budget.",
        "Hindi": ", जो बजट से {diff} ज़्यादा है।",
        "Telugu": ", ఇది బడ్జెట్ కంటే {diff} ఎక్కువ.",
    },
    "review": {
        "English": "Have a look at the travel options, hotel and day-by-day plan, then press **Approve & book** "
                   "(or type *approve* / *reject*). To change something, just say so, e.g. *make it 3 days*.",
        "Hindi": "यात्रा विकल्प, होटल और दिन-वार योजना देखें, फिर **मंज़ूर करें और बुक करें** दबाएँ "
                 "(या *approve* / *reject* लिखें)। कुछ बदलना हो तो बस लिखें, जैसे *make it 3 days*।",
        "Telugu": "ప్రయాణ ఎంపికలు, హోటల్ మరియు రోజువారీ ప్లాన్ చూసి, **ఆమోదించి బుక్ చేయండి** నొక్కండి "
                  "(లేదా *approve* / *reject* అని టైప్ చేయండి). ఏదైనా మార్చాలంటే చెప్పండి, ఉదా. *make it 3 days*.",
    },
    "no_change": {
        "English": "I couldn't tell what to change. You can change the cities, dates, number of days, travelers, budget, "
                   "food, hotel (cheaper, luxury or by name), pace, interests or how you travel, e.g. *make it 3 days*, "
                   "*veg food*, *go by train*, *add beaches*.",
        "Hindi": "मैं समझ नहीं पाया कि क्या बदलना है। आप शहर, तारीखें, दिनों की संख्या, यात्री, बजट, खाना, होटल, गति, "
                 "रुचियाँ या यात्रा का तरीका बदल सकते हैं, जैसे *make it 3 days*, *veg food*, *go by train*, *add beaches*।",
        "Telugu": "ఏమి మార్చాలో నాకు అర్థం కాలేదు. మీరు నగరాలు, తేదీలు, రోజుల సంఖ్య, ప్రయాణికులు, బడ్జెట్, ఆహారం, హోటల్, వేగం, "
                  "ఆసక్తులు లేదా ప్రయాణ విధానం మార్చవచ్చు, ఉదా. *make it 3 days*, *veg food*, *go by train*, *add beaches*.",
    },
    "booked": {
        "English": "Done! Your trip is booked.",
        "Hindi": "हो गया! आपकी यात्रा बुक हो गई।",
        "Telugu": "పూర్తయింది! మీ ట్రిప్ బుక్ అయింది.",
    },
    "cancelled": {
        "English": "Done! I cancelled the booking.",
        "Hindi": "ठीक है, मैंने बुकिंग रद्द कर दी।",
        "Telugu": "సరే, బుకింగ్ రద్దు చేశాను.",
    },
}


def normalize(language: str | None) -> str:
    """'hindi', 'हिन्दी (Hindi)' or 'Hindi' -> 'Hindi'; anything unknown -> English."""
    value = (language or "").strip().lower()
    for name in LANGUAGES:
        if value == name.lower() or value == NATIVE[name].lower() or name.lower() in value:
            return name
    return DEFAULT


def t(key: str, language: str | None = None, **values) -> str:
    """Translated fixed text; falls back to English."""
    texts = _TEXT.get(key)
    if texts is None:
        return key
    return texts.get(normalize(language), texts[DEFAULT]).format(**values)


def question(missing_field: str, language: str | None = None) -> str:
    """The question to ask for a missing trip field (or the field/error text itself)."""
    return t(missing_field, language) if missing_field in ("origin", "destination", "start_date") else missing_field


# --------------------------------------------------------------------------
# The whole screen: fixed labels (below) and plan text (Gemini, cached)
# --------------------------------------------------------------------------
# English label -> (Hindi, Telugu). Labels may hold {placeholders}.
UI: dict[str, tuple[str, str]] = {
    # status badges
    "Ready to plan": ("योजना के लिए तैयार", "ప్లాన్ చేయడానికి సిద్ధం"),
    "Agents working": ("एजेंट काम कर रहे हैं", "ఏజెంట్లు పని చేస్తున్నారు"),
    "Need a few details": ("कुछ जानकारी चाहिए", "కొన్ని వివరాలు కావాలి"),
    "Awaiting your approval": ("आपकी मंज़ूरी का इंतज़ार", "మీ ఆమోదం కోసం వేచి ఉంది"),
    "Booked": ("बुक हो गया", "బుక్ అయింది"),
    "Booking cancelled": ("बुकिंग रद्द", "బుకింగ్ రద్దు"),
    "Plan ready": ("योजना तैयार", "ప్లాన్ సిద్ధం"),
    "Something went wrong": ("कुछ गड़बड़ हुई", "ఏదో తప్పు జరిగింది"),
    # agents
    "Preferences": ("पसंद", "ఇష్టాలు"),
    "Flights": ("उड़ानें", "విమానాలు"),
    "Train & bus compare": ("ट्रेन और बस तुलना", "రైలు & బస్సు పోలిక"),
    "Hotels": ("होटल", "హోటళ్లు"),
    "Weather & local info": ("मौसम और स्थानीय जानकारी", "వాతావరణం & స్థానిక సమాచారం"),
    "Itinerary (RAG)": ("यात्रा कार्यक्रम (RAG)", "ప్రయాణ ప్రణాళిక (RAG)"),
    "Budget": ("बजट", "బడ్జెట్"),
    "sim": ("नकली", "నమూనా"),
    # empty state
    "Your trip plan will appear here": ("आपकी यात्रा योजना यहाँ दिखेगी", "మీ ట్రిప్ ప్లాన్ ఇక్కడ కనిపిస్తుంది"),
    "Describe a trip in the chat or fill in the form. Seven agents work on it in turn, then the plan stops and waits for you before anything is booked.": (
        "चैट में यात्रा बताइए या फ़ॉर्म भरिए। सात एजेंट बारी-बारी से काम करते हैं, फिर कुछ भी बुक करने से पहले योजना आपका इंतज़ार करती है।",
        "చాట్‌లో ట్రిప్ గురించి చెప్పండి లేదా ఫారం నింపండి. ఏడు ఏజెంట్లు వరుసగా పని చేస్తారు, ఏదైనా బుక్ చేసే ముందు ప్లాన్ మీ కోసం ఆగుతుంది."),
    "You approve": ("आप मंज़ूरी देते हैं", "మీరు ఆమోదిస్తారు"),
    # trip summary
    "Dates": ("तारीखें", "తేదీలు"),
    "Length": ("अवधि", "వ్యవధి"),
    "{n} day": ("{n} दिन", "{n} రోజు"),
    "{n} days": ("{n} दिन", "{n} రోజులు"),
    "Travelers": ("यात्री", "ప్రయాణికులు"),
    "Estimated total": ("अनुमानित कुल", "అంచనా మొత్తం"),
    "of {x} budget": ("{x} बजट में से", "{x} బడ్జెట్‌లో"),
    # travel
    "Flight": ("उड़ान", "విమానం"),
    "Train": ("ट्रेन", "రైలు"),
    "Bus": ("बस", "బస్సు"),
    "Travel": ("यात्रा", "ప్రయాణం"),
    "Best pick": ("सबसे अच्छा", "ఉత్తమ ఎంపిక"),
    "Your pick": ("आपकी पसंद", "మీ ఎంపిక"),
    "per person, one way · {n} traveler(s)": ("प्रति व्यक्ति, एक तरफ़ · {n} यात्री", "ఒక్కరికి, ఒక వైపు · {n} ప్రయాణికులు"),
    "Best by mode": ("हर साधन में सबसे अच्छा", "ప్రతి విధానంలో ఉత్తమం"),
    "On board": ("सफ़र का समय", "ప్రయాణ సమయం"),
    "Door to door": ("घर से मंज़िल तक", "ఇంటి నుండి గమ్యం వరకు"),
    "Fare pp": ("किराया प्रति व्यक्ति", "ఒక్కరికి ఛార్జీ"),
    "✓ Picked": ("✓ चुना गया", "✓ ఎంచుకున్నారు"),
    "Pick": ("चुनें", "ఎంచుకోండి"),
    "★ Recommended": ("★ सुझाया गया", "★ సిఫార్సు"),
    "Other ways to travel": ("यात्रा के दूसरे विकल्प", "ఇతర ప్రయాణ మార్గాలు"),
    "Getting there": ("वहाँ पहुँचना", "అక్కడికి చేరుకోవడం"),
    "No flights, trains or buses were found for this route.": (
        "इस रास्ते पर कोई उड़ान, ट्रेन या बस नहीं मिली।", "ఈ మార్గంలో విమానాలు, రైళ్లు లేదా బస్సులు దొరకలేదు."),
    "No flight options were found for this route.": ("इस रास्ते पर कोई उड़ान नहीं मिली।", "ఈ మార్గంలో విమానాలు దొరకలేదు."),
    "Non-stop": ("बिना रुके", "నాన్-స్టాప్"),
    "{n} stop": ("{n} स्टॉप", "{n} స్టాప్"),
    "Other options": ("दूसरे विकल्प", "ఇతర ఎంపికలు"),
    # hotel
    "Hotel": ("होटल", "హోటల్"),
    "Best match": ("सबसे उपयुक्त", "ఉత్తమ సరిపోలిక"),
    "per night · {n} night(s)": ("प्रति रात · {n} रात", "ఒక రాత్రికి · {n} రాత్రులు"),
    "No hotels matched your preferences.": ("आपकी पसंद का कोई होटल नहीं मिला।", "మీ ఇష్టాలకు సరిపడే హోటల్ దొరకలేదు."),
    "Plan with this option instead": ("इसके साथ योजना बनाएँ", "దీనితో ప్లాన్ చేయండి"),
    # alerts / itinerary
    "Weather": ("मौसम", "వాతావరణం"),
    "Visa": ("वीज़ा", "వీసా"),
    "Safety": ("सुरक्षा", "భద్రత"),
    "Food": ("खाना", "ఆహారం"),
    "Info": ("जानकारी", "సమాచారం"),
    "Day-by-day itinerary": ("दिन-वार कार्यक्रम", "రోజువారీ ప్రణాళిక"),
    "Day {n}": ("दिन {n}", "రోజు {n}"),
    "Free time to explore": ("घूमने का खाली समय", "చుట్టూ తిరగడానికి ఖాళీ సమయం"),
    "{x} pp": ("{x} प्रति व्यक्ति", "{x} ఒక్కరికి"),
    # budget
    "Cost breakdown": ("खर्च का ब्योरा", "ఖర్చుల వివరాలు"),
    "Train tickets": ("ट्रेन टिकट", "రైలు టికెట్లు"),
    "Bus tickets": ("बस टिकट", "బస్సు టికెట్లు"),
    "Activities": ("गतिविधियाँ", "కార్యకలాపాలు"),
    "Food & local travel": ("खाना और स्थानीय यात्रा", "ఆహారం & స్థానిక ప్రయాణం"),
    "Within budget · {x} to spare": ("बजट के अंदर · {x} बचे", "బడ్జెట్‌లోనే · {x} మిగులు"),
    "Over budget by {x}": ("बजट से {x} ज़्यादा", "బడ్జెట్ కంటే {x} ఎక్కువ"),
    "Ways to save": ("बचत के तरीके", "ఆదా చేసే మార్గాలు"),
    "Orchestrator summary (plain text)": ("सारांश (सादा पाठ)", "సారాంశం (సాధారణ పాఠ్యం)"),
    # booking
    "You're all set!": ("सब तैयार है!", "అంతా సిద్ధం!"),
    "Booking reference": ("बुकिंग संदर्भ", "బుకింగ్ రిఫరెన్స్"),
    "Status": ("स्थिति", "స్థితి"),
    "This is a demo booking: no payment was taken and no real ticket was issued.": (
        "यह डेमो बुकिंग है: कोई भुगतान नहीं लिया गया और कोई असली टिकट जारी नहीं हुआ।",
        "ఇది డెమో బుకింగ్: డబ్బు తీసుకోలేదు, నిజమైన టికెట్ ఇవ్వలేదు."),
    "Nothing was booked. Change the details and plan again whenever you like.": (
        "कुछ भी बुक नहीं हुआ। जब चाहें जानकारी बदलकर फिर से योजना बनाइए।",
        "ఏదీ బుక్ కాలేదు. ఎప్పుడైనా వివరాలు మార్చి మళ్ళీ ప్లాన్ చేయండి."),
    "No bookings yet": ("अभी कोई बुकिंग नहीं", "ఇంకా బుకింగ్‌లు లేవు"),
    "Trips you approve and book show up here, so you can find them later.": (
        "आप जो यात्राएँ मंज़ूर करके बुक करते हैं, वे यहाँ दिखती हैं।", "మీరు ఆమోదించి బుక్ చేసిన ట్రిప్‌లు ఇక్కడ కనిపిస్తాయి."),
    "Your bookings ({n})": ("आपकी बुकिंग ({n})", "మీ బుకింగ్‌లు ({n})"),
    "{n} traveler(s)": ("{n} यात्री", "{n} ప్రయాణికులు"),
    "Ref": ("संदर्भ", "రిఫ."),
    "Demo bookings: no payment was taken and no real tickets were issued.": (
        "डेमो बुकिंग: कोई भुगतान नहीं लिया गया और कोई असली टिकट जारी नहीं हुआ।",
        "డెమో బుకింగ్‌లు: డబ్బు తీసుకోలేదు, నిజమైన టికెట్లు ఇవ్వలేదు."),
    # page and controls
    "Plan a trip within India. Seven agents compare flights, trains and buses, pick a hotel, check the weather and build a day-by-day plan with a budget. Nothing is booked until you approve it.": (
        "भारत में यात्रा की योजना बनाइए। सात एजेंट उड़ान, ट्रेन और बस की तुलना करते हैं, होटल चुनते हैं, मौसम देखते हैं और बजट के साथ दिन-वार योजना बनाते हैं। आपकी मंज़ूरी के बिना कुछ भी बुक नहीं होता।",
        "భారతదేశంలో ట్రిప్ ప్లాన్ చేయండి. ఏడు ఏజెంట్లు విమానాలు, రైళ్లు, బస్సులు పోల్చి, హోటల్ ఎంచుకుని, వాతావరణం చూసి, బడ్జెట్‌తో రోజువారీ ప్లాన్ తయారు చేస్తారు. మీరు ఆమోదించే వరకు ఏదీ బుక్ కాదు."),
    "**Where to next?**<br>Tell me where you're going, when, for how long, how many people and your budget. I'll ask if anything is missing.": (
        "**अगली यात्रा कहाँ?**<br>बताइए कहाँ जा रहे हैं, कब, कितने दिन, कितने लोग और आपका बजट। कुछ छूटा तो मैं पूछ लूँगा।",
        "**తర్వాత ఎక్కడికి?**<br>ఎక్కడికి, ఎప్పుడు, ఎన్ని రోజులు, ఎంతమంది, మీ బడ్జెట్ ఎంత అనేది చెప్పండి. ఏదైనా తక్కువైతే నేను అడుగుతాను."),
    "Try an example": ("उदाहरण आज़माएँ", "ఒక ఉదాహరణ ప్రయత్నించండి"),
    "Translating…": ("अनुवाद हो रहा है…", "అనువదిస్తోంది…"),
    "Reply language": ("भाषा", "భాష"),
    "💬 Chat": ("💬 चैट", "💬 చాట్"),
    "📝 Form": ("📝 फ़ॉर्म", "📝 ఫారం"),
    "🧳 My bookings": ("🧳 मेरी बुकिंग", "🧳 నా బుకింగ్‌లు"),
    "Where, when, how long, who and budget…": ("कहाँ, कब, कितने दिन, कौन और बजट…", "ఎక్కడికి, ఎప్పుడు, ఎన్ని రోజులు, ఎవరు, బడ్జెట్…"),
    "Send": ("भेजें", "పంపండి"),
    "From": ("कहाँ से", "ఎక్కడి నుండి"),
    "To": ("कहाँ तक", "ఎక్కడికి"),
    "Start date": ("शुरू की तारीख", "ప్రారంభ తేదీ"),
    "End date": ("आख़िरी तारीख", "చివరి తేదీ"),
    "Total budget (₹)": ("कुल बजट (₹)", "మొత్తం బడ్జెట్ (₹)"),
    "Plan my trip": ("मेरी यात्रा की योजना बनाएँ", "నా ట్రిప్ ప్లాన్ చేయండి"),
    "Refresh": ("रीफ़्रेश", "రిఫ్రెష్"),
    "Start over": ("फिर से शुरू करें", "మళ్ళీ మొదలుపెట్టండి"),
    "Your trip": ("आपकी यात्रा", "మీ ట్రిప్"),
    "Review before booking": ("बुक करने से पहले देखें", "బుక్ చేసే ముందు చూడండి"),
    "All agents have finished. Booking is the only step that commits anything, so it waits for you. Check the plan below, then approve or reject it.": (
        "सभी एजेंट काम पूरा कर चुके हैं। बुकिंग ही एकमात्र पक्का कदम है, इसलिए वह आपका इंतज़ार करती है। नीचे योजना देखें, फिर मंज़ूर या अस्वीकार करें।",
        "అన్ని ఏజెంట్లు పని పూర్తి చేశారు. బుకింగ్ మాత్రమే నిజంగా ఖరారు చేసే దశ, అందుకే అది మీ కోసం ఆగుతుంది. కింద ప్లాన్ చూసి, ఆమోదించండి లేదా తిరస్కరించండి."),
    "Approve & book": ("मंज़ूर करें और बुक करें", "ఆమోదించి బుక్ చేయండి"),
    "Reject": ("अस्वीकार करें", "తిరస్కరించండి"),
    "Signed in as": ("साइन इन:", "సైన్ ఇన్:"),
    "Sign out": ("साइन आउट", "సైన్ అవుట్"),
    "Flights, trains, buses and hotels use simulated data · Weather from Open-Meteo · REST API at": (
        "उड़ान, ट्रेन, बस और होटल नकली डेटा हैं · मौसम Open-Meteo से · REST API:",
        "విమానాలు, రైళ్లు, బస్సులు, హోటళ్లు నమూనా డేటా · వాతావరణం Open-Meteo నుండి · REST API:"),
}

_COLUMN = {"Hindi": 0, "Telugu": 1}

import contextvars  # noqa: E402
from contextlib import contextmanager  # noqa: E402

_current: contextvars.ContextVar[str] = contextvars.ContextVar("tt_language", default=DEFAULT)


@contextmanager
def use(language: str | None):
    """Render with this language: ``L`` and ``T`` read it."""
    token = _current.set(normalize(language))
    try:
        yield
    finally:
        _current.reset(token)


def current() -> str:
    return _current.get()


def L(label: str, language: str | None = None, **values) -> str:
    """A fixed screen label in the current (or given) language."""
    lang = normalize(language) if language else _current.get()
    pair = UI.get(label)
    text = pair[_COLUMN[lang]] if pair and lang in _COLUMN else label
    return text.format(**values) if values else text


# Plan text (activities, alerts, tips...) comes from the agents in English. Gemini
# translates it once per language and the answers are cached; without a key it
# stays in English.
_cache: dict[tuple[str, str], str] = {}
_CACHE_MAX = 5000


def translate(texts, language: str | None = None) -> None:
    """Translate any of ``texts`` not yet cached, in one Gemini call. ``T`` then returns them."""
    from pydantic import BaseModel

    from travel_agents import llm

    lang = normalize(language) if language else _current.get()
    todo = list(dict.fromkeys(t for t in texts if t and t.strip() and (lang, t) not in _cache))
    if lang == DEFAULT or not todo or not llm.has_key():
        return

    class Translations(BaseModel):
        items: list[str]

    for start in range(0, len(todo), 60):
        batch = todo[start:start + 60]
        got = llm.generate_json(
            "Translate each string of this JSON list into " + lang
            + ". Return the same number of items in the same order.\n" + json.dumps(batch, ensure_ascii=False),
            Translations,
            system=f"You translate travel app text into {lang}, in its own script. Keep place names, hotel, "
                   "train and flight names and numbers, prices (₹), times and dates exactly as they are.",
            max_output_tokens=8000,
        )
        if got is None or len(got.items) != len(batch):
            continue
        if len(_cache) > _CACHE_MAX:
            _cache.clear()
        for src, dst in zip(batch, got.items):
            _cache[(lang, src)] = dst.strip() or src


def T(text: str, language: str | None = None) -> str:
    """Plan text in the current language when a translation is cached, else as it is."""
    lang = normalize(language) if language else _current.get()
    return text if lang == DEFAULT else _cache.get((lang, text), text)


def original(text: str) -> str:
    """The English text that ``text`` was translated from (``text`` itself when unknown)."""
    for (_, src), dst in _cache.items():
        if dst == text:
            return src
    return text
