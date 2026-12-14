"""
💎 Premium (custom) emoji — bot xabarlarida, tugmalarda va Web App'da.

Qanday ishlaydi:
  • Bot egasida Telegram Premium bo'lsa (Bot API 9.4+), bot xabarlarida premium emoji ishlata oladi.
  • Ega botga  /emoji  buyrug'i bilan premium emojilarni yuboradi — bot ularni eslab qoladi:
        /emoji 💎🎁🏆               → har bir premium emoji o'zining "asl" emojisi o'rniga ishlatiladi
        /emoji 💎=<premium emoji>    → aniq qaysi oddiy emoji o'rniga ekanini ko'rsatish
        /emoji_reset                 → hammasini o'chirish
  • Shundan so'ng bot yuboradigan BARCHA HTML xabarlarda shu oddiy emojilar avtomatik
    premium emojiga almashadi, tugmalar boshidagi emoji esa tugma belgisi (icon) bo'ladi.
  • Web App  GET /emoji/{id}  orqali emoji faylini oladi: animatsiyali (Lottie JSON),
    video (webm) yoki rasm (webp) — va uni xuddi Telegram'dagidek o'ynatadi.

Hech narsa sozlanmagan bo'lsa — hech narsa o'zgarmaydi (oddiy emojilar qoladi).
Biror xato bo'lsa ham xabar baribir yuboriladi (premium emojisiz).
"""

import gzip
import io
import json
import logging
import re
import unicodedata
from pathlib import Path

from aiohttp import web
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.types import InlineKeyboardMarkup, MessageEntity, ReplyKeyboardMarkup

log = logging.getLogger("premium")

_TG_EMOJI = re.compile(r'<tg-emoji[^>]*>(.*?)</tg-emoji>', re.S)
_EMOJI_ERR = ("ENTITY_TEXT_INVALID", "DOCUMENT_INVALID", "CUSTOM_EMOJI", "EMOJI")


def is_emoji(s: str) -> bool:
    """Aynan bitta emojimi (harf, so'z yoki bir nechta emoji emas)."""
    if not s or len(s) > 12:
        return False
    pics, prev, ri = 0, "", 0
    for c in s:
        cat = unicodedata.category(c)
        if 0x1F1E6 <= ord(c) <= 0x1F1FF:           # bayroq = 2 ta harf-belgi juftligi
            ri += 1
            if ri % 2 == 1:
                pics += 1
        elif cat == "So" or 0x1F000 <= ord(c) <= 0x1FAFF:
            if not 0x1F3FB <= ord(c) <= 0x1F3FF and prev != "\u200d":
                pics += 1                       # yangi emoji boshlandi (ZWJ yoki teri rangi emas)
        elif not (cat in ("Mn", "Me", "Cf", "Sk") or c in "\u200d\ufe0f\u20e3"):
            return False
        prev = c
    return pics == 1                            # aynan BITTA emoji bo'lishi shart


def strip_tg_emoji(text):
    return _TG_EMOJI.sub(lambda m: m.group(1), text) if isinstance(text, str) else text


def _is_emoji_error(e: Exception) -> bool:
    msg = str(e).upper()
    return any(k in msg for k in _EMOJI_ERR)


