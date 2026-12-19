"""Ready-written messages. Used when Bedrock is off, down, or its wording fails our checks.

Languages: English (en), Hindi (hi), Punjabi (pa), Hinglish (hinglish).
"""

from __future__ import annotations

from redflagged.domain.verdict import Verdict

LANGUAGES = ("en", "hi", "pa", "hinglish")

_HEADLINE: dict[str, dict[str, str]] = {
    "en": {
        "DANGER": "🚩 DANGER. Do not open this, do not pay, and do not share any OTP or PIN.",
        "NOT_SURE": "⚠️ NOT SURE. We could not confirm this. Please don't trust it yet.",
        "NOTHING_BAD_FOUND": "✅ Nothing bad found in our checks. Stay careful: we can still miss things.",
    },
    "hi": {
        "DANGER": "🚩 ख़तरा। इसे न खोलें, पैसे न भेजें और कोई OTP या PIN न बताएं।",
        "NOT_SURE": "⚠️ पक्का नहीं। हम इसकी पुष्टि नहीं कर सके। अभी इस पर भरोसा न करें।",
        "NOTHING_BAD_FOUND": "✅ हमारी जाँच में कुछ बुरा नहीं मिला। फिर भी सावधान रहें।",
    },
    "pa": {
        "DANGER": "🚩 ਖ਼ਤਰਾ। ਇਸਨੂੰ ਨਾ ਖੋਲ੍ਹੋ, ਪੈਸੇ ਨਾ ਭੇਜੋ ਅਤੇ ਕੋਈ OTP ਜਾਂ PIN ਨਾ ਦੱਸੋ।",
        "NOT_SURE": "⚠️ ਪੱਕਾ ਨਹੀਂ। ਅਸੀਂ ਇਸਦੀ ਪੁਸ਼ਟੀ ਨਹੀਂ ਕਰ ਸਕੇ। ਹਾਲੇ ਭਰੋਸਾ ਨਾ ਕਰੋ।",
        "NOTHING_BAD_FOUND": "✅ ਸਾਡੀ ਜਾਂਚ ਵਿੱਚ ਕੁਝ ਮਾੜਾ ਨਹੀਂ ਮਿਲਿਆ। ਫਿਰ ਵੀ ਸਾਵਧਾਨ ਰਹੋ।",
    },
    "hinglish": {
        "DANGER": "🚩 KHATRA. Ise mat kholiye, paise mat bhejiye, aur koi OTP ya PIN mat batayiye.",
        "NOT_SURE": "⚠️ PAKKA NAHI. Hum confirm nahi kar paaye. Abhi bharosa mat kijiye.",
        "NOTHING_BAD_FOUND": "✅ Humari jaanch mein kuch bura nahi mila. Phir bhi savdhaan rahiye.",
    },
}

# News gets different words (section 8.5).
_NEWS_HEADLINE: dict[str, dict[str, str]] = {
    "en": {
        "DANGER": "🚩 Fact-checkers say this is false.",
        "NOT_SURE": "⚠️ Not sure. We could not confirm this news.",
        "NOTHING_BAD_FOUND": "ℹ️ We found no fact-check about this. That does not make it true.",
    },
    "hi": {
        "DANGER": "🚩 फ़ैक्ट-चेकर्स के अनुसार यह ख़बर ग़लत है।",
        "NOT_SURE": "⚠️ पक्का नहीं। हम इस ख़बर की पुष्टि नहीं कर सके।",
        "NOTHING_BAD_FOUND": "ℹ️ इस बारे में हमें कोई फ़ैक्ट-चेक नहीं मिला। इसका मतलब यह नहीं कि यह सच है।",
    },
    "pa": {
        "DANGER": "🚩 ਫ਼ੈਕਟ-ਚੈਕਰਾਂ ਮੁਤਾਬਕ ਇਹ ਖ਼ਬਰ ਝੂਠੀ ਹੈ।",
        "NOT_SURE": "⚠️ ਪੱਕਾ ਨਹੀਂ। ਅਸੀਂ ਇਸ ਖ਼ਬਰ ਦੀ ਪੁਸ਼ਟੀ ਨਹੀਂ ਕਰ ਸਕੇ।",
        "NOTHING_BAD_FOUND": "ℹ️ ਸਾਨੂੰ ਇਸ ਬਾਰੇ ਕੋਈ ਫ਼ੈਕਟ-ਚੈਕ ਨਹੀਂ ਮਿਲਿਆ। ਇਸਦਾ ਮਤਲਬ ਇਹ ਨਹੀਂ ਕਿ ਇਹ ਸੱਚ ਹੈ।",
    },
    "hinglish": {
        "DANGER": "🚩 Fact-checkers ke hisaab se yeh khabar galat hai.",
        "NOT_SURE": "⚠️ Pakka nahi. Hum is khabar ko confirm nahi kar paaye.",
        "NOTHING_BAD_FOUND": "ℹ️ Is par koi fact-check nahi mila. Iska matlab yeh nahi ki yeh sach hai.",
    },
}

