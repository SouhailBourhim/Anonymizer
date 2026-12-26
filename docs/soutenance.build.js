const pptxgen = require("pptxgenjs");
const pres = new pptxgen();
pres.layout = "LAYOUT_16x9";
pres.title = "Projet 8 — Anonymisation automatique d'images et de vidéos";

const C = { bg: "FFFFFF", primary: "1F4E79", accent: "2E75B6", body: "2D2D2D", muted: "777777",
  rule: "CCCCCC", highlight: "FFF2CC", alert: "C0392B", soft: "EBF3FA" };
const F = { face: "Arial", title: 24, h2: 20, body: 18, label: 15, cite: 12 };
const M = 0.5;
const OUT = process.argv[2];

function content(title, cite) {
  const s = pres.addSlide();
  s.background = { color: C.bg };
  s.addText(title, { x: M, y: 0.2, w: 9, h: 0.85, fontSize: F.title, fontFace: F.face,
    color: C.primary, bold: true, valign: "top", margin: 0 });
  s.addShape(pres.shapes.RECTANGLE, { x: M, y: 1.1, w: 9, h: 0.025, fill: { color: C.rule }, line: { color: C.rule } });
  if (cite) s.addText(cite, { x: M, y: 5.15, w: 9, h: 0.3, fontSize: F.cite, fontFace: F.face, color: C.muted, margin: 0 });
  return s;
}
function bullets(s, items, opts) {
  s.addText(items.map(([b, t]) => [
    { text: b, options: { bold: true, bullet: true } },
    { text: t, options: { breakLine: true } },
  ]).flat(), { fontSize: F.body, fontFace: F.face, color: C.body, paraSpaceAfter: 10,
    valign: "top", margin: 0, ...opts });
}

// 1. Titre
{
  const s = pres.addSlide();
  s.background = { color: C.primary };
  s.addText("Masquer au moindre doute, puis vérifier :\nanonymisation automatique d'images et de vidéos", {
    x: 0.7, y: 1.3, w: 8.6, h: 1.7, fontSize: 30, fontFace: F.face, color: "FFFFFF", bold: true, valign: "top", margin: 0 });
  s.addShape(pres.shapes.RECTANGLE, { x: 0.7, y: 3.25, w: 2.0, h: 0.04, fill: { color: C.accent }, line: { color: C.accent } });
  s.addText("Projet 8 · Soutenance", { x: 0.7, y: 3.4, w: 8.6, h: 0.4, fontSize: 16, fontFace: F.face, color: "A0BBDD", margin: 0 });
  s.addText("Souhail Bourhim  ·  [établissement, date]", { x: 0.7, y: 3.85, w: 8.6, h: 0.4, fontSize: 15, fontFace: F.face, color: "CADCFC", margin: 0 });
}

// 2. Problème
{
  const s = content("Une détection manquée est une fuite : le système doit masquer plus de 98 % des éléments identifiants");
  bullets(s, [
    ["Trois cibles : ", "visages, plaques (format marocain), texte sensible (email, téléphone, CIN, IBAN, noms, adresses)."],
    ["Asymétrie des erreurs : ", "un masque en trop coûte de l'utilité ; un oubli expose une personne."],
    ["Contraintes : ", "métadonnées supprimées, trace d'audit, revue humaine, loi 09‑08."],
  ], { x: M, y: 1.3, w: 9, h: 3.5 });
}

// 3. Approche : schéma du pipeline
{
  const s = content("Chaque doute est masqué et relu, et des détecteurs indépendants revérifient la sortie");
  const steps = [["Détecter", "YuNet · YOLO\nOCR + règles · NER"], ["Décider", "score ≥ 0,3 :\nmasqué"],
    ["Masquer", "boîte noire\npar défaut"], ["Vérifier", "Haar, YOLO, OCR\nsur la sortie"], ["Livrer", "sans EXIF\nrapport JSON/PDF"]];
  const w = 1.6, gap = 0.25, y = 1.55;
  steps.forEach(([t, d], i) => {
    const x = M + i * (w + gap);
    s.addShape(pres.shapes.RECTANGLE, { x, y, w, h: 1.5, fill: { color: i === 3 ? C.soft : "F5F7FA" }, line: { color: i === 3 ? C.accent : C.rule, pt: 1 } });
    s.addText(t, { x, y: y + 0.1, w, h: 0.4, fontSize: 17, fontFace: F.face, color: C.primary, bold: true, align: "center", margin: 0 });
    s.addText(d, { x, y: y + 0.55, w, h: 0.85, fontSize: 13, fontFace: F.face, color: C.body, align: "center", valign: "top", margin: 0 });
    if (i < steps.length - 1) s.addText("→", { x: x + w, y: y + 0.5, w: gap, h: 0.4, fontSize: 18, fontFace: F.face, color: C.muted, align: "center", margin: 0 });
  });
  bullets(s, [
    ["Zone grise (0,3–0,6) : ", "masquée et envoyée en revue DPO, jamais laissée en clair."],
    ["Résidu après remasquage : ", "job bloqué, rien n'est livré."],
  ], { x: M, y: 3.35, w: 9, h: 1.6 });
}

