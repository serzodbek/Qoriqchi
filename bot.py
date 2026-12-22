"""
🤖 YORDAMCHI (@Yordamrbot) — guruh va kanal boshqaruv boti + Web App

Railway o'zgaruvchilari:
  BOT_TOKEN   — @BotFather tokeni (majburiy)
  API_ID, API_HASH — my.telegram.org dan (faqat "Avto xabar" uchun)
  SECRET_KEY  — ixtiyoriy, Avto xabar sessiyalarini shifrlash kaliti (bo'lmasa tokendan olinadi)
Domen: Settings → Networking → Generate Domain.  Volume: /data
"""

from types import SimpleNamespace as _NS
import asyncio
import secrets
import contextvars
import hashlib
import hmac
import html
import io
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
                           InlineKeyboardMarkup, InputMediaVideo, MenuButtonWebApp, Message, WebAppInfo,
                           BufferedInputFile, InlineQuery, InlineQueryResultArticle, InputTextMessageContent,
                           InlineQueryResultCachedPhoto, InputMediaPhoto, InlineQueryResultCachedVideo, InlineQueryResultCachedMpeg4Gif,
                           InlineQueryResultCachedAudio, InlineQueryResultCachedVoice, InlineQueryResultCachedDocument,
                           MessageEntity)

import clone as CL
import hidden as HD
try:
    import userbot as UB
except Exception:                      # Telethon/cryptography yo'q bo'lsa ham bot ishlayveradi
    UB = None
import chstats
from premium import PremiumEmoji, PremiumMiddleware
import i18n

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
TR = i18n.Translator(HERE / "i18n.tsv")
_tg_lang = {}         # uid -> Telegram ilovasi tili (tanlamagan bo'lsa)


def user_lang(uid):
    r = q1("SELECT lang, lang_set FROM users WHERE user_id=?", uid)
    if r and r["lang_set"] and r["lang"] in i18n.LANGS:
        return r["lang"]
    return "uz"           # 🇺🇿 tilni o'zi tanlamaguncha — doim o'zbekcha (Telegrami ruscha bo'lsa ham)


def chat_lang(cid):
    try:
        cid = int(cid)
    except (TypeError, ValueError):
        return "uz"
    return user_lang(cid) if cid > 0 else (cfg(cid).get("lang") or "uz")


bot.session.middleware(i18n.I18nMiddleware(TR, lambda cid: chat_lang(cid)))


@dp.update.outer_middleware()
async def lang_ctx(handler, event, data):
    """Har yangilanishda: Telegram tilini eslab qoladi va javoblar (popup) shu tilda chiqadi."""
    u = data.get("event_from_user")
    if u:
        lc = (u.language_code or "")[:2]
        _tg_lang[u.id] = "ru" if lc == "ru" else "en" if lc == "en" else "uz"
        i18n.CUR.set(user_lang(u.id))
    return await handler(event, data)
BOT_USERNAME = ""
HAS_APP = False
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
CREATE TABLE IF NOT EXISTS deletes(chat_id INTEGER, msg_id INTEGER, at REAL, PRIMARY KEY(chat_id, msg_id));
CREATE TABLE IF NOT EXISTS st_share(id TEXT PRIMARY KEY, uid INTEGER, fid TEXT, cap TEXT, at REAL, cid INTEGER, data TEXT, theme TEXT);
CREATE TABLE IF NOT EXISTS st_pref(uid INTEGER PRIMARY KEY, theme TEXT);
CREATE TABLE IF NOT EXISTS sup_map(mid INTEGER PRIMARY KEY, uid INTEGER, ts REAL);
CREATE TABLE IF NOT EXISTS gadm(chat_id INTEGER, user_id INTEGER, PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS sup_msg(id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER, frm TEXT, text TEXT, ts REAL,
                                   seen INTEGER DEFAULT 0, useen INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS sup_msg_uid ON sup_msg(uid, id);
CREATE TABLE IF NOT EXISTS appeals(id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, user_id INTEGER, kind TEXT,
    note TEXT, text TEXT, ts REAL, status TEXT, by_id INTEGER);
CREATE TABLE IF NOT EXISTS namehist(chat_id INTEGER, user_id INTEGER, ts REAL, old_name TEXT, new_name TEXT, old_un TEXT, new_un TEXT);
CREATE TABLE IF NOT EXISTS oldreq(chat_id INTEGER, user_id INTEGER, name TEXT, username TEXT, prem INTEGER, del INTEGER,
    bot INTEGER, date REAL, PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS jrjob(chat_id INTEGER PRIMARY KEY, uid INTEGER, mode TEXT, active INTEGER, done INTEGER, sent INTEGER,
    started REAL, note TEXT);
CREATE TABLE IF NOT EXISTS catalog(chat_id INTEGER PRIMARY KEY, cat TEXT, descr TEXT, link TEXT, added REAL, uid INTEGER);
CREATE TABLE IF NOT EXISTS adds_wait(chat_id INTEGER, adder INTEGER, adder_name TEXT, user_id INTEGER, ts REAL,
                                     PRIMARY KEY(chat_id, user_id));
CREATE INDEX IF NOT EXISTS logs_chat ON logs(chat_id, ts);
CREATE INDEX IF NOT EXISTS notifs_chat ON notifs(chat_id, ts);
""")
for _t, _c in (("members", "warn_ts REAL"), ("logs", "adm INTEGER"), ("catalog", "st TEXT DEFAULT 'ok'"),
               ("catalog", "ver INTEGER DEFAULT 0"), ("catalog", "joins INTEGER DEFAULT 0"), ("catalog", "clink TEXT")):
    try:                                                    # yangi ustunlar: warn vaqti, amalni bajargan admin
        db.execute(f"ALTER TABLE {_t} ADD COLUMN {_c}")
    except Exception:
        pass
try:                                                        # katalog: a'zolar soni oxirgi yangilangan vaqt
    db.execute("ALTER TABLE catalog ADD COLUMN upd REAL")
except Exception:
    pass
try:                                                        # eski sup_msg jadvaliga rasm ustuni
    db.execute("ALTER TABLE sup_msg ADD COLUMN img TEXT")
except Exception:
    pass
for _c in ("cid INTEGER", "data TEXT", "theme TEXT"):      # eski st_share jadvali uchun
    try:
        db.execute(f"ALTER TABLE st_share ADD COLUMN {_c}")
    except Exception:
        pass

for _t, _c in (("users", "lang_set INTEGER DEFAULT 0"), ("requests", "quiz INTEGER"), ("requests", "qstate TEXT"), ("groups", "type TEXT DEFAULT 'group'"), ("groups", "username TEXT"), ("members", "username TEXT"),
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
                 "🕵️ Admin nomidan firibgarlik qilganlarni chiqaradi", "🎭 Klon akkauntlarni aniqlash", "📊 Kanal statistikasi — rasm ko'rinishida", "🌐 To'rt tilda ishlaydi"],
    "txt_force": "⚠️ {ism}, guruhda yozish uchun avval quyidagilarga obuna bo'ling 👇",
    "txt_wel": "👋 Assalomu alaykum, {ism}!\n«{guruh}» guruhiga xush kelibsiz 🎉",
    "txt_join_ok": "✅ {ism}, so'rovingiz qabul qilindi!\n«{guruh}» ga xush kelibsiz 🎉",
    "txt_join_wait": "⏳ {ism}, «{guruh}» ga so'rovingiz adminlarga yuborildi. Tez orada ko'rib chiqiladi.",
    "txt_captcha": "👋 {ism}, guruhga xush kelibsiz!\nYozish uchun pastdagi savolga to'g'ri javob bering 👇",
    "txt_quiz": "👋 {ism}, «{guruh}» ga so'rovingiz keldi!\nOdam ekaningizni tasdiqlash uchun savolga javob bering 👇",
    "guides_text": "🎬 <b>Video qo'llanmalar</b>\n\nKerakli bo'limni tanlang — qo'llanma kanalimizda ochiladi 👇",
    "guides": [],
}


def sget(k):
    r = q1("SELECT v FROM settings WHERE k=?", k)
    return json.loads(r["v"]) if r else DEFAULTS.get(k)


def _feat_upgrade():
    """Eski saqlangan «features» ro'yxatiga yangi funksiyalarni bir marta qo'shadi."""
    if q1("SELECT 1 FROM settings WHERE k='feat_v2'"):
        return
    r = q1("SELECT v FROM settings WHERE k='features'")
    if r:
        cur = json.loads(r["v"])
        add = [x for x in DEFAULTS["features"][-3:] if x not in cur]
        ex("INSERT OR REPLACE INTO settings(k, v) VALUES('features', ?)", json.dumps(cur + add, ensure_ascii=False))
    ex("INSERT OR REPLACE INTO settings(k, v) VALUES('feat_v2', '1')")


_feat_upgrade()


def sset(k, v):
    ex("INSERT OR REPLACE INTO settings(k, v) VALUES(?,?)", k, json.dumps(v, ensure_ascii=False))
    try:
        TR.set_extra([sget(x) for x in DEFAULTS if x.startswith(("txt_", "guides_text"))] + list(sget("features") or []))
    except NameError:
        pass


# ═══════════════════════ Guruh sozlamalari ═══════════════════════
def default_cfg():
    return {
        "spam": {"links": True, "ads": True, "forward": False, "flood": True, "mention": True, "media": False, "files": True, "edit": True,
                 "chan": True, "hidden": True},
        "words": ["kazino", "stavka"],
        "allow": [],                                      # ✅ ruxsat etilgan havola va @username'lar
        "mods": [],                                       # 🛡 moderatorlar (Telegram'da admin emas, bot orqali jazo beradi)
        "fake": {"on": True, "nophoto": False, "newacc": True, "arabic": True, "premium": False, "days": 7, "act": "kick"},
        "captcha": {"on": False},
        "imp": True, "alert": True,
        "force": {"on": False, "list": [], "test": False},
        "add": {"on": False, "need": 3},
        "join": {"auto": True, "mode": "check", "delay": 0, "dm": {"on": True, "c": None}},
        "wel": {"on": True},
        "rules": "",                                   # har bir guruh qoidalarni o'zi yozadi
        "rules_ts": 0,                                 # qoidalar oxirgi marta o'zgargan vaqt
        "warn": {"max": 3, "act": "mute1d", "exp": 0},  # nechta warn · chegarada nima · necha kunda o'chadi
        "flood": {"n": 6, "m": 10},                     # 10 soniyada n ta xabar → m daqiqa mute
        "night": {"on": False, "from": 23, "to": 7},    # 🌙 tun rejimi (soat)
        "jlog": "",                                       # 📋 jazo jurnali kanali
        "wstat": {"on": False, "ch": ""},                 # 📊 haftalik hisobot kanali
        "svc": True,
    }


_cfg_cache = {}


def get_group(chat_id):
    return q1("SELECT * FROM groups WHERE chat_id=?", chat_id)


OLD_RULES = "1. Reklama taqiqlanadi\n2. Haqorat taqiqlanadi\n3. Bir-biringizni hurmat qiling"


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
        if (c.get("rules") or "").strip() == OLD_RULES:          # eski standart matn — endi standart yo'q
            c["rules"] = ""
        # 🗑 ega so'rovi bilan olib tashlangan himoyalar — eski sozlamada yoqilgan bo'lsa ham ishlamaydi
        c["spam"]["mention"] = c["spam"]["media"] = False
        c["fake"].update(nophoto=False, newacc=False, arabic=False)
        c["jlog"] = ""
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
        try:
            ex("DELETE FROM gadm WHERE chat_id=?", chat_id)
            for m in mems:
                if not m.user.is_bot:
                    ex("INSERT OR IGNORE INTO gadm(chat_id, user_id) VALUES(?,?)", chat_id, m.user.id)
        except Exception:
            pass
    except Exception:
        lst = c[1] if c else []
    _admins[chat_id] = (time.time(), lst)
    return lst


_rights = {}
RIGHT_NAME = {"can_restrict_members": "a'zolarni cheklash", "can_delete_messages": "xabarlarni o'chirish",
              "can_invite_users": "foydalanuvchilarni taklif qilish",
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


def is_mod(chat_id, uid):
    return uid in (cfg(chat_id).get("mods") or [])


MOD_RIGHTS = ("can_restrict_members", "can_delete_messages")
AS_MOD = contextvars.ContextVar("as_mod", default=False)      # amalni moderator bajaryapti


async def check_right(msg, right, mod_ok=False):
    """Admin emas yoki huquqi yo'q bo'lsa — aytib, False qaytaradi. mod_ok — moderatorga ham ruxsat."""
    if (mod_ok and right in MOD_RIGHTS and msg.from_user and is_mod(msg.chat.id, msg.from_user.id)
            and not await is_admin(msg.chat.id, msg.from_user.id)):
        ADM.set(msg.from_user.id)
        AS_MOD.set(True)
        return True
    if not await is_admin(msg.chat.id, msg.from_user.id):
        await reply_tmp(msg, "⛔ Bu buyruq faqat adminlar uchun.", 15)
        return False
    if right and not await has_right(msg.chat.id, msg.from_user.id, right):
        await reply_tmp(msg, f"⛔ Sizda bu guruhda <b>«{RIGHT_NAME[right]}»</b> huquqi yo'q.", 20)
        return False
    ADM.set(msg.from_user.id)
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


ADM = contextvars.ContextVar("adm", default=None)      # amalni bajarayotgan admin (adminlar faolligi uchun)
ADM_KINDS = ("warn", "unwarn", "mute", "unmute", "ban", "unban", "kick", "del", "pin", "lock", "unlock", "mod", "unmod")


PUN_KINDS = ("ban", "kick", "mute", "warn", "unban", "unmute", "unwarn")


def log_add(chat_id, kind, user=None, note="", name=None, uid=None):
    adm = ADM.get() if kind in ADM_KINDS else None
    ex("INSERT INTO logs(chat_id, ts, kind, user_id, name, note, adm) VALUES(?,?,?,?,?,?,?)", chat_id, time.time(), kind,
       user.id if user else uid, uname(user) if user else name, note, adm)
    if kind in PUN_KINDS:
        try:
            bg(pun_hooks(chat_id, kind, user.id if user else uid, uname(user) if user else name, note, adm))
        except RuntimeError:
            pass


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
START_TS = time.time()
_err_ts = deque(maxlen=5000)          # oxirgi xatolar vaqti (bot holati paneli uchun)
_opens = deque(maxlen=50000)          # Web App ochilishlari vaqti
_net_err = deque()


async def report_error(text):
    """❗ Xatolar egaga shaxsiy xabar bo'lib keladi (bir xil xato soatiga 1 marta)."""
    key = text.splitlines()[-1][:120] if "Traceback" in text else text[:80]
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
        msg = record.getMessage()
        _err_ts.append(time.time())
        if "Failed to fetch updates" in msg or "TelegramNetworkError" in msg or "ServerDisconnectedError" in msg:
            # vaqtinchalik tarmoq uzilishi — aiogram o'zi qayta ulanadi; faqat uzoq davom etsa xabar beramiz
            now = time.time()
            _net_err.append(now)
            while _net_err and now - _net_err[0] > 600:
                _net_err.popleft()
            if len(_net_err) < 15:
                return
            msg = f"Telegram bilan aloqa 10 daqiqada {len(_net_err)} marta uzildi. Oxirgisi: {msg[:200]}"
        if record.exc_info:                    # sababini ko'rish uchun xatoning oxirgi qatorlari
            import traceback
            tb = "".join(traceback.format_exception(*record.exc_info))
            req = getattr(record, "request", None)
            where = f"{req.method} {req.path}\n" if req is not None and hasattr(req, "path") else ""
            msg = f"{msg}\n{where}{tb[-900:]}"
        try:
            asyncio.get_running_loop().create_task(report_error(f"{record.name}: {msg}"))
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


# ═══ 🔗 Havola va 📣 reklama — aqlli tekshiruv ═══
URL_RE = re.compile(r"(?:https?://)?(?:www\.)?((?:[a-z0-9-]+\.)+[a-z]{2,})(/[^\s]*)?", re.I)
TG_HOSTS = ("t.me", "telegram.me", "telegram.dog")
# oddiy matnda: http/www bilan yoki ma'lum domen oxiri bilan (aks holda «ok.men» kabi so'zlar havola deb o'ylanardi)
TEXT_URL_RE = re.compile(r"(?:https?://|www\.)[^\s]+|(?<![@\w.])\b(?:[a-z0-9-]+\.)+(?:com|ru|uz|net|org|me|io|info|xyz|site|online|shop|store|app|"
                         r"link|top|pro|club|biz|cc|co|tv|ly|gg|to|su|kz|tj|kg|tk|ml|ga|cf|gq|live|fun|space|website|click|"
                         r"dog|news|tech|ai|dev)(?:/[^\s]*)?\b", re.I)
SAFE_INLINE = {"gif", "pic", "vid"}              # ruxsat: faqat @gif, @pic, @vid (GIF, rasm, video qidiruv)
_uname_kind = {}                       # username -> (vaqt, "user" | "chat" | "bot" | "?")


def norm_allow(a):
    """Ruxsat ro'yxati yozuvi: «https://t.me/Kanal» → «kanal», «@kanal» → «kanal», «https://www.site.uz/x» → «site.uz»."""
    a = str(a or "").strip().lower()
    if not a:
        return ""
    a = re.sub(r"^https?://", "", a).removeprefix("www.")
    for h in TG_HOSTS:
        if a.startswith(h + "/"):
            a = a[len(h) + 1:]
            break
    a = a.lstrip("@").split("?")[0].strip("/ ")
    if "/" in a and "." not in a.split("/")[0]:
        a = a.split("/")[0]
    if "." in a:
        a = a.split("/")[0]
    return a[:60] if re.fullmatch(r"[a-z0-9_.+-]+", a) else ""


async def own_names(chat_id, c):
    """Guruhning o'z havolalari: guruh, ulangan kanal, majburiy obuna kanallari + ruxsat ro'yxati."""
    names = set(c.get("allow") or [])
    g = get_group(chat_id)
    if g and g["username"]:
        names.add(g["username"].lower())
    lc = await linked_channel(chat_id)
    if lc:
        lg = get_group(lc)
        if lg and lg["username"]:
            names.add(lg["username"].lower())
    for f in (c.get("force") or {}).get("list") or []:
        fid = str(f.get("id", ""))
        if fid.startswith("@"):
            names.add(fid[1:].lower())
        elif f.get("username"):
            names.add(str(f["username"]).lower())
    if BOT_USERNAME:
        names.add(BOT_USERNAME.lower())
    return names


def msg_links(text, ents):
    """Xabardagi barcha havolalar: (host, birinchi yo'l qismi, ikkinchi qismi)."""
    out, raw = [], []
    for e in ents or []:
        if e.type == "text_link" and e.url:
            raw.append(e.url)
        elif e.type == "url":
            try:
                raw.append(e.extract_from(text))
            except Exception:
                pass
    raw += [m.group(0) for m in TEXT_URL_RE.finditer(text or "")]
    for r in raw:
        m = URL_RE.search(r)
        if not m:
            continue
        host = m.group(1).lower().removeprefix("www.")
        segs = (m.group(2) or "").strip("/").split("?")[0].split("/")
        out.append((host, segs[0].lower(), segs[1] if len(segs) > 1 else ""))
    return out


def link_allowed(host, path, own, seg2="", chat_id=None):
    if host in TG_HOSTS:
        if path == "c":                                  # t.me/c/<id>/… — faqat shu guruhning o'z xabariga havola qoladi
            return bool(chat_id) and seg2 == str(abs(chat_id))[3:]
        return path.lstrip("@") in own or (path.startswith("+") and path in own)
    return host in own or any(host.endswith("." + d) for d in own if "." in d)


async def uname_kind(un):
    """@username kimniki: «chat» (kanal/guruh), «bot», «user» yoki «?» (aniqlab bo'lmadi). 6 soat eslab qoladi."""
    un = un.lower()
    c = _uname_kind.get(un)
    if c and time.time() - c[0] < 6 * 3600:
        return c[1]
    if un.endswith("bot"):
        k = "bot"
    elif q1("SELECT 1 FROM members WHERE lower(username)=? LIMIT 1", un) or q1("SELECT 1 FROM users WHERE lower(username)=? LIMIT 1", un):
        k = "user"
    else:
        try:
            ch = await bot.get_chat("@" + un)
            k = "user" if ch.type == ChatType.PRIVATE else "bot" if getattr(ch, "is_bot", False) else "chat"
        except Exception:
            k = "?"                                     # Telegram oddiy odamni username orqali ko'rsatmaydi
    _uname_kind[un] = (time.time(), k)
    if len(_uname_kind) > 20000:
        _uname_kind.clear()
    return k


async def ad_reason(msg, text, ents, own):
    """Reklama bo'lsa — sababini qaytaradi. Oddiy odamni @ bilan chaqirish reklama emas."""
    if msg.via_bot and (msg.via_bot.username or "").lower() not in own | SAFE_INLINE:
        return "boshqa bot orqali reklama"
    if msg.reply_markup and getattr(msg.reply_markup, "inline_keyboard", None):
        return "tugmali reklama xabar"
    for e in ents or []:
        if e.type != "mention":
            continue
        try:
            un = e.extract_from(text).lstrip("@").lower()
        except Exception:
            continue
        if not un or un in own:
            continue
        k = await uname_kind(un)
        if k in ("chat", "bot"):
            return f"@{un} — {'bot' if k == 'bot' else 'kanal yoki guruh'} reklamasi"
    return None


# 🦠 telefon yoki kompyuterga zarar berishi mumkin bo'lgan fayl turlari
BAD_EXT = {"apk", "xapk", "apks", "apkm", "exe", "msi", "bat", "cmd", "com", "scr", "pif", "vbs", "vbe", "js", "jse", "wsf",
           "hta", "jar", "ps1", "lnk", "dll", "reg", "cpl", "msc", "ipa", "dmg", "pkg", "sh", "run", "bin"}


def bad_file(msg):
    """Xavfli fayl bo'lsa — kengaytmasini qaytaradi (masalan «.apk»), aks holda None. «rasm.jpg.exe» ham ushlanadi."""
    d = msg.document
    if not d:
        return None
    name = (d.file_name or "").lower().strip()
    ext = name.rsplit(".", 1)[-1] if "." in name else ""
    if ext in BAD_EXT:
        return "." + ext
    mt = (d.mime_type or "").lower()
    if mt in ("application/vnd.android.package-archive", "application/x-msdownload", "application/x-msi",
              "application/x-ms-installer", "application/java-archive", "application/x-sh"):
        return "." + (ext or "apk")
    return None


async def check_user(chat_id, u, for_join=False):
    """(shubhali?, rasm bor?, yosh matni). Faqat yoqilgan tekshiruvlar hisobga olinadi.
    for_join — Zayavka «Tekshirib» rejimi: Himoya sozlamasidan qat'i nazar o'z mezonlari bilan
    (begona belgili ism va 7 kundan yosh akkaunt)."""
    f = {"on": True, "arabic": True, "newacc": True, "nophoto": False, "days": 7} if for_join else cfg(chat_id)["fake"]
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
        is_new = time.time() - acc_created(u.id) < f.get("days", 7) * 86400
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


LINK_RE = re.compile(r"(https?://|www\.|t\.me/|telegram\.me/|\b[a-z0-9-]+\.(com|ru|uz|net|org|me|io)\b)", re.I)
_flood = defaultdict(lambda: deque(maxlen=15))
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
        m = await bot.get_chat_member(int(ch) if str(ch).lstrip("-").isdigit() else ch, BOT_ID)
        ok = m.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
    except Exception:
        ok = False
    _bot_in[ch] = (time.time(), ok)
    return ok


async def is_sub(ch, uid):
    """True/False — obuna holati; None — tekshirib bo'lmadi (bot kanalda admin emas)."""
    try:
        m = await bot.get_chat_member(int(ch) if str(ch).lstrip("-").isdigit() else ch, uid)
    except Exception as e:
        log.warning("obuna tekshirib bo'lmadi %s: %s", ch, e)
        return None
    return m.status in (ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR) or (
        m.status == ChatMemberStatus.RESTRICTED and getattr(m, "is_member", False))


def f_got(chat_id, x, k=None):
    k = k if k is not None else cnt(chat_id)
    return max(0, k.get("sub", {}).get(x["id"], 0) - x.get("n0", 0))


def f_state(chat_id, x, k=None):
    """None — ishlayapti; 'time' — muddati tugadi; 'goal' — maqsad bajarildi."""
    if x.get("done"):
        return x["done"]
    if x.get("until") and time.time() > x["until"]:
        return "time"
    if x.get("goal") and f_got(chat_id, x, k) >= x["goal"]:
        return "goal"
    return None


def f_active(chat_id):
    """Majburiy obunadagi hozir ishlayotgan kanallar. Tugaganlarini belgilab, adminlarga xabar beradi."""
    c = cfg(chat_id)
    k = cnt(chat_id)
    out, changed = [], False
    for x in c["force"]["list"]:
        st_ = f_state(chat_id, x, k)
        if not st_:
            out.append(x)
            continue
        if not x.get("done"):
            x["done"] = st_
            changed = True
            nm = html.escape(x.get("nm") or x["id"])
            bg(notify(chat_id, "force", f"🏁 <b>{nm}</b>: {'maqsad bajarildi — ' + str(x['goal']) + ' ta obunachi' if st_ == 'goal' else 'muddati tugadi'}. "
                                        "Majburiy obuna shu kanal uchun to'xtadi."))
    if changed:
        save_cfg(chat_id, c)
    return out


_pscan = {}            # guruh -> premium hisoblash holati


_pscan_sem = asyncio.Semaphore(1)       # bir vaqtda bitta tekshiruv (Telegram cheklovidan saqlanish)
_jold = {}             # guruh -> eski zayavkalar bilan ishlash holati
HDM_DAY = 40           # bitta yordamchi kuniga nechta odamga xabar yozadi (Telegram spam cheklovidan saqlanish)


async def helper_rights_err(gid):
    """Yordamchini kiritib, admin qilish uchun botda kerakli huquqlar bormi."""
    try:
        me_ = await bot.get_chat_member(gid, BOT_ID)
    except Exception:
        return "Bot bu yerda admin emas"
    if not getattr(me_, "can_promote_members", False):
        return "Botga «Admin qo'shish» huquqini bering — yordamchi akkaunt vaqtincha admin qilinadi"
    if not getattr(me_, "can_invite_users", False):
        return "Botga «Foydalanuvchilarni taklif qilish» huquqini bering"
    return None


async def with_helper(gid, call):
    """Yordamchilar navbat bilan: havola yaratadi, admin qiladi, call(acc, link, promote) ni bajaradi.
    Akkauntga bog'liq xato bo'lsa — keyingi yordamchi bilan."""
    g = get_group(gid)
    r = {"ok": False, "error": "Yordamchi akkaunt yo'q yoki bugungi limiti tugagan"}
    tried = set()
    while g:
        acc = helper_next(tried)
        if not acc:
            break
        tried.add(acc["id"])
        _st_joins[(acc["id"], today())] += 1
        link = None
        if not g["username"]:
            try:
                link = (await bot.create_chat_invite_link(gid, name="Yordamchi: tekshiruv", member_limit=1,
                                                          expire_date=int(time.time()) + 3600)).invite_link
            except Exception as e:
                log.info("yordamchi havolasi %s: %s", gid, e)

        async def promote(u_id):
            try:
                await bot.promote_chat_member(gid, u_id, can_manage_chat=True, can_invite_users=True)
                return None
            except Exception as e:
                log.info("yordamchi admin %s: %s", gid, e)
                return "Bot yordamchini admin qila olmadi — botga «Admin qo'shish» huquqini bering"
        try:
            r = await call(acc, link, promote)
        except Exception as e:
            r = {"ok": False, "error": f"Xato: {type(e).__name__}"}
        if link:
            try:
                await bot.revoke_chat_invite_link(gid, link)
            except Exception:
                pass
        if r.get("ok") or not r.get("retry"):
            break
    return r


def hdm_used():
    return sget(f"hdm:{today()}") or {}


def hdm_add(aid, n):
    d = hdm_used()
    d[str(aid)] = d.get(str(aid), 0) + n
    sset(f"hdm:{today()}", d)


def jr_dm_text(gid):
    """Eski zayavkasi qabul qilinganlarga yordamchi yozadigan xabar (matn) — bot havolasi bilan."""
    j = cfg(gid)["join"]
    c = (j.get("dm") or {}).get("c") or sget("jdm_c")
    g = get_group(gid)
    title = g["title"] if g else ""
    base = (c.get("text") if c else None) or None

    def make(name):
        t = base or fill(sget("txt_join_ok"), name=name, chat_title=title)
        t = html.unescape(re.sub(r"<[^>]+>", "", t))
        return f"{t}\n\n👉 @{BOT_USERNAME}"
    return make


async def jold_scan_run(uid, gid):
    st = _jold[gid]
    async with _pscan_sem:
        g = get_group(gid)
        r = await with_helper(gid, lambda acc, link, pr: AH.jr_scan(acc, gid, st, uname=g["username"], invite=link, promote=pr))
    if r.get("ok"):
        ex("DELETE FROM oldreq WHERE chat_id=?", gid)
        for x in r["list"]:
            ex("INSERT OR REPLACE INTO oldreq VALUES(?,?,?,?,?,?,?,?)", gid, x["id"], x["n"], x["u"], int(x["prem"]),
               int(x["del"]), int(x["bot"]), x["date"])
        c = cnt(gid)
        c["jscan"] = int(time.time() * 1000)
        ex("UPDATE groups SET cnt=? WHERE chat_id=?", json.dumps(c), gid)
        _jold[gid] = {"run": False, "done": True}
    else:
        _jold[gid] = {"run": False, "error": r.get("error")}


async def jold_do_run(uid, gid, mode):
    st = _jold[gid]
    async with _pscan_sem:
        g = get_group(gid)
        r = await with_helper(gid, lambda acc, link, pr: AH.jr_do(acc, gid, st, mode, uname=g["username"], invite=link, promote=pr))
    if r.get("ok"):
        if mode == "yes_prem":
            ex("DELETE FROM oldreq WHERE chat_id=? AND prem=1 AND del=0", gid)
        elif mode == "no_del":
            ex("DELETE FROM oldreq WHERE chat_id=? AND del=1", gid)
        else:
            ex("DELETE FROM oldreq WHERE chat_id=?", gid)
        _jold[gid] = {"run": False, "done": True, "n": r["done"], "mode": mode}
    else:
        _jold[gid] = {"run": False, "error": r.get("error")}


async def jrjob_tick():
    """✉️ «Xabar yozib qabul qilish»: har bir yordamchi kuniga HDM_DAY tagacha odamga yozib, qabul qiladi.
    Qolganlari kutib turadi va ertasi kuni o'zi davom etadi."""
    for j in q("SELECT * FROM jrjob WHERE active=1"):
        gid = j["chat_id"]
        if _jold.get(gid, {}).get("run") or not get_group(gid):
            continue
        used = hdm_used()
        accs = [a for a in helper_accs() if used.get(str(a["id"]), 0) < HDM_DAY]
        if not accs:
            continue
        st = _jold[gid] = {"run": True, "kind": "dm", "n": 0}
        mk = jr_dm_text(gid)
        g = get_group(gid)
        res = {}
        async with _pscan_sem:
            async def call(acc, link, pr):
                lim = HDM_DAY - hdm_used().get(str(acc["id"]), 0)
                if lim <= 0:
                    return {"ok": False, "retry": True, "error": "limit"}
                rr = await AH.jr_do(acc, gid, st, j["mode"], uname=g["username"], invite=link, promote=pr, dm=mk, dm_limit=lim)
                if rr.get("ok"):
                    hdm_add(acc["id"], HDM_DAY if rr.get("flood") else rr["sent"])
                return rr
            res = await with_helper(gid, call)
        if res.get("ok"):
            ex("UPDATE jrjob SET done=done+?, sent=sent+? WHERE chat_id=?", res["done"], res["sent"], gid)
            if not res.get("left"):
                ex("UPDATE jrjob SET active=0 WHERE chat_id=?", gid)
                ex("DELETE FROM oldreq WHERE chat_id=?", gid)
                jj = q1("SELECT * FROM jrjob WHERE chat_id=?", gid)
                try:
                    await bot.send_message(jj["uid"], f"✅ <b>{html.escape(g['title'])}</b>: eski zayavkalar tugadi — "
                                                      f"{N_(jj['done'])} kishi qabul qilindi, {N_(jj['sent'])} kishiga xabar yozildi.")
                except Exception:
                    pass
            _jold[gid] = {"run": False}
        else:
            ex("UPDATE jrjob SET note=? WHERE chat_id=?", res.get("error"), gid)
            _jold[gid] = {"run": False, "error": res.get("error")}


def N_(n):
    return f"{int(n or 0):,}".replace(",", " ")


def wstat_text(cid):
    """📊 Haftalik hisobot matni (kanalga joylanadi va mahkamlanadi)."""
    g, e = get_group(cid), html.escape
    nw = sum(series(cid, "members", 7)); sp = sum(series(cid, "spam", 7)); jz = sum(series(cid, "joins", 7))
    lv = q1("SELECT COUNT(*) n FROM logs WHERE chat_id=? AND kind='leave' AND ts>=?", cid, time.time() - 7 * 86400)["n"]
    wk = week_key(1)
    msgs = q1("SELECT COALESCE(SUM(cnt),0) n FROM activity WHERE chat_id=? AND week=?", cid, wk)["n"]
    top = q("SELECT a.cnt, m.name, a.user_id FROM activity a LEFT JOIN members m ON m.chat_id=a.chat_id AND m.user_id=a.user_id "
            "WHERE a.chat_id=? AND a.week=? ORDER BY a.cnt DESC LIMIT 3", cid, wk)
    mem = g["mem"] or 0
    t = [f"📊 <b>{e(g['title'])}</b> — haftalik hisobot", "",
         "<blockquote>" + "\n".join([f"👥 A'zolar: <b>{N_(mem)}</b>", f"⤵️ Kirdi: {N_(nw)} · ⤴️ Chiqdi: {N_(lv)}",
                                     f"💬 Xabarlar: {N_(msgs)}", f"🧹 O'chirilgan spam: {N_(sp)}", f"📥 Zayavka: {N_(jz)}"]) + "</blockquote>"]
    if top:
        md = ["🥇", "🥈", "🥉"]
        t += ["", "🏆 <b>Haftaning eng faollari</b>",
              "<blockquote>" + "\n".join(f"{md[i]} {e(r['name'] or '?')} — {N_(r['cnt'])} ta xabar" for i, r in enumerate(top)) + "</blockquote>"]
    t += ["", f"🛡 @{BOT_USERNAME}"]
    return "\n".join(t)


async def wstat_post(cid):
    """Kanalga joylaydi, mahkamlaydi, oldingi hisobotni mahkamdan oladi. Xato matnini (yoki None) qaytaradi."""
    c = cfg(cid)
    ch = (c.get("wstat") or {}).get("ch")
    if not ch:
        return "Kanal tanlanmagan"
    try:
        m = await bot.send_message(ch, wstat_text(cid), disable_web_page_preview=True)
    except Exception as ex_:
        return "Kanalga yozib bo'lmadi — botni kanalga admin qiling"
    k = cnt(cid)
    old = k.get("wst_mid")
    if old and k.get("wst_ch") == str(ch):
        try:
            await bot.unpin_chat_message(ch, message_id=old)
        except Exception:
            pass
    pin_err = None
    try:
        await bot.pin_chat_message(ch, m.message_id, disable_notification=True)
    except Exception:
        pin_err = "Joylandi, lekin mahkamlab bo'lmadi — botga «Xabarlarni tahrirlash» huquqini bering"
    k["wst_mid"], k["wst_ch"] = m.message_id, str(ch)
    ex("UPDATE groups SET cnt=? WHERE chat_id=?", json.dumps(k), cid)
    return pin_err


async def wstat_loop():
    """Har dushanba soat 9:00 dan keyin — yoqilgan guruhlar uchun haftalik hisobot."""
    await asyncio.sleep(120)
    while True:
        try:
            now = datetime.now(TZ)
            if now.weekday() == 0 and now.hour >= 9:
                key = now.strftime("%G-W%V")
                for r in q("SELECT chat_id, cfg, cnt FROM groups WHERE active=1"):
                    c = json.loads(r["cfg"] or "{}")
                    if not (c.get("wstat") or {}).get("on"):
                        continue
                    if json.loads(r["cnt"] or "{}").get("wst_week") == key:
                        continue
                    err = await wstat_post(r["chat_id"])
                    k = cnt(r["chat_id"])
                    k["wst_week"] = key
                    ex("UPDATE groups SET cnt=? WHERE chat_id=?", json.dumps(k), r["chat_id"])
                    if err:
                        bg(notify(r["chat_id"], "warn", f"⚠️ Haftalik hisobot: {err}"))
                    await asyncio.sleep(1)
        except Exception as e:
            log.warning("wstat_loop: %r", e)
        await asyncio.sleep(600)


async def jrjob_loop():
    await asyncio.sleep(90)
    while True:
        try:
            await jrjob_tick()
        except Exception as e:
            log.warning("jrjob: %r", e)
        await asyncio.sleep(600)


async def helper_scan(gid, st):
    """🤖 Yordamchi akkaunt guruhga kirib, barcha a'zolarni ko'rib chiqadi (Premium va o'chirilgan akkauntlar),
    keyin chiqib ketadi. Navbat bilan ishlaydi. → natija dict (ok, total, prem, list, dead, …)."""
    async with _pscan_sem:
        st["q"] = False
        g = get_group(gid)
        r = {"ok": False, "error": "Yordamchi akkaunt topilmadi"}
        tried = set()
        while g:
            acc = helper_next(tried)
            if not acc:
                break
            tried.add(acc["id"])
            _st_joins[(acc["id"], today())] += 1
            link = None
            if not g["username"]:                      # yopiq guruh — bir martalik havola
                try:
                    link = (await bot.create_chat_invite_link(gid, name="Yordamchi: tekshiruv", member_limit=1,
                                                              expire_date=int(time.time()) + 3600)).invite_link
                except Exception as e:
                    log.info("tekshiruv havolasi %s: %s", gid, e)

            async def promote(u_id):
                try:
                    await bot.promote_chat_member(gid, u_id, can_manage_chat=True, can_invite_users=True)
                    return None
                except Exception as e:
                    log.info("tekshiruv admin %s: %s", gid, e)
                    return "Bot tekshiruv akkauntini admin qila olmadi — botga «Admin qo'shish» huquqini bering"

            try:
                full_ = await member_count(gid)
            except Exception:
                full_ = None
            try:
                r = await asyncio.wait_for(AH.premium_scan(acc, gid, st, uname=g["username"], invite=link, promote=promote,
                                                           full_hint=full_), 900)
            except asyncio.TimeoutError:
                r = {"ok": False, "error": "Juda uzoq davom etdi — keyinroq qayta urinib ko'ring"}
            except Exception as e:
                r = {"ok": False, "error": f"Xato: {type(e).__name__}"}
            if link:
                try:
                    await bot.revoke_chat_invite_link(gid, link)
                except Exception:
                    pass
            if r.get("ok") or not r.get("retry"):          # akkauntga bog'liq xato bo'lsa — keyingi yordamchi
                break
    return r


async def pscan_run(uid, gid):
    st = _pscan[gid]
    r = await helper_scan(gid, st)
    if r.get("ok"):
        now = time.time()
        ids = []
        for x in r["list"]:
            ids.append(x["id"])
            ex("INSERT INTO members(chat_id, user_id, name, joined, seen, username, premium, msgs) VALUES(?,?,?,?,?,?,1,0) "
               "ON CONFLICT(chat_id, user_id) DO UPDATE SET premium=1, name=excluded.name, username=excluded.username",
               gid, x["id"], x["n"], now, now, x["u"])
        if not r["part"]:                              # to'liq ro'yxat — premiumi tugaganlarni belgidan olamiz
            if ids:
                ex(f"UPDATE members SET premium=0 WHERE chat_id=? AND premium=1 AND user_id NOT IN ({','.join('?' * len(ids))})",
                   gid, *ids)
            else:
                ex("UPDATE members SET premium=0 WHERE chat_id=?", gid)
        c = cnt(gid)
        c["pscan"] = {"ts": int(now * 1000), "total": r["total"], "prem": r["prem"], "acc": r["acc"], "part": r["part"],
                      "full": r.get("full") or 0}
        ex("UPDATE groups SET cnt=? WHERE chat_id=?", json.dumps(c), gid)
        _pscan[gid] = {"run": False, "done": True, **c["pscan"]}
    else:
        _pscan[gid] = {"run": False, "error": r.get("error"), "noacc": r.get("noacc")}


def ent_vis(text, ents):
    """Bezaklar: (turi, ko'rinadigan matn). Telegram UTF-16 bilan sanaydi — aiogram o'zi to'g'ri kesadi."""
    out = []
    for e in ents or []:
        try:
            out.append((e.type, e.extract_from(text)))
        except Exception:
            out.append((e.type, ""))
    return out


async def qr_check(msg, u):
    try:
        buf = io.BytesIO()
        await bot.download(msg.photo[-1].file_id, destination=buf)
        if HD.has_qr(buf.getvalue()):
            cnt_add(msg.chat.id, "hidden")
            await delete(msg)
            await warn(msg, f"🛡 {mention(u)}, yashirin reklama mumkin emas (rasm ichida QR-kod).", sec=20)
    except Exception as e:
        log.info("qr: %s", e)


async def missing_subs(chat_id, uid, fresh=False):
    lst = f_active(chat_id)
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


_fmiss = {}            # (guruh, odam) -> ogohlantirilganda obuna bo'lmagan kanallar


def sub_kb(chat_id, uid, lst):
    rows = [[InlineKeyboardButton(text=f"{'📢' if c.get('t') != 'guruh' else '👥'} {c.get('nm') or c['id']}",
                                  url=c.get("link") or f"https://t.me/{c['id'].lstrip('@')}")]
            for c in lst if c.get("link") or c["id"].startswith("@")]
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


_own_ch = {}                                         # (guruh, kanal) -> (vaqt, egasinikimi)


async def owner_channel(chat_id, ch, c=None):
    """Bu kanal guruh egasinikimi? Ulangan kanal, majburiy obuna kanallari, ruxsat ro'yxati
    yoki guruh egasi o'sha kanalning egasi/admini bo'lsa — ha."""
    c = c or cfg(chat_id)
    if ch.id == await linked_channel(chat_id):
        return True
    un = (getattr(ch, "username", None) or "").lower()
    if un and un in (c.get("allow") or []):
        return True
    for f in (c.get("force") or {}).get("list") or []:
        fid = str(f.get("id", ""))
        if fid == str(ch.id) or (un and fid.lstrip("@").lower() == un) or (un and str(f.get("username", "")).lower() == un):
            return True
    k = (chat_id, ch.id)
    hit = _own_ch.get(k)
    if hit and time.time() - hit[0] < 86400:
        return hit[1]
    res = False
    try:
        await admin_list(chat_id)
        owner = next((m.user.id for m in (_rights.get(chat_id) or {}).values() if m.status == ChatMemberStatus.CREATOR), None)
        if owner:
            m = await bot.get_chat_member(ch.id, owner)               # bot kanalda admin bo'lsagina ishlaydi
            res = m.status in (ChatMemberStatus.CREATOR, ChatMemberStatus.ADMINISTRATOR)
    except Exception:
        res = False
    _own_ch[k] = (time.time(), res)
    return res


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
    if uid == OWNER_ID:          # bot egasi — doim PRO
        return True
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


_hello_msg = {}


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
        uid = ev.from_user.id if ev.from_user else 0
        if st == ChatMemberStatus.ADMINISTRATOR and time.time() - _st_wait.pop(uid, 0) < 1800:
            bg(run_stats(uid, ev.chat.id))          # /stats dan keyin kanalga qo'shildi — darhol hisobot
        elif st == ChatMemberStatus.ADMINISTRATOR and uid and ev.old_chat_member.status != ChatMemberStatus.ADMINISTRATOR:
            inv = getattr(ev.new_chat_member, "can_invite_users", False)
            t_ = html.escape(ev.chat.title or "")
            txt = (f"✅ <b>«{t_}»</b> kanali ulandi!\n\n🛡 {html.escape(sget('bot_name'))} bot orqali kanalingizni oson boshqaring: "
                   "zayavkalar, statistika va boshqa sozlamalar — hammasi bir joyda.")
            if not inv:
                txt += ("\n\n⚠️ Botga <b>«Foydalanuvchilarni taklif qilish»</b> huquqini bering — aks holda u zayavkani "
                        "qabul qila olmaydi.")
            try:
                await bot.send_message(uid, txt, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn(
                    "⚙️ Kanalni boshqarish", "primary", web_app=WebAppInfo(url=f"{WEBAPP_URL}/?g={ev.chat.id}"))]]))
            except Exception:
                pass
        return
    if st == ChatMemberStatus.ADMINISTRATOR and ev.old_chat_member.status == ChatMemberStatus.ADMINISTRATOR:
        return                                   # faqat huquqlar o'zgardi — qayta salom bermaymiz
    name = html.escape(sget("bot_name"))
    go_bot = btn("🤖 Botga o'tish", "primary", url=f"https://t.me/{BOT_USERNAME}?start=panel")
    old = _hello_msg.pop(ev.chat.id, None)       # "admin qiling" xabarini olib tashlaymiz
    if old:
        try:
            await bot.delete_message(ev.chat.id, old)
        except Exception:
            pass
    try:
        if st == ChatMemberStatus.ADMINISTRATOR:
            await bot.send_message(
                ev.chat.id,
                f"🎉 <b>Rahmat! {name} ishga tushdi.</b>\n\n"
                "Endi bu guruh mening himoyamda: spam va reklamani o'chiraman, klon akkauntlarni aniqlayman, "
                "yangi a'zolarni kutib olaman.\n\n"
                "👮 Adminlar uchun: /settings, /warn, /mute, /ban, /pin, /lock\n"
                "👤 A'zolar uchun: /me, /top, /id\n\n"
                "⚙️ Sozlamalarni o'zgartirish uchun pastdagi tugmani bosing.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [btn("⚙️ Sozlash", "primary", url=settings_url(ev.chat.id))],
                    [btn("➕ Boshqa guruhga qo'shish", url=add_link())]]))
        else:
            m = await bot.send_message(
                ev.chat.id,
                f"👋 <b>Assalomu alaykum! Men {name} — guruhingizning yangi qo'riqchisiman 🛡</b>\n\n"
                "Guruhni spam, reklama va soxta akkauntlardan himoya qilaman, yangi a'zolarni kutib olaman va "
                "adminlarga yordam beraman.\n\n"
                "⚡️ Ishni boshlashim uchun meni admin qiling — pastdagi tugmani bosish orqali admin qiling",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [btn("⭐ Admin qilish", "success", url=add_link())], [go_bot]]))
            _hello_msg[ev.chat.id] = m.message_id
    except Exception as e:
        log.warning("guruhga salom: %s", e)


