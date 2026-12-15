/* SARI v3.0 PRO — arayüz çekirdeği */
'use strict';
const $ = (s, r) => (r || document).querySelector(s);
const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const DEMO = /[?&]demo=1/.test(location.search);

/* ── Ölçekleme: 1154x648 sahne, pencereye sığdırılır (1600x900 / 1920x1080 / herhangi) ── */
const STAGE_W = 1154, STAGE_H = 648;
function fit(){
  const vw = innerWidth, vh = innerHeight;
  const s = Math.min(vw / STAGE_W, vh / STAGE_H);
  const st = $('#stage');
  st.style.transform = `translate(${(vw - STAGE_W * s) / 2}px,${(vh - STAGE_H * s) / 2}px) scale(${s})`;
  window.__scale = s;
}
addEventListener('resize', fit); fit();

/* Metni kutusuna sığana kadar küçült (üst üste binme / '...' olmasın) */
function fitText(el, max, min){
  if (!el) return;
  el.style.fontSize = max + 'px';
  let f = max;
  while (el.scrollWidth > el.clientWidth + 0.5 && f > min){ f -= 0.5; el.style.fontSize = f + 'px'; }
}

/* ── Genel durum ── */
const S = {
  view:'home', state:'LISTENING', muted:false, paused:false, apiOk:null, settings:{}, online:true,
  mic:0, out:0, micS:0, outS:0, webMode:false, taskRunning:false, stats:{}, ping:null,
};
window.S = S;

async function api(name, data, method){
  try{
    const r = await fetch('/api/' + name, {method: method || 'POST', headers:{'Content-Type':'application/json'}, body: method === 'GET' ? undefined : JSON.stringify(data || {})});
    return await r.json();
  }catch(e){ return {ok:false, error:'Sunucuya ulaşılamadı: ' + e.message}; }
}
window.api = api;

/* ── Bildirim / modal ── */
function toast(msg, err){
  const t = document.createElement('div'); t.className = 'toast' + (err ? ' err' : ''); t.textContent = msg;
  $('#toasts').appendChild(t); setTimeout(() => t.remove(), err ? 6500 : 3800);
}
let modalOpen = null;
function modal(o){
  return new Promise(res => {
    const root = $('#modalRoot'); const done = v => { root.classList.remove('show'); root.innerHTML = ''; modalOpen = null; res(v); };
    const btns = (o.buttons || [{label:'Tamam', value:true, primary:true}]).map((b, i) =>
      `<button class="btn ${b.primary ? 'gold' : ''} ${b.danger ? 'danger' : ''}" data-b="${i}">${esc(b.label)}</button>`).join('');
    root.innerHTML = `<div class="modal"><h3>${o.icon ? icon(o.icon) : ''}${esc(o.title || '')}</h3><div class="mb">${o.html || esc(o.text || '')}</div><div class="mf">${btns}</div></div>`;
    root.classList.add('show'); modalOpen = done;
    $$('.mf .btn', root).forEach(el => el.onclick = () => {
      const b = (o.buttons || [{value:true}])[+el.dataset.b];
      done(typeof b.value === 'function' ? b.value(root) : b.value);
    });
    root.onclick = e => { if (e.target === root && o.dismiss !== false) done(null); };
    const first = $('input,textarea', root); if (first) setTimeout(() => first.focus(), 30);
    if (o.onOpen) o.onOpen(root, done);
    fillIcons(root);
  });
}
async function askText(title, o){
  o = o || {};
  const tag = o.multiline ? 'textarea rows="4"' : 'input type="text"';
  const html = `${o.label ? `<div class="note" style="margin-bottom:6px">${esc(o.label)}</div>` : ''}<${tag} class="inp" id="mIn" placeholder="${esc(o.placeholder || '')}" value="${esc(o.value || '')}" spellcheck="false">${o.multiline ? esc(o.value || '') + '</textarea>' : ''}${o.extra || ''}`;
  return modal({title, icon:o.icon, html, buttons:[{label:'Vazgeç', value:null}, {label:o.ok || 'Tamam', primary:true, value:r => $('#mIn', r).value.trim()}],
    onOpen:(r, done) => { const i = $('#mIn', r); i.addEventListener('keydown', e => { if (e.key === 'Enter' && !o.multiline) done(i.value.trim()); }); }});
}
async function confirmBox(title, text, ok, danger){
  return !!(await modal({title, icon:'warn', text, buttons:[{label:'Hayır', value:false}, {label:ok || 'Evet, izin ver', primary:true, danger, value:true}], dismiss:false}));
}
window.modal = modal; window.askText = askText; window.confirmBox = confirmBox; window.toast = toast;

