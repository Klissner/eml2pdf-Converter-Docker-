#!/usr/bin/env python3
# -*- coding: utf-8 -*-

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

"""Erzeugt synthetische Test-EMLs (keine echten Daten). Aufruf im Container:
   python /tests/make_testdata.py /tests/testdata
"""
import io
import sys
import zipfile

from pypdf import PdfWriter
from email.message import EmailMessage
from pathlib import Path

# Thai-Zeilen fuer den Textebenen-Test (jede Zeile steht im Mail-HTML in einem eigenen <p>).
THAI_LINES = [
    "เรียน ผู้ใช้โทรศัพท์มือถือ",
    "เรื่อง แจ้งรายละเอียดการตั้งเวลาโอนเงินล่วงหน้า",
    "วันที่ทำการตั้งเวลา",
]
THAI_VCF_NAME = ("สมชาย", "ใจดี")
ARABIC_LINE = "مرحبا بكم في اختبار التحويل"
ICS_THAI_SUMMARY = "ประชุมทีมงานประจำเดือน"
ICS_THAI_LOCATION = "ห้องประชุมใหญ่ กรุงเทพ"
ICS_ARABIC_SUMMARY = "اجتماع فريق العمل"
CSV_THAI = ("สมชาย ใจดี", "กรุงเทพ")
CSV_ARABIC = ("محمد", "القاهرة")
RU_PDF_TEXT = "Отчёт за квартал: выручка выросла"
RU_PDF_NAME = "Отчёт.pdf"
ARABIC_ICS_NAME = "اجتماع.ics"
HEBREW_LINES = ["שלום עולם, זוהי בדיקת המרה", "הפגישה תתקיים ביום רביעי בתל אביב"]
HEBREW_ICS_SUMMARY = "פגישת צוות חודשית"
HEBREW_ICS_NAME = "פגישה.ics"
# Hindi mit Konjunkten (क्ष, त्र, ज्ञ, श्र) und Matras
# Absaetze in arabischer Schrift (Arabisch, Persisch mit Halbleerzeichen, Urdu) mit Satzzeichen, Ziffern, Lateintext
ARABIC_PARA = "مرحبا بكم في اختبار التحويل. هذا نص عربي طويل، يحتوي على علامات ترقيم؟ نعم! والأرقام 2026 أيضاً (مثال) واسم Michael Klissner في الوسط."
PERSIAN_PARA = "سلام دوستان! امروز هوا خیلی خوب است، می‌خواهم به پارک بروم. آیا شما هم می‌آیید؟"
URDU_PARA = "آج موسم بہت اچھا ہے، میں پارک جانا چاہتا ہوں۔ کیا آپ بھی آئیں گے؟"
HINDI_LINES = ["नमस्ते, यह रूपांतरण का परीक्षण है", "क्षत्रिय ज्ञान श्रमिक राष्ट्र", "भारत की राजधानी नई दिल्ली है"]
HINDI_VCF_NAME = ("राजेश", "कुमार शर्मा")
HINDI_VCF_FILE = "संपर्क.vcf"
DATE = "Wed, 03 Dec 2025 10:00:00 +0700"


def _msg(subject, plain, to="empfaenger@example.org"):
    m = EmailMessage()
    m["From"] = "Max Mustermann <max@example.org>"
    m["To"] = to
    m["Subject"] = subject
    m["Date"] = DATE
    m.set_content(plain)
    return m


def _png(w=240, h=90, color=(30, 90, 160)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


def _pdf(pages=2):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for i in range(1, pages + 1):
        c.setFont("Helvetica", 14)
        c.drawString(72, 760, f"Testdokument Seite {i} von {pages}")
        c.showPage()
    c.save()
    return buf.getvalue()


def _ics(summary, location, desc="Test"):
    return ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//eml2pdf test//DE\r\nMETHOD:REQUEST\r\n"
            "BEGIN:VEVENT\r\nUID:test-1@example.org\r\nDTSTAMP:20251203T030000Z\r\n"
            "DTSTART:20251210T020000Z\r\nDTEND:20251210T030000Z\r\n"
            f"SUMMARY:{summary}\r\nLOCATION:{location}\r\nDESCRIPTION:{desc}\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n").encode("utf-8")