@dp.chat_member()
async def on_member(ev: ChatMemberUpdated):
    chat, u = ev.chat, ev.new_chat_member.user
    st_ = {ev.old_chat_member.status, ev.new_chat_member.status}
    if st_ & {ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR}:   # 👮 admin qo'shildi/olindi/huquqi o'zgardi
        _admins.pop(chat.id, None)
        _rights.pop(chat.id, None)
    if _in(ev.new_chat_member):                        # 📥 qo'shildi — kutayotgan zayavkasi bo'lsa, «qabul qilingan»
        ex("UPDATE requests SET status='yes' WHERE chat_id=? AND user_id=? AND status='pending'", chat.id, u.id)
    elif ev.new_chat_member.status == ChatMemberStatus.KICKED:
        ex("UPDATE requests SET status='no' WHERE chat_id=? AND user_id=? AND status='pending'", chat.id, u.id)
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
        il = getattr(ev, "invite_link", None)
        if il and (il.name == CAT_LINK_NAME or q1("SELECT 1 FROM catalog WHERE chat_id=? AND clink=?", chat.id, il.invite_link)):
            ex("UPDATE catalog SET joins=COALESCE(joins,0)+1 WHERE chat_id=?", chat.id)       # 17: katalogdan keldi
        adder = ev.from_user
        added = adder and adder.id != u.id and not ev.via_join_request and not u.is_bot
        log_add(chat.id, "join", u, note=f"qo'shdi: {uname(adder)}" if added else "")
        if added:                             # 👥 kim kimni qo'shdi — 1 soat qolsa hisoblanadi (adds_loop)
            ex("INSERT OR REPLACE INTO adds_wait VALUES(?,?,?,?,?)", chat.id, adder.id, uname(adder), u.id, t)
        # 🚨 ommaviy kirish
        dq = _raid_in[chat.id]
        dq.append(t)
        while dq and t - dq[0] > 60:
            dq.popleft()
        if c.get("alert", True) and len(dq) >= 15 and once(("raid", chat.id), 600):
            bg(notify(chat.id, "alert", f"🚨 Bir daqiqada <b>{len(dq)} ta</b> odam kirdi — nakrutka yoki hujum bo'lishi "
                                        "mumkin. Kapchani yoqishni tavsiya qilamiz."))
        if u.is_bot:
            return
        # 🕵️ klon — kim qo'shganidan qat'i nazar, kirishi bilan darhol tekshiriladi (2 ta belgi qoidasi)
        bg(clone_check(chat, u))
        if added and await is_admin(chat.id, adder.id):
            return
        # 🧟 soxta akkaunt
        bad, _, _ = await check_user(chat.id, u)
        if bad and not ev.via_join_request:
            if c["fake"].get("act") == "text" and not u.is_bot:
                # yumshoq: 24 soat faqat matn yoza oladi (havola oldindan ko'rinishi, media, stiker yo'q)
                try:
                    await bot.restrict_chat_member(chat.id, u.id, ChatPermissions(can_send_messages=True),
                                                   use_independent_chat_permissions=True, until_date=int(time.time()) + 86400)
                    cnt_add(chat.id, "fake")
                    log_add(chat.id, "mute", u, note="yangi akkaunt · 24 soat faqat matn")
                except Exception:
                    pass
            else:
                try:
                    await bot.ban_chat_member(chat.id, u.id)
                    await bot.unban_chat_member(chat.id, u.id, only_if_banned=True)
                    cnt_add(chat.id, "fake")
                    log_add(chat.id, "kick", u, note="soxta akkaunt")
                    ex("DELETE FROM adds_wait WHERE chat_id=? AND user_id=?", chat.id, u.id)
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
        ex("DELETE FROM adds_wait WHERE chat_id=? AND user_id=?", chat.id, u.id)    # 1 soatga yetmay chiqdi — sanalmaydi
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


async def captcha_start(chat, u, tries=0, edit_mid=None):
    """Yangi a'zoga oson savol: to'g'ri javobgacha yoza olmaydi. 3 ta urinish; topolmasa yoki 2 daqiqada javob bermasa —
    guruhdan chiqarilmaydi, 24 soat yoza olmaydi."""
    if not tries:
        await mute(chat.id, u.id, 3600)
    q_, opts, ans = make_quiz(u.id, chat_lang(chat.id))
    rows_ = [[btn(o, callback_data=f"cpq:{chat.id}:{u.id}:{i}") for i, o in enumerate(opts)][k:k + 2]
             for k in range(0, len(opts), 2)]
    kb = InlineKeyboardMarkup(inline_keyboard=rows_)
    txt = (fill(sget("txt_captcha"), u, chat.title) + f"\n\n<b>{html.escape(q_)}</b>"
           + (f"\n\n❗ Xato javob. Yana <b>{CAP_TRIES - tries}</b> ta urinish qoldi:" if tries else ""))
    try:
        if edit_mid:
            await bot.edit_message_text(txt, chat_id=chat.id, message_id=edit_mid, reply_markup=kb)
            mid = edit_mid
        else:
            mid = (await bot.send_message(chat.id, txt, reply_markup=kb)).message_id
    except Exception:
        return
    _captcha[(chat.id, u.id)] = (mid, ans, tries)          # ans — to'g'ri variant indeksi
    if not edit_mid:
        bg(captcha_timeout(chat.id, u.id, mid))


CAP_TRIES = 3                           # kapchada nechta urinish


async def captcha_kick(chat_id, uid, mid, why="kapcha"):
    """Kapchadan o'tolmadi — chiqarilmaydi, 24 soat yoza olmaydi."""
    _captcha.pop((chat_id, uid), None)
    try:
        await bot.delete_message(chat_id, mid)
    except Exception:
        pass
    try:
        await mute(chat_id, uid, 86400)
        r_ = q1("SELECT name FROM members WHERE chat_id=? AND user_id=?", chat_id, uid)
        log_add(chat_id, "mute", None, note=f"{why} · 24 soat", uid=uid, name=r_["name"] if r_ else None)
    except Exception:
        pass


async def captcha_timeout(chat_id, uid, mid, sec=120):
    await asyncio.sleep(sec)
    cur = _captcha.get((chat_id, uid))
    if cur and cur[0] == mid:
        await captcha_kick(chat_id, uid, mid, "kapchaga javob bermadi")


@dp.callback_query(F.data.startswith("cpq:"))
async def captcha_answer(cb: CallbackQuery):
    _, chat_id, uid, i = cb.data.split(":")
    chat_id, uid, i = int(chat_id), int(uid), int(i)
    if cb.from_user.id != uid:
        return await cb.answer("Bu savol siz uchun emas 🙂", show_alert=True)
    cur = _captcha.get((chat_id, uid))
    if not cur:
        return await cb.answer()
    mid, ans, tries = cur
    if i == ans:
        _captcha.pop((chat_id, uid), None)
        await unmute(chat_id, uid)
        await cb.answer("✅ To'g'ri! Endi yozishingiz mumkin.")
        try:
            await cb.message.delete()
        except Exception:
            pass
        if cfg(chat_id)["wel"]["on"]:
            await welcome(cb.message.chat, cb.from_user)
        return
    tries += 1
    if tries >= CAP_TRIES:
        await cb.answer(f"❌ {CAP_TRIES} marta xato. 24 soat yoza olmaysiz.", show_alert=True)
        return await captcha_kick(chat_id, uid, mid, "kapchada 3 marta xato")
    await cb.answer(f"❌ Xato javob. Yana {CAP_TRIES - tries} ta urinish bor.", show_alert=True)
    await captcha_start(cb.message.chat, cb.from_user, tries=tries, edit_mid=mid)


@dp.callback_query(F.data.startswith("cap:"))
async def captcha_ok(cb: CallbackQuery):
    """Eski «Men robot emasman» tugmalari uchun (yangilanishdan oldin yuborilganlar)."""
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
    kb = rules_kb(chat.id, "📜 Guruh qoidalari") if c["rules"].strip() else None
    try:
        m = await bot.send_message(chat.id, fill(sget("txt_wel"), u, chat.title, mem), reply_markup=kb)
    except Exception:
        return
    old = _last_wel.get(chat.id)
    _last_wel[chat.id] = m.message_id
    if old:
        bg(later_delete(chat.id, old, 0))
    bg(later_delete(chat.id, m.message_id, 300))


CMD_PREFIX = "/."                      # guruh buyruqlari: /ban va .ban — ikkalasi ham ishlaydi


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
    r = cfg(int(cb.data.split(":")[1]))["rules"].strip() or "Bu guruhda hali qoidalar yozilmagan."
    await cb.answer(r[:190], show_alert=True)


@dp.callback_query(F.data.startswith("chk:"))
async def check_sub_btn(cb: CallbackQuery):
    _, chat_id, uid = cb.data.split(":")
    chat_id, uid = int(chat_id), int(uid)
    if cb.from_user.id != uid:
        return await cb.answer("Bu tugma siz uchun emas 🙂", show_alert=True)
    miss = await missing_subs(chat_id, uid, fresh=True)
    if miss:
        return await cb.answer("❌ Hali obuna bo'lmagansiz: " + ", ".join(c.get("nm") or c["id"] for c in miss), show_alert=True)
    was = _fmiss.pop((chat_id, uid), None)
    for ch in cfg(chat_id)["force"]["list"]:
        if was is None or ch["id"] in was:
            cnt_add(chat_id, "sub", 1, ch["id"])
    stat_add(chat_id, "sub")
    f_active(chat_id)                       # maqsadga yetgan bo'lsa — darhol to'xtaydi
    _warned.pop((chat_id, uid), None)
    await cb.answer("✅ Rahmat! Endi yozishingiz mumkin.", show_alert=True)
    try:
        await cb.message.delete()
    except Exception:
        pass


# ═══════════════════════ 🕵️ Klon himoyasi ═══════════════════════
_media = {}           # (kalit) -> (vaqt, bytes|None)
_clone_seen = {}      # (chat, uid) -> (imzo, vaqt)
_chat_info = {}       # chat_id -> (vaqt, Chat)


def save_cfg(chat_id, c):
    ex("UPDATE groups SET cfg=? WHERE chat_id=?", json.dumps(c, ensure_ascii=False), chat_id)
    _cfg_cache[chat_id] = c


async def chat_info(chat_id):
    c = _chat_info.get(chat_id)
    if c and time.time() - c[0] < 3600:
        return c[1]
    try:
        ch = await bot.get_chat(chat_id)
    except Exception:
        ch = c[1] if c else None
    _chat_info[chat_id] = (time.time(), ch)
    return ch


async def _download(file_id):
    buf = io.BytesIO()
    await bot.download(file_id, destination=buf)
    return buf.getvalue()


async def user_photo(uid, big=False):
    key = ("u", uid, big)
    c = _media.get(key)
    if c and time.time() - c[0] < 3600:
        return c[1]
    raw = None
    try:
        ph = await bot.get_user_profile_photos(uid, limit=1)
        if ph.total_count and ph.photos:
            sizes = ph.photos[0]
            raw = await _download((sizes[-1] if big else sizes[0]).file_id)
    except Exception:
        pass
    _media[key] = (time.time(), raw)
    if len(_media) > 3000:
        _media.clear()
    return raw


async def chat_photo(chat_id, big=False):
    key = ("c", chat_id, big)
    c = _media.get(key)
    if c and time.time() - c[0] < 3600:
        return c[1]
    raw = None
    ch = await chat_info(chat_id)
    try:
        if ch and ch.photo:
            raw = await _download(ch.photo.big_file_id if big else ch.photo.small_file_id)
    except Exception:
        pass
    _media[key] = (time.time(), raw)
    return raw


async def clone_targets(chat):
    """Himoya qilinadiganlar: adminlar, guruh, bog'langan kanal, ega qo'shgan nomlar."""
    out = [{"k": "admin", "id": a.id, "name": uname(a), "user": a.username}
           for a in await admin_list(chat.id) if not a.is_bot and a.id not in (1087968824, 777000)]
    out.append({"k": "group", "id": chat.id, "name": chat.title or "", "user": chat.username})
    lid = await linked_channel(chat.id)
    if lid:
        ch = await chat_info(lid)
        if ch:
            out.append({"k": "channel", "id": ch.id, "name": ch.title or "", "user": ch.username})
    for n in cfg(chat.id).get("imp_names", []) or []:
        if str(n).strip():
            out.append({"k": "name", "id": 0, "name": str(n).strip(), "user": None})
    return out


def _clen(t):
    return max(len(CL.vis(t)), len(CL.tr(t)))


async def clone_match(chat, u):
    """Eng o'xshash himoyalangan nom. (target, natija) yoki (None, None)."""
    me_name, me_user = uname(u), CL.uname_core(u.username) or (u.username or "")
    my_hash = None
    my_bio = None
    best, best_score = None, 0.0
    for t in await clone_targets(chat):
        if t["k"] == "admin" and t["id"] == u.id:
            continue
        r = {"name": CL.sim(me_name, t["name"]),
             "user": max(CL.sim(u.username, t["user"]), CL.sim(me_user, CL.uname_core(t["user"])))
             if u.username and t["user"] else None,
             "photo": None}
        # har bir belgi faqat shubhalining O'Z maydonidan olinadi — bitta ism ikki marta sanalmasin
        x_name = CL.sim(me_name, CL.uname_core(t["user"])) if t["user"] else 0     # uning ISMI ~ asl username
        x_user = CL.sim(me_user, t["name"]) if me_user else 0                      # uning USERNAME'i ~ asl ism
        nlen = _clen(t["name"])
        # belgilar: N — ism, U — username, P — rasm, B — bio
        sN = (r["name"] >= 0.85 and nlen >= 4) or x_name >= 0.9
        sU = (r["user"] or 0) >= 0.85 or x_user >= 0.9
        sP = False
        if t["k"] in ("admin", "group", "channel"):
            if my_hash is None:
                my_hash = CL.dhash(await user_photo(u.id, True) or b"") or -1
            if my_hash == -1:
                r["ph_why"] = "me"           # shubhalida rasm yo'q yoki yashirilgan
            else:
                other = await (user_photo(t["id"], True) if t["k"] == "admin" else chat_photo(t["id"], True))
                oh = CL.dhash(other) if other else None
                if oh is None:
                    r["ph_why"] = "other"
                else:
                    r["photo"] = CL.hdist(my_hash, oh)
                    sP = r["photo"] <= 6
        # bio: shubhalining bio'si admin bio'si (yoki guruh/kanal tavsifi) bilan bir xil/juda o'xshash — xabarda ko'rsatilmaydi
        sB = False
        if t["k"] in ("admin", "group", "channel"):
            if my_bio is None:
                my_bio = (getattr(await chat_info(u.id), "bio", None) or "").strip()
            oc = await chat_info(t["id"])
            ob = ((getattr(oc, "bio", None) if t["k"] == "admin" else getattr(oc, "description", None)) or "").strip()
            if len(my_bio) >= 8 and len(ob) >= 8:
                r["bio"] = CL.sim(my_bio, ob)
                sB = r["bio"] >= 0.85
        n_sig = sN + sU + sP + sB
        if t["k"] == "name":                 # egasi o'zi himoyaga qo'shgan nom — ism yetarli
            ok = sN or sU
        else:                                # admin, guruh, kanal: bitta o'xshashlik yetmaydi — kamida 2 ta belgi
            ok = n_sig >= 2
        r["sig"] = n_sig
        score = (n_sig + max(r["name"], r["user"] or 0) / 10) if ok else 0.0
        if score > best_score:
            best, best_score, best_r = t, score, r
    return (best, best_r) if best and best_score > 0 else (None, None)


def _tree(rows):
    return "\n".join(("└ " if i == len(rows) - 1 else "├ ") + x for i, x in enumerate(rows))


def clone_caption(u, t, r):
    who_ = {"admin": "👮 Admin", "group": "👥 Guruh", "channel": "📢 Kanal", "name": "🏷 Himoyalangan nom"}[t["k"]]
    me = [f"Ism: {html.escape(uname(u))}", f"Username: {'@' + html.escape(u.username) if u.username else 'yo‘q'}",
          f"ID: <code>{u.id}</code>"]
    them = [f"{'Nomi' if t['k'] in ('group', 'channel', 'name') else 'Ism'}: {html.escape(t['name'])}"]
    if t["k"] != "name":
        them += [f"Username: {'@' + html.escape(t['user']) if t['user'] else 'yo‘q'}", f"ID: <code>{t['id']}</code>"]
    cmp_ = [f"{'Nom' if t['k'] != 'admin' else 'Ism'}: {CL.label(r['name'])}"]
    if t["k"] != "name":
        cmp_.append(f"Username: {CL.label(r['user']) if r['user'] is not None else 'solishtirib bo‘lmadi'}")
        why = {"me": "shubhalida rasm yo'q yoki yashirilgan", "other": "himoyalanganda rasm yo'q yoki yashirilgan"}
        cmp_.append(f"Rasm: {CL.label(r['photo'], 'photo') if r['photo'] is not None else why.get(r.get('ph_why'), 'solishtirib bo‘lmadi')}")
    return ("🛡 <b>Klon bo'lishi mumkin!</b>\n\n"
            f"👤 <b>Shubhali</b>\n{_tree(me)}\n\n<b>{who_}</b>\n{_tree(them)}\n\n🔎 <b>Taqqoslash</b>\n{_tree(cmp_)}\n\n"
            f"⚠️ Ehtiyot bo'ling, bu {'admin' if t['k'] == 'admin' else 'asl'} bo'lmasligi mumkin!\n"
            f"<i>🛡 <a href=\"https://t.me/{BOT_USERNAME}\">{html.escape(sget('bot_name'))}</a> himoyasi</i>")


async def clone_check(chat, u):
    """A'zo kirganda va xabar yozganda chaqiriladi. Shubhali bo'lsa — rasmli ogohlantirish (mute qilinmaydi)."""
    try:
        if u.is_bot or not cfg(chat.id).get("imp", True) or u.id in (cfg(chat.id).get("imp_ok") or []):
            return
        sig = (uname(u), u.username or "")
        seen = _clone_seen.get((chat.id, u.id))
        if seen and seen[0] == sig and time.time() - seen[1] < 12 * 3600:
            return
        _clone_seen[(chat.id, u.id)] = (sig, time.time())
        t, r = await clone_match(chat, u)
        if not t:
            return
        pic = CL.collage(await user_photo(u.id, True),
                         await (user_photo(t["id"], True) if t["k"] == "admin" else
                                chat_photo(t["id"], True) if t["k"] in ("group", "channel") else asyncio.sleep(0)),
                         r.get("photo"), TR.tr("Shubhali", chat_lang(chat.id)),
                         TR.tr({"admin": "Admin", "group": "Guruh", "channel": "Kanal"}.get(t["k"], "Asl"), chat_lang(chat.id)))
        kb = InlineKeyboardMarkup(inline_keyboard=[[btn("⛔ Ban", "danger", callback_data=f"imp:ban:{u.id}"),
                                                    btn("✅ Klon emas", "success", callback_data=f"imp:ok:{u.id}")]])
        cap = clone_caption(u, t, r)
        if pic:
            m = await bot.send_photo(chat.id, BufferedInputFile(pic, "klon.png"), caption=cap, reply_markup=kb)
        else:
            m = await bot.send_message(chat.id, cap, reply_markup=kb, disable_web_page_preview=True)
        del_later(chat.id, m.message_id, PUN_TTL)
        log_add(chat.id, "clone", u, note=f"{t['k']}: {t['name']}")
        cnt_add(chat.id, "clones")
        bg(notify(chat.id, "imp", f"🕵️ Klon bo'lishi mumkin: {html.escape(uname(u))} → "
                                  f"<b>{html.escape(t['name'])}</b>", dm=False))
    except Exception as e:
        log.warning("clone_check: %s", e)


@dp.callback_query(F.data.startswith("imp:"))
async def clone_button(cb: CallbackQuery):
    _, act, uid = cb.data.split(":")
    uid, chat_id = int(uid), cb.message.chat.id
    if not await is_admin(chat_id, cb.from_user.id):
        return await cb.answer("⛔ Bu tugma faqat adminlar uchun.", show_alert=True)
    if not await has_right(chat_id, cb.from_user.id, "can_restrict_members"):
        return await cb.answer(f"⛔ Sizda «{RIGHT_NAME['can_restrict_members']}» huquqi yo'q.", show_alert=True)
    name = _name_of(chat_id, uid)
    if act == "ban":
        try:
            await bot.ban_chat_member(chat_id, uid)
        except Exception:
            return await cb.answer("❗ Botda a'zolarni chiqarish huquqi yo'q.", show_alert=True)
        log_add(chat_id, "ban", uid=uid, name=name, note="klon")
        txt = f"⛔ <b>Klon chiqarildi</b>\n👤 {tlink(uid, name)} · <code>{uid}</code>\n👮 Admin: {who(cb.from_user)}"
        try:
            if cb.message.photo:
                await cb.message.edit_caption(caption=txt, reply_markup=None)
            else:
                await cb.message.edit_text(txt, reply_markup=None)
        except Exception:
            pass
        return await cb.answer("⛔ Chiqarildi")
    c = cfg(chat_id)
    ok = list(c.get("imp_ok") or [])
    if uid not in ok:
        ok.append(uid)
    c["imp_ok"] = ok[-500:]
    save_cfg(chat_id, c)
    try:
        await cb.message.delete()
    except Exception:
        pass
    await cb.answer("✅ Klon emas — endi tekshirilmaydi")


# ═══════════════════════ Admin buyruqlari ═══════════════════════
MSG_TTL = None        # buyruqlar va bot javoblari O'CHIRILMAYDI (ega so'rovi bilan)
PUN_TTL = MSG_TTL      # jazo xabarlari
INFO_TTL = MSG_TTL     # /id, /top, /me, /stat javoblari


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


def del_later(chat_id, mid, sec):
    """Xabarni keyinroq o'chiradi. Uzoq muddatlilar bazaga yoziladi — qayta ishga tushsa ham o'chadi.
    sec=None — o'chirilmaydi."""
    if sec is None:
        return
    if sec <= 300:
        bg(later_delete(chat_id, mid, sec))
    else:
        ex("INSERT OR REPLACE INTO deletes(chat_id, msg_id, at) VALUES(?,?,?)", chat_id, mid, time.time() + sec)


async def reply_tmp(msg, text, sec=60, **kw):
    """Buyruqqa javob — endi o'chirilmaydi (ega so'rovi: buyruqlar va javoblari guruhda qoladi)."""
    try:
        return await msg.reply(text, **kw)
    except Exception:
        return None


def cmd_args(msg):
    """Buyruqdan keyingi matn (masalan «/mute @ali 1h» → «@ali 1h»)."""
    t = msg.text or msg.caption or ""
    parts = t.split(maxsplit=1)
    return parts[1] if len(parts) > 1 else ""


async def resolve_target(msg):
    """Kimga: javob qilingan xabar, @username, ID yoki ism-belgi (text_mention).
    → (odam yoki kanal | None, qolgan matn, topilmagan_nom | None)."""
    rest = cmd_args(msg)
    r = msg.reply_to_message
    if r and (r.from_user or r.sender_chat) and not (r.from_user and r.from_user.id == 777000 and not r.sender_chat):
        if r.sender_chat and r.sender_chat.id != msg.chat.id:
            return r.sender_chat, rest, None
        if r.from_user:
            return r.from_user, rest, None
    tok, _, after = rest.partition(" ")
    tok, after = tok.strip(), after.strip()
    if not tok:
        return None, rest, None
    for e in msg.entities or []:                               # ism ustiga bosib belgilangan (username'siz) odam
        if e.type == "text_mention" and e.user:
            t16 = (msg.text or "").encode("utf-16-le")      # Telegram o'rinlarni UTF-16 da beradi (emoji 2 birlik)
            return e.user, t16[(e.offset + e.length) * 2:].decode("utf-16-le", "ignore").strip(), None
    uid = None
    if tok.lstrip("-").isdigit():
        uid = int(tok)
    elif re.fullmatch(r"@?[A-Za-z][A-Za-z0-9_]{3,31}", tok):
        un = tok.lstrip("@").lower()
        row = (q1("SELECT user_id FROM members WHERE chat_id=? AND lower(username)=?", msg.chat.id, un)
               or q1("SELECT user_id FROM users WHERE lower(username)=?", un)
               or q1("SELECT user_id FROM members WHERE lower(username)=? LIMIT 1", un))
        if row:
            uid = row["user_id"]
        else:
            try:
                ch = await bot.get_chat("@" + un)
                if ch.type == ChatType.PRIVATE:
                    uid = ch.id
            except Exception:
                pass
        if not uid:
            return None, after, "@" + un
    else:
        return None, rest, None
    try:
        return (await bot.get_chat_member(msg.chat.id, uid)).user, after, None
    except Exception:
        n = q1("SELECT name, username FROM members WHERE chat_id=? AND user_id=?", msg.chat.id, uid)
        return _NS(id=uid, first_name=(n["name"] if n else str(uid)), last_name=None,
                                     username=(n["username"] if n else None), is_bot=False,
                                     full_name=(n["name"] if n else str(uid))), after, None


TARGET_HELP = ("↩️ Kimga ekanini ko'rsating — xabariga <b>javob</b> qilib yozing yoki @username / ID qo'shing:\n"
               "<code>{c} @username</code> yoki <code>{c} 123456789</code>")


async def admin_target(msg: Message, right="can_restrict_members", allow_admin=False, mod_ok=False):
    """Huquqni tekshiradi va kimga qo'llanishini topadi. → (odam | None, qolgan matn)."""
    if not await check_right(msg, right, mod_ok):
        return None, ""
    t, rest, missing = await resolve_target(msg)
    cmd = ((msg.text or "").split() or ["/"])[0].split("@")[0]
    if missing:
        await reply_tmp(msg, f"🔍 <b>{html.escape(missing)}</b> topilmadi — bu odam guruhda biror marta yozgan bo'lishi kerak.\n"
                             f"ID bilan yozib ko'ring: <code>{html.escape(cmd)} 123456789</code>")
        return None, rest
    if not t:
        await reply_tmp(msg, TARGET_HELP.format(c=html.escape(cmd)))
        return None, rest
    if not hasattr(t, "first_name") and right == "can_restrict_members" and cmd.lstrip("/.") not in ("ban",):
        await reply_tmp(msg, "ℹ️ Bu xabar kanal nomidan yozilgan — kanalni faqat <b>/ban</b> bilan bloklash mumkin.")
        return None, rest
    if hasattr(t, "first_name") and not allow_admin and await is_admin(msg.chat.id, t.id):
        await reply_tmp(msg, "🙅 Adminga bu buyruqni qo'llab bo'lmaydi.", 15)
        return None, rest
    if (hasattr(t, "first_name") and is_mod(msg.chat.id, t.id) and t.id != msg.from_user.id
            and not await is_admin(msg.chat.id, msg.from_user.id)):
        await reply_tmp(msg, "🙅 Moderator boshqa moderatorni jazolay olmaydi.", 15)
        return None, rest
    return t, rest


