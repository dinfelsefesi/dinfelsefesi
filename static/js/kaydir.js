/* Kendi içinde kayan listeler (akademisyen yayınları, ana sayfa kutuları): liste sonuna ya da başına gelindiğinde
   tekerlek dönmeye devam ediyorsa sayfa kaymayı sürdürür. Tarayıcılar tekerlek durup yeniden dönene kadar kaymayı
   listede tutar; burada sayfanın kıpırdamadığı görülürse kaydırma sayfaya aktarılır. */
(function () {
  var devral = false, hedef = 0, son = 0;
  function enCok() { return document.documentElement.scrollHeight - innerHeight; }
  function kaydir(dy) {
    hedef = Math.max(0, Math.min(enCok(), hedef + dy));
    window.scrollTo({ top: hedef, behavior: 'smooth' });
  }
  document.addEventListener('wheel', function (ev) {
    if (ev.ctrlKey || !ev.target.closest) return;
    var k = ev.target.closest('.yayin-liste,.gn-kaydir'), simdi = Date.now();
    if (simdi - son > 400) devral = false;
    son = simdi;
    if (!k || k.scrollHeight <= k.clientHeight + 1) { devral = false; return; }
    var dy = ev.deltaY * (ev.deltaMode === 1 ? 33 : ev.deltaMode === 2 ? innerHeight : 1);
    var uc = dy > 0 ? k.scrollTop + k.clientHeight >= k.scrollHeight - 2 : k.scrollTop <= 0;
    if (!dy || !uc) { devral = false; return; }
    if (devral) { kaydir(dy); return; }
    var y = window.scrollY;
    setTimeout(function () {
      if (devral || Math.abs(window.scrollY - y) > 1) return;
      devral = true; hedef = window.scrollY; kaydir(dy);
    }, 60);
  }, { passive: true });
})();
