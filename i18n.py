"""
🌐 Tillar: uz (lotin), cyr (o'zbek kirill), ru, en.

Bot o'zbekcha yozadi, chiqishda esa matn kerakli tilga o'giriladi (I18nMiddleware):
  • shaxsiy chat — foydalanuvchi ilovada tanlagan til (yoki Telegram tili)
  • guruh — guruh tili (admin ilovada tilini o'zgartirganda uning guruhlariga ham qo'yiladi)
Foydalanuvchi yuborgan matnlar (avto xabar, takroriy xabar, ega xabari) o'girilmaydi.
Kirill uchun lug'at kalitlari avtomatik transliteratsiya qilinadi.
"""

import contextvars
import json
import re
from pathlib import Path

from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.types import InlineKeyboardMarkup

LANGS = ("uz", "cyr", "ru", "en")
NO_TR = contextvars.ContextVar("no_tr", default=False)        # foydalanuvchi matni — o'girilmaydi
CUR = contextvars.ContextVar("cur_lang", default="uz")         # hozirgi yangilanish egasining tili

_MAP = {"a": "а", "b": "б", "d": "д", "f": "ф", "g": "г", "h": "ҳ", "i": "и", "j": "ж", "k": "к", "l": "л", "m": "м",
        "n": "н", "o": "о", "p": "п", "q": "қ", "r": "р", "s": "с", "t": "т", "u": "у", "v": "в", "x": "х", "y": "й",
        "z": "з", "c": "с", "w": "в"}
_AP = "'’ʻ`"


def cyrl(s):
    """O'zbek lotin → kirill (so'zma-so'z; @username, havola va QISQARTMA o'zgarmaydi)."""
    def word(w):
        if re.fullmatch(r"[A-Z]{2,}", w) or re.match(r"^@|https?|.*/|.*\.\w", w):
            return w
        o, i, L = [], 0, len(w)
        while i < L:
            c = w[i]
            lo, up = c.lower(), c != c.lower()
            nx = w[i + 1].lower() if i + 1 < L else ""
            ap = i + 1 < L and w[i + 1] in _AP

            def put(t):
                o.append(t[0].upper() + t[1:] if up else t)
            if lo == "o" and ap:
                put("ў"); i += 2; continue
            if lo == "g" and ap:
                put("ғ"); i += 2; continue
            if lo == "s" and nx == "h":
                put("ш"); i += 2; continue
            if lo == "c" and nx == "h":
                put("ч"); i += 2; continue
            if lo == "y" and nx == "o" and not ap:
                put("ё"); i += 2; continue
            if lo == "y" and nx == "u":
                put("ю"); i += 2; continue
            if lo == "y" and nx == "a":
                put("я"); i += 2; continue
            if lo == "y" and nx == "e":
                put("е"); i += 2; continue
            if lo == "e":
                put("э" if i == 0 else "е"); i += 1; continue
            if c in _AP and i > 0:
                o.append("ъ"); i += 1; continue
            m = _MAP.get(lo)
            o.append((m.upper() if up else m) if m else c)
            i += 1
        return "".join(o)
    return re.sub(r"[@\w./:'’ʻ`-]+", lambda m: word(m.group(0)) if re.search(r"[A-Za-z]", m.group(0)) else m.group(0), s)


NUM = re.compile(r"\d[\d\s]*\d|\d")


