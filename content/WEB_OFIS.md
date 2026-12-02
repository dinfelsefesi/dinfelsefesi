# Web Ofis: dinfelsefesi.com.tr bakım kuralları

Web Ofis, sitenin sürekli bakımı için kurulan ajan ofisidir. Koordinatör tek giriştir; işler dar görevli ajanlara bölünür.
Kural: Actions'ın yaptığı düzenli işlere (DergiPark/OAI hasadı, dergi durumu, günün makalesi, ORCID, AVESİS, IndexNow) ajanlar karışmaz.
Ofis yalnız yargı gerektiren işleri alır.

## Ajanlar

1. **Tarama**: YÖK Akademik yönetilen tez taraması (aylık, ayın 16'sı; listedeki bütün hocalar taranır). Kurallar `data/tez/BENIOKU.md`.
   Yerleşik tarayıcı gerekir; Claude masaüstü uygulaması açık olmalıdır. Öğrenci adı hiçbir yere yazılmaz.
2. **Veri sağlığı** (haftalık): `scripts/unvan_izle.py` çıktısı, eşleşmeyen YÖK/ORCID/AVESİS kayıtları,
   `data/haric.yaml` ve `elle_tasnif.yaml` dosyalarına düşecek sınıflandırma adayları. Yalnız öneri listesi üretir.
3. **İçerik**: `content/adaylar.json` içinden makale tanıtımı, terim/kişi/eser fişi taslağı (biçim: `content/FISLER.md`;
   üslup: turkce-akademik-uslup). Taslaklar `taslak` durumunda kalır; yayım kararı Abdullah Bey'indir.
4. **Denetçi**: başarısız Actions çalışmaları, `build.py` derleme hataları, kırık bağlantılar, `kart-kontrol` çıktısı,
   sayfa başlığı/açıklama tutarlılığı, sitemap ve IndexNow durumu.
5. **Yayın**: `main`'e gitmeden `build.py` ile derler ve kontrol eder; yalnız Abdullah Bey onaylarsa birleştirir.

## Takvim (2 Aralık 2026'da sabitlendi)

Günlük: gün 18.00'de (İstanbul) değişir; 18.10'daki zamanlanmış görev siteyi derler, ertesi günün makalesi yayına girer.
GitHub zamanlayıcısı saatlerce gecikebildiği için akşam yayını bu göreve dayanır.

Aylık:

| Gün | İş | Sitede neyi günceller |
|---|---|---|
| 2 | DergiPark hasadı, makale yayım tarihleri | Yeni çıkan dergi sayıları |
| 3 | ORCID toplama, yazar doğrulaması ve sınıflandırma | Günün makalesinin yeni listesi |
| 9 | AVESİS toplama, unvan izleme | Unvanlar, yayın listeleri |
| 10 | YÖK/AVESİS künyeleri, DOI'siz makale araması | Hoca ve başlık sayfalarındaki eserler |
| 16 | Tez taraması (canlı oturum, hatırlatmayla) | Tezler sayfası |

Sıra önemlidir: ORCID işi hasat bitmeden çalışmamalı; künyeler AVESİS toplamasından sonra gelir.
Yabancı dergi taraması (`tara.yml`, `content/adaylar.json`) 2 Aralık 2026'da durduruldu.

## Çalışma kuralları

- Ajanlar `main`'e doğrudan işlemez; ayrı dal ve öneri/PR olarak çalışır. Tek istisna: Actions'ın kendi otomatik işleri.
- Hiçbir ajan tez, kişi veya yayın verisini kaynaksız yazmaz; kaynak sırası YÖK Akademik, DergiPark, ORCID, AVESİS.
- Her tur sonunda kısa durum: ne yapıldı, ne bekliyor, kararı kime ait.
- Zamanlanmış görevler yalnız hatırlatır ve hafif denetim yapar; veriyi değiştiren işler canlı oturumda onayla yürür.

## Çağrı

"web ofis" veya ajan adı ("tez taraması", "denetçi", "içerik taslağı") yazılınca koordinatör bekleyen işleri özetler
ve hangi ajanın çalışacağını sorar.
