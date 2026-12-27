import re

_YES = {
    "yes",
    "yes please",
    "yeah",
    "yep",
    "confirm",
    "yes confirm",
    "go ahead",
    "yes go ahead",
    "place it",
    "yes place it",
    "place the order",
    "yes place the order",
    "ha",
    "haan",
    "han",
    "haan ji",
    "ji haan",
    "haan kar do",
    "order kar do",
    "haan order kar do",
    "kar do",
    "haan kar dijiye",
    "order kar dijiye",
    "kar dijiye",
    "theek hai",
    "thik hai",
}
_NO = {
    "no", "no thanks", "nope", "cancel", "cancel it", "dont order", "do not order",
    "nahi", "nahin", "na", "nahi chahiye", "mat karo", "order mat karo", "rehne do",
    "cancel karo", "cancel kar do",
}


_HI_YES = {
    "हा",
    "हाँ",
    "हां",
    "जी",
    "हाँ जी",
    "हां जी",
    "जी हाँ",
    "जी हां",
    "हाँ कर दो",
    "हां कर दो",
    "ऑर्डर कर दो",
    "हाँ ऑर्डर कर दो",
    "कर दो",
    "हाँ कर दीजिए",
    "हां कर दीजिए",
    "ऑर्डर कर दीजिए",
    "कर दीजिए",
    "ठीक है",
}
_HI_NO = {
    "ना",
    "नहीं",
    "नही",
    "नहीं चाहिए",
    "नही चाहिए",
    "मत करो",
    "ऑर्डर मत करो",
    "रहने दो",
    "कैंसल करो",
    "कैंसल कर दो",
    "रद्द करो",
}


def confirmation_reply(message: str):
    if any(c.isdigit() for c in message):
        return None
    stripped = " ".join(
        re.sub(r"[.,!?।\"'’]+", " ", message.strip()).split()
    )
    if stripped in _HI_YES:
        return True
    if stripped in _HI_NO:
        return False
    if any(c.isalpha() and not c.isascii() for c in message):
        return None
    words = re.sub(r"[^a-z]+", " ", message.lower().replace("'", "").replace("’", ""))
    reply = " ".join(words.split())
    if reply in _YES:
        return True
    return False if reply in _NO else None
