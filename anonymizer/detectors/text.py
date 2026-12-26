"""Texte sensible : OCR + règles regex validées + NER (EF2). Moteur OCR injectable ; par défaut
RapidOCR (modèles PaddleOCR en ONNX, sans paddlepaddle). NER optionnel : spaCy, modèle français."""

import re
from collections.abc import Callable

import numpy as np

from . import Detection

# Extension facultative : une adresse coupée par le bord du cadre (« nom@exemp ») reste masquée.
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]*)*")
# L'OCR lit souvent « @ » comme « 0 », « Q » ou « © » : on accepte ces lectures devant un domaine.
EMAIL_OCR = re.compile(
    r"[a-z][\w.+-]*?(?:[0Q©®]|(?<=\d)o)\s?[a-z][\w-]*\.(?:ma|com|fr|org|net|edu|gov|io|info|co)\b",
    re.IGNORECASE,
)
# Mobile/fixe marocain : 0X XX XX XX XX ou +212 X XX XX XX XX
PHONE_MA = re.compile(r"(?<![\w+])(?:\+212[\s.-]?|0)[5-7](?:[\s.-]?\d){8}(?!\d)")
# Numéro étranger : indicatif « + », ou n'importe quelle suite de chiffres annoncée par « Tél ».
PHONE_INTL = re.compile(
    r"\+\s?\(?\d{1,4}\)?(?:[\s.-]?\(?\d\)?){6,12}(?!\d)|\bt[eé]l\w*\.?\s*:?\s*[+(\d][\d\s().-]{6,}",
    re.IGNORECASE,
)
# CIN marocaine : 1 ou 2 lettres puis 5 à 6 chiffres. Pas de \b devant : l'OCR colle souvent les
# mots (« CINJ106083 »).
CIN = re.compile(r"[A-Z]{1,2}\d{5,6}(?!\d)")
# Zone lisible par machine (CNIE, passeport) : nom, naissance et numéro sur 2 ou 3 lignes de 30 à 44
# caractères. Au moins deux chevrons, ou une longue suite sans espace quand la ligne n'en a pas.
MRZ = re.compile(r"(?=(?:[A-Z0-9]*[<«]){2})[A-Z0-9<«]{20,}")
MRZ_PLAIN = re.compile(r"(?<!\S)(?=[A-Z]*\d)[A-Z0-9<«]{28,}(?!\S)")
IBAN_CANDIDATE = re.compile(r"(?<!\d)[A-Z]{2}\d{2}(?: ?[A-Z0-9]){10,32}\b")

# Plaques marocaines, lues par l'OCR (qui ne lit pas l'arabe : la lettre sort en « | », « 1 », « I »
# ou disparaît). On exige que TOUTE la ligne soit une plaque, sinon les dates seraient masquées.
_SEP = r"\s*[|/\\\-\[\]:.]\s*"
# Entre série et préfecture : 1 à 3 éléments parmi séparateurs, lettre (latine ou arabe) et « 1 »/« l »
# isolés (un « | » mal lu). Un « 1 » collé aux chiffres n'en fait pas partie : « 1234516 » n'est pas
# une plaque.
_MIDDLE = r"(?:\s*(?:[|/\\\-\[\]:.!]|[\u0621-\u064A]|[A-Z]{1,2}|(?<=\s)[1l](?=\s))\s*){1,3}"
PLATE_MA = [
    # Standard : 12345 | ب | 6  (série 1-5 chiffres, lettre, préfecture 1-2 chiffres)
    re.compile(rf"\d{{1,5}}{_MIDDLE}\d{{1,2}}"),
    # Immatriculation provisoire : WW 123456
    re.compile(r"(?:WW\s*-?\s*\d{4,6}|\d{4,6}\s*-?\s*WW)"),
    # Corps diplomatique / consulaire : 12 CD 34, 123-CMD-1
    re.compile(rf"\d{{1,4}}(?:{_SEP}|\s*)(?:CD|CMD|CC|PAT)(?:{_SEP}|\s*)\d{{1,3}}"),
]


def plate_ma(text: str) -> bool:
    t = text.strip().upper()
    return 4 <= len(t) <= 16 and any(rx.fullmatch(t) for rx in PLATE_MA)


def iban_valid(s: str) -> bool:
    s = s.replace(" ", "").upper()
    if not 15 <= len(s) <= 34 or not s.isalnum():
        return False
    digits = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
    return int(digits) % 97 == 1


