"""
🤖 YORDAMCHI (@Yordamrbot) — guruh va kanal boshqaruv boti + Web App

Railway o'zgaruvchilari:
  BOT_TOKEN   — @BotFather tokeni (majburiy)
  API_ID, API_HASH — my.telegram.org dan (faqat "Avto xabar" uchun)
  SECRET_KEY  — ixtiyoriy, Avto xabar sessiyalarini shifrlash kaliti (bo'lmasa tokendan olinadi)
Domen: Settings → Networking → Generate Domain.  Volume: /data
"""

import asyncio
import hashlib
import hmac
import html
import json
import logging
import os
import random
import re
import shutil
import sqlite3
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatMemberStatus, ChatType, ParseMode
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeChat, CallbackQuery,
                           ChatJoinRequest, ChatMemberUpdated, ChatPermissions, InlineKeyboardButton,
                           InlineKeyboardMarkup, InputMediaVideo, MenuButtonWebApp, Message, WebAppInfo)

from premium import PremiumEmoji, PremiumMiddleware

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("yordamchi")

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
SECRET_KEY = os.getenv("SECRET_KEY") or BOT_TOKEN
OWNER_ID = 8750786548
_dom = os.getenv("WEBAPP_URL") or os.getenv("RAILWAY_PUBLIC_DOMAIN", "")
WEBAPP_URL = (_dom if _dom.startswith("http") else f"https://{_dom}" if _dom else "").rstrip("/")
PORT = int(os.getenv("PORT", "8080"))
HAS_VOLUME = bool(os.getenv("DATA_DIR")) or Path("/data").is_dir()
DATA_DIR = Path(os.getenv("DATA_DIR") or (Path("/data") if Path("/data").is_dir() else Path(__file__).parent))
DB_PATH = DATA_DIR / ("qoriqchi.db" if (DATA_DIR / "qoriqchi.db").exists() else "yordamchi.db")
HERE = Path(__file__).parent
TZ = timezone(timedelta(hours=5))
REF_NEED, PRO_DAYS = 7, 7

bot = Bot(BOT_TOKEN or "0:x", default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True))
dp = Dispatcher()

# 💎 Premium emoji: bot xabarlari va Web App uchun alohida
_old = DATA_DIR / "emoji_map.json"
if _old.exists() and not (DATA_DIR / "emoji_bot.json").exists():
    shutil.copy(_old, DATA_DIR / "emoji_bot.json")
PE_BOT = PremiumEmoji(DATA_DIR / "emoji_bot.json", DATA_DIR / "emoji_cache")
PE_APP = PremiumEmoji(DATA_DIR / "emoji_app.json", DATA_DIR / "emoji_cache")
bot.session.middleware(PremiumMiddleware(PE_BOT))
BOT_USERNAME = ""
BOT_ID = 0

# ═══════════════════════ Baza ═══════════════════════
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE IF NOT EXISTS groups(chat_id INTEGER PRIMARY KEY, title TEXT, cfg TEXT, cnt TEXT DEFAULT '{}',
  mem INTEGER DEFAULT 0, mem_at REAL DEFAULT 0, active INTEGER DEFAULT 1, added REAL, type TEXT DEFAULT 'group',
  username TEXT);