def _pdf_russian():
    """PDF mit russischem Text (Kyrillisch, DejaVu-Schrift aus dem Image)."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    pdfmetrics.registerFont(TTFont("DV", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("DV", 14)
    c.drawString(72, 760, RU_PDF_TEXT)
    c.showPage()
    c.save()
    return buf.getvalue()


def _zip_encrypted():
    """ZIP mit gesetztem Kennwort-Merker (Python kann selbst nicht verschluesselt schreiben)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("geheim.txt", "x")
    data = bytearray(buf.getvalue())
    data[6] |= 1                                     # lokaler Kopf
    data[data.index(b"PK\x01\x02") + 8] |= 1         # Zentralverzeichnis
    return bytes(data)


def _office_locked(main_part):
    """Minimales Word-/Excel-Paket, mit msoffcrypto echt verschluesselt."""
    from msoffcrypto.format.ooxml import OOXMLFile
    plain, locked = io.BytesIO(), io.BytesIO()
    kind = "wordprocessingml.document" if main_part.startswith("word/") else "spreadsheetml.sheet"
    with zipfile.ZipFile(plain, "w") as archive:
        archive.writestr("[Content_Types].xml",
                         '<?xml version="1.0" encoding="UTF-8"?>'
                         '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                         f'<Override PartName="/{main_part}" ContentType="application/'
                         f'vnd.openxmlformats-officedocument.{kind}.main+xml"/></Types>')
        archive.writestr(main_part, "<x/>")
    OOXMLFile(plain).encrypt("kennwort", locked)
    return locked.getvalue()


