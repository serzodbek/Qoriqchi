"""
📤 AVTO XABAR — foydalanuvchining o'z Telegram akkaunti orqali guruhlarga reklama yuborish.

  • Kirish: telefon raqam → Telegram yuborgan kod → (bo'lsa) ikki bosqichli parol
  • Sessiyalar serverda SHIFRLANGAN holda saqlanadi, "Chiqish" bosilsa butunlay o'chiriladi
  • Bitta xabar: foydalanuvchi uni BOTGA yuboradi (matn, rasm, video, fayl, premium emoji, bezaklar).
    Tugmalar ham bot ichida qo'shiladi — tugmali xabar botning inline rejimi orqali («via @bot») ketadi.
  • Akkaunt xavfsizligi: guruhlar orasida 20–60 soniya tanaffus, kunlik limit, slow mode'ni kutish,
    Telegram cheklov qo'ysa — yuborish o'zi to'xtaydi va egasiga xabar boradi
  • FREE: 1 akkaunt + xabar ostida "📤 @bot orqali yuborildi";  ⭐ PRO: 3 tagacha akkaunt, imzosiz

Kerak: Railway o'zgaruvchilari API_ID va API_HASH (my.telegram.org → API development tools)
"""

import asyncio
import base64
import hashlib
import json
import logging
import os
import random
import time
from datetime import datetime, timedelta
from pathlib import Path

log = logging.getLogger("avto")

try:
    from telethon import TelegramClient, errors
    from telethon.sessions import StringSession
    HAVE_TELETHON = True
except Exception:                      # kutubxona o'rnatilmagan bo'lsa bot baribir ishlayveradi
    HAVE_TELETHON = False
try:
    from telethon import types as T
    from telethon import functions as F
except Exception:
    T = F = None
import re
try:
    from cryptography.fernet import Fernet
except Exception:
    Fernet = None

EVERY = (10, 15, 30, 60, 180)
LIMITS = (50, 100, 200)
SLOTS = 5                             # bitta akkaunt/umumiy uchun 5 tagacha xabar — navbat bilan ketadi
NO_LIMIT = 10 ** 6                    # kunlik limit olib tashlandi (faqat yangi akkaunt uchun 3 kunlik ehtiyot qoladi)
MAX_FREE, MAX_PRO = 1, 100          # PRO — hohlagancha akkaunt
HELPER, MAX_HELPER = -1, 10            # 🤖 bot egasining yordamchi (texnik) akkauntlari — Avto xabardan butunlay alohida
WARMUP_DAYS, WARMUP_LIMIT = 3, 30      # yangi ulangan akkaunt birinchi kunlarda ehtiyotkor ishlaydi
# 📢 Majburiy obuna: guruh boti «yozish uchun kanalga obuna bo'ling» desa — akkaunt obuna bo'lib, xabarni qayta yuboradi
SUB_WORDS = ("obuna", "a'zo bo", "a’zo bo", "azo bo", "obuna bo", "kanalga", "подпиш", "подписа", "вступи", "канал",
             "subscri", "join")
CHECK_WORDS = ("tekshir", "obuna bo'ldim", "obuna boldim", "a'zo bo'ldim", "✅", "провер", "подписал", "check", "done",
               "i joined", "joined", "tasdiq")
SUB_DAY_MAX = 25                       # bitta akkaunt kuniga ko'pi bilan shuncha kanalga qo'shiladi (xavfsizlik)
LINK_RE = re.compile(r"(?:https?://)?(?:t\.me|telegram\.me)/(\+[\w-]+|joinchat/[\w-]+|[A-Za-z]\w{3,31})(?:\S*)", re.I)
AT_RE = re.compile(r"(?<![\w/])@([A-Za-z]\w{3,31})")


def sub_targets(text, urls):
    """Matn va tugmalardagi kanal havolalari → [("inv", hash) | ("pub", username)]. Botlar va start-havolalar tashlanadi."""
    out, seen = [], set()
    def add(kind, v):
        k = (kind, v.lower())
        if k not in seen:
            seen.add(k); out.append((kind, v))
    for u in urls:
        m = LINK_RE.search(u or "")
        if not m or "start=" in (u or "") or "startgroup" in (u or ""):
            continue
        v = m.group(1)
        if v.startswith("+"):
            add("inv", v[1:])
        elif v.lower().startswith("joinchat/"):
            add("inv", v.split("/", 1)[1])
        elif not v.lower().endswith("bot") and v.lower() not in ("share", "addstickers", "proxy", "c", "s"):
            add("pub", v)
    for m in AT_RE.finditer(text or ""):
        if not m.group(1).lower().endswith("bot"):
            add("pub", m.group(1))
    return out[:5]


def _err(name):
    return getattr(errors, name, None) if HAVE_TELETHON else None


def _errs(*names):
    return tuple(e for e in (_err(n) for n in names) if e)


class HelperErr(Exception):
    def __init__(self, msg, retry=False):
        super().__init__(msg)
        self.msg, self.retry = msg, retry


def tl_entities(ents, strip_emoji=False):
    """Bot API bezaklari → Telethon (offsetlar ikkalasida ham UTF-16)."""
    if not T:
        return None
    out = []
    for e in ents or []:
        t, o, n = e.get("type"), e.get("offset", 0), e.get("length", 0)
        try:
            if t == "bold":
                out.append(T.MessageEntityBold(o, n))
            elif t == "italic":
                out.append(T.MessageEntityItalic(o, n))
            elif t == "underline":
                out.append(T.MessageEntityUnderline(o, n))
            elif t == "strikethrough":
                out.append(T.MessageEntityStrike(o, n))
            elif t == "spoiler":
                out.append(T.MessageEntitySpoiler(o, n))
            elif t == "code":
                out.append(T.MessageEntityCode(o, n))
            elif t == "pre":
                out.append(T.MessageEntityPre(o, n, e.get("language") or ""))
            elif t == "text_link":
                out.append(T.MessageEntityTextUrl(o, n, e.get("url") or ""))
            elif t in ("blockquote", "expandable_blockquote"):
                out.append(T.MessageEntityBlockquote(o, n, collapsed=t == "expandable_blockquote"))
            elif t == "custom_emoji" and not strip_emoji:
                out.append(T.MessageEntityCustomEmoji(o, n, int(e.get("custom_emoji_id") or 0)))
        except Exception:
            continue
    return out


def jitter(last, every_min):
    """🎲 Vaqt aralash: tanlangan oraliq ±30% (masalan 15 daq → 11–19 daq). Har safar boshqacha, lekin
    oxirgi yuborish vaqtiga bog'liq — qayta ishga tushsa ham o'zgarmaydi."""
    return every_min * 60 * random.Random(int(last or 0)).uniform(0.7, 1.3)