CREATE TABLE IF NOT EXISTS members(chat_id INTEGER, user_id INTEGER, name TEXT, joined REAL, adds INTEGER DEFAULT 0,
  seen REAL, username TEXT, premium INTEGER DEFAULT 0, msgs INTEGER DEFAULT 0, warns INTEGER DEFAULT 0,
  PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS activity(chat_id INTEGER, user_id INTEGER, week TEXT, cnt INTEGER DEFAULT 0,
  PRIMARY KEY(chat_id, user_id, week));
CREATE TABLE IF NOT EXISTS stats(chat_id INTEGER, day TEXT, members INTEGER DEFAULT 0, joins INTEGER DEFAULT 0,
  spam INTEGER DEFAULT 0, sub INTEGER DEFAULT 0, PRIMARY KEY(chat_id, day));
CREATE TABLE IF NOT EXISTS requests(chat_id INTEGER, user_id INTEGER, name TEXT, username TEXT, ts REAL,
  photo INTEGER, acc TEXT, ok INTEGER, status TEXT DEFAULT 'pending', PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY, owner INTEGER, data TEXT, sent INTEGER DEFAULT 0,
  last REAL DEFAULT 0, msgs TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS users(user_id INTEGER PRIMARY KEY, name TEXT, username TEXT, first_seen REAL,
  ref_by INTEGER, refs INTEGER DEFAULT 0, refs_total INTEGER DEFAULT 0, pro_until REAL DEFAULT 0,
  lang TEXT DEFAULT 'uz', blocked INTEGER DEFAULT 0, notif_seen REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS logs(id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, ts REAL, kind TEXT,
  user_id INTEGER, name TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS notifs(id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, ts REAL, kind TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS videos(sec TEXT PRIMARY KEY, file_id TEXT);
CREATE INDEX IF NOT EXISTS logs_chat ON logs(chat_id, ts);
CREATE INDEX IF NOT EXISTS notifs_chat ON notifs(chat_id, ts);
""")
for _t, _c in (("requests", "quiz INTEGER"), ("requests", "qstate TEXT"), ("groups", "type TEXT DEFAULT 'group'"), ("groups", "username TEXT"), ("members", "username TEXT"),
               ("members", "premium INTEGER DEFAULT 0"), ("members", "msgs INTEGER DEFAULT 0"),
               ("members", "warns INTEGER DEFAULT 0")):
    try:
        db.execute(f"ALTER TABLE {_t} ADD COLUMN {_c}")
    except sqlite3.OperationalError:
        pass
db.commit()


def q(sql, *a):
    return db.execute(sql, a).fetchall()


def q1(sql, *a):
    return db.execute(sql, a).fetchone()


def ex(sql, *a):
    cur = db.execute(sql, a)
    db.commit()
    return cur


def today(off=0):
    return (datetime.now(TZ) - timedelta(days=off)).strftime("%Y-%m-%d")


def week_key(off=0):
    y, w, _ = (datetime.now(TZ) - timedelta(weeks=off)).isocalendar()
    return f"{y}-{w:02d}"


def stat_add(chat_id, field, n=1):
    ex(f"INSERT INTO stats(chat_id, day, {field}) VALUES(?,?,?) "
       f"ON CONFLICT(chat_id, day) DO UPDATE SET {field}={field}+excluded.{field}", chat_id, today(), n)


# ═══════════════════════ Ega sozlamalari (matnlar) ═══════════════════════
DEFAULTS = {
    "bot_name": "Yordamchi",
    "features": ["⚡ Guruhingizni to'liq boshqarish", "🛡 Spam va reklamadan himoya", "📢 Majburiy obuna ulash",
                 "📥 Zayavkalarni avtomatik tasdiqlash", "⏰ Avto xabar yuborish",
                 "🕵️ Admin nomidan firibgarlik qilganlarni chiqaradi"],
    "txt_force": "⚠️ {ism}, guruhda yozish uchun avval quyidagilarga obuna bo'ling 👇",
    "txt_wel": "👋 Assalomu alaykum, {ism}!\n«{guruh}» guruhiga xush kelibsiz 🎉",
    "txt_join_ok": "✅ {ism}, so'rovingiz qabul qilindi!\n«{guruh}» ga xush kelibsiz 🎉",
    "txt_join_wait": "⏳ {ism}, «{guruh}» ga so'rovingiz adminlarga yuborildi. Tez orada ko'rib chiqiladi.",
    "txt_captcha": "👋 {ism}, guruhga xush kelibsiz!\nRobot emasligingizni tasdiqlash uchun pastdagi tugmani bosing 👇",
    "txt_quiz": "👋 {ism}, «{guruh}» ga so'rovingiz keldi!\nOdam ekaningizni tasdiqlash uchun savolga javob bering 👇",
    "guides_text": "🎬 <b>Video qo'llanmalar</b>\n\nKerakli bo'limni tanlang — qo'llanma kanalimizda ochiladi 👇",
    "guides": [],
}


def sget(k):
    r = q1("SELECT v FROM settings WHERE k=?", k)
    return json.loads(r["v"]) if r else DEFAULTS.get(k)


def sset(k, v):
    ex("INSERT OR REPLACE INTO settings(k, v) VALUES(?,?)", k, json.dumps(v, ensure_ascii=False))


# ═══════════════════════ Guruh sozlamalari ═══════════════════════
def default_cfg():
    return {
        "spam": {"links": True, "ads": True, "forward": False, "flood": True, "mention": True, "media": False,
                 "chan": True},
        "words": ["kazino", "stavka"],
        "fake": {"on": True, "nophoto": False, "newacc": True, "arabic": True, "premium": False},
        "captcha": {"on": False},
        "imp": True, "alert": True,
        "force": {"on": False, "list": [], "test": False},
        "add": {"on": False, "need": 3},
        "join": {"auto": True, "mode": "check", "delay": 0},
        "wel": {"on": True},
        "rules": "1. Reklama taqiqlanadi\n2. Haqorat taqiqlanadi\n3. Bir-biringizni hurmat qiling",
        "svc": True,
    }


_cfg_cache = {}


def get_group(chat_id):
    return q1("SELECT * FROM groups WHERE chat_id=?", chat_id)


def cfg(chat_id):
    c = _cfg_cache.get(chat_id)
    if c is None:
        r = get_group(chat_id)
        c = default_cfg()
        if r and r["cfg"]:
            for k, v in json.loads(r["cfg"]).items():
                if isinstance(v, dict) and isinstance(c.get(k), dict):
                    c[k].update(v)
                else:
                    c[k] = v
        _cfg_cache[chat_id] = c
    return c


def cnt(chat_id):
    r = get_group(chat_id)
    return json.loads(r["cnt"] or "{}") if r else {}


def cnt_add(chat_id, key, n=1, sub=None):
    c = cnt(chat_id)
    if sub is None:
        c[key] = c.get(key, 0) + n
    else:
        c.setdefault(key, {})
        c[key][sub] = c[key].get(sub, 0) + n
    ex("UPDATE groups SET cnt=? WHERE chat_id=?", json.dumps(c), chat_id)


def register_group(chat):
    typ = "channel" if chat.type == ChatType.CHANNEL else "group"
    if not get_group(chat.id):
        ex("INSERT INTO groups(chat_id, title, cfg, added, type, username) VALUES(?,?,?,?,?,?)", chat.id, chat.title,
           json.dumps(default_cfg(), ensure_ascii=False), time.time(), typ, chat.username)
        log.info("➕ Yangi %s: %s (%s)", typ, chat.title, chat.id)
    else:
        ex("UPDATE groups SET title=?, active=1, type=?, username=? WHERE chat_id=?", chat.title, typ,
           chat.username, chat.id)


def migrate_group(old, new):
    """Oddiy guruh supergroup'ga aylanganda ID o'zgaradi — hamma narsani yangi ID'ga ko'chiramiz."""
    if old == new or not get_group(old):
        return
    o = get_group(old)
    if get_group(new):
        ex("UPDATE groups SET cfg=?, cnt=?, added=? WHERE chat_id=?", o["cfg"], o["cnt"], o["added"], new)
        ex("DELETE FROM groups WHERE chat_id=?", old)
    else:
        ex("UPDATE groups SET chat_id=? WHERE chat_id=?", new, old)
    for t in ("members", "activity", "stats", "requests", "logs", "notifs"):
        try:
            ex(f"UPDATE OR IGNORE {t} SET chat_id=? WHERE chat_id=?", new, old)
            ex(f"DELETE FROM {t} WHERE chat_id=?", old)
        except Exception as e:
            log.warning("migrate %s: %s", t, e)
    for r in q("SELECT id, data FROM posts"):
        p = json.loads(r["data"])
        if old in p.get("groups", []):
            p["groups"] = [new if x == old else x for x in p["groups"]]
            ex("UPDATE posts SET data=? WHERE id=?", json.dumps(p, ensure_ascii=False), r["id"])
    _cfg_cache.pop(old, None)
    _cfg_cache.pop(new, None)
    _admins.pop(old, None)
    log.info("🔁 Guruh ko'chirildi: %s → %s", old, new)


# ═══════════════════════ Yordamchilar ═══════════════════════
_admins = {}


async def admin_list(chat_id):
    c = _admins.get(chat_id)
    if c and time.time() - c[0] < 300:
        return c[1]
    try:
        mems = await bot.get_chat_administrators(chat_id)
        lst = [m.user for m in mems]
        _rights[chat_id] = {m.user.id: m for m in mems}
    except Exception:
        lst = c[1] if c else []
    _admins[chat_id] = (time.time(), lst)
    return lst


_rights = {}
RIGHT_NAME = {"can_restrict_members": "a'zolarni cheklash", "can_delete_messages": "xabarlarni o'chirish",
              "can_pin_messages": "xabar mahkamlash", "can_change_info": "guruh ma'lumotlarini o'zgartirish"}


async def has_right(chat_id, uid, right):
    """Admin aynan shu huquqqa egami? Ega — hammasiga; anonim admin — ruxsat."""
    if uid in (1087968824, 777000):
        return True
    await admin_list(chat_id)
    m = _rights.get(chat_id, {}).get(uid)
    if not m:
        return False
    if m.status == ChatMemberStatus.CREATOR:
        return True
    return bool(getattr(m, right, False))


async def check_right(msg, right):
    """Admin emas yoki huquqi yo'q bo'lsa — aytib, False qaytaradi."""
    if not await is_admin(msg.chat.id, msg.from_user.id):
        await reply_tmp(msg, "⛔ Bu buyruq faqat adminlar uchun.", 15)
        return False
    if right and not await has_right(msg.chat.id, msg.from_user.id, right):
        await reply_tmp(msg, f"⛔ Sizda bu guruhda <b>«{RIGHT_NAME[right]}»</b> huquqi yo'q.", 20)
        return False
    return True


async def admins(chat_id):
    return {u.id for u in await admin_list(chat_id)}


async def is_admin(chat_id, uid):
    if uid in (1087968824, 777000):  # anonim admin, bog'langan kanal
        return True
    return uid in await admins(chat_id)


def uname(u):
    return " ".join(x for x in (u.first_name, u.last_name) if x) or "Foydalanuvchi"


def mention(u):
    return f'<a href="tg://user?id={u.id}">{html.escape(uname(u))}</a>'


def fill(txt, u=None, chat_title=None, mem=None, name=None):
    t = html.escape(txt or "")
    if u is not None:
        t = t.replace("{ism}", mention(u))
    elif name is not None:
        t = t.replace("{ism}", html.escape(name))
    if chat_title is not None:
        t = t.replace("{guruh}", html.escape(chat_title))
    if mem is not None:
        t = t.replace("{soni}", f"{mem:,}".replace(",", " "))
    return t


async def later_delete(chat_id, mid, sec):
    await asyncio.sleep(sec)
    try:
        await bot.delete_message(chat_id, mid)
    except Exception:
        pass


_tasks = set()


def bg(coro):
    t = asyncio.create_task(coro)
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


def log_add(chat_id, kind, user=None, note="", name=None, uid=None):
    ex("INSERT INTO logs(chat_id, ts, kind, user_id, name, note) VALUES(?,?,?,?,?,?)", chat_id, time.time(), kind,
       user.id if user else uid, uname(user) if user else name, note)


async def notify(chat_id, kind, text, dm=True):
    """Bildirishnoma: ilovadagi 🔔 ga yoziladi va guruh adminlariga (botni ochganlarga) shaxsiy xabar boradi."""
    ex("INSERT INTO notifs(chat_id, ts, kind, text) VALUES(?,?,?,?)", chat_id, time.time(), kind, text)
    if not dm:
        return
    g = get_group(chat_id)
    title = html.escape(g["title"]) if g else ""
    ids = await admins(chat_id) if g and g["type"] == "group" else set()
    ids.add(OWNER_ID) if not ids else None
    for uid in ids:
        if not q1("SELECT 1 FROM users WHERE user_id=? AND blocked=0", uid):
            continue
        try:
            await bot.send_message(uid, f"🔔 <b>{title}</b>\n{text}")
        except Exception:
            ex("UPDATE users SET blocked=1 WHERE user_id=?", uid)
        await asyncio.sleep(0.05)


_notified = {}
_err_sent = deque(maxlen=20)


async def report_error(text):
    """❗ Xatolar egaga shaxsiy xabar bo'lib keladi (bir xil xato soatiga 1 marta)."""
    key = text[:80]
    if not once(("err", key), 3600):
        return
    try:
        await bot.send_message(OWNER_ID, f"❗ <b>Xato:</b>\n<code>{html.escape(text[:3000])}</code>")
    except Exception:
        pass


class OwnerErrors(logging.Handler):
    def emit(self, record):
        if record.levelno < logging.ERROR or record.name.startswith(("aiohttp.access",)):
            return
        try:
            asyncio.get_running_loop().create_task(report_error(f"{record.name}: {record.getMessage()}"))
        except RuntimeError:
            pass


@dp.errors()
async def on_error(event):
    e = getattr(event, "exception", event)
    log.error("handler xatosi: %r", e)
    return True


def once(key, sec):
    """Bir xil ogohlantirishni tez-tez yubormaslik uchun."""
    if time.time() - _notified.get(key, 0) < sec:
        return False
    _notified[key] = time.time()
    return True


# Akkaunt yoshini ID bo'yicha taxminlash (Telegram yoshini bermaydi)
_ID_AGE = [(0, 1376e6), (1e8, 1420e6), (5e8, 1515e6), (1e9, 1575e6), (1.5e9, 1609e6), (2e9, 1627e6), (5e9, 1646e6),
           (5.5e9, 1659e6), (6e9, 1677e6), (6.5e9, 1696e6), (7e9, 1709e6), (7.5e9, 1727e6), (8e9, 1743e6),
           (8.5e9, 1762e6), (9e9, 1783e6)]


def acc_created(uid):
    for (a, ta), (b, tb) in zip(_ID_AGE, _ID_AGE[1:]):
        if uid <= b:
            return ta + (uid - a) / (b - a) * (tb - ta)
    a, ta = _ID_AGE[-2]
    b, tb = _ID_AGE[-1]
    return min(time.time(), tb + (uid - b) / (b - a) * (tb - ta))


def acc_label(uid):
    d = (time.time() - acc_created(uid)) / 86400
    if d < 30:
        return "yangi"
    if d < 365:
        return f"~{int(d // 30)} oy"
    return f"~{int(d // 365)} yil"


STRANGE = re.compile(r"[؀-ۿݐ-ݿ一-鿿぀-ヿ가-힯฀-๿]")


async def check_user(chat_id, u):
    """(shubhali?, rasm bor?, yosh matni). Faqat yoqilgan tekshiruvlar hisobga olinadi."""
    f = cfg(chat_id)["fake"]
    photo = True
    try:
        photo = (await bot.get_user_profile_photos(u.id, limit=1)).total_count > 0
    except Exception:
        pass
    bad = False
    if f.get("on", True):
        if u.is_bot:
            bad = True
        if f.get("arabic") and STRANGE.search(uname(u)):
            bad = True
        is_new = time.time() - acc_created(u.id) < 30 * 86400
        if f.get("newacc") and f.get("nophoto"):
            bad = bad or (is_new and not photo)
        elif f.get("newacc"):
            bad = bad or is_new
        elif f.get("nophoto"):
            bad = bad or not photo
    return bad, photo, acc_label(u.id)


# ── Taqiqlangan so'zlar va o'xshash ismlar: kirill → lotin, raqam → harf
_CYR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяқўғҳ",
                ["a", "b", "v", "g", "d", "e", "yo", "j", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t",
                 "u", "f", "x", "s", "ch", "sh", "sh", "", "i", "", "e", "yu", "ya", "q", "o", "g", "h"]))
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "|": "l"})


def norm(t):
    t = "".join(_CYR.get(c, c) for c in (t or "").lower()).translate(_LEET)
    return re.sub(r"[^a-z]", "", t)


def bad_word(text, words):
    n = norm(text)
    return next((w for w in words if norm(w) and norm(w) in n), None)


async def impersonates(chat_id, u):
    """Oddiy a'zo ismi yoki username'i admin'nikiga deyarli bir xil bo'lsa — firibgar."""
    if not cfg(chat_id).get("imp", True):
        return None
    me_n, me_u = norm(uname(u)).replace("rn", "m"), norm(u.username or "")
    for a in await admin_list(chat_id):
        if a.id == u.id or a.is_bot:
            continue
        an, au = norm(uname(a)).replace("rn", "m"), norm(a.username or "")
        if (len(an) >= 4 and me_n == an) or (len(au) >= 4 and me_u == au):
            return a
    return None


LINK_RE = re.compile(r"(https?://|www\.|t\.me/|telegram\.me/|\b[a-z0-9-]+\.(com|ru|uz|net|org|me|io)\b)", re.I)
_flood = defaultdict(lambda: deque(maxlen=6))
_sub_ok = {}
_warned = {}          # (chat, uid) -> (vaqt, xabar_id)
_bot_in = {}          # kanal -> (vaqt, bot admin?)
_linked = {}          # guruh -> (vaqt, bog'langan kanal ID)


async def mute(chat_id, uid, sec):
    try:
        await bot.restrict_chat_member(chat_id, uid, ChatPermissions(can_send_messages=False),
                                       until_date=int(time.time() + sec))
        return True
    except Exception as e:
        log.warning("mute: %s", e)
        return False


async def unmute(chat_id, uid):
    try:
        perms = (await bot.get_chat(chat_id)).permissions or ChatPermissions(
            can_send_messages=True, can_send_other_messages=True, can_add_web_page_previews=True)
        await bot.restrict_chat_member(chat_id, uid, perms)
        return True
    except Exception as e:
        log.warning("unmute: %s", e)
        return False


async def bot_admin_in(ch):
    c = _bot_in.get(ch)
    if c and time.time() - c[0] < 600:
        return c[1]
    try:
        m = await bot.get_chat_member(ch, BOT_ID)
        ok = m.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
    except Exception:
        ok = False
    _bot_in[ch] = (time.time(), ok)
    return ok


async def is_sub(ch, uid):
    """True/False — obuna holati; None — tekshirib bo'lmadi (bot kanalda admin emas)."""
    try:
        m = await bot.get_chat_member(ch, uid)
    except Exception as e:
        log.warning("obuna tekshirib bo'lmadi %s: %s", ch, e)
        return None
    return m.status in (ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR) or (
        m.status == ChatMemberStatus.RESTRICTED and getattr(m, "is_member", False))


async def missing_subs(chat_id, uid, fresh=False):
    lst = cfg(chat_id)["force"]["list"]
    key = (chat_id, uid)
    if not fresh and key in _sub_ok and time.time() - _sub_ok[key] < 300:
        return []
    miss = []
    for c in lst:
        s = await is_sub(c["id"], uid)
        if s is None:
            if once(("noadm", chat_id, c["id"]), 6 * 3600):
                bg(notify(chat_id, "warn", f"⚠️ Bot <b>{html.escape(c['id'])}</b> da admin emas — majburiy obuna "
                                           "shu kanal uchun ishlamayapti. Botni kanalga admin qilib qo'shing."))
            continue    # tekshirib bo'lmasa guruh qulflanib qolmasin
        if not s:
            miss.append(c)
    if not miss:
        _sub_ok[key] = time.time()
    return miss


def sub_kb(chat_id, uid, lst):
    rows = [[InlineKeyboardButton(text=f"{'📢' if c.get('t') != 'guruh' else '👥'} {c['id']}",
                                  url=f"https://t.me/{c['id'].lstrip('@')}")] for c in lst]
    rows.append([InlineKeyboardButton(text="✅ Tekshirish", callback_data=f"chk:{chat_id}:{uid}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def warn(msg, text, kb=None, sec=40):
    key = (msg.chat.id, msg.from_user.id)
    old = _warned.get(key)
    if old and time.time() - old[0] < 20:
        return            # bir odamga ketma-ket ogohlantirish yubormaymiz
    try:
        m = await msg.answer(text, reply_markup=kb)
        _warned[key] = (time.time(), m.message_id)
        bg(later_delete(m.chat.id, m.message_id, sec))
    except Exception:
        pass


async def delete(msg, spam=True):
    try:
        await msg.delete()
        if spam:
            stat_add(msg.chat.id, "spam")
        return True
    except Exception:
        return False


async def linked_channel(chat_id):
    c = _linked.get(chat_id)
    if c and time.time() - c[0] < 3600:
        return c[1]
    try:
        lid = (await bot.get_chat(chat_id)).linked_chat_id
    except Exception:
        lid = None
    _linked[chat_id] = (time.time(), lid)
    return lid


def touch_user(u, ref_by=None):
    """Bot foydalanuvchisini yozib qo'yadi. Yangi bo'lsa True."""
    if q1("SELECT 1 FROM users WHERE user_id=?", u.id):
        ex("UPDATE users SET name=?, username=?, blocked=0 WHERE user_id=?", uname(u), u.username, u.id)
        return False
    ex("INSERT INTO users(user_id, name, username, first_seen, ref_by) VALUES(?,?,?,?,?)", u.id, uname(u),
       u.username, time.time(), ref_by)
    return True


def is_pro(uid):
    r = q1("SELECT pro_until FROM users WHERE user_id=?", uid)
    return bool(r and r["pro_until"] > time.time())


# ═══════════════════════ Guruh: a'zolar (chat_member) ═══════════════════════
GROUPS = F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP})
JOINED = (ChatMemberStatus.MEMBER, ChatMemberStatus.RESTRICTED, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
_raid_in = defaultdict(deque)
_raid_out = defaultdict(deque)
_captcha = {}         # (chat, uid) -> xabar_id


def _in(st):
    return st.status in JOINED and (st.status != ChatMemberStatus.RESTRICTED or getattr(st, "is_member", True))


@dp.my_chat_member()
async def on_bot_status(ev: ChatMemberUpdated):
    st = ev.new_chat_member.status
    if ev.chat.type == ChatType.PRIVATE:
        if st == ChatMemberStatus.KICKED:
            ex("UPDATE users SET blocked=1 WHERE user_id=?", ev.chat.id)
        return
    if st in (ChatMemberStatus.LEFT, ChatMemberStatus.KICKED):
        ex("UPDATE groups SET active=0 WHERE chat_id=?", ev.chat.id)
        if ev.from_user and q1("SELECT 1 FROM users WHERE user_id=? AND blocked=0", ev.from_user.id):
            try:
                await bot.send_message(ev.from_user.id, f"❌ <b>Bot «{html.escape(ev.chat.title or '')}» dan "
                                                        "chiqarildi.</b>\n\nQaytadan qo'shish uchun botni guruhga "
                                                        "qo'shib, admin huquqini bering.", reply_markup=add_kb())
            except Exception:
                pass
        return
    register_group(ev.chat)
    _admins.pop(ev.chat.id, None)
    if ev.chat.type == ChatType.CHANNEL:
        return
    if st == ChatMemberStatus.ADMINISTRATOR:
        await bot.send_message(ev.chat.id, f"🛡 <b>{html.escape(sget('bot_name'))} ishga tushdi!</b>\n\nSozlamalar "
                                           f"botning shaxsiy chatidagi ilovada: @{BOT_USERNAME}")
    else:
        await bot.send_message(ev.chat.id, "🛡 Salom! Ishlashim uchun meni <b>admin</b> qiling "
                                           "(xabarlarni o'chirish, a'zolarni cheklash va taklif qilish huquqi bilan).")


@dp.chat_member()
async def on_member(ev: ChatMemberUpdated):
    chat, u = ev.chat, ev.new_chat_member.user
    if chat.type == ChatType.CHANNEL:
        register_group(chat)
        if _in(ev.new_chat_member) and not _in(ev.old_chat_member):
            stat_add(chat.id, "members")
        return
    if chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP) or u.id == BOT_ID:
        return
    register_group(chat)
    was, now = _in(ev.old_chat_member), _in(ev.new_chat_member)
    c = cfg(chat.id)
    t = time.time()
    if now and not was:                       # ➕ kirdi
        ex("INSERT INTO members(chat_id, user_id, name, joined, seen, username, premium) VALUES(?,?,?,?,?,?,?) "
           "ON CONFLICT(chat_id, user_id) DO UPDATE SET joined=excluded.joined, name=excluded.name, "
           "username=excluded.username, premium=excluded.premium",
           chat.id, u.id, uname(u), t, t, u.username, int(bool(u.is_premium)))
        stat_add(chat.id, "members")
        adder = ev.from_user
        added = adder and adder.id != u.id and not ev.via_join_request and not u.is_bot
        log_add(chat.id, "join", u, note=f"qo'shdi: {uname(adder)}" if added else "")
        if added:                             # 👥 kim kimni qo'shdi
            ex("INSERT INTO members(chat_id, user_id, name, joined, adds, seen) VALUES(?,?,?,?,1,?) "
               "ON CONFLICT(chat_id, user_id) DO UPDATE SET adds=adds+1, name=excluded.name",
               chat.id, adder.id, uname(adder), t, t)
        # 🚨 ommaviy kirish
        dq = _raid_in[chat.id]
        dq.append(t)
        while dq and t - dq[0] > 60:
            dq.popleft()
        if c.get("alert", True) and len(dq) >= 15 and once(("raid", chat.id), 600):
            bg(notify(chat.id, "alert", f"🚨 Bir daqiqada <b>{len(dq)} ta</b> odam kirdi — nakrutka yoki hujum bo'lishi "
                                        "mumkin. Kapchani yoqishni tavsiya qilamiz."))
        if u.is_bot or (added and await is_admin(chat.id, adder.id)):
            return
        # 🕵️ admin nomini o'g'irlash
        a = await impersonates(chat.id, u)
        if a:
            try:
                await bot.ban_chat_member(chat.id, u.id)
                log_add(chat.id, "ban", u, note=f"admin {uname(a)} nomidan")
                bg(notify(chat.id, "imp", f"🕵️ {html.escape(uname(u))} admin <b>{html.escape(uname(a))}</b> nomini "
                                          "o'g'irlagani uchun chiqarildi."))
            except Exception:
                pass
            return
        # 🧟 soxta akkaunt
        bad, _, _ = await check_user(chat.id, u)
        if bad and not ev.via_join_request:
            try:
                await bot.ban_chat_member(chat.id, u.id)
                await bot.unban_chat_member(chat.id, u.id, only_if_banned=True)
                cnt_add(chat.id, "fake")
                log_add(chat.id, "kick", u, note="soxta akkaunt")
                return
            except Exception:
                pass
        # 🤖 kapcha
        if c["captcha"].get("on"):
            await captcha_start(chat, u)
            return
        if c["wel"]["on"]:
            await welcome(chat, u)
    elif was and not now:                     # ➖ chiqdi
        st = ev.new_chat_member.status
        kind = "ban" if st == ChatMemberStatus.KICKED else "leave"
        if kind == "leave" or (ev.from_user and ev.from_user.id != BOT_ID):
            log_add(chat.id, kind, u, note=f"kim: {uname(ev.from_user)}" if kind == "ban" and ev.from_user else "")
        dq = _raid_out[chat.id]
        dq.append(t)
        while dq and t - dq[0] > 300:
            dq.popleft()
        if c.get("alert", True) and len(dq) >= 15 and once(("exodus", chat.id), 1800):
            bg(notify(chat.id, "alert", f"📉 5 daqiqada <b>{len(dq)} ta</b> a'zo chiqib ketdi."))


async def captcha_start(chat, u):
    await mute(chat.id, u.id, 3600)
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🤖 Men robot emasman",
                                                                     callback_data=f"cap:{chat.id}:{u.id}")]])
    try:
        m = await bot.send_message(chat.id, fill(sget("txt_captcha"), u, chat.title), reply_markup=kb)
    except Exception:
        return
    _captcha[(chat.id, u.id)] = m.message_id
    bg(captcha_timeout(chat.id, u.id, m.message_id))