def who(u):
    """Admin nomi (anonim admin bo'lsa — 'Anonim admin')."""
    if not u or u.id == 1087968824:
        return "Anonim admin"
    return mention(u) + (" · 🛡 moderator" if AS_MOD.get() else "")


def tlink(uid, name):
    return f'<a href="tg://user?id={uid}">{html.escape(name or "Foydalanuvchi")}</a>'


def wmax(chat_id):
    return cfg(chat_id)["warn"]["max"]


def warn_bar(w, m=3):
    w = max(0, min(m, w))
    return "🟥" * w + "⬜" * (m - w)


def get_warns(chat_id, uid):
    m = q1("SELECT warns, warn_ts FROM members WHERE chat_id=? AND user_id=?", chat_id, uid)
    if not m:
        return 0
    exp = cfg(chat_id)["warn"]["exp"]
    if m["warns"] and exp and m["warn_ts"] and time.time() - m["warn_ts"] > exp * 86400:
        ex("UPDATE members SET warns=0 WHERE chat_id=? AND user_id=?", chat_id, uid)   # muddati o'tdi
        return 0
    return m["warns"]


def set_warns(chat_id, uid, name, w):
    ex("INSERT INTO members(chat_id, user_id, name, warns, seen, warn_ts) VALUES(?,?,?,?,?,?) "
       "ON CONFLICT(chat_id, user_id) DO UPDATE SET warns=excluded.warns, warn_ts=excluded.warn_ts",
       chat_id, uid, name, max(0, w), time.time(), time.time())


def mod_kb(text, data):
    return InlineKeyboardMarkup(inline_keyboard=[[btn(text, callback_data=data)]])


# ── xabar shablonlari (tugma bosilganda shu xabar o'zgaradi)
def t_warn(uid, name, w, adm, why="", m=3):
    return (f"⚠️ <b>Ogohlantirish</b>\n👤 {tlink(uid, name)}  {warn_bar(w, m)} <b>{w}/{m}</b>"
            + (f"\n📝 Sabab: {html.escape(why)}" if why else "") + f"\n👮 Admin: {adm}")


def t_unwarn(uid, name, w, adm, m=3):
    return f"➖ <b>Ogohlantirish olib tashlandi</b>\n👤 {tlink(uid, name)}  {warn_bar(w, m)} <b>{w}/{m}</b>\n👮 Admin: {adm}"


def t_mute(uid, name, sec, adm, why=""):
    until = datetime.fromtimestamp(time.time() + sec, TZ)
    return (f"🔇 <b>{tlink(uid, name)} mute qilindi</b> — {dur_txt(sec)}\n⏰ {until:%H:%M}"
            f"{'' if sec < 86400 else f' ({until:%d.%m})'} gacha"
            + (f"\n📝 Sabab: {html.escape(why)}" if why else "") + f"\n👮 Admin: {adm}")


def t_unmute(uid, name, adm):
    return f"🔊 <b>{tlink(uid, name)} unmute qilindi</b>\nEndi yoza oladi.\n👮 Admin: {adm}"


def t_ban(uid, name, adm):
    return f"⛔ <b>{tlink(uid, name)} guruhdan chiqarildi</b>\n👮 Admin: {adm}"


def t_unban(uid, name, adm):
    return f"✅ <b>{tlink(uid, name)} unban qilindi</b>\nEndi guruhga qayta kira oladi.\n👮 Admin: {adm}"


def t_lock(sec, adm):
    return ("🔒 <b>Guruh yopildi</b>\nHozir faqat adminlar yoza oladi."
            + (f"\n⏱ {dur_txt(sec)}dan keyin o'zi ochiladi." if sec else "") + f"\n👮 Admin: {adm}")


def t_unlock(adm):
    return f"🔓 <b>Guruh ochildi</b>\nHamma yoza oladi.\n👮 Admin: {adm}"


async def mod_send(msg: Message, text, kb=None):
    """Jazo xabari: admin buyrug'i ham, bot xabari ham guruhda qoladi (o'chirilmaydi)."""
    del_later(msg.chat.id, msg.message_id, MSG_TTL)
    try:
        m = await bot.send_message(msg.chat.id, text, reply_markup=kb)
        del_later(m.chat.id, m.message_id, PUN_TTL)
    except Exception as e:
        log.warning("mod_send: %s", e)


async def do_warn(chat_id, uid, name, delta):
    w = get_warns(chat_id, uid) + delta
    set_warns(chat_id, uid, name, w)
    return max(0, w)


@dp.message(GROUPS, Command("kick", prefix=CMD_PREFIX))
async def cmd_kick(msg: Message):
    """👢 Chiqarish: ban emas — odam keyin havola orqali qaytib kira oladi."""
    t, rest = await admin_target(msg)
    if not t or not hasattr(t, "first_name"):
        return
    try:
        await bot.ban_chat_member(msg.chat.id, t.id, until_date=int(time.time()) + 60)
        await bot.unban_chat_member(msg.chat.id, t.id, only_if_banned=True)
    except Exception:
        return await reply_tmp(msg, "❗ Botda a'zolarni chiqarish huquqi yo'q.")
    log_add(msg.chat.id, "kick", t, note=rest[:200])
    await mod_send(msg, f"👢 <b>{tlink(t.id, uname(t))} guruhdan chiqarildi</b>\nXohlasa havola orqali qaytib kira oladi."
                        + (f"\n📝 Sabab: {html.escape(rest[:200])}" if rest else "") + f"\n👮 {who(msg.from_user)}")


async def can_manage_mods(chat_id, uid):
    """Moderator tayinlash: faqat guruh egasi yoki «Admin qo'shish» huquqi bor admin."""
    try:
        m = await bot.get_chat_member(chat_id, uid)
    except Exception:
        return False
    return m.status == ChatMemberStatus.CREATOR or bool(getattr(m, "can_promote_members", False))


@dp.message(GROUPS, Command("mod", "unmod", prefix=CMD_PREFIX))
async def cmd_mod(msg: Message):
    """🛡 /mod @user — moderator qilish, /unmod @user — olib tashlash. Moderator Telegram'da admin emas:
    bot orqali faqat /warn, /unwarn, /mute, /unmute ishlata oladi."""
    cid = msg.chat.id
    add_ = (msg.text or "").split()[0].lstrip("/.!").split("@")[0].lower() == "mod"
    if not msg.from_user or not await can_manage_mods(cid, msg.from_user.id):
        return await reply_tmp(msg, "⛔ Moderatorni faqat guruh egasi yoki «Admin qo'shish» huquqi bor admin tayinlay oladi.")
    t, _, missing = await resolve_target(msg)
    cmd = "/mod" if add_ else "/unmod"
    if missing:
        return await reply_tmp(msg, f"🔍 <b>{html.escape(missing)}</b> topilmadi — ID bilan yozib ko'ring: <code>{cmd} 123456789</code>")
    if not t or not hasattr(t, "first_name") or getattr(t, "is_bot", False):
        return await reply_tmp(msg, TARGET_HELP.format(c=cmd))
    c = cfg(cid)
    mods = list(c.get("mods") or [])
    nm = tlink(t.id, uname(t))
    if add_:
        if await is_admin(cid, t.id):
            return await reply_tmp(msg, f"ℹ️ {nm} allaqachon admin — moderator qilish shart emas.")
        if t.id in mods:
            return await reply_tmp(msg, f"ℹ️ {nm} allaqachon moderator.")
        if len(mods) >= 30:
            return await reply_tmp(msg, "❗ Ko'pi bilan 30 ta moderator bo'ladi.")
        mods.append(t.id)
        text_ = (f"🛡 <b>{nm} moderator bo'ldi!</b>\n\n<blockquote>Endi bot orqali quyidagilarni qila oladi:\n"
                 "⚠️ /warn · /unwarn — ogohlantirish\n🔇 /mute · /unmute — yozishni cheklash</blockquote>\n\n"
                 f"👑 Tayinladi: {who(msg.from_user)}")
    else:
        if t.id not in mods:
            return await reply_tmp(msg, f"ℹ️ {nm} moderator emas.")
        mods.remove(t.id)
        text_ = f"➖ <b>{nm} endi moderator emas.</b>\n👑 {who(msg.from_user)}"
    c["mods"] = mods
    save_cfg(cid, c)
    ADM.set(msg.from_user.id)
    log_add(cid, "mod" if add_ else "unmod", t)
    await msg.reply(text_)


@dp.message(GROUPS, Command("mods", "moderatorlar", prefix=CMD_PREFIX))
async def cmd_mods(msg: Message):
    mods = cfg(msg.chat.id).get("mods") or []
    if not mods:
        return await msg.reply("🛡 Bu guruhda moderator yo'q.\n\nTayinlash: <code>/mod @username</code> (guruh egasi)")
    rows = []
    for i, uid in enumerate(mods, 1):
        r = q1("SELECT name FROM members WHERE chat_id=? AND user_id=?", msg.chat.id, uid)
        rows.append(f"{i}. {tlink(uid, r['name'] if r and r['name'] else str(uid))}")
    await msg.reply(f"🛡 <b>Moderatorlar · {len(mods)} ta</b>\n\n<blockquote>" + "\n".join(rows) + "</blockquote>")


@dp.message(GROUPS, Command("staff", prefix=CMD_PREFIX))
async def cmd_staff(msg: Message):
    """👥 Guruh jamoasi (menyuda ko'rinmaydi): ega → bosh adminlar → adminlar → moderatorlar."""
    cid = msg.chat.id
    try:
        mems = list(await bot.get_chat_administrators(cid))          # har doim yangi ro'yxat
    except Exception as ex_:
        log.info("staff %s: %s", cid, ex_)
        mems = list((_rights.get(cid) or {}).values())
    if not mems:
        return await reply_tmp(msg, "❗ Adminlar ro'yxatini olib bo'lmadi — bot guruhda admin ekanini tekshiring.")
    e = html.escape

    def who_(u, title=None, anon=False):
        if anon:
            return "<i>Anonim admin</i>"
        lab = f"@{e(u.username)}" if getattr(u, "username", None) else tlink(u.id, uname(u))
        return lab + (f" — <i>{e(title)}</i>" if title else "")

    # ⭐ Bosh admin — barcha huquqlari yoqilgan admin («Anonim qolish»dan tashqari).
    need = ["can_manage_chat", "can_change_info", "can_delete_messages", "can_restrict_members", "can_invite_users",
            "can_pin_messages", "can_manage_video_chats", "can_promote_members"]
    if getattr(msg.chat, "is_forum", False):
        need.append("can_manage_topics")
    adm_all = [m for m in mems if m.status == ChatMemberStatus.ADMINISTRATOR]
    for k in ("can_post_stories", "can_edit_stories", "can_delete_stories"):     # guruhda bor bo'lsagina talab qilinadi
        if any(getattr(m, k, False) for m in adm_all):
            need.append(k)

    def is_head(m):
        return all(getattr(m, k, False) for k in need)

    owner = [m for m in mems if m.status == ChatMemberStatus.CREATOR]
    adm = [m for m in mems if m.status == ChatMemberStatus.ADMINISTRATOR and not m.user.is_bot]
    head = [m for m in adm if is_head(m)]
    rest = [m for m in adm if not is_head(m)]
    ids = {m.user.id for m in mems}
    mods = [u for u in (cfg(cid).get("mods") or []) if u not in ids]
    tree = lambda rows: "\n".join(("└ " if i == len(rows) - 1 else "├ ") + r for i, r in enumerate(rows))
    parts = [f"👥 <b>{e((msg.chat.title or 'Guruh').upper())} — JAMOA</b>"]

    def block(title, rows):
        if rows:
            parts.append(f"{title}\n{tree(rows)}")

    block("👑 <b>Ega</b>", [who_(m.user, getattr(m, "custom_title", None), getattr(m, "is_anonymous", False)) for m in owner]
          or ["<i>yashirin</i>"])
    block(f"⭐ <b>Bosh adminlar</b> ({len(head)})",
          [who_(m.user, getattr(m, "custom_title", None), getattr(m, "is_anonymous", False)) for m in head])
    block(f"👮 <b>Adminlar</b> ({len(rest)})",
          [who_(m.user, getattr(m, "custom_title", None), getattr(m, "is_anonymous", False)) for m in rest])
    mrows = []
    for uid in mods:
        r = q1("SELECT name, username FROM members WHERE chat_id=? AND user_id=?", cid, uid)
        mrows.append(f"@{e(r['username'])}" if r and r["username"] else tlink(uid, r["name"] if r and r["name"] else str(uid)))
    block(f"🛡 <b>Moderatorlar</b> ({len(mods)})", mrows)
    await msg.reply("\n\n".join(parts)[:4000], disable_web_page_preview=True)


@dp.message(GROUPS, Command("ban", prefix=CMD_PREFIX))
async def cmd_ban(msg: Message):
    t, _ = await admin_target(msg)
    if not t:
        return
    try:
        if hasattr(t, "first_name"):
            await bot.ban_chat_member(msg.chat.id, t.id)
            log_add(msg.chat.id, "ban", t, note=f"admin: {uname(msg.from_user)}")
            await mod_send(msg, t_ban(t.id, uname(t), who(msg.from_user)), mod_kb("↩️ Bekor qilish", f"md:unban:{t.id}"))
        else:
            await bot.ban_chat_sender_chat(msg.chat.id, t.id)
            await mod_send(msg, f"⛔ <b>{html.escape(t.title or '')}</b> kanali bloklandi\n👮 Admin: {who(msg.from_user)}",
                           mod_kb("↩️ Bekor qilish", f"md:unbanch:{t.id}"))
    except Exception:
        await reply_tmp(msg, "❗ Botda a'zolarni chiqarish huquqi yo'q.")


@dp.message(GROUPS, Command("unban", prefix=CMD_PREFIX))
async def cmd_unban(msg: Message, command: CommandObject):
    u, _ = await admin_target(msg, allow_admin=True)
    if not u or not hasattr(u, "first_name"):
        return
    uid = u.id
    try:
        await bot.unban_chat_member(msg.chat.id, uid, only_if_banned=True)
        name = uname(u)
        await mod_send(msg, t_unban(uid, name, who(msg.from_user)))
    except Exception:
        await reply_tmp(msg, "❗ Bajarib bo'lmadi.")


@dp.message(GROUPS, Command("mute", prefix=CMD_PREFIX))
async def cmd_mute(msg: Message, command: CommandObject):
    t, rest = await admin_target(msg, mod_ok=True)
    if not t or not hasattr(t, "first_name"):
        return
    args = rest.split(maxsplit=1)
    sec = parse_dur(args[0], 3600) if args else 3600
    why = args[1] if len(args) > 1 else ("" if args and re.fullmatch(r"\d+\s*\w*", args[0]) else rest)
    if await mute(msg.chat.id, t.id, sec):
        log_add(msg.chat.id, "mute", t, note=dur_txt(sec))
        await mod_send(msg, t_mute(t.id, uname(t), sec, who(msg.from_user), why), mod_kb("🔊 Unmute", f"md:unmute:{t.id}"))
    else:
        await reply_tmp(msg, "❗ Botda a'zolarni cheklash huquqi yo'q.")


@dp.message(GROUPS, Command("unmute", prefix=CMD_PREFIX))
async def cmd_unmute(msg: Message):
    t, _ = await admin_target(msg, allow_admin=True, mod_ok=True)
    if t and hasattr(t, "first_name"):
        if await unmute(msg.chat.id, t.id):
            await mod_send(msg, t_unmute(t.id, uname(t), who(msg.from_user)))
        else:
            await reply_tmp(msg, "❗ Botda a'zolarni cheklash huquqi yo'q.")


async def warn_apply(chat_id, uid, name, adm_html, why=""):
    """Ogohlantirish beradi. Chegaraga yetsa — guruh sozlamasidagi jazo. (matn, tugma) qaytaradi."""
    wc = cfg(chat_id)["warn"]
    m = wc["max"]
    w = await do_warn(chat_id, uid, name, +1)
    log_add(chat_id, "warn", uid=uid, name=name, note=f"{w}/{m}")
    if w < m:
        return t_warn(uid, name, w, adm_html, why, m), mod_kb("➖ Unwarn", f"md:unwarn:{uid}")
    set_warns(chat_id, uid, name, 0)
    why_ = f"{m}/{m} ogohlantirish"
    act = wc["act"]
    if act in ("mute1d", "mute7d"):
        sec = 86400 if act == "mute1d" else 7 * 86400
        await mute(chat_id, uid, sec)
        log_add(chat_id, "mute", uid=uid, name=name, note=why_)
        return t_mute(uid, name, sec, adm_html, why_), mod_kb("🔊 Unmute", f"md:unmute:{uid}")
    try:
        await bot.ban_chat_member(chat_id, uid)
        if act == "kick":
            await bot.unban_chat_member(chat_id, uid, only_if_banned=True)
    except Exception as e:
        log.warning("warn jazosi: %s", e)
    log_add(chat_id, "kick" if act == "kick" else "ban", uid=uid, name=name, note=why_)
    if act == "kick":
        return (f"👢 <b>{tlink(uid, name)} guruhdan chiqarildi</b>\n📝 Sabab: {why_}\n👮 Admin: {adm_html}"), None
    return t_ban(uid, name, adm_html) + f"\n📝 Sabab: {why_}", mod_kb("↩️ Bekor qilish", f"md:unban:{uid}")


@dp.message(GROUPS, Command("warn", prefix=CMD_PREFIX))
async def cmd_warn(msg: Message, command: CommandObject):
    t, rest = await admin_target(msg, mod_ok=True)
    if not t or not hasattr(t, "first_name"):
        return
    txt, kb = await warn_apply(msg.chat.id, t.id, uname(t), who(msg.from_user), rest)
    await mod_send(msg, txt, kb)


@dp.message(GROUPS, Command("unwarn", prefix=CMD_PREFIX))
async def cmd_unwarn(msg: Message):
    t, _ = await admin_target(msg, allow_admin=True, mod_ok=True)
    if not t or not hasattr(t, "first_name"):
        return
    if get_warns(msg.chat.id, t.id) <= 0:
        return await reply_tmp(msg, f"👍 {mention(t)} da ogohlantirish yo'q.", 20)
    w = await do_warn(msg.chat.id, t.id, uname(t), -1)
    log_add(msg.chat.id, "unwarn", t, note=f"{w}/{wmax(msg.chat.id)}")
    await mod_send(msg, t_unwarn(t.id, uname(t), w, who(msg.from_user), wmax(msg.chat.id)), mod_kb("➕ 1 warn", f"md:warn:{t.id}"))


# ── inline tugmalar: faqat kerakli huquqi bor adminlar bosa oladi
MD_RIGHT = {"unwarn": "can_restrict_members", "warn": "can_restrict_members", "unmute": "can_restrict_members",
            "unban": "can_restrict_members", "unbanch": "can_restrict_members", "unlock": "can_change_info"}


def _name_of(chat_id, uid):
    r = q1("SELECT name FROM members WHERE chat_id=? AND user_id=?", chat_id, uid)
    return r["name"] if r and r["name"] else "Foydalanuvchi"


@dp.callback_query(F.data.startswith("md:"))
async def mod_button(cb: CallbackQuery):
    parts = cb.data.split(":")
    act, arg = parts[1], int(parts[2]) if len(parts) > 2 and parts[2].lstrip("-").isdigit() else 0
    chat_id = cb.message.chat.id
    right = MD_RIGHT.get(act)
    mod_ = act in ("warn", "unwarn", "unmute") and is_mod(chat_id, cb.from_user.id)
    if mod_ and not await is_admin(chat_id, cb.from_user.id):
        AS_MOD.set(True)
    if not mod_ and not await is_admin(chat_id, cb.from_user.id):
        return await cb.answer("⛔ Bu tugma faqat adminlar uchun.", show_alert=True)
    if not mod_ and right and not await has_right(chat_id, cb.from_user.id, right):
        return await cb.answer(f"⛔ Sizda «{RIGHT_NAME[right]}» huquqi yo'q.", show_alert=True)
    adm = who(cb.from_user)
    ADM.set(cb.from_user.id)
    name = _name_of(chat_id, arg)
    txt, kb = None, None
    try:
        if act == "unwarn":
            if get_warns(chat_id, arg) <= 0:
                return await cb.answer("Ogohlantirishi qolmagan.", show_alert=True)
            w = await do_warn(chat_id, arg, name, -1)
            log_add(chat_id, "unwarn", uid=arg, name=name, note=f"{w}/{wmax(chat_id)}")
            txt, kb = t_unwarn(arg, name, w, adm, wmax(chat_id)), mod_kb("➕ 1 warn", f"md:warn:{arg}")
        elif act == "warn":
            txt, kb = await warn_apply(chat_id, arg, name, adm)
        elif act == "unmute":
            if not await unmute(chat_id, arg):
                return await cb.answer("❗ Botda cheklash huquqi yo'q.", show_alert=True)
            txt = t_unmute(arg, name, adm)
        elif act == "unban":
            await bot.unban_chat_member(chat_id, arg, only_if_banned=True)
            txt = t_unban(arg, name, adm)
        elif act == "unbanch":
            await bot.unban_chat_sender_chat(chat_id, arg)
            txt = f"✅ <b>Kanal blokdan chiqarildi</b>\n👮 Admin: {adm}"
        elif act == "unlock":
            if not await unlock_chat(chat_id):
                return await cb.answer("❗ Botda huquq yo'q.", show_alert=True)
            txt = t_unlock(adm)
        else:
            return await cb.answer()
    except Exception as e:
        log.warning("mod_button %s: %s", act, e)
        return await cb.answer("❗ Bajarib bo'lmadi.", show_alert=True)
    try:
        await cb.message.edit_text(txt, reply_markup=kb)
    except Exception:
        pass
    await cb.answer("✅ Bajarildi")


PUN_LABEL = {"ban": ("⛔", "Ban"), "kick": ("👢", "Guruhdan chiqarildi"), "mute": ("🔇", "Mute"), "warn": ("⚠️", "Ogohlantirish"),
             "unban": ("✅", "Bandan chiqarildi"), "unmute": ("🔊", "Mute olib tashlandi"), "unwarn": ("➖", "Ogohlantirish olib tashlandi")}


async def pun_hooks(chat_id, kind, uid, name, note, adm):
    """📋 Jazo jurnali kanaliga yozish va ⚖️ jazolangan odamga e'tiroz imkonini taklif qilish."""
    c, g, e = cfg(chat_id), get_group(chat_id), html.escape
    title = g["title"] if g else ""
    jl = ""                                          # 📋 jazo jurnali kanali olib tashlangan
    if jl:
        ic, lb = PUN_LABEL.get(kind, ("📋", kind))
        an = None
        if adm:
            r_ = q1("SELECT name FROM members WHERE chat_id=? AND user_id=?", chat_id, adm) or q1("SELECT name FROM users WHERE user_id=?", adm)
            an = r_["name"] if r_ else str(adm)
        txt = (f"{ic} <b>{lb}</b>\n<blockquote>👤 {tlink(uid, name)} · <code>{uid}</code>\n🏠 {e(title)}\n"
               f"👮 {e(an) if an else 'Bot (avtomatik)'}" + (f"\n📝 {e(note)}" if note else "") +
               f"\n🕒 {datetime.now(TZ):%d.%m.%Y %H:%M}</blockquote>")
        try:
            await bot.send_message(jl, txt, disable_web_page_preview=True)
        except Exception as ex_:
            log.info("jazo jurnali %s: %s", chat_id, ex_)
            if once(("jlogerr", chat_id), 86400):
                bg(notify(chat_id, "warn", "⚠️ Jazo jurnali kanaliga yozib bo'lmadi — botni o'sha kanalga admin qiling."))
    if kind in ("ban", "kick", "mute", "warn") and uid and once(("apl", chat_id, uid, kind), 3600):
        ic, lb = PUN_LABEL[kind]
        try:
            await bot.send_message(uid, f"{ic} Siz <b>«{e(title)}»</b> guruhida jazolandingiz: <b>{lb}</b>"
                                        + (f"\n<blockquote>📝 Sabab: {e(note)}</blockquote>" if note else "")
                                        + "\n\nNoto'g'ri deb hisoblasangiz, adminlarga e'tiroz yuboring 👇",
                                   reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("⚖️ E'tiroz bildirish", "primary",
                                                                                         callback_data=f"apl:{chat_id}:{kind}")]]))
        except Exception:
            pass                                    # botni ochmagan — yoza olmaymiz


@dp.callback_query(F.data.startswith("apl:"))
async def appeal_start(cb: CallbackQuery):
    _, cid, kind = cb.data.split(":")
    cid = int(cid)
    if q1("SELECT 1 FROM appeals WHERE chat_id=? AND user_id=? AND status='wait'", cid, cb.from_user.id):
        return await cb.answer("⏳ E'tirozingiz adminlarda ko'rib chiqilmoqda.", show_alert=True)
    ask_set(cb.from_user.id, k="apl", gid=cid, kind=kind)
    await cb.answer()
    await bot.send_message(cb.from_user.id, "✍️ <b>E'tirozingizni yozing</b>\n\nNima uchun jazo noto'g'ri ekanini qisqa tushuntiring — "
                                            "xabaringiz guruh adminlariga yuboriladi 👇", reply_markup=cancel_kb())


async def appeal_in(msg: Message, d):
    if not msg.text or len(msg.text.strip()) < 3:
        return await msg.answer("✍️ E'tirozni matn bilan yozing.", reply_markup=cancel_kb())
    _ask.pop(msg.from_user.id, None)
    cid, kind, u = d["gid"], d["kind"], msg.from_user
    last = q1("SELECT note FROM logs WHERE chat_id=? AND user_id=? AND kind=? ORDER BY ts DESC LIMIT 1", cid, u.id, kind)
    cur = db.execute("INSERT INTO appeals(chat_id, user_id, kind, note, text, ts, status) VALUES(?,?,?,?,?,?,'wait')",
                     (cid, u.id, kind, last["note"] if last else "", msg.text.strip()[:1000], time.time()))
    db.commit()
    aid = cur.lastrowid
    g, e = get_group(cid), html.escape
    ic, lb = PUN_LABEL.get(kind, ("📋", kind))
    txt = (f"⚖️ <b>Jazoga e'tiroz</b> — «{e(g['title'] if g else '')}»\n<blockquote>👤 {tlink(u.id, uname(u))}"
           + (f" · @{e(u.username)}" if u.username else "") + f"\n{ic} Jazo: {lb}"
           + (f"\n📝 Sabab: {e(last['note'])}" if last and last["note"] else "") + f"</blockquote>\n<blockquote>💬 {e(msg.text.strip()[:1000])}</blockquote>")
    kb = InlineKeyboardMarkup(inline_keyboard=[[btn("✅ Jazoni bekor qilish", "success", callback_data=f"aplok:{aid}"),
                                                btn("❌ Rad etish", "danger", callback_data=f"aplno:{aid}")]])
    sent = 0
    for a in await admin_list(cid):
        if a.is_bot or not q1("SELECT 1 FROM users WHERE user_id=? AND blocked=0", a.id):
            continue
        try:
            await bot.send_message(a.id, txt, reply_markup=kb, disable_web_page_preview=True)
            sent += 1
        except Exception:
            pass
    ex("INSERT INTO notifs(chat_id, ts, kind, text) VALUES(?,?,?,?)", cid, time.time(), "report", f"⚖️ {e(uname(u))} jazoga e'tiroz bildirdi")
    await msg.answer("📨 <b>E'tirozingiz adminlarga yuborildi.</b>\nQaror chiqqanda shu yerga xabar keladi." if sent else
                     "📨 E'tirozingiz qabul qilindi — adminlar Mini App'da ko'radi.")


async def appeal_apply(a, yes, by_id, *_):
    """E'tiroz qarori: qabul bo'lsa — jazo bekor qilinadi; odamga natija yuboriladi. Bajarildimi (True/False)."""
    cid, uid, kind = a["chat_id"], a["user_id"], a["kind"]
    done = True
    if yes:
        mn = q1("SELECT name FROM members WHERE chat_id=? AND user_id=?", cid, uid)
        nm = mn["name"] if mn else None
        tok = ADM.set(by_id)
        try:
            if kind == "mute":
                done = await unmute(cid, uid)
                log_add(cid, "unmute", None, note="e'tiroz qabul qilindi", uid=uid, name=nm)
            elif kind in ("ban", "kick"):
                try:
                    await bot.unban_chat_member(cid, uid, only_if_banned=True)
                except Exception:
                    done = False
                log_add(cid, "unban", None, note="e'tiroz qabul qilindi", uid=uid, name=nm)
            elif kind == "warn":
                set_warns(cid, uid, nm, get_warns(cid, uid) - 1)
                log_add(cid, "unwarn", None, note="e'tiroz qabul qilindi", uid=uid, name=nm)
        finally:
            ADM.reset(tok)
    ex("UPDATE appeals SET status=?, by_id=? WHERE id=?", "ok" if yes else "no", by_id, a["id"])
    g = get_group(cid)
    t_ = html.escape(g["title"] if g else "")
    try:
        await bot.send_message(uid, (f"✅ <b>«{t_}»</b>: e'tirozingiz qabul qilindi — jazo bekor qilindi."
                                     + ("\nGuruhga qaytadan kirishingiz mumkin." if kind in ("ban", "kick") else ""))
                               if yes else f"❌ <b>«{t_}»</b>: adminlar e'tirozingizni rad etdi.")
    except Exception:
        pass
    return done


@dp.callback_query(F.data.startswith(("aplok:", "aplno:")))
async def appeal_decide(cb: CallbackQuery):
    yes = cb.data.startswith("aplok:")
    a = q1("SELECT * FROM appeals WHERE id=?", int(cb.data.split(":")[1]))
    if not a:
        return await cb.answer("Topilmadi", show_alert=True)
    if cb.from_user.id != OWNER_ID and not await is_admin(a["chat_id"], cb.from_user.id):
        return await cb.answer("⛔ Siz bu guruhda admin emassiz.", show_alert=True)
    if a["status"] != "wait":
        return await cb.answer("Bu e'tiroz allaqachon ko'rib chiqilgan.", show_alert=True)
    done = await appeal_apply(a, yes, cb.from_user.id)
    await cb.answer("✅ Jazo bekor qilindi" if yes else "❌ Rad etildi")
    try:
        await cb.message.edit_text(cb.message.html_text + f"\n\n{'✅ Jazo bekor qilindi' if yes else '❌ Rad etildi'} — "
                                   f"{html.escape(uname(cb.from_user))}" + ("" if done else " (⚠️ Telegram'da bajarib bo'lmadi)"))
    except Exception:
        pass


async def name_changed(chat, u, old_name, old_un):
    """✏️ A'zo ismini yoki username'ini o'zgartirdi — tarixga yoziladi va guruhga (yoki adminlarga) xabar beriladi."""
    new_name, new_un = uname(u), u.username
    ex("INSERT INTO namehist VALUES(?,?,?,?,?,?,?)", chat.id, u.id, time.time(), old_name, new_name, old_un, new_un)
    nw = cfg(chat.id).get("namew") or {"on": True, "show": "group"}
    if not nw.get("on", True):
        return
    e = html.escape
    who = "Admin" if await is_admin(chat.id, u.id) else "A'zo"
    parts = [f"✏️ <b>{who} o'z ma'lumotlarini o'zgartirdi!</b>"]
    if old_name != new_name:                                  # 💬 ism va username — iqtibos ichida
        parts.append(f"<blockquote>👤 Avvalgi ism: {e(old_name)}\n"
                     f"👤 Yangi ism: <a href=\"tg://user?id={u.id}\">{e(new_name)}</a></blockquote>")
    if (old_un or "") != (new_un or ""):
        parts.append(f"<blockquote>🔹 Avvalgi username: {'@' + e(old_un) if old_un else 'yo‘q'}\n"
                     f"🔹 Yangi username: {'@' + e(new_un) if new_un else 'yo‘q'}</blockquote>")
    parts.append("🛡 Barcha o'zgarishlar bot tomonidan kuzatib boriladi.")
    txt = "\n\n".join(parts)
    log_add(chat.id, "rename", u, note=f"{old_name} → {new_name}")
    if nw.get("show") == "admins":
        await notify(chat.id, "rename", txt)
        return
    try:
        m = await bot.send_message(chat.id, txt, disable_web_page_preview=True)
        bg(later_delete(chat.id, m.message_id, 1800))          # 🕒 30 daqiqadan keyin o'zi o'chadi
    except Exception:
        pass


