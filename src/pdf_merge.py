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

"""PDF-Seiten verlustfrei zusammenführen (Textebene der Anlagen bleibt erhalten).

Ersetzt den früheren Umweg PDF -> PNG (pdftoppm) -> <img> -> WeasyPrint, bei dem die
digitale Textebene der PDF-Anlagen verloren ging.
"""
import io
import unicodedata
import logging

from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.generic import RectangleObject
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

logger = logging.getLogger("eml2pdf")

# A4 in PDF-Punkten (1 pt = 1/72 inch)
A4_W, A4_H = 595.276, 841.890
MARGIN = 14.173  # 5 mm
STAMP_FONT = "Helvetica"
STAMP_FONT_SIZE = 7
STAMP_GRAY = 0.25  # 0 = schwarz
STAMP_OFFSET = 5  # pt Abstand der Schriftlinie zum rechten Seitenrand


def open_pdf_for_merge(pdf_path):
    """Öffnet ein PDF für den Merge. Gibt einen PdfReader zurück oder None,
    wenn das PDF nicht übernommen werden kann (defekt, Passwort, keine Seiten)."""
    try:
        reader = PdfReader(str(pdf_path), strict=False)
        if reader.is_encrypted:
            # Nur Owner-Passwort/Rechte-Beschränkung (leeres User-Passwort) lässt sich öffnen
            if not reader.decrypt(""):
                logger.warning(f"PDF ist passwortgeschützt: {pdf_path.name}")
                return None
        if len(reader.pages) == 0:
            logger.warning(f"PDF ohne Seiten: {pdf_path.name}")
            return None
        for page in reader.pages:      # defekte Seitenbäume fallen hier auf
            _ = page.mediabox
        return reader
    except Exception as e:
        logger.warning(f"PDF nicht für Merge geeignet ({pdf_path.name}): {e}")
        return None


def fit_page_to_a4(page):
    """Skaliert eine Seite proportional auf A4 (Hoch-/Querformat nach Seitenverhältnis),
    zentriert, mit 5 mm Rand. Vektor- und Textinhalt bleiben erhalten."""
    box = page.mediabox
    x0, y0 = float(box.left), float(box.bottom)
    w, h = float(box.width), float(box.height)
    if w <= 0 or h <= 0:
        return
    tw, th = (A4_H, A4_W) if w > h else (A4_W, A4_H)
    s = min((tw - 2 * MARGIN) / w, (th - 2 * MARGIN) / h)
    tx = (tw - w * s) / 2 - x0 * s
    ty = (th - h * s) / 2 - y0 * s
    page.add_transformation(Transformation().scale(s, s).translate(tx, ty))
    new_box = RectangleObject((0, 0, tw, th))
    page.mediabox = new_box
    page.cropbox = new_box
    page.trimbox = new_box
    page.bleedbox = new_box
    page.artbox = new_box


def _is_cp1252(text):
    try:
        text.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


def _romanize(text):
    """Nicht darstellbare Zeichen in lateinische Umschrift (international/englisch) umwandeln,
    zum Beispiel Thai/Arabisch/Kyrillisch. Ohne anyascii wie bisher "?" ."""
    if _is_cp1252(text):
        return text
    try:
        from anyascii import anyascii
        text = "".join(c if _is_cp1252(c) else anyascii(c) for c in text)
    except Exception:
        pass
    return text.encode("cp1252", errors="replace").decode("cp1252")