async def captcha_timeout(chat_id, uid, mid, sec=120):
    await asyncio.sleep(sec)
    if _captcha.pop((chat_id, uid), None) is None:
        return
    try:
        await bot.delete_message(chat_id, mid)
    except Exception:
        pass
    try:
        await bot.ban_chat_member(chat_id, uid)
        await bot.unban_chat_member(chat_id, uid, only_if_banned=True)
        log_add(chat_id, "kick", uid=uid, name=str(uid), note="kapchadan o'tmadi")
        cnt_add(chat_id, "fake")
    except Exception:
        pass


@dp.callback_query(F.data.startswith("cap:"))
async def captcha_ok(cb: CallbackQuery):
    _, chat_id, uid = cb.data.split(":")
    chat_id, uid = int(chat_id), int(uid)
    if cb.from_user.id != uid:
        return await cb.answer("Bu tugma siz uchun emas 🙂", show_alert=True)
    _captcha.pop((chat_id, uid), None)
    await unmute(chat_id, uid)
    await cb.answer("✅ Rahmat! Endi yozishingiz mumkin.")
    try:
        await cb.message.delete()
    except Exception:
        pass
    if cfg(chat_id)["wel"]["on"]:
        await welcome(cb.message.chat, cb.from_user)


_last_wel = {}


async def welcome(chat, u):
    c = cfg(chat.id)
    mem = await member_count(chat.id)
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text="📜 Guruh qoidalari", callback_data=f"rules:{chat.id}")]]) if c["rules"].strip() else None
    try:
        m = await bot.send_message(chat.id, fill(sget("txt_wel"), u, chat.title, mem), reply_markup=kb)
    except Exception:
        return
    old = _last_wel.get(chat.id)
    _last_wel[chat.id] = m.message_id
    if old:
        bg(later_delete(chat.id, old, 0))
    bg(later_delete(chat.id, m.message_id, 300))


@dp.message(F.migrate_to_chat_id)
async def on_migrate(msg: Message):
    migrate_group(msg.chat.id, msg.migrate_to_chat_id)


@dp.message(GROUPS, F.new_chat_members | F.left_chat_member)
async def on_service(msg: Message):
    register_group(msg.chat)
    if cfg(msg.chat.id)["svc"]:
        await delete(msg, spam=False)


@dp.callback_query(F.data.startswith("rules:"))
async def show_rules(cb: CallbackQuery):
    r = cfg(int(cb.data.split(":")[1]))["rules"].strip() or "Qoidalar yozilmagan."
    await cb.answer(r[:190], show_alert=True)


@dp.callback_query(F.data.startswith("chk:"))
async def check_sub_btn(cb: CallbackQuery):
    _, chat_id, uid = cb.data.split(":")
    chat_id, uid = int(chat_id), int(uid)
    if cb.from_user.id != uid:
        return await cb.answer("Bu tugma siz uchun emas 🙂", show_alert=True)
    miss = await missing_subs(chat_id, uid, fresh=True)
    if miss:
        return await cb.answer("❌ Hali obuna bo'lmagansiz: " + ", ".join(c["id"] for c in miss), show_alert=True)
    for ch in cfg(chat_id)["force"]["list"]:
        cnt_add(chat_id, "sub", 1, ch["id"])
    stat_add(chat_id, "sub")
    _warned.pop((chat_id, uid), None)
    await cb.answer("✅ Rahmat! Endi yozishingiz mumkin.", show_alert=True)
    try:
        await cb.message.delete()
    except Exception:
        pass


# ═══════════════════════ Admin buyruqlari ═══════════════════════
def parse_dur(s, default=3600):
    m = re.fullmatch(r"(\d+)\s*([mhd]|daq|soat|kun)?", (s or "").strip().lower())
    if not m:
        return default
    n, u = int(m.group(1)), m.group(2) or "m"
    return n * {"m": 60, "daq": 60, "h": 3600, "soat": 3600, "d": 86400, "kun": 86400}[u]


def dur_txt(sec):
    if sec >= 86400:
        return f"{sec // 86400} kun"
    if sec >= 3600:
        return f"{sec // 3600} soat"
    return f"{max(1, sec // 60)} daqiqa"


async def reply_tmp(msg, text, sec=60):
    try:
        m = await msg.reply(text)
        bg(later_delete(m.chat.id, m.message_id, sec))
    except Exception:
        pass


async def admin_target(msg: Message, right="can_restrict_members"):
    """Buyruqni huquqi bor admin yozganini va kimga javob qilinganini tekshiradi."""
    if not await check_right(msg, right):
        return None
    r = msg.reply_to_message
    if not r or not r.from_user:
        await reply_tmp(msg, "↩️ Buyruqni kerakli odamning xabariga <b>javob</b> qilib yozing.", 20)
        return None
    if r.sender_chat and r.sender_chat.id != msg.chat.id:
        return r.sender_chat
    if await is_admin(msg.chat.id, r.from_user.id):
        await reply_tmp(msg, "🙅 Adminga bu buyruqni qo'llab bo'lmaydi.", 15)
        return None
    return r.from_user


@dp.message(GROUPS, Command("ban"))
async def cmd_ban(msg: Message):
    t = await admin_target(msg)
    if not t:
        return
    try:
        if hasattr(t, "first_name"):
            await bot.ban_chat_member(msg.chat.id, t.id)
            log_add(msg.chat.id, "ban", t, note=f"admin: {uname(msg.from_user)}")
            await reply_tmp(msg, f"⛔ {mention(t)} guruhdan chiqarildi.")
        else:
            await bot.ban_chat_sender_chat(msg.chat.id, t.id)
            await reply_tmp(msg, f"⛔ {html.escape(t.title or '')} kanali bloklandi.")
    except Exception:
        await reply_tmp(msg, "❗ Botda a'zolarni chiqarish huquqi yo'q.")


@dp.message(GROUPS, Command("unban"))
async def cmd_unban(msg: Message, command: CommandObject):
    if not await check_right(msg, "can_restrict_members"):
        return
    uid = msg.reply_to_message.from_user.id if msg.reply_to_message and msg.reply_to_message.from_user else None
    if not uid and command.args and command.args.strip().lstrip("-").isdigit():
        uid = int(command.args.strip())
    if not uid:
        return await reply_tmp(msg, "↩️ Xabarga javob qiling yoki ID yozing: <code>/unban 123456</code>")
    try:
        await bot.unban_chat_member(msg.chat.id, uid, only_if_banned=True)
        await reply_tmp(msg, "✅ Blokdan chiqarildi — endi guruhga qayta kira oladi.")
    except Exception:
        await reply_tmp(msg, "❗ Bajarib bo'lmadi.")


@dp.message(GROUPS, Command("mute"))
async def cmd_mute(msg: Message, command: CommandObject):
    t = await admin_target(msg)
    if not t or not hasattr(t, "first_name"):
        return
    sec = parse_dur(command.args, 3600)
    if await mute(msg.chat.id, t.id, sec):
        log_add(msg.chat.id, "mute", t, note=dur_txt(sec))
        await reply_tmp(msg, f"🔇 {mention(t)} {dur_txt(sec)} yoza olmaydi.")
    else:
        await reply_tmp(msg, "❗ Botda a'zolarni cheklash huquqi yo'q.")


@dp.message(GROUPS, Command("unmute"))
async def cmd_unmute(msg: Message):
    t = await admin_target(msg)
    if t and hasattr(t, "first_name") and await unmute(msg.chat.id, t.id):
        await reply_tmp(msg, f"🔊 {mention(t)} endi yoza oladi.")


