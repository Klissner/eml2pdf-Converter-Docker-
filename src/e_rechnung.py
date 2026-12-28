# ************************************************************************************
# (c) 2026 by KSC www.ksc-llp.uk  
#     Michael Klissner – https://www.klissner.uk
# eml2pdf Converter – EML to PDF Converter | Paperless-ngx and DMS compatible
# eml2pdf Converter Version: see VERSION in src/main.py
#
# Homepage: www.klissner.uk                              Homepage: www.ksc-llp.uk
# Contact: https://www.klissner.uk/en/contact-me/        Contact: https://www.klissner.uk/de/kontakt-aufnehmen/
# 
# Donations and support:                                 Donations and support: 
# PayPal: https://www.paypal.com/donate?hosted_button_id=G8CZWPDCM3SNW
#
# Bank, Bitcoin and Lightning:       # https://www.ksc-llp.uk/donateyoutube                  
#
# License: MIT, see LICENSE.md
# ************************************************************************************

"""E-Rechnung (XRechnung / ZUGFeRD) fuer eml2pdf.

Grundsaetze (Beschluesse vom 2026-12-12):
  * Massgeblich ist der strukturierte Teil (XML). Er wird IMMER unveraendert und bytegleich
    in einem eigenen Mount (E_RECHNUNG_DIR) archiviert, auch wenn Darstellung/Pruefung scheitern.
  * ZUGFeRD (PDF mit eingebetteter XML): Original-PDF bleibt unangetastet, wird unveraendert
    weitergereicht; kein pypdf-Zusammenfuegen, keine Erzeugung von ZUGFeRD.
  * XRechnung (reine .xml): Paperless lehnt .xml ab -> Wrapper-PDF (lesbare Ansicht + unveraendert
    eingebettete XML) fuer Paperless, die nackte XML zusaetzlich im E-Rechnungs-Archiv.
  * Aufbewahrung: AUFBEWAHRUNG_JAHRE (feste Konstante). Ausgelaufene Jahrgaenge werden nur
    gemeldet, nie automatisch geloescht.
  * Keine Validierung (spaeter): im Nachweis steht "nicht validiert".
"""
import datetime
import hashlib
import io
import json
import logging
import os
import re
from html import escape
from pathlib import Path

from lxml import etree
from pypdf import PdfReader, PdfWriter

logger = logging.getLogger("eml2pdf")

AUFBEWAHRUNG_JAHRE = 8                       # feste Konstante, bewusst NICHT in config.json
E_RECHNUNG_DIR = Path("/app/archiv-e-rechnung")
AUDIT_NAME = "audit-log.jsonl"
WRAPPER_PREFIX = "E-Rechnung-Original_"

NS = {
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
    "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    "udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
}


class ERechnungArchivFehler(Exception):
    """E-Rechnung erkannt, aber sicheres Archivieren nicht moeglich (Mount fehlt, Schreibfehler).
    Die Mail wird dann NICHT verarbeitet und bleibt im Eingang liegen."""


# ------------------------------------------------------------------
# Hilfen
# ------------------------------------------------------------------

def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def safe_name(name, default="datei"):
    """Dateiname aus der Mail bereinigen (kein Pfad, keine Sonderzeichen)."""
    name = Path(str(name)).name
    name = re.sub(r"[^\w.\- ]", "_", name, flags=re.UNICODE).strip(" .")
    return name[:120] or default


def archiv_bereit(base=None):
    """True nur, wenn der E-Rechnungs-Ordner ein ECHTER Mount ist (sonst gehen die Dateien mit dem
    Container verloren)."""
    base = Path(base or E_RECHNUNG_DIR)
    try:
        if os.path.ismount(str(base)):
            return True
    except Exception:
        pass
    # os.path.ismount erkennt Bind-Mounts auf demselben Dateisystem nicht -> Mountpunkt-Liste des Kernels
    try:
        ziel = os.path.realpath(str(base))
        with open("/proc/self/mountinfo", encoding="utf-8") as fh:
            for line in fh:
                f = line.split()
                if len(f) > 4 and f[4].replace("\\040", " ") == ziel:
                    return True
    except Exception:
        pass
    return False


def _parser():
    # Mails sind nicht vertrauenswuerdig: keine Entities, kein DTD, kein Netzwerk (XXE-Schutz)
    return etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True,
                           dtd_validation=False, huge_tree=False)


