"""
Exports des checklists véhicule (page /inspections) :
  - rapport_pdf      : un rapport complet en PDF (réponses, points critiques, photos, signature) ;
  - incidents_excel  : les points critiques non conformes de plusieurs rapports, en Excel.
"""
import base64
import io
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (
    Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from .checklist_modele import ITEMS, PHOTOS, SECTIONS, TYPES_RAPPORT, TYPES_REPONSE, est_non_conforme

FUSEAU = ZoneInfo("Africa/Dakar")
LOGO = Path(__file__).resolve().parents[1] / "static" / "camusat-logo.png"

BLEU = colors.HexColor("#003c71")
ROUGE = colors.HexColor("#dc2626")
ROUGE_CLAIR = colors.HexColor("#fee2e2")
AMBRE_CLAIR = colors.HexColor("#fef3c7")
VERT = colors.HexColor("#059669")
GRIS = colors.HexColor("#6b7280")
GRIS_CLAIR = colors.HexColor("#f3f4f6")

LIBELLES_TYPE = dict(TYPES_RAPPORT)
LIBELLES_PHOTO = dict(PHOTOS)


def _libelle_reponse(cle: str, valeur: str | None) -> str:
    options = dict(TYPES_REPONSE[ITEMS[cle]["type"]]["options"])
    return options.get(valeur or "", valeur or "—")


def _date(d: date | datetime | None, heure: bool = False) -> str:
    if not d:
        return "—"
    if isinstance(d, datetime):
        d = d.astimezone(FUSEAU) if d.tzinfo else d
        return d.strftime("%d/%m/%Y à %H:%M" if heure else "%d/%m/%Y")
    return d.strftime("%d/%m/%Y")


def _km(n: int | None) -> str:
    return f"{n:,}".replace(",", " ") + " km" if n is not None else "—"


def nom_fichier_pdf(rapport) -> str:
    plaque = "".join(c for c in rapport.immatriculation if c.isalnum())
    return f"checklist_{plaque}_{rapport.date_rapport:%Y-%m-%d}_{rapport.id}.pdf"


# ── PDF d'un rapport ────────────────────────────────────────────────────────

def rapport_pdf(rapport, photos: dict[str, bytes]) -> bytes:
    """`photos` : position → contenu de l'image (JPEG/PNG)."""
    styles = getSampleStyleSheet()
    s_normal = ParagraphStyle("n", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5, leading=11)
    s_petit = ParagraphStyle("p", parent=s_normal, fontSize=7.5, leading=9.5, textColor=GRIS)
    s_titre = ParagraphStyle("t", parent=s_normal, fontName="Helvetica-Bold", fontSize=13, leading=16, textColor=BLEU)
    s_section = ParagraphStyle("s", parent=s_normal, fontName="Helvetica-Bold", fontSize=10, leading=13,
                               textColor=BLEU, spaceBefore=8, spaceAfter=4)
    s_entete = ParagraphStyle("e", parent=s_normal, fontName="Helvetica-Bold", textColor=colors.white)
    s_centre = ParagraphStyle("c", parent=s_petit, alignment=TA_CENTER)

    def p(texte, style=s_normal):
        return Paragraph(str(texte).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                         .replace("\n", "<br/>"), style)

    elements = []

    # En-tête
    titre = [p("CHECKLIST INSPECTION / RESTITUTION D'UN VÉHICULE", s_titre),
             p(f"CGR 06.01.02.02.000-FRM · Rapport n° {rapport.id} · envoyé le {_date(rapport.created_at, True)}", s_petit)]
    if LOGO.is_file():
        entete = Table([[Image(str(LOGO), width=16 * mm, height=16 * mm), titre]], colWidths=[20 * mm, None])
    else:
        entete = Table([[titre]])
    entete.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    elements += [entete, Spacer(1, 4 * mm)]

    # Informations générales
    infos = [
        ("Type", LIBELLES_TYPE.get(rapport.type_rapport, rapport.type_rapport)),
        ("Date", _date(rapport.date_rapport)),
        ("Immatriculation", rapport.immatriculation),
        ("Véhicule", " ".join(x for x in (rapport.marque, rapport.modele) if x) or "—"),
        ("Chauffeur", rapport.nom_chauffeur),
        ("Filiale", rapport.filiale or "—"),
        ("Kilométrage", _km(rapport.kilometrage)),
        ("Visite technique", _date(rapport.visite_technique)),
    ]
    if rapport.nom_instructeur:
        infos.append(("Instructeur", rapport.nom_instructeur))
    lignes = []
    for i in range(0, len(infos), 2):
        ligne = []
        for libelle, valeur in infos[i:i + 2]:
            ligne += [p(libelle, s_petit), p(valeur)]
        lignes.append(ligne + [""] * (4 - len(ligne)))
    t = Table(lignes, colWidths=[28 * mm, 57 * mm, 28 * mm, 57 * mm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), GRIS_CLAIR),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    elements += [t, Spacer(1, 3 * mm)]

    # Synthèse
    if rapport.nb_critiques:
        texte, fond, couleur = (f"{rapport.nb_non_conformes} point(s) non conforme(s) dont {rapport.nb_critiques} "
                                "point(s) CRITIQUE(S) : immobilisation immédiate du véhicule.", ROUGE_CLAIR, ROUGE)
    elif rapport.nb_non_conformes:
        texte, fond, couleur = f"{rapport.nb_non_conformes} point(s) non conforme(s), aucun point critique.", AMBRE_CLAIR, colors.HexColor("#b45309")
    else:
        texte, fond, couleur = "Véhicule conforme : aucun point non conforme.", colors.HexColor("#d1fae5"), VERT
    synthese = Table([[p(texte, ParagraphStyle("sy", parent=s_normal, fontName="Helvetica-Bold", textColor=couleur))]])
    synthese.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), fond), ("BOX", (0, 0), (-1, -1), 0.6, couleur),
                                  ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    elements += [synthese, Spacer(1, 1 * mm),
                 Paragraph('<font color="#dc2626"><b>*</b></font> = point critique (à vérifier quotidiennement ; non conforme = immobilisation du véhicule)', s_petit)]

    # Sections du formulaire
    reponses = (rapport.reponses or {}).get("items") or {}
    autres = (rapport.reponses or {}).get("autres") or {}
    for section in SECTIONS:
        lignes = [[p("Point de contrôle", s_entete), p(section["question"], s_entete), p("Commentaire", s_entete)]]
        styles_lignes = [
            ("BACKGROUND", (0, 0), (-1, 0), BLEU),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#e5e7eb")),
            ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ]
        for i, (cle, libelle, critique) in enumerate(section["items"], start=1):
            rep = reponses.get(cle) or {}
            valeur = rep.get("valeur")
            nc = bool(valeur) and est_non_conforme(cle, valeur)
            gras = ParagraphStyle("g", parent=s_normal, fontName="Helvetica-Bold") if critique else s_normal
            couleur_rep = ROUGE if nc else VERT
            lignes.append([
                Paragraph(('<font color="#dc2626">* </font>' if critique else "")
                          + libelle.replace("&", "&amp;").replace("<", "&lt;"), gras),
                p(_libelle_reponse(cle, valeur), ParagraphStyle("r", parent=s_normal, fontName="Helvetica-Bold", textColor=couleur_rep)),
                p(rep.get("commentaire") or ""),
            ])
            if nc:
                styles_lignes.append(("BACKGROUND", (0, i), (-1, i), ROUGE_CLAIR if critique else AMBRE_CLAIR))
        table = Table(lignes, colWidths=[72 * mm, 32 * mm, 66 * mm], repeatRows=1)
        table.setStyle(TableStyle(styles_lignes))
        bloc = [p(section["titre"], s_section), table]
        if autres.get(section["cle"]):
            bloc += [Spacer(1, 1.5 * mm), p(f"Autres observations : {autres[section['cle']]}", s_petit)]
        elements.append(KeepTogether(bloc))

    # Commentaires généraux
    if rapport.commentaires:
        elements += [p("Commentaires", s_section), p(rapport.commentaires)]

    # Signature
    if rapport.signature and rapport.signature.startswith("data:image"):
        try:
            contenu = base64.b64decode(rapport.signature.split(",", 1)[1])
            img = ImageReader(io.BytesIO(contenu))
            larg, haut = img.getSize()
            ech = min(60 * mm / larg, 25 * mm / haut)
            elements.append(KeepTogether([
                p("Signature du chauffeur", s_section),
                Image(io.BytesIO(contenu), width=larg * ech, height=haut * ech, hAlign="LEFT"),
                p(rapport.nom_chauffeur, s_petit),
            ]))
        except Exception:
            pass

    # Photos (3 par ligne)
    cellules = []
    for position, libelle in PHOTOS:
        contenu = photos.get(position)
        if not contenu:
            continue
        try:
            img = ImageReader(io.BytesIO(contenu))
            larg, haut = img.getSize()
            l_max, h_max = 55 * mm, 42 * mm
            ech = min(l_max / larg, h_max / haut)
            cellules.append([Image(io.BytesIO(contenu), width=larg * ech, height=haut * ech), p(libelle, s_centre)])
        except Exception:
            cellules.append([p("(photo illisible)", s_centre), p(libelle, s_centre)])
    if cellules:
        lignes = []
        for i in range(0, len(cellules), 3):
            groupe = cellules[i:i + 3] + [["", ""]] * (3 - len(cellules[i:i + 3]))
            lignes += [[c[0] for c in groupe], [c[1] for c in groupe]]
        t = Table(lignes, colWidths=[57 * mm] * 3)
        t.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
        elements += [p("Photos du véhicule", s_section), t]

    def pied(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(GRIS)
        canvas.drawString(15 * mm, 9 * mm, f"eFlotte - Camusat · {rapport.immatriculation} · {_date(rapport.date_rapport)}")
        canvas.drawRightString(A4[0] - 15 * mm, 9 * mm, f"Page {doc.page}")
        canvas.restoreState()

    sortie = io.BytesIO()
    doc = SimpleDocTemplate(sortie, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=12 * mm, bottomMargin=15 * mm,
                            title=f"Checklist {rapport.immatriculation} du {_date(rapport.date_rapport)}",
                            author="eFlotte - Camusat")
    doc.build(elements, onFirstPage=pied, onLaterPages=pied)
    return sortie.getvalue()


# ── Excel des incidents (points critiques non conformes) ───────────────────

COLONNES_INCIDENTS = [
    ("N° rapport", 11), ("Date", 12), ("Heure", 8), ("Type", 12), ("Immatriculation", 15),
    ("Marque", 13), ("Modèle", 16), ("Filiale", 18), ("Chauffeur", 22), ("Kilométrage", 12),
    ("Section", 22), ("Point critique", 30), ("Réponse", 16), ("Commentaire du point", 34),
    ("Commentaires du rapport", 40),
]
TITRES_SECTIONS = {s["cle"]: s["titre"] for s in SECTIONS}


def lignes_incidents(rapports) -> list[list]:
    """Une ligne par point critique non conforme."""
    lignes = []
    for r in rapports:
        items = (r.reponses or {}).get("items") or {}
        for cle, info in ITEMS.items():
            rep = items.get(cle) or {}
            valeur = rep.get("valeur")
            if not (info["critique"] and valeur and est_non_conforme(cle, valeur)):
                continue
            cree = r.created_at.astimezone(FUSEAU) if r.created_at and r.created_at.tzinfo else r.created_at
            lignes.append([
                r.id, r.date_rapport, cree.strftime("%H:%M") if cree else "",
                LIBELLES_TYPE.get(r.type_rapport, r.type_rapport), r.immatriculation,
                r.marque or "", r.modele or "", r.filiale or "", r.nom_chauffeur, r.kilometrage,
                TITRES_SECTIONS.get(info["section"], info["section"]), info["libelle"],
                _libelle_reponse(cle, valeur), rep.get("commentaire") or "", r.commentaires or "",
            ])
    return lignes


def incidents_excel(lignes: list[list]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Incidents critiques"
    ws.append([c for c, _ in COLONNES_INCIDENTS])
    entete = PatternFill("solid", fgColor="003C71")
    for i, (_, largeur) in enumerate(COLONNES_INCIDENTS, start=1):
        cellule = ws.cell(row=1, column=i)
        cellule.font = Font(bold=True, color="FFFFFF")
        cellule.fill = entete
        cellule.alignment = Alignment(vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(i)].width = largeur
    rouge = Font(bold=True, color="DC2626")
    for ligne in lignes:
        ws.append(ligne)
        n = ws.max_row
        ws.cell(row=n, column=2).number_format = "DD/MM/YYYY"
        ws.cell(row=n, column=10).number_format = "# ##0"
        ws.cell(row=n, column=13).font = rouge
        for col in (12, 14, 15):
            ws.cell(row=n, column=col).alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLONNES_INCIDENTS))}{max(ws.max_row, 1)}"
    sortie = io.BytesIO()
    wb.save(sortie)
    return sortie.getvalue()
