"""
🕵️ Klon himoyasi — admin, guruh yoki kanal nomini o'g'irlagan akkauntlarni aniqlash.

Nimani taqqoslaydi:
  • Ism — foizda (difflib). Aldamchi harflar (kirill/yunon/maxsus shrift) lotinga aylantiriladi,
    emoji, belgi, bo'sh joy, raqam hisobga olinmaydi.
  • Username — xuddi shunday (sherzod_adrnin ≈ sherzod_admin).
  • Ism ↔ username — kesishgan holda ham.
  • Profil rasmi — dHash (64-bit). Bir xil rasm qayta yuklansa ham ushlanadi.

Kimlarni himoya qiladi: adminlar, guruh nomi, bog'langan kanal nomi, ega qo'shgan nomlar.
"""

import difflib
import io
import re
import unicodedata

# Ko'rinishi lotin harfiga o'xshash belgilar (kirill, yunon, boshqalar)
_HOMO = {
    # kirill
    "а": "a", "в": "b", "е": "e", "ё": "e", "з": "3", "к": "k", "м": "m", "н": "h", "о": "o", "р": "p", "с": "c",
    "т": "t", "у": "y", "х": "x", "ь": "b", "і": "i", "ї": "i", "ј": "j", "ѕ": "s", "ԁ": "d", "ӏ": "l", "ԛ": "q",
    "ԝ": "w", "һ": "h", "ү": "y", "ҡ": "k", "қ": "k", "ң": "h", "ғ": "f", "ө": "o", "ў": "y", "ҳ": "x",
    # yunon
    "α": "a", "β": "b", "ε": "e", "η": "n", "ι": "i", "κ": "k", "μ": "u", "ν": "v", "ο": "o", "ρ": "p", "σ": "o",
    "τ": "t", "υ": "u", "χ": "x", "ω": "w", "ϲ": "c", "ς": "c", "γ": "y", "ʏ": "y",
    # boshqa
    "ı": "i", "ɡ": "g", "ɑ": "a", "ɩ": "i", "ℓ": "l", "ß": "b", "ø": "o", "đ": "d", "ł": "l", "ħ": "h",
    "ʀ": "r", "ɴ": "n", "ᴀ": "a", "ʙ": "b", "ᴄ": "c", "ᴅ": "d", "ᴇ": "e", "ꜰ": "f", "ɢ": "g", "ʜ": "h", "ɪ": "i",
    "ᴊ": "j", "ᴋ": "k", "ʟ": "l", "ᴍ": "m", "ᴏ": "o", "ᴘ": "p", "ǫ": "q", "ꜱ": "s", "ᴛ": "t", "ᴜ": "u", "ᴠ": "v",
    "ᴡ": "w", "ᴢ": "z",
}
_LEET = str.maketrans({"0": "o", "1": "l", "3": "e", "4": "a", "5": "s", "7": "t", "8": "b", "@": "a", "$": "s",
                       "|": "l", "!": "i"})
# kirill → lotin transliteratsiya (Шерзод → sherzod)
_TR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяқўғҳ",
               ["a", "b", "v", "g", "d", "e", "yo", "j", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t",
                "u", "f", "x", "s", "ch", "sh", "sh", "", "i", "", "e", "yu", "ya", "q", "o", "g", "h"]))


def _base(t):
    t = unicodedata.normalize("NFKC", t or "").lower()          # 𝐒𝐡𝐞𝐫𝐳𝐨𝐝 → sherzod, ｓｈｅｒ → sher
    t = "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))   # é → e
    return t


def vis(t):
    """Ko'rinish bo'yicha: Ѕhеrzоd (aralash kirill) → sherzod."""
    t = "".join(_HOMO.get(c, c) for c in _base(t)).translate(_LEET)
    t = re.sub(r"[^a-z]", "", t)
    return t.replace("rn", "m").replace("vv", "w").replace("cl", "d")


def tr(t):
    """Transliteratsiya bo'yicha: Шерзод → sherzod."""
    t = "".join(_TR.get(c, c) for c in _base(t)).translate(_LEET)
    t = re.sub(r"[^a-z]", "", t)
    return t.replace("rn", "m").replace("vv", "w")


_TAGS = re.compile(r"(admin|adm|official|ofitsial|rasmiy|support|yordam|help|bot|real|original|channel|kanal|guruh|group|uz)")


