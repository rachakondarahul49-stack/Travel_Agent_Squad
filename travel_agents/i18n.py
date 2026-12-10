"""Reply languages for the chat.

The user picks a language (English, Hindi or Telugu). Fixed chat messages are
translated here, so they work without Gemini. The orchestrator's plan summary
is rewritten by Gemini in that language (see ``graph.respond``); without a
Gemini key it stays in English. Place names, numbers and the dashboard labels
stay as they are.
"""
from __future__ import annotations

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
        "English": "I updated your plan for {where}, keeping everything else the same.",
        "Hindi": "मैंने {where} की आपकी योजना बदल दी है, बाकी सब पहले जैसा है।",
        "Telugu": "{where} కోసం మీ ప్లాన్‌ను మార్చాను, మిగతావన్నీ అలాగే ఉన్నాయి.",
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
        "Hindi": "यात्रा विकल्प, होटल और दिन-वार योजना देखें, फिर **Approve & book** दबाएँ "
                 "(या *approve* / *reject* लिखें)। कुछ बदलना हो तो बस लिखें, जैसे *make it 3 days*।",
        "Telugu": "ప్రయాణ ఎంపికలు, హోటల్ మరియు రోజువారీ ప్లాన్ చూసి, **Approve & book** నొక్కండి "
                  "(లేదా *approve* / *reject* అని టైప్ చేయండి). ఏదైనా మార్చాలంటే చెప్పండి, ఉదా. *make it 3 days*.",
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
