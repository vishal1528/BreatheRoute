"""Localized static strings and advisory templates for offline Vayu fallbacks."""

from __future__ import annotations

from app.models.profile import Language

SPEECH_LOCALE_BY_LANG: dict[Language, str] = {
    Language.EN: "en-IN",
    Language.HI: "hi-IN",
    Language.TA: "ta-IN",
    Language.TE: "te-IN",
    Language.MR: "mr-IN",
    Language.ML: "ml-IN",
}

HONEST_AI_FALLBACK_PREFIX_BY_LANG: dict[Language, str] = {
    Language.EN: "Live AI is temporarily unavailable; here is verified offline guidance:",
    Language.HI: "लाइव AI अस्थायी रूप से उपलब्ध नहीं है; यहाँ सत्यापित ऑफ़लाइन सलाह दी जा रही है:",
    Language.TA: "நேரலை AI தற்காலிகமாக கிடைக்கவில்லை; சரிபார்க்கப்பட்ட ஆஃப்லைன் வழிகாட்டுதல் இதோ:",
    Language.TE: "లైవ్ AI తాత్కాలికంగా అందుబాటులో లేదు; ధృవీకరించిన ఆఫ్‌లైన్ సూచనలు ఇవిగో:",
    Language.MR: "लाइव्ह AI तात्पुरते उपलब्ध नाही; येथे प्रमाणित ऑफलाइन मार्गदर्शन दिले आहे:",
    Language.ML: "ലൈവ് AI താൽക്കാലികമായി ലഭ്യമല്ല; സ്ഥിരീകരിച്ച ഓഫ്‌ലൈൻ നിർദ്ദേശങ്ങൾ ഇതാ:",
}

NO_AQI_NOTES_BY_LANG: dict[Language, str] = {
    Language.EN: (
        "I am Vayu, the BreatheRoute guide. There is no verified AQI reading for this location "
        "right now, so I will not guess local air numbers and will share general guidance only."
    ),
    Language.HI: (
        "मैं Vayu हूँ, BreatheRoute गाइड। अभी इस स्थान की सत्यापित AQI रीडिंग उपलब्ध नहीं है, "
        "इसलिए मैं कोई स्थानीय नंबर नहीं बताऊँगा और केवल सामान्य सलाह साझा कर रहा हूँ।"
    ),
    Language.TA: (
        "நான் Vayu, BreatheRoute வழிகாட்டி. இந்த இடத்திற்கான சரிபார்க்கப்பட்ட AQI அளவீடு இப்போது இல்லை, "
        "எனவே உள்ளூர் எண்களை ஊகிக்காமல் பொதுவான வழிகாட்டுதலை மட்டும் பகிர்கிறேன்."
    ),
    Language.TE: (
        "నేను Vayu, BreatheRoute గైడ్‌ను. ఈ ప్రాంతానికి ప్రస్తుతం ధృవీకరించిన AQI రీడింగ్ అందుబాటులో "
        "లేదు, కాబట్టి స్థానిక సంఖ్యలను ఊహించకుండా సాధారణ సూచనలు ఇస్తున్నాను."
    ),
    Language.MR: (
        "मी Vayu आहे, BreatheRoute मार्गदर्शक. या ठिकाणाची पडताळलेली AQI नोंद सध्या उपलब्ध नाही, "
        "त्यामुळे स्थानिक आकडे न सांगता मी फक्त सामान्य सल्ला देत आहे."
    ),
    Language.ML: (
        "ഞാൻ Vayu, BreatheRoute ഗൈഡ്. ഈ സ്ഥലത്തിനായി സ്ഥിരീകരിച്ച AQI റീഡിംഗ് ഇപ്പോൾ ലഭ്യമല്ല, "
        "അതിനാൽ പ്രാദേശിക സംഖ്യകൾ ഊഹിക്കാതെ പൊതുവായ നിർദേശങ്ങൾ മാത്രം നൽകുന്നു."
    ),
}

