/* 👑 Yordamchi — Ega paneli. Bu fayl faqat bot egasiga (Telegram imzosi tekshirilgach) beriladi. */
(() => {
  const Q = window.QR, { $, esc, N } = Q;
  const DEMO_STATE = {
    stats: { users: 1842, users_today: 37, blocked: 64, groups: 126, channels: 18, members: 284310, pro: 23, refs: 412,
             spam_today: 958, ah: { acc: 41, run: 17 } },
    settings: { bot_name: "Yordamchi", guides_text: "🎬 <b>Video qo'llanmalar</b>\n\nKerakli bo'limni tanlang — qo'llanma kanalimizda ochiladi 👇",
      guides: [{ t: "🛡 Himoyani sozlash", u: "https://t.me/Yordamchi_qollanma/2" }, { t: "📢 Majburiy obuna ulash", u: "https://t.me/Yordamchi_qollanma/3" },
               { t: "📥 Zayavkalarni qabul qilish", u: "https://t.me/Yordamchi_qollanma/4" }], features: ["⚡ Guruhingizni to'liq boshqarish", "🛡 Spam va reklamadan himoya",
      "📢 Majburiy obuna ulash", "📥 Zayavkalarni avtomatik tasdiqlash", "⏰ Avto xabar yuborish",
      "🕵️ Admin nomidan firibgarlik qilganlarni chiqaradi"], ...Q.TPL,
      txt_join_wait: "⏳ {ism}, «{guruh}» ga so'rovingiz adminlarga yuborildi. Tez orada ko'rib chiqiladi." },
    groups: [["Toshkent bozori", 48210, "group"], ["Kitobai | Kanal", 12400, "channel"], ["Kitobxonlar | Muhokama", 4820, "group"],
             ["Toshkent IT hamjamiyati", 1930, "group"], ["Oilaviy guruh", 34, "group"]]
      .map(([name, mem, type], i) => ({ id: -100 - i, name, mem, type, active: 1 })),
    volume: true };
  let S = null, tgt = "users";

  const TPLS = [["txt_force", "📢 Majburiy obuna ogohlantirishi", "{ism}"], ["txt_wel", "👋 Salomlashuv", "{ism} · {guruh} · {soni}"],
    ["txt_captcha", "🤖 Kapcha xabari", "{ism}"], ["txt_join_ok", "📥 Zayavka qabul qilinganda", "{ism} · {guruh}"],
    ["txt_join_wait", "⏳ Zayavka ko'rib chiqilayotganda", "{ism} · {guruh}"], ["txt_quiz", "🧩 Zayavka savoli oldidan", "{ism} · {guruh}"]];

  function ensurePage() {
    if ($("own")) return;
    document.querySelector(".wrap").insertAdjacentHTML("beforeend", `<section class="page sub" id="own">
      <div class="ph"><button class="back" id="ownBack">‹</button><div><h1>👑 Ega paneli</h1><p>Faqat sizga ko'rinadi</p></div></div>
      <div id="ownB"><div class="empty">⏳ Yuklanmoqda…</div></div></section>`);
    Q.PARENT.own = "prof";
    $("ownBack").onclick = () => Q.go("prof");
  }

  const stat = (e, v, t, sub = "") => `<div class="sc"><div class="row1"><div class="ic i1">${e}</div>${sub ? `<span class="tr">${sub}</span>` : ""}</div><b>${v}</b><span>${t}</span></div>`;

  function startPreview() {
    const f = S.settings.features.filter(x => x.trim()).map(x => "• " + esc(x)).join("\n");
    return `<span class="nm">🛡 ${esc(S.settings.bot_name)}</span>✨ Xush kelibsiz, ${esc(Q.tg?.initDataUnsafe?.user?.first_name || "Sherzodbek")}!
👑 Guruh boshqaruvi — ${esc(S.settings.bot_name)} bot orqali

✅ Bot nima qila oladi:
<span class="bq">${f}</span>

💡 Boshlash uchun botni guruhga admin qiling!<em>hozir</em>`;
  }

  function render() {
    const s = S.stats, st = S.settings;
    $("ownB").innerHTML = `
      ${S.volume ? "" : `<div class="vbar">⚠️<span><b>Volume ulanmagan!</b> Qayta ishga tushganda ma'lumotlar o'chadi. Railway → + Add → Volume → <code>/data</code></span></div>`}
      <div class="stats">
        ${stat("👤", N(s.users), "foydalanuvchi", s.users_today ? `+${N(s.users_today)} bugun` : "")}
        ${stat("👥", N(s.groups), "guruh", s.channels ? `+${N(s.channels)} kanal` : "")}
        ${stat("🙋", N(s.members), "jami a'zo")}
        ${stat("🧹", N(s.spam_today), "bugun spam")}
        ${stat("⭐", N(s.pro), "PRO foydalanuvchi", `${N(s.refs)} taklif`)}
        ${stat("📤", N(s.ah.run) + " / " + N(s.ah.acc), "avto xabar ishlamoqda")}
      </div>

      <div class="lbl">/start xabari</div>
      <div class="card">
        <h3>🏷 Bot nomi</h3><input class="in" id="oName" maxlength="40" value="${esc(st.bot_name)}" style="margin-top:10px">
        <h3 style="margin-top:18px">✅ "Bot nima qila oladi" ro'yxati</h3><p class="hint" style="margin-top:3px">Iqtibos ichida chiqadi</p>
        <div id="oFeat" style="display:grid;gap:6px;margin-top:10px">${st.features.map((f, i) => `<div class="add" style="margin:0"><input class="in" data-f="${i}" maxlength="80" value="${esc(f)}"><button class="btn sm gh" data-fx="${i}" style="color:var(--bad)">✕</button></div>`).join("")}</div>
        <button class="btn gh" id="oAddF" style="margin-top:8px;min-height:46px">➕ Qator qo'shish</button>
        <div class="pv"><div class="bub" id="oPv"></div><div class="kb"><div>🛡 Boshqaruv paneli</div><div>🎬 Video qo'llanma</div><div>➕ Guruhga qo'shish</div></div></div>
      </div>

      <div class="lbl">Bot xabarlari</div>
      <div class="card">${TPLS.map(([k, t, h]) => `<h3 style="margin-top:${k === "txt_force" ? 0 : 16}px">${t}</h3><textarea class="in" data-t="${k}" maxlength="1000" style="margin-top:8px;min-height:86px">${esc(st[k] || "")}</textarea><p class="hint" style="margin-top:4px">${h}</p>`).join("")}</div>
      <div class="lbl">🎬 Video qo'llanma tugmalari</div>
      <div class="card"><p class="hint">/start dagi "🎬 Video qo'llanma" bosilganda bot shu tugmalar bilan xabar yuboradi. Har bir tugma kanaldagi qo'llanma postini ochadi.</p>
        <div id="oGd" style="display:grid;gap:10px;margin-top:12px">${(st.guides || []).map((g, i) => `<div style="background:var(--bg);border-radius:16px;padding:10px;display:grid;gap:6px">
          <div class="add" style="margin:0"><input class="in" data-gt="${i}" maxlength="60" placeholder="🛡 Himoyani sozlash" value="${esc(g.t)}"><button class="btn sm gh" data-gx="${i}" style="color:var(--bad)">✕</button></div>
          <input class="in" data-gu="${i}" maxlength="300" placeholder="https://t.me/kanal/12" value="${esc(g.u)}" style="font-size:13px"></div>`).join("")}</div>
        <button class="btn gh" id="oAddG" style="margin-top:8px;min-height:46px">➕ Tugma qo'shish</button>
        <h3 style="margin-top:16px">Xabar matni</h3><textarea class="in" id="oGdT" maxlength="600" style="margin-top:8px;min-height:70px">${esc(st.guides_text || "")}</textarea>
        <div class="pv"><div class="bub" id="oGPv"></div><div class="kb" id="oGK"></div></div></div>
      <button class="btn" id="oSave">💾 Hammasini saqlash</button>
      <button class="btn gh" id="oBak" style="margin-top:8px">📦 Zaxira nusxani botga yuborish</button>


      <div class="lbl">📨 Xabar yuborish</div>
      <div class="card"><div class="seg" id="oTg" style="margin-top:0"><button data-t="users" class="${tgt === "users" ? "on" : ""}">👤 Foydalanuvchilarga</button><button data-t="groups" class="${tgt === "groups" ? "on" : ""}">👥 Guruhlarga</button></div>
        <textarea class="in" id="oMsg" maxlength="3500" placeholder="Xabar matni…" style="margin-top:12px"></textarea>
        <button class="btn" id="oSend" style="margin-top:10px">📨 Yuborish</button></div>

      <div class="lbl">📋 Guruh va kanallar · ${S.groups.length}</div>
      <div class="card" style="padding:6px 16px">${S.groups.map(g => `<div class="lg" data-g="${g.id}" style="cursor:pointer;${g.active ? "" : "opacity:.45"}">${Q.av(g.name)}<div class="x"><b>${g.type === "channel" ? "📢 " : ""}${esc(g.name)}</b><small>${N(g.mem)} ${g.type === "channel" ? "obunachi" : "a'zo"}${g.active ? "" : " · bot chiqarilgan"}</small></div><time>›</time></div>`).join("") || `<p class="hint" style="padding:12px 0">Hali guruh yo'q</p>`}</div>

      <div class="lbl">💎 Premium emoji</div>
      <div class="card"><p class="hint">Botga yozing:<br><code>/emoji_bot</code> + premium emojilar — bot xabarlari va tugmalari uchun<br><code>/emoji_app</code> + premium emojilar — Web App uchun<br><code>/emoji_reset bot</code> · <code>/emoji_reset app</code> — tozalash</p></div>`;

    const pv = () => { $("oPv").innerHTML = startPreview(); };
    pv();
    const gpv = () => { $("oGPv").innerHTML = `<span class="nm">🤖 ${esc(st.bot_name)}</span>${(st.guides_text || "").replace(/</g, "&lt;").replace(/&lt;(\/?)(b|i)>/g, "<$1$2>")}<em>hozir</em>`;
      $("oGK").innerHTML = (st.guides || []).filter(g => g.t.trim()).map(g => `<div>${esc(g.t)} ↗</div>`).join("") || `<div style="opacity:.6">Tugma yo'q — "tez orada" chiqadi</div>`; };
    gpv();
    $("oGd").querySelectorAll("[data-gt]").forEach(i => i.oninput = () => { st.guides[+i.dataset.gt].t = i.value; gpv(); });
    $("oGd").querySelectorAll("[data-gu]").forEach(i => i.oninput = () => { st.guides[+i.dataset.gu].u = i.value.trim(); });
    $("oGd").querySelectorAll("[data-gx]").forEach(b => b.onclick = () => { st.guides.splice(+b.dataset.gx, 1); render(); });
    $("oAddG").onclick = () => { st.guides = st.guides || []; if (st.guides.length >= 20) return Q.toast("20 tadan ko'p bo'lmaydi"); st.guides.push({ t: "", u: "https://t.me/" }); render(); };
    $("oGdT").oninput = () => { st.guides_text = $("oGdT").value; gpv(); };
    $("oBak").onclick = async () => { if (Q.DEMO) return Q.ok("📦 Zaxira nusxa botga yuborildi"); const r = await Q.API("owner/backup", {}); r.ok ? Q.ok("📦 Zaxira nusxa botga yuborildi") : Q.toast("❌ " + (r.error || "Xato")); };
    $("oName").oninput = () => { st.bot_name = $("oName").value; pv(); };
    $("oFeat").querySelectorAll("[data-f]").forEach(i => i.oninput = () => { st.features[+i.dataset.f] = i.value; pv(); });
    $("oFeat").querySelectorAll("[data-fx]").forEach(b => b.onclick = () => { st.features.splice(+b.dataset.fx, 1); render(); });
    $("oAddF").onclick = () => { if (st.features.length >= 12) return Q.toast("12 tadan ko'p bo'lmaydi"); st.features.push(""); render(); $("oFeat").querySelector(`[data-f="${st.features.length - 1}"]`)?.focus(); };
    document.querySelectorAll("#ownB [data-t]").forEach(t => { if (t.tagName === "TEXTAREA") t.oninput = () => { st[t.dataset.t] = t.value; }; });
    $("oSave").onclick = async () => {
      if (!st.bot_name.trim()) { Q.hap("error"); return Q.toast("🏷 Bot nomini yozing"); }
      const bad = (st.guides || []).find(g => g.t.trim() && !/^(https:\/\/|tg:\/\/)/.test(g.u));
      if (bad) { Q.hap("error"); return Q.toast(`🔗 «${bad.t}» havolasi https:// bilan boshlansin`); }
      const body = { settings: { bot_name: st.bot_name.trim(), features: st.features.filter(x => x.trim()),
        guides: (st.guides || []).filter(g => g.t.trim()), guides_text: st.guides_text || "",
        ...Object.fromEntries(TPLS.map(([k]) => [k, st[k] || ""])) } };
      if (!Q.DEMO) { const r = await Q.API("owner/save", body); if (!r.ok) return Q.toast("❌ Saqlanmadi"); }
      Q.TPL = { ...Q.TPL, ...body.settings }; Q.ok("💾 Saqlandi — /start va bot xabarlari yangilandi");
    };
    $("oTg").onclick = e => { const b = e.target.closest("button"); if (!b) return; tgt = b.dataset.t; $("oTg").querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b)); Q.tick(); };
    $("oSend").onclick = async () => {
      const text = $("oMsg").value.trim(); if (!text) { Q.hap("error"); return Q.toast("✍️ Matn yozing"); }
      const n = tgt === "users" ? s.users - s.blocked : s.groups;
      if (!await Q.ask("📨", "Xabarni yuborasizmi?", `${N(n)} ta ${tgt === "users" ? "foydalanuvchiga" : "guruhga"} yuboriladi. Buni to'xtatib bo'lmaydi.`, "📨 Ha, yuborish", false)) return;
      if (!Q.DEMO) { const r = await Q.API("owner/broadcast", { text, target: tgt }); if (!r.ok) return Q.toast("❌ " + (r.error || "Xato")); }
      $("oMsg").value = ""; Q.ok("📨 Yuborish boshlandi — natija botga keladi");
    };
    document.querySelectorAll("#ownB [data-g]").forEach(r => r.onclick = async () => {
      const g = S.groups.find(x => String(x.id) === r.dataset.g); if (!g || !g.active) return;
      if (!await Q.ask("🚪", "Botni chiqarasizmi?", `Bot «${esc(g.name)}» dan chiqib ketadi.`, "🚪 Chiqarish")) return;
      if (!Q.DEMO) await Q.API("owner/leave", { gid: g.id });
      g.active = 0; Q.ok("🚪 Bot chiqarildi"); render();
    });
  }

  window.OWNER = {
    async open() {
      ensurePage(); Q.go("own");
      if (Q.DEMO) S = JSON.parse(JSON.stringify(DEMO_STATE));
      else { const r = await Q.API("owner/state", {}); if (!r.ok) { $("ownB").innerHTML = `<div class="empty">❌ Yuklab bo'lmadi</div>`; return; } S = r; }
      render();
    }
  };
})();