def detect_format(data):
    """'UBL-Invoice' | 'UBL-CreditNote' | 'CII' | 'keine-E-Rechnung' | 'parse-fehler'"""
    try:
        root = etree.fromstring(data, _parser())
    except Exception:
        return "parse-fehler"
    q = etree.QName(root)
    if q.localname in ("Invoice", "CreditNote") and q.namespace and "ubl" in q.namespace.lower():
        return "UBL-" + q.localname
    if q.localname == "CrossIndustryInvoice":
        return "CII"
    return "keine-E-Rechnung"


def einvoices_in_pdf(pdf_bytes):
    """E-Rechnungs-XMLs, die in einem PDF eingebettet sind: [(name, bytes, format)]."""
    out = []
    if not pdf_bytes[:5] == b"%PDF-":
        return out
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes), strict=False)
        for name, lst in reader.attachments.items():
            for b in lst:
                fmt = detect_format(b)
                if fmt not in ("parse-fehler", "keine-E-Rechnung"):
                    out.append((name, bytes(b), fmt))
    except Exception as e:
        logger.debug(f"PDF-Anlagen nicht lesbar: {e}")
    return out


# ------------------------------------------------------------------
# Ansicht
# ------------------------------------------------------------------

def _t(el, path):
    r = el.xpath(path, namespaces=NS)
    if not r:
        return ""
    x = r[0]
    return (x.text or "").strip() if hasattr(x, "text") else str(x).strip()


TYPECODES = {
    "380": "Invoice", "381": "Credit note", "383": "Debit note", "384": "Corrected invoice",
    "389": "Self-billed invoice", "326": "Partial invoice",
    "751": "Invoice information (accounting)", "875": "Partial invoice (construction)",
    "876": "Partial final invoice (construction)", "877": "Final invoice (construction)",
}


def fmt_datum(s):
    """CII '20360305' bzw. UBL '2036-03-05' -> '05.03.2036'; alles andere unveraendert."""
    s = (s or "").strip()
    m = re.fullmatch(r"(\d{4})-?(\d{2})-?(\d{2})", s)
    if not m:
        return s
    try:
        datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return s                      # kein gueltiges Datum: unveraendert anzeigen
    return "%s.%s.%s" % (m.group(3), m.group(2), m.group(1))


def _art(code, default):
    code = (code or "").strip()
    if not code:
        return default
    return TYPECODES.get(code, "%s (TypeCode %s)" % (default, code))


