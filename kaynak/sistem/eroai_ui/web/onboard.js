/* EROAI — ilk açılış öğreticisi (sesli, "Atla" düğmeli) + Hesaplar ve Profil kartı */
(() => {
  const $ = (s, r) => (r || document).querySelector(s);
  const E = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let audio = null, voiceOn = true, seq = 0;

  function stopVoice(){ seq++; try { if (audio){ audio.pause(); audio = null; } } catch (e) {} }
  async function say(text){
    if (!voiceOn || !text) return;
    const my = ++seq;
    try {
      const r = await api('tts', {text});
      if (my !== seq) return;
      if (r && r.ok){ audio = new Audio(r.url); audio.volume = 1; await audio.play(); return; }
    } catch (e) {}
    // Doğal ses üretilemezse robot sesi KULLANILMAZ; sessiz kalır, metin ekranda.
  }

  const FEATURES = [
    ['Sesle konuş', 'Mikrofona “EROAI, Chrome’u aç” de; bilgisayarı gerçekten kullanırım.'],
    ['Gmail', 'Gelen kutusu, spam ve çöp kutusuna bakar, mail yazar, doğrulama kodlarını bulurum.'],
    ['Zamanlı işler', '“Saat 15:00’te şu gruba şu mesajı at”, “yeni mail gelince haber ver”.'],
    ['10 iş birden', 'Aynı anda 10 işi yürütürüm; arayüz rengi işin türüne göre değişir.'],
    ['WhatsApp, Drive, GitHub', 'EROAI tarayıcısından hesaplarına girip işlem yaparım (ilk girişi sen yaparsın).'],
    ['Tema ve gizleme', '“neon temasına geç”, “sohbeti gizle” dersen arayüz anında değişir.'],
    ['Güvenlik', 'Silme, şifre ve ödeme her zaman sorulur. Ctrl+Alt+F12 her şeyi anında durdurur.'],
  ];

  const steps = [
    { id: 'hos', title: 'Hoş geldin patron!', say: 'Hoş geldin patron! Ben EROAI, kişisel yapay zekâ asistanın. Beni Erhan Yaman tasarladı. Hazırım! Seni tanıyayım, sana göre çalışayım.',
      html: () => `<p>Ben <b>EROAI</b>. Bilgisayarını senin yerine kullanabilen sesli asistanın.</p><p class="note">Tasarımcı: ERHAN YAMAN</p><p>Birkaç kısa adımda seni tanıyıp hesaplarını bağlayacağım. İstediğin adımı <b>Atla</b> ile geçebilirsin.</p>` },
    { id: 'profil', title: 'Seni tanıyayım', say: 'Önce seni tanıyayım. Adın ne, soyadın ne, kaç yaşındasın? Bu bilgisayar kimin?',
      html: p => `<div class="ob-grid">
        <label>Adın<input class="inp" id="obAd" value="${E(p.ad)}" autocomplete="off"></label>
        <label>Soyadın<input class="inp" id="obSoyad" value="${E(p.soyad)}" autocomplete="off"></label>
        <label>Yaşın<input class="inp" id="obYas" inputmode="numeric" maxlength="3" value="${E(p.yas)}" autocomplete="off"></label>
        <label>Sana nasıl hitap edeyim?<input class="inp" id="obHitap" placeholder="patron, Erhan Bey ..." value="${E(p.hitap)}" autocomplete="off"></label>
      </div><div class="note">Bu bilgiler yalnızca bu bilgisayarda saklanır; EROAI sana adınla/hitabınla seslenmek için kullanır.</div>`,
      save: async root => { const v = id => ($(id, root).value || '').trim(); const r = await api('profile_set', {profile: {ad: v('#obAd'), soyad: v('#obSoyad'), yas: v('#obYas'), hitap: v('#obHitap')}}); if (!r.ok){ toast(r.error, true); return false; } return true; } },
    { id: 'gmail', title: 'Gmail bağla', say: 'İstersen Gmail hesabını bağlayayım. Böylece gelen kutunu, spam kutunu kontrol eder, mail gönderir ve doğrulama kodlarını kendim bulurum. Google uygulama şifresi kullanıyoruz, normal şifren gerekmiyor.',
      html: () => `<div class="note" style="margin-bottom:8px">1) Google hesabında <b>2 adımlı doğrulamayı</b> aç. 2) <b>myaccount.google.com/apppasswords</b> adresinden bir “Uygulama şifresi” üret (16 harf). 3) Aşağıya yaz. Şifren Windows tarafından şifrelenip saklanır, sohbete gitmez.</div>
        <div class="ob-grid"><label>Gmail adresin<input class="inp" id="obMail" type="email" autocomplete="off"></label>
        <label>Uygulama şifresi<input class="inp" id="obPw" type="password" autocomplete="off"></label></div>
        <div class="flex" style="margin-top:8px"><button class="btn gold" id="obGo">Bağlan ve dene</button><button class="btn" id="obOpen">Şifre sayfasını aç</button><span id="obMsg" class="note"></span></div>`,
      wire: root => {
        $('#obOpen', root).onclick = () => api('open_url', {url: 'https://myaccount.google.com/apppasswords'}).catch(() => {});
        $('#obGo', root).onclick = async () => { const m = $('#obMsg', root); api('open_url', {url: 'https://mail.google.com/'}).catch(() => {}); if (!$('#obMail', root).value.trim() || !$('#obPw', root).value.trim()){ api('open_url', {url: 'https://myaccount.google.com/apppasswords'}).catch(() => {}); m.textContent = 'Gmail sayfası açıldı. Giriş yap, uygulama şifresini üretip yukarıya yaz, sonra tekrar bas.'; m.style.color = ''; return; } m.textContent = 'Bağlanılıyor...'; const r = await api('mail_connect', {email: $('#obMail', root).value, password: $('#obPw', root).value}); $('#obPw', root).value = ''; m.textContent = r.ok ? '✔ ' + r.message : '✖ ' + r.error; m.style.color = r.ok ? '#6fdc8c' : '#ff7a7a'; if (r.ok) say('Gmail bağlandı, harika!'); };
      } },
    { id: 'konum', title: 'Konum izni (isteğe bağlı)', say: 'Hava durumunu bulunduğun şehre göre göstermem için yalnızca konum izni isterim. İstersen atlayabilirsin.',
      html: () => `<p>Hava durumu için yalnızca <b>konum</b> izni istenir. Windows’un Konum sayfası açılır; “Konum hizmetleri” ve “Masaüstü uygulamalarının konumuna erişmesine izin ver” anahtarlarını AÇ yapman yeterli.</p><button class="btn" id="obLoc">Konum iznini iste</button>`,
      wire: root => { $('#obLoc', root).onclick = async () => { await api('setting', {key: 'perms_asked', value: true}); const x = await api('permission_request', {kind: 'location'}); toast(x.message || x.error, !x.ok); }; } },
    { id: 'ozellik', title: 'Neler yapabilirim?', say: 'Sesle komut verebilirsin. Mail kontrol ederim, belirlediğin saatte mesaj atarım, aynı anda on işi birden yürütürüm. Silme, şifre ve ödeme gibi şeyleri her zaman sana sorarım.',
      html: () => `<div class="ob-feat">${FEATURES.map(f => `<div><b>${E(f[0])}</b><span>${E(f[1])}</span></div>`).join('')}</div>` },
    { id: 'bitis', title: 'Hazırım!', say: 'Her şey hazır patron. Ne yapalım?',
      html: p => `<p style="font-size:15px">Her şey hazır${p.ad ? ', <b>' + E(p.hitap || p.ad) + '</b>' : ''}! Mikrofona konuş ya da sohbete yaz.</p><p class="note">Bu öğreticiyi Ayarlar → Hesaplar ve Profil bölümünden tekrar açabilirsin.</p>` },
  ];

  let cur = 0, profile = {};
  async function finish(){ stopVoice(); const r = $('#obRoot'); if (r) r.remove(); try { const x = await api('onboarding_done', {}); if (x && x.ok && S.settings) S.settings.onboarded = true; } catch (e) {} }

  function paint(){
    const st = steps[cur], root = $('#obRoot');
    root.innerHTML = `<div class="ob-card"><div class="ob-top"><span class="ob-dots">${steps.map((_, i) => `<i class="${i === cur ? 'on' : i < cur ? 'done' : ''}"></i>`).join('')}</span>
      <button class="btn sm" id="obVoice">${voiceOn ? '🔊 Ses açık' : '🔇 Ses kapalı'}</button><button class="btn sm danger" id="obSkipAll">Öğreticiyi atla</button></div>
      <h2>${E(st.title)}</h2><div class="ob-body">${st.html(profile)}</div>
      <div class="ob-foot"><button class="btn" id="obBack" ${cur === 0 ? 'disabled style="opacity:.4"' : ''}>Geri</button><span style="flex:1"></span>
      ${cur < steps.length - 1 ? '<button class="btn" id="obSkip">Atla</button><button class="btn gold" id="obNext">İleri</button>' : '<button class="btn gold" id="obEnd">Başla</button>'}</div></div>`;
    if (st.wire) st.wire(root);
    $('#obVoice', root).onclick = () => { voiceOn = !voiceOn; if (!voiceOn) stopVoice(); else say(st.say); paint(); };
    $('#obSkipAll', root).onclick = finish;
    $('#obBack', root).onclick = () => { if (cur > 0){ stopVoice(); cur--; paint(); } };
    const go = async save => { if (save && st.save && (await st.save(root)) === false) return; stopVoice(); cur++; if (st.id === 'profil'){ const p = await api('profile_get', {}); profile = p.profile || {}; } paint(); };
    const sk = $('#obSkip', root); if (sk) sk.onclick = () => go(false);
    const nx = $('#obNext', root); if (nx) nx.onclick = () => go(true);
    const en = $('#obEnd', root); if (en) en.onclick = finish;
    say(st.say);
  }

  window.startOnboarding = async function(){
    if ($('#obRoot')) return;
    try { const p = await api('profile_get', {}); profile = p.profile || {}; } catch (e) { profile = {}; }
    cur = 0; const d = document.createElement('div'); d.id = 'obRoot'; document.body.appendChild(d); paint();
  };

  /* ── Ayarlar > Hesaplar ve Profil kartı ── */
  window.renderAccounts = async function(root){
    const box = $('#acctBox', root); if (!box) return;
    const r = await api('profile_get', {}); const p = r.profile || {};
    box.innerHTML = `<div class="ob-grid"><label>Ad<input class="inp" id="acAd" value="${E(p.ad)}"></label><label>Soyad<input class="inp" id="acSoyad" value="${E(p.soyad)}"></label>
      <label>Yaş<input class="inp" id="acYas" value="${E(p.yas)}" maxlength="3"></label><label>Hitap<input class="inp" id="acHitap" value="${E(p.hitap)}"></label></div>
      <div class="flex wrap" style="margin:8px 0"><button class="btn" id="acSave">Profili kaydet</button><button class="btn" id="acTour">Öğreticiyi göster</button></div>
      <div class="ptl">Gmail</div><div class="kv"><span>Durum</span><span id="acGm">${r.gmail ? '<span class="tag ok">BAĞLI</span> ' + E(r.gmail) : '<span class="tag no">BAĞLI DEĞİL</span>'}</span></div>
      <div class="ob-grid"><label>Adres<input class="inp" id="acMail" type="email" autocomplete="off"></label><label>Uygulama şifresi<input class="inp" id="acPw" type="password" autocomplete="off"></label></div>
      <div class="flex wrap" style="margin-top:6px"><button class="btn" id="acConn">Gmail’i bağla</button><button class="btn danger" id="acDis">Bağlantıyı sil</button></div>
      <div class="ptl" style="margin-top:8px">Telefon bağlantısı</div><div class="note">Aynı Wi-Fi’deki telefonla bu bilgisayarın ekranını izle, yazılı komut ver (klavyenin 🎤 tuşuyla sesli de olur). Her bilgisayarın adresi farklıdır; yeni telefon ilk bağlanışta burada onay ister.</div>
      <div class="flex wrap" style="margin:6px 0"><button class="btn" id="acPh">Telefon bağlantısını aç</button><button class="btn" id="acPhNew">Adresi yenile</button></div>
      <div id="acPhBox" class="note"></div>
      <div class="ptl" style="margin-top:8px">Zamanlı işler</div><pre class="note" id="acJobs" style="white-space:pre-wrap;margin:0">…</pre>`;
    const g = id => $(id, box).value.trim();
    $('#acSave', box).onclick = async () => { const x = await api('profile_set', {profile: {ad: g('#acAd'), soyad: g('#acSoyad'), yas: g('#acYas'), hitap: g('#acHitap')}}); toast(x.ok ? 'Profil kaydedildi.' : x.error, !x.ok); };
    $('#acTour', box).onclick = () => window.startOnboarding();
    $('#acConn', box).onclick = async () => { api('open_url', {url: 'https://mail.google.com/'}).catch(() => {}); if (!g('#acMail') || !$('#acPw', box).value.trim()){ api('open_url', {url: 'https://myaccount.google.com/apppasswords'}).catch(() => {}); toast('Gmail sayfası açıldı: giriş yap, uygulama şifresini üretip yaz, tekrar bas.', false); return; } const x = await api('mail_connect', {email: g('#acMail'), password: $('#acPw', box).value}); $('#acPw', box).value = ''; toast(x.message || x.error, !x.ok); if (x.ok) window.renderAccounts(root); };
    $('#acDis', box).onclick = async () => { const x = await api('mail_disconnect', {}); toast(x.message || x.error, !x.ok); window.renderAccounts(root); };
    const drawPh = r => {
      const b = $('#acPhBox', box); const on = r && r.running;
      $('#acPh', box).textContent = on ? 'Telefon bağlantısını kapat' : 'Telefon bağlantısını aç';
      if (!on){ b.textContent = 'Kapalı.'; return; }
      b.innerHTML = '<div><b>' + E(r.pc) + '</b> — telefonda şu adresi aç ya da QR’ı okut:</div><div style="word-break:break-all;margin:4px 0;user-select:all">' + E(r.address) + '</div><canvas id="acQr" style="background:#fff;border-radius:8px;padding:6px"></canvas>';
      try { const q = window.SariQR(r.address), c = $('#acQr', b), s = 5, m = 4; c.width = c.height = (q.n + 2*m) * s; const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0,0,c.width,c.height); g.fillStyle = '#000'; for (let y = 0; y < q.n; y++) for (let x = 0; x < q.n; x++) if (q.dark(y, x)) g.fillRect((x+m)*s, (y+m)*s, s, s); } catch (e) {}
    };
    api('remote_status', {}).then(drawPh);
    $('#acPh', box).onclick = async () => { const cur = await api('remote_status', {}); const r = await api('remote_set', {enabled: !cur.running}); if (!r.ok){ toast(r.error, true); return; } drawPh(r); };
    $('#acPhNew', box).onclick = async () => { const r = await api('remote_regen', {}); drawPh(r); toast('Yeni adres üretildi; eski telefonlar bağlanamaz.', false); };
    const j = await api('schedule_list', {}); $('#acJobs', box).textContent = j.text || 'Zamanlı iş yok.';
  };

  /* ── Çalışan görevler şeridi (iş türüne göre renk) ── */
  document.addEventListener('sari-tasks', e => {
    let el = $('#taskStrip'); const d = e.detail || {}, items = d.items || [];
    if (!el){ el = document.createElement('div'); el.id = 'taskStrip'; ($('#stage') || document.body).appendChild(el); }
    el.innerHTML = items.map(t => `<span class="tchip" style="--c:${t.color || 'var(--gold)'}" title="${E(t.goal)}"><i></i>${E(t.label || 'Görev')}: ${E(t.goal.slice(0, 26))}</span>`).join('');
    el.style.display = items.length ? 'flex' : 'none';
  });

  // Lisanssizken WhatsApp'tan iletişim düğmesi (yönetici panelinden girilen numaraya gider;
  // numara yoksa (panel ayarlanmamışsa) düğme hiç gösterilmez — olmayan bir numarayla "yanlış
  // numara" izlenimi verilmesin diye).
  function waBtnHtml(wa){
    if (!wa) return '';
    const msg = encodeURIComponent('Merhaba, EROAI için lisans anahtarı almak istiyorum.');
    return '<a class="btn gold" style="display:inline-block;margin-top:8px;text-decoration:none" target="_blank" href="https://wa.me/' + encodeURIComponent(wa) + '?text=' + msg + '">WhatsApp’tan anahtar iste</a>';
  }

  // Lisans yoksa açılışta seri anahtar sor (Ayarlar > Lisans ve güncelleme'den de girilebilir)
  async function licenseAsk(){
    try {
      const r = await api('license_status', {}); if (!r || r.valid || !r.enforced) return;
      const v = await modal({title: 'Seri anahtar', html: '<p>EROAI’yı kullanmak için seri anahtarını yapıştır.</p><textarea class="inp" id="lcKey" rows="4" style="width:100%" placeholder="EROAI-XXXXX-XXXXX-..."></textarea><div class="note" id="lcMsg">' + E(r.text) + '</div>' + waBtnHtml(r.whatsapp),
        buttons: [{label: 'Sonra', value: null}, {label: 'Etkinleştir', primary: true, value: root => root.querySelector('#lcKey').value}]});
      if (!v) return;
      const x = await api('license_set', {key: v}); toast(x.message || x.error, !x.ok);
      if (!x.ok) setTimeout(licenseAsk, 500);
    } catch (e) {}
  }
  setTimeout(licenseAsk, 5000);
  // ---- Lisans kartı, üst çubuk rozeti, Güncelle düğmesi, ayar kilidi
  const TIERC = {'Misafir': 'var(--gold)', 'Pro': '#6fb8ff', 'Sınırsız': '#6fdc8c'};
  let LIC = {valid: true, tier: '', update: ''};
  const gotoSettings = () => { const b = document.querySelector('[data-nav="settings"]'); if (b) b.click(); };
  function paintHeader(){
    let b = document.getElementById('licBadge');
    if (!b){
      const sub = document.querySelector('.brand-sub'); if (!sub) return;
      b = document.createElement('div'); b.id = 'licBadge'; b.title = 'Lisans — ayarları aç'; b.onclick = gotoSettings;
      sub.after(b);
      const u = document.createElement('button'); u.id = 'updBtn'; u.className = 'btn gold'; u.textContent = 'Güncelle'; u.onclick = doUpdate;
      document.body.appendChild(u);
    }
    b.innerHTML = LIC.valid ? '<span style="color:' + (TIERC[LIC.tier] || 'var(--gold)') + '">● ' + E(LIC.tier || 'Lisanslı') + '</span>' : '<span style="color:#ff7a7a">● Lisans yok — anahtar gir</span>';
    const u = document.getElementById('updBtn'); if (u) u.style.display = LIC.update ? '' : 'none';
  }
  async function doUpdate(){
    /* NOT: ayrica tarayici confirm() penceresi ACMIYORUZ — update_apply zaten sunucu
       tarafindan GERCEK bir onay penceresi gosterir (safety.confirm → ui.ask_confirm,
       180 sn bekler). Iki ayri onay istemek kullaniciyi yanlissliga dusurup butonun
       "hicbir sey yapmiyormus" gibi takili kalmasina yol aciyordu; tek, gercek onay yeterli. */
    toast('Güncelleme onayı isteniyor…', false);
    const r = await api('update_apply', {}); toast(r.message || r.error, !r.ok);
  }
  async function refreshLic(){ try { const r = await api('license_status', {}); if (r && r.ok){ LIC = r; paintHeader(); lockSettings(); drawLicCard(); } } catch (e) {} }
  function lockSettings(){
    const locked = !LIC.valid && LIC.enforced;
    document.body.classList.toggle('lic-locked', locked);
  }
  function drawLicCard(){
    const c = document.getElementById('licCard'); if (!c) return;
    const col = TIERC[LIC.tier] || 'var(--gold)';
    c.querySelector('#licTier').innerHTML = LIC.valid ? '<span class="tag ok" style="color:' + col + '">' + E(LIC.tier || 'Lisanslı') + '</span> ' + E(LIC.text || '') : '<span class="tag no">LİSANS YOK</span> ' + E(LIC.text || '');
    c.querySelector('#licVer').textContent = 'Sürüm: ' + (LIC.build || '') + (LIC.update ? '  —  yeni sürüm var: ' + LIC.update : '');
    const g = c.querySelector('#licUpGo'); if (g) g.style.display = LIC.update ? '' : 'none';
    let w = c.querySelector('#licWa');
    if (!LIC.valid && LIC.enforced && LIC.whatsapp){
      if (!w){ w = document.createElement('div'); w.id = 'licWa'; c.appendChild(w); }
      w.innerHTML = waBtnHtml(LIC.whatsapp);
    } else if (w) w.innerHTML = '';
  }
  window.renderLicense = function(root){
    if (!root || document.getElementById('licCard')) { refreshLic(); return; }
    const c = document.createElement('div'); c.id = 'licCard'; c.className = 'cardx'; c.style.cssText = 'margin-bottom:12px';
    c.innerHTML = `<div class="ptl">Lisans</div><div class="kv"><span>Durum</span><span id="licTier">…</span></div>
      <div class="note" style="margin:4px 0">Misafir = günlük anahtar · Pro = haftalık/yıllık · Sınırsız = süresiz. Lisans yokken EROAI yalnızca konuşur ve bilgi verir; bilgisayarı kullanmaz.</div>
      <div class="ob-grid"><label>Seri anahtar<input class="inp" id="licKey" autocomplete="off" placeholder="EROAI-XXXXX-..."></label></div>
      <div class="flex wrap" style="margin:6px 0"><button class="btn" id="licGo">Anahtarı gir / değiştir</button><button class="btn danger" id="licDel">Anahtarı sil</button><button class="btn" id="licUpChk">Güncellemeyi denetle</button><button class="btn gold" id="licUpGo" style="display:none">Güncelle ve yeniden başlat</button></div>
      <div class="note" id="licVer"></div>`;
    const hd = root.querySelector('.pg-head'); if (hd) hd.after(c); else root.insertBefore(c, root.firstChild);
    c.querySelector('#licGo').onclick = async () => { const r = await api('license_set', {key: c.querySelector('#licKey').value}); c.querySelector('#licKey').value = ''; toast(r.message || r.error, !r.ok); refreshLic(); };
    c.querySelector('#licDel').onclick = async () => { const r = await api('license_clear', {}); toast(r.message, false); refreshLic(); };
    c.querySelector('#licUpChk').onclick = async () => { const r = await api('update_check', {}); toast(r.ok ? (r.message || 'Denetlendi.') : r.error, !r.ok); refreshLic(); };
    c.querySelector('#licUpGo').onclick = doUpdate;
    refreshLic();
    renderResearchKeys(c);
  };

  const RK_INFO = [
    {name: 'tavily', label: 'Tavily', url: 'https://tavily.com'},
    {name: 'brave', label: 'Brave Search', url: 'https://brave.com/search/api/'},
    {name: 'serpapi', label: 'SerpApi', url: 'https://serpapi.com'},
    {name: 'firecrawl', label: 'Firecrawl', url: 'https://firecrawl.dev'},
  ];
  function renderResearchKeys(after){
    if (document.getElementById('rkCard')) return;
    const c = document.createElement('div'); c.id = 'rkCard'; c.className = 'cardx'; c.style.cssText = 'margin-bottom:12px';
    c.innerHTML = `<div class="ptl">Arka plan fiyat/ürün araştırması (opsiyonel)</div>
      <div class="note" style="margin:4px 0">EROAI'nin ekranı açmadan, arka planda akakçe/cimri/sahibinden/arabam gibi birçok siteyi birden tarayabilmesi için bu servislerden birinin (hepsi değil, biri yeterli) ücretsiz hesabından kendi API anahtarını al ve buraya yapıştır — EROAI senin adına hesap açamaz.</div>
      <div class="ob-grid" id="rkGrid"></div>`;
    after.after(c);
    const grid = c.querySelector('#rkGrid');
    RK_INFO.forEach(p => {
      const row = document.createElement('label');
      row.innerHTML = `${E(p.label)} (<a href="#" data-url="${p.url}" class="rklink">ücretsiz anahtar al</a>)<input class="inp" id="rk_${p.name}" type="password" autocomplete="off" placeholder="anahtar yapıştır">`;
      grid.appendChild(row);
      row.querySelector('.rklink').onclick = (e) => { e.preventDefault(); window.open ? window.open(p.url, '_blank') : api('open_url', {url: p.url}); };
    });
    const btns = document.createElement('div'); btns.className = 'flex wrap'; btns.style.cssText = 'margin:6px 0';
    btns.innerHTML = '<button class="btn" id="rkSave">Kaydet</button>';
    c.appendChild(btns);
    btns.querySelector('#rkSave').onclick = async () => {
      let saved = 0;
      for (const p of RK_INFO) {
        const inp = c.querySelector('#rk_' + p.name); const v = (inp.value || '').trim();
        if (!v) continue;
        const r = await api('apikey', {name: p.name, key: v});
        if (r.ok) { saved++; inp.value = ''; inp.placeholder = 'kayıtlı ✓'; }
        else toast(p.label + ': ' + r.error, true);
      }
      toast(saved ? saved + ' anahtar kaydedildi.' : 'Girilen anahtar yok.', !saved);
    };
    api('research_keys', {}).then(r => {
      if (!r.ok) return;
      RK_INFO.forEach(p => { if (r.keys[p.name]) { const inp = c.querySelector('#rk_' + p.name); if (inp) inp.placeholder = 'kayıtlı ✓'; } });
    }).catch(() => {});
  }
  document.addEventListener('sari-update', e => { LIC.update = (e.detail && e.detail.build) || 'yeni'; paintHeader(); drawLicCard(); toast('Yeni EROAI sürümü var — üstteki “Güncelle” düğmesine bas.', false); });
  setTimeout(refreshLic, 1500); setInterval(refreshLic, 60000);
})();
