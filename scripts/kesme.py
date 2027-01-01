"""YÖK ve AVESİS kayıtlarında düşmüş kesme ve izafet işaretlerini geri koyar ("Tanrı nın" -> "Tanrı'nın",
"Vahdet i Vücûd" -> "Vahdet-i Vücûd").

İki kaynak: content/kesme_sozlugu.yaml (gözle okunup onaylanmış yazılışlar) ve karışma ihtimali olmayan -nın/-ın ekleri
için genel kural. "de, da, ya, in" gibi başka anlamı da olabilen ekler yalnızca sözlükte varsa düzeltilir."""
import re
from pathlib import Path

import yaml

SOZLUK = Path(__file__).resolve().parent.parent / "content" / "kesme_sozlugu.yaml"
_HAZIR = None
_GENEL = re.compile(r"(?<![\w'’])([A-ZÇĞİÖŞÜÂÎÛ][\w\-]*[^\W\d_]) ([Nn][ıiuü]n|ın|ün)(?![\w'’\-])")
_YABANCI = re.compile(r"\b(the|of|and|li|der|und)\b", re.I)


def _hazirla():
    global _HAZIR
    d = (yaml.safe_load(SOZLUK.read_text(encoding="utf-8")) or {}) if SOZLUK.exists() else {}
    esle = {x: re.sub(r" (?=\w+$)", "'", x) for x in d.get("ekler") or []} | (d.get("tam") or {})
    desen = re.compile(r"(?<![\w'’])(" + "|".join(re.escape(x) for x in sorted(esle, key=len, reverse=True))
                       + r")(?![\w'’\-])(?! da\b)") if esle else None
    _HAZIR = (desen, esle)


def kesme_duzelt(t: str) -> str:
    if _HAZIR is None:
        _hazirla()
    desen, esle = _HAZIR
    if desen:
        turkce = bool(re.search(r"[çğıöşüÇĞİÖŞÜâîûÂÎÛ]", t))  # İngilizce başlıkta "Hick in" ek değildir
        t = desen.sub(lambda m: esle[m.group(1)] if turkce or not m.group(1).endswith(" in") else m.group(1), t)
    if not _YABANCI.search(t):
        t = _GENEL.sub(lambda m: f"{m.group(1)}'{m.group(2).lower()}", t)
    return t
