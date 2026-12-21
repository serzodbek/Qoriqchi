/* 👑 Yordamchi — Ega paneli. Bu fayl faqat bot egasiga (Telegram imzosi tekshirilgach) beriladi.
   Avto xabar kabi alohida rejim: o'z pastki menyusi bor — Panel · Xabar · Guruhlar · Sozlamalar. */
(() => {
  const Q = window.QR, { $, esc, N } = Q;
  const DEMO_STATE = {
    stats: { users: 1842, users_today: 37, blocked: 64, groups: 126, channels: 18, members: 284310, pro: 23, refs: 412,
             spam_today: 958, ah: { acc: 41, run: 17 }, st_acc: 2, hlp: 3, sup_unread: 1, cat_wait: 1, health: { up: 302400, err: 3, db: 4823449, opens: 214, bk: String(Math.floor(Date.now() / 1000) - 7200) }, news: null },
    settings: { bot_name: "Yordamchi", guides_text: "🎬 <b>Video qo'llanmalar</b>\n\nKerakli bo'limni tanlang — qo'llanma kanalimizda ochiladi 👇",
      guides: [{ t: "🛡 Himoyani sozlash", u: "https://t.me/Yordamchi_qollanma/2" }, { t: "📢 Majburiy obuna ulash", u: "https://t.me/Yordamchi_qollanma/3" },
               { t: "📥 Zayavkalarni qabul qilish", u: "https://t.me/Yordamchi_qollanma/4" }], features: ["⚡ Guruhingizni to'liq boshqarish", "🛡 Spam va reklamadan himoya",
      "📢 Majburiy obuna ulash", "📥 Zayavkalarni avtomatik tasdiqlash", "⏰ Avto xabar yuborish",
      "🕵️ Admin klonlarini aniqlaydi"], ...Q.TPL,
      txt_join_wait: "⏳ {ism}, «{guruh}» ga so'rovingiz adminlarga yuborildi. Tez orada ko'rib chiqiladi." },
    groups: [["Toshkent bozori", 48210, "group"], ["Kitobai | Kanal", 12400, "channel"], ["Kitobxonlar | Muhokama", 4820, "group"],
             ["Toshkent IT hamjamiyati", 1930, "group"], ["Samarqand e'lonlar", 31800, "group"], ["Eski guruh", 120, "group", 0], ["Oilaviy guruh", 34, "group"]]
      .map(([name, mem, type, active = 1], i) => ({ id: -100 - i, name, mem, type, active, added: Date.now() - i * 864e6 })),
    volume: true };
  let S = null, gq = "", gf = "group";

  const TPLS = [["txt_force", "📢", "Majburiy obuna ogohlantirishi", "{ism}"], ["txt_wel", "👋", "Salomlashuv", "{ism} · {guruh} · {soni}"],
    ["txt_captcha", "🤖", "Kapcha xabari", "{ism}"], ["txt_join_ok", "📥", "Zayavka qabul qilinganda", "{ism} · {guruh}"],
    ["txt_join_wait", "⏳", "Zayavka ko'rib chiqilayotganda", "{ism} · {guruh}"], ["txt_quiz", "🧩", "Zayavka savoli oldidan", "{ism} · {guruh}"],
    ["guides_text", "🎬", "Video qo'llanma xabari", ""]];
  const ICON = {
    home: '<path d="M9 14 4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/>',
    panel: '<path d="M3 3v18h18"/><path d="M7 15l4-4 3 3 5-6"/>',
    msg: '<path d="m21 3-9.5 9.5"/><path d="M21 3 14.5 21l-3-8.5L3 9.5z"/>',
    gr: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7"/><path d="M18 14.5a6.5 6.5 0 0 1 3.5 5.5"/>',
    set: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>' };
  const svg = k => `<span class="e"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICON[k]}</svg></span>`;

  function ensure() {
    if ($("own")) return;
    document.querySelector(".wrap").insertAdjacentHTML("beforeend", `
      <section class="page" id="own"><h1 class="h1">👑 Ega paneli</h1><p class="lead">Faqat sizga ko'rinadi</p><div id="owB"></div></section>
      <section class="page" id="ownMsg"><h1 class="h1">Xabar yuborish</h1><p class="lead">Botda tayyorlanadi — rasm, premium emoji, tugmalar bilan</p><div id="owM"></div></section>
      <section class="page" id="ownGr"><h1 class="h1">Guruhlar</h1><p class="lead">Bot qo'shilgan guruh va kanallar</p><div id="owG"></div></section>
      <section class="page" id="ownSet"><h1 class="h1">Sozlamalar</h1><p class="lead">/start, bot xabarlari va qo'llanmalar</p><div id="owS"></div></section>
      <section class="page sub" id="ownHlp"><div class="ph"><button class="back" id="ohBack">‹</button><div><h1>🤖 Yordamchi akkauntlar</h1><p>Tekshiruv va /stats uchun — Avto xabardan alohida</p></div></div><div id="ohB"></div></section>
      <section class="page sub" id="ownCat"><div class="ph"><button class="back" id="ocBack">‹</button><div><h1>🗂 Katalog</h1><p>Tasdiqlash va ✔ belgi berish</p></div></div>
        <div class="catf" id="ocF"></div><div class="card" style="padding:2px 14px" id="ocL"></div></section>
      <section class="page sub" id="ownSup"><div class="ph"><button class="back" id="osBack">‹</button><div><h1 id="osH">🎧 Support</h1><p id="osP">Foydalanuvchilar savollari</p></div></div>
        <div id="osL"></div><div class="qrow" id="osQ"></div><div class="supc" id="osC"><label class="att" aria-label="Rasm">📎<input type="file" accept="image/*" id="osF" hidden></label><textarea id="osT" rows="1" maxlength="2000" placeholder="Javob yozing…"></textarea><button id="osS" aria-label="Yuborish">➤</button></div></section>`);
    $("ocBack").onclick = () => Q.go("own");
    $("ohBack").onclick = () => Q.go("own");
    $("osBack").onclick = () => { if (curU) { curU = null; drawSup(); } else Q.go("own"); };
    Q.supBind($("osT"), $("osS"), supSend, $("osF"));
    document.querySelector("nav").insertAdjacentHTML("beforeend", `<div class="n" id="navO">
      <button data-p="home" class="bk">${svg("home")}Bosh sahifa</button><button data-p="own">${svg("panel")}Panel</button>
      <button data-p="ownMsg">${svg("msg")}Xabar</button><button data-p="ownGr">${svg("gr")}Guruhlar</button><button data-p="ownSet">${svg("set")}Sozlamalar</button></div>`);
    document.querySelectorAll("#navO button").forEach(b => b.onclick = () => Q.go(b.dataset.p));
  }

  /* ── Panel ── */
  function drawPanel() {
    const s = S.stats, act = S.groups.filter(g => g.active);
    $("owB").innerHTML = `${S.volume ? "" : `<div class="vbar">⚠️<span><b>Volume ulanmagan!</b> Qayta ishga tushganda ma'lumotlar o'chadi. Railway → + Add → Volume → <code>/data</code></span></div>`}
      <div class="ohero"><div class="t">👤 Bot foydalanuvchilari</div><div class="big">${N(s.users)} <small>${s.users_today ? `+${N(s.users_today)} bugun` : ""}</small></div>
        <div class="chips"><div><b>${N(s.groups)}</b><span>guruh</span></div><div><b>${N(s.channels)}</b><span>kanal</span></div><div><b>${N(s.members)}</b><span>jami a'zo</span></div></div></div>
      <div class="stats">
        <div class="sc"><div class="row1"><div class="ic i6">🧹</div></div><b>${N(s.spam_today)}</b><span>bugun spam o'chirildi</span></div>
        <div class="sc"><div class="row1"><div class="ic i4">⭐</div><span class="tr">${N(s.refs)} taklif</span></div><b>${N(s.pro)}</b><span>PRO foydalanuvchi</span></div>
        <div class="sc"><div class="row1"><div class="ic i2">📤</div></div><b>${N(s.ah.run)} / ${N(s.ah.acc)}</b><span>avto xabar ishlamoqda</span></div>
        <div class="sc"><div class="row1"><div class="ic i1">🚫</div></div><b>${N(s.blocked)}</b><span>botni bloklagan</span></div>
      </div>
      <div class="sec">Tezkor amallar</div>
      <button class="bcard" data-to="ownMsg"><div class="ic i2">📨</div><div class="x"><b>Xabar yuborish</b><small>Foydalanuvchilarga yoki barcha guruhlarga</small></div><span class="chev">›</span></button>
      ${s.health ? healthCard(s.health) : ""}
      <button class="bcard" id="owNews"><div class="ic i4">🆕</div><div class="x"><b>Nima yangi</b><small>${s.news ? "Faol: " + esc(s.news.text.slice(0, 40)) + (s.news.text.length > 40 ? "…" : "") : "Foydalanuvchilarga yangilik oynasi"}</small></div><span class="chev">›</span></button>
      <button class="bcard" data-to="ownCat"><div class="ic i3">🗂</div><div class="x"><b>Katalog</b><small>${s.cat_wait ? `${N(s.cat_wait)} ta guruh tasdiq kutmoqda` : "Tasdiqlash va ✔ belgi berish"}</small></div>${s.cat_wait ? `<span class="n" style="color:var(--bad)">${N(s.cat_wait)}</span>` : `<span class="chev">›</span>`}</button>
      <button class="bcard" data-to="ownSup"><div class="ic i6">🎧</div><div class="x"><b>Support</b><small>${s.sup_unread ? `${N(s.sup_unread)} ta yangi xabar` : "Foydalanuvchilar savollari"}</small></div>${s.sup_unread ? `<span class="n" style="color:var(--bad)">${N(s.sup_unread)}</span>` : `<span class="chev">›</span>`}</button>
      <button class="bcard" data-to="ownSet"><div class="ic i5">✏️</div><div class="x"><b>Bot matnlari</b><small>/start, kutib olish, zayavka xabarlari</small></div><span class="chev">›</span></button>
      <button class="bcard" data-to="ownHlp"><div class="ic i4">🤖</div><div class="x"><b>Yordamchi akkauntlar</b><small>${s.hlp ? `${s.hlp} ta ishlayapti · premium tekshiruvi va /stats` : "Qo'shilmagan — premium tekshiruvi ishlamaydi"}</small></div><span class="n" style="color:${s.hlp ? "var(--ok)" : "var(--bad)"}">${s.hlp || 0}/10</span></button>
      <button class="bcard" id="oBak"><div class="ic i3">📦</div><div class="x"><b>Zaxira nusxa</b><small>Bazani fayl qilib botga yuborish</small></div><span class="chev">›</span></button>
      <div class="sec">Eng katta guruhlar <a data-to="ownGr">hammasi</a></div>
      <div class="card" style="padding:6px 16px">${act.slice().sort((a, b) => b.mem - a.mem).slice(0, 5).map(rowG).join("") || `<p class="hint" style="padding:12px 0">Hali guruh yo'q</p>`}</div>`;
    $("owB").querySelectorAll("[data-to]").forEach(b => b.onclick = () => Q.go(b.dataset.to));
    if ($("owNews")) $("owNews").onclick = () => newsEdit();
    $("oBak").onclick = async () => { if (Q.DEMO) return Q.ok("📦 Zaxira nusxa botga yuborildi"); const r = await Q.API("owner/backup", {}); r.ok ? Q.ok("📦 Zaxira nusxa botga yuborildi") : Q.toast("❌ " + (r.error || "Xato")); };
    bindG("owB");
  }

  /* ── 🤖 Yordamchi akkauntlar ── */
  let HL = null;
  const HL_DEMO = [{ id: 1, name: "Tekshiruv 1", phone: "+99890 *** ** 11", status: "ok", today: 4 }, { id: 2, name: "Tekshiruv 2", phone: "+99891 *** ** 22", status: "ok", today: 2 },
                   { id: 3, name: "Tekshiruv 3", phone: "+99893 *** ** 33", status: "dead", today: 0 }];
  async function drawHlp() {
    if (!HL) { $("ohB").innerHTML = `<p class="hint" style="text-align:center;padding:20px">⏳</p>`;
      if (Q.DEMO) HL = JSON.parse(JSON.stringify(HL_DEMO)); else { const r = await Q.API("owner/hlp", { act: "list" }); if (!r.ok) { $("ohB").innerHTML = `<p class="jerr">⚠️ ${esc(r.error || "Xato")}</p>`; return; } HL = r.list; } }
    const ok_ = HL.filter(a => a.status === "ok").length, alive = HL.filter(a => a.status !== "dead").length;
    $("ohB").innerHTML = `<div class="jh hlh"><div class="jt"><span>🤖 Yordamchilar</span><em class="plv">${alive}/10</em></div>
        <div class="jn"><b>${ok_ ? ok_ + " ta ishlayapti" : "Hali yo'q"}</b><span>${ok_ ? "navbat bilan ishlatiladi — har biri kuniga 40 tagacha guruhga kiradi" : "premium tekshiruvi ishlashi uchun kamida 1 ta qo'shing"}</span></div></div>
      <div class="sec">Akkauntlar</div>
      ${HL.map(a => { const [cl, t] = a.status === "dead" ? ["no", "❌ Uzilgan — o'chirib, qayta qo'shing"] : a.status === "limited" ? ["wr", "⏸ Telegram cheklovi"] : ["ok", `✅ Ishlayapti · bugun ${a.today || 0} ta kirdi`];
        return `<div class="card axa"><div class="av" style="${Q.col(a.name)}">${esc((a.name || "?")[0])}</div><div class="x"><b>${esc(a.name)}</b><small>${esc(a.phone)}</small><span class="${cl}">${t}</span></div>
          <div class="axa2"><button class="axo" data-hd="${a.id}">O'chirish</button></div></div>`; }).join("") || `<div class="axe"><div class="lg">🤖</div><b>Yordamchi akkaunt yo'q</b><p>Bu akkauntlar guruhlarga vaqtincha kirib premium a'zolarni sanaydi va /stats hisobotini tayyorlaydi.</p></div>`}
      ${alive < 10 ? `<button class="axadd" id="ohAdd">＋ Yordamchi akkaunt qo'shish · ${alive}/10</button>` : ""}
      <div class="axi"><b>💡 Bilish kerak</b><span>Yordamchi akkauntlar Avto xabarda ko'rinmaydi va reklama yubormaydi. Tekshiruvda guruhga kiradi, bot uni admin qiladi, ish tugagach o'zi chiqib ketadi. Bitta akkaunt xato bersa — keyingisi ishlatiladi. Alohida (asosiy bo'lmagan) raqamlardan foydalaning.</span></div>`;
    $("ohB").querySelectorAll("[data-hd]").forEach(b => b.onclick = async () => { const a = HL.find(x => x.id === +b.dataset.hd);
      if (!await Q.ask("🗑", "Yordamchini o'chirasizmi?", `<b style="color:var(--ink)">${esc(a.name)}</b> botdan uziladi.`, "O'chirish")) return;
      if (Q.DEMO) HL = HL.filter(x => x.id !== a.id); else { const r = await Q.API("owner/hlp", { act: "del", acc: a.id }); if (!r.ok) return Q.toast("❌ " + (r.error || "Xato")); HL = r.list; }
      Q.ok("🗑 O'chirildi"); drawHlp(); });
    if ($("ohAdd")) $("ohAdd").onclick = hlpAdd;
  }
  function hlpAdd() {
    let step = "phone", phone = "", needPw = false;
    const body = () => step === "phone"
      ? `<h2 style="margin:0 0 6px">🤖 Yordamchi qo'shish</h2><p class="hint" style="margin:0 0 14px">Telefon raqamini kiriting — Telegram kod yuboradi.</p>
         <input class="fld" id="hP" type="tel" inputmode="tel" placeholder="+998 90 123 45 67" value="${esc(phone)}"><button class="btn" id="hGo" style="margin-top:12px;width:100%">📩 Kod yuborish</button>`
      : `<h2 style="margin:0 0 6px">🔐 Kodni kiriting</h2><p class="hint" style="margin:0 0 14px">${esc(phone)} raqamiga Telegram'da kelgan kod.</p>
         <input class="fld" id="hC" inputmode="numeric" placeholder="12345">${needPw ? `<input class="fld" id="hW" type="password" placeholder="Ikki bosqichli parol" style="margin-top:10px">` : ""}
         <button class="btn" id="hGo" style="margin-top:12px;width:100%">✅ Kirish</button>`;
    const bind = () => { $("hGo").onclick = async () => { const b = $("hGo"); b.disabled = true;
      if (step === "phone") { phone = $("hP").value.trim(); if (Q.DEMO) { step = "code"; Q.sheet(body()); return bind(); }
        const r = await Q.API("owner/hlp", { act: "code", phone }); if (!r.ok) { b.disabled = false; return Q.toast("❌ " + (r.error || "Xato")); } step = "code"; Q.sheet(body()); return bind(); }
      if (Q.DEMO) { HL.push({ id: Date.now(), name: "Yangi yordamchi", phone: "+998** *** ** 00", status: "ok", today: 0 }); Q.close(); Q.ok("✅ Qo'shildi"); return drawHlp(); }
      const r = await Q.API("owner/hlp", { act: "login", code: $("hC").value, password: $("hW")?.value || "" });
      if (r.need_password && !needPw) { needPw = true; Q.sheet(body()); bind(); return Q.toast("🔐 " + (r.error || "Parolni kiriting")); }
      if (!r.ok) { b.disabled = false; return Q.toast("❌ " + (r.error || "Xato")); }
      HL = r.list; S.stats.hlp = HL.filter(a => a.status === "ok").length; Q.close(); Q.ok("✅ Yordamchi qo'shildi"); drawHlp(); }; };
    Q.sheet(body()); bind();
  }

  /* ── Xabar yuborish (botda tayyorlanadi) ── */
  function drawMsg() {
    const s = S.stats;
    $("owM").innerHTML = `
      <button class="bcard" data-t="users"><div class="ic i1">👤</div><div class="x"><b>Bot foydalanuvchilariga</b><small>Botni ochgan hamma (bloklaganlardan tashqari)</small></div><span class="n">${N(s.users - s.blocked)}</span></button>
      <button class="bcard" data-t="groups"><div class="ic i5">👥</div><div class="x"><b>Barcha guruhlarga</b><small>Bot admin bo'lgan faol guruhlar</small></div><span class="n">${N(s.groups)}</span></button>
      <div class="lbl">Qanday ishlaydi</div>
      <div class="steps"><div><i>1</i><span>Yuqoridan kimga yuborishni tanlang — bot sizga yozadi</span></div>
        <div><i>2</i><span>Botga xabarni yuboring: matn, rasm, video, 💎 premium emoji</span></div>
        <div><i>3</i><span>Kerak bo'lsa «➕ Tugma qo'shish» ni bosing</span></div>
        <div><i>4</i><span>Ko'rinishini tekshirib, «📤 Yuborish» ni bosing</span></div></div>
      <p class="hint" style="margin:0 4px">💡 Yuborish tugagach, natija (yetib bordi / bormadi) botga keladi.</p>`;
    $("owM").querySelectorAll("[data-t]").forEach(b => b.onclick = () => Q.askBot("bc", { target: b.dataset.t },
      () => Q.ok(b.dataset.t === "users" ? "📨 Namuna: xabar foydalanuvchilarga yuborildi" : "📨 Namuna: xabar guruhlarga yuborildi")));
  }

  /* ── Guruhlar ── */
  const rowG = g => `<div class="lrow" data-g="${g.id}" style="cursor:pointer;${g.active ? "" : "opacity:.45"}">${Q.av(g.name, "ga", g.ph)}<div class="x"><b>${g.type === "channel" ? "📢 " : ""}${esc(g.name)}</b><small>${N(g.mem)} ${g.type === "channel" ? "obunachi" : "a'zo"}${g.active ? "" : " · bot chiqarilgan"}</small></div><time>›</time></div>`;
  function bindG(box) {
    $(box).querySelectorAll("[data-g]").forEach(r => r.onclick = () => {
      const g = S.groups.find(x => String(x.id) === r.dataset.g); if (!g) return;
      Q.sheet(`<div class="askb"><div class="ai">${g.type === "channel" ? "📢" : "👥"}</div><h2>${esc(g.name)}</h2>
        <p class="hint">${N(g.mem)} ${g.type === "channel" ? "obunachi" : "a'zo"} · ID <code>${g.id}</code>${g.added ? ` · qo'shilgan: ${new Date(g.added).toLocaleDateString("uz-UZ")}` : ""}</p>
        ${g.active ? `<div class="aa"><button class="btn gh" id="gX">Yopish</button><button class="btn red" id="gL">🚪 Botni chiqarish</button></div>` : `<p class="hint">Bot bu guruhdan chiqarilgan.</p><button class="btn gh" id="gX">Yopish</button>`}</div>`);
      $("gX").onclick = Q.close;
      const l = $("gL"); if (l) l.onclick = async () => { Q.close();
        if (!await Q.ask("🚪", "Botni chiqarasizmi?", `Bot «${esc(g.name)}» dan chiqib ketadi.`, "🚪 Chiqarish")) return;
        if (!Q.DEMO) await Q.API("owner/leave", { gid: g.id });
        g.active = 0; Q.ok("🚪 Bot chiqarildi"); draw(Q.page || "ownGr"); };
    });
  }
  function drawGr() {
    const ql = gq.trim().toLowerCase();
    const L = S.groups.filter(g => (!ql || g.name.toLowerCase().includes(ql)) && (gf === "off" ? !g.active : g.active && g.type === (gf === "channel" ? "channel" : "group")));
    const n = t => S.groups.filter(g => t === "off" ? !g.active : g.active && g.type === t).length;
    $("owG").innerHTML = `<input class="in" id="oQ" placeholder="🔍 Qidirish…" value="${esc(gq)}">
      <div class="seg" id="oF" style="margin:10px 0"><button data-f="group" class="${gf === "group" ? "on" : ""}">👥 Guruh · ${n("group")}</button><button data-f="channel" class="${gf === "channel" ? "on" : ""}">📢 Kanal · ${n("channel")}</button><button data-f="off" class="${gf === "off" ? "on" : ""}">🚪 Chiqgan · ${n("off")}</button></div>
      <div class="card" style="padding:6px 16px">${L.sort((a, b) => b.mem - a.mem).map(rowG).join("") || `<p class="hint" style="padding:12px 0">Hech narsa topilmadi</p>`}</div>`;
    const q = $("oQ"); q.oninput = () => { gq = q.value; const p = q.selectionStart; drawGr(); const x = $("oQ"); x.focus(); x.setSelectionRange(p, p); };
    $("oF").onclick = e => { const b = e.target.closest("button"); if (!b) return; gf = b.dataset.f; Q.tick(); drawGr(); };
    bindG("owG");
  }

  /* ── Sozlamalar ── */
  function startPreview(st) {
    const f = st.features.filter(x => x.trim()).map(x => "• " + esc(x)).join("\n");
    return `<span class="nm">🛡 ${esc(st.bot_name)}</span>✨ Xush kelibsiz, ${esc(Q.tg?.initDataUnsafe?.user?.first_name || "Sherzodbek")}!
👑 Guruh boshqaruvi — ${esc(st.bot_name)} bot orqali

✅ Bot nima qila oladi:
<span class="bq">${f}</span>

💡 Boshlash uchun botni guruhga admin qiling!<em>hozir</em>`;
  }
  function drawSet() {
    const st = S.settings;
    $("owS").innerHTML = `
      <div class="lbl" style="margin-top:0">/start xabari</div>
      <div class="card">
        <h3>🏷 Bot nomi</h3><input class="in" id="oName" maxlength="40" value="${esc(st.bot_name)}" style="margin-top:10px">
        <h3 style="margin-top:18px">✅ "Bot nima qila oladi" ro'yxati</h3><p class="hint" style="margin-top:3px">Iqtibos ichida chiqadi</p>
        <div id="oFeat" style="display:grid;gap:6px;margin-top:10px">${st.features.map((f, i) => `<div class="add" style="margin:0"><input class="in" data-f="${i}" maxlength="80" value="${esc(f)}"><button class="btn sm gh" data-fx="${i}" style="color:var(--bad)">✕</button></div>`).join("")}</div>
        <button class="btn gh" id="oAddF" style="margin-top:8px;min-height:46px">➕ Qator qo'shish</button>
        <div class="pv"><div class="bub" id="oPv"></div><div class="kb"><div>🛡 Boshqaruv paneli</div><div>🎬 Video qo'llanma</div><div>➕ Guruhga qo'shish</div></div></div>
      </div>
      <div class="lbl">✏️ Bot xabarlari</div>
      <div class="card" style="padding:4px 16px">${TPLS.map(([k, e, t, h]) => `<div class="tpl"><div class="h"><span>${e}</span><b>${t}</b><button data-k="${k}">✏️ Botda</button></div><p>${esc(st[k] || "—")}</p>${h ? `<small class="hint">${h}</small>` : ""}</div>`).join("")}</div>
      <p class="hint" style="margin:8px 4px 0">💡 «✏️ Botda» ni bosing — bot hozirgi matnni ko'rsatib, yangisini so'raydi.</p>
      <div class="lbl">🎬 Video qo'llanma tugmalari</div>
      <div class="card"><p class="hint">/start dagi "🎬 Video qo'llanma" bosilganda bot shu tugmalar bilan xabar yuboradi.</p>
        <div id="oGd" style="display:grid;gap:10px;margin-top:12px">${(st.guides || []).map((g, i) => `<div style="background:var(--bg);border-radius:16px;padding:10px;display:grid;gap:6px">
          <div class="add" style="margin:0"><input class="in" data-gt="${i}" maxlength="60" placeholder="🛡 Himoyani sozlash" value="${esc(g.t)}"><button class="btn sm gh" data-gx="${i}" style="color:var(--bad)">✕</button></div>
          <input class="in" data-gu="${i}" maxlength="300" placeholder="https://t.me/kanal/12" value="${esc(g.u)}" style="font-size:13px"></div>`).join("")}</div>
        <button class="btn gh" id="oAddG" style="margin-top:8px;min-height:46px">➕ Tugma qo'shish</button></div>
      <button class="btn" id="oSave">💾 Saqlash</button>
      <div class="lbl">💎 Premium emoji</div>
      <div class="card"><p class="hint">Botga yozing:<br><code>/emoji_bot 💎 🎁 ⭐</code> — bot xabarlari va tugmalari uchun<br><code>/emoji_app 💎 🎁 ⭐</code> — Web App uchun<br><code>/emoji_bot ✅=⭐</code> — aniq bir emoji o'rniga<br><code>/emoji_reset bot</code> · <code>/emoji_reset app</code> — tozalash<br><br>⚠️ Emojilarni <b>bo'sh joy bilan ajratib</b> yuboring.</p></div>`;
    const pv = () => { $("oPv").innerHTML = startPreview(st); }; pv();
    $("oName").oninput = () => { st.bot_name = $("oName").value; pv(); };
    $("oFeat").querySelectorAll("[data-f]").forEach(i => i.oninput = () => { st.features[+i.dataset.f] = i.value; pv(); });
    $("oFeat").querySelectorAll("[data-fx]").forEach(b => b.onclick = () => { st.features.splice(+b.dataset.fx, 1); drawSet(); });
    $("oAddF").onclick = () => { if (st.features.length >= 12) return Q.toast("12 tadan ko'p bo'lmaydi"); st.features.push(""); drawSet(); $("oFeat").querySelector(`[data-f="${st.features.length - 1}"]`)?.focus(); };
    $("oGd").querySelectorAll("[data-gt]").forEach(i => i.oninput = () => { st.guides[+i.dataset.gt].t = i.value; });
    $("oGd").querySelectorAll("[data-gu]").forEach(i => i.oninput = () => { st.guides[+i.dataset.gu].u = i.value.trim(); });
    $("oGd").querySelectorAll("[data-gx]").forEach(b => b.onclick = () => { st.guides.splice(+b.dataset.gx, 1); drawSet(); });
    $("oAddG").onclick = () => { st.guides = st.guides || []; if (st.guides.length >= 20) return Q.toast("20 tadan ko'p bo'lmaydi"); st.guides.push({ t: "", u: "https://t.me/" }); drawSet(); };
    $("owS").querySelectorAll(".tpl [data-k]").forEach(b => b.onclick = () => Q.askBot("tpl", { key: b.dataset.k }, () => Q.ok("✏️ Namuna: matn botda o'zgartiriladi")));
    $("oSave").onclick = async () => {
      if (!st.bot_name.trim()) { Q.hap("error"); return Q.toast("🏷 Bot nomini yozing"); }
      const bad = (st.guides || []).find(g => g.t.trim() && !/^(https:\/\/|tg:\/\/)/.test(g.u));
      if (bad) { Q.hap("error"); return Q.toast(`🔗 «${bad.t}» havolasi https:// bilan boshlansin`); }
      const body = { settings: { bot_name: st.bot_name.trim(), features: st.features.filter(x => x.trim()), guides: (st.guides || []).filter(g => g.t.trim()) } };
      if (!Q.DEMO) { const r = await Q.API("owner/save", body); if (!r.ok) return Q.toast("❌ Saqlanmadi"); }
      Q.TPL = { ...Q.TPL, bot_name: body.settings.bot_name }; Q.ok("💾 Saqlandi — /start yangilandi");
    };
  }

  /* ── 🩺 Bot holati ── */
  const upTxt = sec => sec < 3600 ? Math.floor(sec / 60) + " daq" : sec < 86400 ? Math.floor(sec / 3600) + " soat" : Math.floor(sec / 86400) + " kun " + Math.floor(sec % 86400 / 3600) + " soat";
  const mbTxt = b => b < 1048576 ? (b / 1024).toFixed(0) + " KB" : (b / 1048576).toFixed(1) + " MB";
  function healthCard(h) {
    const bad = h.err >= 20;
    const bk = h.bk ? Math.floor((Date.now() / 1000 - +h.bk) / 3600) : null;
    return `<div class="card" style="margin-bottom:10px"><h3 style="margin:0 0 10px">🩺 Bot holati <span style="font-size:12px;font-weight:600;padding:3px 8px;border-radius:99px;margin-left:6px;background:${bad ? "rgba(239,68,68,.16)" : "rgba(34,197,94,.16)"};color:${bad ? "#ef4444" : "#22c55e"}">${bad ? "⚠️ Xatolar ko'p" : "✅ Yaxshi"}</span></h3>
      <div class="cg-st" style="grid-template-columns:repeat(2,1fr)"><div><b>${upTxt(h.up)}</b><span>uzluksiz ishlayapti</span></div><div><b style="color:${bad ? "#ef4444" : "inherit"}">${N(h.err)}</b><span>xato · 24 soat</span></div>
        <div><b>${mbTxt(h.db)}</b><span>baza hajmi</span></div><div><b>${N(h.opens)}</b><span>Web App ochildi · 24 soat</span></div></div>
      <p class="hint" style="margin:6px 2px 0">📦 Oxirgi zaxira: ${bk == null ? "hali yo'q — har kuni 04:00 da keladi" : bk < 1 ? "1 soat ichida" : bk + " soat oldin"}</p></div>`;
  }
  function newsEdit(draft) {
    const cur = typeof draft === "string" ? draft : (S && S.stats && S.stats.news) ? S.stats.news.text : "";
    Q.sheet(`<h2 style="margin:0 0 4px">🆕 Nima yangi</h2><p class="hint">Har bir foydalanuvchiga Web App'ni ochganda bir marta chiqadi. Bo'sh qoldirsangiz — o'chadi.</p>
      <textarea class="fld" id="onwT" rows="7" maxlength="1500" placeholder="Masalan:&#10;🗂 Guruhlar katalogi qo'shildi!&#10;🎧 Support endi Web App ichida.">${esc(cur)}</textarea>
      <div style="display:flex;gap:8px"><button class="btn gh" id="onwP" style="flex:1">👁 Ko'rish</button><button class="btn" id="onwS" style="flex:2">📢 E'lon qilish</button></div>`);
    $("onwP").onclick = () => { const t = $("onwT").value.trim(); if (!t) return Q.toast("✏️ Avval matn yozing"); Q.newsShow({ id: 0, text: t }, () => newsEdit(t)); };   // ko'rgach — yozilgan matn bilan qaytadi
    $("onwS").onclick = async () => {
      const text = $("onwT").value.trim();
      if (!Q.DEMO) { const r = await Q.API("owner/news", { text }); if (!r.ok) return Q.toast("❌ Saqlanmadi"); S.stats.news = r.news; } else S.stats.news = text ? { id: Date.now(), text } : null;
      Q.close(); Q.toast(text ? "📢 E'lon qilindi — foydalanuvchilar keyingi ochishda ko'radi" : "🗑 Yangilik o'chirildi"); drawPanel();
    };
  }

  /* ── 🗂 Katalog: tasdiq, rad, ✔ belgi ── */
  let OC = [], ocF = "wait";
  const OC_DEMO = [{ id: -301, name: "Crypto signal 100%", mem: 820, cat: "Biznes", d: "Kunlik signal, 100% foyda kafolati", st: "wait", ver: false, joins: 0 },
                   { id: -302, name: "Toshkent IT hamjamiyati", mem: 1930, cat: "IT va texnologiya", d: "Dasturchilar uchun savol-javob", st: "ok", ver: true, joins: 45 },
                   { id: -303, name: "Kitobxonlar | Muhokama", mem: 4820, cat: "Ta'lim", d: "Har hafta yangi kitob muhokamasi", st: "ok", ver: false, joins: 12 }];
  async function drawCat(act, gid) {
    if (Q.DEMO) {
      if (!OC.length) OC = JSON.parse(JSON.stringify(OC_DEMO));
      const x = OC.find(y => y.id === gid);
      if (x) { if (act === "ok" || act === "no") x.st = act; if (act === "ver") { x.ver = true; x.st = "ok"; } if (act === "unver") x.ver = false; if (act === "del") OC = OC.filter(y => y !== x); }
    } else { const r = await Q.API("owner/cat", act ? { act, gid } : {}); if (!r.ok) return Q.toast("❌ " + (r.error || "Xato")); OC = r.items; }
    const cnt = k => OC.filter(x => k === "all" || (k === "ver" ? x.ver : x.st === k)).length;
    $("ocF").innerHTML = [["wait", "⏳ Kutmoqda"], ["ok", "✅ Katalogda"], ["ver", "✔ Belgili"], ["no", "❌ Rad etilgan"]]
      .map(([k, t]) => `<button data-f="${k}" class="${k === ocF ? "on" : ""}">${t} · ${cnt(k)}</button>`).join("");
    $("ocF").querySelectorAll("[data-f]").forEach(b => b.onclick = () => { ocF = b.dataset.f; drawCat(); });
    const L = OC.filter(x => ocF === "ver" ? x.ver : x.st === ocF);
    $("ocL").innerHTML = L.length ? L.map(x => `<div class="ci" style="align-items:flex-start;flex-wrap:wrap">${Q.av(x.name, "ga", x.ph)}
        <div class="x"><b class="nm"><span class="t">${esc(x.name)}</span>${x.ver ? Q.VB : ""}</b><em>${esc(x.cat)} · ${N(x.mem)} a'zo · 📈 ${N(x.joins || 0)} katalogdan</em><small>${esc(x.d)}</small></div>
        <div style="flex-basis:100%;display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">
          ${x.st !== "ok" ? `<button class="btn sm" data-a="ok" data-g="${x.id}">✅ Tasdiqlash</button>` : ""}
          ${x.st !== "no" ? `<button class="btn sm gh" data-a="no" data-g="${x.id}">❌ Rad etish</button>` : ""}
          ${x.ver ? `<button class="btn sm gh" data-a="unver" data-g="${x.id}">Belgini olish</button>` : `<button class="btn sm gh" data-a="ver" data-g="${x.id}">${Q.VB} Belgi berish</button>`}
          <button class="btn sm gh" data-a="del" data-g="${x.id}">🗑</button></div></div>`).join("")
      : `<p class="hint" style="padding:18px 0;text-align:center">📭 Bu yerda hech narsa yo'q</p>`;
    $("ocL").querySelectorAll("[data-a]").forEach(b => b.onclick = async () => {
      const a = b.dataset.a;
      if (a === "del" && !await Q.ask("🗑", "Katalogdan o'chirasizmi?", "Guruh katalogdan butunlay olib tashlanadi.", "O'chirish")) return;
      Q.tick(); await drawCat(a, +b.dataset.g);
      Q.toast({ ok: "✅ Tasdiqlandi — katalogda chiqdi", no: "❌ Rad etildi", ver: "✔ Belgi berildi", unver: "Belgi olindi", del: "🗑 O'chirildi" }[a]);
    });
  }

  /* ── 🎧 Support: suhbatlar va javob ── */
  let curU = null, OSM = [], OUSER = null, osT = null, TPL = ["Assalomu alaykum! Savolingiz uchun rahmat 🙂", "Web App → kerakli guruh → sozlamalar bo'limiga kiring.", "Muammo hal bo'ldimi? Yana savol bo'lsa yozing."];
  function drawQ() {
    $("osQ").style.display = curU ? "" : "none";
    $("osQ").innerHTML = TPL.map((t, i) => `<button data-q="${i}">⚡ ${esc(t)}</button>`).join("") + `<button class="ed" id="osQE">⚙️ Tahrirlash</button>`;
    $("osQ").querySelectorAll("[data-q]").forEach(b => b.onclick = () => { Q.tick(); const ta = $("osT"); ta.value = TPL[+b.dataset.q]; ta.oninput(); ta.focus(); });
    $("osQE").onclick = editQ;
  }
  function editQ() {
    const row = (t, i) => `<div style="display:flex;gap:8px;align-items:flex-start;margin-bottom:8px"><div class="fld" style="margin:0;flex:1;min-width:0;white-space:pre-wrap">${esc(t)}</div><button class="btn gh" data-x="${i}" style="flex:none;width:44px;min-width:0;padding:10px 0">🗑</button></div>`;
    const paintE = () => {
      Q.sheet(`<h2 style="margin:0 0 4px">⚡ Tayyor javoblar</h2><p class="hint">Bosilsa, javob matn maydoniga tushadi — ➤ bilan yuborasiz</p><div style="margin-top:12px">${TPL.map(row).join("") || `<p class="hint">Hali yo'q</p>`}</div>
        <textarea class="fld" id="qN" rows="3" maxlength="1000" placeholder="Yangi tayyor javob…"></textarea><button class="btn" id="qA" style="width:100%">➕ Qo'shish</button>`);
      document.querySelectorAll("#shB [data-x]").forEach(b => b.onclick = async () => { TPL.splice(+b.dataset.x, 1); await saveQ(); paintE(); });
      $("qA").onclick = async () => { const t = $("qN").value.trim(); if (!t) return; TPL.push(t); await saveQ(); paintE(); };
    };
    paintE();
  }
  async function saveQ() { if (!Q.DEMO) { const r = await Q.API("owner/sup", { act: "tpl_save", tpl: TPL }); if (r.ok) TPL = r.tpl; else Q.toast("❌ Saqlanmadi"); } drawQ(); }
  const DEMO_SUP = [{ uid: 501, n: "Aziz", u: "aziz_uz", t: "Majburiy obunani qanday yoqaman?", f: "u", ts: Date.now() - 6e5, unread: 1 },
                    { uid: 502, n: "Madina", u: null, t: "Rahmat, ishladi!", f: "u", ts: Date.now() - 864e5, unread: 0 }];
  async function drawSup() {
    $("osC").style.display = curU ? "" : "none"; drawQ();
    if (curU) return drawThread();
    $("osH").textContent = "🎧 Support"; $("osP").textContent = "Foydalanuvchilar savollari";
    let th = DEMO_SUP;
    if (!Q.DEMO) { const r = await Q.API("owner/sup", { act: "threads" }); if (!r.ok) return Q.toast("❌ Yuklab bo'lmadi"); th = r.threads; if (r.tpl) TPL = r.tpl; }
    if (curU || Q.page !== "ownSup") return;
    $("osL").innerHTML = th.length ? `<div class="card" style="padding:4px 14px">${th.map(x => `
      <button class="lb" data-u="${x.uid}" style="width:100%;text-align:left;background:none;border:0;color:inherit;padding:10px 0;display:flex;gap:12px;align-items:center;border-bottom:1px solid var(--line)">
        ${Q.av(x.n, "ga", x.ph)}<div style="flex:1;min-width:0"><b style="display:block">${esc(x.n)}${x.u ? ` <small style="color:var(--muted);font-weight:500">@${esc(x.u)}</small>` : ""}</b>
        <small style="display:block;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${x.f === "a" ? "Siz: " : ""}${esc(x.t)}</small></div>
        <div style="text-align:right"><small style="color:var(--muted)">${Q.ago(Math.max(0, Math.floor((Date.now() - x.ts) / 6e4)))}</small>${x.unread ? `<div><span style="display:inline-block;min-width:20px;padding:1px 6px;border-radius:99px;background:var(--p);color:#fff;font-size:11.5px;font-weight:700;text-align:center">${x.unread}</span></div>` : ""}</div>
      </button>`).join("")}</div>` : `<div class="card"><p class="hint" style="text-align:center;padding:18px 0">📭 Hali savollar yo'q</p></div>`;
    $("osL").querySelectorAll("[data-u]").forEach(b => b.onclick = () => openThread(+b.dataset.u));
  }
  function openThread(uid) { curU = uid; OSM = []; OUSER = null; $("osL").innerHTML = ""; drawSup(); }
  function paint() {
    const u = OUSER || { n: String(curU) };
    $("osH").textContent = u.n; $("osP").textContent = u.u ? "@" + u.u : "ID: " + curU;
    $("osL").innerHTML = `<div class="chat" style="padding-bottom:140px">${Q.chatHTML(OSM, "a", "")}</div>`; window.scrollTo(0, document.body.scrollHeight);
  }
  async function pull() {
    if (Q.DEMO) { if (!OSM.length) { const d = DEMO_SUP.find(x => x.uid === curU) || DEMO_SUP[0]; OUSER = d; OSM = [{ id: 1, f: "u", t: d.t, ts: d.ts }]; paint(); } return; }
    const after = OSM.length ? OSM[OSM.length - 1].id : 0, r = await Q.API("owner/sup", { act: "get", uid: curU, after });
    if (!r.ok || !curU) return; OUSER = r.user; if (r.tpl) { TPL = r.tpl; drawQ(); }
    if (r.msgs.length || !after) { OSM = OSM.concat(r.msgs); paint(); }
  }
  async function drawThread() {
    paint(); await pull(); clearInterval(osT);
    osT = setInterval(() => { if (Q.page !== "ownSup" || !curU) return clearInterval(osT); pull(); }, 5000);
  }
  async function supSend(t, img) {
    if (!curU) return false;
    if (Q.DEMO) { OSM.push({ id: OSM.length + 1, f: "a", t, img, ts: Date.now() }); paint(); return true; }
    const after = OSM.length ? OSM[OSM.length - 1].id : 0, r = await Q.API("owner/sup", { act: "send", uid: curU, text: t, img, after });
    if (!r.ok) { Q.toast("❌ " + (r.error || "Yuborilmadi")); return false; }
    OSM = OSM.concat(r.msgs); paint(); if (r.warn) Q.toast("⚠️ " + r.warn); return true;
  }

  function draw(p) { if (!S) return; ({ own: drawPanel, ownMsg: drawMsg, ownGr: drawGr, ownSet: drawSet, ownSup: drawSup, ownCat: () => drawCat(), ownHlp: drawHlp })[p]?.(); }

  window.OWNER = {
    draw,
    sup(uid) { ensure(); curU = uid || null; Q.go("ownSup"); },
    async open() {
      ensure();
      if (!S) {
        if (Q.DEMO) S = JSON.parse(JSON.stringify(DEMO_STATE));
        else { const r = await Q.API("owner/state", {}); if (!r.ok) return Q.toast("❌ Ega panelini yuklab bo'lmadi"); S = r; }
      }
      Q.go("own");
    }
  };
})();
