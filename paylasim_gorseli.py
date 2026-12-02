"""Paylaşım görselleri: bağlantı X, WhatsApp vb. yerlerde paylaşıldığında görünen 1200x630 kart."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

KOK = Path(__file__).parent
YAZI = KOK / "fontlar" / "EBGaramond.ttf"
EGIK = KOK / "fontlar" / "EBGaramond-Italic.ttf"
KAGIT, MUREKKEP, SOLUK, ALTIN, CIZGI = "#eef0f3", "#22262c", "#5c6370", "#76581a", "#d2d7df"
LACIVERT, LOGO_ALTIN = "#23446e", "#c9a14a"


def _tirnak(metin: str) -> str:
    """Düz çift tırnakları tipografik tırnaklara çevirir: "Gizli Teoloji" -> “Gizli Teoloji”."""
    cikti, ac = [], True
    for h in metin:
        if h == '"':
            cikti.append("“" if ac else "”")
            ac = not ac
        else:
            cikti.append(h)
    return "".join(cikti)
G, Y = 1200, 630


def _font(yol, boy, kalinlik="Medium"):
    f = ImageFont.truetype(str(yol), boy)
    try:
        f.set_variation_by_name(kalinlik)
    except Exception:  # noqa: BLE001
        pass
    return f


def _sar(ciz, metin, font, genislik, en_cok):
    satirlar, satir = [], ""
    for k in metin.split():
        dene = (satir + " " + k).strip()
        if ciz.textlength(dene, font=font) <= genislik:
            satir = dene
        else:
            satirlar.append(satir)
            satir = k
    satirlar.append(satir)
    if len(satirlar) > en_cok:
        satirlar = satirlar[:en_cok]
        while ciz.textlength(satirlar[-1] + "…", font=font) > genislik and " " in satirlar[-1]:
            satirlar[-1] = satirlar[-1].rsplit(" ", 1)[0]
        satirlar[-1] += "…"
    return satirlar


def kart(hedef: Path, ust: str, baslik: str, alt: str = ""):
    baslik, alt = _tirnak(baslik), _tirnak(alt)
    im = Image.new("RGB", (G, Y), KAGIT)
    c = ImageDraw.Draw(im)
    x = 90
    # Alttaki 150 px sitenin kimliğini taşır: lacivert bant, üst kenarında altın çizgi. X başlık etiketini
    # bu bölgeye bindirir; iOS uygulamasında etiket gösterilmediğinde de bölge boş bir alan gibi durmaz.
    c.rectangle([0, Y - 150, G, Y], fill=LACIVERT)
    c.rectangle([0, Y - 150, G, Y - 147], fill=LOGO_ALTIN)
    c.rectangle([0, 0, G, 6], fill=LACIVERT)
    c.text((x, 92), ust, font=_font(EGIK, 34, "Regular"), fill=ALTIN)
    boy = 66 if len(baslik) < 70 else 56 if len(baslik) < 110 else 48
    fb = _font(YAZI, boy)
    y = 150
    for s in _sar(c, baslik, fb, G - 2 * x, 3):
        c.text((x, y), s, font=fb, fill=MUREKKEP)
        y += int(boy * 1.18)
    if alt and y + 52 <= Y - 150 - 90:  # alt satıra yer yoksa (üç satırlık uzun başlık) atlanır
        fa = _font(EGIK, 30, "Regular")
        for s in _sar(c, alt, fa, G - 2 * x, 1):
            c.text((x, y + 14), s, font=fa, fill=SOLUK)
            y += 38
    # X, büyük bağlantı kartlarında sayfa başlığını görselin sol altına koyu bir etiketle bindirir (en çok alttaki ~120 px).
    # Bu yüzden alt şerit (çizgi, logo, alan adı) bu bölgenin üstünde durur.
    ab = Y - 150  # alt şeridin alt kenarı
    c.line([x, ab - 94, G - x, ab - 94], fill=CIZGI, width=2)
    c.line([x, ab - 88, G - x, ab - 88], fill=CIZGI, width=1)
    logo_yolu = KOK / "static" / "img" / "logo-512.png"
    yx = x
    if logo_yolu.exists():
        logo = Image.open(logo_yolu).convert("RGBA").resize((54, 54), Image.LANCZOS)
        im.paste(logo, (x, ab - 72), logo)
        yx = x + 70
    c.text((yx, ab - 72), "Din Felsefesi", font=_font(YAZI, 38), fill=MUREKKEP)
    f2 = _font(EGIK, 28, "Regular")
    sag = "dinfelsefesi.com.tr"
    c.text((G - x - c.textlength(sag, font=f2), ab - 68), sag, font=f2, fill=SOLUK)
    hedef.parent.mkdir(parents=True, exist_ok=True)
    im.save(hedef, optimize=True)
