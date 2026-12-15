import numpy as np

from anonymizer.detectors.text import OcrTextDetector, find_sensitive, iban_valid

# Données fictives : IBAN d'exemple publics (format valide, comptes inexistants)
VALID_IBAN_FR = "FR76 3000 6000 0112 3456 7890 189"
VALID_IBAN_MA = "MA64 0115 1900 0001 2050 0053 4921"


def labels(text):
    return sorted({label for label, _ in find_sensitive(text)})


def test_iban_checksum():
    assert iban_valid(VALID_IBAN_FR)
    assert iban_valid(VALID_IBAN_MA)
    assert not iban_valid("FR76 3000 6000 0112 3456 7890 188")  # un chiffre changé


def test_iban_followed_by_uppercase_word():
    hits = find_sensitive(f"IBAN {VALID_IBAN_FR} BANQUE")
    assert ("iban", VALID_IBAN_FR.replace(" ", "")) in hits


def test_email_phone_cin():
    assert labels("Contact : jean.dupont+test@example.org") == ["email"]
    assert labels("Tél 06 12 34 56 78") == ["phone"]
    assert labels("Tél +212 6 12 34 56 78") == ["phone"]
    assert labels("CIN : AB123456") == ["cin"]


def test_email_cut_by_frame_edge():
    # La caméra coupe la ligne : l'extension (ou le domaine) manque, l'adresse reste identifiante.
    assert labels("Contact : amine.bennani@exemp") == ["email"]
    assert labels("Contact : amine.bennani@exemple.") == ["email"]
    assert labels("ennani@exemple.ma") == ["email"]


def test_no_false_hit_on_plain_text():
    assert find_sensitive("Réunion à 14h, salle 12, budget 2026") == []


def test_ocr_detector_masks_only_sensitive_lines():
    lines = [("Bonjour", (0, 0, 50, 10), 0.99), ("mail: a.b@x.ma", (0, 20, 80, 10), 0.9)]
    dets = OcrTextDetector(lambda img: lines).detect(np.zeros((40, 100, 3), np.uint8))
    assert [(d.box, d.label) for d in dets] == [((0, 20, 80, 10), "email")]