HELPLINE: dict[str, str] = {
    "en": "If you have already lost money, call 1930 at once (National Cyber Crime Helpline).",
    "hi": "अगर पैसे जा चुके हैं, तो तुरंत 1930 पर कॉल करें (राष्ट्रीय साइबर क्राइम हेल्पलाइन)।",
    "pa": "ਜੇ ਪੈਸੇ ਜਾ ਚੁੱਕੇ ਹਨ, ਤਾਂ ਤੁਰੰਤ 1930 ਤੇ ਕਾਲ ਕਰੋ (ਰਾਸ਼ਟਰੀ ਸਾਈਬਰ ਕ੍ਰਾਈਮ ਹੈਲਪਲਾਈਨ)।",
    "hinglish": "Agar paise ja chuke hain, to turant 1930 par call kijiye (Cyber Crime Helpline).",
}

CALLBACK_ADVICE: dict[str, str] = {
    "en": "Hang up and call back on the number you already have.",
    "hi": "फ़ोन काटें और उसी नंबर पर वापस कॉल करें जो आपके पास पहले से है।",
    "pa": "ਫ਼ੋਨ ਕੱਟੋ ਅਤੇ ਉਸ ਨੰਬਰ ਤੇ ਵਾਪਸ ਕਾਲ ਕਰੋ ਜੋ ਤੁਹਾਡੇ ਕੋਲ ਪਹਿਲਾਂ ਤੋਂ ਹੈ।",
    "hinglish": "Phone kaatiye aur us number par call back kijiye jo aapke paas pehle se hai.",
}