class PremiumEmoji:
    def __init__(self, store_path: Path, cache_dir: Path):
        self.store_path = Path(store_path)
        self.cache_dir = Path(cache_dir)
        self.map: dict[str, str] = {}          # "💎" -> "5368324170671202286"
        self._re = None
        self.load()

    # ───────── saqlash ─────────
    def load(self):
        try:
            self.map = {k: v for k, v in json.loads(self.store_path.read_text(encoding="utf-8")).items()
                        if is_emoji(k) and str(v).isdigit()}
        except Exception:
            self.map = {}
        self._compile()

    def save(self):
        self.store_path.write_text(json.dumps(self.map, ensure_ascii=False, indent=1), encoding="utf-8")
        self._compile()

    def _compile(self):
        keys = sorted(self.map, key=len, reverse=True)
        self._re = re.compile("|".join(re.escape(k) for k in keys)) if keys else None

    # ───────── matnni almashtirish ─────────
    def html(self, text: str) -> str:
        """HTML matndagi oddiy emojilarni <tg-emoji> ga almashtiradi (teglar ichiga tegmaydi)."""
        if not self._re or not text:
            return text
        out, pos = [], 0
        # mavjud teglar va <tg-emoji>…</tg-emoji> bloklarini chetlab o'tamiz
        for m in re.finditer(r"<tg-emoji[^>]*>.*?</tg-emoji>|<[^>]+>", text, flags=re.S):
            out.append(self._re.sub(self._sub, text[pos:m.start()]))
            out.append(m.group(0))
            pos = m.end()
        out.append(self._re.sub(self._sub, text[pos:]))
        return "".join(out)

    def _sub(self, m):
        return f'<tg-emoji emoji-id="{self.map[m.group(0)]}">{m.group(0)}</tg-emoji>'

    def button(self, btn):
        """Tugma matni mapdagi emoji bilan boshlansa — uni tugma belgisi (icon) qiladi."""
        if not self._re or getattr(btn, "icon_custom_emoji_id", None):
            return btn
        m = self._re.match(btn.text or "")
        if not m:
            return btn
        rest = btn.text[m.end():].lstrip() or btn.text
        return btn.model_copy(update={"text": rest, "icon_custom_emoji_id": self.map[m.group(0)]})

    def markup(self, mk):
        if not self._re or mk is None:
            return mk
        if isinstance(mk, InlineKeyboardMarkup):
            return mk.model_copy(update={"inline_keyboard": [[self.button(b) for b in row] for row in mk.inline_keyboard]})
        if isinstance(mk, ReplyKeyboardMarkup):
            return mk.model_copy(update={"keyboard": [[self.button(b) for b in row] for row in mk.keyboard]})
        return mk

    # ───────── /emoji buyrug'i ─────────
    def learn(self, text: str, entities: list[MessageEntity] | None) -> list[tuple[str, str]]:
        """Xabardagi premium emojilarni o'rganadi. [(oddiy_emoji, id), …] qaytaradi."""
        learned = []
        ents = [e for e in (entities or []) if e.type == "custom_emoji" and e.custom_emoji_id]
        for e in ents:
            alt = e.extract_from(text)
            # "💎=<premium>" yoki "💎 <premium>" — oldidagi oddiy emoji kalit bo'ladi
            u16 = text.encode("utf-16-le")
            before = u16[: e.offset * 2].decode("utf-16-le").rstrip(" =:→-")
            prev = re.search(r"(\S+)$", before)
            key = alt
            if prev:
                cand = prev.group(1)
                cand_start = len(before) - len(cand)
                in_entity = any(
                    o.offset <= len(before[:cand_start].encode("utf-16-le")) // 2 < o.offset + o.length for o in ents)
                if not in_entity and not cand.startswith("/") and is_emoji(cand):
                    key = cand
            if not is_emoji(key):
                continue
            self.map[key] = e.custom_emoji_id
            learned.append((key, e.custom_emoji_id))
        if learned:
            self.save()
        return learned

    # ───────── Web App uchun fayl ─────────
    async def file_response(self, bot, eid: str) -> web.Response:
        if not eid.isdigit() or eid not in self.map.values():
            raise web.HTTPNotFound()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        for ext, ctype in (("json", "application/json"), ("webm", "video/webm"), ("webp", "image/webp")):
            f = self.cache_dir / f"{eid}.{ext}"
            if f.exists():
                return web.FileResponse(f, headers={"Content-Type": ctype, "Cache-Control": "public, max-age=604800"})
        try:
            st = (await bot.get_custom_emoji_stickers(custom_emoji_ids=[eid]))[0]
            buf = io.BytesIO()
            await bot.download(st.file_id, destination=buf)
            raw = buf.getvalue()
            if st.is_animated:                      # .tgs = gzip qilingan Lottie JSON
                raw, ext, ctype = gzip.decompress(raw), "json", "application/json"
            elif st.is_video:
                ext, ctype = "webm", "video/webm"
            else:
                ext, ctype = "webp", "image/webp"
            (self.cache_dir / f"{eid}.{ext}").write_bytes(raw)
            return web.Response(body=raw, headers={"Content-Type": ctype, "Cache-Control": "public, max-age=604800"})
        except Exception as e:
            log.warning("emoji %s yuklanmadi: %s", eid, e)
            raise web.HTTPNotFound()


class PremiumMiddleware(BaseRequestMiddleware):
    """Bot yuboradigan har bir so'rovda emojilarni premiumga almashtiradi. Xato bo'lsa — asl holida yuboradi."""

    def __init__(self, pe: PremiumEmoji):
        self.pe = pe

    async def __call__(self, make_request, bot, method):
        try:
            if not self.pe.map:
                raise LookupError
            upd = {}
            mode = getattr(method, "parse_mode", None)
            if mode is None or type(mode).__name__ == "Default":       # bot standart parse_mode'i
                mode = getattr(getattr(bot, "default", None), "parse_mode", None)
            is_html = str(getattr(mode, "value", mode) or "").upper().endswith("HTML")
            has_mode = "parse_mode" in getattr(type(method), "model_fields", {})   # popup/answerCallback'da HTML yo'q
            for field in ("text", "caption"):
                val = getattr(method, field, None)
                if has_mode and is_html and isinstance(val, str) and not getattr(method, "entities", None) \
                        and not getattr(method, "caption_entities", None):
                    new = self.pe.html(val)
                    if new != val:
                        upd[field] = new
            mk = getattr(method, "reply_markup", None)
            if mk is not None:
                new_mk = self.pe.markup(mk)
                if new_mk is not mk:
                    upd["reply_markup"] = new_mk
            if upd:
                try:
                    return await make_request(bot, method.model_copy(update=upd))
                except Exception as e:      # masalan: egada Premium yo'q yoki emoji ID noto'g'ri
                    log.warning("Premium emoji bilan yuborilmadi (%s) — oddiy holda yuboriladi", e)
        except Exception as e:
            log.debug("premium middleware: %s", e)
        try:
            return await make_request(bot, method)
        except Exception as e:
            # Matnning o'zida <tg-emoji> bo'lsa va Telegram uni rad etsa — oddiy emoji bilan qayta yuboramiz
            if not _is_emoji_error(e):
                raise
            upd = {f: strip_tg_emoji(getattr(method, f, None)) for f in ("text", "caption")
                   if isinstance(getattr(method, f, None), str) and "<tg-emoji" in getattr(method, f)}
            mk = getattr(method, "reply_markup", None)
            if mk is not None and hasattr(mk, "inline_keyboard"):
                upd["reply_markup"] = mk.model_copy(update={"inline_keyboard": [
                    [b.model_copy(update={"icon_custom_emoji_id": None}) for b in row] for row in mk.inline_keyboard]})
            if not upd:
                raise
            log.warning("Premium emoji rad etildi (%s) — oddiy emoji bilan yuborildi", e)
            return await make_request(bot, method.model_copy(update=upd))


def help_text(pe: PremiumEmoji) -> str:
    cur = "\n".join(f'{k} → <tg-emoji emoji-id="{v}">{k}</tg-emoji>  <code>{v}</code>' for k, v in pe.map.items())
    return ("💎 <b>Premium emojilar</b>\n\n"
            "Premium emojilarni shu buyruq bilan yuboring:\n"
            "<code>/emoji</code> + premium emojilar — har biri o'z \"asl\" emojisi o'rniga ishlatiladi\n"
            "<code>/emoji 💎=⭐</code> — 💎 o'rniga aynan shu premium emoji\n"
            "<code>/emoji_reset</code> — hammasini o'chirish\n\n"
            "⚠️ Ishlashi uchun bot egasida <b>Telegram Premium</b> bo'lishi kerak.\n\n"
            + ("<b>Hozirgi:</b>\n" + cur if cur else "Hozircha premium emoji yo'q."))
