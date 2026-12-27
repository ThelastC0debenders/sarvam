"""Demo scenarios plus the small vocabulary the mock LLM and translator share.

The regional-language strings are demo copy: have native speakers review them before
real riders hear them. Live mode uses only SCENARIOS and the AGENT_ strings from here,
plus LANDMARKS and COLOURS to tell everyday words from names.
"""

from models import CueAction, Language, Scenario, SessionCreate

HI, TA, EN, TE, KN, ML = (
    Language.HINDI,
    Language.TAMIL,
    Language.ENGLISH,
    Language.TELUGU,
    Language.KANNADA,
    Language.MALAYALAM,
)

SCENARIOS = [
    Scenario(
        id="hinglish-apartment",
        title="Hinglish apartment",
        description="Noida apartment, Hindi customer, Tamil-speaking rider",
        session=SessionCreate(
            order_id="GG-1042",
            customer_name="Priya Sharma",
            customer_phone="+91 90000 00001",
            customer_language=HI,
            rider_name="Murugan",
            rider_language=TA,
            raw_address="Flat 302, Shanti Apartments, Sector 62, Noida",
        ),
        transcript=(
            "Haan bhaiya, main road se andar aao, pehle ek laal gate dikhega, wahan se left lena. "
            "Phir seedha chalte raho mandir ke aage tak. "
            "Uske baad medical store ke bilkul saamne wali building hai, third floor."
        ),
    ),
    Scenario(
        id="tanglish-lane",
        title="Tanglish narrow lane",
        description="T. Nagar lane, Tamil customer, Hindi-speaking rider",
        session=SessionCreate(
            order_id="GG-1043",
            customer_name="Karthik Raman",
            customer_phone="+91 90000 00002",
            customer_language=TA,
            rider_name="Ramesh Yadav",
            rider_language=HI,
            raw_address="Old No 14, 2nd Cross Lane, near Usman Road, T. Nagar, Chennai",
        ),
        transcript=(
            "Anna, main road-la irundhu ulla vaanga, oru pachai color water tank theriyum, "
            "adhukku pakkathula right edunga. Appuram nera vandhu tea kadai thaandi vaanga. "
            "Kadaisila pillaiyar kovil ethirla yellow gate, adhu dhaan enga veedu."
        ),
    ),
    Scenario(
        id="english-society",
        title="English gated society",
        description="Whitefield society, English customer, Kannada-speaking rider",
        session=SessionCreate(
            order_id="GG-1044",
            customer_name="Ananya Rao",
            customer_phone="+91 90000 00003",
            customer_language=EN,
            rider_name="Manjunath",
            rider_language=KN,
            raw_address="B-1104, Palm Grove Residency, Whitefield, Bengaluru",
        ),
        transcript=(
            "Come to the main security cabin and turn right. Go straight past the clubhouse, "
            "then you will see a white fountain. Our tower is right behind the fountain, B block."
        ),
    ),
    Scenario(
        id="no-answer",
        title="Customer does not answer",
        description="Two missed calls, then a voice note request",
        session=SessionCreate(
            order_id="GG-1048",
            customer_name="Farah Khan",
            customer_phone="+91 90000 00009",
            customer_language=HI,
            rider_name="Selvam",
            rider_language=TA,
            raw_address="Flat 11, Sunrise Towers, Sector 50, Noida",
        ),
        transcript=(
            "Bus stop se seedha aao. Phir medical store se left lena. "
            "Uske baad petrol pump ke saamne ruk jana."
        ),
        dial=True,
    ),
    Scenario(
        id="vague-directions",
        title="Vague directions",
        description="No usable landmarks, so the fallback flag is raised",
        session=SessionCreate(
            order_id="GG-1045",
            customer_name="Rohit Verma",
            customer_phone="+91 90000 00004",
            customer_language=HI,
            rider_name="Suresh",
            rider_language=TE,
            raw_address="Gali No 5, Laxmi Nagar, Delhi",
        ),
        transcript=(
            "Bhaiya aap bas aa jao, wahi paas mein hai, sabko pata hai. "
            "Pahunch ke phone kar dena."
        ),
    ),
]