class AutoSender:
    def __init__(self, db, secret, bot_username, is_pro, bot, tz, data_dir, on_error=None):
        self.db, self.bot_username, self.is_pro, self.bot, self.tz = db, bot_username, is_pro, bot, tz
        self.media_dir = Path(data_dir) / "ah_media"
        self.on_error = on_error
        self.api_id = int(os.getenv("API_ID", "0") or 0)
        self.api_hash = os.getenv("API_HASH", "")
        self.enabled, self.why = True, ""
        if not HAVE_TELETHON:
            self.enabled, self.why = False, "telethon o'rnatilmagan (requirements.txt)"
        elif Fernet is None:
            self.enabled, self.why = False, "cryptography o'rnatilmagan"
        elif not self.api_id or not self.api_hash:
            self.enabled, self.why = False, "API_ID va API_HASH kiritilmagan"
        key = base64.urlsafe_b64encode(hashlib.sha256((secret + ":avto-xabar").encode()).digest())
        self.f = Fernet(key) if Fernet else None
        self.pending = {}      # uid -> (client, phone, hash, vaqt)
        self.clients = {}      # acc_id -> ulangan client
        self.busy = set()
        self.slow = {}         # (acc_id, gid) -> qachongacha kutish
        self.no_inline = {}    # 0 -> botda inline rejim o'chiqligi aniqlangan vaqt
        self._once = {}
        db.executescript("""
        CREATE TABLE IF NOT EXISTS ah(user_id INTEGER PRIMARY KEY, cfg TEXT DEFAULT '{}', msg TEXT DEFAULT '{}',
          run INTEGER DEFAULT 0, last REAL DEFAULT 0, rot INTEGER DEFAULT 0, sent_total INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS ah_acc(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, session TEXT, phone TEXT,
          name TEXT, groups_cache TEXT DEFAULT '[]', today INTEGER DEFAULT 0, day TEXT, status TEXT DEFAULT 'ok',
          until REAL DEFAULT 0, added REAL);
        CREATE TABLE IF NOT EXISTS ah_log(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, acc_id INTEGER, ts REAL,
          gid INTEGER, title TEXT, ok INTEGER, err TEXT);
        CREATE INDEX IF NOT EXISTS ah_log_u ON ah_log(user_id, ts);
        """)
        for col in ("msg TEXT DEFAULT '{}'",):
            try:
                db.execute(f"ALTER TABLE ah ADD COLUMN {col}")
            except Exception:
                pass
        # har bir akkauntning o'z sozlamasi va xabari (PRO: «har biriga alohida» rejimi)
        for col in ("cfg TEXT DEFAULT '{}'", "msg TEXT DEFAULT '{}'", "last REAL DEFAULT 0", "tg_id INTEGER",
                    "msgs TEXT DEFAULT '{}'", "rotm INTEGER DEFAULT 0"):
            try:
                db.execute(f"ALTER TABLE ah_acc ADD COLUMN {col}")
            except Exception:
                pass
        for col in ("msgs TEXT DEFAULT '{}'", "rotm INTEGER DEFAULT 0"):
            try:
                db.execute(f"ALTER TABLE ah ADD COLUMN {col}")
            except Exception:
                pass
        self.prog = {}         # (uid, aid) -> hozirgi yuborish jarayoni (jonli panel uchun)
        self.owner_id = 0      # bot egasi (yordamchi akkaunt xabarlari unga boradi)
        self.joins = {}        # (aid, kun) -> bugun obuna bo'lingan kanallar soni
        self.subtry = {}       # (aid, gid) -> shu vaqtgacha bu guruhda obunani qayta tekshirmaymiz
        # eski versiyadan ko'chirish (bitta akkaunt ah jadvalida edi)
        try:
            for r in db.execute("SELECT * FROM ah WHERE session IS NOT NULL").fetchall():
                if not db.execute("SELECT 1 FROM ah_acc WHERE user_id=?", (r["user_id"],)).fetchone():
                    db.execute("INSERT INTO ah_acc(user_id, session, phone, name, groups_cache, added) VALUES(?,?,?,?,?,?)",
                               (r["user_id"], r["session"], r["phone"], r["name"], r["groups_cache"] or "[]", time.time()))
                    old = json.loads(r["msgs"] or "[]")
                    if old:
                        db.execute("UPDATE ah SET msg=? WHERE user_id=?",
                                   (json.dumps({"src": "app", "txt": old[0].get("txt", "")}, ensure_ascii=False), r["user_id"]))
                db.execute("UPDATE ah SET session=NULL WHERE user_id=?", (r["user_id"],))
        except Exception:
            pass
        db.commit()

    # ───────── baza ─────────
    def q(self, sql, *a):
        return self.db.execute(sql, a).fetchall()

    def q1(self, sql, *a):
        return self.db.execute(sql, a).fetchone()

    def ex(self, sql, *a):
        self.db.execute(sql, a)
        self.db.commit()

    def row(self, uid):
        r = self.q1("SELECT * FROM ah WHERE user_id=?", uid)
        if not r:
            self.ex("INSERT INTO ah(user_id) VALUES(?)", uid)
            r = self.q1("SELECT * FROM ah WHERE user_id=?", uid)
        return r

    def upd(self, uid, **kw):
        self.row(uid)
        self.ex(f"UPDATE ah SET {', '.join(f'{k}=?' for k in kw)} WHERE user_id=?", *kw.values(), uid)

    # ───────── xabar (botga yuborilgan) ─────────
    def acc_row(self, uid, aid):
        return self.q1("SELECT * FROM ah_acc WHERE id=? AND user_id=?", aid, uid) if aid else None

    # pid = akkaunt_id*10 + slot (slot 0..4). pid<10 — umumiy xabarlar.
    @staticmethod
    def split(pid):
        return divmod(int(pid or 0), 10)

    def _holder(self, uid, aid):
        return self.acc_row(uid, aid) if aid else self.row(uid)

    def raw_msg(self, uid, pid=0):
        aid, slot = self.split(pid)
        h = self._holder(uid, aid)
        if not h:
            return {}
        if slot == 0:
            return json.loads(h["msg"] or "{}")
        return json.loads(h["msgs"] or "{}").get(str(slot)) or {}

    def get_content(self, uid, pid=0):
        m = self.raw_msg(uid, pid)
        if m.get("src") == "bot":
            return {k: m.get(k) for k in ("type", "text", "ents", "fid", "name", "btns")}
        return None

    def get_file(self, uid, pid=0):
        return self.raw_msg(uid, pid).get("file")

    def _write(self, uid, pid, m):
        aid, slot = self.split(pid)
        h = self._holder(uid, aid)
        tbl, key, kid = ("ah_acc", "id", aid) if aid else ("ah", "user_id", uid)
        if slot == 0:
            self.ex(f"UPDATE {tbl} SET msg=? WHERE {key}=?", json.dumps(m, ensure_ascii=False), kid)
        else:
            d = json.loads(h["msgs"] or "{}")
            if m:
                d[str(slot)] = m
            else:
                d.pop(str(slot), None)
            self.ex(f"UPDATE {tbl} SET msgs=? WHERE {key}=?", json.dumps(d, ensure_ascii=False), kid)

    def set_content(self, uid, c, path=None, pid=0):
        self.row(uid)
        self._write(uid, pid, {"src": "bot", **c, "file": path, "ts": time.time()})

    def clear_content(self, uid, pid):
        m = self.raw_msg(uid, pid)
        if m.get("file"):
            try:
                os.remove(m["file"])
            except Exception:
                pass
        self._write(uid, pid, {})

    def has_msg(self, uid, pid):
        m = self.raw_msg(uid, pid)
        if m.get("src") == "bot":
            return bool((m.get("text") or "").strip()) if m.get("type") == "text" else bool(m.get("file") and os.path.exists(m["file"]))
        return pid == 0 and bool((m.get("txt") or m.get("app_txt") or "").strip())

    def slots(self, uid, aid=0):
        return [s_ for s_ in range(SLOTS) if self.has_msg(uid, aid * 10 + s_)]

    @staticmethod
    def acfg(a):
        c = {"on": True, "every": None, "limit": None, "groups": None}
        try:
            c.update(json.loads(a["cfg"] or "{}"))
        except Exception:
            pass
        return c

    def in_hours(self, c):
        """⏰ Ish vaqti: faqat belgilangan soatlar orasida yuboriladi."""
        h = c.get("hours") or {}
        if not h.get("on"):
            return True
        f_, t_ = int(h.get("from", 8)), int(h.get("to", 23))
        now = datetime.now(self.tz).hour
        return f_ <= now < t_ if f_ < t_ else (now >= f_ or now < t_)

    def mode(self, uid):
        return self.cfg(self.row(uid)).get("mode", "same") if self.is_pro(uid) else "same"

    def accs(self, uid, alive=False):
        rows = self.q("SELECT * FROM ah_acc WHERE user_id=? ORDER BY id", uid)
        return [a for a in rows if a["status"] != "dead"] if alive else rows

    def day(self, off=0):
        return (datetime.now(self.tz) - timedelta(days=off)).strftime("%Y-%m-%d")

    def cfg(self, r):
        c = {"every": 30, "limit": 100, "groups": [], "mode": "same", "hours": {"on": False, "from": 8, "to": 23}, "autosub": True}
        c.update(json.loads(r["cfg"] or "{}"))
        return c

    def max_acc(self, uid):
        if uid == HELPER:
            return MAX_HELPER
        return MAX_PRO if self.is_pro(uid) else MAX_FREE

    def counts(self):
        return {"acc": self.q1("SELECT COUNT(DISTINCT user_id) n FROM ah_acc WHERE status!='dead' AND user_id>0")["n"],
                "run": self.q1("SELECT COUNT(*) n FROM ah WHERE run=1")["n"]}

    def sig(self):
        return f"📤 @{self.bot_username()} orqali yuborildi"

    def stats(self, uid):
        since = time.time() - 7 * 86400
        rows = self.q("SELECT ts, gid, title, ok, err FROM ah_log WHERE user_id=? AND ts>=? ORDER BY ts DESC", uid, since)
        days = {self.day(i): 0 for i in range(6, -1, -1)}
        per = {}
        for r in rows:
            d = datetime.fromtimestamp(r["ts"], self.tz).strftime("%Y-%m-%d")
            if r["ok"] and d in days:
                days[d] += 1
            g = per.setdefault(r["gid"], {"n": r["title"], "ok": 0, "fail": 0, "err": None})
            if r["ok"]:
                g["ok"] += 1
            else:
                g["fail"] += 1
                g["err"] = g["err"] or r["err"]
        top = sorted(per.values(), key=lambda x: -(x["ok"] + x["fail"]))[:15]
        recent = [{"n": r["title"], "ok": bool(r["ok"]), "err": r["err"], "ts": r["ts"] * 1000} for r in rows[:12]]
        return {"days": list(days.values()), "groups": top, "recent": recent}

    def msg_view(self, r):
        """Ilovada ko'rsatish uchun: matn, turi, tugmalar, premium emoji soni."""
        m = json.loads(r["msg"] or "{}") if not isinstance(r, dict) else r
        if m.get("src") == "bot" and m.get("type") != "text" and not (m.get("file") and os.path.exists(m["file"])):
            return {"has": False, "broken": True}
        if m.get("src") != "bot":
            return {"has": False}
        return {"has": True, "type": m.get("type"), "text": (m.get("text") or "")[:1500], "btns": m.get("btns") or [],
                "pe": sum(1 for e in m.get("ents") or [] if e.get("type") == "custom_emoji"),
                "ents": [e for e in m.get("ents") or [] if e.get("type") in ("bold", "italic", "underline",
                                                                          "strikethrough", "text_link", "custom_emoji",
                                                                          "code", "spoiler")],
                "name": m.get("name"), "ts": (m.get("ts") or 0) * 1000}

    def state(self, uid):
        r = self.row(uid)
        c = self.cfg(r)
        day = self.day()
        accs, groups = [], {}
        for a in self.accs(uid):
            ac = self.acfg(a)
            accs.append({"id": a["id"], "name": a["name"], "phone": a["phone"], "status": a["status"],
                         "today": a["today"] if a["day"] == day else 0,
                         "warm": time.time() - (a["added"] or 0) < WARMUP_DAYS * 86400,
                         "on": bool(ac["on"]), "every": ac["every"], "limit": ac["limit"], "sel": ac["groups"],
                         "msgs": [self.msg_view(self.raw_msg(uid, a["id"] * 10 + s_)) for s_ in range(SLOTS)],
                         "last": (a["last"] or 0) * 1000,
                         "next": ((a["last"] or 0) + jitter(a["last"], ac["every"] or c["every"])) * 1000 if a["last"] else 0})
            if a["status"] == "dead":
                continue
            for g in json.loads(a["groups_cache"] or "[]"):
                x = groups.setdefault(g["id"], {**g, "accs": []})
                x["accs"].append(a["id"])
                x["ro"] = x["ro"] and g["ro"]
                x["slow"] = max(x.get("slow", 0), g.get("slow", 0))
        for a in accs:                                       # eski ilova uchun: birinchi mavjud xabar
            a["msg"] = next((m for m in a["msgs"] if m.get("has")), {"has": False})
        gm = [self.msg_view(self.raw_msg(uid, s_)) for s_ in range(SLOTS)]
        prog = [{"aid": k[1], "acc": v["acc"], "done": v["done"], "total": v["total"], "g": v.get("g")} for k, v in self.prog.items() if k[0] == uid]
        return {"enabled": self.enabled, "why": self.why, "accs": accs, "max_acc": self.max_acc(uid), "mode": self.mode(uid),
                "msgs": gm, "hours": c["hours"], "prog": prog, "autosub": bool(c.get("autosub", True)),
                "next": ((r["last"] or 0) + jitter(r["last"], c["every"])) * 1000 if r["last"] else 0,
                "run": bool(r["run"]), "today": sum(a["today"] for a in accs), "every": c["every"],
                "limit": c["limit"], "sel": c["groups"], "groups": list(groups.values()),
                "msg": next((m for m in gm if m.get("has")), {"has": False}), "last": (r["last"] or 0) * 1000,
                "sent_total": r["sent_total"] or 0, "sig": self.sig(), "stats": self.stats(uid)}

    # ───────── kirish ─────────
    def new_client(self, session=""):
        c = TelegramClient(StringSession(session), self.api_id, self.api_hash, device_model="Yordamchi Avto xabar",
                           system_version="1.0", app_version="1.0", lang_code="uz")
        c.parse_mode = "md"
        return c

    async def tell(self, uid, text):
        try:
            await self.bot.send_message(uid, text)
        except Exception:
            pass

    async def kill(self, acc, why):
        self.ex("UPDATE ah_acc SET status='dead', session=NULL WHERE id=?", acc["id"])
        c = self.clients.pop(acc["id"], None)
        if c:
            try:
                await c.disconnect()
            except Exception:
                pass
        if acc["user_id"] == HELPER:
            return await self.tell(self.owner_id, f"🤖 Yordamchi akkaunt <b>{acc['name']}</b> uzildi ({why}). "
                                                  "Ega paneli → Yordamchi akkauntlar bo'limida qayta qo'shing.")
        await self.tell(acc["user_id"], f"📤 Avto xabar: <b>{acc['name']}</b> akkaunti uzildi ({why}). "
                                        "Ilovada qaytadan ulang.")

    async def client(self, acc):
        c = self.clients.get(acc["id"])
        if c and c.is_connected():
            return c
        if not acc["session"]:
            return None
        try:
            c = self.new_client(self.f.decrypt(acc["session"].encode()).decode())
            await c.connect()
            if not await c.is_user_authorized():
                raise RuntimeError("sessiya bekor qilingan")
        except Exception as e:
            log.info("avto acc %s: sessiya yaroqsiz (%s)", acc["id"], e)
            await self.kill(acc, "akkauntdan chiqib ketilgan")
            return None
        self.clients[acc["id"]] = c
        try:
            if not acc["tg_id"]:
                me = await c.get_me()
                self.ex("UPDATE ah_acc SET tg_id=? WHERE id=?", me.id, acc["id"])
        except Exception:
            pass
        return c

    async def send_code(self, uid, phone):
        old = self.pending.pop(uid, None)
        if old:
            try:
                await old[0].disconnect()
            except Exception:
                pass
        c = self.new_client()
        await c.connect()
        sent = await c.send_code_request(phone)
        self.pending[uid] = (c, phone, sent.phone_code_hash, time.time())

    async def sign_in(self, uid, code, password):
        p = self.pending.get(uid)
        if not p or time.time() - p[3] > 600:
            return {"ok": False, "error": "Kod eskirgan — qaytadan yuboring"}
        c, phone, h, _ = p
        try:
            try:
                await c.sign_in(phone=phone, code=code, phone_code_hash=h)
            except errors.SessionPasswordNeededError:
                if not password:
                    return {"ok": False, "need_password": True, "error": "Ikki bosqichli parolni kiriting"}
                await c.sign_in(password=password)
        except errors.PhoneCodeInvalidError:
            return {"ok": False, "error": "Kod noto'g'ri"}
        except errors.PhoneCodeExpiredError:
            return {"ok": False, "error": "Kod eskirgan — qaytadan yuboring"}
        except errors.PasswordHashInvalidError:
            return {"ok": False, "need_password": True, "error": "Parol noto'g'ri"}
        me = await c.get_me()
        name = " ".join(x for x in (me.first_name, me.last_name) if x) or "Akkaunt"
        masked = f"+{phone.lstrip('+')[:5]} *** ** {phone[-2:]}"
        enc = self.f.encrypt(c.session.save().encode()).decode()
        same = self.q1("SELECT id FROM ah_acc WHERE user_id=? AND phone=?", uid, masked)
        if same:
            self.ex("UPDATE ah_acc SET session=?, name=?, status='ok', until=0, tg_id=? WHERE id=?", enc, name, me.id, same["id"])
            aid = same["id"]
        else:
            cur = self.db.execute("INSERT INTO ah_acc(user_id, session, phone, name, added, tg_id) VALUES(?,?,?,?,?,?)",
                                  (uid, enc, masked, name, time.time(), me.id))
            self.db.commit()
            aid = cur.lastrowid
        self.pending.pop(uid, None)
        self.clients[aid] = c
        await self.refresh_groups(self.q1("SELECT * FROM ah_acc WHERE id=?", aid))
        return {"ok": True}

    async def logout(self, uid, aid):
        a = self.q1("SELECT * FROM ah_acc WHERE id=? AND user_id=?", aid, uid)
        if not a:
            return
        c = await self.client(a) if a["session"] else None
        if c:
            try:
                await c.log_out()
            except Exception:
                pass
        self.clients.pop(aid, None)
        self.clear_content(uid, aid)
        self.ex("DELETE FROM ah_acc WHERE id=?", aid)
        if not self.accs(uid, alive=True):
            self.upd(uid, run=0)

    async def refresh_groups(self, acc):
        c = await self.client(acc)
        if not c:
            return []
        out = []
        async for d in c.iter_dialogs(limit=500):
            e = d.entity
            if not (d.is_group or (d.is_channel and getattr(e, "megagroup", False))):
                continue
            ro = bool(getattr(e, "default_banned_rights", None) and e.default_banned_rights.send_messages
                      and not getattr(e, "admin_rights", None) and not getattr(e, "creator", False))
            out.append({"id": d.id, "n": d.name, "m": getattr(e, "participants_count", None) or 0, "ro": ro,
                        "slow": getattr(e, "slowmode_seconds", None) or 0})
        self.ex("UPDATE ah_acc SET groups_cache=? WHERE id=?", json.dumps(out, ensure_ascii=False), acc["id"])
        return out

    # ───────── yuborish ─────────
    def log_send(self, uid, aid, gid, title, ok, err=None):
        self.ex("INSERT INTO ah_log(user_id, acc_id, ts, gid, title, ok, err) VALUES(?,?,?,?,?,?,?)",
                uid, aid, time.time(), gid, title, int(ok), err)

    @staticmethod
    def acc_limit(acc, limit):
        return min(limit, WARMUP_LIMIT) if time.time() - (acc["added"] or 0) < WARMUP_DAYS * 86400 else limit

    def pick_acc(self, uid, rot, day, limit):
        now = time.time()
        for a in self.accs(uid, alive=True):
            if a["status"] == "limited" and a["until"] and a["until"] < now:
                self.ex("UPDATE ah_acc SET status='ok', until=0 WHERE id=?", a["id"])
        ok = [a for a in self.accs(uid, alive=True) if a["status"] == "ok" and self.acfg(a)["on"]
              and (a["today"] if a["day"] == day else 0) < self.acc_limit(a, limit)][:self.max_acc(uid)]
        return ok[rot % len(ok)] if ok else None

    async def send_plain(self, cl, gid, txt, sig, ents, f):
        for strip in (False, True):
            ent = tl_entities(ents, strip) or None
            try:
                if f:
                    cap = (txt + sig)[:1024]
                    return await cl.send_file(gid, f, caption=cap, formatting_entities=ent if txt else None,
                                       link_preview=False, parse_mode=None if ent else "md")
                else:
                    return await cl.send_message(gid, (txt + sig)[:4096], formatting_entities=ent, link_preview=False,
                                                 parse_mode=None if ent else "md")
            except _errs("DocumentInvalidError", "EntityBoundsInvalidError", "MessageEmptyError"):
                if strip:
                    raise

    async def send_inline(self, cl, uid, gid, pid=0):
        """Tugmali xabar: akkaunt botning inline natijasini guruhga yuboradi. Bo'lmasa False."""
        try:
            res = await cl.inline_query(self.bot_username(), f"ah{uid}_{pid}" if pid else f"ah{uid}", entity=gid)
            if not res:
                return False
            return await res[0].click(gid) or True
        except _errs("BotInlineDisabledError") as e:
            self.no_inline[0] = time.time()
            if self.once(("inline_off", uid)):
                await self.tell(uid, "🔘 Tugmali xabar yuborilmadi: botda inline rejim yoqilmagan. Xabar tugmasiz "
                                     "ketmoqda. (Bot egasi: @BotFather → /setinline)")
            return False
        except _errs("ChatSendInlineForbiddenError") as e:
            return False
        except Exception as e:
            log.info("inline %s → %s: %s", uid, gid, e)
            return False

    async def join(self, cl, acc, kind, v):
        """Kanal/guruhga qo'shilish. True — qo'shildi yoki allaqachon a'zo; None — bu safar bo'lmadi; 'stop' — to'xtash."""
        dk = (acc["id"], self.day())
        if self.joins.get(dk, 0) >= SUB_DAY_MAX:
            return "stop"
        try:
            if kind == "inv":
                await cl(F.messages.ImportChatInviteRequest(v))
            else:
                await cl(F.channels.JoinChannelRequest(v))
            self.joins[dk] = self.joins.get(dk, 0) + 1
            await asyncio.sleep(random.uniform(2, 5))
            return True
        except _errs("UserAlreadyParticipantError"):
            return True
        except _errs("InviteRequestSentError"):              # kanalga qo'shilish so'rovi yuborildi — admin tasdiqlashi kerak
            return None
        except _errs("ChannelsTooMuchError"):
            return "too_much"
        except _errs("FloodWaitError"):
            return "stop"
        except Exception as e:
            log.info("obuna %s %s: %s", kind, v, e)
            return None

    async def sub_check(self, cl, uid, acc, gid, my, resend):
        """Yuborilgandan keyin guruh botining «obuna bo'ling» javobini qidiradi. Topsa: obuna bo'ladi, «tekshirish»ni bosadi
        va xabar o'chirilgan bo'lsa bir marta qayta yuboradi. Qo'shilgan kanallar sonini (yoki None) qaytaradi."""
        if not my or not getattr(my, "id", None) or self.subtry.get((acc["id"], gid), 0) > time.time():
            return None
        await asyncio.sleep(random.uniform(5, 8))                # guruh boti javob berib ulgursin
        try:
            msgs = await cl.get_messages(gid, limit=10, min_id=my.id)
        except Exception:
            return None
        me_id, hit = acc["tg_id"], None
        for m in msgs or []:
            if m.out or m.id <= my.id:
                continue
            snd = await m.get_sender()
            if not getattr(snd, "bot", False):
                continue
            txt = (m.raw_text or "")
            low = txt.lower()
            to_me = m.reply_to_msg_id == my.id or any(
                getattr(e, "user_id", None) == me_id for e in (m.entities or []))
            if not any(w in low for w in SUB_WORDS) and not to_me:
                continue
            urls, cbs = [], []
            for row in (m.buttons or []):
                for b in row:
                    u = getattr(b, "url", None)
                    (urls.append(u) if u else cbs.append(b))
            for e in (m.entities or []):
                if isinstance(e, T.MessageEntityTextUrl):
                    urls.append(e.url)
                elif isinstance(e, T.MessageEntityUrl):
                    urls.append(txt[e.offset:e.offset + e.length])
            tg = sub_targets(txt, urls)
            if tg and any(w in low for w in SUB_WORDS):
                hit = (m, tg, cbs)
                break
        if not hit:
            return None
        m, tg, cbs = hit
        self.subtry[(acc["id"], gid)] = time.time() + 6 * 3600      # bir guruhda 6 soatda bir martadan ko'p urinmaydi
        joined = 0
        for kind, v in tg:
            r = await self.join(cl, acc, kind, v)
            if r is True:
                joined += 1
            elif r == "too_much":
                if self.once(("too_much", acc["id"])):
                    await self.tell(uid, f"📢 <b>{acc['name']}</b> juda ko'p kanal/guruhga a'zo — Telegram yangi kanalga "
                                         "qo'shilishga ruxsat bermayapti. Keraksiz kanallardan chiqib qo'ying.")
                break
            elif r == "stop":
                break
        if not joined:
            return 0
        for b in cbs:                                              # ✅ «Tekshirish / Obuna bo'ldim» tugmasi
            if any(w in (b.text or "").lower() for w in CHECK_WORDS):
                try:
                    await m.click(data=b.data)
                except Exception:
                    pass
                break
        await asyncio.sleep(random.uniform(3, 5))
        try:
            still = await cl.get_messages(gid, ids=my.id)
        except Exception:
            still = my
        if not still:                                              # bot xabarni o'chirgan — endi qayta yuboramiz
            try:
                await resend()
            except Exception as e:
                log.info("qayta yuborish %s: %s", gid, e)
        return joined

    async def old_requests(self, uid, gid, approve=False):
        """📥 Bot qo'shilishidan oldingi zayavkalar. Bot ularni ko'rmaydi — kanal admini bo'lgan ulangan akkaunt orqali
        sonini bilamiz va kerak bo'lsa hammasini birdaniga qabul qilamiz."""
        if not HAVE_TELETHON or F is None:
            return {"ok": False, "error": "Bu imkoniyat hozir o'chiq"}
        accs = [a for a in self.accs(uid, alive=True) if a["status"] != "dead"]
        if not accs:
            return {"ok": False, "noacc": True,
                    "error": "Avval «Avto xabar» bo'limida kanal egasi (admin) akkauntini ulang"}
        for a in accs:
            cl = await self.client(a)
            if not cl:
                continue
            try:
                try:
                    peer = await cl.get_input_entity(gid)
                except Exception:
                    await cl.get_dialogs(limit=300)
                    peer = await cl.get_input_entity(gid)
                r = await cl(F.messages.GetChatInviteImportersRequest(peer=peer, offset_date=None,
                                                                       offset_user=T.InputUserEmpty(), limit=1,
                                                                       requested=True))
            except Exception as e:
                log.info("eski zayavka %s/%s: %s", a["id"], gid, e)
                continue
            n = getattr(r, "count", 0) or 0
            if approve and n:
                try:
                    await cl(F.messages.HideAllChatJoinRequestsRequest(peer=peer, approved=True))
                except _errs("FloodWaitError") as e:
                    return {"ok": False, "error": f"Telegram {getattr(e, 'seconds', 60) // 60 + 1} daqiqa kutishni so'radi"}
                except Exception as e:
                    return {"ok": False, "error": f"Qabul qilib bo'lmadi: {type(e).__name__}"}
            return {"ok": True, "n": n, "acc": a["name"], "done": bool(approve and n)}
        return {"ok": False, "error": "Ulangan akkauntlarning hech biri bu yerda admin emas (yoki «Foydalanuvchilarni "
                                      "taklif qilish» huquqi yo'q)"}

    async def premium_scan(self, acc, gid, prog, uname=None, invite=None, promote=None, demote=None, full_hint=None):
        """💎 Bot egasining texnik akkaunti guruhga vaqtincha kirib, a'zolarni ko'rib chiqadi va Premium egalarini
        aniq sanaydi, so'ng o'zi kirgan bo'lsa — chiqib ketadi. 10 000 dan katta guruhda ism bo'yicha qo'shimcha qidiradi.
        Kanalda Telegram faqat ~200 obunachini ko'rsatadi — natija taxminiy (part=True)."""
        if not HAVE_TELETHON or F is None:
            return {"ok": False, "error": "Bu imkoniyat hozir o'chiq"}
        cl = await self.client(acc)
        if not cl:
            return {"ok": False, "retry": True, "error": "Tekshiruv akkaunti ishlamayapti"}
        joined = False
        promoted = None
        try:
            try:
                ent = await cl.get_entity(gid)
            except Exception:
                ent = None
            if ent is None or getattr(ent, "left", False):
                try:
                    if uname:
                        await cl(F.channels.JoinChannelRequest(uname))
                    elif invite:
                        h = invite.rsplit("/", 1)[-1].lstrip("+")
                        await cl(F.messages.ImportChatInviteRequest(h))
                    else:
                        return {"ok": False, "error": "Guruhga kirib bo'lmadi: botga «Foydalanuvchilarni taklif qilish» huquqini bering"}
                    joined = True
                except _errs("UserAlreadyParticipantError"):
                    pass
                except _errs("InviteRequestSentError"):
                    return {"ok": False, "error": "Guruhga kirish so'rov orqali — tekshiruv akkauntini qabul qiling yoki so'rovni o'chiring"}
                except _errs("ChannelsTooMuchError"):
                    return {"ok": False, "retry": True, "error": "Tekshiruv akkaunti juda ko'p guruhda — keyinroq urinib ko'ring"}
                except _errs("FloodWaitError", "UserBannedInChannelError") as e:
                    return {"ok": False, "retry": True, "error": "Tekshiruv akkaunti hozir kira olmadi — keyinroq urinib ko'ring"}
                await asyncio.sleep(2)
                ent = await cl.get_entity(gid if not uname else uname)
            chan = bool(getattr(ent, "broadcast", False))
            if promote:                                         # 👮 bot tekshiruv akkauntini vaqtincha admin qiladi
                me = await cl.get_me()
                perr = await promote(me.id)
                if perr:
                    return {"ok": False, "error": perr}
                promoted = me.id
                await asyncio.sleep(2)
                ent = await cl.get_entity(gid if not uname else uname)
            seen = {}
            dead = set()                                        # 🧹 o'chirilgan akkauntlar (alohida yig'iladi)

            async def take(**kw):
                async for u in cl.iter_participants(ent, **kw):
                    if getattr(u, "deleted", False):
                        dead.add(u.id)
                        continue
                    if getattr(u, "bot", False) or u.id in seen:
                        continue
                    seen[u.id] = u
                    prog.update(n=len(seen), p=sum(1 for x in seen.values() if getattr(x, "premium", False)))
            prog.update(acc="tekshiruv", n=0, p=0)
            await take()
            full = full_hint or getattr(ent, "participants_count", None)
            if (chan and full and len(seen) < full) or (not chan and len(seen) >= 9500):   # 🔤 cheklovdan o'tish — harf/raqam bo'yicha qidiruv
                for q_ in list("abcdefghijklmnopqrstuvwxyz0123456789") + list("абвгдежзийклмнопрстуфхцчшщэюяўқғҳ"):
                    try:
                        await take(search=q_)
                    except _errs("FloodWaitError") as e:
                        await asyncio.sleep(min(getattr(e, "seconds", 30), 120) + 2)
                    except Exception:
                        pass
                    await asyncio.sleep(0.4)
            found = [{"id": u.id, "n": " ".join(x for x in (u.first_name, u.last_name) if x) or "?", "u": u.username}
                     for u in seen.values() if getattr(u, "premium", False)]
            if not seen:
                return {"ok": False, "error": "A'zolar ro'yxati yashirilgan — guruh sozlamalarida «A'zolarni yashirish» o'chiq bo'lishi kerak"}
            part = bool(full and len(seen) < full * 0.97) if chan else False
            return {"ok": True, "total": len(seen), "prem": len(found), "list": found, "acc": acc["name"], "part": part,
                    "full": full, "dead": sorted(dead)}
        except _errs("ChatAdminRequiredError", "ChannelPrivateError"):
            return {"ok": False, "error": "A'zolar ro'yxati yopiq (kanal yoki a'zolari yashirilgan guruh)"}
        except _errs("FloodWaitError") as e:
            return {"ok": False, "retry": True,
                    "error": f"Telegram {getattr(e, 'seconds', 60) // 60 + 1} daqiqa kutishni so'radi — keyinroq urinib ko'ring"}
        except _errs("AuthKeyUnregisteredError", "UserDeactivatedError", "UserDeactivatedBanError", "SessionRevokedError"):
            await self.kill(acc, "akkaunt bloklangan yoki undan chiqib ketilgan")
            return {"ok": False, "retry": True, "error": "Tekshiruv akkaunti ishlamayapti"}
        except Exception as e:
            log.info("premium hisob %s: %s", gid, e)
            return {"ok": False, "error": f"Hisoblab bo'lmadi: {type(e).__name__}"}
        finally:
            if joined or promoted:                              # 🚪 tekshiruv tugadi — yordamchi akkaunt chiqib ketadi
                try:
                    await asyncio.sleep(1)
                    await cl.delete_dialog(gid)
                except Exception as e:
                    log.info("chiqish %s: %s", gid, e)

    # ───────── 📥 Eski zayavkalar (bot qo'shilishidan oldingilar) — yordamchi akkaunt orqali ─────────
    async def _enter(self, acc, gid, uname=None, invite=None, promote=None):
        """Yordamchi guruh/kanalga kiradi va bot uni admin qiladi. (client, entity) yoki HelperErr."""
        cl = await self.client(acc)
        if not cl:
            raise HelperErr("Yordamchi akkaunt ishlamayapti", True)
        try:
            ent = await cl.get_entity(gid)
        except Exception:
            ent = None
        if ent is None or getattr(ent, "left", False):
            try:
                if uname:
                    await cl(F.channels.JoinChannelRequest(uname))
                elif invite:
                    await cl(F.messages.ImportChatInviteRequest(invite.rsplit("/", 1)[-1].lstrip("+")))
                else:
                    raise HelperErr("Kirib bo'lmadi: botga «Foydalanuvchilarni taklif qilish» huquqini bering")
            except _errs("UserAlreadyParticipantError"):
                pass
            except _errs("InviteRequestSentError"):
                raise HelperErr("Havola so'rov orqali ishlayapti — bot yaratgan havola orqali kira olmadi")
            except _errs("ChannelsTooMuchError", "FloodWaitError", "UserBannedInChannelError"):
                raise HelperErr("Yordamchi hozir kira olmadi", True)
            await asyncio.sleep(2)
        me = await cl.get_me()
        if promote:
            err = await promote(me.id)
            if err:
                raise HelperErr(err)
            await asyncio.sleep(2)
        ent = await cl.get_entity(uname or gid)
        return cl, ent

    async def _leave(self, cl, gid):
        try:
            await asyncio.sleep(1)
            await cl.delete_dialog(gid)
        except Exception as e:
            log.info("chiqish %s: %s", gid, e)

    async def _importers(self, cl, ent, prog=None):
        """Kutayotgan barcha zayavkalar: [{id, n, u, prem, del, date, inp}]"""
        out, off_date, off_user = [], None, T.InputUserEmpty()
        while True:
            for attempt in range(3):
                try:
                    r = await cl(F.messages.GetChatInviteImportersRequest(peer=ent, offset_date=off_date, offset_user=off_user,
                                                                           limit=100, requested=True))
                    break
                except _errs("FloodWaitError") as e:
                    if getattr(e, "seconds", 60) > 120 or attempt == 2:
                        raise
                    await asyncio.sleep(e.seconds + 2)
            users = {u.id: u for u in r.users}
            for imp in r.importers:
                u = users.get(imp.user_id)
                if not u:
                    continue
                out.append({"id": u.id, "n": " ".join(x for x in (u.first_name, u.last_name) if x) or ("O'chirilgan akkaunt" if u.deleted else "?"),
                            "u": u.username, "prem": bool(getattr(u, "premium", False)), "del": bool(getattr(u, "deleted", False)),
                            "bot": bool(getattr(u, "bot", False)), "date": imp.date.timestamp() if imp.date else 0,
                            "inp": T.InputUser(u.id, u.access_hash or 0)})
            if prog is not None:
                prog["n"] = len(out)
            if len(r.importers) < 100:
                break
            last = r.importers[-1]
            lu = users.get(last.user_id)
            off_date, off_user = last.date, T.InputUser(last.user_id, lu.access_hash if lu else 0)
            await asyncio.sleep(0.7)
        return out

    async def jr_scan(self, acc, gid, prog, uname=None, invite=None, promote=None):
        if not HAVE_TELETHON or F is None:
            return {"ok": False, "error": "Bu imkoniyat hozir o'chiq"}
        cl = None
        try:
            cl, ent = await self._enter(acc, gid, uname, invite, promote)
            L = await self._importers(cl, ent, prog)
            return {"ok": True, "list": [{k: v for k, v in x.items() if k != "inp"} for x in L]}
        except HelperErr as e:
            return {"ok": False, "error": e.msg, "retry": e.retry}
        except _errs("ChatAdminRequiredError"):
            return {"ok": False, "error": "Yordamchiga zayavkalarni ko'rish huquqi berilmadi — botda «Admin qo'shish» huquqi bo'lsin"}
        except _errs("FloodWaitError") as e:
            return {"ok": False, "retry": True, "error": f"Telegram {getattr(e, 'seconds', 60) // 60 + 1} daqiqa kutishni so'radi"}
        except Exception as e:
            log.info("zayavka yuklash %s: %s", gid, e)
            return {"ok": False, "error": f"Yuklab bo'lmadi: {type(e).__name__}"}
        finally:
            if cl:
                await self._leave(cl, gid)

    async def jr_do(self, acc, gid, prog, mode, uname=None, invite=None, promote=None, dm=None, dm_limit=0):
        """mode: yes_all | no_all | yes_prem | no_del. dm — xabar matni (funksiya: ism → matn): qabul qilinganlarga
        yordamchi shaxsiy xabar yozadi; dm_limit tadan ko'p emas — qolganlari kutib turadi (keyingi kun)."""
        if not HAVE_TELETHON or F is None:
            return {"ok": False, "error": "Bu imkoniyat hozir o'chiq"}
        cl = None
        done = sent = 0
        flood = False
        try:
            cl, ent = await self._enter(acc, gid, uname, invite, promote)
            yes = mode.startswith("yes")
            if mode in ("yes_all", "no_all") and not (yes and dm):
                L = await self._importers(cl, ent, prog)
                await cl(F.messages.HideAllChatJoinRequestsRequest(peer=ent, approved=yes))
                return {"ok": True, "done": len(L), "sent": 0, "left": 0}
            L = await self._importers(cl, ent, prog)
            pick = [x for x in L if (mode in ("yes_all", "no_all")) or (mode == "yes_prem" and x["prem"] and not x["del"])
                    or (mode == "no_del" and x["del"])]
            if yes and dm:
                pick = [x for x in pick if not x["del"] and not x["bot"]][:max(0, dm_limit)]
            prog.update(total=len(pick), done=0, sent=0)
            for x in pick:
                try:
                    await cl(F.messages.HideChatJoinRequestRequest(peer=ent, user_id=x["inp"], approved=yes))
                    done += 1
                except _errs("FloodWaitError") as e:
                    if getattr(e, "seconds", 60) > 120:
                        break
                    await asyncio.sleep(e.seconds + 2)
                    continue
                except Exception as e:
                    log.info("zayavka %s/%s: %s", gid, x["id"], e)
                    continue
                if yes and dm and not flood:
                    try:
                        await cl.send_message(x["inp"], dm(x["n"]), link_preview=False)
                        sent += 1
                    except _errs("PeerFloodError", "FloodWaitError"):
                        flood = True                                    # 🛑 Telegram cheklovi — bu akkaunt bugun yozmaydi
                    except Exception:
                        pass
                    if flood:
                        break
                    await asyncio.sleep(random.uniform(8, 20))
                else:
                    await asyncio.sleep(0.35)
                prog.update(done=done, sent=sent)
            left = max(0, len([x for x in L if not x["del"] and not x["bot"]]) - done) if yes and dm else 0
            return {"ok": True, "done": done, "sent": sent, "left": left, "flood": flood}
        except HelperErr as e:
            return {"ok": False, "error": e.msg, "retry": e.retry, "done": done, "sent": sent}
        except _errs("ChatAdminRequiredError"):
            return {"ok": False, "error": "Yordamchiga zayavkalarni boshqarish huquqi berilmadi"}
        except Exception as e:
            log.info("zayavka amal %s: %s", gid, e)
            return {"ok": False, "error": f"Bajarib bo'lmadi: {type(e).__name__}", "done": done, "sent": sent}
        finally:
            if cl:
                await self._leave(cl, gid)

    def once(self, key, sec=86400):
        if time.time() - self._once.get(key, 0) < sec:
            return False
        self._once[key] = time.time()
        return True

    def content(self, uid, aid=0, advance=True):
        """Navbatdagi xabar: (matn, bezaklar, tugmalar, fayl, inline pid). Akkauntning o'z xabarlari bo'lsa — o'shalar."""
        own = self.slots(uid, aid) if aid else []
        hold, sl = (aid, own) if own else (0, self.slots(uid, 0))
        if not sl:
            return None
        h = self._holder(uid, hold)
        slot = sl[(h["rotm"] or 0) % len(sl)]
        if advance:
            self.ex("UPDATE ah_acc SET rotm=? WHERE id=?" if hold else "UPDATE ah SET rotm=? WHERE user_id=?",
                    (h["rotm"] or 0) + 1, hold or uid)
        pid = hold * 10 + slot
        m = self.raw_msg(uid, pid)
        if m.get("src") == "bot":
            txt, ents, btns = m.get("text") or "", m.get("ents") or [], m.get("btns") or []
        else:                                                   # eski formatdagi xabar
            txt = (m.get("txt") if m.get("src") == "saved" else m.get("app_txt") or m.get("txt") or "")
            ents, btns = [], []
        f = m.get("file") if m.get("file") and os.path.exists(m.get("file")) else None
        return txt, ents, btns, f, pid

    async def _batch(self, uid, acc, groups, content, start, cfg_):
        """Bitta akkaunt bilan berilgan guruhlarga yuborish. (yuborildi, to'xtash sababi) qaytaradi."""
        txt, ents, btns, f, msg_aid = content
        limit = NO_LIMIT
        day = self.day()
        cl = await self.client(acc)
        if not cl:
            return 0, None
        today = acc["today"] if acc["day"] == day else 0
        limit = self.acc_limit(acc, limit)
        sig = "" if self.is_pro(uid) else f"\n\n{self.sig()}"
        cache = {g["id"]: g for g in json.loads(acc["groups_cache"] or "[]")}
        sent = 0
        stop = None
        groups = list(groups)
        random.shuffle(groups)                       # 🎲 guruhlar tartibi ham har safar boshqacha
        pk = (uid, acc["id"])
        self.prog[pk] = {"acc": acc["name"], "done": 0, "total": len(groups), "g": None}
        for gid in groups:
            self.prog[pk]["g"] = (cache.get(gid) or {}).get("n")
            if not self.in_hours(cfg_):                # ⏰ ish vaqti tugadi
                break
            g = cache.get(gid)
            if not g or g.get("ro"):
                continue
            if today >= limit or not self.row(uid)["run"]:
                break
            if self.slow.get((acc["id"], gid), 0) > time.time():
                continue
            try:
                via, out = False, None
                for attempt in range(3):                         # ⏳ Telegram «kuting» desa — kutib, shu guruhga qayta urinadi
                    try:
                        if btns and time.time() - self.no_inline.get(0, 0) > 3600:   # 🔘 tugmali — inline orqali
                            via = out = await self.send_inline(cl, uid, gid, msg_aid)
                        if not via:
                            out = await self.send_plain(cl, gid, txt, sig, ents, f)
                        break
                    except _errs("ChatGuestSendForbiddenError"):            # muhokama guruhi: avval guruhga qo'shilish kerak
                        if attempt or not cfg_.get("autosub", True) or await self.join(cl, acc, "pub", gid) is not True:
                            raise
                    except _errs("FloodWaitError") as e:
                        sec = getattr(e, "seconds", 60)
                        if sec > 900 or attempt == 2:
                            raise
                        log.info("avto %s: kutish %s s, keyin davom etadi", uid, sec)
                        await asyncio.sleep(sec + random.uniform(3, 10))
                today += 1
                sent += 1
                self.prog[pk]["done"] = sent
                self.log_send(uid, acc["id"], gid, g["n"], True)
                if cfg_.get("autosub", True) and out is not True:       # 📢 majburiy obuna so'ralganmi?
                    async def resend(gid=gid, via=via):
                        if not (via and await self.send_inline(cl, uid, gid, msg_aid)):
                            await self.send_plain(cl, gid, txt, sig, ents, f)
                    j = await self.sub_check(cl, uid, acc, gid, out, resend)
                    if j:
                        self.ex("UPDATE ah_log SET err=? WHERE rowid=(SELECT max(rowid) FROM ah_log WHERE user_id=? AND gid=?)",
                                f"📢 {j} ta kanalga obuna bo'lindi", uid, gid)
                if g.get("slow"):
                    self.slow[(acc["id"], gid)] = time.time() + g["slow"]
            except _errs("SlowModeWaitError") as e:                  # 🐢 slow mode — navbatini kutamiz
                self.slow[(acc["id"], gid)] = time.time() + getattr(e, "seconds", 60)
                self.log_send(uid, acc["id"], gid, g["n"], False, "slow mode")
            except _errs("PeerFloodError") as e:                      # 🛑 Telegram spam cheklovi
                stop = ("limited", "Telegram akkauntingizga vaqtincha spam cheklovi qo'ydi")
                self.log_send(uid, acc["id"], gid, g["n"], False, "spam cheklovi")
                break
            except _errs("FloodWaitError") as e:                     # juda uzoq kutish — bu safar shu yerda to'xtaymiz
                sec = getattr(e, "seconds", 60)
                self.log_send(uid, acc["id"], gid, g["n"], False, f"kutish {sec // 60} daq")
                if sec > 3600:
                    stop = ("limited", f"Telegram {sec // 3600} soatga kutishni so'radi")
                break
            except _errs("AuthKeyUnregisteredError", "UserDeactivatedError", "UserDeactivatedBanError",
                         "SessionRevokedError", "AuthKeyDuplicatedError") as e:
                await self.kill(acc, "akkaunt bloklangan yoki undan chiqib ketilgan")
                return sent, "dead"
            except _errs("ChatWriteForbiddenError", "ChatGuestSendForbiddenError", "UserBannedInChannelError", "ChannelPrivateError",
                         "ChatAdminRequiredError", "ChatRestrictedError", "ChatSendMediaForbiddenError") as e:
                g["ro"] = True
                self.log_send(uid, acc["id"], gid, g["n"], False, "yozish yopiq")
            except Exception as e:
                log.info("avto %s → %s: %s", uid, gid, e)
                self.log_send(uid, acc["id"], gid, g["n"], False, type(e).__name__)
            await asyncio.sleep(random.uniform(20, 60))   # akkaunt xavfsizligi uchun tanaffus
        self.prog.pop(pk, None)
        self.ex("UPDATE ah_acc SET today=?, day=?, groups_cache=?, last=? WHERE id=?", today, day,
                json.dumps(list(cache.values()), ensure_ascii=False), start, acc["id"])
        r = self.row(uid)
        self.upd(uid, sent_total=(r["sent_total"] or 0) + sent)
        if stop:                                                       # 🛡 akkaunt himoyasi
            self.ex("UPDATE ah_acc SET status=?, until=? WHERE id=?", stop[0], time.time() + 86400, acc["id"])
            others = [a for a in self.accs(uid, alive=True) if a["id"] != acc["id"] and a["status"] == "ok"
                      and self.acfg(a)["on"]]
            if not others:
                self.upd(uid, run=0)
            await self.tell(uid, f"🛡 <b>Akkaunt himoyasi:</b> {stop[1]}.\n<b>{acc['name']}</b> orqali yuborish 24 soatga "
                                 f"to'xtatildi{'' if others else ' va Avto xabar o‘chirildi'}. "
                                 "Akkauntingiz xavfsizligi uchun shunday qilindi.")
        elif today >= limit and limit < NO_LIMIT and len(self.accs(uid, alive=True)) <= 1:
            await self.tell(uid, f"🌱 Avto xabar: yangi akkaunt birinchi 3 kun kuniga {limit} tadan ko'p yubormaydi. "
                                 "Ertaga o'zi davom etadi.")
        return sent, stop

    def ready_accs(self, uid):
        now = time.time()
        for a in self.accs(uid, alive=True):
            if a["status"] == "limited" and a["until"] and a["until"] < now:
                self.ex("UPDATE ah_acc SET status='ok', until=0 WHERE id=?", a["id"])
        day = self.day()
        return [a for a in self.accs(uid, alive=True) if a["status"] == "ok" and self.acfg(a)["on"]
                and (a["today"] if a["day"] == day else 0) < self.acc_limit(a, NO_LIMIT)][:self.max_acc(uid)]

    async def round(self, uid):
        """«Hammasi bir xil»: har aylanishda TANLANGAN HAMMA guruhga yuboriladi — guruhlar yoqilgan
        akkauntlar orasida bo'linadi (har guruh o'sha guruhda bor akkauntga), akkauntlar parallel ishlaydi."""
        r = self.row(uid)
        c = self.cfg(r)
        start = time.time()
        if not self.in_hours(c) or not c["groups"]:
            return
        accs = self.ready_accs(uid)
        if not accs:
            if not self.accs(uid, alive=True):
                self.upd(uid, run=0)
                await self.tell(uid, "📤 Avto xabar to'xtadi: ulangan akkaunt qolmadi.")
            return
        content = self.content(uid)
        if not content:
            return
        rot = r["rot"] or 0
        caches = {a["id"]: {g["id"]: g for g in json.loads(a["groups_cache"] or "[]")} for a in accs}
        plan = {a["id"]: [] for a in accs}
        for i, gid in enumerate(c["groups"]):
            cands = [a for a in accs if gid in caches[a["id"]] and not caches[a["id"]][gid].get("ro")]
            if cands:
                plan[cands[(rot + i) % len(cands)]["id"]].append(gid)
        self.upd(uid, rot=rot + 1, last=start)
        await asyncio.gather(*[self._batch(uid, a, plan[a["id"]], content, start, c) for a in accs if plan[a["id"]]],
                             return_exceptions=True)

    async def round_acc(self, uid, aid):
        """«Har biriga alohida»: shu akkauntning o'z xabar(lar)i, vaqti va guruhlari."""
        a = next((x for x in self.ready_accs(uid) if x["id"] == aid), None)
        if not a:
            return
        g = self.cfg(self.row(uid))
        if not self.in_hours(g):
            return
        ac = self.acfg(a)
        groups = ac["groups"] if ac["groups"] is not None else g["groups"]
        content = self.content(uid, aid)
        if not content or not groups:
            return
        start = time.time()
        self.ex("UPDATE ah_acc SET last=? WHERE id=?", start, aid)
        self.upd(uid, last=start)
        await self._batch(uid, a, groups, content, start, g)

    def _keep(self, t):
        """Fon vazifasini xotirada ushlab turadi — aks holda Python uni yarim yo'lda tozalab yuborishi mumkin."""
        if not hasattr(self, "_tasks"):
            self._tasks = set()
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    async def _round_safe(self, uid, aid=0):
        try:
            await (self.round_acc(uid, aid) if aid else self.round(uid))
        except Exception as e:
            log.warning("avto round %s: %s", uid, e)
            if self.on_error:
                await self.on_error(f"avto round {uid}: {e!r}")
        finally:
            self.busy.discard((uid, aid) if aid else uid)

    async def loop(self):
        while True:
            try:
                for r in self.q("SELECT * FROM ah WHERE run=1"):
                    uid = r["user_id"]
                    c = self.cfg(r)
                    if not self.in_hours(c):
                        continue
                    if self.mode(uid) == "each":                     # har bir akkaunt o'z vaqtida
                        for a in self.accs(uid, alive=True):
                            ac = self.acfg(a)
                            key = (uid, a["id"])
                            if not ac["on"] or key in self.busy:
                                continue
                            if time.time() - (a["last"] or 0) >= jitter(a["last"], ac["every"] or c["every"]):
                                self.busy.add(key)
                                self._keep(asyncio.create_task(self._round_safe(uid, a["id"])))
                        continue
                    if uid in self.busy:
                        continue
                    if time.time() - (r["last"] or 0) >= jitter(r["last"], c["every"]):
                        self.busy.add(uid)
                        self._keep(asyncio.create_task(self._round_safe(uid)))
                self.ex("DELETE FROM ah_log WHERE ts<?", time.time() - 30 * 86400)
            except Exception as e:
                log.warning("avto loop: %s", e)
            await asyncio.sleep(30)

    # ───────── API ─────────
    def routes(self, app, need_auth, jres):
        def off():
            return jres({"ok": False, "error": "Avto xabar hali sozlanmagan: " + self.why})

        @need_auth
        async def code(request, user, body):
            if not self.enabled:
                return off()
            uid = user["id"]
            if len(self.accs(uid, alive=True)) >= self.max_acc(uid):
                return jres({"ok": False, "error": "⭐ PRO bilan hohlagancha akkaunt ulash mumkin" if not self.is_pro(uid)
                             else f"Ko'pi bilan {MAX_PRO} ta akkaunt"})
            phone = "+" + "".join(ch for ch in str(body.get("phone", "")) if ch.isdigit())
            if len(phone) < 11:
                return jres({"ok": False, "error": "Raqam to'liq emas"})
            try:
                await self.send_code(uid, phone)
            except _errs("PhoneNumberInvalidError"):
                return jres({"ok": False, "error": "Raqam noto'g'ri"})
            except _errs("FloodWaitError") as e:
                return jres({"ok": False, "error": f"Juda ko'p urinish — {e.seconds // 60 + 1} daqiqadan keyin"})
            except Exception as e:
                log.warning("send_code: %s", e)
                return jres({"ok": False, "error": "Kod yuborib bo'lmadi"})
            return jres({"ok": True})

        @need_auth
        async def login(request, user, body):
            if not self.enabled:
                return off()
            code_ = "".join(ch for ch in str(body.get("code", "")) if ch.isdigit())
            try:
                res = await self.sign_in(user["id"], code_, str(body.get("password") or ""))
            except Exception as e:
                log.warning("sign_in: %s", e)
                res = {"ok": False, "error": "Kirib bo'lmadi — qaytadan urinib ko'ring"}
            if res.get("ok"):
                res["ah"] = self.state(user["id"])
            return jres(res)

        @need_auth
        async def logout(request, user, body):
            await self.logout(user["id"], int(body.get("acc") or 0))
            return jres({"ok": True, "ah": self.state(user["id"])})

        @need_auth
        async def groups(request, user, body):
            for a in self.accs(user["id"], alive=True):
                try:
                    await self.refresh_groups(a)
                except Exception as e:
                    log.warning("groups: %s", e)
            return jres({"ok": True, "ah": self.state(user["id"])})

        @need_auth
        async def save(request, user, body):
            uid = user["id"]
            r = self.row(uid)
            c = self.cfg(r)
            aid = int(body.get("acc") or 0)
            if aid:                                            # bitta akkaunt sozlamasi
                a = self.acc_row(uid, aid)
                if not a:
                    return jres({"ok": False, "error": "Akkaunt topilmadi"})
                ac = self.acfg(a)
                if "on" in body:
                    ac["on"] = bool(body["on"])
                if "every" in body:
                    ac["every"] = max(5, min(1440, int(body["every"]))) if body["every"] else None
                if "limit" in body:
                    ac["limit"] = int(body["limit"]) if body["limit"] and int(body["limit"]) in LIMITS else None
                if "sel" in body:
                    ac["groups"] = None if body["sel"] is None else [int(x) for x in body["sel"]][:300]
                self.ex("UPDATE ah_acc SET cfg=? WHERE id=?", json.dumps(ac), aid)
                if body.get("clear_msg"):
                    for s_ in range(SLOTS):
                        self.clear_content(uid, aid * 10 + s_)
                return jres({"ok": True, "ah": self.state(uid)})
            if "mode" in body:
                c["mode"] = "each" if body["mode"] == "each" and self.is_pro(uid) else "same"
            if "every" in body:
                c["every"] = max(5, min(1440, int(body["every"] or 30)))
            if isinstance(body.get("hours"), dict):
                h = body["hours"]
                c["hours"] = {"on": bool(h.get("on")), "from": int(h.get("from", 8)) % 24, "to": int(h.get("to", 23)) % 24}
            if "autosub" in body:
                c["autosub"] = bool(body["autosub"])
            if "clear" in body:                                # 🗑 xabarni o'chirish (pid)
                pid = int(body["clear"])
                if pid // 10 == 0 or self.acc_row(uid, pid // 10):
                    self.clear_content(uid, pid)
            if "limit" in body:
                c["limit"] = int(body["limit"]) if int(body["limit"]) in LIMITS else 100
            if "sel" in body:
                c["groups"] = [int(x) for x in body["sel"]][:300]
            kw = {"cfg": json.dumps(c)}
            self.upd(uid, **kw)
            return jres({"ok": True, "ah": self.state(uid)})

        @need_auth
        async def run(request, user, body):
            uid = user["id"]
            on = bool(body.get("on"))
            if on and not self.accs(uid, alive=True):
                return jres({"ok": False, "error": "Avval akkauntni ulang"})
            if on:
                ready = [a for a in self.accs(uid, alive=True) if self.acfg(a)["on"]]
                if not ready:
                    return jres({"ok": False, "error": "Kamida bitta akkauntni yoqing"})
                if self.mode(uid) == "each":
                    if not any(self.content(uid, a["id"], advance=False) for a in ready):
                        return jres({"ok": False, "error": "Avval xabarni botga yuboring"})
                elif not self.content(uid, advance=False):
                    return jres({"ok": False, "error": "Avval xabarni botga yuboring"})
            self.upd(uid, run=int(on), **({"last": 0} if on else {}))
            return jres({"ok": True, "ah": self.state(uid)})

        @need_auth
        async def st(request, user, body):
            return jres({"ok": True, "ah": self.state(user["id"])})

        for path, fn in (("code", code), ("login", login), ("logout", logout), ("groups", groups),
                         ("save", save), ("run", run), ("st", st)):
            app.router.add_post(f"/api/ah/{path}", fn)