def group_stats_info(cid):
    """👥 Guruh rasmi uchun ma'lumot: so'nggi ~1 oy (bot bazasidan).
    Xabarlar haftalab saqlanadi, shuning uchun davr 4 hafta oldingi dushanbadan bugungacha — hamma raqam shu davr uchun."""
    g = get_group(cid)
    g = dict(g) if g else {}
    now_ = datetime.now(TZ)
    d_from = (now_ - timedelta(weeks=4, days=now_.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    t30 = d_from.timestamp()
    ndays = (now_.date() - d_from.date()).days + 1
    wks = [week_key(i) for i in range(7, -1, -1)]
    act = {r["week"]: r["n"] for r in q(f"SELECT week, SUM(cnt) n FROM activity WHERE chat_id=? AND week IN ({','.join('?' * 8)}) "
                                        "GROUP BY week", cid, *wks)}
    weeks = []
    for i, w in zip(range(7, -1, -1), wks):
        d0 = datetime.now(TZ) - timedelta(weeks=i)
        weeks.append(((d0 - timedelta(days=d0.weekday())).strftime("%d.%m"), act.get(w, 0)))
    w4 = wks[-5:]
    top = q(f"SELECT a.user_id, SUM(a.cnt) c, m.name FROM activity a LEFT JOIN members m ON m.chat_id=a.chat_id AND m.user_id=a.user_id "
            f"WHERE a.chat_id=? AND a.week IN ({','.join('?' * 5)}) AND a.user_id NOT IN (777000, 1087968824, 136817688) "
            "GROUP BY a.user_id ORDER BY c DESC LIMIT 5", cid, *w4)
    joins = q1("SELECT COUNT(*) n FROM logs WHERE chat_id=? AND kind='join' AND ts>=?", cid, t30)["n"]
    leaves = q1("SELECT COUNT(*) n FROM logs WHERE chat_id=? AND kind='leave' AND ts>=?", cid, t30)["n"]
    since = g.get("added") or time.time()
    return {"title": g.get("title") or "", "username": g.get("username"), "members": g.get("mem") or 0,
            "delta": joins - leaves, "msgs": sum(act.get(w, 0) for w in w4),
            "active": q1("SELECT COUNT(*) n FROM members WHERE chat_id=? AND seen>=? AND msgs>0", cid, t30)["n"],
            "joins": joins, "leaves": leaves, "spam": sum(series(cid, "spam", ndays)),
            "weeks": weeks, "top": [(r["name"] or "?", r["c"]) for r in top],
            "since": datetime.fromtimestamp(since, TZ).strftime("%d.%m.%Y"),
            "from": d_from.strftime("%d.%m.%Y"), "to": now_.strftime("%d.%m.%Y"), "days": ndays}


_gst_last = {}


@dp.message(GROUPS, Command("stats", prefix=CMD_PREFIX))
async def cmd_gstats(msg: Message):
    """📊 Guruh statistikasi rasm ko'rinishida + «📤 Ulashish» (har kim yubora oladi, guruhga 2 daqiqada 1 marta)."""
    cid = msg.chat.id
    if not get_group(cid):
        register_group(msg.chat)
    last = _gst_last.get(cid)
    if last and time.time() - last[0] < 120:
        return await reply_tmp(msg, "⏳ Statistika hozirgina yuborildi — yuqoriroqda 👆", 15)
    _gst_last[cid] = (time.time(), 0)
    try:
        await bot.send_chat_action(cid, "upload_photo")
    except Exception:
        pass
    await member_count(cid)
    info = group_stats_info(cid)
    png = await asyncio.to_thread(chstats.render_group, info, BOT_USERNAME, await chat_photo(cid, True))
    e = html.escape
    lv = chstats.GLV[chstats.group_level(info)]
    dl = info["delta"]
    cap = (f"📊 <b>{e(info['title'])}</b> — {info['from']} — {info['to']} ({info['days']} kun)\n\n"
           f"<blockquote>👥 A'zolar: <b>{N_(info['members'])}</b>" + (f" ({'+' if dl >= 0 else ''}{N_(dl)})" if dl else "")
           + f"\n🏅 Daraja: <b>{lv}</b>\n💬 Xabarlar: <b>{N_(info['msgs'])}</b>\n🔥 Faol a'zolar: <b>{N_(info['active'])}</b>"
           + (f"\n🏆 Eng faol: {e(info['top'][0][0])} — {N_(info['top'][0][1])} ta xabar" if info["top"] else "")
           + f"</blockquote>\n\n🛡 @{BOT_USERNAME} — guruh va kanallaringiz uchun bot")
    try:
        await share_send(cid, png, "guruh_statistikasi.png", cap, cid, [], reply_to=msg.message_id, kind="g")
    except Exception as ex_:
        log.warning("gstats %s: %r", cid, ex_)
        _gst_last.pop(cid, None)


@dp.message(GROUPS, Command("about", "guruh", prefix=CMD_PREFIX))
async def cmd_about(msg: Message):
    """ℹ️ Guruh haqida: a'zolar, adminlar, bot kuzatgan davr, xabarlar, kirgan-chiqqanlar, spam."""
    cid, e = msg.chat.id, html.escape
    g = get_group(cid)
    if not g:
        return
    mem = await member_count(cid)
    adm = len([a for a in await admin_list(cid) if not a.is_bot])
    since = g["added"] or time.time()
    msgs = q1("SELECT COALESCE(SUM(msgs),0) n FROM members WHERE chat_id=?", cid)["n"]
    jn = q1("SELECT COUNT(*) n FROM logs WHERE chat_id=? AND kind='join'", cid)["n"]
    lv = q1("SELECT COUNT(*) n FROM logs WHERE chat_id=? AND kind='leave'", cid)["n"]
    sp = q1("SELECT COALESCE(SUM(spam),0) n FROM stats WHERE chat_id=?", cid)["n"]
    lines = [f"👥 A'zolar: <b>{N_(mem)}</b>", f"👮 Adminlar: {adm}",
             f"📅 Bot kuzatmoqda: {datetime.fromtimestamp(since, TZ):%d.%m.%Y} dan ({int((time.time() - since) // 86400)} kun)",
             f"💬 Yozilgan xabarlar: {N_(msgs)}", f"⤵️ Kirganlar: {N_(jn)} · ⤴️ Chiqqanlar: {N_(lv)}",
             f"🧹 O'chirilgan spam: {N_(sp)}"]
    kb = InlineKeyboardMarkup(inline_keyboard=[[btn("🤖 Botga o'tish", "primary", url=f"https://t.me/{BOT_USERNAME}")]])
    await msg.reply(f"ℹ️ <b>{e(g['title'])}</b>\n\n<blockquote>" + "\n".join(lines) + "</blockquote>", reply_markup=kb)


@dp.message(GROUPS, Command("info", "kim", prefix=CMD_PREFIX))
async def cmd_info(msg: Message):
    """🪪 A'zo kartochkasi (adminlar uchun): xabarga javob qilib /info — hammasi bir joyda, guruhning o'zida."""
    r = msg.reply_to_message
    if not await is_admin(msg.chat.id, msg.from_user.id):
        return await reply_tmp(msg, "⛔ A'zo kartochkasini faqat adminlar ko'ra oladi.", 15)
    if not r or not r.from_user or r.from_user.is_bot:
        return await reply_tmp(msg, "ℹ️ Kimning xabariga javob qilib /info yozing.", 15)
    u, cid, e = r.from_user, msg.chat.id, html.escape
    m = q1("SELECT * FROM members WHERE chat_id=? AND user_id=?", cid, u.id)
    try:
        st = (await bot.get_chat_member(cid, u.id)).status
    except Exception:
        st = None
    role = {ChatMemberStatus.CREATOR: "👑 Guruh egasi", ChatMemberStatus.ADMINISTRATOR: "🛡 Admin",
            ChatMemberStatus.RESTRICTED: "🔇 Cheklangan", ChatMemberStatus.KICKED: "⛔ Chiqarilgan",
            ChatMemberStatus.LEFT: "🚪 Chiqib ketgan"}.get(st, "🙋 A'zo")
    w, wm = (get_warns(cid, u.id) if m else 0), wmax(cid)
    joined = datetime.fromtimestamp(m["joined"], TZ).strftime("%d.%m.%Y") if m and m["joined"] else "noma'lum"
    lines = [f"🆔 ID: <code>{u.id}</code>",
             f"👱 Ism: <a href=\"tg://user?id={u.id}\">{e(uname(u))}</a>",
             f"🌐 Foydalanuvchi nomi: {'@' + e(u.username) if u.username else 'yo‘q'}",
             f"👀 Holat: {role}",
             f"⚠️ Ogohlantirishlar: {w}/{wm}",
             f"⤵️ Qo'shilish: {joined}"]
    kb = InlineKeyboardMarkup(inline_keyboard=[[btn("🤖 Botga o'tish", "primary", url=f"https://t.me/{BOT_USERNAME}")]])
    await msg.reply("<blockquote>" + "\n".join(lines) + "</blockquote>", reply_markup=kb, disable_web_page_preview=True)


HIST_LABEL = {"ban": ("⛔", "Ban"), "unban": ("✅", "Unban"), "kick": ("👢", "Chiqarildi"), "mute": ("🔇", "Mute"),
              "unmute": ("🔊", "Unmute"), "warn": ("⚠️", "Ogohlantirish"), "unwarn": ("➖", "Ogohlantirish olindi"),
              "mod": ("🛡", "Moderator qilindi"), "unmod": ("➖", "Moderatorlikdan olindi")}


@dp.message(GROUPS, Command("history", prefix=CMD_PREFIX))
async def cmd_history(msg: Message):
    """📜 A'zo tarixi (adminlar): jazolar va ism/username o'zgarishlari — hammasi bitta joyda."""
    cid = msg.chat.id
    if not msg.from_user or not await is_admin(cid, msg.from_user.id):
        return await reply_tmp(msg, "⛔ A'zo tarixini faqat adminlar ko'ra oladi.")
    t, _, missing = await resolve_target(msg)
    if missing:
        return await reply_tmp(msg, f"🔍 <b>{html.escape(missing)}</b> topilmadi — ID bilan yozib ko'ring: <code>/history 123456789</code>")
    if not t or not hasattr(t, "first_name"):
        return await reply_tmp(msg, TARGET_HELP.format(c="/history"))
    e = html.escape
    fmt_ = lambda ts: datetime.fromtimestamp(ts, TZ).strftime("%d.%m.%Y %H:%M")
    m = q1("SELECT joined, msgs FROM members WHERE chat_id=? AND user_id=?", cid, t.id)
    pun = q("SELECT * FROM logs WHERE chat_id=? AND user_id=? AND kind IN "
            "('ban','unban','kick','mute','unmute','warn','unwarn','mod','unmod') ORDER BY ts DESC LIMIT 10", cid, t.id)
    names = q("SELECT * FROM namehist WHERE chat_id=? AND user_id=? ORDER BY ts DESC LIMIT 8", cid, t.id)
    head = [f"🆔 <code>{t.id}</code>"]
    if m and m["joined"]:
        head.append(f"⤵️ Kuzatilmoqda: {datetime.fromtimestamp(m['joined'], TZ).strftime('%d.%m.%Y')} dan")
    head.append(f"⚠️ Hozirgi ogohlantirish: {get_warns(cid, t.id)}/{wmax(cid)}")
    if is_mod(cid, t.id):
        head.append("🛡 Moderator")
    out = [f"📜 <b>{tlink(t.id, uname(t))} — tarix</b>", "<blockquote>" + "\n".join(head) + "</blockquote>"]
    if pun:
        out.append(f"⚖️ <b>Jazolar · {len(pun)}</b>")
        for x in pun:
            ic, lb = HIST_LABEL.get(x["kind"], ("📋", x["kind"]))
            q_ = [f"🕒 {fmt_(x['ts'])}", f"{ic} {lb}"]
            note = (x["note"] or "").removeprefix("admin: ")
            if note and not note.startswith("qo'shdi"):
                q_.append(f"📝 {e(note[:120])}")
            adm = x["adm"] if "adm" in x.keys() else None
            if adm:
                r_ = (q1("SELECT name FROM members WHERE chat_id=? AND user_id=?", cid, adm)
                      or q1("SELECT name FROM users WHERE user_id=?", adm))
                q_.append(f"👮 {e(r_['name']) if r_ and r_['name'] else adm}")
            out.append("<blockquote>" + "\n".join(q_) + "</blockquote>")
    else:
        out.append("⚖️ <b>Jazolar:</b> yo'q — toza 👍")
    if names:
        out.append(f"✏️ <b>Ism o'zgarishlari · {len(names)}</b>")
        for x in names:
            q_ = [f"🕒 {fmt_(x['ts'])}"]
            if x["old_name"] != x["new_name"]:
                q_.append(f"👤 {e(x['old_name'] or '?')} → {e(x['new_name'] or '?')}")
            if (x["old_un"] or "") != (x["new_un"] or ""):
                q_.append(f"🔹 {'@' + e(x['old_un']) if x['old_un'] else 'yo‘q'} → {'@' + e(x['new_un']) if x['new_un'] else 'yo‘q'}")
            out.append("<blockquote>" + "\n".join(q_) + "</blockquote>")
    else:
        out.append("✏️ <b>Ism o'zgarishlari:</b> yo'q")
    await msg.reply("\n\n".join(out)[:4000])


@dp.message(GROUPS, Command("report", prefix=CMD_PREFIX))
async def cmd_report(msg: Message):
    r = msg.reply_to_message
    if not r:
        return await reply_tmp(msg, "↩️ Shikoyat qilmoqchi bo'lgan xabarga <b>javob</b> qilib /report yozing.")
    link = (f"https://t.me/{msg.chat.username}/{r.message_id}" if msg.chat.username
            else f"https://t.me/c/{str(msg.chat.id).replace('-100', '')}/{r.message_id}")
    who_ = uname(r.from_user) if r.from_user else "?"
    bg(notify(msg.chat.id, "report", f"🚩 {html.escape(uname(msg.from_user))} shikoyat qildi: "
                                     f"{html.escape(who_)} xabari — <a href=\"{link}\">ko'rish</a>"))
    try:
        await bot.send_message(msg.chat.id, "✅ Shikoyatingiz adminlarga yuborildi.")
    except Exception:
        pass


async def need_admin(msg: Message, need_reply=True, right=None, mod_ok=False):
    if not await check_right(msg, right, mod_ok):
        return False
    if need_reply and not msg.reply_to_message:
        await reply_tmp(msg, "↩️ Buyruqni kerakli xabarga <b>javob</b> qilib yozing.", 15)
        return False
    return True


@dp.message(GROUPS, Command("del", prefix=CMD_PREFIX))
async def cmd_del(msg: Message):
    if not await need_admin(msg, right="can_delete_messages"):
        return
    try:
        await msg.reply_to_message.delete()
    except Exception:
        return await reply_tmp(msg, "❗ O'chirib bo'lmadi — botda xabarlarni o'chirish huquqi yo'q.")
    r_ = msg.reply_to_message
    log_add(msg.chat.id, "del", r_.from_user if r_.from_user else None, note="xabar o'chirildi")
    del_later(msg.chat.id, msg.message_id, MSG_TTL)


@dp.message(GROUPS, Command("pin", prefix=CMD_PREFIX))
async def cmd_pin(msg: Message):
    if not await need_admin(msg, right="can_pin_messages"):
        return
    mid = msg.reply_to_message.message_id
    del_later(msg.chat.id, msg.message_id, MSG_TTL)
    try:
        q_ = await msg.reply_to_message.reply(
            "📌 <b>Bu xabarni mahkamlaymi?</b>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                btn("✅ Ha", "success", callback_data=f"pin:y:{mid}:{msg.from_user.id}"),
                btn("❌ Yo'q", "danger", callback_data=f"pin:n:{mid}:{msg.from_user.id}")]]))
    except Exception:
        pass


@dp.callback_query(F.data.startswith("pin:"))
async def pin_answer(cb: CallbackQuery):
    _, yn, mid, aid = cb.data.split(":")
    chat_id = cb.message.chat.id
    if cb.from_user.id != int(aid) and not await has_right(chat_id, cb.from_user.id, "can_pin_messages"):
        return await cb.answer("⛔ Bu tugma faqat adminlar uchun.", show_alert=True)
    if yn == "y":
        try:
            await bot.pin_chat_message(chat_id, int(mid))
        except Exception:
            return await cb.answer("❗ Botda xabar mahkamlash huquqi yo'q.", show_alert=True)
        ADM.set(cb.from_user.id)
        log_add(chat_id, "pin", note="xabar mahkamlandi")
        await cb.answer("📌 Mahkamlandi")
    else:
        await cb.answer("Bekor qilindi")
    try:
        await cb.message.delete()
    except Exception:
        pass


@dp.message(GROUPS, Command("unpin", prefix=CMD_PREFIX))
async def cmd_unpin(msg: Message):
    if not await need_admin(msg, need_reply=False, right="can_pin_messages"):
        return
    try:
        if msg.reply_to_message:
            await bot.unpin_chat_message(msg.chat.id, message_id=msg.reply_to_message.message_id)
        else:
            await bot.unpin_chat_message(msg.chat.id)
        del_later(msg.chat.id, msg.message_id, MSG_TTL)
        m = await bot.send_message(msg.chat.id, "📌 Mahkamdan yechildi.")
        del_later(msg.chat.id, m.message_id, MSG_TTL)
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
            m = await bot.send_message(chat_id, "🔓 <b>Guruh ochildi</b>\nHamma yoza oladi.")
            del_later(chat_id, m.message_id, PUN_TTL)
        return True
    except Exception as e:
        log.warning("unlock %s: %s", chat_id, e)
        return False


@dp.message(GROUPS, Command("lock", prefix=CMD_PREFIX))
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
    log_add(msg.chat.id, "lock", msg.from_user, note=f"guruh yopildi{' · ' + dur_txt(dur) if dur else ''}")
    await mod_send(msg, t_lock(dur, who(msg.from_user)), mod_kb("↩️ Bekor qilish", "md:unlock:0"))


@dp.message(GROUPS, Command("unlock", prefix=CMD_PREFIX))
async def cmd_unlock(msg: Message):
    if not await need_admin(msg, need_reply=False, right="can_change_info"):
        return
    if await unlock_chat(msg.chat.id):
        await mod_send(msg, t_unlock(who(msg.from_user)))
    else:
        await reply_tmp(msg, "❗ Ochib bo'lmadi — botda a'zolarni cheklash huquqi yo'q.")


CAT_REFRESH = 3 * 86400                     # katalog: a'zolar soni va tartib — 3 kunda bir yangilanadi


async def catalog_loop():
    await asyncio.sleep(120)
    while True:
        try:
            due = q("SELECT chat_id FROM catalog WHERE upd IS NULL OR upd < ? LIMIT 50", time.time() - CAT_REFRESH)
            for r in due:
                try:
                    n_ = await bot.get_chat_member_count(r["chat_id"])
                    ex("UPDATE groups SET mem=? WHERE chat_id=?", n_, r["chat_id"])
                except Exception as e:
                    log.info("katalog yangilash %s: %s", r["chat_id"], e)
                ex("UPDATE catalog SET upd=? WHERE chat_id=?", time.time(), r["chat_id"])
                await asyncio.sleep(1)
        except Exception as e:
            log.warning("catalog_loop: %r", e)
        await asyncio.sleep(6 * 3600)


async def adds_loop():
    """1 soat guruhda qolgan qo'shilganlarni qo'shgan odamga hisoblaydi (soxta/darhol chiqqanlar sanalmaydi)."""
    while True:
        try:
            for r in q("SELECT * FROM adds_wait WHERE ts < ? LIMIT 500", time.time() - 3600):
                ex("INSERT INTO members(chat_id, user_id, name, joined, adds, seen) VALUES(?,?,?,?,1,?) "
                   "ON CONFLICT(chat_id, user_id) DO UPDATE SET adds=adds+1, name=excluded.name",
                   r["chat_id"], r["adder"], r["adder_name"], r["ts"], time.time())
                ex("DELETE FROM adds_wait WHERE chat_id=? AND user_id=?", r["chat_id"], r["user_id"])
        except Exception as e:
            log.warning("adds_loop: %r", e)
        await asyncio.sleep(300)


def in_night(h, a, b):
    return a <= h < b if a < b else (h >= a or h < b)


async def night_loop():
    """🌙 Tun rejimi: belgilangan soatda guruh yopiladi, ertalab ochiladi. Adminlar har doim yoza oladi."""
    await asyncio.sleep(30)
    while True:
        try:
            h = datetime.now(TZ).hour
            for g in q("SELECT chat_id FROM groups WHERE active=1 AND type!='channel'"):
                cid = g["chat_id"]
                n = cfg(cid).get("night") or {}
                c = cnt(cid)
                want = bool(n.get("on")) and in_night(h, n.get("from", 23), n.get("to", 7))
                if want and not c.get("night"):
                    if "lock_perm" not in c:
                        try:
                            perms = (await bot.get_chat(cid)).permissions
                            c["lock_perm"] = perms.model_dump(exclude_none=True) if perms else None
                        except Exception:
                            c["lock_perm"] = None
                    try:
                        await bot.set_chat_permissions(cid, LOCKED, use_independent_chat_permissions=True)
                    except Exception as e:
                        log.info("tun rejimi %s: %s", cid, e)
                        continue
                    c["night"] = True
                    ex("UPDATE groups SET cnt=? WHERE chat_id=?", json.dumps(c), cid)
                    try:
                        m = await bot.send_message(cid, f"🌙 <b>Guruh tun rejimida</b>\n☀️ Ochilish vaqti: {n.get('to', 7):02d}:00\nXayrli tun!")
                        del_later(cid, m.message_id, 12 * 3600)
                    except Exception:
                        pass
                elif c.get("night") and not want:
                    c.pop("night", None)
                    ex("UPDATE groups SET cnt=? WHERE chat_id=?", json.dumps(c), cid)
                    if await unlock_chat(cid):
                        try:
                            m = await bot.send_message(cid, "☀️ <b>Xayrli tong!</b>\nGuruh ochildi — hamma yoza oladi.")
                            del_later(cid, m.message_id, 3 * 3600)
                        except Exception:
                            pass
                await asyncio.sleep(0.05)
        except Exception as e:
            log.warning("night_loop: %r", e)
        await asyncio.sleep(60)


async def lock_loop():
    """Har 30 soniyada: vaqti kelgan guruhlarni ochadi va vaqti kelgan xabarlarni o'chiradi."""
    while True:
        try:
            for g in q("SELECT chat_id, cnt FROM groups WHERE active=1 AND cnt LIKE '%lock_until%'"):
                u = json.loads(g["cnt"] or "{}").get("lock_until")
                if u and u <= time.time():
                    await unlock_chat(g["chat_id"], by_timer=True)
            for d in q("SELECT chat_id, msg_id FROM deletes WHERE at<=? LIMIT 200", time.time()):
                try:
                    await bot.delete_message(d["chat_id"], d["msg_id"])
                except Exception:
                    pass
                ex("DELETE FROM deletes WHERE chat_id=? AND msg_id=?", d["chat_id"], d["msg_id"])
        except Exception as e:
            log.warning("lock_loop: %s", e)
        await asyncio.sleep(30)


HELP_TXT = ("📖 <b>{bot} buyruqlari</b>\n\n"
            "👤 <b>Hamma uchun:</b>\n"
            "├ /me — men haqimda (xabarlar, warnlar)\n"
            "├ /top — haftaning eng faollari\n"
            "├ /id — profil va ID (reply yoki /id @username)\n"
            "├ /rules — guruh qoidalari\n"
            "├ /about — guruh haqida\n"
            "├ /stats — guruh statistikasi (rasm)\n"
            "└ /report — adminlarga shikoyat (xabarga reply qilib)\n\n"
            "👮 <b>Adminlar uchun:</b> <i>(xabarga javob qilib yoki @username / ID bilan)</i>\n"
            "├ /settings — guruh sozlamalari\n"
            "├ /warn · /unwarn — ogohlantirish\n"
            "├ /mute 1h · /unmute — yozishni cheklash\n"
            "├ /ban · /unban — guruhdan chiqarish\n"
            "├ /del — xabarni o'chirish\n"
            "├ /pin · /unpin — mahkamlash\n"
            "├ /lock 1h · /unlock — guruhni yopish\n"
            "├ /info — a'zo kartochkasi (xabarga reply qilib)\n"
            "├ /kick — chiqarish (qaytib kira oladi)\n"
            "├ /history — a'zo tarixi: jazolar va ism o'zgarishlari\n"
            "├ /mod · /unmod — moderator tayinlash (guruh egasi)\n"
            "├ /mods — moderatorlar ro'yxati\n"
            "└ /stat — guruh statistikasi")


@dp.message(GROUPS, Command("help", "yordam", prefix=CMD_PREFIX))
async def help_cmd(msg: Message):
    del_later(msg.chat.id, msg.message_id, INFO_TTL)
    if not once(("help", msg.chat.id), 60):          # guruhda daqiqasiga bir marta
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[[btn("⚙️ Sozlash", "primary", url=settings_url(msg.chat.id))]])
    try:
        m = await msg.reply(HELP_TXT.format(bot=html.escape(sget("bot_name"))), reply_markup=kb)
        del_later(msg.chat.id, m.message_id, INFO_TTL)
    except Exception as e:
        log.warning("/help: %s", e)


def rules_count(text):
    """Qoidalar soni: raqam yoki belgi bilan boshlangan qatorlar, bo'lmasa bo'sh bo'lmagan qatorlar."""
    lines = [x.strip() for x in (text or "").splitlines() if x.strip()]
    num = [x for x in lines if re.match(r"^(\d{1,2}[.)\-:]|[-•▪️▫️◾️◽️●○✅☑️✔️➤➡️►▶️»*])\s*", x)]
    return len(num) or len(lines)


def rules_url(chat_id):
    """Qoidalarni Web App'da ochadigan havola (guruhda web_app tugma ishlamaydi — shuning uchun t.me havola)."""
    return (f"https://t.me/{BOT_USERNAME}?startapp=rules_{chat_id}" if HAS_APP
            else f"https://t.me/{BOT_USERNAME}?start=rules_{chat_id}")


def settings_url(chat_id):
    """Guruh sozlamalarini Mini App'da shu guruh tanlangan holda ochadi."""
    return (f"https://t.me/{BOT_USERNAME}?startapp=g_{chat_id}" if HAS_APP
            else f"https://t.me/{BOT_USERNAME}?start=g_{chat_id}")


@dp.message(GROUPS, Command("settings", "sozlamalar", "sozla", prefix=CMD_PREFIX))
async def cmd_settings(msg: Message):
    """⚙️ Guruh sozlamalari — faqat adminlar; tugma Mini App'ni shu guruh bilan ochadi."""
    cid = msg.chat.id
    if not get_group(cid):
        register_group(msg.chat)
    if msg.sender_chat and msg.sender_chat.id == cid:
        pass                                             # anonim admin
    elif not msg.from_user or not await is_admin(cid, msg.from_user.id):
        return await reply_tmp(msg, "⛔ Guruh sozlamalarini faqat adminlar o'zgartira oladi.")
    kb = InlineKeyboardMarkup(inline_keyboard=[[btn("⚙️ Sozlamalarni ochish", "primary", url=settings_url(cid))]])
    await msg.reply(f"⚙️ <b>{html.escape(msg.chat.title or '')}</b> — sozlamalar\n\n"
                    "<blockquote>🛡 Himoya va spam\n📢 Majburiy obuna\n📥 Zayavkalar\n👋 Salomlashuv\n📊 Statistika</blockquote>\n\n"
                    "Hammasi bitta joyda — pastdagi tugmani bosing 👇", reply_markup=kb)


def rules_kb(chat_id, label="📖 Qoidalarni o'qish"):
    return InlineKeyboardMarkup(inline_keyboard=[[btn(label, "primary", url=rules_url(chat_id))]])


@dp.message(GROUPS, Command("rules", "qoidalar", prefix=CMD_PREFIX))
async def rules_cmd(msg: Message):
    c = cfg(msg.chat.id)
    r = c["rules"].strip()
    kb = None
    if r:
        n = rules_count(r)
        upd = f" · 🕒 {datetime.fromtimestamp(c['rules_ts'], TZ).strftime('%d.%m.%Y')}" if c.get("rules_ts") else ""
        txt = (f"📜 <b>{html.escape(msg.chat.title or '')}</b>\n"
               f"Guruh qoidalari — {n} ta qoida{upd}\n\n"
               f"👇 To'liq o'qish uchun tugmani bosing")
        kb = rules_kb(msg.chat.id)
    else:
        txt = "📜 Bu guruhda hali qoidalar yozilmagan."
        if msg.from_user and await has_right(msg.chat.id, msg.from_user.id, "can_change_info"):
            txt += "\n\n⚙️ Qoidalarni Web App'da yozing: guruh → 📜 Qoidalar."
    try:
        m = await msg.reply(txt, reply_markup=kb)
        del_later(msg.chat.id, m.message_id, INFO_TTL)
    except Exception:
        pass


# ── 👤 /me — foydalanuvchi haqida ma'lumot (shaxsiy xabarga)
async def me_card(chat_id, u, for_admin=False):
    g = get_group(chat_id)
    m = q1("SELECT * FROM members WHERE chat_id=? AND user_id=?", chat_id, u.id)
    wk = q1("SELECT cnt FROM activity WHERE chat_id=? AND user_id=? AND week=?", chat_id, u.id, week_key())
    wcnt = wk["cnt"] if wk else 0
    rank = q1("SELECT COUNT(*)+1 n FROM activity WHERE chat_id=? AND week=? AND cnt>?", chat_id, week_key(), wcnt)["n"] if wcnt else None
    j = q1("SELECT note FROM logs WHERE chat_id=? AND user_id=? AND kind='join' ORDER BY ts DESC LIMIT 1", chat_id, u.id)
    adder = j["note"].replace("qo'shdi: ", "") if j and (j["note"] or "").startswith("qo'shdi: ") else None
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
    w = get_warns(chat_id, u.id) if m else 0
    wm = wmax(chat_id)
    t.append(f"⚠️ Ogohlantirishlar: {warn_bar(w, wm)} <b>{w}/{wm}</b>")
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
        del_later(msg.chat.id, m.message_id, INFO_TTL)
    except Exception:
        pass


@dp.message(GROUPS, Command("me", "men", prefix=CMD_PREFIX))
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


@dp.message(GROUPS, Command("top", prefix=CMD_PREFIX))
async def cmd_top(msg: Message):
    rows = top_rows(msg.chat.id, 5)
    body = "\n".join(f"{MEDAL[i] if i < 3 else f'{i + 1}.'} {html.escape(r['name'] or '?')} — <b>{r['cnt']}</b>"
                     for i, r in enumerate(rows)) or "Bu hafta hali hech kim yozmagan."
    kb = InlineKeyboardMarkup(inline_keyboard=[[btn("📊 To'liq ro'yxat botda", "primary",
                                                    url=f"https://t.me/{BOT_USERNAME}?start=top{msg.chat.id}")]])
    try:
        m = await msg.reply(f"🏆 <b>Haftaning eng faollari</b>\n\n{body}", reply_markup=kb)
        del_later(msg.chat.id, m.message_id, INFO_TTL)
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


@dp.message(GROUPS, Command("stat", prefix=CMD_PREFIX))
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


def chat_id_text(c, label="📢 Kanal"):
    return (f"{label}: <b>{html.escape(c.title or '—')}</b>\n"
            f"🔗 Username: {'@' + html.escape(c.username) if getattr(c, 'username', None) else 'yo‘q'}\n"
            f"🆔 ID: <code>{c.id}</code>")


def reply_id_text(msg: Message):
    """/id — reply qilingan xabar egasi (odam, kanal, anonim admin yoki forward muallifi)."""
    r = msg.reply_to_message
    # forum mavzusidagi «mavzu boshi» haqiqiy reply emas
    if r and msg.is_topic_message and r.forum_topic_created:
        r = None
    if not r:
        for e in msg.entities or []:              # /id @username yoki ismga bosiladigan belgi (text_mention)
            if e.type == "text_mention" and e.user:
                return id_text(e.user)
        arg = (msg.text or "").split(maxsplit=1)[1].strip() if len((msg.text or "").split()) > 1 else ""
        if arg.startswith("@") and len(arg) > 2:
            un = arg[1:].lower()
            row = (q1("SELECT user_id, name, username FROM members WHERE chat_id=? AND lower(username)=?", msg.chat.id, un)
                   or q1("SELECT user_id, name, username FROM users WHERE lower(username)=?", un))
            if not row:
                return (f"🔎 {html.escape(arg)} topilmadi.\nBot faqat guruhda yozgan yoki botga kirgan odamlarni biladi. "
                        "Uning xabariga reply qilib /id yozing.")
            return (f"👤 Profil: <b>{html.escape(row['name'] or arg)}</b>\n🔗 Username: @{html.escape(row['username'])}\n"
                    f"🆔 ID: <code>{row['user_id']}</code>")
        if msg.sender_chat:                       # anonim admin yoki kanal nomidan yozilgan
            return chat_id_text(msg.sender_chat, "👥 Guruh" if msg.sender_chat.id == msg.chat.id else "📢 Kanal")
        return id_text(msg.from_user)
    parts = []
    if r.sender_chat:                             # kanal posti yoki anonim admin xabari
        parts.append(chat_id_text(r.sender_chat, "👥 Guruh (anonim admin)" if r.sender_chat.id == msg.chat.id else "📢 Kanal"))
    elif r.from_user:
        parts.append(id_text(r.from_user))
    o = r.forward_origin
    if o is not None:                             # forward qilingan xabar — asl muallif
        if getattr(o, "sender_user", None):
            parts.append("↪️ <b>Asl muallif</b>\n" + id_text(o.sender_user))
        elif getattr(o, "chat", None) or getattr(o, "sender_chat", None):
            parts.append("↪️ <b>Asl manba</b>\n" + chat_id_text(getattr(o, "chat", None) or o.sender_chat))
        elif getattr(o, "sender_user_name", None):
            parts.append(f"↪️ Asl muallif: <b>{html.escape(o.sender_user_name)}</b>\n🔒 ID yashirilgan (maxfiylik sozlamasi)")
    return "\n\n".join(parts) or id_text(msg.from_user)


@dp.message(GROUPS, Command("id", prefix=CMD_PREFIX))
async def cmd_id(msg: Message):
    txt = reply_id_text(msg)
    try:
        m = await msg.reply(txt)
    except Exception as e:
        log.warning("/id: %r", e)
        try:
            m = await bot.send_message(msg.chat.id, txt, message_thread_id=msg.message_thread_id)
        except Exception as e2:
            log.warning("/id (2): %r", e2)
            return
    del_later(msg.chat.id, m.message_id, INFO_TTL)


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
@dp.edited_message(GROUPS)
async def guard_edited(msg: Message):
    """✏️ Tahrirlangan xabar ham tekshiriladi: oddiy xabar keyin reklamaga aylantirilsa — o'chadi."""
    if not cfg(msg.chat.id)["spam"].get("edit", True):
        return
    await guard(msg, edited=True)


async def content_check(msg, c, s, u, edited=False):
    """Xabar mazmuni: havola, reklama, xavfli fayl, so'z, yashirin reklama. O'chirgan bo'lsa True."""
    chat = msg.chat
    text = msg.text or msg.caption or ""
    ents = (msg.entities or []) + (msg.caption_entities or [])
    reason = None
    if not edited and s.get("forward") and msg.forward_origin:
        reason = "uzatilgan xabarlar mumkin emas"
    own = await own_names(chat.id, c) if (s.get("links") or s.get("ads")) else set()
    bad_l = [h for h, pth, s2 in msg_links(text, ents) if not link_allowed(h, pth, own, s2, chat.id)] if s.get("links") else []
    if bad_l:
        reason = "havola yuborish mumkin emas"
    elif s.get("ads") and (ar := await ad_reason(msg, text, ents, own)):
        reason = f"reklama mumkin emas ({ar})"
    elif s.get("files", True) and (bf := bad_file(msg)):
        reason = f"xavfli fayl ({bf}) yuborish mumkin emas"
    elif c["words"] and bad_word(text, c["words"]):
        reason = "taqiqlangan so'z ishlatildi"
    elif s.get("hidden", True) and (hr := HD.check_text(text, ent_vis(text, ents))):
        reason = f"yashirin reklama mumkin emas ({hr})"
        cnt_add(chat.id, "hidden")
    if reason:
        await delete(msg)
        await warn(msg, f"🛡 {mention(u)}, {reason}" + (" — xabar tahrirlab o'zgartirilgan edi" if edited else "") + ".", sec=20)
        return True
    if not edited and s.get("hidden", True) and msg.photo and HD.cv2 is not None:     # 📷 rasm ichidagi QR-kod
        bg(qr_check(msg, u))
    return False


@dp.message(GROUPS)
async def guard(msg: Message, edited=False):
    chat = msg.chat
    u = msg.from_user
    if chat.id not in _cfg_cache:
        register_group(chat)
    c = cfg(chat.id)
    s = c["spam"]
    if edited:                                       # ✏️ tahrir: faqat mazmun tekshiriladi (hisob, flood, obuna — yo'q)
        if msg.sender_chat or not u or u.is_bot or await is_admin(chat.id, u.id):
            return
        await content_check(msg, c, s, u, edited=True)
        return
    # 📣 kanal nomidan yozish — kanal avtomatik bloklanadi (guruh egasining kanali bundan mustasno)
    sc = msg.sender_chat
    if sc and sc.id != chat.id:
        if msg.is_automatic_forward or not s.get("chan", True) or await owner_channel(chat.id, sc, c):
            return
        await delete(msg)
        try:
            await bot.ban_chat_sender_chat(chat.id, sc.id)
            banned = True
        except Exception:
            banned = False
        try:
            un_ = getattr(sc, "username", None)
            title = html.escape(getattr(sc, "title", None) or (("@" + un_) if un_ else "Kanal"))
            m = await bot.send_message(
                chat.id, (f"📢 <b>«{title}»</b> kanali nomidan yozish mumkin emas — kanal bloklandi.\n"
                          "O'z profilingizdan yozing." if banned else
                          f"📢 <b>«{title}»</b> kanali nomidan yozish mumkin emas — o'z profilingizdan yozing."),
                reply_markup=mod_kb("↩️ Blokdan chiqarish", f"md:unbanch:{sc.id}") if banned else None)
            bg(later_delete(chat.id, m.message_id, 300))
        except Exception:
            pass
        if banned:
            cnt_add(chat.id, "chanban")
        return
    if not u or sc or u.id == BOT_ID or u.is_bot and u.id == 136817688:
        return
    wk = week_key()
    ex("INSERT INTO activity(chat_id, user_id, week, cnt) VALUES(?,?,?,1) "
       "ON CONFLICT(chat_id, user_id, week) DO UPDATE SET cnt=cnt+1", chat.id, u.id, wk)
    old_m = q1("SELECT name, username FROM members WHERE chat_id=? AND user_id=?", chat.id, u.id)
    ex("INSERT INTO members(chat_id, user_id, name, joined, seen, username, premium, msgs) VALUES(?,?,?,?,?,?,?,1) "
       "ON CONFLICT(chat_id, user_id) DO UPDATE SET seen=excluded.seen, name=excluded.name, "
       "username=excluded.username, premium=excluded.premium, msgs=msgs+1",
       chat.id, u.id, uname(u), time.time(), time.time(), u.username, int(bool(u.is_premium)))
    if old_m and old_m["name"] and (old_m["name"] != uname(u) or (old_m["username"] or "") != (u.username or "")):
        bg(name_changed(chat, u, old_m["name"], old_m["username"]))
    admin = await is_admin(chat.id, u.id)
    if admin and not (c["force"].get("test") and c["force"]["on"]):
        return
    is_cmd = bool(msg.text and msg.text.startswith("/") and any(e.type == "bot_command" and e.offset == 0
                                                                for e in (msg.entities or [])))
    if is_cmd and not LINK_RE.search(msg.text) and not any(e.type in ("url", "text_link") for e in msg.entities or []):
        return                                       # ⌨️ buyruqlar hech qachon o'chirilmaydi (havolasiz bo'lsa)
    if not admin:
        bg(clone_check(chat, u))
        text = msg.text or msg.caption or ""
        ents = (msg.entities or []) + (msg.caption_entities or [])
        if s.get("flood"):
            fn, fm = c["flood"]["n"], c["flood"]["m"]
            dq = _flood[(chat.id, u.id)]
            now_ = time.time()
            dq.append(now_)
            while dq and now_ - dq[0] > 10:
                dq.popleft()
            if len(dq) >= fn:                   # 10 soniyada fn ta xabar
                dq.clear()
                await delete(msg)
                await mute(chat.id, u.id, fm * 60)
                log_add(chat.id, "mute", u, note=f"flood · {dur_txt(fm * 60)}")
                return await warn(msg, f"🌊 {mention(u)} juda tez yozyapti — {dur_txt(fm * 60)} jim turadi.")
        if await content_check(msg, c, s, u):
            return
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
            _fmiss[(chat.id, u.id)] = [x["id"] for x in miss]
            await delete(msg, spam=False)
            cnt_add(chat.id, "fdel")
            return await warn(msg, fill(sget("txt_force"), u), sub_kb(chat.id, u.id, miss), sec=60)


