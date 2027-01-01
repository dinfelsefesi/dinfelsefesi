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
| 9 | AVESİS toplama, unvan izleme; ardından YÖK Akademik liste taraması (yeni hoca, YÖK unvanı) ve YÖK eser listesi taraması (canlı oturum, Chrome açık) | Unvanlar, yayın listeleri, Türkiye akademisi listesi |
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

## YÖK liste taraması (16 Aralık 2026'da eklendi)

Yöntem: YÖK Akademik'te `api/akademisyen/list` üç bilim alanı kimliğiyle (Din Felsefesi; Felsefe ve Din Bilimleri; Felsefe) sorgulanır. Felsefe ve Felsefe ve Din Bilimleri yollarında ilk anahtar kelimesi "Din Felsefesi" olanlar alınır. Listedeki kimliklerle karşılaştırılıp yeni kişi ve unvan farkı bulunur; unvan farkı kişinin YÖK sayfasından teyit edilir. Çelişen kayıtlara (YÖK ile AVESİS ya da liste ayrışırsa) dokunulmaz, Abdullah Bey'e sorulur. Ardından `scripts/unvan_izle.py` çalıştırılır. Ayrı dal ve PR.
Açık kalan kayıtlar (16.12.2026, olduğu gibi kalacak): Ali Yıldırım, Atilla Akalın, Seher Yılmaz.

## YÖK eser listesi taraması (1 Ocak 2027'de eklendi)

Her ayın 9'unda, AVESİS toplamasından sonra, canlı oturumda yapılır (YÖK yalnız Abdullah Bey'in yerleşik tarayıcısından açılır).

Yöntem: akademik.yok.gov.tr açıkken `/api/yayin/list?page=1&length=100&yayinAnaTurId=<tür>&authorGuidId=<hoca kimliği>` sorgulanır; yanıttaki `totalPages` kadar sayfa okunur.
Türler: makale `noRBafttwWv6K32ulriAyQ`, bildiri `Dk-v-GvvyI4XO7kdw4Qyng`, kitap ve bölüm `zdtkCxc6qJZORs1ei721Tg`. Hoca kimlikleri `data/yok/yayinlar.json` içindeki `profil` adreslerindedir.

- `yayinId` ve başlık, `data/yok/yayinlar.json` ile karşılaştırılır; yalnız yeni kayıt eklenir, eski kayıt silinmez. Bazı hocalarda liste boş döner, bu silme sebebi değildir.
- Yeni kaydın adresi `.../academician-details?authorGuidId=<hoca>&id=<yayinId>` biçimindedir; kitap bölümünde `baslik` bölümün, `kitap` kitabın adıdır.
- Din felsefesine giren yeni eserlere `data/avesis/elle_tasnif.yaml` içinde `yok-<yayinId>` anahtarıyla konu verilir; ötekiler yalnız hocanın sayfasında görünür.
- `data/yok/bilgi.yaml` içindeki tarih güncellenir. Ayrı dal ve PR.