@dp.message(GROUPS, Command("warn"))
async def cmd_warn(msg: Message, command: CommandObject):
    t = await admin_target(msg)
    if not t or not hasattr(t, "first_name"):
        return
    ex("INSERT INTO members(chat_id, user_id, name, warns, seen) VALUES(?,?,?,1,?) "
       "ON CONFLICT(chat_id, user_id) DO UPDATE SET warns=warns+1", msg.chat.id, t.id, uname(t), time.time())
    w = q1("SELECT warns FROM members WHERE chat_id=? AND user_id=?", msg.chat.id, t.id)["warns"]
    why = f"\nSabab: {html.escape(command.args)}" if command.args else ""
    log_add(msg.chat.id, "warn", t, note=f"{w}/3")
    if w >= 3:
        ex("UPDATE members SET warns=0 WHERE chat_id=? AND user_id=?", msg.chat.id, t.id)
        await mute(msg.chat.id, t.id, 86400)
        log_add(msg.chat.id, "mute", t, note="3 ta ogohlantirish")
        await reply_tmp(msg, f"🔇 {mention(t)} 3 ta ogohlantirish oldi — 1 kun yoza olmaydi.{why}", 120)
    else:
        await reply_tmp(msg, f"⚠️ {mention(t)} ogohlantirildi ({w}/3).{why}", 120)


@dp.message(GROUPS, Command("report"))
async def cmd_report(msg: Message):
    r = msg.reply_to_message
    await delete(msg, spam=False)
    if not r:
        return
    link = (f"https://t.me/{msg.chat.username}/{r.message_id}" if msg.chat.username
            else f"https://t.me/c/{str(msg.chat.id).replace('-100', '')}/{r.message_id}")
    who = uname(r.from_user) if r.from_user else "?"
    bg(notify(msg.chat.id, "report", f"🚩 {html.escape(uname(msg.from_user))} shikoyat qildi: "
                                     f"{html.escape(who)} xabari — <a href=\"{link}\">ko'rish</a>"))
    try:
        m = await bot.send_message(msg.chat.id, "✅ Shikoyatingiz adminlarga yuborildi.")
        bg(later_delete(msg.chat.id, m.message_id, 15))
    except Exception:
        pass


async def need_admin(msg: Message, need_reply=True, right=None):
    if not await check_right(msg, right):
        return False
    if need_reply and not msg.reply_to_message:
        await reply_tmp(msg, "↩️ Buyruqni kerakli xabarga <b>javob</b> qilib yozing.", 15)
        return False
    return True


@dp.message(GROUPS, Command("del"))
async def cmd_del(msg: Message):
    if not await need_admin(msg, right="can_delete_messages"):
        return
    try:
        await msg.reply_to_message.delete()
    except Exception:
        return await reply_tmp(msg, "❗ O'chirib bo'lmadi — botda xabarlarni o'chirish huquqi yo'q.")
    await delete(msg, spam=False)


@dp.message(GROUPS, Command("pin"))
async def cmd_pin(msg: Message, command: CommandObject):
    if not await need_admin(msg, right="can_pin_messages"):
        return
    quiet = (command.args or "").strip().lower() in ("jim", "silent", "s")
    try:
        await bot.pin_chat_message(msg.chat.id, msg.reply_to_message.message_id, disable_notification=quiet)
        await delete(msg, spam=False)
    except Exception:
        await reply_tmp(msg, "❗ Mahkamlab bo'lmadi — botda xabar mahkamlash huquqi yo'q.")


@dp.message(GROUPS, Command("unpin"))
async def cmd_unpin(msg: Message):
    if not await need_admin(msg, need_reply=False, right="can_pin_messages"):
        return
    try:
        if msg.reply_to_message:
            await bot.unpin_chat_message(msg.chat.id, message_id=msg.reply_to_message.message_id)
        else:
            await bot.unpin_chat_message(msg.chat.id)
        await reply_tmp(msg, "📌 Mahkamdan yechildi.", 15)
    except Exception:
        await reply_tmp(msg, "❗ Bajarib bo'lmadi — botda xabar mahkamlash huquqi yo'q.")


LOCKED = ChatPermissions(can_send_messages=False, can_send_audios=False, can_send_documents=False,
                         can_send_photos=False, can_send_videos=False, can_send_video_notes=False,
                         can_send_voice_notes=False, can_send_polls=False, can_send_other_messages=False,
                         can_add_web_page_previews=False)
OPEN = ChatPermissions(can_send_messages=True, can_send_audios=True, can_send_documents=True, can_send_photos=True,
                       can_send_videos=True, can_send_video_notes=True, can_send_voice_notes=True, can_send_polls=True,
                       can_send_other_messages=True, can_add_web_page_previews=True)


async def unlock_chat(chat_id, by_timer=False):
    c = cnt(chat_id)
    perms = c.pop("lock_perm", None)
    c.pop("lock_until", None)
    ex("UPDATE groups SET cnt=? WHERE chat_id=?", json.dumps(c), chat_id)
    try:
        await bot.set_chat_permissions(chat_id, ChatPermissions(**perms) if perms else OPEN,
                                       use_independent_chat_permissions=True)
        if by_timer:
            await bot.send_message(chat_id, "🔓 Guruh yana ochildi — yozishingiz mumkin.")
        return True
    except Exception as e:
        log.warning("unlock %s: %s", chat_id, e)
        return False


@dp.message(GROUPS, Command("lock"))
async def cmd_lock(msg: Message, command: CommandObject):
    if not await need_admin(msg, need_reply=False, right="can_change_info"):
        return
    dur = parse_dur(command.args, 0) if command.args else 0
    c = cnt(msg.chat.id)
    if "lock_perm" not in c:
        try:
            perms = (await bot.get_chat(msg.chat.id)).permissions
            c["lock_perm"] = perms.model_dump(exclude_none=True) if perms else None
        except Exception:
            c["lock_perm"] = None
    try:
        await bot.set_chat_permissions(msg.chat.id, LOCKED, use_independent_chat_permissions=True)
    except Exception:
        return await reply_tmp(msg, "❗ Yopib bo'lmadi — botda a'zolarni cheklash huquqi yo'q.")
    if dur:
        c["lock_until"] = time.time() + dur
    ex("UPDATE groups SET cnt=? WHERE chat_id=?", json.dumps(c), msg.chat.id)
    log_add(msg.chat.id, "mute", msg.from_user, note=f"guruh yopildi{' · ' + dur_txt(dur) if dur else ''}")
    await msg.answer(f"🔒 <b>Guruh vaqtincha yopildi.</b>\nHozir faqat adminlar yoza oladi."
                     + (f"\n⏱ {dur_txt(dur)}dan keyin o'zi ochiladi." if dur else "\nOchish: /unlock"))


@dp.message(GROUPS, Command("unlock"))
async def cmd_unlock(msg: Message):
    if not await need_admin(msg, need_reply=False, right="can_change_info"):
        return
    if await unlock_chat(msg.chat.id):
        await msg.answer("🔓 Guruh ochildi — yozishingiz mumkin.")
    else:
        await reply_tmp(msg, "❗ Ochib bo'lmadi — botda a'zolarni cheklash huquqi yo'q.")


async def lock_loop():
    while True:
        try:
            for g in q("SELECT chat_id, cnt FROM groups WHERE active=1 AND cnt LIKE '%lock_until%'"):
                u = json.loads(g["cnt"] or "{}").get("lock_until")
                if u and u <= time.time():
                    await unlock_chat(g["chat_id"], by_timer=True)
        except Exception as e:
            log.warning("lock_loop: %s", e)
        await asyncio.sleep(30)


@dp.message(GROUPS, Command("warns"))
async def cmd_warns(msg: Message):
    t = msg.from_user
    r = msg.reply_to_message
    if r and r.from_user and r.from_user.id != t.id:
        if not await is_admin(msg.chat.id, t.id):
            return await reply_tmp(msg, "⛔ Boshqalarning ogohlantirishlarini faqat adminlar ko'radi.", 15)
        t = r.from_user
    m = q1("SELECT warns FROM members WHERE chat_id=? AND user_id=?", msg.chat.id, t.id)
    w = m["warns"] if m else 0
    bar = "🟥" * w + "⬜" * (3 - w)
    tip = "Hech qanday ogohlantirish yo'q 👍" if not w else "3 ta bo'lsa — 1 kun yoza olmaydi."
    await reply_tmp(msg, f"⚠️ {mention(t)}: <b>{w}/3</b> {bar}\n{tip}", 60)


@dp.message(GROUPS, Command("rules", "qoidalar"))
async def rules_cmd(msg: Message):
    r = cfg(msg.chat.id)["rules"].strip()
    await msg.reply("📜 <b>Guruh qoidalari</b>\n\n" + html.escape(r) if r else "Qoidalar hali yozilmagan.")


# ── 👤 /me — foydalanuvchi haqida ma'lumot (shaxsiy xabarga)
async def me_card(chat_id, u, for_admin=False):
    g = get_group(chat_id)
    m = q1("SELECT * FROM members WHERE chat_id=? AND user_id=?", chat_id, u.id)
    wk = q1("SELECT cnt FROM activity WHERE chat_id=? AND user_id=? AND week=?", chat_id, u.id, week_key())
    wcnt = wk["cnt"] if wk else 0
    rank = q1("SELECT COUNT(*)+1 n FROM activity WHERE chat_id=? AND week=? AND cnt>?", chat_id, week_key(), wcnt)["n"] if wcnt else None
    j = q1("SELECT note FROM logs WHERE chat_id=? AND user_id=? AND kind='join' ORDER BY ts DESC LIMIT 1", chat_id, u.id)
    adder = j["note"].replace("qo'shdi: ", "") if j and j["note"].startswith("qo'shdi: ") else None
    try:
        st = (await bot.get_chat_member(chat_id, u.id)).status
    except Exception:
        st = None
    role = {ChatMemberStatus.CREATOR: "👑 guruh egasi", ChatMemberStatus.ADMINISTRATOR: "🛡 admin",
            ChatMemberStatus.RESTRICTED: "🔇 cheklangan", ChatMemberStatus.KICKED: "⛔ chiqarilgan",
            ChatMemberStatus.LEFT: "🚪 chiqib ketgan"}.get(st, "🙋 a'zo")
    t = [f"👤 <b>{html.escape(uname(u))}</b>{' · @' + html.escape(u.username) if u.username else ''}",
         f"🆔 ID: <code>{u.id}</code>",
         f"💎 Telegram Premium: {'ha' if u.is_premium else 'yo‘q'}",
         f"📅 Akkaunt yoshi: {acc_label(u.id)}", "",
         f"<b>🏠 «{html.escape(g['title'] if g else '')}» guruhida:</b>"]
    if m and m["joined"]:
        d = datetime.fromtimestamp(m["joined"], TZ)
        t.append(f"🗓 Qo'shilgan: {d:%d.%m.%Y} ({int((time.time() - m['joined']) // 86400)} kun oldin)")
    if adder:
        t.append(f"👋 Qo'shgan: {html.escape(adder)}")
    t.append(f"💬 Xabarlari: {(m['msgs'] if m else 0):,} ta · shu hafta {wcnt} ta".replace(",", " "))
    if rank:
        t.append(f"🏆 Haftalik reyting: <b>{rank}-o'rin</b>")
    t.append(f"👥 Guruhga qo'shgan odamlari: {m['adds'] if m else 0} ta")
    t.append(f"⚠️ Ogohlantirishlar: {m['warns'] if m else 0} / 3")
    t.append(f"🎖 Maqomi: {role}")
    if for_admin:
        t.insert(0, "🔎 <i>Admin so'rovi bo'yicha</i>\n")
    return "\n".join(t)


async def dm_reply(msg: Message, dm_text, what, deep):
    """Ma'lumotni shaxsiy xabarga yuboradi, guruhda esa reply qilib aytadi (tugmasi bilan)."""
    u = msg.from_user
    try:
        await bot.send_message(u.id, dm_text)
        text = f"📩 {mention(u)}, {what} shaxsiy xabarga yuborildi!\nKo'rish uchun pastdagi tugmani bosing 👇"
        kb = InlineKeyboardMarkup(inline_keyboard=[[btn("🤖 Botga o'tish", "primary", url=f"https://t.me/{BOT_USERNAME}")]])
    except Exception:     # botni hali ochmagan — ochganda o'zi keladi
        text = f"📩 {mention(u)}, {what} shaxsiy xabarga yuboraman.\nBuning uchun avval botni oching — tugmani bosing 👇"
        kb = InlineKeyboardMarkup(inline_keyboard=[[btn("🤖 Botni ochish", "primary",
                                                        url=f"https://t.me/{BOT_USERNAME}?start={deep}")]])
    try:
        m = await msg.reply(text, reply_markup=kb)
        bg(later_delete(msg.chat.id, m.message_id, 60))
    except Exception:
        pass


@dp.message(GROUPS, Command("me", "men"))
async def cmd_me(msg: Message):
    asker = msg.from_user
    target, adm = asker, False
    r = msg.reply_to_message
    if r and r.from_user and r.from_user.id != asker.id and not r.from_user.is_bot:
        if not await is_admin(msg.chat.id, asker.id):
            return await reply_tmp(msg, "⛔ Boshqalar haqida ma'lumotni faqat adminlar ko'ra oladi.", 15)
        target, adm = r.from_user, True
    await dm_reply(msg, await me_card(msg.chat.id, target, adm), "ma'lumotlaringiz", f"me{msg.chat.id}")


