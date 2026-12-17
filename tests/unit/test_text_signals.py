import pytest

from redflagged.application.text_signals import (
    asks_for_secret,
    demands_money,
    threatens_arrest,
    tone_hits,
    urgency_score,
)

REQUESTS = [
    ("Please share the OTP you received", "OTP"),
    ("Sir, tell me the OTP quickly", "OTP"),
    ("What is the OTP?", "OTP"),
    ("Send the code we just sent to your phone", "OTP"),
    ("Enter your UPI PIN to receive the money", "PIN"),
    ("Give me the CVV on the back of your card", "CVV"),
    ("OTP kya aaya? jaldi batao", "OTP"),
    ("Aapke phone par OTP aaya hoga, bata do", "OTP"),
    ("OTP bhejo abhi", "OTP"),
    ("कृपया ओटीपी बताइए", "OTP"),
    ("आपके फ़ोन पर आया OTP बता दीजिए", "OTP"),
    ("पिन भेजिए", "PIN"),
    ("ਓਟੀਪੀ ਦੱਸੋ ਜੀ", "OTP"),
    ("ਤੁਹਾਡਾ OTP ਭੇਜੋ", "OTP"),
]

WARNINGS = [
    "Never share your OTP with anyone",
    "Do not share OTP with anyone. Bank never asks for it.",
    "Your OTP is 482913. Do not share it.",
    "We will never ask for your PIN",
    "No one from the bank will ask for your OTP",
    "OTP kisi ko na batayein",
    "Kabhi bhi OTP share mat karo",
    "कभी भी OTP साझा न करें",
    "OTP किसी को न बताएं",
    "ओटीपी किसी को मत बताइए",
    "ਓਟੀਪੀ ਕਿਸੇ ਨੂੰ ਨਾ ਦੱਸੋ",
    "Your order has been shipped",
    "",
]


@pytest.mark.parametrize(("text", "secret"), REQUESTS)
def test_requests_for_secrets_are_found(text, secret):
    assert asks_for_secret(text) == secret


@pytest.mark.parametrize("text", WARNINGS)
def test_warnings_about_secrets_are_not_requests(text):
    assert asks_for_secret(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "This is CBI, you are under digital arrest",
        "A parcel in your name has drugs",
        "आपके नाम पर वारंट है",
        "ਤੁਹਾਨੂੰ ਗ੍ਰਿਫ਼ਤਾਰ ਕੀਤਾ ਜਾਵੇਗਾ",
        "Aapko giraftar kiya jayega",
    ],
)
def test_arrest_threats(text):
    assert threatens_arrest(text)


def test_no_arrest_threat_in_normal_text():
    assert not threatens_arrest("See you at the station at 5")


@pytest.mark.parametrize(
    "text",
    ["Pay Rs 50000 fine now", "Transfer the money to this UPI", "paise jaldi bhejo", "तुरंत पैसे भेजिए", "ਪੈਸੇ ਭੇਜੋ"],
)
def test_money_demands(text):
    assert demands_money(text)


def test_no_money_demand_in_normal_text():
    assert not demands_money("Lunch tomorrow?")


def test_tone_and_urgency():
    hits = tone_hits("URGENT: you won a lottery, claim now")
    assert "greed" in hits and "urgency" in hits
    assert urgency_score("urgent, do it now, immediately") == 1.0
    assert urgency_score("hello") == 0.0
    assert tone_hits("अभी तुरंत फॉरवर्ड करें")["urgency"]
