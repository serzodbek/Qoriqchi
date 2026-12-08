"""
🛡 QO'RIQCHI — guruh boshqaruv boti + Web App

Funksiyalar: spam/reklamadan himoya, majburiy obuna, zayavkalarni qabul qilish,
avto xabar, nakrutka/bot akkauntlardan himoya, odam qo'shganlar hisobi,
salomlashuv va qoidalar, statistika. Hammasi Web App'dan boshqariladi.

Railway: BOT_TOKEN o'zgaruvchisini kiriting, Settings → Networking → Generate Domain.
"""

import asyncio
import hashlib
import hmac
import html
import json
import logging
import os
import re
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
from aiogram.filters import Command, CommandStart
from aiogram.types import (BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeChat, CallbackQuery, ChatJoinRequest, ChatMemberUpdated,
                           ChatPermissions, InlineKeyboardButton, InlineKeyboardMarkup, MenuButtonWebApp, Message,
                           WebAppInfo)

from premium import PremiumEmoji, PremiumMiddleware, help_text as pe_help

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("qoriqchi")

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
OWNER_ID = 8750786548
_dom = os.getenv("WEBAPP_URL") or os.getenv("RAILWAY_PUBLIC_DOMAIN", "")
WEBAPP_URL = (_dom if _dom.startswith("http") else f"https://{_dom}" if _dom else "").rstrip("/")
PORT = int(os.getenv("PORT", "8080"))
DATA_DIR = Path(os.getenv("DATA_DIR") or (Path("/data") if Path("/data").is_dir() else Path(__file__).parent))
DB_PATH = DATA_DIR / "qoriqchi.db"
HERE = Path(__file__).parent
TZ = timezone(timedelta(hours=5))

bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True))
dp = Dispatcher()
PE = PremiumEmoji(DATA_DIR / "emoji_map.json", DATA_DIR / "emoji_cache")
bot.session.middleware(PremiumMiddleware(PE))
BOT_USERNAME = ""
BOT_ID = 0

# ═══════════════════════ Baza ═══════════════════════
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE IF NOT EXISTS groups(chat_id INTEGER PRIMARY KEY, title TEXT, cfg TEXT, cnt TEXT DEFAULT '{}',
  mem INTEGER DEFAULT 0, mem_at REAL DEFAULT 0, active INTEGER DEFAULT 1, added REAL);