# The mock never answers calls to this number, written as services.contact normalises it.
UNREACHABLE_PHONE = "+919000000009"

# What the mock STT "hears" for an uploaded file, by customer language.
STT_SAMPLES = {
    HI: SCENARIOS[0].transcript,
    TA: SCENARIOS[1].transcript,
    EN: SCENARIOS[2].transcript,
    TE: (
        "Anna, main road nunchi lopaliki vachi petrol bunk daggara left teesukondi. "
        "Tarvata school daati straight ga vellandi. Chivariki blue gate pakkana aagandi."
    ),
    KN: (
        "Anna, main road inda olage banni, bus stop hattira right thagolli. "
        "Aamele bakery daati nera banni. Kone-ge devasthana edurige nilsi."
    ),
    ML: (
        "Chetta, main road-il ninnu akathekku varu, ATM-nte aduthu left edukku. "
        "Pinne church kazhinju nere varu. Avasanam hospital-nte ethire aanu veedu."
    ),
}

AGENT_PROMPTS = {
    EN: "Hello {name}, this is GaliGuide about your delivery. Please tell me three things the rider will see on the way to your door.",
    HI: "नमस्ते {name}, मैं आपकी डिलीवरी के लिए GaliGuide से बोल रही हूँ। घर तक के रास्ते में दिखने वाली तीन चीज़ें बताइए।",
    TA: "வணக்கம் {name}, உங்கள் டெலிவரிக்காக GaliGuide பேசுகிறேன். வீட்டுக்கு வரும் வழியில் தெரியும் மூன்று அடையாளங்களைச் சொல்லுங்கள்.",
    TE: "నమస్తే {name}, మీ డెలివరీ కోసం GaliGuide నుండి మాట్లాడుతున్నాను. ఇంటికి వచ్చే దారిలో కనిపించే మూడు గుర్తులు చెప్పండి.",
    KN: "ನಮಸ್ಕಾರ {name}, ನಿಮ್ಮ ಡೆಲಿವರಿಗಾಗಿ GaliGuide ಇಂದ ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ. ಮನೆಗೆ ಬರುವ ದಾರಿಯಲ್ಲಿ ಕಾಣುವ ಮೂರು ಗುರುತುಗಳನ್ನು ಹೇಳಿ.",
    ML: "നമസ്കാരം {name}, നിങ്ങളുടെ ഡെലിവറിക്കായി GaliGuide-ൽ നിന്നാണ്. വീട്ടിലേക്കുള്ള വഴിയിൽ കാണുന്ന മൂന്ന് അടയാളങ്ങൾ പറയൂ.",
}

AGENT_CLOSINGS = {
    EN: "Thank you, I have noted that and will guide the rider.",
    HI: "धन्यवाद, मैंने नोट कर लिया है और राइडर को रास्ता बता दूँगी।",
    TA: "நன்றி, குறித்துக்கொண்டேன். ரைடருக்கு வழி சொல்கிறேன்.",
    TE: "ధన్యవాదాలు, నోట్ చేసుకున్నాను. రైడర్‌కు దారి చెబుతాను.",
    KN: "ಧನ್ಯವಾದ, ಬರೆದುಕೊಂಡಿದ್ದೇನೆ. ರೈಡರ್‌ಗೆ ದಾರಿ ತಿಳಿಸುತ್ತೇನೆ.",
    ML: "നന്ദി, കുറിച്ചെടുത്തു. റൈഡർക്ക് വഴി പറഞ്ഞുകൊടുക്കാം.",
}

