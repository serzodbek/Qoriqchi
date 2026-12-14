"""
📊 Kanal statistikasi — /stats

  • Foydalanuvchi botni kanaliga admin qiladi va kanalni tanlaydi.
  • Bot egasining texnik akkauntlaridan biri (Avto xabarda ulangan, 3 tagacha) kanalga vaqtincha kiradi,
    bot uni admin qiladi (Telegram rasmiy statistikasi uchun), postlar 01.01 dan bugungacha o'qiladi,
    keyin akkaunt kanaldan o'zi chiqib ketadi.
  • Natija — bitta chiroyli rasm (PNG) + qisqa matn.
"""

import asyncio
import io
import json
import logging
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger("stats")
HERE = Path(__file__).parent
import re
RX_LIST = "👍 👎 ❤ 🔥 🥰 👏 😁 🤔 🤯 😱 🤬 😢 🎉 🤩 🤮 💩 🙏 👌 🕊 🤡 🥱 🥴 😍 🐳 ❤‍🔥 🌚 🌭 💯 🤣 ⚡ 🍌 🏆 💔 🤨 😐 🍓 🍾 💋 🖕 😈 😴 😭 🤓 👻 👨‍💻 👀 🎃 🙈 😇 😨 🤝 ✍ 🤗 🫡 🎅 🎄 ☃ 💅 🤪 🗿 🆒 💘 🙉 🦄 😘 💊 🙊 😎 👾 🤷‍♂ 🤷 🤷‍♀ 😡 ⭐ ✅".split()
RX_POS = {e: ((i % 10) * 72, (i // 10) * 72) for i, e in enumerate(RX_LIST)}
EMO = re.compile("[\U0001F000-\U0001FFFF\u2600-\u27BF\uFE0F\u200D\u2B00-\u2BFF]")
FONT_DIR = HERE / "fonts"

try:
    from telethon import functions, types, errors
    HAVE_TL = True
except Exception:
    HAVE_TL = False

# ───────── rasm matnlari (4 til) ─────────
TXT = {
    "uz": {"lv": ["Afsonaviy kanal", "Super faol kanal", "Faol kanal", "O'sayotgan kanal"], "title": "Kanal statistikasi", "period": "{a} — {b}", "subs": "Obunachilar", "posts": "Postlar",
           "views": "Ko'rishlar", "avg": "O'rtacha ko'rish", "react": "Reaksiyalar", "fwd": "Ulashishlar",
           "growth": "Obunachilar o'sishi", "monthly": "Oylar bo'yicha ko'rishlar", "top": "Eng ko'p ko'rilgan postlar",
           "mfull": ["Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul", "Avgust", "Sentyabr", "Oktyabr", "Noyabr", "Dekabr"], "rxt": "Eng ko'p bosilgan reaksiyalar", "norx": "reaksiya yo'q", "perday": "Kuniga o'rtacha post", "bestm": "Eng faol oy", "submon": "Obunachilar oyma-oy", "joined": "qo'shildi", "left": "chiqdi", "net": "sof o'sish",
           "nosub": "Oyma-oy obunachilar uchun botga «Admin qo'shish» huquqini bering", "er": "Faollik (ER)", "nostat": "rasmiy statistika yopiq",
           "days": ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"],
           "months": ["Yan", "Fev", "Mar", "Apr", "May", "Iyn", "Iyl", "Avg", "Sen", "Okt", "Noy", "Dek"], "nopost": "post yo'q"},
    "ru": {"lv": ["Легендарный канал", "Суперактивный канал", "Активный канал", "Растущий канал"], "title": "Статистика канала", "period": "{a} — {b}", "subs": "Подписчики", "posts": "Посты",
           "views": "Просмотры", "avg": "Средний охват", "react": "Реакции", "fwd": "Репосты",
           "growth": "Рост подписчиков", "monthly": "Просмотры по месяцам", "top": "Самые просматриваемые посты",
           "mfull": ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"], "rxt": "Самые популярные реакции", "norx": "реакций нет", "perday": "Постов в день", "bestm": "Самый активный месяц", "submon": "Подписчики по месяцам", "joined": "пришли", "left": "ушли", "net": "чистый рост",
           "nosub": "Для подписчиков по месяцам дайте боту право «Добавлять админов»", "er": "Вовлечённость (ER)", "nostat": "официальная статистика закрыта",
           "days": ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"],
           "months": ["Янв", "Фев", "Мар", "Апр", "Май", "Июн", "Июл", "Авг", "Сен", "Окт", "Ноя", "Дек"], "nopost": "нет постов"},
    "en": {"lv": ["Legendary channel", "Super active channel", "Active channel", "Growing channel"], "title": "Channel statistics", "period": "{a} — {b}", "subs": "Subscribers", "posts": "Posts",
           "views": "Views", "avg": "Avg. views", "react": "Reactions", "fwd": "Shares",
           "growth": "Subscriber growth", "monthly": "Views by month", "top": "Most viewed posts",
           "mfull": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"], "rxt": "Most used reactions", "norx": "no reactions", "perday": "Posts per day", "bestm": "Most active month", "submon": "Subscribers by month", "joined": "joined", "left": "left", "net": "net growth",
           "nosub": "For monthly subscribers give the bot the \"Add admins\" right", "er": "Engagement (ER)", "nostat": "official stats are closed",
           "days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
           "months": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], "nopost": "no posts"},
}


def T(lang):
    if lang == "cyr":
        import i18n
        base = TXT["uz"]
        return {k: ([i18n.cyrl(x) for x in v] if isinstance(v, list) else i18n.cyrl(v)) for k, v in base.items()}
    return TXT.get(lang, TXT["uz"])


# ───────── rang uslublari ─────────
THEMES = {
    "dark": dict(BG=(10, 14, 20), CARD=(20, 27, 38), LINE=(40, 50, 66), INK=(241, 245, 249), MUTED=(139, 152, 171),
                 TRACK=(30, 40, 56), SIG=(90, 104, 124), G1=(30, 64, 140), G2=(8, 70, 90), GA=0.75,
                 ACC=(59, 130, 246), ACC2=(6, 182, 212), GOLD=(251, 191, 36), GREEN=(52, 211, 153)),
    "light": dict(BG=(244, 246, 250), CARD=(255, 255, 255), LINE=(226, 232, 240), INK=(15, 23, 42), MUTED=(100, 116, 139),
                  TRACK=(236, 240, 245), SIG=(148, 163, 184), G1=(191, 219, 254), G2=(204, 251, 241), GA=0.8,
                  ACC=(37, 99, 235), ACC2=(8, 145, 178), GOLD=(217, 119, 6), GREEN=(5, 150, 105)),
    "blue": dict(BG=(12, 26, 66), CARD=(22, 42, 96), LINE=(44, 70, 140), INK=(240, 246, 255), MUTED=(160, 182, 226),
                 TRACK=(32, 56, 120), SIG=(120, 146, 200), G1=(59, 90, 220), G2=(110, 60, 200), GA=0.7,
                 ACC=(96, 165, 250), ACC2=(34, 211, 238), GOLD=(252, 211, 77), GREEN=(74, 222, 128)),
}
LV_COL = [(168, 85, 247), (251, 191, 36), (203, 213, 225), (217, 119, 6)]


def level(info, r):
    """Kanal darajasi: 0 afsonaviy … 3 o'sayotgan."""
    subs = info.get("subs") or 0
    er = (r["views"] / r["posts"] / subs * 100) if r["posts"] and subs else 0
    pd = r["posts"] / max(1, info.get("days", 1))
    gr = (info.get("subs_delta") or 0) / subs if subs else 0
    pts = (3 if er >= 30 else 2 if er >= 15 else 1 if er >= 5 else 0) + (2 if pd >= 2 else 1 if pd >= 0.5 else 0) \
        + (2 if gr >= 0.3 else 1 if gr >= 0.1 else 0)
    return 0 if pts >= 6 else 1 if pts >= 4 else 2 if pts >= 2 else 3


def fmt(n):
    n = int(n or 0)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M".replace(".0M", "M")
    if n >= 10_000:
        return f"{n / 1000:.1f}K".replace(".0K", "K")
    return f"{n:,}".replace(",", " ")


# ───────── ma'lumot yig'ish (texnik akkaunt orqali) ─────────
async def _graph(cl, g, all_series=False):
    """StatsGraph → [(ts, qiymat)] (birinchi qator) yoki {nom: [(ts, qiymat)]}."""
    try:
        if isinstance(g, types.StatsGraphAsync):
            g = await cl(functions.stats.LoadAsyncGraphRequest(token=g.token))
        if not isinstance(g, types.StatsGraph):
            return {} if all_series else []
        d = json.loads(g.json.data)
        cols = {c[0]: c[1:] for c in d.get("columns", [])}
        xs = cols.get("x") or []
        names = d.get("names", {})
        series = {names.get(k, k): [(int(x) / 1000, int(y)) for x, y in zip(xs, v)] for k, v in cols.items() if k != "x"}
        if all_series:
            return series
        return next(iter(series.values()), [])
    except Exception as e:
        log.info("graph: %s", e)
        return {} if all_series else []


async def collect(cl, entity, since_ts, tz, promoted):
    """Kanal postlarini (since_ts dan) va iloji bo'lsa rasmiy statistikani o'qiydi."""
    r = {"posts": 0, "views": 0, "fwd": 0, "react": 0, "month": defaultdict(lambda: [0, 0]),
         "wd": defaultdict(lambda: [0, 0]), "hr": defaultdict(lambda: [0, 0]), "top": [], "growth": [], "official": False,
         "fol": defaultdict(lambda: [0, 0]), "rx": defaultdict(int)}
    n = 0
    async for m in cl.iter_messages(entity, limit=5000):
        if m.date.timestamp() < since_ts:
            break
        if m.action:
            continue
        n += 1
        v = m.views or 0
        rc = 0
        for x in (m.reactions.results if m.reactions else []):
            rc += x.count
            emo = getattr(x.reaction, "emoticon", None)
            r["rx"][(emo or "⭐").replace("\ufe0f", "")] += x.count     # premium (custom) reaksiya — ⭐
        d = m.date.astimezone(tz)
        r["posts"] += 1
        r["views"] += v
        r["fwd"] += m.forwards or 0
        r["react"] += rc
        key = f"{d.year}-{d.month:02d}"
        r["month"][key][0] += 1
        r["month"][key][1] += v
        r["wd"][d.weekday()][0] += 1
        r["wd"][d.weekday()][1] += v
        r["hr"][d.hour][0] += 1
        r["hr"][d.hour][1] += v
        snip = EMO.sub("", (m.message or "").replace("\n", " ")).strip()[:70]
        r["top"].append((v, m.id, snip, d.strftime("%d.%m")))
        if n % 200 == 0:
            await asyncio.sleep(0.5)
    r["top"] = sorted(r["top"], reverse=True)[:3]
    if promoted:
        try:
            st = await cl(functions.stats.GetBroadcastStatsRequest(channel=entity))
            r["growth"] = [p for p in await _graph(cl, st.growth_graph) if p[0] >= since_ts - 86400]
            fol = await _graph(cl, st.followers_graph, True)          # qo'shildi / chiqdi (kunlik)
            keys = list(fol.keys())
            for i, k in enumerate(keys[:2]):
                for ts, v in fol[k]:
                    if ts >= since_ts:
                        dt = datetime.fromtimestamp(ts, tz)
                        r["fol"][f"{dt.year}-{dt.month:02d}"][0 if i == 0 else 1] += v
            r["official"] = True
        except Exception as e:
            log.info("rasmiy statistika: %s", e)
    return r


# ───────── rasm ─────────
def _fonts():
    from PIL import ImageFont

    def f(name, size):
        for base in (FONT_DIR, HERE):                  # fonts/ papka yoki repo ildizi
            try:
                return ImageFont.truetype(str(base / name), size)
            except Exception:
                pass
        if True:
            try:
                return ImageFont.load_default(size=size)
            except Exception:
                return ImageFont.load_default()
    return lambda w, s: f({"b": "Inter-Bold.otf", "s": "Inter-SemiBold.otf", "r": "Inter-Regular.otf"}[w], s)


def render(info, r, lang, bot_username, logo=None, theme="dark"):
    """1920×1080 gorizontal PNG hisobot."""
    from PIL import Image, ImageDraw, ImageFilter
    t = T(lang)
    F = _fonts()
    W, H = 1920, 1080
    TH = THEMES.get(theme, THEMES["dark"])
    BG, CARD, LINE, INK, MUTED = TH["BG"], TH["CARD"], TH["LINE"], TH["INK"], TH["MUTED"]
    ACC, ACC2, GOLD, GREEN, TRACK = TH["ACC"], TH["ACC2"], TH["GOLD"], TH["GREEN"], TH["TRACK"]
    im = Image.new("RGB", (W, H), BG)
    glow = Image.new("RGB", (W, H), BG)
    gd = ImageDraw.Draw(glow)
    gd.ellipse((1240, -300, 2100, 460), fill=TH["G1"])
    gd.ellipse((-300, -200, 420, 380), fill=TH["G2"])
    im = Image.blend(im, glow.filter(ImageFilter.GaussianBlur(120)), TH["GA"])
    d = ImageDraw.Draw(im)

    def rr(box, rad=28, fill=CARD, outline=LINE):
        d.rounded_rectangle(box, rad, fill=fill, outline=outline, width=2)

    def txt(xy, s, font, fill=INK, anchor="la"):
        d.text(xy, s, font=font, fill=fill, anchor=anchor)

    def fit(s, font, maxw):
        if d.textlength(s, font=font) <= maxw:
            return s
        while s and d.textlength(s + "…", font=font) > maxw:
            s = s[:-1]
        return s + "…"

    # sarlavha
    x0 = 60
    if logo:
        try:
            lg = Image.open(io.BytesIO(logo)).convert("RGB").resize((112, 112))
            mask = Image.new("L", (112, 112), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, 112, 112), fill=255)
            im.paste(lg, (60, 60), mask)
            x0 = 196
        except Exception:
            pass
    if x0 == 60:
        d.ellipse((60, 60, 172, 172), fill=ACC)
        txt((116, 116), (info["title"][:1] or "?").upper(), F("b", 54), fill=(255, 255, 255), anchor="mm")
        x0 = 196
    txt((x0, 66), fit(info["title"], F("b", 46), W - x0 - 640), F("b", 46))
    txt((x0, 126), (("@" + info["username"]) if info.get("username") else t["title"]), F("s", 28), fill=MUTED)
    txt((60, 205), t["title"].upper(), F("b", 24), fill=ACC2)
    txt((W - 60, 205), t["period"].format(a=info["from"], b=info["to"]), F("s", 24), fill=MUTED, anchor="ra")

    # 🏅 kanal darajasi (nishon)
    lv = level(info, r)
    lc = LV_COL[lv]
    lab = t["lv"][lv].upper()
    lf = F("b", 26)
    pw = int(d.textlength(lab, font=lf)) + 130
    bx1, by0 = W - 60, 72
    bx0 = bx1 - pw
    d.rounded_rectangle((bx0, by0, bx1, by0 + 84), 42, fill=CARD, outline=lc, width=3)
    cx, cy, R = bx0 + 46, by0 + 42, 28
    d.ellipse((cx - R, cy - R, cx + R, cy + R), fill=lc)
    import math
    pts = [(cx + (15 if k % 2 == 0 else 6.5) * math.sin(k * math.pi / 5), cy - (15 if k % 2 == 0 else 6.5) * math.cos(k * math.pi / 5))
           for k in range(10)]
    d.polygon(pts, fill=(255, 255, 255))
    txt((bx0 + 92, cy), lab, lf, fill=lc if theme != "light" or lv != 2 else MUTED, anchor="lm")

    # ⬅ chap ustun: asosiy raqamlar (3×2)
    LW = 960                      # chap ustun eni
    cards = [(t["subs"], fmt(info["subs"]), info.get("subs_delta")), (t["posts"], fmt(r["posts"]), None),
             (t["views"], fmt(r["views"]), None), (t["avg"], fmt(r["views"] / r["posts"] if r["posts"] else 0), None),
             (t["react"], fmt(r["react"]), None), (t["fwd"], fmt(r["fwd"]), None)]
    gap = 20
    cw, chh, y = (LW - 2 * gap) // 3, 140, 250
    for i, (lab, val, delta) in enumerate(cards):
        cx, cy = 60 + (i % 3) * (cw + gap), y + (i // 3) * (chh + gap)
        rr((cx, cy, cx + cw, cy + chh))
        txt((cx + 24, cy + 20), fit(lab, F("s", 22), cw - 48), F("s", 22), fill=MUTED)
        txt((cx + 24, cy + 54), val, F("b", 50))
        if delta:
            col = GREEN if delta > 0 else (251, 113, 133)
            txt((cx + cw - 22, cy + 24), f"{'+' if delta > 0 else ''}{fmt(delta)}", F("b", 22), fill=col, anchor="ra")

    months = sorted(r["month"].items())
    try:
        atlas = Image.open(HERE / "reactions.png").convert("RGBA")
    except Exception:
        atlas = None

    # faollik, kuniga post, eng faol oy
    y = 570
    er = (r["views"] / r["posts"] / info["subs"] * 100) if r["posts"] and info["subs"] else 0
    days = max(1, info.get("days", 1))
    bm = max(months, key=lambda kv: kv[1][1], default=None)
    for i, (lab, val, col) in enumerate(((t["er"], f"{er:.1f}%", GOLD), (t["perday"], f"{r['posts'] / days:.1f}", ACC2),
                                         (t["bestm"], t["mfull"][int(bm[0][5:]) - 1] if bm else "—", GREEN))):
        cx = 60 + i * (cw + gap)
        rr((cx, y, cx + cw, y + 140))
        txt((cx + 24, y + 20), fit(lab, F("s", 22), cw - 48), F("s", 22), fill=MUTED)
        fs = 50 if len(val) < 7 else 40
        txt((cx + 24, y + 54 + (50 - fs) // 2), fit(val, F("b", fs), cw - 48), F("b", fs), fill=col)

    # 🏆 top postlar
    y = 730
    rr((60, y, 60 + LW, H - 60))
    txt((84, y + 22), t["top"], F("b", 28))
    for i, (v, mid, snip, dt) in enumerate(r["top"][:3]):
        yy = y + 78 + i * 66
        d.ellipse((84, yy, 124, yy + 40), fill=[GOLD, (203, 213, 225), (217, 119, 6)][i])
        txt((104, yy + 20), str(i + 1), F("b", 22), fill=(10, 14, 20), anchor="mm")
        txt((144, yy - 2), fit(snip or "—", F("s", 24), LW - 144 - 160), F("s", 24))
        txt((144, yy + 30), dt, F("r", 18), fill=MUTED)
        txt((60 + LW - 24, yy + 4), fmt(v), F("b", 28), anchor="ra")
    if not r["top"]:
        txt((60 + LW // 2, y + 160), t["nopost"], F("s", 26), fill=MUTED, anchor="mm")

    # ➡ o'ng ustun: eng ko'p bosilgan reaksiyalar
    X0, X1, y = 60 + LW + 30, W - 60, 250
    rr((X0, y, X1, H - 60))
    txt((X0 + 28, y + 26), t["rxt"], F("b", 30))
    rx = sorted(r["rx"].items(), key=lambda kv: -kv[1])[:5]
    tot = sum(r["rx"].values()) or 1
    txt((X1 - 28, y + 32), fmt(sum(r["rx"].values())), F("b", 26), fill=MUTED, anchor="ra")
    mx = rx[0][1] if rx else 1
    for i, (e, c) in enumerate(rx):
        yy = y + 110 + i * 132
        pos = RX_POS.get(e)
        if atlas and pos:
            icon = atlas.crop((pos[0], pos[1], pos[0] + 72, pos[1] + 72)).resize((76, 76))
            im.paste(icon, (X0 + 28, yy), icon)
        else:
            d.ellipse((X0 + 28, yy, X0 + 104, yy + 76), fill=TRACK)
        bx0, bx1 = X0 + 130, X1 - 190
        d.rounded_rectangle((bx0, yy + 22, bx1, yy + 54), 16, fill=TRACK)
        d.rounded_rectangle((bx0, yy + 22, bx0 + max(32, int((bx1 - bx0) * c / mx)), yy + 54), 16,
                            fill=[GOLD, ACC, ACC2, (167, 139, 250), GREEN][i])
        txt((X1 - 28, yy + 6), fmt(c), F("b", 34), anchor="ra")
        txt((X1 - 28, yy + 48), f"{c / tot * 100:.0f}%", F("s", 22), fill=MUTED, anchor="ra")
    if not rx:
        txt(((X0 + X1) // 2, 600), t["norx"], F("s", 28), fill=MUTED, anchor="mm")

    # imzo
    txt((W - 60, H - 30), f"@{bot_username}", F("s", 22), fill=TH["SIG"], anchor="rm")
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()