class Translator:
    def __init__(self, tsv_path):
        rows = []
        for line in Path(tsv_path).read_text(encoding="utf-8").splitlines():
            p = line.split("\t")
            if len(p) == 3 and p[0].strip():
                rows.append(p)
        self.rows = rows
        self.exact, self.rx, self.map = {}, {}, {}
        self.extra = {}
        self.build()

    def build(self):
        for lang in ("cyr", "ru", "en"):
            col = {"ru": 1, "en": 2}.get(lang)
            m = {r[0]: (r[col] if col else cyrl(r[0])) for r in self.rows}
            for k, v in self.extra.items():               # ega matnlari (faqat kirill uchun)
                if lang == "cyr":
                    m.setdefault(k, cyrl(k))
            self.map[lang] = m
            long_ = sorted((k for k in m if len(k) >= 4 and (" " in k or len(k) >= 5 or k.endswith(":"))),
                           key=len, reverse=True)
            self.rx[lang] = re.compile(
                r"(?<![\w'’ʻ])(?:" + "|".join(re.escape(k).replace("\\#", "#").replace("#", r"(?:\d[\d\s]*\d|\d)")
                                             for k in long_) + r")(?![\w'’ʻ])") if long_ else None

    def set_extra(self, texts):
        """Ega yozgan shablonlar — kirillga avtomatik o'giriladi."""
        new = {}
        for t in texts:
            for line in str(t or "").splitlines():
                for part in re.split(r"\{[^}]*\}", line):
                    part = part.strip(" ,.!?«»👇🎉")
                    if len(part) >= 4 and re.search(r"[A-Za-z]{2}", part):
                        new[part] = 1
        if new != self.extra:
            self.extra = new
            self.build()

    def _seg(self, s, lang):
        if not re.search(r"[A-Za-z]", s):
            return s
        s = s.replace("&#x27;", "'").replace("&#39;", "'")
        m = self.map[lang]
        core = s.strip(" \t\n·•|,;:—–-()\"«»!?.…👇👆🎉✅❌⚠️⛔❗📩🔇🔊➖➕↩️🛡👤👮🔎📝⏰⏱🔒🔓📌🆔🔗💎📅🗓👋💬🏆👥🎖🙋🔞📢📜🤖")
        if core and core in m and core != s.strip():
            return s.replace(core, m[core], 1)
        if s.strip() in m:
            return s.replace(s.strip(), m[s.strip()], 1)
        rx = self.rx[lang]
        if not rx:
            return s

        def rep(mt):
            g = mt.group(0)
            nums = NUM.findall(g)
            t = m.get(NUM.sub("#", g))
            if t is None:
                return g
            it = iter(nums)
            return re.sub("#", lambda _: next(it, "#"), t)
        return rx.sub(rep, s)

    def tr(self, text, lang):
        if not text or lang not in self.map:
            return text
        out, pos = [], 0
        for mt in re.finditer(r"<[^>]+>", text):
            out.append(self._seg(text[pos:mt.start()], lang))
            out.append(mt.group(0))
            pos = mt.end()
        out.append(self._seg(text[pos:], lang))
        return "".join(out)


class I18nMiddleware(BaseRequestMiddleware):
    """Bot yuboradigan matnlarni qabul qiluvchining tiliga o'giradi."""

    def __init__(self, tr: Translator, lang_of):
        self.t, self.lang_of = tr, lang_of

    def _kb(self, mk, lang):
        if not isinstance(mk, InlineKeyboardMarkup):
            return mk
        rows = [[b.model_copy(update={"text": self.t.tr(b.text, lang)}) if b.text else b for b in row]
                for row in mk.inline_keyboard]
        return mk.model_copy(update={"inline_keyboard": rows})

    async def __call__(self, make_request, bot, method):
        try:
            if NO_TR.get():
                return await make_request(bot, method)
            cid = getattr(method, "chat_id", None)
            lang = self.lang_of(cid) if cid is not None else CUR.get()
            if lang and lang != "uz":
                upd = {}
                for f in ("text", "caption"):
                    v = getattr(method, f, None)
                    if isinstance(v, str) and not getattr(method, "entities", None) and not getattr(method, "caption_entities", None):
                        nv = self.t.tr(v, lang)
                        if nv != v:
                            upd[f] = nv
                mk = getattr(method, "reply_markup", None)
                if mk is not None:
                    nk = self._kb(mk, lang)
                    if nk is not mk:
                        upd["reply_markup"] = nk
                if upd:
                    method = method.model_copy(update=upd)
        except Exception:
            pass
        return await make_request(bot, method)