MESSAGES: dict[str, dict[str, str]] = {
    "en": {
        "checking": "Checking… we are opening it so you don't have to.",
        "welcome": (
            "Namaste! I am Red Flagged. Forward me a message, link, photo, video or app file and I "
            "will check it before you trust it.\n\nWhat we keep: a fingerprint of the item and our answer, "
            "for up to 30 days. We delete the original within 24 hours. We never keep call audio.\n\n"
            "Reply /agree to continue. Send /delete at any time to erase your data. /language to change language."
        ),
        "need_consent": "Before I check anything, please read /start and reply /agree.",
        "consent_ok": "Thank you. Forward me anything you are unsure about.",
        "deleted": "Your data has been deleted.",
        "too_big": "This file is too big for us to check ({size_mb} MB). The limit is {limit_mb} MB. Please don't open it yet.",
        "rate_limited": "You have reached the limit of checks for this hour. Please try again later.",
        "unsupported": "I can check text, links, photos, videos and app files (.apk). Please send one of these.",
        "could_not_open": "We could not open this. Please don't open it yet.",
        "could_not_check_news": "We could not check this news right now.",
        "language_set": "Language set to English.",
        "language_menu": "Choose a language: /lang_en English, /lang_hi हिन्दी, /lang_pa ਪੰਜਾਬੀ, /lang_hinglish Hinglish",
        "feedback_thanks": "Thank you. A person will review this.",
        "evidence_title": "What we found:",
        "video_caption": "Recording from our throwaway phone.",
        "report_usage": "To report a scam number, send: /report followed by the number.",
        "report_thanks": "Thank you. {count} people have reported this number. We never block a number on reports alone.",
    },
    "hi": {
        "checking": "जाँच हो रही है… हम इसे खोलकर देख रहे हैं ताकि आपको न खोलना पड़े।",
        "welcome": (
            "नमस्ते! मैं Red Flagged हूँ। मुझे कोई भी मैसेज, लिंक, फ़ोटो, वीडियो या ऐप फ़ाइल भेजें, मैं भरोसा करने "
            "से पहले उसकी जाँच करूँगा।\n\nहम क्या रखते हैं: आइटम की पहचान और हमारा जवाब, 30 दिन तक। मूल सामग्री 24 घंटे "
            "में मिटा दी जाती है। कॉल की आवाज़ कभी नहीं रखी जाती।\n\nआगे बढ़ने के लिए /agree भेजें। अपना डेटा मिटाने के "
            "लिए कभी भी /delete भेजें। भाषा बदलने के लिए /language।"
        ),
        "need_consent": "जाँच से पहले कृपया /start पढ़ें और /agree भेजें।",
        "consent_ok": "धन्यवाद। जिस पर भी शक हो, मुझे भेजें।",
        "deleted": "आपका डेटा मिटा दिया गया है।",
        "too_big": "यह फ़ाइल बहुत बड़ी है ({size_mb} MB)। सीमा {limit_mb} MB है। कृपया अभी इसे न खोलें।",
        "rate_limited": "इस घंटे की जाँच की सीमा पूरी हो गई है। कृपया बाद में कोशिश करें।",
        "unsupported": "मैं टेक्स्ट, लिंक, फ़ोटो, वीडियो और ऐप फ़ाइल (.apk) जाँच सकता हूँ।",
        "could_not_open": "हम इसे खोल नहीं सके। कृपया अभी इसे न खोलें।",
        "could_not_check_news": "हम अभी इस ख़बर की जाँच नहीं कर सके।",
        "language_set": "भाषा हिन्दी कर दी गई है।",
        "language_menu": "भाषा चुनें: /lang_en English, /lang_hi हिन्दी, /lang_pa ਪੰਜਾਬੀ, /lang_hinglish Hinglish",
        "feedback_thanks": "धन्यवाद। एक व्यक्ति इसकी समीक्षा करेगा।",
        "evidence_title": "हमें क्या मिला:",
        "video_caption": "हमारे जाँच वाले फ़ोन की रिकॉर्डिंग।",
        "report_usage": "किसी धोखेबाज़ नंबर की रिपोर्ट के लिए भेजें: /report और फिर नंबर।",
        "report_thanks": "धन्यवाद। {count} लोगों ने इस नंबर की रिपोर्ट की है। सिर्फ़ रिपोर्ट के आधार पर हम कोई नंबर ब्लॉक नहीं करते।",
    },
    "pa": {
        "checking": "ਜਾਂਚ ਹੋ ਰਹੀ ਹੈ… ਅਸੀਂ ਇਸਨੂੰ ਖੋਲ੍ਹ ਕੇ ਵੇਖ ਰਹੇ ਹਾਂ ਤਾਂ ਜੋ ਤੁਹਾਨੂੰ ਨਾ ਖੋਲ੍ਹਣਾ ਪਵੇ।",
        "welcome": (
            "ਸਤ ਸ੍ਰੀ ਅਕਾਲ! ਮੈਂ Red Flagged ਹਾਂ। ਮੈਨੂੰ ਕੋਈ ਵੀ ਮੈਸੇਜ, ਲਿੰਕ, ਫ਼ੋਟੋ, ਵੀਡੀਓ ਜਾਂ ਐਪ ਫ਼ਾਈਲ ਭੇਜੋ।\n\n"
            "ਅਸੀਂ ਆਈਟਮ ਦੀ ਪਛਾਣ ਅਤੇ ਜਵਾਬ 30 ਦਿਨ ਤੱਕ ਰੱਖਦੇ ਹਾਂ। ਅਸਲ ਸਮੱਗਰੀ 24 ਘੰਟਿਆਂ ਵਿੱਚ ਮਿਟਾ ਦਿੱਤੀ ਜਾਂਦੀ ਹੈ।\n\n"
            "ਅੱਗੇ ਵਧਣ ਲਈ /agree ਭੇਜੋ। ਡੇਟਾ ਮਿਟਾਉਣ ਲਈ /delete। ਭਾਸ਼ਾ ਬਦਲਣ ਲਈ /language।"
        ),
        "need_consent": "ਜਾਂਚ ਤੋਂ ਪਹਿਲਾਂ ਕਿਰਪਾ ਕਰਕੇ /start ਪੜ੍ਹੋ ਅਤੇ /agree ਭੇਜੋ।",
        "consent_ok": "ਧੰਨਵਾਦ। ਜਿਸ ਤੇ ਵੀ ਸ਼ੱਕ ਹੋਵੇ, ਮੈਨੂੰ ਭੇਜੋ।",
        "deleted": "ਤੁਹਾਡਾ ਡੇਟਾ ਮਿਟਾ ਦਿੱਤਾ ਗਿਆ ਹੈ।",
        "too_big": "ਇਹ ਫ਼ਾਈਲ ਬਹੁਤ ਵੱਡੀ ਹੈ ({size_mb} MB)। ਸੀਮਾ {limit_mb} MB ਹੈ। ਹਾਲੇ ਇਸਨੂੰ ਨਾ ਖੋਲ੍ਹੋ।",
        "rate_limited": "ਇਸ ਘੰਟੇ ਦੀ ਜਾਂਚ ਸੀਮਾ ਪੂਰੀ ਹੋ ਗਈ ਹੈ। ਬਾਅਦ ਵਿੱਚ ਕੋਸ਼ਿਸ਼ ਕਰੋ।",
        "unsupported": "ਮੈਂ ਟੈਕਸਟ, ਲਿੰਕ, ਫ਼ੋਟੋ, ਵੀਡੀਓ ਅਤੇ ਐਪ ਫ਼ਾਈਲ (.apk) ਜਾਂਚ ਸਕਦਾ ਹਾਂ।",
        "could_not_open": "ਅਸੀਂ ਇਸਨੂੰ ਖੋਲ੍ਹ ਨਹੀਂ ਸਕੇ। ਹਾਲੇ ਇਸਨੂੰ ਨਾ ਖੋਲ੍ਹੋ।",
        "could_not_check_news": "ਅਸੀਂ ਹਾਲੇ ਇਸ ਖ਼ਬਰ ਦੀ ਜਾਂਚ ਨਹੀਂ ਕਰ ਸਕੇ।",
        "language_set": "ਭਾਸ਼ਾ ਪੰਜਾਬੀ ਕਰ ਦਿੱਤੀ ਗਈ ਹੈ।",
        "language_menu": "ਭਾਸ਼ਾ ਚੁਣੋ: /lang_en English, /lang_hi हिन्दी, /lang_pa ਪੰਜਾਬੀ, /lang_hinglish Hinglish",
        "feedback_thanks": "ਧੰਨਵਾਦ। ਇੱਕ ਵਿਅਕਤੀ ਇਸਦੀ ਸਮੀਖਿਆ ਕਰੇਗਾ।",
        "evidence_title": "ਸਾਨੂੰ ਕੀ ਮਿਲਿਆ:",
        "video_caption": "ਸਾਡੇ ਜਾਂਚ ਵਾਲੇ ਫ਼ੋਨ ਦੀ ਰਿਕਾਰਡਿੰਗ।",
        "report_usage": "ਕਿਸੇ ਧੋਖੇਬਾਜ਼ ਨੰਬਰ ਦੀ ਰਿਪੋਰਟ ਲਈ ਭੇਜੋ: /report ਅਤੇ ਫਿਰ ਨੰਬਰ।",
        "report_thanks": "ਧੰਨਵਾਦ। {count} ਲੋਕਾਂ ਨੇ ਇਸ ਨੰਬਰ ਦੀ ਰਿਪੋਰਟ ਕੀਤੀ ਹੈ। ਸਿਰਫ਼ ਰਿਪੋਰਟਾਂ ਤੇ ਅਸੀਂ ਨੰਬਰ ਬਲੌਕ ਨਹੀਂ ਕਰਦੇ।",
    },
    "hinglish": {
        "checking": "Check ho raha hai… hum ise khol kar dekh rahe hain taaki aapko na kholna pade.",
        "welcome": (
            "Namaste! Main Red Flagged hoon. Mujhe koi bhi message, link, photo, video ya app file bhejiye, "
            "main bharosa karne se pehle check karunga.\n\nHum item ki pehchaan aur jawab 30 din tak rakhte hain. "
            "Original 24 ghante mein delete. Call audio kabhi nahi rakhte.\n\n"
            "Aage badhne ke liye /agree bhejiye. Data mitane ke liye /delete. Bhasha ke liye /language."
        ),
        "need_consent": "Check se pehle /start padhiye aur /agree bhejiye.",
        "consent_ok": "Dhanyavaad. Jis par bhi shak ho, mujhe bhejiye.",
        "deleted": "Aapka data delete kar diya gaya hai.",
        "too_big": "Yeh file bahut badi hai ({size_mb} MB). Limit {limit_mb} MB hai. Abhi ise mat kholiye.",
        "rate_limited": "Is ghante ki check limit poori ho gayi. Thodi der baad try kijiye.",
        "unsupported": "Main text, link, photo, video aur app file (.apk) check kar sakta hoon.",
        "could_not_open": "Hum ise khol nahi paaye. Abhi ise mat kholiye.",
        "could_not_check_news": "Hum abhi is khabar ko check nahi kar paaye.",
        "language_set": "Bhasha Hinglish kar di gayi hai.",
        "language_menu": "Bhasha chuniye: /lang_en English, /lang_hi हिन्दी, /lang_pa ਪੰਜਾਬੀ, /lang_hinglish Hinglish",
        "feedback_thanks": "Dhanyavaad. Ek insaan ise review karega.",
        "evidence_title": "Humein kya mila:",
        "video_caption": "Humare jaanch wale phone ki recording.",
        "report_usage": "Scam number report karne ke liye bhejiye: /report aur phir number.",
        "report_thanks": "Dhanyavaad. {count} logon ne is number ki report ki hai. Sirf reports par hum number block nahi karte.",
    },
}