# ── 🏆 /top — haftalik faollar
def top_rows(chat_id, n):
    return q("SELECT a.user_id, a.cnt, m.name FROM activity a LEFT JOIN members m ON m.chat_id=a.chat_id AND "
             "m.user_id=a.user_id WHERE a.chat_id=? AND a.week=? ORDER BY a.cnt DESC LIMIT ?", chat_id, week_key(), n)


MEDAL = ["🥇", "🥈", "🥉"]


def top_text(chat_id, uid, n=20):
    g = get_group(chat_id)
    rows = top_rows(chat_id, n)
    lines = [f"🏆 <b>«{html.escape(g['title'] if g else '')}» — haftaning eng faollari</b>", ""]
    for i, r in enumerate(rows):
        me = " ← siz" if r["user_id"] == uid else ""
        lines.append(f"{MEDAL[i] if i < 3 else f'{i + 1}.'} {html.escape(r['name'] or '?')} — <b>{r['cnt']}</b> xabar{me}")
    if not rows:
        lines.append("Bu hafta hali hech kim yozmagan.")
    mine = q1("SELECT cnt FROM activity WHERE chat_id=? AND user_id=? AND week=?", chat_id, uid, week_key())
    if mine and uid not in [r["user_id"] for r in rows]:
        rank = q1("SELECT COUNT(*)+1 n FROM activity WHERE chat_id=? AND week=? AND cnt>?", chat_id, week_key(), mine["cnt"])["n"]
        lines += ["", f"📍 Siz: <b>{rank}-o'rin</b> · {mine['cnt']} xabar"]
    lines += ["", "🔄 Reyting har dushanba yangilanadi."]
    return "\n".join(lines)


@dp.message(GROUPS, Command("top"))
async def cmd_top(msg: Message):
    rows = top_rows(msg.chat.id, 5)
    body = "\n".join(f"{MEDAL[i] if i < 3 else f'{i + 1}.'} {html.escape(r['name'] or '?')} — <b>{r['cnt']}</b>"
                     for i, r in enumerate(rows)) or "Bu hafta hali hech kim yozmagan."
    kb = InlineKeyboardMarkup(inline_keyboard=[[btn("📊 To'liq ro'yxat botda", "primary",
                                                    url=f"https://t.me/{BOT_USERNAME}?start=top{msg.chat.id}")]])
    try:
        m = await msg.reply(f"🏆 <b>Haftaning eng faollari</b>\n\n{body}", reply_markup=kb)
        bg(later_delete(msg.chat.id, m.message_id, 120))
    except Exception:
        pass


# ── 📊 /stat — guruh statistikasi (adminlarga)
def stat_text(chat_id):
    g = get_group(chat_id)
    d = {f: series(chat_id, f, 7) for f in ("members", "joins", "spam")}
    left = q1("SELECT COUNT(*) n FROM logs WHERE chat_id=? AND kind='leave' AND ts>=?", chat_id,
              datetime.now(TZ).replace(hour=0, minute=0, second=0).timestamp())["n"]
    left7 = q1("SELECT COUNT(*) n FROM logs WHERE chat_id=? AND kind='leave' AND ts>=?", chat_id, time.time() - 7 * 86400)["n"]
    pun = q1("SELECT COUNT(*) n FROM logs WHERE chat_id=? AND kind IN ('ban','kick','mute','warn') AND ts>=?", chat_id,
             time.time() - 7 * 86400)["n"]
    top = top_rows(chat_id, 3)
    return "\n".join([
        f"📊 <b>«{html.escape(g['title'] if g else '')}» statistikasi</b>", "",
        f"👥 A'zolar: <b>{g['mem'] if g else 0:,}</b>".replace(",", " "), "",
        "<b>📅 Bugun:</b>",
        f"➕ Kirdi: {d['members'][-1]}   ➖ Chiqdi: {left}",
        f"📥 Zayavka: {d['joins'][-1]}   🛡 Spam o'chirildi: {d['spam'][-1]}", "",
        "<b>🗓 Oxirgi 7 kun:</b>",
        f"➕ Kirdi: {sum(d['members'])}   ➖ Chiqdi: {left7}",
        f"📥 Zayavka: {sum(d['joins'])}   🛡 Spam: {sum(d['spam'])}",
        f"👮 Jazolar: {pun}", "",
        "🏆 Eng faollar: " + (", ".join(html.escape(r["name"] or "?") for r in top) or "—")])


@dp.message(GROUPS, Command("stat"))
async def cmd_stat(msg: Message):
    if not await is_admin(msg.chat.id, msg.from_user.id):
        return await reply_tmp(msg, "⛔ Statistika faqat adminlar uchun.", 15)
    await member_count(msg.chat.id)
    await dm_reply(msg, stat_text(msg.chat.id), "guruh statistikasi", f"st{msg.chat.id}")


# ── 🆔 /id
def id_text(u):
    return (f"👤 Profil: <b>{html.escape(uname(u))}</b>\n"
            f"🔗 Username: {'@' + html.escape(u.username) if u.username else 'yo‘q'}\n"
            f"🆔 ID: <code>{u.id}</code>")


@dp.message(GROUPS, Command("id"))
async def cmd_id(msg: Message):
    r = msg.reply_to_message
    other = r.from_user if r and r.from_user and r.from_user.id != msg.from_user.id else None
    try:
        m = await msg.reply(id_text(other or msg.from_user))
        bg(later_delete(msg.chat.id, m.message_id, 120))
    except Exception:
        pass


# ── 🚨 @admins — adminlarni chaqirish
ADMIN_CALL = re.compile(r"(^|\s)@admins?\b", re.I)


@dp.message(GROUPS, F.text.regexp(ADMIN_CALL) | F.caption.regexp(ADMIN_CALL))
async def call_admins(msg: Message):
    if not once(("adm_call", msg.chat.id), 60):
        return await reply_tmp(msg, "⏳ Adminlar hozirgina chaqirildi, biroz kuting.", 15)
    tags = [f'<a href="tg://user?id={a.id}">{html.escape(uname(a))}</a>'
            for a in await admin_list(msg.chat.id) if not a.is_bot][:25]
    if not tags:
        return
    try:
        await msg.reply("🚨 <b>Adminlar, sizni chaqirishyapti!</b>\n\n" + " · ".join(tags))
    except Exception:
        pass


# ═══════════════════════ Guruh: xabarlarni tekshirish ═══════════════════════
@dp.message(GROUPS)
async def guard(msg: Message):
    chat = msg.chat
    u = msg.from_user
    if chat.id not in _cfg_cache:
        register_group(chat)
    c = cfg(chat.id)
    s = c["spam"]
    # 📣 kanal nomidan yozish
    sc = msg.sender_chat
    if sc and sc.id != chat.id:
        if msg.is_automatic_forward or sc.id == await linked_channel(chat.id) or not s.get("chan", True):
            return
        await delete(msg)
        try:
            m = await bot.send_message(chat.id, "📣 Kanal nomidan yozish mumkin emas — o'z profilingizdan yozing.")
            bg(later_delete(chat.id, m.message_id, 20))
        except Exception:
            pass
        return
    if not u or sc or u.id == BOT_ID or u.is_bot and u.id == 136817688:
        return
    wk = week_key()
    ex("INSERT INTO activity(chat_id, user_id, week, cnt) VALUES(?,?,?,1) "
       "ON CONFLICT(chat_id, user_id, week) DO UPDATE SET cnt=cnt+1", chat.id, u.id, wk)
    ex("INSERT INTO members(chat_id, user_id, name, joined, seen, username, premium, msgs) VALUES(?,?,?,?,?,?,?,1) "
       "ON CONFLICT(chat_id, user_id) DO UPDATE SET seen=excluded.seen, name=excluded.name, "
       "username=excluded.username, premium=excluded.premium, msgs=msgs+1",
       chat.id, u.id, uname(u), time.time(), time.time(), u.username, int(bool(u.is_premium)))
    admin = await is_admin(chat.id, u.id)
    if admin and not (c["force"].get("test") and c["force"]["on"]):
        return
    if not admin:
        a = await impersonates(chat.id, u)
        if a:
            await delete(msg)
            try:
                await bot.ban_chat_member(chat.id, u.id)
                log_add(chat.id, "ban", u, note=f"admin {uname(a)} nomidan")
                bg(notify(chat.id, "imp", f"🕵️ {html.escape(uname(u))} admin <b>{html.escape(uname(a))}</b> "
                                          "nomini o'g'irlagani uchun chiqarildi."))
            except Exception:
                pass
            return
        text = msg.text or msg.caption or ""
        ents = (msg.entities or []) + (msg.caption_entities or [])
        if s.get("flood"):
            dq = _flood[(chat.id, u.id)]
            dq.append(time.time())
            if len(dq) == dq.maxlen and dq[-1] - dq[0] < 10:
                dq.clear()
                await delete(msg)
                await mute(chat.id, u.id, 600)
                log_add(chat.id, "mute", u, note="flood · 10 daqiqa")
                return await warn(msg, f"🌊 {mention(u)} juda tez yozyapti — 10 daqiqa jim turadi.")
        reason = None
        if s.get("forward") and msg.forward_origin:
            reason = "uzatilgan xabarlar mumkin emas"
        elif s.get("links") and (any(e.type in ("url", "text_link") for e in ents) or LINK_RE.search(text)):
            reason = "havola yuborish mumkin emas"
        elif s.get("ads") and (any(e.type == "mention" for e in ents) or msg.via_bot or msg.reply_markup):
            reason = "reklama mumkin emas"
        elif s.get("mention") and sum(e.type in ("mention", "text_mention") for e in ents) >= 5:
            reason = "ko'p odamni belgilash mumkin emas"
        elif c["words"] and bad_word(text, c["words"]):
            reason = "taqiqlangan so'z ishlatildi"
        elif s.get("media") and (msg.photo or msg.video or msg.document or msg.animation or msg.sticker):
            r = q1("SELECT joined FROM members WHERE chat_id=? AND user_id=?", chat.id, u.id)
            if r and time.time() - (r["joined"] or 0) < 86400:
                reason = "yangi a'zolar 24 soat media yubora olmaydi"
        if reason:
            await delete(msg)
            return await warn(msg, f"🛡 {mention(u)}, {reason}.", sec=20)
        a = c["add"]
        if a["on"]:
            r = q1("SELECT adds FROM members WHERE chat_id=? AND user_id=?", chat.id, u.id)
            have = r["adds"] if r else 0
            if have < a["need"]:
                await delete(msg, spam=False)
                return await warn(msg, f"👋 {mention(u)}, guruhda yozish uchun avval <b>{a['need']} ta</b> do'stingizni "
                                       f"guruhga qo'shing.\nQo'shdingiz: <b>{have}/{a['need']}</b>")
    f = c["force"]
    if f["on"] and f["list"] and (not admin or f.get("test")) and u.id not in (1087968824, 777000):
        miss = await missing_subs(chat.id, u.id)
        if miss:
            await delete(msg, spam=False)
            cnt_add(chat.id, "fdel")
            return await warn(msg, fill(sget("txt_force"), u), sub_kb(chat.id, u.id, miss), sec=60)


# ═══════════════════════ Zayavkalar ═══════════════════════
_KUN = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]
_PICK = [("🍎", "Olmani"), ("🍌", "Bananni"), ("🍇", "Uzumni"), ("🥕", "Sabzini"), ("🍉", "Tarvuzni"), ("🐱", "Mushukni"),
         ("🐶", "Itni"), ("🚗", "Mashinani"), ("⚽", "To'pni"), ("🌙", "Oyni"), ("☀️", "Quyoshni"), ("🏠", "Uyni")]
_HEARTS = [("❤️", "Qizil"), ("💙", "Ko'k"), ("💚", "Yashil"), ("💛", "Sariq")]


def make_quiz():
    """Oson, tasodifiy savol: (savol, variantlar, to'g'ri javob indeksi)."""
    kind = random.choice(["math", "pick", "cmp", "heart", "day"])
    if kind == "math":
        a, b = random.randint(1, 9), random.randint(1, 9)
        ans = a + b
        opts = {ans}
        while len(opts) < 4:
            opts.add(max(2, ans + random.choice([-3, -2, -1, 1, 2, 3])))
        q_ = f"🧮 {a} + {b} = ?"
        opts = [str(x) for x in opts]
        ans = str(ans)
    elif kind == "pick":
        items = random.sample(_PICK, 4)
        e, name = random.choice(items)
        q_, opts, ans = f"👆 {name} tanlang", [x[0] for x in items], e
    elif kind == "cmp":
        nums = random.sample(range(1, 50), 3)
        q_, opts, ans = "🔢 Qaysi son eng katta?", [str(x) for x in nums], str(max(nums))
    elif kind == "heart":
        e, name = random.choice(_HEARTS)
        q_, opts, ans = f"🎨 {name} yurakni bosing", [x[0] for x in _HEARTS], e
    else:
        i = random.randrange(7)
        ans = _KUN[(i + 1) % 7]
        others = random.sample([d for d in _KUN if d not in (ans, _KUN[i])], 2)
        q_, opts = f"📅 {_KUN[i]}dan keyin qaysi kun?", [ans] + others
    random.shuffle(opts)
    return q_, opts, opts.index(ans)


