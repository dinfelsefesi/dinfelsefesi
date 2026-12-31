# Fiş şablonları

Sitenin başvuru bölümleri dört fiş türünden oluşur. Ana başlıklar, din felsefesi literatüründeki problem alanlarıdır ve beş tematik küme altında gösterilir (Disiplin; Tanrı; Bilgi ve dil; İnsan ve değer; Din, bilim ve kültür). Yapı en fazla iki katlıdır, alt başlık yalnızca bir ana başlığın türü olan dar konular için açılır. Terim, kişi ve eser fişleri `basliklar` alanıyla bir ya da daha fazla başlığa bağlanır. Alt başlıklar ihtiyaç doğdukça eklenir. Bir alt başlığa bağlı fişler, üst başlığın sayımına da katılır. Her fiş bir Markdown dosyasıdır. Dosyanın başında `---` çizgileri arasında üst bilgi alanları, altında ise metin yer alır. Fişler birbirine `kimlik` değeriyle bağlanır. Bir listede kimlik yerine düz metin yazılırsa (ör. henüz fişi olmayan bir yazar adı) site onu bağlantısız gösterir.

Metin içi bağlantılar kendiliğinden kurulur (adı genel bir kelime olan fişlerde `otomatik_bag: false` yazılarak kapatılabilir). Bir fişin metninde başka bir fişin adı geçiyorsa (terim ve başlıklarda ekleriyle birlikte, kişilerde tam ad ya da soyadı, eserlerde başlık) ilk geçtiği yer o fişe bağlanır. Bağlantının üzerine gelindiğinde kısa bir önizleme kartı açılır.

Ortak alanlar: `tur`, `kimlik` (dosya adıyla aynı), `imza`, `durum` (`taslak` | `yayinda`), `guncelleme` (YYYY-AA-GG). Taslak fişler yayımlanmaz.

## Kavram (`content/kavramlar/`)

Zorunlu: `terim`, `ingilizce`, `kisa_tanim`, metin (1-3 paragraf açıklama).

İsteğe bağlı: `diger_karsiliklar`, `klasik_gelenekte`, `ilgili_terimler`, `ilgili_kisiler`, `ilgili_eserler`, `basliklar`, `kaynaklar`.

`kisa: true` yalnızca kısa tanımı yazılmış kavramları gösterir. Bu kavramların sayfası vardır, ama adları metinlerde kendiliğinden bağlanmaz ve ilişki ağına girmez. Açıklama metni yazılınca satır kaldırılır; adı genel bir kelimeyse (ör. Ruh, İrade) yerine `otomatik_bag: false` yazılır. Başlıkların `temel_terimler` alanında kavramın kimliği (ör. `ilahi-gizlilik`) kullanılır.

`klasik_gelenekte` alanı iki parçadan oluşur: `basliklar` (klasik başlıklar, Latin harfli yazımla) ve `not` (benzerlik ve farkı açıklayan kısa metin). İçeriğinden emin olunmayan durumda alan boş bırakılır, sitede başlık görünür ama kutu boş kalır.

## Kişi (`content/kisiler/`)

Zorunlu: `ad`, `donem`, `kapsam` (`turkiye` | `uluslararasi`), `kisa_tanitim`.

İsteğe bağlı: `kurum`, `alanlar`, `basliklar`, `temel_gorusleri`, `eserleri`, `turkce_cevirileri`, `kaynaklar` (`"[künye](adres)"` biçiminde), `hakkinda_turkce`, `baglantilar`, metin.

Yaşayan Türk akademisyenler için yalnızca kamuya açık bilgiler kullanılır, fotoğraf konmaz.

İlişki ağı (`/ag/`) fişler arasındaki bütün bağlantılardan otomatik olarak çizilir. Güncel makaleler, etiketleri bir fişin adıyla (kişilerde soyadıyla) aynı olduğunda ağa girer.