def _iwork_locked():
    """Nachbildung eines Pages-Dokuments mit Kennwort (erkannt am Eintrag '.iwpv2')."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("Index/Document.iwa", b"x")
        archive.writestr(".iwpv2", b"x")
    return buf.getvalue()


def _pdf_locked():
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    writer.encrypt("kennwort", algorithm="AES-256")
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def build_all(out):
    out.mkdir(parents=True, exist_ok=True)
    cases = {}

    # 1. Nur Text, deutsche Umlaute
    cases["01_text_de"] = _msg(
        "Test 01 Text Umlaute",
        "Guten Tag Herr Müller,\n\nanbei die Übersicht für Größe und Maße.\n\nMit freundlichen Grüßen\n"
        "-- \nMax Mustermann\n")

    # 2. HTML mit eingebettetem Bild (cid) und Tabelle
    m = _msg("Test 02 HTML mit Bild", "Rechnung anbei (Textfassung).")
    m.add_alternative(
        "<html><body><p><img src='cid:logo' width='240' height='90'></p>"
        "<table border='1' style='width:100%'><tr><td>Rechnung</td><td>Dezember 2025</td></tr>"
        "<tr><td>Betrag</td><td>119,00 EUR</td></tr></table></body></html>", subtype="html")
    m.get_payload()[1].add_related(_png(), "image", "png", cid="<logo>")
    cases["02_html_bild"] = m

    # 3. PDF-Anhang (zwei Seiten, echte Textebene)
    m = _msg("Test 03 PDF-Anhang", "Siehe Anhang.")
    m.add_attachment(_pdf(2), maintype="application", subtype="pdf", filename="Testdokument.pdf")
    cases["03_pdf_anhang"] = m

    # 4. Mehrere Anlagen: Bild, Text, CSV, VCF
    m = _msg("Test 04 Mehrere Anlagen", "Vier Anlagen.")
    m.add_attachment(_png(), maintype="image", subtype="png", filename="bild.png")
    m.add_attachment("Dies ist eine Textanlage.\nZweite Zeile.\n".encode("utf-8"),
                     maintype="text", subtype="plain", filename="notiz.txt")
    m.add_attachment("Name;Ort\nErika Mustermann;Köln\nJohn Doe;Berlin\n".encode("utf-8"),
                     maintype="text", subtype="csv", filename="liste.csv")
    m.add_attachment("BEGIN:VCARD\nVERSION:3.0\nFN:Erika Mustermann\nN:Mustermann;Erika;;;\n"
                     "TEL:+49 30 1234567\nEND:VCARD\n".encode("utf-8"),
                     maintype="text", subtype="vcard", filename="kontakt.vcf")
    cases["04_mehrere_anlagen"] = m

    # 5. Thai + Arabisch + Deutsch im Mail-HTML (Textebene muss sauber sein)
    thai_html = "".join(f"<p>{t}</p>" for t in THAI_LINES)
    m = _msg("Test 05 Thai Arabisch", "Thai/Arabisch siehe HTML.")
    m.add_alternative(
        "<html><body><p>Deutscher Text: Größe und Maße.</p>" + thai_html +
        f"<p dir='rtl'>{ARABIC_LINE}</p></body></html>", subtype="html")
    cases["05_thai_arabisch"] = m

    # 6. VCF mit Thai-Namen als Anlage (Mail selbst deutsch)
    m = _msg("Test 06 Thai VCF", "Kontakt anbei.")
    vcf = (f"BEGIN:VCARD\nVERSION:3.0\nFN:{THAI_VCF_NAME[0]} {THAI_VCF_NAME[1]}\n"
           f"N:{THAI_VCF_NAME[1]};{THAI_VCF_NAME[0]};;;\nTEL:+66 2 123 4567\nEND:VCARD\n")
    m.add_attachment(vcf.encode("utf-8"), maintype="text", subtype="vcard", filename="thai.vcf")
    cases["06_thai_vcf"] = m

    # 7. Termin (ICS) mit Thai-Titel und -Ort
    m = _msg("Test 07 Thai Termin", "Termin anbei.")
    m.add_attachment(_ics(ICS_THAI_SUMMARY, ICS_THAI_LOCATION), maintype="text", subtype="calendar",
                     filename="termin.ics")
    cases["07_thai_termin"] = m

    # 8. CSV mit Thai und Arabisch (UTF-8)
    m = _msg("Test 08 CSV Thai Arabisch", "CSV anbei.")
    # mehr als 3 Datenzeilen, damit der Handler eine Tabelle (keine Visitenkarte) ausgibt
    csv = (f"Name;Stadt\n{CSV_THAI[0]};{CSV_THAI[1]}\n{CSV_ARABIC[0]};{CSV_ARABIC[1]}\n"
           "Erika Mustermann;Köln\nJohn Doe;Berlin\nMax Beispiel;Hamburg\n")
    m.add_attachment(csv.encode("utf-8"), maintype="text", subtype="csv", filename="kontakte.csv")
    cases["08_csv_thai_arabisch"] = m

    # 9. Mehrsprachig: englische Mail, arabischer Termin, russischer PDF-Bericht (russischer Dateiname)
    m = _msg("Quarterly meeting and report", "Dear colleagues,\n\nplease find the meeting invitation "
             "and the quarterly report attached.\n\nBest regards\n")
    m.add_attachment(_ics(ICS_ARABIC_SUMMARY, "القاهرة"), maintype="text", subtype="calendar",
                     filename=ARABIC_ICS_NAME)
    m.add_attachment(_pdf_russian(), maintype="application", subtype="pdf", filename=RU_PDF_NAME)
    cases["09_mehrsprachig"] = m

    # 10. Hebraeisch (RTL) im Mail-HTML + Termin mit hebraeischem Dateinamen
    heb_html = "".join(f"<p dir='rtl'>{t}</p>" for t in HEBREW_LINES)
    m = _msg("Test 10 Hebraeisch", "Hebraeisch siehe HTML.")
    m.add_alternative("<html><body><p>Deutscher Text: Größe.</p>" + heb_html + "</body></html>", subtype="html")
    m.add_attachment(_ics(HEBREW_ICS_SUMMARY, "תל אביב"), maintype="text", subtype="calendar",
                     filename=HEBREW_ICS_NAME)
    cases["10_hebraeisch"] = m

    # 11. Hindi (Devanagari) im Mail-HTML + Visitenkarte mit Hindi-Dateinamen
    hin_html = "".join(f"<p>{t}</p>" for t in HINDI_LINES)
    m = _msg("Test 11 Hindi", "Hindi siehe HTML.")
    m.add_alternative("<html><body><p>Deutscher Text: Größe.</p>" + hin_html + "</body></html>", subtype="html")
    vcf = (f"BEGIN:VCARD\nVERSION:3.0\nFN:{HINDI_VCF_NAME[0]} {HINDI_VCF_NAME[1]}\n"
           f"N:{HINDI_VCF_NAME[1]};{HINDI_VCF_NAME[0]};;;\nTEL:+91 11 1234 5678\nEND:VCARD\n")
    m.add_attachment(vcf.encode("utf-8"), maintype="text", subtype="vcard", filename=HINDI_VCF_FILE)
    cases["11_hindi"] = m

    # 12./13. Mail mit eigener Schreibrichtung im <body>/<html> (wie iCloud/Apple Mail):
    #         darf die deutsche Kopfzeile NICHT spiegeln
    m = _msg("Test 12 RTL Body", "Hebraeisch siehe HTML.")
    m.add_alternative(f"<html><head></head><body style=\"direction: rtl;\"><span>{HEBREW_LINES[0]}</span>"
                      f"<br><span>{HEBREW_LINES[1]}</span></body></html>", subtype="html")
    cases["12_rtl_body_style"] = m
    m = _msg("Test 13 RTL Html", "Arabisch siehe HTML.")
    m.add_alternative(f"<html dir=\"rtl\"><body><p>{ARABIC_LINE}</p></body></html>", subtype="html")
    cases["13_rtl_html_dir"] = m

    # 14. Arabische Schrift: Arabisch, Persisch, Urdu in einer Mail (Reihenfolge der Textebene wie bei Paperless)
    m = _msg("Test 14 Arabische Schrift", "Siehe HTML.")
    m.add_alternative("<html><body>" + "".join(f"<p dir='rtl'>{t}</p>" for t in (ARABIC_PARA, PERSIAN_PARA, URDU_PARA))
                      + "</body></html>", subtype="html")
    cases["14_arabische_schrift"] = m

    # 15. Textformate: gleicher Stammname, lange Zeile, mehr als 10.000 Zeichen, cp1252, UTF-16
    m = _msg("Test 15 Textformate", "Textanlagen anbei.")
    m.add_attachment("Inhalt aus der TXT-Datei\n".encode("utf-8"),
                     maintype="text", subtype="plain", filename="notiz.txt")
    m.add_attachment("# Inhalt aus der MD-Datei\n\n- **Fett** und [Link](https://example.org/seite)\n\n<!-- KOMMENTAR-BLEIBT -->\n\n| Spalte A | Spalte B |\n|---|---|\n| Zelle1 | Zelle2 |\n".encode("utf-8"),
                     maintype="text", subtype="markdown", filename="notiz.md")
    log = "Zeile im Log\n" * 1200 + "x" * 300 + " ENDE-DER-LANGEN-ZEILE\nLETZTE-LOGZEILE\n"
    m.add_attachment(log.encode("utf-8"), maintype="application", subtype="octet-stream", filename="server.log")
    m.add_attachment("stadt: Köln # Größe\n".encode("cp1252"),
                     maintype="application", subtype="octet-stream", filename="alt.yaml")
    m.add_attachment("print('Grüße aus UTF-16')\n".encode("utf-16"),
                     maintype="application", subtype="octet-stream", filename="skript.py")
    cases["15_textformate"] = m

    # 16. Nicht uebernommene Anlagen: je eine Report-Seite
    m = _msg("Test 16 Report-Seite", "Anlagen, die nicht uebernommen werden.")
    for data, filename in ((_zip_encrypted(), "unterlagen.zip"), (_pdf_locked(), "vertrag.pdf"),
                           (b"kein Bild", "foto.jpg"), (b"Rar!\x1a\x07\x00", "belege.rar"),
                           (_office_locked("word/document.xml"), "brief.docx"),
                           (_office_locked("xl/workbook.xml"), "tabelle.xlsx"),
                           (_iwork_locked(), "notizen.pages")):
        m.add_attachment(data, maintype="application", subtype="octet-stream", filename=filename)
    cases["16_report_seiten"] = m

    # 17. Signierte Mail: Signaturdatei wird nur genannt
    m = _msg("Test 17 Signatur", "Signierter Mailtext.")
    m.add_attachment(b"0\x80signature", maintype="application", subtype="pkcs7-signature", filename="smime.p7s")
    cases["17_signatur"] = m

    # 18. Verschluesselte Mail: Inhalt nicht lesbar -> Report-Seite
    m = EmailMessage()
    for header, value in _msg("Test 18 Verschluesselt", "x").items():
        if not header.lower().startswith("content-"):
            m[header] = value
    m.set_content(b"0\x80secret", maintype="application", subtype="pkcs7-mime",
                  params={"smime-type": "enveloped-data"}, disposition="attachment", filename="smime.p7m")
    cases["18_verschluesselt"] = m

    # 19. PGP direkt im Mailtext: Block wird durch Hinweis ersetzt, Text davor/danach bleibt
    block = "\n".join(["-----BEGIN PGP MESSAGE-----", ""] + ["hQEMA5x8" + "ABCDEFGH" * 7] * 4
                      + ["-----END PGP MESSAGE-----"])
    cases["19_pgp_im_text"] = _msg("Test 19 PGP", f"Text davor.\n\n{block}\n\nText danach.")

    for name, msg in cases.items():
        (out / f"{name}.eml").write_bytes(bytes(msg))
    return sorted(cases)


if __name__ == "__main__":
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "testdata")
    for n in build_all(target):
        print(f"  {n}.eml")
