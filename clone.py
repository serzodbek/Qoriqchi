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
def _prep(raw):
    """Rasmni markazdan kvadrat qilib qirqadi (profil rasmlari doira bo'lib ko'rinadi)."""
    from PIL import Image, ImageOps
    im = Image.open(io.BytesIO(raw))
    im.draft("RGB", (256, 256))
    im = ImageOps.exif_transpose(im).convert("RGB")
    return ImageOps.fit(im, (256, 256), Image.LANCZOS)


def _phash(gray32):
    """pHash: 32×32 kulrang → DCT → past chastotali 8×8 (DC dan tashqari) → median bilan 64 bit.
    Siqish, o'lcham va yorqinlik o'zgarishiga chidamli, turli rasmlarni esa yaxshi ajratadi."""
    import math
    N, K = 32, 8
    px = list(gray32.getdata())
    cos = [[math.cos((2 * x + 1) * u * math.pi / (2 * N)) for x in range(N)] for u in range(K)]
    rows = [[sum(px[r * N + x] * cos[u][x] for x in range(N)) for u in range(K)] for r in range(N)]
    coef = [rows_u for rows_u in ([sum(rows[y][u] * cos[v][y] for y in range(N)) for u in range(K)] for v in range(K))]
    flat = [coef[v][u] for v in range(K) for u in range(K)][1:]       # DC (o'rtacha yorqinlik) tashlanadi
    med = sorted(flat)[len(flat) // 2]
    bits = 0
    for c in flat:
        bits = (bits << 1) | (c > med)
    return bits


def dhash(raw: bytes):
    """Rasm «barmoq izi»: shakl (pHash 63 bit + dHash 64 bit) va ranglar (4×4 to'r)."""
    try:
        from PIL import Image
    except Exception:
        return None
    try:
        im = _prep(raw)
        g = im.convert("L")
        ph = _phash(g.resize((32, 32), Image.LANCZOS))
        px = list(g.resize((9, 8), Image.LANCZOS).getdata())
        dh = 0
        for r in range(8):
            for c in range(8):
                dh = (dh << 1) | (px[r * 9 + c] > px[r * 9 + c + 1])
        col = tuple(x for p_ in im.resize((4, 4), resample=4).getdata() for x in p_)   # 4 = BOX: o'rtacha rang
        return (ph, dh, col)
    except Exception:
        return None


def hdist(a, b):
    """0 — bir xil … 64 — butunlay boshqa. Chegaralar: ≤6 bir xil, ≤12 o'xshash."""
    if a is None or b is None or a == -1 or b == -1:
        return 99
    if not isinstance(a, tuple) or not isinstance(b, tuple) or len(a) != 3 or len(b) != 3:
        return 99                                    # eski formatdagi kesh
    # shakl: pHash (chidamli) va dHash (sezgir) o'rtachasi; rang: 4×4 to'r farqi. Kattasi olinadi.
    shape = (bin(a[0] ^ b[0]).count("1") * 64 / 63 + bin(a[1] ^ b[1]).count("1")) / 2
    color = sum(abs(x - y) for x, y in zip(a[2], b[2])) / len(a[2]) / 255 * 64 * 2
    return round(max(shape, color), 1)


def collage(left: bytes | None, right: bytes | None, dist=None, l_lab="Shubhali", r_lab="Asl"):
    """Ikki profil rasmi yonma-yon: chapda shubhali, o'ngda asl. O'rtada natija belgisi. PNG bytes yoki None."""
    if not left and not right:
        return None
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        return None
    W, H, S = 960, 540, 340
    bg = Image.new("RGB", (W, H), (14, 19, 28))
    d = ImageDraw.Draw(bg)
    try:
        here = __import__("pathlib").Path(__file__).parent
        font = next((ImageFont.truetype(str(p), 34) for p in (here / "Inter-SemiBold.otf", here / "fonts" / "Inter-SemiBold.otf")
                     if p.exists()), None) or ImageFont.load_default()
    except Exception:
        font = ImageFont.load_default()
    y = 60

    def put(raw, x, ring, lab):
        d.ellipse((x - 9, y - 9, x + S + 9, y + S + 9), fill=ring)
        ok = False
        if raw:
            try:
                im = _prep(raw).resize((S, S), Image.LANCZOS)
                mask = Image.new("L", (S * 2, S * 2), 0)
                ImageDraw.Draw(mask).ellipse((0, 0, S * 2, S * 2), fill=255)
                bg.paste(im, (x, y), mask.resize((S, S), Image.LANCZOS))
                ok = True
            except Exception:
                pass
        if not ok:                                         # rasm yo'q yoki yashirilgan — siluet
            d.ellipse((x, y, x + S, y + S), fill=(40, 48, 62))
            d.ellipse((x + S * .34, y + S * .2, x + S * .66, y + S * .52), fill=(92, 104, 124))
            d.chord((x + S * .18, y + S * .58, x + S * .82, y + S * 1.1), 180, 360, fill=(92, 104, 124))
        d.text((x + S / 2, y + S + 52), lab, font=font, fill=ring, anchor="mm")

    put(left, 80, (239, 68, 68), l_lab)
    put(right, W - 80 - S, (34, 197, 94), r_lab)
    # o'rtadagi belgi: = bir xil, ≈ o'xshash, ≠ farq qiladi, ? solishtirib bo'lmadi
    if dist is None or dist >= 99:
        sym, col = "?", (100, 116, 139)
    elif dist <= 6:
        sym, col = "=", (239, 68, 68)
    elif dist <= 12:
        sym, col = "≈", (245, 158, 11)
    else:
        sym, col = "≠", (100, 116, 139)
    cx, cy = W // 2, y + S // 2
    d.ellipse((cx - 48, cy - 48, cx + 48, cy + 48), fill=col, outline=(14, 19, 28), width=7)
    try:
        here = __import__("pathlib").Path(__file__).parent
        big = next((ImageFont.truetype(str(p), 64) for p in (here / "Inter-Bold.otf", here / "fonts" / "Inter-Bold.otf")
                    if p.exists()), None)
    except Exception:
        big = None
    if big:
        d.text((cx, cy - 4), sym, font=big, fill="white", anchor="mm")
    else:
        d.text((cx, cy), sym, fill="white", anchor="mm")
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