NO_AQI_TIPS_BY_LANG: dict[Language, tuple[str, str, str, str]] = {
    Language.EN: (
        (
            "For a {sqft} sq ft room, choose at least {cadr} m3/hr CADR (~{ach} ACH). "
            "Pick True HEPA H13 without ozone; closed-room use cuts indoor PM2.5 by ~{exp}%."
        ),
        (
            "Use a certified N95 or FFP2 mask with a bendable nose clip and snug seal. "
            "Proper fit cuts inhaled smog particles by ~{exp}%."
        ),
        (
            "Check a verified local station before outdoor sports; children breathe faster per "
            "kg body weight. Shifting away from traffic peaks cuts exposure by ~{exp}%; see a "
            "doctor if coughing appears."
        ),
        "Close roadside windows during rush hour and wear a snug N95 outdoors if hazy.",
    ),
    Language.HI: (
        (
            "{sqft} sq ft कमरे के लिए कम से कम {cadr} m3/hr CADR (~{ach} ACH) चुनें। बिना ओज़ोन "
            "वाला True HEPA H13 बंद कमरे में PM2.5 को ~{exp}% कम करता है।"
        ),
        (
            "मजबूत नोज़ क्लिप और टाइट फिट वाला प्रमाणित N95 या FFP2 मास्क पहनें। सही फिटिंग "
            "से ~{exp}% कम स्मॉग कण सांस में जाते हैं।"
        ),
        (
            "बाहर खेलने से पहले स्थानीय स्टेशन का AQI जांचें; बच्चे तेज सांस लेते हैं। ट्रैफिक "
            "पीक से बचने पर ~{exp}% कम जोखिम होता है; खांसी हो तो डॉक्टर से मिलें।"
        ),
        "सड़क की भीड़ वाले समय खिड़कियां बंद रखें और धुंध में फिटिंग वाला N95 पहनें।",
    ),
    Language.TA: (
        (
            "{sqft} sq ft அறைக்கு குறைந்தது {cadr} m3/hr CADR (~{ach} ACH) தேர்ந்தெடுக்கவும். "
            "ஓசோன் இல்லாத True HEPA H13 மூடிய அறையில் PM2.5-ஐ ~{exp}% குறைக்கும்."
        ),
        (
            "நெகிழும் மூக்கு கிளிப் மற்றும் இறுக்கமான பொருத்தம் கொண்ட சான்றளிக்கப்பட்ட N95 "
            "அல்லது FFP2 மாஸ்க் அணியுங்கள். சரியான பொருத்தம் ~{exp}% தூசைக் குறைக்கும்."
        ),
        (
            "வெளியே விளையாடும் முன் உள்ளூர் AQI சரிபார்க்கவும்; குழந்தைகள் வேகமாக மூச்சு "
            "விடுகிறார்கள். போக்குவரத்து உச்ச நேரத்தைத் தவிர்த்தால் ~{exp}% பாதிப்பு குறையும்."
        ),
        "போக்குவரத்து நெரிசல் நேரத்தில் சாலையோர ஜன்னல்களை மூடி, புகைமூட்டத்தில் N95 அணியுங்கள்.",
    ),
    Language.TE: (
        (
            "{sqft} sq ft గదికి కనీసం {cadr} m3/hr CADR (~{ach} ACH) ఎంచుకోండి. ఓజోన్ లేని "
            "True HEPA H13 మూసిన గదిలో PM2.5 ను ~{exp}% తగ్గిస్తుంది."
        ),
        (
            "ముక్కు క్లిప్ మరియు గట్టి ఫిట్ ఉన్న సర్టిఫైడ్ N95 లేదా FFP2 మాస్క్ వాడండి. "
            "సరైన ఫిట్ ~{exp}% పొగ కణాలను తగ్గిస్తుంది."
        ),
        (
            "బయట ఆటలకు ముందు స్థానిక AQI చూడండి; పిల్లలు వేగంగా శ్వాసిస్తారు. ట్రాఫిక్ "
            "పీక్ తప్పిస్తే ~{exp}% ప్రభావం తగ్గుతుంది; దగ్గు ఉంటే డాక్టర్‌ను కలవండి."
        ),
        "రద్దీ వేళల్లో రోడ్డు వైపు కిటికీలు మూసి, పొగమంచులో సరిపోయే N95 ధరించండి.",
    ),
    Language.MR: (
        (
            "{sqft} sq ft खोलीसाठी किमान {cadr} m3/hr CADR (~{ach} ACH) निवडा. ओझोन-मुक्त "
            "True HEPA H13 बंद खोलीत PM2.5 सुमारे ~{exp}% कमी करते."
        ),
        (
            "नाक पिन व घट्ट बसणारा प्रमाणित N95 किंवा FFP2 मास्क वापरा. योग्य फिटिंगमुळे "
            "~{exp}% कमी धूळ आत जाते."
        ),
        (
            "बाहेर खेळण्यापूर्वी स्थानिक स्टेशनचा AQI तपासा; मुले वेगाने श्वास घेतात. गर्दीचा "
            "काळ टाळल्यास ~{exp}% धोका कमी होतो; खोकला असल्यास डॉक्टरांना भेटा."
        ),
        "गर्दीच्या वेळी रस्त्याकडील खिडक्या बंद ठेवा आणि धुक्यात नीट बसलेला N95 वापरा.",
    ),
    Language.ML: (
        (
            "{sqft} sq ft മുറിക്ക് കുറഞ്ഞത് {cadr} m3/hr CADR (~{ach} ACH) തിരഞ്ഞെടുക്കുക. "
            "ഓസോൺ ഇല്ലാത്ത True HEPA H13 അടച്ച മുറിയിൽ PM2.5 ~{exp}% കുറയ്ക്കും."
        ),
        (
            "മൂക്ക് ക്ലിപ്പും കൃത്യമായ ഫിറ്റുമുള്ള സർട്ടിഫൈഡ് N95 അല്ലെങ്കിൽ FFP2 മാസ്ക് "
            "ഉപയോഗിക്കുക. ഇത് ~{exp}% പുക കുറയ്ക്കുന്നു."
        ),
        (
            "പുറത്ത് കളിക്കുന്നതിന് മുമ്പ് പ്രാദേശിക AQI പരിശോധിക്കുക; കുട്ടികൾ വേഗത്തിൽ "
            "ശ്വസിക്കുന്നു. തിരക്കേറിയ സമയം ഒഴിവാക്കിയാൽ ~{exp}% കുറവ് ലഭിക്കും."
        ),
        "തിരക്കുള്ള സമയത്ത് റോഡുവശത്തെ ജനലുകൾ അടയ്ക്കുകയും പുകയിൽ N95 ധരിക്കുകയും ചെയ്യുക.",
    ),
}