def lang(code: str | None) -> str:
    return code if code in LANGUAGES else "en"


def message(key: str, language: str | None, **kwargs: object) -> str:
    text = MESSAGES[lang(language)].get(key) or MESSAGES["en"][key]
    return text.format(**kwargs) if kwargs else text


def headline(verdict: Verdict, language: str | None, news: bool = False) -> str:
    table = _NEWS_HEADLINE if news else _HEADLINE
    return table[lang(language)][verdict.value]


def all_headlines(verdict: Verdict) -> list[str]:
    return [t[lg][verdict.value] for t in (_HEADLINE, _NEWS_HEADLINE) for lg in LANGUAGES]


# Privacy notes (application/privacy.py): shown under the answer, never part of the verdict.
PRIVACY_NOTES: dict[str, dict[str, str]] = {
    "en": {
        "otp": "🔒 This contains an OTP. Never tell it to anyone.",
        "pin": "🔒 This contains a PIN. Never tell it to anyone.",
        "password": "🔒 This contains a password. Change it now and don't share it.",
        "cvv": "🔒 This contains a card CVV. Never tell it to anyone.",
        "card": "🔒 This contains a card number. Don't forward it or share it.",
        "bank_account": "🔒 This contains a bank account number. Don't forward it.",
        "aadhaar": "🔒 This contains an Aadhaar number. Don't send it to strangers.",
        "pan": "🔒 This contains a PAN number. Don't send it to strangers.",
    },
    "hi": {
        "otp": "🔒 इसमें OTP है। इसे कभी किसी को न बताएं।",
        "pin": "🔒 इसमें PIN है। इसे कभी किसी को न बताएं।",
        "password": "🔒 इसमें पासवर्ड है। इसे तुरंत बदलें और किसी को न बताएं।",
        "cvv": "🔒 इसमें कार्ड का CVV है। इसे कभी किसी को न बताएं।",
        "card": "🔒 इसमें कार्ड नंबर है। इसे आगे न भेजें और किसी को न बताएं।",
        "bank_account": "🔒 इसमें बैंक खाता नंबर है। इसे आगे न भेजें।",
        "aadhaar": "🔒 इसमें आधार नंबर है। इसे अनजान लोगों को न भेजें।",
        "pan": "🔒 इसमें PAN नंबर है। इसे अनजान लोगों को न भेजें।",
    },
    "pa": {
        "otp": "🔒 ਇਸ ਵਿੱਚ OTP ਹੈ। ਇਹ ਕਦੇ ਕਿਸੇ ਨੂੰ ਨਾ ਦੱਸੋ।",
        "pin": "🔒 ਇਸ ਵਿੱਚ PIN ਹੈ। ਇਹ ਕਦੇ ਕਿਸੇ ਨੂੰ ਨਾ ਦੱਸੋ।",
        "password": "🔒 ਇਸ ਵਿੱਚ ਪਾਸਵਰਡ ਹੈ। ਇਸਨੂੰ ਤੁਰੰਤ ਬਦਲੋ ਅਤੇ ਕਿਸੇ ਨੂੰ ਨਾ ਦੱਸੋ।",
        "cvv": "🔒 ਇਸ ਵਿੱਚ ਕਾਰਡ ਦਾ CVV ਹੈ। ਇਹ ਕਦੇ ਕਿਸੇ ਨੂੰ ਨਾ ਦੱਸੋ।",
        "card": "🔒 ਇਸ ਵਿੱਚ ਕਾਰਡ ਨੰਬਰ ਹੈ। ਇਸਨੂੰ ਅੱਗੇ ਨਾ ਭੇਜੋ ਅਤੇ ਕਿਸੇ ਨੂੰ ਨਾ ਦੱਸੋ।",
        "bank_account": "🔒 ਇਸ ਵਿੱਚ ਬੈਂਕ ਖਾਤਾ ਨੰਬਰ ਹੈ। ਇਸਨੂੰ ਅੱਗੇ ਨਾ ਭੇਜੋ।",
        "aadhaar": "🔒 ਇਸ ਵਿੱਚ ਆਧਾਰ ਨੰਬਰ ਹੈ। ਇਸਨੂੰ ਅਣਜਾਣ ਲੋਕਾਂ ਨੂੰ ਨਾ ਭੇਜੋ।",
        "pan": "🔒 ਇਸ ਵਿੱਚ PAN ਨੰਬਰ ਹੈ। ਇਸਨੂੰ ਅਣਜਾਣ ਲੋਕਾਂ ਨੂੰ ਨਾ ਭੇਜੋ।",
    },
    "hinglish": {
        "otp": "🔒 Isme OTP hai. Ise kabhi kisi ko mat bataiye.",
        "pin": "🔒 Isme PIN hai. Ise kabhi kisi ko mat bataiye.",
        "password": "🔒 Isme password hai. Ise turant badliye aur kisi ko mat bataiye.",
        "cvv": "🔒 Isme card ka CVV hai. Ise kabhi kisi ko mat bataiye.",
        "card": "🔒 Isme card number hai. Ise aage mat bhejiye, kisi ko mat bataiye.",
        "bank_account": "🔒 Isme bank account number hai. Ise aage mat bhejiye.",
        "aadhaar": "🔒 Isme Aadhaar number hai. Ise anjaan logon ko mat bhejiye.",
        "pan": "🔒 Isme PAN number hai. Ise anjaan logon ko mat bhejiye.",
    },
}


def privacy_note(kind: str, language: str | None) -> str | None:
    return PRIVACY_NOTES[lang(language)].get(kind) or PRIVACY_NOTES["en"].get(kind)