async def send_quiz(req, chat, u):
    q_, opts, ok = make_quiz()
    ex("UPDATE requests SET quiz=?, qstate='wait' WHERE chat_id=? AND user_id=?", ok, chat.id, u.id)
    kb = InlineKeyboardMarkup(inline_keyboard=[[btn(o, callback_data=f"qz:{chat.id}:{i}") for i, o in enumerate(opts)]])
    body = fill(sget("txt_quiz"), name=uname(u), chat_title=chat.title or "")
    try:
        await bot.send_message(req.user_chat_id or u.id, f"{body}\n\n<b>{html.escape(q_)}</b>\n\n"
                                                        f"<i>🛡 {html.escape(sget('bot_name'))} orqali</i>", reply_markup=kb)
        return True
    except Exception as e:
        log.info("savol yuborilmadi %s: %s", u.id, e)
        return False


@dp.callback_query(F.data.startswith("qz:"))
async def quiz_answer(cb: CallbackQuery):
    _, chat_id, pick = cb.data.split(":")
    chat_id, uid = int(chat_id), cb.from_user.id
    r = q1("SELECT * FROM requests WHERE chat_id=? AND user_id=?", chat_id, uid)
    if not r or r["status"] != "pending" or r["qstate"] != "wait":
        await cb.answer("Bu savol eskirgan.", show_alert=True)
        return
    g = get_group(chat_id)
    title = html.escape(g["title"] if g else "")
    if int(pick) == r["quiz"]:
        ex("UPDATE requests SET qstate='ok' WHERE chat_id=? AND user_id=?", chat_id, uid)
        ok = await decide(chat_id, uid, True)
        txt = f"✅ To'g'ri! «{title}» ga so'rovingiz qabul qilindi 🎉" if ok else "⏳ So'rovingiz adminlarga yuborildi."
        await cb.answer("✅ To'g'ri!")
    else:     # ❌ xato — qabul ham, rad ham qilinmaydi, admin ko'radi
        ex("UPDATE requests SET qstate='fail' WHERE chat_id=? AND user_id=?", chat_id, uid)
        txt = f"❌ Javob noto'g'ri. «{title}» ga so'rovingizni adminlar o'zi ko'rib chiqadi."
        await cb.answer("❌ Noto'g'ri")
    try:
        await cb.message.edit_text(f"{txt}\n\n<i>🛡 {html.escape(sget('bot_name'))} orqali</i>", reply_markup=jr_kb())
    except Exception:
        pass

def jr_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text=f"🛡 {sget('bot_name')} — botni ochish", url=f"https://t.me/{BOT_USERNAME}?start=jr")]])


@dp.chat_join_request()
async def on_request(req: ChatJoinRequest):
    chat, u = req.chat, req.from_user
    register_group(chat)
    j = cfg(chat.id)["join"]
    bad, photo, acc = await check_user(chat.id, u)
    ex("INSERT OR REPLACE INTO requests(chat_id, user_id, name, username, ts, photo, acc, ok, status) "
       "VALUES(?,?,?,?,?,?,?,?,'pending')", chat.id, u.id, uname(u), u.username, time.time(), int(photo), acc,
       int(not bad))
    stat_add(chat.id, "joins")
    if j["auto"] and j["mode"] == "quiz":            # 🧩 savol bilan — javobni kutamiz
        if not await send_quiz(req, chat, u):
            ex("UPDATE requests SET qstate='nodm' WHERE chat_id=? AND user_id=?", chat.id, u.id)
        return
    auto = j["auto"] and j["mode"] != "manual"
    approve = auto and not (j["mode"] == "check" and bad)
    # 💌 zayavka tashlaganga bot birinchi yozadi (Telegram 5 daqiqa ichida, qaror qilinmasdan oldin ruxsat beradi)
    if not bad:
        tpl = sget("txt_join_ok") if approve else sget("txt_join_wait")
        body = fill(tpl, name=uname(u), chat_title=chat.title or "")
        try:
            await bot.send_message(req.user_chat_id or u.id, f"{body}\n\n<i>🛡 {html.escape(sget('bot_name'))} orqali</i>",
                                   reply_markup=jr_kb())
        except Exception:
            pass
    if not auto:
        if once(("jr", chat.id), 1800):
            n = q1("SELECT COUNT(*) n FROM requests WHERE chat_id=? AND status='pending'", chat.id)["n"]
            if n >= 10:
                bg(notify(chat.id, "join", f"📥 <b>{n} ta</b> zayavka ko'rib chiqishni kutmoqda.", dm=False))
        return
    if not approve:
        return await decide(chat.id, u.id, False)
    if j["delay"]:
        bg(_delayed(chat.id, u.id, j["delay"] * 60))
    else:
        await decide(chat.id, u.id, True)


async def _delayed(chat_id, uid, sec):
    await asyncio.sleep(sec)
    r = q1("SELECT status FROM requests WHERE chat_id=? AND user_id=?", chat_id, uid)
    if r and r["status"] == "pending":
        await decide(chat_id, uid, True)


async def decide(chat_id, uid, yes):
    try:
        if yes:
            await bot.approve_chat_join_request(chat_id, uid)
        else:
            await bot.decline_chat_join_request(chat_id, uid)
    except Exception as e:
        log.info("zayavka %s: %s", uid, e)
        ex("UPDATE requests SET status='gone' WHERE chat_id=? AND user_id=?", chat_id, uid)
        return False
    ex("UPDATE requests SET status=? WHERE chat_id=? AND user_id=?", "yes" if yes else "no", chat_id, uid)
    return True


# ═══════════════════════ Takroriy xabarlar ═══════════════════════
async def send_post(row):
    p = json.loads(row["data"])
    msgs = json.loads(row["msgs"] or "{}")
    kb = None
    b = (p.get("btn") or "").strip()
    if "|" in b:
        label, url = [x.strip() for x in b.split("|", 1)]
        if url.startswith("@"):
            url = "https://t.me/" + url[1:]
        if url.startswith(("https://", "http://", "tg://")) and label:
            kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=label, url=url)]])
    n = 0
    for gid in p.get("groups", []):
        g = get_group(gid)
        if not g or not g["active"]:
            continue
        if p.get("delPrev") and str(gid) in msgs:
            try:
                await bot.delete_message(gid, msgs[str(gid)])
            except Exception:
                pass
        try:
            m = await bot.send_message(gid, html.escape(p["txt"]), reply_markup=kb)
            msgs[str(gid)] = m.message_id
            n += 1
            if p.get("pin"):
                try:
                    await bot.pin_chat_message(gid, m.message_id, disable_notification=True)
                except Exception:
                    pass
        except Exception as e:
            log.warning("takroriy xabar %s: %s", gid, e)
        await asyncio.sleep(0.1)
    ex("UPDATE posts SET sent=sent+1, last=?, msgs=? WHERE id=?", time.time(), json.dumps(msgs), row["id"])
    return n


def post_due(p, last):
    now = datetime.now(TZ)
    ev = p.get("every")
    if ev in ("1", "3", "6", "12"):
        return time.time() - last >= int(ev) * 3600 - 30
    try:
        hh, mm = (p.get("time") or "09:00").split(":")
        at = now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
    except ValueError:
        return False
    if now < at:
        return False
    if ev == "day":
        return last < at.timestamp()
    if ev == "week":
        return time.time() - last >= 6.5 * 86400
    return False


async def post_loop():
    while True:
        try:
            for row in q("SELECT * FROM posts"):
                p = json.loads(row["data"])
                if p.get("on") and p.get("txt") and post_due(p, row["last"] or 0):
                    await send_post(row)
        except Exception as e:
            log.exception("post_loop: %s", e)
        await asyncio.sleep(30)


# ═══════════════════════ O'lik akkauntlarni tozalash ═══════════════════════
_cleaning = set()


async def clean_dead(chat_id, report_to):
    if chat_id in _cleaning:
        return
    _cleaning.add(chat_id)
    n = checked = 0
    try:
        for r in q("SELECT user_id FROM members WHERE chat_id=? ORDER BY seen ASC LIMIT 3000", chat_id):
            try:
                m = await bot.get_chat_member(chat_id, r["user_id"])
            except Exception:
                continue
            checked += 1
            if m.status in (ChatMemberStatus.LEFT, ChatMemberStatus.KICKED):
                ex("DELETE FROM members WHERE chat_id=? AND user_id=?", chat_id, r["user_id"])
            elif not m.user.first_name and m.status == ChatMemberStatus.MEMBER:
                try:
                    await bot.ban_chat_member(chat_id, r["user_id"])
                    await bot.unban_chat_member(chat_id, r["user_id"], only_if_banned=True)
                    ex("DELETE FROM members WHERE chat_id=? AND user_id=?", chat_id, r["user_id"])
                    n += 1
                except Exception:
                    pass
            await asyncio.sleep(0.05)
        cnt_add(chat_id, "dead", n)
        g = get_group(chat_id)
        await bot.send_message(report_to, f"🧹 <b>{html.escape(g['title'])}</b>: {checked} ta a'zo tekshirildi, "
                                          f"<b>{n} ta</b> o'chirilgan akkaunt chiqarildi.")
    finally:
        _cleaning.discard(chat_id)


# ═══════════════════════ Shaxsiy chat: /start, video qo'llanma, referal ═══════════════════════
def add_link():
    return (f"https://t.me/{BOT_USERNAME}?startgroup=true"
            "&admin=delete_messages+restrict_members+invite_users+pin_messages")


def btn(text, style=None, **kw):
    """Rangli tugma (Bot API 9.4 style). Eski aiogram bo'lsa — rangsiz."""
    if style:
        try:
            return InlineKeyboardButton(text=text, style=style, **kw)
        except Exception:
            pass
    return InlineKeyboardButton(text=text, **kw)


def add_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[btn("➕ Guruhga qo'shish", url=add_link())]])


def start_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("🛡 Boshqaruv paneli", "primary", web_app=WebAppInfo(url=WEBAPP_URL))],
        [btn("🎬 Video qo'llanma", "success", callback_data="vid:0")],
        [btn("➕ Guruhga qo'shish", url=add_link())]])


def start_text(u):
    feats = "\n".join(f"• {html.escape(x)}" for x in (sget("features") or []))
    return (f"✨ Xush kelibsiz, {html.escape(u.first_name or '')}!\n"
            f"👑 Guruh boshqaruvi — {html.escape(sget('bot_name'))} bot orqali\n\n"
            f"✅ Bot nima qila oladi:\n<blockquote>{feats}</blockquote>\n\n"
            "💡 Boshlash uchun botni guruhga admin qiling!")


async def credit_ref(ref_id, new_user):
    ex("UPDATE users SET refs=refs+1, refs_total=refs_total+1 WHERE user_id=?", ref_id)
    r = q1("SELECT refs, pro_until FROM users WHERE user_id=?", ref_id)
    try:
        if r["refs"] >= REF_NEED:
            until = max(time.time(), r["pro_until"] or 0) + PRO_DAYS * 86400
            ex("UPDATE users SET refs=refs-?, pro_until=? WHERE user_id=?", REF_NEED, until, ref_id)
            await bot.send_message(ref_id, f"🎉 <b>Tabriklaymiz!</b> {REF_NEED} ta do'stingiz qo'shildi — "
                                           f"<b>{PRO_DAYS} kunlik ⭐ PRO</b> faollashdi!\n\nEndi Avto xabarlaringiz "
                                           "bot imzosisiz yuboriladi.")
        else:
            await bot.send_message(ref_id, f"👥 Yangi do'st qo'shildi: <b>{html.escape(uname(new_user))}</b>\n"
                                           f"PRO uchun: <b>{r['refs']}/{REF_NEED}</b>")
    except Exception:
        pass


@dp.message(CommandStart(), F.chat.type == ChatType.PRIVATE)
async def start(msg: Message, command: CommandObject):
    u = msg.from_user
    arg = (command.args or "").strip()
    ref = int(arg[3:]) if arg.startswith("ref") and arg[3:].isdigit() else None
    valid = ref and ref != u.id and not u.is_bot and q1("SELECT 1 FROM users WHERE user_id=?", ref)
    if touch_user(u, ref if valid else None) and valid:
        await credit_ref(ref, u)
    await msg.answer(start_text(u), reply_markup=start_kb())
    for pre in ("me", "top", "st", "id"):
        rest = arg[len(pre):]
        if arg.startswith(pre) and rest.lstrip("-").isdigit() and get_group(int(rest)):
            cid = int(rest)
            if pre == "me":
                await msg.answer(await me_card(cid, u))
            elif pre == "top":
                await msg.answer(top_text(cid, u.id))
            elif pre == "st" and await is_admin(cid, u.id):
                await msg.answer(stat_text(cid))
            elif pre == "id":
                await msg.answer(f"🆔 <b>ID ma'lumotlari</b>\n\n👥 Guruh: <code>{cid}</code>\n👤 Siz: <code>{u.id}</code>")
            break