// 4. Détection
{
  const s = content("Chaque catégorie a deux détecteurs indépendants, pour que l'un rattrape l'autre",
    "Wu et al. (2023) ; Jocher & Qiu (2024) ; Li et al. (2022) ; Honnibal et al. (2020)");
  const head = { bold: true, color: "FFFFFF", fill: { color: C.primary } };
  const rows = [
    [{ text: "Catégorie", options: head }, { text: "Détecteur", options: head }, { text: "Second avis", options: head }],
    ["Visages", "YuNet (OpenCV Zoo)", "Haar"],
    ["Plaques", "YOLOv11n plaques, tuiles > 1 280 px", "OCR + format marocain"],
    ["Texte", "RapidOCR + règles validées (IBAN mod 97…)", "NER spaCy (noms)"],
  ];
  s.addTable(rows, { x: M, y: 1.35, w: 9, colW: [1.8, 4.0, 3.2], fontSize: 16, fontFace: F.face, color: C.body,
    border: { type: "solid", pt: 0.5, color: C.rule }, rowH: 0.55, valign: "middle" });
  s.addText("Noms en capitales (« BENNANI MOHAMED ») : le NER les rate, la règle « Nom : » les attrape.", {
    x: M, y: 3.9, w: 9, h: 0.6, fontSize: F.label, fontFace: F.face, color: C.body, italic: true, margin: 0 });
}

// 5. Résultat : rappel
{
  const s = content("Sur des jeux externes, les visages passent de 86 % à 99,8 % ; les plaques difficiles restent à 86,5 %",
    "Jeux synthétiques : Face Synthetics (Wood et al., 2021), plate-detector, FATURA2, DocXPand-25k. Images de test, sauf MRZ.");
  s.addChart(pres.charts.BAR, [
    { name: "Avant réglage", labels: ["Visages", "Plaques MA", "Téléphones", "MRZ"], values: [86.3, 68.5, 10.8, 2.2] },
    { name: "Après", labels: ["Visages", "Plaques MA", "Téléphones", "MRZ"], values: [99.8, 86.5, 100, 98.7] }], {
    x: M, y: 1.25, w: 5.4, h: 3.8, barDir: "col", chartColors: ["B8C4D0", C.accent], showValue: true,
    dataLabelFormatCode: "0.0", dataLabelFontSize: 11, dataLabelColor: C.body, showLegend: true, legendPos: "t", legendFontSize: 13,
    valAxisMinVal: 0, valAxisMaxVal: 120, valAxisMajorUnit: 20, valGridLine: { color: "E2E8F0", size: 0.5 }, catGridLine: { style: "none" },
    catAxisLabelFontSize: 15, valAxisLabelFontSize: 12, catAxisLabelColor: C.body, valAxisLabelColor: C.muted,
    showValAxisTitle: true, valAxisTitle: "Rappel (%)", valAxisTitleFontSize: 12, valAxisTitleColor: C.muted });
  s.addText("À retenir", { x: 6.0, y: 1.3, w: 3.5, h: 0.4, fontSize: F.h2, fontFace: F.face, color: C.accent, bold: true, margin: 0 });
  bullets(s, [
    ["Objectif 98 % : ", "non atteint sur plaques inclinées et textes en anglais."],
    ["Prix : ", "marge visage de 40 %, sur-masquage ≈ 65 %."],
    ["Jeu interne : ", "100 % (86 zones), contrôlé en CI à chaque push."],
  ], { x: 6.0, y: 1.8, w: 3.5, h: 3.2, fontSize: 16 });
}