/* ── Sohbet ── */
const msgsEl = $('#msgs');
function nowHM(d){ d = d || new Date(); return String(d.getHours()).padStart(2,'0') + ':' + String(d.getMinutes()).padStart(2,'0'); }
function copyText(text){
  text = String(text == null ? '' : text);
  const fallback = () => {
    try {
      const ta = document.createElement('textarea'); ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.focus(); ta.select(); document.execCommand('copy'); ta.remove();
      toast('Kopyalandı.');
    } catch (e){ toast('Kopyalanamadı.', true); }
  };
  if (navigator.clipboard && navigator.clipboard.writeText){
    navigator.clipboard.writeText(text).then(() => toast('Kopyalandı.')).catch(fallback);
  } else fallback();
}
window.copyText = copyText;
window.__cbText = window.__cbText || {};
function renderText(t){
  const lines = String(t).split('\n'); const out = []; let chk = [];
  const flush = () => { if (chk.length){ out.push('<div class="chk">' + chk.join('') + '</div>'); chk = []; } };
  let i = 0;
  while (i < lines.length){
    const ln = lines[i];
    const fence = /^\s*```/.test(ln);
    if (fence){
      flush();
      const body = []; i++;
      while (i < lines.length && !/^\s*```\s*$/.test(lines[i])){ body.push(lines[i]); i++; }
      i++;
      const code = body.join('\n');
      const idx = (window.__cbN = (window.__cbN || 0) + 1);
      window.__cbText[idx] = code;
      out.push(`<div class="codeblk"><button class="cbcopy" title="Kodu kopyala" onclick="copyText(window.__cbText[${idx}])">${icon('clip')} Kopyala</button><pre><code>${esc(code)}</code></pre></div>`);
      continue;
    }
    const m = ln.match(/^\s*(\[x\]|\[ok\]|\[!\]|\[x!\])\s*(.*)$/i);
    if (m){ const bad = /!/.test(m[1]); chk.push(`<div><span class="bx ${bad ? 'no' : ''}">${bad ? '!' : '✓'}</span><span>${esc(m[2])}</span></div>`); }
    else { flush(); if (ln.trim() !== '' || out.length) out.push(`<div class="mt">${esc(ln).replace(/`([^`]+)`/g, '<code>$1</code>')}</div>`); }
    i++;
  }
  flush(); return out.join('');
}
function fileCard(f){
  if (!f || !f.url) return '';
  const nm = String(f.name || 'dosya').replace(/[<>&"]/g, ''), kb = f.size ? (f.size > 1048576 ? (f.size / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(f.size / 1024)) + ' KB') : '';
  const ic = f.kind === 'audio' ? 'SES' : f.kind === 'image' ? 'IMG' : (/\.pdf$/i.test(nm) ? 'PDF' : 'DOC');
  return `<div class="fcard"><span class="fic">${ic}</span><span class="fnm"><b>${nm}</b><small>${kb}</small></span>${f.kind === 'audio' ? `<audio controls preload="none" src="${f.url}"></audio>` : ''}<a class="btn gold fdl" href="${f.url}?dl=1" download="${nm}">İndir</a></div>`;
}
function addMsg(who, text, ts, img, file, state, pct){
  if (!String(text || '').trim() && !img && !file) return;
  if (who === 'adim'){
    // Build -55: GOREV KARTI — duz sohbet balonu DEGIL, kucuk bir ilerleme cipi.
    // Build -65: 'pct' (0-100) verilince ayrica kucuk bir YUZDE cubugu da gosterilir
    // (uzun suren kurulum/indirme islemlerinde sessiz beklemek yerine canli ilerleme).
    const st = (state === 'tamam' || state === 'hata') ? state : 'calisiyor';
    const p = (typeof pct === 'number' && pct >= 0 && pct <= 100) ? Math.round(pct) : null;
    const bar = p !== null ? `<div class="adim-bar"><i style="width:${p}%"></i></div><span class="adim-pct">%${p}</span>` : '';
    const row = document.createElement('div'); row.className = 'adim-row';
    row.innerHTML = `<div class="adim-chip ${st}"><span class="dot2"></span><span>${String(text || '').replace(/[<>&]/g, c => ({'<':'&lt;','>':'&gt;','&':'&amp;'}[c]))}</span>${bar}</div>`;
    const stick = msgsEl.scrollTop + msgsEl.clientHeight >= msgsEl.scrollHeight - 30;
    msgsEl.appendChild(row);
    while (msgsEl.children.length > 300) msgsEl.firstChild.remove();
    if (stick) msgsEl.scrollTop = msgsEl.scrollHeight;
    const sm = $('#simpleMsgs');
    if (sm){ const row2 = row.cloneNode(true); const stick2 = sm.scrollTop + sm.clientHeight >= sm.scrollHeight - 30; sm.appendChild(row2); while (sm.children.length > 300) sm.firstChild.remove(); if (stick2) sm.scrollTop = sm.scrollHeight; }
    return;
  }
  const kind = who === 'u' ? 'u' : who === 'err' ? 'err s' : who === 'sys' ? 'sys s' : 's';
  const name = who === 'u' ? 'Sen' : (who === 'sys' ? 'SARI · sistem' : 'SARI');
  const av = who === 'u' ? `<div class="av u">${icon('user')}</div>` : `<div class="av s"><img src="assets/logo.svg" alt=""></div>`;
  const el = document.createElement('div'); el.className = 'msg ' + kind;
  el.dataset.raw = String(text || '');
  const genMatch = !img && !file && who !== 'u' && /^(Görsel|Ses|Belge) oluşturuluyor…?$/.test(String(text || '').trim());
  const body = renderText(text) + (genMatch ? '<div class="genbar"><i></i></div>' : '') + (img ? `<img class="mimg" src="${img}" alt="görsel">` : '') + fileCard(file);
  const copyBtn = String(text || '').trim() ? `<button class="mcopy" title="Bu mesajı kopyala" onclick="copyText(this.closest('.msg').dataset.raw)">${icon('clip')}</button>` : '';
  el.innerHTML = `${av}<div class="bub"><div class="mh"><b>${name}</b><span class="mh-r">${ts || nowHM()}${copyBtn}</span></div>${body}</div>`;
  const bindMedia = (node, target) => { const mi = node.querySelector('.mimg'); if (mi){ mi.onclick = () => { const o = document.createElement('div'); o.className = 'lightbox'; o.innerHTML = `<img src="${img}">`; o.onclick = () => o.remove(); document.body.appendChild(o); }; mi.onload = () => { target.scrollTop = target.scrollHeight; }; } };
  bindMedia(el, msgsEl);
  const stick = msgsEl.scrollTop + msgsEl.clientHeight >= msgsEl.scrollHeight - 30;
  msgsEl.appendChild(el);
  while (msgsEl.children.length > 300) msgsEl.firstChild.remove();
  if (stick || who === 'u') msgsEl.scrollTop = msgsEl.scrollHeight;
  /* Sade Mod AYNI sohbeti gösterir: tek kaynaktan (bu fonksiyon) iki yere de yazılır. */
  const sm = $('#simpleMsgs');
  if (sm){
    const el2 = el.cloneNode(true); bindMedia(el2, sm);
    const stick2 = sm.scrollTop + sm.clientHeight >= sm.scrollHeight - 30;
    sm.appendChild(el2);
    while (sm.children.length > 300) sm.firstChild.remove();
    if (stick2 || who === 'u') sm.scrollTop = sm.scrollHeight;
  }
}
window.addMsg = addMsg;
function clearChatView(){ if (msgsEl) msgsEl.innerHTML = ''; const sm = $('#simpleMsgs'); if (sm) sm.innerHTML = ''; }
window.clearChatView = clearChatView;
async function clearChat(){
  const r = await api('clear_chat', {});
  if (r && r.ok !== false){ clearChatView(); toast('Sohbet temizlendi.'); }
  else toast((r && r.error) || 'Sohbet temizlenemedi.', true);
}
window.clearChat = clearChat;

/* ── Coklu sohbet gecmisi (Build -63): yeni/degistir/sil/yeniden adlandir ── */
function reloadChatFromArray(arr){
  clearChatView();
  (arr || []).forEach(m => addMsg(m.who, m.text, m.ts, m.img, m.file, m.state, m.pct));
}
async function openChatsModal(){
  const r = await api('sohbet_listele', {});
  if (!r || r.ok === false) return toast((r && r.error) || 'Sohbetler alınamadı.', true);
  const rows = (r.items || []).map(c => `
    <div class="row" data-chat-row="${c.id}" style="display:flex;align-items:center;gap:8px;padding:7px 2px;border-bottom:1px solid rgba(255,255,255,.08)">
      <div style="flex:1;cursor:pointer;min-width:0" data-open="${c.id}">
        <div style="font-weight:${c.active ? '700' : '500'};${c.active ? 'color:var(--gold,#d4af37)' : ''};white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(c.title || ('Sohbet ' + c.id))}${c.active ? ' • şu an açık' : ''}</div>
        <div style="font-size:11px;opacity:.6;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc((c.last_text || '').slice(0,60))}</div>
      </div>
      <button class="tbtn" data-rename="${c.id}" title="Yeniden adlandır"><i data-i="gear"></i></button>
      <button class="tbtn" data-del="${c.id}" title="Sil"><i data-i="close"></i></button>
    </div>`).join('') || '<div class="note">Henüz sohbet yok.</div>';
  await modal({
    title: 'Sohbetler', icon: 'hist',
    html: `<div style="max-height:360px;overflow:auto">${rows}</div>`,
    buttons: [{label:'+ Yeni Sohbet', value:'new'}, {label:'Kapat', value:null}],
    onOpen(root, done){
      fillIcons(root);
      $$('[data-open]', root).forEach(el => el.onclick = async () => {
        const sr = await api('sohbet_sec', {id:+el.dataset.open});
        if (sr && sr.ok !== false){ reloadChatFromArray(sr.chat); done(null); }
        else toast((sr && sr.error) || 'Sohbete geçilemedi.', true);
      });
      $$('[data-rename]', root).forEach(el => el.onclick = async (e) => {
        e.stopPropagation();
        const row = el.closest('[data-chat-row]');
        const cur = $('div', row).textContent.replace(' • şu an açık', '');
        const t = await askText('Sohbeti yeniden adlandır', {label:'Yeni ad', value: cur, ok:'Kaydet'});
        if (t){ await api('sohbet_yeniden_adlandir', {id:+el.dataset.rename, title:t}); done(null); openChatsModal(); }
      });
      $$('[data-del]', root).forEach(el => el.onclick = async (e) => {
        e.stopPropagation();
        if (await confirmBox('Sohbet silinsin mi?', 'Bu sohbetteki tüm mesajlar kalıcı olarak silinir.', 'Sil', true)){
          const dr = await api('sohbet_sil', {id:+el.dataset.del});
          if (dr && dr.ok !== false){ reloadChatFromArray(dr.chat); done(null); }
        }
      });
    }
  }).then(async v => {
    if (v === 'new'){
      const r2 = await api('sohbet_yeni', {});
      if (r2 && r2.ok !== false){ reloadChatFromArray([]); toast('Yeni sohbet açıldı.'); }
      else toast((r2 && r2.error) || 'Yeni sohbet açılamadı.', true);
    }
  });
}
window.openChatsModal = openChatsModal;

/* ── ChatGPT (tarayıcı) — Build 66, Aşama 1 ──
   Eski API/OAuth tabanlı "ana beyin" ChatGPT'den AYRI, yeni bir tarayıcı motoru.
   Mesajlar burada ayrı bir liste olarak GÖSTERİLMEZ: chatgpt_web_send_bg zaten
   write_log üzerinden normal sohbet balonlarına yazıyor (Build -64 düzeltmesi
   sayesinde "Siz (ChatGPT - tarayıcı): ..." ve "SARI (ChatGPT - tarayıcı): ..."
   etiketleri normal balon olarak görünüyor) — bu modal sadece bağlantı durumu,
   "Giriş Yap" düğmesi ve bir gönderme kutusu sunar. */
async function openChatGptWebModal(){
  const r = await api('chatgpt_web_status', {});
  const open = !!(r && r.open);
  const mode = (r && r.mode) || 'izole';
  const statusHtml = r && r.ok !== false
    ? `<div class="note" style="margin-bottom:10px">Tarayıcı durumu: <b style="color:${open ? '#46c878' : '#ff9a4d'}">${open ? 'açık' : 'kapalı'}</b>${r.error ? `<br><span style="color:#ff6b6b">Hata: ${esc(r.error)}</span>` : ''}</div>`
    : `<div class="note" style="margin-bottom:10px;color:#ff6b6b">Durum alınamadı: ${esc((r && r.error) || '')}</div>`;
  await modal({
    title: 'ChatGPT (tarayıcı)', icon: 'chat',
    html: `
      ${statusHtml}
      <div class="note" style="margin-bottom:6px">Bağlantı yöntemi:</div>
      <select class="inp" id="cgwMode" style="margin-bottom:6px">
        <option value="izole" ${mode === 'izole' ? 'selected' : ''}>İzole profil (varsayılan) — ayrı, SARI'ye özel tarayıcı</option>
        <option value="kendi_chrome" ${mode === 'kendi_chrome' ? 'selected' : ''}>Kendi Chrome'um — günlük tarayıcımı kullan</option>
        <option value="masaustu" ${mode === 'masaustu' ? 'selected' : ''}>ChatGPT masaüstü uygulaması — tarayıcı kullanmaz</option>
      </select>
      <div class="note" style="margin-bottom:10px;font-size:11px;opacity:.8">İzole profilde ya da "Kendi Chrome'um"da Google/OpenAI'ın "robot" doğrulaması takılabiliyorsa, "ChatGPT masaüstü uygulaması" modu bunu baştan önler: SARI hiç tarayıcı otomasyonu kullanmaz, bilgisayarınızda kurulu ChatGPT uygulamasını açıp kendi klavye/farenizle kullandığınız gibi kullanır (uygulamanın kurulu ve giriş yapılmış olması gerekir; cevabı okuma, uygulamanın erişilebilirlik desteğine bağlıdır, garanti edilemez).</div>
      <div style="display:flex;gap:8px;margin-bottom:12px">
        <button class="btn" id="cgwConnect" style="flex:1">Giriş Yap / Yeniden Bağlan</button>
        <button class="btn" id="cgwClose">Kapat</button>
      </div>
      <div class="note" style="margin-bottom:6px">Mesaj gönder (cevap, gönderilince normal sohbette görünecek):</div>
      <div style="display:flex;gap:8px">
        <input class="inp" id="cgwMsg" type="text" placeholder="ChatGPT'ye mesaj yaz..." spellcheck="false" style="flex:1">
        <button class="btn gold" id="cgwSend">Gönder</button>
      </div>`,
    buttons: [{label:'Tamam', value:null}],
    onOpen(root, done){
      fillIcons(root);
      $('#cgwMode', root).onchange = async (e) => {
        const v = e.target.value;
        if (v === 'kendi_chrome' && !(await confirmBox('Kendi Chrome\'unuzu kullan', 'Bağlanırken açık olan TÜM Chrome pencereleriniz kapatılıp yeniden açılacak (onay o anda ayrıca sorulacak); SARI bağlıyken o pencereyi teknik olarak kontrol edebilir. Devam edilsin mi?', 'Evet, devam et'))){
          e.target.value = mode; return;
        }
        const mr = await api('chatgpt_web_set_mode', {mode: v});
        toast((mr && mr.message) || (mr && mr.error) || 'Ayarlandı.', !(mr && mr.ok !== false));
      };
      $('#cgwConnect', root).onclick = async () => {
        const cr = await api('chatgpt_web_connect_bg', {});
        toast((cr && cr.message) || (cr && cr.error) || 'İstek gönderildi.', !(cr && cr.ok !== false));
      };
      $('#cgwClose', root).onclick = async () => {
        const cr = await api('chatgpt_web_close', {});
        toast((cr && cr.message) || (cr && cr.error) || 'Kapatıldı.', !(cr && cr.ok !== false));
        done(null); openChatGptWebModal();
      };
      const send = async () => {
        const i = $('#cgwMsg', root); const v = i.value.trim(); if (!v) return;
        i.value = '';
        const sr = await api('chatgpt_web_send_bg', {text: v});
        if (sr && sr.ok === false) toast(sr.error || 'Gönderilemedi.', true);
        else { toast(sr.message || 'Gönderildi.'); done(null); }
      };
      $('#cgwSend', root).onclick = send;
      $('#cgwMsg', root).addEventListener('keydown', e => { if (e.key === 'Enter'){ e.preventDefault(); send(); } });
    }
  });
}
window.openChatGptWebModal = openChatGptWebModal;

async function sendText(text){
  text = (text || '').trim(); if (!text) return;
  if (S.webMode && !/^(internette|google|web)/i.test(text)) text = 'İnternette ara ve özetle: ' + text;
  const r = await api('text', {text});
  if (r && r.ok === false) addMsg('err', r.error || 'Komut gönderilemedi.');
}
$('#btnSend').onclick = () => { const i = $('#msgIn'); const v = i.value; i.value = ''; sendText(v); };
$('#msgIn').addEventListener('keydown', e => { if (e.key === 'Enter'){ e.preventDefault(); $('#btnSend').click(); } });
$('#btnAttach').onclick = () => $('#fileIn').click();
async function sendImage(f){
  if (f.size > 12 * 1024 * 1024) return toast('Görsel 12 MB’dan büyük.', true);
  const data = await new Promise(ok => { const r = new FileReader(); r.onload = () => ok(r.result); r.readAsDataURL(f); });
  const x = await api('attach_image', {data});
  if (!x.ok) return toast(x.error || 'Görsel eklenemedi.', true);
  sendText(`Bu görseldeki tasarımın AYNISINI yap. Görsel dosyası: ${x.path}`);
}
$('#fileIn').onchange = async e => {
  const f = e.target.files[0]; e.target.value = ''; if (!f) return;
  if (/^image\//.test(f.type)) return sendImage(f);
  if (f.size > 200 * 1024) return toast('Dosya 200 KB’dan büyük; daha küçük bir metin dosyası seç.', true);
  const txt = await f.text();
  const x = await api('attach_doc', {name: f.name, text: txt});
  if (!x.ok) return toast(x.error || 'Dosya eklenemedi.', true);
  sendText(`Şu dosyayı incele (${f.name}):\n\n${txt}`);
};
$('#msgIn').addEventListener('paste', e => { const it = [...(e.clipboardData && e.clipboardData.items || [])].find(i => i.type.startsWith('image/')); if (it){ e.preventDefault(); sendImage(it.getAsFile()); } });
$('#btnShot').onclick = () => sendText('Ekranda ne var? Ekranı analiz et.');
$('#btnWeb').onclick = () => { S.webMode = !S.webMode; $('#btnWeb').classList.toggle('on', S.webMode); toast(S.webMode ? 'İnternet araması açık: yazdıkların web’de aranır.' : 'İnternet araması kapalı.'); };

/* sekmeler */
$$('.tab').forEach(b => b.onclick = () => {
  $$('.tab').forEach(x => x.classList.toggle('on', x === b));
  const t = b.dataset.tab; $('#tabChat').classList.toggle('on', t === 'chat'); $('#tabHist').classList.toggle('on', t === 'hist'); $('#tabTasks').classList.toggle('on', t === 'tasks');
  if (t === 'hist') loadHistory(); if (t === 'tasks'){ loadTasks(); loadWindowsPanel(); loadFollowPanel(); }
});
const btnWinRefresh = $('#btnWinRefresh'); if (btnWinRefresh) btnWinRefresh.onclick = loadWindowsPanel;
setInterval(() => { if ($('#tabTasks') && $('#tabTasks').classList.contains('on')){ loadTasks(); loadFollowPanel(); } }, 4000);
const STT = {done:'TAMAM', failed:'BAŞARISIZ', error:'HATA', running:'ÇALIŞIYOR', stopped:'DURDURULDU', max_steps:'ADIM SINIRI', interrupted:'YARIM KALDI'};
async function loadHistory(){
  const r = await api('history', {limit:40}); const el = $('#histList');
  const rows = (r && r.items) || [];
  el.innerHTML = rows.length ? rows.map(x => `<div class="hrow"><span class="st ${esc(x.status)}">${STT[x.status] || esc(x.status)}</span><div><div>${esc(x.goal)}</div><small>${esc(x.when)} · ${x.steps || 0} adım</small>${x.summary ? `<small>${esc(String(x.summary).slice(0, 160))}</small>` : ''}</div></div>`).join('') : '<div class="empty">Henüz bilgisayar görevi yok.<br>“Not Defteri’ni aç ve yaz” gibi bir komut ver.</div>';
}
const BGST = {calisiyor:'running', tamam:'done', hata:'failed'};
const BGLB = {calisiyor:'ÇALIŞIYOR', tamam:'TAMAM', hata:'HATA'};
async function loadTasks(){
  const r = await api('tasks', {}); const el = $('#taskList'); const rows = (r && r.items) || [];
  const bg = (r && r.background) || [];
  const up = r && r.update;
  const upHtml = (up && (up.busy || up.newer_available)) ? `<div class="hrow"><span class="st ${up.busy ? 'running' : ''}">${up.busy ? 'GÜNCELLENİYOR' : 'GÜNCELLEME VAR'}</span><div>${up.busy ? 'SARI güncelleniyor…' : ('Yeni sürüm: ' + esc(up.latest_build))}</div></div>` : '';
  const cur = r && r.current ? `<div class="hrow"><span class="st running">ÇALIŞIYOR</span><div>${esc(r.current)}</div></div>` : '';
  const bgHtml = bg.length ? `<div class="empty" style="text-align:left;padding:4px 0 2px">Arka plan süreçleri:</div>` +
    bg.map(x => `<div class="hrow"><span class="st ${BGST[x.status] || ''}">${BGLB[x.status] || esc(x.status)}</span><div>pid ${x.pid}<small>${esc(x.command)}</small></div></div>`).join('') : '';
  el.innerHTML = upHtml + bgHtml + cur + (rows.length ? rows.map(x => `<div class="hrow"><span class="st ${x.ok ? 'done' : 'failed'}">${x.ok ? 'TAMAM' : 'ENGEL'}</span><div>${esc(x.tool)}<small>${esc(x.when)} · ${esc(String(x.result).slice(0, 110))}</small></div></div>`).join('') : (cur || bgHtml || upHtml ? '' : '<div class="empty">Çalışan görev yok.<br>Son işlemler burada görünür.</div>'));
}
async function loadWindowsPanel(){
  const el = $('#winList'); if (!el) return;
  const r = await api('windows_list', {});
  if (!r || r.ok === false){ el.innerHTML = `<div class="empty">${esc((r && r.error) || 'Pencereler listelenemedi.')}</div>`; return; }
  const rows = r.items || [];
  el.innerHTML = rows.length ? rows.map(w => `<div class="hrow"><span class="st ${w.minimized ? '' : 'running'}">${w.minimized ? 'SİMGE' : 'AÇIK'}</span><div>${esc(w.title)}<small>${esc(w.process)}</small></div></div>`).join('') : '<div class="empty">Açık pencere bulunamadı.</div>';
}
window.loadWindowsPanel = loadWindowsPanel;
const FST = {CALISIYOR:'running', YANIT_BEKLIYOR:'running', ISLEM_DEVAM_EDIYOR:'running', TAMAMLANDI:'done', HATA_OLUSTU:'failed', TAKILDI:'failed', KONTROL_EDILEMIYOR:''};
async function loadFollowPanel(){
  const el = $('#followList'); if (!el) return;
  const r = await api('follow_list', {});
  const rows = (r && r.items) || [];
  el.innerHTML = rows.length ? rows.map(f => `<div class="hrow"><span class="st ${FST[f.status] || ''}">${esc(f.status)}</span><div>${esc(f.task_name || f.hint)}<small>${esc(f.last_line || 'henüz içerik okunmadı')}</small></div></div>`).join('') : '<div class="empty">Takip edilen uygulama yok.</div>';
}
window.loadFollowPanel = loadFollowPanel;

/* ── Durum / pill / ayarlar ── */
const STATE_TXT = {LISTENING:'Dinliyorum...', SPEAKING:'Konuşuyorum...', THINKING:'Düşünüyorum...', PAUSED:'Duraklatıldı', ERROR:'Bir hata oluştu', MUTED:'Mikrofon kapalı', CONNECTING:'Bağlanıyor...'};
function paintState(){
  let st = S.state; if (S.paused) st = 'PAUSED'; else if (S.muted && st === 'LISTENING') st = 'MUTED';
  $('#stateTxt').textContent = STATE_TXT[st] || st;
  $('#btnMic').classList.toggle('off', S.muted); $('#btnMic2').classList.toggle('off', S.muted);
  $('#spVoiceV').textContent = S.muted ? 'KAPALI' : 'AÇIK'; $('#spVoiceV').className = S.muted ? 'off' : '';
  const run = S.taskRunning;
  $('#spAutoV').textContent = run ? 'ÇALIŞIYOR' : 'HAZIR'; $('#spAutoV').className = run ? 'warn' : '';
  const sd = $('#sysDot'), stx = $('#sysTxt');
  if (st === 'ERROR'){ sd.className = 'dot r'; stx.textContent = 'Hata'; }
  else if (run){ sd.className = 'dot y'; stx.textContent = 'Görev çalışıyor'; }
  else if (S.paused){ sd.className = 'dot y'; stx.textContent = 'Duraklatıldı'; }
  else if (S.apiOk === false){ sd.className = 'dot y'; stx.textContent = 'Bağlantı bekleniyor'; }
  else { sd.className = 'dot'; stx.textContent = 'Sistem Hazır'; }
  const a = $('#spApiV');
  if (S.apiOk === true){ a.textContent = 'BAĞLI'; a.className = ''; } else if (S.apiOk === false){ a.textContent = 'BAĞLANIYOR'; a.className = 'warn'; } else { a.textContent = 'BEKLENİYOR'; a.className = 'warn'; }
  const st2 = S.settings || {};
  const fc = $('#spFullV'); fc.textContent = st2.full_control ? 'AKTİF' : 'KAPALI'; fc.className = st2.full_control ? '' : 'off';
  $('#btnKbd').classList.toggle('off', st2.keyboard === false); $('#btnMouse').classList.toggle('off', st2.mouse === false);
  $('#onlineTxt').textContent = S.online ? 'Çevrimiçi' : 'Çevrimdışı';
  const od = $('#onlinePill .dot'); od.className = 'dot' + (S.online ? '' : ' r');
  const ssTxt = $('#simpleStatusTxt'); if (ssTxt) ssTxt.textContent = stx.textContent;
  const sDot = $('#simpleDot'); if (sDot) sDot.className = sd.className;
  const sState = $('#simpleState'); if (sState) sState.textContent = STATE_TXT[st] || st;
  const sMic = $('#simpleMic'); if (sMic) sMic.classList.toggle('off', S.muted);
  document.body.classList.toggle('simple-muted', S.muted);
  document.dispatchEvent(new Event('sari-settings'));
}
$('#spFull').onclick = async () => { const on = !(S.settings.full_control); const r = await api('setting', {key:'full_control', value:on}); applySettings(r.settings); toast(on ? 'Tam Kontrol AÇIK — güvenlik, şifre/ödeme, silme ve kapatma yine sorulur.' : 'Tam Kontrol KAPALI — onay gerektiren her işlem sorulacak.'); };
async function toggleMic(){ const r = await api('setting', {key:'voice_mode', value:S.muted}); applySettings(r.settings); if (r && r.muted !== undefined){ S.muted = r.muted; paintState(); } }
$('#spVoice').onclick = toggleMic; $('#btnMic').onclick = toggleMic; $('#btnMic2').onclick = toggleMic;
$('#btnKbd').onclick = async () => { const r = await api('setting', {key:'keyboard', value:S.settings.keyboard === false}); applySettings(r.settings); toast(S.settings.keyboard === false ? 'Klavye kontrolü KAPALI: SARI tuş basamaz/yazamaz.' : 'Klavye kontrolü AÇIK.'); };
$('#btnMouse').onclick = async () => { const r = await api('setting', {key:'mouse', value:S.settings.mouse === false}); applySettings(r.settings); toast(S.settings.mouse === false ? 'Fare kontrolü KAPALI: SARI tıklayamaz/sürükleyemez.' : 'Fare kontrolü AÇIK.'); };
$('#spAuto').onclick = () => setView(S.taskRunning ? 'control' : 'auto');
$('#spApi').onclick = () => setView('settings');
const ACCENTS = {altin:['#ffc21a','#ffd84d','#ff9f0a','#a9780f'], sari:['#ffc21a','#ffd84d','#ff9f0a','#a9780f'], mavi:['#3aa0ff','#6cc0ff','#1f7ae0','#16508f'], yesil:['#37e06a','#7dff9f','#1fb04a','#176f33'], kirmizi:['#ff4d4d','#ff7a7a','#d63030','#8f1f1f'], mor:['#a66bff','#c49bff','#7b3fe0','#4f2a91'], turuncu:['#ff8a1f','#ffae5c','#e06a00','#8f4400'], pembe:['#ff5fa8','#ff8fc2','#e03587','#8f2255'], turkuaz:['#1fd1c4','#6ff0e6','#10a89d','#0b6b64'], beyaz:['#e8e8e8','#ffffff','#bdbdbd','#7a7a7a']};
const THEMES = {
  altin:   {n:'Altın (varsayılan)', acc:null, bg:['#13100a','#0a0908','#050505'], vp:'#070605', cls:''},
  safir:   {n:'Safir mavisi',  acc:'mavi',    bg:['#0b1422','#080c14','#04060a'], vp:'#05080d', cls:''},
  zumrut:  {n:'Zümrüt yeşili', acc:'yesil',   bg:['#0a1810','#08100b','#040805'], vp:'#050906', cls:''},
  yakut:   {n:'Yakut kırmızısı', acc:'kirmizi', bg:['#1a0a0a','#100808','#080404'], vp:'#080505', cls:''},
  ametist: {n:'Ametist moru',  acc:'mor',     bg:['#150d22','#0d0914','#06040a'], vp:'#07050b', cls:''},
  gunes:   {n:'Gün batımı',    acc:'turuncu', bg:['#1c0f06','#120a05','#080503'], vp:'#090503', cls:''},
  okyanus: {n:'Okyanus',       acc:'turkuaz', bg:['#071a1c','#05100f','#030808'], vp:'#040909', cls:''},
  neon:    {n:'Neon',          acc:['#00f0ff','#7dfaff','#00b8d4','#007a8a'], bg:['#06122a','#050a1a','#02040c'], vp:'#03060e', cls:'t-neon'},
  cam:     {n:'Cam (buzlu)',   acc:['#8ec5ff','#c4e0ff','#5fa6f0','#3a6ea8'], bg:['#1b2a4a','#121a30','#0a0e1c'], vp:'#080b16', cls:'t-glass'},
  minimal: {n:'Minimal (sade)', acc:['#e8e8e8','#ffffff','#bdbdbd','#7a7a7a'], bg:['#161616','#0e0e0e','#080808'], vp:'#090909', cls:'t-flat', gray:true},
};
window.THEMES = THEMES;
function _hue(hex){
  const h = hex.slice(1), r = parseInt(h.substr(0,2),16)/255, g = parseInt(h.substr(2,2),16)/255, b = parseInt(h.substr(4,2),16)/255;
  const mx = Math.max(r,g,b), mn = Math.min(r,g,b), d = mx - mn; if (!d) return 43;
  let x = mx === r ? ((g-b)/d) % 6 : mx === g ? (b-r)/d + 2 : (r-g)/d + 4; x *= 60; return x < 0 ? x + 360 : x;
}
function applyLook(theme, accent){
  const th = THEMES[theme] || THEMES.altin, de = document.documentElement, r = de.style, bd = document.body;
  let c = th.acc ? (Array.isArray(th.acc) ? th.acc : ACCENTS[th.acc]) : null;
  if (accent){ const x = ACCENTS[accent] || (/^#[0-9a-f]{6}$/i.test(accent) ? [accent,accent,accent,accent] : null); if (x) c = x; }
  r.setProperty('--s2', th.bg[0]); r.setProperty('--s3', th.bg[1]); r.setProperty('--s4', th.bg[2]);
  bd.style.background = th.vp; const vp = document.getElementById('viewport'); if (vp) vp.style.background = th.vp;
  bd.classList.remove('t-neon','t-glass','t-flat','hued','gray'); if (th.cls) bd.classList.add(th.cls);
  if (!c){ ['--gold','--gold2','--gold3','--goldd','--line','--line2','--rgb','--hue'].forEach(k => r.removeProperty(k)); r.removeProperty('--s1'); return; }
  const h = c[0].slice(1), rgb = [0,2,4].map(i => parseInt(h.substr(i,2),16)).join(',');
  r.setProperty('--gold', c[0]); r.setProperty('--gold2', c[1]); r.setProperty('--gold3', c[2]); r.setProperty('--goldd', c[3]);
  r.setProperty('--rgb', rgb); r.setProperty('--line', 'rgba(' + rgb + ',.55)'); r.setProperty('--line2', 'rgba(' + rgb + ',.28)');
  r.setProperty('--s1', 'rgba(' + rgb + ',.17)');
  const sat = Math.max(...[0,2,4].map(i => parseInt(h.substr(i,2),16))) - Math.min(...[0,2,4].map(i => parseInt(h.substr(i,2),16)));
  if (sat < 40) bd.classList.add('gray'); else { r.setProperty('--hue', Math.round(_hue(c[0]) - 43) + 'deg'); bd.classList.add('hued'); }
}
function applyAccent(a){ applyLook((S.settings && S.settings.theme) || '', a); }
const HIDEABLE = {
  sistem:['Sistem durumu kartı','#sysbox'], saat:['Saat ve tarih','#clockbox .cdate,#clockbox .ctime'], hava:['Hava durumu','#clockbox .cdiv,#clockbox .cw'],
  avatar:['Merkez avatar ve halkalar','#waveCv,#ringCv,#robot'], baslik:['SARI yazısı ve alt başlık','#wordmark,#center .subtitle,#center .designer'],
  mikrofon:['Mikrofon çubuğu','#btnKbd,#micL,#btnMic,#micR,#btnMouse,#stateTxt'], hizli:['Hızlı eylem kartları','#cards'], sohbet:['Sohbet paneli','#chat'],
  yan:['Sol menü','#sidebar'], profil:['Profil kartı','#sidebar .profile'], sekmeler:['Üst sekmeler','#topnav'], marka:['Sol üst logo','#topbar .brand'],
  cevrimici:['Çevrimiçi göstergesi','#onlinePill'], durum:['Alt durum çubuğu','#statusbar'], fps:['FPS ve ping','#statusbar .fps']
};
window.HIDEABLE = HIDEABLE;
function applyHidden(list){
  let st = document.getElementById('hideCss'); if (!st){ st = document.createElement('style'); st.id = 'hideCss'; document.head.appendChild(st); }
  st.textContent = (list || []).filter(k => HIDEABLE[k]).map(k => HIDEABLE[k][1].split(',').map(x => 'body ' + x.trim()).join(',') + '{display:none!important}').join('\n');
}
function applyPerf(on){ document.body.classList.toggle('perf', !!on); S.perf = !!on; if (on){ S.lite = true; document.body.classList.add('lite'); } }
function applySettings(s){
  if (s){
    S.settings = s; applyPerf(s.perf_mode); if (s.muted !== undefined) S.muted = !!s.muted; applyLook(s.theme || '', s.accent || ''); applyHidden(s.hidden_ui);
    document.body.classList.toggle('simple-mode', !!s.ui_simple_mode);
    const prov = s.ai_provider_mode || 'otomatik';
    $$('#simpleProv .spv').forEach(b => b.classList.toggle('on', b.dataset.prov === prov));
  }
  paintState();
}
window.applySettings = applySettings;

/* ── Sade Mod ── */
$('#btnSimple').onclick = async () => { const r = await api('setting', {key:'ui_simple_mode', value:true}); applySettings(r.settings); };
$('#simpleReturn').onclick = async () => { const r = await api('setting', {key:'ui_simple_mode', value:false}); applySettings(r.settings); };
$$('#simpleProv .spv').forEach(b => b.onclick = async () => { const r = await api('setting', {key:'ai_provider_mode', value:b.dataset.prov}); applySettings(r.settings); toast('Yapay zekâ sağlayıcısı: ' + b.querySelector('span').textContent); });
$('#simpleMin').onclick = () => api('win', {action:'min'});
$('#simpleMax').onclick = () => api('win', {action:'max'});
$('#simpleClose').onclick = async () => { if (!await window.confirmBox('SARI kapatılsın mı?', 'Program tamamen kapanacak; tekrar başlatmak için kısayoldan açman gerekir.')) return; toast('SARI kapatılıyor…', false); await api('win', {action:'close'}); };
$('#simpleGear').onclick = async () => { const r = await api('setting', {key:'ui_simple_mode', value:false}); applySettings(r.settings); setView('settings'); };
$('#simpleFull').onclick = () => api('win', {action:'max'});
$('#simpleClearChat').onclick = clearChat;
const btnClearChat = $('#btnClearChat'); if (btnClearChat) btnClearChat.onclick = clearChat;
const btnChats = $('#btnChats'); if (btnChats) btnChats.onclick = openChatsModal;
const btnChatGptWeb = $('#btnChatGptWeb'); if (btnChatGptWeb) btnChatGptWeb.onclick = openChatGptWebModal;
$('#simpleMic').onclick = toggleMic;
$('#simpleKbd').onclick = () => $('#btnKbd').click();
$('#simpleImg').onclick = () => $('#fileIn').click();
$('#simpleSend').onclick = () => { const i = $('#simpleIn'); const v = i.value; i.value = ''; sendText(v); };
$('#simpleIn').addEventListener('keydown', e => { if (e.key === 'Enter'){ e.preventDefault(); $('#simpleSend').click(); } });

/* ── Gezinme ── */
function setView(v){
  S.view = v; document.body.dataset.view = v;
  $$('.tn').forEach(b => b.classList.toggle('on', b.dataset.nav === v || (v === 'home' && b.dataset.nav === 'home')));
  const side = {home:'home', chat:'chat', voice:'voice', monitor:'monitor', procs:'procs', auto:'auto', files:'files', net:'net', security:'security', plugins:'plugins', about:'about'};
  $$('#sidemenu li').forEach(li => li.classList.toggle('on', li.dataset.nav === v || (li.dataset.nav === 'home' && ['home','control','apps','settings'].includes(v) && false)));
  if (v === 'control' || v === 'apps' || v === 'settings'){ /* üst menü sayfaları: yan menüde işaret yok */ }
  if (['home'].includes(v)) $$('#sidemenu li').forEach(li => li.classList.toggle('on', li.dataset.nav === 'home'));
  if (window.Pages) Pages.show(v);
  if (v === 'chat') setTimeout(() => { msgsEl.scrollTop = msgsEl.scrollHeight; }, 20);
}
window.setView = setView;
$$('[data-nav]').forEach(el => el.addEventListener('click', () => setView(el.dataset.nav)));

/* ── Kapat ── */
const exitBtn = document.getElementById('btnExit');
if (exitBtn) exitBtn.onclick = async () => {
  if (!await window.confirmBox('SARI kapatılsın mı?', 'Program tamamen kapanacak; tekrar başlatmak için kısayoldan açman gerekir.')) return;
  toast('SARI kapatılıyor…', false);
  await api('win', {action: 'close'});
};

/* ── Acilis animasyonu (karsilama SARI'nin sesinden, baglanti kurulunca gelir) ── */
(function splash(){
  const el = document.getElementById('splash'); if (!el) return;
  setTimeout(() => { el.classList.add('hide'); setTimeout(() => el.remove(), 650); }, 1400);
})();

/* ── Pencere denetimi ── */

/* ── Hızlı kartlar ── */
const QUICK = {
  async open(){
    const apps = ((await api('apps', {})).items || []).slice(0, 8);
    const extra = apps.length ? `<div class="note" style="margin-top:10px">Sık kullandıkların:</div><div class="lst">${apps.map(a => `<button data-app="${esc(a.name)}">${esc(a.name)} <span style="color:var(--dim);font-size:11px">· ${a.opens} kez</span></button>`).join('')}</div>` : '';
    const name = await askText('Program Aç', {icon:'win', label:'Açılacak programın adı (Chrome, Not Defteri, Spotify, Visual Studio...)', placeholder:'Örn: Chrome', extra, ok:'Aç',
      });
    if (!name) return; doOpen(name);
  },
  async game(){
    const apps = ((await api('apps', {})).items || []).slice(0, 6);
    const extra = `<div class="lst"><button data-app="Steam">Steam</button><button data-app="Epic Games Launcher">Epic Games Launcher</button>${apps.map(a => `<button data-app="${esc(a.name)}">${esc(a.name)}</button>`).join('')}</div>`;
    const name = await askText('Oyun Başlat', {icon:'game', label:'Oyunun adı. SARI Başlat menüsünde/Steam/Epic’te arayıp açar.', placeholder:'Örn: Counter-Strike 2', extra, ok:'Başlat'});
    if (!name) return; sendText(`Şu oyunu başlat: ${name}. Önce Başlat menüsünde, sonra Steam/Epic’te ara ve aç.`);
  },
  async find(){
    const q = await askText('Dosya Bul', {icon:'search', label:'Dosya adı (parça yeterli). Masaüstü, Belgeler, İndirilenler, Resimler ve Videolar taranır.', placeholder:'Örn: fatura', ok:'Ara'});
    if (!q) return; const r = await api('find', {query:q});
    if (!r.ok) return toast(r.error || 'Arama başarısız', true);
    const items = r.items || [];
    const html = items.length ? `<div class="note">${items.length} sonuç${r.truncated ? ' (ilk ' + items.length + ')' : ''}:</div><div class="lst">${items.map((f, i) => `<button data-p="${i}">${esc(f.name)}<br><span style="color:var(--dim);font-size:10.5px">${esc(f.dir)} · ${esc(f.size)}</span></button>`).join('')}</div>` : '<div class="note">Eşleşen dosya bulunamadı.</div>';
    modal({title:`“${q}” sonuçları`, icon:'search', html, buttons:[{label:'Kapat', value:true, primary:true}], onOpen:(root) => { $$('[data-p]', root).forEach(b => b.onclick = async () => { await api('files_open', {path:items[+b.dataset.p].path, reveal:true}); toast('Klasörde gösteriliyor.'); }); }});
  },
  async rec(){
    const r = await api('record', {});
    toast(r.message || 'Kısayol gönderildi.', !r.ok);
  },
  async auto(){
    const r = await api('scenarios', {action:'list'}); const items = r.items || [];
    if (!items.length){ if (await confirmBox('Otomasyon Senaryoları', 'Kayıtlı senaryo yok. Senaryo eklemek için Otomasyon sayfasına gidilsin mi?', 'Git')) setView('auto'); return; }
    const html = `<div class="note">Çalıştırmak istediğin senaryoyu seç:</div><div class="lst">${items.map(s => `<button data-s="${s.id}"><b>${esc(s.name)}</b><br><span style="color:var(--dim);font-size:11px">${esc(String(s.goal).slice(0, 110))}</span></button>`).join('')}</div>`;
    modal({title:'Otomasyon Çalıştır', icon:'robot', html, buttons:[{label:'Kapat', value:true}], onOpen:(root, done) => { $$('[data-s]', root).forEach(b => b.onclick = async () => { done(true); const rr = await api('scenarios', {action:'run', id:+b.dataset.s}); toast(rr.message || rr.error, !rr.ok); }); }});
  },
  async cmd(){ runCommandDialog(); },
};
async function doOpen(name){ const r = await api('open_app', {name}); addMsg('sys', r.message || r.error || ''); toast(r.message || r.error, !r.ok); }
async function runCommandDialog(){
  const cmd = await askText('Komut Çalıştır', {icon:'term', label:'PowerShell komutu. Tehlikeli komutlar engellenir; silme/kurma gibi işlemler onay ister. Çıktı burada gösterilir.', placeholder:'Örn: Get-Process | Select -First 5', multiline:true, ok:'Çalıştır'});
  if (!cmd) return;
  let r = await api('cmd', {command:cmd});
  if (r.needs_confirm){
    if (!await confirmBox('Onay gerekiyor', `${cmd}\n\nRisk: ${r.reason}`, 'Çalıştır', true)) return toast('İptal edildi.');
    r = await api('cmd', {command:cmd, confirmed:true});
  }
  modal({title:r.ok ? 'Komut çıktısı' : 'Komut çalışmadı', icon:'term', html:`<div class="note" style="margin-bottom:6px">${esc(cmd)}</div><pre>${esc(r.output || r.error || '(çıktı yok)')}</pre><div class="note" style="margin-top:6px">Çıkış kodu: ${r.code === undefined ? '—' : r.code}</div>`, buttons:[{label:'Kapat', value:true, primary:true}]});
}
$$('.qc').forEach(b => b.onclick = () => QUICK[b.dataset.q] && QUICK[b.dataset.q]());
document.addEventListener('click', e => { const b = e.target.closest('#modalRoot .lst button[data-app]'); if (b){ if (modalOpen) modalOpen(null); doOpen(b.dataset.app); } });
window.doOpen = doOpen; window.runCommandDialog = runCommandDialog;

/* ── Sistem durumu, saat, hava ── */
const bar = (id, v) => { const el = $(id); if (el) el.style.width = Math.max(0, Math.min(100, v || 0)) + '%'; };
const kbs = v => v >= 1024 ? (v / 1024).toFixed(1) + ' MB/s' : v.toFixed(1) + ' KB/s';
const HIST = {cpu:[], ram:[], disk:[], gpu:[], dn:[], up:[]};
function onStats(s){
  S.stats = s; if (s.ping !== undefined) S.ping = s.ping;
  $('#vCpu').textContent = Math.round(s.cpu) + '%'; bar('#bCpu', s.cpu);
  $('#vRam').textContent = Math.round(s.ram) + '%'; bar('#bRam', s.ram);
  $('#vDisk').textContent = Math.round(s.disk) + '%'; bar('#bDisk', s.disk);
  if (s.gpu === null || s.gpu === undefined){ $('#vGpu').textContent = '—'; bar('#bGpu', 0); } else { $('#vGpu').textContent = Math.round(s.gpu) + '%'; bar('#bGpu', s.gpu); }
  $('#vDn').textContent = kbs(s.net_dn || 0); $('#vUp').textContent = kbs(s.net_up || 0);
  $('#vPing').textContent = s.ping == null ? '—' : s.ping + ' ms'; if (s.hz) S.hz = s.hz; if (s.hz_max) S.hzMax = s.hz_max; offerRefresh();
  S.online = s.online !== false; paintState();
  for (const k of ['cpu','ram','disk','gpu']){ HIST[k].push(s[k] == null ? 0 : s[k]); if (HIST[k].length > 90) HIST[k].shift(); }
  HIST.dn.push(s.net_dn || 0); HIST.up.push(s.net_up || 0); if (HIST.dn.length > 90){ HIST.dn.shift(); HIST.up.shift(); }
  document.dispatchEvent(new CustomEvent('sari-stats', {detail:s}));
}
window.HIST = HIST;
const DAYS = ['Pazar','Pazartesi','Salı','Çarşamba','Perşembe','Cuma','Cumartesi'];
const MONTHS = ['Ocak','Şubat','Mart','Nisan','Mayıs','Haziran','Temmuz','Ağustos','Eylül','Ekim','Kasım','Aralık'];
function tickClock(){
  const d = new Date(), p = n => String(n).padStart(2, '0');
  $('#vTime').innerHTML = `${p(d.getHours())}:${p(d.getMinutes())}<em>:${p(d.getSeconds())}</em>`;
  $('#vDate').textContent = `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()} - ${DAYS[d.getDay()]}`;
}
setInterval(tickClock, 1000); tickClock();
function onWeather(w){
  if (!w) return; { const pr = String(w.city || '—').split(',').map(s => s.trim()).filter(Boolean); $('#wCity').innerHTML = pr.length > 1 ? '<span>' + esc(pr[0]) + '</span><span class="cwil">' + esc(pr.slice(1).join(', ')) + '</span>' : esc(pr[0] || '—'); } $('#wDesc').textContent = w.desc || '—';
  $('#wTemp').textContent = (w.temp == null ? '—' : Math.round(w.temp) + '°C');
  { const dd = (w.desc || '').toLowerCase(), hr = new Date().getHours(), night = hr >= 20 || hr < 6;
    const k = /fırtına|gök gürültü/.test(dd) ? 'storm' : /kar/.test(dd) ? 'snow' : /yağmur|sağanak|çise|yağış/.test(dd) ? 'rain' : /sis|pus/.test(dd) ? 'fog' : /bulut|kapalı/.test(dd) ? 'cloud' : (night ? 'night' : 'sun');
    const cb = $('#clockbox'); if (cb){ cb.className = cb.className.replace(/\bwx-\w+/g, '').trim() + ' wx-' + k; }
    const ch = $('#wChips'); if (ch){ const c = (k, v) => v ? '<span><small>' + k + '</small><b>' + esc(v) + '</b></span>' : ''; ch.innerHTML = c('HİS', w.feels != null ? Math.round(w.feels) + '°' : '') + c('NEM', w.hum ? '%' + w.hum : '') + c('RÜZ', w.wind ? w.wind + ' km/s' : ''); }
    const ex = $('#wExtra'); if (ex) ex.textContent = ''; }
  fitText($('#wDesc'), 9, 7);
  const d = (w.desc || '').toLowerCase(); const ic = /yağmur|sağanak|çise/.test(d) ? 'rain' : /güneş|açık/.test(d) ? 'sun' : 'cloud';
  $('#wIcon').innerHTML = icon(ic); $('#wIcon').dataset.done = '1';
}

/* ── Canlı akış (SSE) ── */
let es = null, lastEvt = Date.now();
function handle(t, d){
  lastEvt = Date.now();
  if (t === 'hello'){
    S.settings = d.settings || {}; applyPerf(S.settings.perf_mode); applyLook(S.settings.theme || '', S.settings.accent || ''); applyHidden(S.settings.hidden_ui); S.muted = !!d.muted; S.paused = !!d.paused; S.state = d.state || 'LISTENING'; S.apiOk = d.api_ok; S.taskRunning = !!d.task_running;
    clearChatView(); (d.chat || []).forEach(m => addMsg(m.who, m.text, m.ts, m.img, m.file, m.state, m.pct)); onWeather(d.weather); if (d.stats) onStats(d.stats);
    if (d.need_key) apiKeyDialog(); paintState();
    if (!S.settings.onboarded && !d.need_key && !DEMO) setTimeout(() => { if (!S.settings.onboarded && window.startOnboarding) window.startOnboarding(); }, 1500);
    else if (!S.settings.perms_asked && !d.need_key && !DEMO) setTimeout(async () => {
      if (S.settings.perms_asked) return;
      const ok = await window.confirmBox('SARI izin istiyor', 'Hava durumunu bulunduğun şehre göre göstermek için yalnızca KONUM izni isterim. Windows’un Konum sayfası açılır: “Konum hizmetleri” ve “Masaüstü uygulamalarının konumuna erişmesine izin ver” anahtarlarını AÇ yapman yeterli. İstemezsen şehir IP’den tahmin edilir.', 'Konum iznini iste');
      await api('setting', {key:'perms_asked', value:true});
      if (ok){ const x = await api('permission_request', {kind:'location'}); toast(x.message || x.error, !x.ok); }
    }, 2500);
  } else if (t === 'log') addMsg(d.who, d.text, d.ts, d.img, d.file, d.state, d.pct);
  else if (t === 'state'){ S.state = d.state; S.paused = !!d.paused; paintState(); }
  else if (t === 'audio'){ S.mic = d.mic || 0; S.out = d.out || 0; }
  else if (t === 'stats') onStats(d);
  else if (t === 'weather') onWeather(d);
  else if (t === 'settings') applySettings(d);
  else if (t === 'api'){ S.apiOk = d.ok; paintState(); }
  else if (t === 'task'){ S.taskRunning = !!d.running; paintState(); document.dispatchEvent(new CustomEvent('sari-task', {detail:d})); }
  else if (t === 'update'){ document.dispatchEvent(new CustomEvent('sari-update', {detail:d})); }
  else if (t === 'tasks_live'){ applyLook((S.settings && S.settings.theme) || '', d.color || (S.settings && S.settings.accent) || ''); document.dispatchEvent(new CustomEvent('sari-tasks', {detail:d})); }
  else if (t === 'toast') toast(d.text, d.error);
  else if (t === 'confirm') answerDialog(d, 'confirm');
  else if (t === 'ask') answerDialog(d, 'ask');
  else if (t === 'apikey') apiKeyDialog();
  else if (t === 'reload') setTimeout(() => location.reload(), 150);
  else if (t === 'chat_cleared') clearChatView();
}
async function answerDialog(d, kind){
  let v;
  if (kind === 'confirm') v = await confirmBox(d.title || 'SARI — Onay gerekiyor', d.message, 'Evet, izin ver');
  else { v = await askText('SARI soruyor', {label:d.question, placeholder:'Yanıtın...', ok:'Gönder'}); v = v == null ? '' : v; }
  api('answer', {id:d.id, value:v});
}
async function apiKeyDialog(){
  const k = await askText('Gemini API anahtarı', {icon:'lock', label:'SARI’nın sesli ve akıllı çalışması için Gemini API anahtarı gerekir. Anahtar yalnızca bu bilgisayardaki config klasöründe saklanır.', placeholder:'AIza...', ok:'Kaydet'});
  if (!k) return; const r = await api('apikey', {key:k}); toast(r.message || r.error, !r.ok);
}
window.apiKeyDialog = apiKeyDialog;
let esRetry = 0, esTimer = null;
function connect(){
  if (DEMO) return;
  try { if (es) es.close(); } catch (_) {}
  es = new EventSource('/events');
  es.onopen = () => { esRetry = 0; if ($('#sysDot')) paintState(); };
  es.onmessage = e => { try { const m = JSON.parse(e.data); handle(m.t, m.d); } catch (_) {} };
  es.onerror = () => {
    S.apiOk = null; $('#sysTxt').textContent = 'Bağlantı yenileniyor…'; $('#sysDot').className = 'dot y';
    // Tarayıcı kendi kendine denerken takılırsa biz yeniden kuruyoruz (üstel bekleme, en çok 4 sn)
    if (es.readyState === 2 || esRetry > 1){
      clearTimeout(esTimer); esRetry++;
      esTimer = setTimeout(connect, Math.min(4000, 400 * esRetry));
    }
  };
}
setInterval(() => { if (!DEMO && (!es || es.readyState === 2)) connect(); }, 3000);
connect();

/* ── Canvas animasyonları ── */
const ring = $('#ringCv'), rctx = ring.getContext('2d');
const wave = $('#waveCv'), wctx = wave.getContext('2d');
const micL = $('#micL'), micR = $('#micR');
let frames = 0, fpsT = performance.now();
let refreshAsked = false;
async function offerRefresh(){
  if (refreshAsked || !S.hz || !S.hzMax || S.hz >= S.hzMax || S.hzMax < 90 || DEMO) return; refreshAsked = true;
  try { if (localStorage.getItem('refreshNo') === String(S.hzMax)) return; } catch (e) {}
  const ok = await window.confirmBox('Ekran yenileme hızı', 'Monitörün ' + S.hzMax + ' Hz destekliyor ama Windows şu an ' + S.hz + ' Hz’de çalıştırıyor; bu yüzden her şey 60 Hz gibi görünüyor ve daha takılgan olur. ' + S.hzMax + ' Hz’e yükseltilsin mi? (Ekran bir an kararabilir.)', S.hzMax + ' Hz yap');
  if (!ok){ try { localStorage.setItem('refreshNo', String(S.hzMax)); } catch (e) {} return; }
  const r = await api('set_refresh', {}); toast(r.message || r.error, !r.ok);
}
const SNAP_HZ = [30, 48, 50, 60, 75, 90, 100, 120, 144, 165, 180, 200, 240, 280, 360];
let lastTs = 0, ivs = [], hzMeasured = 0;
(function fpsLoop(ts){
  frames++; if (lastTs){ const d = ts - lastTs; if (d > 2 && d < 100) ivs.push(d); } lastTs = ts;
  if (ts - fpsT >= 1000){
    S.fps = Math.round(frames * 1000 / (ts - fpsT));
    if (ivs.length > 20){ ivs.sort((a, b) => a - b); const med = ivs[Math.floor(ivs.length * 0.25)]; const raw = 1000 / med;      // hizli ceyrek: sistem yukunden bagimsiz ekran hizi
      const snap = SNAP_HZ.reduce((p, c) => Math.abs(c - raw) < Math.abs(p - raw) ? c : p); if (Math.abs(snap - raw) / snap < 0.12) hzMeasured = snap; }
    ivs = [];
    const hz = Math.max(hzMeasured, S.hz || 0) || null;      // Windows degeri ile olculenden buyuk olan (yuk altinda olcum dusuk cikabilir)
    $('#vFps').textContent = hz ? Math.min(S.fps, hz) + ' FPS · ' + hz + ' Hz' : S.fps + ' FPS';
    frames = 0; fpsT = ts;
  }
  requestAnimationFrame(fpsLoop);
})(performance.now());
function level(){ return S.muted ? 0 : Math.max(S.micS, S.outS); }
let lastDraw = 0;
function draw(ts){
  if (document.hidden){ setTimeout(() => requestAnimationFrame(draw), 400); return; }   // gizliyken cizme
  const busy = S.state === 'SPEAKING' || S.state === 'THINKING' || level() > 0.04 || DEMO;
  if (ts - lastDraw < (S.perf ? 0 : (busy ? (S.lite ? 33 : 15) : 40))){ requestAnimationFrame(draw); return; }   // bosta ~25 fps; agirsa otomatik hafif mod
  lastDraw = ts; const t0 = performance.now();
  const t = ts / 1000;
  S.micS += (S.mic - S.micS) * 0.35; S.outS += (S.out - S.outS) * 0.35; S.mic *= 0.9; S.out *= 0.9;
  const speaking = S.state === 'SPEAKING', thinking = S.state === 'THINKING';
  const spin = (thinking ? 2.4 : speaking ? 1.4 : 1) * (S.paused ? 0.15 : 1);
  const lv = level() + (DEMO ? 0.35 + 0.25 * Math.sin(t * 5) : 0);
  const dim = S.paused || (S.muted && !speaking) ? 0.45 : 1;

  /* halkalar */
  const c = rctx; c.setTransform(2, 0, 0, 2, 0, 0); c.clearRect(0, 0, 440, 390);
  const cx = 220, cy = 195;
  const el = (rx, ry, a0, a1) => { c.beginPath(); c.ellipse(cx, cy, rx, ry, 0, a0, a1); };
  c.lineCap = 'round';
  const glow = 7 + lv * 10;
  // halka içi karanlık disk
  const dg = c.createRadialGradient(cx, cy, 20, cx, cy, 130); dg.addColorStop(0, 'rgba(0,0,0,.92)'); dg.addColorStop(.75, 'rgba(8,6,2,.85)'); dg.addColorStop(1, 'rgba(0,0,0,0)');
  c.fillStyle = dg; el(132, 114, 0, 7); c.fill();
  // dış ince halka
  c.strokeStyle = `rgba(255,190,40,${0.30 * dim})`; c.lineWidth = 1; el(143, 123, 0, 7); c.stroke();
  // kalın parlak yaylar
  c.save(); c.shadowColor = `rgba(255,170,0,${0.9 * dim})`; c.shadowBlur = Math.min(glow, S.lite ? 3 : 9);
  const segs = [[0.00, 0.55], [0.95, 0.30], [1.45, 0.55], [2.40, 0.32], [3.05, 0.60], [4.05, 0.30], [4.55, 0.55], [5.45, 0.28]];
  const a = t * 0.22 * spin;
  for (let i = 0; i < segs.length; i++){
    const [s0, len] = segs[i]; const g = c.createLinearGradient(cx - 140, cy - 120, cx + 140, cy + 120);
    g.addColorStop(0, `rgba(255,236,120,${dim})`); g.addColorStop(1, `rgba(255,150,0,${dim})`);
    c.strokeStyle = g; c.lineWidth = 8 - (i % 3); el(135, 115, a + s0, a + s0 + len); c.stroke();
  }
  c.restore();
  // orta halka: ters yönde ince yaylar
  c.strokeStyle = `rgba(255,205,70,${0.85 * dim})`; c.lineWidth = 2;
  const b = -t * 0.35 * spin;
  for (let i = 0; i < 5; i++){ const s0 = i * 1.256; el(122, 103, b + s0, b + s0 + 0.55 + 0.1 * Math.sin(t + i)); c.stroke(); }
  // tik işaretleri
  c.strokeStyle = `rgba(255,195,60,${0.55 * dim})`; c.lineWidth = 1;
  const n = 90, tk = t * 0.1 * spin;
  for (let i = 0; i < n; i++){ const ang = tk + i / n * Math.PI * 2; const L = i % 5 === 0 ? 7 : 3.5;
    const x0 = cx + Math.cos(ang) * 110, y0 = cy + Math.sin(ang) * 92, x1 = cx + Math.cos(ang) * (110 - L), y1 = cy + Math.sin(ang) * (92 - L * 0.85);
    c.beginPath(); c.moveTo(x0, y0); c.lineTo(x1, y1); c.stroke(); }
  // parçacıklar
  c.fillStyle = `rgba(255,215,90,${0.8 * dim})`;
  for (let i = 0; i < 18; i++){ const ang = t * 0.3 * spin + i * 0.349 + Math.sin(t + i) * 0.1; const rr = 1 + 0.04 * Math.sin(t * 2 + i);
    c.beginPath(); c.arc(cx + Math.cos(ang) * 148 * rr, cy + Math.sin(ang) * 128 * rr, 1.1 + (i % 3) * 0.5, 0, 7); c.fill(); }

  /* arka dalga formu (ekran boyunca) */
  const w = wctx; w.setTransform(2, 0, 0, 2, 0, 0); w.clearRect(0, 0, 460, 150);
  const bars = 120; const g2 = w.createLinearGradient(0, 0, 0, 150);
  g2.addColorStop(0, 'rgba(255,236,120,0)'); g2.addColorStop(.5, `rgba(255,190,30,${0.95 * dim})`); g2.addColorStop(1, 'rgba(255,236,120,0)');
  w.fillStyle = g2; w.beginPath();                  // tek yol, golgesiz: 120 ayri golgeli dikdortgen en buyuk takilma kaynagiydi
  for (let i = 0; i < bars; i++){
    const x = 230 + (i - bars / 2) * 3.45; const dx = Math.abs(x - 230);
    if (dx < 118) continue;
    const env = Math.max(0, 1 - (dx - 118) / 112);
    const noise = 0.5 + 0.5 * Math.sin(t * 6 + i * 1.7) * Math.sin(t * 3.1 + i * 0.6);
    const h = 4 + env * (10 + 52 * (0.12 + lv * 1.3) * (0.35 + noise));
    w.rect(x, 75 - h / 2, 1.8, h);
  }
  w.fill();

  /* mikrofon yanındaki mini dalgalar */
  for (const [cv, dir] of [[micL, -1], [micR, 1]]){
    const m = cv.getContext('2d'); const W = cv.width / 2, H = cv.height / 2; m.setTransform(2, 0, 0, 2, 0, 0); m.clearRect(0, 0, W, H);
    const nb = 22; m.fillStyle = `rgba(255,196,40,${dim})`;
    for (let i = 0; i < nb; i++){
      const f = dir < 0 ? i / nb : 1 - i / nb;       // mikrofona yaklaştıkça büyür
      const amp = (0.12 + level() * 1.6 + (DEMO ? 0.4 : 0.05)) * (0.4 + 0.6 * Math.abs(Math.sin(t * 7 + i * 0.9)));
      const h = Math.max(2, (H * 0.9) * Math.min(1, amp) * (0.2 + 0.8 * f));
      m.fillRect(i * (W / nb) + 1, H / 2 - h / 2, 1.8, h);
    }
  }
  { const dt = performance.now() - t0; drawAvg = drawAvg * 0.9 + dt * 0.1; if (!S.lite && drawAvg > 11) { S.lite = true; document.body.classList.add('lite'); } }
  requestAnimationFrame(draw);
}
let drawAvg = 0;
requestAnimationFrame(draw);

/* kısayollar */
addEventListener('keydown', e => {
  if (e.key === 'Escape' && modalOpen) modalOpen(null);
  if (e.key === '/' && document.activeElement.tagName !== 'INPUT' && document.activeElement.tagName !== 'TEXTAREA'){ e.preventDefault(); if (S.view !== 'home' && S.view !== 'chat') setView('home'); $('#msgIn').focus(); }
});
addEventListener('contextmenu', e => { if (!/INPUT|TEXTAREA/.test(e.target.tagName)) e.preventDefault(); });

fillIcons(); setView('home');

/* ── Demo (yalnızca ?demo=1: arayüz doğrulama ekran görüntüleri için) ── */
if (DEMO){
  S.apiOk = true; S.settings = {full_control:true, keyboard:true, mouse:true};
  onStats({cpu:12, ram:28, disk:67, gpu:18, net_dn:46.9, net_up:34.7, ping:18, online:true});
  onWeather({city:'İzmir', desc:'Hafif Yağmurlu', temp:4});
  addMsg('u', 'SARI, bilgisayarı tam kontrol moduna al.', '10:09');
  addMsg('s', 'Tam kontrol modu aktif edildi.\n[x] Klavye ve mouse kontrolü: Aktif\n[x] Program yönetimi: Aktif\n[x] Sistem komutları: Aktif\n[x] Otomasyon: Hazır', '10:09');
  addMsg('u', 'Chrome’u aç ve YouTube’u başlat.', '10:10');
  addMsg('s', '[x] Chrome açıldı.\n[x] YouTube yüklendi.', '10:10');
  paintState();
}

/* Arayüz hatası: SARI kendi arayüzünü düzenlediyse hatalı değişiklik otomatik geri alınır */
window.addEventListener('error', e => { try { api('ui_error', {msg: String(e.message || e.error || 'hata')}).then(r => { if (r && r.reverted) location.reload(); }); } catch(_){} });