def parse_view(data, fmt):
    """Anzeige-Felder aus UBL oder CII (nur Darstellung, keine Pruefung)."""
    root = etree.fromstring(data, _parser())
    v = {"format": fmt, "positionen": [], "anhaenge": []}
    if fmt.startswith("UBL"):
        v["art"] = _art(_t(root, "cbc:InvoiceTypeCode|cbc:CreditNoteTypeCode"),
                        "Credit note" if fmt.endswith("CreditNote") else "Invoice")
        v["nummer"] = _t(root, "cbc:ID")
        v["datum"] = fmt_datum(_t(root, "cbc:IssueDate"))
        v["faellig"] = fmt_datum(_t(root, "cbc:DueDate"))
        v["waehrung"] = _t(root, "cbc:DocumentCurrencyCode")
        v["verkaeufer"] = _t(root, "cac:AccountingSupplierParty/cac:Party/cac:PartyLegalEntity/cbc:RegistrationName") \
            or _t(root, "cac:AccountingSupplierParty/cac:Party/cac:PartyName/cbc:Name")
        v["kaeufer"] = _t(root, "cac:AccountingCustomerParty/cac:Party/cac:PartyLegalEntity/cbc:RegistrationName") \
            or _t(root, "cac:AccountingCustomerParty/cac:Party/cac:PartyName/cbc:Name")
        v["netto"] = _t(root, "cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount")
        v["steuer"] = _t(root, "cac:TaxTotal/cbc:TaxAmount")
        v["brutto"] = _t(root, "cac:LegalMonetaryTotal/cbc:PayableAmount")
        v["iban"] = _t(root, "cac:PaymentMeans/cac:PayeeFinancialAccount/cbc:ID")
        v["zahlungsreferenz"] = _t(root, "cac:PaymentMeans/cbc:PaymentID")
        for ln in root.xpath("cac:InvoiceLine|cac:CreditNoteLine", namespaces=NS):
            v["positionen"].append({
                "pos": _t(ln, "cbc:ID"), "name": _t(ln, "cac:Item/cbc:Name"),
                "menge": _t(ln, "cbc:InvoicedQuantity|cbc:CreditedQuantity"),
                "preis": _t(ln, "cac:Price/cbc:PriceAmount"),
                "summe": _t(ln, "cbc:LineExtensionAmount")})
        for a in root.xpath("cac:AdditionalDocumentReference/cac:Attachment/cbc:EmbeddedDocumentBinaryObject",
                            namespaces=NS):
            v["anhaenge"].append(a.get("filename") or "unnamed")
    else:
        tr = "rsm:SupplyChainTradeTransaction/"
        ha = tr + "ram:ApplicableHeaderTradeAgreement/"
        hs = tr + "ram:ApplicableHeaderTradeSettlement/"
        ms = hs + "ram:SpecifiedTradeSettlementHeaderMonetarySummation/"
        v["art"] = _art(_t(root, "rsm:ExchangedDocument/ram:TypeCode"), "Invoice")
        v["nummer"] = _t(root, "rsm:ExchangedDocument/ram:ID")
        v["datum"] = fmt_datum(_t(root, "rsm:ExchangedDocument/ram:IssueDateTime/udt:DateTimeString"))
        v["faellig"] = fmt_datum(_t(root, hs + "ram:SpecifiedTradePaymentTerms/ram:DueDateDateTime/udt:DateTimeString"))
        v["waehrung"] = _t(root, hs + "ram:InvoiceCurrencyCode")
        v["verkaeufer"] = _t(root, ha + "ram:SellerTradeParty/ram:Name")
        v["kaeufer"] = _t(root, ha + "ram:BuyerTradeParty/ram:Name")
        v["netto"] = _t(root, ms + "ram:TaxBasisTotalAmount")
        v["steuer"] = _t(root, ms + "ram:TaxTotalAmount")
        v["brutto"] = _t(root, ms + "ram:DuePayableAmount") or _t(root, ms + "ram:GrandTotalAmount")
        v["iban"] = _t(root, hs + "ram:SpecifiedTradeSettlementPaymentMeans/ram:PayeePartyCreditorFinancialAccount/ram:IBANID")
        v["zahlungsreferenz"] = _t(root, hs + "ram:PaymentReference")
        for ln in root.xpath(tr + "ram:IncludedSupplyChainTradeLineItem", namespaces=NS):
            v["positionen"].append({
                "pos": _t(ln, "ram:AssociatedDocumentLineDocument/ram:LineID"),
                "name": _t(ln, "ram:SpecifiedTradeProduct/ram:Name"),
                "menge": _t(ln, "ram:SpecifiedLineTradeDelivery/ram:BilledQuantity"),
                "preis": _t(ln, "ram:SpecifiedLineTradeAgreement/ram:NetPriceProductTradePrice/ram:ChargeAmount"),
                "summe": _t(ln, "ram:SpecifiedLineTradeSettlement/ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount")})
        for a in root.xpath(ha + "ram:AdditionalReferencedDocument/ram:AttachmentBinaryObject", namespaces=NS):
            v["anhaenge"].append(a.get("filename") or "unnamed")
    return v


_FONTS = None


def _fonts():
    """(normal, fett): DejaVu (im Image vorhanden), sonst Helvetica."""
    global _FONTS
    if _FONTS:
        return _FONTS
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    base = "/usr/share/fonts/truetype/dejavu/"
    try:
        pdfmetrics.registerFont(TTFont("ER-DV", base + "DejaVuSans.ttf"))
        pdfmetrics.registerFont(TTFont("ER-DV-B", base + "DejaVuSans-Bold.ttf"))
        _FONTS = ("ER-DV", "ER-DV-B")
    except Exception:
        _FONTS = ("Helvetica", "Helvetica-Bold")
    return _FONTS


def hinweis_text(art, ablage, sha, doppelt=False):
    ersatz = "This PDF is only a view."
    if art == "ZUGFeRD":
        kern = "E-invoice (ZUGFeRD); the embedded XML is authoritative"
    else:
        kern = "E-invoice (XRechnung); the XML is authoritative"
    s = f"{kern}. Original archived unchanged at {ablage}, SHA-256 {sha}. {ersatz}"
    if doppelt:
        s += " (Duplicate: the original was already archived.)"
    return s


