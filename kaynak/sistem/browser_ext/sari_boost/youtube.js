// SARI Hızlandırıcı — YouTube: en yüksek kalite + reklam atlama (sayfa dünyasında çalışır)
(function () {
  const ORDER = ['highres', 'hd2880', 'hd2160', 'hd1440', 'hd1080', 'hd720'];
  let lastVid = '';
  function setBest() {
    try {
      const p = document.getElementById('movie_player');
      if (!p || !p.getAvailableQualityLevels) return;
      const av = p.getAvailableQualityLevels() || [];
      const best = ORDER.find(q => av.includes(q));
      if (best && p.getPlaybackQuality && p.getPlaybackQuality() !== best) {
        p.setPlaybackQualityRange(best, best);
        if (p.setPlaybackQuality) p.setPlaybackQuality(best);
      }
    } catch (e) {}
  }
  function skipAds() {
    try {
      const p = document.getElementById('movie_player');
      const btn = document.querySelector('.ytp-skip-ad-button, .ytp-ad-skip-button, .ytp-ad-skip-button-modern, .ytp-ad-skip-button-slot button');
      if (btn) btn.click();
      if (p && p.classList.contains('ad-showing')) {
        const v = document.querySelector('video.html5-main-video');
        if (v && isFinite(v.duration) && v.duration > 0) { v.muted = true; v.playbackRate = 16; v.currentTime = v.duration; }
      }
    } catch (e) {}
  }
  setInterval(() => {
    skipAds();
    const id = new URLSearchParams(location.search).get('v') || location.pathname;
    if (id !== lastVid) { lastVid = id; setTimeout(setBest, 1200); setTimeout(setBest, 3500); }
  }, 400);
  window.addEventListener('yt-navigate-finish', () => { setTimeout(setBest, 1000); });
})();
