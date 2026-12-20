/* ERO MOUSE CONTROL bölümü: EROAİ ana sayfasına eklenir (#mouse) */
(function () {
  if (document.getElementById('mouse')) return;
  var INDIR = 'https://github.com/yamannerhan/erhann/releases/latest/download/ERO_MOUSE_CONTROL_Setup.exe';

  var css = `
#mouse{position:relative;max-width:1150px;margin:40px auto;padding:70px 22px;scroll-margin-top:80px}
#mouse .em-kutu{position:relative;border:1px solid #2ea8ff55;border-radius:32px;padding:46px 40px;overflow:hidden;
 background:radial-gradient(700px 400px at 85% 10%,#7b5cff33,transparent 60%),radial-gradient(700px 400px at 0% 100%,#2ea8ff22,transparent 60%),#08101f;
 display:grid;grid-template-columns:1.05fr 1fr;gap:30px;align-items:center}
#mouse .em-kutu:before{content:"";position:absolute;inset:0;background-image:linear-gradient(#ffffff07 1px,transparent 1px),linear-gradient(90deg,#ffffff07 1px,transparent 1px);background-size:44px 44px;pointer-events:none}
#mouse .em-rozet{display:inline-block;padding:6px 14px;border-radius:99px;border:1px solid #ff9d2e66;background:#ff9d2e14;color:#ffc27a;font-size:.85rem;margin-bottom:16px}
#mouse h2{font-size:clamp(2rem,4.2vw,3.2rem);line-height:1.08;font-weight:900;margin:0;text-align:left}
#mouse h2 span{background:linear-gradient(90deg,#7cd4ff,#2ea8ff,#7b5cff,#ff9d2e);-webkit-background-clip:text;background-clip:text;color:transparent;background-size:300%;animation:emAkis 6s linear infinite}
@keyframes emAkis{to{background-position:300%}}
#mouse .em-alt{color:#93a3bd;font-size:1.08rem;margin:16px 0 22px;max-width:520px}
#mouse .em-liste{list-style:none;padding:0;margin:0 0 26px;display:grid;grid-template-columns:1fr 1fr;gap:10px 18px}
#mouse .em-liste li{display:flex;gap:9px;align-items:flex-start;color:#dfe8f7;font-size:.95rem;opacity:0;transform:translateX(-14px);transition:.5s}
#mouse.em-gor .em-liste li{opacity:1;transform:none}
#mouse .em-liste b{color:#2ea8ff}
#mouse .em-dug{display:flex;gap:12px;flex-wrap:wrap;align-items:center}
#mouse .em-btn{display:inline-flex;align-items:center;gap:10px;padding:15px 28px;border-radius:14px;font-weight:800;color:#fff;text-decoration:none;
 background:linear-gradient(135deg,#2ea8ff,#7b5cff);box-shadow:0 10px 40px #2ea8ff55;transition:.25s;position:relative;overflow:hidden}
#mouse .em-btn:after{content:"";position:absolute;inset:0;background:linear-gradient(110deg,transparent 30%,#ffffff55 50%,transparent 70%);transform:translateX(-100%);animation:emParla 3s ease-in-out infinite}
@keyframes emParla{60%,100%{transform:translateX(100%)}}
#mouse .em-btn:hover{transform:translateY(-3px);box-shadow:0 16px 50px #2ea8ff99}
#mouse .em-bilgi{color:#93a3bd;font-size:.85rem}
#mouse .em-not{color:#7d8aa3;font-size:.78rem;margin-top:16px;max-width:520px}
#mouse .em-sahne{position:relative;height:440px;display:grid;place-items:center;user-select:none;-webkit-user-select:none}
#mouse .em-halka{position:absolute;border-radius:50%;border:1px dashed #2ea8ff44;width:360px;height:360px;animation:emDon 20s linear infinite}
#mouse .em-halka.b{width:280px;height:280px;border:1px solid #7b5cff44;animation-direction:reverse;animation-duration:12s}
#mouse .em-hedef{position:absolute;width:420px;height:420px;border-radius:50%;background:radial-gradient(circle,#2ea8ff22,transparent 60%);animation:emNabiz 3s ease-in-out infinite}
@keyframes emDon{to{transform:rotate(360deg)}}
@keyframes emNabiz{50%{transform:scale(1.08);opacity:.6}}
#mouse .em-mouse{position:relative;width:180px;cursor:crosshair;animation:emSuz 4s ease-in-out infinite;filter:drop-shadow(0 30px 40px #2ea8ff55);transition:transform .07s;z-index:3;touch-action:none}
@keyframes emSuz{50%{translate:0 -14px}}
#mouse .em-mouse.geri{transform:translateY(14px) rotate(-5deg) scale(.96)}
#mouse .em-mouse svg{width:100%;display:block}
#mouse .em-serit{animation:emYan 2s ease-in-out infinite}
@keyframes emYan{50%{opacity:.3}}
#mouse .em-tek{animation:emTek 1.6s ease-in-out infinite}
@keyframes emTek{50%{fill:#ff9d2e}}
#mouse .em-solTus{transition:fill .05s}
#mouse .em-mouse.geri .em-solTus{fill:#ff9d2e44}
#mouse .em-namlu{position:absolute;left:50%;top:-14px;translate:-50% 0;width:80px;height:80px;pointer-events:none}
#mouse .em-alev{position:absolute;inset:0;border-radius:50%;background:radial-gradient(circle,#fff 0 12%,#ffd36b 26%,#ff7a1a 46%,transparent 70%);opacity:0;scale:.2}
#mouse .em-alev.ates{animation:emAlev .17s ease-out}
@keyframes emAlev{0%{opacity:1;scale:.3}60%{opacity:1;scale:1.3}100%{opacity:0;scale:1.7}}
#mouse .em-mermi{position:absolute;width:4px;height:30px;border-radius:4px;background:linear-gradient(#fff,#ffd36b,#ff7a1a00);pointer-events:none;z-index:4;box-shadow:0 0 10px #ffb347}
#mouse .em-kovan{position:absolute;width:7px;height:15px;border-radius:2px;background:linear-gradient(90deg,#b8860b,#ffe08a,#b8860b);pointer-events:none;z-index:2}
#mouse .em-delik{position:absolute;width:14px;height:14px;border-radius:50%;background:radial-gradient(circle,#000 30%,#ff9d2e 45%,transparent 70%);pointer-events:none;z-index:1;animation:emDelik 1.2s ease-out forwards}
@keyframes emDelik{0%{scale:1.6}15%{scale:1}100%{opacity:0}}
#mouse .em-etiket{position:absolute;font-size:.75rem;padding:6px 10px;border-radius:10px;background:#0b1528ee;border:1px solid #1a2b48;white-space:nowrap;animation:emSuz 5s ease-in-out infinite;color:#eef4ff;z-index:3}
#mouse .em-etiket i{font-style:normal;display:block;font-size:.68rem;color:#93a3bd}
#mouse .e1{left:2%;top:22%;border-color:#2ea8ff88}#mouse .e2{right:0;top:18%;border-color:#7b5cff88;animation-delay:-1s}
#mouse .e3{left:0;bottom:24%;border-color:#25d36688;animation-delay:-2s}#mouse .e4{right:2%;bottom:28%;border-color:#ff9d2e88;animation-delay:-3s}
#mouse .em-sayac{position:absolute;bottom:6px;left:50%;translate:-50% 0;font-family:Consolas,monospace;font-size:.85rem;color:#93a3bd;background:#0b1528dd;border:1px solid #1a2b48;padding:7px 14px;border-radius:12px;white-space:nowrap;z-index:3}
#mouse .em-sayac b{color:#ff9d2e}
.em-iz{position:fixed;pointer-events:none;width:10px;height:10px;border-radius:50%;background:#ffd36b;box-shadow:0 0 14px #ff9d2e,0 0 30px #ff7a1a;z-index:9999;translate:-50% -50%;animation:emIz .5s ease-out forwards}
@keyframes emIz{to{scale:3.5;opacity:0}}
@media(max-width:900px){#mouse .em-kutu{grid-template-columns:1fr;padding:34px 22px;text-align:center}#mouse h2{text-align:center}#mouse .em-alt,#mouse .em-not{margin-inline:auto}#mouse .em-dug{justify-content:center}#mouse .em-liste{text-align:left}}
@media(max-width:560px){#mouse .em-liste{grid-template-columns:1fr}#mouse .em-etiket{display:none}#mouse .em-sahne{height:380px}}
@media(prefers-reduced-motion:reduce){#mouse *{animation:none!important}}
`;
  var st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);

  var html = `
<div class="em-kutu">
  <div>
    <span class="em-rozet">🔥 YENİ · ERO MOUSE CONTROL 1.1.4</span>
    <h2>Mouse'una <span>makro gücü</span> ver.</h2>
    <p class="em-alt">Tüm mouse'lar için makro yazılımı. Hangi marka olursa olsun tuşlarına makro ata, basılı tutunca çalıştır, bırakınca dursun. Özel sürücü gerekmez.</p>
    <ul class="em-liste">
      <li><b>✔</b>Sol, sağ, orta, yan tuş ataması</li>
      <li><b>✔</b>Basılı tutunca çalıştır</li>
      <li><b>✔</b>Sürekli tekrar modu</li>
      <li><b>✔</b>Makro kaydedici + elle düzenleme</li>
      <li><b>✔</b>Profil kaydet, tek tıkla değiştir</li>
      <li><b>✔</b>F9 aç/kapat · Ctrl+Alt+X acil durdur</li>
    </ul>
    <div class="em-dug">
      <a class="em-btn" href="${INDIR}" data-goatcounter-click="indir-mouse">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4"><path d="M12 3v12m0 0l-5-5m5 5l5-5M4 21h16"/></svg>Mouse yazılımını indir</a>
      <span class="em-bilgi">Windows 10/11 · ~64 MB · Ücretsiz</span>
    </div>
    <p class="em-not">Makroları yalnızca izin verilen yerlerde kullan; bazı oyunlar makroyu kurallarıyla yasaklar.</p>
  </div>
  <div class="em-sahne">
    <div class="em-hedef"></div><div class="em-halka"></div><div class="em-halka b"></div>
    <div class="em-etiket e1">Sol Tuş<i>Makro atandı</i></div>
    <div class="em-etiket e2">Sağ Tuş<i>Atanmadı</i></div>
    <div class="em-etiket e3">Yan Tuş 1<i>Profil değiştir</i></div>
    <div class="em-etiket e4">Orta Tuş<i>Acil durdur</i></div>
    <div class="em-mouse" title="Tıkla ve ateş et!">
      <div class="em-namlu"><div class="em-alev"></div></div>
      <svg viewBox="0 0 200 300" aria-hidden="true">
        <defs>
          <linearGradient id="emG1" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1c2a44"/><stop offset="1" stop-color="#060b16"/></linearGradient>
          <linearGradient id="emG2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#7cd4ff"/><stop offset="1" stop-color="#2e6bff"/></linearGradient>
        </defs>
        <path d="M100 8C45 8 18 60 18 130v60c0 60 35 102 82 102s82-42 82-102v-60C182 60 155 8 100 8z" fill="url(#emG1)" stroke="#2ea8ff66" stroke-width="2"/>
        <path class="em-solTus" d="M98 12C52 14 22 58 20 115h78z" fill="#ffffff05"/>
        <path d="M100 10v105" stroke="#000" stroke-width="3"/>
        <rect x="91" y="42" width="18" height="42" rx="9" fill="#0a1222" stroke="#2ea8ff" stroke-width="2"/>
        <rect class="em-tek" x="96" y="50" width="8" height="18" rx="4" fill="#2ea8ff"/>
        <path class="em-serit" d="M34 120c-6 50 6 100 40 140" stroke="url(#emG2)" stroke-width="5" fill="none" stroke-linecap="round"/>
        <path class="em-serit" d="M166 120c6 50-6 100-40 140" stroke="url(#emG2)" stroke-width="5" fill="none" stroke-linecap="round"/>
        <circle cx="70" cy="80" r="5" fill="#2ea8ff"/><circle cx="130" cy="80" r="5" fill="#a46bff"/>
        <text x="100" y="215" text-anchor="middle" font-family="Segoe UI,sans-serif" font-weight="900" font-style="italic" font-size="30" fill="#fff">ERO</text>
      </svg>
    </div>
    <div class="em-sayac">Tıkla, ateş et! · Atış: <b class="em-atis">0</b> · Seri: <b class="em-seri">0</b></div>
  </div>
</div>`;

  var sec = document.createElement('section');
  sec.id = 'mouse';
  sec.innerHTML = html;
  var yer = document.getElementById('telefon') || document.getElementById('kurulum') || document.querySelector('main section:last-of-type');
  if (yer && yer.parentNode) yer.parentNode.insertBefore(sec, yer); else (document.querySelector('main') || document.body).appendChild(sec);

  // Menüye bağlantı
  var nav = document.querySelector('header nav');
  if (nav) {
    var a = document.createElement('a'); a.href = '#mouse'; a.textContent = '🖱️ ERO MOUSE';
    var cta = nav.querySelector('.cta'); nav.insertBefore(a, cta || null);
  }

  // Ateş eden mouse
  var sahne = sec.querySelector('.em-sahne'), mouse = sec.querySelector('.em-mouse'), alev = sec.querySelector('.em-alev');
  var atisEl = sec.querySelector('.em-atis'), seriEl = sec.querySelector('.em-seri');
  var atis = 0, seri = 0, son = 0, basili = null, ses = null;
  function patla() {
    try {
      ses = ses || new (window.AudioContext || window.webkitAudioContext)();
      var t = ses.currentTime, o = ses.createOscillator(), g = ses.createGain();
      o.type = 'square'; o.frequency.setValueAtTime(190, t); o.frequency.exponentialRampToValueAtTime(40, t + .08);
      g.gain.setValueAtTime(.07, t); g.gain.exponentialRampToValueAtTime(.001, t + .1);
      o.connect(g).connect(ses.destination); o.start(); o.stop(t + .1);
    } catch (e) {}
  }
  function ates() {
    var now = Date.now(); seri = (now - son < 350) ? seri + 1 : 1; son = now; atis++;
    atisEl.textContent = atis; seriEl.textContent = seri;
    alev.classList.remove('ates'); void alev.offsetWidth; alev.classList.add('ates');
    mouse.classList.add('geri'); setTimeout(function () { mouse.classList.remove('geri'); }, 65);
    var sr = sahne.getBoundingClientRect(), mr = mouse.getBoundingClientRect();
    var x = mr.left - sr.left + mr.width / 2, y = mr.top - sr.top;
    var sap = (Math.random() - .5) * (20 + Math.min(seri, 10) * 8);
    var m = document.createElement('div'); m.className = 'em-mermi'; m.style.left = (x - 2) + 'px'; m.style.top = (y - 24) + 'px'; sahne.appendChild(m);
    m.animate([{ transform: 'translate(0,0)', opacity: 1 }, { transform: 'translate(' + sap + 'px,-' + (y + 40) + 'px)', opacity: .2 }], { duration: 260, easing: 'linear' }).onfinish = function () {
      m.remove();
      var d = document.createElement('div'); d.className = 'em-delik'; d.style.left = (x + sap - 7) + 'px'; d.style.top = '4px'; sahne.appendChild(d);
      setTimeout(function () { d.remove(); }, 1200);
    };
    var k = document.createElement('div'); k.className = 'em-kovan'; k.style.left = (x + 34) + 'px'; k.style.top = (y + 40) + 'px'; sahne.appendChild(k);
    var dx = 60 + Math.random() * 60, dn = 360 + Math.random() * 400;
    k.animate([{ transform: 'translate(0,0) rotate(0)' }, { transform: 'translate(' + dx / 2 + 'px,-70px) rotate(' + dn / 2 + 'deg)', offset: .4 }, { transform: 'translate(' + dx + 'px,150px) rotate(' + dn + 'deg)', opacity: 0 }], { duration: 720, easing: 'ease-in' }).onfinish = function () { k.remove(); };
    patla();
  }
  mouse.addEventListener('pointerdown', function (e) { e.preventDefault(); ates(); clearInterval(basili); basili = setInterval(ates, 105); });
  window.addEventListener('pointerup', function () { clearInterval(basili); });
  window.addEventListener('pointercancel', function () { clearInterval(basili); });
  mouse.addEventListener('pointerleave', function () { clearInterval(basili); });

  // Bölüm içinde boş yere tıklayınca ateş izi
  sec.addEventListener('click', function (e) {
    if (e.target.closest('a,button,.em-mouse')) return;
    var d = document.createElement('div'); d.className = 'em-iz'; d.style.left = e.clientX + 'px'; d.style.top = e.clientY + 'px';
    document.body.appendChild(d); setTimeout(function () { d.remove(); }, 520);
  });

  // Görünür olunca liste animasyonu
  var lis = sec.querySelectorAll('.em-liste li'); lis.forEach(function (l, i) { l.style.transitionDelay = (i * 90) + 'ms'; });
  if ('IntersectionObserver' in window) {
    var io = new IntersectionObserver(function (es) { if (es[0].isIntersecting) { sec.classList.add('em-gor'); io.disconnect(); } }, { threshold: .2 });
    io.observe(sec);
  } else sec.classList.add('em-gor');

  if (location.hash === '#mouse') setTimeout(function () { sec.scrollIntoView(); }, 50);
})();