CLARIFY_PROMPTS = {
    EN: "Hello {name}, the rider is close but cannot find the {landmark}. Is it easy to see from the road?",
    HI: "नमस्ते {name}, राइडर पास में है पर {landmark} नहीं मिल रहा। क्या यह सड़क से दिखता है?",
    TA: "வணக்கம் {name}, ரைடர் அருகில் இருக்கிறார், ஆனால் {landmark} தெரியவில்லை. அது சாலையிலிருந்து தெரியுமா?",
    TE: "నమస్తే {name}, రైడర్ దగ్గరలో ఉన్నారు, కానీ {landmark} కనిపించడం లేదు. అది రోడ్డు నుండి కనిపిస్తుందా?",
    KN: "ನಮಸ್ಕಾರ {name}, ರೈಡರ್ ಹತ್ತಿರದಲ್ಲಿದ್ದಾರೆ, ಆದರೆ {landmark} ಕಾಣುತ್ತಿಲ್ಲ. ಅದು ರಸ್ತೆಯಿಂದ ಕಾಣುತ್ತದೆಯೇ?",
    ML: "നമസ്കാരം {name}, റൈഡർ അടുത്തുണ്ട്, പക്ഷേ {landmark} കാണുന്നില്ല. അത് റോഡിൽ നിന്ന് കാണാമോ?",
}

