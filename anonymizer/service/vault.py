"""EF8 : originaux chiffrés le temps de la revue (AES-256-GCM).

Optionnel : sans ANON_ORIGINALS_KEY, les originaux sont supprimés dès le traitement.
Le chiffré est lié à son job et à son fichier (données associées) : on ne peut pas le
déplacer vers un autre job pour le faire déchiffrer. Ils sont détruits dès la décision de revue,
ou tout de suite si le job n'a pas besoin de revue.
Générer une clé : python -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
shortcut: une clé unique dans l'environnement ; en production, la tenir dans un KMS/Vault.
"""

import base64
import binascii
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def parse_key(text: str) -> bytes | None:
    if not text:
        return None
    try:
        key = base64.urlsafe_b64decode(text)
    except (binascii.Error, ValueError):
        key = b""
    if len(key) != 32:
        raise RuntimeError("ANON_ORIGINALS_KEY : 32 octets encodés en base64 url")
    return key


def seal(key: bytes, data: bytes, aad: str) -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, data, aad.encode())


def unseal(key: bytes, blob: bytes, aad: str) -> bytes:
    """Lève cryptography.exceptions.InvalidTag si la clé, le contexte ou le contenu ne correspondent pas."""
    return AESGCM(key).decrypt(blob[:12], blob[12:], aad.encode())