# ═══════════════════════ Zayavkalar ═══════════════════════
_KUN = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]
_OY = ["Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul", "Avgust", "Sentyabr", "Oktyabr", "Noyabr", "Dekabr"]
_PICK = [("🍎", "Olmani"), ("🍌", "Bananni"), ("🍇", "Uzumni"), ("🥕", "Sabzini"), ("🍉", "Tarvuzni"), ("🐱", "Mushukni"),
         ("🐶", "Itni"), ("🚗", "Mashinani"), ("⚽", "To'pni"), ("🌙", "Oyni"), ("☀️", "Quyoshni"), ("🏠", "Uyni"),
         ("✈️", "Samolyotni"), ("🐟", "Baliqni"), ("🌳", "Daraxtni"), ("📚", "Kitobni"), ("⏰", "Soatni"),
         ("🎁", "Sovg'ani"), ("🐄", "Sigirni"), ("🍞", "Nonni"), ("🚲", "Velosipedni"), ("🌸", "Gulni")]
_HEARTS = [("❤️", "Qizil"), ("💙", "Ko'k"), ("💚", "Yashil"), ("💛", "Sariq"), ("🧡", "To'q sariq"), ("💜", "Binafsha"),
           ("🖤", "Qora"), ("🤍", "Oq")]
_GROUPS = {
    "meva": (["🍎", "🍌", "🍇", "🍐", "🍊", "🍉", "🍓", "🍒"], "Qaysi biri meva?"),
    "hayvon": (["🐱", "🐶", "🐄", "🐴", "🐑", "🐔", "🐰", "🐻"], "Qaysi biri hayvon?"),
    "transport": (["🚗", "🚌", "🚲", "✈️", "🚂", "🚕", "🛵", "🚢"], "Qaysi biri transport?"),
    "sabzavot": (["🥕", "🥔", "🍅", "🥒", "🧅", "🌽", "🥬", "🫑"], "Qaysi biri sabzavot?"),
    "sport": (["⚽", "🏀", "🎾", "🏐", "🏈", "🏓", "🥊", "⛳"], "Qaysi biri sport buyumi?"),
}
_WORDS = {
    "hayvon": (["mushuk", "it", "ot", "sigir", "qo'y", "quyon", "tovuq", "echki"],
               ["stol", "non", "kitob", "deraza", "qalam", "eshik", "choynak", "telefon"]),
    "rang": (["qizil", "ko'k", "yashil", "sariq", "oq", "qora", "pushti", "kulrang"],
             ["olma", "uy", "daryo", "kitob", "mashina", "tosh", "sut", "qor"]),
    "meva": (["olma", "nok", "uzum", "anor", "o'rik", "shaftoli", "gilos", "behi"],
             ["sabzi", "kartoshka", "piyoz", "karam", "bodring", "pomidor", "lavlagi", "turp"]),
}
_last_quiz = {}       # uid -> oxirgi savol turi (ketma-ket takrorlanmasin)
QUIZ_KINDS = ["add", "sub", "max", "min", "next_day", "prev_day", "next_month", "prev_month", "pick", "heart",
              "group", "word", "count", "odd", "seq", "seq_back", "double", "even", "clock", "word_rang", "word_meva",
              "week_len", "compare"]


def _num_opts(ans, lo=0, spread=3):
    opts = {ans}
    while len(opts) < 4:
        x = ans + random.choice([d for d in range(-spread, spread + 1) if d])
        if x >= lo:
            opts.add(x)
    return [str(x) for x in opts], str(ans)


QZT = {   # qo'shimchali savollar har tilda alohida (lug'at bilan o'girib bo'lmaydi)
    "next_day": {"uz": "📅 {x}dan keyin qaysi kun?", "ru": "📅 Какой день после: {x}?", "en": "📅 Which day comes after {x}?"},
    "prev_day": {"uz": "📅 {x}dan oldin qaysi kun?", "ru": "📅 Какой день перед: {x}?", "en": "📅 Which day comes before {x}?"},
    "next_month": {"uz": "🗓 {x}dan keyin qaysi oy?", "ru": "🗓 Какой месяц после: {x}?", "en": "🗓 Which month comes after {x}?"},
    "prev_month": {"uz": "🗓 {x}dan oldin qaysi oy?", "ru": "🗓 Какой месяц перед: {x}?", "en": "🗓 Which month comes before {x}?"},
    "compare": {"uz": "⚖️ {a} va {b} — qaysi biri katta?", "ru": "⚖️ {a} или {b} — что больше?", "en": "⚖️ {a} or {b} — which is bigger?"},
    "clock": {"uz": "⏰ Soat {h}:00 dan {a} soat keyin soat necha bo'ladi?", "ru": "⏰ Сейчас {h}:00. Который час будет через {a} ч?",
              "en": "⏰ It's {h}:00. What time will it be in {a} h?"},
}


def qzt(kind, lang, **kw):
    t = QZT[kind].get(lang) or QZT[kind]["uz"]
    for k, v in kw.items():
        if lang != "uz" and isinstance(v, str):
            v = TR.tr(v, lang) if lang in ("ru", "en") else i18n.cyrl(v)
        t = t.replace("{" + k + "}", str(v))
    return i18n.cyrl(t) if lang == "cyr" else t


def make_quiz(uid=0, lang="uz"):
    """Oson, tasodifiy savol: (savol, variantlar, to'g'ri javob indeksi). Bitta odamga bir tur ketma-ket tushmaydi."""
    kind = random.choice([k for k in QUIZ_KINDS if k != _last_quiz.get(uid)])
    _last_quiz[uid] = kind
    if len(_last_quiz) > 5000:
        _last_quiz.clear()
    if kind == "add":
        a, b = random.randint(1, 9), random.randint(1, 9)
        q_, (opts, ans) = f"🧮 {a} + {b} = ?", _num_opts(a + b, 1)
    elif kind == "sub":
        a = random.randint(5, 15)
        b = random.randint(1, a - 1)
        q_, (opts, ans) = f"🧮 {a} − {b} = ?", _num_opts(a - b, 0)
    elif kind == "double":
        a = random.randint(2, 9)
        q_, (opts, ans) = f"✖️ {a} × 2 = ?", _num_opts(a * 2, 1)
    elif kind in ("max", "min"):
        nums = random.sample(range(1, 60), 4)
        q_ = "🔢 Qaysi son eng katta?" if kind == "max" else "🔢 Qaysi son eng kichik?"
        opts, ans = [str(x) for x in nums], str(max(nums) if kind == "max" else min(nums))
    elif kind == "compare":
        a, b = random.sample(range(1, 30), 2)
        q_, opts, ans = qzt("compare", lang, a=a, b=b), [str(a), str(b)], str(max(a, b))
    elif kind == "even":
        evens = random.sample(range(2, 40, 2), 1)
        odds = random.sample(range(1, 40, 2), 3)
        q_, opts, ans = "🔢 Qaysi son juft?", [str(x) for x in evens + odds], str(evens[0])
    elif kind in ("next_day", "prev_day"):
        i = random.randrange(7)
        ans = _KUN[(i + (1 if kind == "next_day" else -1)) % 7]
        others = random.sample([d for d in _KUN if d not in (ans, _KUN[i])], 3)
        q_ = qzt(kind, lang, x=_KUN[i])
        opts = [ans] + others
    elif kind in ("next_month", "prev_month"):
        i = random.randrange(12)
        ans = _OY[(i + (1 if kind == "next_month" else -1)) % 12]
        others = random.sample([m for m in _OY if m not in (ans, _OY[i])], 3)
        q_ = qzt(kind, lang, x=_OY[i])
        opts = [ans] + others
    elif kind == "week_len":
        q_, opts, ans = "📅 Bir haftada necha kun bor?", ["5", "6", "7", "8"], "7"
    elif kind == "pick":
        items = random.sample(_PICK, 4)
        e, name = random.choice(items)
        q_, opts, ans = f"👆 {name} tanlang", [x[0] for x in items], e
    elif kind == "heart":
        items = random.sample(_HEARTS, 4)
        e, name = random.choice(items)
        q_, opts, ans = f"🎨 {name} yurakni bosing", [x[0] for x in items], e
    elif kind == "group":
        g = random.choice(list(_GROUPS))
        right, title = _GROUPS[g]
        ans = random.choice(right)
        pool = [e for k, (v, _) in _GROUPS.items() if k != g for e in v]
        q_, opts = f"👆 {title}", [ans] + random.sample(pool, 3)
    elif kind in ("word", "word_rang", "word_meva"):
        key = {"word": "hayvon", "word_rang": "rang", "word_meva": "meva"}[kind]
        yes, no = _WORDS[key]
        ans = random.choice(yes)
        q_ = {"hayvon": "🔤 Qaysi biri hayvon?", "rang": "🔤 Qaysi biri rang?", "meva": "🔤 Qaysi biri meva?"}[key]
        opts = [ans] + random.sample(no, 3)
    elif kind == "count":
        e = random.choice(["🍎", "⭐", "🐟", "🌸", "⚽", "🍬"])
        n = random.randint(2, 7)
        q_, (opts, ans) = f"🔢 Nechta? {e * n}", _num_opts(n, 1, 2)
    elif kind == "odd":
        g = random.choice(list(_GROUPS))
        same = random.sample(_GROUPS[g][0], 3)
        ans = random.choice([e for k, (v, _) in _GROUPS.items() if k != g for e in v])
        q_, opts = "🧩 Qaysi biri boshqalarga o'xshamaydi?", same + [ans]
    elif kind in ("seq", "seq_back"):
        step = random.choice([1, 2, 5, 10])
        start = random.randint(1, 10) * (step if step >= 5 else 1)
        seq = [start + step * i for i in range(4)]
        if kind == "seq_back":
            seq = seq[::-1]
        q_, (opts, ans) = f"🔢 Keyingi son qaysi: {', '.join(map(str, seq[:3]))}, ?", _num_opts(seq[3], 0, max(2, step))
    else:  # clock
        h = random.randint(1, 10)
        add = random.randint(1, 3)
        q_, (opts, ans) = qzt("clock", lang, h=h, a=add), _num_opts(h + add, 1, 2)
        opts = [f"{x}:00" for x in opts]
        ans = f"{ans}:00"
    random.shuffle(opts)
    return q_, opts, opts.index(ans)


async def send_quiz(req, chat, u):
    q_, opts, ok = make_quiz(u.id, user_lang(u.id))
    ex("UPDATE requests SET quiz=?, qstate='wait' WHERE chat_id=? AND user_id=?", ok, chat.id, u.id)
    bts = [btn(o, callback_data=f"qz:{chat.id}:{i}") for i, o in enumerate(opts)]
    kb = InlineKeyboardMarkup(inline_keyboard=[bts[i:i + 2] for i in range(0, len(bts), 2)])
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
        await cb.message.edit_text(f"{txt}\n\n<i>🛡 {html.escape(sget('bot_name'))} orqali</i>", reply_markup=InlineKeyboardMarkup(inline_keyboard=[jr_kb(chat_id)]))
    except Exception:
        pass

def jr_kb(chat_id=None, start_mode=False, chan=False):
    """Zayavka xabari ostidagi tugma. «Botga kirgach» rejimida — shu tugma bosilganda qabul qilinadi."""
    url = f"https://t.me/{BOT_USERNAME}?start=jr{abs(chat_id)}" if chat_id else f"https://t.me/{BOT_USERNAME}?start=jr"
    txt = (f"✅ {'Kanalga' if chan else 'Guruhga'} kirish uchun shu yerni bosing" if start_mode
           else f"🛡 {sget('bot_name')} — botni ochish")
    return [InlineKeyboardButton(text=txt, url=url)]


def c_view(c):
    """Saqlangan xabarning ilovada ko'rsatiladigan ko'rinishi."""
    if not c:
        return {"has": False}
    return {"has": True, "type": c.get("type"), "text": (c.get("text") or "")[:1500], "btns": c.get("btns") or [],
            "ents": [e for e in c.get("ents") or [] if e.get("type") in ("bold", "italic", "underline", "strikethrough",
                                                                        "text_link", "custom_emoji", "code", "spoiler")]}


async def send_jr_dm(chat, u, to, approve, start_mode):
    """💌 Zayavka tashlaganga xabar: egasi botda yozgan xabar (bo'lmasa — tayyor matn) + tugma."""
    j = cfg(chat.id)["join"]
    c = (j.get("dm") or {}).get("c") or sget("jdm_c")
    chan = chat.type == ChatType.CHANNEL
    extra = jr_kb(chat.id, start_mode, chan)
    try:
        if c:
            rows = [[InlineKeyboardButton(text=b["t"], url=b["u"]) for b in r] for r in (c.get("btns") or [])]
            await send_content(to, c, InlineKeyboardMarkup(inline_keyboard=rows + [extra]))
        else:
            tpl = sget("txt_join_ok") if approve else sget("txt_join_wait")
            body = fill(tpl, name=uname(u), chat_title=chat.title or "")
            if start_mode:
                body += "\n\n👇 Qabul qilinishi uchun pastdagi tugmani bosing."
            await bot.send_message(to, f"{body}\n\n<i>🛡 {html.escape(sget('bot_name'))} orqali</i>",
                                   reply_markup=InlineKeyboardMarkup(inline_keyboard=[extra]))
        cnt_add(chat.id, "jdm")
        return True
    except Exception as e:
        log.info("zayavka xabari %s: %s", u.id, e)
        return False


@dp.chat_join_request()
async def on_request(req: ChatJoinRequest):
    chat, u = req.chat, req.from_user
    register_group(chat)
    j = cfg(chat.id)["join"]
    bad, photo, acc = await check_user(chat.id, u, for_join=True)
    ex("INSERT OR REPLACE INTO requests(chat_id, user_id, name, username, ts, photo, acc, ok, status) "
       "VALUES(?,?,?,?,?,?,?,?,'pending')", chat.id, u.id, uname(u), u.username, time.time(), int(photo), acc,
       int(not bad))
    stat_add(chat.id, "joins")
    if j["auto"] and j["mode"] == "quiz":            # 🧩 savol bilan — javobni kutamiz
        if not await send_quiz(req, chat, u):
            ex("UPDATE requests SET qstate='nodm' WHERE chat_id=? AND user_id=?", chat.id, u.id)
        return
    start_mode = j["auto"] and j["mode"] == "start"
    auto = j["auto"] and j["mode"] not in ("manual", "start")
    approve = auto and not (j["mode"] == "check" and bad)
    # 💌 zayavka tashlaganga bot birinchi yozadi (Telegram 5 daqiqa ichida, qaror qilinmasdan oldin ruxsat beradi)
    if not bad and ((j.get("dm") or {}).get("on", True) or start_mode):
        sent = await send_jr_dm(chat, u, req.user_chat_id or u.id, approve, start_mode)
        if start_mode and not sent:
            ex("UPDATE requests SET qstate='nodm' WHERE chat_id=? AND user_id=?", chat.id, u.id)
    if start_mode:                                    # 🤖 botga kirib tugmani bosganda qabul qilinadi
        return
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
        # USER_ALREADY_PARTICIPANT — allaqachon a'zo; HIDE_REQUESTER_MISSING — boshqa admin hal qilgan yoki odam bekor qilgan
        st_ = "yes" if "PARTICIPANT" in str(e).upper() else "gone"
        ex("UPDATE requests SET status=? WHERE chat_id=? AND user_id=?", st_, chat_id, uid)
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
            if p.get("c"):
                m = await send_content(gid, p["c"], kb_of(p["c"].get("btns")))
            else:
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
                if p.get("on") and (p.get("c") or p.get("txt")) and post_due(p, row["last"] or 0):
                    await send_post(row)
        except Exception as e:
            log.exception("post_loop: %s", e)
        await asyncio.sleep(30)


# ═══════════════════════ O'lik akkauntlarni tozalash ═══════════════════════
_cleaning = set()


async def clean_dead(chat_id, report_to):
    """🧹 O'chirilgan akkauntlarni chiqarish. Yordamchi akkaunt bo'lsa — guruhdagi HAMMA a'zo tekshiriladi;
    bo'lmasa — faqat bot ko'rgan (guruhda yozgan) a'zolar."""
    if chat_id in _cleaning:
        return
    _cleaning.add(chat_id)
    n = checked = 0
    full_scan = False
    note = ""
    try:
        g = get_group(chat_id)
        dead_ids = []
        if UB and helper_accs() and g and g["type"] != "channel":
            st = {"run": True, "q": True}
            r = await helper_scan(chat_id, st)
            if r.get("ok"):
                full_scan = True
                dead_ids = r.get("dead") or []
                checked = (r.get("total") or 0) + len(dead_ids)
            else:
                note = f"\n⚠️ To'liq tekshiruv bo'lmadi: {html.escape(r.get('error') or 'xato')} — faqat bot ko'rgan a'zolar tekshirildi."
        if full_scan:
            for uid in dead_ids:
                try:
                    await bot.ban_chat_member(chat_id, uid)
                    await bot.unban_chat_member(chat_id, uid, only_if_banned=True)
                    ex("DELETE FROM members WHERE chat_id=? AND user_id=?", chat_id, uid)
                    n += 1
                except Exception as e:
                    log.info("o'lik %s/%s: %s", chat_id, uid, e)
                await asyncio.sleep(0.05)
        else:
            for r_ in q("SELECT user_id FROM members WHERE chat_id=? ORDER BY seen ASC LIMIT 3000", chat_id):
                try:
                    m = await bot.get_chat_member(chat_id, r_["user_id"])
                except Exception:
                    continue
                checked += 1
                if m.status in (ChatMemberStatus.LEFT, ChatMemberStatus.KICKED):
                    ex("DELETE FROM members WHERE chat_id=? AND user_id=?", chat_id, r_["user_id"])
                elif not m.user.first_name and m.status in (ChatMemberStatus.MEMBER, ChatMemberStatus.RESTRICTED):
                    try:
                        await bot.ban_chat_member(chat_id, r_["user_id"])
                        await bot.unban_chat_member(chat_id, r_["user_id"], only_if_banned=True)
                        ex("DELETE FROM members WHERE chat_id=? AND user_id=?", chat_id, r_["user_id"])
                        n += 1
                    except Exception:
                        pass
                await asyncio.sleep(0.05)
            if not note:
                note = "\nℹ️ Faqat bot ko'rgan (guruhda yozgan) a'zolar tekshirildi."
        cnt_add(chat_id, "dead", n)
        await bot.send_message(report_to, f"🧹 <b>{html.escape(g['title'] if g else '')}</b>: {checked} ta a'zo tekshirildi"
                                          f"{' (hammasi)' if full_scan else ''}, <b>{n} ta</b> o'chirilgan akkaunt chiqarildi."
                                          + note)
    except Exception as e:
        log.warning("clean_dead %s: %r", chat_id, e)
    finally:
        _cleaning.discard(chat_id)


# ═══════════════════════ Shaxsiy chat: /start, video qo'llanma, referal ═══════════════════════
def add_link():
    return (f"https://t.me/{BOT_USERNAME}?startgroup=true"
            "&admin=delete_messages+restrict_members+invite_users+pin_messages+promote_members+change_info")


def add_ch_link():
    """📢 Botni kanalga admin qilib qo'shish (zayavka, statistika, tekshiruv uchun kerakli huquqlar bilan)."""
    return (f"https://t.me/{BOT_USERNAME}?startchannel=true"
            "&admin=post_messages+edit_messages+delete_messages+invite_users+promote_members+change_info")


def btn(text, style=None, **kw):
    """Rangli tugma (Bot API 9.4 style). Eski aiogram bo'lsa — rangsiz."""
    if style:
        try:
            return InlineKeyboardButton(text=text, style=style, **kw)
        except Exception:
            pass
    return InlineKeyboardButton(text=text, **kw)


def add_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[btn("➕ Guruhga qo'shish", url=add_link()),
                                                  btn("📢 Kanalga qo'shish", url=add_ch_link())]])


LANG_BTN = (("uz", "🇺🇿 O'zbekcha"), ("ru", "🇷🇺 Русский"), ("en", "🇬🇧 English"))


def start_kb(uid=None, first=False):
    rows = [[btn("🛡 Boshqaruv paneli", "primary", web_app=WebAppInfo(url=WEBAPP_URL))],
            [btn("📊 Kanal statistikasi", callback_data="cstl")],
            [btn("🎬 Video qo'llanma", "success", callback_data="vid:0")],
            [btn("➕ Guruhga qo'shish", url=add_link()), btn("📢 Kanalga qo'shish", url=add_ch_link())]]
    if first:                                         # 🌐 til tugmalari — faqat eng birinchi /start da
        rows.append([btn(("✓ " if k == "uz" else "") + t, callback_data=f"setlang:{k}") for k, t in LANG_BTN])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def user_cmds(uid, lang):
    """Tilni tanlaganga shaxsiy chatdagi buyruqlar menyusi ham shu tilda."""
    try:
        if lang == "uz":
            await bot.delete_my_commands(scope=BotCommandScopeChat(chat_id=uid))
        else:
            await bot.set_my_commands([BotCommand(command="start", description=TR.tr("🛡 Boshqaruv paneli", lang)),
                                       BotCommand(command="stats", description=TR.tr("📊 Kanal statistikasi", lang))],
                                      scope=BotCommandScopeChat(chat_id=uid))
    except Exception as e:
        log.info("shaxsiy buyruqlar %s: %s", uid, e)


@dp.callback_query(F.data.startswith("setlang:"))
async def set_lang_btn(cb: CallbackQuery):
    lang = cb.data.split(":")[1]
    lang = lang if lang in i18n.LANGS else "uz"
    uid = cb.from_user.id
    touch_user(cb.from_user)
    ex("UPDATE users SET lang=?, lang_set=1 WHERE user_id=?", lang, uid)
    i18n.CUR.set(lang)
    await cb.answer({"uz": "✅ O'zbek tili tanlandi", "ru": "✅ Выбран русский язык", "en": "✅ English selected"}[lang])
    if uid != OWNER_ID:
        bg(user_cmds(uid, lang))
    try:
        await cb.message.delete()
    except Exception:
        pass
    await bot.send_message(uid, start_text(cb.from_user), reply_markup=start_kb(uid))


def start_text(u):
    feats = "\n".join(f"• {html.escape(x)}" for x in (sget("features") or []))
    return (f"✨ Xush kelibsiz, {html.escape(u.first_name or '')}!\n"
            f"👑 Guruh boshqaruvi — {html.escape(sget('bot_name'))} bot orqali\n\n"
            f"✅ Bot nima qila oladi:\n<blockquote>{feats}</blockquote>\n\n"
            "💡 Guruhingiz bo'lsa, botni admin qiling. Guruhsiz ham guruhlar katalogi, kanal statistikasi "
            "va avto xabardan foydalanishingiz mumkin 👇")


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
    first = touch_user(u, ref if valid else None)      # 🆕 botga birinchi marta kirdi
    if first and valid:
        await credit_ref(ref, u)
    if arg == "stats":
        return await cmd_stats(msg)
    if arg.startswith("jr") and arg[2:].isdigit():          # 📥 zayavka xabaridagi tugma orqali keldi
        cid = -int(arg[2:])
        r = q1("SELECT status FROM requests WHERE chat_id=? AND user_id=?", cid, u.id)
        if r and once(("jst", cid, u.id), 86400 * 30):
            cnt_add(cid, "jst")
        g = get_group(cid)
        if r and r["status"] == "pending" and cfg(cid)["join"].get("mode") == "start" and cfg(cid)["join"].get("auto"):
            if await decide(cid, u.id, True):
                t_ = html.escape(g["title"] if g else "")
                link = f"https://t.me/{g['username']}" if g and g["username"] else None
                await msg.answer(f"✅ <b>«{t_}»</b> ga qabul qilindingiz! 🎉",
                                 reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("➡️ O'tish", url=link)]]) if link else None)
    if arg.startswith("g_") and arg[2:].lstrip("-").isdigit():
        cid = int(arg[2:])
        g = get_group(cid)
        return await msg.answer(f"⚙️ <b>{html.escape(g['title'] if g else '')}</b> sozlamalari 👇",
                                reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn(
                                    "⚙️ Sozlamalarni ochish", "primary", web_app=WebAppInfo(url=f"{WEBAPP_URL}/?g={cid}"))]]))
    if arg.startswith("rules_") and arg[6:].lstrip("-").isdigit():
        cid = int(arg[6:])
        g = get_group(cid)
        return await msg.answer(f"📜 <b>{html.escape(g['title'] if g else '')}</b>\nGuruh qoidalari tayyor 👇",
                                reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn(
                                    "📖 Qoidalarni ochish", "primary", web_app=WebAppInfo(url=f"{WEBAPP_URL}/?rules={cid}"))]]))
    await msg.answer(start_text(u), reply_markup=start_kb(u.id, first=first))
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


# ═══════════════════════ 📩 Xabarni botga yuborish (avto xabar, takroriy xabar, ega xabarlari) ═══════════════════════
_ask = {}           # uid -> {"k": tur, ...}  — bot hozir shu odamdan nima kutyapti
_bc_draft = {}      # ega: {"c": content, "target": "users"|"groups"}
ASK_TTL = 3600
TPL_LABEL = {"txt_force": "Majburiy obuna xabari", "txt_wel": "Kutib olish xabari", "txt_join_ok": "Zayavka qabul qilindi",
             "txt_join_wait": "Zayavka kutilmoqda", "txt_captcha": "Kapcha xabari", "txt_quiz": "Zayavka savoli",
             "guides_text": "Video qo'llanma matni"}


def ent_dump(ents):
    out = []
    for e in ents or []:
        if e.type in ("text_mention",):
            continue
        d = e.model_dump(exclude_none=True, exclude={"user"})
        out.append({k: v for k, v in d.items() if k in ("type", "offset", "length", "url", "language", "custom_emoji_id")})
    return out


def content_of(msg: Message):
    """Xabardan saqlanadigan ko'rinish: turi, matn, bezaklar (premium emoji ham), fayl ID."""
    t, fid, name = "text", None, None
    if msg.photo:
        t, fid = "photo", msg.photo[-1].file_id
    elif msg.video:
        t, fid, name = "video", msg.video.file_id, msg.video.file_name
    elif msg.animation:
        t, fid = "animation", msg.animation.file_id
    elif msg.document:
        t, fid, name = "document", msg.document.file_id, msg.document.file_name
    elif msg.audio:
        t, fid, name = "audio", msg.audio.file_id, msg.audio.file_name
    elif msg.voice:
        t, fid = "voice", msg.voice.file_id
    elif not msg.text:
        return None
    text = msg.text or msg.caption or ""
    if t != "text" and len(text) > 1024:
        return {"error": "Rasm/video ostidagi matn 1024 belgidan oshmasin."}
    return {"type": t, "text": text[:4096], "ents": ent_dump(msg.entities or msg.caption_entities), "fid": fid,
            "name": name, "btns": []}


BTN_RE = re.compile(r"^(.+?)\s*[-–—]\s*((?:https?|tg)://\S+|@[A-Za-z0-9_]{4,32}|t\.me/\S+)$")


def parse_btns(text):
    """'Nomi - https://link' — har qator alohida qator; bir qatorda bir nechta: '... | ...'."""
    rows, bad = [], []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        row = []
        for part in line.split("|"):
            m = BTN_RE.match(part.strip())
            if not m:
                bad.append(part.strip())
                continue
            label, url = m.group(1).strip()[:60], m.group(2)
            if url.startswith("@"):
                url = "https://t.me/" + url[1:]
            elif url.startswith("t.me/"):
                url = "https://" + url
            row.append({"t": label, "u": url[:300]})
        if row:
            rows.append(row[:4])
    return rows[:8], bad


def kb_of(btns):
    if not btns:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=b["t"], url=b["u"]) for b in row]
                                                 for row in btns])


def _ents(c, extra=""):
    return [MessageEntity(**e) for e in c.get("ents") or []]


async def send_content(chat_id, c, kb=None, extra=""):
    """Saqlangan ko'rinishni yuboradi. Premium emoji rad etilsa — usiz qayta yuboradi."""
    text = (c.get("text") or "") + extra
    tok = i18n.NO_TR.set(True)
    try:
        return await _send_content(chat_id, c, kb, text)
    finally:
        i18n.NO_TR.reset(tok)


async def _send_content(chat_id, c, kb, text):
    for attempt in (0, 1):
        ents = _ents(c) if attempt == 0 else [MessageEntity(**e) for e in c.get("ents") or []
                                               if e.get("type") != "custom_emoji"]
        ents = ents or None
        try:
            t, fid = c["type"], c.get("fid")
            if t == "text":
                return await bot.send_message(chat_id, text, entities=ents, parse_mode=None, reply_markup=kb,
                                              disable_web_page_preview=False)
            kw = dict(caption=text[:1024] or None, caption_entities=ents if text else None, parse_mode=None,
                      reply_markup=kb)
            if t == "photo":
                return await bot.send_photo(chat_id, fid, **kw)
            if t == "video":
                return await bot.send_video(chat_id, fid, **kw)
            if t == "animation":
                return await bot.send_animation(chat_id, fid, **kw)
            if t == "audio":
                return await bot.send_audio(chat_id, fid, **kw)
            if t == "voice":
                return await bot.send_voice(chat_id, fid, **kw)
            return await bot.send_document(chat_id, fid, **kw)
        except Exception as e:
            if attempt == 0 and any(k in str(e).upper() for k in ("ENTITY", "EMOJI", "DOCUMENT_INVALID")):
                continue
            raise


def content_summary(c):
    kind = {"text": "📝 Matn", "photo": "🖼 Rasm", "video": "🎬 Video", "animation": "🎞 GIF", "document": "📎 Fayl",
            "audio": "🎵 Audio", "voice": "🎤 Ovozli xabar"}.get(c.get("type"), "📝")
    pe = sum(1 for e in c.get("ents") or [] if e.get("type") == "custom_emoji")
    n = sum(len(r) for r in c.get("btns") or [])
    return f"{kind}{f' · 💎 {pe} ta premium emoji' if pe else ''} · 🔘 {n} ta tugma"


def cancel_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[btn("✖️ Bekor qilish", callback_data="ask:x")]])


def panel_btn(page=None, gid=None):
    """📱 Panelga qaytish — kerakli bo'lim (va guruh) ochiq holda."""
    qs = "&".join(x for x in (f"p={page}" if page else "", f"g={gid}" if gid else "") if x)
    return btn("📱 Panelga qaytish", "primary", web_app=WebAppInfo(url=f"{WEBAPP_URL}/?{qs}" if qs else WEBAPP_URL))


def ask_set(uid, **d):
    d["ts"] = time.time()
    _ask[uid] = d


def ask_get(uid):
    d = _ask.get(uid)
    if d and time.time() - d["ts"] < ASK_TTL:
        return d
    _ask.pop(uid, None)
    return None


BTN_HELP = ("🔘 <b>Tugmalarni yuboring</b>\n\nHar bir qator — bitta tugma:\n"
            "<code>Kanalimiz - https://t.me/kanal</code>\n<code>Admin - @username</code>\n\n"
            "Bir qatorga ikkita tugma: <code>Sayt - https://site.uz | Kanal - @kanal</code>")


async def ask_start(uid, k, **d):
    """Web App'dan chaqiriladi: bot foydalanuvchiga 'xabarni yuboring' deb yozadi."""
    if k == "ah":
        aid_, slot_ = divmod(int(d.get("pid") or 0), 10)
        a_ = AH.acc_row(uid, aid_) if AH and aid_ else None
        who = (f" — <b>{html.escape(a_['name'] or '')}</b> akkaunti uchun" if a_ else "") + (f" · {slot_ + 1}-xabar" if slot_ else "")
        txt = (f"📤 <b>Avto xabar</b>{who}\n\nGuruhlarga yuboriladigan xabarni shu yerga yuboring 👇\n\n"
               "• Matn, rasm, video, GIF yoki fayl\n• Qalin, kursiv, havola va 💎 premium emojilar saqlanadi\n"
               "• Tugmalarni keyingi qadamda qo'shasiz\n\n"
               "<i>💎 Premium emoji guruhda faqat ulangan akkauntda Telegram Premium bo'lsa ko'rinadi.</i>")
    elif k == "post":
        txt = ("🔁 <b>Takroriy xabar</b>\n\nGuruhlarga bot nomidan vaqti-vaqti bilan ketadigan xabarni yuboring 👇\n\n"
               "• Matn, rasm, video yoki fayl\n• Tugmalarni keyingi qadamda qo'shasiz")
    elif k == "bc":
        who_ = "bot foydalanuvchilariga" if d.get("target") == "users" else "barcha guruhlarga"
        txt = (f"📨 <b>Xabar yuborish — {who_}</b>\n\nYubormoqchi bo'lgan xabaringizni shu yerga yuboring 👇\n\n"
               "• Matn, rasm, video yoki fayl\n• 💎 Premium emoji va bezaklar saqlanadi\n"
               "• Tugma qo'shish va yuborishdan oldin ko'rib chiqasiz")
    elif k == "rules":
        g = get_group(d["gid"])
        txt = (f"📜 <b>«{html.escape(g['title'] if g else '')}» guruhi qoidalari</b>\n\nYangi qoidalarni bitta "
               f"xabar qilib yuboring 👇\n\nHozirgi:\n<blockquote>{html.escape(cfg(d['gid'])['rules'] or '—')}</blockquote>")
    elif k == "sup":
        txt = ("🎧 <b>Support</b>\n\nSavol, muammo yoki taklifingizni shu yerga yozing 👇\n\n"
               "• Matn, rasm, video yoki ovozli xabar yuborishingiz mumkin\n"
               "• Javobni shu chatda olasiz")
    elif k == "jmsg":
        g = get_group(-int(d.get("pid") or 0))
        txt = (f"💌 <b>Zayavka xabari</b> — {('«' + html.escape(g['title']) + '»') if g else 'hamma guruh va kanallar uchun'}\n\n"
               "Zayavka tashlagan har bir odamga bot yuboradigan xabarni shu yerga yuboring 👇\n\n"
               "• Matn, rasm, video yoki GIF\n• Tugmalarni (kanalingiz, saytingiz) keyingi qadamda qo'shasiz\n"
               "• Ostiga bot o'z tugmasini qo'shadi — bosganlar botga ham obuna bo'ladi")
    elif k == "ahbtn":
        try:
            await bot.send_message(uid, BTN_HELP, reply_markup=cancel_kb())
        except Exception as e:
            raise RuntimeError(str(e)[:150])
        ask_set(uid, k="btn", of="ah", pid=d.get("pid") or 0, replace=True)
        return True
    elif k == "tpl":
        txt = (f"✏️ <b>{TPL_LABEL.get(d['key'], d['key'])}</b>\n\nYangi matnni yuboring 👇\n\nHozirgi:\n"
               f"<blockquote>{html.escape(sget(d['key']) or '')}</blockquote>\n\n"
               "O'zgaruvchilar: <code>{ism}</code> — odam ismi, <code>{guruh}</code> — guruh nomi, "
               "<code>{soni}</code> — a'zolar soni")
    else:
        return False
    try:
        await bot.send_message(uid, txt, reply_markup=cancel_kb())
    except Exception as e:
        log.warning("ask_start %s: %r", k, e)
        try:                                   # HTML/emoji xatosi bo'lsa — oddiy matn bilan
            await bot.send_message(uid, re.sub(r"<[^>]+>", "", txt), parse_mode=None, reply_markup=cancel_kb())
        except Exception as e2:
            log.warning("ask_start plain %s: %r", k, e2)
            raise RuntimeError(str(e2)[:150])
    ask_set(uid, k=k, **d)
    return True


