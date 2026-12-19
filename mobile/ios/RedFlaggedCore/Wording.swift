import Foundation

/// Words shown by the extensions in the language the person chose (English, Hindi, Punjabi, Hinglish).
/// Answers to checks come from the server, already in that language.
public enum Wording {
    public static let languages = ["en", "hi", "pa", "hinglish"]

    public static func language(_ code: String?) -> String {
        guard let code, languages.contains(code) else { return "en" }
        return code
    }

    /// The person's device language, mapped to one we support.
    public static func deviceLanguage(_ preferred: [String] = Locale.preferredLanguages) -> String {
        guard let first = preferred.first?.lowercased() else { return "en" }
        if first.hasPrefix("hi") { return "hi" }
        if first.hasPrefix("pa") { return "pa" }
        return "en"
    }

    private static func pick(_ lang: String, _ table: [String: String]) -> String {
        table[language(lang)] ?? table["en"] ?? ""
    }

    public static func notSure(_ lang: String) -> String {
        pick(lang, [
            "en": "⚠️ Not sure. We could not check this right now. Please don't trust it yet.",
            "hi": "⚠️ पक्का नहीं। हम अभी इसकी जाँच नहीं कर सके। अभी भरोसा न करें।",
            "pa": "⚠️ ਪੱਕਾ ਨਹੀਂ। ਅਸੀਂ ਹਾਲੇ ਇਸਦੀ ਜਾਂਚ ਨਹੀਂ ਕਰ ਸਕੇ। ਹਾਲੇ ਭਰੋਸਾ ਨਾ ਕਰੋ।",
            "hinglish": "⚠️ Pakka nahi. Hum abhi check nahi kar paaye. Abhi bharosa mat kijiye.",
        ])
    }

    public static func checking(_ lang: String) -> String {
        pick(lang, [
            "en": "Checking… we are opening it so you don't have to.",
            "hi": "जाँच हो रही है… हम इसे खोलकर देख रहे हैं ताकि आपको न खोलना पड़े।",
            "pa": "ਜਾਂਚ ਹੋ ਰਹੀ ਹੈ… ਅਸੀਂ ਇਸਨੂੰ ਖੋਲ੍ਹ ਕੇ ਵੇਖ ਰਹੇ ਹਾਂ।",
            "hinglish": "Check ho raha hai… hum ise khol kar dekh rahe hain.",
        ])
    }

    public static func copyFirst(_ lang: String) -> String {
        pick(lang, [
            "en": "Copy a message or link first, then tap 🚩.",
            "hi": "पहले कोई मैसेज या लिंक कॉपी करें, फिर 🚩 दबाएँ।",
            "pa": "ਪਹਿਲਾਂ ਕੋਈ ਮੈਸੇਜ ਜਾਂ ਲਿੰਕ ਕਾਪੀ ਕਰੋ, ਫਿਰ 🚩 ਦਬਾਓ।",
            "hinglish": "Pehle koi message ya link copy kijiye, phir 🚩 dabaiye.",
        ])
    }

    public static func needFullAccess(_ lang: String) -> String {
        pick(lang, [
            "en": "Turn on Allow Full Access in Settings → Red Flagged → Keyboards to check messages.",
            "hi": "मैसेज जाँचने के लिए Settings → Red Flagged → Keyboards में Allow Full Access चालू करें।",
            "pa": "ਮੈਸੇਜ ਜਾਂਚਣ ਲਈ Settings → Red Flagged → Keyboards ਵਿੱਚ Allow Full Access ਚਾਲੂ ਕਰੋ।",
            "hinglish": "Message check karne ke liye Settings → Red Flagged → Keyboards mein Allow Full Access on kijiye.",
        ])
    }

    public static func tooBig(_ lang: String) -> String {
        pick(lang, [
            "en": "This file is too big to check (limit 20 MB). Please don't open it yet.",
            "hi": "यह फ़ाइल बहुत बड़ी है (सीमा 20 MB)। कृपया अभी इसे न खोलें।",
            "pa": "ਇਹ ਫ਼ਾਈਲ ਬਹੁਤ ਵੱਡੀ ਹੈ (ਸੀਮਾ 20 MB)। ਹਾਲੇ ਇਸਨੂੰ ਨਾ ਖੋਲ੍ਹੋ।",
            "hinglish": "Yeh file bahut badi hai (limit 20 MB). Abhi ise mat kholiye.",
        ])
    }

    public static func hint(_ lang: String) -> String {
        pick(lang, [
            "en": "Copy a forward or link, then tap 🚩",
            "hi": "मैसेज या लिंक कॉपी करें, फिर 🚩 दबाएँ",
            "pa": "ਮੈਸੇਜ ਜਾਂ ਲਿੰਕ ਕਾਪੀ ਕਰੋ, ਫਿਰ 🚩 ਦਬਾਓ",
            "hinglish": "Forward ya link copy kijiye, phir 🚩 dabaiye",
        ])
    }

    public static func checkButton(_ lang: String) -> String {
        pick(lang, ["en": "🚩 Check copied", "hi": "🚩 कॉपी जाँचें", "pa": "🚩 ਕਾਪੀ ਜਾਂਚੋ", "hinglish": "🚩 Copy check karein"])
    }

    public static func consent(_ lang: String) -> String {
        pick(lang, [
            "en": "Red Flagged checks only what you send it. We keep a fingerprint of the item and our answer for up to 30 days and delete originals within 24 hours.",
            "hi": "Red Flagged वही जाँचता है जो आप भेजते हैं। हम आइटम की पहचान और जवाब 30 दिन तक रखते हैं और मूल सामग्री 24 घंटे में मिटा देते हैं।",
            "pa": "Red Flagged ਉਹੀ ਜਾਂਚਦਾ ਹੈ ਜੋ ਤੁਸੀਂ ਭੇਜਦੇ ਹੋ। ਅਸੀਂ ਪਛਾਣ ਅਤੇ ਜਵਾਬ 30 ਦਿਨ ਤੱਕ ਰੱਖਦੇ ਹਾਂ ਅਤੇ ਅਸਲ ਸਮੱਗਰੀ 24 ਘੰਟਿਆਂ ਵਿੱਚ ਮਿਟਾ ਦਿੰਦੇ ਹਾਂ।",
            "hinglish": "Red Flagged wahi check karta hai jo aap bhejte hain. Pehchaan aur jawab 30 din tak, original 24 ghante mein delete.",
        ])
    }

    public static func agree(_ lang: String) -> String {
        pick(lang, ["en": "I agree", "hi": "मैं सहमत हूँ", "pa": "ਮੈਂ ਸਹਿਮਤ ਹਾਂ", "hinglish": "Main sehmat hoon"])
    }

    public static func done(_ lang: String) -> String {
        pick(lang, ["en": "Done", "hi": "ठीक है", "pa": "ਠੀਕ ਹੈ", "hinglish": "Theek hai"])
    }
}