# English name -> romanised aliases customers say, and the name in each language.
LANDMARKS = {
    "temple": {
        "aliases": ["mandir", "kovil", "koil", "gudi", "devasthana", "ambalam"],
        HI: "मंदिर", TA: "கோவில்", TE: "గుడి", KN: "ದೇವಸ್ಥಾನ", ML: "അമ്പലം",
    },
    "mosque": {
        "aliases": ["masjid"],
        HI: "मस्जिद", TA: "மசூதி", TE: "మసీదు", KN: "ಮಸೀದಿ", ML: "മസ്ജിദ്",
    },
    "church": {
        "aliases": ["girja ghar"],
        HI: "चर्च", TA: "சர்ச்", TE: "చర్చి", KN: "ಚರ್ಚ್", ML: "പള്ളി",
    },
    "school": {
        "aliases": ["vidyalaya"],
        HI: "स्कूल", TA: "பள்ளிக்கூடம்", TE: "స్కూల్", KN: "ಶಾಲೆ", ML: "സ്കൂൾ",
    },
    "medical shop": {
        "aliases": ["medical store", "medical", "pharmacy", "chemist", "dawai ki dukaan"],
        HI: "मेडिकल स्टोर", TA: "மருந்துக் கடை", TE: "మెడికల్ షాప్", KN: "ಮೆಡಿಕಲ್ ಶಾಪ್", ML: "മെഡിക്കൽ ഷോപ്പ്",
    },
    "tea stall": {
        "aliases": ["tea kadai", "tea shop", "chai ki dukaan", "chai ki dukan", "chai tapri", "chai wala"],
        HI: "चाय स्टॉल", TA: "டீக்கடை", TE: "టీ కొట్టు", KN: "ಟೀ ಅಂಗಡಿ", ML: "ചായക്കട",
    },
    "grocery shop": {
        "aliases": ["kirana store", "kirana", "maligai kadai", "grocery store", "supermarket"],
        HI: "किराना स्टोर", TA: "மளிகைக் கடை", TE: "కిరాణా షాపు", KN: "ದಿನಸಿ ಅಂಗಡಿ", ML: "പലചരക്ക് കട",
    },
    "gate": {
        "aliases": ["darwaza"],
        HI: "गेट", TA: "கேட்", TE: "గేటు", KN: "ಗೇಟ್", ML: "ഗേറ്റ്",
    },
    "water tank": {
        "aliases": ["paani ki tanki", "pani ki tanki", "thanni tank"],
        HI: "वॉटर टैंक", TA: "தண்ணீர் தொட்டி", TE: "వాటర్ ట్యాంక్", KN: "ನೀರಿನ ಟ್ಯಾಂಕ್", ML: "വാട്ടർ ടാങ്ക്",
    },
    "transformer": {
        "aliases": [],
        HI: "ट्रांसफार्मर", TA: "டிரான்ஸ்ஃபார்மர்", TE: "ట్రాన్స్‌ఫార్మర్", KN: "ಟ್ರಾನ್ಸ್‌ಫಾರ್ಮರ್", ML: "ട്രാൻസ്ഫോർമർ",
    },
    "tree": {
        "aliases": ["banyan tree", "peepal tree", "neem tree", "ped", "aalamaram", "maram"],
        HI: "पेड़", TA: "மரம்", TE: "చెట్టు", KN: "ಮರ", ML: "മരം",
    },
    "bus stop": {
        "aliases": ["bus stand", "bus adda"],
        HI: "बस स्टॉप", TA: "பஸ் ஸ்டாப்", TE: "బస్ స్టాప్", KN: "ಬಸ್ ಸ್ಟಾಪ್", ML: "ബസ് സ്റ്റോപ്പ്",
    },
    "petrol pump": {
        "aliases": ["petrol bunk", "fuel station"],
        HI: "पेट्रोल पंप", TA: "பெட்ரோல் பங்க்", TE: "పెట్రోల్ బంక్", KN: "ಪೆಟ್ರೋಲ್ ಬಂಕ್", ML: "പെട്രോൾ പമ്പ്",
    },
    "traffic signal": {
        "aliases": ["signal", "red light"],
        HI: "ट्रैफिक सिग्नल", TA: "சிக்னல்", TE: "ట్రాఫిక్ సిగ్నల్", KN: "ಟ್ರಾಫಿಕ್ ಸಿಗ್ನಲ್", ML: "ട്രാഫിക് സിഗ്നൽ",
    },
    "ATM": {
        "aliases": [],
        HI: "एटीएम", TA: "ஏடிஎம்", TE: "ఏటీఎం", KN: "ಎಟಿಎಂ", ML: "എടിഎം",
    },
    "bank": {
        "aliases": [],
        HI: "बैंक", TA: "வங்கி", TE: "బ్యాంకు", KN: "ಬ್ಯಾಂಕ್", ML: "ബാങ്ക്",
    },
    "hospital": {
        "aliases": ["clinic", "aspatal"],
        HI: "अस्पताल", TA: "மருத்துவமனை", TE: "ఆసుపత్రి", KN: "ಆಸ್ಪತ್ರೆ", ML: "ആശുപത്രി",
    },
    "bakery": {
        "aliases": [],
        HI: "बेकरी", TA: "பேக்கரி", TE: "బేకరీ", KN: "ಬೇಕರಿ", ML: "ബേക്കറി",
    },
    "mobile tower": {
        "aliases": ["cell tower"],
        HI: "मोबाइल टावर", TA: "மொபைல் டவர்", TE: "మొబైల్ టవర్", KN: "ಮೊಬೈಲ್ ಟವರ್", ML: "മൊബൈൽ ടവർ",
    },
    "security cabin": {
        "aliases": ["security gate", "security room", "guard room", "security"],
        HI: "सिक्योरिटी केबिन", TA: "செக்யூரிட்டி கேபின்", TE: "సెక్యూరిటీ క్యాబిన్", KN: "ಸೆಕ್ಯುರಿಟಿ ಕ್ಯಾಬಿನ್", ML: "സെക്യൂരിറ്റി ക്യാബിൻ",
    },
    "clubhouse": {
        "aliases": ["club house"],
        HI: "क्लबहाउस", TA: "கிளப்ஹவுஸ்", TE: "క్లబ్‌హౌస్", KN: "ಕ್ಲಬ್‌ಹೌಸ್", ML: "ക്ലബ്ബ്ഹൗസ്",
    },
    "fountain": {
        "aliases": ["fawara"],
        HI: "फव्वारे", TA: "நீரூற்று", TE: "ఫౌంటెన్", KN: "ಕಾರಂಜಿ", ML: "ഫൗണ്ടൻ",
    },
    "building": {
        "aliases": [],
        HI: "बिल्डिंग", TA: "கட்டிடம்", TE: "బిల్డింగ్", KN: "ಕಟ್ಟಡ", ML: "കെട്ടിടം",
    },
}

# Hindi adjectives agree with the noun; these landmarks are feminine.
HINDI_FEMININE = {"mosque", "bakery", "building"}

