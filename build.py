#!/usr/bin/env python3
"""dinfelsefesi.com.tr statik site üreticisi.

Kaynaklar:
  content/makaleler.json      makale tanıtımları
  content/basliklar/*.md      ana ve alt başlıklar
  content/kavramlar/*.md      kavram fişleri
  content/kisiler/*.md        kişi fişleri
  content/eserler/*.md        eser fişleri

Çıktı site/ klasörüne yazılır: HTML sayfaları, rss.xml ve api/*.json.
Bağımlılık: Python 3 ve PyYAML.

Ortam değişkenleri:
  SITE_URL        sitenin kök adresi
  NOINDEX=1       arama motorlarına kapalı deneme yayını
  TASLAK_GOSTER=1 taslak fişleri de "Taslak" etiketiyle göster
"""
import html
import json
import math
import os
import re
import urllib.parse
import shutil
import sys
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

import yaml
from urllib.parse import quote

ROOT = Path(__file__).parent
CONTENT = ROOT / "content"
OUT = ROOT / "site"
SITE_URL = os.environ.get("SITE_URL", "https://dinfelsefesi.com.tr").rstrip("/")
# Ziyaret sayacı (GoatCounter): çerez kullanmaz, kişisel veri tutmaz. Yalnızca asıl adres için derlenen sitede çalışır.
SAYAC = ('\n<script data-goatcounter="https://dinfelsefesi.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>'
         if SITE_URL == "https://dinfelsefesi.com.tr" else "")
NOINDEX = os.environ.get("NOINDEX") == "1"
# Akademisyen sayfaları (ve ağ sayfaları) bu tarihten itibaren arama motorlarına açılır ve site haritasına girer.
# Günlük derleme o günün akşamı yeni hâli yayımlar.
AKADEMI_DIZIN_TARIHI = date(2026, 10, 31)
AKADEMI_ACIK = datetime.now(timezone(timedelta(hours=3))).date() >= AKADEMI_DIZIN_TARIHI
TASLAK_GOSTER = os.environ.get("TASLAK_GOSTER") == "1"
SITE_NAME = "Din Felsefesi"
SITE_TAGLINE = "Din felsefesinin problemleri, kavramları, düşünürleri ve eserleri; Türkçe ve uluslararası literatürden seçilmiş tanıtımlar"
EDITOR = "Abdullah Akgül"
ILETISIM = "dinfelsefesi@gmail.com"  # yalnız Hakkında sayfasında görünür (22 Aralık 2026)
DUZELTME_NOTU = f'Düzeltme ve önerilerinizi <a href="{SITE_URL}/hakkinda/">Hakkında</a> sayfasındaki adrese iletebilirsiniz.'
YIL = datetime.now().year
X_HESABI = "dinfelsefesi_tr"
# 3 Aralık 2026: X hesabı askıya alındı, itiraz bekleniyor. Askı kalkınca True yapılır;
# alt bilgideki X simgesi ve twitter:site etiketi geri gelir. Okurların "X'te paylaş" bağlantısı bundan etkilenmez.
X_HESABI_ACIK = False
X_SIMGE_HTML = (f'<a class="ilt-simge" href="https://x.com/{X_HESABI}" rel="noopener" title="X: @{X_HESABI}" aria-label="X: @{X_HESABI}">'
                '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M17.3 3.5h3l-6.6 7.5 7.8 9.5h-6.1l-4.8-5.9-5.5 5.9H2.1l7-7.9L1.7 3.5h6.2l4.3 5.4 5.1-5.4zm-1 15.2h1.7L7.6 5.2H5.8l10.5 13.5z"/></svg></a>'
                if X_HESABI_ACIK else "")

AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
         "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]

# Kavram sayfalarının adresi 31 Aralık 2026'da /terimler/'den /kavramlar/'a taşındı; eski adresler yönlendirilir.
KLASOR = {"baslik": "basliklar", "terim": "kavramlar", "kisi": "kisiler", "eser": "eserler"}
TUR_AD = {"baslik": "Başlık", "terim": "Kavram","kisi": "Kişi", "eser": "Eser"}
ALAN_TUR = {
    "basliklar": "baslik", "ust_baslik": "baslik", "alt_basliklar": "baslik", "ilgili_basliklar": "baslik",
    "ilgili_terimler": "terim", "temel_terimler": "terim", "temel_gorusleri": "terim",
    "ilgili_kisiler": "kisi", "temel_kisiler": "kisi", "yazar": "kisi",
    "ilgili_eserler": "eser", "kaynaklar": "eser", "eserleri": "eser", "okuma_listesi": "eser",
}


# ---------------------------------------------------------------- yardımcılar

def slugify(text: str) -> str:
    table = str.maketrans("çğıöşüÇĞİÖŞÜâîû", "cgiosucgiosuaiu")
    text = text.translate(table)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()[:80]


TR_SIRA = {c: i for i, c in enumerate("aâbcçdefgğhıiîjklmnoöpqrsştuüûvwxyz")}


def tr_anahtar(s: str):
    """Türkçe alfabe sırası. Boşluk ve noktalama harflerden önce gelir: Ali Osman, Aliye'den; Nur Betül, Nurullah'tan öncedir."""
    s = (s or "").replace("İ", "i").replace("I", "ı").lower()
    return [TR_SIRA[c] if c in TR_SIRA else -2 if c.isspace() else 100 + ord(c) if c.isalnum() else -1 for c in s]


def tr_kucuk(s: str) -> str:
    return (s or "").replace("İ", "i").replace("I", "ı").lower()


_ARA_KATLA = str.maketrans({**{c: "a" for c in "âäāàá"}, **{c: "e" for c in "êēëè"}, **{c: "i" for c in "îïīì"},
                            **{c: "o" for c in "ôōò"}, **{c: "u" for c in "ûūù"}, **{c: None for c in "'`´‘’ʻʼʽʾʿ"}})


_ARA_TR = str.maketrans({"ı": "i", "ö": "o", "ü": "u", "ş": "s", "ğ": "g", "ç": "c"})


def ara_norm(s: str) -> str:
    """Arama için: küçük harf, şapkalı/uzatmalı ünlüler düz harfe, kesme ve ayn/hemze işaretleri atılır; Türkçe harfler
    düz Latin harfine indirilir ve çift harfler teklenir, böylece Gazzâlî/Gazali, Teymiyye/Teymiye, İbn/İbni/İbn-i aynı aranır.
    Sayfalardaki JS 'kucuk' işlevi aynı dönüşümü yapar."""
    s = tr_kucuk(s).translate(_ARA_KATLA).translate(_ARA_TR)
    s = re.sub(r"[-‐–]", " ", s)
    s = re.sub(r"([a-z])\1+", r"\1", s)
    s = re.sub(r"\bibn[iu]l?\b", "ibn", s)
    s = re.sub(r"\bibnul", "ibn ", s)
    return re.sub(r"\bibn [iu]\b", "ibn", s)  # İbn-i / İbn-ü (tire boşluğa döndükten sonra) = İbn


def tr_date(iso: str) -> str:
    d = datetime.strptime(iso, "%Y-%m-%d")
    return f"{d.day} {AYLAR[d.month - 1]} {d.year}"


def e(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def satir_ici(t) -> str:
    return re.sub(r"\*(.+?)\*", r"<em>\1</em>", e(t))


def paragraphs(text: str) -> str:
    parts = [p.strip() for p in re.split(r"\n\s*\n", (text or "").strip()) if p.strip()]
    return "".join(f"<p>{e(p)}</p>" for p in parts)


HARF = "A-Za-zÇĞİÖŞÜçğıöşüÂÎÛâîû"
BAG_DIZINI = []   # (desen, tur, kimlik), iliskileri_kur sonrasında doldurulur


def bag_dizini_kur():
    adaylar = []
    soyadlar = {}
    for (t, k), h in FIS.items():
        if t == "kisi":
            soyadlar.setdefault(ad(t, h).split()[-1], []).append(k)
    for (t, k), h in FIS.items():
        adi = ad(t, h)
        if h.get("otomatik_bag") is False or h.get("kisa"):  # genel bir kelime olan adlar (ör. Özgürlük) metinde kendiliğinden bağlanmaz
            continue
        if t in ("terim", "baslik"):
            adaylar.append((adi, t, k, True))
        elif t == "kisi":
            adaylar.append((adi, t, k, False))
            soy_ = adi.split()[-1]
            if len(soyadlar[soy_]) == 1:
                adaylar.append((soy_, t, k, False))
    adaylar.sort(key=lambda x: -len(x[0]))
    BAG_DIZINI.clear()
    for metin, t, k, kucuk_harf in adaylar:
        govde_ = re.escape(e(metin)).replace("\\ ", "\\s+")
        ek = f"[{HARF}]*" if t in ("terim", "baslik") else ""
        desen = re.compile(f"(?<![{HARF}])({govde_}{ek})(?![{HARF}])", re.IGNORECASE if kucuk_harf else 0)
        BAG_DIZINI.append((desen, t, k, tr_kucuk(metin) if t in ("terim", "baslik") else f"{t}/{k}"))


def metne_bag(html_: str, kendi=None, kullanilan=None) -> str:
    """Metinde geçen fiş adlarının sayfadaki ilk geçtiği yeri fişe bağlar. Etiketlerin içine dokunmaz."""
    if kullanilan is None:
        kullanilan = set()
    parcalar = re.split(r"(<[^>]+>)", html_)
    kendi_ad = tr_kucuk(ad(kendi[0], FIS[kendi])) if kendi in FIS else None
    for desen, t, k, anahtar in BAG_DIZINI:
        if (t, k) == kendi or (t, k) in kullanilan or anahtar in kullanilan or anahtar == kendi_ad:
            continue
        for i in range(0, len(parcalar), 2):
            if i > 0 and parcalar[i - 1].startswith("<a"):
                continue
            m = desen.search(parcalar[i])
            if m:
                bas, son = parcalar[i][:m.start(1)], parcalar[i][m.end(1):]
                parcalar[i:i + 1] = [bas, f'<a class="ic-bag" href="{fis_url(t, k)}">', m.group(1), "</a>", son]
                kullanilan.update({(t, k), anahtar})
                break
    return "".join(parcalar)


def arguman_html(blok: str) -> str:
    """Fiş metnindeki argüman kutusu. Biçim (arada boş satır olmadan):
    ::: argüman Başlık
    1. Öncül            (numaralı satırlar öncül ya da ara sonuçtur)
    S. Sonuç
    not: Kısa açıklama  (isteğe bağlı)
    kaynak: Künye
    :::"""
    satirlar = [x.strip() for x in blok.strip().splitlines()]
    baslik = satirlar[0][len("::: argüman"):].strip()
    ogeler, kaynak, notlar = [], "", []
    for x in satirlar[1:]:
        if not x or x == ":::":
            continue
        m = re.match(r"^(\d+)\.\s+(.*)$", x)
        if m:
            ogeler.append(f'<li><span class="arg-no">{m.group(1)}</span><span>{satir_ici(m.group(2))}</span></li>')
        elif x.startswith("S. "):
            ogeler.append(f'<li class="arg-sonuc"><span class="arg-no">Sonuç</span><span>{satir_ici(x[3:])}</span></li>')
        elif x.startswith("kaynak:"):
            kaynak = x[7:].strip()
        elif x.startswith("not:"):
            notlar.append(x[4:].strip())
    return (f'<figure class="arguman"><figcaption><span class="arg-tur">Argüman</span> {satir_ici(baslik)}</figcaption>'
            f'<ol>{"".join(ogeler)}</ol>'
            + "".join(f'<p class="arg-not">{satir_ici(n)}</p>' for n in notlar)
            + (f'<p class="arg-kaynak">{satir_ici(kaynak)}</p>' if kaynak else "") + "</figure>")


def govde(text: str, kendi=None) -> str:
    kullanilan = set()
    out = []
    for blok in re.split(r"\n\s*\n", (text or "").strip()):
        blok = blok.strip()
        if not blok:
            continue
        if blok.startswith("## "):
            out.append(f"<h2>{satir_ici(blok[3:])}</h2>")
        elif blok.startswith("::: argüman"):
            out.append(arguman_html(blok))
        else:
            out.append(f"<p>{metne_bag(satir_ici(blok), kendi, kullanilan) if kendi else satir_ici(blok)}</p>")
    return "".join(out)


def liste(v) -> list:
    if v in (None, ""):
        return []
    if isinstance(v, dict):
        return [x for w in v.values() for x in liste(w)]
    return v if isinstance(v, list) else [v]


# ---------------------------------------------------------------- fişler

def fisleri_oku() -> dict:
    fis = {}
    for tur, klasor in KLASOR.items():
        for f in sorted((CONTENT / klasor).glob("*.md")):
            s = f.read_text(encoding="utf-8")
            parca = s[4:].split("\n---\n", 1)
            h = yaml.safe_load(parca[0].removesuffix("\n---")) or {}
            h["_govde"] = parca[1].strip() if len(parca) > 1 else ""
            h["_tur"] = tur
            if h.get("durum") != "yayinda" and not TASLAK_GOSTER:
                continue
            fis[(tur, h["kimlik"])] = h
    return fis


FIS = {}
GERI = {}
COCUK = {}


def ad(tur, h) -> str:
    return h.get("terim") or h.get("ad") or h.get("baslik") or ""


def fis_url(tur, k) -> str:
    return f"{SITE_URL}/{KLASOR[tur]}/{k}/"


def bag(tur, d) -> str:
    if tur == "eser" and (tur, d) in FIS:  # eserlerin ayrı sayfası yok: varsa kendi adresine bağlanır, yoksa yalnızca ad görünür
        return eser_adi(eser_baglantisi(FIS[(tur, d)]), FIS[(tur, d)]["baslik"])
    if (tur, d) in FIS:
        return f'<a href="{fis_url(tur, d)}">{e(ad(tur, FIS[(tur, d)]))}</a>'
    if tur == "terim" and ("baslik", slugify(str(d))) in FIS:  # kendi başlık sayfası olan kavram (ör. İbadet) oraya bağlanır
        return f'<a href="{fis_url("baslik", slugify(str(d)))}">{e(d)}</a>'
    if tur == "kisi" and slugify(str(d)) in akademi_verisi():  # fişi olmayan Türkiye akademisi üyesi: akademisyen sayfası
        return f'<a href="{akademi_url(slugify(str(d)))}">{e(d)}</a>'
    if tur == "kisi" and dusunur_kimligi(d) in dusunurler():
        return f'<a href="{fis_url("kisi", dusunur_kimligi(d))}">{e(d)}</a>'
    return f'<span class="duz">{e(d)}</span>'


def bag_listesi(alan, h, ayrac=", ") -> str:
    return ayrac.join(bag(ALAN_TUR[alan], d) for d in liste(h.get(alan)))


def iliskileri_kur():
    for (tur, k), h in FIS.items():
        for alan, hedef in ALAN_TUR.items():
            for d in liste(h.get(alan)):
                if (hedef, d) in FIS and (hedef, d) != (tur, k):
                    GERI.setdefault((hedef, d), set()).add((tur, k))
        if tur == "baslik" and h.get("ust_baslik"):
            COCUK.setdefault(h["ust_baslik"], []).append(k)


def soy(k) -> set:
    out = {k}
    for c in COCUK.get(k, []):
        out |= soy(c)
    return out


def bagli_fisler(k) -> set:
    hedef = soy(k)
    return {(t, kk) for (t, kk), h in FIS.items() if t != "baslik" and set(liste(h.get("basliklar"))) & hedef}


def sayim_metni(fisler) -> str:
    parca = []
    for t, a in [("terim", "kavram"),("kisi", "kişi"), ("eser", "eser")]:
        n = sum(1 for x, _ in fisler if x == t)
        if n:
            parca.append(f"{n} {a}")
    return " · ".join(parca) if parca else "Henüz fiş yok"


def taslak_etiketi(h) -> str:
    # "Taslak" etiketi yalnızca deneme yayınında görünür; asıl sitede gösterilmez (31.10.2026)
    return '<span class="taslak">Taslak</span>' if NOINDEX and h.get("durum") != "yayinda" else ""


def yol(k) -> str:
    zincir = []
    while k and ("baslik", k) in FIS:
        zincir.append(k)
        k = FIS[("baslik", k)].get("ust_baslik")
    parcalar = [f'<a href="{SITE_URL}/basliklar/">Başlıklar</a>'] + [bag("baslik", x) for x in reversed(zincir[1:])]
    return " <span aria-hidden='true'>›</span> ".join(parcalar)


# ---------------------------------------------------------------- sayfa iskeleti

CSS = """
/* Yerleşim: bir kitap sayfası. Açık gri zemin, koyu gri yazı. Renkler logodan gelir: lâcivert (#23446e)
   ve tezhip altını (#c9a14a). Logo altını yalnızca süs çizgilerinde kullanılır; yazıda okunurluk için
   daha koyu bir altın tonu (--gold) kullanılır. Tek tema (açık). */
:root{
  /* 2 Aralık 2026 görünüm turu: grileri ayrıştırıldı (beyaz kart, bir ton koyu zemin), metin altını koyulaştırıldı.
     --gold-soft adı eski; artık altın değil, nötr panel tonudur (krem/sarı zemin kullanılmaz). */
  --ink:#22262c;--ink-soft:#5c6370;--rule:#d2d7df;--paper:#eef0f3;--panel:#e3e7ed;--card:#ffffff;
  --accent:#23446e;--accent-ink:#1d3a5f;--accent-soft:#e6ebf2;--gold:#76581a;--gold-logo:#c9a14a;--gold-soft:#e3e7ed;
  --durum:#9a4a1c;
  --display:"EB Garamond","Garamond","Georgia",serif;
  --serif:"Source Serif 4",Georgia,"Times New Roman",serif;
  --sans:"Source Sans 3","Segoe UI",system-ui,sans-serif;
  --measure:66ch;
  color-scheme:light;
}
*{box-sizing:border-box}
html{font-size:100%}  /* okurun tarayıcıda seçtiği yazı boyutu geçerli olsun (varsayılan 16px) */
body{margin:0;background:var(--paper);color:var(--ink);font-family:var(--serif);line-height:1.55;-webkit-font-smoothing:antialiased}
/* Kısa sayfalarda alt bilgi ekranın altına yaslanır */
body{min-height:100vh;min-height:100dvh;display:flex;flex-direction:column}
body>main{flex:1 0 auto}
a{color:var(--accent-ink);text-decoration-thickness:1px;text-decoration-color:color-mix(in srgb,var(--accent) 40%,transparent);text-underline-offset:3px}
a:hover{text-decoration-color:currentColor}
a:hover{color:var(--accent)}
:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
/* SAYFA GENİŞLİĞİ STANDARDI: bütün sayfalarda liste, tablo, kart ve çizimler .wrap genişliğini (ana sayfadaki gibi menünün sağ ucuna kadar)
   doldurur; yalnız düzyazı (.giris, .aciklama-kisa, .metin) okuma ölçüsünde (--measure, 52rem) kalır. Bileşenlere ayrıca max-width verilmez. */
.wrap{max-width:70rem;margin:0 auto;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
.dar{max-width:46rem}
header.site{background:var(--panel);border-top:3px solid var(--accent);border-bottom:1px solid var(--gold-logo);
  position:sticky;top:0;z-index:60;transition:transform .25s ease,box-shadow .2s ease}
html{scroll-padding-top:4.5rem}
/* aşağı inildiğinde şerit incelir: küçük logo, alt yazı gizli */
body.ust-ince header.site{box-shadow:0 2px 8px rgba(35,68,110,.08)}
body.ust-ince header.site .wrap{padding-block:.45rem .4rem}
body.ust-ince .marka-logo{width:30px;height:30px}
body.ust-ince .marka b{font-size:1.3rem}
body.ust-ince .marka small{display:none}
header.site .wrap,.marka-logo,.marka b{transition:padding .2s ease,width .2s ease,height .2s ease,font-size .2s ease}
/* telefonda aşağı inerken gizlenir, yukarı kaydırılınca geri gelir */
@media (max-width:760px){body.ust-gizli header.site{transform:translateY(-110%)}}
@media (prefers-reduced-motion:reduce){header.site,header.site .wrap,.marka-logo,.marka b{transition:none}}
header.site .wrap{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:.6rem 2rem;padding-block:.85rem .75rem}
.marka{text-decoration:none;color:var(--ink);display:flex;align-items:center;gap:.75rem}
.marka-yazi{display:flex;flex-direction:column;gap:.1rem}
.marka-logo{width:38px;height:38px;flex:none}
.marka b{font-family:var(--display);font-weight:500;font-size:1.5rem;line-height:1.05}
.marka small{order:2;font-style:italic;font-size:.86rem;color:var(--ink-soft)}
nav.ana{display:flex;flex-wrap:wrap;gap:.3rem 2rem;font-family:var(--display);font-size:1.125rem}
nav.ana a{color:var(--ink-soft);text-decoration:none;padding-block:.2rem;border-bottom:2px solid transparent}
nav.ana a:hover{color:var(--ink)}
nav.ana a[aria-current="page"]{color:var(--accent);border-bottom-color:var(--gold-logo)}
/* telefonda menü tek satır: "Ana sayfa" gizlenir (logo ve site adı zaten ana sayfaya götürür) */
@media (max-width:760px){nav.ana{flex-wrap:nowrap;gap:.3rem min(.9rem,1.6vw);font-size:min(1.04rem,3.75vw);overflow-x:auto;scrollbar-width:none;width:100%;justify-content:space-between}
  nav.ana a{padding-block:.45rem}aside.yan a{display:inline-block;padding-block:.2rem}nav.ana::-webkit-scrollbar{display:none}
  nav.ana a.m-ana{display:none}nav.ana a{white-space:nowrap}}
nav.ana a:hover{border-bottom-color:color-mix(in srgb,var(--gold-logo) 45%,transparent)}
.deneme{background:var(--gold-soft);font-style:italic;font-size:.88rem;color:var(--ink-soft)}
.deneme .wrap{padding-block:.45rem}
main{padding-block:2.2rem 3.5rem}
h1{font-family:var(--display);font-weight:500;font-size:2.15rem;line-height:1.12;margin:0 0 .6rem;text-wrap:balance}
h2{font-family:var(--display);font-weight:500;font-size:1.4rem;line-height:1.25;margin:1.7rem 0 .45rem;text-wrap:balance}
.ust-etiket{font-style:italic;font-size:.95rem;color:var(--gold);margin:0 0 .35rem}
.yol{font-style:italic;font-size:.92rem;color:var(--ink-soft);margin:0 0 .6rem}
.yol a{color:var(--ink-soft)}
.giris{font-size:1.02rem;line-height:1.5;color:var(--ink-soft);max-width:var(--measure);margin:0 0 1.5rem}
/* Günün makalesi: özün etiketi küçük üst başlık (büyük ilk harf özün ilk harfine düşer); sonda tam metne bağlantı */
.oz-etiket{font-family:var(--sans);font-size:.82rem;font-weight:600;letter-spacing:.14em;text-transform:uppercase;color:var(--gold);margin:1.6rem 0 .6rem}
.tam-metin{max-width:39.5rem;margin:1.2rem 0 .4rem;padding-top:.9rem;border-top:1px solid var(--rule);font-family:var(--sans);font-size:.95rem;
  display:flex;justify-content:space-between;align-items:baseline;gap:1rem;flex-wrap:wrap}
.tam-metin a{font-weight:600;font-family:var(--sans);font-style:normal;font-size:inherit}
.metin{max-width:64ch;font-size:1.0625rem;line-height:1.65}  /* uzun okuma: 17px, satır başına ~68 karakter */
.metin p{margin:0 0 .85rem}
i.dergi-ad{font-style:italic}
.metin h2{color:var(--ink);font-size:1.5rem;margin-top:2rem;margin-bottom:.5rem}
.metin > h2:first-child + p::first-letter,.metin > p:first-child::first-letter{font-family:var(--display);float:left;font-size:3.4em;line-height:.82;padding:.06em .1em 0 0;color:var(--gold)}
.say{font-style:italic;font-size:.9rem;color:var(--ink-soft);font-variant-numeric:oldstyle-nums}
.say.ayri{display:block;margin-top:.4rem}
.taslak{display:inline-block;font-family:var(--serif);font-style:italic;font-size:.8rem;font-weight:400;color:var(--gold);border:1px solid currentColor;padding:.02rem .45rem;border-radius:2px;margin-left:.5rem;vertical-align:.2em}
.duz{color:var(--ink)}

/* Ana sayfa */
.acilis{display:grid;grid-template-columns:minmax(0,1.4fr) minmax(0,1fr);gap:2.5rem;align-items:end;padding-bottom:1.8rem;border-bottom:1px solid var(--rule);margin-bottom:2rem}
.acilis h1{font-size:2.4rem}
.acilis p{margin:0;color:var(--ink-soft);font-size:1.08rem;max-width:var(--measure)}
.rakamlar{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:.5rem;font-family:var(--sans)}
.rakamlar a{display:flex;flex-direction:column;text-decoration:none;color:var(--ink);border-top:2px solid var(--accent);padding-top:.4rem}
.rakamlar b{font-size:1.6rem;font-weight:600;font-variant-numeric:tabular-nums;line-height:1.1}
.rakamlar span{font-size:.85rem;color:var(--ink-soft)}
.bolum-baslik{display:flex;align-items:baseline;justify-content:space-between;gap:1rem;margin:2.4rem 0 1rem}
.bolum-baslik h2{margin:0;font-size:1.4rem;font-weight:500}
.bolum-baslik a{font-family:var(--sans);font-size:.92rem}

/* Başlık haritası */
.harita{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,19rem),1fr));gap:1rem}
.anakart{min-width:0;background:var(--card);border:1px solid var(--rule);padding:1rem 1.1rem 1.05rem;display:flex;flex-direction:column;gap:.45rem}
.anakart h3{margin:0;font-family:var(--display);font-size:1.25rem;font-weight:500;line-height:1.25}
.anakart h3 a{color:var(--ink);text-decoration:none}
.anakart h3 a:hover{color:var(--accent)}
.anakart.bos h3{font-weight:500}
.anakart p{margin:0;font-size:.93rem;color:var(--ink-soft)}
/* Kart süsü: üstte altın çizgi, sağ altta logodaki kemerin silik izi; üzerine gelince hafifçe kalkar */
.anakart{border-top:3px solid var(--gold-logo);background:var(--card) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='12 10 40 44'%3E%3Cpath d='M20.5 50V31A19 19 0 0 1 32 13.5 19 19 0 0 1 43.5 31V50M15.5 50h33' fill='none' stroke='%23c9a14a' stroke-opacity='.22' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round'/%3E%3Cpath d='M31.4 23.5c2.4 4.4 6.6 7.4 6.6 13.4a6 6 0 0 1-12 0c0-3.6 1.9-6 3.9-8.1.2 2.1 1 3.5 2.3 4 .9-3 .3-6.4-.8-9.3z' fill='%23c9a14a' fill-opacity='.14'/%3E%3C/svg%3E") no-repeat right .9rem bottom .8rem/2.6rem auto;transition:transform .18s ease,box-shadow .18s ease,border-color .18s ease}
.anakart:hover{transform:translateY(-2px);border-top-color:var(--accent);box-shadow:0 16px 30px -22px rgba(20,30,50,.5)}
.anakart .ilgili{padding-right:2.8rem}
@media (prefers-reduced-motion:reduce){.anakart{transition:none}.anakart:hover{transform:none}}
.olcu{height:4px;background:var(--panel)}
.olcu span{display:block;height:100%;background:var(--accent)}
.altlar{list-style:none;padding:0;margin:.15rem 0 0;display:flex;flex-wrap:wrap;gap:.35rem}
.altlar li{font-family:var(--serif);font-size:.82rem;padding:.08rem .55rem;border:1px solid var(--rule);background:var(--paper)}
.altlar li.dolu{border-color:var(--accent);background:var(--accent-soft)}
.altlar li.plan .duz{color:var(--ink-soft)}
.ilgili{font-style:italic;font-size:.88rem;color:var(--ink-soft)}
/* Argüman kutuları (fiş metinlerinde) */
.arguman{margin:1.5rem 0 1.7rem;background:var(--card);border:1px solid var(--rule);border-left:3px solid var(--gold-logo);border-radius:10px;padding:.95rem 1.2rem 1rem;max-width:var(--measure)}
.arguman figcaption{font-family:var(--display);font-size:1.3rem;color:var(--ink);margin-bottom:.55rem;line-height:1.3}
.arg-tur{display:inline-block;font-family:var(--sans);font-size:.7rem;letter-spacing:.06em;text-transform:uppercase;color:var(--gold);border:1px solid var(--gold-logo);border-radius:999px;padding:.08rem .5rem;margin-right:.45rem;vertical-align:.18em}
.arguman ol{list-style:none;margin:0;padding:0}
.arguman li{display:grid;grid-template-columns:3.1rem 1fr;gap:.5rem;padding:.32rem 0;border-top:1px dashed var(--rule);font-size:.97rem;line-height:1.45}
.arguman li:first-child{border-top:0}
.arg-no{font-family:var(--sans);font-size:.85rem;font-weight:600;color:var(--accent);text-align:right;padding-top:.1rem}
.arguman li.arg-sonuc{border-top:1px solid var(--accent);margin-top:.15rem;padding-top:.45rem;font-weight:500}
.arguman li.arg-sonuc .arg-no{color:var(--gold);font-size:.78rem;text-transform:uppercase;letter-spacing:.04em}
.arg-not{margin:.6rem 0 0;font-size:.9rem;color:var(--ink-soft)}
.arg-kaynak{margin:.5rem 0 0;font-size:.84rem;font-style:italic;color:var(--ink-soft)}
@media (max-width:520px){.arguman{padding:.8rem .85rem}.arguman li{grid-template-columns:2.9rem 1fr;gap:.4rem}.arguman li.arg-sonuc .arg-no{font-size:.7rem}}

/* Listeler */
.liste{list-style:none;margin:0;padding:0;border-top:1px solid var(--rule)}
.liste li{padding:.75rem 0;border-bottom:1px solid var(--rule);display:grid;grid-template-columns:minmax(0,15rem) minmax(0,1fr);gap:.2rem 1.5rem}
.liste .ad{font-weight:600}
.liste .alt-ad{display:block;font-weight:400;font-style:italic;color:var(--ink-soft);font-size:.92rem}
.liste .ad a{font-family:var(--display);font-size:1.1rem;font-weight:500}
.liste .aciklama{color:var(--ink-soft);font-size:.96rem}
.harf{font-family:var(--display);color:var(--gold);font-size:1.4rem;margin:1.8rem 0 .2rem}
.makale{padding:1.3rem 0;border-bottom:1px solid var(--rule);display:grid;grid-template-columns:7.5rem minmax(0,1fr);gap:0 1.5rem}
.makale time{color:var(--gold);font-style:italic;font-size:.92rem;padding-top:.35rem}
.makale h3{margin:0;font-family:var(--display);font-size:1.25rem;font-weight:500;line-height:1.3}
.makale h3 a{color:var(--ink);text-decoration:none}
.makale h3 a:hover{color:var(--accent)}
.makale .orij{margin:.25rem 0 0;color:var(--ink-soft);font-style:italic;font-size:.94rem}
.makale .kunye{margin:.3rem 0 0;color:var(--ink-soft);font-size:.92rem}
.makale .ozet{margin:.6rem 0 0;max-width:var(--measure)}

/* Fiş sayfası */
.fis-duzen{display:grid;grid-template-columns:minmax(0,1fr) 18rem;gap:2.6rem;align-items:start}
.kart{background:var(--card);border:1px solid var(--rule);box-shadow:0 1px 0 var(--rule),0 12px 30px -24px rgba(20,30,50,.35);padding:1.6rem 1.8rem 1.3rem;min-width:0}
.kart .alt-ad{margin:-.2rem 0 1rem;color:var(--ink-soft);font-style:italic;font-size:1.05rem}
.kart .kisa{font-weight:500;font-size:1.05rem;max-width:var(--measure)}
.klasik{background:var(--card);border-left:3px solid var(--gold-logo);padding:.85rem 1.05rem;margin:1.2rem 0;max-width:var(--measure);font-size:.96rem}
.klasik .bas{font-style:italic;margin:0 0 .4rem}
.klasik p{margin:0}
.klasik.bos{background:transparent;border:1px dashed var(--rule);min-height:3.6rem}
dl.kunye{margin:1.3rem 0 0;display:grid;gap:.45rem;font-size:.95rem;padding-top:1rem;border-top:1px solid var(--rule)}
dl.kunye div{display:grid;grid-template-columns:9.5rem minmax(0,1fr);gap:1rem}
dl.kunye dt{color:var(--ink-soft);font-style:italic;font-size:.92rem;padding-top:.05rem}
dl.kunye dd{margin:0;min-width:0}
.imza{font-style:italic;font-size:.88rem;color:var(--ink-soft);margin:1.3rem 0 0;text-align:right}
aside.yan{background:transparent;padding:.2rem 0 .2rem 1.3rem;font-size:.95rem;border-left:1px solid var(--gold);position:sticky;top:calc(env(safe-area-inset-top,0px) + 1rem)}
aside.yan h2{font-family:var(--display);font-style:italic;font-size:1.15rem;color:var(--gold);margin:0 0 .35rem;font-weight:500}
aside.yan ul{list-style:none;margin:0 0 1.1rem;padding:0;display:grid;gap:.3rem}
aside.yan ul:last-child{margin-bottom:0}
aside.yan .tur-k{font-style:italic;font-size:.82rem;color:var(--ink-soft);margin-right:.35rem}
.kutu{background:var(--card);border:1px solid var(--rule);padding:.9rem 1.1rem;margin:1.2rem 0;font-size:.95rem;max-width:var(--measure)}
.kutu dl{margin:0;display:grid;grid-template-columns:auto 1fr;gap:.25rem 1rem}
.kutu dt{color:var(--ink-soft)}.kutu dd{margin:0}
.etiketler{margin-top:1.4rem;font-family:var(--sans);font-size:.88rem;color:var(--ink-soft);display:flex;flex-wrap:wrap;gap:.3rem .9rem}
/* Eserler sayfası */
.tur-secici{display:flex;flex-wrap:wrap;gap:.4rem;margin:0 0 1.6rem}
.tur-secici button{font-family:var(--sans);font-size:.86rem;padding:.3rem .75rem;border:1px solid #c8cdd5;background:#fff;color:var(--ink);cursor:pointer;border-radius:4px}
.tur-secici button[aria-pressed="true"]{background:var(--accent);color:#fff;border-color:var(--accent)}
.tur-secici button[aria-pressed="true"] .say{color:inherit;opacity:.75}
.tez-sec button{font-family:var(--sans);font-size:.82rem;padding:.25rem .7rem;border-radius:6px}
.tez-sec{margin-bottom:.5rem}
@media(max-width:640px){.tez-sec{flex-wrap:nowrap;gap:.3rem}.tez-sec button{font-size:.78rem;padding:.25rem .5rem;white-space:nowrap}.tez-sec .say{font-size:.78rem}}
.baslik-gezinti ul{list-style:none;margin:0 0 1rem;padding:0;display:flex;flex-wrap:wrap;gap:.4rem}
.baslik-gezinti li{font-family:var(--sans);font-size:.86rem;padding:.15rem .55rem;border:1px solid var(--rule);background:#fff;border-radius:3px}
.baslik-gezinti li.dolu{border-color:var(--accent);background:var(--accent-soft)}
.baslik-gezinti li.plan{color:var(--ink-soft)}
.baslik-gezinti a{text-decoration:none;color:var(--ink)}
.eser-bolum{border-top:1px solid var(--gold-logo);padding-top:.4rem;margin-top:2rem;scroll-margin-top:1rem}
.eser-bolum h2{margin:.3rem 0 .6rem;font-size:1.4rem;font-weight:500;display:flex;align-items:baseline;gap:.7rem}
.eser-bolum h2 a,.eser-bolum h3 a{color:var(--ink);text-decoration:none}
.eser-bolum h3{font-family:var(--display);font-style:italic;font-size:1.15rem;color:var(--gold);margin:1.2rem 0 .3rem;font-weight:500}
.eser-bolum h3 a{color:var(--accent-ink)}
.aciklama-kisa{font-family:var(--sans);font-size:.84rem;line-height:1.5;color:var(--ink-soft);margin:0 0 .8rem;max-width:52rem}
/* açıklama notları gövde metninden ayrılsın: farklı yazı ailesi, küçük punto ve başta bilgi işareti */
/* not işareti: logonun renklerinde (lâcivert zemin, altın ünlem) küçük bir yuvarlak */
details.acik-not{margin:0 0 .8rem;max-width:52rem}
details.acik-not summary{cursor:pointer;list-style:none;font-family:var(--sans);font-size:.84rem;color:var(--accent);display:inline-flex;align-items:center}
details.acik-not summary::-webkit-details-marker{display:none}
details.acik-not summary::before{content:"!";display:inline-block;width:1.25em;height:1.25em;line-height:1.25em;margin-right:.5em;border-radius:50%;background:var(--accent);color:var(--gold-logo);font-family:var(--display);font-weight:500;text-align:center;font-size:.92em}
details.acik-not summary::after{content:"";width:.4rem;height:.4rem;margin-left:.55rem;border-right:1.5px solid currentColor;border-bottom:1.5px solid currentColor;transform:translateY(-.1rem) rotate(45deg)}
details.acik-not[open] summary::after{transform:translateY(.1rem) rotate(-135deg)}
details.acik-not .aciklama-kisa{margin:.6rem 0 0}
details.yp-acik{margin:.7rem 0 .4rem}
.yp-suz{display:flex;align-items:center;gap:.8rem;flex-wrap:wrap;margin:.2rem 0 .5rem;padding:.4rem .7rem;background:color-mix(in srgb,var(--gold-logo) 16%,var(--card));border-radius:6px;font-family:var(--sans);font-size:.84rem}
.yp-suz[hidden]{display:none}
.yp-suz button{background:none;border:0;color:var(--accent);cursor:pointer;font:inherit;text-decoration:underline;padding:0}
.kisi-kb [data-i]{cursor:pointer}
.kisi-kb [data-i]:hover,.kisi-kb [data-i]:focus-visible{opacity:.72;outline:none}
.kisi-kb text[data-i]{text-decoration:underline;text-decoration-color:#c9ced6;text-underline-offset:2px}
.kisi-ag [data-b]{transition:opacity .15s}
.kisi-ag.sol [data-b]{opacity:.14}
.kisi-ag.sol [data-b].ac{opacity:1}
.kisi-kb .kb-alt{display:none}
details.acik-not .aciklama-kisa::before{content:none}
.aciklama-kisa::before{content:"!";display:inline-block;width:1.25em;height:1.25em;line-height:1.25em;margin-right:.45em;
  border-radius:50%;background:var(--accent);color:var(--gold-logo);font-family:var(--display);font-weight:500;font-style:normal;
  font-size:.92em;text-align:center;vertical-align:.08em}
.sekmeler{margin-top:.4rem}
.sekmeler button{font-size:1rem;padding:.45rem 1.1rem}
@media(max-width:640px){.sekmeler{flex-wrap:nowrap;gap:.3rem}.sekmeler button{font-size:.82rem;padding:.35rem .5rem;white-space:nowrap}.sekmeler .say{font-size:.78rem}}
.sekme-bolum{margin-top:1rem}
.eser-sekme{border-top:0;margin-top:.6rem;padding-top:0}
.eser-sekme h2.sekme-ad{display:none}
.m-arac{display:flex;flex-wrap:wrap;align-items:center;gap:.5rem 1rem;margin:.6rem 0 .9rem}
.m-arac .k-ara{margin:0}
.m-sec select{font:inherit;font-family:var(--sans);font-size:.9rem;color:var(--ink);background:#fff;border:1px solid #c8cdd5;border-radius:4px;padding:.42rem .7rem;max-width:18rem}
table.makaleler td.m-yazar{width:15%;font-size:.92rem}
table.makaleler td.m-makale a{color:var(--ink);text-decoration:none;font-weight:500}
table.makaleler td.m-makale a:hover{color:var(--accent);text-decoration:underline}
table.makaleler td.m-yil{white-space:nowrap;font-variant-numeric:tabular-nums}
table.makaleler td.m-konu{width:20%;font-size:.88rem;font-style:italic}
.m-dergi{display:block;font-size:.86rem;font-style:italic;color:var(--ink-soft);margin-top:.15rem}
.m-kaynak{display:inline-block;font-size:.7rem;letter-spacing:.03em;color:var(--accent);border:1px solid currentColor;border-radius:6px;padding:0 .35rem;margin-left:.35rem;vertical-align:.1em;opacity:.8}
.m-tur{display:inline-block;font-size:.75rem;font-style:italic;color:var(--gold);border:1px solid currentColor;border-radius:6px;padding:0 .4rem;margin-left:.35rem;vertical-align:.1em}
table.kisiler tbody tr:target{background:var(--accent-soft)}
.k-makale{font-size:.85rem;white-space:nowrap}
.tr-makaleler{margin-top:2rem}
.tr-makaleler .m-liste{list-style:none;padding:0;margin:.4rem 0 .6rem;max-width:var(--measure)}
.tr-makaleler .m-liste li{padding:.45rem 0;border-bottom:1px solid var(--rule)}
.tr-makaleler .m-liste a{color:var(--ink);text-decoration:none}
.tr-makaleler .m-liste a:hover{color:var(--accent);text-decoration:underline}
.tr-makaleler h3{font-family:var(--display);font-style:italic;font-weight:500;color:var(--gold);font-size:1.1rem;margin:1.2rem 0 .2rem}
.m-hepsi{margin:.3rem 0 0;font-size:.95rem}
ul.bk-oku{list-style:none;margin:0 0 1rem;padding:0;font-size:.98rem}
.bk-oku li{padding:.45rem 0;border-bottom:1px solid var(--rule)}
.bk-oku .eser-ad{font-style:italic;font-weight:400}
.metin > p.giris:first-child::first-letter{float:none;font-family:inherit;font-size:inherit;line-height:inherit;padding:0;color:inherit}  /* tek cümlelik tanımda büyük ilk harf kullanılmaz */
.bk-ic{clear:both}
/* Eserler sayfası: açılır yazar listesi, konu kutusuyla aynı görünümde */
.yz-kutu{margin:0 0 .4rem}
.yz-kutu summary{position:relative;max-width:26rem;list-style:none;cursor:pointer;font-family:var(--sans);font-size:.92rem;line-height:1.5;color:var(--ink);background:#fff;border:1px solid #c8cdd5;border-radius:4px;padding:.5rem 2.4rem .5rem .75rem}
.yz-kutu summary::-webkit-details-marker{display:none}
.yz-kutu summary::after{content:"";position:absolute;right:.9rem;top:50%;width:.4rem;height:.4rem;border-right:1.5px solid var(--ink-soft);border-bottom:1.5px solid var(--ink-soft);transform:translateY(-70%) rotate(45deg)}
.yz-kutu[open] summary::after{transform:translateY(-20%) rotate(-135deg)}
.yz-kutu .yz-liste{margin:.6rem 0 1rem}
/* Başlık sayfası: giriş paragrafları ve İçindekiler (1. / a. düzeni) */
.bk-giris{margin-bottom:1.4rem}
.metin .bk-ic{margin:1.4rem 0 2rem}
.metin .bk-ic h2{margin-top:0;scroll-margin-top:6rem}
.bk-ic ol{margin:0;padding-left:1.5rem;line-height:1.5}
.bk-ic li{padding:.14rem 0}
.bk-ic li::marker{color:var(--gold);font-variant-numeric:tabular-nums}
.bk-ic ol ol{list-style:lower-alpha;color:var(--ink-soft);font-size:.96em}
.metin h2[id]{scroll-margin-top:6rem}
.m-yil-tel{display:none}
/* Akademisyen sayfasının künyesi: kartvizit */
.kartvizit{position:relative;display:flex;gap:1.4rem;align-items:flex-start;width:fit-content;max-width:100%;margin:.4rem 0 1.3rem;
  padding:1.5rem 1.7rem 1.3rem;background:#fff;border:1px solid var(--accent);border-radius:14px;
  box-shadow:6px 6px 0 color-mix(in srgb,var(--gold-logo) 55%,transparent),0 18px 34px -24px rgba(20,30,50,.45)}
.kv-monogram{flex:none;width:4.2rem;height:4.2rem;border-radius:50%;background:var(--accent);color:var(--gold-logo);
  display:flex;align-items:center;justify-content:center;font-family:var(--display);font-size:1.6rem;letter-spacing:.04em}
.kv-govde{min-width:0}
.kv-resim{width:7.4rem;height:4.2rem;border-radius:10px;background:var(--accent-soft);border:1px solid var(--rule);overflow:hidden;padding:.2rem}
.kv-resim svg{width:100%;height:100%;display:block}
.kv-baslik{width:40rem}
.akademi-metin .kartvizit{width:100%;margin-top:0}
.kv-baslik h1{font-size:1.9rem}
.kv-unvan{margin:0;font-style:italic;font-size:.92rem;color:var(--gold)}
.kartvizit h1{margin:.1rem 0 .45rem;font-size:2rem;line-height:1.15;padding-right:2.6rem}  /* uzun adlar logonun altına girmesin */
.kv-kurum{margin:0;font-size:.98rem;color:var(--ink-soft);line-height:1.5}
.kv-bag{margin:.9rem 0 0;padding-top:.7rem;border-top:1px solid var(--gold-logo);display:flex;flex-wrap:wrap;gap:.3rem 1.4rem;font-style:italic;font-size:.92rem}
.kv-bag a{white-space:nowrap}
.kv-logo{position:absolute;top:1rem;right:1.7rem;width:34px;height:34px;border-radius:8px;opacity:.9}  /* sağ kenarı içerikle (ORCID satırı) aynı hizada */
.kv-nokta{display:none}
/* kartvizit süsü: ince daire çizgileri, altın halkalı monogram, köşede yuvarlak bayrak, yuvarlak bağlantı simgeleri */
.kartvizit{background:linear-gradient(135deg,#fff 0%,#f4f7fb 100%)}
.kartvizit::after{content:"";position:absolute;inset:0;border-radius:inherit;pointer-events:none;
  background:repeating-radial-gradient(circle at 100% 0,transparent 0 12px,rgba(35,68,110,.04) 12px 13px)}
.kartvizit .kv-monogram{box-shadow:0 0 0 3px #fff,0 0 0 4.5px var(--gold-logo)}
.kv-bayrak{position:absolute;left:-.6rem;top:-.6rem;width:2.1rem;height:2.1rem;border-radius:50%;overflow:hidden;
  border:2px solid #fff;box-shadow:0 2px 6px rgba(20,30,50,.35);background:#e30a17;z-index:2}
.kv-bayrak svg{width:100%;height:100%;display:block}
.kv-ikonlar{margin:.9rem 0 0;padding-top:.75rem;border-top:1px solid var(--gold-logo);display:flex;flex-wrap:wrap;gap:.5rem}
.kv-ikonlar a.kv-ikon{width:2.2rem;height:2.2rem;border-radius:50%;border:1px solid var(--accent);background:#fff;color:var(--accent);
  display:inline-flex;align-items:center;justify-content:center;font-family:var(--sans);font-weight:600;font-style:normal;font-size:.75rem;
  letter-spacing:-.01em;text-decoration:none;box-shadow:0 1px 2px rgba(20,30,50,.12);transition:background .15s,color .15s,transform .15s}
.kv-ikonlar a.kv-ikon:hover{background:var(--accent);color:var(--gold-logo);transform:translateY(-1px)}
/* marka renkli yuvarlak bağlantı simgeleri */
.kv-ikonlar a.kv-ikon{border:0;color:#fff;box-shadow:0 1px 2px rgba(20,30,50,.25)}
.kv-ikonlar a.kv-ikon:hover{color:#fff;filter:brightness(1.1);transform:translateY(-1px)}
.kv-i-orcid{background:#a6ce39!important}.kv-i-yok{background:#c8102e!important;font-size:.62rem!important}
.kv-i-avesis{background:#1f5f99!important}.kv-i-trdizin{background:#222!important}
.kv-i-publons{background:#336699!important}.kv-i-scholar{background:#4285f4!important;font-family:Georgia,serif!important;font-size:.95rem!important}
.kv-i-researchgate{background:#00ccbb!important}.kv-i-academia{background:#2b2b2b!important;font-family:Georgia,serif!important;font-size:.95rem!important}
.kv-i-dergipark{background:#1a5c8a!important}.kv-i-linkedin{background:#0a66c2!important}
.kv-i-youtube{background:#ff0000!important}.kv-i-x{background:#000!important}.kv-i-web{background:var(--accent)!important}
.kv-ikon svg{width:1.1rem;height:1.1rem;fill:currentColor}
/* kişi kartı: solda lacivert bant (altın ay-yıldız, monogram), ortalı metin, sağ üstte logo */
.kartvizit.kv-kisi{padding:0;gap:0;align-items:stretch;overflow:hidden;background:#fff}
.kv-kisi::after{display:none}
.kv-bant{flex:none;width:7.6rem;background:var(--accent);display:flex;align-items:center;justify-content:center;position:relative;padding:1rem 0}
.kv-kisi .kv-monogram{width:4.4rem;height:4.4rem;background:transparent;border:2px solid var(--gold-logo);color:var(--gold-logo);box-shadow:none;align-self:center}
.kv-kisi .kv-bayrak{position:absolute;left:.7rem;top:.65rem;width:2rem;height:1.7rem;border:0;border-radius:0;background:none;box-shadow:none;overflow:visible}
.kv-kisi .kv-govde{flex:1;min-width:0;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:1.4rem 3.6rem 1.3rem}
.kv-kisi h1{padding-right:0;margin:0 0 .2rem}
.kv-kisi .kv-unvan{font-style:normal;color:var(--gold);letter-spacing:.02em;font-size:.98rem;margin:0 0 .35rem}
.kv-kisi .kv-ikonlar{justify-content:center;border-top:0;padding-top:.85rem;margin-top:.8rem;
  background:linear-gradient(var(--gold-logo),var(--gold-logo)) top center/55% 1px no-repeat}
.kv-kisi .kv-logo{top:.8rem;right:.9rem}
.kv-ikon svg[fill="none"]{fill:none}
.kartvizit .kv-monogram{align-self:center}
.kartvizit h1{margin:0 0 .15rem}
.kartvizit .kv-unvan{margin:0 0 .35rem}
@media (max-width:560px){
  .kartvizit{flex-direction:row;align-items:flex-start;gap:.8rem;padding:.8rem .9rem;margin:.3rem 0 1rem;box-shadow:3px 3px 0 color-mix(in srgb,var(--gold-logo) 55%,transparent)}
  .kv-monogram{width:2.8rem;height:2.8rem;font-size:1.05rem}
  .kv-resim{width:4.6rem;height:2.8rem;padding:.15rem}
  .kartvizit h1,.kv-baslik h1{font-size:1.3rem;padding-right:2rem;margin:.05rem 0 .2rem}
  .kv-unvan{font-size:.8rem;padding-right:2rem}.kv-logo{top:.6rem;right:.7rem;width:26px;height:26px}
  .kv-kurum{font-size:.76rem;line-height:1.4}.kv-br{display:none}.kv-nokta{display:inline}
  .kv-bag{margin:.45rem 0 0;padding-top:.4rem;gap:.15rem 1rem;font-size:.78rem}
  .kartvizit.kv-kisi{padding:0}
  .kv-bant{width:4.2rem;padding:.6rem 0}
  .kv-kisi .kv-monogram{width:2.7rem;height:2.7rem;font-size:1rem;border-width:1.5px}
  .kv-kisi .kv-bayrak{left:.4rem;top:.4rem;width:1.3rem;height:1.1rem}
  .kv-kisi .kv-govde{padding:.8rem 2.2rem .8rem 2.2rem}
  .kv-kisi h1{font-size:1.25rem;padding-right:0}.kv-kisi .kv-unvan{font-size:.82rem;padding-right:0;margin-bottom:.2rem}
  .kv-kisi .kv-logo{top:.5rem;right:.55rem;width:24px;height:24px}
  .kv-kisi .kv-ikonlar{margin-top:.5rem;padding-top:.55rem}
  .kartvizit{padding:.9rem 1rem .9rem 1.1rem}
  .kartvizit h1,.kv-baslik h1{margin:0 0 .1rem}
  .kartvizit .kv-unvan{margin:0 0 .25rem;padding-right:0}
  .kv-ikonlar{margin:.8rem 0 0;padding-top:.7rem;gap:.45rem}
  .kv-ikonlar a.kv-ikon{width:1.9rem;height:1.9rem;font-size:.75rem}.kv-ikon svg{width:.95rem;height:.95rem}}
/* Kişi künyesi (kv2): beyaz kart, ince altın çerçeve, solda ad ve kurum, sağda lacivert madalya, madalyanın çevresinde yarım halkalar */
.kv2{position:relative;display:flex;align-items:center;justify-content:space-between;gap:1.5rem;margin:.4rem 0 1.3rem;padding:1.5rem 2rem 1.4rem 2.2rem;
  background:#fff;border:1px solid var(--gold-logo);border-radius:18px;box-shadow:0 18px 34px -26px rgba(20,30,50,.5);overflow:hidden}
.kv2::before{content:"";position:absolute;right:-7.6rem;top:50%;width:26rem;height:26rem;transform:translateY(-50%);border-radius:50%;pointer-events:none;
  background:repeating-radial-gradient(circle,transparent 0 1rem,rgba(201,162,75,.32) 1rem calc(1rem + 1px));
  -webkit-mask-image:radial-gradient(circle,transparent 0 4.4rem,#000 4.8rem,transparent 10.5rem);mask-image:radial-gradient(circle,transparent 0 4.4rem,#000 4.8rem,transparent 10.5rem)}
.kv2-metin{position:relative;z-index:1;min-width:0;flex:1}
.kv2-etiket{display:flex;align-items:center;gap:.6rem;margin:0 0 .45rem;font:600 .75rem var(--sans);letter-spacing:.16em;color:var(--gold)}
.kv2-etiket::after{content:"";flex:0 1 12rem;height:1px;background:linear-gradient(90deg,var(--gold-logo),transparent)}
.kv2-ay svg{width:1.3rem;height:1.1rem;display:block}
.kv2-ay svg circle:nth-child(2){fill:#fff!important}
.kv2 h1{margin:0;padding:0;font-size:2.6rem;line-height:1.08;font-weight:500;letter-spacing:-.01em}
.kv2-unvan{margin:.25rem 0 .95rem;font-style:italic;font-size:1.3rem;color:var(--ink-soft)}
.kv2-kurum{margin:0;padding-left:.9rem;border-left:3px solid var(--gold-logo);font-size:1.05rem;line-height:1.55;color:var(--ink)}
.kv2-kurum span{display:block}
.kv2-bag{display:flex;flex-wrap:wrap;align-items:center;gap:.6rem .6rem;margin:1.1rem 0 0;padding:.95rem 0 0 .9rem;background:linear-gradient(90deg,var(--gold-logo),rgba(201,162,75,.12)) top/100% 1px no-repeat}
.kv2-ik{display:inline-flex;align-items:center;padding:0 .2rem;border:0;text-decoration:none;color:var(--ink)}
/* bağlantı simgeleri: çerçevesiz, tek renk (sitenin altını) */
.kv2-ik b{display:inline-flex;align-items:center;justify-content:center;min-width:0;height:2.2rem;color:var(--gold-logo);font:700 .85rem var(--sans);font-style:normal;letter-spacing:0;
  background:none!important;border:0!important;border-radius:0!important;box-shadow:none!important;transition:transform .15s,filter .15s}
.kv2-ik:hover b,.kv2-ik:focus-visible b{transform:translateY(-2px);filter:brightness(.88)}
.kv2-ik b svg{width:1.4rem;height:1.4rem}
.kv2-ik b img{display:block;width:auto;height:1.4rem}
.kv2-ik b.kv-i-yok img{height:1.05rem}
.kv2-ik b.kv-i-avesis img{height:1.45rem}
.kv2-ik b.kv-i-orcid img{height:1.4rem}
.kv2-ik b.kv-i-dergipark{font:700 1.15rem "Times New Roman",Times,serif;letter-spacing:.01em}
.kv2-ik b.kv-i-web svg{width:1.3rem;height:1.3rem;margin-left:-.1rem}  /* küre diğer simgelerden büyük görünmesin, görünen boşluk eşit kalsın */.kv2-madalya{position:relative;z-index:1;flex:none;display:flex;align-items:center;justify-content:center;width:6.8rem;height:6.8rem;margin-right:.4rem;border-radius:50%;
  background:var(--accent);color:var(--gold-logo);font-family:var(--display);font-size:2.4rem;letter-spacing:.02em;box-shadow:0 0 0 4px #fff,0 0 0 6px var(--gold-logo),0 12px 22px -12px rgba(20,30,50,.6)}
.kv2-madalya{overflow:hidden}
.kv2-madalya img{display:block;width:100%;height:100%;object-fit:cover;border-radius:50%}
/* Kartın üst boşluğu (AKADEMİSYEN yazısına) ile alt boşluğu (simgelere) eşitlenir; kazanılan yer iç aralıklara dağıtılır */
.kv2 .kv2-metin{display:flex;flex-direction:column;min-height:15.6rem}
.kv2 .kv2-etiket{margin-bottom:.6rem}
.kv2 .kv2-metin h1{margin-top:auto}
.kv2 .kv2-unvan{margin-top:0;margin-bottom:auto}
.kv2 .kv2-kurum{margin-bottom:.75rem}
.kv2 .kv2-bag{margin-top:0;margin-bottom:0;padding-top:.6rem}
@media (min-width:641px){.kv2{padding-bottom:1.3rem}}
@media (max-width:640px){
  .kv2{gap:.7rem;padding:1rem 1rem .9rem 1.1rem;border-radius:14px;align-items:flex-start;margin:.3rem 0 1rem}
  .kv2::before{right:-7.1rem;top:-7.1rem;transform:none;width:20rem;height:20rem;-webkit-mask-image:radial-gradient(circle,transparent 0 2rem,#000 2.5rem,transparent 7.5rem);mask-image:radial-gradient(circle,transparent 0 2rem,#000 2.5rem,transparent 7.5rem)}
  .kv2-etiket{font-size:.75rem;letter-spacing:.14em;margin-bottom:.3rem}.kv2-ay svg{width:1.1rem;height:.95rem}
  .kv2 h1{font-size:1.6rem}
  .kv2 .kv2-metin{min-height:10.9rem}
  .kv2-unvan{font-size:1rem;margin:.15rem 0 .55rem}
  .kv2-kurum{font-size:.8rem;line-height:1.4;padding-left:.6rem;border-left-width:2px}
  .kv2-kurum span{display:inline}.kv2-kurum span+span::before{content:" · "}
  .kv2-bag{margin-top:.7rem;padding:.65rem 1.6rem 0 .52rem}
  .kv2-bag{gap:.5rem .4rem}.kv2-ik b.kv-i-web svg{width:1.1rem;height:1.1rem;margin-left:-.16rem}.kv2-ik b{min-width:0;height:1.6rem;font-size:.75rem}.kv2-ik b svg{width:1.2rem;height:1.2rem}
  .kv2-ik b img{height:1.2rem}.kv2-ik b.kv-i-yok img{height:.9rem}.kv2-ik b.kv-i-avesis img{height:1.25rem}.kv2-ik b.kv-i-orcid img{height:1.2rem}
  .kv2-madalya{width:3.4rem;height:3.4rem;font-size:1.2rem;margin:.2rem .2rem 0 0;box-shadow:0 0 0 2px #fff,0 0 0 3px var(--gold-logo)}}
.akademi-not{margin-top:1.6rem;font-size:.8rem}
.guncel .gn-ay{font-family:var(--sans);font-size:.95rem;color:var(--ink-soft);font-weight:400;margin-left:.5rem}
.gn-izgara{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.6fr);gap:1.4rem;align-items:stretch}
.gn-kart{background:var(--card);border:1px solid var(--rule);box-shadow:0 1px 0 var(--rule),0 14px 30px -22px rgba(20,30,50,.4);border-top:3px solid var(--accent);border-radius:4px;padding:1rem 1.15rem 1.1rem;display:flex;flex-direction:column}
.gn-kart.gn-tebrik{border-top-color:var(--gold-logo)}
.gn-kart h3{font-family:var(--display);font-weight:500;font-size:1.25rem;margin:0 0 .6rem}
.gn-liste{list-style:none;margin:0;padding:0}
.gn-liste li{padding:.5rem 0;border-top:1px solid var(--rule);line-height:1.35}
.gn-liste li:first-child{border-top:0;padding-top:0}
.gn-liste a{font-family:var(--display);font-size:1.125rem}
.gn-alt,.gn-konu{display:block;font-family:var(--sans);font-size:.8rem;color:var(--ink-soft);margin-top:.15rem}
.gn-alt a{font-family:inherit;font-size:inherit}  /* künyedeki yazar bağlantıları başlık boyutunda olmasın */
.gn-konu{color:var(--gold)}
.gn-tur{display:inline-block;font-family:var(--sans);font-size:.75rem;letter-spacing:.04em;text-transform:uppercase;color:var(--gold);margin-right:.5rem}
.gn-bos{font-style:italic;color:var(--ink-soft);margin:.2rem 0 .6rem}
.gn-not{margin:.8rem 0 0}
.gn-tebrik-soz{font-family:var(--display);font-style:italic;font-size:1.08rem;line-height:1.4;color:var(--gold);text-align:center;
  margin:.1rem 0 .9rem;padding:.55rem .6rem;border-top:1px solid var(--gold-logo);border-bottom:1px solid var(--gold-logo)}
.gn-tebrik-soz span span{font-style:normal}
.gn-liste li.gn-tb{display:flex;align-items:center;justify-content:space-between;gap:.7rem}
.kutla{flex:none;display:inline-flex;align-items:center;gap:.3rem;font-family:var(--sans);font-size:.78rem;line-height:1;
  padding:.32rem .6rem;border:1px solid var(--gold-logo);border-radius:4px;background:transparent;color:var(--accent-ink);cursor:pointer}
.kutla:hover{background:color-mix(in srgb,var(--gold-logo) 14%,transparent)}
.kutla .k-sayi{font-weight:700}
.kutla.kutlandi{background:var(--accent);border-color:var(--accent);color:#fff;cursor:default}
.kutla.kutlandi .k-sayi{color:var(--gold-logo)}
.gn-hepsi{font-family:var(--sans);font-size:.88rem;margin:auto 0 0;padding-top:.6rem}
.gn-yollar{display:flex;flex-wrap:wrap;gap:.5rem 1.8rem;justify-content:center;font-family:var(--display);font-size:1.15rem;margin:2.2rem 0 1rem}
@media (min-width:901px){.gn-izgara .gn-tebrik-soz{display:grid;align-items:center;min-height:calc(2.8em + 1.1rem + 2px);box-sizing:border-box}}
@media (max-width:900px){.gn-izgara{grid-template-columns:1fr}}
.onceki-gunler{list-style:none;margin:.4rem 0 0;padding:0}
.onceki-gunler li{display:grid;grid-template-columns:7.5rem minmax(0,1fr);column-gap:1rem;padding:.55rem 0;border-top:1px solid var(--rule)}
.onceki-gunler li:first-child{border-top:0}
.onceki-gunler .og-tarih{font-family:var(--sans);font-size:.82rem;color:var(--gold);padding-top:.15rem}
.onceki-gunler a{font-family:var(--display);font-size:1.15rem;line-height:1.3}
.onceki-gunler .og-yazar{grid-column:2;font-size:.85rem;color:var(--ink-soft)}
.og-hepsi{margin:.6rem 0 0;font-style:italic}
@media (max-width:560px){.onceki-gunler li{grid-template-columns:1fr}.onceki-gunler .og-yazar{grid-column:1}}
.akademi-metin{max-width:none}  /* yayın paneli yan sütuna kadar uzanır */
.akademi-metin .yayin-panel{margin-top:0}
.aciklama-kisa.akademi-not{max-width:none;margin:1rem 0 0}  /* sayfa genişliğinde, yan sütunun altına da uzanır */
/* kişi sayfası yayın paneli: kartvizitten daha sakin bir kart */
.yayin-panel{background:var(--card);border:1px solid color-mix(in srgb,var(--gold-logo) 35%,var(--rule));border-radius:10px;
  box-shadow:0 2px 10px rgba(35,68,110,.06);padding:1rem 1.2rem 1.1rem;margin-top:1.4rem}
.yp-bas{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:.3rem 1rem}
.yp-bas h2{margin:0}
.yp-sirala{display:flex;align-items:baseline;gap:.15rem .6rem;font-family:var(--sans);font-size:.8rem;color:var(--ink-soft)}
.yp-sirala button{font:inherit;background:none;border:0;padding:.1rem .15rem;color:var(--ink-soft);cursor:pointer;border-bottom:1px solid transparent}
.yp-sirala button[aria-pressed="true"]{color:var(--accent-ink);border-bottom-color:var(--gold-logo)}
.yp-sirala .ok{display:inline-block;min-width:.7em;margin-left:.15em}
.yp-sekme{margin:.7rem 0 .3rem}
.yp-sekme button{font-size:.88rem;padding:.2rem .75rem}
.yayin-liste{list-style:none;margin:.4rem 0 0;padding:0;counter-reset:yayin}
/* Geniş ekranda yayın panelinin alt kenarı ekranın alt kenarında biter (yüksekliği yayın JS'i verir); liste uzunsa çerçevenin içinde kayar.
   Yayını az olanla çok olanın paneli böylece aynı boyda olur. Dar ekranda sayfa olağan biçimde akar. */
@media (min-width:761px){
  .yayin-panel.boylu{display:flex;flex-direction:column}
  .yayin-panel.boylu>*:not(.yayin-liste){flex:none}
  .yayin-panel.boylu details.yp-acik[open]{max-height:38vh;overflow-y:auto}
  .yayin-panel.boylu .yayin-liste{flex:1 1 auto;min-height:0;overflow-y:auto;scrollbar-width:thin;
    scrollbar-color:color-mix(in srgb,var(--gold-logo) 60%,transparent) transparent;padding-right:.4rem;border-top:1px solid var(--rule)}
}
.yayin-liste li{counter-increment:yayin;position:relative;padding:.6rem 0 .6rem 2.1rem;border-top:1px solid var(--rule)}
.yayin-liste li:first-child{border-top:0}
.yayin-liste li::before{content:counter(yayin) ".";position:absolute;left:0;top:.62rem;width:1.6rem;text-align:right;
  font-family:var(--sans);font-size:.85rem;color:var(--gold)}
.yayin-liste .eser-ad{font-weight:600}
.yayin-liste .eser-bilgi{display:block}
.yt{display:inline-block;font-family:var(--sans);font-size:.75rem;font-weight:600;letter-spacing:.03em;text-transform:uppercase;
  padding:.05rem .4rem;border-radius:4px;margin-right:.45rem;vertical-align:.12em;border:1px solid currentColor;color:var(--ink-soft)}
.yt-kitap{color:#2f6650}
.yt-kitap-bolumu{color:var(--accent)}
.yt-makale{color:var(--gold)}
.yt-bildiri,.yt-tez{color:var(--accent-ink)}
.calisanlar{margin-top:2rem}
ul.calisan-liste{list-style:none;padding:0;margin:.4rem 0 0;display:flex;flex-wrap:wrap;gap:.35rem .5rem;max-width:var(--measure)}
ul.calisan-liste li{font-family:var(--sans);font-size:.86rem;padding:.15rem .55rem;border:1px solid var(--rule);background:#fff;border-radius:3px}
ul.calisan-liste li a{text-decoration:none;color:var(--ink)}
ul.calisan-liste li a:hover{color:var(--accent)}
aside.yan ul.calisan-liste.dikey{flex-direction:column;align-items:flex-start;gap:.3rem}
.calisan-devam{margin-top:.55rem;max-width:var(--measure)}
.calisan-devam summary{cursor:pointer;font-family:var(--sans);font-size:.88rem;color:var(--accent);list-style:none;display:inline-block;border-bottom:1px solid var(--gold-logo)}
.calisan-devam summary::-webkit-details-marker{display:none}
.calisan-devam summary::after{content:" ↓"}
.calisan-devam[open] summary::after{content:" ↑"}
.calisan-devam[open] summary{margin-bottom:.2rem}
@media (max-width:520px){ul.calisan-liste{gap:.3rem .35rem}ul.calisan-liste li{font-size:.84rem;padding:.06rem .5rem}}
.k-ara{display:flex;align-items:center;gap:.6rem;font-style:italic;font-size:.95rem;color:var(--ink-soft);margin:.8rem 0 .9rem}
.k-ara input{font:inherit;font-family:var(--sans);font-style:normal;font-size:.9rem;color:var(--ink);background:#fff;border:1px solid #c8cdd5;border-radius:4px;padding:.42rem .7rem;width:min(100%,22rem)}
.k-ara input:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
.anakart[hidden],.harita[hidden],h2.kume-ad[hidden]{display:none}
.tablo-kap{overflow-x:auto}
table.kisiler{width:100%;border-collapse:collapse;font-size:.95rem}
button.sirala{all:unset;cursor:pointer;display:inline-flex;align-items:center;gap:.3rem}
button.sirala:hover{color:var(--ink)}
button.sirala:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
th[aria-sort="ascending"] button.sirala,th[aria-sort="descending"] button.sirala{color:var(--ink)}
.ok::after{content:"↕";opacity:.35;font-size:.9em}
th[aria-sort="ascending"] .ok::after{content:"▲";opacity:1;font-size:.7em}
th[aria-sort="descending"] .ok::after{content:"▼";opacity:1;font-size:.7em}
button.sirala[aria-sort="ascending"] .ok::after{content:"▲";opacity:1;font-size:.7em}
button.sirala[aria-sort="descending"] .ok::after{content:"▼";opacity:1;font-size:.7em}
table.kisiler th{text-align:left;font-style:italic;font-size:.95rem;color:var(--ink-soft);font-weight:400;padding:.4rem .7rem .4rem 0;border-bottom:1px solid var(--gold-logo)}
table.kisiler td{padding:.55rem .7rem .55rem 0;border-bottom:1px solid var(--rule);vertical-align:top}
table.kisiler td.k-ad{font-weight:600}
table.kisiler{table-layout:fixed}
table.kisiler th,table.kisiler td{padding-right:1.6rem}
table.kisiler th:nth-child(1){width:30%}table.kisiler th:nth-child(2){width:15%}table.kisiler th:nth-child(3){width:29%}table.kisiler th:nth-child(4){width:26%}
table.kisiler tbody{counter-reset:ks}
table.kisiler tbody tr{counter-increment:ks}
table.kisiler th:first-child,table.kisiler td.k-ad{padding-left:2.5rem;position:relative}
table.kisiler td.k-ad::before{content:counter(ks) ".";position:absolute;left:0;top:.72rem;width:1.9rem;text-align:right;font-family:var(--sans);font-size:.75rem;font-weight:400;color:var(--gold)}
table.kisiler tbody tr:hover{background:var(--panel)}
.emekli{display:inline-block;font-style:italic;font-size:.8rem;font-weight:400;color:var(--gold);border:1px solid currentColor;padding:0 .35rem;border-radius:2px;margin-left:.3rem}
.gizli{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
ul.eserler{list-style:none;margin:0;padding:0;columns:2 26rem;column-gap:2.5rem}
.secim-etiket{margin:1rem 0 .35rem;font-family:var(--sans);font-size:.75rem;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--gold)}
.secim-ayrac{border-top:1px solid color-mix(in srgb,var(--gold-logo) 45%,var(--rule));padding-top:.8rem;margin-top:.9rem}
label.secim-etiket{display:block}
h2.eser-grup{font-size:1.25rem;font-weight:500;margin:1.6rem 0 .3rem;padding-bottom:.25rem;border-bottom:1px solid var(--gold-logo)}
h2.eser-grup[hidden],.eser-grup-not[hidden],ul.eser-liste[hidden]{display:none}
.eser-grup-say{font-family:var(--sans);font-size:.8rem;font-style:italic;color:var(--ink-soft);font-weight:400}
.eser-grup-not{margin:.2rem 0 .3rem;font-size:.9rem;font-style:italic;color:var(--ink-soft)}
.eser-konu-kap{position:relative;max-width:26rem;margin:0 0 .4rem}
.eser-konu-kap::after{content:"";position:absolute;right:.9rem;top:50%;width:.4rem;height:.4rem;border-right:1.5px solid var(--ink-soft);border-bottom:1.5px solid var(--ink-soft);transform:translateY(-70%) rotate(45deg);pointer-events:none}
select.eser-konu-sec{appearance:none;-webkit-appearance:none;width:100%;font:inherit;font-family:var(--sans);font-size:.92rem;color:var(--ink);background:#fff;border:1px solid #c8cdd5;border-radius:4px;padding:.5rem 2.4rem .5rem .75rem;cursor:pointer}
input.eser-konu-sec{appearance:none;-webkit-appearance:none;width:100%;font:inherit;font-family:var(--sans);font-size:.92rem;color:var(--ink);background:#fff;border:1px solid #c8cdd5;border-radius:4px;padding:.5rem .75rem}
.eser-ara-kap::after{display:none}
.eser-ara-etiket{margin-top:.7rem}
.tez-liste{list-style:none;padding:0;margin:.2rem 0 0}
.tez-liste li{padding:.75rem 0;border-bottom:1px solid var(--rule)}
.tez-liste li[hidden]{display:none}
.kisi-kb{padding:.3rem;margin:.4rem 0 1.4rem}
.tez-ad{margin:0 0 .15rem;font-family:var(--display);font-size:1.15rem;font-weight:500;color:var(--ink)}
.tez-kunye,.tez-yer{margin:0;font-size:.92rem;color:var(--ink-soft)}
.tez-yer{font-style:italic;font-size:.86rem}
.tez-ust{display:flex;flex-wrap:wrap;align-items:flex-start;justify-content:space-between;gap:.25rem 1rem}
.tez-ust .tez-ad{flex:1 1 20rem;min-width:0}
.tez-rozetler{display:inline-flex;flex-shrink:0;gap:.35rem;align-items:center;padding-top:.2rem}
.tz-r{display:inline-block;font-family:var(--sans);font-size:.75rem;font-weight:600;letter-spacing:.03em;text-transform:uppercase;line-height:1.3;padding:.08rem .5rem;border:1px solid;border-radius:4px;white-space:nowrap;cursor:default}
.tz-yl{color:var(--accent-ink);border-color:var(--accent);background:var(--accent-soft)}
.tz-dr{color:#fff;border-color:var(--accent);background:var(--accent)}
.tz-tamam{color:var(--ink-soft);border-color:var(--rule);background:var(--card)}
.tz-devam{color:var(--durum);border-color:var(--durum);background:var(--card)}
.yayin-liste .tez-rozetler{margin:0 .3rem 0 0;padding-top:0;vertical-align:.1em}.yayin-liste .m-kaynak{margin:0 .35rem 0 0}
.tez-durum-etiket{margin-top:.7rem}
select.eser-konu-sec:focus,input.eser-konu-sec:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
.kt-cizim-kap{border:1px solid var(--rule);background:var(--card);border-radius:8px;padding:.8rem .9rem .6rem;margin:1.2rem 0 1.4rem}
.kt-secili{display:flex;flex-wrap:wrap;align-items:center;gap:.35rem .7rem;min-height:1.9rem;font-family:var(--sans);font-size:.85rem;color:var(--ink-soft)}
.kt-cip{font-family:var(--sans);font-size:.84rem;background:none;border:1px solid;border-radius:6px;padding:.15rem .55rem;cursor:pointer}
.kt-cizim{width:100%;height:auto;display:block;margin:.4rem 0 .2rem;font-family:var(--sans)}
.kt-izgara{stroke:var(--rule);stroke-width:1}
.kt-eksen{fill:var(--ink-soft)}
.kt-silik{fill:var(--ink);opacity:.04}
.kt-imlec{stroke:var(--ink-soft);stroke-width:1;stroke-dasharray:3 3}
.kt-ipucu{font-family:var(--sans);font-size:.82rem;color:var(--ink-soft);min-height:2.4em;margin:.2rem 0 .5rem}
.kt-ipucu span{white-space:nowrap}
.kt-liste{display:grid;grid-template-columns:repeat(auto-fill,minmax(14rem,1fr));gap:0 1.4rem;margin:0 0 1.2rem}
.kt-liste button{display:flex;align-items:baseline;gap:.5rem;width:100%;text-align:left;font-family:var(--sans);font-size:.88rem;padding:.28rem 0;border:0;border-bottom:1px solid var(--rule);border-radius:0;background:none;color:var(--ink)}
.kt-liste button::before{content:"";flex:0 0 .6rem;height:.6rem;border-radius:2px;border:1px solid var(--rule);background:var(--renk,transparent);align-self:center}
.kt-liste button .say{margin-left:auto;font-size:.8rem}
.kt-liste button:hover{color:var(--accent)}
.kt-liste button[aria-pressed="true"]{background:none;color:var(--ink);font-weight:600}
.kt-liste button[aria-pressed="true"]::before{border-color:var(--renk)}
.kt-liste button[aria-pressed="true"] .say{opacity:1;color:var(--ink-soft)}
.kt-dus-etiket{margin-top:1.4rem}
.kt-not{font-family:var(--sans);font-size:.82rem;color:var(--ink-soft);margin:.2rem 0 .6rem}
.kt-tablo-kap{overflow-x:auto}
.kt-yontem p{font-family:var(--sans);font-size:.86rem;line-height:1.6;color:var(--ink-soft);max-width:none}
.kt-yontem strong{color:var(--ink)}
.kt-donemler{display:grid;grid-template-columns:repeat(auto-fit,minmax(15rem,1fr));gap:1rem 1.6rem;margin:.6rem 0 1rem}
.kt-donem h3{font-size:1.05rem;margin:0 0 .3rem}
.kt-tablo{border-collapse:collapse;font-family:var(--sans);font-size:.88rem;width:100%;max-width:44rem}
.kt-tablo th,.kt-tablo td{text-align:left;padding:.35rem .6rem;border-bottom:1px solid var(--rule);white-space:nowrap}
.kt-tablo th{font-weight:600;color:var(--ink-soft);font-size:.8rem}
.kt-sec{font:inherit;background:none;border:0;padding:0;color:var(--accent);cursor:pointer;border-bottom:1px solid var(--gold-logo)}
/* seçim kutuları (14 Kasım 2026): çerçevesiz, başında kare işaret; seçilen kare dolar */
div.tur-secici.secim-kutu{gap:.25rem 1.4rem}
div.tur-secici.secim-kutu button{display:inline-flex;align-items:center;gap:.45rem;background:none;border:0;border-radius:0;padding:.28rem 0;font-family:var(--sans);font-size:.88rem;color:var(--ink)}
div.tur-secici.secim-kutu button::before{content:"";flex:0 0 .62rem;width:.62rem;height:.62rem;border:1px solid var(--ink-soft);border-radius:2px;background:transparent}
div.tur-secici.secim-kutu button:hover{color:var(--accent)}
div.tur-secici.secim-kutu button[aria-pressed="true"]{background:none;color:var(--ink);font-weight:600}
div.tur-secici.secim-kutu button[aria-pressed="true"]::before{background:var(--accent);border-color:var(--accent)}
div.tur-secici.secim-kutu button .say,div.tur-secici.secim-kutu button[aria-pressed="true"] .say{color:var(--ink-soft);opacity:1;font-weight:400}
div.tur-secici.secim-izgara{display:grid;grid-template-columns:repeat(auto-fill,minmax(13rem,1fr));gap:0 1.4rem;width:100%}
div.tur-secici.secim-izgara button{display:flex;width:100%;text-align:left;border-bottom:1px solid var(--rule)}
div.tur-secici.secim-izgara button .say{margin-left:auto}
div.tur-secici.secim-izgara button[hidden]{display:none}
@media(max-width:640px){div.tur-secici.secim-kutu.tez-sec{gap:.2rem .9rem}div.tur-secici.secim-kutu.tez-sec button{font-size:.8rem;gap:.35rem}}
/* sekmeler (14 Kasım 2026): alt çizgili sekme satırı; seçili sekme lacivert yazı ve altın çizgi */
div.tur-secici.sekmeler,div.tur-secici.yp-sekme,div.tur-secici.kb-yillar{display:flex;flex-wrap:nowrap;gap:0 1.5rem;overflow-x:auto;scrollbar-width:none;border-bottom:1px solid var(--rule);margin:.6rem 0 1rem}
div.tur-secici.sekmeler::-webkit-scrollbar,div.tur-secici.yp-sekme::-webkit-scrollbar,div.tur-secici.kb-yillar::-webkit-scrollbar{display:none}
div.tur-secici.sekmeler button,div.tur-secici.yp-sekme button,div.tur-secici.kb-yillar button{flex:0 0 auto;white-space:nowrap;background:none;border:0;border-bottom:2px solid transparent;border-radius:0;margin-bottom:-1px;padding:.45rem 0 .5rem;font-family:var(--sans);font-size:.92rem;color:var(--ink-soft)}
div.tur-secici.sekmeler button:hover,div.tur-secici.yp-sekme button:hover,div.tur-secici.kb-yillar button:hover{color:var(--ink)}
div.tur-secici.sekmeler button[aria-pressed="true"],div.tur-secici.yp-sekme button[aria-pressed="true"],div.tur-secici.kb-yillar button[aria-pressed="true"]{background:none;color:var(--accent);border-bottom-color:var(--gold-logo);font-weight:600}
div.tur-secici.sekmeler button .say,div.tur-secici.yp-sekme button .say{font-style:normal;font-size:.8rem;color:var(--ink-soft);font-weight:400;opacity:1;margin-left:.15rem}
div.tur-secici.kb-yillar{gap:0 1.05rem}div.tur-secici.kb-yillar button{font-size:.86rem;font-variant-numeric:tabular-nums}
@media(max-width:640px){div.tur-secici.sekmeler{gap:0 1.1rem}div.tur-secici.sekmeler button{font-size:.88rem}}
/* kişi sayfası: çalıştığı başlıklar satır listesi */
aside.yan ul.calisan-liste{display:block;max-width:none}
aside.yan ul.calisan-liste li{display:flex;align-items:baseline;justify-content:space-between;gap:.8rem;border:0;border-bottom:1px solid var(--rule);border-radius:0;background:none;padding:.38rem 0;font-size:.88rem}
aside.yan ul.calisan-liste li:first-child{border-top:1px solid var(--rule)}
aside.yan ul.calisan-liste li .say{font-size:.8rem;color:var(--ink-soft);font-variant-numeric:tabular-nums}
.harita-alt{display:flex;flex-wrap:wrap;gap:.2rem 1.2rem;font-family:var(--sans);font-size:.86rem;margin:0 0 .9rem;padding-bottom:.5rem;border-bottom:1px solid var(--rule)}
.harita-alt a{color:var(--ink-soft);text-decoration:none;border-bottom:2px solid transparent;padding-bottom:.15rem}
.harita-alt a:hover{color:var(--ink)}
.harita-alt a[aria-current="page"]{color:var(--accent);border-bottom-color:var(--gold-logo)}
.ust-etiket a{color:inherit;text-decoration:none}
.harita-kartlar{display:grid;grid-template-columns:repeat(auto-fit,minmax(16rem,1fr));gap:1rem;margin:1.4rem 0}
.harita-kartlar.sabit{grid-template-columns:repeat(auto-fill,minmax(10rem,1fr));gap:.8rem}
.harita-kartlar.sabit .hk-ad{padding:.5rem .7rem .6rem;font-size:1.02rem;line-height:1.25}
@media (max-width:520px){.harita-kartlar.sabit{grid-template-columns:repeat(2,minmax(0,1fr));gap:.6rem}.harita-kartlar.sabit .hk-ad{font-size:.95rem;padding:.45rem .6rem .55rem}}
@media (max-width:520px){.harita-kartlar{grid-template-columns:repeat(2,minmax(0,1fr));gap:.6rem;margin:1rem 0}.harita-kartlar .harita-gorsel .hk-ad{font-size:.95rem;line-height:1.25;padding:.45rem .6rem .55rem}}
.harita-kart{display:block;background:var(--card);border:1px solid var(--rule);border-top:3px solid var(--accent);border-radius:8px;padding:1rem 1.1rem;text-decoration:none;color:var(--ink)}
.harita-kart:hover{border-color:var(--gold-logo);border-top-color:var(--accent)}
.hk-ad{display:block;font-family:var(--display);font-size:1.3rem;margin-bottom:.35rem}
.hk-acik{display:block;font-size:.95rem;color:var(--ink-soft);line-height:1.45}
.harita-gorsel{padding:0;overflow:hidden}
.hk-resim{display:block;background:var(--panel);border-bottom:1px solid var(--rule)}
.hk-resim svg{display:block;width:100%;height:auto}
.harita-gorsel .hk-ad{margin:0;padding:.7rem 1.1rem .8rem}
.kb-yillar{margin:.6rem 0 .8rem}.kb-yillar button{font-family:var(--sans);font-size:.82rem;padding:.22rem .6rem;border-radius:6px}
.kb-kap{background:var(--card);border:1px solid var(--rule);border-radius:8px;padding:.6rem}
.kb-bulut{width:100%;height:auto;display:block;font-family:var(--display)}
.kb-k{font-weight:600;cursor:pointer}.kb-bulut a:hover .kb-k{opacity:.7}
.kb-alt{font-family:var(--sans);font-size:.82rem;color:var(--ink-soft);margin:.2rem .4rem .1rem}
.sy-ozet{display:grid;grid-template-columns:repeat(auto-fit,minmax(9rem,1fr));gap:.7rem;margin:1rem 0 .4rem}
.sy-ozet div{background:var(--card);border:1px solid var(--rule);border-radius:8px;padding:.7rem .9rem}
.sy-ozet b{display:block;font-family:var(--display);font-size:1.7rem;font-weight:500;color:var(--accent)}
.sy-ozet span{font-family:var(--sans);font-size:.82rem;color:var(--ink-soft)}
.sy-cizim{width:100%;height:auto;display:block;font-family:var(--sans)}
.sy-izgara{stroke:var(--rule)}.sy-eksen{fill:var(--ink-soft);font-size:11px}
.sy-yayin{fill:#23446e}.sy-tez{fill:#c9a14a}
.sy-lejant{font-family:var(--sans);font-size:.82rem;color:var(--ink-soft);display:flex;align-items:center;gap:.4rem}
.sy-k{display:inline-block;width:.8rem;height:.8rem;border-radius:2px;margin-left:.6rem}.sy-k.sy-yayin{background:#23446e;margin-left:0}.sy-k.sy-tez{background:#c9a14a}
.sy-ikili{display:grid;grid-template-columns:repeat(auto-fit,minmax(20rem,1fr));gap:0 2rem}
.sy-liste{list-style:none;padding:0;margin:.4rem 0 1.4rem;font-family:var(--sans);font-size:.86rem;max-width:40rem}
.sy-liste li{display:grid;grid-template-columns:minmax(0,1fr) 30% 2.6rem;align-items:center;gap:.6rem;padding:.28rem 0;border-bottom:1px solid var(--rule)}
.sy-ad{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sy-cubuk{background:var(--panel);height:.55rem;border-radius:3px;overflow:hidden}.sy-cubuk span{display:block;height:100%;background:var(--accent)}
.sy-n{text-align:right;color:var(--ink-soft);font-variant-numeric:tabular-nums}
.eser-arac{display:flex;flex-wrap:wrap;align-items:center;gap:.5rem 1.2rem;margin:0 0 .4rem}
.eser-arac .tur-secici,.eser-arac .k-ara{margin:0}
/* tür seçicisi konu düğmelerinden ayrışsın: düz yazı, köşeli, küçük */
.eser-tur-sec button{font-family:var(--sans);font-size:.82rem;padding:.25rem .7rem;border-radius:6px}
.eser-ust{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:.3rem 1.5rem;margin:.7rem 0 .2rem;border-bottom:1px solid var(--gold-logo);padding-bottom:.3rem}
.eser-sayi{font-style:italic;font-size:.9rem;color:var(--ink-soft);margin:0}
.eser-sirala{display:flex;gap:1rem;align-items:baseline;font-style:italic;font-size:.92rem;color:var(--ink-soft)}
.eser-sirala button.sirala{color:var(--ink-soft)}
.eser-sirala button[aria-sort="ascending"],.eser-sirala button[aria-sort="descending"]{color:var(--ink)}
.eser-tur-sec button[hidden]{display:none}
ul.eser-liste{list-style:none;margin:0;padding:0}
ul.eser-liste li{padding:.55rem 0;border-bottom:1px solid var(--rule)}
ul.eser-liste li[hidden]{display:none}
ul.eser-numarali{counter-reset:es}
ul.eser-numarali li{counter-increment:es;position:relative;padding-left:var(--nog,2.15rem)}
ul.eser-numarali li::before{content:counter(es) ".";position:absolute;left:0;top:.72rem;text-align:left;font-family:var(--sans);font-size:.75rem;color:var(--gold)}
ul.eser-numarali .eser-bilgi{font-size:.8rem;line-height:1.5}
a.konu-bag{color:inherit;text-decoration:none;border-bottom:1px dotted var(--gold)}
a.konu-bag:hover{color:var(--accent)}
button.yukari-cik{position:fixed;right:.9rem;bottom:1rem;width:2.6rem;height:2.6rem;border-radius:50%;border:1px solid var(--rule);background:#fff;color:var(--accent);font-family:var(--sans);font-size:1.15rem;line-height:1;box-shadow:0 2px 8px rgba(0,0,0,.15);cursor:pointer;z-index:20}
button.yukari-cik[hidden]{display:none}
mark.ara-vurgu{background:rgba(196,138,36,.3);color:inherit;border-radius:2px;padding:0 .08em}
.eser-konu{font-style:italic}
ul.eserler li{break-inside:avoid;padding:.5rem 0;border-bottom:1px solid var(--rule)}
.eser-ad{font-weight:600;color:var(--ink);text-decoration:none;font-size:.98rem;line-height:1.4}
.eser-ad:hover{color:var(--accent)}
.eser-bilgi a.dis{font-weight:600}
.rozet{display:inline-block;font-family:var(--sans);font-style:normal;font-size:.75rem;font-weight:600;letter-spacing:.04em;color:var(--ink-soft);border:1px solid var(--rule);background:var(--card);padding:.02rem .42rem;border-radius:6px;vertical-align:.12em;margin-left:.35rem}
.rozet.ae-rozet{color:var(--accent-ink);background:var(--accent-soft);border-color:transparent;letter-spacing:0}
.ae{display:inline-block;font-family:var(--sans);font-size:.75rem;font-weight:600;color:var(--accent-ink);background:var(--accent-soft);padding:.02rem .4rem;border-radius:2px}
.eser-bilgi{display:block;font-size:.9rem;color:var(--ink-soft);margin-top:.15rem}
.eser-diger-ad{font-size:.82rem;font-style:italic}
footer.site{border-top:1px solid var(--gold-logo);box-shadow:inset 0 -4px 0 var(--accent);background:var(--paper);color:var(--ink-soft);font-style:italic;font-size:.82rem}
footer.site .wrap{padding-block:1rem 1.3rem;display:flex;flex-wrap:wrap;justify-content:space-between;align-items:baseline;gap:.3rem 2rem}
footer.site p{margin:0}
footer.site a{color:var(--ink-soft)}
footer.site .iletisim a{text-decoration:none}
/* Alt bilgide iletişim yalnız simge: e-posta ve X; adres üzerine gelince görünür (title) ve ekran okuyucuya söylenir */
.iletisim{display:flex;gap:.55rem;align-items:center}
.ilt-simge{display:inline-flex;align-items:center;justify-content:center;width:2rem;height:2rem;border:1px solid var(--rule);border-radius:50%;color:var(--ink-soft);background:var(--card)}
.ilt-simge svg{width:1rem;height:1rem}
.ilt-simge:hover,.ilt-simge:focus-visible{color:var(--accent);border-color:var(--accent)}
footer.site .iletisim .adres{text-decoration:underline;text-decoration-thickness:1px;text-decoration-color:color-mix(in srgb,var(--gold-logo) 70%,transparent);text-underline-offset:3px}
footer.site .simge{font-style:normal;margin-right:.3em}
@media (max-width:560px){
  /* telefonda sayfa altı ortalı, küçük ve düz yazıyla iki satır */
  footer.site .wrap{flex-direction:column;align-items:center;gap:.25rem;text-align:center;padding-block:.8rem 1rem}
  footer.site{font-family:var(--sans);font-style:normal;font-size:.7rem;letter-spacing:-.005em}
  footer.site .alan{display:none}  /* site adı telefonda tekrar edilmez, satır kısalsın */
}
footer.site a:hover{color:var(--accent-ink)}
.atif{margin:1.2rem 0 0;padding:.45rem .7rem;border:1px solid var(--rule);border-radius:8px;font-family:"Times New Roman",Times,serif;font-size:.8rem;line-height:1.35;max-width:var(--measure);background:transparent;color:var(--ink-soft)}
.atif .ust-etiket{display:inline;font-family:inherit;font-size:inherit;font-style:italic;color:var(--ink-soft);margin:0 .3rem 0 0}
.atif p{display:inline;margin:0}
.atif .atif-metin{color:var(--ink);word-break:break-word}
.kunye-kopyala{font:inherit;font-style:italic;font-size:.82rem;background:none;border:0;padding:0;margin-left:.3rem;color:var(--accent-ink);cursor:pointer;text-decoration:underline;text-underline-offset:2px}
.atif button{font:inherit;font-style:italic;margin-left:.4rem;background:none;border:0;padding:0;color:var(--accent-ink);cursor:pointer;text-decoration:underline;text-underline-offset:2px}
/* Yumuşak köşeler: büyük kutular 14px, küçük etiketler 6px */
.okuma,.kart,.anakart,.kutu,.klasik,.klasik.bos{border-radius:14px}
.okuma,.kart{overflow:hidden}
.taslak,.emekli,.ae{border-radius:6px;padding-inline:.45rem}
.altlar li{border-radius:3px}
table.kisiler tbody tr:hover td:first-child{border-radius:8px 0 0 8px}
table.kisiler tbody tr:hover td:last-child{border-radius:0 8px 8px 0}
/* Hakkında */
.hakkinda h1{margin-bottom:.5rem}
.hk-giris{margin:0 0 1.4rem;font-size:.95rem;line-height:1.5;max-width:none;color:var(--ink)}
.hk-izgara{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.8rem 1.8rem;border-top:1px solid var(--rule);padding-top:.9rem}
.hk-izgara h2{font-size:1.08rem;margin:0 0 .2rem}
.hk-izgara p{margin:0;font-size:.88rem;line-height:1.45;color:var(--ink-soft)}
@media (max-width:980px){.hk-izgara{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:560px){.hk-izgara{grid-template-columns:1fr}}
a.ic-bag{text-decoration-style:dotted}
/* İlişki ağı */
.ag-arac{display:flex;flex-wrap:wrap;align-items:center;gap:.6rem 1.4rem;margin:0 0 .8rem}
.ag-arac .tur-secici,.ag-arac .k-ara{margin:0}
.ag-tur button[aria-pressed="false"]{opacity:.45;background:var(--card);color:var(--ink);border-color:var(--rule)}
.ag-tur button[aria-pressed="true"]{background:var(--card);color:var(--ink);border-color:var(--ink-soft)}
.nokta{display:inline-block;width:.7em;height:.7em;border-radius:50%;margin-right:.45em;vertical-align:.02em;background:var(--renk)}
.ag-panel ol.ag-makaleler{list-style:none;padding:0;margin:0;display:grid;gap:.35rem;font-size:.9rem}
.ag-panel ol.ag-makaleler a{color:var(--ink);text-decoration:none}
.ag-panel ol.ag-makaleler a:hover{color:var(--accent);text-decoration:underline}
.ag-panel ol.ag-makaleler span{color:var(--ink-soft);font-style:italic}
.ag-sifirla{font:inherit;font-style:italic;font-size:.95rem;color:var(--accent-ink);background:none;border:0;cursor:pointer;text-decoration:underline;text-underline-offset:3px;padding:0}
.ag-kap{position:relative;border:1px solid var(--rule);border-radius:14px;background:var(--card);overflow:hidden}
.ag-tuval{height:min(72vh,700px);min-height:420px;cursor:grab}
.ag-sade-kap .ag-tuval{height:260px;min-height:0}
.ag-tuval:active{cursor:grabbing}
.ag-tuval svg{display:block;width:100%;height:100%}
.ag-tuval.ag-yukleniyor{background:repeating-linear-gradient(90deg,transparent 0 40%,rgba(0,0,0,.03) 50%,transparent 60% 100%);background-size:200% 100%;animation:ag-yuk 1.2s linear infinite}
@keyframes ag-yuk{to{background-position:-200% 0}}
.ag-baglar line{stroke:#c3c9d2;stroke-width:1.1px;transition:opacity .2s}
.ag-baglar line.vurgu{stroke:#8a6a2c;stroke-width:1.8px}
.ag-baglar line.soluk{opacity:.18}
.ag-dugum{cursor:pointer;transition:opacity .2s}
.ag-dugum circle{stroke:var(--card);stroke-width:2px}
.ag-dugum.secili circle{stroke:var(--ink);stroke-width:2.5px}
.ag-dugum.merkez circle{stroke:var(--accent);stroke-width:3px}
.ag-dugum.merkez text{font-weight:700}
.ag-dugum:focus,.ag-dugum:focus-visible{outline:none}
.ag-dugum:focus-visible circle{stroke:var(--accent);stroke-width:3px}
.ag-dugum text{font-family:var(--serif);fill:var(--ink);text-anchor:middle;paint-order:stroke;stroke:var(--card);stroke-width:4px;stroke-linejoin:round;pointer-events:none;opacity:0;transition:opacity .2s}
.ag-dugum text.goster{opacity:1}
.ag-dugum.soluk{opacity:.18}
.ag-dugum.gizli,.ag-baglar line.gizli{display:none}
.ag-panel{position:absolute;top:1rem;right:1rem;width:min(22rem,calc(100% - 2rem));max-height:calc(100% - 2rem);overflow:auto;background:var(--paper);border:1px solid var(--rule);border-radius:12px;padding:1.1rem 1.2rem 1rem;box-shadow:0 14px 34px -22px rgba(20,30,50,.45)}
.ag-panel h2{margin:0 2rem .4rem 0;font-size:1.45rem}
.ag-tutamak{display:none}
.ag-panel .ag-aciklama{margin:0 0 .6rem;font-size:.95rem;color:var(--ink-soft)}
.ag-panel .ag-ac{font-style:italic}
.ag-panel h3{font-family:var(--display);font-style:italic;font-weight:500;font-size:1.05rem;color:var(--gold);margin:1rem 0 .3rem}
.ag-panel ul{list-style:none;margin:0;padding:0;display:grid;gap:.15rem}
.ag-panel li button{font:inherit;font-size:.93rem;text-align:left;background:none;border:0;padding:.15rem 0;color:var(--accent-ink);cursor:pointer}
.ag-panel li button:hover{text-decoration:underline}
.ag-kapat{position:absolute;top:.5rem;right:.6rem;font:inherit;font-size:1.5rem;line-height:1;background:none;border:0;color:var(--ink-soft);cursor:pointer;padding:.2rem .4rem}
.ag-ipucu{position:absolute;left:1rem;bottom:.6rem;margin:0;font-style:italic;font-size:.85rem;color:var(--ink-soft);pointer-events:none}
.ag-git{display:inline-block;margin-top:1rem;font-style:italic}
.baslik-karsilik{margin:-.4rem 0 .8rem;font-family:var(--sans);font-size:.88rem;color:var(--ink-soft)}
.ag-basliklar{margin:1.2rem 0 0;font-family:var(--sans);font-size:.84rem;line-height:1.9;color:var(--ink-soft)}
.ag-basliklar span{font-weight:600;margin-right:.3rem}
/* Ana sayfa: karşılama, okumaya başlangıç, içindekiler */
.pano-ust{padding:.6rem 0 .2rem}
.pano-ust h1{font-size:2.1rem;margin:0 0 .4rem}
.pano-ust p{margin:0 0 .3rem;color:var(--ink-soft);font-size:1.02rem;line-height:1.45}
.pano-ust .durum-satiri{font-family:var(--sans);font-size:.86rem;font-style:normal;letter-spacing:.02em}
.pano-kapilar{grid-template-columns:repeat(6,minmax(0,1fr));gap:.8rem;margin:1rem 0}
.pano-kapilar .hk-ad{padding:.5rem .7rem .6rem;font-size:1.15rem}
.pano-notlar{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1rem;margin:0 0 1.4rem;align-items:start}
.pano-notlar .gn-kart{padding:1rem 1.1rem}
.pano-notlar .gn-kart h3{font-family:var(--display);font-weight:500;font-size:1.2rem;letter-spacing:0;text-transform:none;color:var(--ink);margin:0 0 .75rem;padding-bottom:.5rem;border-bottom:1px solid var(--gold-logo)}
.pano-notlar .gn-kart h3 .gn-ay{font-family:var(--sans);font-size:.82rem;font-style:normal;font-weight:400;letter-spacing:.02em;text-transform:none;color:var(--ink-soft);margin-left:.4rem}
.gn-devam{margin:.2rem 0 0}
.gn-devam summary{cursor:pointer;font-family:var(--sans);font-size:.86rem;color:var(--accent-ink);padding:.45rem 0 .1rem;list-style:none}
.gn-devam summary::-webkit-details-marker{display:none}
.gn-devam summary::after{content:" ▾";font-size:.75rem}
.gn-devam[open] summary::after{content:" ▴"}
.gn-devam[open] summary{order:2}
/* Ana sayfa listeleri: başlıklar gövde harfiyle (Literata), küçük ve sıkı; bağlantı çizgisi ince ve yakın */
.pano-notlar .gn-liste li{padding:.5rem 0;line-height:1.32}
.pano-notlar .gn-liste a{font-family:var(--serif);font-size:.94rem;letter-spacing:-.005em;text-underline-offset:2px;text-decoration-color:color-mix(in srgb,var(--accent) 28%,transparent)}
.pano-notlar .gn-alt{font-size:.75rem;line-height:1.35;margin-top:.2rem}
.gn-alt .gn-tarih{white-space:nowrap}
/* Okuma sayfası başlık kartı: kişi kartvizitinin süsleri (sert altın gölge, köşe logosu, halka deseni) kalkar; üstte ince altın çizgi */
.kartvizit.kv-baslik{background:var(--card);border:1px solid var(--rule);border-top:3px solid var(--gold-logo);border-radius:10px;
  box-shadow:0 18px 34px -26px rgba(20,30,50,.35)}
.kartvizit.kv-baslik::after{display:none}
.kartvizit.kv-baslik .kv-logo{display:none}
.kv-baslik h1{padding-right:0}
.kv-guncel{margin:.45rem 0 0;font-style:italic;font-size:.86rem;color:var(--ink-soft)}
/* Kenar sütunundaki okuma listelerinde kitap adları italik ve normal ağırlıkta (künye geleneği) */
aside.yan .eser-ad{font-style:italic;font-weight:400}
/* Yazdırma: şerit, menü, kenar sütunu ve süsler kâğıda çıkmaz; metin ve künye kalır */
@media print{
  header.site,footer,nav,.deneme,aside.yan,.ag-git,.paylas,.acik-not,.pano-kapilar,.gn-devam summary{display:none!important}
  body{background:#fff;color:#000;font-size:11pt}
  main{padding:0}.wrap{max-width:none}
  .metin,.giris{max-width:none}
  .fis-duzen{display:block}
  .kartvizit,.arguman,.klasik,.gn-kart{box-shadow:none!important;background:#fff!important}
  a{color:#000;text-decoration:none}
  .metin a[href^="http"]::after{content:" (" attr(href) ")";font-size:8.5pt;color:#444}
  .gn-kaydir{max-height:none;overflow:visible;-webkit-mask-image:none;mask-image:none}.pano-notlar .gn-kart{height:auto}
}
.pano-notlar .gn-liste .gn-alt a{font-size:inherit;font-family:inherit}
.pn-ozet-kap{margin:.6rem 0 .3rem}
.pn-ozet{margin:0;font-size:.92rem;line-height:1.55;color:var(--ink);display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:10;overflow:hidden}
.pano-notlar .gn-kart{display:flex;flex-direction:column}
/* Kutular eşit boyda; Tebrikler ve Son yayımlananlar kendi içinde kayar. Çubuk ince ve soluk,
   altta hafif solma "devamı var" der. Günün makalesinin özeti kaymaz, satır sınırıyla kesilir. */
@media (min-width:901px){.pano-notlar{align-items:stretch}.pano-notlar .gn-kart{height:31rem}
  .pn-alt-linkler{margin-top:auto!important}}
.gn-kaydir{flex:1 1 auto;min-height:0;overflow-y:auto;padding-right:.35rem;scrollbar-width:thin;scrollbar-color:#c3c9d2 transparent;
  -webkit-mask-image:linear-gradient(#000 calc(100% - 2rem),transparent);mask-image:linear-gradient(#000 calc(100% - 2rem),transparent)}
.gn-kaydir .gn-liste{padding-bottom:1.6rem}
.gn-kaydir::-webkit-scrollbar{width:6px}
.gn-kaydir::-webkit-scrollbar-thumb{background:#c3c9d2;border-radius:3px}
.gn-kaydir::-webkit-scrollbar-track{background:transparent}
@media (max-width:900px){.gn-kaydir{max-height:24rem}}
/* telefonda ve dar ekranda günün makalesi kapı kartlarından önce gelir; kapılar küçülür */
@media (max-width:900px){.ana-akis{display:flex;flex-direction:column}.ana-akis .pano-notlar{order:1}.ana-akis .pano-kapilar{order:2}
  .pn-ozet{-webkit-line-clamp:8}}
.pn-alt-baslik{font-family:var(--display);font-weight:500;font-size:1rem;margin:1.1rem 0 .4rem;color:var(--gold)}
.pn-baslik{margin:0 0 .3rem;font-family:var(--display);font-size:1.2rem;line-height:1.3}
.pano-notlar .gn-hepsi{display:flex;flex-wrap:wrap;gap:.2rem 1rem;margin:.5rem 0 0;padding-top:0}
@media (max-width:900px){.pano-kapilar{grid-template-columns:repeat(3,minmax(0,1fr))}.pano-notlar{grid-template-columns:minmax(0,1fr)}}
@media (max-width:520px){.pano-kapilar{grid-template-columns:repeat(3,minmax(0,1fr));gap:.5rem}
  .pano-kapilar .hk-resim{padding:.35rem .5rem}.pano-kapilar .hk-resim svg{height:3.2rem}
  .pano-kapilar .hk-ad{font-size:1rem;padding:.35rem .5rem .45rem}}
.karsilama{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(0,1fr);gap:2rem 4rem;align-items:center;padding-block:1rem 1rem}
.karsilama h1{font-size:2.55rem;margin-bottom:.8rem}
.karsilama p{font-size:1.04rem;line-height:1.5;color:var(--ink-soft);margin:0 0 .8rem}
.karsilama .durum-satiri{font-style:italic;font-size:.98rem}
.karsilama .karsilama-git{display:flex;flex-wrap:wrap;gap:.4rem 1.6rem;font-family:var(--display);font-size:1.2rem;margin-top:1.1rem}
.susleme{display:flex;align-items:center;gap:1rem;color:var(--gold-logo);margin:2.4rem 0 1.4rem}
.susleme::before,.susleme::after{content:"";flex:1;height:1px;background:linear-gradient(90deg,transparent,var(--gold-logo))}
.susleme::after{background:linear-gradient(90deg,var(--gold-logo),transparent)}
.susleme span{font-family:var(--display);font-size:1.3rem;line-height:1}
.okuma{background:var(--card);border:1px solid var(--rule);padding:1.7rem 1.9rem 1.5rem;box-shadow:0 14px 34px -28px rgba(20,30,50,.4)}
.okuma .ust-etiket{margin-bottom:.4rem}
.okuma h2{margin:0 0 .6rem;font-size:1.6rem}
.okuma h2 a{color:var(--ink);text-decoration:none}
.okuma .ozet{font-style:italic;color:var(--ink-soft);margin:0}
.okuma .alinti{margin:0;font-size:.97rem;display:-webkit-box;-webkit-line-clamp:7;-webkit-box-orient:vertical;overflow:hidden}
.okuma .alinti::first-letter{font-family:var(--display);float:left;font-size:3.4em;line-height:.82;padding:.06em .1em 0 0;color:var(--gold)}
.okuma.gunun{border-top:3px solid var(--gold-logo)}
.okuma.gunun h2{font-size:1.45rem;line-height:1.25}
.okuma .orij{margin:0 0 .25rem;font-style:italic;color:var(--ink-soft);font-size:.9rem}
.okuma .kunye{margin:0 0 .7rem;color:var(--ink-soft);font-size:.88rem}
.okuma.gunun .alinti::first-letter{float:none;font-size:inherit;padding:0;color:inherit;font-family:inherit}
.okuma .gunun-git{display:flex;flex-wrap:wrap;gap:.3rem 1.4rem;margin:.9rem 0 0;font-style:italic;font-size:.95rem}
.x-paylas{font-style:italic}
.paylas{margin:1.2rem 0 0}
.gun-adi{display:block;font-size:.85em;color:var(--ink-soft)}
.okuma .devam{display:inline-block;margin-top:.8rem;font-style:italic}
.icindekiler{list-style:none;margin:0;padding:0;columns:2 24rem;column-gap:3.5rem;counter-reset:bas}
.icindekiler li{break-inside:avoid;display:grid;grid-template-columns:2.2rem minmax(0,1fr);gap:0 .4rem;padding:.9rem 0 1rem;border-bottom:1px solid var(--rule)}
.icindekiler .no{font-family:var(--display);font-size:1.3rem;color:var(--gold);line-height:1.25;font-variant-numeric:oldstyle-nums}
.icindekiler h3{margin:0;font-family:var(--display);font-weight:500;font-size:1.25rem;line-height:1.25}
.icindekiler h3 a{color:var(--ink);text-decoration:none}
.icindekiler h3 a:hover{color:var(--accent)}
.icindekiler p{margin:.2rem 0 0;color:var(--ink-soft);font-size:.93rem}
.icindekiler .altlar-metin{margin-top:.35rem;font-size:.95rem;font-style:italic;color:var(--ink-soft)}
.icindekiler .altlar-metin a{font-style:normal}
.icindekiler .say{display:block;margin-top:.25rem}
.icindekiler li.kume-ad{display:block;padding:1.2rem 0 .2rem;border-bottom:1px solid var(--gold-logo);break-after:avoid;font-style:italic;color:var(--gold);font-size:.95rem}
.icindekiler li.kume-ad:first-child{padding-top:0}
h2.kume-ad{font-family:var(--display);font-style:italic;font-weight:500;font-size:1.15rem;color:var(--gold);margin:2rem 0 .7rem;padding-bottom:.25rem;border-bottom:1px solid var(--gold-logo)}
h2.kume-ad:first-of-type{margin-top:1.2rem}
.kume h2.kume-ad{margin-top:1.5rem}
.kume .harita-kartlar.sabit{margin:.9rem 0}
@media (min-width:761px){
  .kume-tek .harita-kartlar.sabit{grid-template-columns:1fr}
  .kume-tek .harita-kart{display:flex;align-items:stretch}
  .kume-tek .hk-resim{flex:0 0 10.65rem;border-bottom:0;border-right:1px solid var(--rule)}
  .kume-tek .harita-kartlar.sabit .hk-ad{align-self:center;font-size:1.35rem;padding:.5rem 1.4rem}
}
@media (min-width:1080px){
  .kume-ikili{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.8rem}
  .kume-ikili .harita-kartlar.sabit{grid-template-columns:repeat(3,minmax(0,1fr))}
}
@media (max-width:760px){
  html{font-size:100%}
  .acilis,.fis-duzen,.karsilama{grid-template-columns:1fr;gap:1.5rem}
  .okuma{padding:1.4rem 1.2rem}
  .karsilama h1{font-size:2.05rem}
  h1{font-size:1.85rem}
  h1:has(+ details.acik-not){font-size:min(1.85rem,6.4vw)}  /* bölüm sayfalarının başlığı telefonda tek satır */
  aside.yan{border-left:0;border-top:1px solid var(--gold);padding:1rem 0 0}
  .acilis h1{font-size:2rem}
  aside.yan{position:static}
  .liste li,.makale,dl.kunye div{grid-template-columns:1fr;gap:.15rem}
  .kart{padding:1.1rem 1.1rem 1rem}
  /* Telefonda bilgi paneli ekranın altından açılan bir kart olur; ağın altında kaybolmaz. */
  .ag-panel{position:fixed;top:auto;left:0;right:0;bottom:0;width:auto;max-height:60vh;z-index:30;border-radius:16px 16px 0 0;border-width:1px 0 0;padding:.3rem 1.1rem calc(1rem + env(safe-area-inset-bottom));box-shadow:0 -12px 30px -18px rgba(20,30,50,.5);transition:max-height .25s}
  /* kapalı kart: yalnızca türü, adı ve açıklamanın başı görünür; tutamağa dokununca açılır */
  .ag-panel.kapali{max-height:7.4rem;overflow:hidden}
  .ag-tutamak{display:block;width:100%;background:none;border:0;padding:.35rem 0 .55rem;cursor:pointer}
  .ag-tutamak::before{content:"";display:block;width:2.6rem;height:4px;border-radius:2px;background:var(--rule);margin:0 auto}
  body.ag-panel-acik main{padding-bottom:9rem}
  .ag-tuval{height:62vh;min-height:360px}
  .ag-ipucu{display:none}
  table.kisiler thead{display:block}
  table.makaleler td.m-yazar,table.makaleler td.m-konu{width:auto}
  table.makaleler td.m-yazar{font-style:italic;color:var(--ink-soft)}
  table.makaleler td.m-yil{display:none}
  .m-yil-tel{display:inline}
  table.kisiler thead tr{display:flex;flex-wrap:wrap;gap:.2rem 1rem;padding:0 0 .4rem;border-bottom:1px solid var(--gold)}
  table.kisiler thead th{display:block;border:0;padding:0}
  table.kisiler thead th:last-child{display:none}
  table.kisiler,table.kisiler tbody,table.kisiler tr,table.kisiler td{display:block;width:100%}
  table.kisiler tr{padding:.6rem 0;border-bottom:1px solid var(--rule)}
  table.kisiler td{border:0;padding:.05rem 0}
  table.kisiler td.k-ad{font-size:1.02rem;padding-left:0}
  table.kisiler th:first-child{padding-left:0}
  table.kisiler td.k-ad{display:block;margin-bottom:.1rem}
  table.kisiler td:not(.k-ad){display:inline;width:auto;font-size:.76rem;letter-spacing:-.01em;color:var(--ink-soft);line-height:1.5}
  table.kisiler td:not(.k-ad)+td::before{content:" · ";color:var(--gold)}
  table.kisiler td.k-ad::before{position:static;display:inline-block;width:auto;margin-right:.45rem}
  table.kisiler th,table.kisiler td{padding-right:0}
  table.kisiler thead th{width:auto!important}
  table.kisiler tr[hidden]{display:none}
}
/* Başlık sayfası (31 Aralık 2026): ansiklopedi düzeni. Metin ve İçindekiler tek beyaz kâğıtta, yan bilgiler yanında ince kutuda.
   Yazı boyu bilgisayarda ve telefonda ayrı belirlenir: --by-punto (bilgisayar 15px, telefon 16px). */
.by{--by-punto:.9375rem;font-family:var(--serif);font-size:var(--by-punto);line-height:1.55;
  display:grid;grid-template-columns:minmax(0,1fr) 16rem;gap:1.2rem;align-items:start}
main:has(.by){padding-block:1.6rem 3rem}
.by-kagit{background:var(--card);border:1px solid var(--rule);padding:2rem clamp(1.4rem,calc(12vw - 5.2rem),4rem) 2.4rem;min-width:0}
.by-kagit h1{font-size:2rem;margin:0 0 .3rem}
.by-alt{display:flex;flex-wrap:wrap;justify-content:space-between;gap:0 1.2rem;margin:0 0 1.1rem;padding-bottom:.7rem;border-bottom:1px solid var(--gold-logo);font-size:.875rem;font-style:italic;color:var(--ink-soft)}
.by .metin{max-width:none;font-size:inherit;line-height:inherit}
.by .metin p{margin:0 0 .75rem}
.by .metin h2{font-size:1.35rem;margin:1.7rem 0 .4rem}
.by .metin>p:first-child::first-letter,.by .metin>h2:first-child+p::first-letter{float:none;font-family:inherit;font-size:inherit;line-height:inherit;padding:0;color:inherit}
.by .giris{max-width:none;font-size:inherit;line-height:inherit;color:inherit}
.by .bk-giris{margin-bottom:0}
.by .metin .bk-ic{margin:1.2rem 0 0;padding-top:1rem;border-top:1px solid var(--rule)}
.by .metin .bk-ic h2{font-size:1.25rem;margin:0 0 .35rem}
.by .bk-ic ol{padding-left:1.4rem;line-height:1.4}
.by .bk-ic li{padding:.08rem 0}
.by .bk-ic ol ol{font-size:.96em;margin-bottom:.2rem}
.by ul.bk-oku{font-size:inherit}.by .bk-oku li{padding:.3rem 0}
.by .yol{font-size:.875rem;margin:0 0 .35rem}
.by-tanim{margin:0 0 .75rem;font-weight:600}
/* site içi arama: Başlıklar sayfasında hilalin üstünde */
#site-ara{position:relative;z-index:20;width:min(100%,29rem);margin:1.1rem auto .6rem}
#site-ara>svg{position:absolute;left:.85rem;top:.72rem;width:1.15rem;height:1.15rem;fill:none;stroke:var(--accent);stroke-width:1.8;stroke-linecap:round;pointer-events:none}
#site-ara input{width:100%;font:400 1rem/1.4 var(--sans);color:var(--ink);background:#fff;border:1px solid var(--gold-logo);border-radius:4px;padding:.55rem .8rem .55rem 2.6rem}
#site-ara input:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
#site-ara-sonuc{position:absolute;left:0;right:0;top:calc(100% + 4px);max-height:min(28rem,62vh);overflow-y:auto;background:#fff;border:1px solid var(--rule);border-radius:4px;box-shadow:0 18px 34px -20px rgba(20,30,50,.5);padding:.35rem 0 .5rem}
#site-ara-sonuc p{margin:.5rem .9rem .15rem;font-family:var(--display);font-style:italic;font-size:1.02rem;color:var(--gold)}
#site-ara-sonuc p.yok{font-family:var(--sans);font-style:normal;font-size:.95rem;color:var(--ink-soft)}
#site-ara-sonuc a{display:block;padding:.32rem .9rem;font-family:var(--sans);font-size:.95rem;line-height:1.35;color:var(--ink);text-decoration:none}
#site-ara-sonuc a:hover,#site-ara-sonuc a:focus{background:var(--accent-soft);color:var(--accent);outline:none}
#site-ara-sonuc small{display:block;font-size:.82rem;color:var(--ink-soft)}
/* düşünür sayfası: geçtiği başlıklar ve hakkındaki eserler */
.by .yan .ds-eserler{margin:0 0 1rem;padding-bottom:.7rem;border-bottom:1px solid var(--rule);font-family:var(--display);font-size:1.1rem}
.by .yan .ds-eserler .say{font-size:.9rem;color:var(--ink-soft);font-style:italic}
.by .metin .ds-bekle{font-style:italic;color:var(--ink-soft);margin:.4rem 0 0}
.by .bk-oku .eser-bilgi{display:block;font-size:.92em;color:var(--ink-soft)}
/* Kişiler sayfasında düşünürler: yalnız ad ve tarih; geniş ekranda iki sütun (yukarıdan aşağıya alfabetik) */
ul.ds-dizin{list-style:none;margin:.3rem 0 0;padding:0;columns:2;column-gap:3rem}
ul.ds-dizin li{break-inside:avoid;display:flex;align-items:baseline;justify-content:space-between;gap:1rem;padding:.42rem 0;border-bottom:1px solid var(--rule)}
ul.ds-dizin li[hidden]{display:none}
ul.ds-dizin a{color:var(--accent-ink);text-decoration:none}ul.ds-dizin a:hover{text-decoration:underline}
ul.ds-dizin span{flex:none;font-size:.9em;font-style:italic;color:var(--ink-soft);font-variant-numeric:tabular-nums}
@media (max-width:760px){ul.ds-dizin{columns:1}}
.by-alt:empty{padding:0}
/* ana sayfada arama, başlığın sağındaki boşlukta; dar ekranda altında */
/* ana sayfanın üstü (31 Aralık 2026): başlık, açıklama ve arama alt alta, sayfaya ortalı */
.pano-ust{text-align:center;padding:.9rem 0 .5rem}
.pano-ust .acik-not{max-width:46rem;margin:.2rem auto 0}.pano-ust .aciklama-kisa{text-align:left}
.pano-ust #site-ara{width:min(100%,36rem);margin:1rem auto 1.4rem;text-align:left}
#site-ara-sonuc p{line-height:1.3}
/* Kişiler, Eserler, Tezler ve Hakkında: başlık sayfalarının kâğıt düzeni; süzgeçler yan kutuda */
.by .by-alt .acik-not{margin:0;font-style:normal}.by .acik-not summary{font-size:.875rem}
.by-kagit>.tur-secici:first-of-type{margin-top:0}
.by .eser-bolum{border-top:0;margin-top:.6rem;padding-top:0}.by .sekme-bolum>h2{display:none}
.by table.kisiler,.by table.kisiler th{font-size:inherit}
.by .eser-ad,.by .eser-bilgi a.dis,.by table.kisiler td.k-ad{font-weight:400}
.by .eser-ad{font-size:inherit}.by a.eser-ad{color:var(--accent-ink)}
.by .tez-ad{font-family:inherit;font-size:inherit;font-weight:400;line-height:1.45}
.by .tez-kunye,.by .tez-yer,.by ul.eser-numarali .eser-bilgi{font-size:.84375rem;line-height:1.45}
.by .eser-ust{margin-top:0}
.by ul.eser-liste li{padding-block:.45rem}.by ul.eser-numarali li::before{top:.55rem}
.by aside.suzgec .secim-etiket{margin:.85rem 0 .3rem}.by aside.suzgec .secim-etiket:first-child{margin-top:0}
.by aside.suzgec .secim-ayrac{border-top:0;padding-top:0}
.by aside.suzgec .eser-konu-kap{max-width:none;margin:0}.by aside.suzgec .yz-kutu{margin:0}
.by aside.suzgec select,.by aside.suzgec input,.by aside.suzgec .yz-kutu summary{font-size:.875rem;padding-block:.42rem}
.by aside.suzgec .yz-liste{display:block;max-height:20rem;overflow-y:auto;margin:.4rem 0 0}
.by aside.suzgec .yz-liste button:not([hidden]){display:flex;width:100%;text-align:left}
.by-tek:has(.hakkinda){max-width:52rem;margin-inline:auto}
.by .hakkinda h1{padding-bottom:.7rem;margin-bottom:1rem;border-bottom:1px solid var(--gold-logo)}
.by .hk-giris{font-size:inherit;line-height:inherit}
.by .hk-izgara{grid-template-columns:repeat(2,minmax(0,1fr));gap:1.1rem 2rem}
.by .hk-izgara p{font-size:.90625rem;line-height:1.5}
@media (min-width:761px){.by table.kisiler td{padding-block:.42rem}.by table.kisiler td.k-ad::before{top:.6rem}}
.by aside.suzgec .yz-kutu summary{max-width:none}
@media (min-width:761px){.by-suz{display:block;position:relative;padding-right:17.2rem;min-height:28rem}
  /* süzgeç kutusu sayfa inerken ince üst şeridin altında durmayı sürdürür; ray bütün liste boyunca uzanır */
  .suz-ray{position:absolute;right:0;top:0;bottom:0;width:16rem}.by.by-suz aside.suzgec{position:sticky;max-height:calc(100vh - 5.6rem);overflow-y:auto}
  .by aside.yan{top:4.6rem}
  .by.by-suz .tez-sec button{padding-block:.12rem}}
@media (max-width:760px){.by.by-suz aside.suzgec{background:none;border:0;border-bottom:1px solid var(--rule);padding:0 0 1rem;margin-bottom:.6rem}
  .by .hk-izgara{grid-template-columns:1fr}
  .by aside.suzgec select,.by aside.suzgec input{font-size:1rem}}
/* kavramlar dizini: tek sütunlu kâğıt */
.by-tek{grid-template-columns:minmax(0,1fr)}
.by-tek .acik-not{margin:0;font-style:normal}
.by .liste{border-top:0}
.by .liste li{padding:.55rem 0}.by .liste li:last-child{border-bottom:0}
.by .liste .ad a{font-size:1.1rem}
.by .liste .alt-ad{font-size:.875rem}
.by .liste .aciklama{font-size:inherit;color:inherit}
.by .harf{font-size:1.2rem;margin:1rem 0 0}
.by aside.yan{position:static;background:var(--card);border:1px solid var(--rule);padding:1rem 1.1rem;font-size:.84375rem;line-height:1.4}
.by aside.yan h2{font-size:1.05rem;margin:0 0 .25rem}
.by aside.yan ul{gap:.22rem;margin-bottom:.95rem}.by aside.yan ul:last-child{margin-bottom:0}
@media (max-width:760px){
  .by{--by-punto:1rem;line-height:1.5;grid-template-columns:minmax(0,1fr);gap:.8rem;margin-inline:-8px}
  .by-kagit{padding:1.1rem 1rem 1.4rem}
  .by-kagit h1{font-size:1.65rem}
  .by aside.yan{padding:1rem;font-size:.9375rem}
}
/* Dergiler, Harita ve akademisyen sayfaları (31 Aralık 2026) */
.by aside.suzgec .d-arac{display:block;margin:0 0 .9rem}.by aside.suzgec .d-arac:last-child{margin-bottom:0}
.by aside.suzgec .k-ara{display:block;margin:0 0 .8rem}.by aside.suzgec .k-ara span{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}.by aside.suzgec .k-ara input{width:100%}
.by aside.suzgec .d-dizin-sec{display:grid;grid-template-columns:1fr 1fr}.by aside.suzgec .d-gonderim-sec{display:grid}
.by aside.suzgec label.d-sec{display:block;margin-top:.7rem;font-size:.84375rem}.by aside.suzgec label.d-sec select{display:block;width:100%;margin-top:.25rem;border-radius:4px;background:#fff}
.by ul.d-liste>li{padding:.8rem 0;grid-template-columns:minmax(0,1fr) 5.4rem;gap:.3rem 1rem}
.by .d-ad{font-family:inherit;font-size:1.0625rem;font-weight:400;color:var(--accent-ink)}
.by .d-sahip,.by .d-bilgi,.by details.d-makaleler{font-size:.8125rem}.by .d-bilgi{gap:.2rem .8rem;margin-top:.4rem;grid-template-columns:5.2rem minmax(0,1fr)}
.by .d-bilgi dt{font-size:.6875rem}.by .d-sayi b{font-size:1.5rem}
.by .d-sirala{font-size:.84375rem}
.by-genis .by-kagit{padding-inline:clamp(1rem,3vw,2.4rem)}
.by-genis .harita-kartlar{margin:.4rem 0 0}
@media (min-width:900px){.by-genis .harita-kartlar{grid-template-columns:repeat(4,minmax(0,1fr))}}
.by .d-aylar{display:grid;max-width:27rem;margin:0 0 .15rem}
.by .harita-alt{margin-bottom:.8rem}.by .ust-etiket{margin-top:0}
.by .kt-cizim-kap,.by .kb-kap,.by .ag-kap,.by .sy-ozet div{border-radius:2px}
.by-genis h2{font-size:1.35rem}
/* akademisyen tablosu: ad öne çıkar, öteki sütunlar küçük ve tek satır */
@media (min-width:761px){.by table.kisiler td:not(.k-ad){font-size:.8125rem;color:var(--ink-soft);padding-top:.52rem;padding-right:.8rem}.by table.kisiler th{font-size:.84375rem;padding-right:.8rem}
  table.kisiler th:nth-child(1){width:26%}table.kisiler th:nth-child(2){width:14%}table.kisiler th:nth-child(3){width:31%}table.kisiler th:nth-child(4){width:29%}
  .by table.kisiler a{text-decoration-color:transparent}.by table.kisiler a:hover{text-decoration-color:currentColor}}
@media (min-width:1000px){.by table.kisiler td{white-space:nowrap}}
.by-ak{grid-template-columns:minmax(0,1fr) 16rem}
.by-ak .ak-alt{align-items:center;font-size:.9375rem}.ak-bag{display:inline-flex;align-items:center;gap:.35rem;font-style:normal}
.ak-bag .kv2-ik b{height:1.5rem}.ak-bag .kv2-ik b img{height:1.15rem}.ak-bag .kv2-ik b.kv-i-yok img{height:.85rem}.ak-bag .kv2-ik b.kv-i-dergipark{font-size:1rem}.ak-bag .kv2-ik b.kv-i-web svg{width:1.1rem;height:1.1rem;margin:0}
.by-ak .yayin-panel{border:0;border-radius:0;box-shadow:none;background:none;padding:0;margin:0}
.by-ak .yp-bas h2{font-size:1.25rem}
.by-ak .yayin-liste li{padding-block:.45rem}.by-ak .yayin-liste li::before{top:.52rem;font-size:.78rem}
/* eser adları olabildiğince tek satıra sığsın: çerçevenin iç boşluğu dar, sıra sayısı üstteki yazıyla aynı hizada,
   kaydırma çubuğu çerçevenin sağ kenarında; liste satırları yine üstteki çizgiyle aynı yerde biter */
@media (min-width:761px){.by-ak .by-kagit{padding-inline:1.5rem}
  .by-ak .yayin-panel.boylu .yayin-liste{margin-right:-1.5rem;padding-right:.9rem;scrollbar-gutter:stable}}
.by-ak .yayin-liste li{padding-left:1.8rem}.by-ak .yayin-liste li::before{text-align:left;width:auto}
.by-ak .yt,.by-ak .tz-r{font-size:.6875rem}
.by-ak .yayin-liste .eser-bilgi{font-size:.84375rem;line-height:1.45}
/* Eserler ve Tezler listeleri akademisyen sayfasındaki yayın listesiyle aynı düzendedir: iç boşluk dar, etiketler künye
   satırında. Üç dört basamaklı sıra sayısı yalnızca kendi satırındaki adı biraz sağa iter. */
@media (min-width:761px){.by-suz .by-kagit{padding-inline:1.5rem}}
.by ul.eser-numarali li{padding-left:1.8rem}
.by ul.eser-numarali li::before,.by ul.tez-liste .tez-ad::before{position:static;display:inline-block;box-sizing:border-box;min-width:1.8rem;margin-left:-1.8rem;padding-right:.4rem;font-family:var(--sans);font-size:.78rem;color:var(--gold)}
.by ul.tez-liste li::before{content:none}.by ul.tez-liste .tez-ad::before{content:counter(es) "."}
.by ul.eser-numarali .yt,.by ul.tez-liste .tz-r{font-size:.6875rem}
.by ul.eser-numarali .m-kaynak{margin:0 .35rem 0 0}
.by-ak aside.yan .kb-kap,.by-ak aside.yan .kt-cizim-kap,.by-ak aside.yan .ag-kap{border:0;background:none;padding:0;margin:.2rem 0 1rem}
/* ilişki ağı sürüklenince kutusundan taşıp sayfaya yayılır; main sınırında kesilir ki yatay kaydırma çubuğu çıkmasın */
/* yalnız fareli geniş ekranda; telefonda ve dokunmatik ekranda ağ kutusunun içinde kalır */
@media (min-width:761px) and (pointer:fine){.by .ag-kap,.by .ag-tuval,.by .ag-tuval svg{overflow:visible}main:has(.ag-kap){overflow:clip}}
@media (max-width:760px){.by-ak{grid-template-columns:minmax(0,1fr)}.by ul.d-liste>li{grid-template-columns:minmax(0,1fr)}.by-genis .by-kagit{padding-inline:1rem}
  .by .d-sahip,.by .d-bilgi,.by details.d-makaleler,.by-ak .yayin-liste .eser-bilgi{font-size:.875rem}.by .d-bilgi{grid-template-columns:minmax(0,1fr)}
  /* telefonda sıra sayısı Kişiler listesindeki gibi adın hemen önündedir, satırlar soldan başlar */
  .by ul.eser-numarali li,.by-ak .yayin-liste li{padding-left:0}
  .by-ak .yayin-liste li::before{position:static;margin-right:.45rem}
  .by ul.eser-numarali li::before,.by ul.tez-liste .tez-ad::before{min-width:0;margin-left:0;padding-right:.45rem}}
@media print{.by{display:block;font-size:11pt}.by-kagit{border:0;padding:0}}
"""

# Kavramlar menüden çıkarıldı (14 Kasım 2026): kavram fişleri ve /kavramlar/ dizini duruyor, Başlıklar sayfasından bağlanıyor.
MENU = [("basliklar", "Başlıklar"), ("kisiler", "Kişiler"),
        ("eserler", "Eserler"), ("dergiler", "Dergiler"), ("harita", "Harita"), ("hakkinda", "Hakkında")]
TEZ_DOSYA = ROOT / "data" / "tez" / "tezler.json"
if TEZ_DOSYA.exists():
    MENU.insert([k for k, _ in MENU].index("eserler") + 1, ("tezler", "Tezler"))


GORSELLER = []   # (dosya yolu, üst yazı, başlık, alt yazı): derleme sonunda üretilir


def surum(yol_: str) -> str:
    """Betik ve dosya adreslerine içerik özetini ekler (?v=...). Dosya değişince adres de değişir,
    tarayıcılar eski kopyayı önbellekten kullanmaz."""
    import hashlib
    try:
        return hashlib.md5((ROOT / yol_).read_bytes()).hexdigest()[:8]
    except OSError:
        return "0"


def paylasim_gorseli(ad_: str, ust: str, baslik_: str, alt: str = "") -> str:
    GORSELLER.append((f"paylas/{ad_}.png", ust, baslik_, alt))
    return f"{SITE_URL}/paylas/{ad_}.png"


def ld(veri: dict) -> str:
    """schema.org yapılandırılmış verisi (JSON-LD). Arama motorları sayfanın ne olduğunu buradan okur."""
    veri = {"@context": "https://schema.org", **veri}
    return ('<script type="application/ld+json">' + json.dumps(veri, ensure_ascii=False).replace("</", "<\\/") + '</script>')


def ld_yayinci() -> dict:
    return {"@type": "Organization", "name": "dinfelsefesi.com.tr", "url": SITE_URL + "/",
            "logo": SITE_URL + "/static/img/logo-512.png?v=" + surum("static/img/logo-512.png")}


# Bazı dergilerin DOI'leri artık çalışmayan eski adreslere yönleniyor. Beytulhikme DergiPark'tan ayrılıp yayıncı
# değiştirince eski makaleler archived.beytulhikme.org adresine taşındı; 10.18491/beytulhikme.N DOI'si ise hâlâ
# kapanmış www.beytulhikme.org sayfasına gidiyor. Sayfalardaki bağlantı bu yüzden arşivdeki adrese çevrilir.
_OLU_DOI = [(re.compile(r'https://doi\.org/10\.18491/beytulhikme\.(\d+)\b', re.I),
             r'https://archived.beytulhikme.org/DergiTamDetay.aspx?ID=\1')]


def doi_baglanti_duzelt(h: str) -> str:
    for desen, yerine in _OLU_DOI:
        h = desen.sub(yerine, h)
    return h


def page(title: str, body: str, aktif: str = "", desc: str = SITE_TAGLINE, canonical: str = "",
         gorsel: str = "", og_tur: str = "website", jsonld: dict | None = None, dizinleme: bool = True) -> str:
    aktif = {"kavramlar": "basliklar", "ag": "harita", "kavram-tarihi": "harita", "kelime-bulutu": "harita",
             "sayilar": "harita"}.get(aktif, aktif)  # terim sayfaları menüde Başlıklar altında
    body = doi_baglanti_duzelt(body)
    canon = f'<link rel="canonical" href="{e(canonical)}">' if canonical else ""
    if jsonld:
        canon += ld(jsonld)
    og_baslik = title.removesuffix(f" · {SITE_NAME}")
    og = (f'<meta property="og:site_name" content="{e(SITE_NAME)}"><meta property="og:locale" content="tr_TR">'
          f'<meta property="og:type" content="{og_tur}"><meta property="og:title" content="{e(og_baslik)}">'
          f'<meta property="og:description" content="{e(desc)}">'
          + (f'<meta property="og:url" content="{e(canonical)}">' if canonical else "")
          + f'<meta property="og:image" content="{e(gorsel or SITE_URL + "/paylas/site.png")}">'
          f'<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">'
          f'<meta name="twitter:card" content="summary_large_image">'
          + (f'<meta name="twitter:site" content="@{X_HESABI}">' if X_HESABI_ACIK else '') +
          f'<meta name="twitter:title" content="{e(og_baslik)}"><meta name="twitter:description" content="{e(desc)}">'
          f'<meta name="twitter:image" content="{e(gorsel or SITE_URL + "/paylas/site.png")}">'
          f'<meta name="google-site-verification" content="google08c007317a4ad095">')
    robots = ('<meta name="robots" content="noindex,nofollow">' if NOINDEX
              else '<meta name="robots" content="noindex,follow">' if not dizinleme else "")
    menu = "".join(
        f'<a href="{SITE_URL}/{k + "/" if k else ""}"{" class=\"m-ana\"" if not k else ""}{" aria-current=\"page\"" if k == aktif else ""}>{a}</a>' for k, a in MENU)
    if NOINDEX:
        deneme = ('<div class="deneme"><div class="wrap">Deneme sürümü. İçerikler taslak hâlindedir ve '
                  'henüz yayımlanmamıştır.</div></div>')
    else:  # yayındaki sitede şerit yok (31.10.2026); iletişim adresi alt bilgide ve Hakkında sayfasında
        deneme = ""
    return f"""<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
{robots}
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
{canon}
{og}
<link rel="icon" href="{SITE_URL}/static/img/favicon.svg" type="image/svg+xml">
<link rel="icon" href="{SITE_URL}/favicon.ico" sizes="48x48">
<link rel="icon" href="{SITE_URL}/static/img/icon-192.png?v={surum('static/img/icon-192.png')}" sizes="192x192" type="image/png">
<link rel="apple-touch-icon" href="{SITE_URL}/static/img/apple-touch-icon.png?v={surum('static/img/apple-touch-icon.png')}">
<meta name="theme-color" content="#e3e7ed">
<link rel="alternate" type="application/rss+xml" title="{e(SITE_NAME)}" href="{SITE_URL}/rss.xml">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=EB+Garamond:ital,wght@0,400;0,500;1,400;1,500&family=Source+Sans+3:wght@400;600&family=Source+Serif+4:ital,opsz,wght@0,8..60,400;0,8..60,600;1,8..60,400&display=swap" rel="stylesheet">
<style>{CSS}</style>
<script src="{SITE_URL}/static/js/kaydir.js?v={surum('static/js/kaydir.js')}" defer></script>{SAYAC}
</head>
<body>
<header class="site"><div class="wrap">
  <a class="marka" href="{SITE_URL}/"><img class="marka-logo" src="{SITE_URL}/static/img/logo.svg" alt="" width="44" height="44"><span class="marka-yazi"><b>{e(SITE_NAME)}</b><small>Türkçe başvuru kaynağı</small></span></a>
  <nav class="ana" aria-label="Ana menü">{menu}</nav>
</div></header>
{deneme}
<main><div class="wrap">
{body}
</div></main>
<footer class="site"><div class="wrap">
  <p>© {YIL} <span class="alan"><a href="{SITE_URL}/">dinfelsefesi.com.tr</a> · </span>Din felsefesi için Türkçe başvuru kaynağı</p>
  {f'<p class="iletisim">{X_SIMGE_HTML}</p>' if X_SIMGE_HTML else ''}
</div></footer>
<script>
(function(){{var b=document.body,son=window.scrollY,tel=window.matchMedia('(max-width:760px)');
function bak(){{var y=window.scrollY;
  /* iki eşik: şerit incelince sayfa kısalır ve kaydırma konumu geriye itilebilir; tek eşikte şerit titrerdi */
  if(y>90)b.classList.add('ust-ince');else if(y<20)b.classList.remove('ust-ince');
  if(tel.matches){{if(y>son+4&&y>140)b.classList.add('ust-gizli');else if(y<son-4||y<140)b.classList.remove('ust-gizli')}}
  else b.classList.remove('ust-gizli');son=y}}
window.addEventListener('scroll',bak,{{passive:true}});bak()}})();
</script>
</body>
</html>"""


SAYFALAR = []  # site haritasına girecek sayfalar (yönlendirmeler hariç)


_ATLA_ETIKET = re.compile(r"<(script|style|pre|code|textarea)\b", re.I)
_BLOK = re.compile(r"</?(p|li|h[1-6]|div|td|th|dt|dd|section|article|blockquote|figcaption|ul|ol|br)\b", re.I)
_KESME = re.compile(r"(?:(?<=\w)|^)(?:'|&#x27;|&#39;)(?=\w)")  # ^: bağlantıdan hemen sonra gelen ek (Plantinga</a>'nın)
_TIRNAK = re.compile(r'"|&quot;|&#34;')


def dizgi_tirnaklari(html: str) -> str:
    """Yalnız sayfada görünen metinde düz işaretleri dizgi işaretlerine çevirir: Tanrı'nın -> Tanrı’nın,
    "Gizli Teoloji" -> “Gizli Teoloji”. Etiketlerin içine (öznitelikler, adresler, data-ara), betiklere,
    biçem bloklarına ve kod bloklarına dokunulmaz; veri dosyaları değişmez."""
    parcalar = re.split(r"(<[^>]*>)", html)
    atla, acik = None, False  # acik: son yazılan tırnak açılış mıydı (etiketle bölünmüş tırnak çiftleri için)
    for i, p in enumerate(parcalar):
        if p.startswith("<"):
            if atla:
                if re.match(rf"</{atla}\b", p, re.I):
                    atla = None
            else:
                m = _ATLA_ETIKET.match(p)
                if m and not p.endswith("/>"):
                    atla = m.group(1).lower()
                elif _BLOK.match(p):
                    acik = False
            continue
        if atla or not p.strip():
            continue
        p = _KESME.sub("’", p)
        cikti, son = [], 0
        for m in _TIRNAK.finditer(p):
            onceki = p[m.start() - 1] if m.start() else ""
            sonraki = p[m.end()] if m.end() < len(p) else ""
            if onceki and (onceki.isspace() or onceki in "([{—–-/"):
                ac = True
            elif onceki:
                ac = False
            elif sonraki and sonraki.isspace():
                ac = False
            else:  # etiket sınırında: önceki tırnağın tersi
                ac = not acik
            cikti.append(p[son:m.start()] + ("“" if ac else "”"))
            son, acik = m.end(), ac
        cikti.append(p[son:])
        parcalar[i] = "".join(cikti)
    return "".join(parcalar)


def yaz(yol_: str, icerik: str):
    p = OUT / yol_ / "index.html" if yol_ else OUT / "index.html"
    p.parent.mkdir(parents=True, exist_ok=True)
    icerik = dizgi_tirnaklari(icerik)
    p.write_text(icerik, encoding="utf-8")
    if 'http-equiv="refresh"' not in icerik:
        SAYFALAR.append(yol_)


# ---------------------------------------------------------------- makaleler

def entry_url(m: dict) -> str:
    return f"{SITE_URL}/makale/{m['slug']}/"


GUN_ADLARI = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


def bugun() -> str:
    """Günün makalesi için 'bugün'. Yeni günün makalesi İstanbul saatiyle akşam 18.00'den itibaren yayımlanır
    (akşam derlemeleri 18.07'den sonra başlar); bu yüzden saate 6 saat eklenerek gün hesaplanır."""
    from datetime import timedelta
    from zoneinfo import ZoneInfo
    return os.environ.get("BUGUN") or (datetime.now(ZoneInfo("Europe/Istanbul")) + timedelta(hours=6)).date().isoformat()


def gercek_gun() -> str:
    """İstanbul saatiyle takvim günü (bugun() akşam altıda ertesi güne geçer)."""
    from zoneinfo import ZoneInfo
    return os.environ.get("BUGUN") or datetime.now(ZoneInfo("Europe/Istanbul")).date().isoformat()


def gunleri_ata(items) -> list:
    """Her tanıtımın bir 'gun'ü vardır; olmayanlara son atanmış günden sonraki günler sırayla verilir.
    Bugüne kadar gelmiş olanlar yeniden eskiye doğru döndürülür."""
    from datetime import date, timedelta
    atanmis = [m["gun"] for m in items if m.get("gun")]
    son = date.fromisoformat(max(atanmis)) if atanmis else date.fromisoformat(bugun()) - timedelta(days=1)
    for m in items:
        if not m.get("gun"):
            son += timedelta(days=1)
            m["gun"] = son.isoformat()
    b = bugun()
    return sorted([m for m in items if m["gun"] <= b], key=lambda m: m["gun"], reverse=True)


def gun_metni(iso: str) -> str:
    d = datetime.strptime(iso, "%Y-%m-%d")
    return f"{tr_date(iso)}, {GUN_ADLARI[d.weekday()]}"


def makale_dili(m: dict) -> str:
    return (m.get("lang") or ("en" if m.get("title_en") else "tr")).lower()


def rozetler(m: dict) -> str:
    dil = makale_dili(m)
    r = f' <span class="rozet" title="Makalenin dili: {"Türkçe" if dil == "tr" else "İngilizce" if dil == "en" else dil.upper()}">{e(dil.upper())}</span>'
    if m.get("open_access") == "evet":
        r += ' <span class="rozet ae-rozet">Açık erişim</span>'
    return r


def makale_satiri(m: dict) -> str:
    return f"""<article class="makale">
  <time datetime="{e(m['gun'])}">{tr_date(m['gun'])}<span class="gun-adi">{GUN_ADLARI[datetime.strptime(m['gun'], "%Y-%m-%d").weekday()]}</span></time>
  <div>
    <h3><a href="{entry_url(m)}">{e(m['title_tr'])}</a></h3>
    <p class="orij">{e(m.get('title_en', ''))}{rozetler(m)}</p>
    <p class="kunye">{e(m['authors'])} · {e(m['journal'])}{', ' + e(m['year']) if m.get('year') else ''}</p>
    <p class="ozet">{e(m['lead'])}</p>
  </div>
</article>"""


def render_makaleler(items) -> str:
    body = ('<p class="ust-etiket">Günün makalesi</p><h1>Günün makaleleri</h1>'
            '<p class="giris">Her gün din felsefesi dergilerinde yayımlanmış bir makale, Türkçe tanıtımıyla öne çıkarılır. '
            'Önceki günlerin makaleleri aşağıda, öne çıkarıldıkları günle birlikte yer almaktadır.</p>'
            + "".join(makale_satiri(m) for m in items))
    return page(f"Günün makaleleri · {SITE_NAME}", body, "", canonical=f"{SITE_URL}/gunun-makalesi/")


def yonlendirme(hedef: str) -> str:
    return (f'<!doctype html><meta charset="utf-8"><title>Taşındı</title>'
            f'<meta http-equiv="refresh" content="0; url={hedef}"><link rel="canonical" href="{hedef}">'
            f'<p><a href="{hedef}">{hedef}</a></p>')


def render_makale(m: dict) -> str:
    oa = {"evet": "Açık erişim", "hayır": "Abonelik gerekli"}.get(m.get("open_access", ""), "")
    link = m.get("doi") and f"https://doi.org/{m['doi']}" or m.get("url", "")
    body = f"""
<article class="dar">
  <p class="yol"><a href="{SITE_URL}/gunun-makalesi/">Günün makaleleri</a> <span aria-hidden="true">›</span> <time datetime="{e(m['gun'])}">{gun_metni(m['gun'])}</time></p>
  <h1>{e(m['title_tr'])}</h1>
  {('<p class="giris"><em>' + e(m['title_en']) + '</em></p>') if m.get('title_en') else ''}
  <div class="kutu"><dl>
    <dt>Yazar</dt><dd>{e(m['authors'])}</dd>
    <dt>Dergi</dt><dd>{e(m['journal'])}{', ' + e(m['year']) if m.get('year') else ''}</dd>
    <dt>Kaynak</dt><dd><a href="{e(link)}" rel="noopener">{"DOI" if m.get("doi") else "DergiPark" if "dergipark.org.tr" in link else "Makalenin sayfası"}</a>{(' · ' + oa) if oa else ''}</dd>
  </dl></div>
  {'<p class="oz-etiket">ÖZ</p>' if m.get('otomatik') else ''}
  <div class="metin">
    {paragraphs(m['summary_tr'])}
    {('<h2>Neden önemli</h2>' + paragraphs(m.get('why_tr', ''))) if m.get('why_tr') else ''}
  </div>
  <p class="tam-metin">{f'<a href="{e(link)}" rel="noopener">Makalenin tam metni{" (açık erişim)" if oa == "Açık erişim" else ""} →</a>' if link else '<span></span>'}{paylas_dugmesi(m)}</p>
  <div class="etiketler">{''.join(f'<span>#{e(t)}</span>' for t in m.get('tags', []))}</div>
</article>{ATIF_JS}"""
    gorsel = paylasim_gorseli(f"makale-{m['slug']}", f"Günün makalesi · {tr_date(m['gun'])}", m["title_tr"],
                              f"{m.get('authors', '')} · {m.get('journal', '')}{', ' + str(m['year']) if m.get('year') else ''}")
    kaynak = {"@type": "ScholarlyArticle", "name": m.get("title_en") or m["title_tr"],
              "author": [{"@type": "Person", "name": a.strip()} for a in re.split(r",| ve | and ", m.get("authors", "")) if a.strip()]}
    if m.get("journal"):
        kaynak["isPartOf"] = {"@type": "Periodical", "name": m["journal"]}
    if m.get("year"):
        kaynak["datePublished"] = str(m["year"])
    if m.get("doi"):
        kaynak["sameAs"] = f"https://doi.org/{m['doi']}"
    elif m.get("url"):
        kaynak["sameAs"] = m["url"]
    jl = {"@type": "Article", "headline": m["title_tr"], "description": m["lead"], "url": entry_url(m), "inLanguage": "tr",
          "datePublished": m.get("gun") or m.get("date"), "publisher": ld_yayinci(), "image": gorsel, "about": kaynak}
    return page(f"{m['title_tr']} · {SITE_NAME}", body, "", desc=m["lead"], canonical=entry_url(m), gorsel=gorsel,
                og_tur="article", jsonld=jl)


# ---------------------------------------------------------------- başlıklar

# Ana başlıklar bu tematik kümelerde gösterilir. Kümeler yalnızca görsel ayraçtır, kendi sayfaları yoktur.
KUMELER = [("disiplin", "Disiplin"), ("tanri", "Tanrı"), ("bilgi-dil", "Bilgi ve dil"), ("insan-deger", "İnsan ve değer"),
           ("din-bilim-kultur", "Din, bilim ve kültür")]


def kumeli_basliklar():
    """[(küme adı, [ana başlık kimlikleri])]; kümesi belirtilmemiş başlıklar sona eklenir."""
    anas = ana_basliklar()
    out = []
    for kk, kad in KUMELER:
        ks = [k for k in anas if FIS[("baslik", k)].get("kume") == kk]
        if ks:
            out.append((kad, ks))
    kalan = [k for k in anas if FIS[("baslik", k)].get("kume") not in dict(KUMELER)]
    if kalan:
        out.append(("Diğer", kalan))
    return out


def ana_basliklar():
    return sorted([k for (t, k), h in FIS.items() if t == "baslik" and not h.get("ust_baslik")],
                  key=lambda k: FIS[("baslik", k)].get("sira", 99))


def alt_dolu(a) -> bool:
    """Alt başlığın fişi var ve ona bağlı içerik ya da metin bulunuyorsa dolu sayılır."""
    return ("baslik", a) in FIS and bool(bagli_fisler(a) or FIS[("baslik", a)].get("_govde"))


BASLIK_RESIM = {
    "din-felsefesi-tanim-yontem-tarih": (
        "<svg viewBox=\"0 0 320 160\" role=\"img\" aria-hidden=\"true\" xmlns=\"http://www.w3.org/2000/svg\"><path d=\"M30 120 H290\" stroke=\"var(--ink-soft)\" stroke-opacity=\"0.5\" stroke-width=\"1.4\" fill=\"none\" /><circle cx=\"52\" cy=\"120\" r=\"5\" fill=\"var(--ink-soft)\" fill-opacity=\"1\"/><circle cx=\"100\" cy=\"120\" r=\"7\" fill=\"var(--gold)\" fill-opacity=\"1\"/><circle cx=\"150\" cy=\"120\" r=\"9\" fill=\"var(--accent)\" fill-opacity=\"1\"/><circle cx=\"205\" cy=\"120\" r=\"11\" fill=\"var(--gold)\" fill-opacity=\"1\"/><circle cx=\"262\" cy=\"120\" r=\"13\" fill=\"var(--accent)\" fill-opacity=\"1\"/><rect x=\"110\" y=\"36\" width=\"48\" height=\"46\" rx=\"3\" fill=\"var(--accent)\" fill-opacity=\"1\"/><rect x=\"162\" y=\"36\" width=\"48\" height=\"46\" rx=\"3\" fill=\"var(--gold)\" fill-opacity=\"1\"/><path d=\"M158 36 V82\" stroke=\"#fff\" stroke-opacity=\"0.9\" stroke-width=\"2\" fill=\"none\" /></svg>"),
    "tanri-tasavvurlari": (
        "<svg viewBox=\"0 0 320 160\" role=\"img\" aria-hidden=\"true\" xmlns=\"http://www.w3.org/2000/svg\"><circle cx=\"160\" cy=\"80\" r=\"15\" fill=\"var(--accent)\" fill-opacity=\"1\"/><circle cx=\"160\" cy=\"80\" r=\"34\" fill=\"none\" stroke=\"var(--accent)\" stroke-width=\"1.4\" stroke-opacity=\"0.5\"/><circle cx=\"160\" cy=\"80\" r=\"56\" fill=\"none\" stroke=\"var(--ink-soft)\" stroke-width=\"1.2\" stroke-opacity=\"0.35\"/><circle cx=\"160\" cy=\"24\" r=\"7\" fill=\"var(--gold)\" fill-opacity=\"1\"/><circle cx=\"216\" cy=\"80\" r=\"7\" fill=\"var(--accent)\" fill-opacity=\"1\"/><path d=\"M104 70 L116 90 H92 Z\" fill=\"var(--gold)\"/><rect x=\"150\" y=\"128\" width=\"20\" height=\"20\" rx=\"2\" fill=\"var(--ink-soft)\" fill-opacity=\"0.55\"/><circle cx=\"113\" cy=\"118\" r=\"5\" fill=\"var(--ink-soft)\" fill-opacity=\"0.5\"/><circle cx=\"207\" cy=\"40\" r=\"5\" fill=\"var(--ink-soft)\" fill-opacity=\"0.5\"/></svg>"),
    "tanrinin-sifatlari": (
        "<svg viewBox=\"0 0 320 160\" role=\"img\" aria-hidden=\"true\" xmlns=\"http://www.w3.org/2000/svg\"><circle cx=\"160\" cy=\"80\" r=\"18\" fill=\"var(--accent)\" fill-opacity=\"1\"/><path d=\"M160 80 L160 26 M160 80 L212 50 M160 80 L212 110 M160 80 L160 134 M160 80 L108 110 M160 80 L108 50\" stroke=\"var(--ink-soft)\" stroke-opacity=\"0.45\" stroke-width=\"1.4\" fill=\"none\" /><circle cx=\"160\" cy=\"24\" r=\"8\" fill=\"var(--gold)\" fill-opacity=\"1\"/><circle cx=\"214\" cy=\"49\" r=\"7\" fill=\"var(--accent)\" fill-opacity=\"1\"/><circle cx=\"214\" cy=\"111\" r=\"8\" fill=\"var(--gold)\" fill-opacity=\"1\"/><circle cx=\"160\" cy=\"136\" r=\"7\" fill=\"var(--accent)\" fill-opacity=\"1\"/><circle cx=\"106\" cy=\"111\" r=\"7\" fill=\"var(--gold)\" fill-opacity=\"1\"/><circle cx=\"106\" cy=\"49\" r=\"8\" fill=\"var(--accent)\" fill-opacity=\"1\"/><circle cx=\"160\" cy=\"80\" r=\"30\" fill=\"none\" stroke=\"var(--gold)\" stroke-width=\"1.2\" stroke-opacity=\"0.5\"/></svg>"),
    "tanri-alem-iliskisi": (
        "<svg viewBox=\"0 0 320 160\" role=\"img\" aria-hidden=\"true\" xmlns=\"http://www.w3.org/2000/svg\"><circle cx=\"160\" cy=\"34\" r=\"17\" fill=\"var(--accent)\" fill-opacity=\"1\"/><circle cx=\"160\" cy=\"34\" r=\"28\" fill=\"none\" stroke=\"var(--gold)\" stroke-width=\"1.3\" stroke-opacity=\"0.6\"/><path d=\"M160 62 V104\" stroke=\"var(--ink-soft)\" stroke-opacity=\"0.6\" stroke-width=\"1.6\" fill=\"none\" stroke-dasharray=\"4 4\"/><path d=\"M154 98 L160 108 L166 98 Z\" fill=\"var(--ink-soft)\" fill-opacity=\".6\"/><circle cx=\"160\" cy=\"128\" r=\"10\" fill=\"none\" stroke=\"var(--accent)\" stroke-width=\"2\" stroke-opacity=\"1\"/><circle cx=\"160\" cy=\"128\" r=\"22\" fill=\"none\" stroke=\"var(--gold)\" stroke-width=\"1.4\" stroke-opacity=\"0.7\"/><circle cx=\"160\" cy=\"128\" r=\"28\" fill=\"none\" stroke=\"var(--ink-soft)\" stroke-width=\"1.2\" stroke-opacity=\"0.35\"/></svg>"),
    "tanrinin-varliginin-delilleri": (
        "<svg viewBox=\"0 0 320 160\" role=\"img\" aria-hidden=\"true\" xmlns=\"http://www.w3.org/2000/svg\"><rect x=\"66\" y=\"112\" width=\"188\" height=\"18\" rx=\"2\" fill=\"var(--accent)\" fill-opacity=\"0.9\"/><rect x=\"98\" y=\"86\" width=\"156\" height=\"18\" rx=\"2\" fill=\"var(--accent)\" fill-opacity=\"0.7\"/><rect x=\"130\" y=\"60\" width=\"124\" height=\"18\" rx=\"2\" fill=\"var(--accent)\" fill-opacity=\"0.5\"/><rect x=\"162\" y=\"34\" width=\"92\" height=\"18\" rx=\"2\" fill=\"var(--accent)\" fill-opacity=\"0.3\"/><circle cx=\"100\" cy=\"52\" r=\"11\" fill=\"var(--gold)\" fill-opacity=\"1\"/><path d=\"M100 66 V80 M100 80 L94 74 M100 80 L106 74\" stroke=\"var(--gold)\" stroke-opacity=\"1\" stroke-width=\"2\" fill=\"none\" /></svg>"),
    "teizme-yonelik-itirazlar": (
        "<svg viewBox=\"0 0 320 160\" role=\"img\" aria-hidden=\"true\" xmlns=\"http://www.w3.org/2000/svg\"><circle cx=\"160\" cy=\"80\" r=\"38\" fill=\"var(--accent)\" fill-opacity=\"0.9\"/><path d=\"M118 118 L202 42\" stroke=\"var(--gold)\" stroke-width=\"9\" stroke-linecap=\"round\"/><circle cx=\"160\" cy=\"80\" r=\"56\" fill=\"none\" stroke=\"var(--ink-soft)\" stroke-width=\"1.3\" stroke-opacity=\"0.4\"/><circle cx=\"62\" cy=\"80\" r=\"6\" fill=\"var(--ink-soft)\" fill-opacity=\"0.5\"/><circle cx=\"258\" cy=\"80\" r=\"6\" fill=\"var(--ink-soft)\" fill-opacity=\"0.5\"/></svg>"),
    "kotuluk-problemi": (
        "<svg viewBox=\"0 0 320 160\" role=\"img\" aria-hidden=\"true\" xmlns=\"http://www.w3.org/2000/svg\"><path d=\"M160 30 V132 M120 132 H200\" stroke=\"var(--ink-soft)\" stroke-opacity=\"0.7\" stroke-width=\"2.4\" fill=\"none\" /><path d=\"M84 52 L236 38\" stroke=\"var(--accent)\" stroke-width=\"3\" stroke-linecap=\"round\"/><circle cx=\"160\" cy=\"45\" r=\"5\" fill=\"var(--gold)\" fill-opacity=\"1\"/><path d=\"M84 52 L66 96 M84 52 L102 96 M236 38 L218 82 M236 38 L254 82\" stroke=\"var(--ink-soft)\" stroke-opacity=\"0.55\" stroke-width=\"1.2\" fill=\"none\" /><path d=\"M62 96 H106 A22 14 0 0 1 62 96Z\" fill=\"var(--accent)\"/><path d=\"M214 82 H258 A22 14 0 0 1 214 82Z\" fill=\"var(--gold)\"/><circle cx=\"84\" cy=\"88\" r=\"6\" fill=\"var(--gold)\" fill-opacity=\"1\"/></svg>"),
    "vahiy-ve-nubuvvet": (
        "<svg viewBox=\"0 0 320 160\" role=\"img\" aria-hidden=\"true\" xmlns=\"http://www.w3.org/2000/svg\"><circle cx=\"160\" cy=\"26\" r=\"11\" fill=\"var(--gold)\"/><path d=\"M160 44 V86 M138 42 L118 80 M182 42 L202 80\" stroke=\"var(--gold)\" stroke-opacity=\"0.75\" stroke-width=\"2\" fill=\"none\" stroke-dasharray=\"5 5\"/><path d=\"M160 104 Q122 86 84 98 V138 Q122 126 160 142 Z\" fill=\"var(--accent)\"/><path d=\"M160 104 Q198 86 236 98 V138 Q198 126 160 142 Z\" fill=\"var(--accent)\" fill-opacity=\"0.75\"/><path d=\"M160 104 V142\" stroke=\"#fff\" stroke-opacity=\"0.9\" stroke-width=\"2\" fill=\"none\"/></svg>"),
    "din-epistemolojisi": (
        "<svg viewBox=\"0 0 320 160\" role=\"img\" aria-hidden=\"true\" xmlns=\"http://www.w3.org/2000/svg\"><rect x=\"60\" y=\"122\" width=\"38\" height=\"18\" rx=\"2\" fill=\"var(--accent)\" fill-opacity=\"0.9\"/><rect x=\"102\" y=\"122\" width=\"38\" height=\"18\" rx=\"2\" fill=\"var(--accent)\" fill-opacity=\"0.9\"/><rect x=\"144\" y=\"122\" width=\"38\" height=\"18\" rx=\"2\" fill=\"var(--accent)\" fill-opacity=\"0.9\"/><rect x=\"186\" y=\"122\" width=\"38\" height=\"18\" rx=\"2\" fill=\"var(--accent)\" fill-opacity=\"0.9\"/><rect x=\"228\" y=\"122\" width=\"38\" height=\"18\" rx=\"2\" fill=\"var(--accent)\" fill-opacity=\"0.9\"/><rect x=\"81\" y=\"100\" width=\"38\" height=\"18\" rx=\"2\" fill=\"var(--accent)\" fill-opacity=\"0.7\"/><rect x=\"123\" y=\"100\" width=\"38\" height=\"18\" rx=\"2\" fill=\"var(--accent)\" fill-opacity=\"0.7\"/><rect x=\"165\" y=\"100\" width=\"38\" height=\"18\" rx=\"2\" fill=\"var(--accent)\" fill-opacity=\"0.7\"/><rect x=\"207\" y=\"100\" width=\"38\" height=\"18\" rx=\"2\" fill=\"var(--accent)\" fill-opacity=\"0.7\"/><rect x=\"102\" y=\"78\" width=\"38\" height=\"18\" rx=\"2\" fill=\"var(--accent)\" fill-opacity=\"0.5\"/><rect x=\"144\" y=\"78\" width=\"38\" height=\"18\" rx=\"2\" fill=\"var(--accent)\" fill-opacity=\"0.5\"/><rect x=\"186\" y=\"78\" width=\"38\" height=\"18\" rx=\"2\" fill=\"var(--accent)\" fill-opacity=\"0.5\"/><rect x=\"123\" y=\"56\" width=\"38\" height=\"18\" rx=\"2\" fill=\"var(--gold)\" fill-opacity=\"0.85\"/><rect x=\"165\" y=\"56\" width=\"38\" height=\"18\" rx=\"2\" fill=\"var(--gold)\" fill-opacity=\"0.85\"/><rect x=\"144\" y=\"34\" width=\"38\" height=\"18\" rx=\"2\" fill=\"var(--gold)\" fill-opacity=\"0.55\"/></svg>"),
    "dini-tecrube": (
        "<svg viewBox=\"0 0 320 160\" role=\"img\" aria-hidden=\"true\" xmlns=\"http://www.w3.org/2000/svg\"><circle cx=\"160\" cy=\"80\" r=\"11\" fill=\"var(--gold)\" fill-opacity=\"1\"/><circle cx=\"160\" cy=\"80\" r=\"26\" fill=\"none\" stroke=\"var(--accent)\" stroke-width=\"1.6\" stroke-opacity=\"0.8\"/><circle cx=\"160\" cy=\"80\" r=\"44\" fill=\"none\" stroke=\"var(--accent)\" stroke-width=\"1.6\" stroke-opacity=\"0.55\"/><circle cx=\"160\" cy=\"80\" r=\"62\" fill=\"none\" stroke=\"var(--accent)\" stroke-width=\"1.6\" stroke-opacity=\"0.35\"/><circle cx=\"160\" cy=\"80\" r=\"80\" fill=\"none\" stroke=\"var(--accent)\" stroke-width=\"1.6\" stroke-opacity=\"0.2\"/><path d=\"M30 80 Q50 60 70 80 T110 80\" stroke=\"var(--ink-soft)\" stroke-opacity=\"0.4\" stroke-width=\"1.3\" fill=\"none\" /><path d=\"M210 80 Q230 100 250 80 T290 80\" stroke=\"var(--ink-soft)\" stroke-opacity=\"0.4\" stroke-width=\"1.3\" fill=\"none\" /></svg>"),
    "din-dili": (
        "<svg viewBox=\"0 0 320 160\" role=\"img\" aria-hidden=\"true\" xmlns=\"http://www.w3.org/2000/svg\"><path d=\"M50 36 H170 A12 12 0 0 1 182 48 V88 A12 12 0 0 1 170 100 H100 L74 124 V100 H62 A12 12 0 0 1 50 88 V48 A12 12 0 0 1 62 36Z\" fill=\"var(--accent)\"/><path d=\"M150 62 H258 A12 12 0 0 1 270 74 V112 A12 12 0 0 1 258 124 H246 V146 L222 124 H150 A12 12 0 0 1 138 112 V74 A12 12 0 0 1 150 62Z\" fill=\"var(--gold)\" fill-opacity=\".9\"/><path d=\"M66 56 H156\" stroke=\"#fff\" stroke-opacity=\"0.85\" stroke-width=\"3\" fill=\"none\" stroke-linecap=\"round\"/><path d=\"M66 72 H130\" stroke=\"#fff\" stroke-opacity=\"0.85\" stroke-width=\"3\" fill=\"none\" stroke-linecap=\"round\"/><path d=\"M160 86 H250\" stroke=\"#fff\" stroke-opacity=\"0.85\" stroke-width=\"3\" fill=\"none\" stroke-linecap=\"round\"/><path d=\"M160 102 H220\" stroke=\"#fff\" stroke-opacity=\"0.85\" stroke-width=\"3\" fill=\"none\" stroke-linecap=\"round\"/></svg>"),
    "insan-tasavvurlari": (
        "<svg viewBox=\"0 0 320 160\" role=\"img\" aria-hidden=\"true\" xmlns=\"http://www.w3.org/2000/svg\"><circle cx=\"100\" cy=\"52\" r=\"18\" fill=\"var(--accent)\" fill-opacity=\"1\"/><path d=\"M64 120 A36 36 0 0 1 136 120 Z\" fill=\"var(--accent)\"/><path d=\"M160 96 H190 M190 96 L240 60 M190 96 L240 132\" stroke=\"var(--ink-soft)\" stroke-opacity=\"0.55\" stroke-width=\"1.8\" fill=\"none\" /><circle cx=\"246\" cy=\"56\" r=\"8\" fill=\"var(--gold)\" fill-opacity=\"1\"/><circle cx=\"246\" cy=\"136\" r=\"8\" fill=\"var(--accent)\" fill-opacity=\"1\"/><circle cx=\"196\" cy=\"96\" r=\"5\" fill=\"var(--ink-soft)\" fill-opacity=\"0.6\"/></svg>"),
    "din-ve-ahlak": (
        "<svg viewBox=\"0 0 320 160\" role=\"img\" aria-hidden=\"true\" xmlns=\"http://www.w3.org/2000/svg\"><circle cx=\"160\" cy=\"80\" r=\"52\" fill=\"none\" stroke=\"var(--accent)\" stroke-width=\"2.5\" stroke-opacity=\"1\"/><circle cx=\"160\" cy=\"80\" r=\"44\" fill=\"none\" stroke=\"var(--ink-soft)\" stroke-width=\"0.8\" stroke-opacity=\"0.3\"/><path d=\"M160 36 L172 80 L160 124 L148 80 Z\" fill=\"var(--gold)\"/><path d=\"M160 36 L172 80 L148 80 Z\" fill=\"var(--accent)\"/><circle cx=\"160\" cy=\"80\" r=\"5\" fill=\"#fff\" fill-opacity=\"1\"/><path d=\"M160 22 L160 30\" stroke=\"var(--ink-soft)\" stroke-opacity=\"0.55\" stroke-width=\"1.5\" fill=\"none\" /><path d=\"M160 130 L160 138\" stroke=\"var(--ink-soft)\" stroke-opacity=\"0.55\" stroke-width=\"1.5\" fill=\"none\" /><path d=\"M102 80 L110 80\" stroke=\"var(--ink-soft)\" stroke-opacity=\"0.55\" stroke-width=\"1.5\" fill=\"none\" /><path d=\"M210 80 L218 80\" stroke=\"var(--ink-soft)\" stroke-opacity=\"0.55\" stroke-width=\"1.5\" fill=\"none\" /></svg>"),
    "olum-ve-otesi": (
        "<svg viewBox=\"0 0 320 160\" role=\"img\" aria-hidden=\"true\" xmlns=\"http://www.w3.org/2000/svg\"><path d=\"M104 134 V82 A56 56 0 0 1 216 82 V134 Z\" fill=\"var(--accent)\" fill-opacity=\".92\"/><path d=\"M132 134 V90 A28 28 0 0 1 188 90 V134 Z\" fill=\"#eef1f5\"/><circle cx=\"160\" cy=\"76\" r=\"9\" fill=\"var(--gold)\" fill-opacity=\"1\"/><path d=\"M40 134 H280\" stroke=\"var(--ink-soft)\" stroke-opacity=\"0.5\" stroke-width=\"1.4\" fill=\"none\" /><circle cx=\"60\" cy=\"48\" r=\"4\" fill=\"var(--ink-soft)\" fill-opacity=\"0.45\"/><circle cx=\"262\" cy=\"40\" r=\"3.5\" fill=\"var(--ink-soft)\" fill-opacity=\"0.45\"/><circle cx=\"240\" cy=\"64\" r=\"3\" fill=\"var(--gold)\" fill-opacity=\"0.7\"/></svg>"),
    "din-ve-bilim": (
        "<svg viewBox=\"0 0 320 160\" role=\"img\" aria-hidden=\"true\" xmlns=\"http://www.w3.org/2000/svg\"><circle cx=\"160\" cy=\"80\" r=\"10\" fill=\"var(--gold)\" fill-opacity=\"1\"/><ellipse cx=\"160\" cy=\"80\" rx=\"82\" ry=\"26\" fill=\"none\" stroke=\"var(--accent)\" stroke-width=\"2\" stroke-opacity=\".75\" transform=\"rotate(0 160 80)\"/><ellipse cx=\"160\" cy=\"80\" rx=\"82\" ry=\"26\" fill=\"none\" stroke=\"var(--accent)\" stroke-width=\"2\" stroke-opacity=\".75\" transform=\"rotate(60 160 80)\"/><ellipse cx=\"160\" cy=\"80\" rx=\"82\" ry=\"26\" fill=\"none\" stroke=\"var(--ink-soft)\" stroke-width=\"2\" stroke-opacity=\".75\" transform=\"rotate(120 160 80)\"/><circle cx=\"242\" cy=\"80\" r=\"6\" fill=\"var(--accent)\" fill-opacity=\"1\"/><circle cx=\"98\" cy=\"38\" r=\"6\" fill=\"var(--gold)\" fill-opacity=\"1\"/><circle cx=\"98\" cy=\"122\" r=\"6\" fill=\"var(--accent)\" fill-opacity=\"1\"/></svg>"),
    "din-ve-sanat": (
        "<svg viewBox=\"0 0 320 160\" role=\"img\" aria-hidden=\"true\" xmlns=\"http://www.w3.org/2000/svg\"><circle cx=\"128\" cy=\"72\" r=\"38\" fill=\"var(--accent)\" fill-opacity=\"0.55\"/><circle cx=\"192\" cy=\"72\" r=\"38\" fill=\"var(--gold)\" fill-opacity=\"0.6\"/><circle cx=\"160\" cy=\"106\" r=\"38\" fill=\"var(--ink-soft)\" fill-opacity=\"0.45\"/><circle cx=\"160\" cy=\"80\" r=\"70\" fill=\"none\" stroke=\"var(--accent)\" stroke-width=\"1.2\" stroke-opacity=\"0.3\"/></svg>"),
    "dini-cesitlilik": (
        "<svg viewBox=\"0 0 320 160\" role=\"img\" aria-hidden=\"true\" xmlns=\"http://www.w3.org/2000/svg\"><path d=\"M40 140 C40 100 160 110 160 56\" stroke=\"var(--accent)\" stroke-opacity=\"0.8\" stroke-width=\"2.4\" fill=\"none\" /><path d=\"M100 140 C100 100 160 110 160 56\" stroke=\"var(--gold)\" stroke-opacity=\"0.9\" stroke-width=\"2.4\" fill=\"none\" /><path d=\"M160 140 C160 100 160 110 160 56\" stroke=\"var(--accent)\" stroke-opacity=\"0.55\" stroke-width=\"2.4\" fill=\"none\" /><path d=\"M220 140 C220 100 160 110 160 56\" stroke=\"var(--gold)\" stroke-opacity=\"0.7\" stroke-width=\"2.4\" fill=\"none\" /><path d=\"M280 140 C280 100 160 110 160 56\" stroke=\"var(--accent)\" stroke-opacity=\"0.8\" stroke-width=\"2.4\" fill=\"none\" /><circle cx=\"160\" cy=\"44\" r=\"14\" fill=\"var(--gold)\" fill-opacity=\"1\"/><circle cx=\"160\" cy=\"44\" r=\"26\" fill=\"none\" stroke=\"var(--accent)\" stroke-width=\"1.4\" stroke-opacity=\"0.5\"/><circle cx=\"40\" cy=\"140\" r=\"5\" fill=\"var(--gold)\" fill-opacity=\"1\"/><circle cx=\"100\" cy=\"140\" r=\"5\" fill=\"var(--accent)\" fill-opacity=\"1\"/><circle cx=\"160\" cy=\"140\" r=\"5\" fill=\"var(--gold)\" fill-opacity=\"1\"/><circle cx=\"220\" cy=\"140\" r=\"5\" fill=\"var(--accent)\" fill-opacity=\"1\"/><circle cx=\"280\" cy=\"140\" r=\"5\" fill=\"var(--gold)\" fill-opacity=\"1\"/></svg>"),
    "dini-pratik": (
        "<svg viewBox=\"0 0 320 160\" role=\"img\" aria-hidden=\"true\" xmlns=\"http://www.w3.org/2000/svg\"><path d=\"M96 140 V84 A64 64 0 0 1 224 84 V140 Z\" fill=\"none\" stroke=\"var(--accent)\" stroke-width=\"3\"/><path d=\"M120 140 V88 A40 40 0 0 1 200 88 V140 Z\" fill=\"var(--accent)\" fill-opacity=\".85\"/><circle cx=\"160\" cy=\"52\" r=\"7\" fill=\"var(--gold)\" fill-opacity=\"1\"/><path d=\"M60 140 H260\" stroke=\"var(--ink-soft)\" stroke-opacity=\"0.6\" stroke-width=\"1.6\" fill=\"none\" /><circle cx=\"160\" cy=\"52\" r=\"14\" fill=\"none\" stroke=\"var(--gold)\" stroke-width=\"1.3\" stroke-opacity=\"0.6\"/></svg>"),
}


def harita_html() -> str:
    """Başlık kartları, kümelere göre. Geniş ekranda satır altı sütundur: tek kartlı küme yatay bir banda dönüşür,
    art arda gelen üçer kartlı iki küme aynı satırı paylaşır. Telefonda kümeler alt alta, kartlar iki sütundur."""
    kumeler = []
    for kad, ks in kumeli_basliklar():
        kartlar = "".join(
            f'<a class="harita-kart harita-gorsel" href="{fis_url("baslik", k)}">'
            f'<span class="hk-resim">{BASLIK_RESIM.get(k, "")}</span>'
            f'<span class="hk-ad">{e(FIS[("baslik", k)]["ad"])}</span></a>' for k in ks)
        kumeler.append((len(ks), f'<section class="kume{" kume-tek" if len(ks) == 1 else ""}"><h2 class="kume-ad">{e(kad)}</h2>'
                                 f'<div class="harita-kartlar sabit">{kartlar}</div></section>'))
    out, i = [], 0
    while i < len(kumeler):
        if kumeler[i][0] == 3 and i + 1 < len(kumeler) and kumeler[i + 1][0] == 3:
            out.append(f'<div class="kume-ikili">{kumeler[i][1]}{kumeler[i + 1][1]}</div>')
            i += 2
        else:
            out.append(kumeler[i][1])
            i += 1
    return "".join(out)


def harita_kartlari(anas, en_cok) -> str:
    kartlar = []
    for k in anas:
        h = FIS[("baslik", k)]
        b = bagli_fisler(k)
        altlar = "".join(
            f"<li class='{'dolu' if alt_dolu(a) else 'plan'}'>{bag('baslik', a)}</li>"
            for a in liste(h.get("alt_basliklar")))
        ilg = bag_listesi("ilgili_basliklar", h)
        ara = " ".join([h["ad"], re.sub(r"<[^>]+>", "", satir_ici(h.get("ozet"))), *liste(h.get("alt_basliklar")),
                        *(FIS[("baslik", a)]["ad"] for a in liste(h.get("alt_basliklar")) if ("baslik", a) in FIS)])
        kartlar.append(f"""<article class="anakart{' bos' if not b else ''}" data-ara="{e(ara)}">
  <h3><a href="{fis_url('baslik', k)}">{e(h['ad'])}</a></h3>
  <p>{satir_ici(h.get('ozet'))}</p>
  <div class="olcu" role="img" aria-label="{len(b)} fiş"><span style="width:{round(100 * len(b) / en_cok)}%"></span></div>
  <span class="say">{sayim_metni(b)}</span>
  {f'<ul class="altlar">{altlar}</ul>' if altlar else ''}
  {f'<span class="ilgili">İlgili: {ilg}</span>' if ilg else ''}
</article>""")
    return f'<div class="harita">{"".join(kartlar)}</div>'


def fis_grubu(fisler, tur, baslik) -> str:
    secili = sorted([k for t, k in fisler if t == tur], key=lambda k: tr_anahtar(ad(tur, FIS[(tur, k)])))
    if not secili:
        return ""
    return f"<h2>{baslik}</h2><ul>" + "".join(f"<li>{eser_satiri(k) if tur == 'eser' else bag(tur, k)}</li>" for k in secili) + "</ul>"


BOLUM_GOSTER = False


def baslik_metni(k) -> tuple[str, str, str]:
    """Başlık sayfasının standart düzeni: (giriş, içindekiler, bölümler).
    Giriş, metnin ilk "## " bölümünden önceki paragraflardır; yoksa özet gösterilir. İçindekiler `icindekiler`
    alanından, o yoksa metnin bölümlerinden gelir. Bir maddenin metni yazıldığında (aynı adla "## " bölümü) madde
    o bölüme, bir başlığın kimliği yazılmışsa o başlığın sayfasına bağlanır; ötekiler düz yazı kalır."""
    h = FIS[("baslik", k)]
    ham = h["_govde"]
    i = 0 if ham.startswith("## ") else ham.find("\n## ")
    on, kalan = (ham, "") if i < 0 else (ham[:i].strip(), ham[i:].strip())
    giris = f'<div class="metin bk-giris">{govde(on, ("baslik", k))}</div>' if on else f'<p class="giris">{satir_ici(h.get("ozet"))}</p>'
    # Başlık sayfalarında yalnız giriş ve içindekiler durur (31 Aralık 2026). Yazılmış bölümler dosyada saklanır, sayfada
    # gösterilmez; gösterilecekse BOLUM_GOSTER True yapılır.
    if not BOLUM_GOSTER:
        kalan = ""
    bolumler = [b.strip() for b in re.findall(r"^## (.+)$", kalan, re.M)]
    metin = re.sub(r"<h2>(.*?)</h2>", lambda m: f'<h2 id="{slugify(html.unescape(re.sub(r"<[^>]+>", "", m.group(1))))}">{m.group(1)}</h2>',
                   govde(kalan, ("baslik", k)))

    def madde(x) -> str:
        if ("baslik", x) in FIS:
            return bag("baslik", x)
        return f'<a href="#{slugify(x.replace("*", ""))}">{satir_ici(x)}</a>' if x in bolumler else satir_ici(x)

    satirlar = []
    for x in liste(h.get("icindekiler")) or bolumler:
        ust, altlar = next(iter(x.items())) if isinstance(x, dict) else (x, [])
        alt = f'<ol>{"".join(f"<li>{madde(a)}</li>" for a in liste(altlar))}</ol>' if altlar else ""
        satirlar.append(f"<li>{madde(ust)}{alt}</li>")
    ic = f'<nav class="bk-ic" aria-labelledby="icindekiler"><h2 id="icindekiler">İçindekiler</h2><ol>{"".join(satirlar)}</ol></nav>' if satirlar else ""
    return giris, ic, metin


def render_baslik(k) -> str:
    h = FIS[("baslik", k)]

    def yan_bolum(baslik_, ic) -> str:
        return f"<h2>{baslik_}</h2><ul>{ic}</ul>" if ic else ""

    # Sağ sütun bütün başlıklarda aynı dört bölümden, aynı sırayla oluşur (27 Aralık 2026). Fişi olan kavram ve
    # düşünür sayfasına bağlanır, ötekiler düz yazıdır.
    yan = "".join([
        yan_bolum("Temel kavramlar", "".join(f'<li>{bag("terim", x)}</li>' for x in liste(h.get("temel_terimler")))),
        yan_bolum("Başlıca düşünürler", "".join(f'<li>{bag("kisi", x)}</li>' for x in liste(h.get("temel_kisiler")))),
        yan_bolum("İlgili başlıklar", "".join(f'<li>{bag("baslik", x)}</li>' for x in liste(h.get("ilgili_basliklar")))),
        yan_bolum("Araştırmalar", baslik_makaleleri(k) + f'<li><a href="{ag_adresi("baslik", k)}">Bu başlığın ilişki ağı</a></li>'),
    ])
    giris, icindekiler, metin = baslik_metni(k)
    # Okuma metni olmayan başlıkta "henüz yazılmadı" gibi bir not gösterilmez; sayfa tanım ve çalışmalarla açılır.
    ust_k = h.get("ust_baslik")
    # Künye bütün başlıklarda aynıdır: Türkçe ad, altında italik İngilizce karşılık ve güncelleme tarihi.
    alt = ((f'<span lang="en">{e(h["ingilizce"])}</span>' if h.get("ingilizce") else "")
           + (f'<span>Güncelleme: {tr_date(str(h["guncelleme"]))}</span>' if h.get("guncelleme") else ""))
    body = f"""
<div class="by">
  <article class="by-kagit">
    {f'<p class="yol">{yol(k)}</p>' if ust_k else ''}
    <h1>{e(h['ad'])}</h1>
    <p class="by-alt">{alt}</p>
    <div class="metin">{giris}{icindekiler}{metin}</div>
  </article>
  <aside class="yan">{yan}</aside>
</div>"""
    gorsel = paylasim_gorseli(f"baslik-{k}", "Başlık", h["ad"], "")
    jl = {"@type": "Article" if h.get("_govde") else "WebPage", "headline": h["ad"], "name": h["ad"],
          "description": h.get("ozet") or "", "url": fis_url("baslik", k), "inLanguage": "tr",
          "isPartOf": {"@type": "WebSite", "name": SITE_NAME, "url": SITE_URL + "/"}, "publisher": ld_yayinci(),
          "image": gorsel}
    if h.get("guncelleme"):
        jl["dateModified"] = str(h["guncelleme"])
    return page(f"{h['ad']} · {SITE_NAME}", body, "basliklar", desc=h.get("ozet") or SITE_TAGLINE,
                canonical=fis_url("baslik", k), gorsel=gorsel, og_tur="article", jsonld=jl)


# Başlıklar sayfasındaki halka: sol taraf yukarıdan aşağı, alt nokta, sağ taraf aşağıdan yukarı sıralanır.
HALKA_ORTA = "din-felsefesi-tanim-yontem-tarih"
HALKA_SOL = ["tanri-tasavvurlari", "tanrinin-varliginin-delilleri", "teizme-yonelik-itirazlar", "tanrinin-sifatlari",
             "tanri-alem-iliskisi", "kotuluk-problemi", "vahiy-ve-nubuvvet"]
HALKA_ALT = "insan-tasavvurlari"
HALKA_SAG = ["din-epistemolojisi", "din-dili", "din-ve-bilim", "din-ve-sanat", "dini-cesitlilik", "din-ve-ahlak",
             "dini-pratik", "dini-tecrube", "olum-ve-otesi"]
HALKA_CSS = """<style>
#halka{display:block;width:100%;max-width:940px;margin:4px auto 0}#halka text{font:22px var(--display);fill:var(--ink)}#halka a{outline:0}
#halka .hn circle{fill:#c9a14a;stroke:var(--accent);stroke-width:2.5;transition:.2s}
#halka .hn:hover text,#halka .hn:focus-visible text{fill:var(--accent);text-decoration:underline;text-decoration-color:#c9a14a;text-underline-offset:5px}
#halka .hn:hover circle,#halka .hn:focus-visible circle{fill:#fff;r:10px}
#halka-orta{height:100%;display:flex;flex-direction:column;justify-content:center;text-align:center;color:var(--ink);text-decoration:none;border:0}
#halka-orta b{font:400 33px/1.1 var(--display)}#halka-orta span{font:17px/1.4 var(--sans);color:var(--ink-soft);margin-top:10px}
@media(prefers-reduced-motion:no-preference){#halka .hn{animation:halka-gir .5s both;animation-delay:calc(var(--i)*70ms)}#halka .hay{animation:halka-gir .9s both}@keyframes halka-gir{from{opacity:0}}}
#halka-dar{display:none}
@media(max-width:640px){#halka{display:none}#halka-dar{display:block;margin:6px 0 0}
#halka-dar svg{display:block;width:100%;max-width:400px;height:auto;margin:0 auto}#halka-dar svg .hd{outline:0;-webkit-tap-highlight-color:transparent}
#halka-dar .hd .hb{fill:transparent}#halka-dar .hd .hk{fill:#c9a14a;stroke:var(--accent);stroke-width:2;transition:.2s}
#halka-dar .hd.secili .hk,#halka-dar .hd:focus-visible .hk{fill:#fff;r:9.5px}
#halka-sec{height:100%;display:flex;flex-direction:column;justify-content:center;gap:6px;text-align:center;color:var(--ink);text-decoration:none;border:0}
#halka-sec b{font:400 23px/1.05 var(--display)}#halka-sec span{font:13px/1.35 var(--sans);color:var(--ink-soft)}#halka-sec i{font:normal 14px/1.3 var(--sans);color:var(--accent);text-decoration:underline;text-underline-offset:3px}
#halka-dar .hliste{display:grid;grid-template-columns:1.3fr 1fr;gap:0 16px;margin-top:16px}#halka-dar .hliste div{min-width:0}
#halka-dar .hliste a{display:flex;align-items:center;min-height:44px;padding:4px 0;border:0;border-bottom:1px solid var(--rule);font:17px/1.15 var(--display);color:var(--ink);text-decoration:none}
#halka-dar .hliste a:active,#halka-dar .hliste a.secili{color:var(--accent);border-bottom-color:#c9a14a;box-shadow:0 1px 0 #c9a14a}
#halka-dar svg{scroll-margin-top:120px}}
</style>"""
HALKA_JS = """<script>
(function(){var o=document.getElementById('halka-orta');if(!o)return;var b=o.children[0],s=o.children[1],b0=b.textContent,s0=s.textContent;
document.querySelectorAll('#halka .hn').forEach(function(a){
function g(){b.textContent=a.querySelector('text').textContent;s.textContent=a.getAttribute('data-ozet')}
function c(){b.textContent=b0;s.textContent=s0}
a.addEventListener('mouseenter',g);a.addEventListener('focus',g);a.addEventListener('mouseleave',c);a.addEventListener('blur',c)});
/* Telefon: noktaya ya da listedeki ada dokununca bilgi ortada çıkar; sayfa "Sayfayı aç" ile açılır */
var t=document.getElementById('halka-sec'),k=document.querySelector('#halka-dar svg'),d=document.querySelectorAll('#halka-dar .hd,#halka-dar .hliste a');
t.setAttribute('aria-live','polite');
d.forEach(function(a){a.addEventListener('click',function(ev){if(ev.ctrlKey||ev.metaKey||ev.shiftKey)return;ev.preventDefault();var h=a.getAttribute('href');
d.forEach(function(x){var e=x.getAttribute('href')===h;x.classList.toggle('secili',e);
if(e&&x.hasAttribute('data-ozet')){t.children[0].textContent=x.getAttribute('aria-label');t.children[1].textContent=x.getAttribute('data-ozet');t.setAttribute('href',h)}});
if(k.getBoundingClientRect().top<90)k.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'})})})})();
</script>"""


def baslik_halkasi() -> str:
    """Ana başlıklar, altı kalın üstü ince bir halka üzerinde. Telefonda halka küçülür, adlar altındaki listede yer alır.
    Halkada yeri belirlenmemiş yeni bir ana başlık varsa halkanın altında liste olarak gösterilir."""
    from math import cos, hypot, radians, sin, sqrt
    X, Y, R, D = 440, 270, 235, 24  # merkez, dış yarıçap, iç dairenin yukarı kayması
    ux, uy = R * sin(radians(13)), R * cos(radians(13))
    r = hypot(ux, uy - D)
    ad_ = lambda k: e(FIS[("baslik", k)]["ad"])

    def nokta(k, aci, hiza, i):
        s, c = sin(radians(aci)), cos(radians(aci))
        orta = (R + c * D + sqrt(r * r - D * D * s * s)) / 2
        ozet = re.split(r"(?<=\.)\s", " ".join(str(FIS[("baslik", k)].get("ozet") or "").split()))[0]
        return (f'<a class="hn" style="--i:{i}" data-ozet="{e(ozet)}" href="{fis_url("baslik", k)}">'
                f'<circle cx="{X + orta * s:.1f}" cy="{Y - orta * c:.1f}" r="{10 if hiza == "middle" else 7.5}"/>'
                f'<text x="{X + (R + 17) * s:.1f}" y="{Y - (R + 17) * c + (18 if hiza == "middle" else 7):.1f}" text-anchor="{hiza}">{ad_(k)}</text></a>')

    sol = [k for k in HALKA_SOL if ("baslik", k) in FIS]
    sag = [k for k in HALKA_SAG if ("baslik", k) in FIS]
    noktalar = ("".join(nokta(k, -(24 + i * 22), "end", i) for i, k in enumerate(sol)) + nokta(HALKA_ALT, 180, "middle", len(sol))
                + "".join(nokta(k, 158 - i * 16.75, "start", len(sol) + 1 + i) for i, k in enumerate(sag)))
    x1, x2, y1 = f"{X - ux:.1f}", f"{X + ux:.1f}", f"{Y - uy:.1f}"
    ic = f"A{r:.1f} {r:.1f} 0 1 1 {x1} {y1}"
    genis = (f'<svg id="halka" viewBox="-25 0 930 580" role="group" aria-label="Din felsefesi başlıkları">'
             f'<path class="hay" d="M{x1} {y1}A{R} {R} 0 1 0 {x2} {y1}{ic}Z" fill="var(--accent)"/>'
             f'<path class="hay" d="M{x2} {y1}{ic}" fill="none" stroke="#c9a14a" stroke-width="2"/>{noktalar}'
             f'<foreignObject x="{X - 150}" y="{Y - 125}" width="300" height="220"><a xmlns="http://www.w3.org/1999/xhtml" id="halka-orta" '
             f'href="{fis_url("baslik", HALKA_ORTA)}"><b>Din Felsefesi</b><span>Tanım, Yöntem, Tarih</span></a></foreignObject></svg>')
    bagla = lambda k, sinif="": f'<a{sinif} href="{fis_url("baslik", k)}">{ad_(k)}</a>'
    # Telefon: aynı halkanın küçüğü. Noktaya dokununca adı ve tanımı ortada çıkar; bütün başlıklar altta listedir.
    TX, TY, TR, TD = 164, 152, 146, 16
    tx, ty = TR * sin(radians(13)), TR * cos(radians(13))
    tr_ = hypot(tx, ty - TD)

    def kucuk(k, aci):
        s, c = sin(radians(aci)), cos(radians(aci))
        orta = (TR + c * TD + sqrt(tr_ * tr_ - TD * TD * s * s)) / 2
        x, y = f"{TX + orta * s:.1f}", f"{TY - orta * c:.1f}"
        ozet = re.split(r"(?<=\.)\s", " ".join(str(FIS[("baslik", k)].get("ozet") or "").split()))[0]
        kesme = lambda t: t.replace("&#x27;", "’")  # öznitelikteki kesme işareti de sayfadaki gibi kıvrık olsun
        return (f'<a class="hd" aria-label="{kesme(ad_(k))}" data-ozet="{kesme(e(ozet))}" href="{fis_url("baslik", k)}">'
                f'<circle class="hb" cx="{x}" cy="{y}" r="20"/><circle class="hk" cx="{x}" cy="{y}" r="{8 if k == HALKA_ALT else 6}"/></a>')

    kucukler = ("".join(kucuk(k, -(24 + i * 22)) for i, k in enumerate(sol)) + kucuk(HALKA_ALT, 180)
                + "".join(kucuk(k, 158 - i * 16.75) for i, k in enumerate(sag)))
    a1, a2, b1 = f"{TX - tx:.1f}", f"{TX + tx:.1f}", f"{TY - ty:.1f}"
    tic = f"A{tr_:.1f} {tr_:.1f} 0 1 1 {a1} {b1}"
    dar = (f'<nav id="halka-dar" aria-label="Din felsefesi başlıkları"><svg viewBox="0 0 328 306">'
           f'<path d="M{a1} {b1}A{TR} {TR} 0 1 0 {a2} {b1}{tic}Z" fill="var(--accent)"/>'
           f'<path d="M{a2} {b1}{tic}" fill="none" stroke="#c9a14a" stroke-width="1.5"/>{kucukler}'
           f'<foreignObject x="{TX - 102}" y="{TY - 98}" width="204" height="180"><a xmlns="http://www.w3.org/1999/xhtml" id="halka-sec" '
           f'href="{fis_url("baslik", HALKA_ORTA)}"><b>Din Felsefesi</b><span>Tanım, Yöntem, Tarih</span><i>Sayfayı aç →</i></a></foreignObject></svg>'
           f'<div class="hliste"><div>{"".join(map(bagla, [*sol, HALKA_ALT]))}</div><div>{"".join(map(bagla, sag))}</div></div></nav>')
    kalan = [k for k in ana_basliklar() if k not in {HALKA_ORTA, HALKA_ALT, *sol, *sag}]
    ek = f'<ul class="liste">{"".join(f"<li>{bagla(k)}</li>" for k in kalan)}</ul>' if kalan else ""
    return HALKA_CSS + genis + dar + ek + HALKA_JS


def render_basliklar() -> str:
    body = ('<h1>Din Felsefesinin Temel Problemleri</h1>'
            '<details class="acik-not"><summary>Açıklamayı oku</summary><p class="aciklama-kisa">Ana başlıklar din felsefesi literatürünün problem alanlarını gösterir. '
            'Bir başlığa tıklandığında o konunun kişileri, eserleri ve makaleleri açılır. '
            f'Başlıklarda geçen kavramların tanımları <a href="{SITE_URL}/kavramlar/">kavramlar</a> dizinindedir.</p></details>'
            + arama_kutusu() + baslik_halkasi())
    return page("Din Felsefesinin Temel Problemleri ve Konuları", body, "basliklar", canonical=f"{SITE_URL}/basliklar/",
                desc="Din felsefesinin temel problemleri: Tanrı'nın varlığının delilleri, kötülük problemi, dinî tecrübe, özgürlük, ibadet ve diğer konular. Her başlıkta kişiler, eserler ve makaleler.")


# ---------------------------------------------------------------- fiş sayfaları

def satir(etiket, icerik) -> str:
    return f"<div><dt>{etiket}</dt><dd>{icerik}</dd></div>" if icerik else ""


ATIF_JS = """<script>
(function(){
  var A=["Ocak","Şubat","Mart","Nisan","Mayıs","Haziran","Temmuz","Ağustos","Eylül","Ekim","Kasım","Aralık"], d=new Date();
  document.querySelectorAll('.atif-erisim').forEach(function(s){s.textContent=d.getDate()+' '+A[d.getMonth()]+' '+d.getFullYear();});
  document.querySelectorAll('.atif-kopyala').forEach(function(b){
    b.addEventListener('click',function(){
      var t=b.parentNode.querySelector('.atif-metin').innerText.trim(), eski=b.textContent;
      var tamam=function(){b.textContent='Kopyalandı';setTimeout(function(){b.textContent=eski;},1800);};
      if(navigator.clipboard){navigator.clipboard.writeText(t).then(tamam,function(){sec(b);});}else{sec(b);}
    });
  });
  function sec(b){var r=document.createRange();r.selectNodeContents(b.parentNode.querySelector('.atif-metin'));var s=getSelection();s.removeAllRanges();s.addRange(r);}
})();
</script>"""


def ag_baglantisi(tur, k) -> str:
    if tur == "terim":
        return f'<a class="ag-git" href="{ag_adresi(tur, k)}">Bu kavramın ağı →</a>'
    if tur == "kisi":
        return f'<a class="ag-git" href="{ag_adresi(tur, k)}">Bu kişinin ağı →</a>'
    return f'<a class="ag-git" href="{SITE_URL}/ag/?odak={tur}/{k}">İlişki ağında göster →</a>'


def geri_yan(tur, k) -> str:
    sira = list(KLASOR)
    g = sorted(GERI.get((tur, k), set()), key=lambda x: (sira.index(x[0]), tr_anahtar(ad(x[0], FIS[x]))))
    if not g:
        return ""
    oge = "".join(f'<li><span class="tur-k">{TUR_AD[t]}</span>{bag(t, kk)}</li>' for t, kk in g)
    return f"<h2>Bu fişe bağlananlar</h2><ul>{oge}</ul>"


def fis_ld(tur, k, h, desc) -> dict:
    url = fis_url(tur, k)
    if tur == "terim":
        jl = {"@type": "DefinedTerm", "name": h["terim"], "description": h.get("kisa_tanim") or desc, "url": url,
              "inLanguage": "tr", "inDefinedTermSet": {"@type": "DefinedTermSet", "name": "Din felsefesi kavramları",
                                                        "url": f"{SITE_URL}/kavramlar/"}}
        if h.get("ingilizce"):
            jl["alternateName"] = h["ingilizce"]
        return jl
    if tur == "kisi":
        jl = {"@type": "Person", "name": h["ad"], "description": h.get("kisa_tanitim") or desc, "url": url}
        bag_ = [b.get("url") if isinstance(b, dict) else b for b in liste(h.get("baglantilar"))]
        bag_ = [b for b in bag_ if isinstance(b, str) and b.startswith("http")]
        if bag_:
            jl["sameAs"] = bag_
        return {"@type": "ProfilePage", "url": url, "mainEntity": jl}
    # eser
    tip = {"kitap": "Book", "kitap-bolumu": "Chapter", "makale": "ScholarlyArticle", "bildiri": "ScholarlyArticle",
           "tez": "Thesis"}.get(h.get("eser_turu"), "CreativeWork")
    jl = {"@type": tip, "name": h["baslik"], "url": url,
          "author": [{"@type": "Person", "name": ad("kisi", FIS[("kisi", y)]) if ("kisi", y) in FIS else str(y)}
                     for y in liste(h.get("yazar"))]}
    if h.get("yil"):
        jl["datePublished"] = str(h["yil"])
    if h.get("yayin"):
        jl["publisher" if tip == "Book" else "isPartOf"] = {"@type": "Organization" if tip == "Book" else "CreativeWork",
                                                           "name": str(h["yayin"])}
    hedef = eser_baglantisi(h)
    if hedef:
        jl["sameAs"] = hedef
    return jl


def eser_baglantisi(h) -> str:
    if h.get("doi"):
        return f"https://doi.org/{h['doi']}"
    return h.get("baglanti") or ""


def kunye_html(h) -> str:
    yazarlar = ", ".join(bag("kisi", y) for y in liste(h.get("yazar")))
    doi = h.get("doi")
    d = f" doi:{e(doi)}" if doi else ""
    return f"{yazarlar}, <em>{e(h['baslik'])}</em>. {e(h['yayin'])}.{d}"


def render_terim(k) -> str:
    """Terim sayfası, başlık sayfasıyla aynı düzendedir (31 Aralık 2026): metin beyaz kâğıtta, bağlantılar yan kutuda.
    Fişin kendi bağlantıları ile ona başka fişlerden gelenler tek listede birleşir, aynı ad iki kez görünmez."""
    h = FIS[("terim", k)]
    gelen = sorted(GERI.get(("terim", k), set()), key=lambda x: tr_anahtar(ad(x[0], FIS[x])))

    def birlesik(tur, *alanlar) -> list:
        kendi = [x for a in alanlar for x in liste(h.get(a))]
        return [x for x in dict.fromkeys([*kendi, *(y for t, y in gelen if t == tur)]) if (tur, x) != ("terim", k)]

    def yan_bolum(baslik_, tur, *alanlar) -> str:
        oge = "".join(f"<li>{bag(tur, x)}</li>" for x in birlesik(tur, *alanlar))
        return f"<h2>{baslik_}</h2><ul>{oge}</ul>" if oge else ""

    yan = "".join([
        yan_bolum("İlgili başlıklar", "baslik", "basliklar"),
        yan_bolum("İlgili kavramlar", "terim", "ilgili_terimler"),
        yan_bolum("İlgili düşünürler", "kisi", "ilgili_kisiler"),
        "" if h.get("kisa") else f'<h2>Araştırmalar</h2><ul><li><a href="{ag_adresi("terim", k)}">Bu kavramın ilişki ağı</a></li></ul>'])
    kg = h.get("klasik_gelenekte") or {}
    kb = ", ".join(e(x) for x in liste(kg.get("basliklar")))
    klasik = (f"<p><em>{kb}</em></p>" if kb else "") + (f"<p>{satir_ici(kg['not'])}</p>" if kg.get("not") else "")
    diger = ", ".join(e(x) for x in liste(h.get("diger_karsiliklar")))
    oku = "".join(f'<li>{eser_satiri(x) if ("eser", x) in FIS else bag("eser", x)}</li>'
                  for x in birlesik("eser", "kaynaklar", "ilgili_eserler"))
    alt = (f'<span lang="en">{e(h["ingilizce"])}</span>'
           + (f'<span>Güncelleme: {tr_date(str(h["guncelleme"]))}</span>' if h.get("guncelleme") else ""))
    body = f"""
<div class="by">
  <article class="by-kagit">
    <p class="yol"><a href="{SITE_URL}/kavramlar/">Kavramlar</a></p>
    <h1>{e(h['terim'])}{taslak_etiketi(h)}</h1>
    <p class="by-alt">{alt}</p>
    <p class="by-tanim">{satir_ici(h['kisa_tanim'])}</p>
    <div class="metin">{govde(h['_govde'], ("terim", k))}{f'<p>Diğer karşılıkları: {diger}.</p>' if diger else ''}{f'<h2>Klasik gelenekte</h2>{klasik}' if klasik else ''}{f'<h2>Kaynaklar ve okuma önerileri</h2><ul class="bk-oku">{oku}</ul>' if oku else ''}</div>
  </article>
  <aside class="yan">{yan}</aside>
</div>"""
    gorsel = paylasim_gorseli(f"terim-{k}", TUR_AD["terim"], ad("terim", h), str(h.get("ingilizce") or ""))
    return page(f"{ad('terim', h)} · {SITE_NAME}", body, "kavramlar", desc=h["kisa_tanim"], canonical=fis_url("terim", k),
                gorsel=gorsel, og_tur="article", jsonld=fis_ld("terim", k, h, h["kisa_tanim"]))


_DUSUNUR = None


def dusunur_kimligi(ad_) -> str:
    return slugify(str(ad_).replace("ø", "o").replace("Ø", "O"))


def dusunur_kat(s: str) -> str:
    """Eser adlarında düşünür ararken kullanılan biçim: ara_norm gibi, ama kesme işareti boşluk olur ki
    "Kant'ta" sözünde Kant ayrı bir kelime sayılsın."""
    s = ara_norm(re.sub(r"['`´‘’ʻʼʽʾʿ]", " ", s).replace("ø", "o").replace("Ø", "O"))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def dusunurler() -> dict:
    """Sayfası olan düşünürler: fişi yazılanlar ile başlıkların temel_kisiler alanında adı geçenler (Türkiye akademisi
    listesindekiler hariç). Dönem ve arama sözü content/dusunurler.yaml dosyasındadır. Anahtar: kimlik."""
    global _DUSUNUR
    if _DUSUNUR is not None:
        return _DUSUNUR
    d = {k: {"ad": h["ad"], "donem": str(h.get("donem") or ""), "basliklar": list(liste(h.get("basliklar")))}
         for (t, k), h in FIS.items() if t == "kisi" and h.get("kapsam", "uluslararasi") == "uluslararasi"}
    ek = yaml.safe_load((CONTENT / "dusunurler.yaml").read_text(encoding="utf-8")) or {}
    for b in (k for t, k in FIS if t == "baslik"):
        for x in liste(FIS[("baslik", b)].get("temel_kisiler")):
            k = x if ("kisi", x) in FIS else dusunur_kimligi(x)
            if k not in d:
                if ("kisi", k) in FIS or k in akademi_verisi():
                    continue
                d[k] = {"ad": x, "donem": str((ek.get(x) or {}).get("donem") or ""), "basliklar": []}
            if b not in d[k]["basliklar"]:
                d[k]["basliklar"].append(b)
    aranan = {dusunur_kimligi(a): (v or {}).get("ara") for a, v in ek.items()}
    for k, v in d.items():
        v["desen"] = re.compile(rf"(?<![a-z])({aranan.get(k) or dusunur_kat(v['ad']).split()[-1]})(?![a-z])")
        v["basliklar"].sort(key=lambda b: tr_anahtar(FIS[("baslik", b)]["ad"]) if ("baslik", b) in FIS else [])
    _DUSUNUR = d
    return d


def render_dusunur(k) -> str:
    """Düşünür sayfası: varsa fişin tanıtım metni, ardından geçtiği başlıklar ve hakkındaki eserler. Fişi olmayan
    düşünürün sayfası da aynı düzendedir; tanıtım metni yazılınca (content/kisiler/<kimlik>.md) sayfa kendiliğinden dolar."""
    v, h = dusunurler()[k], FIS.get(("kisi", k)) or {}
    # Geçtiği başlıklar: başlığın tanımı ve adının geçtiği İçindekiler maddeleri
    gecen = {b: [] for b in v["basliklar"] if ("baslik", b) in FIS}
    for b in sorted((x for t, x in FIS if t == "baslik"), key=lambda x: tr_anahtar(FIS[("baslik", x)]["ad"])):
        for x in liste(FIS[("baslik", b)].get("icindekiler")):
            ust, altlar = next(iter(x.items())) if isinstance(x, dict) else (x, [])
            for m in [ust, *liste(altlar)]:
                if v["desen"].search(dusunur_kat(str(m))):
                    gecen.setdefault(b, []).append(m)
    # Hakkındaki eserler: adında düşünürün adı geçenler; liste Eserler sayfasında açılır. Kendi eserleri fişten gelir.
    n = sum(1 for o in eser_ogeleri_() if v["desen"].search(dusunur_kat(o["ad"])))
    hakkinda = f'<p class="ds-eserler"><a href="{SITE_URL}/eserler/?dusunur={k}">Hakkındaki eserler</a> <span class="say">{n}</span></p>' if n else ""
    eserleri = "".join(f'<li>{eser_satiri(x) if ("eser", x) in FIS else satir_ici(x)}</li>' for x in liste(h.get("eserleri")))
    ceviri = "".join(f"<li>{satir_ici(x)}</li>" for x in liste(h.get("turkce_cevirileri")))
    # Kaynaklar "[künye](adres)" biçiminde yazılır
    kaynak = "".join("<li>" + re.sub(r"\[(.+?)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', satir_ici(x)) + "</li>" for x in liste(h.get("kaynaklar")))
    kavram = list(dict.fromkeys([*liste(h.get("temel_gorusleri")), *(y for t, y in GERI.get(("kisi", k), set()) if t == "terim")]))
    yan = hakkinda + "".join(f"<h2>{a}</h2><ul>{ic}</ul>" for a, ic in [
        ("Geçtiği başlıklar", "".join(f'<li>{bag("baslik", b)}</li>' for b in gecen)),
        ("İlgili kavramlar", "".join(f'<li>{bag("terim", x)}</li>' for x in kavram)),
        ("Araştırmalar", f'<li><a href="{ag_adresi("kisi", k)}">Bu düşünürün ilişki ağı</a></li>' if h else "")] if ic)
    alt = ((f'<span>{e(v["donem"])}</span>' if v["donem"] else "")
           + (f'<span>Güncelleme: {tr_date(str(h["guncelleme"]))}</span>' if h.get("guncelleme") else ""))
    body = f"""
<div class="by">
  <article class="by-kagit">
    <p class="yol"><a href="{SITE_URL}/kisiler/#uluslararasi">Düşünürler</a></p>
    <h1>{e(v['ad'])}{taslak_etiketi(h) if h else ''}</h1>
    <p class="by-alt">{alt}</p>
    {f'<p class="by-tanim">{satir_ici(h["kisa_tanitim"])}</p>' if h.get('kisa_tanitim') else ''}
    <div class="metin">{govde(h['_govde'], ("kisi", k)) if h.get('_govde') else '<p class="ds-bekle">Hayatı ve düşüncesi üzerine metin hazırlanmaktadır.</p>'}{f'<h2>Eserleri</h2><ul class="bk-oku">{eserleri}</ul>' if eserleri else ''}{f'<h2>Türkçe çevirileri</h2><ul class="bk-oku">{ceviri}</ul>' if ceviri else ''}{f'<h2>Kaynaklar</h2><ul class="bk-oku">{kaynak}</ul>' if kaynak else ''}</div>
  </article>
  <aside class="yan">{yan}</aside>
</div>"""
    adlar = ", ".join(FIS[("baslik", b)]["ad"] for b in gecen)
    desc = h.get("kisa_tanitim") or f"{v['ad']}{' (' + v['donem'] + ')' if v['donem'] else ''}: din felsefesinde geçtiği başlıklar ve hakkındaki Türkçe çalışmalar. {adlar}."
    gorsel = paylasim_gorseli(f"kisi-{k}", "Düşünür", v["ad"], v["donem"])
    jl = fis_ld("kisi", k, h, desc) if h else {"@type": "ProfilePage", "url": fis_url("kisi", k),
                                               "mainEntity": {"@type": "Person", "name": v["ad"], "url": fis_url("kisi", k)}}
    return page(f"{v['ad']} · {SITE_NAME}", body, "kisiler", desc=desc, canonical=fis_url("kisi", k), gorsel=gorsel,
                og_tur="article", jsonld=jl)


def render_fis(tur, k) -> str:
    if tur == "terim":
        return render_terim(k)
    if tur == "kisi" and k in dusunurler():
        return render_dusunur(k)
    h = FIS[(tur, k)]
    basliklar = satir("Başlık", bag_listesi("basliklar", h))
    if tur == "kisi":
        kurum = f" · {e(h['kurum'])}" if h.get("kurum") else ""
        bas = f"<h1>{e(h['ad'])}{taslak_etiketi(h)}</h1><p class='alt-ad'>{e(h['donem'])}{kurum}</p>"
        dl = "".join([
            satir("Alanlar", ", ".join(e(x) for x in liste(h.get("alanlar")))),
            satir("Temel görüşleri", bag_listesi("temel_gorusleri", h)),
            satir("Eserleri", bag_listesi("eserleri", h)),
            satir("Türkçe çevirileri", "<br>".join(satir_ici(x) for x in liste(h.get("turkce_cevirileri")))),
            basliklar])
        ic = f"<p class='kisa'>{satir_ici(h['kisa_tanitim'])}</p><div class='metin'>{govde(h['_govde'], (tur, k))}</div>"
        desc = h["kisa_tanitim"]
    else:
        bas = (f"<h1>{e(h['baslik'])}{taslak_etiketi(h)}</h1>"
               f"<p class='alt-ad'>{e(h['eser_turu']).capitalize()} · {e(h['yil'])}</p>")
        hedef = eser_baglantisi(h)
        erisim = ""
        if hedef:
            erisim = f'<a href="{e(hedef)}" rel="noopener">{e(hedef)}</a>'
            if h.get("acik_erisim") == "evet":
                erisim += ' <span class="ae">Açık erişim</span>'
        kunye_ = (f'<span class="atif-metin kunye-metin">{kunye_html(h)}</span> '
                  f'<button type="button" class="atif-kopyala kunye-kopyala">kopyala</button>')
        dl = "".join([satir("Künye", kunye_), satir("Erişim", erisim),
                      satir("Türkçe çevirisi", satir_ici(h.get("turkce_cevirisi"))),
                      satir("İlgili kavramlar", bag_listesi("ilgili_terimler", h)), basliklar])
        ic = f"<div class='metin'>{govde(h['_govde'], (tur, k))}</div>"
        desc = re.sub(r"\s+", " ", h["_govde"])[:200]
    yan = geri_yan(tur, k) + ag_baglantisi(tur, k)
    body = f"""
<p class="yol"><a href="{SITE_URL}/{KLASOR[tur]}/">{ {'terim': 'Kavramlar','kisi': 'Kişiler', 'eser': 'Eserler'}[tur] }</a></p>
<div class="fis-duzen">
  <article class="kart"><p class="ust-etiket">{TUR_AD[tur]}</p>{bas}{ic}<dl class="kunye">{dl}</dl>
    <p class="imza">{e(h.get('imza'))} · son güncelleme {tr_date(str(h['guncelleme']))}</p></article>
  {f'<aside class="yan">{yan}</aside>' if yan else ''}
</div>{ATIF_JS}"""
    gorsel = paylasim_gorseli(f"{tur}-{k}", TUR_AD[tur], ad(tur, h), str(h.get("ingilizce") or h.get("donem") or ""))
    return page(f"{ad(tur, h)} · {SITE_NAME}", body, KLASOR[tur], desc=desc, canonical=fis_url(tur, k), gorsel=gorsel,
                og_tur="article", jsonld=fis_ld(tur, k, h, desc))


def kagit(body: str, sinif: str = "") -> str:
    """Liste sayfasını başlık sayfalarının düzenine geçirir: başlık ve açıklama kâğıdın üstünde; açıklama ile liste arasındaki
    süzgeçler (varsa, yani sayfada .eser-ust satırı bulunuyorsa) yan kutuya alınır."""
    m = re.match(r'\s*((?:<p class="(?:ust-etiket|yol)">.*?</p>)?\s*(?:<nav class="harita-alt".*?</nav>)?\s*<h1>.*?</h1>)\s*'
                 r'(<details class="acik-not">.*?</details>|<p class="aciklama-kisa">.*?</p>)', body, re.S)
    kalan, yan = body[m.end():], ""
    i = kalan.find('<div class="eser-ust">')
    if i > 0:
        yan, kalan = f'<div class="suz-ray"><aside class="yan suzgec">{kalan[:i]}</aside></div>', kalan[i:]
    # Süzgeç kutusu kâğıdın içinde, başlığın ardındadır: telefonda orada görünür, geniş ekranda sağdaki yerine oturtulur (.by-suz)
    return (f'<div class="by {"by-suz" if yan else "by-tek"}{" " + sinif if sinif else ""}"><article class="by-kagit">{m.group(1)}<div class="by-alt">{m.group(2)}</div>'
            f'{yan}{kalan}</article></div>')


def render_dizin(tur) -> str:
    kimlikler = sorted([k for (t, k) in FIS if t == tur], key=lambda k: tr_anahtar(ad(tur, FIS[(tur, k)])))
    basliklar = {"terim": ("Kavramlar", "Din felsefesi kavramlarının Türkçe ve İngilizce karşılıkları, kısa tanımları ve bağlantıları."),
                 "kisi": ("Din Felsefesi Akademisyenleri", "Türkiye akademisinde ve uluslararası literatürde din felsefesi alanında çalışan düşünürler ve araştırmacılar."),
                 "eser": ("Eserler", "Din felsefesinin temel kitap ve makaleleri, Türkçe çevirileri ve düzeyleriyle.")}[tur]
    satirlar, son_harf = [], ""
    for k in kimlikler:
        h = FIS[(tur, k)]
        adi = ad(tur, h)
        if tur == "terim":
            harf = adi[:1].upper().replace("i", "İ")
            if len(kimlikler) >= 25 and harf != son_harf:  # kısa dizinde harf başlıkları sayfayı boş yere uzatır
                satirlar.append(f'</ul><p class="harf">{e(harf)}</p><ul class="liste">')
                son_harf = harf
            satirlar.append(f'<li><span class="ad">{bag(tur, k)}<span class="alt-ad">{e(h["ingilizce"])}</span></span>'
                            f'<span class="aciklama">{satir_ici(h["kisa_tanim"])}</span></li>')
        elif tur == "kisi":
            continue
        else:
            yazar = ", ".join(bag("kisi", y) for y in liste(h.get("yazar")))
            satirlar.append(f'<li><span class="ad">{bag(tur, k)}<span class="alt-ad">{yazar} · {e(h["yil"])}</span></span>'
                            f'<span class="aciklama">{e(h["yayin"])}{" · Türkçesi: " + satir_ici(h["turkce_cevirisi"]) if h.get("turkce_cevirisi") else ""}</span></li>')
    icerik = f'<ul class="liste">{"".join(satirlar)}</ul>'.replace('<ul class="liste"></ul>', "")
    if tur == "kisi":
        icerik = kisi_bolumleri(kimlikler)
    elif not kimlikler:
        icerik = '<p class="giris">Henüz fiş eklenmedi.</p>'
    say = "" if tur == "kisi" else f' <span class="say">{len(kimlikler)} fiş</span>'
    body = f'<h1>{basliklar[0]}</h1><details class="acik-not"><summary>Açıklamayı oku</summary><p class="aciklama-kisa">{basliklar[1]}{say}{" " + KISI_ACIKLAMA if tur == "kisi" else ""}</p></details>{icerik}'
    if tur == "terim":
        body = (f'<div class="by by-tek"><article class="by-kagit"><h1>{basliklar[0]}</h1><div class="by-alt"><details class="acik-not">'
                f'<summary>Açıklamayı oku</summary><p class="aciklama-kisa">{basliklar[1]}</p></details>'
                f'<span>{len(kimlikler)} kavram</span></div>{icerik}</article></div>')
    if tur == "kisi":
        return page("Türkiye'de Din Felsefesi Akademisyenleri", kagit(body, "by-genis"), KLASOR[tur], canonical=f"{SITE_URL}/{KLASOR[tur]}/",
                    desc=f"Türkiye'deki üniversitelerde din felsefesi alanında çalışan {KISI_SAYI} akademisyenin listesi. Unvan, üniversite, fakülte, yayınlar ve çalışma konuları.")
    return page(f"{basliklar[0]} · {SITE_NAME}", body, KLASOR[tur], canonical=f"{SITE_URL}/{KLASOR[tur]}/")

KISI_ACIKLAMA = ""
KISI_SAYI = 0
KAPSAM = [("turkiye", "Türkiye akademisi"), ("uluslararasi", "Düşünürler")]
YOK_PROFIL = "https://akademik.yok.gov.tr/academician-details?authorGuidId="


UNVAN_SIRA = {"Prof. Dr.": 0, "Doç. Dr.": 1, "Dr. Öğr. Üyesi": 2, "Öğr. Gör. Dr.": 3, "Öğr. Gör.": 4, "Arş. Gör. Dr.": 5, "Arş. Gör.": 6}


def turkiye_listesi() -> tuple[str, int]:
    dosya = CONTENT / "turkiye_akademisi.yaml"
    if not dosya.exists():
        return '<p class="giris">Liste hazırlanıyor.</p>', 0
    veri = yaml.safe_load(dosya.read_text(encoding="utf-8")) or {}
    kisiler = veri.get("kisiler") or []
    fis_ad = {FIS[(t, k)]["ad"]: k for (t, k) in FIS if t == "kisi"}
    satirlar = []
    kisiler = sorted(kisiler, key=lambda p: tr_anahtar(p['ad']))
    for p in kisiler:
        kim = p.get("kimlik") or fis_ad.get(p["ad"])
        ad_html = bag("kisi", kim) if kim and ("kisi", kim) in FIS else f'<a href="{akademi_url(slugify(p["ad"]))}">{e(p["ad"])}</a>'
        durum = ' <span class="emekli">Emekli</span>' if p.get("durum") == "emekli" else ""
        ara = ara_norm(" ".join([p["ad"], p.get("universite", ""), p.get("fakulte", "")]))
        satirlar.append(f'<tr id="k-{slugify(p["ad"])}" data-ara="{e(ara)}" data-unvan="{UNVAN_SIRA.get(p.get("unvan"), 9)}"><td class="k-ad" data-etiket="Ad Soyad">{ad_html}</td>'
                        f'<td data-etiket="Unvan">{e(p.get("unvan"))}{durum}</td>'
                        f'<td data-etiket="Üniversite">{e(p.get("universite"))}</td>'
                        f'<td data-etiket="Fakülte">{e(p.get("fakulte"))}</td></tr>')
    tarih = tr_date(str(veri.get("tarih"))) if veri.get("tarih") else ""
    global KISI_ACIKLAMA, KISI_SAYI
    n_uni = len({p.get("universite") for p in kisiler if p.get("universite")})
    KISI_SAYI = len(kisiler)
    KISI_ACIKLAMA = (f'Türkiye akademisi listesinde {n_uni} üniversiteden {len(kisiler)} akademisyen yer alır; her birinin sayfasında unvanı, '
           f'fakültesi, din felsefesi alanındaki yayınları ve çalıştığı konular bulunur. '
           f'Liste, YÖK Akademik\'te bilim alanı olarak İlahiyat Temel Alanı\'nda Din Felsefesi\'ni işaretlemiş akademisyenler ile '
           f'İlahiyat Temel Alanı\'nda Felsefe ve Din Bilimleri ya da Sosyal, Beşeri ve İdari Bilimler Temel Alanı\'nda Felsefe alanında '
           f'ilk anahtar kelimesi Din Felsefesi olan akademisyenlerden oluşmaktadır'
           f'{" (" + tarih + ")" if tarih else ""}. Unvan ve kurum bilgileri YÖK\'teki kayda göredir.'
           f'{" Bu ölçütlere uymayan ama alanın öncülerinden olan " + str(sum(1 for p in kisiler if p.get("elle"))) + " isim listeye elle eklenmiştir." if any(p.get("elle") for p in kisiler) else ""}</p>'
           '')
    ust = ('<label class="k-ara"><span>Ara</span><input type="search" id="kisi-ara" placeholder="Ad, üniversite ya da fakülte" autocomplete="off"></label>')
    tablo = ('<div class="tablo-kap"><table class="kisiler"><thead><tr>'
             + "".join(f'<th aria-sort="{"ascending" if i == 0 else "none"}"><button type="button" class="sirala" data-sutun="{i}">{b}<span class="ok" aria-hidden="true"></span></button></th>'
                       for i, b in enumerate(["Ad Soyad", "Unvan", "Üniversite", "Fakülte"])) +
             f'</tr></thead><tbody>{"".join(satirlar)}</tbody></table></div>'
             '<p class="giris k-bos" hidden>Aramaya uyan kişi bulunamadı.</p>')
    return ust + tablo, len(kisiler)


def kisi_bolumleri(kimlikler) -> str:
    tr_html, tr_say = turkiye_listesi()
    uyan = sorted(dusunurler(), key=lambda k: tr_anahtar(dusunurler()[k]["ad"]))
    satirlar = [f'<li data-ara="{e(ara_norm(dusunurler()[k]["ad"] + " " + dusunurler()[k]["donem"]))}"><a href="{fis_url("kisi", k)}">{e(dusunurler()[k]["ad"])}</a> <span>{e(dusunurler()[k]["donem"])}</span></li>' for k in uyan]
    ul_html = ('<label class="k-ara"><span>Ara</span><input type="search" id="dusunur-ara" placeholder="Düşünürün adı" autocomplete="off"></label>'
               f'<ul class="ds-dizin">{"".join(satirlar)}</ul><p class="giris ds-bos" hidden>Aramaya uyan düşünür bulunamadı.</p>') if satirlar else '<p class="giris">Fişler hazırlanıyor.</p>'
    sayilar = {"turkiye": tr_say, "uluslararasi": len(uyan)}
    icerik = {"turkiye": tr_html, "uluslararasi": ul_html}
    dugmeler = "".join(f'<button type="button" data-sekme="{kod}" aria-pressed="{"true" if i == 0 else "false"}">{e(ad_)} '
                       f'<span class="say">{sayilar[kod]}</span></button>' for i, (kod, ad_) in enumerate(KAPSAM))
    bolumler = "".join(f'<section class="eser-bolum sekme-bolum" id="{kod}"><h2>{e(ad_)} <span class="say">{sayilar[kod]} kişi</span></h2>'
                       f'{icerik[kod]}</section>' for kod, ad_ in KAPSAM)
    return f'<div class="tur-secici sekmeler" role="group" aria-label="Kişi grubu">{dugmeler}</div>{bolumler}{KISI_JS}'


KISI_JS = """<script>
(function(){
  var d=document.querySelectorAll('.sekmeler button'), b=document.querySelectorAll('.sekme-bolum');
  function ac(kod){
    d.forEach(function(x){x.setAttribute('aria-pressed', x.dataset.sekme===kod?'true':'false');});
    b.forEach(function(s){s.hidden = s.id!==kod;});
  }
  d.forEach(function(x){x.addEventListener('click',function(){ac(x.dataset.sekme); try{history.replaceState(null,'','#'+x.dataset.sekme);}catch(_){}});});
  ac(location.hash==='#uluslararasi'?'uluslararasi':'turkiye');
  var tb=document.querySelector('table.kisiler tbody');
  if(tb){
    var ths=document.querySelectorAll('table.kisiler thead th[aria-sort]');
    var metin=function(r,i){return (r.cells[i].innerText||'').replace(/Emekli/,'').trim();};
    var kar=function(a,b){return a.localeCompare(b,'tr',{sensitivity:'base'});};
    document.querySelectorAll('button.sirala').forEach(function(btn){
      btn.addEventListener('click',function(){
        var i=+btn.dataset.sutun, th=btn.parentNode, yon=th.getAttribute('aria-sort')==='ascending'?-1:1;
        ths.forEach(function(t){t.setAttribute('aria-sort','none');});
        th.setAttribute('aria-sort',yon===1?'ascending':'descending');
        var r=[].slice.call(tb.rows);
        r.sort(function(a,b){
          var f = i===1 ? (+a.dataset.unvan)-(+b.dataset.unvan) : kar(metin(a,i),metin(b,i));
          return f*yon || kar(metin(a,0),metin(b,0));
        });
        r.forEach(function(x){tb.appendChild(x);});
      });
    });
  }
  [['kisi-ara','table.kisiler tbody tr','.k-bos'],['dusunur-ara','ul.ds-dizin li','.ds-bos']].forEach(function(a){
    var g=document.getElementById(a[0]); if(!g)return;
    var kucuk=function(s){return s.replace(/I/g,'ı').replace(/İ/g,'i').toLowerCase().replace(/[âäāàá]/g,'a').replace(/[êēëè]/g,'e').replace(/[îïīìı]/g,'i').replace(/[ôōòö]/g,'o').replace(/[ûūùü]/g,'u').replace(/ş/g,'s').replace(/ğ/g,'g').replace(/ç/g,'c').replace(/[\'`´‘’ʻʼʽʾʿ]/g,'').replace(/[-‐–]/g,' ').replace(/([a-z])\\1+/g,'$1').replace(/\\bibn[iu]l?\\b/g,'ibn').replace(/\\bibnul/g,'ibn ').replace(/\\bibn [iu]\\b/g,'ibn');};
    g.addEventListener('input',function(){
      var q=kucuk(g.value.trim()), n=0;
      document.querySelectorAll(a[1]).forEach(function(r){var v=!q||r.dataset.ara.indexOf(q)>-1; r.hidden=!v; if(v)n++;});
      document.querySelector(a[2]).hidden = n>0;
    });
  });
})();
</script>"""


TUR_SIRA = {"kitap": 0, "kitap-bolumu": 1, "makale": 2, "bildiri": 3, "tez": 4}
TUR_COGUL = [("kitap", "Kitaplar"), ("kitap-bolumu", "Kitap bölümleri"), ("makale", "Makaleler"),
             ("bildiri", "Bildiriler"), ("tez", "Tezler")]


# Eserler sayfası: eser fişleri ve DergiPark'taki Türkçe makaleler tek listede, konuya ve türe göre süzülür.
ESER_TURLERI = [("kitap", "Kitaplar"), ("kitap-bolumu", "Kitap bölümleri"), ("makale", "Makaleler"),
                ("bildiri", "Bildiriler"), ("tez", "Tezler"), ("kitap-tanitimi", "Kitap tanıtımları"),
                ("ceviri", "Tercümeler"), ("soylesi", "Söyleşiler")]
DP_TUR_ESER = {"": "makale", "kitap-tanitimi": "kitap-tanitimi", "ceviri": "ceviri",
               "ceviri-degerlendirmesi": "ceviri", "soylesi": "soylesi", "kitap": "kitap", "kitap-bolumu": "kitap-bolumu",
               "bildiri": "bildiri", "tez": "tez"}


def atalar(b) -> set:
    out = set()
    while b and ("baslik", b) in FIS:
        out.add(b)
        b = FIS[("baslik", b)].get("ust_baslik")
    return out


_UYE_ANAHTAR = {}
_KONU_YAZAR = {}


def liste_uyeleri(yazarlar) -> list:
    """Yazarlardan Türkiye akademisi listesinde olanların adres kısaltmaları (slug)."""
    if not _UYE_ANAHTAR:
        _UYE_ANAHTAR.update({ad_anahtari(v["p"]["ad"]): s for s, v in akademi_verisi().items()})
    return list(dict.fromkeys(_UYE_ANAHTAR[ad_anahtari(y)] for y in yazarlar if ad_anahtari(y) in _UYE_ANAHTAR))


def konu_yazarlari(k) -> Counter:
    """Bir başlıkta eseri olan akademisyenler ve eser sayıları. Eserler sayfasındaki Yazar süzgeciyle aynı veriden
    sayılır; başlık sayfasındaki sayı ile o sayfadaki sayı böylece birbirini tutar."""
    if not _KONU_YAZAR:
        for o in eser_ogeleri_():
            for b in o["konu"]:
                _KONU_YAZAR.setdefault(b, Counter()).update(o["uye"])
    return _KONU_YAZAR.get(k, Counter())


_ESER_OGELERI = []


def eser_ogeleri_() -> list:
    """eser_ogeleri() sonucunu bir kez hesaplayıp saklar; başlık sayfaları aynı listeyi yeniden kurmaz."""
    if not _ESER_OGELERI:
        _ESER_OGELERI.extend(eser_ogeleri())
    return _ESER_OGELERI


def eser_ogeleri() -> list:
    """Eserler sayfasındaki bütün öğeler: önce eser fişleri, ardından DergiPark makaleleri (yeniden eskiye)."""
    ogeler = []
    fisler = sorted([k for (t, k) in FIS if t == "eser"],
                    key=lambda k: (TUR_SIRA.get(FIS[("eser", k)].get("eser_turu"), 9), str(FIS[("eser", k)].get("yil", "")),
                                   tr_anahtar(FIS[("eser", k)]["baslik"])))
    akademi_adlari = {tr_kucuk(p["ad"]) for p in (yaml.safe_load((CONTENT / "turkiye_akademisi.yaml").read_text(encoding="utf-8")) or {}).get("kisiler") or []}
    for k in fisler:
        h = FIS[("eser", k)]
        yazarlar_ = [ad("kisi", FIS[("kisi", y)]) if ("kisi", y) in FIS else str(y) for y in liste(h.get("yazar"))]
        if not any(tr_kucuk(y) in akademi_adlari for y in yazarlar_):
            continue  # yabancı klasikler eserler listesine girmez; fişleri başlık sayfalarından ve kendi adreslerinden okunur
        konu = set()
        for b in liste(h.get("basliklar")):
            konu |= atalar(b)
        yazar_ad = [ad("kisi", FIS[("kisi", y)]) if ("kisi", y) in FIS else str(y) for y in liste(h.get("yazar"))]
        yazar_html = ", ".join(bag("kisi", y) for y in liste(h.get("yazar")))
        tur_ad_ = {"kitap": "Kitap", "kitap-bolumu": "Kitap bölümü", "makale": "Makale", "bildiri": "Bildiri", "tez": "Tez"}.get(h.get("eser_turu"), "")
        # Eserin başlıkları satırda yazılmaz (31 Aralık 2026); konu süzgeci satırın data-konu alanından çalışır
        yayin_, yil_ = str(h.get("yayin") or ""), str(h.get("yil") or "")
        kunye_f = ", ".join(e(x) for x in (yayin_, "" if yil_ in yayin_ else yil_) if x)  # yıl yayın bilgisinde geçiyorsa yinelenmez
        html_f = (eser_adi(eser_baglantisi(h), h["baslik"])
                  + '<span class="eser-bilgi">' + (f'<span class="yt yt-{h.get("eser_turu")}">{tur_ad_}</span>' if tur_ad_ else "")
                  + f'{yazar_html + " · " if yazar_html else ""}{kunye_f}</span>')
        ogeler.append({"html": html_f, "tur": h.get("eser_turu", ""), "konu": konu, "grup": "temel", "uye": liste_uyeleri(yazar_ad),
                       "yil": str(h.get("yil") or ""), "yazar": yazar_ad[0] if yazar_ad else "", "ad": h["baslik"],
                       "ara": ara_norm(h["baslik"])})
    for m in dp_veri():
        yazar, dergi = dp_kunye(m)
        # çok yazarlı eserde sayfası olan akademisyenler ve ilk üç yazar görünür, gerisi "ve diğerleri" olur
        if len(m["yazarlar"]) > 3:
            parcalar = [akademisyen_bag(y_) for y_ in m["yazarlar"]]
            gorunen = [p_ for i_, p_ in enumerate(parcalar) if i_ < 3 or p_.startswith("<a ")]
            yazar = ", ".join(gorunen) + (" ve diğerleri" if len(gorunen) < len(parcalar) else "")
        tur = DP_TUR_ESER[m["tur"]]
        konu = set(m["konular"] or m["ilgili"])
        etiket = f'<span class="yt yt-{tur or "makale"}">{e(DP_TUR_AD[m["tur"]] if m["tur"] else "Makale")}</span>'
        etiket += kaynak_isareti(m).strip()
        kunye_ = ", ".join(x for x in (dergi, e(m["yil"])) if x)
        html_ = (eser_adi(m["baglanti"], m["baslik"])
                 + f'<span class="eser-bilgi">{etiket}{yazar + " · " if yazar else ""}{kunye_}</span>')
        ogeler.append({"html": html_, "tur": tur, "konu": konu, "grup": "tr", "uye": liste_uyeleri(m["yazarlar"]),
                       # anahtar kelimesinde din felsefesi geçen makalelerin, akademisyen listesinde olmayan yazarları
                       "dis": [] if m.get("kaynak") else [y for y in m["yazarlar"] if y and not liste_uyeleri([y])],
                       "yil": m["yil"], "yazar": m["yazarlar"][0] if m["yazarlar"] else "", "ad": m["baslik"],
                       "ara": ara_norm(m["baslik"])})
    return ogeler


def eser_satiri(k) -> str:
    h = FIS[("eser", k)]
    yazar = ", ".join(bag("kisi", y) for y in liste(h.get("yazar")))
    bilgi = [yazar, e(h.get("yil")), e(str(h.get("eser_turu", "")).capitalize())]
    # Fişlerdeki duzey alanı (giris | ileri) şimdilik gösterilmez (31 Aralık 2026)
    if h.get("turkce_cevirisi"):
        bilgi.append("Türkçesi var")
    hedef = eser_baglantisi(h)
    if hedef:
        etiket = "DOI" if h.get("doi") else "Bağlantı"
        bilgi.append(f'<a class="dis" href="{e(hedef)}" rel="noopener">{etiket}</a>')
    if h.get("acik_erisim") == "evet":
        bilgi.append('<span class="ae">Açık erişim</span>')
    return (eser_adi("", h["baslik"])
            + f'<span class="eser-bilgi">{" · ".join(x for x in bilgi if x)}</span>')


def tez_tr_baslik(t: str) -> str:
    """Ulusal Tez Merkezi'nde büyük harfle yazılan kurum adlarını Türkçe başlık biçimine çevirir."""
    kucuk = {"ve", "ile", "için"}
    out = []
    for n, w in enumerate(t.split()):
        lw = tr_kucuk(w)
        out.append(lw if n and lw in kucuk else (("İ" if lw[:1] == "i" else "I" if lw[:1] == "ı" else lw[:1].upper()) + lw[1:]))
    return " ".join(out)


def tez_rozetleri(t: dict) -> str:
    """Tezin türü (YL/DR) ve durumu (Tamamlandı/Devam ediyor) için renkli kutucuklar."""
    dr = t["tur"] == "Doktora"
    tur = ('<span class="tz-r tz-dr" title="Doktora">DR</span>' if dr else '<span class="tz-r tz-yl" title="Yüksek lisans">YL</span>')
    durum = ('<span class="tz-r tz-devam" title="Tez hazırlanmakta ya da işlemi devam etmektedir">Devam ediyor</span>' if t["devam"]
             else '<span class="tz-r tz-tamam" title="Tez onaylanmış ve Tez Merkezi\'ne kaydedilmiştir">Tamamlandı</span>')
    return f'<span class="tez-rozetler">{tur}{durum}</span>'



# ---------------------------------------------------------------- Kavram tarihi (14 Kasım 2026)
KAVRAM_DOSYA = CONTENT / "kavramlar.yaml"
DUSUNUR_ALT_SINIR = 5  # bir düşünür, adı 2000 sonrasında en az bu kadar çalışmada geçiyorsa listelenir
_KV_KATLA = str.maketrans({"ı": "i", "â": "a", "î": "i", "û": "u", "Â": "a", "Î": "i", "Û": "u", "'": "", "’": "", "‘": "", "`": "", "´": "",
                           "ʻ": "", "ʼ": "", "ʾ": "", "ʿ": ""})


def kv_norm(s: str) -> str:
    """Kavram aramasında başlık ve anahtar kelimelerin ortak biçimi: Türkçe küçük harf, düzeltme ve kesme işaretsiz,
    harf ve rakam dışındaki her şey boşluk."""
    s = tr_kucuk(str(s or "")).translate(_KV_KATLA)
    return " " + re.sub(r"[^0-9a-zçğıöşü]+", " ", s).strip() + " "


def kv_desen(kaliplar) -> re.Pattern:
    parcalar = []
    for k in kaliplar:
        tam = k.endswith("$")
        k = kv_norm(k[:-1] if tam else k).strip()
        parcalar.append(" " + re.escape(k) + (" " if tam else ""))
    return re.compile("|".join(parcalar))


def kavram_kayitlari() -> list:
    """Kavram sayımına giren çalışmalar: (yıl, başlık metni, başlık+anahtar kelime metni).
    Kitap tanıtımları dışarıda kalır, çünkü başlıkları tanıtılan kitabın adıdır."""
    kayit = []
    for o in eser_ogeleri():
        if o.get("grup") != "temel" or not str(o.get("yil", "")).isdigit():
            continue
        kayit.append((int(o["yil"]), kv_norm(o["ad"]), kv_norm(o["ad"])))
    for m in dp_veri():
        if DP_TUR_ESER.get(m["tur"]) == "kitap-tanitimi" or not str(m.get("yil", "")).isdigit():
            continue
        b = kv_norm(m["baslik"])
        kayit.append((int(m["yil"]), b, b + kv_norm(" | ".join(m.get("kelimeler") or []))))
    if TEZ_DOSYA.exists():
        for t in json.loads(TEZ_DOSYA.read_text(encoding="utf-8")):
            # Devam eden tezler sayılmaz: YÖK onlarda başlangıç yılını verir, tamamlananlarda bitiş yılını.
            # Böylece her çalışma ortaya çıktığı yılla (makalede yayım, tezde bitiş) sayılmış olur.
            # Tamamlanan tezin başlangıç yılı biliniyorsa (devam ederken kaydedildiyse) o yıl esas alınır.
            yil_ = str(t.get("baslangic") or t.get("yil") or "")
            if not t.get("devam") and yil_.isdigit():
                b = kv_norm(t["ad"])
                kayit.append((int(yil_), b, b))
    return kayit


def kavram_verisi() -> dict:
    tanim = yaml.safe_load(KAVRAM_DOSYA.read_text(encoding="utf-8")) or {}
    kayit = kavram_kayitlari()
    son = max(y for y, _, _ in kayit)
    ilk = 2000
    yillar = list(range(ilk, son + 1))
    n = [sum(1 for y, _, _ in kayit if y == yil) for yil in yillar]
    n_once = sum(1 for y, _, _ in kayit if y < ilk)
    kavramlar = []
    for grup, anahtar in (("kavram", "kavramlar"), ("dusunur", "dusunurler")):
        for k in tanim.get(anahtar) or []:
            d = kv_desen(k["kaliplar"])
            b = [0] * len(yillar)
            t = [0] * len(yillar)
            for y, bas, tam in kayit:
                if y < ilk:
                    continue
                i = y - ilk
                if d.search(bas):
                    b[i] += 1
                if d.search(tam):  # başlık ya da anahtar kelime: çalışma başına en çok bir
                    t[i] += 1
            if grup == "dusunur" and sum(t) < DUSUNUR_ALT_SINIR:
                continue
            kavramlar.append({"ad": k["ad"], "grup": grup, "ara": k.get("ara") or k["ad"], "b": b, "t": t})
    return {"yillar": yillar, "n": n, "n_once": n_once, "toplam": len(kayit), "kavramlar": kavramlar,
            "anahtarli": sum(1 for _, bas, tam in kayit if bas != tam)}


def donem_tablolari(v: dict, uzunluk: int = 5, en_az: int = 8) -> dict:
    """Son beş yıl ile ondan önceki beş yılın karşılaştırması: en çok çalışılan, yükselen ve gerileyen kavramlar."""
    Y = v["yillar"]
    son = list(range(len(Y) - uzunluk, len(Y)))
    once = list(range(len(Y) - 2 * uzunluk, len(Y) - uzunluk))
    ns, no = sum(v["n"][i] for i in son), sum(v["n"][i] for i in once)
    satir = []
    for k in v["kavramlar"]:
        if k["grup"] != "kavram":
            continue
        cs, co = sum(k["t"][i] for i in son), sum(k["t"][i] for i in once)
        satir.append({"ad": k["ad"], "cs": cs, "co": co, "os": 100 * cs / ns, "oo": 100 * co / no})
    for r in satir:
        r["fark"] = r["os"] - r["oo"]
    return {"son": f"{Y[son[0]]}-{Y[son[-1]]}", "once": f"{Y[once[0]]}-{Y[once[-1]]}", "ns": ns, "no": no,
            "en_cok": sorted(satir, key=lambda r: -r["os"])[:10],
            "yukselen": [r for r in sorted(satir, key=lambda r: -r["fark"]) if r["cs"] >= en_az and r["fark"] > 0][:8],
            "gerileyen": [r for r in sorted(satir, key=lambda r: r["fark"]) if r["co"] >= en_az and r["fark"] < 0][:8]}


def render_kavram_tarihi() -> str:
    v = kavram_verisi()
    dt = donem_tablolari(v)
    yuzde = lambda x: "%" + f"{x:.1f}".replace(".", ",")
    def dugmeler(grup):
        ks = sorted([k for k in v["kavramlar"] if k["grup"] == grup], key=lambda k: tr_anahtar(k["ad"]))
        return "".join(f'<button type="button" data-ad="{e(k["ad"])}" aria-pressed="false">{e(k["ad"])} '
                       f'<span class="say">{sum(k["t"])}</span></button>' for k in ks)
    def ad_(r):
        return f'<button type="button" class="kt-sec" data-ad="{e(r["ad"])}">{e(r["ad"])}</button>'
    def tablo(baslik, satirlar, sutunlar):
        govde = "".join("<tr>" + "".join(f"<td>{f(r)}</td>" for _, f in sutunlar) + "</tr>" for r in satirlar)
        return (f'<div class="kt-donem"><h3>{baslik}</h3><div class="kt-tablo-kap"><table class="kt-tablo"><thead><tr>'
                + "".join(f"<th>{b}</th>" for b, _ in sutunlar) + f"</tr></thead><tbody>{govde}</tbody></table></div></div>")
    t_cok = tablo(f"En çok çalışılanlar ({dt['son']})", dt["en_cok"],
                  [("Kavram", ad_), ("Çalışma", lambda r: r["cs"]), ("Oran", lambda r: yuzde(r["os"]))])
    t_yuk = tablo("Yükselenler", dt["yukselen"],
                  [("Kavram", ad_), (dt["once"], lambda r: yuzde(r["oo"])), (dt["son"], lambda r: yuzde(r["os"]))])
    t_ger = tablo("Gerileyenler", dt["gerileyen"],
                  [("Kavram", ad_), (dt["once"], lambda r: yuzde(r["oo"])), (dt["son"], lambda r: yuzde(r["os"]))])
    veri = json.dumps({"y": v["yillar"], "n": v["n"], "k": [{"a": k["ad"], "t": k["t"]} for k in v["kavramlar"]]},
                      ensure_ascii=False, separators=(",", ":"))
    body = (
        harita_ust("kavram-tarihi", "Kavram tarihi") +
        '<details class="acik-not"><summary>Açıklamayı oku</summary><p class="aciklama-kisa">Türkiye\'de yayımlanan din felsefesi çalışmalarında kavramların ve düşünürlerin yıllar içindeki yeri. '
        f'Sayım, sitedeki <a href="{SITE_URL}/eserler/">eserlerin</a> ve <a href="{SITE_URL}/tezler/">tezlerin</a> başlıklarına ve, '
        'bulunduğu yerde, yazarların verdiği anahtar kelimelere dayanır. Değerler, çalışmaların yüzde kaçında kavramın geçtiğini gösterir. '
        'Yöntem ve sınırlılıklar sayfanın sonunda açıklanmıştır. '
        f'{DUZELTME_NOTU}</p></details>'
        '<div class="kt-cizim-kap"><div class="kt-secili" aria-live="polite"></div>'
        '<svg class="kt-cizim" viewBox="0 0 720 320" role="img" aria-label="Seçili kavramların yıllara göre oranı"></svg>'
        '<p class="kt-ipucu"></p></div>'
        '<p class="secim-etiket secim-ayrac">Kavramlar</p><p class="kt-not">Seçilen her kavram çizime eklenir; yeniden basınca çıkar. Sayılar, 2000 sonrası toplam çalışma sayısıdır.</p>'
        f'<div class="tur-secici kt-liste" role="group" aria-label="Kavramlar">{dugmeler("kavram")}</div>'
        f'<p class="secim-etiket kt-dus-etiket">Düşünürler</p><p class="kt-not">Adı en az {DUSUNUR_ALT_SINIR} çalışmanın başlığında ya da anahtar kelimelerinde geçen düşünürler.</p><div class="tur-secici kt-liste" role="group" aria-label="Düşünürler">{dugmeler("dusunur")}</div>'
        '<div class="susleme" aria-hidden="true"><span>❦</span></div><h2 id="genel-gorunum">Genel görünüm</h2>'
        f'<p class="aciklama-kisa">Son beş yılda ({dt["son"]}, {dt["ns"]} çalışma) en çok çalışılan kavramlar ile bir önceki beş yıla ({dt["once"]}, {dt["no"]} çalışma) göre '
        'payı en çok artan ve azalan kavramlar. Yükselen ve gerileyen kavramlar, iki dönemdeki oranın farkına göre sıralanmıştır; '
        'en az sekiz çalışmaya dayanmayan değişimler listeye alınmaz. Kavram adına basıldığında eğrisi yukarıda çizilir.</p>'
        f'<div class="kt-donemler">{t_cok}{t_yuk}{t_ger}</div>'
        '<div class="susleme" aria-hidden="true"><span>❦</span></div><h2 id="yontem">Yöntem</h2><div class="kt-yontem">'
        f'<p><strong>Kaynak.</strong> Sayım, sitede listelenen {v["toplam"]} çalışmaya dayanır: eserler sayfasındaki kitap, kitap bölümü, makale, bildiri ve tercümeler '
        'ile tezler sayfasındaki tamamlanmış yüksek lisans ve doktora tezleri. Her çalışma ortaya çıktığı yılla sayılır: yayınlar yayım yılıyla, tezler bitiş yılıyla. '
        'Devam eden tezler sayıma girmez, çünkü YÖK bu tezlerde bitiş değil başlangıç yılını vermektedir. '
        'YÖK tamamlanan tezlerin başlangıç yılını yayımlamadığından site, devam eden tezlerin başlangıç yılını Kasım 2026\'dan itibaren kaydetmektedir; '
        'bu tezler tamamlandığında başlangıç yılıyla sayılacaktır. '
        'Kitap tanıtımları da, başlıkları tanıtılan kitabın adı olduğu için sayıma girmez. '
        f'Çizim 2000 yılından başlar; daha önceki {v["n_once"]} çalışma, yıllık değer veremeyecek kadar az olduğundan dışarıda bırakılmıştır.</p>'
        '<p><strong>Kavram listesi.</strong> Aranabilen kavramlar serbest kelimeler değil, din felsefesinin yerleşik problem ve kavramlarından '
        'derlenmiş kapalı bir listedir. Her kavram, Türkçe ve İngilizce karşılıklarını ve ek almış biçimlerini kapsayan kalıplarla tanımlanır '
        '(örneğin “kötülük problemi” kavramı teodise ve theodicy kelimelerini de içerir). Liste ve kalıplar sitenin kaynak dosyalarında açıktır.</p>'
        '<p><strong>Sayım birimi.</strong> Birim çalışmadır. Bir kavram, başlıkta ya da anahtar kelimelerde kaç kez ve kaç farklı biçimde geçerse geçsin, '
        'bir çalışma için en çok bir kez sayılır. Buna karşılık bir çalışma birden fazla kavrama girebilir: “ibadet” ve “ahlak” kavramlarını birlikte işleyen '
        'bir makale her iki kavramda da bir kez sayılır. Bu yüzden kavramların oranları toplanınca yüzde yüzü aşar.</p>'
        f'<p><strong>Anahtar kelimeler.</strong> Anahtar kelime, DergiPark ve ORCID gibi kaynaklardan alınan {v["anahtarli"]} çalışmada bulunur; kitaplarda, '
        'bildirilerin çoğunda ve tezlerde yoktur. Başlıkla yetinen bir sayımla karşılaştırıldığında kavramların sıralaması neredeyse aynı kalmakta, '
        'yıllara göre seyir de büyük ölçüde örtüşmektedir. Anahtar kelimeler başlığa girmemiş kavramları yakaladığı için sayıma dahil edilmiştir.</p>'
        '<p><strong>Oran ve düzeltme.</strong> Yıllık çalışma sayısı 2000\'lerin başında birkaç düzine iken son yıllarda birkaç yüze çıkmıştır. '
        'Bu nedenle ham sayı yerine oran kullanılır: bir kavramın geçtiği çalışma sayısı, aynı yıldaki bütün çalışmaların sayısına bölünür. '
        'Küçük yıllardaki dalgalanmayı azaltmak için çizimdeki her nokta, o yıl ile önceki ve sonraki yılın toplamından hesaplanır (üç yıllık kayan pencere). '
        'Çalışma sayısı 60\'ın altındaki yıllar çizimde silik gösterilir.</p>'
        '<p><strong>Sınırlılıklar.</strong> Sayım tam metinlere değil başlık ve anahtar kelimelere dayanır, yani yazarların öne çıkardığı kavramı ölçer. '
        'Liste Türkiye\'deki din felsefesi literatürünün tamamı değil, sitenin derlediği kısmıdır; tezler, hocaları sitedeki listede yer alan danışmanların '
        'yönettiği tezlerle sınırlıdır. İçinde bulunulan yılın verisi eksiktir.</p>'
        '</div>'
        f'<script>var KT={veri};</script>' + KAVRAM_JS)
    return page(f"Kavram tarihi · {SITE_NAME}", kagit(body, "by-genis"), "kavram-tarihi", canonical=f"{SITE_URL}/kavram-tarihi/",
                desc="Türkiye'deki din felsefesi çalışmalarında kavramların ve düşünürlerin yıllar içindeki yeri.")


KAVRAM_JS = """<script>
(function(){
  var R=['#1f3f6e','#a84a14','#2f6b4f','#7a3f86','#b07d12','#2b7c8c','#9b2c4a','#5a6b2a','#6b5242','#4d5bb0'], sec=[], kay='t', svg=document.querySelector('.kt-cizim'), ip=document.querySelector('.kt-ipucu');
  var W=720,H=320,L=44,Rr=12,T=14,B=34, Y=KT.y, N=KT.n, by={};
  KT.k.forEach(function(k){by[k.a]=k;});
  function seri(k){return Y.map(function(_,i){var c=0,n=0;for(var j=i-1;j<=i+1;j++){if(j<0||j>=Y.length)continue;c+=k[kay][j];n+=N[j];}return {v:n?100*c/n:0,c:k[kay][i],n:N[i]};});}
  function x(i){return L+(W-L-Rr)*i/(Y.length-1);}
  function ns(t,a){var e=document.createElementNS('http://www.w3.org/2000/svg',t);for(var k in a)e.setAttribute(k,a[k]);return e;}
  function ciz(){
    while(svg.firstChild)svg.removeChild(svg.firstChild);
    var olc=W/Math.max(280,svg.getBoundingClientRect().width||W); svg.style.fontSize=Math.min(20,Math.max(10,12.5*olc))+'px';
    var ss=sec.map(function(a){return seri(by[a]);}), mx=0;
    ss.forEach(function(s){s.forEach(function(p){if(p.v>mx)mx=p.v;});});
    var ust=mx<=2?2:mx<=5?5:mx<=10?10:mx<=15?15:mx<=20?20:Math.ceil(mx/10)*10, adim=ust<=5?1:ust<=10?2:ust<=20?5:10;
    function y(v){return T+(H-T-B)*(1-v/ust);}
    for(var v=0;v<=ust+1e-9;v+=adim){svg.appendChild(ns('line',{x1:L,x2:W-Rr,y1:y(v),y2:y(v),'class':'kt-izgara'}));
      var t=ns('text',{x:L-6,y:y(v)+4,'text-anchor':'end','class':'kt-eksen'});t.textContent='%'+v;svg.appendChild(t);}
    Y.forEach(function(yl,i){if(N[i]<60)svg.appendChild(ns('rect',{x:x(i)-(W-L-Rr)/(Y.length-1)/2,y:T,width:(W-L-Rr)/(Y.length-1),height:H-T-B,'class':'kt-silik'}));
      if(yl%5===0||i===Y.length-1){var t=ns('text',{x:x(i),y:H-B+18,'text-anchor':'middle','class':'kt-eksen'});t.textContent=yl;svg.appendChild(t);}});
    ss.forEach(function(s,si){var d='';s.forEach(function(p,i){d+=(i?'L':'M')+x(i).toFixed(1)+' '+y(p.v).toFixed(1);});
      svg.appendChild(ns('path',{d:d,fill:'none',stroke:R[si%R.length],'stroke-width':2.2,'stroke-linejoin':'round'}));});
    var cizgi=ns('line',{y1:T,y2:H-B,'class':'kt-imlec',visibility:'hidden'});svg.appendChild(cizgi);
    var alan=ns('rect',{x:L,y:T,width:W-L-Rr,height:H-T-B,fill:'transparent'});svg.appendChild(alan);
    function goster(ev){var r=svg.getBoundingClientRect(),px=(ev.touches?ev.touches[0].clientX:ev.clientX)-r.left,sx=px*W/r.width;
      var i=Math.max(0,Math.min(Y.length-1,Math.round((sx-L)/(W-L-Rr)*(Y.length-1))));
      cizgi.setAttribute('x1',x(i));cizgi.setAttribute('x2',x(i));cizgi.setAttribute('visibility','visible');
      ip.innerHTML='<b>'+Y[i]+'</b> · '+N[i]+' çalışma'+(sec.length?' · ':'')+sec.map(function(a,si){var p=ss[si][i];
        return '<span style="color:'+R[si%R.length]+'">'+a+': '+p.c+' çalışma, %'+p.v.toFixed(1).replace('.',',')+'</span>';}).join(' · ');}
    alan.addEventListener('mousemove',goster);alan.addEventListener('touchstart',goster,{passive:true});alan.addEventListener('touchmove',goster,{passive:true});
    alan.addEventListener('mouseleave',function(){cizgi.setAttribute('visibility','hidden');ipsifir();});
    var sl=document.querySelector('.kt-secili');sl.innerHTML='';
    sec.forEach(function(a,si){var b=document.createElement('button');b.type='button';b.className='kt-cip';b.style.borderColor=R[si%R.length];b.style.color=R[si%R.length];
      b.innerHTML='<span>'+a+'</span> <span aria-hidden="true">×</span>';b.title='Çizimden çıkar';b.onclick=function(){degis(a);};sl.appendChild(b);
      });
    if(!sec.length)sl.textContent='Aşağıdan bir kavram seçin.';
    document.querySelectorAll('.kt-liste button').forEach(function(b){var i=sec.indexOf(b.dataset.ad);b.setAttribute('aria-pressed',i>-1?'true':'false');b.style.setProperty('--renk',i>-1?R[i%R.length]:'transparent');});
    ipsifir(); yazUrl();
  }
  function ipsifir(){ip.textContent='Değerleri görmek için çizimin üzerinde gezinin.';}
  function degis(a){var i=sec.indexOf(a);if(i>-1)sec.splice(i,1);else sec.push(a);ciz();}
  function yazUrl(){var p=new URLSearchParams();if(sec.length)p.set('k',sec.join('|'));
    try{history.replaceState(null,'',location.pathname+(p.toString()?'?'+p:''));}catch(_){}}
  document.querySelectorAll('.kt-liste button').forEach(function(b){b.addEventListener('click',function(){degis(b.dataset.ad);});});
  document.querySelectorAll('.kt-sec').forEach(function(b){b.addEventListener('click',function(){sec=[b.dataset.ad];ciz();window.scrollTo({top:svg.getBoundingClientRect().top+scrollY-120,behavior:'smooth'});});});
  var p=new URLSearchParams(location.search);
  sec=(p.get('k')||'Kötülük problemi|Dinî tecrübe|Yapay zekâ ve teknoloji').split('|').filter(function(a){return by[a];});
  ciz();
  var rz;window.addEventListener('resize',function(){clearTimeout(rz);rz=setTimeout(ciz,150);});
})();
</script>"""



# ---------------------------------------------------------------- Harita: kelime bulutu ve sayılar (14 Kasım 2026)
KB_DUR = set("""mıdır midir mudur müdür nedir nelerdir olabilir giriş konular ve ile veya ya da de ki mi mı mu mü bir bu şu o için üzerine üzerinde bağlamında açısından göre olarak
gibi kadar arasında arası arasındaki ait dair karşı yönelik ilişkin hakkında itibaren sonra önce olan olmak olması
din dini dinin dinler dinlerin dinde dine dinsel felsefe felsefesi felsefesinde felsefesinin felsefi felsefeye
felsefenin bakış değerlendirme değerlendirilmesi inceleme incelenmesi analiz analizi çalışma örneği örnek örneğinde
bağlam yaklaşım yaklaşımı yaklaşımlar problem problemleri sorun sorunu meselesi mesele kavram kavramı anlayış anlayışı
görüş görüşü görüşleri düşünce düşüncesi düşüncesinde düşüncede ilişki ilişkisi ilişkileri perspektif perspektifinden
açıdan çerçevesinde ışığında temelinde üzerinden merkezli karşılaştırmalı karşılaştırılması mukayeseli bakımından
eleştiri eleştirisi eleştirel yeni bazı temel genel türk türkiye islam muhammed ibn ibni john william al el hz
teori teorisi kuram kuramı tartışma tartışmaları tartışmalar çağdaş modern klasik dönem dönemi etki etkisi rolü yeri
önemi imkânı imkanı sınırları boyutu temelleri kaynakları özelinde ekseninde izinde mülahazalar bağlamda bağlamı
okuma okuması model modeli açısı tahlil tahlili değerlendirmesi problemi problemleri problemine sorunsalı çağ çağda
thomas paul adlı eserinde eseri denemesi değeri dönüşümü iddiaları felsefî araştırmaları ilkesi tasavvur tasavvuru""".split())
KB_IFADE = [(r"yapay\s+zek[aâ]", "yapay_zekâ"), (r"kur['’]an", "kur_an"), (r"ibn[iu]?['’]?\s*s[iî]n[aâ]", "ibn_sina"),
            (r"ibn[iu]?['’]?\s*r[uü]şd", "ibn_rüşd"), (r"ibn[iu]?['’]?l?\s*-?\s*arab[iî]", "ibn_arabi"),
            (r"thomas\s+aquinas", "aquinas"), (r"said\s+nurs[iî]", "said_nursi"), (r"celâleddîn\s+rûmî|mevlânâ\s+celâleddîn", "mevlânâ")]
KB_GORUNUM = {"yapay_zekâ": "yapay zekâ", "kur_an": "Kur'an", "ibn_sina": "İbn Sînâ", "ibn_rüşd": "İbn Rüşd",
              "ibn_arabi": "İbnü'l-Arabî", "said_nursi": "Said Nursî"}
_KB_EKLER = ("larının", "lerinin", "sindeki", "sındaki", "sinde", "sında", "sının", "sinin", "sine", "sına", "ların", "lerin",
             "ları", "leri", "lar", "ler", "nın", "nin", "nun", "nün", "ında", "inde", "unda", "ünde", "ine", "ına", "une", "üne",
             "dan", "den", "tan", "ten", "da", "de", "ta", "te", "yı", "yi", "ye", "ya", "nı", "ni", "ın", "in", "un", "ün",
             "sı", "si", "su", "sü")


def kb_kok(w: str) -> str:
    """Kelime bulutunda aynı kelimenin ekli biçimlerini bir araya toplamak için kaba bir kök: kesmeden sonrası atılır,
    düzeltme işaretleri yok sayılır, yaygın çekim ekleri sondan bir kez kırpılır (en az dört harf kalır)."""
    w = re.sub(r"(.)\1", r"\1", re.split(r"['’]", w)[0].translate(str.maketrans("âîû", "aiu")))  # Gazzâlî = Gazali
    for ek in _KB_EKLER:
        if w.endswith(ek) and len(w) - len(ek) >= 4:
            w = w[: -len(ek)]
            break
    else:
        if w[-1:] in "iıuü" and len(w) >= 4:
            w = w[:-1]
    return re.sub(r"ğ$", "k", w)


def _ingilizce_mi(t: str) -> bool:
    return len(re.findall(r"\b(the|of|and|in|on|to|for|a|an|is|with|from)\b", t.lower())) >= 1 and not re.search(r"[çğıöşüÇĞİÖŞÜ]", t)


_KB_SAYAC = None


_KB_ADLAR = None
KB_EK_ADLAR = ["İsmail Hakkı İzmirli", "İzmirli İsmail Hakkı", "Fahreddin er-Râzî", "Hannah Arendt", "Fahreddin Râzî", "Fakhr al-Dīn al-Rāzī", "Fakhr-al-Dīn al-Rāzī", "Fahrüddîn er-Râzî",
                "Yunus Emre", "Hacı Bektaş Veli", "Mevlânâ Celâleddîn Rûmî", "Niyâzî-i Mısrî", "Eşrefoğlu Rûmî",
                "Alvin Plantinga", "Richard Swinburne", "John Hick", "William Alston", "Nicholas Wolterstorff", "Ninian Smart",
                "William James", "Evelyn Underhill", "Mark Wynn", "Rudolf Otto", "Paul Tillich", "Immanuel Kant", "David Hume",
                "Ludwig Wittgenstein", "Martin Heidegger", "Søren Kierkegaard", "Soren Kierkegaard", "Friedrich Schleiermacher",
                "Mulla Sadra", "Molla Sadra"]


def kb_ad_ifadeleri() -> list:
    """Kişi adları (sitedeki kişi fişleri ve birkaç ek ad) kelime bulutunda bölünmesin diye 'ad_soyad' tek kelimeye çevrilir."""
    global _KB_ADLAR
    if _KB_ADLAR is None:
        adlar = {ad(t, h) for (t, k), h in FIS.items() if t == "kisi"} | set(KB_EK_ADLAR)
        sonuc = []
        for a_ in sorted((x for x in adlar if len(x.split()) >= 2), key=len, reverse=True):
            kucuk = tr_kucuk(a_)
            ham = r"\s+".join(re.escape(x) for x in kucuk.split())
            es = "_".join(kucuk.split())
            sade = ham.translate(str.maketrans("âîû", "aiu"))
            desen = f"(?<![\\w])(?:{ham}|{sade})(?![\\w])" if sade != ham else f"(?<![\\w]){ham}(?![\\w])"
            sonuc.append((desen, es))
            KB_GORUNUM.setdefault(es, a_)
        _KB_ADLAR = sonuc
    return _KB_ADLAR


def kb_kokler(bas: str, kel) -> dict:
    """Bir çalışmanın başlığından ve Türkçe anahtar kelimelerinden {kök: görünen biçim} üretir (kelime bulutu kuralları)."""
    ing, tr_ = _KB_SAYAC
    parcalar = ([] if _ingilizce_mi(bas) else [bas]) + [k for k in (kel or []) if not _ingilizce_mi(k)]
    birlesik = " | ".join(parcalar)

    def _ad_birle(m):  # "Peter Van Inwagen" gibi ad ortalı (van, von, der) kişi adları tek kelime olur, fişi olmasa da
        es = "_".join(tr_kucuk(m.group(0)).split())
        KB_GORUNUM.setdefault(es, m.group(0))
        return es
    birlesik = re.sub(r"(?<![\w])[A-ZÇĞİÖŞÜ]\w+\s+(?:Van|Von|Der|van|von|der)\s+[A-ZÇĞİÖŞÜ]\w+", _ad_birle, birlesik)
    metin = tr_kucuk(birlesik)
    for d_, r_ in KB_IFADE + kb_ad_ifadeleri():
        metin = re.sub(d_, r_, metin)
    kokler = {}
    for w in re.findall(r"[\wâîû'’]+", metin):
        wl = w.strip("'’_")
        yalin = re.split(r"['’]", wl)[0]
        if len(yalin) < 3 or yalin.isdigit() or yalin in KB_DUR or ing[yalin] > tr_[yalin] or \
                ("_" not in yalin and not re.search(r"[çğıöşüâîû]", yalin) and not tr_[yalin]):
            continue
        k = kb_kok(wl)
        if k in KB_DUR or kb_kok(yalin) in KB_DUR:
            continue
        kokler.setdefault(k, KB_GORUNUM.get(yalin, yalin))
    return kokler


def _kisalt(x: str, n: int = 14) -> str:
    return x if len(x) <= n else x[: n - 1].rstrip() + "…"


def _kisi_idx(v, ogeler):
    """Kişi sayfası çizimleri için: başlık -> yayın sırası eşlemeleri (ogeler dizinine göre)."""
    idx = {}
    for i, o in enumerate(ogeler):
        idx.setdefault(o["ad"], i)
    bs = {}
    for m in v["makaleler"]:
        i = idx.get(m["baslik"])
        if i is not None:
            bs[i] = [b for b in (m["konular"] or m["ilgili"]) if ("baslik", b) in FIS and not FIS[("baslik", b)].get("ust_baslik")]
    for k in v["kitaplar"]:
        h = FIS[("eser", k)]
        i = idx.get(h["baslik"])
        if i is not None:
            bs[i] = [b for b in liste(h.get("basliklar")) if ("baslik", b) in FIS and not FIS[("baslik", b)].get("ust_baslik")]
    return idx, bs


def kisi_haritalari(v, s: str, ogeler) -> str:
    """Kişi sayfası yan sütunu: yıllara göre yayın, kavram tarihi, ilişki ağı. Üçü de etkileşimli: bir öğeye basınca
    soldaki yayın listesi o öğeye göre süzülür (KISI_ETKI_JS)."""
    idx, bs = _kisi_idx(v, ogeler)
    ciktilar = []
    W = 240
    kutu = ('<h2>%s</h2><div class="kb-kap kisi-kb"><svg class="kb-bulut%s" viewBox="0 0 %d %d" role="group" aria-label="%s">%s</svg>'
            '<p class="kb-alt">%s</p></div>')
    # --- yıllara göre yayın
    yil_i = {}
    for i, o in enumerate(ogeler):
        if str(o.get("yil", "")).isdigit():
            yil_i.setdefault(int(o["yil"]), []).append(i)
    if len(yil_i) >= 2:
        y0, y1 = min(yil_i), max(yil_i)
        H, B, T = 130, 20, 14
        n = y1 - y0 + 1
        gw = (W - 8) / n
        mx = max(len(x) for x in yil_i.values())
        adim = 1 if n <= 7 else max(2, math.ceil(29 / gw))  # yıl yazıları üst üste binmesin
        sayi_boy = 10.5 if gw >= (12.5 if mx > 9 else 6.5) else 8
        p = [f'<line x1="4" x2="{W - 4}" y1="{H - B}" y2="{H - B}" stroke="#c9ced6"/>']
        for j in range(n):
            y = y0 + j
            x = 4 + j * gw
            if y in yil_i:
                h = (H - B - T) * len(yil_i[y]) / mx
                p.append(f'<g data-i="{",".join(map(str, yil_i[y]))}" data-e="{y} yılı yayınları" tabindex="0" role="button" aria-label="{y}: {len(yil_i[y])} yayın">'
                         f'<rect x="{x:.1f}" y="{T}" width="{gw:.1f}" height="{H - B - T}" fill="transparent"/>'
                         f'<rect x="{x + gw * 0.12:.1f}" y="{H - B - h:.1f}" width="{gw * 0.76:.1f}" height="{h:.1f}" fill="#23446e"><title>{y}: {len(yil_i[y])} yayın</title></rect>'
                         f'<text x="{x + gw / 2:.1f}" y="{H - B - h - 3:.1f}" text-anchor="middle" font-size="{sayi_boy}" fill="#1d2330">{len(yil_i[y])}</text></g>')
            if (y1 - y) % adim == 0:
                p.append(f'<text x="{min(max(x + gw / 2, 13), W - 13):.1f}" y="{H - 6}" text-anchor="middle" font-size="10.5" fill="#5c6370">{y}</text>')
        ciktilar.append(kutu % ("Yıllara göre yayın", "", W, H, "Yıllara göre yayın sayısı", "".join(p), "Bir yıla basınca o yılın yayınları listelenir."))
    # --- kavram tarihi
    ana = [(b, c) for b, c in v["baslik"].items() if ("baslik", b) in FIS and not FIS[("baslik", b)].get("ust_baslik")]
    ana = sorted(ana, key=lambda x: (-x[1], FIS[("baslik", x[0])].get("sira", 99)))[:6]
    nokta = {}
    for i, bl in bs.items():
        yy = ogeler[i].get("yil", "")
        if str(yy).isdigit():
            for b in bl:
                if any(b == a for a, _ in ana):
                    nokta.setdefault((b, int(yy)), []).append(i)
    ana = [(b, c) for b, c in ana if any(bb == b for bb, _ in nokta)]
    yl = sorted({y for _, y in nokta})
    if len(ana) >= 2 and len(yl) >= 2:
        L = 92
        a0, a1 = yl[0], yl[-1]
        gw = (W - L - 12) / max(a1 - a0, 1)
        rh = 26
        H = 14 + rh * len(ana) + 22
        renk = ["#23446e", "#86641e", "#2f6b4f", "#a84a14", "#7a3f86", "#1f6b78"]
        p = []
        for r, (b, _) in enumerate(ana):
            cy = 18 + r * rh
            tum = sorted({i for (bb, _y), ii in nokta.items() if bb == b for i in ii})
            ad_ = FIS[("baslik", b)]["ad"]
            p.append(f'<line x1="{L - 4}" x2="{W - 6}" y1="{cy}" y2="{cy}" stroke="#e3e6eb"/>'
                     f'<text data-i="{",".join(map(str, tum))}" data-e="{e(ad_)} yayınları" tabindex="0" role="button" x="{L - 8}" y="{cy + 3.5}" '
                     f'text-anchor="end" font-size="10.5" fill="#1d2330">{e(_kisalt(ad_, 14))}<title>{e(ad_)}</title></text>')
            for y in yl:
                ii = nokta.get((b, y))
                if ii:
                    p.append(f'<circle data-i="{",".join(map(str, ii))}" data-e="{e(ad_)}, {y}" tabindex="0" role="button" cx="{L + (y - a0) * gw:.1f}" cy="{cy}" '
                             f'r="{min(4.2 + 2.6 * math.sqrt(len(ii) - 1), 11):.1f}" fill="{renk[r % 6]}"><title>{e(ad_)}, {y}: {len(ii)} yayın</title></circle>')
        yazili = [a1]  # son yıl hep yazılır; ötekiler yazılmış olanlara yer bırakıyorsa
        for y in [a0] + yl[-2:0:-1]:
            if all(abs(y - z) * gw >= 26 for z in yazili):
                yazili.append(y)
        for y in yl:
            if y in yazili:
                p.append(f'<text x="{L + (y - a0) * gw:.1f}" y="{H - 6}" text-anchor="middle" font-size="10.5" fill="#5c6370">{y}</text>')
        ciktilar.append(kutu % ("Kavram tarihi", "", W, H, "Başlıkların yıllara göre dağılımı", "".join(p),
                                "Bir başlığa ya da noktaya basınca ilgili yayınlar listelenir."))
    # --- ilişki ağı: kişi, başlıklar, yayınlar
    ana2 = [(b, c) for b, c in ana if any(b in bl for bl in bs.values())][:6]
    if not ciktilar:
        return ""
    return "".join(ciktilar)


KISI_ETKI_JS = """(function(){
document.addEventListener('click',function(ev){var el=ev.target.closest&&ev.target.closest('.kisi-kb [data-i]');if(!el)return;
 var ids=el.getAttribute('data-i').split(',').filter(Boolean).map(Number);
 if(window.kisiFiltre)window.kisiFiltre(el.getAttribute('data-e')||'',ids.map(function(i){return KISI_T[i]}));});
document.addEventListener('keydown',function(ev){if((ev.key==='Enter'||ev.key===' ')&&ev.target.matches&&ev.target.matches('.kisi-kb [data-i]')){ev.preventDefault();ev.target.dispatchEvent(new MouseEvent('click',{bubbles:true}))}});
document.querySelectorAll('svg.kisi-ag').forEach(function(sv){
 sv.addEventListener('mouseover',function(ev){var b=ev.target.closest('[data-b]');if(!b)return;var k=b.getAttribute('data-b');sv.classList.add('sol');
  sv.querySelectorAll('[data-b="'+k+'"]').forEach(function(x){x.classList.add('ac')})});
 sv.addEventListener('mouseout',function(){sv.classList.remove('sol');sv.querySelectorAll('.ac').forEach(function(x){x.classList.remove('ac')})})});
})();"""


KB_ING_DUR = set("""the of and in on a an to for from by with as is are its his her their through between into at or towards toward new
about that this what how does beyond under over against after before not be been was were it we our one two than then them they
religion religious philosophy philosophical study studies analysis approach review case perspective perspectives view views
thought concept concepts problem problems role question questions case introduction part edition volume""".split())


def kb_kokler_ing(bas: str, kel) -> dict:
    """İngilizce başlık ve anahtar kelimelerden {kök: görünen biçim}; yalnızca kişi sayfalarındaki bulut için."""
    metin = " | ".join([bas] + [k for k in (kel or []) if _ingilizce_mi(k)]).replace("İ", "i").lower()
    for d_, r_ in KB_IFADE + kb_ad_ifadeleri():
        metin = re.sub(d_, r_, metin)
    kokler = {}
    for w in re.findall(r"[a-zA-Z\u00c0-\u024f_]+(?:['’\-][a-zA-Z\u00c0-\u024f]+)*", metin):
        w = w.strip("_'’-")
        if len(w) < 4 or w in KB_ING_DUR:
            continue
        k = w
        if k.endswith("ies") and len(k) > 5:
            k = k[:-3] + "y"
        elif k.endswith("s") and len(k) > 4 and not k.endswith(("ss", "us", "is")):
            k = k[:-1]
        if k in KB_ING_DUR:
            continue
        kokler.setdefault(k, KB_GORUNUM.get(w, w))
    return kokler


def kisi_bulutu(ogeler, makaleler) -> str:
    """Kişi sayfası için yayın başlıklarından ve anahtar kelimelerinden küçük bir kelime bulutu (HTML)."""
    if _KB_SAYAC is None:
        kelime_verisi()
    kel = {m["baslik"]: m.get("kelimeler") for m in makaleler}
    sayac, bicim, kimde = Counter(), {}, {}
    for oi, o in enumerate(ogeler):
        kk = kb_kokler_ing(o["ad"], kel.get(o["ad"])) if _ingilizce_mi(o["ad"]) else kb_kokler(o["ad"], kel.get(o["ad"]))
        for k, b in kk.items():
            sayac[k] += 1
            bicim.setdefault(k, Counter())[b] += 1
            kimde.setdefault(k, []).append(oi)
    sayac = Counter({k: n for k, n in sayac.items() if n >= 2})
    if len(sayac) < 5:
        return ""
    top = sorted(sayac.items(), key=lambda kv: (-kv[1], kv[0]))[:22]
    veri = json.dumps([[bicim[k].most_common(1)[0][0], n, kimde[k]] for k, n in top], ensure_ascii=False, separators=(",", ":"))
    return ('<h2>Kelime bulutu</h2><div class="kb-kap kisi-kb"><svg class="kb-bulut" viewBox="0 0 300 250" role="group" '
            'aria-label="Çalışma başlıklarında sık geçen kelimeler"></svg><p class="kb-alt">Bir kelimeye basınca o kelimeyi içeren yayınlar listelenir.</p></div>'
            f'<script>(function(){{var D={veri};{KISI_KB_JS}}})();</script>')


KISI_KB_JS = """var svg=document.currentScript.previousElementSibling.querySelector('svg'),W=300,H=250,
R=['#23446e','#86641e','#a84a14','#2f6b4f','#5c6370','#7a3f86','#1f6b78','#9b2c4a'],cv=document.createElement('canvas').getContext('2d'),
FONT=getComputedStyle(document.body).getPropertyValue('--display')||'Georgia,serif';
function ust(s){return s.toLocaleUpperCase('tr');}
function kes(a,b){return !(a.x+a.w<b.x||b.x+b.w<a.x||a.y+a.h<b.y||b.y+b.h<a.y);}
function ciz(){var mx=D[0][1],mn=D[D.length-1][1],kut=[];
D.forEach(function(k,i){var oran=mx===mn?1:Math.sqrt((k[1]-mn)/(mx-mn)),s=Math.round(12+oran*(i===0?30:24));
cv.font='600 '+s+'px '+FONT;var w=cv.measureText(ust(k[0])).width+3,h=s*0.82,dik=i>2&&(i*7)%10<3,bw=dik?h:w,bh=dik?w:h,ok=false;
for(var t=0;t<2600&&!ok;t++){var a=t*0.18,r=1.1*a,x=W/2+r*Math.cos(a)*1.35-bw/2,y=H/2+r*Math.sin(a)-bh/2;
if(x<2||y<2||x+bw>W-2||y+bh>H-2)continue;var b={x:x,y:y,w:bw,h:bh},c=false;
for(var j=0;j<kut.length;j++){if(kes(b,kut[j])){c=true;break;}}
if(!c){kut.push(b);ok=true;var cx=x+bw/2,cy=y+bh/2,A=document.createElementNS('http://www.w3.org/2000/svg','g');
A.setAttribute('data-i',k[2].join(','));A.setAttribute('data-e',k[0]+' içeren yayınlar');A.setAttribute('tabindex','0');A.setAttribute('role','button');
var T=document.createElementNS('http://www.w3.org/2000/svg','text');T.setAttribute('x',cx);T.setAttribute('y',cy);
T.setAttribute('text-anchor','middle');T.setAttribute('dominant-baseline','central');T.setAttribute('font-size',s);
T.setAttribute('fill',R[(i*5+3)%R.length]);T.setAttribute('class','kb-k');
if(dik)T.setAttribute('transform','rotate(-90 '+cx+' '+cy+')');
T.textContent=ust(k[0]);var tt=document.createElementNS('http://www.w3.org/2000/svg','title');tt.textContent=k[0]+': '+k[1]+' çalışma';
T.appendChild(tt);A.appendChild(T);svg.appendChild(A);}}});
if(kut.length){var x0=1e9,y0=1e9,x1=-1e9,y1=-1e9;kut.forEach(function(b){x0=Math.min(x0,b.x);y0=Math.min(y0,b.y);x1=Math.max(x1,b.x+b.w);y1=Math.max(y1,b.y+b.h);});
x0-=5;y0-=5;x1+=5;y1+=5;svg.setAttribute('viewBox',x0+' '+y0+' '+(x1-x0)+' '+(y1-y0));}}
(document.fonts&&document.fonts.ready?document.fonts.ready:Promise.resolve()).then(ciz);"""


def kelime_verisi(en_cok: int = 60) -> dict:
    """Yıllara göre kelime sıklıkları: eser ve tamamlanmış tez başlıkları ile (varsa) Türkçe anahtar kelimeler.
    İngilizce başlık ve anahtar kelimeler alınmaz (aynı kavram iki dilde iki ayrı kelime olmasın diye).
    Bir kelime bir çalışmada en çok bir kez sayılır. Kelimeler köke göre toplanır, görünen biçim en sık yazılışıdır."""
    kayit = []
    for o in eser_ogeleri():
        if o.get("grup") == "temel" and str(o.get("yil", "")).isdigit():
            kayit.append((int(o["yil"]), o["ad"], []))
    for m in dp_veri():
        if DP_TUR_ESER.get(m["tur"]) != "kitap-tanitimi" and str(m.get("yil", "")).isdigit():
            kayit.append((int(m["yil"]), m["baslik"], m.get("kelimeler") or []))
    if TEZ_DOSYA.exists():
        for t in json.loads(TEZ_DOSYA.read_text(encoding="utf-8")):
            y_ = str(t.get("baslangic") or t.get("yil") or "")
            if not t.get("devam") and y_.isdigit():
                kayit.append((int(y_), t["ad"], []))
    # İngilizce kelimeler: İngilizce başlıklarda Türkçe başlıklardakinden sık geçenler
    ing, tr_ = Counter(), Counter()
    for _, bas, _k in kayit:
        (ing if _ingilizce_mi(bas) else tr_).update(tr_kucuk(w) for w in re.findall(r"\w+", bas))
    global _KB_SAYAC
    _KB_SAYAC = (ing, tr_)
    yillar = {}
    for y, bas, kel in kayit:
        kokler = kb_kokler(bas, kel)
        d = yillar.setdefault(y, {})
        for k, bicim in kokler.items():
            e_ = d.setdefault(k, [0, Counter()])
            e_[0] += 1
            e_[1][bicim] += 1
    def ozet(d):
        top = sorted(d.items(), key=lambda kv: (-kv[1][0], kv[0]))[:en_cok]
        return [[v[1].most_common(1)[0][0], v[0]] for _, v in top]
    son = max(yillar)
    secili = [y for y in range(2010, son + 1) if y in yillar]
    tum = {}
    for y in secili:
        for k, v in yillar[y].items():
            e_ = tum.setdefault(k, [0, Counter()])
            e_[0] += v[0]
            e_[1].update(v[1])
    return {"yillar": secili, "veri": {str(y): ozet(yillar[y]) for y in secili}, "tum": ozet(tum),
            "n": {str(y): sum(1 for yy, _, _ in kayit if yy == y) for y in secili}}


HARITA_BOLUMLER = [("ag", "İlişki ağı", "/ag/"), ("kavram-tarihi", "Kavram tarihi", "/kavram-tarihi/"),
                   ("kelime-bulutu", "Kelime bulutu", "/harita/kelime-bulutu/"), ("sayilar", "Sayılarla alan", "/harita/sayilar/")]


def harita_alt_menu(aktif: str) -> str:
    """Harita bölümünün sayfaları arasında gezinti satırı."""
    return ('<nav class="harita-alt" aria-label="Harita bölümleri">'
            + "".join(f'<a href="{SITE_URL}{u}"{" aria-current=\"page\"" if k == aktif else ""}>{e(a)}</a>' for k, a, u in HARITA_BOLUMLER)
            + "</nav>")


def harita_ust(aktif: str, baslik: str) -> str:
    return (f'<p class="ust-etiket"><a href="{SITE_URL}/harita/">Harita</a></p>' + harita_alt_menu(aktif) + f"<h1>{e(baslik)}</h1>")


HARITA_RESIM = {
    "ag": (
        '<svg viewBox="0 0 320 160" role="img" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">'
        '<g stroke="var(--ink-soft)" stroke-opacity=".38" stroke-width="1.2" fill="none">'
        '<path d="M160 78 L96 44 M160 78 L232 40 M160 78 L84 108 M160 78 L238 112 M160 78 L160 134 M160 78 L160 26 '
        'M96 44 L44 62 M96 44 L110 18 M232 40 L282 58 M232 40 L212 14 M84 108 L40 124 M84 108 L110 142 '
        'M238 112 L286 104 M238 112 L262 142 M160 134 L110 142 M160 134 L212 142 M44 62 L40 124 M282 58 L286 104"/></g>'
        '<g fill="var(--accent)"><circle cx="160" cy="78" r="13"/><circle cx="96" cy="44" r="8"/><circle cx="232" cy="40" r="8"/>'
        '<circle cx="84" cy="108" r="7"/><circle cx="238" cy="112" r="9"/></g>'
        '<g fill="var(--gold)"><circle cx="160" cy="26" r="6"/><circle cx="160" cy="134" r="7"/><circle cx="44" cy="62" r="5"/>'
        '<circle cx="282" cy="58" r="5"/><circle cx="40" cy="124" r="4.5"/></g>'
        '<g fill="var(--ink-soft)" fill-opacity=".55"><circle cx="110" cy="18" r="3.5"/><circle cx="212" cy="14" r="3.5"/>'
        '<circle cx="110" cy="142" r="3.5"/><circle cx="212" cy="142" r="3.5"/><circle cx="286" cy="104" r="3.5"/><circle cx="262" cy="142" r="3.5"/></g></svg>'),
    "kavram-tarihi": (
        '<svg viewBox="0 0 320 160" role="img" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">'
        '<g stroke="var(--ink-soft)" stroke-opacity=".25" stroke-width="1"><path d="M24 132 H300 M24 98 H300 M24 64 H300 M24 30 H300"/></g>'
        '<g fill="none" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M24 118 C70 112 100 100 140 84 C180 66 220 52 300 26" stroke="var(--accent)"/>'
        '<path d="M24 88 C60 96 96 70 132 78 C176 88 214 110 300 100" stroke="var(--gold)"/>'
        '<path d="M24 126 C70 122 110 124 150 112 C200 98 250 74 300 70" stroke="var(--ink-soft)" stroke-opacity=".6"/>'
        '<path d="M24 52 C70 46 108 60 150 54 C200 48 250 66 300 58" stroke="var(--accent)" stroke-opacity=".4"/></g>'
        '<g><circle cx="300" cy="26" r="4.5" fill="var(--accent)"/><circle cx="300" cy="100" r="4.5" fill="var(--gold)"/></g></svg>'),
    "kelime-bulutu": (
        '<svg viewBox="0 0 320 160" role="img" aria-hidden="true" xmlns="http://www.w3.org/2000/svg" font-family="var(--display)">'
        '<g text-anchor="middle">'
        '<text x="160" y="84" font-size="40" fill="var(--accent)">Tanrı</text>'
        '<text x="70" y="52" font-size="22" fill="var(--gold)">din</text>'
        '<text x="258" y="50" font-size="24" fill="var(--accent)" fill-opacity=".75">ahlak</text>'
        '<text x="80" y="112" font-size="24" fill="var(--accent)" fill-opacity=".6">kötülük</text>'
        '<text x="252" y="112" font-size="20" fill="var(--gold)">tecrübe</text>'
        '<text x="160" y="32" font-size="16" fill="var(--ink-soft)">özgürlük</text>'
        '<text x="160" y="136" font-size="19" fill="var(--accent)" fill-opacity=".8">ibadet</text>'
        '<text x="36" y="80" font-size="13" fill="var(--ink-soft)">iman</text>'
        '<text x="288" y="80" font-size="13" fill="var(--ink-soft)">akıl</text>'
        '<text x="48" y="142" font-size="13" fill="var(--ink-soft)">bilgi</text>'
        '<text x="278" y="142" font-size="13" fill="var(--ink-soft)">varlık</text></g></svg>'),
    "sayilar": (
        '<svg viewBox="0 0 320 160" role="img" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">'
        '<g stroke="var(--ink-soft)" stroke-opacity=".25"><path d="M20 138 H304"/></g>'
        '<g fill="var(--accent)">'
        '<rect x="30" y="118" width="16" height="20"/><rect x="54" y="108" width="16" height="30"/><rect x="78" y="96" width="16" height="42"/>'
        '<rect x="102" y="86" width="16" height="52"/><rect x="126" y="70" width="16" height="68"/><rect x="150" y="64" width="16" height="74"/>'
        '<rect x="174" y="52" width="16" height="86"/><rect x="198" y="46" width="16" height="92"/><rect x="222" y="38" width="16" height="100"/>'
        '<rect x="246" y="30" width="16" height="108"/><rect x="270" y="22" width="16" height="116"/></g>'
        '<g fill="var(--gold)">'
        '<rect x="30" y="112" width="16" height="6"/><rect x="54" y="100" width="16" height="8"/><rect x="78" y="86" width="16" height="10"/>'
        '<rect x="102" y="74" width="16" height="12"/><rect x="126" y="56" width="16" height="14"/><rect x="150" y="48" width="16" height="16"/>'
        '<rect x="174" y="34" width="16" height="18"/><rect x="198" y="26" width="16" height="20"/><rect x="222" y="16" width="16" height="22"/>'
        '<rect x="246" y="6" width="16" height="24"/></g></svg>'),
}

def render_harita() -> str:
    kartlar = [
        ("ag", "İlişki ağı", "Başlıklar, kişiler, eserler ve kavramlar arasındaki bağlantılar. Bir düğüme basıldığında komşuları ve ayrıntıları açılır."),
        ("kavram-tarihi", "Kavram tarihi", "Kavramların ve düşünürlerin yıllar içinde çalışmalarda ne kadar yer aldığı; son beş yılda en çok çalışılan, yükselen ve gerileyen konular."),
        ("kelime-bulutu", "Kelime bulutu", "Her yıl yayımlanan çalışmaların başlıklarında ve anahtar kelimelerinde en sık geçen kelimeler."),
        ("sayilar", "Sayılarla alan", "Yıllara göre yayın ve tez sayıları, en çok yayın yapılan dergiler ve en çok tez verilen üniversiteler."),
    ]
    url = {k: u for k, _, u in HARITA_BOLUMLER}
    body = ('<h1>Din Felsefesi Alan Haritası</h1>'
            '<details class="acik-not"><summary>Açıklamayı oku</summary><p class="aciklama-kisa">Türkiye\'deki din felsefesi literatürüne dört açıdan bakış: ilişkiler, zaman içindeki seyir, sık kullanılan kelimeler ve sayılar. '
            'Hepsi sitede listelenen eserlere ve tezlere dayanır.</p></details>'
            '<div class="harita-kartlar">'
            + "".join(f'<a class="harita-kart harita-gorsel" href="{SITE_URL}{url[k]}"><span class="hk-resim">{HARITA_RESIM[k]}</span><span class="hk-ad">{e(a)}</span></a>'
                      for k, a, t in kartlar) + '</div>')
    return page("Din Felsefesi Alan Haritası", kagit(body, "by-genis"), "harita", canonical=f"{SITE_URL}/harita/",
                desc="Türkiye'deki din felsefesi literatürünün haritası: ilişki ağı, kavram tarihi, kelime bulutu ve sayılar.")


def render_kelime_bulutu() -> str:
    v = kelime_verisi()
    yillar = list(reversed(v["yillar"]))
    secenek = ['<button type="button" data-y="tum" aria-pressed="false">Bütün yıllar</button>'] + [
        f'<button type="button" data-y="{y}" aria-pressed="{"true" if i == 0 else "false"}">{y}</button>' for i, y in enumerate(yillar)]
    veri = json.dumps({"v": v["veri"], "tum": v["tum"], "n": v["n"], "bas": str(yillar[0]), "ilk": v["yillar"][0]},
                      ensure_ascii=False, separators=(",", ":"))
    body = (harita_ust("kelime-bulutu", "Kelime bulutu")
            + '<details class="acik-not"><summary>Açıklamayı oku</summary><p class="aciklama-kisa">Seçilen yılda yayımlanan çalışmaların ve tamamlanan tezlerin başlıklarında ve Türkçe anahtar kelimelerinde en sık geçen 60 kelime. '
            'Kelimenin büyüklüğü, geçtiği çalışma sayısını gösterir; bir kelime bir çalışmada bir kez sayılır. “Din”, “felsefe”, bağlaçlar ve “problem”, “inceleme” gibi '
            'her konuda geçen kelimeler sayılmaz; aynı kelimenin ekli biçimleri birleştirilir. Bir kelimeye basıldığında o kelimenin geçtiği eserler açılır.</p></details>'
            f'<div class="tur-secici kb-yillar" role="group" aria-label="Yıl">{"".join(secenek)}</div>'
            '<div class="kb-kap"><svg class="kb-bulut" viewBox="0 0 960 540" role="img" aria-label="Kelime bulutu"></svg>'
            '<p class="kb-alt"></p></div>'
            f'<script>var KB={veri};</script>' + KB_JS)
    return page(f"Kelime bulutu · Harita · {SITE_NAME}", kagit(body, "by-genis"), "kelime-bulutu", canonical=f"{SITE_URL}/harita/kelime-bulutu/",
                desc="Türkiye'deki din felsefesi çalışmalarında yıllara göre en sık geçen kelimeler.")


KB_JS = """<script>
(function(){
  var svg=document.querySelector('.kb-bulut'), alt=document.querySelector('.kb-alt'), W=960, H=540;
  var R=['#23446e','#86641e','#a84a14','#2f6b4f','#5c6370','#7a3f86','#1f6b78','#9b2c4a'];
  var cv=document.createElement('canvas').getContext('2d');
  var FONT=getComputedStyle(document.body).getPropertyValue('--display')||'Georgia,serif';
  function ust(s){return s.toLocaleUpperCase('tr');}
  function kes(a,b){return !(a.x+a.w<b.x||b.x+b.w<a.x||a.y+a.h<b.y||b.y+b.h<a.y);}
  function ciz(y){
    var d=(y==='tum'?KB.tum:KB.v[y])||[]; while(svg.firstChild)svg.removeChild(svg.firstChild);
    if(!d.length)return;
    var mx=d[0][1], mn=d[d.length-1][1], kut=[], sh=0;
    d.forEach(function(k,i){
      var oran=mx===mn?1:Math.sqrt((k[1]-mn)/(mx-mn)), s=Math.round(15+oran*(i===0?66:58));
      cv.font='600 '+s+'px '+FONT; var w=cv.measureText(ust(k[0])).width+4, h=s*0.82;
      var dik=i>2&&(i*7)%10<3, bw=dik?h:w, bh=dik?w:h, ok=false;
      for(var t=0;t<2600&&!ok;t+=1){var a=t*0.18, r=1.6*a, x=W/2+r*Math.cos(a)*1.55-bw/2, yy=H/2+r*Math.sin(a)-bh/2;
        if(x<4||yy<4||x+bw>W-4||yy+bh>H-4)continue;
        var b={x:x,y:yy,w:bw,h:bh}, c=false; for(var j=0;j<kut.length;j++){if(kes(b,kut[j])){c=true;break;}}
        if(!c){kut.push(b);ok=true;
          var cx=x+bw/2, cy=yy+bh/2, a_=document.createElementNS('http://www.w3.org/2000/svg','a');
          a_.setAttribute('href','/eserler/?ara='+encodeURIComponent(k[0]));
          var tx=document.createElementNS('http://www.w3.org/2000/svg','text');
          tx.setAttribute('x',cx);tx.setAttribute('y',cy);tx.setAttribute('text-anchor','middle');tx.setAttribute('dominant-baseline','central');
          tx.setAttribute('font-size',s);tx.setAttribute('fill',R[(i*5+3)%R.length]);tx.setAttribute('class','kb-k');
          if(dik)tx.setAttribute('transform','rotate(-90 '+cx+' '+cy+')');
          tx.textContent=ust(k[0]);var tt=document.createElementNS('http://www.w3.org/2000/svg','title');tt.textContent=k[0]+': '+k[1]+' çalışma';tx.appendChild(tt);
          a_.appendChild(tx);svg.appendChild(a_);sh++;}}
    });
    alt.textContent=(y==='tum'?KB.ilk+' sonrası bütün yıllar':y+' yılı')+' · '+(y==='tum'?'':(KB.n[y]||0)+' çalışma · ')+'en sık geçen '+sh+' kelime';
    document.querySelectorAll('.kb-yillar button').forEach(function(b){b.setAttribute('aria-pressed',b.dataset.y===y?'true':'false');});
    try{history.replaceState(null,'',location.pathname+(y===KB.bas?'':'?yil='+y));}catch(_){}
  }
  document.querySelectorAll('.kb-yillar button').forEach(function(b){b.addEventListener('click',function(){ciz(b.dataset.y);});});
  var p=new URLSearchParams(location.search).get('yil'); var y0=(p&&(p==='tum'||KB.v[p]))?p:KB.bas;
  (document.fonts&&document.fonts.ready?document.fonts.ready:Promise.resolve()).then(function(){ciz(y0);});
})();
</script>"""


def render_sayilar() -> str:
    ogeler = eser_ogeleri()
    # Yalnız tamamlanmış tezler sayılır (yıllık çizimdeki gibi); devam eden tezler hiçbir sayıya girmez
    tezler = [t for t in (json.loads(TEZ_DOSYA.read_text(encoding="utf-8")) if TEZ_DOSYA.exists() else []) if not t["devam"]]
    son = int(bugun()[:4])
    yillar = list(range(2000, son + 1))
    yayin = Counter(int(o["yil"]) for o in ogeler if str(o.get("yil", "")).isdigit() and o.get("tur") != "kitap-tanitimi")
    tez = Counter(int(t["yil"]) for t in tezler if not t["devam"] and str(t["yil"]).isdigit())
    # yıllık çubuk çizimi (yayın + tamamlanan tez, üst üste)
    W, H, L, B, T = 720, 260, 40, 26, 10
    mx = max(yayin[y] + tez[y] for y in yillar) or 1
    ust_ = 50 * math.ceil(mx / 50)
    gw = (W - L - 6) / len(yillar)
    parca = []
    for v_ in range(0, ust_ + 1, 50 if ust_ <= 300 else 100):
        yy = T + (H - T - B) * (1 - v_ / ust_)
        parca.append(f'<line x1="{L}" x2="{W - 6}" y1="{yy:.1f}" y2="{yy:.1f}" class="sy-izgara"/><text x="{L - 6}" y="{yy + 4:.1f}" text-anchor="end" class="sy-eksen">{v_}</text>')
    for i, y in enumerate(yillar):
        x = L + i * gw + gw * 0.14
        h1 = (H - T - B) * yayin[y] / ust_
        h2 = (H - T - B) * tez[y] / ust_
        y1 = H - B - h1
        parca.append(f'<rect x="{x:.1f}" y="{y1:.1f}" width="{gw * 0.72:.1f}" height="{h1:.1f}" class="sy-yayin"><title>{y}: {yayin[y]} yayın, {tez[y]} tez</title></rect>')
        parca.append(f'<rect x="{x:.1f}" y="{y1 - h2:.1f}" width="{gw * 0.72:.1f}" height="{h2:.1f}" class="sy-tez"><title>{y}: {yayin[y]} yayın, {tez[y]} tez</title></rect>')
        if y % 5 == 0 or y == son:
            parca.append(f'<text x="{x + gw * 0.36:.1f}" y="{H - B + 17}" text-anchor="middle" class="sy-eksen">{y}</text>')
    cizim = f'<svg class="sy-cizim" viewBox="0 0 {W} {H}" role="img" aria-label="Yıllara göre yayın ve tez sayısı">{"".join(parca)}</svg>'

    def cubuklar(satirlar):
        en = max((n for _, n in satirlar), default=1)
        return ('<ol class="sy-liste">' + "".join(
            f'<li><span class="sy-ad">{e(a)}</span><span class="sy-cubuk"><span style="width:{100 * n / en:.1f}%"></span></span><span class="sy-n">{n}</span></li>'
            for a, n in satirlar) + '</ol>')
    dergi = Counter()
    for m in dp_veri():
        if DP_TUR_ESER.get(m["tur"]) == "makale" and m.get("dergi"):
            dergi[re.sub(r"\s+", " ", m["dergi"]).strip()] += 1
    univ = Counter(tez_tr_baslik(t["yer"].split(" / ")[0]) for t in tezler if t.get("yer"))
    tur_say = Counter(o.get("tur") for o in ogeler)
    tur_ad = dict(ESER_TURLERI)
    yl = sum(1 for t in tezler if t["tur"] == "Yüksek Lisans")
    dr = len(tezler) - yl
    ozet = (f'<div class="sy-ozet"><div><b>{len(ogeler)}</b><span>eser</span></div>'
            f'<div><b>{dr}</b><span>tamamlanmış doktora tezi</span></div><div><b>{yl}</b><span>tamamlanmış yüksek lisans tezi</span></div></div>')
    body = (harita_ust("sayilar", "Sayılarla alan")
            + '<details class="acik-not"><summary>Açıklamayı oku</summary><p class="aciklama-kisa">Sitede listelenen eserlerin ve tamamlanmış tezlerin sayısal görünümü; devam eden tezler sayılmaz. Eserler yayım yılına, tezler bitiş yılına göre sayılmıştır; '
            'kitap tanıtımları yıllık sayıya katılmaz. İçinde bulunulan yılın verisi eksiktir.</p></details>'
            + ozet
            + '<h2>Yıllara göre çalışma sayısı</h2><p class="sy-lejant"><span class="sy-k sy-yayin"></span>Yayın <span class="sy-k sy-tez"></span>Tamamlanan tez</p>'
            + cizim
            + '<div class="sy-ikili"><div><h2>En çok yayın yapılan dergiler</h2><p class="kt-not">Sitede listelenen makaleler.</p>'
            + cubuklar(dergi.most_common(12))
            + '</div><div><h2>En çok tez verilen üniversiteler</h2><p class="kt-not">Listedeki hocaların danışmanlığında tamamlanmış tezler.</p>'
            + cubuklar(univ.most_common(12))
            + '</div></div><h2>Eser türleri</h2>'
            + cubuklar([(tur_ad.get(k, k), n) for k, n in tur_say.most_common() if k]))
    return page(f"Sayılarla alan · Harita · {SITE_NAME}", kagit(body, "by-genis"), "sayilar", canonical=f"{SITE_URL}/harita/sayilar/",
                desc="Türkiye'deki din felsefesi yayınlarının ve tezlerinin sayısal görünümü.")


def render_tezler() -> str:
    tezler = [{**t, "ad": baslik_standart(t["ad"])} for t in json.loads(TEZ_DOSYA.read_text(encoding="utf-8"))]
    tezler.sort(key=lambda t: (t["yil"], t["ad"]), reverse=True)
    satirlar = []
    for t in tezler:
        durum = "devam" if t["devam"] else "tamam"
        hocalar = ", ".join(akademisyen_bag(h) for h in t["danisman"])
        parcalar = t["yer"].split(" / ")
        yer = tez_tr_baslik(parcalar[0]) + (", " + tez_tr_baslik(parcalar[2]) if len(parcalar) > 2 else "")
        ara = ara_norm(" ".join([t["ad"], " ".join(t["danisman"]), yer]))
        satirlar.append(
            f'<li data-tur="{e(t["tur"])}" data-durum="{durum}" data-yil="{e(t["yil"])}" data-ad="{e(t["ad"])}" '
            f'data-danisman="{e(t["danisman"][0])}" data-ara="{e(ara)}">'
            f'<div class="tez-ust"><p class="tez-ad">{e(t["ad"])}</p>{tez_rozetleri(t)}</div>'
            f'<p class="tez-kunye">{e(tez_yil_etiketi(t))} · Danışman: {hocalar}</p><p class="tez-yer">{e(yer)}</p></li>')
    def dugme(alan, deger, ad):
        return f'<button type="button" data-{alan}="{deger}" aria-pressed="{"true" if not deger else "false"}">{ad} <span class="say"></span></button>'
    turler = "".join([dugme("tur", "", "Tümü"), dugme("tur", "Yüksek Lisans", "Yüksek lisans"), dugme("tur", "Doktora", "Doktora")])
    durumlar = "".join([dugme("durum", "", "Tümü"), dugme("durum", "devam", "Devam ediyor"), dugme("durum", "tamam", "Tamamlandı")])
    siralama = ('<div class="eser-sirala" role="group" aria-label="Sıralama"><span>Sırala</span>'
                + "".join(f'<button type="button" class="sirala" data-alan="{k}" aria-sort="none">{a}<span class="ok" aria-hidden="true"></span></button>'
                          for k, a in [("yil", "Yıl"), ("danisman", "Danışman"), ("ad", "Tez adı")]) + '</div>')
    body = (f'<h1>Din Felsefesi Tezleri</h1>'
            f'<details class="acik-not"><summary>Açıklamayı oku</summary><p class="aciklama-kisa">Listedeki akademisyenlerin danışmanlığını yaptığı ya da yürüttüğü yüksek lisans ve doktora tezleri. '
            f'Kayıtlar, akademisyenlerin YÖK Akademik profillerinde yer alan yönetilen tezler listesinden alınmış ve YÖK Ulusal Tez Merkezi kayıtlarıyla karşılaştırılmıştır. '
            f'Öğrenci adları yazılmaz. Danışman adıyla ya da tez adında geçen bir kelimeyle arama yapılabilir. '
            f'Tez konularının yıllar içindeki seyri <a href="{SITE_URL}/kavram-tarihi/">Kavram tarihi</a> sayfasında izlenebilir. '
            f'{DUZELTME_NOTU}</p></details>'
            '<label class="secim-etiket" for="tez-ara">Ara</label>'
            '<div class="eser-konu-kap eser-ara-kap"><input type="search" id="tez-ara" class="eser-konu-sec" placeholder="Tez adı, danışman ya da üniversite" autocomplete="off"></div>'
            f'<p class="secim-etiket secim-ayrac">Tür</p><div class="tur-secici tez-sec secim-kutu" data-grup="tur" role="group" aria-label="Tez türü">{turler}</div>'
            f'<p class="secim-etiket tez-durum-etiket">Durum</p><div class="tur-secici tez-sec secim-kutu" data-grup="durum" role="group" aria-label="Tez durumu">{durumlar}</div>'
            f'<div class="eser-ust"><p class="eser-sayi"><span id="tez-say"></span></p>{siralama}</div>'
            f'<ul class="eser-liste tez-liste eser-numarali">{"".join(satirlar)}</ul>'
            f'<p class="giris eser-bos" hidden>Seçime uyan tez bulunamadı.</p>')
    return page("Din Felsefesi Tezleri", kagit(body) + TEZ_JS, "tezler", canonical=f"{SITE_URL}/tezler/",
                desc="Din felsefesi akademisyenlerinin danışmanlığını yaptığı yüksek lisans ve doktora tezleri. Tamamlanan ve devam eden tezler, danışman ve yıl bilgisiyle.")


TEZ_JS = """<script>
(function(){
  var lis=[].slice.call(document.querySelectorAll('ul.tez-liste > li')), ul=document.querySelector('ul.tez-liste');
  var g=document.getElementById('tez-ara'), sb=document.querySelectorAll('.eser-sirala button');
  var f={tur:'',durum:''}, alan='yil', yon=-1;
  var kucuk=function(s){return s.replace(/I/g,'ı').replace(/İ/g,'i').toLowerCase().replace(/[âäāàá]/g,'a').replace(/[êēëè]/g,'e').replace(/[îïīìı]/g,'i').replace(/[ôōòö]/g,'o').replace(/[ûūùü]/g,'u').replace(/ş/g,'s').replace(/ğ/g,'g').replace(/ç/g,'c').replace(/[\'`´‘’ʻʼʽʾʿ]/g,'').replace(/[-‐–]/g,' ').replace(/([a-z])\\1+/g,'$1').replace(/\\bibn[iu]l?\\b/g,'ibn').replace(/\\bibnul/g,'ibn ').replace(/\\bibn [iu]\\b/g,'ibn');};
  var kar=function(a,b){return a.localeCompare(b,'tr',{sensitivity:'base'});};
  var isaretli=[];
  function norm(t){var r='';for(var i=0;i<t.length;i++){var c=kucuk(t.charAt(i));r+=c.length===1?c:t.charAt(i).toLowerCase().charAt(0);}return r;}
  function vurgula(q){
    isaretli.forEach(function(li){li.querySelectorAll('mark.ara-vurgu').forEach(function(m){var p=m.parentNode;p.replaceChild(document.createTextNode(m.textContent),m);p.normalize();});});
    isaretli=[];
    if(q.length<2) return;
    lis.forEach(function(li){
      if(li.hidden) return;
      var bulundu=false;
      li.querySelectorAll('.tez-ad,.tez-kunye,.tez-yer').forEach(function(kap){
        var w=document.createTreeWalker(kap,NodeFilter.SHOW_TEXT,null), dugumler=[], d;
        while((d=w.nextNode())) dugumler.push(d);
        dugumler.forEach(function(d){
          var t=d.nodeValue, n=norm(t); if(n.length!==t.length||n.indexOf(q)<0) return;
          var f=document.createDocumentFragment(), son=0, k;
          while((k=n.indexOf(q,son))>-1){
            if(k>son) f.appendChild(document.createTextNode(t.slice(son,k)));
            var m=document.createElement('mark'); m.className='ara-vurgu'; m.textContent=t.slice(k,k+q.length); f.appendChild(m);
            son=k+q.length;
          }
          if(son<t.length) f.appendChild(document.createTextNode(t.slice(son)));
          d.parentNode.replaceChild(f,d); bulundu=true;
        });
      });
      if(bulundu) isaretli.push(li);
    });
  }
  function uygula(yaz){
    var q=kucuk(g.value.trim()), n=0, say={tur:{'':0},durum:{'':0}};
    lis.forEach(function(li){
      var ara=!q||li.dataset.ara.indexOf(q)>-1;
      var tu=!f.tur||li.dataset.tur===f.tur, du=!f.durum||li.dataset.durum===f.durum;
      say.tur['']++; say.tur[li.dataset.tur]=(say.tur[li.dataset.tur]||0)+1;
      if(tu){say.durum['']++; say.durum[li.dataset.durum]=(say.durum[li.dataset.durum]||0)+1;}
      li.hidden=!(ara&&tu&&du); if(!li.hidden)n++;
    });
    ['tur','durum'].forEach(function(k){
      document.querySelectorAll('[data-grup="'+k+'"] button').forEach(function(b){
        b.querySelector('.say').textContent=say[k][b.dataset[k]]||0;
        b.setAttribute('aria-pressed',b.dataset[k]===f[k]?'true':'false');
      });
    });
    document.getElementById('tez-say').textContent=n+' tez';
    ul.style.setProperty('--nog',(String(n).length*0.4+0.55).toFixed(2)+'rem');
    document.querySelector('.eser-bos').hidden=n>0;
    vurgula(q);
    if(yaz){var p=new URLSearchParams(); if(g.value.trim())p.set('ara',g.value.trim()); if(f.tur)p.set('tur',f.tur); if(f.durum)p.set('durum',f.durum);
      history.replaceState(null,'',location.pathname+(p.toString()?'?'+p.toString():''));}
  }
  function sirala(){
    var a=lis.slice().sort(function(x,y){
      var r=alan==='yil'?(+x.dataset.yil)-(+y.dataset.yil):kar(x.dataset[alan],y.dataset[alan]);
      return (r||kar(x.dataset.ad,y.dataset.ad))*yon; });
    a.forEach(function(li){ul.appendChild(li);});
    sb.forEach(function(b){var ok=b.dataset.alan===alan; b.setAttribute('aria-sort',ok?(yon>0?'ascending':'descending'):'none'); b.querySelector('.ok').textContent=ok?(yon>0?'↑':'↓'):'';});
  }
  document.querySelectorAll('.tez-sec').forEach(function(grp){grp.addEventListener('click',function(ev){
    var b=ev.target.closest('button'); if(!b)return; f[grp.dataset.grup]=b.dataset[grp.dataset.grup]; uygula(true);});});
  sb.forEach(function(b){b.addEventListener('click',function(){ if(alan===b.dataset.alan){yon=-yon;}else{alan=b.dataset.alan;yon=alan==='yil'?-1:1;} sirala();});});
  g.addEventListener('input',function(){uygula(true);});
  var p=new URLSearchParams(location.search); g.value=p.get('ara')||''; f.tur=p.get('tur')||''; f.durum=p.get('durum')||'';
  sirala(); uygula(false);
})();
</script>"""


def render_eserler() -> str:
    ogeler = eser_ogeleri()
    # Düşünür sayfasındaki "Hakkındaki eserler" bağlantısı (?dusunur=<kimlik>): adında o düşünür geçen eserler; Gazali/Ghazali,
    # İbn Sina/Avicenna gibi farklı yazılışlar da bulunsun diye eşleşme burada yapılır
    dus_ = {}
    def dus_say(o):
        s = dusunur_kat(o["ad"])
        ks = []
        for k, v in dusunurler().items():
            if v["desen"].search(s):
                ks.append(k)
                dus_[k] = v["ad"]
        return f'data-dus=" {" ".join(ks)} " ' if ks else ""
    def satir_(i, o):
        return (f'<li {dus_say(o)}data-tur="{e(o["tur"])}" data-konu=" {e(" ".join(sorted(o["konu"])))} " data-uye="{e(" ".join(o["uye"] + ["x-" + ad_anahtari(y) for y in o.get("dis", [])]))}" data-ara="{e(o["ara"])}" '
                f'data-sira="{i}" data-yil="{e(o["yil"])}" data-yazar="{e(o["yazar"])}" data-ad="{e(o["ad"])}">{o["html"]}</li>')
    temel = "".join(satir_(i, o) for i, o in enumerate(ogeler) if o.get("grup") == "temel")
    turkce = "".join(satir_(i, o) for i, o in enumerate(ogeler) if o.get("grup") != "temel")
    uyeler = sorted({s for o in ogeler for s in o["uye"]}, key=lambda s: tr_anahtar(akademi_verisi()[s]["p"]["ad"]))
    yazar_dugme = "".join(f'<button type="button" data-uye="{s}" aria-pressed="false">{e(akademi_verisi()[s]["p"]["ad"])} <span class="say"></span></button>'
                          for s in uyeler)
    # Listede olmayan yazarlar listenin altında ayrı bölümdedir; kişi sayfaları yoktur (1 Ocak 2027, deneme)
    dis_ = {}
    for o in ogeler:
        for y in o.get("dis", []):
            dis_.setdefault("x-" + ad_anahtari(y), y)
    if dis_:
        yazar_dugme += ('<p class="secim-etiket yz-ara" style="grid-column:1/-1;flex-basis:100%;margin:.8rem 0 .2rem">Diğer yazarlar</p>'
                        + "".join(f'<button type="button" data-uye="{s}" aria-pressed="false">{e(a)} <span class="say"></span></button>'
                                  for s, a in sorted(dis_.items(), key=lambda x: tr_anahtar(x[1]))))
    konular = ['<option value="">Bütün konular</option>']
    for kad, ks in kumeli_basliklar():
        konular.append(f'<optgroup label="{e(kad)}">')
        for k in ks:
            konular.append(f'<option value="{k}">{e(FIS[("baslik", k)]["ad"])}</option>')
            for c in sorted(COCUK.get(k, []), key=lambda x: FIS[("baslik", x)].get("sira", 99)):
                konular.append(f'<option value="{c}">\u00a0\u00a0\u00a0{e(FIS[("baslik", c)]["ad"])}</option>')
        konular.append('</optgroup>')
    turler = ['<option value="">Bütün türler</option>'] + [f'<option value="{t}">{a}</option>' for t, a in ESER_TURLERI]
    siralama = ('<div class="eser-sirala" role="group" aria-label="Sıralama"><span>Sırala</span>'
                + "".join(f'<button type="button" class="sirala" data-alan="{k}" aria-sort="none">{a}<span class="ok" aria-hidden="true"></span></button>'
                          for k, a in [("yil", "Yıl"), ("yazar", "Yazar"), ("ad", "Eser adı")]) + '</div>')
    tarih = dp_tarama_tarihi()
    body = (f'<h1>Din Felsefesi Eserleri</h1>'
            f'<details class="acik-not"><summary>Açıklamayı oku</summary><p class="aciklama-kisa">Türkiye akademisindeki din felsefecilerinin eserleri ile Türkiye\'de yayımlanan din felsefesi çalışmaları. '
            f'Liste, sitede fişi bulunan eserlerden, DergiPark\'ta anahtar kelimelerinde din felsefesi geçen makalelerden, hocaların ORCID kayıtlarındaki DOI\'li çalışmalardan '
            f've AVESİS ya da YÖK Akademik sayfalarında yer alıp konusu açıkça bir başlığa giren yayınlardan oluşur. '
            f'Bir konu seçildiğinde o konudaki bütün eserler listelenir. Yazar kısmı, seçilen konuda eseri olan akademisyenleri eser sayılarıyla gösterir; akademisyen listesinde yer almayan yazarlar altta, “Diğer yazarlar” bölümündedir. Sitede fişi bulunan eserler başta yer alır, '
            f'makaleler yeniden eskiye sıralanır. Makalelerin konuları anahtar kelimelerine göre atanmıştır'
            f'{" (son tarama " + tr_date(tarih) + ")" if tarih else ""}. '
            f'Kavramların yıllar içindeki seyri <a href="{SITE_URL}/kavram-tarihi/">Kavram tarihi</a> sayfasında izlenebilir. '
            f'{DUZELTME_NOTU}</p></details>'
            f'<label class="secim-etiket" for="eser-konu">Konu</label><div class="eser-konu-kap"><select id="eser-konu" class="eser-konu-sec">{"".join(konular)}</select></div>'
            '<p class="secim-etiket eser-ara-etiket">Yazar</p><details class="yz-kutu" id="eser-yazar"><summary></summary>'
            '<div class="eser-konu-kap eser-ara-kap" style="margin:.5rem 0 .4rem"><input type="search" id="yz-bul" class="eser-konu-sec" placeholder="Yazar ara" aria-label="Yazar ara" autocomplete="off"></div>'
            '<p class="aciklama-kisa" id="yz-yok" hidden>Bu adla bir yazar bulunamadı.</p>'
            f'<div class="tur-secici secim-kutu secim-izgara yz-liste" role="group" aria-label="Yazar">'
            f'<button type="button" data-uye="" aria-pressed="true">Bütün yazarlar <span class="say"></span></button>{yazar_dugme}</div></details>'
            f'<label class="secim-etiket eser-ara-etiket" for="eser-tur">Eser türü</label><div class="eser-konu-kap"><select id="eser-tur" class="eser-konu-sec">{"".join(turler)}</select></div>'
            '<label class="secim-etiket eser-ara-etiket" for="eser-ara">Başlık ara</label>'
            '<div class="eser-konu-kap eser-ara-kap"><input type="search" id="eser-ara" class="eser-konu-sec" placeholder="Eser adı" autocomplete="off"></div>'
            f'<div class="eser-ust"><p class="eser-sayi"><span id="eser-say"></span></p>{siralama}</div>'
            f'<ul class="eser-liste eser-numarali">{temel}{turkce}</ul>'
            f'<p class="giris eser-bos" hidden>Seçime uyan eser bulunamadı.</p>'
            '<button type="button" class="yukari-cik" hidden aria-label="Başa dön">\u2191</button>')
    return page("Din Felsefesi Eserleri ve Makaleleri", kagit(body) + f'<script>var DUS={json.dumps(dus_, ensure_ascii=False, separators=(",", ":"))};</script>' + ESER_JS, "eserler", canonical=f"{SITE_URL}/eserler/",
                desc="Türkiye akademisindeki din felsefecilerinin eserleri ve Türkiye'de yayımlanan din felsefesi makaleleri. Konu başlıklarına ve eser türlerine göre listelenir.")


ESER_JS = """<script>
(function(){
  var uls=[].slice.call(document.querySelectorAll('ul.eser-liste')), lis=[].slice.call(document.querySelectorAll('ul.eser-liste > li'));
  var ks=document.getElementById('eser-konu'), tk=document.getElementById('eser-tur');
  /* seçenek adlarının yanında eser sayısı: "Tanrı Tasavvurları (222 eser)" */
  var ko=[].slice.call(ks.querySelectorAll('option')), to=[].slice.call(tk.options);
  ko.concat(to).forEach(function(o){o._ad=o.textContent;});
  function sayiYaz(o,c){o.textContent=o._ad+' ('+(c||0)+' eser)';}
  var sb=document.querySelectorAll('.eser-sirala button');
  var g=document.getElementById('eser-ara');
  var konu='', tur='', alan='', yon=1, dus='';
  var kucuk=function(s){return s.replace(/I/g,'ı').replace(/İ/g,'i').toLowerCase().replace(/[âäāàá]/g,'a').replace(/[êēëè]/g,'e').replace(/[îïīìı]/g,'i').replace(/[ôōòö]/g,'o').replace(/[ûūùü]/g,'u').replace(/ş/g,'s').replace(/ğ/g,'g').replace(/ç/g,'c').replace(/[\'`´‘’ʻʼʽʾʿ]/g,'').replace(/[-‐–]/g,' ').replace(/([a-z])\\1+/g,'$1').replace(/\\bibn[iu]l?\\b/g,'ibn').replace(/\\bibnul/g,'ibn ').replace(/\\bibn [iu]\\b/g,'ibn');};
  var kar=function(a,b){return a.localeCompare(b,'tr',{sensitivity:'base'});};
  var yk_=document.getElementById('eser-yazar'), yo=yk_.querySelector('summary'), yl=yk_.querySelector('.yz-liste');
  var yb=[].slice.call(yl.querySelectorAll('button')), yazar='';
  yb.forEach(function(b){b._ad=b.firstChild.nodeValue.trim();});
  /* yazar kutusundaki arama: adın herhangi bir kelimesinin başına göre süzer; harf işaretleri gözetilmez */
  var yq=document.getElementById('yz-bul');
  function yazarSuz(){
    var q=kucuk(yq.value.trim()), n=0, d=0, ya=yl.querySelector('.yz-ara');
    yb.forEach(function(b){var u=b.dataset.uye, v=!b._yok&&(!q||(!!u&&(' '+kucuk(b._ad)).indexOf(' '+q)>-1)); b.hidden=!v; if(v){n++; if(u.indexOf('x-')===0)d++;}});
    if(ya)ya.hidden=!d;
    document.getElementById('yz-yok').hidden=n>0;
  }
  yq.addEventListener('input',function(){yazarSuz(); yl.scrollTop=0;});
  yq.addEventListener('keydown',function(ev){if(ev.key!=='Enter')return; ev.preventDefault();
    var b=[].filter.call(yl.querySelectorAll('button'),function(x){return !x.hidden;}); if(yq.value.trim()&&b.length===1)b[0].click();});
  yk_.addEventListener('toggle',function(){if(yk_.open){if(window.innerWidth>760)yq.focus({preventScroll:true});}else if(yq.value){yq.value='';yazarSuz();}});
  function yazarlar(ys,top){
    var kisi=0, sec=null;
    yb.forEach(function(b){var u=b.dataset.uye, c=u?(ys[u]||0):top; b._c=c; b.querySelector('.say').textContent=c;
      if(u&&c)kisi++; b._yok=!!u&&!c&&u!==yazar; b.setAttribute('aria-pressed',u===yazar?'true':'false'); if(u===yazar)sec=b;});
    /* önce akademisyenler eser sayısına göre, sonra "Diğer yazarlar" başlığı, altında listede olmayanlar ada göre */
    var dis=function(b){return b.dataset.uye.indexOf('x-')===0;}, ic=yb.filter(function(b){return !dis(b);}), ds=yb.filter(dis), ya=yl.querySelector('.yz-ara');
    ic.sort(function(a,b){return !a.dataset.uye?-1:!b.dataset.uye?1:(b._c-a._c)||kar(a._ad,b._ad);}).forEach(function(b){yl.appendChild(b);});
    if(ya)yl.appendChild(ya);
    ds.sort(function(a,b){return kar(a._ad,b._ad);}).forEach(function(b){yl.appendChild(b);});
    yazarSuz();
    yo.textContent=yazar&&sec?sec._ad+' ('+sec._c+')':'Bütün yazarlar ('+kisi+' kişi)';
  }
  function uygula(yaz){
    var q=dus?'':kucuk(g.value.trim()), n=0, ts={'':0}, ys={}, top=0, kk={'':0};
    lis.forEach(function(li){
      var uy=dus?(li.dataset.dus||'').indexOf(' '+dus+' ')>-1:(!q||li.dataset.ara.indexOf(q)>-1);
      if(uy){ kk['']++; li.dataset.konu.trim().split(' ').forEach(function(k){if(k)kk[k]=(kk[k]||0)+1;}); }
      uy=uy&&(!konu||li.dataset.konu.indexOf(' '+konu+' ')>-1);
      var us=li.dataset.uye?li.dataset.uye.split(' '):[];
      if(uy){ top++; us.forEach(function(u){ys[u]=(ys[u]||0)+1;}); }
      uy=uy&&(!yazar||us.indexOf(yazar)>-1);
      if(uy){ ts['']++; ts[li.dataset.tur]=(ts[li.dataset.tur]||0)+1; }
      var v=uy&&(!tur||li.dataset.tur===tur);
      li.hidden=!v; if(v)n++;
    });
    yazarlar(ys,top);
    ko.forEach(function(o){sayiYaz(o,kk[o.value]);});
    ks.value=konu; if(ks.value!==konu){ks.value='';}
    tk.textContent='';  /* bu seçimde eseri olmayan türler kutuda yer almaz */
    to.forEach(function(o){if(!o.value||ts[o.value]||o.value===tur){sayiYaz(o,ts[o.value]); tk.appendChild(o);}});
    tk.value=tur;
    document.getElementById('eser-say').textContent=n+' eser';
    document.querySelector('ul.eser-numarali').style.setProperty('--nog',(String(n).length*0.4+0.55).toFixed(2)+'rem');
    uls.forEach(function(u){var c=[].filter.call(u.children,function(li){return !li.hidden;}).length, h=u.previousElementSibling, nt=null;
      if(h&&h.classList.contains('eser-grup-not')){nt=h; h=h.previousElementSibling;}
      u.hidden=!c; if(nt)nt.hidden=!c; if(h&&h.classList.contains('eser-grup')){h.hidden=!c; h.querySelector('.eser-grup-say').textContent=c;}});
    document.querySelector('.eser-bos').hidden=n>0;
    vurgula(q);
    if(yaz){
      var p=new URLSearchParams(); if(konu)p.set('konu',konu); if(yazar)p.set('yazar',yazar); if(tur)p.set('tur',tur); if(dus)p.set('dusunur',dus); else if(g.value.trim())p.set('ara',g.value.trim());
      if(alan){p.set('sirala',alan); if(yon<0)p.set('yon','azalan');}
      try{history.replaceState(null,'',location.pathname+(p.toString()?'?'+p:''));}catch(_){}
    }
  }
  var isaretli=[];
  function norm(t){var r='';for(var i=0;i<t.length;i++){var c=kucuk(t.charAt(i));r+=c.length===1?c:t.charAt(i).toLowerCase().charAt(0);}return r;}
  function vurguTemizle(){
    isaretli.forEach(function(li){li.querySelectorAll('mark.ara-vurgu').forEach(function(m){var p=m.parentNode;p.replaceChild(document.createTextNode(m.textContent),m);p.normalize();});});
    isaretli=[];
  }
  function vurgula(q){
    vurguTemizle();
    if(q.length<2) return;
    lis.forEach(function(li){
      if(li.hidden) return;
      var bulundu=false;
      li.querySelectorAll('.eser-ad').forEach(function(kap){
        var w=document.createTreeWalker(kap,NodeFilter.SHOW_TEXT,null), dugumler=[], d;
        while((d=w.nextNode())) dugumler.push(d);
        dugumler.forEach(function(d){
          var t=d.nodeValue, n=norm(t); if(n.length!==t.length||n.indexOf(q)<0) return;
          var f=document.createDocumentFragment(), son=0, k;
          while((k=n.indexOf(q,son))>-1){
            if(k>son) f.appendChild(document.createTextNode(t.slice(son,k)));
            var m=document.createElement('mark'); m.className='ara-vurgu'; m.textContent=t.slice(k,k+q.length); f.appendChild(m);
            son=k+q.length;
          }
          if(son<t.length) f.appendChild(document.createTextNode(t.slice(son)));
          d.parentNode.replaceChild(f,d); bulundu=true;
        });
      });
      if(bulundu) isaretli.push(li);
    });
  }
  function sirala(){
    var r=lis.slice();
    r.sort(function(a,b){
      if(!alan) return (+a.dataset.sira)-(+b.dataset.sira);
      var ab=!a.dataset[alan], bb=!b.dataset[alan];
      if(ab!==bb) return ab?1:-1;  // bilgisi olmayanlar her iki yönde de sona
      var f = alan==='yil' ? (+a.dataset.yil||0)-(+b.dataset.yil||0) : kar(a.dataset[alan],b.dataset[alan]);
      return f*yon || kar(a.dataset.ad,b.dataset.ad);
    });
    r.forEach(function(x){x.parentNode.appendChild(x);});
    sb.forEach(function(b){b.setAttribute('aria-sort', b.dataset.alan===alan ? (yon>0?'ascending':'descending') : 'none');});
  }
  ks.addEventListener('change',function(){konu=ks.value; yazar=''; tur=''; uygula(true);});
  yl.addEventListener('click',function(ev){var b=ev.target.closest('button'); if(!b)return;
    yazar=b.dataset.uye; tur=''; uygula(true); yk_.open=false;
    document.querySelector('.eser-ust').scrollIntoView({behavior:'smooth',block:'start'});});
  tk.addEventListener('change',function(){tur=tk.value; uygula(true);});
  sb.forEach(function(b){b.addEventListener('click',function(){
    if(alan===b.dataset.alan){yon=-yon;} else {alan=b.dataset.alan; yon = alan==='yil' ? -1 : 1;}
    sirala(); uygula(true);
  });});
  g.addEventListener('input',function(){dus='';uygula(true);});
  var p=new URLSearchParams(location.search);
  konu=p.get('konu')||''; tur=p.get('tur')||''; g.value=p.get('ara')||'';
  if(!to.some(function(o){return o.value===tur;}))tur='';
  dus=p.get('dusunur')||''; if(dus&&!DUS[dus])dus=''; if(dus)g.value=DUS[dus];  // düşünür sayfasından gelindi: adı arama kutusunda görünür
  yazar=p.get('yazar')||''; if(!yb.some(function(b){return b.dataset.uye===yazar;}))yazar='';
  if(p.get('gor')==='yazar')yk_.open=true;  // başlık sayfasındaki "bu konuda çalışanlar" bağlantısı yazar listesini açık getirir
  alan=p.get('sirala')||''; yon = p.get('yon')==='azalan' ? -1 : 1;
  if(alan) sirala();
  uygula(false);
  var yk=document.querySelector('button.yukari-cik');
  window.addEventListener('scroll',function(){yk.hidden=window.scrollY<900;},{passive:true});
  yk.addEventListener('click',function(){window.scrollTo({top:0,behavior:'smooth'});});
})();
</script>"""


# ---------------------------------------------------------------- Türkçe makaleler (DergiPark)

DP_DIZIN = ROOT / "data" / "dergipark"
DP_TUR_AD = {"kitap-tanitimi": "Kitap tanıtımı", "ceviri": "Çeviri", "ceviri-degerlendirmesi": "Çeviri değerlendirmesi",
             "soylesi": "Söyleşi", "kitap": "Kitap", "kitap-bolumu": "Kitap bölümü", "bildiri": "Bildiri", "tez": "Tez"}
_DP = None
_DP_LISTE_DIGER = []
_DP_AKADEMI_DIGER = []
KUCUK_KELIME = {"ve", "ile", "veya", "ya", "da", "de", "ki", "mi", "mı", "mu", "mü", "a", "an", "the", "of", "and", "or",
                "in", "on", "at", "to", "for", "from", "by", "with", "as", "der", "die", "das"}


_SOZLUK = None


def baslik_sozlugu() -> set:
    """Karışık harfli (büyük-küçük harfi düzgün) kaynak başlıklardaki kelimeler; büyük harfli kayıtları çözerken
    yabancı bir kelimenin noktalı mı noktasız mı yazılacağına bakmak için."""
    global _SOZLUK
    if _SOZLUK is None:
        _SOZLUK = set()
        metinler = []
        if TEZ_DOSYA.exists():
            metinler += [t["ad"] for t in json.loads(TEZ_DOSYA.read_text(encoding="utf-8"))]
        for jl in (DP_DIZIN / "din_felsefesi.jsonl", DP_DIZIN / "akademisyen_makaleleri.jsonl"):
            if jl.exists():
                for l in jl.read_text(encoding="utf-8").splitlines():
                    try:
                        metinler += list((json.loads(l).get("baslik") or {}).values())
                    except Exception:
                        pass
        for m in metinler:
            if isinstance(m, str) and not m.isupper():
                _SOZLUK.update(tr_kucuk(w) for w in re.findall(r"\w+", m) if not w.isupper())
    return _SOZLUK


def yabanci_mi(k: str) -> bool:
    """Noktalı i ile yazılmış biçimi verilen kelime yabancı mı: w/q/x içerir, i bir ünlüye bitişiktir (William, Pianiste)
    ya da 'ic' ile biter (Eric). Türkçe kelimelerde bu durumlar neredeyse görülmez."""
    return bool(re.search(r"[wqx]|i[aeiouöü]|[aeouöü]i|ic$", k))


ARAP_TAKI = {"el", "er", "es", "en", "et", "ed", "ez", "eş", "ed", "al", "an", "ar", "as", "at", "ad", "az", "aş", "ul", "ül", "il", "li", "ibn"}
_BASLIK_ONBELLEK: dict = {}


def baslik_standart(t: str) -> str:
    """Sitenin başlık standardı (14 Kasım 2026): bütün eser ve tez adları başlık düzeninde yazılır, yani her kelimenin ilk
    harfi büyüktür; bağlaçlar ve İngilizce kısa edatlar (KUCUK_KELIME) baştaki ya da iki noktadan sonraki kelime değilse
    küçük kalır. Tamamı büyük harfle gelen adlar önce harf_duzelt ile küçültülür. Kelimenin içindeki büyük harflere
    (kısaltmalar, McTaggart gibi adlar) dokunulmaz; kesmeden sonraki ek küçük kalır (Gazâlî'nin)."""
    if not t:
        return t
    if t in _BASLIK_ONBELLEK:
        return _BASLIK_ONBELLEK[t]
    t0 = unicodedata.normalize("NFC", t).strip()
    t0 = re.sub(r"\s+", " ", t0)
    t0 = re.sub(r"(?<=\w)[`´](?=\w)", "'", t0)  # Gazali`de -> Gazali'de
    if str(ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(ROOT / "scripts"))
    from kesme import kesme_duzelt
    t0 = kesme_duzelt(t0)  # kaynak kaydında düşmüş kesme işareti: Tanrı nın -> Tanrı'nın
    turkce = bool(re.search(r"[çğıöşüÇĞİÖŞÜâîûÂÎÛ]", t0))
    harfler = [c for c in t0 if c.isalpha()]
    # Eski kayıtlarda "DELiLiN OLUŞUMU" gibi noktalı İ yerine küçük i yazılmış büyük harfli adlar da büyük harfli sayılır
    noktali = [c for c in harfler if c != "i"]
    if harfler and (sum(c.isupper() for c in harfler) / len(harfler) >= 0.85
                    or (len(noktali) >= 8 and sum(c.isupper() for c in noktali) / len(noktali) >= 0.9)):
        t0 = harf_duzelt(t0.replace("i", "İ").upper() if turkce else t0.upper(), "tr-TR" if turkce else "en-US")
        if turkce:  # Türkçe büyük harfli kayıtta yabancı adlar (ERIC, WILLIAM) noktasız ı'ya dönmesin
            sozluk = baslik_sozlugu()
            def _i(m_):
                w_ = m_.group(0)
                k_ = w_.replace("ı", "i").replace("I", "İ")
                kl, wl = tr_kucuk(k_), tr_kucuk(w_)
                if yabanci_mi(kl) or (kl in sozluk and wl not in sozluk):
                    return k_
                return w_
            t0 = re.sub(r"\w*[ıI]\w*", _i, t0)
    t0 = re.sub(r"\w*ı\w*", lambda m_: m_.group(0).replace("ı", "i") if re.search(r"[wqx]", m_.group(0).lower()) else m_.group(0), t0)
    buyuk1 = (lambda s: ("İ" if s[0] == "i" else s[0].upper()) + s[1:]) if turkce else (lambda s: s[0].upper() + s[1:])
    kucuk1 =(lambda s: s.replace("I", "ı").replace("İ", "i").lower()) if turkce else (lambda s: s.lower())
    out, ilk = [], True
    for w in t0.split(" "):
        m = re.match(r"^([^\w]*)(.*?)([^\w]*)$", w)
        on, govde, son = m.groups()
        if not govde:
            out.append(w)
            ilk = ilk or w.endswith((":", "?", ".", "!", "–", "-"))
            continue
        kok = re.split(r"(['’])", govde, maxsplit=1)[0]
        bas_harf = len(govde) == 1 and govde.isupper() and son.startswith(".")  # ad kısaltması: Gregory A. Boyd
        if not ilk and not bas_harf and kucuk1(kok) in KUCUK_KELIME and govde == kok:
            govde = kucuk1(govde)
        else:
            parcalar = re.split(r"([-/])", govde)
            for j in range(0, len(parcalar), 2):
                p_ = parcalar[j]
                if not p_ or not p_[0].isalpha():
                    continue
                if j and parcalar[j - 1] == "-" and len(p_) == 1:  # izafet: Vahdet-i, İhvân-ı
                    continue
                if j + 2 < len(parcalar) and parcalar[j + 1] == "-" and (kucuk1(p_) in ARAP_TAKI or re.fullmatch(r"ve['’]\w", kucuk1(p_))) and not (ilk and j == 0):
                    parcalar[j] = kucuk1(p_)  # el-, er-, es- takıları
                    continue
                parcalar[j] = buyuk1(p_)
            govde = "".join(parcalar)
        out.append(on + govde + son)
        ilk = son.endswith((":", "?", ".", "!")) or w in ("–", "-", ":")
    sonuc = " ".join(out)
    _BASLIK_ONBELLEK[t] = sonuc
    return sonuc


def harf_duzelt(t: str, dil: str) -> str:
    """Tamamı büyük harfle kaydedilmiş başlıkları başlık düzenine çevirir. Diğer başlıklara dokunmaz."""
    t = unicodedata.normalize("NFC", (t or "").replace("İ", "İ")).strip()
    if t.upper() != t or not re.search(r"[A-ZÇĞİÖŞÜ]{3}", t):
        return t
    turkce = dil.startswith("tr")
    kucuk = (lambda s: s.replace("I", "ı").replace("İ", "i").lower()) if turkce else (lambda s: s.replace("İ", "i").lower())
    buyuk1 = (lambda s: ("İ" if s[0] == "i" else s[0].upper()) + s[1:]) if turkce else (lambda s: s[0].upper() + s[1:])
    out, onceki = [], ""
    for i, w in enumerate(t.split(" ")):
        ilk = i == 0 or onceki.endswith((":", "?", ".", "!", "–"))
        onceki = w
        if re.fullmatch(r"[IVXLC]+[.,:]?", w):
            out.append(w)
            continue
        m = re.match(r"^([^\w]*)(.*?)([^\w]*)$", w)
        on, govde, son = m.groups()
        if not govde:
            out.append(w)
            continue
        parca = re.split(r"(['’])", govde, maxsplit=1)
        kok, ek = kucuk(parca[0]), kucuk("".join(parca[1:]))
        kokler = re.split(r"([-/])", kok)
        for j in range(0, len(kokler), 2):
            p = kokler[j]
            if not p:
                continue
            if j and len(p) == 1 and kokler[j - 1] == "-":  # izafet: İhvân-ı, Vahdet-i
                continue
            if ilk and j == 0 or p not in KUCUK_KELIME or (len(govde) == 1 and son.startswith(".")):
                kokler[j] = buyuk1(p)
        out.append(on + "".join(kokler) + ek + son)
    return " ".join(out)


def ad_anahtari(ad_: str) -> str:
    """Yazar adlarını eşleştirmek için: büyük-küçük harf ve Türkçe harf farkları gözetilmez (Tüfenkçi = Tüfenkci)."""
    return slugify(tr_kucuk(ad_))


def sahip_adi_birlestir(yazarlar: list, ad_: str) -> list:
    """Sayfa sahibinin adının başka yazılışlarını ("Aygün Yakın, Esma", "Aygün Yakın E.") tek ada indirir. En az iki kelimesi
    tam yazılmış ve parçaları adın bütün kelimelerini (tam ya da baş harfle) karşılayan yazılışlar aynı kişi sayılır."""
    tam = ad_anahtari(ad_).split("-")
    def karsilik(a):
        ps = ad_anahtari(a).split("-")
        if all(p in tam or (len(p) == 1 and any(t.startswith(p) for t in tam)) for p in ps):
            return {t for t in tam if t in ps or t[0] in ps}, sum(p in tam for p in ps)
        return set(), 0
    parca = [a for a in yazarlar if a != ad_ and karsilik(a)[0]]
    if not parca or set().union(*(karsilik(a)[0] for a in parca)) != set(tam) or sum(karsilik(a)[1] for a in parca) < 2:
        return yazarlar
    yer = yazarlar.index(parca[0])
    return [a for a in yazarlar[:yer] if a != ad_] + [ad_] + [a for a in yazarlar[yer:] if a not in parca and a != ad_]


def sahip_yazilislari(yazarlar: list, ad_: str, yer: int) -> set:
    """Yazar listesinde sayfa sahibine ait yazılışlar: soyadı aynı olanlar (yer: soyadın sırası, sonda -1, başta 0). Soyadı
    aynı birden çok yazar varsa (ör. Ömer Faruk Erdem ile Hüsamettin Erdem) yalnızca adı ya da baş harfleri de uyanlar alınır."""
    *adlar, soyad = ad_anahtari(ad_).split("-")
    ayni = [a for a in yazarlar if ad_anahtari(a).split("-")[yer] == soyad]
    if len(ayni) > 1:
        def uyar(a):
            p_ = ad_anahtari(a).split("-")
            p_.pop(yer)
            return all(any(t == x or (len(x) == 1 and t.startswith(x)) for t in adlar) for x in p_)
        ayni = [a for a in ayni if uyar(a)] or ayni
    return set(ayni)


def dp_veri() -> list:
    """DergiPark taramasındaki makaleler, sınıflandırmasıyla birlikte. Kapsam dışı makaleler alınmaz."""
    global _DP
    if _DP is not None:
        return _DP
    _DP = []
    if not (DP_DIZIN / "din_felsefesi.jsonl").exists():
        return _DP
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import dergipark_siniflandir as dps
    makaleler, sonuc, *_ = dps.siniflandir()
    duzeltme = yaml.safe_load((DP_DIZIN / "baslik_duzeltme.yaml").read_text(encoding="utf-8")) or {} \
        if (DP_DIZIN / "baslik_duzeltme.yaml").exists() else {}
    sinif = {x["id"]: x for x in sonuc}
    global _DP_LISTE_DIGER, _DP_AKADEMI_DIGER
    _DP_LISTE_DIGER, _DP_AKADEMI_DIGER = [], []
    liste_ = akademisyen_dizini()
    elle_d = DP_DIZIN / "akademisyen_elle.yaml"
    elle = {str(k): v for k, v in ((yaml.safe_load(elle_d.read_text(encoding="utf-8")) or {}) if elle_d.exists() else {}).items()}
    from orcid_siniflandir import kelime_basliklari
    _, kurallar, genel = dps.yukle()
    for r in makaleler:
        x = sinif.get(r["id"]) or {}
        if x.get("durum") == "kapsam-disi":
            continue
        if x.get("durum") == "anahtar-kelime-yok":
            # Konu alanı Din Felsefesi olup anahtar kelimesinde din felsefesi geçmeyen makaleler listeye girmez.
            # Yazarı Türkiye akademisi listesindeyse kişinin makalesi sayılır ve öteki makaleleri gibi sınıflandırılır.
            if not any(ad_anahtari(y) in liste_ for y in dp_kaydi(r, {}, duzeltme, dps)["yazarlar"]):
                continue
            e_ = elle.get(str(r["id"])) or {}
            if e_.get("karar") == "yanlis-kisi":
                continue
            basliklar, _e = kelime_basliklari(dps.anahtar_kelimeler(r), kurallar, genel)
            if isinstance(e_.get("karar"), list):
                basliklar = set(e_["karar"]) | {dps.UST[b] for b in e_["karar"] if b in dps.UST}
            if basliklar and e_.get("karar") != "kapsam-disi":
                _DP.append(dp_kaydi(r, {"basliklar": sorted(basliklar), "ilgili_basliklar": [], "yayin_turu": e_.get("tur") or ""},
                                    duzeltme, dps) | {"kaynak": "dergipark-akademisyen"})
            else:
                _DP_LISTE_DIGER.append(dp_kaydi(r, {}, duzeltme, dps))
            continue
        _DP.append(dp_kaydi(r, x, duzeltme, dps))
    # Türkiye akademisi listesindeki kişilerin öteki DergiPark makaleleri: yazarı doğrulanmış ve konusu belli olanlar
    gorulen_ = {m["id"] for m in _DP}  # aynı makale iki DergiPark dosyasında da olabilir; ikinci kez eklenmez
    for r, x in akademisyen_dp():
        if r["id"] in gorulen_:
            continue
        if x["durum"] == "konulu":
            _DP.append(dp_kaydi(r, {"basliklar": x["basliklar"], "ilgili_basliklar": x["ilgili"], "yayin_turu": x["tur"]},
                                duzeltme, dps) | {"kaynak": "dergipark-akademisyen"})
        elif x["durum"] in ("konusuz", "kelime-yok"):  # bir başlığa bağlanmayanlar yalnız ana sayfadaki listede kullanılır
            _DP_AKADEMI_DIGER.append(dp_kaydi(r, {"yayin_turu": x["tur"]}, duzeltme, dps))
    _DP += orcid_eserleri()
    _DP += avesis_eserleri(_DP)
    _DP.sort(key=lambda m: (m["tarih"], m["id"]), reverse=True)
    return _DP


_AK_DP = None


def akademisyen_dp() -> list:
    """(DergiPark kaydı, doğrulama ve sınıflandırma sonucu) çiftleri; yalnızca yazarı doğrulanmış makaleler."""
    global _AK_DP
    if _AK_DP is None:
        _AK_DP = []
        kayit, sinif = DP_DIZIN / "akademisyen_makaleleri.jsonl", DP_DIZIN / "akademisyen_sinif.json"
        if kayit.exists() and sinif.exists():
            s = json.loads(sinif.read_text(encoding="utf-8"))
            for l in kayit.read_text(encoding="utf-8").splitlines():
                if l.strip():
                    r = json.loads(l)
                    if r["id"] in s:
                        _AK_DP.append((r, s[r["id"]]))
    return _AK_DP


_LISTE_ADLARI = None


def yazar_adi(y: str) -> str:
    """Türkiye akademisi listesindeki kişiler listedeki yazılışıyla; büyük harfle kaydedilmiş adlar başlık düzeninde."""
    global _LISTE_ADLARI
    y = re.sub(r"^(?:(?:Prof|Doç|Yrd|Dr|Arş|Öğr|Gör)\.\s*(?:Üyesi\s+)?)+(?=\S)", "", y)  # ada yazılmış unvan: "Doç. Dr. Ali Kuşat"
    if _LISTE_ADLARI is None:
        dosya = CONTENT / "turkiye_akademisi.yaml"
        kisiler = (yaml.safe_load(dosya.read_text(encoding="utf-8")) or {}).get("kisiler") or [] if dosya.exists() else []
        _LISTE_ADLARI = {ad_anahtari(a): p["ad"] for p in kisiler for a in [*(p.get("diger_adlar") or []), p["ad"]]}
    if ad_anahtari(y) in _LISTE_ADLARI:
        return _LISTE_ADLARI[ad_anahtari(y)]
    return " ".join(harf_duzelt(p, "tr-TR") if len(p) > 1 and p.isupper() else p for p in y.split())


_YAYIM = None
# Aralık 2026 sayıları yılbaşı gecesi de yayımlandı; o gece çıkanlar Aralık 2026 sayılır (1 Ocak 2027 kararı)
YILBASI_GECESI = {"2027-01-01": "2026-12-31"}


def yayim_tarihi(kimlik) -> str:
    """Makalenin DergiPark sayfasındaki yayımlanma tarihi (scripts/yayim_tarihi.py); bilinmiyorsa boş."""
    global _YAYIM
    if _YAYIM is None:
        d = ROOT / "data" / "dergipark" / "yayim_tarihi.json"
        _YAYIM = json.loads(d.read_text(encoding="utf-8")) if d.exists() else {}
    t_ = _YAYIM.get(str(kimlik)) or ""
    return YILBASI_GECESI.get(t_, t_)


def ay_yil(tarih: str) -> str:
    """'2026-06-28' -> 'Haziran 2026'."""
    try:
        return f"{AYLAR[int(tarih[5:7]) - 1]} {tarih[:4]}"
    except (ValueError, IndexError):
        return tarih[:4]


def dp_kaydi(r, x, duzeltme, dps) -> dict:
    """DergiPark OAI kaydını sitedeki makale biçimine çevirir."""
    basliklar = r.get("baslik") or {}
    dil = "tr-TR" if "tr-TR" in basliklar else next(iter(basliklar), "")
    ham = basliklar.get(dil, "")
    # büyük harfle kaydedilmiş başlıkta Türkçeye özgü harf yoksa İngilizce kurallarıyla küçültülür (I -> i)
    baslik = duzeltme.get(r["id"]) or harf_duzelt(ham, dil if re.search(r"[ÇĞİÖŞÜÂÎÛçğıöşü]", ham) else "en-US")
    kaynak = (r.get("kaynak") or [""])[0]
    dergi = re.split(r",?\s*(?:Vol\.|No\.)", kaynak)[0].rstrip(", ")
    cs = kaynak[len(dergi):]
    mc = re.search(r"Vol\.\s*(\S+)", cs)
    ms_ = re.search(r"No\.\s*(.+)", cs)
    cilt_sayi = ", ".join(x for x in [f"C. {mc.group(1)}" if mc and mc.group(1) not in ("0", "00") and not re.fullmatch(r"(19|20)\d\d", mc.group(1)) else "",
                                       f"S. {ms_.group(1).strip()}" if ms_ and ms_.group(1).strip()[:1].isdigit() else ""] if x)
    baglanti = r.get("baglanti") or []
    doi = next((b for b in baglanti if "doi.org" in b), "")
    yazarlar = []
    for y in r.get("yazarlar") or []:
        soy_, _, ad_ = y.partition(",")
        yazarlar.append(yazar_adi(f"{ad_.strip()} {soy_.strip()}".strip() if ad_ else y.strip()))
    return {
        "id": r["id"], "baslik": baslik_standart(baslik), "yazarlar": yazarlar, "dergi": dergi.strip(), "cilt_sayi": cilt_sayi,
        # OAI kaydındaki tarih çoğunlukla gönderilme tarihidir; makale sayfasından okunan yayım tarihi önce gelir
        "yil": (yayim_tarihi(r["id"]) or (r.get("tarih") or [""])[0] or "")[:4],
        "tarih": yayim_tarihi(r["id"]) or (r.get("tarih") or [""])[0] or "", "yayim": bool(yayim_tarihi(r["id"])),
        "baglanti": doi or (baglanti[0] if baglanti else ""), "doi": bool(doi),
        "konular": [] if x.get("yayin_turu") else list(x.get("basliklar") or []),
        "ilgili": list(x.get("ilgili_basliklar") or []), "tur": x.get("yayin_turu") or "",
        "kelimeler": dps.anahtar_kelimeler(r),
    }


ORCID_ISARET = ' <span class="m-kaynak" title="ORCID kaydından">ORCID</span>'
AVESIS_ISARET = ' <span class="m-kaynak" title="AVESİS sayfasından">AVESİS</span>'
KISISEL_ISARET = ' <span class="m-kaynak" title="Yazarın kişisel sitesinden">Kişisel site</span>'
YOK_ISARET = ' <span class="m-kaynak" title="YÖK Akademik kaydından">YÖK</span>'


# DOI'si çalışmayan yayınlar: DOI yerine derginin kendi sayfasına bağlanır
DOI_YERINE = {
    "10.26449/sssj.795": "https://sssjournal.com/articles/5acbc035-bb54-4d13-a405-04a1ce440256",
    "10.26449/sssj.778": "https://sssjournal.com/articles/8a444d93-fec8-45f2-898e-956a4b5223ad",
    "10.26449/sssj.781": "https://sssjournal.com/articles/21b76b92-693a-40cd-a1b6-8d01142ccb5c",
}


def orcid_eserleri() -> list:
    """ORCID kayıtlarındaki DOI'li eserlerden, anahtar kelimeleri bir başlığa uyanlar (scripts/orcid_siniflandir.py).
    DergiPark listesinde zaten bulunanlar orada ayıklanmıştır. Yazar listesinde akademisyenin adı listedeki yazılışıyla yer alır."""
    dosya = ROOT / "data/orcid/eser_sinif.json"
    if not dosya.exists():
        return []
    out = []
    dz_ = DP_DIZIN / "baslik_duzeltme.yaml"  # elle düzeltilen başlıklar: DergiPark kimliğine ya da DOI'ye göre
    duzeltme = (yaml.safe_load(dz_.read_text(encoding="utf-8")) or {}) if dz_.exists() else {}
    for doi, x in json.loads(dosya.read_text(encoding="utf-8")).items():
        if x["durum"] != "konulu":
            continue
        yazarlar = []
        for y in (y.strip() for y in x["yazarlar"] if y.strip()):
            esit = next((s for s in x["sahipler"] if ad_anahtari(s) == ad_anahtari(y)), None)
            yazarlar.append(esit or (harf_duzelt(y, "tr-TR" if re.search(r"[ÇĞİÖŞÜ]", y) else "en-US") if y.isupper() else y))
        for s in x["sahipler"]:
            yazarlar = sahip_adi_birlestir(yazarlar, s)
            if s in yazarlar:
                continue
            soy_ = slugify(s.split()[-1])
            i = next((i for i, y in enumerate(yazarlar) if y.split() and slugify(y.split()[-1]) == soy_), None)
            if i is None:
                yazarlar.append(s)
            else:
                yazarlar[i] = s
        baslik = duzeltme.get(doi) or x["baslik"]
        if baslik.isupper():
            baslik = harf_duzelt(baslik, "tr-TR" if re.search(r"[ÇĞİÖŞÜÂÎÛ]", baslik) else "en-US")
        tanitim = x["tur"] in ("kitap-tanitimi", "ceviri")
        out.append({
            "id": "orcid-" + slugify(doi), "baslik": baslik_standart(baslik), "yazarlar": yazarlar, "dergi": x["dergi"], "cilt_sayi": "",
            "yil": x["yil"], "tarih": x["yil"], "baglanti": DOI_YERINE.get(doi) or "https://doi.org/" + doi, "doi": doi not in DOI_YERINE,
            "konular": [] if tanitim else list(x["basliklar"]), "ilgili": list(x["ilgili"]), "tur": x["tur"],
            "kelimeler": x["kelimeler"], "kaynak": "orcid",
        })
    return out


_AVESIS = None


def avesis_tur(bolum: str, baslik: str = "", kaynak: str = "") -> str:
    if re.match(r"\s*(kitap\s+(değerlendirme|tanıtım|inceleme|kritiği)|book\s+review)", tr_kucuk(baslik)):
        return "kitap-tanitimi"
    b = tr_kucuk(bolum)
    if b.startswith("kitap") and re.search(r"\bss?\.\s*\d+\s*[-–]\s*\d+", kaynak or ""):
        return "kitap-bolumu"  # AVESİS'in Kitaplar bölümünde sayfa aralığı olanlar kitap bölümüdür
    for anahtar, tur in (("bildiri", "bildiri"), ("bölüm", "kitap-bolumu"), ("kitap", "kitap"), ("makale", "makale"), ("tez", "tez")):
        if anahtar in b:
            return tur
    return "diger"


def buyuk_duzelt(t: str) -> str:
    """Tamamı ya da neredeyse tamamı büyük harfle yazılmış adları düzeltir ('ve', 'ile' gibi küçük kelimeler olsa da)."""
    harfler = [c for c in t if c.isalpha()]
    if len(harfler) < 8 or sum(c.isupper() for c in harfler) / len(harfler) < 0.85:
        return t
    if re.search(r"[ÇĞİÖŞÜÂÎÛçğıöşü]", t):
        return harf_duzelt(t.replace("i", "İ").upper(), "tr-TR")
    return harf_duzelt(t.upper(), "en-US")


def avesis_kunye(kaynak: str, yil: str) -> str:
    """AVESİS künye satırı: dizin etiketleri, sayfa aralığı ve yıl çıkarılır (yıl ayrıca yazılır)."""
    k = re.sub(r"(\s*\([^()]*\))+\s*$", "", kaynak or "").strip()
    k = re.sub(r",\s*ss?\.\s*[\divxlc]+(\s*[-–]\s*[\divxlc]+)?(?=,|$)", "", k)
    if yil:
        k = re.sub(r",[^,]*\b" + re.escape(yil) + r"\s*,?\s*$", "", k)
    k = re.sub(r",\s*Editör\b", "", k)
    k = ", ".join(buyuk_duzelt(p_.strip()) for p_ in re.sub(r"(,\s*)+", ",", k).split(","))
    k = re.sub(r"\bcilt\.\s*", "cilt ", k)
    k = re.sub(r"\bsa\.\s*", "sayı ", k)
    return re.sub(r"\s+,", ",", k).strip(" ,")


def yok_kunye(kaynak: str, yil: str, bolum: str) -> str:
    """YÖK Akademik liste satırı: dizin etiketleri ve baskı/sayfa sayısı çıkarılır. Kitap bölümlerinde YÖK yalnızca kitabın
    adını verdiği için künye 'kitabın içinde, ss. ...' diye başlar."""
    kaynak = html.unescape(kaynak or "")  # YÖK kaynak metninde &amp; gibi HTML işaretleri gelir
    k = re.sub(r"\s*\((Uluslararası|Ulusal)\b.*$", "", kaynak or "")  # YÖK etiketleri (iç içe parantez içerebilir)
    k = re.sub(r"\s*\([^()]*\)\s*$", "", k)
    sayfa = (re.findall(r"Bölüm sayfa:\s*([\d\s\-–]+)", k) or [""])[0].strip(" -–")
    ed = (re.findall(r"Editör:\s*([^,]+(?:,\s*[^,:]+)*?)(?=,\s*(?:Basım|Sayfa|Bölüm)|$)", k) or [""])[0].strip()
    k = re.sub(r",?\s*(Editör|Basım sayısı|Sayfa sayısı|Bölüm sayfa):[^,]*(?:,\s*[^,:]+(?=,|$))*", "", k)
    k = re.sub(r",?\s*\d{2}\.\d{2}\.\d{4}\s*-\s*\d{2}\.\d{2}\.\d{4}", "", k)  # bildiri tarihleri
    if yil:
        k = re.sub(r",\s*" + re.escape(yil) + r"\s*$", "", k.strip())
    k = ", ".join(buyuk_duzelt(x.strip()) for x in k.split(",") if x.strip())
    if "bölüm" in tr_kucuk(bolum):
        return ", ".join(x for x in ["kitabın içinde" + (f", ss. {sayfa}" if sayfa else ""), k,
                                     f"ed. {buyuk_duzelt(ed)}" if ed else ""] if x)
    return k


def yok_kunye_ek(y: dict, k: str) -> str:
    """Bölümün bulunduğu kitabın adını ('Kitap içinde, ss. ...') ve kitabın basım yıllarını künyeye ekler."""
    if y.get("kitap"):
        k = re.sub(r"^kitabın içinde", f"{baslik_standart(y['kitap'])} içinde", k)
    b = [x for x in (y.get("basimlar") or []) if x != y.get("yil")]
    if b:
        k = ", ".join(x for x in [k, "diğer basımlar: " + ", ".join(b)] if x)
    return k


def kisisel_kunye(kaynak: str, yil: str) -> str:
    """Kişisel sitedeki künye: yıl (ayrıca yazılır), baskı notları ve sondaki nokta çıkarılır."""
    k = re.sub(r"\s*\(\s*\d+\.\s*bask[ıi]\s*\)", "", kaynak or "", flags=re.I)
    k = re.sub(r"\s*\(Satış yerini.*?\)", "", k)
    k = re.sub(r";\s*(19|20)\d\d\b", "", k)  # sonraki baskıların yılı
    if yil:
        k = re.sub(r",\s*" + re.escape(yil) + r"(?=[\s,.;)]|$)", "", k, count=1)
        k = re.sub(r"\s+" + re.escape(yil) + r"\b", "", k, count=1)
    return re.sub(r"\s+,", ",", k).strip(" .,;")


def avesis_veri() -> dict:
    """AVESİS yayın listeleri (scripts/avesis_topla.py): kişinin adres kısaltması -> yayınlar.
    Elle başlığa bağlananlar (data/avesis/elle_tasnif.yaml, yayın kimliğine göre) 'konular' alanını taşır."""
    global _AVESIS
    if _AVESIS is not None:
        return _AVESIS
    _AVESIS = {}
    elle_d = ROOT / "data/avesis/elle_tasnif.yaml"
    elle = {str(k): v for k, v in ((yaml.safe_load(elle_d.read_text(encoding="utf-8")) or {}) if elle_d.exists() else {}).items()}
    import dergipark_siniflandir as dps
    from orcid_siniflandir import kelime_basliklari
    _, kurallar, genel = dps.yukle()
    kd = ROOT / "data/orcid/doi_kunye.json"
    kunye = json.loads(kd.read_text(encoding="utf-8")).get("kunye", {}) if kd.exists() else {}
    kaynaklar = []
    for yol, kaynak in (("data/avesis/yayinlar.json", "avesis"), ("data/kisisel/yayinlar.json", "kisisel"),
                        ("data/elle/yayinlar.json", "elle"),  # YÖK ve AVESİS kaydı olmayan hocalar: künyeler elle derlenir
                        ("data/yok/yayinlar.json", "yok")):
        if (ROOT / yol).exists():
            kaynaklar += [(ad_, x, kaynak) for ad_, x in json.loads((ROOT / yol).read_text(encoding="utf-8")).items()]
    # YÖK Akademik listesi herkes için okunur: kişinin yayın listesinin esası odur. Aynı yayın AVESİS'te ya da başka bir
    # kaynakta da varsa sitede onun kaydı gösterilir (bağlantı, bölüm adı, anahtar kelime); YÖK'te olup olmadığı ayrıca tutulur.
    # DOI'si olmayan makaleler adlarıyla OpenAlex'te ve DergiPark'ta aranır (scripts/yok_baslik_ara.py); bulunanın DOI'si
    # ya da sayfası bağlantı olur, anahtar kelimeleri konuyu bulmakta kullanılır
    ap_ = ROOT / "data/yok/baslik_arama.json"
    arama = {k: v for k, v in (json.loads(ap_.read_text(encoding="utf-8")).get("kayit", {}) if ap_.exists() else {}).items()
             if v.get("durum") != "bulunamadi"}
    hd = ROOT / "data/yok/hatali_doi.yaml"
    hatali = (yaml.safe_load(hd.read_text(encoding="utf-8")) or {}) if hd.exists() else {}
    for ad_, x, kaynak in kaynaklar:
        soyad = ad_anahtari(ad_).split("-")[-1]
        ogeler = []
        # Aynı DOI kişinin birden çok yayınına verilmişse DOI yalnızca adı DOI kaydının adıyla örtüşen yayında kalır
        doi_say = Counter((y.get("doi") or "").lower() for y in x["yayinlar"] if y.get("doi"))
        for y in x["yayinlar"]:
            # kaynaklardaki HTML işaretleri (&amp;, &nbsp;) düz metne çevrilir; yoksa sayfada &Amp; gibi görünür
            y = dict(y, **{a_: re.sub(r"\s+", " ", html.unescape(html.unescape(y[a_])).replace("\xa0", " ")).strip()
                           for a_ in ("baslik", "kaynak") if isinstance(y.get(a_), str)})
            d_ = (y.get("doi") or "").lower()
            if d_ and ("xxx" in d_ or any(baslik_anahtari(h) in baslik_anahtari(y["baslik"]) for h in hatali.get(ad_, [])) or
                       doi_say[d_] > 1 and baslik_anahtari((kunye.get(d_) or {}).get("baslik") or "") != baslik_anahtari(y["baslik"])):
                y = dict(y, doi="")
            if kaynak == "avesis":
                kimlik = (re.findall(r"/yayin/([0-9a-f-]{36})", y["url"]) or [y["url"]])[0]
            elif kaynak == "yok":
                kimlik = "yok-" + (re.findall(r"[?&]id=([^&]+)", y["url"]) or [slugify(y["baslik"])[:60]])[0]
            else:  # kişisel sitedeki listeler: kimlik addan ve yıldan türetilir
                kimlik = kaynak + "-" + slugify(y["baslik"])[:60] + "-" + (y["yil"] or "")
            e_ = elle.get(kimlik) or {}
            if kaynak == "elle":  # tür, konu ve ad dosyada yazılı olduğu gibi alınır
                e_ = {"karar": y["konular"], "tur": y["tur"], "baslik": y["baslik"], "kesin": True}
            if e_.get("karar") == "yanlis-kisi" or haric_mi(ad_, y["baslik"]):
                continue
            # AVESİS yazarları "Soyad A." biçiminde yazar; sayfa sahibi listedeki tam adıyla yazılır
            if kaynak == "yok":  # YÖK yazarları "AD SOYAD" biçiminde büyük harfle yazar
                sahip_ = sahip_yazilislari(y["yazarlar"], ad_, -1)
                yazarlar = [ad_ if a in sahip_ else yazar_adi(buyuk_duzelt(a)) if ad_anahtari(a).split("-")[-1:] == [soyad]
                            else buyuk_duzelt(a) for a in y["yazarlar"]]
            else:
                sahip_ = sahip_yazilislari(y["yazarlar"], ad_, 0)
                yazarlar = [ad_ if a in sahip_ else a for a in y["yazarlar"] if "(Editör)" not in a]
            yazarlar = [a for i_, a in enumerate(yazarlar) if a != ad_ or ad_ not in yazarlar[:i_]]  # sahibin adı bir kez yazılır
            # "Aygün Yakın, Esma" gibi iki soyadlı adlar tanınmayıp parçalar hâlinde kalabiliyor; parçalar sayfa sahibinin adını
            # tam veriyorsa yerlerine tek ad yazılır
            yazarlar = sahip_adi_birlestir(yazarlar, ad_)
            if ad_ not in yazarlar:
                yazarlar.append(ad_)
            karar = e_.get("karar")
            konular = sorted(set(karar) | {dps.UST[b] for b in karar if b in dps.UST}) if isinstance(karar, list) else []
            # DOI'si olan yayınlarda konu, yazarın verdiği anahtar kelimelerden (DergiPark ya da OpenAlex) sözlükle bulunur;
            # anahtar kelimeler bir başlığa uymazsa adına bakılarak verilen elle karar geçerli kalır
            bulunan = arama.get(kimlik) if not y.get("doi") else None
            if bulunan and bulunan.get("doi"):
                y = dict(y, doi=bulunan["doi"])
            kelimeler = (kunye.get((y.get("doi") or "").lower()) or {}).get("kelimeler") or \
                ((bulunan or {}).get("kelimeler") or [])
            # Sözlük DergiPark'taki din felsefesi makaleleri için kurulmuştur; YÖK ve AVESİS listelerinde genel felsefe
            # yayınları da bulunduğundan ("etik", "epistemoloji", "dil" gibi kelimeler tek başına yetmez) anahtar kelimeyle
            # yerleştirme yalnızca adında ya da anahtar kelimelerinde dinle ilgili açık bir işaret olan yayında yapılır (özetler
            # dine geçerken değinebildiği için işaret sayılmaz)
            if kelimeler and not e_.get("kesin") and din_isareti(y["baslik"], kelimeler):
                bul, _ = kelime_basliklari(kelimeler, kurallar, genel)
                if bul:
                    konular = sorted(bul)
            ham = html.unescape(y["baslik"])
            if kaynak == "yok":  # YÖK'te adın başına yazılmış sıra numarası ("1 Din Dili") ve bitişik yazılmış "...İçin"
                ham = re.sub(r"^[1-9]\s+(?!(?:Ocak|Şubat|Mart|Nisan|Mayıs|Haziran|Temmuz|Ağustos|Eylül|Ekim|Kasım|Aralık|Yıl\w*|Asır\w*|Yüzyıl\w*)\b)(?=[A-ZÇĞİÖŞÜ])", "", ham)
                ham = re.sub(r"(?<=[a-zçğıöşü])(?=İ[a-zçğıöşü])", " ", ham)
            baslik = e_.get("baslik") or baslik_standart(baslik_temizle(ham, ad_))
            ogeler.append({"kimlik": kimlik, "sahip": ad_, "baslik": baslik, "yazarlar": yazarlar, "yil": y["yil"],
                           "tur": e_.get("tur") or avesis_tur(y["bolum"], y["baslik"], y["kaynak"]), "kunye": e_["kunye"] if e_.get("kunye") else avesis_kunye(y["kaynak"], y["yil"]) if kaynak == "avesis" else
                           yok_kunye_ek(y, yok_kunye(y["kaynak"], y["yil"], y["bolum"])) if kaynak == "yok" else kisisel_kunye(y["kaynak"], y["yil"]),
                           "baglanti": f'https://doi.org/{y["doi"]}' if y.get("doi") else
                           (bulunan or {}).get("sayfa") or (y["url"] if kaynak in ("avesis", "elle") else ""), "doi": bool(y.get("doi")),
                           "konular": konular, "kaynak": kaynak, "kelimeler": kelimeler})
        for o_ in ogeler:  # künyenin sonunda yıl zaten yazılıysa sayfada ikinci kez yazılmasın ("..., 2019, 2019")
            if o_["yil"] and o_["kunye"] and "basımlar" not in o_["kunye"]:
                o_["kunye"] = re.sub(r",\s*" + re.escape(str(o_["yil"])) + r"\s*$", "", o_["kunye"])
        v_ = _AVESIS.setdefault(slugify(ad_), {"profil": x["profil"], "yayinlar": [], "yok_var": False})
        v_["yayinlar"] += ogeler
        if kaynak == "yok":
            v_["yok_var"] = True
    return _AVESIS


def eser_adi(baglanti: str, baslik: str, sinif: str = "eser-ad") -> str:
    """Eserin adı; eserin kendisine ya da kendi sayfasına giden bir adres varsa bağlantılı. YÖK Akademik'in yayın
    ayrıntı adresleri oturuma bağlı olduğu ve kişisel sitelerdeki adresler yalnızca liste sayfası olduğu için bu
    kayıtlarda bağlantı verilmez (hocanın sayfasına götüren bir bağlantı esere ulaştırmaz)."""
    c = f' class="{sinif} dis"' if sinif else ' class="dis"'
    if baglanti:
        return f'<a{c} href="{e(baglanti)}" rel="noopener" target="_blank">{e(baslik)}</a>'
    return f'<span class="{sinif or "eser-ad"}">{e(baslik)}</span>'


_DIN_ISARET = re.compile(
    r"\b(din|dinî|dini|dinin|dine|dinde|dinden|dinler\w*|dinsel\w*|dindar\w*|religio\w*|tanrı\w*|allah\w*|god|god's|gods|"
    r"divine|divinity|ilah\w*|ilâh\w*|ulûhiyy\w*|uluhiyy\w*|theolog\w*|teoloj\w*|theis\w*|teiz\w*|teist\w*|deiz\w*|deis\w*|"
    r"ateiz\w*|ateist\w*|atheis\w*|agnosti\w*|iman\w*|îman\w*|faith|kutsal\w*|sacred|numinous|vahiy\w*|vahy\w*|revelation|"
    r"peygamber\w*|prophet\w*|nübüvv\w*|kelam\w*|kelâm\w*|kalam|tasavvuf\w*|sufi\w*|mistisizm\w*|mystic\w*|ahiret\w*|"
    r"afterlife|eskatoloj\w*|eschatolog\w*|ölümsüzlük\w*|immortality|resurrection|teodise\w*|theodic\w*|ibadet\w*|worship|"
    r"ritüel\w*|ritual\w*|yaratılış\w*|creation|fıtrat\w*|fitra\w*|sensus|mucize\w*|miracle\w*|kurtuluş|salvation)\b")


def din_isareti(*metinler) -> bool:
    """Yayının adında, anahtar kelimelerinde ya da özetinde dinle ilgili açık bir kelime var mı."""
    m = " ".join(" ".join(x) if isinstance(x, list) else (x or "") for x in metinler)
    return bool(_DIN_ISARET.search(m.replace("İ", "i").replace("I", "ı").lower()))


_SAPKA = {"a": "â", "i": "î", "ı": "î", "u": "û", "A": "Â", "I": "Î", "İ": "Î", "U": "Û"}


def baslik_temizle(t: str, sahip: str = "") -> str:
    """Kayıtlardaki bozuk yazılışları düzeltir: ünsüze kaymış şapka (F̂ar̂ab̂ı -> Fârâbî), başa eklenmiş yazar adı ve yıl
    ('Oktay A S 2008 ...', 'OKTAY Ayşe Sıdıka ...'), baştaki ve sondaki tırnaklar."""
    t = unicodedata.normalize("NFD", (t or "").replace("İ", "I\u0307"))
    t = re.sub(r"([b-df-hj-np-tv-zB-DF-HJ-NP-TV-Z][\u0300-\u036f]*)\u0302([aiıuAIU]?)\u0302?",
               lambda m: m.group(1) + (_SAPKA.get(m.group(2), m.group(2))), t)
    t = re.sub(r"(?<=[b-df-hj-np-tv-zB-DF-HJ-NP-TV-Z])\u0302", "", t)
    t = unicodedata.normalize("NFC", t).strip()
    t = re.sub(r"(['’])xx", r"\1", t)
    t = re.sub(r"(?<=\w)\s*[\"”]\s*,\s.*$", "", t)  # başlığın arkasına eklenmiş künye: '...Görüşleri", Son Dönem ...'

    if sahip:
        p_ = sahip.split()
        soy, adlar = re.escape(p_[-1]), r"\s+".join(re.escape(x) for x in p_[:-1])
        t = re.sub(rf"^(?i:{soy})[\s,]+(?:(?i:{adlar})|(?:[A-ZÇĞİÖŞÜ]\.?[\s,]+){{1,3}}|(?:[A-ZÇĞİÖŞÜ]\.){{1,3}}|[A-ZÇĞİÖŞÜ]{{1,3}}(?=[\s,.]))[\s,]*(?:(?:19|20)\d\d[\s,]+)?", "", t)
    return t.strip(" \"'“”‘’,").strip()


def baslik_anahtari(t: str) -> str:
    k = slugify(baslik_temizle(t)).replace("-", "")
    _KELIME.setdefault(k, kelimeler_(t))
    _CILTLER.setdefault(k, {w for w in slugify(baslik_temizle(t)).split("-") if _CILT.match(w)})
    return k


BAGLAC = {"and", "the", "for", "with", "from", "into", "ile", "icin", "bir", "veya", "olarak", "uzerine", "uzerinden",
          "acisindan", "baglaminda", "gore", "der", "die", "das", "und", "des"}


def kelimeler_(t: str) -> set:
    return {w for w in slugify(baslik_temizle(t)).split("-") if len(w) >= 3 and w not in BAGLAC}


_CILT = re.compile(r"^(?:i{1,3}|iv|vi{0,3}|ix|x|[1-9])$")
_CILTLER = {}


def cilt_no(anahtar: str) -> set:
    """Adın içindeki cilt numaraları (I, II, III ya da 1, 2, 3): 'Okumalar I' ile 'Okumalar II' ayrı eserlerdir."""
    return _CILTLER.get(anahtar, set())


def cilt_farkli(a: str, b: str) -> bool:
    """İki adda da cilt numarası var ve numaralar farklıysa ayrı eserdir; numarası olmayan kopya aynı eser sayılabilir."""
    ca, cb = cilt_no(a), cilt_no(b)
    return bool(ca and cb and ca != cb)


def yil_uzak(a, b) -> bool:
    """İki yıl arasında beşten fazla yıl varsa adları benzese de ayrı eserdir (ör. 2018'deki makale ile 2025'teki kitap)."""
    try:
        return abs(int(str(a)[:4]) - int(str(b)[:4])) > 5
    except (TypeError, ValueError):
        return False


def kelime_ortak(a: set, b_anahtar: str) -> bool:
    """Kelimelerin büyük çoğunluğu ortaksa aynı yayın sayılır (bildiri ve makale gibi aynı çalışmanın künyesi eklenmiş kopyaları)."""
    b = _KELIME.get(b_anahtar)
    if not b or len(a) < 5 or len(b) < 5 or min(len(a), len(b)) / max(len(a), len(b)) < 0.6:
        return False
    return len(a & b) / min(len(a), len(b)) >= 0.8


_KELIME = {}


def soyadlar(yazarlar) -> set:
    """Yazar listesindeki soyadları ('Soyad A.' ya da 'Ad Soyad' biçimleri)."""
    out = set()
    for a in yazarlar or []:
        a = re.sub(r"\(.*?\)", "", a).strip()
        p_ = ad_anahtari(a).split("-")
        if not p_ or not p_[0]:
            continue
        out.add(p_[0] if re.search(r"\b[A-ZÇĞİÖŞÜ]\.$", a) else p_[-1])
    return out


def baslik_esit(a: str, yil: str, kayitlar: list, yazarlar=None) -> bool:
    """Aynı yayın mı: adlar (harf dışı işaretler gözetilmeden) aynıysa; biri ötekinin içinde geçiyorsa (kayıtlarda
    başlığın arkasına künye eklenmiş olabiliyor, 25 harften uzun adlar için); ya da yıl aynı ve adlardan biri ötekinin
    alt başlıksız biçimiyse (ör. 'Kemâl Yolculuğu' ile 'Kemâl Yolculuğu: Gazâlî Düşüncesinde Dinî Tecrübe')."""
    k = baslik_anahtari(a)
    a = kelimeler_(a)
    soy = soyadlar(yazarlar) if yazarlar else set()
    for b, y, *ek in kayitlar:
        if k == b:
            # "Din Felsefesi" gibi kısa ve genel adlar farklı yıllarda ya da farklı yazarlarca yazılmış farklı eserlerdir
            if len(k) < 25 and ((yil and y and str(yil) != str(y)) or (soy and ek and ek[0] and not soy & ek[0])):
                continue
            # Uzun adlarda hem yazar hem yıl ayrıysa bunlar da farklı yayınlardır (kitap ile aynı adı taşıyan tanıtım yazısı)
            if yil and y and str(yil) != str(y) and soy and ek and ek[0] and not soy & ek[0]:
                continue
            return True
        kisa, uzun = sorted((k, b), key=len)
        if len(kisa) < 40 and soy and ek and ek[0] and not soy & ek[0]:
            continue  # adı benzeyen ama yazarları ayrı eserler (Naim Şahin ile Latif Tokat'ın "Din Felsefesi Yazıları")
        if len(kisa) >= 20 and kisa in uzun:
            return True
        if kelime_ortak(a, b) and not yil_uzak(yil, y) and not cilt_farkli(k, b):
            return True
        if yil and str(y) == str(yil) and len(kisa) >= 12 and uzun.startswith(kisa):
            return True
    return False


_YOK_KUME = {}


def yok_kumesi(slug: str):
    """Kişinin YÖK Akademik listesi: (ad anahtarı, yıl) kayıtları ve kitap bölümleri için (kitap adı anahtarı, yıl).
    YÖK verisi yoksa None."""
    if slug not in _YOK_KUME:
        v = avesis_veri().get(slug) or {}
        if not v.get("yok_var"):
            _YOK_KUME[slug] = None
        else:
            ys = [y for y in v["yayinlar"] if y["kaynak"] == "yok"]
            _YOK_KUME[slug] = ([(baslik_anahtari(y["baslik"]), y["yil"]) for y in ys],
                               [(baslik_anahtari(y["baslik"]), y["yil"]) for y in ys if y["tur"] == "kitap-bolumu"])
    return _YOK_KUME[slug]


def bolum_esit(kitap_anahtari: str, yil: str, kunye: str, yil2: str) -> bool:
    """YÖK'teki kitap bölümü (adı yerine kitabın adı yazılır) başka bir kaynaktaki bölümle aynı mı: kitap adı öteki kaydın
    künyesinde geçiyor ve yıl tutuyor."""
    return len(kitap_anahtari) >= 8 and str(yil) == str(yil2) and kitap_anahtari in baslik_anahtari(kunye or "")


def yokta_mi(slug: str, baslik: str, yil: str, tur: str = "", kunye: str = ""):
    """Yayın kişinin YÖK listesinde var mı. YÖK verisi olmayan kişide None döner."""
    k = yok_kumesi(slug)
    if k is None:
        return None
    kayitlar, bolumler = k
    if baslik_esit(baslik, yil, kayitlar):
        return True
    return tur == "kitap-bolumu" and any(bolum_esit(b, y, kunye, yil) for b, y in bolumler)


def kayit_yokta(m: dict) -> bool:
    """Genel listelerdeki bir kayıt yazarlarından birinin YÖK listesinde var mı."""
    if m.get("kaynak") == "yok":
        return True
    for y in m["yazarlar"]:
        s_ = slugify(y)
        if s_ in akademi_verisi() and yokta_mi(s_, m["baslik"], m["yil"], DP_TUR_ESER.get(m["tur"], ""), m["dergi"]):
            return True
    return False


def kaynak_isareti(m: dict) -> str:
    """Genel listelerde kaynak işareti: yalnızca YÖK'te bulunmayan ve DergiPark taramasından gelmeyen kayıtlar işaretlenir."""
    if m.get("kaynak") not in ("orcid", "avesis", "kisisel") or kayit_yokta(m):
        return ""
    return {"orcid": ORCID_ISARET, "avesis": AVESIS_ISARET, "kisisel": KISISEL_ISARET}[m["kaynak"]]


def avesis_eserleri(onceki: list) -> list:
    """AVESİS'ten gelip elle bir başlığa bağlanan yayınlar; sitede zaten bulunanlar (DergiPark, ORCID, eser fişleri) alınmaz."""
    kayitlar = [(baslik_anahtari(m["baslik"]), m["yil"], soyadlar(m["yazarlar"])) for m in onceki] + \
        [(baslik_anahtari(h["baslik"]), str(h.get("yil") or "")) for (t, k), h in FIS.items() if t == "eser"]
    out, eklenen = [], {}
    for v in avesis_veri().values():
        for y in v["yayinlar"]:
            if not y["konular"]:
                continue
            onceki_ = eklenen.get((baslik_anahtari(y["baslik"]), y["yil"]))
            if onceki_ and soyadlar(onceki_["yazarlar"]) & soyadlar(y["yazarlar"]):  # aynı yayın ortak yazarın AVESİS listesinde de var: onun adı da tam yazılır
                if y["sahip"] not in onceki_["yazarlar"]:
                    soy = ad_anahtari(y["sahip"]).split("-")[-1]
                    i_ = next((i_ for i_, a in enumerate(onceki_["yazarlar"]) if ad_anahtari(a).split("-")[0] == soy), None)
                    if i_ is None:
                        onceki_["yazarlar"].append(y["sahip"])
                    else:
                        onceki_["yazarlar"][i_] = y["sahip"]
                continue
            if baslik_esit(y["baslik"], y["yil"], kayitlar, y["yazarlar"]):
                continue
            kayitlar.append((baslik_anahtari(y["baslik"]), y["yil"], soyadlar(y["yazarlar"])))
            tur = y["tur"] if y["tur"] in DP_TUR_ESER else ""  # makale ve "diğer yayınlar" makale sayılır
            tanitim = tur in ("kitap-tanitimi", "ceviri")
            out.append({"id": "avesis-" + y["kimlik"], "baslik": y["baslik"], "yazarlar": list(y["yazarlar"]), "dergi": y["kunye"],
                        "cilt_sayi": "", "yil": y["yil"], "tarih": y["yil"], "baglanti": y["baglanti"], "doi": y["doi"],
                        "konular": [] if tanitim else y["konular"], "ilgili": y["konular"] if tanitim else [], "tur": tur,
                        "kelimeler": y.get("kelimeler") or [], "kaynak": y["kaynak"]})
            eklenen[(baslik_anahtari(y["baslik"]), y["yil"])] = out[-1]
    return out


def dp_tarama_tarihi() -> str:
    try:
        p = json.loads((DP_DIZIN / "ilerleme.json").read_text(encoding="utf-8"))
        return max(v.get("tarandi", "") for v in p["pencereler"].values())
    except Exception:
        return ""


def akademisyen_dizini() -> dict:
    """Türkiye akademisi listesindeki adların eşleştirme anahtarı -> satır kimliği."""
    dosya = CONTENT / "turkiye_akademisi.yaml"
    if not dosya.exists():
        return {}
    kisiler = (yaml.safe_load(dosya.read_text(encoding="utf-8")) or {}).get("kisiler") or []
    return {ad_anahtari(p["ad"]): "k-" + slugify(p["ad"]) for p in kisiler}


def dp_yazar_sayilari() -> dict:
    say = {}
    for m in dp_veri():
        for y in m["yazarlar"]:
            say[ad_anahtari(y)] = say.get(ad_anahtari(y), 0) + 1
    return say


def dp_kunye(m, yazar_bag=True) -> str:
    yazar = ", ".join(akademisyen_bag(y) if yazar_bag else e(y) for y in m["yazarlar"])
    dergi = ", ".join(x for x in (f'<i class="dergi-ad">{e(m["dergi"])}</i>' if m["dergi"] else "", e(m["cilt_sayi"] or "")) if x)
    return yazar, dergi


def baslik_makaleleri(k) -> str:
    """Başlık sayfasının sağ sütunundaki iki bağlantı: konunun eserleri ve bu konuda eseri olan akademisyenler."""
    satirlar = []
    if any(k in o["konu"] for o in eser_ogeleri_()):
        satirlar.append(("", "Türkiye akademisinden çalışmalar"))
    if konu_yazarlari(k):
        satirlar.append(("&amp;gor=yazar", "Türkiye'de bu konuda çalışanlar"))
    return "".join(f'<li><a href="{SITE_URL}/eserler/?konu={k}{ek}">{ad_}</a></li>' for ek, ad_ in satirlar)





# ---------------------------------------------------------------- akademisyen sayfaları

_AKADEMI = None


def akademi_url(slug: str) -> str:
    return f"{SITE_URL}/kisiler/akademi/{slug}/"


def akademi_verisi() -> dict:
    """Türkiye akademisi listesindeki her kişi için: liste kaydı, DergiPark makaleleri, başlık sayıları,
    ortak yazarlar ve makale başlığında adı geçen düşünür fişleri. Anahtar: kişinin adres kısaltması (slug)."""
    global _AKADEMI
    if _AKADEMI is not None:
        return _AKADEMI
    _AKADEMI = {}
    dosya = CONTENT / "turkiye_akademisi.yaml"
    if not dosya.exists():
        return _AKADEMI
    kisiler = (yaml.safe_load(dosya.read_text(encoding="utf-8")) or {}).get("kisiler") or []
    orcid_dosya, eser_dosya = ROOT / "data/orcid/orcid.json", ROOT / "data/orcid/eserler.json"
    orcidler = json.loads(orcid_dosya.read_text(encoding="utf-8")).get("orcid", {}) if orcid_dosya.exists() else {}
    orcid_eser = json.loads(eser_dosya.read_text(encoding="utf-8")).get("eserler", {}) if eser_dosya.exists() else {}
    anahtar = {}
    for p in kisiler:
        slug = slugify(p["ad"])
        oid = p.get("orcid") or orcidler.get(slug, "")  # listeye elle yazılan ORCID önce gelir
        _AKADEMI[slug] = {"p": p, "orcid": oid,
                          "orcid_kaynak": "YÖK Akademik kaydından" if p.get("orcid") else "DergiPark makale sayfalarından",
                          "orcid_eser": orcid_eser.get(oid, []) if oid else [],
                          "makaleler": [], "dp_diger": [], "kitaplar": [], "baslik": {}, "ortak": {}, "dusunur": {}}
        anahtar[ad_anahtari(p["ad"])] = slug
    soyad_say = {}
    for (t, k), h in FIS.items():
        if t == "kisi":
            soyad_say[ad(t, h).split()[-1]] = soyad_say.get(ad(t, h).split()[-1], 0) + 1
    dusunur = []
    for (t, k), h in FIS.items():
        if t == "kisi" and h.get("kapsam", "uluslararasi") == "uluslararasi":
            adlar = [ad(t, h)] + ([ad(t, h).split()[-1]] if soyad_say[ad(t, h).split()[-1]] == 1 else [])
            dusunur.append((k, re.compile("|".join(f"(?<![{HARF}]){re.escape(a)}(?![{HARF}])" for a in adlar))))
    # sitede fişi bulunan eserleri (yazar alanında adı listedeki yazılışıyla geçenler)
    for (t, k), h in FIS.items():
        if t == "eser":
            for y in liste(h.get("yazar")):
                s_ = anahtar.get(ad_anahtari(str(y)))
                if s_ and ("kisi", y) not in FIS:
                    _AKADEMI[s_]["kitaplar"].append(k)
                    for b in liste(h.get("basliklar")):
                        if ("baslik", b) in FIS:
                            _AKADEMI[s_]["baslik"][b] = _AKADEMI[s_]["baslik"].get(b, 0) + 1
    veri = dp_veri()
    import dergipark_siniflandir as dps
    # yazarı doğrulanmış ama hiçbir başlığa girmeyen DergiPark makaleleri yalnızca kişinin sayfasında listelenir
    dz_ = DP_DIZIN / "baslik_duzeltme.yaml"  # elle düzeltilen başlıklar kişi sayfasında da geçerlidir
    duzeltme_ = (yaml.safe_load(dz_.read_text(encoding="utf-8")) or {}) if dz_.exists() else {}
    for r, x in akademisyen_dp():
        if x["durum"] != "konulu":
            m = dp_kaydi(r, {}, duzeltme_, dps)
            for ad_ in x["akademisyenler"]:
                if slugify(ad_) in _AKADEMI:
                    _AKADEMI[slugify(ad_)]["dp_diger"].append(m)
    # din felsefesi taramasında anahtar kelimesi bir başlığa uymayan, yazarı listede olan makaleler
    for m in _DP_LISTE_DIGER:
        for y in m["yazarlar"]:
            if ad_anahtari(y) in anahtar:
                _AKADEMI[anahtar[ad_anahtari(y)]]["dp_diger"].append(m)
    for m in veri:
        uyeler = list(dict.fromkeys(anahtar[ad_anahtari(y)] for y in m["yazarlar"] if ad_anahtari(y) in anahtar))
        for s in uyeler:
            v = _AKADEMI[s]
            v["makaleler"].append(m)
            for b in (m["konular"] or m["ilgili"]):
                if ("baslik", b) in FIS:
                    v["baslik"][b] = v["baslik"].get(b, 0) + 1
            for k, desen in dusunur:
                if desen.search(m["baslik"]):
                    v["dusunur"][k] = v["dusunur"].get(k, 0) + 1
            for o in uyeler:
                if o != s:
                    v["ortak"][o] = v["ortak"].get(o, 0) + 1
    return _AKADEMI


def akademisyen_bag(ad_: str) -> str:
    """Makale listelerindeki yazar adı: Türkiye akademisinde ise kişinin sayfasına bağlanır."""
    s = slugify(ad_)
    v = akademi_verisi().get(s)
    if v and ad_anahtari(v["p"]["ad"]) == ad_anahtari(ad_):
        return f'<a href="{akademi_url(s)}">{e(ad_)}</a>'
    return e(ad_)


ORCID_TUR = {"journal-article": "Makale", "book": "Kitap", "book-chapter": "Kitap bölümü", "conference-paper": "Bildiri",
             "conference-abstract": "Bildiri özeti", "dissertation-thesis": "Tez", "edited-book": "Editörlü kitap",
             "translation": "Çeviri", "book-review": "Kitap tanıtımı", "encyclopedia-entry": "Ansiklopedi maddesi",
             "review": "Değerlendirme", "preprint": "Ön baskı", "other": "Diğer"}


def haric_mi(ad_: str, baslik: str) -> bool:
    """ORCID ya da AVESİS kaydına yanlışlıkla girmiş, kişiye ait olmayan eser mi (data/haric.yaml: kişi adı -> ad parçaları)."""
    global _HARIC
    if _HARIC is None:
        d = ROOT / "data/haric.yaml"
        _HARIC = (yaml.safe_load(d.read_text(encoding="utf-8")) or {}) if d.exists() else {}
    return any(baslik_anahtari(x) in baslik_anahtari(baslik) for x in _HARIC.get(ad_, []))


_HARIC = None


def diger_yayin_ogeleri(v) -> list:
    """Kişinin din felsefesi başlıklarına girmeyen yayınları: yazarı doğrulanmış öteki DergiPark makaleleri, ORCID kaydındaki
    ve AVESİS sayfasındaki eserler. Sitede zaten bulunanlar ve kaynaklar arasında tekrar edenler DOI ve adla ayıklanır."""
    doiler = {m["baglanti"].lower().removeprefix("https://doi.org/") for m in v["makaleler"] if m["doi"]}
    kayitlar = [(baslik_anahtari(m["baslik"]), m["yil"]) for m in v["makaleler"]] + \
        [(baslik_anahtari(FIS[("eser", k)]["baslik"]), str(FIS[("eser", k)].get("yil") or "")) for k in v["kitaplar"]]
    sahip = v["p"]["ad"]
    ogeler = []
    for m in sorted(v["dp_diger"], key=lambda m: m["tarih"], reverse=True):
        d = m["baglanti"].lower().removeprefix("https://doi.org/") if m["doi"] else ""
        if (d and d in doiler) or baslik_esit(m["baslik"], m["yil"], kayitlar):
            continue
        kayitlar.append((baslik_anahtari(m["baslik"]), m["yil"]))
        if d:
            doiler.add(d)
        dergi = f'<i class="dergi-ad">{e(m["dergi"])}</i>' + (f", {e(m['cilt_sayi'])}" if m["cilt_sayi"] else "")
        ogeler.append({"grup": "diger", "tur": "makale", "yil": m["yil"], "ad": m["baslik"], "kaynak": "dergipark", "kunye": m["dergi"],
                       "html": eser_adi(m["baglanti"], m["baslik"]) +
                               f'<span class="eser-bilgi">{dergi}, {e(m["yil"])}</span>'})
    # ORCID kayıtlarında künyesi eksiksiz olanlar önce gelsin (aynı eserin bozuk yazılmış kopyaları sonra ayıklanır)
    for w in sorted(v["orcid_eser"], key=lambda w: (bool(w["doi"]), bool(w["yil"]), w["yil"] or "0"), reverse=True):
        baslik = baslik_standart(baslik_temizle(w["baslik"], sahip))
        if haric_mi(sahip, baslik):
            continue
        if (w["doi"] and w["doi"].lower() in doiler) or baslik_esit(baslik, w["yil"], kayitlar):
            continue
        kayitlar.append((baslik_anahtari(baslik), w["yil"]))
        hedef = f'https://doi.org/{w["doi"]}' if w["doi"] else w["url"]
        if hedef and "akademik.yok.gov.tr" in hedef:  # eski YÖK adresleri eserin kendisine götürmez; bağlantı verilmez
            hedef = ""
        bas = (f'<a class="eser-ad dis" href="{e(hedef)}" rel="noopener" target="_blank">{e(baslik)}</a>' if hedef
               else f'<span class="eser-ad">{e(baslik)}</span>')
        bilgi = ", ".join(x for x in [e(baslik_temizle(w["dergi"])), e(w["yil"])] if x)
        ogeler.append({"grup": "diger", "tur": ORCID_YAYIN_TUR.get(w["tur"], "diger"), "yil": w["yil"] or "", "ad": baslik,
                       "kaynak": "orcid", "kunye": w["dergi"], "html": f'{bas}<span class="eser-bilgi">{bilgi}</span>'})
    # AVESİS ve kişisel site kayıtları YÖK kayıtlarından önce gelir; aynı yayının YÖK kopyası ayıklanır
    ays = (avesis_veri().get(slugify(v["p"]["ad"])) or {}).get("yayinlar", [])
    for y in sorted(ays, key=lambda y: (y["kaynak"] != "yok", y["yil"] or "0"), reverse=True):
        # Konusu olan eser genelde din felsefesi listesinden gelmiştir ve burada atlanır. Başka birinin aynı adlı eseri yüzünden
        # o listeye girememişse kişinin sayfasında yine din felsefesi sekmesinde gösterilir.
        d_ = y["baglanti"].lower().removeprefix("https://doi.org/") if y["doi"] else ""
        if (d_ and d_ in doiler) or baslik_esit(y["baslik"], y["yil"], kayitlar):
            continue
        if y["kaynak"] == "yok" and y["tur"] == "kitap-bolumu":
            kb = baslik_anahtari(y["baslik"])
            if any(o["tur"] == "kitap-bolumu" and bolum_esit(kb, y["yil"], o.get("kunye", ""), o["yil"]) for o in ogeler) or \
               any(bolum_esit(kb, y["yil"], m["dergi"], m["yil"]) for m in v["makaleler"]):
                continue
        kayitlar.append((baslik_anahtari(y["baslik"]), y["yil"]))
        bilgi = ", ".join(x for x in [e(y["kunye"]), e(y["yil"])] if x)
        ogeler.append({"grup": "df" if y["konular"] else "diger", "tur": y["tur"] if y["tur"] in YAYIN_TUR_AD else "diger", "yil": y["yil"], "ad": y["baslik"],
                       "kaynak": y["kaynak"], "kunye": y["kunye"],
                       "html": eser_adi(y["baglanti"], y["baslik"]) +
                               f'<span class="eser-bilgi">{bilgi}</span>'})
    # Aynı eserin ORCID ya da DergiPark kopyası önce gelmişse, konusu AVESİS, YÖK ya da elle kaydında verilmiş olabilir
    konulu = {baslik_anahtari(y["baslik"]) for y in ays if y["konular"]} - {""}  # Kiril harfli adların anahtarı boştur
    for o in ogeler:
        if baslik_anahtari(o["ad"]) in konulu:
            o["grup"] = "df"
    # Karar (21 Kasım 2026): kişinin kendi yüksek lisans ve doktora tezleri yayın listesine girmez;
    # yalnız yönettiği tezler "Tezler" sekmesinde gösterilir.
    return [o for o in ogeler if o["tur"] != "tez"]


# Kişi sayfasındaki yayın listesinde tür etiketleri
YAYIN_TUR_AD = {"kitap": "Kitap", "kitap-bolumu": "Kitap bölümü", "makale": "Makale", "bildiri": "Bildiri", "tez": "Tez",
                "kitap-tanitimi": "Tanıtım", "ceviri": "Çeviri", "soylesi": "Söyleşi", "diger": "Diğer"}
YAYIN_TUR_SIRA = {k: i for i, k in enumerate(YAYIN_TUR_AD)}
ORCID_YAYIN_TUR = {"journal-article": "makale", "book": "kitap", "edited-book": "kitap", "book-chapter": "kitap-bolumu",
                   "conference-paper": "bildiri", "conference-abstract": "bildiri", "dissertation-thesis": "tez",
                   "translation": "ceviri", "book-review": "kitap-tanitimi", "review": "kitap-tanitimi"}
DP_YAYIN_TUR = {"": "makale", "kitap-tanitimi": "kitap-tanitimi", "ceviri": "ceviri", "ceviri-degerlendirmesi": "ceviri",
                "soylesi": "soylesi", "kitap": "kitap", "kitap-bolumu": "kitap-bolumu", "bildiri": "bildiri", "tez": "tez"}


KAYNAK_SIRA = {"yok": 0, "avesis": 1, "kisisel": 2, "orcid": 3, "dergipark": 4, "elle": 4, "fis": 5}
KAYNAK_AD = {"elle": "Künye taraması", "avesis": "AVESİS", "kisisel": "Kişisel site", "orcid": "ORCID", "dergipark": "DergiPark"}


def yok_tarihi() -> str:
    d = ROOT / "data/yok/bilgi.yaml"
    return str((yaml.safe_load(d.read_text(encoding="utf-8")) or {}).get("tarih") or "") if d.exists() else ""


def kisi_tezleri(slug: str) -> list:
    """Kişinin danışmanlığındaki tezler (data/tez/tezler.json). Dosya yoksa ya da kişide tez yoksa boş liste."""
    if not TEZ_DOSYA.exists():
        return []
    global _TEZ_ONBELLEK
    if _TEZ_ONBELLEK is None:
        _TEZ_ONBELLEK = [{**t, "ad": baslik_standart(t["ad"])} for t in json.loads(TEZ_DOSYA.read_text(encoding="utf-8"))]
    return [t for t in _TEZ_ONBELLEK if any(slugify(h) == slug for h in t["danisman"])]


_TEZ_ONBELLEK = None


def tez_yil_etiketi(t: dict) -> str:
    """YÖK, tamamlanan tezlerde bitiş yılını, devam eden tezlerde tezin alındığı (kaydedildiği) yılı verir; başlangıç yılı
    tamamlanan tezler için yayımlanmaz. Etiket bu farkı açıkça yazar."""
    if t["devam"]:
        return f'Başlangıç {t.get("baslangic") or t["yil"]}'
    if t.get("baslangic") and str(t["baslangic"]) != str(t["yil"]):
        return f'{t["baslangic"]}-{t["yil"]}'
    return f'Bitiş {t["yil"]}'


def tez_satiri(t: dict, gizli: bool = True) -> str:
    parcalar = t["yer"].split(" / ")
    yer = tez_tr_baslik(parcalar[0]) + (", " + tez_tr_baslik(parcalar[2]) if len(parcalar) > 2 else "")
    return (f'<li data-grup="tez" data-yil="{e(t["yil"])}" data-ad="{e(tr_kucuk(t["ad"]))}" data-tur="98" data-kaynak="9"{" hidden" if gizli else ""}>'
            f'<span class="eser-ad">{e(t["ad"])}</span>'
            f'<span class="eser-bilgi"><span class="yt yt-tez">Tez</span>{tez_rozetleri(t)} {e(tez_yil_etiketi(t))} · {e(yer)}</span></li>')


def baglanti_anahtari(h: str) -> str:
    """Bir eserin bağlantısını karşılaştırılabilir biçime getirir (DOI küçük harf, https, sonda eğik çizgi yok)."""
    h = html.unescape(h or "").strip().lower()
    h = re.sub(r"^https?://(www\.|dx\.)?", "", h)
    return h.rstrip("/")


def baglanti_esle(ogeler: list) -> list:
    """Aynı bağlantıya (DOI ya da adres) giden kayıtlar tek eserdir: Türkçe ve İngilizce adları ayrı kayıt görünse de
    birleştirilir. Din felsefesi grubundaki, sonra YÖK'ten gelen, sonra ilk gelen kayıt kalır; öbür adı eserin altında gösterilir."""
    gruplar, sonuc = {}, []
    for o in ogeler:
        m = re.search(r'<a class="eser-ad[^"]*" href="([^"]+)"', o["html"])
        k = baglanti_anahtari(m.group(1)) if m else ""
        # kitap bölümleri kitabın bağlantısını paylaşır ama ayrı eserlerdir
        if not k or "akademik.yok.gov.tr" in k or o.get("tur") == "kitap-bolumu":
            sonuc.append(o)
            continue
        if k not in gruplar:
            gruplar[k] = o
            sonuc.append(o)
            continue
        kalan = gruplar[k]
        # kalacak kaydı seç: din felsefesi grubu önce, sonra kaynak sırası
        oncelik = lambda x: (x["grup"] != "df", KAYNAK_SIRA.get(x.get("kaynak", "fis"), 5))
        if oncelik(o) < oncelik(kalan):
            o["diger_ad"] = kalan.get("diger_ad", []) + [kalan["ad"]]
            sonuc[sonuc.index(kalan)] = o
            gruplar[k] = o
        else:
            kalan.setdefault("diger_ad", []).append(o["ad"])
    for o in sonuc:
        ekler = [a for a in dict.fromkeys(o.get("diger_ad", [])) if baslik_anahtari(a) != baslik_anahtari(o["ad"])]
        if ekler:
            o["html"] += "".join(f'<span class="eser-bilgi eser-diger-ad">Öteki adı: {e(a)}</span>' for a in ekler)
            o["ad_ek"] = " ".join(ekler)
    return sonuc


YINELENEN = []


def basim_birlestir(ogeler: list) -> list:
    """Kişinin aynı adlı kitapları tek satırda toplanır: başlığa bağlı ve bağlantılı olan kayıt kalır, ötekilerin yılı
    'diğer basımlar' olarak eklenir. Yalnız kitaplar birleştirilir; aynı adlı bölümler farklı kitaplarda olabilir."""
    kume = {}
    for i, o in enumerate(ogeler):
        if o["tur"] == "kitap":
            kume.setdefault(baslik_anahtari(o["ad"]), []).append(i)
    cikan = set()
    for ii in kume.values():
        if len(ii) < 2:
            continue
        asil = min(ii, key=lambda i: (ogeler[i]["grup"] != "df", "<a " not in ogeler[i]["html"], i))
        o = ogeler[asil]
        cikan |= set(ii) - {asil}
        yillar = sorted({str(ogeler[i]["yil"]) for i in ii if ogeler[i]["yil"]} - set(re.findall(r"\b(?:19|20)\d\d\b", re.sub(r"<[^>]+>", " ", o["html"]))))
        if o.get("kaynak") == "fis":  # elle hazırlanmış fişin künyesi esastır, taramadan gelen yıl eklenmez
            continue
        m = re.search(r"diğer basımlar: ((?:(?:19|20)\d\d)(?:, (?:19|20)\d\d)*)", o["html"])
        if yillar and m:
            o["html"] = o["html"].replace(m.group(0), "diğer basımlar: " + ", ".join(sorted(set(m.group(1).split(", ")) | set(yillar))), 1)
        elif yillar and '<span class="eser-bilgi">' in o["html"]:
            on, _, son = o["html"].partition('<span class="eser-bilgi">')
            metin_, ayrac, kuyruk = son.partition('<span class="eser-konu">')
            if not ayrac:
                metin_, ayrac, kuyruk = son.rpartition("</span>")
            o["html"] = f'{on}<span class="eser-bilgi">{metin_}, diğer basımlar: {", ".join(yillar)}{ayrac}{kuyruk}'
    # Aynı kitap bölümü iki kaynakta bir yıl farkla kayıtlıysa (ör. AVESİS 2007, YÖK 2006) YÖK kopyası çıkar
    bolum = [(i, baslik_anahtari(o["ad"]), str(o["yil"])) for i, o in enumerate(ogeler) if o["tur"] == "kitap-bolumu"]
    for i, k, y in bolum:
        if ogeler[i].get("kaynak") == "yok" and y.isdigit() and any(
                k == k2 and y2.isdigit() and abs(int(y) - int(y2)) <= 1 and ogeler[j].get("kaynak") != "yok" for j, k2, y2 in bolum):
            cikan.add(i)
    return [o for i, o in enumerate(ogeler) if i not in cikan]


def yayin_paneli(ogeler, slug: str = "", tezler=None, kisi_ad: str = "") -> str:
    """Kişi sayfasındaki yayın listesi: sekmeler (din felsefesi / diğer / tümü), sıralama, numara ve tür etiketi.
    Liste kişinin YÖK Akademik kaydına dayanır: YÖK'tekiler önce gelir, YÖK'te olmayanlar geldikleri kaynakla işaretlenir."""
    tezler = tezler or []
    if not ogeler and not tezler:
        return ""
    ogeler = baglanti_esle(ogeler)
    yok_var = yok_kumesi(slug) is not None if slug else False
    for o in ogeler:
        # künyesi bilinmeyen eserde "Yazar · , 2025" yerine "Yazar · 2025" yazılır
        h_ = o["html"].replace('<i class="dergi-ad"></i>', "")
        o["html"] = re.sub(r"\s*·\s*,\s*(?=</)", "", re.sub(r"·\s*,\s*(?=\d)", "· ", h_))
        if yok_var and yokta_mi(slug, o["ad"], o["yil"], o["tur"], o.get("kunye", "")):
            o["kaynak"] = "yok"
        k = o.get("kaynak", "fis")
        o["sira"] = KAYNAK_SIRA.get(k, 5)
        if k in KAYNAK_AD and yok_var:
            isaret = f' <span class="m-kaynak" title="YÖK Akademik kaydında yok; kaynak: {KAYNAK_AD[k]}">{KAYNAK_AD[k]}</span>'
            o["html"] = o["html"].replace('<span class="eser-bilgi">', '<span class="eser-bilgi">' + isaret.strip() + " ", 1)
    # Denetim: aynı eserin iki kez listelendiğini düşündüren adlar derleme sonunda uyarı olarak yazılır
    for i, a in enumerate(ogeler):
        for b in ogeler[i + 1:]:
            ka, kb = (re.sub(r"^\d+", "", baslik_anahtari(o["ad"])) for o in (a, b))
            kisa, uzun = sorted((ka, kb), key=len)
            if kisa and (ka == kb or len(kisa) >= 14 and kisa in uzun and a["yil"] == b["yil"]) and not cilt_farkli(baslik_anahtari(a["ad"]), baslik_anahtari(b["ad"])):
                YINELENEN.append(f'{slug} | {a["tur"]} {a["yil"]} {a.get("kaynak", "")} {a["ad"][:80]} | {b["tur"]} {b["yil"]} {b.get("kaynak", "")} {b["ad"][:80]}')
    say = {"df": sum(1 for o in ogeler if o["grup"] == "df"), "diger": sum(1 for o in ogeler if o["grup"] == "diger")}
    ilk = "df" if say["df"] else ("tumu" if ogeler else "tez")
    sekmeler = "".join(f'<button type="button" data-grup="{k}" aria-pressed="{"true" if k == ilk else "false"}">{a} <span class="say">{n}</span></button>'
                       for k, a, n in [("df", "Din felsefesi", say["df"]), ("diger", "Diğer", say["diger"]), ("tumu", "Tümü", len(ogeler)),
                                       ("tez", "Tezler", len(tezler))] if n)
    ilk_alan = "kaynak" if yok_var else "yil"
    alanlar = ([("kaynak", "Kaynak")] if yok_var else []) + [("yil", "Yıl"), ("ad", "Ad"), ("tur", "Tür")]
    siralama = ('<div class="yp-sirala" role="group" aria-label="Sıralama"><span>Sırala</span>'
                + "".join(f'<button type="button" data-alan="{k}" aria-pressed="{"true" if k == ilk_alan else "false"}">{a}<span class="ok" aria-hidden="true">{"↓" if k == "yil" == ilk_alan else ""}</span></button>'
                          for k, a in alanlar) + '</div>')
    ogeler = sorted(ogeler, key=lambda o: (o["yil"] or "0"), reverse=True)
    if yok_var:
        ogeler = sorted(ogeler, key=lambda o: o["sira"])
    def etiketli(o):
        """Tür etiketi künye satırının başında durur; eser adı satırın başından başlar ve daha çok yer bulur."""
        et = f'<span class="yt yt-{o["tur"]}">{YAYIN_TUR_AD.get(o["tur"], "Diğer")}</span>'
        kap = '<span class="eser-bilgi">'
        h_ = re.sub(r'<span class="eser-konu">.*?</span>', "", o["html"])  # eserin başlıkları satırda gösterilmez
        return h_.replace(kap, kap + et, 1) if kap in h_ else f'{h_}{kap}{et}</span>'
    satirlar = "".join(
        f'<li data-grup="{o["grup"]}" data-yil="{e(o["yil"])}" data-ad="{e(tr_kucuk(o["ad"]))}" data-tur="{YAYIN_TUR_SIRA.get(o["tur"], 99)}" data-kaynak="{o["sira"]}"'
        f'{" hidden" if o["grup"] != ilk and not (ilk == "tumu") else ""}>'
        f'{etiketli(o)}</li>'
        for o in ogeler)
    satirlar += "".join(tez_satiri(t, ilk != "tez") for t in sorted(tezler, key=lambda t: (t["yil"], t["ad"]), reverse=True))
    parcalar = []
    if yok_var:
        disarida = sum(1 for o in ogeler if o["sira"] > 0)
        parcalar.append(f'<p class="aciklama-kisa">Liste hocanın YÖK Akademik kaydına dayanır (YÖK taraması {tr_date(yok_tarihi())}). '
                        + (f'YÖK\'te bulunmayan {disarida} yayın listenin sonunda, geldiği kaynağın adıyla işaretlenmiştir. ' if disarida else '')
                        + 'Yayının kendisine ya da kendi sayfasına ulaşılabildiğinde adı bağlantılıdır.</p>')
    parcalar.append('<p class="aciklama-kisa"><b>Din felsefesi:</b> konusu anahtar kelimelerine ya da adına göre din felsefesi başlıklarına bağlanan yayınlar.</p>')
    parcalar.append('<p class="aciklama-kisa"><b>Diğer:</b> DergiPark\'taki öteki makaleler, ORCID kaydındaki ve AVESİS ya da YÖK Akademik sayfasındaki yayınlar. '
                    'Bunlar din felsefesi başlıklarına bağlanmamıştır.</p>')
    if tezler:
        parcalar.append(f'<p class="aciklama-kisa"><b>Tezler:</b> hocanın danışmanlığını yaptığı ya da yürüttüğü yüksek lisans ve doktora tezleri '
                        f'(YÖK Ulusal Tez Merkezi). Öğrenci adları yazılmaz, bu tezler hocanın kendi yayını sayılmaz. '
                        f'<a href="{SITE_URL}/tezler/?ara={quote(kisi_ad)}">Tezler sayfasında bu danışmanla ara</a></p>')
    parcalar.append('<!--ALTNOT-->')
    notlar = ('<details class="acik-not yp-acik"><summary>Açıklamayı oku</summary>' + "".join(parcalar) + '</details>'
              '<div class="yp-suz" hidden><span class="yp-suz-et"></span><button type="button">Süzgeci kaldır ✕</button></div>')
    baslik = (f'<h2 data-yayin="1"{" hidden" if ilk == "tez" else ""}>Yayınları <span class="say">{len(ogeler)}</span></h2>'
              + (f'<h2 data-tez="1"{"" if ilk == "tez" else " hidden"}>Danışmanlığındaki tezler <span class="say">{len(tezler)}</span></h2>' if tezler else ""))
    return (f'<section class="yayin-panel"><div class="yp-bas">{baslik}{siralama}</div>'
            f'<div class="tur-secici yp-sekme" role="group" aria-label="Yayın grubu">{sekmeler}</div>{notlar}'
            f'<ol class="yayin-liste">{satirlar}</ol></section>' + YAYIN_JS)


YAYIN_JS = """<script>
(function(){var p=document.querySelector('.yayin-panel');if(!p)return;var ol=p.querySelector('.yayin-liste');
var lis=[].slice.call(ol.children);var ilkb=p.querySelector('.yp-sirala button[aria-pressed="true"]');
var alan=ilkb?ilkb.dataset.alan:'yil',yon=(alan==='yil')?-1:1;
var suz=null,suzBar=p.querySelector('.yp-suz'),suzG='df';
function grup(g){p.querySelectorAll('.yp-sekme button').forEach(function(b){b.setAttribute('aria-pressed',b.dataset.grup===g)});
lis.forEach(function(li){li.hidden=g==='tumu'?li.dataset.grup==='tez':li.dataset.grup!==g;if(suz&&!li.hidden&&!suz[li.dataset.ad])li.hidden=true});
var tz=g==='tez';p.querySelectorAll('h2[data-yayin]').forEach(function(h){h.hidden=tz});p.querySelectorAll('h2[data-tez]').forEach(function(h){h.hidden=!tz});
p.querySelectorAll('.yp-sirala button').forEach(function(b){if(b.dataset.alan==='kaynak'||b.dataset.alan==='tur')b.hidden=tz});
if(tz&&(alan==='kaynak'||alan==='tur')){alan='';sirala('yil')}}
function ad(x,y){return x.dataset.ad.localeCompare(y.dataset.ad,'tr')}
function yil(x,y){return (x.dataset.yil||'0').localeCompare(y.dataset.yil||'0')}
function sirala(a){
  /* aynı düğmeye yeniden basılınca yön değişir; yıl önce yeniden eskiye, ad ve tür önce artan */
  if(a===alan){yon=-yon}else{alan=a;yon=(a==='yil')?-1:1}
  p.querySelectorAll('.yp-sirala button').forEach(function(b){var on=b.dataset.alan===a;b.setAttribute('aria-pressed',on);
    b.querySelector('.ok').textContent=on?(yon>0?'↑':'↓'):''});
  lis.sort(function(x,y){var r;
    if(a==='yil')r=yon*yil(x,y)||ad(x,y);
    else if(a==='kaynak')r=yon*((+x.dataset.kaynak)-(+y.dataset.kaynak))||-yil(x,y)||ad(x,y);
    else if(a==='tur')r=yon*((+x.dataset.tur)-(+y.dataset.tur))||-yil(x,y)||ad(x,y);
    else r=yon*ad(x,y);
    return r});
  lis.forEach(function(li){ol.appendChild(li)})}
p.querySelectorAll('.yp-sekme button').forEach(function(b){b.addEventListener('click',function(){suzG=b.dataset.grup;grup(b.dataset.grup)})});
window.kisiFiltre=function(et,basliklar){suz={};basliklar.forEach(function(t){suz[t]=1});
  if(suzBar){suzBar.hidden=false;suzBar.querySelector('.yp-suz-et').textContent=et+' ('+basliklar.length+')'}
  grup('tumu');ol.scrollTop=0;if(window.innerWidth<=760)p.scrollIntoView({behavior:'smooth',block:'start'})};
if(suzBar)suzBar.querySelector('button').addEventListener('click',function(){suz=null;suzBar.hidden=true;grup(suzG)});
function boy(){if(window.innerWidth<=760){p.classList.remove('boylu');p.style.height='';return}
  p.classList.add('boylu');var r=p.getBoundingClientRect(),ust=r.top+window.scrollY,yan=document.querySelector('.by-ak .yan'),
  yanH=yan?yan.getBoundingClientRect().bottom-r.top-parseFloat(getComputedStyle(p.parentNode).paddingBottom)-1:0;
  p.style.height=Math.max(320,window.innerHeight-ust-16,yanH)+'px'}
boy();window.addEventListener('resize',boy);window.addEventListener('load',boy);
if(document.fonts&&document.fonts.ready)document.fonts.ready.then(function(){setTimeout(boy,60)});
p.querySelectorAll('.yp-sirala button').forEach(function(b){b.addEventListener('click',function(){sirala(b.dataset.alan)})});
})();
</script>"""


def bas_harfler(ad_: str) -> str:
    parca = [x for x in ad_.split() if x]
    harf = lambda w: {"i": "İ", "ı": "I"}.get(w[0], w[0].upper())
    return (harf(parca[0]) + (harf(parca[-1]) if len(parca) > 1 else "")) if parca else ""


_SVG = lambda yol, ek="": f'<svg viewBox="0 0 24 24" aria-hidden="true" {ek}>{yol}</svg>'
KV_IKONLAR = {
    # tür: (etiket, simge). Simge ya kısa bir yazı ya da basit bir çizimdir (marka armaları kullanılmaz).
    "yok": ("YÖK Akademik", "YÖK"),
    "orcid": ("ORCID", "iD"),
    "avesis": ("AVESİS", "AV"),
    "trdizin": ("TR Dizin", "TR"),
    "publons": ("Web of Science (Publons)", "P"),
    "web": ("Kişisel site", '<svg viewBox="1.9 1.9 20.2 20.2" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round">'
                            '<circle cx="12" cy="12" r="8.4"/><path d="M3.6 12h16.8M12 3.6c3 2.8 3 14 0 16.8M12 3.6c-3 2.8-3 14 0 16.8"/></svg>'),  # dış çizgi kenara değmez (küsuratlı piksellerde kırpılmasın), küre ORCID ile aynı boyda
    "scholar": ("Google Akademik", "G"),
    "academia": ("Academia.edu", "A"),
    "researchgate": ("ResearchGate", "RG"),
    "dergipark": ("DergiPark", "DP"),
    "linkedin": ("LinkedIn", "in"),
    "youtube": ("YouTube", _SVG('<path d="M8 5v14l11-7z"/>')),
    "x": ("X", "𝕏"),
}


def kv_ikon(tur: str, url: str, etiket: str = "") -> str:
    """Kartvizitte yuvarlak bağlantı simgesi."""
    tur = tur if tur in KV_IKONLAR else "web"
    ad_, simge = KV_IKONLAR[tur]
    ad_ = etiket or ad_
    return (f'<a class="kv-ikon kv-i-{tur}" href="{e(url)}" rel="noopener" target="_blank" title="{e(ad_)}" aria-label="{e(ad_)}">{simge}</a>')


def kv_logo_img(tur: str) -> str:
    """YÖK ve AVESİS için kurumların kendi logosu (static/img/kv-<tür>.png)."""
    if tur not in ("yok", "avesis", "orcid"):
        return ""
    return f'<img src="{SITE_URL}/static/img/kv-{tur}.png?v=2" alt="" loading="lazy" decoding="async">'


def kv_ikon2(tur: str, url: str, etiket: str = "") -> str:
    """Kişi kartında marka renkli yuvarlak simge ve yanında kısa ad."""
    tur = tur if tur in KV_IKONLAR else "web"
    ad_, simge = KV_IKONLAR[tur]
    ipucu = etiket or ad_
    # title yok: bağlantıların üzerine gelince açıklama kutusu çıkmaz (31 Aralık 2026 kuralı); ad ekran okuyucuya aria-label ile söylenir
    return (f'<a class="kv2-ik" href="{e(url)}" rel="noopener" target="_blank" aria-label="{e(ipucu)}">'
            f'<b class="kv-i-{tur}">{kv_logo_img(tur) or simge}</b></a>')


_DP_PROFIL = None


def dergipark_profil_adresi(ad_: str) -> str:
    """data/dergipark/profiller.yaml'daki doğrulanmış DergiPark profilinin adresi (yoksa boş)."""
    global _DP_PROFIL
    if _DP_PROFIL is None:
        _DP_PROFIL = {}
        dosya = DP_DIZIN / "profiller.yaml"
        if dosya.exists():
            for k_, hs_ in (yaml.safe_load(dosya.read_text(encoding="utf-8")) or {}).items():
                for h_ in hs_ or []:
                    if str(h_).startswith("@"):
                        _DP_PROFIL[tr_kucuk(str(k_))] = "https://dergipark.org.tr/tr/pub/" + str(h_)
                        break
    return _DP_PROFIL.get(tr_kucuk(ad_), "")


_AVESIS_PROFIL = None


def avesis_profil_adresi(ad_: str) -> str:
    """AVESİS toplamasında bulunan profil adresi (yoksa boş)."""
    global _AVESIS_PROFIL
    if _AVESIS_PROFIL is None:
        _AVESIS_PROFIL = {}
        dosya = ROOT / "data" / "avesis" / "yayinlar.json"
        if dosya.exists():
            try:
                for k_, v_ in json.loads(dosya.read_text(encoding="utf-8")).items():
                    if isinstance(v_, dict) and str(v_.get("profil") or "").startswith("http"):
                        _AVESIS_PROFIL[k_] = v_["profil"]
            except Exception:  # noqa: BLE001
                pass
    return _AVESIS_PROFIL.get(ad_, "")


# Altın sarısı ay ve yıldız (bant zemini lacivert olduğundan hilal, iç daireyi zemin rengiyle çizerek elde edilir)
KV_BAYRAK = ('<svg viewBox="10 15 36 30" aria-hidden="true"><circle cx="25" cy="30" r="13" fill="#d9b25c"/>'
             '<circle cx="29.5" cy="30" r="10.4" style="fill:var(--accent)"/>'
             '<polygon fill="#d9b25c" points="38,23.8 39.5,28 43.9,28.1 40.4,30.8 41.6,35 38,32.5 34.4,35 35.6,30.8 32.1,28.1 36.5,28"/></svg>')


def render_akademisyen(s: str, items=None) -> str:
    v = akademi_verisi()[s]
    p = v["p"]
    emekli = ' <span class="emekli">Emekli</span>' if p.get("durum") == "emekli" else ""
    kurum = " · ".join(e(x) for x in [p.get("unvan"), p.get("universite"), p.get("fakulte")] if x)
    baglar = []
    if p.get("yok"):
        baglar.append(kv_ikon2("yok", YOK_PROFIL + str(p["yok"])))
    if v["orcid"]:
        baglar.append(kv_ikon2("orcid", "https://orcid.org/" + str(v["orcid"]), "ORCID " + str(v["orcid"])))
    av_ = avesis_profil_adresi(p["ad"])
    if av_:
        baglar.append(kv_ikon2("avesis", av_))
    dp_ = dergipark_profil_adresi(p["ad"])
    if dp_:
        baglar.append(kv_ikon2("dergipark", dp_))
    for b_ in p.get("baglantilar") or []:
        baglar.append(kv_ikon2(b_.get("tur", "web"), b_["url"], b_.get("etiket", "")))
    ana = [(b, n) for b, n in v["baslik"].items() if not FIS[("baslik", b)].get("ust_baslik")]
    alt = [(b, n) for b, n in v["baslik"].items() if FIS[("baslik", b)].get("ust_baslik")]
    sira = lambda x: (-x[1], FIS[("baslik", x[0])].get("sira", 99))
    konular = "".join(f'<li><a href="{fis_url("baslik", b)}">{e(FIS[("baslik", b)]["ad"])}</a> <span class="say">{n}</span></li>'
                      for b, n in sorted(ana, key=sira) + sorted(alt, key=sira))
    ogeler = []
    for k in v["kitaplar"]:
        h = FIS[("eser", k)]
        # kişi sayfasında eser fişine değil, varsa eserin kendi adresine (DOI, yayınevi, açık erişim) gidilir
        hedef = eser_baglantisi(h)
        ad_html = (f'<a class="eser-ad dis" href="{e(hedef)}" rel="noopener" target="_blank">{e(h["baslik"])}</a>' if hedef
                   else f'<span class="eser-ad">{e(h["baslik"])}</span>')
        yazar = ", ".join(akademisyen_bag(str(y)) if slugify(str(y)) != s else e(y) for y in liste(h.get("yazar")))
        konu = ", ".join(bag("baslik", b) for b in liste(h.get("basliklar")) if ("baslik", b) in FIS and not FIS[("baslik", b)].get("ust_baslik"))
        ogeler.append({"grup": "df", "tur": h.get("eser_turu", "kitap"), "yil": str(h.get("yil") or ""), "ad": h["baslik"],
                       "kaynak": "fis", "kunye": str(h.get("yayin") or ""),
                       "html": ad_html + f'<span class="eser-bilgi">{yazar + " · " if yazar else ""}{e(h.get("yayin") or h.get("yil") or "")}'
                               + (f'<span class="eser-konu"> · {konu}</span>' if konu else "") + '</span>'})
    for m in v["makaleler"]:
        yazar = ", ".join(akademisyen_bag(y) if slugify(y) != s else e(y) for y in m["yazarlar"])
        dergi = f'<i class="dergi-ad">{e(m["dergi"])}</i>' + (f", {e(m['cilt_sayi'])}" if m["cilt_sayi"] else "")
        konu = ", ".join(bag("baslik", b) for b in (m["konular"] or m["ilgili"]) if ("baslik", b) in FIS and not FIS[("baslik", b)].get("ust_baslik"))
        ogeler.append({"grup": "df", "tur": DP_YAYIN_TUR.get(m["tur"], "makale"), "yil": m["yil"], "ad": m["baslik"],
                       "kaynak": {None: "dergipark", "dergipark-akademisyen": "dergipark"}.get(m.get("kaynak"), m.get("kaynak")),
                       "kunye": m["dergi"],
                       "html": eser_adi(m["baglanti"], m["baslik"]) +
                               f'<span class="eser-bilgi">{yazar} · {dergi}, {e(m["yil"])}'
                               + (f'<span class="eser-konu"> · {konu}</span>' if konu else "") + '</span>'})
    ogeler = basim_birlestir(ogeler + diger_yayin_ogeleri(v))
    yan = []
    bulut = kisi_bulutu(ogeler, v["makaleler"])
    if bulut:
        yan.append(bulut)
    harita_ = kisi_haritalari(v, s, ogeler)
    yil_, _, kav_ = harita_.partition("<h2>Kavram tarihi</h2>")  # yan sütun sırası: bulut, yıllar, ilişki ağı, kavram tarihi
    kav_ = "<h2>Kavram tarihi</h2>" + kav_ if kav_ else ""
    yan.append(yil_)
    if konular:
        yan.append(f'<h2>Çalıştığı başlıklar</h2><ul class="calisan-liste">{konular}</ul>')
    tarih = dp_tarama_tarihi()
    metin = yayin_paneli(ogeler, s, kisi_tezleri(s), p.get("ad") or v.get("ad") or "") or '<p class="giris">DergiPark taramasında, ORCID kaydında, AVESİS\'te ve YÖK Akademik\'te bu kişiye bağlanabilen bir yayın bulunamadı.</p>'
    # Bütün akademisyen sayfaları aynı düzendedir: listedeki tanitim ve hakkinda alanları gösterilmez (31 Aralık 2026)
    if items is not None and f"kisi-tr/{s}" in {d["id"] for d in ag_tam(items)["dugumler"]}:
        # yan sütunda en sade haliyle: süzgeç, arama ve açıklama yok; adlar üzerine gelince görünür, düğüme basınca sayfası açılır
        veri_ = json.dumps(ag_alt_veri(ag_tam(items), s, "kisi-tr"), ensure_ascii=False).replace("</", "<\\/")
        yan.insert(len(yan) - (1 if konular else 0),
                   '<h2>İlişki ağı</h2><div class="ag-kap ag-sade-kap"><div id="ag" class="ag-tuval" data-sade></div></div>'
                   f'<script id="ag-veri" type="application/json">{veri_}</script>'
                   f'<script src="{SITE_URL}/static/js/d3-7.9.0.min.js"></script>'
                   f'<script src="{SITE_URL}/static/js/ag.js?v={surum("static/js/ag.js")}"></script>')
    if kav_:
        yan.insert(len(yan) - (1 if konular else 0), kav_)
    if bulut or harita_:  # etkileşim betiği, haritaların hepsinden sonra gelir
        yan.insert(0, '<script>var KISI_T=' + json.dumps([tr_kucuk(o["ad"]) for o in ogeler], ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + ';</script>')
        yan.insert(len(yan) - (1 if konular else 0), '<script>' + KISI_ETKI_JS + '</script>')
    body = f"""
<div class="by by-ak">
  <article class="by-kagit akademi-metin">
    <p class="yol"><a href="{SITE_URL}/kisiler/">Akademisyenler</a></p>
    <h1>{e(p["ad"])}</h1>
    <div class="by-alt ak-alt"><span>{kurum}{emekli}</span>{f'<span class="ak-bag">{"".join(baglar)}</span>' if baglar else ''}</div>
{metin}
  </article>
  <aside class="yan">{"".join(yan)}</aside>
</div>
<p class="aciklama-kisa akademi-not">{"Listeye elle eklenmiştir. Unvan ve kurum bilgisi " + e(p.get("kurum_kaynagi") or "kamuya açık kaynaklara") + " göre, makaleler ve başlıklar" if p.get("elle") else "Unvan ve kurum bilgisi YÖK Akademik kaydına, makaleler ve başlıklar"} DergiPark taramasına{" (" + tr_date(tarih) + ")" if tarih else ""}, ORCID kaydındaki DOI'li yayınlara ve AVESİS ya da YÖK Akademik sayfasına göredir. Çalışmaların konuları anahtar kelimelerine göre atanmıştır; AVESİS ve YÖK'ten gelen yayınlardan anahtar kelimesine ulaşılamayanlarınki adlarına bakılarak elle verilmiştir.{" ORCID numarası " + v["orcid_kaynak"] + " alınmıştır." if v["orcid"] and not p.get("elle") else ""}{" " + e(p["yayin_kaynagi"]) if p.get("yayin_kaynagi") else ""} {DUZELTME_NOTU}</p>"""
    desc = f'{p["ad"]}, {p.get("unvan", "")}, {p.get("universite", "")}. Din felsefesi alanındaki makaleleri ve çalıştığı konular.'
    kisi = {"@type": "Person", "name": p["ad"], "url": akademi_url(s)}
    if p.get("unvan"):
        kisi["honorificPrefix"] = p["unvan"]
    if p.get("universite"):
        kisi["affiliation"] = {"@type": "CollegeOrUniversity", "name": p["universite"]}
    ayni = ([f"{YOK_PROFIL}{p['yok']}"] if p.get("yok") else []) + ([f"https://orcid.org/{v['orcid']}"] if v["orcid"] else [])
    if ayni:
        kisi["sameAs"] = ayni
    konular = [FIS[("baslik", b)]["ad"] for b in v["baslik"] if not FIS[("baslik", b)].get("ust_baslik")]
    if konular:
        kisi["knowsAbout"] = konular
    jl = {"@type": "ProfilePage", "url": akademi_url(s), "inLanguage": "tr", "mainEntity": kisi}
    # Akademisyen sayfaları arama motorlarına kapalıdır: genel aramalarda sitenin yerine tek tek kişilerin sayfaları
    # çıkmasın, yaşayan kişiler hakkında otomatik derlenmiş sayfalar aramalarda öne geçmesin. Sayfalar site içinde açıktır.
    alt = re.search(r'<p class="aciklama-kisa akademi-not">(.*?)</p>', body, re.S)
    if alt and "<!--ALTNOT-->" in body:
        body = body.replace(alt.group(0), "").replace("<!--ALTNOT-->", '<p class="aciklama-kisa">' + alt.group(1) + "</p>")
    else:
        body = body.replace("<!--ALTNOT-->", "")
    return page(f'{p["ad"]} · Din Felsefesi Akademisyeni', body, "kisiler", desc=desc, canonical=akademi_url(s), jsonld=jl, dizinleme=AKADEMI_ACIK)


# ---------------------------------------------------------------- ilişki ağı

AG_TURLER = [("baslik", "Başlık", "#23446e"), ("terim", "Kavram", "#c9a14a"), ("kisi", "Kişi", "#3f6b4f"),
             ("eser", "Eser", "#7a4a6b"), ("makale", "Makale tanıtımı", "#7b8794")]


def kisa_aciklama(t, h) -> str:
    metin = h.get("kisa_tanim") or h.get("ozet") or h.get("kisa_tanitim") or ""
    if t == "eser":
        yazar = ", ".join(ad("kisi", FIS[("kisi", y)]) if ("kisi", y) in FIS else str(y) for y in liste(h.get("yazar")))
        metin = " · ".join(x for x in [yazar, str(h.get("yil") or ""), str(h.get("yayin") or "")] if x)
    return re.sub(r"[*_`]", "", re.sub(r"\s+", " ", str(metin))).strip()


def ag_verisi(items) -> dict:
    dugumler, baglar = [], set()
    tur_ad = {k: a for k, a, _ in AG_TURLER}
    for (t, k), h in FIS.items():
        if h.get("kisa"):  # yalnızca kısa tanımı olan kavramlar ağa girmez (çoğu genel bir kelimedir, ağı kalabalıklaştırır)
            continue
        dugum_ = {"id": f"{t}/{k}", "ad": ad(t, h), "tur": t, "turAd": tur_ad[t],
                  "url": fis_url(t, k), "aciklama": kisa_aciklama(t, h)}
        if t == "eser":  # eserin ayrı sayfası yok: düğüm eserin kendi adresine gider, adresi yoksa bağlantısız kalır
            dugum_["url"] = eser_baglantisi(h)
            dugum_["dis"] = bool(dugum_["url"])
        dugumler.append(dugum_)
        for alan, hedef in ALAN_TUR.items():
            for d in liste(h.get(alan)):
                if (hedef, d) in FIS and (hedef, d) != (t, k) and not FIS[(hedef, d)].get("kisa"):
                    baglar.add(tuple(sorted([f"{t}/{k}", f"{hedef}/{d}"])))
    # Makale tanıtımları: etiketi bir fişin adıyla (kişilerde soyadıyla) aynı olanlara bağlanır
    adlar = {}
    for (t, k), h in FIS.items():
        if h.get("kisa"):
            continue
        adlar.setdefault(tr_kucuk(ad(t, h)), set()).add(f"{t}/{k}")
        if t == "kisi":
            adlar.setdefault(tr_kucuk(ad(t, h).split()[-1]), set()).add(f"{t}/{k}")
    for m in items:
        hedefler = {x for etk in m.get("tags", []) for x in adlar.get(tr_kucuk(etk), set())}
        if not hedefler:
            continue
        mid = f"makale/{m['slug']}"
        # makale tanıtımları ağda eser olarak sayılır (süzgeçte ayrı bir düğme açmaz)
        dugumler.append({"id": mid, "ad": m["title_tr"], "tur": "eser", "turAd": tur_ad["makale"], "tanitim": True,
                         "url": entry_url(m), "aciklama": m.get("lead", "")})
        baglar |= {(mid, x) for x in hedefler}
    for d in dugumler:
        if d["tur"] == "kisi":
            d["suz"] = "kisi"
    tr_dugum, tr_bag = ag_turkiye_akademisi()
    # fişi olan Türkiye akademisi üyeleri tek düğümde birleşir (fişin bağlantısı ve makale listesi birlikte)
    var = {d["id"]: d for d in dugumler}
    for d in tr_dugum:
        if d["id"] in var:
            var[d["id"]].update({k: v for k, v in d.items() if k in ("makaleler", "tumu")})
        else:
            dugumler.append(d)
    return {"turler": [{"kod": k, "ad": a, "renk": r} for k, a, r in AG_TURLER],
            "dugumler": dugumler, "baglar": [list(b) for b in sorted(baglar)] + tr_bag}


def ag_kisi_kimligi(p) -> str:
    """Listedeki kişinin ağdaki düğüm kimliği: kişi fişi varsa fişin düğümü, yoksa akademisyen düğümü."""
    if p.get("kimlik") and ("kisi", p["kimlik"]) in FIS:
        return f"kisi/{p['kimlik']}"
    return f"kisi-tr/{slugify(p['ad'])}"


def ag_turkiye_akademisi() -> tuple[list, list]:
    """DergiPark'taki Türkçe makaleler eser düğümü olarak ağa girer. Her makale konu başlıklarına,
    Türkiye akademisi listesindeki yazarlarına ve başlığında adı geçen düşünür fişlerine bağlanır."""
    dosya = CONTENT / "turkiye_akademisi.yaml"
    if not dosya.exists() or not dp_veri():
        return [], []
    kisiler = (yaml.safe_load(dosya.read_text(encoding="utf-8")) or {}).get("kisiler") or []
    liste_ = {ad_anahtari(p["ad"]): p for p in kisiler}
    # makale başlığında aranacak düşünür adları (tam ad ya da başka fişte bulunmayan soyadı)
    soyad_say = {}
    for (t, k), h in FIS.items():
        if t == "kisi":
            soyad_say[ad(t, h).split()[-1]] = soyad_say.get(ad(t, h).split()[-1], 0) + 1
    dusunur = []
    for (t, k), h in FIS.items():
        if t == "kisi" and h.get("kapsam", "uluslararasi") == "uluslararasi":
            adlar = [ad(t, h)] + ([ad(t, h).split()[-1]] if soyad_say[ad(t, h).split()[-1]] == 1 else [])
            desen = re.compile("|".join(f"(?<![{HARF}]){re.escape(a)}(?![{HARF}])" for a in adlar))
            dusunur.append((f"kisi/{k}", desen))
    # terim fişleri: adı makalenin anahtar kelimelerinde ya da başlığında (ekleriyle) geçerse bağlanır
    terimler = [(f"terim/{k}", re.compile(f"(?<![{HARF}]){re.escape(tr_kucuk(ad(t, h)))}[{HARF}]*(?![{HARF}])"))
                for (t, k), h in FIS.items() if t == "terim" and not h.get("kisa")]
    makaleler, dp_dugum, baglar, dolayli = {}, [], [], {}
    for m in dp_veri():
        mid = f"dp/{m['id']}"
        uyeler = [ad_anahtari(y) for y in m["yazarlar"] if ad_anahtari(y) in liste_]
        kenar = [f"baslik/{b}" for b in (m["konular"] or m["ilgili"]) if ("baslik", b) in FIS]
        kenar += [ag_kisi_kimligi(liste_[a]) for a in uyeler]
        kenar += [did for did, desen in dusunur if desen.search(m["baslik"])]
        metin = tr_kucuk(m["baslik"] + " | " + " | ".join(m["kelimeler"]))
        kenar += [tid for tid, desen in terimler if desen.search(metin)]
        for a in uyeler:
            makaleler.setdefault(a, []).append(m)
            # makaleler gizlendiğinde kişinin hangi başlık ve terimlerle çalıştığı dolaylı bağlarla görünür
            for x in dict.fromkeys(kenar):
                if x.startswith(("baslik/", "terim/")):
                    anahtar = (ag_kisi_kimligi(liste_[a]), x)
                    dolayli[anahtar] = dolayli.get(anahtar, 0) + 1
        if not kenar:
            continue
        tur = DP_TUR_ESER[m["tur"]]
        dp_dugum.append({"id": mid, "ad": m["baslik"], "tur": "eser", "turAd": DP_TUR_AD.get(m["tur"], "Makale") + ({"orcid": " (ORCID)", "avesis": " (AVESİS)", "kisisel": " (kişisel site)"}.get(m.get("kaynak"), "") if kaynak_isareti(m) else ""),
                         "url": m["baglanti"], "dis": True, "kucuk": True,
                         "aciklama": " · ".join(x for x in [", ".join(m["yazarlar"]), m["dergi"], m["yil"]] if x)})
        baglar += [[mid, x] for x in dict.fromkeys(kenar)]
    # fişi olan kitaplar: yazar alanında listedeki bir kişinin adı geçiyorsa kişiye bağlanır
    for (t, k), h in FIS.items():
        if t != "eser":
            continue
        for y in liste(h.get("yazar")):
            a = ad_anahtari(str(y))
            if a in liste_ and ("kisi", y) not in FIS:
                kid = ag_kisi_kimligi(liste_[a])
                makaleler.setdefault(a, [])
                baglar.append([f"eser/{k}", kid])
                for b in liste(h.get("basliklar")):
                    if ("baslik", b) in FIS:
                        dolayli[(kid, f"baslik/{b}")] = dolayli.get((kid, f"baslik/{b}"), 0) + 1
    dugumler = []
    for a, ms in makaleler.items():
        p = liste_[a]
        aciklama = " · ".join(x for x in [p.get("unvan", ""), p.get("universite", "")] if x)
        dugumler.append({
            "id": ag_kisi_kimligi(p), "ad": p["ad"], "tur": "kisi", "turAd": "Kişi",
            "suz": "kisi-tr", "url": akademi_url(slugify(p['ad'])), "aciklama": aciklama,
            "tumu": f"{SITE_URL}/eserler/?ara={quote(tr_kucuk(p['ad']))}",
            "makaleler": [{"b": m["baslik"], "y": m["yil"], "u": m["baglanti"]} for m in ms]})
    baglar += [[a, b, n, "d"] for (a, b), n in dolayli.items()]
    return dugumler + dp_dugum, baglar


def kisalt_metin(t: str, n: int = 230) -> str:
    t = re.sub(r"[*_`#]", "", re.sub(r"\s+", " ", t or "")).strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


def onizleme_verisi(items) -> dict:
    from urllib.parse import urlparse
    v = {}
    for (t, k), h in FIS.items():
        if t == "eser":
            continue  # eserlerin ayrı sayfası yok, önizleme kartı gerekmez
        elif t == "terim":
            alt, metin = h.get("ingilizce", ""), h.get("kisa_tanim", "")
        elif t == "kisi":
            alt, metin = str(h.get("donem") or ""), h.get("kisa_tanitim", "")
        else:
            alt, metin = "", h.get("ozet", "")
        v[urlparse(fis_url(t, k)).path] = {"t": TUR_AD[t], "ad": ad(t, h), "alt": str(alt), "a": kisalt_metin(metin)}
    for k, d in dusunurler().items():
        if ("kisi", k) not in FIS:
            v[urlparse(fis_url("kisi", k)).path] = {"t": "Düşünür", "ad": d["ad"], "alt": d["donem"],
                                                    "a": "Geçtiği başlıklar: " + ", ".join(FIS[("baslik", b)]["ad"] for b in d["basliklar"]) + "."}
    for m in items:
        v[urlparse(entry_url(m)).path] = {"t": "Makale tanıtımı", "ad": m["title_tr"],
                                          "alt": f'{m.get("authors", "")} · {m.get("journal", "")}', "a": kisalt_metin(m.get("lead", ""))}
    for s_, d in akademi_verisi().items():
        p = d["p"]
        konular = [FIS[("baslik", b)]["ad"] for b, _ in sorted(d["baslik"].items(), key=lambda x: -x[1])
                   if not FIS[("baslik", b)].get("ust_baslik")][:4]
        metin = (f'{len(d["makaleler"])} makale. Çalıştığı başlıklar: {", ".join(konular)}.' if d["makaleler"] and konular
                 else f'{len(d["makaleler"])} makale.' if d["makaleler"] else "")
        v[urlparse(akademi_url(s_)).path] = {"t": "Türkiye akademisi", "ad": p["ad"],
                                             "alt": " · ".join(x for x in [p.get("unvan", ""), p.get("universite", "")] if x), "a": metin}
    return v


def arama_kutusu(hepsi: bool = False) -> str:
    """Arama kutusu: Başlıklar sayfasında yalnız başlıkları, ana sayfada (hepsi) bütün siteyi arar."""
    veri, etiket, ipucu = (("arama-hepsi", "Sitede ara", "Başlık, kavram, kişi, eser ya da tez ara") if hepsi
                           else ("arama", "Başlıklarda ara", "Başlık, konu ya da kavram ara"))
    ek = f' data-hepsi="{SITE_URL}/eserler/" data-tezler="{SITE_URL}/tezler/"' if hepsi else ""
    return (f'<form id="site-ara" role="search" action="{SITE_URL}/{"eserler" if hepsi else "basliklar"}/" method="get" '
            f'data-veri="{SITE_URL}/api/{veri}.json?v={bugun()}"{ek}>'
            '<svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="8.5" cy="8.5" r="5.5"/><path d="M12.8 12.8 17.5 17.5"/></svg>'
            f'<input type="search" name="ara" aria-label="{etiket}" aria-expanded="false" aria-controls="site-ara-sonuc" '
            f'placeholder="{ipucu}" autocomplete="off"><div id="site-ara-sonuc" hidden></div></form>'
            f'<script src="{SITE_URL}/static/js/arama.js?v={surum("static/js/arama.js")}" defer></script>')


def arama_verisi(hepsi: bool = False) -> list:
    """Arama kutularının satırları: [tür, ad, alt yazı, adres, ek arama sözü]. Başlıklar sayfasındaki kutu yalnız başlıkları,
    İçindekiler maddelerini ve kavramları, ana sayfadaki (hepsi) kişileri ve eserleri de arar (31 Aralık 2026).
    Kendi sayfası olmayan kavram ve düşünür, geçtiği başlığa bağlanır; aynı ad bir kez yazılır."""
    satirlar, gorulen = [], set()

    def ekle(tur, ad_, alt="", adres="", ek="") -> None:
        ad_ = re.sub(r"[*_]", "", str(ad_)).strip()
        anahtar = (tur, ara_norm(ad_), adres if tur == "i" else "")
        if anahtar not in gorulen:
            gorulen.add(anahtar)
            satirlar.append([tur, dizgi_tirnaklari(ad_), dizgi_tirnaklari(str(alt)), adres, ek])

    basliklar = sorted((k for t, k in FIS if t == "baslik"), key=lambda k: tr_anahtar(FIS[("baslik", k)]["ad"]))
    for k in basliklar:
        h = FIS[("baslik", k)]
        ekle("b", h["ad"], "", fis_url("baslik", k), h.get("ingilizce") or "")
    for (t, k), h in FIS.items():
        if t == "terim":
            ing = h.get("ingilizce") or ""
            ekle("k", h["terim"], ing, fis_url(t, k), " ".join([ing, *(str(x) for x in liste(h.get("diger_karsiliklar")))]))
    for k in basliklar:
        h, url = FIS[("baslik", k)], fis_url("baslik", k)
        bolumler = {b.strip() for b in re.findall(r"^## (.+)$", h["_govde"], re.M)}
        for x in liste(h.get("icindekiler")):
            ust, altlar = next(iter(x.items())) if isinstance(x, dict) else (x, [])
            for m in [ust, *liste(altlar)]:
                if ("baslik", m) not in FIS:
                    ekle("i", m, h["ad"], url + "#" + (slugify(m.replace("*", "")) if m in bolumler else "icindekiler"))
        for x in liste(h.get("temel_terimler")):
            if ("terim", x) not in FIS and ("baslik", slugify(str(x))) not in FIS:
                ekle("k", x, h["ad"], url)
    if hepsi:
        for k, v in dusunurler().items():
            ekle("p", v["ad"], v["donem"], fis_url("kisi", k))
        for s_, d in akademi_verisi().items():
            p = d["p"]
            ekle("p", p["ad"], " · ".join(x for x in [p.get("unvan", ""), p.get("universite", "")] if x), akademi_url(s_))
        satirlar += [["e", dizgi_tirnaklari(o["ad"]), " · ".join(x for x in [o["yazar"], o["yil"]] if x), "", ""] for o in eser_ogeleri_()]
        if TEZ_DOSYA.exists():
            satirlar += [["t", dizgi_tirnaklari(baslik_standart(t["ad"]))," · ".join(x for x in [t.get("tur") or "", str(t.get("yil") or "")] if x), "", ""]
                         for t in json.loads(TEZ_DOSYA.read_text(encoding="utf-8"))]
    return satirlar


_AG = None


def ag_tam(items) -> dict:
    global _AG
    if _AG is None:
        _AG = ag_verisi(items)
    return _AG


def ag_alt_veri(v: dict, k: str, tur_: str = "baslik") -> dict:
    """Bir başlığın ya da terimin ağı: kendisi (başlıkta alt başlıklarıyla), ona doğrudan bağlı fişler ve eserler
    (makaleler dahil), bu eserleri yazan Türkiye akademisyenleri. Komşu başlıklar kenarda görünür, onlardan öteye geçilmez."""
    merkez = {f"{tur_}/{k}"}
    bekleyen = [k] if tur_ == "baslik" else []
    while bekleyen:
        for a in liste(FIS[("baslik", bekleyen.pop())].get("alt_basliklar")):
            if ("baslik", a) in FIS and f"baslik/{a}" not in merkez:
                merkez.add(f"baslik/{a}")
                bekleyen.append(a)
    komsu = {}
    for b in v["baglar"]:
        if len(b) > 3:  # dolaylı bağlar seçimde kullanılmaz
            continue
        komsu.setdefault(b[0], set()).add(b[1])
        komsu.setdefault(b[1], set()).add(b[0])
    tur = {d["id"]: d for d in v["dugumler"]}
    secili = set(merkez)
    for m in merkez:
        secili |= komsu.get(m, set())
    # eserlerin yazarları (Türkiye akademisi) ve fişi olan düşünürler de ağa girer; kişi ağında eserlerin
    # bağlı olduğu başlık, terim ve ortak yazarlar da alınır (kişinin çalışma haritası)
    for x in list(secili):
        if tur.get(x, {}).get("tur") == "eser":
            secili |= {y for y in komsu.get(x, set()) if tur_ in ("kisi", "kisi-tr") or tur.get(y, {}).get("tur") == "kisi"}
    dugumler = [dict(tur[x], merkez=True) if x in merkez else tur[x] for x in secili if x in tur]
    baglar = [b for b in v["baglar"] if b[0] in secili and b[1] in secili
              and not (b[0] not in merkez and b[1] not in merkez and tur.get(b[0], {}).get("tur") == "baslik"
                       and tur.get(b[1], {}).get("tur") == "baslik")]
    return {"turler": v["turler"], "dugumler": dugumler, "baglar": baglar, "alt": True}


def ag_araci(v: dict, ek_say: dict | None = None) -> str:
    cogul = {"baslik": "Başlıklar", "terim": "Kavramlar", "kisi": "Kişiler", "eser": "Eserler", "makale": "Makale tanıtımları"}
    say = {k: sum(1 for d in v["dugumler"] if d["tur"] == k) + (ek_say or {}).get(k, 0) for k, _, _ in AG_TURLER}
    dugmeler = "".join(f'<button type="button" data-tur="{k}" aria-pressed="true"><span class="nokta" style="--renk:{r}"></span>{e(cogul.get(k, a))} <span class="say">{say[k]}</span></button>'
                       for k, a, r in AG_TURLER if say[k])
    veri = json.dumps(v, ensure_ascii=False).replace("</", "<\\/")
    return f"""<div class="ag-arac">
  <div class="tur-secici ag-tur" role="group" aria-label="Gösterilecek türler">{dugmeler}</div>
  <label class="k-ara"><span>Ara</span><input type="search" id="ag-ara" placeholder="Bir ad yazın" autocomplete="off"></label>
  <button type="button" class="ag-sifirla" id="ag-sifirla">Görünümü sıfırla</button>
</div>
<div class="ag-kap">
  <div id="ag" class="ag-tuval"></div>
  <aside id="ag-panel" class="ag-panel" hidden></aside>
  <p class="ag-ipucu">Yakınlaştırmak için fare tekerleğini, kaydırmak için sürüklemeyi kullanabilirsiniz.</p>
</div>
<script id="ag-veri" type="application/json">{veri}</script>
<script src="{SITE_URL}/static/js/d3-7.9.0.min.js"></script>
<script src="{SITE_URL}/static/js/ag.js?v={surum('static/js/ag.js')}"></script>"""


def baslik_ag_listesi(haric: str = "") -> str:
    ogeler = []
    for kad, ks in kumeli_basliklar():
        for k in ks:
            for x in [k] + sorted(COCUK.get(k, []), key=lambda c: FIS[("baslik", c)].get("sira", 99)):
                if x != haric:
                    ogeler.append(f'<a href="{SITE_URL}/ag/{x}/">{e(FIS[("baslik", x)]["ad"])}</a>')
    return '<p class="ag-basliklar"><span>Başlıkların ağları:</span> ' + " · ".join(ogeler) + "</p>"


def render_ag(items) -> str:
    # makaleler (küçük noktalar) ayrı dosyaya yazılır ve "Eserler" düğmesiyle istenince yüklenir
    v = ag_tam(items)
    agir = {d["id"] for d in v["dugumler"] if d.get("kucuk")}
    hafif = {"turler": v["turler"], "dugumler": [d for d in v["dugumler"] if d["id"] not in agir],
             "baglar": [b for b in v["baglar"] if b[0] not in agir and b[1] not in agir], "ek": f"{SITE_URL}/ag/eserler.json"}
    ek = {"dugumler": [d for d in v["dugumler"] if d["id"] in agir],
          "baglar": [b for b in v["baglar"] if b[0] in agir or b[1] in agir]}
    (OUT / "ag").mkdir(parents=True, exist_ok=True)
    (OUT / "ag" / "eserler.json").write_text(json.dumps(ek, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    body = f"""{harita_ust("ag", "İlişki ağı")}
<details class="acik-not"><summary>Açıklamayı oku</summary><p class="aciklama-kisa">Başlıklar, kavramlar, kişiler ve eserler arasındaki bağlantılar. Noktanın büyüklüğü bağlantı sayısını gösterir; üzerine gelindiğinde komşuları belirginleşir, tıklandığında ayrıntıları açılır. Eserler (küçük noktalar) konu başlıklarına, kavramlara, yazarlarına ve başlığında adı geçen düşünürlere bağlanır. Sayfa hızlı açılsın diye eserler ve kavramlar kapalı gelir; düğmelerine basılarak açılırlar.</p></details>
{ag_araci(hafif, {"eser": len(agir)})}
{baslik_ag_listesi()}
{terim_ag_listesi()}"""
    return page(f"İlişki ağı · {SITE_NAME}", kagit(body, "by-genis"), "ag", canonical=f"{SITE_URL}/ag/")


def terim_ag_listesi(haric: str = "") -> str:
    ogeler = [f'<a href="{SITE_URL}/ag/{KLASOR["terim"]}/{k}/">{e(ad("terim", h))}</a>'
              for (t, k), h in sorted(FIS.items(), key=lambda x: tr_anahtar(ad(x[0][0], x[1]))) if t == "terim" and k != haric and not h.get("kisa")]
    return '<p class="ag-basliklar"><span>Kavramların ağları:</span> ' + " · ".join(ogeler) + "</p>" if ogeler else ""


def ag_adresi(tur_, k) -> str:
    if tur_ == "baslik":
        return f"{SITE_URL}/ag/{k}/"
    if tur_ == "kisi-tr":
        return f"{SITE_URL}/ag/kisiler/akademi/{k}/"
    return f"{SITE_URL}/ag/{KLASOR[tur_]}/{k}/"


def render_alt_ag(items, tur_, k) -> str:
    if tur_ == "kisi-tr":
        ad_, url_ = akademi_verisi()[k]["p"]["ad"], akademi_url(k)
    else:
        h = FIS[(tur_, k)]
        ad_, url_ = ad(tur_, h), fis_url(tur_, k)
    v = ag_alt_veri(ag_tam(items), k, tur_)
    liste_ = ""
    if tur_ == "baslik":
        aciklama = (f'Bu başlığa{" ve alt başlıklarına" if liste(h.get("alt_basliklar")) else ""} bağlı kavramlar, kişiler, eserler ve makaleler '
                    'ile bu çalışmaları yazan Türkiye akademisyenleri. Komşu başlıklar kenarda görünür.')
        liste_, tanim = baslik_ag_listesi(k), "başlığına"
    elif tur_ == "terim":
        aciklama = ('Bu kavramın geçtiği başlıklar, ilgili kavramlar, kişiler ve eserler ile adında ya da anahtar kelimelerinde '
                    'kavram geçen makaleler ve bunları yazan Türkiye akademisyenleri.')
        liste_, tanim = terim_ag_listesi(k), "kavramına"
    else:
        aciklama = ('Kişinin sitedeki eserleri ve makaleleri, bunların bağlı olduğu başlık ve kavramlar, başlıklarında adı geçen düşünürler '
                    've ortak yazarlar.')
        tanim = "kişisine"
    odak = f"kisi-tr/{k}" if tur_ == "kisi-tr" else f"{tur_}/{k}"
    body = f"""<p class="yol"><a href="{SITE_URL}/ag/">İlişki ağı</a> › <a href="{url_}">{e(ad_)}</a></p>
<h1>{e(ad_)} · İlişki ağı</h1>
<p class="aciklama-kisa">{aciklama} Bütün alanın ağı için <a href="{SITE_URL}/ag/?odak={odak}">genel ağa</a> bakılabilir.</p>
{ag_araci(v)}
{liste_}"""
    return page(f"{ad_} · İlişki ağı · {SITE_NAME}", kagit(body, "by-genis"), "ag", desc=f"{ad_} {tanim} bağlı kavram, kişi ve eserlerin ağı.",
                canonical=ag_adresi(tur_, k), dizinleme=False)  # 30.11.2026: ağ alt sayfaları zayıf içerikli, asıl fiş sayfalarıyla yarışmasın


# ---------------------------------------------------------------- dergiler

DERGI_DIZIN = ROOT / "data" / "dergiler"
DIZIN_ADLARI = [("doaj", "DOAJ"), ("trdizin", "TR Dizin"), ("esci", "ESCI"), ("scopus", "Scopus")]
AY_KISA = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]

DERGI_CSS = """
/* Dergiler sayfası */
.d-arac{display:flex;flex-wrap:wrap;align-items:center;gap:.5rem 1.4rem;margin:0 0 .4rem}
.d-arac .tur-secici,.d-arac .k-ara{margin:0}
.d-arac .tur-secici button{font-family:var(--sans);font-size:.84rem;padding:.25rem .75rem;border-radius:6px}
.d-arac select{font:inherit;font-family:var(--sans);font-size:.88rem;color:var(--ink);background:var(--card);border:1px solid var(--rule);border-radius:6px;padding:.3rem .6rem}
.d-arac label.d-sec{display:flex;align-items:center;gap:.5rem;font-style:italic;font-size:.92rem;color:var(--ink-soft)}
ul.d-liste{list-style:none;margin:0;padding:0;counter-reset:dergi}
ul.d-liste>li{counter-increment:dergi}
.d-ad-satir::before{content:counter(dergi) ".";font-family:var(--sans);font-size:.85rem;font-weight:600;color:var(--gold);min-width:1.5rem;margin-right:.1rem}
.d-sayi-kisa{display:none}
ul.d-liste>li{display:grid;grid-template-columns:minmax(0,1fr) 6.5rem;gap:.35rem 1.5rem;padding:1rem 0;border-bottom:1px solid var(--rule)}
ul.d-liste>li[hidden]{display:none}
.d-ad{font-family:var(--display);font-size:1.22rem;font-weight:500;line-height:1.25;color:var(--ink);text-decoration:none}
.d-ad:hover{color:var(--accent)}
.d-ad-satir{display:flex;flex-wrap:wrap;align-items:baseline;gap:.2rem .1rem}
.d-ad-satir .rozet{margin-left:.3rem}
.rozet.d-var{color:var(--gold);background:color-mix(in srgb,var(--gold-logo) 14%,var(--card));border-color:color-mix(in srgb,var(--gold-logo) 55%,transparent)}
.rozet.d-bilinmez{border-style:dashed}
.d-sahip{font-family:var(--sans);font-size:.84rem;color:var(--ink-soft);margin:.1rem 0 0}
.d-bilgi{display:grid;grid-template-columns:6.2rem minmax(0,1fr);gap:.3rem 1rem;margin:.55rem 0 0;font-family:var(--sans);font-size:.86rem;align-items:baseline}
.d-bilgi dt{font-size:.75rem;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--gold)}
.d-bilgi dd{margin:0;min-width:0;color:var(--ink)}
.d-aylar{display:inline-grid;grid-template-columns:repeat(12,2.15rem);gap:2px;vertical-align:middle;margin-right:.6rem}
.d-aylar span{font-size:.7rem;text-align:center;padding:.08rem 0;background:var(--panel);color:var(--ink-soft);border-radius:2px}
.d-aylar span.on{background:var(--accent);color:#fff;font-weight:600}
.d-aylar.surekli span{background:var(--accent-soft);color:var(--accent-ink)}
.d-durum{display:inline-block;font-size:.75rem;font-weight:600;letter-spacing:.03em;padding:.02rem .5rem;border-radius:999px;margin-right:.45rem}
.d-durum.acik{background:#dfeee4;color:#2f6b4a}
.d-durum.kapali{background:#f6e1df;color:#a3352c}
.d-not{color:var(--ink-soft);font-style:italic}
.d-sayi{text-align:right;font-family:var(--sans)}
.d-sayi b{display:block;font-family:var(--display);font-weight:500;font-size:2rem;line-height:1;color:var(--accent-ink);font-variant-numeric:tabular-nums}
.d-sayi small{display:block;font-size:.75rem;line-height:1.3;color:var(--ink-soft);margin-top:.2rem}
.d-sayi.sifir b{color:var(--rule)}
.d-sayi small.d-hoca{color:var(--gold);margin-top:.25rem}
details.d-makaleler{grid-column:1/-1;font-family:var(--sans);font-size:.86rem}
details.d-makaleler summary{cursor:pointer;color:var(--accent-ink);width:max-content;max-width:100%}
details.d-makaleler ol{list-style:none;margin:.4rem 0 0;padding:0 0 0 .9rem;border-left:2px solid var(--gold-soft);display:grid;gap:.35rem}
details.d-makaleler li{font-family:var(--serif);font-size:.92rem;line-height:1.4}
details.d-makaleler li .yil{font-family:var(--sans);font-size:.78rem;color:var(--gold);margin-right:.4rem;font-variant-numeric:tabular-nums}
details.d-makaleler li a{color:var(--ink);text-decoration:none}
details.d-makaleler li a:hover{color:var(--accent);text-decoration:underline}
details.d-makaleler li .yazar{display:block;font-size:.82rem;font-style:italic;color:var(--ink-soft)}
.d-konular{margin:.35rem 0 0;font-style:italic;color:var(--ink-soft)}
.d-sirala{flex-wrap:wrap;gap:.2rem 1rem}
.d-sirala button{white-space:nowrap}
@media (max-width:640px){
  ul.d-liste>li{grid-template-columns:minmax(0,1fr)}
  .d-sayi{display:none}
  .d-sayi-kisa{display:flex;flex-wrap:wrap;align-items:baseline;gap:.25rem .5rem;margin:.3rem 0 0;font-family:var(--sans);font-size:.86rem;color:var(--ink-soft)}
  .d-sayi-kisa b{font-family:var(--display);font-weight:500;font-size:1.3rem;line-height:1;color:var(--accent-ink)}
  .d-sayi-kisa.sifir b{color:var(--rule)}
  .d-sayi-kisa span::before{content:"· ";color:var(--rule)}
  .d-bilgi{grid-template-columns:minmax(0,1fr)}
  .d-bilgi dt{margin-top:.25rem}
  .d-aylar{grid-template-columns:repeat(12,minmax(0,1fr));display:grid;margin:0 0 .2rem}
}
"""
CSS += DERGI_CSS


def tr_gun(s: str) -> str:
    """'01.02.2027' biçimindeki tarihi '1 Şubat 2027' yapar."""
    m = re.fullmatch(r"(\d\d)\.(\d\d)\.(\d{4})", s or "")
    return f"{int(m.group(1))} {AYLAR[int(m.group(2)) - 1]} {m.group(3)}" if m else (s or "")


def yayin_aylari(model: str) -> tuple[list, bool]:
    surekli = "sürekli" in tr_kucuk(model or "")
    m = re.search(r"\(([^)]*)\)", model or "")
    aylar = []
    if m:
        for p in m.group(1).split("-"):
            p = tr_kucuk(p.strip())
            for i, a in enumerate(AYLAR):
                if tr_kucuk(a) == p:
                    aylar.append(i)
    return aylar, surekli


def dergi_verisi() -> tuple[list, dict]:
    liste_d = DERGI_DIZIN / "dergiler.yaml"
    if not liste_d.exists():
        return [], {}
    dergiler = yaml.safe_load(liste_d.read_text(encoding="utf-8")) or []
    durum_d = DERGI_DIZIN / "durum.json"
    durum = json.loads(durum_d.read_text(encoding="utf-8")) if durum_d.exists() else {}
    # DergiPark makaleleri: derginin kodu makale adresinden okunur, eski kodlar güncel dergiye bağlanır
    kod_eslesme = {}
    for d in dergiler:
        kod_eslesme[d["kod"]] = d["kod"]
        for o in d.get("onceki_kodlar") or []:
            kod_eslesme[o] = d["kod"]
    id_kod = {}
    for jl in (DP_DIZIN / "din_felsefesi.jsonl", DP_DIZIN / "akademisyen_makaleleri.jsonl"):
        if not jl.exists():
            continue
        for satir_ in jl.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(satir_)
            except ValueError:
                continue
            for b in r.get("baglanti") or []:
                m = re.search(r"dergipark\.org\.tr/\w+/pub/([^/]+)/", b)
                if m:
                    id_kod[r["id"]] = m.group(1)
                    break
    # Tek sayım: anahtar kelimesinde din felsefesi geçen araştırma makaleleri ile Türkiye akademisindeki din felsefesi
    # öğretim elemanlarının (yazarlığı doğrulanmış) bütün araştırma makaleleri. Kapsam dışı sayılanlar, kitap tanıtımları
    # ve çeviriler girmez; aynı makale bir kez sayılır.
    makale, gorulen = {}, set()
    for m in dp_veri():
        if m.get("tur") or m.get("kaynak") not in (None, "dergipark-akademisyen"):
            continue
        kod = kod_eslesme.get(id_kod.get(m["id"], ""))
        if kod and m["id"] not in gorulen:
            gorulen.add(m["id"])
            makale.setdefault(kod, []).append(m)
    for r, x in akademisyen_dp():
        if x.get("durum") == "kapsam-disi" or x.get("tur") or r["id"] in gorulen:
            continue
        kod = kod_eslesme.get(id_kod.get(r["id"], ""))
        if not kod:
            continue
        gorulen.add(r["id"])
        tarih = yayim_tarihi(r["id"]) or ((r.get("tarih") or [""])[0] or "")[:10]
        bag_ = next((b for b in r.get("baglanti") or [] if "dergipark.org.tr" in b), (r.get("baglanti") or [""])[0])
        makale.setdefault(kod, []).append({
            "id": r["id"], "baslik": (r.get("baslik") or {}).get("tr-TR") or next(iter((r.get("baslik") or {}).values()), ""),
            "yazarlar": [yazar_adi(" ".join(reversed([p_.strip() for p_ in y.split(",", 1)]))) for y in r.get("yazarlar") or []],
            "tarih": tarih, "yil": tarih[:4], "baglanti": bag_, "konular": x.get("basliklar") or []})
    return [d | {"_makaleler": makale.get(d["kod"], []), "_hoca": [],
                 "_durum": (durum.get("dergiler") or {}).get(d["kod"], {})}
            for d in dergiler], durum


def dergi_satiri(d: dict, ana_ad: dict, esik: int) -> str:
    du = d["_durum"]
    # Derginin güncel adı DergiPark sayfasından okunur
    if du.get("baslik") and not du.get("yonlendi") and not d.get("ad_elle"):
        d = d | {"ad": du["baslik"], "onceki_adlar": [x for x in d.get("onceki_adlar") or []
                                                      if tr_kucuk(x) != tr_kucuk(du["baslik"])]}
    dizin = dict(d.get("dizin") or {})
    if du.get("dizin") and not d.get("dizin_elle"):
        dizin = {k: du["dizin"].get(k, False) for k, _ in DIZIN_ADLARI}
    rozet_ = "".join(
        f'<span class="rozet{" d-var" if dizin.get(k) else " d-bilinmez" if dizin.get(k) is None else ""}"'
        f'{" title=\"Bilgi alınamadı\"" if dizin.get(k) is None else ""}>{a}{" ?" if dizin.get(k) is None else ""}</span>'
        for k, a in DIZIN_ADLARI if dizin.get(k) is not False)
    model = du.get("yayin_modeli") or d.get("yayin_modeli") or ""
    aylar, surekli = yayin_aylari(model)
    if surekli:
        serit = '<span class="d-aylar surekli" aria-hidden="true">' + "".join(f"<span>{a}</span>" for a in AY_KISA) + "</span>"
    elif aylar:
        serit = '<span class="d-aylar" aria-hidden="true">' + "".join(
            f'<span{" class=\"on\"" if i in aylar else ""}>{a}</span>' for i, a in enumerate(AY_KISA)) + "</span>"
    else:
        serit = ""
    bilgi = []
    if model:
        bilgi.append(("Yayın", f'{serit}<span>{e(model)}</span>'))
    gd = du.get("gonderim") if not d.get("dergipark_disi") else ""
    if gd == "acik":
        bilgi.append(("Gönderim", '<span class="d-durum acik">Açık</span>'
                      + (f'{e(tr_gun(du["gonderim_tarih"]))} tarihinde açıldı' if du.get("gonderim_tarih") else "")))
    elif gd == "kapali":
        ek = (f'{e(tr_gun(du["acilis"]))} tarihinde açılacak' if du.get("acilis")
              else f'{e(tr_gun(du["gonderim_tarih"]))} tarihinde kapandı' if du.get("gonderim_tarih") else "")
        bilgi.append(("Gönderim", f'<span class="d-durum kapali">Kapalı</span>{ek}'))
    if d.get("kabul_donemi"):
        bilgi.append(("Kabul", e(d["kabul_donemi"])))
    s = du.get("sureler") or {}
    if s.get("degerlendirme") or s.get("yayim"):
        parca = [f"değerlendirme {s['degerlendirme']} gün" if s.get("degerlendirme") else "",
                 f"kabulden yayıma {s['yayim']} gün" if s.get("yayim") else ""]
        bilgi.append(("Süre", "Ortalama " + ", ".join(p for p in parca if p)))
    if d.get("ucret"):
        bilgi.append(("Ücret", e(d["ucret"])))
    if d.get("dergipark_disi"):
        bilgi.append(("Not", '<span class="d-not">' + e(d.get("dis_not") or "Dergi DergiPark'tan ayrılıp kendi sitesine taşınmıştır.") + '</span>'))
    if d.get("onceki_adlar"):
        bilgi.append(("Önceki adı", '<span class="d-not">' + e("; ".join(d["onceki_adlar"])) + "</span>"))
    mk = sorted(d["_makaleler"], key=lambda m: (m["tarih"], m["id"]), reverse=True)
    son5 = sum(1 for m in mk if m["yil"].isdigit() and int(m["yil"]) >= esik)
    konu_say = {}
    for m in mk:
        for k in m.get("konular") or []:
            if k in ana_ad:
                konu_say[k] = konu_say.get(k, 0) + 1
    konular = sorted(konu_say.items(), key=lambda x: (-x[1], tr_anahtar(ana_ad[x[0]])))[:4]

    def mak_li(m):
        return (f'<li><span class="yil">{e(m["yil"])}</span><a href="{e(m["baglanti"])}" rel="noopener">{e(m["baslik"])}</a>'
                f'<span class="yazar">{e(", ".join(m["yazarlar"]))}</span></li>')
    makaleler = ""
    if mk:
        satirlar = "".join(mak_li(m) for m in mk)
        konu_html = ('<p class="d-konular">En çok: ' + ", ".join(
            f'<a href="{SITE_URL}/basliklar/{k}/">{e(ana_ad[k])}</a> ({n})' for k, n in konular) + "</p>") if konular else ""
        makaleler = (f'<details class="d-makaleler"><summary>Din felsefesi makaleleri ({len(mk)})</summary>'
                     f'{konu_html}<ol>{satirlar}</ol></details>') + makaleler
    elif konular:
        makaleler = ('<p class="d-konular" style="grid-column:1/-1;font-family:var(--sans);font-size:.86rem">En çok: ' + ", ".join(
            f'<a href="{SITE_URL}/basliklar/{k}/">{e(ana_ad[k])}</a> ({n})' for k, n in konular) + "</p>") + makaleler
    ara = ara_norm(" ".join([d["ad"], d.get("sahip") or "", d["kod"], " ".join(d.get("onceki_adlar") or [])]))
    ad_html = (f'<a class="d-ad" href="{e(d["link"])}" rel="noopener">{e(d["ad"])}</a>' if d.get("link") else f'<span class="d-ad">{e(d["ad"])}</span>')
    data = (f'data-ara="{e(ara)}" data-ad="{e(d["ad"])}" data-df="{len(mk)}" data-son5="{son5}" '
            f'data-dizin=" {" ".join(k for k, _ in DIZIN_ADLARI if dizin.get(k))} " data-gonderim="{gd or ""}" '
            f'data-aylar=" {" ".join(str(i) for i in aylar)}{" surekli" if surekli else ""} " '
            f'data-sure="{s.get("degerlendirme") or ""}"')
    return (f'<li {data}><div><div class="d-ad-satir">{ad_html}{rozet_}</div>'
            + (f'<p class="d-sahip">{e(d["sahip"])}</p>' if d.get("sahip") else "")
            + f'<p class="d-sayi-kisa{" sifir" if not mk else ""}"><b>{len(mk)}</b> din felsefesi makalesi'
            + (f'<span>son beş yılda {son5}</span>' if mk else "") + '</p>'
            + ('<dl class="d-bilgi">' + "".join(f"<dt>{a}</dt><dd>{v}</dd>" for a, v in bilgi) + "</dl>" if bilgi else "")
            + f'</div><div class="d-sayi{" sifir" if not mk else ""}"><b>{len(mk)}</b><small>din felsefesi makalesi</small>'
            + (f"<small>son beş yılda {son5}</small>" if mk else "")
            + f"</div>{makaleler}</li>")


def render_dergiler() -> str:
    dergiler, durum = dergi_verisi()
    esik = YIL - 4
    ana_ad = {k: FIS[("baslik", k)]["ad"] for k in ana_basliklar()}
    satirlar = "".join(dergi_satiri(d, ana_ad, esik) for d in
                       sorted(dergiler, key=lambda d: (-len(d["_makaleler"]), tr_anahtar(d["ad"]))))
    toplam = sum(len(d["_makaleler"]) for d in dergiler)
    tarama = (durum.get("tarama") or "")[:10]
    dizinler = "".join(f'<button type="button" data-dizin="{k}" aria-pressed="false">{a}</button>' for k, a in DIZIN_ADLARI)
    aylar = '<option value="">Fark etmez</option>' + "".join(
        f'<option value="{i}">{a} sayısı olanlar</option>' for i, a in enumerate(AYLAR)) + '<option value="surekli">Sürekli yayın</option>'
    siralama = ('<div class="eser-sirala d-sirala" role="group" aria-label="Sıralama"><span>Sırala</span>'
                + "".join(f'<button type="button" class="sirala" data-alan="{k}" aria-sort="{"descending" if k == "df" else "none"}">{a}'
                          f'<span class="ok" aria-hidden="true"></span></button>'
                          for k, a in [("df", "Makale sayısı"), ("son5", "Son beş yıl"), ("sure", "Değerlendirme süresi"), ("ad", "Ad")])
                + "</div>")
    body = (f'<h1>Din Felsefesi Makalesi Yayımlayan Dergiler</h1>'
            f'<details class="acik-not"><summary>Açıklamayı oku</summary><p class="aciklama-kisa">Türkiye\'de din felsefesi makalesi yayımlayan dergiler. Her derginin dizinleri, yayın ayları, '
            f'makale gönderim durumu ve yayımladığı din felsefesi makaleleri bir arada gösterilir. Gönderim durumu, yayın modeli, ortalama süreler ve dizinler her akşam derginin DergiPark sayfasından okunur'
            f'{" (son okuma " + tr_date(tarama) + ")" if tarama else ""}. Dizin bilgisi derginin kendi beyanıdır. '
            f'Kabul dönemleri dergilerin duyurularından elle derlenmiştir; başvurudan önce derginin sayfasına bakınız. '
            f'Büyük rakam, derginin DergiPark\'ta yayımladığı din felsefesi makalelerini gösterir ({len(dergiler)} dergide toplam {toplam}). '
            f'Anahtar kelimelerinde din felsefesi geçen araştırma makaleleri ile Türkiye\'deki din felsefesi öğretim elemanlarının makaleleri birlikte sayılır. '
            f'Kitap tanıtımı ve çeviriler sayılmaz. '
            f'{DUZELTME_NOTU}</p></details>'
            f'<p class="secim-etiket">Ara ve süz</p>'
            f'<div class="d-arac"><label class="k-ara"><span>Ara</span><input type="search" id="dergi-ara" placeholder="Dergi, kurum ya da eski ad" autocomplete="off"></label>'
            f'<div class="tur-secici d-dizin-sec secim-kutu" role="group" aria-label="Dizin">{dizinler}</div></div>'
            f'<div class="d-arac"><div class="tur-secici d-gonderim-sec secim-kutu" role="group" aria-label="Gönderim">'
            f'<button type="button" data-gonderim="" aria-pressed="true">Bütün dergiler</button>'
            f'<button type="button" data-gonderim="acik" aria-pressed="false">Gönderime açık</button>'
            f'<button type="button" data-gonderim="kapali" aria-pressed="false">Gönderime kapalı</button></div>'
            f'<label class="d-sec">Yayın ayı <select id="dergi-ay">{aylar}</select></label></div>'
            f'<div class="eser-ust"><p class="eser-sayi"><span id="dergi-say"></span></p>{siralama}</div>'
            f'<ul class="d-liste">{satirlar}</ul><p class="giris d-bos" hidden>Seçime uyan dergi bulunamadı. Bir süzgeci kaldırmayı deneyin.</p>')
    gorsel = paylasim_gorseli("dergiler", "dinfelsefesi.com.tr", "Türkiye'de din felsefesi makalesi yayımlayan dergiler",
                              "Dizinler, yayın ayları, gönderim durumu ve makaleler")
    return page("Din Felsefesi Makalesi Yayımlayan Dergiler", kagit(body) + DERGI_JS, "dergiler", canonical=f"{SITE_URL}/dergiler/",
                desc="Türkiye'de din felsefesi makalesi yayımlayan dergiler: dizinler, yayın ayları, gönderim durumu ve yayımlanan makaleler.",
                gorsel=gorsel)


DERGI_JS = """<script>
(function(){
  var ul=document.querySelector('ul.d-liste'), lis=[].slice.call(ul.children);
  var g=document.getElementById('dergi-ara'), ay=document.getElementById('dergi-ay');
  var db=document.querySelectorAll('.d-dizin-sec button'), gb=document.querySelectorAll('.d-gonderim-sec button');
  var sb=document.querySelectorAll('.eser-sirala button');
  var dizin=[], gonderim='', alan='df', yon=-1;
  var kucuk=function(s){return s.replace(/I/g,'ı').replace(/İ/g,'i').toLowerCase().replace(/[âäāàá]/g,'a').replace(/[êēëè]/g,'e').replace(/[îïīìı]/g,'i').replace(/[ôōòö]/g,'o').replace(/[ûūùü]/g,'u').replace(/ş/g,'s').replace(/ğ/g,'g').replace(/ç/g,'c').replace(/[\'`´‘’ʻʼʽʾʿ]/g,'').replace(/[-‐–]/g,' ').replace(/([a-z])\\1+/g,'$1').replace(/\\bibn[iu]l?\\b/g,'ibn').replace(/\\bibnul/g,'ibn ').replace(/\\bibn [iu]\\b/g,'ibn');};
  var kar=function(a,b){return a.localeCompare(b,'tr',{sensitivity:'base'});};
  function uygula(yaz){
    var q=kucuk(g.value.trim()).split(/\\s+/).filter(Boolean), a=ay.value, n=0;
    lis.forEach(function(li){
      var v=q.every(function(p){return li.dataset.ara.indexOf(p)>-1;})
        && dizin.every(function(k){return li.dataset.dizin.indexOf(' '+k+' ')>-1;})
        && (!gonderim||li.dataset.gonderim===gonderim)
        && (!a||li.dataset.aylar.indexOf(' '+a+' ')>-1);
      li.hidden=!v; if(v)n++;
    });
    db.forEach(function(b){b.setAttribute('aria-pressed', dizin.indexOf(b.dataset.dizin)>-1?'true':'false');});
    gb.forEach(function(b){b.setAttribute('aria-pressed', b.dataset.gonderim===gonderim?'true':'false');});
    document.getElementById('dergi-say').textContent=n+' dergi';
    document.querySelector('.d-bos').hidden=n>0;
    if(yaz){
      var p=new URLSearchParams(); if(g.value.trim())p.set('ara',g.value.trim()); if(dizin.length)p.set('dizin',dizin.join(','));
      if(gonderim)p.set('gonderim',gonderim); if(a)p.set('ay',a);
      if(alan!=='df'||yon>0){p.set('sirala',alan); if(yon<0)p.set('yon','azalan');}
      try{history.replaceState(null,'',location.pathname+(p.toString()?'?'+p:''));}catch(_){}
    }
  }
  function sirala(){
    var r=lis.slice();
    r.sort(function(x,y){
      if(alan==='ad') return kar(x.dataset.ad,y.dataset.ad)*yon;
      var bx=x.dataset[alan]==='', by=y.dataset[alan]==='';
      if(bx!==by) return bx?1:-1;  // bilgisi olmayanlar her iki yönde de sona
      return ((+x.dataset[alan]||0)-(+y.dataset[alan]||0))*yon || ((+y.dataset.df)-(+x.dataset.df)) || kar(x.dataset.ad,y.dataset.ad);
    });
    r.forEach(function(x){ul.appendChild(x);});
    sb.forEach(function(b){b.setAttribute('aria-sort', b.dataset.alan===alan ? (yon>0?'ascending':'descending') : 'none');});
  }
  db.forEach(function(b){b.addEventListener('click',function(){
    var i=dizin.indexOf(b.dataset.dizin); if(i>-1)dizin.splice(i,1); else dizin.push(b.dataset.dizin); uygula(true);});});
  gb.forEach(function(b){b.addEventListener('click',function(){gonderim=b.dataset.gonderim; uygula(true);});});
  sb.forEach(function(b){b.addEventListener('click',function(){
    if(alan===b.dataset.alan){yon=-yon;} else {alan=b.dataset.alan; yon=(alan==='ad'||alan==='sure')?1:-1;}
    sirala(); uygula(true);
  });});
  g.addEventListener('input',function(){uygula(true);});
  ay.addEventListener('change',function(){uygula(true);});
  var p=new URLSearchParams(location.search);
  g.value=p.get('ara')||''; dizin=(p.get('dizin')||'').split(',').filter(Boolean); gonderim=p.get('gonderim')||''; ay.value=p.get('ay')||'';
  if(p.get('sirala')){alan=p.get('sirala'); yon=p.get('yon')==='azalan'?-1:1; sirala();}
  uygula(false);
})();
</script>"""


# ---------------------------------------------------------------- ana sayfa ve hakkında

def ilk_paragraf(md: str) -> str:
    for parca in re.split(r"\n\s*\n", md or ""):
        parca = parca.strip()
        if parca and not parca.startswith(("#", "-", "*", ">", "|")):
            return re.sub(r"\s+", " ", parca)
    return ""


def okuma_baslangici() -> str:
    adaylar = [k for (t, k), h in FIS.items() if t == "baslik" and ilk_paragraf(h.get("_govde"))]
    if not adaylar:
        return ""
    k = max(adaylar, key=lambda x: len(FIS[("baslik", x)]["_govde"]))
    h = FIS[("baslik", k)]
    return f"""<aside class="okuma" aria-label="Okumaya başlangıç">
  <p class="ust-etiket">Okumaya buradan başlayabilirsiniz</p>
  <h2><a href="{fis_url('baslik', k)}">{e(h['ad'])}</a></h2>
  <p class="alinti">{satir_ici(ilk_paragraf(h['_govde']))}</p>
  <a class="devam" href="{fis_url('baslik', k)}">Metnin devamını okuyun →</a>
</aside>"""


def icindekiler_html() -> str:
    satirlar = []
    for kad, ks in kumeli_basliklar():
        satirlar.append(f'<li class="kume-ad">{e(kad)}</li>')
        for k in ks:
            h = FIS[("baslik", k)]
            b = bagli_fisler(k)
            altlar = " · ".join(bag("baslik", a) for a in liste(h.get("alt_basliklar")))
            satirlar.append(f"""<li><span class="no">{e(h.get('sira', ''))}</span><div>
  <h3><a href="{fis_url('baslik', k)}">{e(h['ad'])}</a></h3>
  <p>{satir_ici(h.get('ozet'))}</p>
  {f'<p class="altlar-metin">{altlar}</p>' if altlar else ''}
  {f'<span class="say">{sayim_metni(b)}</span>' if b else ''}
</div></li>""")
    return f'<ul class="icindekiler">{"".join(satirlar)}</ul>'


def paylas_dugmesi(m: dict) -> str:
    from urllib.parse import quote
    metin = f"Günün makalesi: {m['title_tr']} ({m.get('authors', '')}, {m.get('journal', '')}) #dinfelsefesi"
    adres = f"https://x.com/intent/post?text={quote(metin)}&url={quote(entry_url(m))}"  # "via" eklenmez: bağlantı metnin sonunda kalınca X onu gizleyip yalnızca kartı gösterir
    return f'<a class="x-paylas" href="{e(adres)}" target="_blank" rel="noopener">X\'te paylaş</a>'


def gunun_makalesi_html(items) -> str:
    if not items:
        return okuma_baslangici()
    m = items[0]
    return f"""<aside class="okuma gunun" aria-label="Günün makalesi">
  <p class="ust-etiket">Günün makalesi · {e(gun_metni(m['gun']))}</p>
  <h2><a href="{entry_url(m)}">{e(m['title_tr'])}</a></h2>
  <p class="orij">{e(m.get('title_en', ''))}{rozetler(m)}</p>
  <p class="kunye">{e(m['authors'])} · {e(m['journal'])}{', ' + e(m['year']) if m.get('year') else ''}</p>
  <p class="alinti">{e(m['lead'])}</p>
  <p class="gunun-git"><a href="{entry_url(m)}">Devamını okuyun →</a> <a href="{SITE_URL}/gunun-makalesi/">Önceki günlerin makaleleri →</a> {paylas_dugmesi(m)}</p>
</aside>"""


def onceki_gunler_html(items) -> str:
    """Ana sayfada önceki günlerin makaleleri: yalnızca tarih ve Türkçe başlıkla son beş gün, tamamı ayrı sayfada."""
    if len(items) < 2:
        return ""
    satirlar = "".join(f'<li><span class="og-tarih">{e(tr_date(m["gun"]))}</span>'
                       f'<a href="{entry_url(m)}">{e(m["title_tr"])}</a>'
                       f'<span class="og-yazar">{e(m.get("authors", ""))}</span></li>' for m in items[1:6])
    return (f'<div class="bolum-baslik"><h2>Önceki günlerin makaleleri</h2></div>'
            f'<ul class="onceki-gunler">{satirlar}</ul>'
            f'<p class="og-hepsi"><a href="{SITE_URL}/gunun-makalesi/">Bütün günlerin makaleleri ({len(items) - 1}) →</a></p>')


# Doktora tamamlama unvandan çıkarılmaz (kaynaklar "Arş. Gör." ile "Arş. Gör. Dr." ayrımını tutarlı yazmıyor);
# YÖK Tez Merkezi'nden doğrulanıp content/akademi_tebrik.yaml dosyasına elle yazılır.
UNVAN_ADI = {"Öğr. Gör.": "öğretim görevlisi oldu", "Dr. Öğr. Üyesi": "Dr. Öğretim Üyesi oldu", "Doç. Dr.": "doçent oldu",
             "Prof. Dr.": "profesör oldu"}


# "Kutla" düğmesi: sayılar hosting'deki küçük bir PHP dosyasında tutulur (api/kutla.php). Aynı tarayıcı bir kişiyi bir kez
# kutlar (tarayıcıda işaretlenir), sunucu da aynı adresten gelen ikinci kutlamayı saymaz (adres yalnızca özetlenmiş hâliyle
# tutulur). PHP çalışmayan bir sunucuda (GitHub Pages) düğmeler hiç görünmez.
KUTLA_JS = """<script>
(function(){var d=[].slice.call(document.querySelectorAll('.kutla'));if(!d.length)return;var u='/api/kutla.php';
function oku(k){try{return localStorage.getItem('kutla:'+k)}catch(e){return null}}
function yaz(k){try{localStorage.setItem('kutla:'+k,'1')}catch(e){}}
var jt;try{jt=localStorage.getItem('kutla-jeton')}catch(e){}
if(!jt||!/^[a-f0-9]{32}$/.test(jt)){jt='';for(var i=0;i<32;i++)jt+='0123456789abcdef'[Math.floor(Math.random()*16)];try{localStorage.setItem('kutla-jeton',jt)}catch(e){}}
function goster(b,n){var s=b.querySelector('.k-sayi');if(n>0){s.textContent=n;s.hidden=false}
  if(oku(b.dataset.id)){b.classList.add('kutlandi');b.setAttribute('aria-pressed','true');b.querySelector('.k-yazi').textContent='Kutladınız'}}
fetch(u+'?ids='+d.map(function(b){return b.dataset.id}).join(','),{cache:'no-store'}).then(function(r){
  if(!r.ok||(r.headers.get('content-type')||'').indexOf('json')<0)throw 0;return r.json()}).then(function(j){
  d.forEach(function(b){b.hidden=false;goster(b,(j.sayilar||{})[b.dataset.id]||0);
    b.addEventListener('click',function(){if(oku(b.dataset.id))return;yaz(b.dataset.id);
      var s=b.querySelector('.k-sayi');goster(b,(parseInt(s.textContent,10)||0)+1);
      fetch(u+'?id='+encodeURIComponent(b.dataset.id)+'&j='+jt,{method:'POST'}).then(function(r){return r.json()}).then(function(k){
        if(k&&k.sayi)goster(b,k.sayi)}).catch(function(){})})})}).catch(function(){});
})();
</script>"""

KUTLA_PHP = r"""<?php
// Ana sayfadaki "Kutla" düğmelerinin sayaçları. GET ?ids=a,b,c sayıları verir; POST ?id=a bir kutlama ekler.
// Her tarayıcı rastgele bir jeton taşır; aynı jetonla aynı kişiye ikinci kutlama sayılmaz. Kötüye kullanıma karşı
// aynı internet adresinden bir kişiye en çok 30 kutlama sayılır (kampüs ve mobil ağlarda çok kişi tek adresi paylaşır).
// Jeton ve adres yalnızca geri çevrilemeyen özet olarak tutulur.
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
$kimlik = function ($s) { return preg_match('/^[a-z0-9-]{1,100}$/', $s) ? $s : null; };
$klasor = dirname(__DIR__, 2) . '/kutla-veri';          // public_html'in dışında: site yüklemesi silmez
if (!is_dir($klasor)) { @mkdir($klasor, 0755, true); }
if (!is_dir($klasor) || !is_writable($klasor)) {
    $klasor = dirname(__DIR__) . '/.kutla';              // olmazsa site içinde, web'e kapalı bir klasör
    if (!is_dir($klasor)) { @mkdir($klasor, 0755, true); }
    @file_put_contents($klasor . '/.htaccess', "Require all denied\nDeny from all\n");
}
$dosya = $klasor . '/sayilar.json';
$fp = @fopen($dosya, 'c+');
if (!$fp) { http_response_code(500); echo '{"hata":"kayit"}'; exit; }
flock($fp, LOCK_EX);
$veri = json_decode(stream_get_contents($fp), true);
if (!is_array($veri)) { $veri = ['sayilar' => []]; }
if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $id = $kimlik($_GET['id'] ?? '');
    if ($id === null) { flock($fp, LOCK_UN); http_response_code(400); echo '{}'; exit; }
    $jeton = preg_match('/^[a-f0-9]{32}$/', $_GET['j'] ?? '') ? $_GET['j'] : '';
    $iz = substr(hash('sha256', 'j|' . $jeton . '|' . $id . '|dinfelsefesi-kutla'), 0, 16);
    $ip = substr(hash('sha256', 'a|' . ($_SERVER['REMOTE_ADDR'] ?? '') . '|' . $id . '|dinfelsefesi-kutla'), 0, 16);
    $izler = $veri['jetonlar'][$id] ?? [];
    $ipler = $veri['adresler'][$id] ?? [];
    if ($jeton !== '' && !in_array($iz, $izler, true) && ($ipler[$ip] ?? 0) < 30) {
        $veri['sayilar'][$id] = ($veri['sayilar'][$id] ?? 0) + 1;
        $izler[] = $iz;
        $veri['jetonlar'][$id] = array_slice($izler, -5000);
        $ipler[$ip] = ($ipler[$ip] ?? 0) + 1;
        $veri['adresler'][$id] = array_slice($ipler, -5000, null, true);
        unset($veri['izler']);
        ftruncate($fp, 0); rewind($fp);
        fwrite($fp, json_encode($veri));
        fflush($fp);
    }
    flock($fp, LOCK_UN);
    echo json_encode(['id' => $id, 'sayi' => $veri['sayilar'][$id] ?? 0]);
    exit;
}
flock($fp, LOCK_UN);
$cikti = [];
foreach (explode(',', $_GET['ids'] ?? '') as $s) {
    $id = $kimlik($s);
    if ($id !== null) { $cikti[$id] = $veri['sayilar'][$id] ?? 0; }
}
echo json_encode(['sayilar' => $cikti]);
"""


def tebrikler() -> list:
    """Akademide son unvan değişiklikleri. İki kaynaktan gelir: (1) unvan_gecmisi.json'da bu yıl fark edilen
    yükselmeler (scripts/unvan_izle.py), (2) AVESİS 'Deneyim' kutusunda güncel unvanının başlangıç yılı bu yıl olanlar."""
    # Yıl gerçek takvimden alınır (bugun() akşam 18.00'de ertesi güne geçer). Yılın ilk üç ayında geçen yılın tebrikleri de
    # kalır; kutu yılbaşında boşalmaz.
    from datetime import date
    bugun_ = date.fromisoformat(gercek_gun())
    yillar_ = {bugun_.year, bugun_.year - 1} if bugun_.month <= 3 else {bugun_.year}
    liste_ = {p["ad"]: p for p in (yaml.safe_load((CONTENT / "turkiye_akademisi.yaml").read_text(encoding="utf-8")) or {}).get("kisiler") or []}
    out, gor = [], set()
    gd = ROOT / "data/akademi/unvan_gecmisi.json"
    gecmis = json.loads(gd.read_text(encoding="utf-8")) if gd.exists() else {}
    for ad_, g in gecmis.items():
        for d in g.get("degisiklikler") or []:
            if ad_ in liste_ and int(d["tarih"][:4]) in yillar_ and d["yeni"] in UNVAN_ADI:
                t = date.fromisoformat(d["tarih"])
                out.append({"ad": ad_, "unvan": d["yeni"], "zaman": f"{AYLAR[t.month - 1]} {t.year}", "sira": d["tarih"],
                            "kaynak": d["kaynak"]})
                gor.add((ad_, d["yeni"]))
    av_d = ROOT / "data/avesis/yayinlar.json"
    avesis = json.loads(av_d.read_text(encoding="utf-8")) if av_d.exists() else {}
    for ad_, v in avesis.items():
        d = next((x for x in v.get("deneyim") or [] if not x.get("bitis")), None)
        if d:  # Deneyim kutusunda unvan uzun da yazılabiliyor
            d = d | {"unvan": {"Araştırma Görevlisi Dr.": "Arş. Gör. Dr.", "Öğretim Görevlisi Dr.": "Öğr. Gör. Dr.",
                               "Doktor Öğretim Üyesi": "Dr. Öğr. Üyesi", "Doçent": "Doç. Dr.", "Profesör": "Prof. Dr."}.get(d["unvan"], d["unvan"])}
        if (ad_ in liste_ and d and d["baslangic"] in {str(y) for y in yillar_} and d["unvan"] in UNVAN_ADI
                and (ad_, d["unvan"]) not in gor and d["unvan"] == v.get("unvan")):
            out.append({"ad": ad_, "unvan": d["unvan"], "zaman": d["baslangic"], "sira": d["baslangic"] + "-00", "kaynak": "AVESİS"})
    td = CONTENT / "akademi_tebrik.yaml"
    tv = (yaml.safe_load(td.read_text(encoding="utf-8")) or {}) if td.exists() else {}
    for d in tv.get("unvan") or []:  # YÖK Akademik görevlerinden elle doğrulanan yükselmeler
        if d.get("ad") in liste_ and int(d.get("yil") or 0) in yillar_ and d.get("unvan") in UNVAN_ADI \
                and (d["ad"], d["unvan"]) not in gor:
            out.append({"ad": d["ad"], "unvan": d["unvan"], "zaman": str(d["yil"]), "sira": str(d["yil"]) + "-00",
                        "kaynak": "YÖK Akademik"})
            gor.add((d["ad"], d["unvan"]))
    for d in tv.get("doktora") or []:
        if d.get("ad") in liste_ and int(d.get("yil") or 0) in yillar_:
            out.append({"ad": d["ad"], "unvan": "doktora", "zaman": str(d["yil"]), "sira": str(d["yil"]) + "-00",
                        "kaynak": "YÖK Tez Merkezi", "tez": d.get("tez", ""), "tez_univ": d.get("universite", "")})
    # Önce yıla, sonra unvanın büyüklüğüne göre (profesör, doçent, Dr. Öğretim Üyesi, doktora), aynı düzeyde ada göre
    duzey = {"Prof. Dr.": 0, "Doç. Dr.": 1, "Dr. Öğr. Üyesi": 2, "Öğr. Gör.": 3, "doktora": 4}
    out.sort(key=lambda x: (-int(x["sira"][:4]), duzey.get(x["unvan"], 9), tr_anahtar(x["ad"])))
    return [x | {"p": liste_[x["ad"]]} for x in out]


def akademide_bu_ay_html() -> str:
    from datetime import date
    bugun_ = date.fromisoformat(bugun())
    # Tebrikler
    tb = tebrikler()
    if tb:
        def kutla_kimligi(x):
            return slugify(f'{x["ad"]}-{"doktora" if x["unvan"] == "doktora" else x["unvan"]}-{x["zaman"][:4]}')

        def kutla_dugmesi(x):
            return (f'<button type="button" class="kutla" data-id="{kutla_kimligi(x)}" hidden '
                    f'aria-label="{e(x["ad"])} için kutla"><span aria-hidden="true">👏</span> <span class="k-yazi">Kutla</span>'
                    f'<b class="k-sayi" hidden></b></button>')
        satir = "".join(
            (f'<li class="gn-tb"><div><a href="{akademi_url(slugify(x["ad"]))}">{e(x["ad"])}</a> doktorasını tamamladı'
             f'<span class="gn-alt"><i>{e(x["tez"])}</i> · {e(x["tez_univ"])}</span></div>{kutla_dugmesi(x)}</li>')
            if x["unvan"] == "doktora" else
            (f'<li class="gn-tb"><div><a href="{akademi_url(slugify(x["ad"]))}">{e(x["ad"])}</a> {e(UNVAN_ADI[x["unvan"]])}'
             f'<span class="gn-alt">{e(x["p"].get("universite") or "")}</span></div>{kutla_dugmesi(x)}</li>')
            for x in tb[:10])
        tebrik = (f'<p class="gn-tebrik-soz"><span><span aria-hidden="true">🎓</span> {bugun_.year} yılında yeni unvan alan ve '
                  f'doktorasını tamamlayan hocalarımızı tebrik ederiz <span aria-hidden="true">🎉</span></span></p>'
                  f'<ul class="gn-liste">{satir}</ul><p class="aciklama-kisa gn-not">Bilgiler YÖK Akademik ve AVESİS '
                  f'kayıtlarındandır; eksik gördüğünüzü bildirebilirsiniz.</p>' + KUTLA_JS)
    else:
        tebrik = ('<p class="gn-bos">Bu dönemde kayda geçen bir unvan değişikliği yok.</p>'
                  '<p class="aciklama-kisa gn-not">Unvanlar AVESİS (ayda bir) ve YÖK Akademik kayıtlarından, doktoralar YÖK kayıtlarından izlenir. '
                  'Doktorasını tamamlayan, doçent ve profesör olan hocalar burada tebrik edilir.</p>')
    # Son yayımlanan çalışmalar: yayım günü bilinen, bir başlığa bağlı çalışmalar
    yayim_var = any(m.get("yayim") for m in dp_veri())  # yayım tarihleri henüz toplanmadıysa eski davranış
    yayin = [m for m in dp_veri() if (m.get("yayim") if yayim_var else len(str(m.get("tarih") or "")) >= 10)
             and (m["konular"] or m["ilgili"])]
    yayin.sort(key=lambda m: m["tarih"], reverse=True)
    # Son dört ayın en yenisinde en az üç çalışma yayımlandıysa yalnızca o ayın çalışmaları gösterilir ve başlıkta ay yazar
    yayin_ayi = ""
    if yayim_var:
        for y_, a_ in son_aylar(bugun_):
            o_ay = [m for m in yayin if m["tarih"][:7] == f"{y_}-{a_:02d}"]
            if len(o_ay) >= 3:
                yayin, yayin_ayi = o_ay, f"{AYLAR[a_ - 1]} {y_}"
                break
    satir = ""
    for m in yayin[:6]:
        yazar, dergi = dp_kunye(m)
        konu = ", ".join(FIS[("baslik", b)]["ad"] for b in (m["konular"] or m["ilgili"])
                         if ("baslik", b) in FIS and not FIS[("baslik", b)].get("ust_baslik"))[:80]
        satir += (f'<li>{eser_adi(m["baglanti"], m["baslik"], "")}<span class="gn-alt">{yazar} · {dergi} · '
                  f'{e(ay_yil(m["tarih"]))}</span>' + (f'<span class="gn-konu">{e(konu)}</span>' if konu else "") + '</li>')
    soz_ = (f'<p class="gn-tebrik-soz"><span><span aria-hidden="true">📚</span> {yayin_ayi}\'da makalesi yayımlanan '
            f'hocalarımızı tebrik ederiz <span aria-hidden="true">👏</span></span></p>') if yayin_ayi else ""
    yayinlar_ = (soz_ + f'<ul class="gn-liste">{satir}</ul><p class="gn-hepsi"><a href="{SITE_URL}/eserler/">Bütün çalışmalar →</a></p>'
                 if satir else '<p class="gn-bos">Henüz kayıt yok.</p>')
    return (f'<section class="guncel" aria-labelledby="gn-bas"><div class="bolum-baslik"><h2 id="gn-bas">Akademi Güncel</h2></div>'
            f'<div class="gn-izgara">'
            f'<section class="gn-kart gn-tebrik"><h3>Tebrikler <span class="gn-ay">{bugun_.year}</span></h3>{tebrik}</section>'
            f'<section class="gn-kart"><h3>Son yayımlanan çalışmalar{f" <span class=\"gn-ay\">{yayin_ayi}</span>" if yayin_ayi else ""}</h3>{yayinlar_}</section>'
            f'</div></section>')


def _kapi_svg(ic: str) -> str:
    return f'<svg viewBox="0 0 320 160" role="img" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">{ic}</svg>'


_A, _G, _I = "var(--accent)", "var(--gold)", "var(--ink-soft)"
ANA_KAPI_RESIM = {
    "basliklar": _kapi_svg(
        "".join(f'<circle cx="86" cy="{y}" r="9" fill="{c}"/><rect x="108" y="{y - 7}" width="{w}" height="14" rx="3" fill="{c}" fill-opacity=".55"/>'
                for y, w, c in [(40, 120, _A), (80, 96, _G), (120, 136, _A)])),
    "kisiler": _kapi_svg(
        "".join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}"/><path d="M{x - 2.2 * r} 128 A{2.2 * r} {2.2 * r} 0 0 1 {x + 2.2 * r} 128 Z" fill="{c}" fill-opacity=".85"/>'
                for x, y, r, c in [(160, 60, 17, _A), (92, 74, 12, _G), (228, 74, 12, _I)])),
    # Eserler: rafta kitap sırtları (sırtta iki altın bant), biri yana yaslanmış. Sütun grafiği gibi okunmasın diye boylar birbirine yakın.
    "eserler": _kapi_svg(
        "".join(f'<rect x="{x}" y="{130 - h}" width="{w}" height="{h}" rx="2.5" fill="{c}"/>'
                f'<rect x="{x}" y="{130 - h + 12}" width="{w}" height="3" fill="{b}" fill-opacity=".9"/>'
                f'<rect x="{x}" y="{130 - 16}" width="{w}" height="3" fill="{b}" fill-opacity=".9"/>'
                for x, w, h, c, b in [(84, 26, 92, _A, _G), (112, 24, 98, _G, "#fff"), (138, 28, 90, _A, _G), (168, 24, 96, _A, _G), (194, 26, 94, _G, "#fff")])
        + f'<g transform="rotate(14 236 130)"><rect x="224" y="38" width="24" height="92" rx="2.5" fill="{_A}" fill-opacity=".75"/>'
          f'<rect x="224" y="50" width="24" height="3" fill="{_G}"/><rect x="224" y="114" width="24" height="3" fill="{_G}"/></g>'
        + f'<path d="M64 132 H262" stroke="{_A}" stroke-opacity=".45" stroke-width="2"/>'),
    "tezler": _kapi_svg(
        f'<path d="M160 36 L252 74 L160 112 L68 74 Z" fill="{_A}"/><path d="M104 96 V124 Q160 146 216 124 V96 L160 118 Z" fill="{_A}" fill-opacity=".7"/>'
        f'<path d="M252 74 V120" stroke="{_G}" stroke-width="3"/><circle cx="252" cy="124" r="6" fill="{_G}"/>'),
    "dergiler": _kapi_svg(
        f'<rect x="126" y="28" width="104" height="104" rx="5" fill="{_G}" fill-opacity=".55"/><rect x="108" y="36" width="104" height="104" rx="5" fill="{_A}"/>'
        f'<rect x="108" y="36" width="14" height="104" rx="3" fill="{_G}"/>'
        + "".join(f'<rect x="134" y="{y}" width="{w}" height="6" rx="3" fill="#fff" fill-opacity=".85"/>' for y, w in [(58, 60), (74, 44), (90, 56), (106, 36)])),
    "harita": HARITA_RESIM["ag"],
}
ANA_KAPILAR = [("basliklar", "Başlıklar", "/basliklar/", "Din felsefesinin temel problemleri, her biri bir okuma metniyle."),
               ("kisiler", "Kişiler", "/kisiler/", "Türkiye'deki din felsefesi akademisyenleri ve düşünürler."),
               ("eserler", "Eserler", "/eserler/", "Din felsefesi alanında yayımlanmış makaleler ve eser fişleri."),
               ("tezler", "Tezler", "/tezler/", "Din felsefesi alanındaki yüksek lisans ve doktora tezleri."),
               ("dergiler", "Dergiler", "/dergiler/", "Din felsefesi makalesi yayımlayan dergiler ve dizin bilgileri."),
               ("harita", "Harita", "/harita/", "Alana dört açıdan bakış: ilişki ağı, kavram tarihi, kelime bulutu ve sayılar.")]


def ana_kapilar_html() -> str:
    return ('<div class="harita-kartlar pano-kapilar">' + "".join(
        f'<a class="harita-kart harita-gorsel" href="{SITE_URL}{u}"><span class="hk-resim">{ANA_KAPI_RESIM[k]}</span>'
        f'<span class="hk-ad">{a}</span></a>' for k, a, u, t in ANA_KAPILAR) + '</div>')


def ozet_kisalt(metin: str, en_cok: int = 250) -> str:
    """Özetin ilk en_cok kelimesi; mümkünse son cümlenin sonunda keser, olmazsa üç nokta koyar."""
    kel = (metin or "").split()
    if len(kel) <= en_cok:
        return " ".join(kel)
    kes = " ".join(kel[:en_cok])
    i = max(kes.rfind(". "), kes.rfind("? "), kes.rfind("! "))
    if i > len(kes) * 0.6:
        return kes[:i + 1]
    return kes.rstrip(",;:") + "…"


def son_aylar(bugun_, n=4):
    """Bu aydan başlayarak geriye n ay: (yıl, ay). Ay başında yeni ayın çalışmaları henüz yokken
    önceki ayların çalışmaları karışık liste yerine kendi ay başlığıyla görünür."""
    y_, a_ = bugun_.year, bugun_.month
    for _ in range(n):
        yield y_, a_
        a_ -= 1
        if a_ == 0:
            y_, a_ = y_ - 1, 12


def ana_notlar_html(items) -> str:
    """Ana sayfada üç kısa not kutusu: günün makalesi, tebrikler, son yayımlananlar."""
    from datetime import date
    bugun_ = date.fromisoformat(bugun())
    if items:
        m = items[0]
        gunun = (f'<h3>Günün makalesi <span class="gn-ay">{e(gun_metni(m["gun"]))}</span></h3>'
                 f'<p class="pn-baslik"><a href="{entry_url(m)}">{e(m["title_tr"])}</a></p>'
                 f'<span class="gn-alt">{e(m["authors"])} · {e(m["journal"])}{", " + e(m["year"]) if m.get("year") else ""}</span>'
                 f'<div class="pn-ozet-kap"><p class="pn-ozet">{e(ozet_kisalt(m.get("summary_tr") or m["lead"]))}</p></div>'
                 f'<p class="gn-hepsi pn-alt-linkler"><a href="{entry_url(m)}">Devamını okuyun →</a> '
                 f'<a href="{SITE_URL}/gunun-makalesi/">Önceki günlerin makaleleri →</a></p>')
    else:
        gunun = '<h3>Günün makalesi</h3><p class="gn-bos">Henüz kayıt yok.</p>'
    def acilir_liste(lis, gorunen=7, ne="kayıt"):
        """Liste kutunun içinde kayar (ince çubuk, altta solma); kutular eşit boyda kalır."""
        return f'<div class="gn-kaydir"><ul class="gn-liste">{"".join(lis)}</ul></div>'
    tb = tebrikler()
    # Üst satırda yalnız ad, alt satırda yeni unvan ve kurum durur; unvanların hepsi aynı biçimde yazılır.
    olay = {"Prof. Dr.": "Profesör oldu", "Doç. Dr.": "Doçent oldu", "Dr. Öğr. Üyesi": "Doktor öğretim üyesi oldu",
            "Öğr. Gör.": "Öğretim görevlisi oldu", "doktora": "Doktorasını tamamladı"}
    t_lis = []
    t_yil = yil_ = tb[0]["sira"][:4] if tb else gercek_gun()[:4]
    for x in tb[:30]:
        if x["sira"][:4] != yil_:  # yılın ilk aylarında geçen yılın tebrikleri kendi yılının altında sürer
            yil_ = x["sira"][:4]
            t_lis.append(f'<li class="gn-ay">{yil_}</li>')
        kurum = x["tez_univ"] if x["unvan"] == "doktora" else x["p"].get("universite")
        alt_ = " · ".join(filter(None, [olay.get(x["unvan"]) or UNVAN_ADI[x["unvan"]], kurum]))
        t_lis.append(f'<li><a href="{akademi_url(slugify(x["ad"]))}">{e(x["ad"])}</a><span class="gn-alt">{e(alt_)}</span></li>')
    satir = acilir_liste(t_lis, ne="tebrik") if t_lis else ""
    tebrik = (f'<h3>Tebrikler <span class="gn-ay">{t_yil}</span></h3>{satir}'
              if satir
              else f'<h3>Tebrikler <span class="gn-ay">{t_yil}</span></h3><p class="gn-bos">Bu dönemde kayıt yok.</p>')
    yayim_var = any(m.get("yayim") for m in dp_veri())
    # Anahtar kelimesinde din felsefesi geçen makaleler ile listedeki akademisyenlerin (yazarlığı doğrulanmış) bütün makaleleri
    yayin = list({m["id"]: m for m in _DP_AKADEMI_DIGER + _DP_LISTE_DIGER + dp_veri()
                  if (m.get("yayim") if yayim_var else len(str(m.get("tarih") or "")) >= 10)}.values())
    yayin.sort(key=lambda m: m["tarih"], reverse=True)
    # Bu ay ile geçen ayın bütün makaleleri, sayı sınırı olmadan (1 Ocak 2027 kararı); 20'den azsa liste eskilerle 20'ye
    # tamamlanır. Başlıkta ay yazmaz, yayım ayı künyede sayının yanında durur: Dergi, S. 2 (Ekim 2026).
    iki_ay = {f"{y_}-{a_:02d}" for y_, a_ in son_aylar(bugun_, 2)}
    yayin = yayin[:max(20, sum(1 for m in yayin if m["tarih"][:7] >= min(iki_ay)))]
    y_lis = []
    for m in yayin:
        yazar, dergi = dp_kunye(m)
        t_ = str(m.get("tarih") or "")
        ay_ = (f' <span class="gn-tarih">({AYLAR[int(t_[5:7]) - 1]} {t_[:4]})</span>'
               if len(t_) >= 7 and t_[5:7].isdigit() and 1 <= int(t_[5:7]) <= 12 else "")
        y_lis.append(f'<li>{eser_adi(m["baglanti"], m["baslik"], "")}<span class="gn-alt">{yazar} · {dergi}{ay_}</span></li>')
    yayinlar_ = (f'<h3>Son yayımlananlar</h3>{acilir_liste(y_lis, ne="makale")}'
                 if y_lis else '<h3>Son yayımlananlar</h3><p class="gn-bos">Henüz kayıt yok.</p>')
    # Kutular kendi içinde kaydırılmaz; yükseklik içerikle belirlenir (2 Aralık 2026 görünüm turu).
    return (f'<div class="pano-notlar"><section class="gn-kart gn-gunun">{gunun}</section><section class="gn-kart gn-tebrik">{tebrik}</section>'
            f'<section class="gn-kart">{yayinlar_}</section></div>')


def render_ana(items) -> str:
    say = {t: sum(1 for (x, _) in FIS if x == t) for t in KLASOR}
    tr_dosya = CONTENT / "turkiye_akademisi.yaml"
    tr_say = len((yaml.safe_load(tr_dosya.read_text(encoding="utf-8")) or {}).get("kisiler") or []) if tr_dosya.exists() else 0
    durum = (f'Şimdilik {len(ana_basliklar())} ana başlık, {say["terim"]} kavram, {len(dusunurler())} düşünür ve {say["eser"]} eser fişi yer almaktadır'
             + (f'. Türkiye akademisi listesinde {tr_say} akademisyen bulunmaktadır.' if tr_say else '.'))
    body = f"""
<section class="pano-ust"><div class="pano-ust-yazi">
  <h1>Din felsefesi için Türkçe başvuru kaynağı</h1>
  <details class="acik-not"><summary>Açıklamayı oku</summary>
  <p class="aciklama-kisa">Din felsefesinin temel problemleri birer okuma metniyle ele alınır, kavramlar, düşünürler ve eserler de bu metinlere bağlı fişlerle sunulur. Sitede ayrıca Türkiye'deki <a href="{SITE_URL}/kisiler/">din felsefesi akademisyenlerinin</a> listesi, din felsefesi makalesi yayımlayan <a href="{SITE_URL}/dergiler/">dergiler</a> ve DergiPark'ta yayımlanmış <a href="{SITE_URL}/eserler/">çalışmalar</a> yer alır. <a href="{SITE_URL}/gunun-makalesi/">Günün makalesi</a> bölümünde her gün bir makale, kendi özetine dayanan kısa bir tanıtımla öne çıkarılır. {durum}</p></details>
</div>{arama_kutusu(hepsi=True)}</section>
<div class="ana-akis">
{ana_kapilar_html()}
{ana_notlar_html(items)}
</div>
"""
    # Ana sayfanın paylaşım görseli sitenin genel kartıdır (bağlantı paylaşıldığında sitenin kendisi tanıtılır).
    gorsel = f"{SITE_URL}/paylas/site.png"
    jl = {"@type": "WebSite", "name": SITE_NAME, "alternateName": "dinfelsefesi.com.tr", "url": SITE_URL + "/",
          "inLanguage": "tr", "description": "Din felsefesi için Türkçe başvuru kaynağı", "publisher": ld_yayinci(),
          "editor": {"@type": "Person", "name": EDITOR, "url": "https://abdullahakgul.com",
                     "sameAs": ["https://orcid.org/0000-0001-9660-9424"]}}
    return page(f"{SITE_NAME} · Türkçe Başvuru Kaynağı", body, "", canonical=SITE_URL + "/", gorsel=gorsel, jsonld=jl,
                desc="Din felsefesinin problemleri, kavramları, düşünürleri ve eserleri. Türkiye'deki din felsefesi akademisyenleri, "
                     "DergiPark'taki din felsefesi makaleleri ve her gün bir makale tanıtımı.")


ABOUT = f"""
<div class="by by-tek"><article class="by-kagit hakkinda">
  <h1>Hakkında</h1>
  <p class="hk-giris">{SITE_NAME}, Türkiye'de din felsefesi alanında çalışanlar için hazırlanmış bir başvuru kaynağıdır. Sitede alanın ana başlıkları, bu başlıklara bağlı kavramlar, düşünürler ve eserler birbirine bağlantılı fişler hâlinde sunulmaktadır. Türkiye akademisindeki din felsefecileri ve eserleri, danışmanlığını yaptıkları tezler ve din felsefesi makalesi yayımlayan dergiler ayrı sayfalarda listelenmekte, Harita sayfasında ise alan, ilişki ağı, kavram tarihi, kelime bulutu ve sayılarla bir bütün olarak gösterilmektedir. Ayrıca her gün din felsefesi dergilerinde yayımlanmış bir makalenin Türkçe özeti Günün makalesi olarak öne çıkarılır. Özetler makalenin yerine geçmez, her kayıtta özgün metne bağlantı bulunur.</p>
  <div class="hk-izgara">
    <section><h2>Editör</h2><p><a href="https://abdullahakgul.com" rel="noopener">{EDITOR}</a>, Erciyes Üniversitesi İlahiyat Fakültesi, Din Felsefesi Anabilim Dalı.</p></section>
    <section><h2>Kaynaklar</h2><p>Kişi, unvan ve kurum bilgileri YÖK Akademik ve AVESİS kayıtlarından, makale bilgileri DergiPark ve ORCID'den, tez bilgileri Ulusal Tez Merkezi'nden alınmaktadır. Dergi bilgileri DergiPark sayfalarından her gün yenilenir.</p></section>
    <section><h2>Atıf</h2><p>Eser fişlerinde ve makale özetlerinde eserin kendi künyesine atıf yapılması önerilir. Sitedeki bir fişe atıf için önerilen biçim: "Fişin adı". <i>dinfelsefesi.com.tr</i>, ed. {EDITOR}. Son güncelleme. Erişim tarihi. Adres.</p></section>
    <section><h2>Düzeltme ve öneriler</h2><p>Fişlerdeki bir yanlış ya da eksik, Türkiye akademisi listesine dair bir düzeltme veya yeni bir öneri için: <a href="mailto:{ILETISIM}">{ILETISIM}</a></p></section>
    <section><h2>Veriler</h2><p>Kayıtlar yazılımların okuyabileceği biçimde de sunulmaktadır: <a href="{SITE_URL}/api/fisler.json">fişler</a>, <a href="{SITE_URL}/api/makaleler.json">günün makaleleri</a>.</p></section>
  </div>
</article></div>"""


# ---------------------------------------------------------------- derleme

def main() -> None:
    global FIS
    items = json.loads((CONTENT / "makaleler.json").read_text(encoding="utf-8"))
    for m in items:
        m.setdefault("slug", slugify(m["title_tr"]))
    items.sort(key=lambda m: m["date"], reverse=True)

    FIS = fisleri_oku()
    iliskileri_kur()
    bag_dizini_kur()

    # Günün makalesi kuralı (6 Kasım 2026): yazarlarından en az biri Türkiye akademisi listesinde olmalı.
    # Henüz yayımlanmamış (bugünden sonraki) tanıtımlar denetlenir; uymayan varsa derleme uyarı verir.
    akademi_adlari_ = {tr_kucuk(p["ad"]) for p in (yaml.safe_load((CONTENT / "turkiye_akademisi.yaml").read_text(encoding="utf-8")) or {}).get("kisiler") or []}
    bugun_k = bugun()
    for m in items:
        if (m.get("gun") or "") >= bugun_k and not any(tr_kucuk(y.strip()) in akademi_adlari_ for y in re.split(r",| ve ", m.get("authors", ""))):
            print(f"UYARI: {m['gun']} günün makalesinin yazarı Türkiye akademisi listesinde değil: {m.get('authors')}", file=sys.stderr)

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    tum_ogeler = list(items)
    items = gunleri_ata(items)
    yaz("", render_ana(items))
    yaz("gunun-makalesi", render_makaleler(items))
    yaz("guncel", yonlendirme(f"{SITE_URL}/gunun-makalesi/"))
    # Eski WordPress adresleri yeni sayfalara yönlendirilir
    for eski, yeni in {"terimler/kotuluk-problemi": "basliklar/kotuluk-problemi",  # terim fişi başlıkla birleştirildi (25.10.2026)
                       "ag/terimler/kotuluk-problemi": "ag/kotuluk-problemi",
                       "kotuluk-problemi": "basliklar/kotuluk-problemi", "dini-tecrube": "basliklar/dini-tecrube",
                       "tanrinin-varligi-problemi": "basliklar/tanrinin-varliginin-delilleri",
                       "category/din-felsefe-iliskisi": "basliklar"}.items():
        yaz(eski, yonlendirme(f"{SITE_URL}/{yeni}/"))
    yaz("terimler", yonlendirme(f"{SITE_URL}/kavramlar/"))
    for (t, k), h in FIS.items():
        if t == "terim" and not h.get("kisa"):  # kısa tanımlı kavramlar yeni adresle doğdu, eski adresleri yok
            yaz(f"terimler/{k}", yonlendirme(fis_url("terim", k)))
            yaz(f"ag/terimler/{k}", yonlendirme(ag_adresi("terim", k)))
    for m in items:
        yaz(f"makale/{m['slug']}", render_makale(m))
    # Yarının makale sayfası ve paylaşım görseli bir gün önceden yayımlanır (bağlantı verilmez, arama motorlarına kapalı).
    # Gece derlemesi gecikse de paylaşım bağlantısı X tarafından ilk okunduğunda sayfa ve görsel hazır olur.
    from datetime import date, timedelta
    yarin = (date.fromisoformat(bugun()) + timedelta(days=1)).isoformat()
    for m in tum_ogeler:
        if m.get("gun") == yarin:
            yaz(f"makale/{m['slug']}", render_makale(m).replace("<head>", '<head>\n<meta name="robots" content="noindex">', 1))
            if f"makale/{m['slug']}" in SAYFALAR:  # site haritasına girmez
                SAYFALAR.remove(f"makale/{m['slug']}")
    yaz("basliklar", render_basliklar())
    for (t, k) in FIS:
        if t == "baslik":
            yaz(f"basliklar/{k}", render_baslik(k))
        elif t == "eser":  # eser sayfaları kaldırıldı: eski adresler Eserler listesine yönlendirilir
            hedef_ = f"{SITE_URL}/eserler/"
            yaz(f"eserler/{k}", f'<!doctype html><meta charset="utf-8"><meta name="robots" content="noindex"><link rel="canonical" href="{hedef_}">'
                                f'<meta http-equiv="refresh" content="0;url={hedef_}"><a href="{hedef_}">Eserler listesine gidin</a>')
            SAYFALAR.remove(f"eserler/{k}") if f"eserler/{k}" in SAYFALAR else None
        else:
            yaz(f"{KLASOR[t]}/{k}", render_fis(t, k))
    for k in dusunurler():
        if ("kisi", k) not in FIS:
            yaz(f"kisiler/{k}", render_dusunur(k))
    for t in ("terim", "kisi"):
        yaz(KLASOR[t], render_dizin(t))
    yaz("eserler", render_eserler())
    if TEZ_DOSYA.exists():
        yaz("tezler", render_tezler())
    if KAVRAM_DOSYA.exists():
        yaz("kavram-tarihi", render_kavram_tarihi())
    yaz("harita", render_harita())
    yaz("harita/kelime-bulutu", render_kelime_bulutu())
    yaz("harita/sayilar", render_sayilar())
    yaz("dergiler", render_dergiler())
    for s_ in akademi_verisi():
        yaz(f"kisiler/akademi/{s_}", render_akademisyen(s_, items))
    yaz("ag", render_ag(items))
    ag_kimlikleri = {d["id"] for d in ag_tam(items)["dugumler"]}
    for (t, k) in list(FIS):
        if t in ("baslik", "terim", "kisi") and f"{t}/{k}" in ag_kimlikleri:
            yaz(ag_adresi(t, k).removeprefix(SITE_URL + "/").strip("/"), render_alt_ag(items, t, k))
    for s_ in akademi_verisi():
        if f"kisi-tr/{s_}" in ag_kimlikleri:  # ayrı ağ sayfası kalktı; eski adres kişi sayfasındaki ağa yönlendirilir
            hedef_ = akademi_url(s_) + "#iliski-agi"
            yaz(ag_adresi("kisi-tr", s_).removeprefix(SITE_URL + "/").strip("/"),
                f'<!doctype html><meta charset="utf-8"><meta name="robots" content="noindex"><link rel="canonical" href="{hedef_}">'
                f'<meta http-equiv="refresh" content="0;url={hedef_}"><a href="{hedef_}">İlişki ağı kişinin sayfasındadır</a>')
    yaz("hakkinda", page(f"Hakkında · {SITE_NAME}", ABOUT, "hakkinda", canonical=f"{SITE_URL}/hakkinda/"))

    (OUT / "api").mkdir()
    (OUT / "api" / "kutla.php").write_text(KUTLA_PHP, encoding="utf-8")
    (OUT / "api" / "makaleler.json").write_text(
        json.dumps([{**m, "url": entry_url(m)} for m in items], ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "api" / "onizleme.json").write_text(json.dumps(onizleme_verisi(items), ensure_ascii=False), encoding="utf-8")
    for ad_, hepsi_ in (("arama", False), ("arama-hepsi", True)):
        (OUT / "api" / f"{ad_}.json").write_text(json.dumps(arama_verisi(hepsi_), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (OUT / "api" / "fisler.json").write_text(json.dumps(
        [{k: v for k, v in h.items() if not k.startswith("_")} | {"tur": t, "url": "" if t == "eser" else fis_url(t, kk), "metin": h["_govde"]}
         for (t, kk), h in FIS.items()], ensure_ascii=False, indent=1, default=str), encoding="utf-8")

    # Site haritası ve robots.txt. Deneme yayınında (NOINDEX) sayfalar yine taranabilir ama "noindex" etiketi
    # yüzünden dizine eklenmez; yayına geçildiğinde yalnızca NOINDEX kapatılır.
    harita = "".join(f"<url><loc>{e(SITE_URL + '/' + (y + '/' if y else ''))}</loc></url>" for y in SAYFALAR
                     if (AKADEMI_ACIK or not y.startswith("kisiler/akademi/")) and not y.startswith("ag/"))
    (OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                     f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{harita}</urlset>\n', encoding="utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}/sitemap.xml\n", encoding="utf-8")

    now = format_datetime(datetime.now(timezone.utc))
    rss_items = "".join(f"""
<item>
<title>{e(m['title_tr'])}</title>
<link>{entry_url(m)}</link>
<guid>{entry_url(m)}</guid>
<pubDate>{format_datetime(datetime.strptime(m['gun'], '%Y-%m-%d').replace(tzinfo=timezone.utc))}</pubDate>
<description>{e(m['lead'])}</description>
</item>""" for m in items)
    (OUT / "rss.xml").write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
<title>{e(SITE_NAME)}</title>
<link>{SITE_URL}/</link>
<description>{e(SITE_TAGLINE)}</description>
<language>tr</language>
<lastBuildDate>{now}</lastBuildDate>{rss_items}
</channel></rss>
""", encoding="utf-8")
    try:
        from paylasim_gorseli import kart
        kart(OUT / "paylas" / "site.png", "dinfelsefesi.com.tr", "Din felsefesi için Türkçe başvuru kaynağı",
             "Başlıklar, kavramlar, düşünürler, eserler ve günün makalesi")
        for yol_, ust, bas, alt in dict.fromkeys(GORSELLER):
            if not (OUT / yol_).exists():
                kart(OUT / yol_, ust, bas, alt)
    except ImportError:
        print("uyarı: Pillow yok, paylaşım görselleri üretilmedi")
    (OUT / ".htaccess").write_text("""# dinfelsefesi.com.tr (durağan site)
# Eski WordPress döneminden kalan sunucu önbelleği kullanılmasın
<IfModule LiteSpeed>
CacheLookup off
</IfModule>
RewriteEngine On
RewriteCond %{HTTPS} off [OR]
RewriteCond %{HTTP_HOST} ^www\\. [NC]
RewriteRule ^ https://dinfelsefesi.com.tr%{REQUEST_URI} [L,R=301]
# Eski deneme adresi /yeni/... yeni yerine yönlendirilir
RewriteRule ^yeni/?(.*)$ /$1 [L,R=301]
# Kavram sayfaları /terimler/ adresinden /kavramlar/ adresine taşındı
RewriteRule ^terimler/kotuluk-problemi/?$ /basliklar/kotuluk-problemi/ [L,R=301]
RewriteRule ^ag/terimler/kotuluk-problemi/?$ /ag/kotuluk-problemi/ [L,R=301]
RewriteRule ^(ag/)?terimler/?(.*)$ /$1kavramlar/$2 [L,R=301]
ErrorDocument 404 /404.html
<Files ".yayin-ozeti">
  Require all denied
</Files>
AddDefaultCharset utf-8
<IfModule mod_expires.c>
  ExpiresActive On
  ExpiresByType image/png "access plus 30 days"
  ExpiresByType application/javascript "access plus 7 days"
  ExpiresByType text/html "access plus 0 seconds"
  ExpiresByType application/json "access plus 0 seconds"
</IfModule>
# Sayfalar ve veri dosyaları her açılışta sunucuya sorulur; betikler sürüm ekiyle (?v=) yenilenir.
<IfModule mod_headers.c>
  <FilesMatch "\\.(html|json|xml)$">
    Header set Cache-Control "no-cache"
  </FilesMatch>
</IfModule>
""", encoding="utf-8")
    (OUT / "404.html").write_text(page(f"Sayfa bulunamadı · {SITE_NAME}",
        f'<h1>Sayfa bulunamadı</h1><p class="giris">Aradığınız sayfa taşınmış ya da kaldırılmış olabilir. '
        f'<a href="{SITE_URL}/">Ana sayfaya</a> dönebilir ya da <a href="{SITE_URL}/basliklar/">başlıklara</a> göz atabilirsiniz.</p>'),
        encoding="utf-8")
    if (ROOT / "static" / "img" / "favicon.ico").exists():
        shutil.copy(ROOT / "static" / "img" / "favicon.ico", OUT / "favicon.ico")
    # IndexNow anahtarı: Bing ve Yandex'e değişen sayfaları bildirmek için (yükleme adımı kullanır)
    (OUT / "0b0b3770c369e042989bc277c26645c1.txt").write_text("0b0b3770c369e042989bc277c26645c1", encoding="utf-8")
    (OUT / "google08c007317a4ad095.html").write_text("google-site-verification: google08c007317a4ad095.html", encoding="utf-8")
    if (ROOT / "static").exists():
        shutil.copytree(ROOT / "static", OUT / "static")
    (OUT / ".nojekyll").write_text("")
    cname = ROOT / "CNAME"
    if cname.exists():
        shutil.copy(cname, OUT / "CNAME")
    print(f"{len(items)} makale, {len(FIS)} fiş, çıktı: {OUT}")
    if YINELENEN:  # GitHub'da derleme uyarısı olarak görünür
        for i in range(0, min(len(YINELENEN), 200), 22):  # GitHub uzun uyarıyı 4 KB'ta keser
            print(f"::warning title=Yinelenen yayın adayları ({len(YINELENEN)})::" + "%0A".join(x.replace("%", "%25") for x in YINELENEN[i:i + 22]))


if __name__ == "__main__":
    main()
