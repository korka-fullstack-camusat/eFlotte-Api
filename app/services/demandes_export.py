"""Export Excel des demandes chauffeurs (remontée, panne, vidange) — entêtes bleu Camusat."""
import io
from datetime import datetime, timezone

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..models.demande import NATURES_DEMANDE, STATUTS_DEMANDE, DemandeVehicule

BLEU = "003C71"            # bleu de l'interface (camublue-900)
COLONNES = [               # (entête, largeur)
    ("N°", 7), ("Reçue le", 17), ("Type de demande", 16), ("Nature (explication du chauffeur)", 46),
    ("Immatriculation", 16), ("Kilométrage (km)", 15), ("Position", 26), ("Technicien", 20),
    ("Chauffeur", 22), ("Téléphone", 16), ("Statut", 12), ("Commentaire", 40),
    ("Traitée par", 20), ("Mise à jour le", 17), ("Alerte e-mail envoyée le", 20),
]
COULEURS_STATUT = {"NOUVELLE": "DC2626", "EN_COURS": "B45309", "TRAITEE": "047857"}


def _date(d: datetime | None):
    """Excel n'accepte pas les fuseaux : heure de Dakar (UTC) sans fuseau."""
    if not d:
        return None
    return d.astimezone(timezone.utc).replace(tzinfo=None) if d.tzinfo else d


def demandes_excel(demandes: list[DemandeVehicule]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Demandes chauffeurs"
    ws.append([c for c, _ in COLONNES])
    fond = PatternFill("solid", fgColor=BLEU)
    trait = Side(style="thin", color="D1D5DB")
    bordure = Border(left=trait, right=trait, top=trait, bottom=trait)
    for i, (_, largeur) in enumerate(COLONNES, start=1):
        c = ws.cell(row=1, column=i)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = fond
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = bordure
        ws.column_dimensions[get_column_letter(i)].width = largeur
    ws.row_dimensions[1].height = 30

    zebre = PatternFill("solid", fgColor="EFF6FF")
    for n, d in enumerate(demandes, start=1):
        ws.append([
            d.id, _date(d.created_at), NATURES_DEMANDE.get(d.nature, d.nature), d.description or "",
            d.immatriculation, d.kilometrage, d.position, d.technicien,
            d.nom_chauffeur, d.telephone or "", STATUTS_DEMANDE.get(d.statut, d.statut), d.commentaire or "",
            d.traitee_par or "", _date(d.updated_at), _date(d.email_alerte_at),
        ])
        r = ws.max_row
        for col in range(1, len(COLONNES) + 1):
            c = ws.cell(row=r, column=col)
            c.border = bordure
            c.alignment = Alignment(vertical="top", wrap_text=col in (4, 7, 12))
            if n % 2 == 0:
                c.fill = zebre
        for col in (2, 14, 15):
            ws.cell(row=r, column=col).number_format = "DD/MM/YYYY HH:MM"
        ws.cell(row=r, column=6).number_format = "# ##0"
        ws.cell(row=r, column=11).font = Font(bold=True, color=COULEURS_STATUT.get(d.statut, "111827"))

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLONNES))}{max(ws.max_row, 1)}"
    sortie = io.BytesIO()
    wb.save(sortie)
    return sortie.getvalue()
