/* SARI — ana ekran dışındaki görünümler. Hepsi gerçek sunucu uç noktalarına bağlıdır. */
'use strict';
const Pages = (() => {
  const root = $('#pages'); let timer = null; let cur = null;
  const card = (title, ic, inner, extra) => `<div class="cardx" ${extra || ''}><h3>${ic ? icon(ic) : ''}${esc(title)}</h3>${inner}</div>`;
  const head = (t, sub, right) => `<div class="pg-head"><h2>${esc(t)}</h2><span class="sub">${esc(sub || '')}</span><span class="grow"></span>${right || ''}</div>`;
  const sw = (id, on) => `<div class="sw ${on ? 'on' : ''}" id="${id}" role="switch"></div>`;
  const setRow = (id, t, d, on) => `<div class="setrow"><div class="t"><b>${t}</b><small>${d}</small></div>${sw(id, on)}</div>`;
  const fmtTime = ts => { if (!ts) return '—'; const d = new Date(ts * 1000); return d.toLocaleString('tr-TR', {day:'2-digit', month:'2-digit', hour:'2-digit', minute:'2-digit'}); };
  const bind = (id, fn) => { const el = $('#' + id, root); if (el) el.onclick = fn; };
  const stop = () => { if (timer){ clearInterval(timer); timer = null; } };

  async function toggleSetting(key, el){
    const next = !(S.settings[key] === undefined ? el.classList.contains('on') : S.settings[key]);
    const r = await api('setting', {key, value: key === 'voice_mode' ? !S.muted ? false : true : next});
    if (r && r.error) return toast(r.error, true);
    applySettings(r.settings); return r;
  }
  function wireSwitches(){
    const map = {swFull:'full_control', swKbd:'keyboard', swMouse:'mouse', swHidden:'hidden_mode', swAuto:'autostart', swReuse:'reuse_tab', swBadge:'cursor_badge', swPerf:'perf_mode', swYetki:'auto_approve_all', swYetki2:'auto_approve_all', swLoc:'auto_location', swOwn:'own_browser'};
    for (const [id, key] of Object.entries(map)){
      const el = $('#' + id, root); if (!el) continue;
      el.classList.toggle('on', key === 'keyboard' || key === 'mouse' || key === 'reuse_tab' || key === 'cursor_badge' || key === 'auto_location' || key === 'own_browser' ? S.settings[key] !== false : !!S.settings[key]);
      el.onclick = async () => {
        const want = !el.classList.contains('on');
        if (key === 'auto_approve_all' && want && !await confirmBox('Tam Yetki açılsın mı?', 'SARI silme, üzerine yazma, kurulum, kapatma gibi işlemleri SORMADAN yapacak. Sen bilerek açıyorsan devam et. Geri döndürülemez sistem işlemleri (disk biçimlendirme vb.) yine engellenir; her şey denetim kaydına yazılır.', 'Evet, aç')) return;
        const r = await api('setting', {key, value:want});
        if (r.error) return toast(r.error, true);
        applySettings(r.settings); el.classList.toggle('on', want);
        if (r.message) toast(r.message);
      };
    }
    const mic = $('#swMic', root); if (mic){ mic.classList.toggle('on', !S.muted); mic.onclick = async () => { const r = await api('setting', {key:'voice_mode', value:S.muted}); applySettings(r.settings); mic.classList.toggle('on', !S.muted); }; }
  }

  /* ─── Bilgisayar Kontrolü ─── */
  const control = {
    html: () => head('Bilgisayar Kontrolü', 'SARI’nın bilgisayarı nasıl kullanacağını buradan belirle') + `
      <div class="cols c2">
        ${card('Kontrol modları', 'shield', `
          ${setRow('swFull', 'Tam Kontrol', 'Sıradan işleri sormadan yapar. Güvenlik ayarı, şifre/ödeme, silme, kapatma ve yönetici (UAC) işlemleri YİNE sorulur.', 0)}
          ${setRow('swYetki', 'Tam Yetki — her şeyi otomatik onayla', 'Silme, üzerine yazma, kurulum, kapatma gibi onay isteyen işlemler sormadan yapılır. Şifre/ödeme sayfalarına girmek ve diski biçimlendirmek gibi geri döndürülemez işlemler yine engellenir. Her işlem denetim kaydına yazılır. Acil durdurma: Ctrl+Alt+F12.', 0)}
          ${setRow('swKbd', 'Klavye kontrolü', 'Kapalıyken SARI tuşa basamaz ve yazı yazamaz.', 1)}
          ${setRow('swMouse', 'Fare kontrolü', 'Kapalıyken SARI tıklayamaz, sürükleyemez, kaydıramaz.', 1)}
          ${setRow('swPerf', 'Performans modu', 'Tüm animasyonlar ve bulanıklık efektleri durur; arayüz en hızlı şekilde çalışır. Yavaş bilgisayarlarda önerilir.', 0)}
          ${setRow('swBadge', 'Fare yanında SARI rozeti', 'SARI açıkken imlecin yanında altın “S” rozeti imleci takip eder; görevde halka atar. Ekran görüntüsünde de görünür, böylece SARI imlecin yerini bilir.', 1)}
          ${setRow('swOwn', 'SARI’nın kendi tarayıcısı', 'Web işleri (YouTube, formlar, hesaplar) SARI’nın kendi tarayıcı penceresinde ve sayfayı doğrudan okuyarak yapılır: çok daha hızlı ve güvenilir. Eklenti de kurabilir.', 1)}
          ${setRow('swReuse', 'Açık sekmeyi kullan', 'Adresler yeni sekme/pencere açmadan, açık tarayıcı sekmesinde açılır.', 1)}
          ${setRow('swHidden', 'Gizli mod (arka plan)', 'Pencereyi gizler; SARI dinlemeye ve çalışmaya devam eder. Geri getirmek için Ctrl+Alt+F11.', 0)}
          <div style="margin-top:12px" class="flex wrap"><button class="btn danger" id="btnKill"><i data-i="stop"></i>ACİL DURDUR</button><span class="note">Kısayol: Ctrl+Alt+F12 (her yerden çalışır)</span></div>`)}
        ${card('Bilgisayar görevi ver', 'robot', `
          <textarea id="goalIn" class="inp" rows="4" style="width:100%" placeholder="Örn: Not Defteri’ni aç, ‘Merhaba’ yaz ve Masaüstü’ne kaydet"></textarea>
          <div class="flex" style="margin-top:9px"><button class="btn gold" id="btnGoal"><i data-i="play"></i>Görevi başlat</button><button class="btn" id="btnShotNow"><i data-i="img"></i>Ekran görüntüsü al</button><button class="btn" id="btnStatus"><i data-i="refresh"></i>Durum</button></div>
          <div id="ctlOut" class="note" style="margin-top:10px;white-space:pre-wrap"></div>
          <img id="ctlShot" style="display:none;width:100%;margin-top:8px;border:1px solid var(--line);border-radius:7px">`)}
      </div>
      ${card('Öğrenilen yöntemler', 'hist', `<div id="pbList" class="note">Yükleniyor...</div>`, 'style="margin-top:12px"')}
      <div class="warnbox" style="margin-top:12px">SARI normal yetkide çalışırsa, <b>yönetici olarak açılmış</b> pencerelere fare/klavye gönderemez (Windows kısıtı). Gerekirse Ayarlar → “Yönetici olarak yeniden başlat”.</div>`,
    init(){
      wireSwitches();
      api('playbooks', {}).then(r => {
        const el = $('#pbList', root); if (!el) return;
        const rows = (r && r.items) || [];
        el.innerHTML = rows.length ? rows.map(p => `<div class="setrow"><div class="t"><b>${esc(p.goal)}</b><small>${p.ok ? 'İşe yaradı' : 'İşe yaramadı'} · ${p.uses || 0} kez kullanıldı${p.summary ? ' · ' + esc(p.summary).slice(0, 110) : ''}</small></div></div>`).join('')
          : 'Henüz öğrenilen yöntem yok. Görevleri tamamladıkça SARI burada neyi nasıl yaptığını biriktirir.';
      }).catch(() => {});
      bind('btnKill', async () => { const r = await api('stop', {}); toast(r.message || 'Durduruldu.'); });
      bind('btnGoal', async () => { const g = $('#goalIn', root).value.trim(); if (!g) return toast('Önce bir görev yaz.', true); const r = await api('task', {goal:g}); $('#ctlOut', root).textContent = r.message || r.error; });
      bind('btnStatus', async () => { const r = await api('status', {}); $('#ctlOut', root).textContent = r.message; });
      bind('btnShotNow', async () => { const o = $('#ctlOut', root); o.textContent = 'Ekran görüntüsü alınıyor...'; const r = await api('screenshot', {}); if (!r.ok){ o.textContent = r.error; return; } o.textContent = 'Ekran görüntüsü alındı.'; const im = $('#ctlShot', root); im.src = 'data:image/jpeg;base64,' + r.image; im.style.display = 'block'; });
    }
  };

  /* ─── Otomasyon ─── */
  const PRESETS = [
    ['Bilgisayarı temizle', 'Bilgisayarı temizle: önce system_cleanup ile tara, boyutları raporla, sonra temizle (geçici dosyalar, tarayıcı önbelleği, Prefetch, kalıntılar, Geri Dönüşüm). Önce/sonra boş alan farkını söyle.'],
    ['Performans modu', 'Bilgisayarı hızlandır: Yüksek Performans güç planını ve Oyun Modunu aç, başlangıçta çalışan programları listele ve raporla.'],
    ['Çalışma ortamı', 'Visual Studio Code’u aç ve Chrome’u yeni pencerede aç.'],
    ['YouTube müzik', 'Chrome’da YouTube’da “lofi hip hop” ara ve ilk videoyu oynat.'],
    ['Geliştirici kontrolü', 'Kurulu geliştirme araçlarını denetle (Python, Node, Git, .NET, Java, Visual Studio) ve eksikleri raporla.'],
  ];
  const auto = {
    html: () => head('Otomasyon Senaryoları', 'Sık yaptığın işleri bir kez tanımla, tek tıkla çalıştır') + `
      <div class="cols c2" style="grid-template-columns:1.25fr 1fr">
        ${card('Kayıtlı senaryolar', 'playc', `<div class="tw" style="max-height:330px"><table class="tbl"><thead><tr><th>Ad</th><th>Görev</th><th>Çalıştırma</th><th></th></tr></thead><tbody id="scBody"></tbody></table></div>`)}
        ${card('Yeni senaryo', 'plus', `
          <input id="scName" class="inp" style="width:100%" placeholder="Senaryo adı (örn: Sabah rutini)">
          <textarea id="scGoal" class="inp" rows="5" style="width:100%;margin-top:8px" placeholder="SARI’nın yapacağı işi açıkça yaz..."></textarea>
          <div class="flex" style="margin-top:9px"><button class="btn gold" id="scAdd"><i data-i="check"></i>Kaydet</button></div>
          <div class="note" style="margin:12px 0 6px">Hazır şablonlar (tıkla → forma dolar):</div>
          <div class="flex wrap">${PRESETS.map((p, i) => `<button class="btn sm" data-pre="${i}">${esc(p[0])}</button>`).join('')}</div>`)}
      </div>`,
    async init(){
      const load = async () => {
        const r = await api('scenarios', {action:'list'}); const b = $('#scBody', root); const it = r.items || [];
        b.innerHTML = it.length ? it.map(s => `<tr><td><b>${esc(s.name)}</b></td><td title="${esc(s.goal)}">${esc(String(s.goal).slice(0, 70))}</td><td>${s.runs || 0}× · ${fmtTime(s.last_run)}</td><td style="text-align:right;white-space:nowrap"><button class="btn sm gold" data-run="${s.id}"><i data-i="play"></i>Çalıştır</button> <button class="btn sm danger" data-del="${s.id}"><i data-i="trash"></i></button></td></tr>`).join('') : '<tr><td colspan="4" class="empty">Senaryo yok. Sağdan ekle veya bir şablon seç.</td></tr>';
        fillIcons(b);
        $$('[data-run]', b).forEach(x => x.onclick = async () => { const rr = await api('scenarios', {action:'run', id:+x.dataset.run}); toast(rr.message || rr.error, !rr.ok); load(); });
        $$('[data-del]', b).forEach(x => x.onclick = async () => { if (await confirmBox('Senaryo silinsin mi?', 'Bu senaryo kalıcı olarak silinir.', 'Sil', true)){ await api('scenarios', {action:'delete', id:+x.dataset.del}); load(); } });
      };
      await load();
      $$('[data-pre]', root).forEach(b => b.onclick = () => { const p = PRESETS[+b.dataset.pre]; $('#scName', root).value = p[0]; $('#scGoal', root).value = p[1]; });
      bind('scAdd', async () => { const n = $('#scName', root).value.trim(), g = $('#scGoal', root).value.trim(); if (!n || !g) return toast('Ad ve görev gerekli.', true); const r = await api('scenarios', {action:'add', name:n, goal:g}); toast(r.message || r.error, !r.ok); $('#scName', root).value = ''; $('#scGoal', root).value = ''; load(); });
    }
  };

  /* ─── Uygulamalar ─── */
  const apps = {
    html: () => head('Uygulamalar', 'SARI açtığın programları öğrenir ve hatırlar', `<button class="btn" id="btnDev"><i data-i="term"></i>Geliştirici araçları</button><button class="btn gold" id="btnOpenNew"><i data-i="plus"></i>Program aç</button>`) + `
      ${card('Yazılım Mağazası', 'grid', `<div class="note" style="margin-bottom:8px">Resmi winget kataloğu üzerinden program ara, kur, kaldır ve güncelle. Kurulumlar her zaman onay ister ve gerçek, resmi kaynaktan sessizce yapılır — sahte "başarılı" mesajı verilmez.</div>
      <div class="flex wrap" style="margin-bottom:9px"><select id="swCat" class="inp" style="width:220px"><option value="">— Kategori seç —</option></select>
      <input id="swQ" class="inp" style="flex:1;min-width:180px" placeholder="veya program ara (ör. 'vlc')"><button class="btn sm" id="swSearchBtn"><i data-i="search"></i>Ara</button>
      <button class="btn sm" id="swUpdAllBtn"><i data-i="refresh"></i>Tümünü güncelle</button></div>
      <div id="swResultsWrap" class="tw" style="max-height:260px"><table class="tbl"><thead><tr><th>Program</th><th>Sürüm</th><th></th></tr></thead><tbody id="swBody"><tr><td colspan="3" class="empty">Bir kategori seç veya ara.</td></tr></tbody></table></div>
      <div class="ptl" style="margin:12px 0 3px">Güncellemesi olanlar</div>
      <div class="tw" style="max-height:160px"><table class="tbl"><thead><tr><th>Program</th><th>Sürüm</th><th></th></tr></thead><tbody id="swUpdBody"><tr><td colspan="3" class="empty">—</td></tr></tbody></table></div>
      <div class="ptl" style="margin:12px 0 3px">Kurulum geçmişi</div>
      <div class="tw" style="max-height:160px"><table class="tbl"><thead><tr><th>Zaman</th><th>İşlem</th><th>Sonuç</th></tr></thead><tbody id="swHistBody"><tr><td colspan="3" class="empty">—</td></tr></tbody></table></div>`)}
      ${card('GitHub Eklenti Mağazası', 'puzzle', `<div class="note" style="margin-bottom:8px">SARI'nın ihtiyaç duyduğun açık kaynak bir araç/eklentiyi GitHub'da bulmasını iste, ya da doğrudan bir depo adı/bağlantısı gir. Kurulum ve çalıştırma HER ZAMAN onayını ister; her eklenti yalnız kendi klasörüne kurulur.</div>
      <div class="flex wrap" style="margin-bottom:9px"><input id="extQ" class="inp" style="flex:1;min-width:200px" placeholder="Ara: ör. 'pdf to word' ya da owner/repo"><button class="btn sm" id="extSearchBtn"><i data-i="search"></i>Ara</button><button class="btn sm" id="extCheckBtn"><i data-i="refresh"></i>Güncellemeleri kontrol et</button></div>
      <div id="extSearchOut" style="display:none;margin-bottom:10px"><div class="tw" style="max-height:220px"><table class="tbl"><thead><tr><th>Depo</th><th>Açıklama</th><th></th></tr></thead><tbody id="extSearchBody"></tbody></table></div></div>
      <div class="tw" style="max-height:320px"><table class="tbl"><thead><tr><th>Eklenti</th><th>Bilgi</th><th></th></tr></thead><tbody id="extBody"></tbody></table></div>`)}
      ${card('İndirim Takipçisi', 'trend', `<div class="note" style="margin-bottom:8px">Bir ürün/arama ekle; SARI açıkken ~30 dakikada bir arka planda tarar, indirim bulununca sesli haber verir. Tek bir mağaza değil, etiketin (kategorinin) tüm mağazaları taranır. Ayarlar'daki Tavily/Brave/SerpApi/Firecrawl anahtarlarını kullanır (price_research ile aynı), ayrıca anahtar girmene gerek yok.</div>
      <div class="flex wrap" style="margin-bottom:9px"><input id="indAd" class="inp" style="flex:1;min-width:160px" placeholder="Ürün/arama, ör. 'siyah spor ayakkabı'">
      <select id="indTag" class="inp" style="width:160px">
        <option value="">(etiketsiz / genel)</option>
        <option value="telefon">Telefon</option><option value="elektronik">Elektronik</option><option value="emlak">Emlak</option>
        <option value="oto">Oto</option><option value="market">Market/Mutfak</option><option value="yemek">Yemek</option>
        <option value="mobilya">Mobilya</option><option value="tekstil">Tekstil/Giyim</option><option value="kozmetik">Kozmetik</option>
        <option value="insaat">İnşaat</option><option value="evcilhayvan">Evcil Hayvan</option><option value="kitap">Kitap</option>
        <option value="spor">Spor</option><option value="bebek">Bebek</option><option value="uluslararasi">Uluslararası</option>
      </select>
      <button class="btn sm gold" id="indAddBtn"><i data-i="plus"></i>Takibe Al</button>
      <button class="btn sm" id="indCheckBtn"><i data-i="refresh"></i>Şimdi Kontrol Et</button></div>
      <div class="tw" style="max-height:300px"><table class="tbl"><thead><tr><th>Ürün</th><th>Etiketler</th><th>Bilinen en düşük</th><th>Son kontrol</th><th></th></tr></thead><tbody id="indBody"></tbody></table></div>`)}
      ${card('Instagram İzleme (deneysel)', 'eye', `<div class="note" style="margin-bottom:8px">SARI, kendi bağımsız tarayıcısıyla (normal Chrome profiline DOKUNMAZ) belirttiğin kişiden gelen YENİ Instagram mesajlarını arka planda izler ve sesli+masaüstü bildirimle haber verir — mesaj YAZMAZ/GÖNDERMEZ, sadece okur. İlk bağlantıda veya oturum geçersiz olduğunda tarayıcı GÖRÜNÜR açılır; giriş/doğrulamayı SEN yaparsın (SARI şifre/kod yazmaz, CAPTCHA'yı aşmaya çalışmaz). Başlatmak her zaman onay ister.</div>
      <div class="flex wrap" style="margin-bottom:9px"><input id="igName" class="inp" style="flex:1;min-width:140px" placeholder="Görev adı (iste­ğe bağlı)"><input id="igContact" class="inp" style="flex:1;min-width:160px" placeholder="İzlenecek kişi (Instagram görünen adı)"><button class="btn sm gold" id="igAddBtn"><i data-i="plus"></i>Görev Oluştur</button></div>
      <div class="kv" style="margin-bottom:6px"><span>Arka plan süreci</span><span id="igWorkerStatus">—</span></div>
      <div class="tw" style="max-height:260px"><table class="tbl"><thead><tr><th>Görev</th><th>Durum</th><th></th></tr></thead><tbody id="igBody"><tr><td colspan="3" class="empty">Henüz görev yok.</td></tr></tbody></table></div>`)}
      ${card('Öğrenilen programlar', 'grid', `<div class="tw" style="max-height:380px"><table class="tbl"><thead><tr><th>Program</th><th>Açılış</th><th>Son kullanım</th><th>Yol</th><th></th></tr></thead><tbody id="apBody"></tbody></table></div>
      <div class="note" style="margin-top:8px">Bir programı SARI ile (sesle, yazıyla veya buradan) açtıkça listeye eklenir ve hafızana işlenir.</div>`)}`,
    async init(){
      const load = async () => {
        const r = await api('apps', {}); const it = r.items || []; const b = $('#apBody', root);
        b.innerHTML = it.length ? it.map(a => `<tr><td><b>${esc(a.name)}</b></td><td>${a.opens}</td><td>${fmtTime(a.last_opened)}</td><td title="${esc(a.path || '')}">${esc(a.path || '—')}</td><td style="text-align:right;white-space:nowrap"><button class="btn sm gold" data-open="${esc(a.name)}"><i data-i="open"></i>Aç</button> <button class="btn sm" data-forget="${esc(a.name)}"><i data-i="trash"></i></button></td></tr>`).join('') : '<tr><td colspan="5" class="empty">Henüz öğrenilen program yok.<br>“Program Aç” ile bir uygulama aç; burada görünür.</td></tr>';
        fillIcons(b);
        $$('[data-open]', b).forEach(x => x.onclick = async () => { await doOpen(x.dataset.open); load(); });
        $$('[data-forget]', b).forEach(x => x.onclick = async () => { await api('apps_forget', {name:x.dataset.forget}); load(); });
      };
      const loadInd = async () => {
        const r = await api('indirim_list', {}); const it = r.items || []; const b = $('#indBody', root);
        if (!b) return;
        b.innerHTML = it.length ? it.map(x => {
          const tags = (x.etiketler || []).map(t => `<span style="display:inline-flex;align-items:center;gap:3px;border:1px solid var(--line);border-radius:10px;padding:1px 7px;margin-right:4px;font-size:10px">${esc(t)} <a href="#" data-untag="${esc(x.id)}|${esc(t)}" style="color:inherit;text-decoration:none">×</a></span>`).join('') || '<span class="note">etiketsiz</span>';
          const fiyat = x.en_dusuk_fiyat ? Math.round(x.en_dusuk_fiyat).toLocaleString('tr-TR') + ' TL' : '—';
          const son = x.son_kontrol ? fmtTime(x.son_kontrol) : 'henüz taranmadı';
          return `<tr><td><b>${esc(x.ad)}</b></td><td>${tags} <a href="#" data-addtag="${esc(x.id)}" title="Etiket ekle">+ etiket</a></td><td>${fiyat}</td><td>${son}</td><td style="text-align:right"><button class="btn sm danger" data-indrm="${esc(x.id)}"><i data-i="trash"></i></button></td></tr>`;
        }).join('') : '<tr><td colspan="5" class="empty">Henüz takip edilen ürün yok. Yukarıdan bir ürün ekle.</td></tr>';
        fillIcons(b);
        $$('[data-indrm]', b).forEach(x => x.onclick = async () => { if (await confirmBox('Takipten çıkar?', 'Bu ürün takipten çıkarılacak.', 'Çıkar', true)){ await api('indirim_remove', {id:x.dataset.indrm}); loadInd(); } });
        $$('[data-untag]', b).forEach(x => x.onclick = async e => { e.preventDefault(); const [id, tag] = x.dataset.untag.split('|'); await api('indirim_tag_remove', {id, tag}); loadInd(); });
        $$('[data-addtag]', b).forEach(x => x.onclick = async e => { e.preventDefault(); const tag = await askText('Etiket ekle', {placeholder:"ör. elektronik", ok:'Ekle'}); if (tag){ await api('indirim_tag_add', {id:x.dataset.addtag, tag:tag.trim().toLowerCase()}); loadInd(); } });
      };
      const IG_STATUS_CSS = {CALISIYOR:'ok', OLUSTURULDU:'na', BEKLIYOR_KISI:'na', DURAKLATILDI:'na',
        DURDURULDU:'', OTURUM_GECERSIZ:'no', KISI_BULUNAMADI:'no', HATA:'no', OKUMA_HATASI:'no'};
      const loadIg = async () => {
        const r = await api('ig_list', {}); const it = r.items || []; const b = $('#igBody', root);
        const ws = $('#igWorkerStatus', root);
        if (ws) ws.innerHTML = r.worker_alive ? '<span class="tag ok">ÇALIŞIYOR</span>' : '<span class="tag na">kapalı (bir görev başlatılınca açılır)</span>';
        if (!b) return;
        b.innerHTML = it.length ? it.map(x => {
          const cls = IG_STATUS_CSS[x.status] || '';
          const running = x.desired_state === 'calistir';
          const acts = [];
          if (!running) acts.push(`<button class="btn sm gold" data-igstart="${x.id}"><i data-i="play"></i>Başlat</button>`);
          else acts.push(`<button class="btn sm" data-igpause="${x.id}"><i data-i="stop"></i>Duraklat</button>`);
          acts.push(`<button class="btn sm danger" data-igdel="${x.id}" title="Sil"><i data-i="trash"></i></button>`);
          return `<tr><td><b>${esc(x.name)}</b><div class="note" style="font-size:10px">${esc(x.contact || '(kişi belirtilmedi)')}</div></td>`
            + `<td><span class="tag ${cls}">${esc(x.status || 'OLUSTURULDU')}</span>${x.last_error ? `<div class="note" style="font-size:10px;margin-top:2px">${esc(x.last_error)}</div>` : ''}</td>`
            + `<td style="text-align:right;white-space:nowrap">${acts.join(' ')}</td></tr>`;
        }).join('') : '<tr><td colspan="3" class="empty">Henüz görev yok. Yukarıdan bir kişi belirtip görev oluştur.</td></tr>';
        fillIcons(b);
        $$('[data-igstart]', b).forEach(x => x.onclick = async () => { const rr = await api('ig_start_bg', {id:+x.dataset.igstart}); toast(rr.message || rr.error, !rr.ok); setTimeout(loadIg, 1500); });
        $$('[data-igpause]', b).forEach(x => x.onclick = async () => { const rr = await api('ig_pause', {id:+x.dataset.igpause}); toast(rr.message || rr.error, !rr.ok); loadIg(); });
        $$('[data-igdel]', b).forEach(x => x.onclick = async () => { if (await confirmBox('Görev silinsin mi?', 'Bu izleme görevi kalıcı olarak silinecek.', 'Sil', true)){ const rr = await api('ig_delete', {id:+x.dataset.igdel}); toast(rr.message || rr.error, !rr.ok); setTimeout(loadIg, 1200); } });
      };
      await loadIg();
      bind('igAddBtn', async () => {
        const contact = $('#igContact', root).value.trim(); if (!contact) { toast('İzlenecek kişiyi yaz.', true); return; }
        const name = $('#igName', root).value.trim();
        const rr = await api('ig_create', {name, contact});
        toast(rr.message || rr.error, !rr.ok);
        if (rr.ok){ $('#igContact', root).value = ''; $('#igName', root).value = ''; loadIg(); }
      });
      const extIcon = e => `<span class="pill" style="display:inline-flex;align-items:center;justify-content:center;width:22px;height:22px;border-radius:6px;background:var(--acc);color:#1a1200;font-weight:800;margin-right:6px">${esc(e.icon)}</span>`;
      const loadExt = async () => {
        const r = await api('ext_list', {}); const it = r.items || []; const b = $('#extBody', root);
        b.innerHTML = it.length ? it.map(e => {
          const warn = (e.warnings || []).length ? `<div style="color:var(--red,#ff4d4d);font-size:11px;margin-top:2px">UYARI: ${esc(e.warnings.join(', '))}</div>` : '';
          const itype = e.install_type_label ? `<div style="margin-top:2px">${esc(e.install_type_label)}</div>` : '';
          const info = `<div>${esc(e.license || 'bilinmiyor')} · ${esc(e.permissions || '')}${e.status === 'disabled' ? ' · <b style="color:var(--dim)">DEVRE DIŞI</b>' : ''}</div>${itype}${warn}`;
          const acts = [];
          if (e.status === 'enabled'){
            if (e.runnable) acts.push(`<button class="btn sm gold" data-run="${esc(e.name)}"><i data-i="play"></i>Çalıştır</button>`);
            acts.push(`<button class="btn sm" data-off="${esc(e.name)}" title="Devre dışı bırak"><i data-i="stop"></i></button>`);
            acts.push(`<button class="btn sm" data-upd="${esc(e.name)}" title="Güncelle"><i data-i="refresh"></i></button>`);
          } else {
            acts.push(`<button class="btn sm gold" data-on="${esc(e.name)}">Etkinleştir</button>`);
          }
          acts.push(`<button class="btn sm danger" data-rm="${esc(e.name)}" title="Kaldır"><i data-i="trash"></i></button>`);
          return `<tr><td>${extIcon(e)}<b>${esc(e.name)}</b><div class="note" style="margin-top:2px">${esc((e.desc || '').slice(0, 70))}</div></td><td style="font-size:11px;color:var(--dim)">${info}</td><td style="text-align:right;white-space:nowrap">${acts.join(' ')}</td></tr>`;
        }).join('') : '<tr><td colspan="3" class="empty">Henüz kurulu eklenti yok. Yukarıdan ara veya bir depo adı/bağlantısı gir.</td></tr>';
        fillIcons(b);
        $$('[data-run]', b).forEach(x => x.onclick = async () => { const rr = await api('ext_run', {name:x.dataset.run}); toast(rr.message || rr.error, !rr.ok); });
        $$('[data-off]', b).forEach(x => x.onclick = async () => { const rr = await api('ext_disable', {name:x.dataset.off}); toast(rr.message || rr.error, !rr.ok); loadExt(); });
        $$('[data-on]', b).forEach(x => x.onclick = async () => { const rr = await api('ext_enable', {name:x.dataset.on}); toast(rr.message || rr.error, !rr.ok); loadExt(); });
        $$('[data-upd]', b).forEach(x => x.onclick = async () => { const rr = await api('ext_update', {name:x.dataset.upd}); toast(rr.message || rr.error, !rr.ok); loadExt(); });
        $$('[data-rm]', b).forEach(x => x.onclick = async () => { if (await confirmBox('Eklenti kaldırılsın mı?', x.dataset.rm + ' kaldırılacak (önce yedeklenir, sonra geri yüklenebilir).', 'Kaldır', true)){ const rr = await api('ext_remove', {name:x.dataset.rm}); toast(rr.message || rr.error, !rr.ok); loadExt(); } });
      };
      const swRow = (r) => `<tr><td><b>${esc(r.name)}</b><div class="note" style="font-size:10px">${esc(r.id)}</div></td><td>${esc(r.version || '')}</td><td style="text-align:right;white-space:nowrap">${
        r.installed ? '<span class="tag ok">KURULU</span> ' : ''}<button class="btn sm gold" data-swkur="${esc(r.id)}" data-swname="${esc(r.name)}"><i data-i="down"></i>Kur</button> <button class="btn sm danger" data-swkaldir="${esc(r.id)}" data-swname2="${esc(r.name)}"><i data-i="trash"></i></button></td></tr>`;
      const wireSwRows = (b) => {
        fillIcons(b);
        $$('[data-swkur]', b).forEach(x => x.onclick = async () => { const rr = await api('software_install_bg', {id:x.dataset.swkur, name:x.dataset.swname}); toast(rr.message || rr.error, !rr.ok); });
        $$('[data-swkaldir]', b).forEach(x => x.onclick = async () => { if (await confirmBox('Program kaldırılsın mı?', (x.dataset.swname2 || x.dataset.swkaldir) + ' kaldırılacak.', 'Kaldır', true)){ const rr = await api('software_uninstall_bg', {id:x.dataset.swkaldir, name:x.dataset.swname2}); toast(rr.message || rr.error, !rr.ok); } });
      };
      const loadSwCats = async () => {
        const r = await api('software_categories', {}); const sel = $('#swCat', root); if (!sel) return;
        sel.innerHTML = '<option value="">— Kategori seç —</option>' + (r.items || []).map(c => `<option value="${esc(c.key)}">${esc(c.label)} (${c.count})</option>`).join('');
        sel.onchange = async () => {
          if (!sel.value) return;
          const rr = await api('software_category_apps', {key: sel.value}); const b = $('#swBody', root);
          b.innerHTML = (rr.items || []).length ? rr.items.map(swRow).join('') : '<tr><td colspan="3" class="empty">Bu kategoride program yok.</td></tr>';
          wireSwRows(b);
        };
      };
      const loadSwUpdates = async () => {
        const r = await api('software_upgrades', {}); const b = $('#swUpdBody', root); if (!b) return;
        b.innerHTML = (r.items || []).length ? r.items.map(swRow).join('') : '<tr><td colspan="3" class="empty">Güncellemesi olan program yok (veya Windows değil).</td></tr>';
        wireSwRows(b);
      };
      const loadSwHistory = async () => {
        const r = await api('software_history', {limit:20}); const b = $('#swHistBody', root); if (!b) return;
        b.innerHTML = (r.items || []).length ? r.items.map(h => `<tr><td>${fmtTime(h.ts)}</td><td>${esc(h.action)} — ${esc(h.name || h.id || '')}</td><td>${h.ok ? '<span class="tag ok">OK</span>' : '<span class="tag no">HATA</span>'}</td></tr>`).join('') : '<tr><td colspan="3" class="empty">Henüz işlem yok.</td></tr>';
      };
      await loadSwCats(); await loadSwUpdates(); await loadSwHistory();
      bind('swSearchBtn', async () => {
        const q = $('#swQ', root).value.trim(); if (!q) return;
        const b = $('#swBody', root); b.innerHTML = '<tr><td colspan="3" class="empty">Aranıyor…</td></tr>';
        const r = await api('software_search', {q});
        if (!r.ok){ b.innerHTML = `<tr><td colspan="3" class="empty">${esc(r.error || 'Sonuç yok.')}</td></tr>`; return; }
        b.innerHTML = (r.items || []).length ? r.items.map(swRow).join('') : '<tr><td colspan="3" class="empty">Sonuç bulunamadı.</td></tr>';
        wireSwRows(b);
      });
      bind('swUpdAllBtn', async () => {
        if (!await confirmBox('Tüm programlar güncellensin mi?', 'Güncellemesi olan tüm programlar winget ile güncellenecek.', 'Güncelle', true)) return;
        const rr = await api('software_upgrade_bg', {id:''});
        toast(rr.message || rr.error, !rr.ok);
      });
      await load(); await loadExt(); await loadInd();
      bind('indAddBtn', async () => {
        const ad = $('#indAd', root).value.trim(); if (!ad) return;
        const tag = $('#indTag', root).value;
        const rr = await api('indirim_add', {ad, tag});
        toast(rr.message || rr.error, !rr.ok);
        if (rr.ok){ $('#indAd', root).value = ''; loadInd(); }
      });
      bind('indCheckBtn', async () => {
        toast('Taranıyor, birkaç saniye sürebilir…');
        const rr = await api('indirim_check_now', {});
        modal({title:'İndirim kontrolü', icon:'trend', html:`<pre style="white-space:pre-wrap">${esc(rr.message || rr.error || '')}</pre>`, buttons:[{label:'Kapat', value:true, primary:true}]});
        loadInd();
      });
      bind('btnOpenNew', async () => { const n = await askText('Program aç', {icon:'win', placeholder:'Program adı', ok:'Aç'}); if (n){ await doOpen(n); load(); } });
      bind('btnDev', async () => { const r = await api('dev_check', {}); modal({title:'Geliştirici araçları', icon:'term', html:`<pre>${esc(r.text || r.error)}</pre><div class="note" style="margin-top:8px">Eksik bir aracı kurmak için SARI’ya söyle: “Visual Studio’yu kur”. Resmi winget kaynağından, onayınla kurulur.</div>`, buttons:[{label:'Kapat', value:true, primary:true}]}); });
      bind('extSearchBtn', async () => {
        const q = $('#extQ', root).value.trim(); if (!q) return;
        const wrap = $('#extSearchOut', root), sb = $('#extSearchBody', root);
        wrap.style.display = 'block';
        sb.innerHTML = '<tr><td colspan="3" class="empty">Aranıyor…</td></tr>';
        const r = await api('ext_search', {query:q});
        if (!sb.isConnected) return;
        if (!r.ok){
          sb.innerHTML = `<tr><td colspan="3" class="empty">Arama başarısız: ${esc(r.error || 'bilinmeyen hata')}. <button class="btn sm" id="extRetry">Tekrar dene</button></td></tr>`;
          const rb = $('#extRetry', sb); if (rb) rb.onclick = () => $('#extSearchBtn', root).click();
          return;
        }
        const items = r.items || [];
        sb.innerHTML = items.length ? items.map(it => {
          const av = it.avatar_url ? `<img src="${esc(it.avatar_url)}" style="width:22px;height:22px;border-radius:6px;vertical-align:middle;margin-right:6px">` : '';
          const upd = it.updated_at ? new Date(it.updated_at).toLocaleDateString('tr-TR') : '—';
          return `<tr><td>${av}<a href="#" data-open-url="${esc(it.url)}">${esc(it.full_name)}</a><div class="note">${it.stars} yıldız · ${esc(it.language)} · ${esc(it.license || 'lisans yok')} · son güncelleme ${upd}</div></td><td style="font-size:11px">${esc(it.desc)}</td><td style="text-align:right"><button class="btn sm gold" data-install="${esc(it.full_name)}"><i data-i="plus"></i>Kur</button></td></tr>`;
        }).join('') : '<tr><td colspan="3" class="empty">Sonuç bulunamadı. Daha genel bir terimle tekrar dene.</td></tr>';
        fillIcons(sb);
        $$('[data-install]', sb).forEach(x => x.onclick = async () => { const rr = await api('ext_install', {repo:x.dataset.install}); toast(rr.message || rr.error, !rr.ok); loadExt(); });
        $$('[data-open-url]', sb).forEach(x => x.onclick = e => { e.preventDefault(); api('open_url', {url:x.dataset.openUrl}); });
      });
      bind('extCheckBtn', async () => { const r = await api('ext_check_updates', {}); modal({title:'Eklenti güncellemeleri', icon:'refresh', html:`<pre>${esc(r.message || r.error || '')}</pre>`, buttons:[{label:'Kapat', value:true, primary:true}]}); });
    }
  };

  /* ─── Dosya Yönetimi ─── */
  const files = {
    path: '',
    html: () => head('Dosya Yönetimi', 'Gözat, aç, bul. Silme/taşıma işlemleri SARI’ya komutla yapılır ve onay ister') + `
      <div class="flex wrap" style="margin-bottom:9px">
        <button class="btn sm" data-q="desktop">Masaüstü</button><button class="btn sm" data-q="documents">Belgeler</button><button class="btn sm" data-q="downloads">İndirilenler</button><button class="btn sm" data-q="pictures">Resimler</button><button class="btn sm" data-q="projects">SARI Projeler</button>
        <button class="btn sm" id="fUp"><i data-i="up2"></i>Üst klasör</button>
        <input id="fPath" class="inp" style="flex:1;min-width:200px" placeholder="Klasör yolu..."><button class="btn sm gold" id="fGo">Git</button>
        <input id="fFilter" class="inp" style="width:140px" placeholder="Bu klasörde filtrele">
      </div>
      <div class="cardx" style="padding:8px"><div class="tw" style="height:392px"><table class="tbl"><thead><tr><th style="width:55%">Ad</th><th>Tür</th><th>Boyut</th><th>Değişiklik</th><th></th></tr></thead><tbody id="fBody"></tbody></table></div></div>`,
    async init(){
      const openItem = async x => {
        let r = await api('files_open', {path:x.path});
        if (r.needs_confirm){ if (!await confirmBox('Çalıştırılabilir dosya', `${x.name}\n\n${r.reason}. Çalıştırmak istiyor musun?`, 'Çalıştır', true)) return; r = await api('files_open', {path:x.path, confirmed:true}); }
        if (!r.ok) toast(r.error, true);
      };
      const go = async p => {
        const r = await api('files_list', {path:p}); if (!r.ok){ toast(r.error, true); return; }
        files.path = r.path; $('#fPath', root).value = r.path; files.items = r.items; paint();
      };
      const paint = () => {
        const f = ($('#fFilter', root).value || '').toLowerCase(); const b = $('#fBody', root);
        const it = (files.items || []).filter(x => !f || x.name.toLowerCase().includes(f));
        b.innerHTML = it.length ? it.map((x, i) => `<tr data-i="${i}" style="cursor:pointer"><td><b>${esc(x.name)}</b></td><td>${x.dir ? 'Klasör' : esc(x.ext || 'Dosya')}</td><td>${x.dir ? '—' : esc(x.size)}</td><td>${fmtTime(x.mtime)}</td><td style="text-align:right"><button class="btn sm" data-o="${i}"><i data-i="open"></i>${x.dir ? 'Gezginde aç' : 'Aç'}</button></td></tr>`).join('') : '<tr><td colspan="5" class="empty">Klasör boş veya erişilemiyor.</td></tr>';
        fillIcons(b);
        const real = (files.items || []).filter(x => !f || x.name.toLowerCase().includes(f));
        $$('tr[data-i]', b).forEach(tr => tr.ondblclick = () => { const x = real[+tr.dataset.i]; x.dir ? go(x.path) : openItem(x); });
        $$('[data-o]', b).forEach(btn => btn.onclick = async e => { e.stopPropagation(); const x = real[+btn.dataset.o]; openItem(x); });
        $$('tr[data-i]', b).forEach(tr => tr.onclick = () => { const x = real[+tr.dataset.i]; if (x.dir) go(x.path); });
      };
      $$('[data-q]', root).forEach(b => b.onclick = () => go('@' + b.dataset.q));
      bind('fGo', () => go($('#fPath', root).value)); bind('fUp', () => { const up = files.path.replace(/[\\/][^\\/]+[\\/]?$/, ''); go(/^[A-Za-z]:$/.test(up) ? up + '\\' : (up || files.path)); });
      $('#fPath', root).addEventListener('keydown', e => { if (e.key === 'Enter') go(e.target.value); });
      $('#fFilter', root).addEventListener('input', paint);
      go(files.path || '@desktop');
    }
  };

  /* ─── Ayarlar ─── */
  const settings = {
    html: () => head('Ayarlar', 'Davranış, ses, başlangıç ve güvenlik') + `
      <div class="cols c2">
        ${card('Genel', 'gear', `
          ${setRow('swFull', 'Tam Kontrol', 'Sıradan işlemleri sormadan yap. Güvenlik/şifre/ödeme/silme/kapatma her zaman sorulur.', 0)}
          ${setRow('swMic', 'Sesli mod (mikrofon)', 'Kapalıyken SARI seni dinlemez; yazıyla kullanabilirsin.', 1)}
          ${setRow('swYetki2', 'Tam Yetki — her şeyi otomatik onayla', 'Silme, üzerine yazma, kurulum, kapatma gibi onay isteyen işlemler sormadan yapılır. Şifre/ödeme sayfalarına girmek ve diski biçimlendirmek gibi geri döndürülemez işlemler yine engellenir. Her işlem denetim kaydına yazılır. Acil durdurma: Ctrl+Alt+F12.', 0)}
          ${setRow('swKbd', 'Klavye kontrolü', 'SARI’nın tuş basması ve yazması.', 1)}
          ${setRow('swMouse', 'Fare kontrolü', 'SARI’nın tıklaması, sürüklemesi, kaydırması.', 1)}
          ${setRow('swHidden', 'Gizli modda başlat', 'SARI açılışta pencereyi gizler, arka planda çalışır. (Ctrl+Alt+F11 ile aç/kapat)', 0)}
          ${setRow('swAuto', 'Windows ile başlat', 'Bilgisayar açılınca SARI otomatik başlar (Başlangıç klasörüne kısayol ekler).', 0)}`)}
        <div style="display:flex;flex-direction:column;gap:12px">
          ${card('Gemini API', 'spark', `<div class="kv"><span>Durum</span><span id="stApi">—</span></div><div class="kv"><span>Anahtar</span><span id="stKey">—</span></div><div class="flex" style="margin-top:9px"><button class="btn" id="btnKey"><i data-i="lock"></i>Anahtarı değiştir</button></div>`)}
          ${card('Yapay Zeka Sağlayıcısı', 'cpu', `<div class="flex wrap" id="provPills" style="gap:6px"><button class="btn" data-pv="otomatik">Otomatik</button><button class="btn" data-pv="gemini">Gemini</button><button class="btn" data-pv="ollama">Ollama (yerel)</button><button class="btn" data-pv="chatgpt">ChatGPT</button></div><div class="kv" style="margin-top:9px"><span>Şu an kullanılan</span><span id="provNow">—</span></div><div class="kv"><span>Ollama durumu</span><span id="provOllama">—</span></div><div id="provInstallRow" class="flex wrap" style="margin-top:6px;display:none"><button class="btn sm" id="btnOllamaInstall"><i data-i="down"></i>Ollama'yı kur</button></div><div id="provModelRow" class="flex wrap" style="margin-top:6px;display:none"><span class="note" id="provModelTxt" style="margin:0 8px 0 0"></span><button class="btn sm" id="btnOllamaModel"><i data-i="down"></i>Önerilen modeli indir</button></div><div class="note" style="margin-top:6px">Bu seçim YAZILI sohbeti yönlendirir. Ses her zaman Gemini Live üzerinden gider (Ollama'nın ses karşılığı yok).</div>`)}
          ${card('Ana Beyin', 'spark', `<div class="note" style="margin-bottom:8px">Hangi yapay zekanın SARI'nin ANA beyni olacağını seç. Bu seçim değişince SARI ONAYINLA yeniden başlar (anlık, sessiz bir geçiş değildir). Ses her zaman Gemini Live üzerinden gider; bu seçim yalnızca YAZILI sohbeti yönlendirir.</div>
          <div class="flex wrap" id="brainPills" style="gap:6px"><button class="btn" data-brain="gemini">Gemini</button><button class="btn" data-brain="ollama">Ollama (yerel)</button><button class="btn" data-brain="chatgpt">ChatGPT</button></div>
          <div class="kv" style="margin-top:9px"><span>Şu an ana beyin</span><span id="brainNow">—</span></div>
          <div class="ptl" style="margin:12px 0 3px">ChatGPT bağlantısı</div>
          <div class="kv"><span>Durum</span><span id="cgStatus">—</span></div>
          <div class="flex wrap" style="margin-top:8px"><button class="btn sm gold" id="btnCgConnect"><i data-i="plus"></i>ChatGPT Hesabını Bağla</button><button class="btn sm" id="btnCgTest"><i data-i="refresh"></i>Bağlantıyı Test Et</button><button class="btn sm danger" id="btnCgDisconnect"><i data-i="trash"></i>Bağlantıyı Kes</button></div>
          <div class="flex wrap" style="margin-top:8px"><input id="cgApiKey" class="inp" style="flex:1;min-width:160px" type="password" placeholder="veya OpenAI API anahtarı (ücretli)"><button class="btn sm" id="btnCgKey">Kaydet</button></div>
          <div class="note" style="margin-top:6px">Hesap bağlantısı ChatGPT Plus/Pro plan paylaşımını kullanır (resmi "Sign in with ChatGPT" akışı); API anahtarı ise ayrı, ücretli bir kullanımdır. Go aboneliğinin plan paylaşımına uygunluğu OpenAI tarafında belirlenir, SARI bunu garanti edemez.</div>`)}
          ${card('Görünüm ve Tema', 'layers', `<div id="themeBox" class="theme-grid"></div><div class="note" style="margin:8px 0 6px">Tema ya da rengi sesle de değiştirebilirsin: “neon temasına geç”, “arayüzü mavi yap”.</div><div class="ptl">Göster / gizle</div><div id="hideBox" class="hide-grid"></div><div class="flex wrap" style="margin-top:8px"><button class="btn" id="hideAll"><i data-i="check"></i>Hepsini göster</button></div>`)}
          ${card('Hesaplar ve Profil', 'shield', `<div id="acctBox" class="note">Yükleniyor…</div>`)}
          ${card('Çip Tak', 'mic', `<div id="chipBox" class="chips"></div><div class="note" style="margin-top:8px">Bir çipe tıkla: ses anında değişir. kalem ile adını değiştir.</div>`)}
          ${card('İzinler', 'shield', `<div id="permBox"></div><div class="flex wrap" style="margin-top:9px"><button class="btn" id="permAll"><i data-i="lock"></i>Tüm izinleri iste</button></div><div class="note" style="margin-top:6px">Konum (hava durumu), mikrofon ve kamera için Windows sayfalarını açar. İlk açılışta yalnızca konum istenir. Windows izni sadece sen verebilirsin; butona basınca ilgili Windows sayfası açılır, anahtarı AÇ yeterli.</div>`)}
          ${setRow('swLoc', 'Konumu otomatik algıla', 'Hava durumu bilgisayarın konumundan alınır (şehir seçili değilse).', 1)}
          ${card('Sistem', 'shield', `<div class="kv"><span>Yetki</span><span id="stAdmin">—</span></div><div class="flex wrap" style="margin-top:9px"><button class="btn" id="btnElev"><i data-i="power"></i>Yönetici olarak yeniden başlat</button><button class="btn danger" id="btnClr"><i data-i="trash"></i>Geçmişi temizle</button></div>`)}
        </div>
      </div>`,
    async init(){
      wireSwitches(); if (window.renderLicense) window.renderLicense(root); if (window.renderAccounts) window.renderAccounts(root);
      const r = await api('about', {}); if (r.ok){ $('#stApi', root).innerHTML = S.apiOk ? '<span class="tag ok">BAĞLI</span>' : '<span class="tag no">BAĞLI DEĞİL</span>'; $('#stKey', root).textContent = r.key_masked || 'yok'; $('#stAdmin', root).innerHTML = r.admin ? '<span class="tag ok">YÖNETİCİ</span>' : '<span class="tag na">NORMAL KULLANICI</span>';
        chipPicker(root, r.chips); }
      const paintPerms = items => { const b = $('#permBox', root); if (!b) return; b.innerHTML = (items || []).map(i => `<div class="kv"><span>${esc(i.name)}</span><span class="tag ${i.state === 'acik' ? 'ok' : i.state === 'kapali' ? 'no' : 'na'}">${i.state === 'acik' ? 'AÇIK' : i.state === 'kapali' ? 'KAPALI' : 'BİLİNMİYOR'}</span></div>`).join(''); };
      { const pr = await api('permissions', {}); if (pr.ok) paintPerms(pr.items); }
      { const th = $('#themeBox', root), hb = $('#hideBox', root);
        const drawLook = () => { if (!th.isConnected) return;
          const cur = S.settings.theme || 'altin', hid = S.settings.hidden_ui || [];
          th.innerHTML = Object.entries(window.THEMES).map(([id, t]) => { const c = Array.isArray(t.acc) ? t.acc[0] : (t.acc ? ({mavi:'#3aa0ff',yesil:'#37e06a',kirmizi:'#ff4d4d',mor:'#a66bff',turuncu:'#ff8a1f',turkuaz:'#1fd1c4'})[t.acc] : '#ffc21a');
            return `<button class="th${id === cur ? ' on' : ''}" data-th="${id}" style="--c:${c};--b:${t.bg[0]}"><span class="th-sw"></span><span>${esc(t.n)}</span></button>`; }).join('');
          th.querySelectorAll('.th').forEach(b => b.onclick = async () => { const x = await api('setting', {key:'theme', value:b.dataset.th}); if (x.settings) applySettings(x.settings); toast(x.message || x.error, !x.ok); drawLook(); });
          hb.innerHTML = Object.entries(window.HIDEABLE).map(([id, v]) => `<label class="hid"><input type="checkbox" data-h="${id}" ${hid.includes(id) ? '' : 'checked'}><span>${esc(v[0])}</span></label>`).join('');
          hb.querySelectorAll('input').forEach(i => i.onchange = async () => { const list = [...hb.querySelectorAll('input')].filter(z => !z.checked).map(z => z.dataset.h); const x = await api('setting', {key:'hidden_ui', value:list}); if (x.settings) applySettings(x.settings); });
        };
        drawLook(); document.addEventListener('sari-settings', drawLook);
        bind('hideAll', async () => { const x = await api('setting', {key:'hidden_ui', value:[]}); if (x.settings) applySettings(x.settings); drawLook(); toast('Tüm öğeler gösteriliyor.'); });
      }
      bind('permAll', async () => { const x = await api('permission_request', {kind:'all'}); toast(x.message || x.error, !x.ok); if (x.items) paintPerms(x.items); });
      bind('btnKey', () => apiKeyDialog());
      bind('btnElev', async () => { if (!await confirmBox('Yönetici olarak yeniden başlat', 'Windows UAC penceresi açılacak; onaylarsan SARI yönetici yetkisiyle yeniden başlar.', 'Devam')) return; const x = await api('elevate', {}); toast(x.message || x.error, !x.ok); });
      bind('btnClr', async () => { if (!await confirmBox('Geçmiş silinsin mi?', 'Görev geçmişi ve işlem kayıtları silinir. Öğrenilen programlar ve notlar kalır.', 'Sil', true)) return; const x = await api('clear_history', {}); toast(x.message || x.error, !x.ok); });
      await paintProvider();
      const pp = $('#provPills', root);
      if (pp) pp.querySelectorAll('[data-pv]').forEach(b => b.onclick = async () => {
        const x = await api('setting', {key:'ai_provider_mode', value: b.dataset.pv});
        toast(x.message || x.error, !x.ok);
        await paintProvider();
      });
      bind('btnOllamaInstall', async () => {
        const x = await api('ollama_install_bg', {});
        toast(x.message || x.error, !x.ok);
      });
      bind('btnOllamaModel', async () => {
        const x = await api('ollama_model_bg', {});
        toast(x.message || x.error, !x.ok);
      });
      await paintBrain();
      const bp = $('#brainPills', root);
      if (bp) bp.querySelectorAll('[data-brain]').forEach(b => b.onclick = async () => {
        if (!await confirmBox('Ana beyin değiştirilsin mi?', `Ana beyin "${b.textContent}" olarak değiştirilecek ve SARI yeniden başlayacak.`, 'Değiştir ve yeniden başlat', true)) return;
        const x = await api('set_main_brain', {mode: b.dataset.brain});
        if (!x.ok){ toast(x.message || x.error, true); return; }
        toast(x.message); await api('app_restart', {});
      });
      bind('btnCgConnect', async () => { const x = await api('chatgpt_connect_bg', {}); toast(x.message || x.error, !x.ok); });
      bind('btnCgTest', async () => { const x = await api('chatgpt_test_bg', {}); toast(x.message || x.error, !x.ok); });
      bind('btnCgDisconnect', async () => { if (!await confirmBox('Bağlantı kesilsin mi?', 'ChatGPT hesap bağlantısı silinecek.', 'Kes', true)) return; const x = await api('chatgpt_disconnect', {}); toast(x.message || x.error, !x.ok); await paintBrain(); });
      bind('btnCgKey', async () => { const v = $('#cgApiKey', root).value.trim(); if (!v) return; const x = await api('chatgpt_set_api_key', {key: v}); toast(x.message || x.error, !x.ok); if (x.ok) $('#cgApiKey', root).value = ''; await paintBrain(); });
    }
  };

  async function paintBrain(){
    const el = $('#brainPills', root); if (!el || !el.isConnected) return;
    const pr = await api('provider_status', {});
    if (pr.ok){
      el.querySelectorAll('[data-brain]').forEach(b => b.classList.toggle('on', b.dataset.brain === pr.mode || (b.dataset.brain === 'ollama' && pr.mode === 'yerel')));
      const now = $('#brainNow', root);
      if (now) now.innerHTML = pr.mode === 'chatgpt' ? '<span class="tag ok">CHATGPT</span>' : pr.mode === 'gemini' ? '<span class="tag ok">GEMİNİ</span>' : (pr.mode === 'ollama' || pr.mode === 'yerel') ? '<span class="tag ok">OLLAMA</span>' : '<span class="tag na">OTOMATİK (Gemini ana)</span>';
    }
    const cg = await api('chatgpt_status', {});
    const st = $('#cgStatus', root);
    if (st) st.innerHTML = cg.connected ? '<span class="tag ok">HESAP BAĞLI (plan kullanımı)</span>' : cg.has_api_key ? '<span class="tag na">API ANAHTARI KAYITLI (ücretli)</span>' : '<span class="tag no">BAĞLI DEĞİL</span>';
  }

  async function paintProvider(){
    const el = $('#provPills', root); if (!el || !el.isConnected) return;
    const r = await api('provider_status', {});
    if (!r.ok) return;
    el.querySelectorAll('[data-pv]').forEach(b => b.classList.toggle('on', b.dataset.pv === r.mode || (b.dataset.pv === 'ollama' && r.mode === 'yerel')));
    const now = $('#provNow', root);
    if (now) now.innerHTML = r.mode === 'gemini' ? (r.gemini_key ? '<span class="tag ok">GEMİNİ</span>' : '<span class="tag no">GEMİNİ (anahtar yok)</span>')
      : (r.mode === 'ollama' || r.mode === 'yerel') ? (r.ollama_running && r.ollama_models.length ? `<span class="tag ok">OLLAMA — ${esc(r.ollama_models[0])}</span>` : '<span class="tag no">OLLAMA (hazır değil)</span>')
      : r.mode === 'chatgpt' ? '<span class="tag ok">CHATGPT</span>'
      : '<span class="tag na">OTOMATİK (Gemini ana, gerekirse Ollama yedek)</span>';
    const os = $('#provOllama', root);
    if (os) os.innerHTML = !r.ollama_installed ? '<span class="tag na">kurulu değil</span>' : !r.ollama_running ? '<span class="tag no">kurulu, çalışmıyor</span>' : `<span class="tag ok">çalışıyor (${r.ollama_models.length} model)</span>`;
    const instRow = $('#provInstallRow', root); if (instRow) instRow.style.display = r.ollama_installed ? 'none' : 'flex';
    const modRow = $('#provModelRow', root);
    if (modRow){
      const show = r.ollama_installed && r.recommended_model && !r.recommended_model_ready;
      modRow.style.display = show ? 'flex' : 'none';
      const t = $('#provModelTxt', root); if (t && show) t.textContent = `Önerilen: ${r.recommended_model} (${r.hw_level || ''} donanım)`;
    }
  }


  /* ─── Çip Tak: ses çipleri ─── */
  function chipPicker(scope, chips){
    const box = $('#chipBox', scope); if (!box) return;
    const draw = list => {
      box.innerHTML = list.map(c => `<div class="chip${c.active ? ' on' : ''}" data-id="${esc(c.id)}" title="${esc(c.desc)}">
          <span class="chip-led"></span><span class="chip-name">${esc(c.name)}</span><span class="chip-desc">${esc(c.desc)}</span>
          <button class="chip-ed" data-ed="${esc(c.id)}" title="Adını değiştir"><i data-i="edit"></i></button></div>`).join('');
      fillIcons(box);
      box.querySelectorAll('.chip').forEach(el => el.addEventListener('click', async ev => {
        if (ev.target.closest('.chip-ed') || ev.target.closest('input')) return;
        box.querySelectorAll('.chip').forEach(x => x.classList.toggle('on', x === el));
        const x = await api('voice', {chip: el.dataset.id}); toast(x.message || x.error, !x.ok);
        if (x.chips) draw(x.chips);
      }));
      box.querySelectorAll('.chip-ed').forEach(btn => btn.addEventListener('click', ev => {
        ev.stopPropagation();
        const el = btn.closest('.chip'), nm = el.querySelector('.chip-name');
        const inp = document.createElement('input'); inp.className = 'chip-in'; inp.maxLength = 18; inp.value = nm.textContent;
        nm.replaceWith(inp); inp.focus(); inp.select();
        let done = false;
        const save = async () => { if (done) return; done = true;
          const x = await api('voice_rename', {chip: btn.dataset.ed, name: inp.value}); toast(x.message || x.error, !x.ok);
          if (x.chips) draw(x.chips); };
        inp.addEventListener('keydown', e => { if (e.key === 'Enter') save(); if (e.key === 'Escape'){ done = true; draw(list); } e.stopPropagation(); });
        inp.addEventListener('blur', save);
      }));
    };
    draw(chips || []);
  }

  /* ─── Sesli Asistan ─── */
  const voice = {
    html: () => head('Sesli Asistan', 'Gemini Live ile gerçek zamanlı konuşma') + `
      <div class="cols c2">
        ${card('Çip Tak', 'mic', `<div id="chipBox" class="chips"></div><div class="note" style="margin-top:8px">Çipe tıkla → ses anında değişir, SARI yeni sesiyle selam verir. kalem simgesiyle istediğin zaman çipin adını değiştir.</div>`)}
        ${card('Kontrol', 'mic', `
          ${setRow('swMic', 'Mikrofon', 'Kapalıyken seni dinlemez.', 1)}
          <div class="flex wrap" style="margin-top:12px"><button class="btn" id="vPause"><i data-i="stop"></i>Duraklat / devam</button><button class="btn" id="vCut"><i data-i="close"></i>Konuşmayı kes</button></div>
          <div class="kv" style="margin-top:12px"><span>Durum</span><span id="vState">—</span></div>
          <div class="kv"><span>Mikrofon seviyesi</span><span style="width:160px"><div class="srow" style="position:relative;left:0;width:100%;height:12px;border:0;background:transparent"><div class="bar" style="left:0;right:0;bottom:3px"><b id="vLevel" class="g"></b></div></div></span></div>`)}
        ${card('Nasıl çalışır?', 'info', `<div class="note" style="line-height:1.6">• Konuşmaya başla; SARI sustuğunda ~0,35 sn içinde yanıtlar.<br>• “Dur”, “iptal” de: çalışan görev ve ses hemen kesilir.<br>• Gizliyken de dinler (Gizli mod).<br>• Her şeyi yazıyla da yapabilirsin: Ana Ekran’daki kutuya yaz.<br>• SARI konuşurken mikrofon geçici kapatılır (kendi sesini duymaması için).</div>`)}
      </div>`,
    async init(){
      wireSwitches(); { const r = await api('about', {}); if (r.ok) chipPicker(root, r.chips); } bind('vPause', async () => { const r = await api('pause', {}); toast(r.message || r.error); });
      bind('vCut', async () => { const r = await api('stop_audio', {}); toast(r.message || 'Kesildi.'); });
      const upd = () => { const el = $('#vState', root); if (el) el.textContent = $('#stateTxt').textContent; const l = $('#vLevel', root); if (l) l.style.width = Math.min(100, Math.max(S.micS, S.outS) * 100) + '%'; };
      timer = setInterval(upd, 120); upd();
    }
  };

  /* ─── Sistem İzleme ─── */
  function spark(cv, data, color, max){
    const c = cv.getContext('2d'), W = cv.width = cv.clientWidth * 2, H = cv.height = cv.clientHeight * 2; c.clearRect(0, 0, W, H);
    const m = max || Math.max(100, ...data); c.lineWidth = 2.5; c.strokeStyle = color; c.beginPath();
    data.forEach((v, i) => { const x = i / Math.max(1, data.length - 1) * W, y = H - 4 - (v / m) * (H - 10); i ? c.lineTo(x, y) : c.moveTo(x, y); }); c.stroke();
    const g = c.createLinearGradient(0, 0, 0, H); g.addColorStop(0, color + '55'); g.addColorStop(1, color + '00'); c.lineTo(W, H); c.lineTo(0, H); c.fillStyle = g; c.fill();
  }
  const monitor = {
    html: () => head('Sistem İzleme', 'Canlı CPU, bellek, disk, GPU ve ağ') + `
      <div class="cols c4">
        ${[['cpu', 'CPU'], ['ram', 'RAM'], ['disk', 'DİSK (C:)'], ['gpu', 'GPU']].map(([k, n]) => card(n, k, `<div class="big" id="m_${k}">—</div><canvas class="spark" id="s_${k}"></canvas>`)).join('')}
      </div>
      <div class="cols c2" style="margin-top:12px;grid-template-columns:1fr 1.4fr">
        ${card('Ağ', 'wifi', `<div class="flex"><span class="dn" style="color:var(--green)">${icon('down')}</span><b id="m_dn">—</b><span style="margin-left:14px;color:#4cc3ff">${icon('up')}</span><b id="m_up">—</b></div><canvas class="spark" id="s_net"></canvas><div class="kv"><span>Gemini ping</span><span id="m_ping">—</span></div><div class="kv"><span>Çalışma süresi</span><span id="m_up2">—</span></div><div class="kv"><span>Pil</span><span id="m_bat">—</span></div>`)}
        ${card('En çok CPU kullanan 8 işlem', 'trend', `<div class="tw" style="max-height:230px"><table class="tbl"><thead><tr><th>İşlem</th><th>PID</th><th>CPU</th><th>RAM</th></tr></thead><tbody id="m_top"></tbody></table></div>`)}
      </div>`,
    init(){
      const colors = {cpu:'#37e06a', ram:'#4aa3ff', disk:'#ff8a1f', gpu:'#37e06a'};
      const paint = () => { for (const k of Object.keys(colors)){ const h = HIST[k]; const v = h[h.length - 1]; const e = $('#m_' + k, root); if (!e) return; e.textContent = (k === 'gpu' && S.stats.gpu == null) ? 'Algılanamadı' : Math.round(v || 0) + '%'; spark($('#s_' + k, root), h, colors[k], 100); }
        $('#m_dn', root).textContent = kbs(S.stats.net_dn || 0); $('#m_up', root).textContent = kbs(S.stats.net_up || 0); spark($('#s_net', root), HIST.dn, '#37e06a'); $('#m_ping', root).textContent = S.ping == null ? '—' : S.ping + ' ms'; };
      const slow = async () => { const r = await api('monitor', {}); if (!r.ok) return; $('#m_up2', root).textContent = r.uptime; $('#m_bat', root).textContent = r.battery; $('#m_top', root).innerHTML = r.top.map(p => `<tr><td>${esc(p.name)}</td><td>${p.pid}</td><td>${p.cpu.toFixed(1)}%</td><td>${esc(p.mem)}</td></tr>`).join(''); };
      paint(); slow(); timer = setInterval(() => { paint(); }, 1000); const t2 = setInterval(slow, 3000); const old = stop; stop2 = () => clearInterval(t2);
    }
  };
  let stop2 = null;

  /* ─── Program Yönetimi (işlemler) ─── */
  const procs = {
    html: () => head('Program Yönetimi', 'Çalışan programları gör; yanıt vermeyeni sonlandır', `<input id="pFilter" class="inp" style="width:170px" placeholder="Ara..."><select id="pSort" class="inp"><option value="cpu">CPU’ya göre</option><option value="mem">RAM’e göre</option><option value="name">Ada göre</option></select><button class="btn" id="pRef"><i data-i="refresh"></i>Yenile</button>`) + `
      <div class="cardx" style="padding:8px"><div class="tw" style="height:404px"><table class="tbl"><thead><tr><th>İşlem</th><th>PID</th><th>CPU</th><th>RAM</th><th>Kullanıcı</th><th></th></tr></thead><tbody id="pBody"></tbody></table></div></div>`,
    init(){
      const load = async () => {
        const r = await api('procs', {sort:$('#pSort', root).value, q:$('#pFilter', root).value}); const b = $('#pBody', root); if (!b) return;
        b.innerHTML = (r.items || []).map(p => `<tr><td><b>${esc(p.name)}</b></td><td>${p.pid}</td><td>${p.cpu.toFixed(1)}%</td><td>${esc(p.mem)}</td><td>${esc(p.user || '')}</td><td style="text-align:right"><button class="btn sm danger" data-k="${p.pid}" data-n="${esc(p.name)}"><i data-i="close"></i>Sonlandır</button></td></tr>`).join('') || '<tr><td colspan="6" class="empty">İşlem bulunamadı.</td></tr>';
        fillIcons(b);
        $$('[data-k]', b).forEach(x => x.onclick = async () => { if (!await confirmBox('İşlem sonlandırılsın mı?', `${x.dataset.n} (PID ${x.dataset.k}) zorla kapatılacak. Kaydedilmemiş işler kaybolabilir.`, 'Sonlandır', true)) return; const k = await api('procs_kill', {pid:+x.dataset.k}); toast(k.message || k.error, !k.ok); load(); });
      };
      bind('pRef', load); $('#pSort', root).onchange = load; $('#pFilter', root).oninput = () => { clearTimeout(procs._t); procs._t = setTimeout(load, 250); };
      load(); timer = setInterval(load, 4000);
    }
  };

  /* ─── İnternet & Ağ ─── */
  const net = {
    html: () => head('İnternet & Ağ', 'Bağlantı durumu ve gecikme testi', `<button class="btn gold" id="nTest"><i data-i="refresh"></i>Bağlantıyı test et</button>`) + `
      <div class="cols c2">
        ${card('Durum', 'wifi', `<div id="nInfo" class="note">Yükleniyor...</div>`)}
        ${card('Gecikme testi', 'globe', `<div class="tw"><table class="tbl"><thead><tr><th>Sunucu</th><th>Sonuç</th></tr></thead><tbody id="nTbl"><tr><td colspan="2" class="empty">“Bağlantıyı test et”e bas.</td></tr></tbody></table></div><div class="note" style="margin-top:6px">TCP 443 bağlantı süresi ölçülür.</div>`)}
      </div>`,
    async init(){
      const info = async () => { const r = await api('net', {}); $('#nInfo', root).innerHTML = r.ok ? r.rows.map(x => `<div class="kv"><span>${esc(x[0])}</span><span>${esc(x[1])}</span></div>`).join('') : esc(r.error); };
      const test = async () => { $('#nTbl', root).innerHTML = '<tr><td colspan="2" class="empty">Test ediliyor...</td></tr>'; const r = await api('net_test', {}); $('#nTbl', root).innerHTML = (r.items || []).map(x => `<tr><td>${esc(x.host)}</td><td>${x.ms == null ? '<span class="tag no">ULAŞILAMADI</span>' : `<span class="tag ok">${x.ms} ms</span>`}</td></tr>`).join(''); };
      bind('nTest', test); info();
    }
  };

  /* ─── Güvenlik ─── */
  const security = {
    html: () => head('Güvenlik', 'SARI’nın ne yapabildiği ve ne zaman sorduğu', `<button class="btn danger" id="secKill"><i data-i="stop"></i>ACİL DURDUR</button><button class="btn" id="secClr"><i data-i="trash"></i>Kayıtları temizle</button>`) + `
      <div class="cols c2" style="grid-template-columns:1fr 1.5fr">
        <div style="display:flex;flex-direction:column;gap:12px">
          ${card('Her zaman sorulanlar', 'lock', `<div class="note" style="line-height:1.7">Tam Kontrol AÇIK olsa bile:<br>• Güvenlik ayarları (Defender, güvenlik duvarı, UAC)<br>• Şifre / ödeme / giriş pencerelerine yazma<br>• Dosya / klasör silme (Geri Dönüşüm Kutusu’na)<br>• Kapatma / yeniden başlatma<br>• Yönetici (UAC) işlemleri<br>• Mevcut dosyanın üzerine yazma<br>• Çalıştırılabilir dosya indirme<br>• Kodu internete (GitHub) yükleme</div>`)}
          ${card('Hiç yapılmayanlar', 'shield', `<div class="note" style="line-height:1.7">Disk biçimlendirme, bölüm silme, önyükleme ayarı, gölge kopya silme, sürücü kökü / Windows klasörü silme. Bunlar onayla bile ENGELLENİR.</div>`)}
        </div>
        ${card('Denetim kaydı (son 60 işlem)', 'tasks', `<div class="tw" style="max-height:392px"><table class="tbl"><thead><tr><th>Zaman</th><th>Araç</th><th>Risk</th><th>Sonuç</th></tr></thead><tbody id="auBody"></tbody></table></div>`)}
      </div>`,
    async init(){
      const load = async () => { const r = await api('audit', {limit:60}); $('#auBody', root).innerHTML = (r.items || []).map(a => `<tr><td>${fmtTime(a.ts)}</td><td>${esc(a.tool)}</td><td>${a.risk === 'confirm' ? '<span class="tag na">ONAY</span>' : a.risk === 'blocked' ? '<span class="tag no">ENGEL</span>' : '<span class="tag ok">OK</span>'}</td><td title="${esc(a.result)}">${esc(String(a.result).slice(0, 90))}</td></tr>`).join('') || '<tr><td colspan="4" class="empty">Kayıt yok.</td></tr>'; };
      bind('secKill', async () => { const r = await api('stop', {}); toast(r.message || 'Durduruldu.'); });
      bind('secClr', async () => { if (!await confirmBox('Kayıtlar silinsin mi?', 'Görev geçmişi ve denetim kaydı silinir.', 'Sil', true)) return; const x = await api('clear_history', {}); toast(x.message || x.error, !x.ok); load(); });
      load();
    }
  };

  /* ─── Eklentiler / Modüller ─── */
  const plugins = {
    html: () => head('Eklentiler / Modüller', 'Kurulu bileşenler ve gerçek durumları', `<button class="btn" id="plRef"><i data-i="refresh"></i>Yenile</button>`) + `<div class="cardx"><div class="tw" style="max-height:430px"><table class="tbl"><thead><tr><th>Modül</th><th>Ne için</th><th>Durum</th><th>Eksikse</th></tr></thead><tbody id="plBody"></tbody></table></div></div>`,
    async init(){
      const load = async () => { const r = await api('plugins', {}); $('#plBody', root).innerHTML = (r.items || []).map(p => `<tr><td><b>${esc(p.name)}</b></td><td>${esc(p.desc)}</td><td>${p.ok ? '<span class="tag ok">VAR</span>' : '<span class="tag no">YOK</span>'}</td><td>${p.ok ? '' : esc(p.hint)}</td></tr>`).join(''); };
      bind('plRef', load); load();
    }
  };

  /* ─── Hakkında ─── */
  const about = {
    html: () => head('Hakkında', 'SARI v3.0 PRO') + `
      <div class="cols c2">
        ${card('SARI', 'info', `<div class="kv"><span>Sürüm</span><span id="abVer">—</span></div><div class="kv"><span>Tasarım ve geliştirme</span><span><b>ERHAN YAMAN</b></span></div><div class="kv"><span>Yapay zekâ</span><span>Google Gemini (Live API)</span></div><div class="kv"><span>Arayüz</span><span>SARI Web Arayüzü (1154×648 tasarım, her çözünürlüğe ölçeklenir)</span></div><div class="kv"><span>Veri klasörü</span><span id="abData" style="max-width:300px;overflow:hidden;text-overflow:ellipsis">—</span></div>`)}
        ${card('Bilinen sınırlar (dürüst liste)', 'warn', `<div class="note" style="line-height:1.65">• Yönetici (UAC) pencerelerine fare/klavye gönderilemez; SARI yönetici olarak açılmalı.<br>• GPU yüzdesi yalnızca NVIDIA (nvidia-smi) veya Windows sayaçlarıyla okunabilirse görünür; yoksa “—”.<br>• Hava durumu internet gerektirir (wttr.in).<br>• Ekran kaydı, Xbox Game Bar kısayolunu (Win+Alt+R) gönderir; Game Bar kapalıysa kayıt başlamaz.<br>• Şifre, ödeme ve kişisel veri adımları her zaman sana sorulur.</div>`)}
      </div>
      <div class="cols c2" style="margin-top:12px"><div id="sysDetail" style="grid-column:1/-1"></div></div>`,
    async init(){ const r = await api('about', {}); if (r.ok){ $('#abVer', root).textContent = r.version; $('#abData', root).textContent = r.data_dir; }
      const box = $('#sysDetail', root); box.innerHTML = card('Sistem bilgileri', 'monitor', `<div class="note" id="sdNote">Donanım bilgileri okunuyor...</div><div id="sdBody"></div><div class="flex wrap" style="margin-top:8px"><button class="btn" id="sdRef"><i data-i="spark"></i>Yenile</button></div>`); fillIcons(box);
      const load = async force => { const x = await api('sysdetail', {force}); if (!x.ok){ $('#sdNote', root).textContent = x.error || 'Okunamadı.'; return; } $('#sdNote', root).textContent = ''; $('#sdBody', root).innerHTML = x.sections.map(s => `<div class="ptl" style="margin:10px 0 3px">${esc(s.title)}</div>` + s.rows.map(r => `<div class="kv"><span>${esc(r[0])}</span><span>${esc(r[1])}</span></div>`).join('')).join(''); };
      bind('sdRef', () => load(true)); load(false); }
  };

  const defs = {control, auto, apps, files, settings, voice, monitor, procs, net, security, plugins, about};
  function show(v){
    stop(); if (stop2){ stop2(); stop2 = null; }
    if (!defs[v]){ root.innerHTML = ''; cur = null; return; }
    cur = v; root.innerHTML = `<div class="page" style="display:block">${defs[v].html()}</div>`; fillIcons(root); defs[v].init && defs[v].init();
  }
  document.addEventListener('sari-settings', () => { if (cur) wireSwitches(); });
  return {show};
})();
window.Pages = Pages;