COLOURS = {
    "red": {
        "aliases": ["laal", "lal", "sivappu", "erra", "kempu", "chuvanna"],
        HI: "लाल", TA: "சிவப்பு", TE: "ఎరుపు", KN: "ಕೆಂಪು", ML: "ചുവന്ന",
    },
    "blue": {
        "aliases": ["neela", "neeli", "neele", "neela"],
        HI: "नीले", TA: "நீல", TE: "నీలం", KN: "ನೀಲಿ", ML: "നീല",
    },
    "green": {
        "aliases": ["hara", "hari", "hare", "pachai", "pacha", "hasiru"],
        HI: "हरे", TA: "பச்சை", TE: "ఆకుపచ్చ", KN: "ಹಸಿರು", ML: "പച്ച",
    },
    "yellow": {
        "aliases": ["peela", "peeli", "peele", "manjal", "pasupu", "haladi", "manja"],
        HI: "पीले", TA: "மஞ்சள்", TE: "పసుపు", KN: "ಹಳದಿ", ML: "മഞ്ഞ",
    },
    "white": {
        "aliases": ["safed", "vellai", "tella", "bili", "vella"],
        HI: "सफ़ेद", TA: "வெள்ளை", TE: "తెల్ల", KN: "ಬಿಳಿ", ML: "വെള്ള",
    },
    "black": {
        "aliases": ["kaala", "kaali", "kaale", "karuppu", "nalla", "kappu", "karutha"],
        HI: "काले", TA: "கருப்பு", TE: "నల్ల", KN: "ಕಪ್ಪು", ML: "കറുത്ത",
    },
}
HINDI_FEMININE_COLOURS = {"blue": "नीली", "green": "हरी", "yellow": "पीली", "black": "काली"}

# Every cue the mock LLM can emit; the mock translator maps between the columns.
CUE_TEMPLATES = {
    CueAction.LEFT: {
        EN: "Turn left at the {}", HI: "{} से बाएँ मुड़ें", TA: "{} அருகில் இடதுபுறம் திரும்பவும்",
        TE: "{} దగ్గర ఎడమవైపు తిరగండి", KN: "{} ಬಳಿ ಎಡಕ್ಕೆ ತಿರುಗಿ", ML: "{} അടുത്ത് ഇടത്തോട്ട് തിരിയുക",
    },
    CueAction.RIGHT: {
        EN: "Turn right at the {}", HI: "{} से दाएँ मुड़ें", TA: "{} அருகில் வலதுபுறம் திரும்பவும்",
        TE: "{} దగ్గర కుడివైపు తిరగండి", KN: "{} ಬಳಿ ಬಲಕ್ಕೆ ತಿರುಗಿ", ML: "{} അടുത്ത് വലത്തോട്ട് തിരിയുക",
    },
    CueAction.STRAIGHT: {
        EN: "Go straight past the {}", HI: "{} के आगे सीधे जाएँ", TA: "{} தாண்டி நேராகச் செல்லவும்",
        TE: "{} దాటి నేరుగా వెళ్ళండి", KN: "{} ದಾಟಿ ನೇರವಾಗಿ ಹೋಗಿ", ML: "{} കടന്ന് നേരെ പോകുക",
    },
    CueAction.BEHIND: {
        EN: "Go behind the {}", HI: "{} के पीछे जाएँ", TA: "{} பின்னால் செல்லவும்",
        TE: "{} వెనుకకు వెళ్ళండి", KN: "{} ಹಿಂದೆ ಹೋಗಿ", ML: "{} പിന്നിലേക്ക് പോകുക",
    },
    CueAction.OPPOSITE: {
        EN: "Stop opposite the {}", HI: "{} के सामने रुकें", TA: "{} எதிரில் நிறுத்தவும்",
        TE: "{} ఎదురుగా ఆగండి", KN: "{} ಎದುರು ನಿಲ್ಲಿಸಿ", ML: "{} എതിർവശത്ത് നിർത്തുക",
    },
    CueAction.NEAR: {
        EN: "Stop near the {}", HI: "{} के पास रुकें", TA: "{} அருகில் நிறுத்தவும்",
        TE: "{} దగ్గర ఆగండి", KN: "{} ಬಳಿ ನಿಲ್ಲಿಸಿ", ML: "{} അടുത്ത് നിർത്തുക",
    },
    CueAction.FIND: {
        EN: "Look for the {}", HI: "{} को ढूँढें", TA: "{} எங்கே என்று பார்க்கவும்",
        TE: "{} కోసం చూడండి", KN: "{} ಹುಡುಕಿ", ML: "{} നോക്കുക",
    },
}

