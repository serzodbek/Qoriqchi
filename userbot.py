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
except Exception:
    T = None
try:
    from cryptography.fernet import Fernet
except Exception:
    Fernet = None

EVERY = (10, 30, 60, 180)
LIMITS = (50, 100, 200)
MAX_FREE, MAX_PRO = 1, 3
WARMUP_DAYS, WARMUP_LIMIT = 3, 30      # yangi ulangan akkaunt birinchi kunlarda ehtiyotkor ishlaydi


def _err(name):
    return getattr(errors, name, None) if HAVE_TELETHON else None


def _errs(*names):
    return tuple(e for e in (_err(n) for n in names) if e)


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
    def get_content(self, uid):
        m = json.loads(self.row(uid)["msg"] or "{}")
        if m.get("src") == "bot":
            return {k: m.get(k) for k in ("type", "text", "ents", "fid", "name", "btns")}
        return None

    def get_file(self, uid):
        m = json.loads(self.row(uid)["msg"] or "{}")
        return m.get("file")

    def set_content(self, uid, c, path=None):
        m = {"src": "bot", **c, "file": path, "ts": time.time()}
        self.upd(uid, msg=json.dumps(m, ensure_ascii=False))

    def accs(self, uid, alive=False):
        rows = self.q("SELECT * FROM ah_acc WHERE user_id=? ORDER BY id", uid)
        return [a for a in rows if a["status"] != "dead"] if alive else rows

    def day(self, off=0):
        return (datetime.now(self.tz) - timedelta(days=off)).strftime("%Y-%m-%d")

    def cfg(self, r):
        c = {"every": 30, "limit": 100, "groups": []}
        c.update(json.loads(r["cfg"] or "{}"))
        return c

    def max_acc(self, uid):
        return MAX_PRO if self.is_pro(uid) else MAX_FREE

    def counts(self):
        return {"acc": self.q1("SELECT COUNT(DISTINCT user_id) n FROM ah_acc WHERE status!='dead'")["n"],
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
        m = json.loads(r["msg"] or "{}")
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
            accs.append({"id": a["id"], "name": a["name"], "phone": a["phone"], "status": a["status"],
                         "today": a["today"] if a["day"] == day else 0,
                         "warm": time.time() - (a["added"] or 0) < WARMUP_DAYS * 86400})
            if a["status"] == "dead":
                continue
            for g in json.loads(a["groups_cache"] or "[]"):
                x = groups.setdefault(g["id"], {**g, "accs": []})
                x["accs"].append(a["id"])
                x["ro"] = x["ro"] and g["ro"]
                x["slow"] = max(x.get("slow", 0), g.get("slow", 0))
        return {"enabled": self.enabled, "why": self.why, "accs": accs, "max_acc": self.max_acc(uid),
                "run": bool(r["run"]), "today": sum(a["today"] for a in accs), "every": c["every"],
                "limit": c["limit"], "sel": c["groups"], "groups": list(groups.values()),
                "msg": self.msg_view(r), "last": (r["last"] or 0) * 1000,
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
            self.ex("UPDATE ah_acc SET session=?, name=?, status='ok', until=0 WHERE id=?", enc, name, same["id"])
            aid = same["id"]
        else:
            cur = self.db.execute("INSERT INTO ah_acc(user_id, session, phone, name, added) VALUES(?,?,?,?,?)",
                                  (uid, enc, masked, name, time.time()))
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
        ok = [a for a in self.accs(uid, alive=True) if a["status"] == "ok"
              and (a["today"] if a["day"] == day else 0) < self.acc_limit(a, limit)][:self.max_acc(uid)]
        return ok[rot % len(ok)] if ok else None

    async def send_plain(self, cl, gid, txt, sig, ents, f):
        for strip in (False, True):
            ent = tl_entities(ents, strip) or None
            try:
                if f:
                    cap = (txt + sig)[:1024]
                    await cl.send_file(gid, f, caption=cap, formatting_entities=ent if txt else None,
                                       link_preview=False, parse_mode=None if ent else "md")
                else:
                    await cl.send_message(gid, (txt + sig)[:4096], formatting_entities=ent, link_preview=False,
                                          parse_mode=None if ent else "md")
                return
            except _errs("DocumentInvalidError", "EntityBoundsInvalidError", "MessageEmptyError"):
                if strip:
                    raise

    async def send_inline(self, cl, uid, gid):
        """Tugmali xabar: akkaunt botning inline natijasini guruhga yuboradi. Bo'lmasa False."""
        try:
            res = await cl.inline_query(self.bot_username(), f"ah{uid}", entity=gid)
            if not res:
                return False
            await res[0].click(gid)
            return True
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

    def once(self, key, sec=86400):
        if time.time() - self._once.get(key, 0) < sec:
            return False
        self._once[key] = time.time()
        return True

    async def round(self, uid):
        r = self.row(uid)
        c = self.cfg(r)
        m = json.loads(r["msg"] or "{}")
        if m.get("src") == "bot":
            txt, ents, btns = m.get("text") or "", m.get("ents") or [], m.get("btns") or []
        else:                                                   # eski formatdagi xabar
            txt = (m.get("txt") if m.get("src") == "saved" else m.get("app_txt") or m.get("txt") or "")
            ents, btns = [], []
        f = m.get("file") if m.get("file") and os.path.exists(m.get("file")) else None
        if m.get("src") == "bot" and m.get("type") != "text" and not f:
            return
        if (not txt.strip() and not f) or not c["groups"]:
            return
        day = self.day()
        acc = self.pick_acc(uid, r["rot"] or 0, day, c["limit"])
        if not acc:
            if not self.accs(uid, alive=True):
                self.upd(uid, run=0)
                await self.tell(uid, "📤 Avto xabar to'xtadi: ulangan akkaunt qolmadi.")
            return
        cl = await self.client(acc)
        if not cl:
            return
        today = acc["today"] if acc["day"] == day else 0
        limit = self.acc_limit(acc, c["limit"])
        sig = "" if self.is_pro(uid) else f"\n\n{self.sig()}"
        cache = {g["id"]: g for g in json.loads(acc["groups_cache"] or "[]")}
        sent = 0
        stop = None
        for gid in c["groups"]:
            g = cache.get(gid)
            if not g or g.get("ro"):
                continue
            if today >= limit or not self.row(uid)["run"]:
                break
            if self.slow.get((acc["id"], gid), 0) > time.time():
                continue
            try:
                via = False
                if btns and time.time() - self.no_inline.get(0, 0) > 3600:       # 🔘 tugmali — botning inline rejimi orqali
                    via = await self.send_inline(cl, uid, gid)
                if not via:
                    await self.send_plain(cl, gid, txt, sig, ents, f)
                today += 1
                sent += 1
                self.log_send(uid, acc["id"], gid, g["n"], True)
                if g.get("slow"):
                    self.slow[(acc["id"], gid)] = time.time() + g["slow"]
            except _errs("SlowModeWaitError") as e:                  # 🐢 slow mode — navbatini kutamiz
                self.slow[(acc["id"], gid)] = time.time() + getattr(e, "seconds", 60)
                self.log_send(uid, acc["id"], gid, g["n"], False, "slow mode")
            except _errs("PeerFloodError") as e:                      # 🛑 Telegram spam cheklovi
                stop = ("limited", "Telegram akkauntingizga vaqtincha spam cheklovi qo'ydi")
                self.log_send(uid, acc["id"], gid, g["n"], False, "spam cheklovi")
                break
            except _errs("FloodWaitError") as e:
                sec = getattr(e, "seconds", 60)
                self.log_send(uid, acc["id"], gid, g["n"], False, f"kutish {sec} s")
                if sec > 3600:
                    stop = ("limited", f"Telegram {sec // 3600} soatga kutishni so'radi")
                else:
                    await asyncio.sleep(min(sec, 600))
                break
            except _errs("AuthKeyUnregisteredError", "UserDeactivatedError", "UserDeactivatedBanError",
                         "SessionRevokedError", "AuthKeyDuplicatedError") as e:
                await self.kill(acc, "akkaunt bloklangan yoki undan chiqib ketilgan")
                return
            except _errs("ChatWriteForbiddenError", "UserBannedInChannelError", "ChannelPrivateError",
                         "ChatAdminRequiredError", "ChatRestrictedError", "ChatSendMediaForbiddenError") as e:
                g["ro"] = True
                self.log_send(uid, acc["id"], gid, g["n"], False, "yozish yopiq")
            except Exception as e:
                log.info("avto %s → %s: %s", uid, gid, e)
                self.log_send(uid, acc["id"], gid, g["n"], False, type(e).__name__)
            await asyncio.sleep(random.uniform(20, 60))   # akkaunt xavfsizligi uchun tanaffus
        self.ex("UPDATE ah_acc SET today=?, day=?, groups_cache=? WHERE id=?", today, day,
                json.dumps(list(cache.values()), ensure_ascii=False), acc["id"])
        self.upd(uid, last=time.time(), rot=(r["rot"] or 0) + 1, sent_total=(r["sent_total"] or 0) + sent)
        if stop:                                                       # 🛡 akkaunt himoyasi
            self.ex("UPDATE ah_acc SET status=?, until=? WHERE id=?", stop[0], time.time() + 86400, acc["id"])
            others = [a for a in self.accs(uid, alive=True) if a["id"] != acc["id"] and a["status"] == "ok"]
            if not others:
                self.upd(uid, run=0)
            await self.tell(uid, f"🛡 <b>Akkaunt himoyasi:</b> {stop[1]}.\n<b>{acc['name']}</b> orqali yuborish 24 soatga "
                                 f"to'xtatildi{'' if others else ' va Avto xabar o‘chirildi'}. "
                                 "Akkauntingiz xavfsizligi uchun shunday qilindi.")
        elif today >= limit and len(self.accs(uid, alive=True)) <= 1:
            await self.tell(uid, f"📤 Avto xabar: bugungi limit ({limit} ta) tugadi. Ertaga o'zi davom etadi.")

    async def _round_safe(self, uid):
        try:
            await self.round(uid)
        except Exception as e:
            log.warning("avto round %s: %s", uid, e)
            if self.on_error:
                await self.on_error(f"avto round {uid}: {e!r}")
        finally:
            self.busy.discard(uid)

    async def loop(self):
        while True:
            try:
                for r in self.q("SELECT * FROM ah WHERE run=1"):
                    uid = r["user_id"]
                    if uid in self.busy:
                        continue
                    if time.time() - (r["last"] or 0) >= self.cfg(r)["every"] * 60:
                        self.busy.add(uid)
                        asyncio.create_task(self._round_safe(uid))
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
                return jres({"ok": False, "error": "⭐ PRO bilan 3 tagacha akkaunt ulash mumkin" if not self.is_pro(uid)
                             else "Ko'pi bilan 3 ta akkaunt"})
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
            if "every" in body:
                c["every"] = int(body["every"]) if int(body["every"]) in EVERY else 30
            if "limit" in body:
                c["limit"] = int(body["limit"]) if int(body["limit"]) in LIMITS else 100
            if "sel" in body:
                c["groups"] = [int(x) for x in body["sel"]][:300]
            kw = {"cfg": json.dumps(c)}
            self.upd(uid, **kw)
            return jres({"ok": True})

        @need_auth
        async def run(request, user, body):
            uid = user["id"]
            on = bool(body.get("on"))
            if on and not self.accs(uid, alive=True):
                return jres({"ok": False, "error": "Avval akkauntni ulang"})
            if on and not self.get_content(uid):
                return jres({"ok": False, "error": "Avval xabarni botga yuboring"})
            self.upd(uid, run=int(on), **({"last": 0} if on else {}))
            return jres({"ok": True, "ah": self.state(uid)})

        for path, fn in (("code", code), ("login", login), ("logout", logout), ("groups", groups),
                         ("save", save), ("run", run)):
            app.router.add_post(f"/api/ah/{path}", fn)
