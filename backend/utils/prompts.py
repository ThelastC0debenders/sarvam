"""Short messages for customers. Have native speakers review these before real use."""

from models import Language

HI, TA, EN, TE, KN, ML = (
    Language.HINDI,
    Language.TAMIL,
    Language.ENGLISH,
    Language.TELUGU,
    Language.KANNADA,
    Language.MALAYALAM,
)

# Added to calls and messages after dark, and asked when no lit landmark was given.
NIGHT_HINTS = {
    EN: "It is dark now, so please mention something lit, like an ATM board, a street light or a neon sign.",
    HI: "अभी अंधेरा है, इसलिए कोई रोशनी वाली चीज़ भी बताइए, जैसे एटीएम का बोर्ड, स्ट्रीट लाइट या चमकता साइनबोर्ड।",
    TA: "இப்போது இருட்டாக இருக்கிறது. ஏடிஎம் போர்டு, தெரு விளக்கு, ஒளிரும் பலகை போன்ற வெளிச்சமான அடையாளத்தையும் சொல்லுங்கள்.",
    TE: "ఇప్పుడు చీకటిగా ఉంది. ఏటీఎం బోర్డు, వీధి దీపం, వెలిగే బోర్డు లాంటి వెలుతురు ఉన్న గుర్తు కూడా చెప్పండి.",
    KN: "ಈಗ ಕತ್ತಲಾಗಿದೆ. ಎಟಿಎಂ ಬೋರ್ಡ್, ಬೀದಿ ದೀಪ ಅಥವಾ ಹೊಳೆಯುವ ಬೋರ್ಡ್‌ನಂತಹ ಬೆಳಕಿರುವ ಗುರುತನ್ನೂ ಹೇಳಿ.",
    ML: "ഇപ്പോൾ ഇരുട്ടാണ്. എടിഎം ബോർഡ്, തെരുവുവിളക്ക്, തിളങ്ങുന്ന ബോർഡ് പോലെ വെളിച്ചമുള്ള ഒരു അടയാളം കൂടി പറയൂ.",
}

# Asked in mock mode when a noisy recording loses the end of the route.
NOISY_QUESTIONS = {
    EN: "There was noise in the background. Please repeat only the last part, near your door.",
    HI: "पीछे शोर था। कृपया सिर्फ़ आख़िरी हिस्सा, घर के पास का रास्ता, दोबारा बताइए।",
    TA: "பின்னணியில் சத்தமாக இருந்தது. வீட்டுக்கு அருகிலுள்ள கடைசிப் பகுதியை மட்டும் மறுபடியும் சொல்லுங்கள்.",
    TE: "వెనుక శబ్దం ఉంది. ఇంటి దగ్గరి చివరి భాగం మాత్రమే మళ్ళీ చెప్పండి.",
    KN: "ಹಿನ್ನೆಲೆಯಲ್ಲಿ ಶಬ್ದವಿತ್ತು. ಮನೆ ಹತ್ತಿರದ ಕೊನೆಯ ಭಾಗವನ್ನು ಮಾತ್ರ ಮತ್ತೊಮ್ಮೆ ಹೇಳಿ.",
    ML: "പശ്ചാത്തലത്തിൽ ശബ്ദമുണ്ടായിരുന്നു. വീടിനടുത്തുള്ള അവസാന ഭാഗം മാത്രം വീണ്ടും പറയൂ.",
}

VOICE_NOTE_PROMPTS = {
    EN: "Hello {name}, this is GaliGuide about your delivery. Please reply with a voice note under 30 seconds: where the rider should start, where to turn, and what your gate looks like.",
    HI: "नमस्ते {name}, आपकी डिलीवरी के लिए GaliGuide से संदेश है। कृपया 30 सेकंड से छोटा वॉइस नोट भेजें: राइडर कहाँ से चले, कहाँ मुड़े, और आपका गेट कैसा दिखता है।",
    TA: "வணக்கம் {name}, உங்கள் டெலிவரி பற்றி GaliGuide செய்தி. 30 வினாடிக்குள் ஒரு குரல் பதிவு அனுப்புங்கள்: எங்கிருந்து தொடங்க வேண்டும், எங்கு திரும்ப வேண்டும், உங்கள் கேட் எப்படி இருக்கும்.",
    TE: "నమస్తే {name}, మీ డెలివరీ గురించి GaliGuide సందేశం. దయచేసి 30 సెకన్లలోపు వాయిస్ నోట్ పంపండి: రైడర్ ఎక్కడ మొదలుపెట్టాలి, ఎక్కడ తిరగాలి, మీ గేటు ఎలా ఉంటుంది.",
    KN: "ನಮಸ್ಕಾರ {name}, ನಿಮ್ಮ ಡೆಲಿವರಿ ಬಗ್ಗೆ GaliGuide ಸಂದೇಶ. ದಯವಿಟ್ಟು 30 ಸೆಕೆಂಡಿನೊಳಗಿನ ವಾಯ್ಸ್ ನೋಟ್ ಕಳುಹಿಸಿ: ರೈಡರ್ ಎಲ್ಲಿಂದ ಹೊರಡಬೇಕು, ಎಲ್ಲಿ ತಿರುಗಬೇಕು, ನಿಮ್ಮ ಗೇಟ್ ಹೇಗಿದೆ.",
    ML: "നമസ്കാരം {name}, നിങ്ങളുടെ ഡെലിവറിയെക്കുറിച്ച് GaliGuide സന്ദേശം. ദയവായി 30 സെക്കൻഡിൽ താഴെയുള്ള ഒരു വോയ്സ് നോട്ട് അയയ്ക്കൂ: റൈഡർ എവിടെ നിന്ന് തുടങ്ങണം, എവിടെ തിരിയണം, നിങ്ങളുടെ ഗേറ്റ് എങ്ങനെയിരിക്കും.",
}