# Adresse marocaine : un mot de voie suivi d'au moins un mot (« 12, rue Ibn Sina », « Hay Riad »).
ADDRESS = re.compile(
    r"\b(?:rue|avenue|av\.|bd|boulevard|hay|quartier|lotissement|r[ée]sidence|imm(?:euble)?|appt|"
    r"appartement|derb|douar)\b\.?\s+[\w'-]+",
    re.IGNORECASE,
)
# Champ d'identité d'un document (« Nom : », « Né le : ») : la valeur qui suit est personnelle.
# Utile car l'OCR rend souvent les noms en capitales, que le NER ne reconnaît pas.
IDENTITY_FIELD = re.compile(
    r"\b(?:nom|pr[ée]noms?|n[ée]e?\s+le|date\s+de\s+naissance|lieu\s+de\s+naissance|adresse|"
    r"titulaire)\s*[:：]",
    re.IGNORECASE,
)

Ner = Callable[[str], list[str]]  # texte -> noms de personnes trouvés


def spacy_ner(model: str = "fr_core_news_sm") -> Ner:
    """Lève ImportError/OSError si l'extra `ner` n'est pas installé."""
    import spacy

    nlp = spacy.load(model, exclude=["parser", "lemmatizer", "morphologizer", "attribute_ruler"])
    return lambda text: [e.text for e in nlp(text).ents if e.label_ == "PER" and _looks_like_name(e.text)]


def _looks_like_name(span: str) -> bool:
    """Sur une ligne courte sans contexte, le petit modèle voit des personnes partout (« Salle B2 »,
    « Livraison ») : on exige au moins deux mots alphabétiques commençant par une capitale."""
    words = span.replace("-", " ").replace("'", " ").split()
    return len(words) >= 2 and all(w.isalpha() and w[0].isupper() for w in words)


def find_sensitive(text: str, ner: Ner | None = None) -> list[tuple[str, str]]:
    hits = [
        (label, m.group())
        for label, rx in (("email", EMAIL), ("email", EMAIL_OCR), ("phone", PHONE_MA), ("phone", PHONE_INTL), ("cin", CIN),
                          ("adresse", ADDRESS), ("identite", IDENTITY_FIELD))
        for m in rx.finditer(text)
    ]
    hits += [("mrz", m.group()) for m in MRZ.finditer(text.replace(" ", ""))]  # l'OCR y met des espaces
    hits += [("mrz", m.group()) for m in MRZ_PLAIN.finditer(text)]
    hits += [("personne", name) for name in (ner(text) if ner else [])]
    for m in IBAN_CANDIDATE.finditer(text):
        compact = m.group().replace(" ", "")
        # Le candidat peut avaler un mot en majuscules qui suit : on garde le plus long préfixe valide.
        for n in range(len(compact), 14, -1):
            if iban_valid(compact[:n]):
                hits.append(("iban", compact[:n]))
                break
    return hits


OcrEngine = Callable[[np.ndarray], list[tuple[str, tuple[int, int, int, int], float]]]


def rapid_ocr() -> OcrEngine:
    """Lève ImportError si l'extra `ocr` n'est pas installé."""
    from rapidocr_onnxruntime import RapidOCR

    engine = RapidOCR()

    def run(img: np.ndarray):
        result, _ = engine(img)
        lines = []
        for points, text, score in result or []:
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            x0, y0 = int(min(xs)), int(min(ys))
            lines.append((text, (x0, y0, int(max(xs)) - x0, int(max(ys)) - y0), float(score)))
        return lines

    return run


class OcrTextDetector:
    """Masque toute ligne OCR qui contient une donnée sensible. ocr(img) -> [(texte, boîte, score)]."""

    def __init__(self, ocr: OcrEngine, name: str = "ocr+regex", ner: Ner | None = None):
        self._ocr = ocr
        self._ner = ner
        self.name = name

    def detect(self, img: np.ndarray) -> list[Detection]:
        out = []
        for text, box, score in self._ocr(img):
            if plate_ma(text):
                out.append(Detection("plate", box, score, self.name, label="plaque-ma"))
                continue
            labels = sorted({label for label, _ in find_sensitive(text, self._ner)})
            if labels:
                out.append(Detection("text", box, score, self.name, label=",".join(labels)))
        return out