CLARIFY_TEMPLATE = {
    EN: "Slow down. Look around for the {}", HI: "धीरे चलें। आसपास {} को देखें",
    TA: "மெதுவாகச் செல்லவும். சுற்றிலும் {} பார்க்கவும்", TE: "నెమ్మదిగా వెళ్ళండి. చుట్టూ {} కోసం చూడండి",
    KN: "ನಿಧಾನವಾಗಿ ಹೋಗಿ. ಸುತ್ತಲೂ {} ನೋಡಿ", ML: "പതുക്കെ പോകുക. ചുറ്റും {} നോക്കുക",
}

# Fill the missing slots, last first, when the customer gives fewer than 3 landmarks.
GENERIC_CUES = [
    {
        EN: "Follow the map to the address", HI: "मैप देखकर पते तक जाएँ",
        TA: "மேப் பார்த்து முகவரிக்குச் செல்லவும்", TE: "మ్యాప్ చూసి చిరునామాకు వెళ్ళండి",
        KN: "ಮ್ಯಾಪ್ ನೋಡಿ ವಿಳಾಸಕ್ಕೆ ಹೋಗಿ", ML: "മാപ്പ് നോക്കി വിലാസത്തിലേക്ക് പോകുക",
    },
    {
        EN: "Stop and ask a nearby shopkeeper", HI: "रुककर पास के दुकानदार से पूछें",
        TA: "நிறுத்தி அருகிலுள்ள கடைக்காரரிடம் கேட்கவும்", TE: "ఆగి దగ్గరలోని దుకాణదారుని అడగండి",
        KN: "ನಿಲ್ಲಿಸಿ ಹತ್ತಿರದ ಅಂಗಡಿಯವರನ್ನು ಕೇಳಿ", ML: "നിർത്തി അടുത്തുള്ള കടക്കാരനോട് ചോദിക്കുക",
    },
    {
        EN: "Press need help to call the customer", HI: "ग्राहक को कॉल करने के लिए मदद दबाएँ",
        TA: "வாடிக்கையாளரை அழைக்க உதவி அழுத்தவும்", TE: "కస్టమర్‌కు కాల్ చేయడానికి సహాయం నొక్కండి",
        KN: "ಗ್ರಾಹಕರಿಗೆ ಕರೆ ಮಾಡಲು ಸಹಾಯ ಒತ್ತಿ", ML: "ഉപഭോക്താവിനെ വിളിക്കാൻ സഹായം അമർത്തുക",
    },
]
GENERIC_CLARIFICATION = {
    EN: "Wait safely. Ask the customer to come outside", HI: "सुरक्षित रुकें। ग्राहक को बाहर बुलाएँ",
    TA: "பாதுகாப்பாக நிற்கவும். வாடிக்கையாளரை வெளியே அழைக்கவும்", TE: "సురక్షితంగా ఆగండి. కస్టమర్‌ను బయటకు పిలవండి",
    KN: "ಸುರಕ್ಷಿತವಾಗಿ ನಿಲ್ಲಿ. ಗ್ರಾಹಕರನ್ನು ಹೊರಗೆ ಕರೆಯಿರಿ", ML: "സുരക്ഷിതമായി നിൽക്കുക. ഉപഭോക്താവിനെ പുറത്തേക്ക് വിളിക്കുക",
}


def localise_landmark(name: str, language: Language) -> str:
    """'blue gate' -> 'नीले गेट'. Names outside the vocabulary are returned unchanged."""
    if language == EN:
        return name
    colour, _, noun = name.partition(" ")
    if colour not in COLOURS:
        colour, noun = "", name
    if noun not in LANDMARKS:
        return name
    if not colour:
        return LANDMARKS[noun][language]
    colour_word = COLOURS[colour][language]
    if language == HI and noun in HINDI_FEMININE:
        colour_word = HINDI_FEMININE_COLOURS.get(colour, colour_word)
    return f"{colour_word} {LANDMARKS[noun][language]}"
