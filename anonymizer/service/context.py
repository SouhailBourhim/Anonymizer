import threading

from ..detectors.factory import build_detectors
from ..policy import load_policy
from .db import make_sessionmaker
from .settings import Settings


class Context:
    """Ce que l'API et le worker partagent : configuration, base, politique, modèles chargés une fois."""

    def __init__(self, settings: Settings, detectors=None, verifiers=None):
        self.settings = settings
        self.Session = make_sessionmaker(settings.database_url)
        self.policy = load_policy(settings.policy_path)
        self._detectors, self._verifiers = detectors, verifiers
        # Les détecteurs OpenCV gardent un état (taille d'entrée) : un traitement à la fois par processus.
        self.lock = threading.Lock()

    def models(self):
        if self._detectors is None:
            self._detectors, self._verifiers = build_detectors(self.settings.models_dir, self.policy)
        return self._detectors, self._verifiers
