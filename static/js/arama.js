/* Arama kutusu. İki yerde kullanılır:
   - Başlıklar sayfasında hilalin üstünde (api/arama.json): başlıklar, İçindekiler maddeleri ve kavramlar.
   - Ana sayfada (api/arama-hepsi.json, data-hepsi="Eserler sayfasının adresi"): bunlara ek olarak kişiler ve eserler.
   Veri kutuya ilk dokunulduğunda yüklenir. Satır: [tür, ad, alt yazı, adres, ek arama sözü].
   Türler: b başlık, k kavram, i İçindekiler maddesi, p kişi, e eser. Kişi ve eserde alt yazı (kurum, yazar) da aranır.
   Eser satırında adres yoktur; Eserler sayfasında açılır. */
(function () {
  var f = document.getElementById("site-ara");
  if (!f) return;
  var g = f.querySelector("input"), kutu = document.getElementById("site-ara-sonuc");
  var eserler = f.dataset.hepsi || "", veri = null, yukleniyor = false;
  var GRUP = eserler
    ? [["b", "Başlıklar", 4], ["k", "Kavramlar", 4], ["p", "Kişiler", 5], ["i", "Başlıkların içinde", 4], ["e", "Eserler", 5]]
    : [["b", "Başlıklar", 21], ["k", "Kavramlar", 8], ["i", "Başlıkların içinde", 12]];

  // build.py'deki ara_norm ile aynı dönüşüm; ayrıca noktalama boşluğa çevrilir
  function norm(s) {
    return s.replace(/I/g, "ı").replace(/İ/g, "i").toLowerCase().replace(/[âäāàá]/g, "a").replace(/[êēëè]/g, "e")
      .replace(/[îïīìı]/g, "i").replace(/[ôōòö]/g, "o").replace(/[ûūùü]/g, "u").replace(/ş/g, "s").replace(/ğ/g, "g").replace(/ç/g, "c")
      .replace(/['`´‘’ʻʼʽʾʿ]/g, "").replace(/[^a-z0-9]+/g, " ").replace(/([a-z])\1+/g, "$1")
      .replace(/\bibn[iu]l?\b/g, "ibn").replace(/\bibnul/g, "ibn ").replace(/\bibn [iu]\b/g, "ibn").trim();
  }

  function yukle() {
    if (veri || yukleniyor) return;
    yukleniyor = true;
    fetch(f.dataset.veri).then(function (r) { if (!r.ok) throw 0; return r.json(); }).then(function (v) {
      v.forEach(function (x) { x.a = " " + norm(x[1]); x.t = x.a + " " + norm((x[4] || "") + " " + (x[0] === "p" || x[0] === "e" ? x[2] : "")); });
      veri = v; goster();
    }).catch(function () { yukleniyor = false; });
  }

  function oge(ad, alt, adres) {
    var a = document.createElement("a");
    a.href = adres;
    var b = document.createElement("span"); b.textContent = ad; a.appendChild(b);
    if (alt) { var s = document.createElement("small"); s.textContent = alt; a.appendChild(s); }
    return a;
  }

  function kapat() { kutu.hidden = true; g.setAttribute("aria-expanded", "false"); }

  function goster() {
    var ham = g.value.trim(), q = norm(ham), soz = q.split(" ");
    if (q.length < 2) { kapat(); return; }
    if (!veri) { yukle(); return; }
    var bulunan = {}, tamEser = 0;
    veri.forEach(function (x) {
      if (x[0] === "e" && x.a.indexOf(q) > -1) tamEser++;
      for (var i = 0; i < soz.length; i++) if (x.t.indexOf(" " + soz[i]) < 0) return;
      // önce adı aranan sözle başlayanlar, sonra adında geçenler, en sonda ek sözlerde geçenler
      var p = x.a.indexOf(" " + q) === 0 ? 0 : x.a.indexOf(" " + q) > -1 ? 1 : soz.every(function (s) { return x.a.indexOf(" " + s) > -1; }) ? 2 : 3;
      (bulunan[x[0]] = bulunan[x[0]] || []).push([p, x]);
    });
    kutu.textContent = "";
    GRUP.forEach(function (gr) {
      var l = bulunan[gr[0]];
      if (!l) return;
      l.sort(function (a, b) { return a[0] - b[0]; });  // sıralama kararlıdır: eşitlikte verideki sıra korunur
      var h = document.createElement("p"); h.textContent = gr[1]; kutu.appendChild(h);
      l.slice(0, gr[2]).forEach(function (y) {
        // Eserler sayfası düz tırnakla arar
        kutu.appendChild(oge(y[1][1], y[1][2], y[1][3] || eserler + "?ara=" + encodeURIComponent(y[1][1].replace(/[“”]/g, '"'))));
      });
      if (gr[0] === "e" && tamEser > gr[2])
        kutu.appendChild(oge("Adında “" + ham + "” geçen " + tamEser + " eserin hepsi →", "", eserler + "?ara=" + encodeURIComponent(ham)));
    });
    if (!kutu.firstChild) { var y = document.createElement("p"); y.className = "yok"; y.textContent = "Aramaya uyan kayıt bulunamadı."; kutu.appendChild(y); }
    kutu.hidden = false; g.setAttribute("aria-expanded", "true");
  }

  g.addEventListener("focus", function () { yukle(); goster(); });
  g.addEventListener("input", goster);
  f.addEventListener("submit", function (ev) {
    ev.preventDefault();
    var a = kutu.hidden ? null : kutu.querySelector("a");
    if (a) location.href = a.href;
  });
  f.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape") { kapat(); g.focus(); kapat(); return; }
    if (ev.key !== "ArrowDown" && ev.key !== "ArrowUp") return;
    var l = [g].concat([].slice.call(kutu.querySelectorAll("a"))), i = l.indexOf(document.activeElement);
    if (kutu.hidden || i < 0) return;
    ev.preventDefault();
    l[Math.max(0, Math.min(l.length - 1, i + (ev.key === "ArrowDown" ? 1 : -1)))].focus();
  });
  document.addEventListener("click", function (ev) { if (!f.contains(ev.target)) kapat(); });
})();