def render_view_pdf(v, hinweis):
    """Lesbare Ansicht als PDF (reportlab/platypus). Nur Darstellung, nicht rechtsverbindlich."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    f, fb = _fonts()
    st = ParagraphStyle("n", fontName=f, fontSize=9, leading=12)
    sb = ParagraphStyle("b", parent=st, fontName=fb)
    sh = ParagraphStyle("h", parent=st, fontName=fb, fontSize=14, leading=18, spaceAfter=4)
    sn = ParagraphStyle("hint", parent=st, fontSize=8.5, leading=11, textColor=colors.HexColor("#333333"),
                        backColor=colors.HexColor("#eef3f8"), borderPadding=4)

    def p(txt, s=st):
        return Paragraph(escape(str(txt)), s)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=15 * mm, bottomMargin=15 * mm,
                            title="E-invoice %s - view" % v.get("nummer", ""), author="eml2pdf")
    el = [p("E-invoice %s – view (conversion)" % v.get("nummer", ""), sh), p(hinweis, sn), Spacer(1, 8)]
    kopf = [("Type", v.get("art")), ("Format", v.get("format")), ("Number", v.get("nummer")),
            ("Date", v.get("datum")), ("Due", v.get("faellig")), ("Currency", v.get("waehrung")),
            ("Seller", v.get("verkaeufer")), ("Buyer", v.get("kaeufer"))]
    t = Table([[p(k, sb), p(w or "")] for k, w in kopf], colWidths=[30 * mm, 150 * mm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                           ("TOPPADDING", (0, 0), (-1, -1), 2)]))
    el += [t, Spacer(1, 10), p("Line items", sb)]
    rows = [[p(h, sb) for h in ("Pos", "Description", "Qty", "Price", "Total")]]
    for x in v["positionen"]:
        rows.append([p(x["pos"]), p(x["name"]), p(x["menge"]), p(x["preis"]), p(x["summe"])])
    pt = Table(rows, colWidths=[12 * mm, 100 * mm, 20 * mm, 24 * mm, 24 * mm], repeatRows=1)
    pt.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#bbbbbb")),
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f0f0f0")),
                            ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    el += [pt, Spacer(1, 10)]
    summen = [("Net", v.get("netto")), ("Tax", v.get("steuer")), ("Amount due", v.get("brutto")),
              ("IBAN", v.get("iban")), ("Payment reference", v.get("zahlungsreferenz"))]
    t2 = Table([[p(k, sb), p(w or "")] for k, w in summen], colWidths=[40 * mm, 140 * mm])
    t2.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                            ("TOPPADDING", (0, 0), (-1, -1), 2)]))
    el.append(t2)
    if v["anhaenge"]:
        el += [Spacer(1, 8), p("Attachments embedded in the XML (not shown, only in the original XML): "
                               + ", ".join(v["anhaenge"]))]
    doc.build(el)
    return buf.getvalue()


def make_wrapper_pdf(view_pdf, xml_bytes, attach_name, titel=""):
    """Wrapper: Ansicht + unveraendert eingebettete XML (eigener Anhangsname, nicht factur-x.xml)."""
    w = PdfWriter()
    w.append(PdfReader(io.BytesIO(view_pdf)))
    w.add_attachment(attach_name, xml_bytes)
    w.add_metadata({"/Title": titel or "E-invoice view", "/Subject": "eml2pdf e-invoice view (wrapper)"})
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


# ------------------------------------------------------------------
# Archiv, Nachweis, Aufbewahrung
# ------------------------------------------------------------------

def find_existing(base, sha):
    """Pfad einer bereits archivierten Datei mit diesem SHA-256 (ueber alle Jahrgaenge) oder None."""
    for p in sorted(Path(base).glob("*/*/*.sha256")):
        try:
            if p.read_text(encoding="utf-8").split()[0] == sha:
                return p.with_suffix("")
        except Exception:
            continue
    return None


def store_file(base, data, name, now=None):
    """Legt data bytegleich unter base/JJJJ/MM/name ab (+ .sha256, beide 0444).
    Gibt (pfad, sha, status) zurueck; status 'neu' | 'bereits-vorhanden' (gleicher Inhalt).
    Ein vorhandenes Original wird nie ueberschrieben: bei gleichem Namen und anderem Inhalt
    bekommt die neue Datei ein Hash-Suffix."""
    now = now or datetime.date.today()
    h = sha256_hex(data)
    existing = find_existing(base, h)
    if existing:
        return existing, h, "bereits-vorhanden"
    d = Path(base) / ("%04d" % now.year) / ("%02d" % now.month)
    d.mkdir(parents=True, exist_ok=True)
    name = safe_name(name)
    p = d / name
    if p.exists():
        stem, ext = os.path.splitext(name)
        p = d / ("%s_%s%s" % (stem, h[:8], ext))
    try:
        with open(p, "xb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        with open(str(p) + ".sha256", "w", encoding="utf-8") as fh:
            fh.write("%s  %s\n" % (h, p.name))
        os.chmod(p, 0o444)
        os.chmod(str(p) + ".sha256", 0o444)
        if sha256_hex(p.read_bytes()) != h:
            raise OSError("Pruefsumme nach dem Schreiben abweichend")
    except Exception as e:
        raise ERechnungArchivFehler(f"Ablage fehlgeschlagen ({p}): {e}")
    return p, h, "neu"


def audit(base, **felder):
    """Eine JSON-Zeile pro E-Rechnung in base/audit-log.jsonl (liegt im 8-Jahres-Mount)."""
    felder = {"zeit": datetime.datetime.now().isoformat(timespec="seconds"), **felder}
    try:
        with open(Path(base) / AUDIT_NAME, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(felder, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
    except Exception as e:
        logger.error(f"E-Rechnung: Audit-Log nicht geschrieben: {e}")


def weitergegeben(base, sha):
    """True, wenn zu diesem SHA-256 schon eine Weitergabe an Paperless protokolliert ist."""
    try:
        with open(Path(base) / AUDIT_NAME, encoding="utf-8") as fh:
            for line in fh:
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                if d.get("sha256") == sha and d.get("weitergegeben"):
                    return True
    except FileNotFoundError:
        pass
    except Exception as e:
        logger.warning(f"Audit-Log nicht lesbar: {e}")
    return False


def ausgelaufene_jahrgaenge(base, heute=None):
    """Jahrgaenge, deren Aufbewahrungsfrist abgelaufen ist. Die Frist beginnt mit Ablauf des
    Kalenderjahres der Rechnung (Annahme, vom Steuerberater zu bestaetigen): Jahrgang J ist
    ab dem 01.01. von J+AUFBEWAHRUNG_JAHRE+1 abgelaufen. Es wird NICHTS geloescht."""
    heute = heute or datetime.date.today()
    res = []
    try:
        for n in sorted(os.listdir(base)):
            if n.isdigit() and len(n) == 4 and int(n) + AUFBEWAHRUNG_JAHRE < heute.year:
                res.append(int(n))
    except Exception:
        pass
    return res


_gemeldet_monate = set()     # (Jahr, Monat), fuer die schon gemeldet wurde; leer = noch nicht gemeldet seit Start


def melde_ausgelaufene(base=None, heute=None):
    """Meldet ausgelaufene Jahrgaenge im Log: einmal beim Start und danach nur am 1. eines Monats,
    in EINER Zeile fuer alle Jahrgaenge. Keine Meldung, wenn nichts abgelaufen ist (z.B. nach dem
    Loeschen des Jahrgangsordners). Gibt True zurueck, wenn gemeldet wurde."""
    base = base or E_RECHNUNG_DIR
    heute = heute or datetime.date.today()
    erster_aufruf = not _gemeldet_monate
    if not erster_aufruf and not (heute.day == 1 and (heute.year, heute.month) not in _gemeldet_monate):
        return False
    _gemeldet_monate.add((heute.year, heute.month))
    jahre = ausgelaufene_jahrgaenge(base, heute)
    if not jahre:
        return False
    logger.warning("E-Rechnung: Aufbewahrungsfrist (%d Jahre) abgelaufen fuer Jahrgang/Jahrgaenge %s in %s. "
                   "Es wird NICHTS automatisch geloescht; Loeschung nur bewusst von Hand (ganzer Jahrgangsordner JJJJ/). "
                   "Diese Meldung kommt beim Start und am 1. jedes Monats."
                   % (AUFBEWAHRUNG_JAHRE, ", ".join(str(j) for j in jahre), base))
    return True


# ------------------------------------------------------------------
# Eintrittspunkt fuer main.py
# ------------------------------------------------------------------

def pruefe_anlage(filename, payload, work_dir, mail_name, now=None, base=None):
    """Untersucht eine Mail-Anlage. Gibt None zurueck, wenn es keine E-Rechnung ist.
    Sonst ein dict (Schluessel siehe unten). Wirft ERechnungArchivFehler, wenn eine E-Rechnung
    erkannt wurde, aber nicht sicher archiviert werden kann."""
    base = Path(base or E_RECHNUNG_DIR)
    now = now or datetime.date.today()
    fn = Path(filename).name
    low = fn.lower()
    kind = fmt = xml = xml_name = pdf_bytes = None
    if low.endswith(".xml"):
        fmt = detect_format(payload)
        if fmt in ("keine-E-Rechnung", "parse-fehler"):
            return None
        kind, xml, xml_name = "XRechnung", payload, fn
    elif payload[:5] == b"%PDF-":
        found = einvoices_in_pdf(payload)
        if not found:
            return None
        pref = [x for x in found if x[0].lower() in ("factur-x.xml", "zugferd-invoice.xml", "xrechnung.xml")]
        xml_name, xml, fmt = (pref or found)[0]
        kind, pdf_bytes = "ZUGFeRD", payload
    else:
        return None

    if not archiv_bereit(base):
        raise ERechnungArchivFehler(
            f"E-Rechnung '{fn}' erkannt, aber {base} ist KEIN eingebundener Docker-Mount. "
            f"Ohne Mount ginge die XML mit dem Container verloren. Mail wird NICHT verarbeitet. "
            f"Abhilfe: in docker-compose.yml './data/archiv-e-rechnung:/app/archiv-e-rechnung' ergaenzen.")

    # 1. Rohdaten IMMER zuerst sichern
    sha = sha256_hex(xml)
    vorher = find_existing(base, sha)
    if kind == "ZUGFeRD":
        stem = Path(safe_name(fn)).stem
        pfad_xml, _, st_x = store_file(base, xml, f"{stem}__{safe_name(xml_name)}", now)
        pfad_pdf, sha_pdf, _ = store_file(base, pdf_bytes, safe_name(fn), now)
        ablage = str(pfad_pdf)
        ablage_txt = f"{pfad_pdf} (XML: {pfad_xml})"
    else:
        pfad_xml, _, st_x = store_file(base, xml, safe_name(fn), now)
        pfad_pdf = sha_pdf = None
        ablage = str(pfad_xml)
        ablage_txt = ablage
    duplikat = vorher is not None
    schon_weiter = duplikat and weitergegeben(base, sha)

    info = {
        "art": kind, "format": fmt, "datei": fn, "mail": mail_name, "sha256": sha,
        "sha256_pdf": sha_pdf, "ablage": ablage, "ablage_xml": str(pfad_xml),
        "duplikat": duplikat, "schon_weitergegeben": schon_weiter,
        "validierung": "nicht validiert", "nummer": "", "fehler": None,
        "view_pdf": None, "wrapper_bytes": None, "wrapper_name": None, "original_pdf": pdf_bytes,
        "hinweis": hinweis_text(kind, ablage_txt, sha, duplikat),
    }

    # 2. Ansicht (Fehler hier verhindern nie die Archivierung)
    try:
        v = parse_view(xml, fmt)
        info["nummer"] = v.get("nummer", "")
        view = render_view_pdf(v, info["hinweis"])
        if kind == "XRechnung":
            vp = Path(work_dir) / (Path(safe_name(fn)).stem + "_ansicht.pdf")
            vp.write_bytes(view)
            info["view_pdf"] = vp
            info["wrapper_name"] = WRAPPER_PREFIX + safe_name(fn)
            info["wrapper_bytes"] = make_wrapper_pdf(view, xml, info["wrapper_name"],
                                                     "E-invoice %s - view" % info["nummer"])
    except Exception as e:
        info["fehler"] = f"Darstellung fehlgeschlagen: {e}"
        info["validierung"] = "nicht validiert; Darstellung fehlgeschlagen"
        logger.error(f"E-Rechnung '{fn}': Ansicht nicht erzeugt, Original ist archiviert: {e}")
    logger.info(f"E-Rechnung {kind} ({fmt}) '{fn}': archiviert unter {ablage} "
                f"[{'Dublette' if duplikat else 'neu'}], SHA-256 {sha}")
    return info


def protokolliere(info, weitergegeben_an=None, base=None):
    """Nachweis-Zeile nach der Weitergabe (oder Nicht-Weitergabe) schreiben."""
    audit(base or E_RECHNUNG_DIR,
          mail=info["mail"], datei=info["datei"], art=info["art"], format=info["format"],
          nummer=info["nummer"], sha256=info["sha256"], sha256_pdf=info["sha256_pdf"],
          ablage=info["ablage"], ablage_xml=info["ablage_xml"],
          wrapper=info["wrapper_name"], an_paperless=weitergegeben_an,
          weitergegeben=bool(weitergegeben_an), duplikat=info["duplikat"],
          validierung=info["validierung"], fehler=info["fehler"])