Kişiler sayfasının "Türkiye akademisi" sekmesi (sütun başlıklarına basılarak sıralanabilir tablo) `content/turkiye_akademisi.yaml` dosyasından üretilir (ad, unvan, üniversite, fakülte, `durum: emekli`, YÖK profil kimliği, `yok_alan`). Listeye YÖK'te bilim alanı İlahiyat / Din Felsefesi olanlar ile İlahiyat / Felsefe ve Din Bilimleri ya da Sosyal, Beşeri ve İdari Bilimler / Felsefe alanında ilk anahtar kelimesi Din Felsefesi olanlar girer. YÖK taramasında çıkmayan ama alanın öncülerinden olan kişiler `elle: true` ile eklenir; bunlarda `kurum_kaynagi` bilginin kaynağını, `tanitim` (paragraflar boş satırla ayrılır) kısa tanıtımı, `hakkinda` (`kunye`, isteğe bağlı `baglanti`) hakkında yazılanları verir (şu an Turan Koç, Mehmet S. Aydın). Bir kişinin fişi yazıldığında listedeki adı fişe bağlanır. Ad fişteki `ad` ile aynı değilse listeye `kimlik` alanı eklenir.

## Eser (`content/eserler/`)

Zorunlu: `baslik`, `yazar`, `eser_turu` (`kitap` | `kitap-bolumu` | `makale` | `bildiri` | `tez`), `yil`, `yayin`.

İsteğe bağlı: `doi`, `baglanti` (DOI yoksa eserin çevrim içi adresi), `acik_erisim` (`evet` | `hayır` | `bilinmiyor`), `duzey` (`giris` | `ileri`), `turkce_cevirisi`, `ilgili_terimler`, `basliklar`, metin (tanıtım).

## Başlık (`content/basliklar/`)

Zorunlu: `ad`, `sira` (aynı düzeydeki başlıklar arasında gösterim sırası), `ust_baslik` (ana başlıkta boş, alt başlıkta bağlı olduğu başlığın kimliği), `ozet`.

Ana başlıkta ayrıca `kume` (`disiplin` | `tanri` | `bilgi-dil` | `insan-deger` | `din-bilim-kultur`). Kümeler yalnızca görsel ayraçtır, kendi sayfaları yoktur.

Sayfa düzeni bütün başlıklarda aynıdır: künye, giriş (metnin ilk `##` bölümünden önceki bir iki paragraf; yazılmamışsa `ozet`), İçindekiler, bölümler, çalışmalar. İçindekiler `icindekiler` alanından gelir (alt maddeler iç içe liste olarak yazılır, bir başlığın kimliği o sayfaya bağlanır). Bir maddeyle aynı adı taşıyan `##` bölümü yazıldığında madde kendiliğinden o bölüme bağlanır.

İsteğe bağlı: metin (en az iki `##` bölümü), `alt_basliklar` (fişi henüz olmayan alt başlıklar düz metin olarak yazılabilir), `temel_terimler`, `temel_kisiler`, `okuma_listesi` (`giris` ve `ileri`), `ilgili_basliklar`.

## Türkçe makaleler (DergiPark)

Eserler sayfası eser fişlerini ve `data/dergipark/` klasöründeki taramadan gelen Türkçe makaleleri tek listede gösterir. Liste konuya ve yayın türüne (kitap, makale, kitap tanıtımı, tercüme vb.) göre süzülür ve her derlemede yeniden üretilir. Makaleler ilişki ağına da eser düğümü olarak girer. Konu başlıkları sözlükten (`sozluk.yaml`) ve elle verilen kararlardan (`elle_tasnif.yaml`) gelir. Yanlış atanmış bir makale `elle_tasnif.yaml` dosyasına liste biçiminde karar yazılarak düzeltilir (ör. `karar: [din-dili]`); `karar: kapsam-disi` makaleyi listeden çıkarır. Kitap tanıtımı, çeviri ve söyleşiler `yayin_turu.yaml` dosyasında işaretlenir, konu başlıklarına katılmaz. Başlık yazımı hatalı olan makaleler `baslik_duzeltme.yaml` dosyasında düzeltilir. Başlık sayfasının sağ sütunu bütün başlıklarda aynıdır: temel kavramlar (`temel_terimler`), başlıca düşünürler (`temel_kisiler`), ilgili başlıklar, araştırmalar. Fişi olmayan kavram ve düşünürler düz metin olarak yazılır. Araştırmalar bölümünde o konudaki eserlere ve o konuda çalışan akademisyenlere giden iki bağlantı bulunur. Yazar adı Türkiye akademisi listesindeki bir adla eşleşirse listeye bağlanır.

