"""Métriques Prometheus, calculées depuis la base à chaque collecte.

Lire la base plutôt que compter en mémoire : l'API et les workers sont des processus séparés,
et la base est la seule vue complète. Rien de personnel : des comptes, des durées, des scores.
La distribution des scores par catégorie sert de signal de dérive : si la confiance moyenne
baisse, les images reçues ne ressemblent plus à celles pour lesquelles les seuils ont été réglés.
shortcut: relit tous les rapports à chaque collecte ; au-delà de quelques dizaines de milliers
de médias, tenir des agrégats dans une table.
"""

from collections import Counter

from prometheus_client.core import (
    CounterMetricFamily,
    GaugeMetricFamily,
    HistogramMetricFamily,
    SummaryMetricFamily,
)
from sqlalchemy import func, select

from .db import AuditLog, Job, Media, now

SCORE_BUCKETS = (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)


def _histogram(name, doc, scores_by_cat):
    h = HistogramMetricFamily(name, doc, labels=["category"])
    for cat, scores in sorted(scores_by_cat.items()):
        buckets = [(str(b), sum(s <= b for s in scores)) for b in SCORE_BUCKETS]
        h.add_metric([cat], buckets + [("+Inf", len(scores))], sum_value=sum(scores))
    return h


class DbCollector:
    def __init__(self, Session):
        self.Session = Session

    def collect(self):
        with self.Session() as s:
            jobs = GaugeMetricFamily("anonymizer_jobs", "Jobs par type et statut", labels=["kind", "status"])
            for kind, status, n in s.execute(select(Job.kind, Job.status, func.count()).group_by(Job.kind, Job.status)):
                jobs.add_metric([kind, status], n)
            yield jobs

            oldest = s.scalar(select(func.min(Job.created_at)).where(Job.status == "review"))
            age = (now() - oldest.replace(tzinfo=now().tzinfo)).total_seconds() if oldest else 0
            yield GaugeMetricFamily("anonymizer_review_oldest_seconds",
                                    "Âge du plus ancien job en attente de revue", value=age)

            events = CounterMetricFamily("anonymizer_audit_events", "Événements d'audit",
                                         labels=["action", "outcome"])
            for action, outcome, n in s.execute(
                    select(AuditLog.action, AuditLog.outcome, func.count())
                    .group_by(AuditLog.action, AuditLog.outcome)):
                events.add_metric([action, outcome], n)
            yield events

            statuses, scores, durations = Counter(), {}, []
            for (report,) in s.execute(select(Media.report)):
                durations.append(report.get("duration_ms", 0) / 1000)
                statuses.update(report.get("summary", {}).get("by_status", {}))
                for d in report.get("detections", []):
                    scores.setdefault(d["category"], []).append(d["score"])

        det = CounterMetricFamily("anonymizer_detections", "Détections par statut", labels=["status"])
        for status, n in sorted(statuses.items()):
            det.add_metric([status], n)
        yield det
        yield _histogram("anonymizer_detection_score", "Scores des détections (signal de dérive)", scores)
        yield SummaryMetricFamily("anonymizer_media_processing_seconds", "Durée de traitement par média",
                                  count_value=len(durations), sum_value=sum(durations))