async def show_draft(uid, k, c, pid=0):
    """Ko'rinishni (tugmalari bilan) va boshqaruv tugmalarini ko'rsatadi."""
    # tugmali avto xabar «via @bot» ketadi — Telegram u yerda premium emojini qabul qilmaydi
    prem_lost = k == "ah" and c.get("btns") and any(e.get("type") == "custom_emoji" for e in c.get("ents") or [])
    view = {**c, "ents": [e for e in c.get("ents") or [] if e.get("type") != "custom_emoji"]} if prem_lost else c
    if k == "jmsg":                    # ko'rinishda bot tugmasi ham bo'lsin
        g_ = get_group(-pid)
        sm = cfg(-pid)["join"].get("mode") == "start" if g_ else False
        kb_ = kb_of(c.get("btns"))
        rows_ = (kb_.inline_keyboard if kb_ else []) + [jr_kb(-pid, sm, bool(g_ and g_["type"] == "channel"))]
        await send_content(uid, view, InlineKeyboardMarkup(inline_keyboard=rows_))
    else:
        await send_content(uid, view, kb_of(c.get("btns")))
    rows = [[btn("➕ Tugma qo'shish", callback_data=f"ask:btn:{k}:{pid}")]]
    if c.get("btns"):
        rows[0].append(btn("🗑 Tugmalarni olib tashlash", callback_data=f"ask:clr:{k}:{pid}"))
    if k == "bc":
        target = _bc_draft.get(uid, {}).get("target")
        n = (q1("SELECT COUNT(*) n FROM users WHERE blocked=0")["n"] if target == "users" else
             q1("SELECT COUNT(*) n FROM groups WHERE active=1 AND type='group'")["n"])
        rows.append([btn(f"📤 Yuborish ({n} ta)", "success", callback_data="ask:send:bc:0"),
                     btn("✖️ Bekor qilish", "danger", callback_data="ask:x")])
        head = "📨 <b>Xabar tayyor</b> — yuqorida qanday ko'rinishi 👆"
    else:
        rows.append([btn("🔄 Boshqa xabar yuborish", callback_data=f"ask:new:{k}:{pid}")])
        rows.append([panel_btn({"ah": "ah", "jmsg": "join", "post": "posts"}.get(k), -pid if k == "jmsg" and pid else None)])
        head = ("✅ <b>Avto xabar saqlandi</b>" if k == "ah" else "✅ <b>Zayavka xabari saqlandi</b>" if k == "jmsg"
                else "✅ <b>Takroriy xabar saqlandi</b>") + \
               ("\nZayavka tashlaganlarga aynan yuqoridagidek ketadi 👆" if k == "jmsg" else "\nGuruhlarga aynan yuqoridagidek ketadi 👆")
        if k == "ah" and c.get("btns"):
            head += "\n\n<i>🔘 Tugmali xabar akkauntingizdan «via @" + BOT_USERNAME + "» orqali ketadi.</i>"
        if prem_lost:
            head += ("\n\n⚠️ <b>Diqqat:</b> xabarda tugma bo'lgani uchun premium emojilar guruhlarda oddiy emoji "
                     "bo'lib chiqadi — bu Telegram cheklovi. Premium emoji kerak bo'lsa, tugmalarni olib tashlang.")
    await bot.send_message(uid, f"{head}\n\n{content_summary(c)}", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


def _post_get(uid, pid):
    r = q1("SELECT * FROM posts WHERE id=? AND owner=?", pid, uid)
    return (r, json.loads(r["data"])) if r else (None, None)


def draft_get(uid, k, pid=0):
    if k == "ah":
        return AH.get_content(uid, pid) if AH else None
    if k == "post":
        _, p = _post_get(uid, pid)
        return p.get("c") if p else None
    if k == "bc":
        return _bc_draft.get(uid, {}).get("c")
    if k == "jmsg":
        if not pid:
            return sget("jdm_c")
        return (cfg(-pid)["join"].get("dm") or {}).get("c") if get_group(-pid) else None
    return None


async def draft_put(uid, k, c, pid=0, path=None):
    if k == "ah":
        AH.set_content(uid, c, path, pid)
    elif k == "post":
        r, p = _post_get(uid, pid)
        if r:
            p["c"] = c
            p.pop("txt", None)
            ex("UPDATE posts SET data=? WHERE id=?", json.dumps(p, ensure_ascii=False), pid)
    elif k == "bc":
        _bc_draft.setdefault(uid, {})["c"] = c
    elif k == "jmsg" and not pid:
        sset("jdm_c", c)
    elif k == "jmsg" and get_group(-pid):
        gc = cfg(-pid)
        gc["join"].setdefault("dm", {"on": True})["c"] = c
        gc["join"]["dm"]["on"] = True
        save_cfg(-pid, gc)


async def ah_download(uid, c, aid=0):
    """Avto xabar fayli akkauntdan yuborilishi uchun diskka yuklanadi (Bot API: 20 MB gacha)."""
    if c["type"] == "text":
        return None
    AH.media_dir.mkdir(parents=True, exist_ok=True)
    base = f"{uid}_{aid}" if aid else f"{uid}"
    for old in AH.media_dir.glob(f"{base}.*"):
        old.unlink(missing_ok=True)
    ext = {"photo": "jpg", "video": "mp4", "animation": "mp4", "voice": "ogg", "audio": "mp3"}.get(c["type"])
    if not ext:
        ext = (Path(c.get("name") or "").suffix.lstrip(".") or "bin")[:8]
    path = AH.media_dir / f"{base}.{ext}"
    await bot.download(c["fid"], destination=path)
    return str(path)


# ═══════════════════════ 🎧 Support ═══════════════════════
def sup_more_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[btn("✉️ Yana yozish", "primary", callback_data="sup:new"),
                                                  btn("✖️ Tugatish", callback_data="ask:x")]])


async def sup_in(msg: Message):
    """Foydalanuvchi xabari → egaga (ism, username, ID bilan) + «Javob berish» tugmasi."""
    u = msg.from_user
    head = (f"🎧 <b>Support</b> · {html.escape(uname(u))}"
            f"{' · @' + html.escape(u.username) if u.username else ''}\n🆔 <code>{u.id}</code>")
    kb = InlineKeyboardMarkup(inline_keyboard=[[btn("↩️ Javob berish", "primary", callback_data=f"sup:r:{u.id}")]])
    try:
        mids = []
        if once(("sup_h", u.id), 60):          # sarlavha — minutiga bir marta (albom bo'lsa takrorlanmaydi)
            mids.append((await bot.send_message(OWNER_ID, head, reply_markup=kb)).message_id)
        try:
            c = await bot.copy_message(OWNER_ID, u.id, msg.message_id, reply_markup=kb)
        except Exception:
            c = await bot.forward_message(OWNER_ID, u.id, msg.message_id)
        mids.append(c.message_id)
        for mid in mids:
            ex("INSERT OR REPLACE INTO sup_map VALUES(?,?,?)", mid, u.id, time.time())
    except Exception as e:
        log.warning("support: %r", e)
        return await msg.answer("❗ Hozir yuborib bo'lmadi, birozdan keyin qayta urinib ko'ring.")
    sup_add(u.id, "u", msg.text or msg.caption or "📎 Media xabar (botda)")
    ask_set(u.id, k="sup")                     # keyingi xabarlar ham supportga ketadi
    if once(("sup_ok", u.id), 30):
        await msg.answer("✅ <b>Xabaringiz supportga yuborildi.</b>\nJavobni shu chatda olasiz.",
                         reply_markup=sup_more_kb())


async def sup_reply(msg: Message, to):
    """Ega javobi → foydalanuvchiga bot nomidan (anonim)."""
    try:
        await bot.send_message(to, "🎧 <b>Support javobi:</b>")
        await bot.copy_message(to, msg.chat.id, msg.message_id, reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[btn("✉️ Javob yozish", "primary", callback_data="sup:new")]]))
    except Exception as e:
        _ask.pop(msg.from_user.id, None)
        return await msg.answer(f"❗ Yuborilmadi — foydalanuvchi botni bloklagan bo'lishi mumkin.\n<code>{html.escape(str(e)[:150])}</code>")
    _ask.pop(msg.from_user.id, None)
    sup_add(to, "a", msg.text or msg.caption or "📎 Media javob (botda)")
    await msg.answer("✅ Javob anonim yuborildi.")


@dp.callback_query(F.data.startswith("sup:"))
async def sup_button(cb: CallbackQuery):
    p = cb.data.split(":")
    if p[1] == "new":
        ask_set(cb.from_user.id, k="sup")
        await cb.answer()
        return await cb.message.answer("🎧 Xabaringizni yozing 👇", reply_markup=cancel_kb())
    if p[1] == "r" and cb.from_user.id == OWNER_ID:
        ask_set(OWNER_ID, k="supr", to=int(p[2]))
        await cb.answer()
        return await cb.message.answer("↩️ Javobingizni yozing — foydalanuvchiga <b>bot nomidan, anonim</b> ketadi 👇",
                                       reply_markup=cancel_kb())
    await cb.answer()


@dp.message(F.chat.type == ChatType.PRIVATE, F.from_user.id == OWNER_ID, F.reply_to_message,
            lambda m: q1("SELECT 1 FROM sup_map WHERE mid=?", m.reply_to_message.message_id) is not None
            and not (m.text or "").startswith("/"))
async def sup_reply_by_reply(msg: Message):
    """Ega support xabariga «Reply» qilsa ham javob ketadi."""
    r = q1("SELECT uid FROM sup_map WHERE mid=?", msg.reply_to_message.message_id)
    await sup_reply(msg, r["uid"])


@dp.message(F.chat.type == ChatType.PRIVATE, lambda m: m.from_user and ask_get(m.from_user.id) is not None
            and not (m.text or "").startswith("/"))
async def ask_input(msg: Message):
    uid = msg.from_user.id
    d = ask_get(uid)
    k = d["k"]
    if k == "sup":
        return await sup_in(msg)
    if k == "apl":
        return await appeal_in(msg, d)
    if k == "supr":
        return await sup_reply(msg, d["to"])
    if k == "stvs":
        refs = ch_refs(msg.text or "")
        if len(refs) < 2:
            return await msg.answer("✏️ 2 yoki 3 ta kanal username'ini yuboring, masalan: <code>@kanal1 @kanal2 @kanal3</code>",
                                    reply_markup=cancel_kb())
        _ask.pop(uid, None)
        return bg(run_vs(uid, *refs[:3]))
    if k in ("rules", "tpl"):
        if not msg.text:
            return await msg.answer("✏️ Faqat matn yuboring.", reply_markup=cancel_kb())
        if k == "rules":
            if uid != OWNER_ID and not await has_right(d["gid"], uid, "can_change_info"):
                _ask.pop(uid, None)
                return await msg.answer("⛔ Buning uchun «Guruh ma'lumotlarini o'zgartirish» huquqi kerak.")
            c = cfg(d["gid"])
            c["rules"] = msg.text[:2000]
            c["rules_ts"] = int(time.time())
            save_cfg(d["gid"], c)
            done = "📜 Qoidalar saqlandi"
        else:
            sset(d["key"], msg.text[:1000])
            done = f"✏️ «{TPL_LABEL.get(d['key'], d['key'])}» saqlandi"
        _ask.pop(uid, None)
        pb = panel_btn("wel", d["gid"]) if d.get("gid") else panel_btn()
        return await msg.answer(f"✅ <b>{done}</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[pb]]))
    if k == "btn":
        rows, bad = parse_btns(msg.text or "")
        if not rows:
            return await msg.answer("❗ Tugmani tushunmadim.\n\n" + BTN_HELP, reply_markup=cancel_kb())
        c = draft_get(uid, d["of"], d.get("pid", 0))
        if not c:
            _ask.pop(uid, None)
            return await msg.answer("❗ Xabar topilmadi — boshidan boshlang.")
        c["btns"] = rows if d.get("replace") else (c.get("btns") or []) + rows
        c["btns"] = c["btns"][:8]
        await draft_put(uid, d["of"], c, d.get("pid", 0), path=None if d["of"] != "ah" else AH.get_file(uid, d.get("pid", 0)))
        _ask.pop(uid, None)
        if bad:
            await msg.answer("⚠️ Bular tushunilmadi: " + html.escape(", ".join(bad)[:300]))
        return await show_draft(uid, d["of"], c, d.get("pid", 0))
    # ah / post / bc — xabarning o'zi
    c = content_of(msg)
    if not c:
        return await msg.answer("❗ Bu turdagi xabarni saqlab bo'lmaydi. Matn, rasm, video, GIF yoki fayl yuboring.",
                                reply_markup=cancel_kb())
    if c.get("error"):
        return await msg.answer("❗ " + c["error"], reply_markup=cancel_kb())
    old = draft_get(uid, k, d.get("pid", 0)) or {}
    c["btns"] = old.get("btns") or []
    path = None
    if k == "ah":
        if not AH:
            _ask.pop(uid, None)
            return await msg.answer("❗ Avto xabar hozir o'chiq.")
        try:
            path = await ah_download(uid, c, d.get("pid") or 0)
        except Exception as e:
            log.info("ah yuklash: %s", e)
            return await msg.answer("❗ Faylni yuklab bo'lmadi — 20 MB dan kichik fayl yuboring.", reply_markup=cancel_kb())
    if k == "bc":
        _bc_draft.setdefault(uid, {"target": d.get("target", "users")})["target"] = d.get("target", "users")
    await draft_put(uid, k, c, d.get("pid", 0), path)
    _ask.pop(uid, None)
    await show_draft(uid, k, c, d.get("pid", 0))


@dp.callback_query(F.data.startswith("ask:"))
async def ask_button(cb: CallbackQuery):
    uid = cb.from_user.id
    p = cb.data.split(":")
    act = p[1]
    k = p[2] if len(p) > 2 else ""
    pid = int(p[3]) if len(p) > 3 and p[3].isdigit() else 0
    if act == "x":
        _ask.pop(uid, None)
        _bc_draft.pop(uid, None)
        await cb.answer("Bekor qilindi")
        try:
            await cb.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        return
    if k == "bc" and uid != OWNER_ID:
        return await cb.answer()
    if k == "jmsg" and uid != OWNER_ID:
        return await cb.answer("⛔ Ruxsat yo'q", show_alert=True)
    if act == "btn":
        ask_set(uid, k="btn", of=k, pid=pid)
        await cb.answer()
        return await bot.send_message(uid, BTN_HELP, reply_markup=cancel_kb())
    if act == "clr":
        c = draft_get(uid, k, pid)
        if c:
            c["btns"] = []
            await draft_put(uid, k, c, pid, path=AH.get_file(uid, pid) if k == "ah" and AH else None)
            await cb.answer("🗑 Tugmalar olib tashlandi")
            return await show_draft(uid, k, c, pid)
        return await cb.answer("Xabar topilmadi", show_alert=True)
    if act == "new":
        await cb.answer()
        return await ask_start(uid, k, pid=pid)
    if act == "send" and k == "bc":
        dr = _bc_draft.pop(uid, None)
        if not dr or not dr.get("c"):
            return await cb.answer("Xabar topilmadi", show_alert=True)
        if _bc_running:
            return await cb.answer("Oldingi xabar hali yuborilmoqda", show_alert=True)
        bg(broadcast(dr["c"], dr.get("target", "users"), uid))
        await cb.answer("📤 Yuborilmoqda…")
        try:
            await cb.message.edit_text("📤 <b>Yuborilmoqda…</b>\nTugagach, natijani shu yerga yozaman.")
        except Exception:
            pass


# ── 🔘 Tugmali avto xabar: akkaunt botning inline rejimi orqali yuboradi («via @bot»)
@dp.inline_query()
async def inline_ah(iq: InlineQuery):
    qtxt = (iq.query or "").strip()
    if qtxt.startswith("st "):
        row = q1("SELECT * FROM st_share WHERE id=?", qtxt[3:].strip())
        if not row or row["uid"] not in (0, iq.from_user.id):
            return await iq.answer([], cache_time=0, is_personal=True)
        kind_ = (json.loads(row["data"] or "{}") or {}).get("k") if (row["data"] or "").startswith("{") else None
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            btn("👥 Guruhim statistikasini olish", "primary", url=add_link()) if kind_ == "g" else
            btn("📊 Kanalim statistikasini olish", "primary", url=f"https://t.me/{BOT_USERNAME}?start=stats")]])
        # ichki natijalarga premium middleware yetib bormaydi — emojilarni shu yerda premiumga almashtiramiz
        for prem in (True, False):
            cap, mk = row["cap"], kb
            if prem:
                try:
                    cap, mk = (PE_BOT.html(cap), PE_BOT.markup(kb)) if PE_BOT.map else (cap, kb)
                except Exception:
                    continue
            try:
                return await iq.answer([InlineQueryResultCachedPhoto(id=f"st{row['id']}", photo_file_id=row["fid"],
                                                                     caption=cap[:1024], parse_mode="HTML", reply_markup=mk)],
                                       cache_time=0, is_personal=True)
            except Exception as e:
                log.warning("inline st (premium=%s): %s", prem, e)
        return
    if not qtxt.startswith("ah") or not AH:
        return await iq.answer([], cache_time=0, is_personal=True)
    m_ = re.match(r"^ah(\d+)(?:_(\d+))?$", qtxt)
    owner_, aid_ = (int(m_.group(1)), int(m_.group(2) or 0)) if m_ else (iq.from_user.id, 0)
    if iq.from_user.id != owner_ and not AH.q1("SELECT 1 FROM ah_acc WHERE user_id=? AND tg_id=?", owner_, iq.from_user.id):
        return await iq.answer([], cache_time=0, is_personal=True)
    c = AH.get_content(owner_, aid_)
    if not c or not c.get("btns"):
        return await iq.answer([], cache_time=0, is_personal=True)
    sig = "" if is_pro(owner_) else f"\n\n{AH.sig()}"
    kb = kb_of(c["btns"])

    def result(strip):
        ents = [MessageEntity(**e) for e in c.get("ents") or [] if not (strip and e.get("type") == "custom_emoji")] or None
        text = (c.get("text") or "") + sig
        t, fid, rid = c["type"], c.get("fid"), f"ah{owner_}_{aid_}"
        if t == "text":
            return InlineQueryResultArticle(id=rid, title="Avto xabar", reply_markup=kb, input_message_content=
                                            InputTextMessageContent(message_text=text, entities=ents, parse_mode=None))
        kw = dict(id=rid, caption=text[:1024] or None, caption_entities=ents if text else None, parse_mode=None,
                  reply_markup=kb)
        if t == "photo":
            return InlineQueryResultCachedPhoto(photo_file_id=fid, **kw)
        if t == "video":
            return InlineQueryResultCachedVideo(video_file_id=fid, title="Video", **kw)
        if t == "animation":
            return InlineQueryResultCachedMpeg4Gif(mpeg4_file_id=fid, **kw)
        if t == "audio":
            return InlineQueryResultCachedAudio(audio_file_id=fid, **kw)
        if t == "voice":
            return InlineQueryResultCachedVoice(voice_file_id=fid, title="Ovozli xabar", **kw)
        return InlineQueryResultCachedDocument(document_file_id=fid, title=c.get("name") or "Fayl", **kw)

    try:
        await iq.answer([result(False)], cache_time=0, is_personal=True)
    except Exception:
        try:
            await iq.answer([result(True)], cache_time=0, is_personal=True)
        except Exception as e:
            log.warning("inline ah: %s", e)


# ═══════════════════════ 📊 /stats — kanal statistikasi (rasm) ═══════════════════════
_st_wait = {}      # uid -> /stats yozgan vaqt (bot kanalga qo'shilsa avtomatik boshlanadi)
_st_last = {}      # kanal -> oxirgi hisobot vaqti
_st_user = defaultdict(list)
_st_busy = set()
_st_rot = [0]
_st_joins = defaultdict(int)   # (acc_id, kun) -> nechta kanalga kirdi


def stats_link():
    return f"https://t.me/{BOT_USERNAME}?startchannel=true&admin=post_messages+invite_users+promote_members"


async def my_channels(uid):
    """Foydalanuvchi admin bo'lgan kanallar — bazadan, tez."""
    gids = await my_groups(uid)
    if not gids:
        return []
    marks = ",".join("?" * len(gids))
    return q(f"SELECT chat_id, title FROM groups WHERE chat_id IN ({marks}) AND type='channel' ORDER BY added DESC LIMIT 8", *gids)


@dp.message(F.chat.type == ChatType.PRIVATE, Command("stats"))
async def cmd_stats(msg: Message, command: CommandObject = None):
    uid = msg.from_user.id
    _ask.pop(uid, None)
    refs = ch_refs(command.args if command else "")
    if len(refs) >= 2:
        return bg(run_vs(uid, *refs[:3]))
    _st_wait[uid] = time.time()
    y = datetime.now(TZ).year
    rows = [[btn(f"📊 {g['title']}", "primary", callback_data=f"cst:{g['chat_id']}")] for g in await my_channels(uid)]
    rows.append([btn("➕ Kanalga admin qilish", "success", url=stats_link())])
    rows.append([btn("⚖️ Kanallarni solishtirish (2–3 ta)", callback_data="stvs")])
    await msg.answer(f"📊 <b>Kanal statistikasi</b>\n\nKanalingizning 01.01.{y} dan bugungacha bo'lgan statistikasini "
                     "chiroyli rasm qilib beraman.\n\n1️⃣ Botni kanalingizga admin qiling — pastdagi tugma\n"
                     "2️⃣ Kanalni tanlang — 1 daqiqada hisobot tayyor\n\n"
                     "🔒 Tekshiruv uchun texnik akkauntimiz kanalga vaqtincha qo'shiladi va tugagach o'zi chiqib ketadi.",
                     reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@dp.callback_query(F.data == "cstl")
async def stats_list(cb: CallbackQuery):
    await cb.answer()
    await cmd_stats(cb.message.model_copy(update={"from_user": cb.from_user}))


@dp.callback_query(F.data.startswith("cst:"))
async def stats_button(cb: CallbackQuery):
    cid = int(cb.data.split(":")[1])
    try:
        m = await bot.get_chat_member(cid, cb.from_user.id)
        ok = m.status in (ChatMemberStatus.CREATOR, ChatMemberStatus.ADMINISTRATOR)
    except Exception:
        ok = False
    if not ok:
        return await cb.answer("⛔ Siz bu kanalda admin emassiz.", show_alert=True)
    await cb.answer()
    bg(run_stats(cb.from_user.id, cid))


def helper_accs():
    """🤖 Ega panelidan qo'shilgan yordamchi akkauntlar (kuniga 40 tadan ko'p joyga kirmaydi)."""
    if not AH or not AH.enabled or UB is None:
        return []
    day = today()
    return [a for a in AH.accs(UB.HELPER, alive=True) if a["status"] == "ok" and _st_joins[(a["id"], day)] < 40]


def helper_next(skip=()):
    """Yordamchilardan navbatdagisi — 1 ta bo'lsa ham, 10 ta bo'lsa ham navbat bilan."""
    accs = [a for a in sorted(helper_accs(), key=lambda a: a["id"]) if a["id"] not in skip]
    if not accs:
        return None
    nxt = next((a for a in accs if a["id"] > _hlp_rot[0]), accs[0])     # oxirgisidan keyingisi, oxirida — boshidan
    _hlp_rot[0] = nxt["id"]
    return nxt


_hlp_rot = [0]


def _stats_acc():
    """/stats uchun: avval yordamchi akkauntlar; ular yo'q bo'lsa — eski usulda egasining akkauntlari."""
    if not AH or not AH.enabled:
        return None
    h = helper_next()
    if h:
        return h
    day = today()
    accs = [a for a in AH.accs(OWNER_ID, alive=True) if a["status"] == "ok" and _st_joins[(a["id"], day)] < 40]
    if not accs:
        return None
    _st_rot[0] += 1
    return accs[_st_rot[0] % len(accs)]


THEME_BTN = (("dark", "🌑 To'q"), ("light", "☀️ Och"), ("blue", "🌊 Ko'k"))


def cmp_line(r):
    """📈 Oxirgi 30 kun: oldingi 30 kunga nisbatan o'zgarish."""
    cv = chstats.cmp_vals(r)
    parts = [(e, chstats.pct_s(cv.get(k))) for e, k in (("👁", "views"), ("📝", "posts"), ("❤️", "react"), ("👥", "subs"))]
    parts = [f"{e} {p}" for e, p in parts if p]
    return ("\n📈 Oxirgi 30 kun: " + " · ".join(parts)) if parts else ""


_vs_busy = set()
_UN = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,31}$")


def ch_refs(text):
    """«@kanal1 @kanal2», «t.me/kanal1 kanal2» → ["kanal1", "kanal2"]."""
    out = []
    for w in re.split(r"[\s,;]+", text or ""):
        w = re.sub(r"^(https?://)?(www\.)?(t|telegram)\.me/", "", w.strip()).lstrip("@").split("/")[0].split("?")[0]
        if _UN.match(w) and w.lower() not in [x.lower() for x in out]:
            out.append(w)
    return out


VS_HELP = ("⚖️ <b>Kanallarni solishtirish</b>\n\n2 yoki 3 ta ochiq kanal username'ini bitta xabarda yuboring 👇\n\n"
           "Masalan: <code>@kanal1 @kanal2 @kanal3</code>\n\n"
           "• Istalgan ochiq kanal bo'ladi — admin bo'lishingiz shart emas\n"
           "• Yopiq kanallar solishtirilmaydi\n"
           "• Tezroq: <code>/stats @kanal1 @kanal2 @kanal3</code>")


@dp.callback_query(F.data == "stvs")
async def stats_vs_btn(cb: CallbackQuery):
    await cb.answer()
    ask_set(cb.from_user.id, k="stvs")
    await bot.send_message(cb.from_user.id, VS_HELP, reply_markup=cancel_kb())


async def _vs_one(cl, un, since):
    """Bitta ochiq kanal: ma'lumot, statistika, rasm."""
    from telethon import functions as TF, types as TT
    try:
        ent = await cl.get_entity(un)
    except Exception:
        raise LookupError(f"@{un} topilmadi")
    if not isinstance(ent, TT.Channel) or not ent.broadcast:
        raise LookupError(f"@{un} — kanal emas")
    full = await cl(TF.channels.GetFullChannelRequest(ent))
    subs = full.full_chat.participants_count or 0
    r = await chstats.collect(cl, ent, since, TZ, False)
    try:
        logo = await cl.download_profile_photo(ent, file=bytes)
    except Exception:
        logo = None
    info = {"title": ent.title or un, "username": ent.username or un, "subs": subs, "subs_delta": None,
            "from": datetime.fromtimestamp(since, TZ).strftime("%d.%m.%Y"), "to": datetime.now(TZ).strftime("%d.%m.%Y"),
            "days": max(1, int((time.time() - since) // 86400))}
    return info, r, logo


async def run_vs(uid, *uns):
    uns = uns[:3]
    u1, u2 = uns[0], uns[1]
    if uid in _vs_busy:
        return await bot.send_message(uid, "⏳ Oldingi solishtirish hali tugamadi, biroz kuting.")
    _st_user[uid] = [t for t in _st_user[uid] if time.time() - t < 86400]
    if len(_st_user[uid]) + len(uns) > 5 and uid != OWNER_ID:   # har kanal = 1 ta hisobot
        return await bot.send_message(uid, "⏳ Bugungi hisobotlar limiti tugadi (kuniga 5 ta). Ertaga urinib ko'ring.")
    acc = _stats_acc()
    if not acc:
        bg(report_error("📊 /stats: texnik akkaunt yo'q — Avto xabar → Akkaunt bo'limida akkaunt ulang"))
        return await bot.send_message(uid, "😔 Statistika vaqtincha ishlamayapti. Birozdan keyin urinib ko'ring.")
    _vs_busy.add(uid)
    prog = await bot.send_message(uid, "⏳ <b>Kanallar solishtirilmoqda…</b>\n" + ", ".join("@" + x for x in uns)
                                  + " — 1–2 daqiqa.")
    try:
        cl = await AH.client(acc)
        if not cl:
            raise RuntimeError("akkaunt ulanmadi")
        since = datetime(datetime.now(TZ).year, 1, 1, tzinfo=TZ).timestamp()
        ia, ra, la = await _vs_one(cl, u1, since)
        ib, rb, lb = await _vs_one(cl, u2, since)
        _st_user[uid] += [time.time()] * len(uns)
        pr = q1("SELECT theme FROM st_pref WHERE uid=?", uid)
        theme = pr["theme"] if pr else "dark"
        if len(uns) == 3:
            return await vs3_send(uid, prog, [(ia, ra, la), (ib, rb, lb), await _vs_one(cl, uns[2], since)])
        png = await asyncio.to_thread(chstats.render_vs, ia, ra, ib, rb, user_lang(uid), BOT_USERNAME, la, lb, theme)
        ma, mb = chstats.vs_metrics(ia, ra), chstats.vs_metrics(ib, rb)
        wa, wb, tot = chstats.vs_score(ma, mb)
        val = {k: (x, y) for (k, _, x), (_, _, y) in zip(ma, mb)}
        verdict = (f"🤝 Teng natija — {wa} : {wb}" if wa == wb else
                   f"🏆 @{(ia if wa > wb else ib)['username']} — {max(wa, wb)} / {tot} ko'rsatkichda oldinda")
        cap = (f"⚖️ <b>{html.escape(ia['title'])}</b> vs <b>{html.escape(ib['title'])}</b>\n🗓 {ia['from']} — {ia['to']}\n\n"
               f"👥 Obunachilar: <b>{val['subs'][0]}</b> — <b>{val['subs'][1]}</b>\n"
               f"👁 O'rtacha ko'rish: <b>{val['avg'][0]}</b> — <b>{val['avg'][1]}</b>\n"
               f"🔥 Faollik (ER): <b>{val['er'][0]}</b> — <b>{val['er'][1]}</b>\n"
               f"📝 Postlar: <b>{val['posts'][0]}</b> — <b>{val['posts'][1]}</b>\n\n{verdict}"
               f"\n\n🛡 @{BOT_USERNAME} — guruh va kanallaringiz uchun bot")
        await share_send(uid, png, "solishtirish.png", cap, 0, [[btn("⚖️ Boshqa kanallar", callback_data="stvs"),
                                                                btn("📊 Statistika", callback_data="cstl")]])
        try:
            await prog.delete()
        except Exception:
            pass
    except LookupError as e:
        await prog.edit_text(f"😕 {html.escape(str(e))}.\n\nFaqat <b>ochiq kanal</b> username'ini yuboring, masalan "
                             f"<code>@kanal1 @kanal2 @kanal3</code>", reply_markup=InlineKeyboardMarkup(
                                 inline_keyboard=[[btn("⚖️ Qayta urinish", callback_data="stvs")]]))
    except Exception as e:
        log.warning("stats vs %s: %r", uns, e)
        if "Flood" in type(e).__name__ and acc:
            AH.ex("UPDATE ah_acc SET status='limited', until=? WHERE id=?", time.time() + 6 * 3600, acc["id"])
        try:
            await prog.edit_text("😔 Solishtirib bo'lmadi. Birozdan keyin qaytadan urinib ko'ring.")
        except Exception:
            pass
    finally:
        _vs_busy.discard(uid)


async def share_send(chat_id, png, fname, cap, cid, rows, reply_to=None, uid=0, kind="vs"):
    """Rasmni «📤 Ulashish» tugmasi bilan yuboradi; ulashish uchun st_share ga yoziladi (uid=0 — istalgan odam ulasha oladi)."""
    tok = secrets.token_urlsafe(6)
    kb = InlineKeyboardMarkup(inline_keyboard=[[btn("📤 Ulashish", "primary", switch_inline_query=f"st {tok}")]] + rows)
    try:
        m = await bot.send_photo(chat_id, BufferedInputFile(png, fname), caption=cap[:1024], reply_markup=kb,
                                 reply_to_message_id=reply_to)
    except Exception:
        m = await bot.send_photo(chat_id, BufferedInputFile(png, fname), caption=cap[:1024], reply_markup=kb)
    ex("INSERT OR REPLACE INTO st_share(id, uid, fid, cap, at, cid, data, theme) VALUES(?,?,?,?,?,?,?,?)",
       tok, uid, m.photo[-1].file_id, cap[:1024], time.time(), cid, json.dumps({"k": kind}), "")
    return m


async def vs3_send(uid, prog, items):
    """⚖️ 3 ta kanal: rasm + qisqa matn + ulashish."""
    png = await asyncio.to_thread(chstats.render_vs3, items, user_lang(uid), BOT_USERNAME)
    ms = [chstats.vs_metrics(i, r) for i, r, _ in items]
    score, _w = chstats.vs_score_n(ms)
    best = max(score)
    lead = score.index(best) if score.count(best) == 1 else None
    val = [{k: s_ for k, _, s_ in m} for m in ms]
    e = html.escape
    nm = [("@" + i["username"]) if i.get("username") else e(i["title"]) for i, _, _ in items]
    line = lambda ic, lab, k: f"{ic} {lab}: " + " — ".join(f"<b>{v[k]}</b>" for v in val)
    verdict = (f"🏆 {nm[lead]} — {best} / {len(ms[0])} ko'rsatkichda oldinda" if lead is not None else
               "🤝 Teng natija — " + " : ".join(map(str, score)))
    cap = (f"⚖️ <b>{' vs '.join(e(i['title']) for i, _, _ in items)}</b>\n🗓 {items[0][0]['from']} — {items[0][0]['to']}\n\n"
           + "\n".join([line("👥", "Obunachilar", "subs"), line("👁", "O'rtacha ko'rish", "avg"),
                        line("🔥", "Faollik (ER)", "er"), line("📝", "Postlar", "posts")])
           + f"\n\n{verdict}\n\n🛡 @{BOT_USERNAME} — guruh va kanallaringiz uchun bot")
    await share_send(uid, png, "solishtirish.png", cap, 0, [[btn("⚖️ Boshqa kanallar", callback_data="stvs"),
                                                            btn("📊 Statistika", callback_data="cstl")]])
    try:
        await prog.delete()
    except Exception:
        pass


def stats_kb(cid, tok, theme):
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn(("✓ " if k == theme else "") + n, callback_data=f"sth:{tok}:{k}") for k, n in THEME_BTN],
        [btn("🔄 Yangilash", callback_data=f"cst:{cid}"), btn("📊 Boshqa kanal", callback_data="cstl")],
        [btn("📤 Ulashish", "primary", switch_inline_query=f"st {tok}")]])


@dp.callback_query(F.data.startswith("sth:"))
async def stats_theme(cb: CallbackQuery):
    _, tok, theme = cb.data.split(":", 2)
    row = q1("SELECT * FROM st_share WHERE id=?", tok)
    if not row or row["uid"] != cb.from_user.id or theme not in chstats.THEMES:
        return await cb.answer("⏳ Hisobot eskirgan — /stats ni qayta yuboring", show_alert=True)
    ex("INSERT OR REPLACE INTO st_pref VALUES(?,?)", cb.from_user.id, theme)
    if row["theme"] == theme:
        return await cb.answer()
    await cb.answer("🎨")
    try:
        dt = json.loads(row["data"])
        png = await asyncio.to_thread(chstats.render, dt["info"], dt["r"], user_lang(cb.from_user.id), BOT_USERNAME,
                                      await chat_photo(row["cid"], True), theme)
        m = await cb.message.edit_media(InputMediaPhoto(media=BufferedInputFile(png, "statistika.png"),
                                                        caption=row["cap"], parse_mode="HTML"),
                                        reply_markup=stats_kb(row["cid"], tok, theme))
        fid = m.photo[-1].file_id if isinstance(m, Message) and m.photo else row["fid"]
        ex("UPDATE st_share SET theme=?, fid=? WHERE id=?", theme, fid, tok)
    except Exception as e:
        log.warning("stats theme: %r", e)


async def stats_custom_emoji(r):
    """Premium (custom) emoji reaksiyalar rasmini va asl emojisini olib keladi."""
    import base64
    r["rx_img"], r["rx_emo"] = {}, {}
    ids = [k[3:] for k, _ in sorted(r["rx"].items(), key=lambda kv: -kv[1])[:5] if k.startswith("ce:")]
    if not ids:
        return
    try:
        sts = await bot.get_custom_emoji_stickers(ids)
    except Exception as e:
        log.info("custom emoji: %s", e)
        return
    for st in sts:
        key = f"ce:{st.custom_emoji_id}"
        r["rx_emo"][key] = st.emoji or "⭐"
        f = st if not (st.is_animated or st.is_video) else st.thumbnail
        if not f:
            continue
        try:
            buf = await bot.download(f.file_id)
            r["rx_img"][key] = base64.b64encode(buf.getvalue()).decode()
        except Exception as e:
            log.info("custom emoji yuklanmadi: %s", e)