def sim(a, b):
    """0..1 — ikkala usulda ham taqqoslab, eng kattasini oladi."""
    best = 0.0
    for f in (vis, tr):
        x, y = f(a), f(b)
        if len(x) < 3 or len(y) < 3:
            continue
        if x == y:
            return 1.0
        best = max(best, difflib.SequenceMatcher(None, x, y).ratio())
        # "admin", "official", "rasmiy" kabi qo'shimchalarsiz bir xil bo'lsa (Toshkent IT ≈ Toshkent IT Admin)
        cx, cy = _TAGS.sub("", x), _TAGS.sub("", y)
        if len(cx) >= 4 and cx == cy:
            best = max(best, 0.95)
        # biri ikkinchisining ichida, 1-2 harf farq bilan (sherzod ⊂ sherzodd)
        short, long_ = sorted((x, y), key=len)
        if len(short) >= 5 and short in long_ and len(long_) - len(short) <= 2:
            best = max(best, 0.9)
    return best


def uname_core(u):
    """username'dan ortiqcha qo'shimchalarni olib tashlaydi: sherzod_admin_uz → sherzod."""
    u = (u or "").lower()
    u = re.sub(r"(_?(official|admin|adm|support|help|bot|uz|real|original|rasmiy))+$", "", u)
    return u


# ───────── profil rasmi: dHash ─────────
def dhash(raw: bytes):
    try:
        from PIL import Image
    except Exception:
        return None
    try:
        im = Image.open(io.BytesIO(raw)).convert("L").resize((9, 8))
        px = list(im.getdata())
        bits = 0
        for row in range(8):
            for col in range(8):
                bits = (bits << 1) | (px[row * 9 + col] > px[row * 9 + col + 1])
        return bits
    except Exception:
        return None


def hdist(a, b):
    return bin(a ^ b).count("1") if a is not None and b is not None else 99


def collage(left: bytes | None, right: bytes | None):
    """Ikki profil rasmini yonma-yon: chapda shubhali, o'ngda asl. PNG bytes yoki None."""
    if not left and not right:
        return None
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None
    W, H, S = 960, 500, 360
    bg = Image.new("RGB", (W, H), (14, 19, 28))
    d = ImageDraw.Draw(bg)

    def put(raw, x, ring):
        y = (H - S) // 2
        d.ellipse((x - 8, y - 8, x + S + 8, y + S + 8), fill=ring)
        if raw:
            try:
                im = Image.open(io.BytesIO(raw)).convert("RGB").resize((S, S))
                mask = Image.new("L", (S, S), 0)
                ImageDraw.Draw(mask).ellipse((0, 0, S, S), fill=255)
                bg.paste(im, (x, y), mask)
                return
            except Exception:
                pass
        d.ellipse((x, y, x + S, y + S), fill=(40, 48, 62))            # rasm yo'q — siluet
        d.ellipse((x + S * .34, y + S * .2, x + S * .66, y + S * .52), fill=(92, 104, 124))
        d.chord((x + S * .18, y + S * .58, x + S * .82, y + S * 1.1), 180, 360, fill=(92, 104, 124))

    put(left, 70, (239, 68, 68))          # shubhali — qizil halqa
    put(right, W - 70 - S, (34, 197, 94))  # asl — yashil halqa
    cx, cy = W // 2, H // 2
    d.ellipse((cx - 46, cy - 46, cx + 46, cy + 46), fill=(245, 158, 11), outline=(14, 19, 28), width=6)
    for dy in (-11, 11):                   # ≈ belgisi
        d.arc((cx - 24, cy + dy - 9, cx, cy + dy + 9), 180, 360, fill="white", width=7)
        d.arc((cx, cy + dy - 9, cx + 24, cy + dy + 9), 0, 180, fill="white", width=7)
    out = io.BytesIO()
    bg.save(out, "PNG")
    return out.getvalue()


def label(x, kind="text"):
    """Taqqoslash natijasini so'z bilan."""
    if x is None:
        return "yo'q"
    if kind == "photo":
        if x <= 6:
            return "bir xil ✅"
        if x <= 12:
            return "o'xshash"
        return "farq qiladi"
    if x >= 0.995:
        return "bir xil ✅"
    if x >= 0.6:
        return f"o'xshash ({int(round(x * 100))}%)"
    return "farq qiladi"