def _shorten(label, suffix, max_width):
    """Kürzt label in der Mitte mit "…", bis label+suffix in max_width passt."""
    def width(t):
        return pdfmetrics.stringWidth(t + suffix, STAMP_FONT, STAMP_FONT_SIZE)
    if width(label) <= max_width:
        return label + suffix
    n = len(label)
    while n > 6:
        n -= 1
        head = label[: n // 2]
        tail = label[len(label) - (n - n // 2):]
        if width(head + "…" + tail) <= max_width:
            return head + "…" + tail + suffix
    return label[:3] + "…" + suffix


def stamp_page(page, label, suffix=""):
    """Druckt eine kleine Beschriftung senkrecht (von unten nach oben lesbar) in den
    rechten Seitenrand, vertikal mittig. Bei gedrehten Seiten wird die Drehung ausgeglichen,
    sodass der Stempel visuell immer rechts steht. Der Originalinhalt bleibt unverändert."""
    box = page.mediabox
    x0, y0 = float(box.left), float(box.bottom)
    w, h = float(box.width), float(box.height)
    rot = int(page.get("/Rotate", 0) or 0) % 360
    vw, vh = (h, w) if rot in (90, 270) else (w, h)      # sichtbare Breite/Höhe
    # NFC: zerlegte Umlaute (Mac-Dateinamen: o + U+0308) zu einem Zeichen zusammenfuehren, sonst "?"
    label = unicodedata.normalize("NFC", label)
    clean = _romanize(label)         # Standardschrift Helvetica: nur cp1252, Rest wird umgeschrieben
    text = _shorten(clean, suffix, vh - 2 * MARGIN)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(x0 + w, y0 + h))
    # sichtbares Koordinatensystem (Ursprung links unten) in die ungedrehte Seite abbilden
    if rot == 0:
        c.translate(x0, y0)
    elif rot == 90:
        c.translate(x0 + w, y0); c.rotate(90)
    elif rot == 180:
        c.translate(x0 + w, y0 + h); c.rotate(180)
    else:
        c.translate(x0, y0 + h); c.rotate(-90)
    c.setFont(STAMP_FONT, STAMP_FONT_SIZE)
    c.setFillGray(STAMP_GRAY)
    c.translate(vw - STAMP_OFFSET, vh / 2)
    c.rotate(90)                                           # Text läuft von unten nach oben
    c.drawCentredString(0, 0, text)
    c.showPage()
    c.save()
    buf.seek(0)
    page.merge_page(PdfReader(buf).pages[0])


def _visible_size(page):
    box = page.mediabox
    w, h = float(box.width), float(box.height)
    rot = int(page.get("/Rotate", 0) or 0) % 360
    return (h, w) if rot in (90, 270) else (w, h)


def stamp_page_native(page, label_page, label_width, baseline):
    """Wie stamp_page, aber mit einer fertig gerenderten Beschriftung (PDF-Seite, Originalschrift).
    Gleiche Lage: senkrecht im rechten Rand, von unten nach oben, vertikal mittig."""
    box = page.mediabox
    x0, y0 = float(box.left), float(box.bottom)
    w, h = float(box.width), float(box.height)
    rot = int(page.get("/Rotate", 0) or 0) % 360
    vw, vh = (h, w) if rot in (90, 270) else (w, h)
    t = (Transformation()
         .translate(-label_width / 2, -baseline)          # Text mittig, Grundlinie auf 0
         .rotate(90)                                       # von unten nach oben lesbar
         .translate(vw - STAMP_OFFSET, vh / 2))            # in den rechten Rand
    if rot == 0:
        t = t.translate(x0, y0)
    elif rot == 90:
        t = t.rotate(90).translate(x0 + w, y0)
    elif rot == 180:
        t = t.rotate(180).translate(x0 + w, y0 + h)
    else:
        t = t.rotate(-90).translate(x0, y0 + h)
    page.merge_transformed_page(label_page, t)


def _native_labels(stamp, suffixes, pages):
    """Stempeltexte in Originalschrift rendern (eine Seite je Suffix). None = nicht moeglich."""
    try:
        from html_render import render_stamp_labels
        width = min(_visible_size(p)[1] for p in pages) - 2 * MARGIN
        reader, _height, baseline = render_stamp_labels(
            unicodedata.normalize("NFC", stamp), suffixes, round(width, 2), STAMP_FONT_SIZE)
        return reader, width, baseline
    except Exception as e:
        logger.warning(f"Stempel in Originalschrift nicht moeglich ({e}), Umschrift wird verwendet")
        return None


def merge_pdfs(items, out_path):
    """items: Liste von (PdfReader, lesezeichen_oder_None, auf_a4_skalieren, stempeltext_oder_None).
    Mit stempeltext bekommt jede Seite des Teils senkrecht am rechten Rand "<stempeltext> - Seite i/n".
    Schreibt das zusammengeführte PDF nach out_path."""
    writer = PdfWriter()
    for reader, bookmark, fit_a4, stamp in items:
        first = len(writer.pages)
        writer.append(reader, import_outline=False)
        if fit_a4:
            for page in writer.pages[first:]:
                fit_page_to_a4(page)
        if stamp:
            total = len(writer.pages) - first
            part_pages = list(writer.pages[first:])
            native = None
            if not _is_cp1252(unicodedata.normalize("NFC", stamp)):
                suffixes = [f" - page {i}/{total}" for i in range(1, total + 1)]
                native = _native_labels(stamp, suffixes, part_pages)
            for i, page in enumerate(part_pages, 1):
                try:
                    if native:
                        stamp_page_native(page, native[0].pages[i - 1], native[1], native[2])
                    else:
                        stamp_page(page, stamp, f" - page {i}/{total}")
                except Exception as e:      # Stempel ist Kür, nie ein Abbruchgrund
                    logger.warning(f"Seitenstempel nicht gesetzt: {e}")
        if bookmark:
            try:
                writer.add_outline_item(bookmark, first)
            except Exception as e:      # Lesezeichen sind Kür, nie ein Abbruchgrund
                logger.debug(f"Lesezeichen nicht gesetzt: {e}")
    with open(out_path, "wb") as fh:
        writer.write(fh)
