"""🕵️ Yashirin reklamani aniqlash (sun'iy intellektsiz).

Spamerlar oddiy filtrdan qochish uchun havola va username'ni yashiradi:
  • harflar orasiga nuqta/bo'sh joy: «t . m e / kanal», «l.i.n.k»
  • «dot / nuqta / точка» so'zlari: «site(dot)uz», «kanal nuqta uz»
  • kirill va lotin harflarini aralashtirish: «tеlеgrаm» (е, а — kirill)
  • ko'rinmas belgilar (zero-width) va «chiroyli» shriftlar: «𝐭.𝐦𝐞», «ｔ．ｍｅ»
  • «@ kanal» (bo'sh joy bilan), «(at)kanal»
  • emoji ichiga yashirilgan havola
  • rasm ichida QR-kod
"""
import re
import unicodedata

ZW = re.compile("[\u200b-\u200f\u2060-\u2064\ufeff\u00ad\u034f\u180e\u2028\u2029]")
# kirilldagi lotinga o'xshash harflar → lotin
HOMO = str.maketrans("аеорсухкмтвнзіјАЕОРСУХКМТВНЗІЈ", "aeopcyxkmtbh3ijAEOPCYXKMTBH3IJ")
CYR = re.compile("[а-яёўқғҳА-ЯЁЎҚҒҲ]")
LAT = re.compile("[a-zA-Z]")
DOMAINS = "com|ru|uz|net|org|me|io|xyz|info|site|online|shop|top|pro|link|click|biz|tk|cc|su|kz"
LINK = re.compile(rf"(https?://|www\.|t\.me/|telegram\.me/|telegram\.dog/|tg://|joinchat|\b[a-z0-9-]{{2,}}\.({DOMAINS})\b)")
DOT_WORD = re.compile(r"\s*[\(\[\{<]?\s*(?:dot|nuqta|нуқта|точка|tochka)\s*[\)\]\}>]?\s*", re.I)
SEP_DOT = re.compile(r"\s+\.\s*|\s*\.\s+")
SPACED = re.compile(r"(?:\b\w[\s.\-_*|·•,]){3,}\w\b")
# «@ kanal_uz», «(at)admin_bot» — username belgisi: pastki chiziq, raqam yoki «bot» bilan tugashi (oddiy so'zni ushlamaslik uchun)
AT_SPACE = re.compile(r"(?:(?:@|＠)\s+|\(at\)\s*|\[at\]\s*)([a-z][a-z0-9_]{4,31})\b", re.I)


def _userish(w):
    return bool(re.search(r"[_0-9]", w) or w.lower().endswith("bot"))
USER = re.compile(r"@[a-z][a-z0-9_]{4,31}\b")
TME_LOOSE = re.compile(r"\bt\W{0,3}m\W{0,2}e\W{0,3}/")


def mixed_words(text):
    """Bitta so'z ichida ham kirill, ham lotin harfi bor so'zlar soni."""
    n = 0
    for w in re.findall(r"\w{3,}", text):
        if CYR.search(w) and LAT.search(w):
            n += 1
    return n


def normalize(text):
    t = unicodedata.normalize("NFKC", text or "")
    t = ZW.sub("", t).translate(HOMO).lower()
    t = DOT_WORD.sub(".", t)
    t = SEP_DOT.sub(".", t)
    return t


def collapse_spaced(t):
    """«t . m . e / k a n a l» → «t.me/kanal» — yakka harflar orasidagi ajratgichlarni olib tashlaydi."""
    def fix(m):
        s = m.group(0)
        return re.sub(r"[\s\-_*|·•,]", "", s)
    return SPACED.sub(fix, t)


def check_text(text, entities=None):
    """Yashirin reklama sababini (matn) yoki None qaytaradi.
    entities — [(turi, ko'rinadigan_matn)] ro'yxati: oddiy havolani oddiy filtr ushlaydi, bu yerda faqat yashirilgani."""
    if not text:
        return None
    raw = text
    low = raw.lower()
    plain_link = bool(LINK.search(low))
    plain_user = bool(USER.search(low))
    for kind, vis in entities or []:                       # 😶 emoji yoki ko'rinmas belgi ostiga yashirilgan havola
        if kind == "text_link" and not re.search(r"\w", ZW.sub("", vis or "")):
            return "emoji ichiga yashirilgan havola"
    zw = len(ZW.findall(raw))
    t = normalize(raw)
    tc = collapse_spaced(t)
    hid_link = (LINK.search(t) or LINK.search(tc) or TME_LOOSE.search(t)) and not plain_link
    at_m = [m.group(1) for m in AT_SPACE.finditer(t) if _userish(m.group(1)) or not m.group(0).startswith(("@", "＠"))]
    hid_user = (at_m or USER.search(t)) and not plain_user
    if hid_link:
        return "yashirilgan havola"
    if at_m:
        return "yashirilgan username"
    if hid_user and (zw or mixed_words(raw) or raw != unicodedata.normalize("NFKC", raw)):
        return "yashirilgan username"
    if mixed_words(raw) >= 2 and (LINK.search(tc) or USER.search(tc) or re.search(r"(kanal|канал|obuna|подпис|reklama|реклама|telegram|bonus|kazino|stavka|pul|заработ)", t)):
        return "harflari almashtirilgan reklama"
    if zw >= 3:
        return "ko'rinmas belgilar bilan yashirilgan matn"
    return None


try:                                                         # 📷 QR-kod (opencv bo'lmasa — shunchaki o'tkazib yuboriladi)
    import cv2
    import numpy as np
    _QR = cv2.QRCodeDetector()
except Exception:                                            # pragma: no cover
    cv2 = None


def has_qr(data: bytes):
    """Rasm ichida QR-kod bormi. True/False; opencv yo'q bo'lsa None."""
    if cv2 is None or not data:
        return None
    try:
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
        if img is None:
            return False
        h, w = img.shape[:2]
        for scale in (1.0, 0.5) if max(h, w) > 900 else (1.0, 2.0):
            im = img if scale == 1.0 else cv2.resize(img, None, fx=scale, fy=scale)
            val, pts, _ = _QR.detectAndDecode(im)
            if val:
                return True
        return False
    except Exception:
        return False