// 6. Robustesse
{
  const s = content("Seule la boîte noire résiste à toutes les attaques ; un flou léger est réidentifié à 100 %",
    "SFace, seuil cosinus 0,363 (Zhong et al., 2021) ; attaques : netteté, lissage (McPherson et al., 2016). 162 visages de synthèse.");
  s.addChart(pres.charts.BAR, [{ name: "Réidentification (%)", labels: ["Boîte noire", "Pixellisation", "Flou fort", "Flou léger", "En clair"],
    values: [0, 7.4, 1.2, 100, 100] }], {
    x: M, y: 1.25, w: 5.6, h: 3.8, barDir: "col", chartColors: [C.accent], showValue: true, dataLabelFormatCode: "0.0",
    dataLabelFontSize: 13, dataLabelColor: C.body, showLegend: false, valAxisMinVal: 0, valAxisMaxVal: 120, valAxisMajorUnit: 20,
    valGridLine: { color: "E2E8F0", size: 0.5 }, catGridLine: { style: "none" }, catAxisLabelFontSize: 12,
    valAxisLabelFontSize: 11, catAxisLabelColor: C.body, valAxisLabelColor: C.muted,
    showValAxisTitle: true, valAxisTitle: "Visages réidentifiés, pire attaque (%)", valAxisTitleFontSize: 11, valAxisTitleColor: C.muted });
  s.addText("Hasard : 5,8 % entre visages différents", { x: 1.25, y: 2.3, w: 2.6, h: 0.55, fontSize: 13, fontFace: F.face, color: "7A5200", bold: true,
    fill: { color: C.highlight }, line: { color: "E6C800", pt: 1 }, align: "center", valign: "middle", margin: 0 });
  s.addText("À retenir", { x: 6.4, y: 1.3, w: 3.1, h: 0.4, fontSize: F.h2, fontFace: F.face, color: C.accent, bold: true, margin: 0 });
  bullets(s, [
    ["Boîte noire : ", "0 % sur 162 visages."],
    ["Pixellisation et flou fort : ", "quelques rapprochements, proches du hasard."],
    ["D'où : ", "boîte noire par défaut."],
  ], { x: 6.4, y: 1.8, w: 3.1, h: 3.2, fontSize: 16 });
}

// 7. CI / sécurité
{
  const s = content("La chaîne CI bloque une baisse de rappel ou une faille avant toute publication de l'image");
  const stages = [["Code", "ruff · Bandit · pytest\npip-audit · gitleaks"], ["Qualité", "vrais modèles\nrappel ≥ 98 %"],
    ["Image", "SBOM Syft\nTrivy"], ["Attaque", "pile Compose\nZAP · Prometheus"], ["Publication", "GHCR (master)\nsignée Cosign"]];
  const w = 1.6, gap = 0.25, y = 1.5;
  stages.forEach(([t, d], i) => {
    const x = M + i * (w + gap);
    s.addShape(pres.shapes.RECTANGLE, { x, y, w, h: 1.45, fill: { color: "F5F7FA" }, line: { color: C.rule, pt: 1 } });
    s.addText(t, { x, y: y + 0.1, w, h: 0.4, fontSize: 16, fontFace: F.face, color: C.primary, bold: true, align: "center", margin: 0 });
    s.addText(d, { x, y: y + 0.55, w, h: 0.8, fontSize: 12, fontFace: F.face, color: C.body, align: "center", valign: "top", margin: 0 });
    if (i < stages.length - 1) s.addText("→", { x: x + w, y: y + 0.5, w: gap, h: 0.4, fontSize: 18, fontFace: F.face, color: C.muted, align: "center", margin: 0 });
  });
  bullets(s, [
    ["Service : ", "4 rôles, pas d'auto-validation, frein à la force brute, purge à 7 jours."],
    ["EF8 : ", "originaux chiffrés (AES-GCM) le seul temps de la revue."],
    ["Menaces : ", "modèle STRIDE ; note loi 09‑08 / RGPD."],
  ], { x: M, y: 3.2, w: 9, h: 1.9, fontSize: 17 });
}

// 8. Limites
{
  const s = content("Le rappel réel reste à mesurer : seules des plaques étrangères l'ont été sur photos (98,4 %)");
  bullets(s, [
    ["Données : ", "ni visages ni plaques marocaines réels ; textes en anglais : ≈ 50 %."],
    ["Arabe : ", "l'OCR ne le lit pas ; un nom en arabe sur une CIN n'est pas détecté."],
    ["Plaques : ", "réentraîné sur images générées : 100 % sur ce style, mais 61 % sur photos. Gardé en complément."],
    ["Vidéo : ", "≈ 0,5 s par image sur CPU ; image : 1,6 s."],
  ], { x: M, y: 1.3, w: 9, h: 3.7 });
}