def rx_html(r, key):
    if not key.startswith("ce:"):
        return key
    base = html.escape((r.get("rx_emo") or {}).get(key) or "⭐")
    return f'<tg-emoji emoji-id="{key[3:]}">{base}</tg-emoji>'


async def run_stats(uid, cid):
    if cid in _st_busy:
        return await bot.send_message(uid, "⏳ Bu kanal hozir tekshirilmoqda, biroz kuting.")
    _st_user[uid] = [t for t in _st_user[uid] if time.time() - t < 86400]
    if len(_st_user[uid]) >= 5 and uid != OWNER_ID:
        return await bot.send_message(uid, "⏳ Bir kunda 5 tadan ko'p hisobot olib bo'lmaydi. Ertaga urinib ko'ring.")
    acc = _stats_acc()
    if not acc:
        bg(report_error("📊 /stats: texnik akkaunt yo'q — Avto xabar → Akkaunt bo'limida akkaunt ulang"))
        return await bot.send_message(uid, "😔 Statistika vaqtincha ishlamayapti. Birozdan keyin urinib ko'ring.")
    _st_busy.add(cid)
    _st_user[uid].append(time.time())
    from telethon import functions as TF
    prog = await bot.send_message(uid, "⏳ <b>Kanal tekshirilmoqda…</b>\nPostlar soniga qarab 10 soniyadan 1 daqiqagacha.")
    cl = entity = None
    joined = False
    try:
        ch = await bot.get_chat(cid)
        subs = await bot.get_chat_member_count(cid)
        cl = await AH.client(acc)
        if not cl:
            raise RuntimeError("akkaunt ulanmadi")
        me = await cl.get_me()
        bm = await bot.get_chat_member(cid, BOT_ID)
        can_promote = bool(getattr(bm, "can_promote_members", False))
        if ch.username:
            entity = await cl.get_entity(ch.username)
            if can_promote:
                await cl(TF.channels.JoinChannelRequest(entity))
                joined = True
        else:
            if not getattr(bm, "can_invite_users", False):
                raise PermissionError("invite")
            link = await bot.create_chat_invite_link(cid, member_limit=1, expire_date=int(time.time()) + 600)
            res = await cl(TF.messages.ImportChatInviteRequest(link.invite_link.rsplit("+", 1)[-1].rsplit("/", 1)[-1]))
            entity = res.chats[0]
            joined = True
        if joined:
            _st_joins[(acc["id"], today())] += 1
        promoted = False
        if can_promote and joined:
            try:
                await bot.promote_chat_member(cid, me.id, can_manage_chat=True)
                promoted = True
                await asyncio.sleep(1)
            except Exception as e:
                log.info("stats promote: %s", e)
        since = datetime(datetime.now(TZ).year, 1, 1, tzinfo=TZ).timestamp()
        r = await chstats.collect(cl, entity, since, TZ, promoted)
        await stats_custom_emoji(r)
        gr = r.get("growth") or []
        info = {"title": ch.title or "", "username": ch.username, "subs": subs,
                "subs_delta": (gr[-1][1] - gr[0][1]) if len(gr) > 1 else None,
                "from": datetime.fromtimestamp(since, TZ).strftime("%d.%m.%Y"), "to": datetime.now(TZ).strftime("%d.%m.%Y"),
                "days": max(1, int((time.time() - since) // 86400))}
        lang = user_lang(uid)
        pr = q1("SELECT theme FROM st_pref WHERE uid=?", uid)
        theme = pr["theme"] if pr else "dark"
        png = await asyncio.to_thread(chstats.render, info, r, lang, BOT_USERNAME, await chat_photo(cid, True), theme)
        lvn = chstats.TXT["uz"]["lv"][chstats.level(info, r)]
        rx = sorted(r["rx"].items(), key=lambda kv: -kv[1])
        top = r["top"][0] if r["top"] else None
        link = (f"https://t.me/{ch.username}/{top[1]}" if ch.username else
                f"https://t.me/c/{str(cid).replace('-100', '')}/{top[1]}") if top else None
        cap = (f"📊 <b>{html.escape(info['title'])}</b>\n🗓 {info['from']} — {info['to']}\n\n"
               f"👥 Obunachilar: <b>{subs:,}</b>"
               + (f" ({'+' if info['subs_delta'] >= 0 else ''}{info['subs_delta']:,})" if info["subs_delta"] is not None else "")
               + f"\n🏅 Daraja: <b>{lvn}</b>"
               + f"\n📝 Postlar: <b>{r['posts']:,}</b>\n👁 Ko'rishlar: <b>{r['views']:,}</b>"
               + cmp_line(r)
               + (f"\n{rx_html(r, rx[0][0])} Eng sevimli reaksiya: <b>{rx[0][1]:,}</b> marta" if rx else "")
               + (f"\n🏆 <a href=\"{link}\">Eng ko'p ko'rilgan post</a> — {top[0]:,}" if link else "")
               + f"\n\n🛡 @{BOT_USERNAME} — guruh va kanallaringiz uchun bot").replace(",", " ")
        tok = secrets.token_urlsafe(6)
        try:
            sent = await bot.send_photo(uid, BufferedInputFile(png, "statistika.png"), caption=cap[:1024],
                                        reply_markup=stats_kb(cid, tok, theme))
        except Exception:                       # premium emoji o'tmasa — oddiy emoji bilan
            cap = re.sub(r"<tg-emoji[^>]*>(.*?)</tg-emoji>", r"\1", cap)
            sent = await bot.send_photo(uid, BufferedInputFile(png, "statistika.png"), caption=cap[:1024],
                                        reply_markup=stats_kb(cid, tok, theme))
        data = json.dumps({"info": info, "r": {k: r[k] for k in ("posts", "views", "fwd", "react", "month", "top", "rx", "rx_img", "rx_emo", "cmp") if k in r}},
                          default=str, ensure_ascii=False)
        ex("INSERT OR REPLACE INTO st_share VALUES(?,?,?,?,?,?,?,?)", tok, uid, sent.photo[-1].file_id, cap[:1024],
           time.time(), cid, data, theme)
        _st_last[cid] = time.time()
        try:
            await prog.delete()
        except Exception:
            pass
    except PermissionError:
        await prog.edit_text("❗ Yopiq kanal uchun botga <b>«Foydalanuvchi qo'shish»</b> (taklif havolasi) huquqini bering "
                             "va qaytadan urinib ko'ring.")
    except Exception as e:
        log.warning("stats %s: %r", cid, e)
        if "Flood" in type(e).__name__ and acc:
            AH.ex("UPDATE ah_acc SET status='limited', until=? WHERE id=?", time.time() + 6 * 3600, acc["id"])
        try:
            await prog.edit_text("😔 Statistikani olib bo'lmadi. Birozdan keyin qaytadan urinib ko'ring.")
        except Exception:
            pass
    finally:
        _st_busy.discard(cid)
        if joined and cl and entity is not None:
            try:
                await cl(TF.channels.LeaveChannelRequest(entity))
            except Exception:
                pass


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
    await msg.answer(start_text(msg.from_user), reply_markup=start_kb(msg.from_user.id))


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


_admsem = asyncio.Semaphore(8)


async def _adm_fetch(cid):
    async with _admsem:
        await admin_list(cid)


async def _adm_refresh(ids):
    await asyncio.gather(*[_adm_fetch(c) for c in ids], return_exceptions=True)


async def my_groups(uid):
    """Foydalanuvchi admin bo'lgan guruhlar — bazadagi adminlar ro'yxatidan (har safar Telegram'dan so'ralmaydi).
    Bot egasi ham bu yerda faqat O'ZI admin bo'lgan guruhlarni ko'radi; boshqalarniki — faqat ega panelida."""
    new = [r["chat_id"] for r in q("""SELECT chat_id FROM groups g WHERE active=1
                                      AND NOT EXISTS(SELECT 1 FROM gadm a WHERE a.chat_id=g.chat_id)""")]
    if new:                                            # hali adminlari olinmagan guruhlar — parallel olamiz
        await asyncio.gather(*[_adm_fetch(c) for c in new[:60]], return_exceptions=True)
    rows = q("""SELECT g.chat_id FROM groups g JOIN gadm a ON a.chat_id=g.chat_id
                WHERE g.active=1 AND a.user_id=? ORDER BY g.added""", uid)
    out = [r["chat_id"] for r in rows]
    stale = [c for c in out if not _admins.get(c) or time.time() - _admins[c][0] > 600]
    if stale:                                          # eskirganlarini fonda yangilaymiz
        bg(_adm_refresh(stale))
    return out


async def gadm_loop():
    """Har 20 daqiqada barcha guruhlar adminlarini sekin yangilab turadi (yangi admin tayinlansa — ko'rinadi)."""
    await asyncio.sleep(60)
    while True:
        try:
            for r in q("SELECT chat_id FROM groups WHERE active=1"):       # 🔌 bot hali guruhdami?
                try:
                    me_ = await bot.get_chat_member(r["chat_id"], BOT_ID)
                    if me_.status in (ChatMemberStatus.LEFT, ChatMemberStatus.KICKED):
                        ex("UPDATE groups SET active=0 WHERE chat_id=?", r["chat_id"])
                        continue
                except Exception as e:
                    if any(w in str(e).lower() for w in ("kicked", "not found", "not a member", "deactivated", "forbidden")):
                        ex("UPDATE groups SET active=0 WHERE chat_id=?", r["chat_id"])
                        continue
                await asyncio.sleep(0.1)
            for r in q("SELECT chat_id FROM groups WHERE active=1"):
                c = _admins.get(r["chat_id"])
                if not c or time.time() - c[0] > 900:
                    await admin_list(r["chat_id"])
                    await asyncio.sleep(0.3)
        except Exception as e:
            log.warning("gadm_loop: %r", e)
        await asyncio.sleep(1200)


def series(chat_id, field, n=30):
    rows = {r["day"]: r[field] for r in q(f"SELECT day, {field} FROM stats WHERE chat_id=? AND day>=?",
                                          chat_id, today(n - 1))}
    return [rows.get(today(n - 1 - i), 0) for i in range(n)]


LOG_TXT = {"rename": "ismini o'zgartirdi", "join": "kirdi", "leave": "chiqdi", "ban": "chiqarildi", "kick": "chiqarildi", "mute": "mute qilindi",
           "warn": "warn oldi", "unwarn": "warn olib tashlandi", "clone": "klon bo'lishi mumkin", "lock": "guruhni yopdi"}


def adm_activity(chat_id, days=30):
    """👮 Adminlar faolligi: oxirgi 30 kunda kim qancha amal bajardi."""
    rows = q(f"""SELECT adm, kind, COUNT(*) n, MAX(ts) last FROM logs WHERE chat_id=? AND adm IS NOT NULL AND ts>?
                 GROUP BY adm, kind""", chat_id, time.time() - days * 86400)
    by = {}
    for r in rows:
        a = by.setdefault(r["adm"], {"uid": r["adm"], "tot": 0, "last": 0})
        a[r["kind"]] = r["n"]
        a["tot"] += r["n"]
        a["last"] = max(a["last"], r["last"])
    out = []
    for a in sorted(by.values(), key=lambda x: -x["tot"])[:20]:
        m = q1("SELECT name, username FROM members WHERE chat_id=? AND user_id=?", chat_id, a["uid"])
        u = q1("SELECT name, username FROM users WHERE user_id=?", a["uid"]) if not m else None
        a["n"] = (m or u or {"name": None})["name"] or str(a["uid"])
        a["m"] = int((time.time() - a.pop("last")) // 60)
        a["ph"] = ph_url("u", a["uid"])
        out.append(a)
    return out


async def pending_sync(chat_id):
    """Kutayotgan zayavkalarni tekshiradi: odam allaqachon a'zo bo'lsa — «qabul qilingan», chiqarilgan bo'lsa — «rad»."""
    for r in q("SELECT user_id FROM requests WHERE chat_id=? AND status='pending' ORDER BY ts DESC LIMIT 150", chat_id):
        try:
            m = await bot.get_chat_member(chat_id, r["user_id"])
        except Exception:
            continue
        if _in(m):
            ex("UPDATE requests SET status='yes' WHERE chat_id=? AND user_id=?", chat_id, r["user_id"])
        elif m.status == ChatMemberStatus.KICKED:
            ex("UPDATE requests SET status='no' WHERE chat_id=? AND user_id=?", chat_id, r["user_id"])
        await asyncio.sleep(0.05)


async def group_view(chat_id, uid=None):
    g = get_group(chat_id)
    c = cfg(chat_id)
    k = json.loads(g["cnt"] or "{}")
    d = {f: series(chat_id, f) for f in ("members", "joins", "spam", "sub")}
    jt = q1("SELECT COUNT(*) n FROM requests WHERE chat_id=?", chat_id)["n"]
    if once(("psync", chat_id), 600):
        bg(pending_sync(chat_id))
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
        flist.append({**x, "n": k.get("sub", {}).get(x["id"], 0), "got": f_got(chat_id, x, k), "st": f_state(chat_id, x, k),
                      "until": (x.get("until") or 0) * 1000, "ok": await bot_admin_in(x["id"])})
    now = time.time()
    return {
        "id": chat_id, "name": g["title"], "type": g["type"], "mem": await member_count(chat_id), "uname": g["username"],
        "ph": ph_url("c", chat_id),
        "spam": c["spam"], "words": c["words"], "allow": c.get("allow") or [], "fake": {**c["fake"], "dead": k.get("dead", 0)},
        "captcha": c["captcha"], "imp": c.get("imp", True), "alert": c.get("alert", True),
        "namew": c.get("namew") or {"on": True, "show": "group"},
        "jlog": c.get("jlog", ""), "wstat": c.get("wstat") or {"on": False, "ch": ""},
        "appeals": [{"id": r["id"], "n": (q1("SELECT name FROM members WHERE chat_id=? AND user_id=?", chat_id, r["user_id"]) or {"name": "?"})["name"],
                     "kind": r["kind"], "text": r["text"], "m": int((time.time() - r["ts"]) // 60)}
                    for r in q("SELECT * FROM appeals WHERE chat_id=? AND status='wait' ORDER BY ts DESC LIMIT 20", chat_id)],
        "imp_names": c.get("imp_names", []), "clones": k.get("clones", 0), "hidden_n": k.get("hidden", 0),
        "clone_log": [{"n": r["name"] or "?", "note": r["note"] or "", "m": int((time.time() - r["ts"]) // 60)}
                      for r in q("SELECT * FROM logs WHERE chat_id=? AND kind='clone' ORDER BY ts DESC LIMIT 20", chat_id)],
        "force": {"on": c["force"]["on"], "test": c["force"].get("test", False), "list": flist, "wait": wait,
                  "d7": d["sub"][-7:],
                  "del": k.get("fdel", 0)},
        "add": c["add"], "top": [{"n": r["name"], "v": r["adds"]} for r in top],
        "active": [{"n": r["name"] or "?", "u": r["username"], "v": r["cnt"]} for r in act],
        "prem": {"n": prem_n, "seen": seen_n, "scan": k.get("pscan"), "list": [{"n": r["name"], "u": r["username"],
                                                        "m": int((now - (r["seen"] or now)) // 60)} for r in prem]},
        "log": [{"k": r["kind"], "t": LOG_TXT.get(r["kind"], r["kind"]), "n": r["name"] or "?", "note": r["note"] or "",
                 "m": int((now - r["ts"]) // 60)} for r in logs],
        "join": {**c["join"], "today": d["joins"][-1], "week": sum(d["joins"][-7:]), "total": jt,
                 **({"dm": {"on": (c["join"].get("dm") or {}).get("on", True), "c": c_view((c["join"].get("dm") or {}).get("c")),
                            "g": c_view(sget("jdm_c"))},
                     "dm_n": k.get("jdm", 0), "st_n": k.get("jst", 0)} if uid == OWNER_ID else {"dm": None}),
                 "pending": [{"uid": r["user_id"], "n": r["name"], "u": r["username"], "ph": ph_url("u", r["user_id"]),
                              "m": int((now - r["ts"]) // 60), "photo": bool(r["photo"]), "acc": r["acc"],
                              "ok": bool(r["ok"]), "q": r["qstate"]} for r in pend]},
        "wel": c["wel"], "rules": c["rules"], "svc": c["svc"],
        "warn": c["warn"], "flood": c["flood"], "night": c["night"],
        "rights": await my_rights(chat_id, uid) if uid else {"restrict": True, "info": True},
        "adm_act": adm_activity(chat_id),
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


def ah_with_ph(st):
    for x in st.get("groups") or []:
        if isinstance(x, dict) and x.get("id"):
            x["ph"] = ph_url("c", x["id"])
    return st


def health():
    """🩺 Bot holati: ish vaqti, 24 soatdagi xatolar, baza hajmi, Web App ochilishlari."""
    now = time.time()
    try:
        size = DB_PATH.stat().st_size
    except Exception:
        size = 0
    return {"up": int(now - START_TS), "err": sum(1 for t in _err_ts if now - t < 86400),
            "db": size, "opens": sum(1 for t in _opens if now - t < 86400),
            "bk": (q1("SELECT v FROM settings WHERE k='last_backup'") or {"v": None})["v"]}


def news_get():
    r = q1("SELECT v FROM settings WHERE k='news'")
    return json.loads(r["v"]) if r else None


@need_auth
async def api_state(request, user, body):
    _opens.append(time.time())
    uid = user["id"]
    if not q1("SELECT 1 FROM users WHERE user_id=?", uid):
        ex("INSERT INTO users(user_id, name, username, first_seen) VALUES(?,?,?,?)", uid,
           " ".join(x for x in (user.get("first_name"), user.get("last_name")) if x), user.get("username"), time.time())
    gids = await my_groups(uid)
    groups = [await group_view(x, uid) for x in gids]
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
    chans = [{"id": "@" + g["uname"] if g.get("uname") else str(g["id"]), "n": g["name"]}
             for g in groups if g["type"] == "channel"]
    return jres({"ok": True, "groups": groups, "posts": posts, "bot": BOT_USERNAME, "emoji": PE_APP.map, "chans": chans,
                 "status": status, "volume": HAS_VOLUME, "tpl": templates(),
                 "me": {"owner": uid == OWNER_ID, "lang": user_lang(uid), "ph": ph_url("u", uid),
                        "sup_unread": q1("SELECT COUNT(*) n FROM sup_msg WHERE uid=? AND frm='a' AND useen=0", uid)["n"],
                        "sup_new": q1("SELECT COUNT(*) n FROM sup_msg WHERE frm='u' AND seen=0")["n"] if uid == OWNER_ID else 0,
                        "cat_new": q1("SELECT COUNT(*) n FROM catalog WHERE st='wait'")["n"] if uid == OWNER_ID else 0,
                        "news": news_get(), "refs": me["refs"], "refs_total": me["refs_total"],
                        "need": REF_NEED, "pro_until": (me["pro_until"] or 0) * 1000, "notif_seen": me["notif_seen"] * 1000},
                 "notifs": [{**n, "ts": n["ts"] * 1000} for n in notifs],
                 "ah": ah_with_ph(AH.state(uid)) if AH else {"enabled": False}})


async def can(uid, gid):
    if uid == OWNER_ID:
        return bool(get_group(gid))
    return uid in await admins(gid)


@need_auth
async def api_group(request, user, body):
    gid = int(body.get("gid", 0))
    if not await can(user["id"], gid):
        return jres({"ok": False, "error": "forbidden"}, 403)
    return jres({"ok": True, "group": await group_view(gid, user["id"])})


def clean_cfg(new, old):
    c = default_cfg()
    s = new.get("spam", {})
    c["spam"] = {k: bool(s.get(k, c["spam"][k])) for k in c["spam"]}
    c["words"] = [str(w).strip().lower()[:40] for w in new.get("words", []) if str(w).strip()][:200]
    c["allow"] = list(dict.fromkeys(x for x in (norm_allow(a) for a in new.get("allow", []) or []) if x))[:50]
    f = new.get("fake", {})
    c["fake"] = {k: bool(f.get(k)) for k in ("on", "nophoto", "newacc", "arabic", "premium")}
    c["fake"]["days"] = int(f.get("days")) if str(f.get("days")) in ("3", "7", "30") else 7
    c["fake"]["act"] = f.get("act") if f.get("act") in ("kick", "text") else "kick"
    w = new.get("warn", {})
    c["warn"] = {"max": int(w.get("max")) if str(w.get("max")) in ("2", "3", "4", "5") else 3,
                 "act": w.get("act") if w.get("act") in ("mute1d", "mute7d", "kick", "ban") else "mute1d",
                 "exp": int(w.get("exp")) if str(w.get("exp")) in ("0", "7", "30") else 0}
    fl = new.get("flood", {})
    c["flood"] = {"n": int(fl.get("n")) if str(fl.get("n")) in ("5", "8", "10", "15") else 6,
                  "m": int(fl.get("m")) if str(fl.get("m")) in ("5", "10", "30", "60") else 10}
    nt = new.get("night", {})
    hr = lambda v, d: int(v) if str(v).isdigit() and 0 <= int(v) <= 23 else d
    c["night"] = {"on": bool(nt.get("on")), "from": hr(nt.get("from"), 23), "to": hr(nt.get("to"), 7)}
    if c["night"]["from"] == c["night"]["to"]:
        c["night"]["on"] = False
    c["captcha"] = {"on": bool(new.get("captcha", {}).get("on"))}
    c["imp"] = bool(new.get("imp", True))
    c["alert"] = bool(new.get("alert", True))
    def _ch(v):
        v = str(v or "").strip()
        return v if re.fullmatch(r"@[A-Za-z0-9_]{4,32}|-100\d{5,}", v) else ""
    c["jlog"] = _ch(new.get("jlog"))
    ws_ = new.get("wstat") or {}
    c["wstat"] = {"on": bool(ws_.get("on")) and bool(_ch(ws_.get("ch"))), "ch": _ch(ws_.get("ch"))}
    nw_ = new.get("namew") or {}
    c["namew"] = {"on": bool(nw_.get("on", True)), "show": "admins" if nw_.get("show") == "admins" else "group"}
    fo = new.get("force", {})
    lst = []
    old_links = {x["id"]: x.get("link") for x in (old.get("force") or {}).get("list", [])}
    old_items = {x["id"]: x for x in (old.get("force") or {}).get("list", [])}
    for x in fo.get("list", [])[:10]:
        i = str(x.get("id", "")).strip()
        if re.fullmatch(r"https?://t\.me/[A-Za-z0-9_]{4,32}/?", i):
            i = "@" + i.rstrip("/").rsplit("/", 1)[1]
        item = {"t": "guruh" if x.get("t") == "guruh" else "kanal", "id": i}
        try:                                                    # ⏳ muddat (unix soniya) va 🎯 obunachi maqsadi
            gl = max(0, min(10 ** 7, int(x.get("goal") or 0)))
            un = int(x.get("until") or 0)
            un = un if un > 0 else 0
        except (TypeError, ValueError):
            gl, un = 0, 0
        item.update(goal=gl, until=un)
        ox = old_items.get(i)
        if ox and ox.get("goal", 0) == gl and ox.get("until", 0) == un:     # o'zgarmagan — hisob va holat saqlanadi
            for kk in ("n0", "done"):
                if kk in ox:
                    item[kk] = ox[kk]
        if re.fullmatch(r"@[A-Za-z0-9_]{4,32}", i):
            lst.append(item)
        elif re.fullmatch(r"-100\d{5,}", i):          # yopiq kanal/guruh — bot o'zi taklif havolasi yaratadi
            item["nm"] = str(x.get("nm", ""))[:60]
            item["link"] = old_links.get(i) or (str(x.get("link")) if str(x.get("link", "")).startswith("https://t.me/") else None)
            lst.append(item)
    seen = set()
    lst = [x for x in lst if not (x["id"] in seen or seen.add(x["id"]))]
    c["force"] = {"on": bool(fo.get("on")) and bool(lst), "list": lst, "test": bool(fo.get("test"))}   # kanalsiz yoqilmaydi
    c["imp_names"] = [str(x).strip()[:60] for x in new.get("imp_names", []) if str(x).strip()][:20]
    c["imp_ok"] = list(old.get("imp_ok") or [])
    c["mods"] = [int(x) for x in (old.get("mods") or []) if str(x).lstrip("-").isdigit()][:30]   # faqat /mod buyrug'i bilan
    c["lang"] = old.get("lang", "uz")
    a = new.get("add", {})
    c["add"] = {"on": bool(a.get("on")), "need": max(1, min(20, int(a.get("need") or 3)))}
    j = new.get("join", {})
    d = int(j.get("delay") or 0)
    c["join"] = {"auto": bool(j.get("auto")),
                 "mode": j.get("mode") if j.get("mode") in ("all", "check", "manual", "quiz", "start") else "check",
                 "delay": d if d in (0, 1, 5, 60) else 0,
                 # 💌 xabarning o'zi faqat bot orqali o'zgaradi — bu yerda faqat yoqish/o'chirish
                 "dm": {"on": bool((j.get("dm") or {}).get("on", True)), "c": ((old.get("join") or {}).get("dm") or {}).get("c")}}
    c["wel"] = {"on": bool(new.get("wel", {}).get("on"))}
    c["rules"] = old.get("rules", c["rules"])          # qoidalar faqat bot orqali o'zgaradi
    c["rules_ts"] = old.get("rules_ts", 0)
    c["svc"] = bool(new.get("svc"))
    return c


RIGHT_OF = {k: "can_restrict_members" for k in ("spam", "words", "fake", "captcha", "imp", "imp_names", "alert", "warn", "namew",
                                                "flood", "add", "join")}
RIGHT_OF.update({k: "can_change_info" for k in ("force", "wel", "svc", "night", "wstat")})
RIGHT_OF["jlog"] = "can_restrict_members"


async def my_rights(chat_id, uid):
    """Web App uchun: foydalanuvchining shu guruhdagi huquqlari."""
    if uid == OWNER_ID:
        return {"restrict": True, "info": True}
    return {"restrict": await has_right(chat_id, uid, "can_restrict_members"),
            "info": await has_right(chat_id, uid, "can_change_info")}


@need_auth
async def api_save(request, user, body):
    gid = int(body.get("gid", 0))
    if not await can(user["id"], gid):
        return jres({"ok": False, "error": "forbidden"}, 403)
    old_c = cfg(gid)
    old = {x["id"] for x in old_c["force"]["list"]}
    c = clean_cfg(body.get("cfg", {}), old_c)
    if user["id"] != OWNER_ID:                 # 🤫 zayavka xabari sozlamalari faqat bot egasida
        c["join"]["dm"] = old_c["join"].get("dm") or {"on": True, "c": None}
        if (c["join"]["mode"] == "start") != (old_c["join"].get("mode") == "start"):
            c["join"]["mode"] = old_c["join"].get("mode", "check")
    if user["id"] != OWNER_ID:                 # 🔒 o'zgargan bo'limlar uchun kerakli huquq bormi
        base = clean_cfg(old_c, old_c)          # bir xil ko'rinishda solishtirish (None ≈ [] va h.k.)
        need = {RIGHT_OF.get(k) for k in c if c.get(k) != base.get(k)} - {None}
        if (get_group(gid) or {"type": ""})["type"] == "channel":      # kanalda zayavka uchun «taklif qilish» huquqi
            need = {"can_invite_users" if r == "can_restrict_members" else r for r in need}
        lack = [r for r in need if not await has_right(gid, user["id"], r)]
        if lack:
            return jres({"ok": False, "error": "🔒 Buning uchun «" + "», «".join(RIGHT_NAME[r] for r in lack)
                                                + "» huquqi kerak"})
    subs_ = cnt(gid).get("sub", {})
    for x in c["force"]["list"]:
        if "n0" not in x:
            x["n0"] = subs_.get(x["id"], 0)
        if x["id"].startswith("-100") and not x.get("link"):
            try:
                x["link"] = (await bot.create_chat_invite_link(int(x["id"]), name="Yordamchi: majburiy obuna")).invite_link
            except Exception as e:
                log.info("taklif havolasi %s: %s", x["id"], e)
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
        prev = q1("SELECT owner, data FROM posts WHERE id=?", int(p.get("id") or 0))
        prev_d = json.loads(prev["data"]) if prev and prev["owner"] == uid else {}
        d = {"c": prev_d.get("c"), "txt": prev_d.get("txt", "") if not prev_d.get("c") else "",
             "btn": prev_d.get("btn", ""),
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
    if a == "lang":
        lang = body.get("lang") if body.get("lang") in i18n.LANGS else "uz"
        ex("UPDATE users SET lang=?, lang_set=1 WHERE user_id=?", lang, uid)
        if uid != OWNER_ID:
            bg(user_cmds(uid, lang))
        for gid in await my_groups(uid):              # siz boshqaradigan guruhlarga ham shu til
            if uid in await admins(gid):
                c = cfg(gid)
                c["lang"] = lang
                save_cfg(gid, c)
        return jres({"ok": True})
    if a == "notif_seen":
        ex("UPDATE users SET notif_seen=? WHERE user_id=?", time.time(), uid)
        return jres({"ok": True})
    gid = int(body.get("gid", 0))
    if not await can(uid, gid):
        return jres({"ok": False, "error": "forbidden"}, 403)
    if a in ("approve", "decline"):
        u_ = int(body.get("uid", 0))
        ok = await decide(gid, u_, a == "approve")
        if ok:
            return jres({"ok": True})
        st_ = (q1("SELECT status FROM requests WHERE chat_id=? AND user_id=?", gid, u_) or {"status": "gone"})["status"]
        return jres({"ok": False, "gone": True, "st": st_,
                     "error": "Allaqachon a'zo bo'lgan" if st_ == "yes" else "Bu zayavka allaqachon ko'rib chiqilgan yoki bekor qilingan"})
    if a == "jold":                                    # 📥 bot qo'shilishidan oldingi zayavkalar
        if not AH or not AH.enabled:
            return jres({"ok": False, "error": "Bu imkoniyat hozir o'chiq"})
        try:
            r = await asyncio.wait_for(AH.old_requests(uid, gid, bool(body.get("approve"))), 60)
        except asyncio.TimeoutError:
            r = {"ok": False, "error": "Telegram javob bermadi, qayta urinib ko'ring"}
        return jres(r)
    if a == "pscan":                                   # 💎 premium a'zolarni to'liq hisoblash
        if not AH or not AH.enabled:
            return jres({"ok": False, "error": "Bu imkoniyat hozir o'chiq"})
        cur_ = _pscan.get(gid)
        if cur_ and cur_.get("run"):
            return jres({"ok": True, "st": cur_})
        last_ = (cnt(gid).get("pscan") or {}).get("ts", 0) / 1000
        if uid != OWNER_ID and time.time() - last_ < 1800:
            return jres({"ok": False, "error": f"Qayta hisoblash {int((1800 - (time.time() - last_)) // 60) + 1} daqiqadan keyin mumkin"})
        if not helper_accs():
            return jres({"ok": False, "error": "Tekshiruv hozircha mavjud emas — keyinroq urinib ko'ring"
                         if uid != OWNER_ID else "👑 Ega paneli → «Yordamchi akkauntlar»dan kamida bitta akkaunt qo'shing"})
        try:
            me_ = await bot.get_chat_member(gid, BOT_ID)
            if not getattr(me_, "can_promote_members", False):
                return jres({"ok": False, "nopro": True, "error": "Botga «Admin qo'shish» huquqini bering — tekshiruv akkaunti "
                                                                 "vaqtincha admin qilinadi, shunda hamma a'zolar ko'rinadi"})
            if not get_group(gid)["username"] and not getattr(me_, "can_invite_users", False):
                return jres({"ok": False, "error": "Botga «Foydalanuvchilarni taklif qilish» huquqini ham bering"})
        except Exception as e:
            return jres({"ok": False, "error": "Bot bu yerda admin emas"})
        _pscan[gid] = {"run": True, "n": 0, "p": 0, "q": _pscan_sem.locked()}
        bg(pscan_run(uid, gid))
        return jres({"ok": True, "st": _pscan[gid]})
    if a == "pscan_st":
        return jres({"ok": True, "st": _pscan.get(gid) or {}, "scan": cnt(gid).get("pscan")})
    if a in ("jold_scan", "jold_do"):                     # 📥 eski zayavkalar
        if not AH or not AH.enabled or UB is None:
            return jres({"ok": False, "error": "Bu imkoniyat hozir o'chiq"})
        if _jold.get(gid, {}).get("run"):
            return jres({"ok": True, "st": _jold[gid]})
        if not helper_accs():
            return jres({"ok": False, "error": "👑 Ega paneli → «Yordamchi akkauntlar»dan kamida bittasini qo'shing"
                         if uid == OWNER_ID else "Bu imkoniyat hozircha mavjud emas — keyinroq urinib ko'ring"})
        err_ = await helper_rights_err(gid)
        if err_:
            return jres({"ok": False, "error": err_})
        if a == "jold_scan":
            _jold[gid] = {"run": True, "kind": "scan", "n": 0}
            bg(jold_scan_run(uid, gid))
            return jres({"ok": True, "st": _jold[gid]})
        mode = body.get("mode")
        if mode not in ("yes_all", "no_all", "yes_prem", "no_del"):
            return jres({"ok": False, "error": "mode"})
        if body.get("dm") and uid == OWNER_ID and mode in ("yes_all", "yes_prem"):     # ✉️ xabar yozib qabul qilish
            ex("INSERT OR REPLACE INTO jrjob VALUES(?,?,?,1,0,0,?,NULL)", gid, uid, mode, time.time())
            bg(jrjob_tick())
            return jres({"ok": True, "job": True})
        _jold[gid] = {"run": True, "kind": "do", "n": 0, "mode": mode}
        bg(jold_do_run(uid, gid, mode))
        return jres({"ok": True, "st": _jold[gid]})
    if a == "jold_st":
        m = q1("SELECT COUNT(*) n, COALESCE(SUM(prem),0) p, COALESCE(SUM(del),0) d FROM oldreq WHERE chat_id=?", gid)
        L = q("SELECT * FROM oldreq WHERE chat_id=? ORDER BY prem DESC, del ASC, date DESC LIMIT 60", gid)
        jb = q1("SELECT * FROM jrjob WHERE chat_id=?", gid)
        return jres({"ok": True, "st": _jold.get(gid) or {}, "scan": cnt(gid).get("jscan"),
                     "meta": {"n": m["n"], "p": m["p"], "d": m["d"]},
                     "list": [{"id": r["user_id"], "n": r["name"], "u": r["username"], "prem": bool(r["prem"]), "del": bool(r["del"]),
                               "m": int((time.time() - (r["date"] or time.time())) // 60)} for r in L],
                     "job": ({"active": bool(jb["active"]), "done": jb["done"], "sent": jb["sent"], "mode": jb["mode"],
                              "note": jb["note"], "day": HDM_DAY * len(helper_accs())} if jb and uid == OWNER_ID else None)})
    if a == "jold_stop" and uid == OWNER_ID:
        ex("UPDATE jrjob SET active=0 WHERE chat_id=?", gid)
        return jres({"ok": True})
    if a == "wstat_test":
        err = await wstat_post(gid)
        return jres({"ok": not err or err.startswith("Joylandi"), "error": err, "warn": err})
    if a == "jlog_test":
        jl = cfg(gid).get("jlog")
        if not jl:
            return jres({"ok": False, "error": "Kanal tanlanmagan"})
        try:
            await bot.send_message(jl, f"📋 <b>Jazo jurnali ulandi</b>\n<blockquote>🏠 {html.escape(get_group(gid)['title'])}\n"
                                       "Bu yerga barcha ban, mute va ogohlantirishlar yozib boriladi.</blockquote>")
            return jres({"ok": True})
        except Exception:
            return jres({"ok": False, "error": "Kanalga yozib bo'lmadi — botni kanalga admin qiling"})
    if a in ("apl_ok", "apl_no"):
        ap = q1("SELECT * FROM appeals WHERE id=? AND chat_id=?", int(body.get("id") or 0), gid)
        if not ap or ap["status"] != "wait":
            return jres({"ok": False, "error": "Topilmadi"})
        await appeal_apply(ap, a == "apl_ok", uid, user.get("first_name") or "Admin")
        return jres({"ok": True})
    if a == "jmsg_del":
        if uid != OWNER_ID:
            return jres({"ok": False, "error": "forbidden"}, 403)
        if body.get("all"):
            sset("jdm_c", None)
            return jres({"ok": True})
        c_ = cfg(gid)
        c_["join"].setdefault("dm", {"on": True})["c"] = None
        save_cfg(gid, c_)
        return jres({"ok": True})
    if a == "approve_all":
        n = gone = 0
        for r in q("SELECT user_id FROM requests WHERE chat_id=? AND status='pending'", gid):
            if await decide(gid, r["user_id"], True):
                n += 1
            else:
                gone += 1
            await asyncio.sleep(0.05)
        return jres({"ok": True, "n": n, "gone": gone})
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
               "ph": ph_url("c", r["chat_id"]),
               "added": (r["added"] or 0) * 1000} for r in q("SELECT * FROM groups ORDER BY mem DESC LIMIT 300")]
    return jres({"ok": True, "stats": {
        "users": n("SELECT COUNT(*) n FROM users"), "users_today": n("SELECT COUNT(*) n FROM users WHERE first_seen>=?", t0),
        "blocked": n("SELECT COUNT(*) n FROM users WHERE blocked=1"),
        "groups": n("SELECT COUNT(*) n FROM groups WHERE active=1 AND type='group'"),
        "channels": n("SELECT COUNT(*) n FROM groups WHERE active=1 AND type='channel'"),
        "members": q1("SELECT COALESCE(SUM(mem),0) n FROM groups WHERE active=1")["n"],
        "pro": n("SELECT COUNT(*) n FROM users WHERE pro_until>?", time.time()),
        "refs": q1("SELECT COALESCE(SUM(refs_total),0) n FROM users")["n"],
        "spam_today": q1("SELECT COALESCE(SUM(spam),0) n FROM stats WHERE day=?", today())["n"],
        "ah": AH.counts() if AH else {"acc": 0, "run": 0},
        "st_acc": len([x for x in AH.accs(OWNER_ID, alive=True) if x["status"] == "ok"]) if AH else 0,
        "hlp": len([x for x in AH.accs(UB.HELPER, alive=True) if x["status"] == "ok"]) if AH and UB else 0,
        "sup_unread": n("SELECT COUNT(*) n FROM sup_msg WHERE frm='u' AND seen=0"),
        "cat_wait": n("SELECT COUNT(*) n FROM catalog WHERE st='wait'"),
        "health": health(), "news": news_get()},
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


async def broadcast(c, target, report_to):
    """Ega xabari: bot foydalanuvchilariga yoki barcha guruhlarga (premium emoji, rasm, tugmalar bilan)."""
    global _bc_running
    _bc_running = True
    ok = bad = 0
    kb = kb_of(c.get("btns"))
    try:
        ids = [r["user_id"] for r in q("SELECT user_id FROM users WHERE blocked=0")] if target == "users" else \
              [r["chat_id"] for r in q("SELECT chat_id FROM groups WHERE active=1 AND type='group'")]
        for i, cid in enumerate(ids):
            try:
                try:
                    await send_content(cid, c, kb)
                except Exception as e1:                   # ⏳ Telegram «sekinroq» desa — kutib, bir marta qayta urinadi
                    ra = getattr(e1, "retry_after", None)
                    if not ra:
                        raise
                    await asyncio.sleep(min(int(ra) + 1, 60))
                    await send_content(cid, c, kb)
                ok += 1
            except Exception as e:
                bad += 1
                if target == "users" and "blocked" in str(e).lower():
                    ex("UPDATE users SET blocked=1 WHERE user_id=?", cid)
            await asyncio.sleep(0.05)
        await bot.send_message(report_to, f"📨 <b>Xabar yuborildi</b>\n✅ Yetib bordi: {ok}\n❌ Bormadi: {bad}"
                                          f"{chr(10) + '(botni bloklaganlar)' if target == 'users' and bad else ''}")
    finally:
        _bc_running = False


@need_auth
async def api_ask(request, user, body):
    """Web App tugmasi: bot foydalanuvchiga 'xabarni shu yerga yuboring' deb yozadi."""
    uid, k = user["id"], body.get("k")
    d = {}
    if k == "ah":
        if not AH or not AH.enabled:
            return jres({"ok": False, "error": "Avto xabar hozir o'chiq"})
        acc_, slot_ = int(body.get("acc") or 0), max(0, min(4, int(body.get("slot") or 0)))
        if acc_ and not AH.acc_row(uid, acc_):
            return jres({"ok": False, "error": "Akkaunt topilmadi"})
        d["pid"] = acc_ * 10 + slot_
    elif k == "post":
        d["pid"] = int(body.get("pid") or 0)
        if not q1("SELECT 1 FROM posts WHERE id=? AND owner=?", d["pid"], uid):
            return jres({"ok": False, "error": "Avval saqlang"})
    elif k == "bc":
        if uid != OWNER_ID:
            return jres({"ok": False, "error": "forbidden"}, 403)
        d["target"] = "groups" if body.get("target") == "groups" else "users"
        _bc_draft[uid] = {"target": d["target"]}
    elif k == "ahbtn":
        d["pid"] = int(body.get("acc") or 0) * 10 + max(0, min(4, int(body.get("slot") or 0)))
        if not AH or not AH.get_content(uid, d["pid"]):
            return jres({"ok": False, "error": "Avval xabarni botga yuboring"})
    elif k == "rules":
        d["gid"] = int(body.get("gid") or 0)
        if not await can(uid, d["gid"]):
            return jres({"ok": False, "error": "forbidden"}, 403)
        if uid != OWNER_ID and not await has_right(d["gid"], uid, "can_change_info"):
            return jres({"ok": False, "error": "Buning uchun «Guruh ma'lumotlarini o'zgartirish» huquqi kerak"})
    elif k == "jmsg":
        gid_ = int(body.get("gid") or 0)
        if uid != OWNER_ID or (gid_ and not get_group(gid_)):
            return jres({"ok": False, "error": "forbidden"}, 403)
        d["pid"] = abs(gid_)
    elif k == "sup":
        pass
    elif k == "tpl":
        if uid != OWNER_ID or body.get("key") not in TPL_LABEL:
            return jres({"ok": False, "error": "forbidden"}, 403)
        d["key"] = body["key"]
    else:
        return jres({"ok": False, "error": "unknown"}, 400)
    try:
        ok = await asyncio.wait_for(ask_start(uid, k, **d), 12)
        err = None if ok else "Noma'lum bo'lim"
    except Exception as e:
        ok, err = False, f"Bot yoza olmadi: {e!r}"[:200]
        log.warning("api_ask %s: %r", k, e)
        bg(report_error(f"📩 Botga yuborish ({k}) ishlamadi: {html.escape(repr(e))[:300]}"))
    return jres({"ok": ok, "error": err})


async def send_backup(auto=False):
    """📦 Bazaning nusxasi (siqilgan) egaga fayl bo'lib boradi. Xato bo'lsa — matnini qaytaradi."""
    import gzip
    import shutil
    from aiogram.types import FSInputFile
    raw = DATA_DIR / f"zaxira-{today()}.db"
    gz = DATA_DIR / f"zaxira-{today()}.db.gz"
    try:
        dst = sqlite3.connect(raw)
        db.backup(dst)
        dst.close()
        with open(raw, "rb") as fi, gzip.open(gz, "wb", compresslevel=6) as fo:
            shutil.copyfileobj(fi, fo)
        mb = gz.stat().st_size / 1048576
        if mb > 49:
            return f"Zaxira juda katta ({mb:.0f} MB) — Telegram 50 MB dan kattasini qabul qilmaydi"
        await bot.send_document(OWNER_ID, FSInputFile(gz), disable_notification=auto,
                                caption=f"📦 {'Kunlik ' if auto else ''}zaxira · {today()} · {mb:.1f} MB\n"
                                        f"Guruhlar, sozlamalar, Support va katalog shu faylda.")
        ex("INSERT OR REPLACE INTO settings(k, v) VALUES('last_backup', ?)", str(int(time.time())))
        return None
    except Exception as e:
        return str(e)[:200]
    finally:
        raw.unlink(missing_ok=True)
        gz.unlink(missing_ok=True)


async def backup_loop():
    """Har kuni 04:00 da (Toshkent/Samarqand vaqti) avtomatik zaxira."""
    while True:
        now = datetime.now(TZ)
        nxt = now.replace(hour=4, minute=0, second=0, microsecond=0)
        if nxt <= now:
            nxt += timedelta(days=1)
        await asyncio.sleep((nxt - now).total_seconds())
        err = await send_backup(auto=True)
        if err:
            await report_error(f"📦 Kunlik zaxira yuborilmadi: {html.escape(err)}")
        await asyncio.sleep(60)


@owner_only
async def api_owner_backup(request, user, body):
    """📦 Bazaning nusxasini egaga fayl qilib yuboradi (qo'lda)."""
    err = await send_backup()
    return jres({"ok": not err, "error": err})


@owner_only
async def api_owner_leave(request, user, body):
    gid = int(body.get("gid", 0))
    try:
        await bot.leave_chat(gid)
    except Exception:
        pass
    ex("UPDATE groups SET active=0 WHERE chat_id=?", gid)
    return jres({"ok": True})


def ph_url(kind, oid):
    """Web App uchun imzolangan rasm havolasi (/ph/c/<id>/<imzo> yoki /ph/u/<id>/<imzo>)."""
    sig = hmac.new(BOT_TOKEN.encode(), f"ph:{kind}:{oid}".encode(), hashlib.sha256).hexdigest()[:16]
    return f"/ph/{kind}/{oid}/{sig}"


async def api_photo(request):
    kind, oid, sig = request.match_info["kind"], request.match_info["oid"], request.match_info["sig"]
    try:
        oid_i = int(oid)
    except ValueError:
        return web.Response(status=404)
    if kind not in ("c", "u") or not hmac.compare_digest(ph_url(kind, oid_i).rsplit("/", 1)[1], sig):
        return web.Response(status=403)
    raw = await (chat_photo(oid_i) if kind == "c" else user_photo(oid_i))
    if not raw:
        return web.Response(status=404, headers={"Cache-Control": "max-age=600"})
    return web.Response(body=raw, content_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


async def index(request):
    return web.FileResponse(HERE / "index.html", headers={"Cache-Control": "no-cache"})


AH = None   # Avto xabar (userbot.py)


# ═══════════════════════ 🎧 Support (Web App ichida suhbat) ═══════════════════════
SUP_MAX = 2000


SUP_DIR = DATA_DIR / "sup_img"


def sup_add(uid, frm, text, img=None):
    ex("INSERT INTO sup_msg(uid, frm, text, ts, seen, useen, img) VALUES(?,?,?,?,?,?,?)",
       uid, frm, text[:SUP_MAX], time.time(), 1 if frm == "a" else 0, 1 if frm == "u" else 0, img)


def sup_img_sig(name):
    return hmac.new(BOT_TOKEN.encode(), f"supimg:{name}".encode(), hashlib.sha256).hexdigest()[:16]


def sup_save_img(data_url):
    """Web App'dan kelgan rasmni tekshirib, qayta JPEG qilib saqlaydi. Xato bo'lsa — None."""
    import base64
    from PIL import Image
    if not data_url:
        return None
    try:
        raw = base64.b64decode(str(data_url).split(",", 1)[-1], validate=False)
        if len(raw) > 1_600_000:
            return False
        im = Image.open(io.BytesIO(raw))
        im.thumbnail((1600, 1600))
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
        SUP_DIR.mkdir(parents=True, exist_ok=True)
        name = f"{int(time.time())}_{secrets.token_hex(6)}.jpg"
        im.save(SUP_DIR / name, "JPEG", quality=85)
        return name
    except Exception as e:
        log.info("support rasm: %r", e)
        return False


async def api_sup_img(request):
    name, sig = request.match_info["name"], request.match_info["sig"]
    if not re.fullmatch(r"\d+_[0-9a-f]{12}\.jpg", name) or not hmac.compare_digest(sup_img_sig(name), sig):
        return web.Response(status=403)
    f = SUP_DIR / name
    if not f.exists():
        return web.Response(status=404)
    return web.FileResponse(f, headers={"Cache-Control": "max-age=86400"})


def sup_rows(uid, after=0):
    return [{"id": r["id"], "f": r["frm"], "t": r["text"], "ts": int(r["ts"] * 1000),
             "img": f"/supimg/{r['img']}/{sup_img_sig(r['img'])}" if r["img"] else None}
            for r in q("SELECT * FROM sup_msg WHERE uid=? AND id>? ORDER BY id LIMIT 300", uid, after)]


def sup_tpl():
    r = q1("SELECT v FROM settings WHERE k='sup_tpl'")
    return json.loads(r["v"]) if r else ["Assalomu alaykum! Savolingiz uchun rahmat 🙂",
                                         "Web App → kerakli guruh → sozlamalar bo'limiga kiring.",
                                         "Muammo hal bo'ldimi? Yana savol bo'lsa yozing."]


def sup_kb(path, label):
    return InlineKeyboardMarkup(inline_keyboard=[[btn(label, "primary", web_app=WebAppInfo(url=f"{WEBAPP_URL}/?{path}"))]])


@need_auth
async def api_sup(request, user, body):
    """Foydalanuvchi tomoni: o'z suhbatini ko'rish va yozish."""
    uid, act = user["id"], body.get("act")
    if act == "count":                       # 🎧 belgisi uchun — o'qilmagan javoblar soni (o'qilgan deb belgilamaydi)
        r = {"ok": True, "n": q1("SELECT COUNT(*) n FROM sup_msg WHERE uid=? AND frm='a' AND useen=0", uid)["n"]}
        if uid == OWNER_ID:
            r["own"] = q1("SELECT COUNT(*) n FROM sup_msg WHERE frm='u' AND seen=0")["n"]
        return jres(r)
    if act == "send":
        text = str(body.get("text") or "").strip()
        if not text and not body.get("img"):
            return jres({"ok": False, "error": "Bo'sh xabar"})
        if not once(("sup_rate", uid), 1.5):
            return jres({"ok": False, "error": "Biroz sekinroq 🙂"})
        img = sup_save_img(body.get("img"))
        if img is False:
            return jres({"ok": False, "error": "Rasmni yuklab bo'lmadi"})
        sup_add(uid, "u", text, img)     # faqat Web App — botga xabar yuborilmaydi
    ex("UPDATE sup_msg SET useen=1 WHERE uid=? AND frm='a'", uid)
    return jres({"ok": True, "msgs": sup_rows(uid, int(body.get("after") or 0))})


@owner_only
async def api_owner_sup(request, user, body):
    """Ega tomoni: suhbatlar ro'yxati, bitta suhbat, javob yozish."""
    act = body.get("act")
    if act == "tpl_save":
        tpl = [str(x).strip()[:1000] for x in body.get("tpl") or [] if str(x).strip()][:30]
        ex("INSERT OR REPLACE INTO settings(k, v) VALUES('sup_tpl', ?)", json.dumps(tpl, ensure_ascii=False))
        return jres({"ok": True, "tpl": tpl})
    if act == "threads":
        rows = q("""SELECT m.uid, m.text, m.frm, m.ts,
                           (SELECT COUNT(*) FROM sup_msg x WHERE x.uid=m.uid AND x.frm='u' AND x.seen=0) unread
                    FROM sup_msg m WHERE m.id IN (SELECT MAX(id) FROM sup_msg GROUP BY uid) ORDER BY m.id DESC LIMIT 200""")
        out = []
        for r in rows:
            u = q1("SELECT name, username FROM users WHERE user_id=?", r["uid"])
            out.append({"uid": r["uid"], "n": (u["name"] if u else None) or str(r["uid"]), "u": u["username"] if u else None,
                        "t": r["text"], "f": r["frm"], "ts": int(r["ts"] * 1000), "unread": r["unread"], "ph": ph_url("u", r["uid"])})
        return jres({"ok": True, "threads": out, "tpl": sup_tpl()})
    try:
        uid = int(body.get("uid"))
    except (TypeError, ValueError):
        return jres({"ok": False, "error": "uid"}, 400)
    if act == "send":
        text = str(body.get("text") or "").strip()
        if not text and not body.get("img"):
            return jres({"ok": False, "error": "Bo'sh xabar"})
        img = sup_save_img(body.get("img"))
        if img is False:
            return jres({"ok": False, "error": "Rasmni yuklab bo'lmadi"})
        sup_add(uid, "a", text, img)     # faqat Web App — botga xabar yuborilmaydi
    ex("UPDATE sup_msg SET seen=1 WHERE uid=? AND frm='u'", uid)
    u = q1("SELECT name, username FROM users WHERE user_id=?", uid)
    return jres({"ok": True, "msgs": sup_rows(uid, int(body.get("after") or 0)), "tpl": sup_tpl(),
                 "user": {"uid": uid, "n": (u["name"] if u else None) or str(uid), "u": u["username"] if u else None,
                          "ph": ph_url("u", uid)}})


# ═══════════════════════ 🗂 Guruhlar katalogi ═══════════════════════
CATS = ["Ta'lim", "IT va texnologiya", "Biznes", "Savdo va e'lonlar", "Yangiliklar", "Muloqot", "Sport", "O'yinlar",
        "Din", "Sog'liq", "Hudud", "Boshqa"]


def cat_level(chat_id):
    """Faollik: oxirgi 2 haftadagi xabarlar soni bo'yicha."""
    wk = [week_key(), week_key(1)]
    n_ = q1("SELECT COALESCE(SUM(cnt),0) n FROM activity WHERE chat_id=? AND week IN (?,?)", chat_id, *wk)["n"]
    return n_, ("🔥 Juda faol" if n_ >= 1000 else "⚡ Faol" if n_ >= 200 else "🙂 O'rtacha" if n_ >= 30 else "😴 Sokin")


def cat_view(r, full=False, mine=False):
    v = {"id": r["chat_id"], "name": r["title"], "mem": r["mem"] or 0, "type": r["type"], "cat": r["cat"],
         "d": r["descr"], "link": r["clink"] or r["link"], "ph": ph_url("c", r["chat_id"]),
         "added": int(r["added"] * 1000), "ver": bool(r["ver"]), "st": r["st"] or "ok"}
    if mine:
        v["joins"] = r["joins"] or 0
    if full:
        msgs, lvl = cat_level(r["chat_id"])
        v.update({"grow": sum(series(r["chat_id"], "members", 30)), "msgs": msgs, "lvl": lvl,
                  "rules": (cfg(r["chat_id"]).get("rules") or "").strip()[:1500]})
    return v


async def cat_track_link(gid):
    """17: katalog uchun alohida taklif havolasi — kim katalogdan kelganini sanash uchun."""
    try:
        return (await bot.create_chat_invite_link(gid, name=CAT_LINK_NAME)).invite_link
    except Exception as e:
        log.info("katalog havolasi %s: %s", gid, e)
        return None


CAT_LINK_NAME = "Yordamchi: katalog"


@need_auth
async def api_cat(request, user, body):
    uid, act = user["id"], body.get("act")
    if act in ("add", "del"):
        try:
            gid = int(body.get("gid"))
        except (TypeError, ValueError):
            return jres({"ok": False, "error": "Guruh tanlanmagan"})
        if not await can(uid, gid):
            return jres({"ok": False, "error": "Faqat shu guruh adminlari qila oladi"}, 403)
        if act == "del":
            ex("DELETE FROM catalog WHERE chat_id=?", gid)
            return jres({"ok": True})
        g = q1("SELECT * FROM groups WHERE chat_id=? AND active=1", gid)
        if not g:
            return jres({"ok": False, "error": "Bot bu guruhda emas"})
        c = str(body.get("cat") or "")
        if c not in CATS:
            return jres({"ok": False, "error": "Toifani tanlang"})
        d = " ".join(str(body.get("d") or "").split())[:160]
        if len(d) < 10:
            return jres({"ok": False, "error": "Tavsif kamida 10 ta harf bo'lsin"})
        link = f"https://t.me/{g['username']}" if g["username"] else None
        if not link and body.get("join"):
            # maxfiy guruh: «Qo'shilish» tugmasi faqat guruh EGASI ruxsat bersa
            try:
                st = (await bot.get_chat_member(gid, uid)).status
            except Exception:
                st = None
            if st != ChatMemberStatus.CREATOR and uid != OWNER_ID:
                return jres({"ok": False, "error": "Maxfiy guruhda «Qo'shilish» tugmasini faqat guruh egasi yoqa oladi"})
            old = q1("SELECT link FROM catalog WHERE chat_id=?", gid)
            link = old["link"] if old and old["link"] else None
            if not link:
                try:
                    link = (await bot.create_chat_invite_link(gid, name="Yordamchi: katalog")).invite_link
                except Exception:
                    return jres({"ok": False, "error": "Botga «Havola orqali taklif qilish» huquqini bering"})
        old_row = q1("SELECT * FROM catalog WHERE chat_id=?", gid)
        clink = old_row["clink"] if old_row and old_row["clink"] else None
        if link and not clink:                  # ochiq guruh yoki egasi ruxsat bergan maxfiy guruh
            clink = await cat_track_link(gid)
        st = "ok" if uid == OWNER_ID else "wait"   # 2: hamma qo'shilgan/o'zgargan guruh egasining tasdig'idan o'tadi
        ex("""INSERT INTO catalog(chat_id, cat, descr, link, added, uid, upd, st, ver, joins, clink) VALUES(?,?,?,?,?,?,?,?,?,?,?)
              ON CONFLICT(chat_id) DO UPDATE SET cat=excluded.cat, descr=excluded.descr, link=excluded.link, uid=excluded.uid,
              upd=excluded.upd, st=excluded.st, clink=excluded.clink""",
           gid, c, d, link, time.time(), uid, time.time(), st, 0, 0, clink if link else None)
        if st == "wait":
            bg(cat_notify_owner(gid, uid, c, d, link))
        return jres({"ok": True, "st": st})
    mine = await my_groups(uid) if body.get("mine") or act == "one" else []
    if act == "one":                          # 16: guruh sahifasi
        try:
            gid = int(body.get("gid"))
        except (TypeError, ValueError):
            return jres({"ok": False, "error": "gid"})
        r = q1("""SELECT c.*, g.title, g.mem, g.type FROM catalog c JOIN groups g ON g.chat_id=c.chat_id
                  WHERE c.chat_id=? AND g.active=1""", gid)
        if not r or ((r["st"] or "ok") != "ok" and gid not in mine and uid != OWNER_ID):
            return jres({"ok": False, "error": "Topilmadi"})
        return jres({"ok": True, "item": cat_view(r, full=True, mine=gid in mine or uid == OWNER_ID)})
    rows = q("""SELECT c.*, g.title, g.mem, g.type FROM catalog c JOIN groups g ON g.chat_id=c.chat_id
                WHERE g.active=1 ORDER BY c.ver DESC, g.mem DESC LIMIT 600""")
    actm = {r_["chat_id"]: r_["n"] for r_ in q("SELECT chat_id, SUM(cnt) n FROM activity WHERE week IN (?,?) GROUP BY chat_id",
                                                 week_key(), week_key(1))}
    items = []
    for r in rows:
        if (r["st"] or "ok") == "ok" or r["chat_id"] in mine:
            v = cat_view(r, mine=r["chat_id"] in mine)
            n_ = actm.get(r["chat_id"], 0) or 0          # 🔥 faollik — saralash uchun
            v["act"] = n_
            v["lvl"] = "🔥 Juda faol" if n_ >= 1000 else "⚡ Faol" if n_ >= 200 else "🙂 O'rtacha" if n_ >= 30 else "😴 Sokin"
            items.append(v)
    return jres({"ok": True, "cats": CATS, "items": items[:500], "mine": mine})


@owner_only
async def api_owner_hlp(request, user, body):
    """🤖 Yordamchi akkauntlar: ro'yxat, qo'shish (kod → parol), o'chirish."""
    if not AH or not AH.enabled:
        return jres({"ok": False, "error": "Telethon sozlanmagan (API_ID / API_HASH)"})
    act = body.get("act")
    view = lambda: [{"id": a["id"], "name": a["name"], "phone": a["phone"], "status": a["status"],
                     "today": _st_joins[(a["id"], today())]} for a in AH.accs(UB.HELPER)]
    if act == "code":
        if len(AH.accs(UB.HELPER, alive=True)) >= UB.MAX_HELPER:
            return jres({"ok": False, "error": f"Ko'pi bilan {UB.MAX_HELPER} ta yordamchi akkaunt"})
        phone = "+" + "".join(ch for ch in str(body.get("phone", "")) if ch.isdigit())
        if len(phone) < 11:
            return jres({"ok": False, "error": "Raqam to'liq emas"})
        try:
            await AH.send_code(UB.HELPER, phone)
        except Exception as e:
            return jres({"ok": False, "error": "Kod yuborib bo'lmadi: " + type(e).__name__})
        return jres({"ok": True})
    if act == "login":
        code_ = "".join(ch for ch in str(body.get("code", "")) if ch.isdigit())
        try:
            res = await AH.sign_in(UB.HELPER, code_, str(body.get("password") or ""))
        except Exception as e:
            res = {"ok": False, "error": "Kirib bo'lmadi: " + type(e).__name__}
        res["list"] = view()
        return jres(res)
    if act == "del":
        await AH.logout(UB.HELPER, int(body.get("acc") or 0))
    return jres({"ok": True, "list": view(), "max": UB.MAX_HELPER})


@owner_only
async def api_owner_news(request, user, body):
    text = str(body.get("text") or "").strip()[:1500]
    if not text:
        ex("DELETE FROM settings WHERE k='news'")
        return jres({"ok": True, "news": None})
    n = {"id": int(time.time()), "text": text}
    ex("INSERT OR REPLACE INTO settings(k, v) VALUES('news', ?)", json.dumps(n, ensure_ascii=False))
    return jres({"ok": True, "news": n})


async def cat_notify_owner(gid, uid, cat, descr, link):
    """🗂 Katalogga yangi so'rov — bot egasiga tasdiqlash tugmalari bilan."""
    g = get_group(gid)
    u = q1("SELECT name, username FROM users WHERE user_id=?", uid)
    who = html.escape((u["name"] if u else None) or str(uid)) + (f" (@{u['username']})" if u and u["username"] else "")
    txt = (f"🗂 <b>Katalogga yangi so'rov</b>\n\n"
           f"👥 <b>{html.escape(g['title'] if g else str(gid))}</b> · {(g['mem'] if g else 0) or 0:,} a'zo\n"
           f"🏷 {html.escape(cat)}\n📝 {html.escape(descr)}\n"
           + (f"🔗 {html.escape(link)}\n" if link else "🔒 Maxfiy guruh, havolasiz\n")
           + f"👤 Qo'shdi: {who}")
    kb = InlineKeyboardMarkup(inline_keyboard=[[btn("✅ Tasdiqlash", "success", callback_data=f"cato:ok:{gid}"),
                                                btn("❌ Rad etish", "danger", callback_data=f"cato:no:{gid}")]])
    try:
        await bot.send_message(OWNER_ID, txt, reply_markup=kb, disable_web_page_preview=True)
    except Exception as e:
        log.warning("cat notify: %r", e)


@dp.callback_query(F.data.startswith("cato:"))
async def cat_owner_cb(cb: CallbackQuery):
    if cb.from_user.id != OWNER_ID:
        return await cb.answer("Faqat bot egasi uchun", show_alert=True)
    _, act, gid = cb.data.split(":")
    gid = int(gid)
    r = q1("SELECT uid FROM catalog WHERE chat_id=?", gid)
    if not r:
        await cb.answer("Bu so'rov allaqachon o'chirilgan", show_alert=True)
        return await cb.message.edit_reply_markup(reply_markup=None)
    ex("UPDATE catalog SET st=? WHERE chat_id=?", act, gid)
    await cb.answer("✅ Tasdiqlandi" if act == "ok" else "❌ Rad etildi")
    try:
        await cb.message.edit_text(cb.message.html_text + ("\n\n✅ <b>Tasdiqlandi — katalogda ko'rinadi</b>" if act == "ok"
                                                          else "\n\n❌ <b>Rad etildi</b>"), reply_markup=None,
                                   disable_web_page_preview=True)
    except Exception:
        pass
    g = get_group(gid)
    try:
        await bot.send_message(r["uid"], (f"✅ «{html.escape(g['title'] if g else '')}» guruhi katalogga qo'shildi!" if act == "ok"
                                          else f"❌ «{html.escape(g['title'] if g else '')}» guruhi katalogga qabul qilinmadi."))
    except Exception:
        pass


@owner_only
async def api_owner_cat(request, user, body):
    act = body.get("act")
    if act in ("ok", "no", "ver", "unver", "del"):
        try:
            gid = int(body.get("gid"))
        except (TypeError, ValueError):
            return jres({"ok": False, "error": "gid"})
        if act == "del":
            ex("DELETE FROM catalog WHERE chat_id=?", gid)
        elif act in ("ok", "no"):
            ex("UPDATE catalog SET st=? WHERE chat_id=?", act, gid)
        else:
            ex("UPDATE catalog SET ver=?, st='ok' WHERE chat_id=?" if act == "ver" else "UPDATE catalog SET ver=? WHERE chat_id=?",
               1 if act == "ver" else 0, gid)
    rows = q("""SELECT c.*, g.title, g.mem, g.type FROM catalog c LEFT JOIN groups g ON g.chat_id=c.chat_id
                ORDER BY CASE c.st WHEN 'wait' THEN 0 WHEN 'ok' THEN 1 ELSE 2 END, c.ver DESC, g.mem DESC LIMIT 500""")
    return jres({"ok": True, "items": [{**cat_view({**dict(r), "title": r["title"] or str(r["chat_id"])}, mine=True),
                                        "by": r["uid"]} for r in rows]})


@need_auth
async def api_rules(request, user, body):
    """Guruh qoidalari — har qanday foydalanuvchi o'qiy oladi (Web App'dagi chiroyli ko'rinish)."""
    try:
        gid = int(body.get("gid") or 0)
    except (TypeError, ValueError):
        gid = 0
    g = get_group(gid)
    if not g:
        return jres({"ok": False, "error": "Guruh topilmadi"})
    c = cfg(gid)
    edit = False
    try:
        edit = user["id"] == OWNER_ID or await has_right(gid, user["id"], "can_change_info")
    except Exception:
        pass
    return jres({"ok": True, "id": gid, "title": g["title"], "mem": g["mem"] or 0, "ph": ph_url("c", gid),
                 "uname": g["username"] or "", "rules": c["rules"].strip(), "ts": c.get("rules_ts") or 0,
                 "edit": edit})


def make_app():
    app = web.Application(client_max_size=2 * 1024 * 1024)
    app.router.add_get("/", index)
    for path, fn in (("state", api_state), ("group", api_group), ("save", api_save), ("posts", api_posts),
                     ("action", api_action), ("owner/js", api_owner_js), ("owner/state", api_owner_state),
                     ("owner/save", api_owner_save), ("ask", api_ask),
                     ("owner/leave", api_owner_leave), ("owner/backup", api_owner_backup),
                     ("sup", api_sup), ("owner/sup", api_owner_sup), ("cat", api_cat),
                     ("owner/cat", api_owner_cat), ("owner/news", api_owner_news), ("owner/hlp", api_owner_hlp), ("rules", api_rules)):
        app.router.add_post(f"/api/{path}", fn)
    if AH:
        AH.routes(app, need_auth, jres)
    app.router.add_get(r"/emoji/{eid:\d+}", lambda r: PE_APP.file_response(bot, r.match_info["eid"]))
    app.router.add_get("/health", lambda r: web.Response(text="ok"))
    app.router.add_get(r"/ph/{kind}/{oid:-?\d+}/{sig}", api_photo)
    app.router.add_get(r"/supimg/{name}/{sig}", api_sup_img)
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
    global HAS_APP
    HAS_APP = bool(getattr(me, "has_main_web_app", False))     # BotFather → Mini App ulangan bo'lsa — 1 bosishda ochiladi
    try:
        import userbot
        AH = userbot.AutoSender(db, SECRET_KEY, lambda: BOT_USERNAME, is_pro, bot, TZ, DATA_DIR, report_error)
        AH.owner_id = OWNER_ID
        if not AH.enabled:
            log.warning("📤 Avto xabar o'chiq: %s", AH.why)
    except Exception as e:
        log.warning("📤 Avto xabar yuklanmadi: %s", e)
        AH = None
    runner = web.AppRunner(make_app())
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    GCMD = [("help", "📖 Barcha buyruqlar"), ("settings", "⚙️ Guruh sozlamalari (adminlar)"), ("rules", "📜 Guruh qoidalari"), ("me", "👤 Men haqimda"), ("top", "🏆 Haftaning eng faollari"),
            ("id", "🆔 Profil va ID"), ("stats", "📊 Guruh statistikasi — rasm"), ("stat", "📊 Guruh statistikasi (adminlar)"), ("report", "🚩 Adminlarga shikoyat (javob qilib)"), ("about", "ℹ️ Guruh haqida"), ("info", "🪪 A'zo kartochkasi (javob qilib, adminlar)"), ("kick", "👢 Chiqarish (adminlar)"), ("history", "📜 A'zo tarixi (adminlar)"), ("mod", "🛡 Moderator qilish (ega)"), ("mods", "🛡 Moderatorlar"),
            ("warn", "⚠️ Warn (adminlar)"), ("unwarn", "➖ Unwarn (adminlar)"), ("mute", "🔇 Mute: /mute 1h (adminlar)"),
            ("unmute", "🔊 Unmute (adminlar)"), ("ban", "⛔ Ban (adminlar)"), ("unban", "✅ Unban (adminlar)"),
            ("del", "🗑 Xabarni o'chirish (adminlar)"), ("pin", "📌 Mahkamlash (adminlar)"),
            ("unpin", "📌 Mahkamdan yechish (adminlar)"), ("lock", "🔒 Guruhni yopish: /lock 1h (adminlar)"),
            ("unlock", "🔓 Guruhni ochish (adminlar)")]
    for lc in ("ru", "en"):                    # eski ruscha/inglizcha umumiy menyularni olib tashlaymiz
        for sc in (BotCommandScopeAllGroupChats(), None):
            try:
                await bot.delete_my_commands(scope=sc, language_code=lc) if sc else await bot.delete_my_commands(language_code=lc)
            except Exception:
                pass
    for lc, lang in ((None, "uz"),):
        try:
            await bot.set_my_commands([BotCommand(command=c, description=TR.tr(d, lang) if lang != "uz" else d)
                                       for c, d in GCMD], scope=BotCommandScopeAllGroupChats(), language_code=lc)
            await bot.set_my_commands([BotCommand(command="start", description=TR.tr("🛡 Boshqaruv paneli", lang)
                                                  if lang != "uz" else "🛡 Boshqaruv paneli"),
                                       BotCommand(command="stats", description=TR.tr("📊 Kanal statistikasi", lang)
                                                  if lang != "uz" else "📊 Kanal statistikasi")], language_code=lc)
        except Exception as e:
            log.warning("buyruqlar %s: %s", lang, e)
    TR.set_extra([sget(x) for x in DEFAULTS if x.startswith(("txt_", "guides_text"))] + list(sget("features") or []))
    try:
        await bot.set_my_commands([BotCommand(command="start", description="🛡 Boshqaruv paneli"),
                                   BotCommand(command="stats", description="📊 Kanal statistikasi"),
                                   BotCommand(command="emoji", description="💎 Premium emojilar")],
                                  scope=BotCommandScopeChat(chat_id=OWNER_ID))
    except Exception:
        pass
    await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="🛡 Panel", web_app=WebAppInfo(url=WEBAPP_URL)))
    bg(post_loop())
    bg(lock_loop())
    bg(catalog_loop())
    bg(gadm_loop())
    bg(jrjob_loop())
    bg(wstat_loop())
    bg(adds_loop())
    bg(backup_loop())
    bg(night_loop())
    if AH and AH.enabled:
        bg(AH.loop())
    log.info("✅ @%s ishga tushdi | %s", BOT_USERNAME, WEBAPP_URL)
    try:
        await bot.send_message(OWNER_ID, f"✅ <b>{html.escape(sget('bot_name'))}</b> ishga tushdi"
                                         f"{'' if HAS_VOLUME else chr(10) + '⚠️ Volume ulanmagan — ma’lumotlar o‘chishi mumkin!'}")
    except Exception:
        pass
    await bot.delete_webhook(drop_pending_updates=False)   # Redeploy paytidagi xabarlar (masalan, botni chiqarish) yo'qolmasin
    await dp.start_polling(bot, allowed_updates=["message", "callback_query", "my_chat_member", "chat_member",
                                                 "chat_join_request", "inline_query", "edited_message"])


logging.getLogger().addHandler(OwnerErrors())

if __name__ == "__main__":
    asyncio.run(main())
