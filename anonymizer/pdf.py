"""EF7 : version PDF du rapport d'audit, pour le DPO. Même contenu que le JSON, rien de plus."""

from fpdf import FPDF
from fpdf.enums import XPos, YPos


def _t(v) -> str:
    # Polices PDF de base : latin-1 seulement (les accents français passent).
    return str(v).encode("latin-1", "replace").decode("latin-1")


class _Doc(FPDF):
    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", size=8)
        self.cell(0, 8, f"page {self.page_no()}/{{nb}}", align="C")

    def heading(self, text, size=12):
        self.set_font("Helvetica", "B", size)
        self.cell(0, 8, _t(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_font("Helvetica", size=9)

    def kv(self, rows):
        with self.table(col_widths=(45, 145), text_align="LEFT", first_row_as_headings=False) as t:
            for k, v in rows:
                t.row([_t(k), _t(v)])
        self.ln(2)

    def grid(self, head, rows):
        if not rows:
            self.cell(0, 6, "aucune", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            return
        with self.table(text_align="LEFT") as t:
            for r in [head, *rows]:
                t.row([_t(c) for c in r])
        self.ln(2)


def _section(doc: _Doc, r: dict) -> None:
    inp, out = r["input"], r["output"]
    video = "tracks" in r
    size = f"{inp['width']}x{inp['height']}" + (f", {inp['frames']} images à {inp['fps']} i/s" if video else "")
    review = r.get("review")
    doc.kv([
        ("Créé le", r["created_at"]),
        ("Outil", f"{r['tool']['name']} {r['tool']['version']}"),
        ("Modèles", ", ".join(r["models"])),
        ("Entrée", f"{inp['format']}, {size}"),
        ("SHA-256 entrée", inp["sha256"]),
        ("SHA-256 sortie", out["sha256"]),
        ("Métadonnées trouvées", ", ".join(r["metadata"]["found_in_input"]) or "aucune"),
        ("Métadonnées restantes", ", ".join(r["metadata"]["remaining_in_output"]) or "aucune"),
        ("Statuts", ", ".join(f"{k} : {v}" for k, v in r["summary"]["by_status"].items()) or "rien détecté"),
        ("Vérification croisée", ", ".join(f"{k} : {v}" for k, v in r["verification"].items())),
        ("Revue manuelle", f"{review['decision']} par l'utilisateur {review['by']} le {review['at']}, "
                           f"{review['added']} zone(s) ajoutée(s)" if review else
                           "requise" if r["summary"]["needs_review"] else "non requise"),
        ("Durée", f"{r['duration_ms']} ms"),
    ])
    if video:
        doc.grid(("piste", "catégorie", "type", "images", "score", "statut", "méthode"),
                 [(t["id"], t["category"], t["label"], f"{t['first_frame']}-{t['last_frame']}",
                   t["score"], t["status"], t["method"]) for t in r["tracks"]])
    else:
        doc.grid(("catégorie", "type", "boîte (x, y, l, h)", "score", "statut", "méthode", "modèle"),
                 [(d["category"], d["label"], ", ".join(map(str, d["box"])), d["score"], d["status"],
                   d["method"], d["model"]) for d in r["detections"]])


def render_pdf(report: dict, job_id: str = "") -> bytes:
    """`report` : rapport d'une image ou d'une vidéo, ou rapport de lot {"summary", "files"}."""
    doc = _Doc()
    doc.alias_nb_pages()
    doc.set_auto_page_break(True, 15)
    doc.add_page()
    doc.heading("Rapport d'anonymisation" + (f" - job {job_id}" if job_id else ""), 14)
    doc.set_font("Helvetica", size=9)
    if "files" in report:
        doc.kv([(k, v) for k, v in report["summary"].items()])
        for i, f in enumerate(report["files"], 1):
            doc.heading(f"Fichier {i} : {f['name']}", 11)
            _section(doc, f["report"])
    else:
        r = report
        doc.heading("Politique et seuils", 11)
        doc.kv([(c, f"bas {t['low']}, haut {t['high']}, méthode {r['policy']['methods'].get(c, '-')}")
                for c, t in r["policy"]["thresholds"].items()])
        doc.heading("Résultat", 11)
        _section(doc, r)
    return bytes(doc.output())