## Akademisyen sayfaları

Türkiye akademisi listesindeki her kişi için `/kisiler/akademi/<ad>/` adresinde bir sayfa kendiliğinden üretilir. Sayfada YÖK kaydındaki unvan ve kurum, DergiPark makaleleri, makalelerin girdiği başlıklar, ortak yazarlar ve makale başlığında adı geçen düşünür fişleri yer alır. ORCID numaraları ayda bir `scripts/orcid_topla.py` ile yalnızca DergiPark makale sayfalarından toplanır (`data/orcid/`). İsimle arama yapılmaz. Bir kişide iki farklı numara görülürse numara atanmaz. Listeye elle yazılan `orcid` alanı toplanan numaradan önce gelir. ORCID kaydındaki eserlerden DergiPark listesinde olmayanlar sayfada ayrı bir bölümde gösterilir. Başlık sayfalarındaki "Türkiye'de bu konuda çalışanlar" bağlantısı Eserler sayfasındaki yazar listesine gider.

Listedeki kişilerin anahtar kelimesinde din felsefesi geçmeyen öteki DergiPark makaleleri de aylık hasatta yazar adına göre toplanır (`data/dergipark/akademisyen_makaleleri.jsonl`). Ad benzerliği yetmez. Bir makale ancak şu kanıtlardan biriyle kişiye bağlanır: DOI'si kişinin ORCID kaydında var, makale sayfasındaki ORCID kişininkiyle aynı, sayfadaki DergiPark profili kişinin kanıtlanmış profiliyle aynı ya da sayfadaki kurum kişinin YÖK'teki üniversitesiyle aynı (`scripts/akademisyen_siniflandir.py`). Doğrulanan makaleler aynı sözlükle başlıklara ayrılır. Konusu belli olanlar ağa ve eser listelerine girer, ötekiler yalnızca kişinin sayfasındaki "Diğer yayınları" bölümünde görünür. ORCID kaydındaki DOI'li eserler de aynı yolla ayrılır (`scripts/orcid_siniflandir.py`) ve yanlarında "ORCID" işaretiyle gösterilir.

Elle kararlar iki dosyadadır: `data/dergipark/akademisyen_elle.yaml` (makale kimliğine göre) ve `data/orcid/elle_tasnif.yaml` (DOI'ye göre). `karar: kapsam-disi` eseri yalnızca kişinin sayfasında bırakır, `karar: [başlık, ...]` konuyu düzeltir, `karar: yanlis-kisi` makaleyi tamamen çıkarır (DergiPark sayfasında başka birinin ORCID'i bağlanmış olabiliyor), `tur: kitap-tanitimi` türü düzeltir.

AVESİS kullanan üniversitelerdeki hocaların yayın listeleri ayda bir `scripts/avesis_topla.py` ile okunur (`data/avesis/`). Üniversitelerin AVESİS adresleri `data/avesis/kurumlar.yaml` dosyasındaki alan adlarından denenir. Profil adresi kişinin adından ve üniversitenin site haritasından bulunur. Profil sayfasındaki ad listedeki adla birebir aynı değilse profil alınmaz. Profil elle de bildirilebilir (`data/avesis/profiller.yaml`, kişi adı -> tam adres). Sitede zaten bulunan yayınlar (DergiPark, ORCID, eser fişleri) adlarına ve yıllarına göre ayıklanır. Kalanlar kişinin sayfasında "Diğer" sekmesinde görünür. AVESİS kayıtlarında anahtar kelime olmadığından, konusu adından açıkça anlaşılan yayınlar `data/avesis/elle_tasnif.yaml` dosyasında (yayın kimliğine göre) elle başlıklara bağlanır. Bunlar ağa ve eser listelerine "AVESİS" işaretiyle girer.