@dp.callback_query(F.data.startswith("vid:"))
async def video_guide(cb: CallbackQuery):
    """🎬 Video qo'llanma: bot alohida xabar yuboradi, tugmalar kanaldagi qo'llanma postlariga olib boradi."""
    guides = [g for g in (sget("guides") or []) if g.get("t") and str(g.get("u", "")).startswith(("https://", "tg://"))]
    if not guides:
        return await cb.answer("🎬 Video qo'llanmalar tez orada qo'shiladi!", show_alert=True)
    rows = [[btn(g["t"], url=g["u"])] for g in guides[:20]]
    try:
        await bot.send_message(cb.from_user.id, sget("guides_text"), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    except Exception as e:
        log.warning("qo'llanma: %s", e)
    await cb.answer()


# ── Ega: premium emoji
OWNER = F.from_user.id == OWNER_ID
PRIV = F.chat.type == ChatType.PRIVATE


def _emoji_help():
    def cur(pe):
        return " ".join(f'<tg-emoji emoji-id="{v}">{k}</tg-emoji>' for k, v in pe.map.items()) or "—"
    return ("💎 <b>Premium emojilar</b>\n\n"
            "<code>/emoji_bot</code> + premium emojilar — bot xabarlari va tugmalari uchun\n"
            "<code>/emoji_app</code> + premium emojilar — Web App uchun\n"
            "<code>/emoji_bot 💎=⭐</code> — 💎 o'rniga aynan shu premium emoji\n"
            "<code>/emoji_reset bot</code> yoki <code>/emoji_reset app</code> — tozalash\n\n"
            f"🤖 Bot: {cur(PE_BOT)}\n📱 Web App: {cur(PE_APP)}")


@dp.message(PRIV, OWNER, Command("emoji"))
async def emoji_help(msg: Message):
    await msg.answer(_emoji_help())


@dp.message(PRIV, OWNER, Command("emoji_bot", "emoji_app"))
async def set_emoji(msg: Message, command: CommandObject):
    pe = PE_BOT if command.command == "emoji_bot" else PE_APP
    learned = pe.learn(msg.text or "", msg.entities)
    if not learned:
        return await msg.answer(_emoji_help())
    lines = "\n".join(f'{k} → <tg-emoji emoji-id="{v}">{k}</tg-emoji>' for k, v in learned)
    await msg.answer(f"✅ <b>Saqlandi ({'bot' if pe is PE_BOT else 'Web App'})</b>\n\n{lines}")


@dp.message(PRIV, OWNER, Command("emoji_reset"))
async def reset_emoji(msg: Message, command: CommandObject):
    which = (command.args or "").strip().lower()
    for name, pe in (("bot", PE_BOT), ("app", PE_APP)):
        if which in (name, "all", "hammasi"):
            pe.map = {}
            pe.save()
    await msg.answer("🗑 Tozalandi." if which in ("bot", "app", "all", "hammasi")
                     else "Qaysi birini? <code>/emoji_reset bot</code> yoki <code>/emoji_reset app</code>")


@dp.message(PRIV)
async def private_any(msg: Message):
    touch_user(msg.from_user)
    await msg.answer(start_text(msg.from_user), reply_markup=start_kb())


# ═══════════════════════ Web App API ═══════════════════════
def check_init_data(init_data):
    try:
        data = dict(parse_qsl(init_data, strict_parsing=True))
    except ValueError:
        return None
    h = data.pop("hash", None)
    if not h:
        return None
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest(), h):
        return None
    if time.time() - int(data.get("auth_date", 0)) > 86400:
        return None
    return json.loads(data.get("user", "{}"))


async def member_count(chat_id):
    g = get_group(chat_id)
    if g and time.time() - (g["mem_at"] or 0) < 600:
        return g["mem"]
    try:
        n = await bot.get_chat_member_count(chat_id)
        ex("UPDATE groups SET mem=?, mem_at=? WHERE chat_id=?", n, time.time(), chat_id)
        return n
    except Exception:
        return g["mem"] if g else 0


async def my_groups(uid):
    out = []
    for g in q("SELECT chat_id FROM groups WHERE active=1 ORDER BY added"):
        if uid == OWNER_ID or uid in await admins(g["chat_id"]):
            out.append(g["chat_id"])
    return out


def series(chat_id, field, n=30):
    rows = {r["day"]: r[field] for r in q(f"SELECT day, {field} FROM stats WHERE chat_id=? AND day>=?",
                                          chat_id, today(n - 1))}
    return [rows.get(today(n - 1 - i), 0) for i in range(n)]


LOG_TXT = {"join": "kirdi", "leave": "chiqdi", "ban": "chiqarildi", "kick": "chiqarildi", "mute": "jim qilindi",
           "warn": "ogohlantirildi"}