GRAP_BY_LANG: dict[Language, str] = {
    Language.EN: (
        "Under CAQM GRAP Stage III (Severe, AQI 401-450) in Delhi-NCR, construction "
        "halting, BS-III petrol/BS-IV diesel curbs, and hybrid primary classes apply.\n"
        "- Check official state Directorate of Education & CAQM circulars for school dates."
    ),
    Language.HI: (
        "दिल्ली-NCR में CAQM GRAP Stage III (गंभीर) लागू होने पर निर्माण रोक, पुराने वाहनों "
        "पर पाबंदी और प्राथमिक कक्षाओं को हाइब्रिड/ऑनलाइन किया जा सकता है।\n"
        "- ताज़ा स्कूल आदेशों के लिए आधिकारिक CAQM और शिक्षा निदेशालय सूचना देखें।"
    ),
    Language.TA: (
        "டெல்லி-NCR பகுதியில் CAQM GRAP Stage III (Severe) அமலில் கட்டுமானத் தடை மற்றும் "
        "ஆரம்பப் பள்ளிகளுக்கு ஆன்லைன் வகுப்புகள் அறிவிக்கப்படலாம்.\n"
        "- அதிகாரப்பூர்வ CAQM மற்றும் கல்வித் துறை அறிவிப்புகளைச் சரிபார்க்கவும்."
    ),
    Language.TE: (
        "ఢిల్లీ-NCRలో CAQM GRAP Stage III (Severe) కింద నిర్మాణ పనులు నిలిపివేత మరియు "
        "ప్రాథమిక తరగతులకు ఆన్‌లైన్ మోడ్ ఉండవచ్చు.\n"
        "- పాఠశాల తేదీల కోసం అధికారిక CAQM ప్రకటనలను చూడండి."
    ),
    Language.MR: (
        "दिल्ली-NCR मध्ये CAQM GRAP Stage III (Severe) अंतर्गत बांधकाम बंदी आणि "
        "प्राथमिक वर्गांसाठी ऑनलाइन वर्ग जाहीर केले जाऊ शकतात.\n"
        "- शाळेच्या आदेशांसाठी अधिकृत CAQM सूचना तपासा."
    ),
    Language.ML: (
        "ഡൽഹി-NCR-ൽ CAQM GRAP Stage III (Severe) പ്രകാരം നിർമ്മാണ നിയന്ത്രണങ്ങളും "
        "പ്രൈമറി ക്ലാസുകൾക്ക് ഓൺലൈൻ പഠനവും ബാധകമാകാം.\n"
        "- സ്കൂൾ അറിയിപ്പുകൾക്കായി ഔദ്യോഗിക CAQM സർക്കുലറുകൾ പരിശോധിക്കുക."
    ),
}