AVESİS'i olmayan hocaların kişisel sitelerinde yayın listesi varsa bir kez okunup `data/kisisel/yayinlar.json` dosyasına AVESİS ile aynı biçimde yazılır (şu an Recep Kılıç, recepkilic.net). Bu yayınlar aynı yolla ayıklanır, elle başlığa bağlananlar "Kişisel site" işaretiyle gösterilir. Bu liste kendiliğinden güncellenmez.

AVESİS'i ya da kişisel site listesi olmayan kişilerin yayınları YÖK Akademik'ten okunur (`data/yok/yayinlar.json`, 25 Ekim 2026; YÖK yurt dışı bağlantılarına kapalı olduğundan tarama Türkiye'deki bir bilgisayarın tarayıcısından yapılır ve kendiliğinden güncellenmez). AVESİS'i olan kişilerde YÖK kaydı AVESİS'ten aktarıldığı için kullanılmaz. YÖK listesinde kitap bölümlerinin adı yerine kitabın adı yazıldığından bölümler "kitabın içinde" künyesiyle gösterilir ve başlıklara bağlanmaz. Elle başlık kararları AVESİS ile aynı dosyadadır (`data/avesis/elle_tasnif.yaml`, `yok-` ile başlayan kimlikler); bu yayınlar "YÖK" işaretiyle gösterilir.

## Günün makalesi (content/makaleler.json)

Seçim kuralları (Abdullah Akgül'ün kararı, Kasım 2026):

- Makale yakın zamanda yayımlanmış olmalı. Sıra, makalenin DergiPark sayfasındaki yayım tarihine göre yeniden eskiye gider (`data/dergipark/yayim_tarihi.json`).
- Yazarlarından en az biri Türkiye akademisi listesinde (`content/turkiye_akademisi.yaml`) bulunmalı. Derleme, bugünden sonraki tanıtımlarda bu şartı denetler ve uymayan varsa uyarı verir.
- Tanıtım yalnızca makalenin kendi özetine dayanır; özeti olmayan makale seçilmez.
- Alanlar: `date` yayım tarihi, `gun` sitede gösterileceği gün, `doi` ya da `url`, `open_access`, `lead`, `summary_tr`, `why_tr`, `tags`.

Seçim kendiliğinden yapılır: `scripts/gunun_makalesi_sec.py` her akşam 17.20'de (`.github/workflows/gunun-makalesi.yml`) bugünden 10 gün ilerisine kadar boş günleri doldurur. İki havuz taranır: anahtar kelimesinde din felsefesi geçen makaleler (`din_felsefesi.jsonl`) ve listedeki hocaların makaleleri (`akademisyen_makaleleri.jsonl`). İkisinde de bir başlığa bağlanmış (konulu) olmak, kitap tanıtımı ya da çeviri olmamak, Türkçe özetinin bulunması ve yazarlardan birinin listede olması aranır. Her ayın başındaki hasatla gelen yeni liste (en yeni aylık hasat penceresindeki makaleler) kuyrukta öne alınır. Yeni liste bitince sıra, yayım tarihine göre yeniden eskiye, eski makalelerle sürer. Bugün ve yarın sabittir, yarından sonrası her çalışmada bu sıraya göre yeniden dizilir. Betik tanıtım yazmaz: makalenin kendi Türkçe özeti "Makalenin kendi Türkçe özeti" notuyla gösterilir ve kayıt `"otomatik": true` ile işaretlenir. Elle yazılmış tanıtımlar kuyrukta kalır, sırası tarihe göre değişebilir. Aday sayısı 14'ün altına inerse iş akışı issue açar.