async def group_view(chat_id):
    g = get_group(chat_id)
    c = cfg(chat_id)
    k = json.loads(g["cnt"] or "{}")
    d = {f: series(chat_id, f) for f in ("members", "joins", "spam", "sub")}
    jt = q1("SELECT COUNT(*) n FROM requests WHERE chat_id=?", chat_id)["n"]
    pend = q("SELECT * FROM requests WHERE chat_id=? AND status='pending' ORDER BY ts DESC LIMIT 100", chat_id)
    top = q("SELECT name, adds FROM members WHERE chat_id=? AND adds>0 ORDER BY adds DESC LIMIT 10", chat_id)
    act = q("SELECT a.cnt, m.name, m.username FROM activity a LEFT JOIN members m ON m.chat_id=a.chat_id AND "
            "m.user_id=a.user_id WHERE a.chat_id=? AND a.week=? ORDER BY a.cnt DESC LIMIT 20", chat_id, week_key())
    prem = q("SELECT name, username, seen FROM members WHERE chat_id=? AND premium=1 ORDER BY seen DESC LIMIT 200",
             chat_id)
    prem_n = q1("SELECT COUNT(*) n FROM members WHERE chat_id=? AND premium=1", chat_id)["n"]
    seen_n = q1("SELECT COUNT(*) n FROM members WHERE chat_id=?", chat_id)["n"]
    logs = q("SELECT * FROM logs WHERE chat_id=? ORDER BY ts DESC LIMIT 80", chat_id)
    wait = sum(1 for (cid, _), v in _warned.items() if cid == chat_id and time.time() - v[0] < 86400)
    flist = []
    for x in c["force"]["list"]:
        flist.append({**x, "n": k.get("sub", {}).get(x["id"], 0), "ok": await bot_admin_in(x["id"])})
    now = time.time()
    return {
        "id": chat_id, "name": g["title"], "type": g["type"], "mem": await member_count(chat_id),
        "spam": c["spam"], "words": c["words"], "fake": {**c["fake"], "dead": k.get("dead", 0)},
        "captcha": c["captcha"], "imp": c.get("imp", True), "alert": c.get("alert", True),
        "force": {"on": c["force"]["on"], "test": c["force"].get("test", False), "list": flist, "wait": wait,
                  "del": k.get("fdel", 0)},
        "add": c["add"], "top": [{"n": r["name"], "v": r["adds"]} for r in top],
        "active": [{"n": r["name"] or "?", "u": r["username"], "v": r["cnt"]} for r in act],
        "prem": {"n": prem_n, "seen": seen_n, "list": [{"n": r["name"], "u": r["username"],
                                                        "m": int((now - (r["seen"] or now)) // 60)} for r in prem]},
        "log": [{"k": r["kind"], "t": LOG_TXT.get(r["kind"], r["kind"]), "n": r["name"] or "?", "note": r["note"] or "",
                 "m": int((now - r["ts"]) // 60)} for r in logs],
        "join": {**c["join"], "today": d["joins"][-1], "week": sum(d["joins"][-7:]), "total": jt,
                 "pending": [{"uid": r["user_id"], "n": r["name"], "u": r["username"],
                              "m": int((now - r["ts"]) // 60), "photo": bool(r["photo"]), "acc": r["acc"],
                              "ok": bool(r["ok"]), "q": r["qstate"]} for r in pend]},
        "wel": c["wel"], "rules": c["rules"], "svc": c["svc"],
        "d": {"members": d["members"], "joins": d["joins"], "spam": d["spam"]},
        "today": {"spam": d["spam"][-1], "new": d["members"][-1], "sub": d["sub"][-1]},
    }


def jres(data, status=200):
    return web.json_response(data, status=status, dumps=lambda x: json.dumps(x, ensure_ascii=False))


async def auth(request):
    try:
        body = await request.json()
    except Exception:
        return None, {}
    user = check_init_data(body.get("initData", ""))
    return user, body


def need_auth(fn):
    async def wrap(request):
        user, body = await auth(request)
        if not user:
            return jres({"ok": False, "error": "auth"}, 403)
        return await fn(request, user, body)
    return wrap


def owner_only(fn):
    async def wrap(request, user, body):
        if user["id"] != OWNER_ID:
            return jres({"ok": False, "error": "forbidden"}, 403)
        return await fn(request, user, body)
    return need_auth(wrap)


def templates():
    return {k: sget(k) for k in ("bot_name", "txt_force", "txt_wel", "txt_join_ok", "txt_captcha", "txt_quiz")}


@need_auth
async def api_state(request, user, body):
    uid = user["id"]
    if not q1("SELECT 1 FROM users WHERE user_id=?", uid):
        ex("INSERT INTO users(user_id, name, username, first_seen) VALUES(?,?,?,?)", uid,
           " ".join(x for x in (user.get("first_name"), user.get("last_name")) if x), user.get("username"), time.time())
    gids = await my_groups(uid)
    groups = [await group_view(x) for x in gids]
    posts = []
    for r in q("SELECT * FROM posts WHERE owner=? ORDER BY id DESC", uid):
        p = json.loads(r["data"])
        p.update(id=r["id"], sent=r["sent"], groups=[x for x in p.get("groups", []) if x in gids])
        posts.append(p)
    status = None
    try:
        status = (await bot.get_chat(uid)).emoji_status_custom_emoji_id
    except Exception:
        pass
    me = q1("SELECT * FROM users WHERE user_id=?", uid)
    notifs = []
    if gids:
        marks = ",".join("?" * len(gids))
        notifs = [{"id": r["id"], "gid": r["chat_id"], "k": r["kind"], "t": r["text"], "ts": r["ts"]}
                  for r in q(f"SELECT * FROM notifs WHERE chat_id IN ({marks}) ORDER BY ts DESC LIMIT 60", *gids)]
    return jres({"ok": True, "groups": groups, "posts": posts, "bot": BOT_USERNAME, "emoji": PE_APP.map,
                 "status": status, "volume": HAS_VOLUME, "tpl": templates(),
                 "me": {"owner": uid == OWNER_ID, "refs": me["refs"], "refs_total": me["refs_total"],
                        "need": REF_NEED, "pro_until": (me["pro_until"] or 0) * 1000, "notif_seen": me["notif_seen"] * 1000},
                 "notifs": [{**n, "ts": n["ts"] * 1000} for n in notifs],
                 "ah": AH.state(uid) if AH else {"enabled": False}})


async def can(uid, gid):
    return gid in await my_groups(uid)


@need_auth
async def api_group(request, user, body):
    gid = int(body.get("gid", 0))
    if not await can(user["id"], gid):
        return jres({"ok": False, "error": "forbidden"}, 403)
    return jres({"ok": True, "group": await group_view(gid)})


def clean_cfg(new, old):
    c = default_cfg()
    s = new.get("spam", {})
    c["spam"] = {k: bool(s.get(k, c["spam"][k])) for k in c["spam"]}
    c["words"] = [str(w).strip().lower()[:40] for w in new.get("words", []) if str(w).strip()][:200]
    f = new.get("fake", {})
    c["fake"] = {k: bool(f.get(k)) for k in c["fake"]}
    c["captcha"] = {"on": bool(new.get("captcha", {}).get("on"))}
    c["imp"] = bool(new.get("imp", True))
    c["alert"] = bool(new.get("alert", True))
    fo = new.get("force", {})
    lst = []
    for x in fo.get("list", [])[:10]:
        i = str(x.get("id", ""))
        if re.fullmatch(r"@[A-Za-z0-9_]{4,32}", i):
            lst.append({"t": "guruh" if x.get("t") == "guruh" else "kanal", "id": i})
    c["force"] = {"on": bool(fo.get("on")), "list": lst, "test": bool(fo.get("test"))}
    a = new.get("add", {})
    c["add"] = {"on": bool(a.get("on")), "need": max(1, min(20, int(a.get("need") or 3)))}
    j = new.get("join", {})
    d = int(j.get("delay") or 0)
    c["join"] = {"auto": bool(j.get("auto")),
                 "mode": j.get("mode") if j.get("mode") in ("all", "check", "manual", "quiz") else "check",
                 "delay": d if d in (0, 1, 5, 60) else 0}
    c["wel"] = {"on": bool(new.get("wel", {}).get("on"))}
    c["rules"] = str(new.get("rules", ""))[:2000]
    c["svc"] = bool(new.get("svc"))
    return c


@need_auth
async def api_save(request, user, body):
    gid = int(body.get("gid", 0))
    if not await can(user["id"], gid):
        return jres({"ok": False, "error": "forbidden"}, 403)
    old_c = cfg(gid)
    old = {x["id"] for x in old_c["force"]["list"]}
    c = clean_cfg(body.get("cfg", {}), old_c)
    ex("UPDATE groups SET cfg=? WHERE chat_id=?", json.dumps(c, ensure_ascii=False), gid)
    _cfg_cache[gid] = c
    warns = []
    for x in c["force"]["list"]:
        if x["id"] not in old:
            _bot_in.pop(x["id"], None)
            if not await bot_admin_in(x["id"]):
                warns.append(x["id"])
    if {x["id"] for x in c["force"]["list"]} != old:
        for key in [key for key in _sub_ok if key[0] == gid]:
            _sub_ok.pop(key, None)
    saved = json.loads(get_group(gid)["cfg"])
    return jres({"ok": True, "saved": saved == c,
                 "warn": f"⚠️ Botni {', '.join(warns)} ga admin qilib qo'shing — aks holda obuna "
                         f"tekshirilmaydi" if warns else None})


@need_auth
async def api_posts(request, user, body):
    uid = user["id"]
    gids = set(await my_groups(uid))
    keep = []
    for p in body.get("posts", [])[:50]:
        d = {"txt": str(p.get("txt", ""))[:3500], "btn": str(p.get("btn", ""))[:300],
             "every": p.get("every") if p.get("every") in ("1", "3", "6", "12", "day", "week") else "day",
             "time": str(p.get("time") or "")[:5], "groups": [int(x) for x in p.get("groups", []) if int(x) in gids],
             "pin": bool(p.get("pin")), "delPrev": bool(p.get("delPrev")), "on": bool(p.get("on"))}
        pid = int(p.get("id") or 0)
        r = q1("SELECT owner FROM posts WHERE id=?", pid)
        if r and r["owner"] == uid:
            ex("UPDATE posts SET data=? WHERE id=?", json.dumps(d, ensure_ascii=False), pid)
        else:
            pid = int(time.time() * 1000) % 10**12 + len(keep)
            ex("INSERT INTO posts(id, owner, data, last) VALUES(?,?,?,?)", pid, uid, json.dumps(d, ensure_ascii=False),
               time.time() if d["every"] in ("1", "3", "6", "12") else 0)
        keep.append(pid)
    ids = ",".join(str(x) for x in keep) or "0"
    ex(f"DELETE FROM posts WHERE owner=? AND id NOT IN ({ids})", uid)
    return jres({"ok": True, "ids": keep})


@need_auth
async def api_action(request, user, body):
    uid = user["id"]
    a = body.get("a")
    if a == "send_post":
        r = q1("SELECT * FROM posts WHERE id=? AND owner=?", int(body.get("id", 0)), uid)
        if not r:
            return jres({"ok": False, "error": "Avval saqlang"})
        return jres({"ok": True, "n": await send_post(r)})
    if a == "notif_seen":
        ex("UPDATE users SET notif_seen=? WHERE user_id=?", time.time(), uid)
        return jres({"ok": True})
    gid = int(body.get("gid", 0))
    if not await can(uid, gid):
        return jres({"ok": False, "error": "forbidden"}, 403)
    if a in ("approve", "decline"):
        ok = await decide(gid, int(body.get("uid", 0)), a == "approve")
        return jres({"ok": ok, "error": None if ok else "So'rov eskirgan"})
    if a == "approve_all":
        n = 0
        for r in q("SELECT user_id FROM requests WHERE chat_id=? AND status='pending'", gid):
            n += await decide(gid, r["user_id"], True)
            await asyncio.sleep(0.05)
        return jres({"ok": True, "n": n})
    if a == "clean":
        bg(clean_dead(gid, uid))
        return jres({"ok": True})
    if a == "reset_adds":
        ex("UPDATE members SET adds=0 WHERE chat_id=?", gid)
        return jres({"ok": True})
    return jres({"ok": False, "error": "unknown"}, 400)


# ── 👑 Ega paneli (kodi faqat egaga beriladi)
@owner_only
async def api_owner_js(request, user, body):
    return web.Response(text=(HERE / "owner.js").read_text(encoding="utf-8"), content_type="application/javascript")


@owner_only
async def api_owner_state(request, user, body):
    t0 = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    n = lambda sql, *a: q1(sql, *a)["n"]
    groups = [{"id": r["chat_id"], "name": r["title"], "type": r["type"], "mem": r["mem"], "active": r["active"],
               "added": r["added"] * 1000} for r in q("SELECT * FROM groups ORDER BY mem DESC LIMIT 300")]
    return jres({"ok": True, "stats": {
        "users": n("SELECT COUNT(*) n FROM users"), "users_today": n("SELECT COUNT(*) n FROM users WHERE first_seen>=?", t0),
        "blocked": n("SELECT COUNT(*) n FROM users WHERE blocked=1"),
        "groups": n("SELECT COUNT(*) n FROM groups WHERE active=1 AND type='group'"),
        "channels": n("SELECT COUNT(*) n FROM groups WHERE active=1 AND type='channel'"),
        "members": q1("SELECT COALESCE(SUM(mem),0) n FROM groups WHERE active=1")["n"],
        "pro": n("SELECT COUNT(*) n FROM users WHERE pro_until>?", time.time()),
        "refs": q1("SELECT COALESCE(SUM(refs_total),0) n FROM users")["n"],
        "spam_today": q1("SELECT COALESCE(SUM(spam),0) n FROM stats WHERE day=?", today())["n"],
        "ah": AH.counts() if AH else {"acc": 0, "run": 0}},
        "settings": {k: sget(k) for k in DEFAULTS},

        "groups": groups, "volume": HAS_VOLUME})


@owner_only
async def api_owner_save(request, user, body):
    s = body.get("settings", {})
    for k, v in s.items():
        if k == "features" and isinstance(v, list):
            sset(k, [str(x)[:80] for x in v if str(x).strip()][:12])
        elif k == "guides" and isinstance(v, list):
            gl = [{"t": str(x.get("t", ""))[:60], "u": str(x.get("u", "")).strip()[:300]} for x in v if isinstance(x, dict)]
            sset(k, [x for x in gl if x["t"].strip() and x["u"].startswith(("https://", "tg://"))][:20])
        elif k in DEFAULTS and isinstance(v, str):
            sset(k, v[:1000] if k != "bot_name" else v[:40])
    return jres({"ok": True})


_bc_running = False


async def broadcast(text, target, report_to):
    global _bc_running
    _bc_running = True
    ok = bad = 0
    try:
        ids = [r["user_id"] for r in q("SELECT user_id FROM users WHERE blocked=0")] if target == "users" else \
              [r["chat_id"] for r in q("SELECT chat_id FROM groups WHERE active=1 AND type='group'")]
        for cid in ids:
            try:
                await bot.send_message(cid, html.escape(text))
                ok += 1
            except Exception as e:
                bad += 1
                if target == "users" and "blocked" in str(e).lower():
                    ex("UPDATE users SET blocked=1 WHERE user_id=?", cid)
            await asyncio.sleep(0.05)
        await bot.send_message(report_to, f"📨 Xabar yuborildi: ✅ {ok} · ❌ {bad}")
    finally:
        _bc_running = False


@owner_only
async def api_owner_broadcast(request, user, body):
    text = str(body.get("text", "")).strip()[:3500]
    if not text:
        return jres({"ok": False, "error": "Matn bo'sh"})
    if _bc_running:
        return jres({"ok": False, "error": "Oldingi xabar hali yuborilmoqda"})
    target = "groups" if body.get("target") == "groups" else "users"
    bg(broadcast(text, target, user["id"]))
    return jres({"ok": True})


@owner_only
async def api_owner_backup(request, user, body):
    """📦 Bazaning nusxasini egaga fayl qilib yuboradi."""
    from aiogram.types import FSInputFile
    path = DATA_DIR / f"zaxira-{today()}.db"
    try:
        dst = sqlite3.connect(path)
        db.backup(dst)
        dst.close()
        await bot.send_document(OWNER_ID, FSInputFile(path), caption=f"📦 Zaxira nusxa · {today()}\n"
                                f"Guruhlar, sozlamalar va foydalanuvchilar shu faylda.")
    except Exception as e:
        return jres({"ok": False, "error": str(e)[:200]})
    finally:
        path.unlink(missing_ok=True)
    return jres({"ok": True})


@owner_only
async def api_owner_leave(request, user, body):
    gid = int(body.get("gid", 0))
    try:
        await bot.leave_chat(gid)
    except Exception:
        pass
    ex("UPDATE groups SET active=0 WHERE chat_id=?", gid)
    return jres({"ok": True})


async def index(request):
    return web.FileResponse(HERE / "index.html", headers={"Cache-Control": "no-cache"})


AH = None   # Avto xabar (userbot.py)


def make_app():
    app = web.Application(client_max_size=2 * 1024 * 1024)
    app.router.add_get("/", index)
    for path, fn in (("state", api_state), ("group", api_group), ("save", api_save), ("posts", api_posts),
                     ("action", api_action), ("owner/js", api_owner_js), ("owner/state", api_owner_state),
                     ("owner/save", api_owner_save), ("owner/broadcast", api_owner_broadcast),
                     ("owner/leave", api_owner_leave), ("owner/backup", api_owner_backup)):
        app.router.add_post(f"/api/{path}", fn)
    if AH:
        AH.routes(app, need_auth, jres)
    app.router.add_get(r"/emoji/{eid:\d+}", lambda r: PE_APP.file_response(bot, r.match_info["eid"]))
    app.router.add_get("/health", lambda r: web.Response(text="ok"))
    return app


async def main():
    global BOT_USERNAME, BOT_ID, AH
    if not BOT_TOKEN:
        raise SystemExit("❗ BOT_TOKEN kiritilmagan (Railway → Variables)")
    if not WEBAPP_URL:
        raise SystemExit("❗ Domen yo'q: Railway → Settings → Networking → Generate Domain")
    if not HAS_VOLUME:
        log.warning("⚠️ Volume ulanmagan — qayta ishga tushganda ma'lumotlar o'chadi! Railway → Volume → /data")
    me = await bot.get_me()
    BOT_USERNAME, BOT_ID = me.username, me.id
    try:
        import userbot
        AH = userbot.AutoSender(db, SECRET_KEY, lambda: BOT_USERNAME, is_pro, bot, TZ, DATA_DIR, report_error)
        if not AH.enabled:
            log.warning("📤 Avto xabar o'chiq: %s", AH.why)
    except Exception as e:
        log.warning("📤 Avto xabar yuklanmadi: %s", e)
        AH = None
    runner = web.AppRunner(make_app())
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    await bot.set_my_commands([BotCommand(command="start", description="🛡 Boshqaruv paneli")])
    await bot.set_my_commands([BotCommand(command="rules", description="📜 Guruh qoidalari"),
                               BotCommand(command="me", description="👤 Men haqimda (shaxsiy xabarga)"),
                               BotCommand(command="top", description="🏆 Haftaning eng faollari"),
                               BotCommand(command="id", description="🆔 Guruh va sizning ID"),
                               BotCommand(command="stat", description="📊 Guruh statistikasi (adminlar)"),
                               BotCommand(command="report", description="🚩 Adminlarga shikoyat (javob qilib)"),
                               BotCommand(command="warn", description="⚠️ Ogohlantirish (adminlar)"),
                               BotCommand(command="mute", description="🔇 Jim qilish: /mute 1h (adminlar)"),
                               BotCommand(command="unmute", description="🔊 Ovozini qaytarish (adminlar)"),
                               BotCommand(command="ban", description="⛔ Chiqarish (adminlar)"),
                               BotCommand(command="warns", description="⚠️ Ogohlantirishlarim"),
                               BotCommand(command="del", description="🗑 Xabarni o'chirish (adminlar)"),
                               BotCommand(command="pin", description="📌 Mahkamlash (adminlar)"),
                               BotCommand(command="unpin", description="📌 Mahkamdan yechish (adminlar)"),
                               BotCommand(command="lock", description="🔒 Guruhni yopish: /lock 1h (adminlar)"),
                               BotCommand(command="unlock", description="🔓 Guruhni ochish (adminlar)")],
                              scope=BotCommandScopeAllGroupChats())
    try:
        await bot.set_my_commands([BotCommand(command="start", description="🛡 Boshqaruv paneli"),
                                   BotCommand(command="emoji", description="💎 Premium emojilar")],
                                  scope=BotCommandScopeChat(chat_id=OWNER_ID))
    except Exception:
        pass
    await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="🛡 Panel", web_app=WebAppInfo(url=WEBAPP_URL)))
    bg(post_loop())
    bg(lock_loop())
    if AH and AH.enabled:
        bg(AH.loop())
    log.info("✅ @%s ishga tushdi | %s", BOT_USERNAME, WEBAPP_URL)
    try:
        await bot.send_message(OWNER_ID, f"✅ <b>{html.escape(sget('bot_name'))}</b> ishga tushdi"
                                         f"{'' if HAS_VOLUME else chr(10) + '⚠️ Volume ulanmagan — ma’lumotlar o‘chishi mumkin!'}")
    except Exception:
        pass
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot, allowed_updates=["message", "callback_query", "my_chat_member", "chat_member",
                                                 "chat_join_request"])


logging.getLogger().addHandler(OwnerErrors())

if __name__ == "__main__":
    asyncio.run(main())