// 9. Conclusions
{
  const s = pres.addSlide();
  s.background = { color: C.primary };
  s.addText("Conclusions", { x: M, y: 0.25, w: 9, h: 0.45, fontSize: 20, fontFace: F.face, color: "A0BBDD", margin: 0 });
  s.addShape(pres.shapes.RECTANGLE, { x: M, y: 0.75, w: 9, h: 0.04, fill: { color: C.accent }, line: { color: C.accent } });
  s.addText([
    { text: "1. Masquer au moindre doute, puis revérifier : ", options: { bold: true, breakLine: false } },
    { text: "99,8 % de rappel sur les visages de synthèse, 86,5 % sur les plaques difficiles.", options: { breakLine: true } },
    { text: "2. La boîte noire est le seul masque sûr : ", options: { bold: true, breakLine: false } },
    { text: "aucune réidentification sur 162 visages de synthèse.", options: { breakLine: true } },
    { text: "3. Prêt techniquement, pas encore validé : ", options: { bold: true, breakLine: false } },
    { text: "il manque un jeu réel annoté (visages, plaques marocaines, arabe).", options: { breakLine: true } },
  ], { x: M, y: 1.0, w: 9, h: 3.4, fontSize: 19, fontFace: F.face, color: "FFFFFF", paraSpaceAfter: 18, valign: "top", margin: 0 });
  s.addText("github.com/SouhailBourhim/Anonymizer", { x: M, y: 4.8, w: 9, h: 0.4, fontSize: 14, fontFace: F.face, color: "A0BBDD", margin: 0 });
}

// 10. Références
{
  const s = pres.addSlide();
  s.addText("Références", { x: M, y: 0.2, w: 9, h: 0.5, fontSize: 24, fontFace: F.face, color: C.primary, bold: true, margin: 0 });
  s.addShape(pres.shapes.RECTANGLE, { x: M, y: 0.75, w: 9, h: 0.025, fill: { color: C.rule }, line: { color: C.rule } });
  const refs = [
    "Honnibal, M., Montani, I., Van Landeghem, S. & Boyd, A. (2020). spaCy: Industrial-strength Natural Language Processing in Python. Zenodo.",
    "Jocher, G. & Qiu, J. (2024). Ultralytics YOLO11. Modèle plaques : morsetechlab/yolov11-license-plate-detection (Hugging Face).",
    "Lerouge, J. et al. (2024). DocXPand-25k: a large and diverse benchmark dataset for identity documents analysis. arXiv:2407.20662.",
    "Li, C. et al. (2022). PP-OCRv3: More Attempts for the Improvement of Ultra Lightweight OCR System. arXiv:2206.03001.",
    "Limam, M., Dhiaf, M. & Kessentini, Y. (2023). FATURA: A Multi-Layout Invoice Image Dataset. arXiv:2311.11856.",
    "Moutawwakil, I. plate-detector (plaques marocaines générées). github.com/IlyasMoutawwakil/plate-detector.",
    "McPherson, R., Shokri, R. & Shmatikov, V. (2016). Defeating Image Obfuscation with Deep Learning. arXiv:1609.00408.",
    "Wood, E. et al. (2021). Fake It Till You Make It: Face analysis in the wild using synthetic data alone. arXiv:2109.15102.",
    "Wu, W., Peng, H. & Yu, S. (2023). YuNet: A Tiny Millisecond-level Face Detector. Machine Intelligence Research, 20(5), 656–665.",
    "Zhong, Y. et al. (2021). SFace: Sigmoid-Constrained Hypersphere Loss for Robust Face Recognition. IEEE Transactions on Image Processing, 30, 2587–2598.",
    "Loi n° 09‑08 relative à la protection des personnes physiques à l'égard du traitement des données à caractère personnel (2009), Maroc.",
  ];
  s.addText(refs.map((r) => ({ text: r, options: { breakLine: true } })), {
    x: M, y: 0.9, w: 9, h: 4.5, fontSize: 12, fontFace: F.face, color: C.body, paraSpaceAfter: 4, valign: "top", margin: 0 });
}

pres.writeFile({ fileName: OUT }).then(() => console.log("écrit", OUT));