CREATE TABLE IF NOT EXISTS members(chat_id INTEGER, user_id INTEGER, name TEXT, joined REAL, adds INTEGER DEFAULT 0,
  seen REAL, PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS stats(chat_id INTEGER, day TEXT, members INTEGER DEFAULT 0, joins INTEGER DEFAULT 0,
  spam INTEGER DEFAULT 0, sub INTEGER DEFAULT 0, PRIMARY KEY(chat_id, day));
CREATE TABLE IF NOT EXISTS requests(chat_id INTEGER, user_id INTEGER, name TEXT, username TEXT, ts REAL,
  photo INTEGER, acc TEXT, ok INTEGER, status TEXT DEFAULT 'pending', PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY, owner INTEGER, data TEXT, sent INTEGER DEFAULT 0,
  last REAL DEFAULT 0, msgs TEXT DEFAULT '{}');
""")
db.commit()


def q(sql, *a):
    return db.execute(sql, a).fetchall()


def q1(sql, *a):
    return db.execute(sql, a).fetchone()


def ex(sql, *a):
    db.execute(sql, a)
    db.commit()


def today(off=0):
    return (datetime.now(TZ) - timedelta(days=off)).strftime("%Y-%m-%d")


def stat_add(chat_id, field, n=1):
    ex(f"INSERT INTO stats(chat_id, day, {field}) VALUES(?,?,?) "
       f"ON CONFLICT(chat_id, day) DO UPDATE SET {field}={field}+excluded.{field}", chat_id, today(), n)


def default_cfg():
    return {
        "spam": {"links": True, "ads": True, "forward": False, "flood": True, "mention": True, "media": False},
        "words": ["kazino", "stavka"],
        "fake": {"on": True, "nophoto": False, "newacc": True, "arabic": True, "premium": False},
        "force": {"on": False, "list": [], "txt": "⚠️ {ism}, guruhda yozish uchun avval quyidagilarga obuna bo'ling 👇"},
        "add": {"on": False, "need": 3},
        "join": {"auto": True, "mode": "check", "delay": 0,
                 "dm": {"on": False, "txt": "🎉 Tabriklaymiz, {ism}! «{guruh}» guruhiga qabul qilindingiz."}},
        "wel": {"on": True, "txt": "👋 Assalomu alaykum, {ism}!\n«{guruh}» guruhiga xush kelibsiz 🎉"},
        "rules": "1. Reklama taqiqlanadi\n2. Haqorat taqiqlanadi\n3. Bir-biringizni hurmat qiling",
        "svc": True,
    }


_cfg_cache = {}


def get_group(chat_id):
    r = q1("SELECT * FROM groups WHERE chat_id=?", chat_id)
    return r


def cfg(chat_id):
    c = _cfg_cache.get(chat_id)
    if c is None:
        r = get_group(chat_id)
        c = default_cfg()
        if r and r["cfg"]:
            saved = json.loads(r["cfg"])
            for k, v in saved.items():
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
    if not get_group(chat.id):
        ex("INSERT INTO groups(chat_id, title, cfg, added) VALUES(?,?,?,?)", chat.id, chat.title,
           json.dumps(default_cfg(), ensure_ascii=False), time.time())
        log.info("➕ Yangi guruh: %s (%s)", chat.title, chat.id)
    else:
        ex("UPDATE groups SET title=?, active=1 WHERE chat_id=?", chat.title, chat.id)


# ═══════════════════════ Yordamchilar ═══════════════════════
_admins = {}


async def admins(chat_id):
    c = _admins.get(chat_id)
    if c and time.time() - c[0] < 300:
        return c[1]
    try:
        ids = {m.user.id for m in await bot.get_chat_administrators(chat_id)}
    except Exception:
        ids = c[1] if c else set()
    _admins[chat_id] = (time.time(), ids)
    return ids


async def is_admin(chat_id, uid):
    if uid in (1087968824, 777000):  # anonim admin, kanal
        return True
    return uid in await admins(chat_id)


def uname(u):
    return " ".join(x for x in (u.first_name, u.last_name) if x) or "Foydalanuvchi"


def mention(u):
    return f'<a href="tg://user?id={u.id}">{html.escape(uname(u))}</a>'


def fill(txt, u=None, chat=None, mem=None):
    t = html.escape(txt or "")
    if u is not None:
        t = t.replace("{ism}", mention(u))
    if chat is not None:
        t = t.replace("{guruh}", html.escape(chat.title or ""))
    if mem is not None:
        t = t.replace("{soni}", f"{mem:,}".replace(",", " "))
    return t


async def later_delete(chat_id, mid, sec):
    await asyncio.sleep(sec)
    try:
        await bot.delete_message(chat_id, mid)
    except Exception:
        pass


def bg(coro):
    t = asyncio.create_task(coro)
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


_tasks = set()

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


# ── Taqiqlangan so'zlar: kirill → lotin, raqam → harf, ajratgichlarsiz tekshiriladi
_CYR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяқўғҳ",
                ["a", "b", "v", "g", "d", "e", "yo", "j", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t",
                 "u", "f", "x", "s", "ch", "sh", "sh", "", "i", "", "e", "yu", "ya", "q", "o", "g", "h"]))
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})


def norm(t):
    t = "".join(_CYR.get(c, c) for c in (t or "").lower()).translate(_LEET)
    return re.sub(r"[^a-z]", "", t)


def bad_word(text, words):
    n = norm(text)
    return next((w for w in words if norm(w) and norm(w) in n), None)


LINK_RE = re.compile(r"(https?://|www\.|t\.me/|telegram\.me/|\b[a-z0-9-]+\.(com|ru|uz|net|org|me|io)\b)", re.I)
_flood = defaultdict(lambda: deque(maxlen=6))
_sub_ok = {}
_warned = {}          # (chat, uid) -> (vaqt, xabar_id)


async def mute(chat_id, uid, sec):
    try:
        await bot.restrict_chat_member(chat_id, uid, ChatPermissions(can_send_messages=False),
                                       until_date=int(time.time() + sec))
    except Exception as e:
        log.warning("mute: %s", e)


async def is_sub(ch, uid):
    try:
        m = await bot.get_chat_member(ch, uid)
    except Exception as e:
        log.warning("obuna tekshirib bo'lmadi %s: %s", ch, e)
        return True    # bot kanalda admin bo'lmasa guruh qulflanib qolmasin
    return m.status in (ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR) or (
        m.status == ChatMemberStatus.RESTRICTED and getattr(m, "is_member", False))


async def missing_subs(chat_id, uid, fresh=False):
    lst = cfg(chat_id)["force"]["list"]
    key = (chat_id, uid)
    if not fresh and key in _sub_ok and time.time() - _sub_ok[key] < 300:
        return []
    miss = [c for c in lst if not await is_sub(c["id"], uid)]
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


# ═══════════════════════ Guruh: xabarlar ═══════════════════════
GROUPS = F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP})


@dp.my_chat_member(GROUPS)
async def on_bot_status(ev: ChatMemberUpdated):
    st = ev.new_chat_member.status
    if st in (ChatMemberStatus.LEFT, ChatMemberStatus.KICKED):
        ex("UPDATE groups SET active=0 WHERE chat_id=?", ev.chat.id)
        return
    register_group(ev.chat)
    _admins.pop(ev.chat.id, None)
    if st == ChatMemberStatus.ADMINISTRATOR:
        await bot.send_message(ev.chat.id, "🛡 <b>Qo'riqchi ishga tushdi!</b>\n\nSozlamalar botning shaxsiy "
                               f"chatidagi ilovada: @{BOT_USERNAME}")
    else:
        await bot.send_message(ev.chat.id, "🛡 Salom! Ishlashim uchun meni <b>admin</b> qiling "
                               "(xabarlarni o'chirish, a'zolarni cheklash va taklif qilish huquqi bilan).")


@dp.message(GROUPS, F.new_chat_members)
async def on_join(msg: Message):
    chat = msg.chat
    register_group(chat)
    c = cfg(chat.id)
    adder = msg.from_user
    newbies = [u for u in msg.new_chat_members if u.id != BOT_ID]
    if c["svc"]:
        await delete(msg, spam=False)
    real = [u for u in newbies if u.id != adder.id and not u.is_bot]
    if real:                                    # kim kimni qo'shdi
        ex("INSERT INTO members(chat_id, user_id, name, joined, adds, seen) VALUES(?,?,?,?,?,?) "
           "ON CONFLICT(chat_id, user_id) DO UPDATE SET adds=adds+?, name=excluded.name",
           chat.id, adder.id, uname(adder), time.time(), len(real), time.time(), len(real))
    for u in newbies:
        ex("INSERT OR IGNORE INTO members(chat_id, user_id, name, joined, seen) VALUES(?,?,?,?,?)",
           chat.id, u.id, uname(u), time.time(), time.time())
        stat_add(chat.id, "members")
        if adder.id == u.id or not await is_admin(chat.id, adder.id):
            bad, _, _ = await check_user(chat.id, u)
            if bad:
                try:
                    await bot.ban_chat_member(chat.id, u.id)
                    await bot.unban_chat_member(chat.id, u.id)
                    cnt_add(chat.id, "fake")
                    continue
                except Exception:
                    pass
        if c["wel"]["on"]:
            await welcome(chat, u)


_last_wel = {}


async def welcome(chat, u):
    c = cfg(chat.id)
    mem = await member_count(chat.id)
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📜 Guruh qoidalari",
                                                                     callback_data=f"rules:{chat.id}")]]) if c["rules"].strip() else None
    try:
        m = await bot.send_message(chat.id, fill(c["wel"]["txt"], u, chat, mem), reply_markup=kb)
    except Exception:
        return
    old = _last_wel.get(chat.id)
    _last_wel[chat.id] = m.message_id
    if old:
        bg(later_delete(chat.id, old, 0))
    bg(later_delete(chat.id, m.message_id, 300))


@dp.message(GROUPS, F.left_chat_member)
async def on_left(msg: Message):
    if cfg(msg.chat.id)["svc"]:
        await delete(msg, spam=False)


@dp.callback_query(F.data.startswith("rules:"))
async def show_rules(cb: CallbackQuery):
    r = cfg(int(cb.data.split(":")[1]))["rules"].strip() or "Qoidalar yozilmagan."
    await cb.answer(r[:190], show_alert=True)


@dp.message(GROUPS, Command("rules", "qoidalar"))
async def rules_cmd(msg: Message):
    r = cfg(msg.chat.id)["rules"].strip()
    await msg.reply("📜 <b>Guruh qoidalari</b>\n\n" + html.escape(r) if r else "Qoidalar hali yozilmagan.")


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


@dp.message(GROUPS)
async def guard(msg: Message):
    chat = msg.chat
    u = msg.from_user
    if not u or msg.sender_chat and msg.sender_chat.id == chat.id:
        return
    if chat.id not in _cfg_cache:
        register_group(chat)
    if await is_admin(chat.id, u.id) or u.id == BOT_ID:
        return
    c = cfg(chat.id)
    s = c["spam"]
    text = msg.text or msg.caption or ""
    ents = (msg.entities or []) + (msg.caption_entities or [])
    ex("INSERT INTO members(chat_id, user_id, name, joined, seen) VALUES(?,?,?,?,?) "
       "ON CONFLICT(chat_id, user_id) DO UPDATE SET seen=excluded.seen, name=excluded.name",
       chat.id, u.id, uname(u), time.time(), time.time())

    # 🌊 Flood
    if s.get("flood"):
        dq = _flood[(chat.id, u.id)]
        dq.append(time.time())
        if len(dq) == dq.maxlen and dq[-1] - dq[0] < 10:
            dq.clear()
            await delete(msg)
            await mute(chat.id, u.id, 600)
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
        if r and time.time() - r["joined"] < 86400:
            reason = "yangi a'zolar 24 soat media yubora olmaydi"
    if reason:
        await delete(msg)
        return await warn(msg, f"🛡 {mention(u)}, {reason}.", sec=20)

    # 👥 Majburiy odam qo'shish
    a = c["add"]
    if a["on"]:
        r = q1("SELECT adds FROM members WHERE chat_id=? AND user_id=?", chat.id, u.id)
        have = r["adds"] if r else 0
        if have < a["need"]:
            await delete(msg, spam=False)
            return await warn(msg, f"👋 {mention(u)}, guruhda yozish uchun avval <b>{a['need']} ta</b> do'stingizni "
                                   f"guruhga qo'shing.\nQo'shdingiz: <b>{have}/{a['need']}</b>")

    # 📢 Majburiy obuna
    f = c["force"]
    if f["on"] and f["list"]:
        miss = await missing_subs(chat.id, u.id)
        if miss:
            await delete(msg, spam=False)
            cnt_add(chat.id, "fdel")
            return await warn(msg, fill(f["txt"], u), sub_kb(chat.id, u.id, miss), sec=60)


# ═══════════════════════ Zayavkalar ═══════════════════════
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
    if not j["auto"] or j["mode"] == "manual":
        return
    if j["mode"] == "check" and bad:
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
    j = cfg(chat_id)["join"]
    if yes and j["dm"]["on"] and j["dm"]["txt"].strip():
        r = q1("SELECT name FROM requests WHERE chat_id=? AND user_id=?", chat_id, uid)
        g = get_group(chat_id)
        t = html.escape(j["dm"]["txt"]).replace("{ism}", html.escape(r["name"] if r else "")) \
            .replace("{guruh}", html.escape(g["title"] if g else ""))
        try:
            await bot.send_message(uid, t)
        except Exception:
            pass
    return True


# ═══════════════════════ Avto xabar ═══════════════════════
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
            log.warning("avto xabar %s: %s", gid, e)
        await asyncio.sleep(0.1)
    ex("UPDATE posts SET sent=sent+1, last=?, msgs=? WHERE id=?", time.time(), json.dumps(msgs), row["id"])
    return n


def post_due(p, last):
    now = datetime.now(TZ)
    ev = p.get("every")
    if ev in ("1", "3", "6", "12"):
        return time.time() - last >= int(ev) * 3600 - 30
    hh, mm = (p.get("time") or "09:00").split(":")
    at = now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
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
                    await bot.unban_chat_member(chat_id, r["user_id"])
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


# ═══════════════════════ Shaxsiy chat ═══════════════════════
def app_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🛡 Boshqaruv paneli", web_app=WebAppInfo(url=WEBAPP_URL))],
        [InlineKeyboardButton(text="➕ Guruhga qo'shish", url=add_link())]])


def add_link():
    return (f"https://t.me/{BOT_USERNAME}?startgroup=true"
            "&admin=delete_messages+restrict_members+invite_users+pin_messages")


@dp.message(CommandStart(), F.chat.type == ChatType.PRIVATE)
async def start(msg: Message):
    await msg.answer(f"🛡 <b>Qo'riqchi</b> — guruhingizni spam, reklama va soxta akkauntlardan himoya qiladi.\n\n"
                     "1️⃣ Botni guruhga qo'shing va <b>admin</b> qiling\n"
                     "2️⃣ Pastdagi <b>Boshqaruv paneli</b> orqali hammasini sozlang", reply_markup=app_kb())


@dp.message(Command("emoji"), F.chat.type == ChatType.PRIVATE, F.from_user.id == OWNER_ID)
async def set_emoji(msg: Message):
    learned = PE.learn(msg.text or "", msg.entities)
    if not learned:
        return await msg.answer(pe_help(PE))
    lines = "\n".join(f'{k} → <tg-emoji emoji-id="{v}">{k}</tg-emoji>' for k, v in learned)
    await msg.answer(f"✅ <b>Saqlandi!</b>\n\n{lines}")


@dp.message(Command("emoji_reset"), F.chat.type == ChatType.PRIVATE, F.from_user.id == OWNER_ID)
async def reset_emoji(msg: Message):
    PE.map = {}
    PE.save()
    await msg.answer("🗑 Premium emojilar o'chirildi.")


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


async def group_view(chat_id):
    g = get_group(chat_id)
    c = cfg(chat_id)
    k = json.loads(g["cnt"] or "{}")
    d = {f: series(chat_id, f) for f in ("members", "joins", "spam", "sub")}
    jt = q1("SELECT COUNT(*) n FROM requests WHERE chat_id=?", chat_id)["n"]
    pend = q("SELECT * FROM requests WHERE chat_id=? AND status='pending' ORDER BY ts DESC LIMIT 100", chat_id)
    top = q("SELECT name, adds FROM members WHERE chat_id=? AND adds>0 ORDER BY adds DESC LIMIT 10", chat_id)
    wait = sum(1 for (cid, _), v in _warned.items() if cid == chat_id and time.time() - v[0] < 86400)
    return {
        "id": chat_id, "name": g["title"], "mem": await member_count(chat_id),
        "spam": c["spam"], "words": c["words"], "fake": {**c["fake"], "dead": k.get("dead", 0)},
        "force": {**c["force"], "list": [{**x, "n": k.get("sub", {}).get(x["id"], 0)} for x in c["force"]["list"]],
                  "wait": wait, "del": k.get("fdel", 0)},
        "add": c["add"], "top": [{"n": r["name"], "v": r["adds"]} for r in top],
        "join": {**c["join"], "today": d["joins"][-1], "week": sum(d["joins"][-7:]), "total": jt,
                 "pending": [{"uid": r["user_id"], "n": r["name"], "u": r["username"],
                              "m": int((time.time() - r["ts"]) // 60), "photo": bool(r["photo"]), "acc": r["acc"],
                              "ok": bool(r["ok"])} for r in pend]},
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
        return None, None
    user = check_init_data(body.get("initData", ""))
    return user, body


async def api_state(request):
    user, body = await auth(request)
    if not user:
        return jres({"ok": False, "error": "auth"}, 403)
    uid = user["id"]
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
    return jres({"ok": True, "groups": groups, "posts": posts, "bot": BOT_USERNAME, "emoji": PE.map, "status": status})


async def can(uid, gid):
    return gid in await my_groups(uid)


def clean_cfg(new):
    c = default_cfg()
    s = new.get("spam", {})
    c["spam"] = {k: bool(s.get(k)) for k in c["spam"]}
    c["words"] = [str(w).strip().lower()[:40] for w in new.get("words", []) if str(w).strip()][:200]
    f = new.get("fake", {})
    c["fake"] = {k: bool(f.get(k)) for k in c["fake"]}
    fo = new.get("force", {})
    lst = []
    for x in fo.get("list", [])[:10]:
        i = str(x.get("id", ""))
        if re.fullmatch(r"@[A-Za-z0-9_]{4,32}", i):
            lst.append({"t": "guruh" if x.get("t") == "guruh" else "kanal", "id": i})
    c["force"] = {"on": bool(fo.get("on")), "list": lst, "txt": str(fo.get("txt", ""))[:600]}
    a = new.get("add", {})
    c["add"] = {"on": bool(a.get("on")), "need": max(1, min(20, int(a.get("need") or 3)))}
    j = new.get("join", {})
    c["join"] = {"auto": bool(j.get("auto")), "mode": j.get("mode") if j.get("mode") in ("all", "check", "manual") else "check",
                 "delay": int(j.get("delay") or 0) if int(j.get("delay") or 0) in (0, 1, 5, 60) else 0,
                 "dm": {"on": bool(j.get("dm", {}).get("on")), "txt": str(j.get("dm", {}).get("txt", ""))[:1000]}}
    w = new.get("wel", {})
    c["wel"] = {"on": bool(w.get("on")), "txt": str(w.get("txt", ""))[:1000]}
    c["rules"] = str(new.get("rules", ""))[:2000]
    c["svc"] = bool(new.get("svc"))
    return c


async def api_save(request):
    user, body = await auth(request)
    if not user:
        return jres({"ok": False, "error": "auth"}, 403)
    gid = int(body.get("gid", 0))
    if not await can(user["id"], gid):
        return jres({"ok": False, "error": "forbidden"}, 403)
    old = {x["id"] for x in cfg(gid)["force"]["list"]}
    c = clean_cfg(body.get("cfg", {}))
    ex("UPDATE groups SET cfg=? WHERE chat_id=?", json.dumps(c, ensure_ascii=False), gid)
    _cfg_cache[gid] = c
    warns = []
    for x in c["force"]["list"]:
        if x["id"] in old:
            continue
        try:
            m = await bot.get_chat_member(x["id"], BOT_ID)
            if m.status not in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR):
                raise RuntimeError
        except Exception:
            warns.append(x["id"])
    if c["force"]["list"] != [] and set(x["id"] for x in c["force"]["list"]) != old:
        for k in [k for k in _sub_ok if k[0] == gid]:
            _sub_ok.pop(k, None)
    return jres({"ok": True, "warn": f"⚠️ Botni {', '.join(warns)} ga admin qilib qo'shing — aks holda obuna "
                                     f"tekshirilmaydi" if warns else None})


async def api_posts(request):
    user, body = await auth(request)
    if not user:
        return jres({"ok": False, "error": "auth"}, 403)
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
            # yangi xabar: birinchi yuborish vaqtini hozirdan hisoblaymiz
            ex("INSERT INTO posts(id, owner, data, last) VALUES(?,?,?,?)", pid, uid, json.dumps(d, ensure_ascii=False),
               time.time() if d["every"] in ("1", "3", "6", "12") else 0)
        keep.append(pid)
    ids = ",".join(str(x) for x in keep) or "0"
    ex(f"DELETE FROM posts WHERE owner=? AND id NOT IN ({ids})", uid)
    return jres({"ok": True, "ids": keep})


async def api_action(request):
    user, body = await auth(request)
    if not user:
        return jres({"ok": False, "error": "auth"}, 403)
    uid = user["id"]
    a = body.get("a")
    if a == "send_post":
        r = q1("SELECT * FROM posts WHERE id=? AND owner=?", int(body.get("id", 0)), uid)
        if not r:
            return jres({"ok": False, "error": "Avval saqlang"})
        return jres({"ok": True, "n": await send_post(r)})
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


async def index(request):
    return web.FileResponse(HERE / "index.html", headers={"Cache-Control": "no-cache"})


def make_app():
    app = web.Application(client_max_size=2 * 1024 * 1024)
    app.router.add_get("/", index)
    app.router.add_post("/api/state", api_state)
    app.router.add_post("/api/save", api_save)
    app.router.add_post("/api/posts", api_posts)
    app.router.add_post("/api/action", api_action)
    app.router.add_get(r"/emoji/{eid:\d+}", lambda r: PE.file_response(bot, r.match_info["eid"]))
    app.router.add_get("/health", lambda r: web.Response(text="ok"))
    return app


async def main():
    global BOT_USERNAME, BOT_ID
    if not BOT_TOKEN:
        raise SystemExit("❗ BOT_TOKEN kiritilmagan (Railway → Variables)")
    if not WEBAPP_URL:
        raise SystemExit("❗ Domen yo'q: Railway → Settings → Networking → Generate Domain")
    me = await bot.get_me()
    BOT_USERNAME, BOT_ID = me.username, me.id
    runner = web.AppRunner(make_app())
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    await bot.set_my_commands([BotCommand(command="start", description="🛡 Boshqaruv paneli")])
    await bot.set_my_commands([BotCommand(command="rules", description="📜 Guruh qoidalari")],
                              scope=BotCommandScopeAllGroupChats())
    try:
        await bot.set_my_commands([BotCommand(command="start", description="🛡 Boshqaruv paneli"),
                                   BotCommand(command="emoji", description="💎 Premium emojilar")],
                                  scope=BotCommandScopeChat(chat_id=OWNER_ID))
    except Exception:
        pass
    await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="🛡 Panel", web_app=WebAppInfo(url=WEBAPP_URL)))
    bg(post_loop())
    log.info("✅ @%s ishga tushdi | %s", BOT_USERNAME, WEBAPP_URL)
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot, allowed_updates=["message", "callback_query", "my_chat_member", "chat_join_request"])


if __name__ == "__main__":
    asyncio.run(main())
