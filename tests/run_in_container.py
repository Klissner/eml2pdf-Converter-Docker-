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

"""Smoke-Test im Container: verarbeitet alle EMLs in /input einmal und prueft die Ergebnisse.
Wird von smoke_test.sh gestartet. Exit-Code 0 = alle Pruefungen bestanden."""
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, "/app")
sys.path.insert(0, "/tests")

import main                                   # importiert nur, die Polling-Schleife startet nicht
from make_testdata import (THAI_LINES, THAI_VCF_NAME, ICS_THAI_SUMMARY, ICS_THAI_LOCATION,
                           ICS_ARABIC_SUMMARY, CSV_THAI, CSV_ARABIC, RU_PDF_TEXT, RU_PDF_NAME,
                           HEBREW_LINES, HEBREW_ICS_SUMMARY, HEBREW_ICS_NAME,
                           HINDI_LINES, HINDI_VCF_NAME, HINDI_VCF_FILE,
                           ARABIC_PARA, PERSIAN_PARA, URDU_PARA, ARABIC_LINE)

INPUT, CONSUME = Path("/input"), Path("/consume")
ERROR, ARCHIV = Path("/app/error"), Path("/app/archiv")
LOG = ERROR / "eml2pdf.log"

# pages_min: Mindestseiten, contains: Text muss in der PDF-Textebene stehen,
# chromium: True = Chromium muss rendern (Komplexschrift), False = WeasyPrint
CASES = {
    "01_text_de":         dict(pages_min=1, contains=["Müller", "Größe"], chromium=False),
    "02_html_bild":       dict(pages_min=1, contains=["Rechnung", "119,00"], chromium=False),
    "03_pdf_anhang":      dict(pages_min=3, contains=["Testdokument Seite 1", "Testdokument Seite 2"], chromium=False),
    "04_mehrere_anlagen": dict(pages_min=4, contains=["Textanlage", "Mustermann", "John Doe"], chromium=False),
    "05_thai_arabisch":   dict(pages_min=1, contains=THAI_LINES + ["Größe"], chromium=True, thai=True),
    "06_thai_vcf":        dict(pages_min=2, contains=list(THAI_VCF_NAME), chromium=True, thai=True),
    "07_thai_termin":     dict(pages_min=2, contains=[ICS_THAI_SUMMARY, ICS_THAI_LOCATION], chromium=True, thai=True),
    "08_csv_thai_arabisch": dict(pages_min=2, contains=[CSV_THAI[0], CSV_THAI[1], "Köln", "Hamburg"],
                                 chars=[CSV_ARABIC[0], CSV_ARABIC[1]], chromium=True, thai=True),
    # Extremfall: englische Mail, arabischer Termin, russischer PDF-Bericht mit russischem Dateinamen.
    # Stempelnamen laufen rotiert, pdftotext gibt sie zeichenweise aus -> ohne Leerraeume vergleichen.
    "09_mehrsprachig":    dict(pages_min=4, contains=["Quarterly", RU_PDF_TEXT], chromium=True,
                               chars=[ICS_ARABIC_SUMMARY], stamp=[RU_PDF_NAME]),
    # Hebraeisch (RTL): Wortreihenfolge der Textebene darf logisch ODER visuell sein, Zeichen muessen stimmen
    "10_hebraeisch":      dict(pages_min=2, contains=["Größe"], chromium=True,
                               rtl=HEBREW_LINES + [HEBREW_ICS_SUMMARY], rtl_stamp=[HEBREW_ICS_NAME]),
    # Hindi: Konjunkte und Matras muessen in logischer Reihenfolge ohne Leerzeichen in der Textebene stehen
    "11_hindi":           dict(pages_min=2, contains=HINDI_LINES + [HINDI_VCF_NAME[0]], contains_flat=[HINDI_VCF_NAME[1]], chromium=True,
                               hindi=True, stamp=[HINDI_VCF_FILE]),
    # Mail mit rtl im <body>/<html>: Kopfzeile bleibt deutsch/links, Mailtext bleibt rechtsbuendig
    "12_rtl_body_style":  dict(pages_min=1, contains=[], chromium=True, rtl=HEBREW_LINES, ltr_header=True),
    "13_rtl_html_dir":    dict(pages_min=1, contains=[], chromium=True, chars=[ARABIC_LINE], ltr_header=True),
    "14_arabische_schrift": dict(pages_min=1, contains=[], chromium=True, rtl_sim=[ARABIC_PARA, PERSIAN_PARA, URDU_PARA]),
    "15_textformate":     dict(pages_min=8, chromium=False,
                               contains=["Inhalt aus der TXT-Datei", "Inhalt aus der MD-Datei", "LETZTE-LOGZEILE",
                                         "Köln # Größe", "Grüße aus UTF-16",
                                         "KOMMENTAR-BLEIBT", "Zelle1"],
                               contains_flat=["ENDE-DER-LANGEN-ZEILE", "(https://example.org/seite)"]),
    "16_report_seiten":   dict(pages_min=8, chromium=False,
                               contains=["7 of them not included in this PDF", "NOT INCLUDED IN THIS PDF",
                                         "ZIP files are not supported", "password-protected",
                                         "The image file is damaged", "RAR files are not supported",
                                         "The Word document is password-protected",
                                         "The Excel file is password-protected",
                                         "The Pages document is password-protected"]),
    "17_signatur":        dict(pages_min=1, chromium=False,
                               contains=["Digitally signed e-mail: smime.p7s", "Signierter Mailtext"]),
    "18_verschluesselt":  dict(pages_min=2, chromium=False,
                               contains=["Encrypted or wrapped content", "Encrypted S/MIME content",
                                         "NOT INCLUDED IN THIS PDF"]),
    "19_pgp_im_text":     dict(pages_min=1, chromium=False,
                               contains=["PGP-encrypted text in this e-mail", "cannot be shown",
                                         "Text davor", "Text danach"]),
}
# Leerzeichen VOR einem Thai-Zeichen, das nur an ein Vorzeichen gehaengt werden kann (Vokal/Ton/Zeichen
# oberhalb oder unterhalb): sicheres Zeichen fuer eine fehlerhafte Textebene.
THAI_SPACE_BUG = re.compile("[\u0E00-\u0E7F] [\u0E31\u0E34-\u0E3A\u0E47-\u0E4E]")

# Leerzeichen VOR einem Devanagari-Vokalzeichen/Virama/Nukta/Anusvara: fehlerhafte Textebene
HINDI_SPACE_BUG = re.compile("[\u0900-\u097F] [\u093A-\u094F\u0951-\u0957\u0900-\u0903\u093C]")

BIDI_CTRL = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")

fails = []


def check(ok, text):
    print(("  PASS  " if ok else "  FAIL  ") + text)
    if not ok:
        fails.append(text)


def sh(*cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    return (r.stdout or "") + (r.stderr or "")


def pdf_text(path):
    return subprocess.run(["pdftotext", "-raw", str(path), "-"],
                          capture_output=True, text=True).stdout


def pdf_layout(path):
    """Text so, wie Paperless ihn bekommt: pdftotext -layout."""
    return subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True).stdout


def word_sigs(s):
    """Woerter in RTL-Schrift als Buchstabenmenge (sortiert): unempfindlich gegen die bekannten poppler-Eigenheiten
    (Lam-Alef-Paar vertauscht, Position des Tanwin), aber empfindlich fuer die Wortreihenfolge."""
    import unicodedata
    out = []
    for tok in re.split(r"[\s\u200c]+", BIDI_CTRL.sub("", s)):
        t = "".join(sorted(c for c in unicodedata.normalize("NFKC", tok)
                           if unicodedata.category(c)[0] in "LM" and ord(c) > 0x590))
        if t:
            out.append(t)
    return out


def is_subsequence(needle, hay):
    it = iter(hay)
    return all(x in it for x in needle)


def pdf_pages(path):
    m = re.search(r"Pages:\s+(\d+)", sh("pdfinfo", str(path)))
    return int(m.group(1)) if m else 0


def flush_logs():
    for h in logging.getLogger().handlers:
        try:
            h.flush()
        except Exception:
            pass


def log_size():
    flush_logs()
    return LOG.stat().st_size if LOG.exists() else 0


def log_since(pos):
    flush_logs()
    if not LOG.exists():
        return ""
    with open(LOG, "rb") as f:
        f.seek(pos)
        return f.read().decode("utf-8", "replace")


print("=" * 70)
print(f"Smoke-Test  {main.eml2pdfversion}  |  Architektur: {platform.machine()}")
try:
    import weasyprint
    print(f"WeasyPrint {weasyprint.__version__}  |  " + sh("chromium", "--version").strip())
except Exception as e:
    print(f"Versionsabfrage: {e}")
print("=" * 70)

print("\n[Ausloeser needs_chromium]")
import html_render
for sample, expected in [("Größe Müller", False), ("Привет мир", False), ("你好 こんにちは 안녕", False),
                         ("Γειά σου", False), ("Café Łódź", False), ("😀 ✅", False),
                         ("เรียน", True), ("مرحبا", True), ("שלום", True), ("नमस्ते", True),
                         ("&#3585;", True), ("ሰላም", False), ("ދިވެހި", True)]:
    check(html_render.needs_chromium(sample) == expected,
          f"{sample!r} -> {'Chromium' if expected else 'WeasyPrint'}")

emls = sorted(INPUT.glob("*.eml"))
check(len(emls) == len(CASES), f"{len(CASES)} Test-EMLs im Eingang (gefunden: {len(emls)})")

for eml in emls:
    stem = eml.stem
    case = CASES.get(stem)
    print(f"\n[{stem}]")
    pos = log_size()
    try:
        main.process_eml(str(eml))
    except Exception as e:
        check(False, f"process_eml Ausnahme: {e}")
        continue
    chunk = log_since(pos)
    if case is None:
        continue

    pdf = CONSUME / f"{stem}.pdf"
    if not pdf.exists():
        check(False, f"PDF in consume vorhanden ({pdf.name})")
        continue
    check(True, f"PDF in consume vorhanden ({pdf.name})")

    pages = pdf_pages(pdf)
    check(pages >= case["pages_min"], f"Seitenzahl >= {case['pages_min']} (ist {pages})")

    text = pdf_text(pdf)
    for needle in case["contains"]:
        check(needle in text, f"Textebene enthaelt: {needle}")
    flat = re.sub(r"\s+", "", text)
    ctext = BIDI_CTRL.sub("", text)                   # Text ohne Bidi-Steuerzeichen (RTL)
    cflat = re.sub(r"\s+", "", ctext)
    for needle in case.get("contains_flat", []):
        if needle in text:
            check(True, f"Textebene enthaelt: {needle}")
        else:
            ok = re.sub(r"\s+", "", needle) in flat
            check(ok, f"Textebene enthaelt (ohne Leerzeichen verglichen): {needle}"
                      + (" - HINWEIS: poppler setzt in grosser Schrift ein Leerzeichen, Zeichenfolge selbst intakt" if ok else ""))
    for needle in case.get("stamp", []):
        check(needle in flat, f"Seitenstempel in Originalschrift: {needle}")
    # Rechts-nach-links-Text: Reihenfolge der Auslese kann abweichen, daher nur Zeichenvorrat pruefen
    for needle in case.get("chars", []):
        missing = [ch for ch in set(needle.replace(" ", "")) if ch not in text]
        check(not missing, f"Zeichen vorhanden (Arabisch, ohne Reihenfolge): {needle}" + (f" fehlt: {''.join(missing)}" if missing else ""))
    # RTL (Hebraeisch): Jedes Wort muss unversehrt (Buchstabenfolge logisch) in der Textebene stehen.
    # Die Wortreihenfolge einer Zeile legt Chromium visuell ab -> nur gemeldet, nicht verlangt.
    for needle in case.get("rtl", []):
        words = [w.strip(",.;:!?") for w in needle.split()]
        missing = [w for w in words if w not in ctext]
        check(not missing, f"Textebene (Hebraeisch, Woerter einzeln): {needle}"
                           + (f" fehlt: {' '.join(missing)}" if missing else ""))
        if not missing:
            order = "logisch" if re.sub(r"\s+", "", needle) in cflat else "visuell (Woerter einzeln auffindbar)"
            print(f"  INFO  Zeilenreihenfolge in der Textebene: {order}")
    if case.get("rtl"):
        exp = [w for n in case["rtl"] for w in re.findall(r"[\u0590-\u05ff]+", n)]
        got = re.findall(r"[\u0590-\u05ff]+", BIDI_CTRL.sub("", pdf_layout(pdf)))
        if is_subsequence(exp, got):
            check(True, "Hebraeisch: Wortreihenfolge wie in der Mail (Auslese wie Paperless, -layout)")
        else:
            # Bekannte poppler-Grenze (siehe README): Komma/Punkt mitten in der Zeile vertauscht die Zeilenteile
            print("  INFO  Hebraeisch: Wortreihenfolge in -layout abweichend (bekannte poppler-Grenze bei Satzzeichen mitten in der Zeile)")
    if case.get("rtl_sim"):
        import difflib
        got = word_sigs(pdf_layout(pdf))
        for para in case["rtl_sim"]:
            exp = word_sigs(para)
            blocks = difflib.SequenceMatcher(None, exp, got, autojunk=False).get_matching_blocks()
            share = sum(b.size for b in blocks) / max(1, len(exp))
            check(share >= 0.9, f"Arabische Schrift: Wortreihenfolge wie in der Mail ({share:.0%}, Auslese -layout): {para[:24]}...")
    for needle in case.get("rtl_stamp", []):
        check(needle in cflat, f"Seitenstempel in Originalschrift: {needle}")
    if case.get("ltr_header"):
        ok = (re.search(r"^From: Max Mustermann <max@example\.org>\s*$", ctext, re.M) is not None
              and ":From" not in ctext and ">Max Mustermann" not in ctext)
        check(ok, "Kopfzeile nicht gespiegelt (From: Max Mustermann <max@example.org>)")
    if case.get("hindi"):
        bad = HINDI_SPACE_BUG.findall(text)
        check(not bad, "keine Leerzeichen vor Devanagari-Vokalzeichen" + (f" (gefunden: {len(bad)})" if bad else ""))
    if case.get("thai"):
        bad = THAI_SPACE_BUG.findall(text)
        check(not bad, "keine Leerzeichen vor Thai-Vokal/Tonzeichen" + (f" (gefunden: {len(bad)})" if bad else ""))

    used_chromium = "PDF mit Chromium erstellt" in chunk
    fell_back = "Chromium-Rendering fehlgeschlagen" in chunk
    if case["chromium"]:
        check(used_chromium and not fell_back,
              "Engine: Chromium (Komplexschrift)" + (" - RUECKFALL auf WeasyPrint, Thai-Text fehlerhaft!" if fell_back else ""))
    else:
        check(not used_chromium, "Engine: WeasyPrint (kein Chromium noetig)")

    check("❌" not in chunk, "keine Fehlermeldung im Log")
    archived = list(ARCHIV.rglob(eml.name))
    check(len(archived) == 1, "EML archiviert")

print("\n[gesamt]")
errs = [p.name for p in ERROR.glob("*.eml")]
check(not errs, "keine EML im Fehlerordner" + (f" ({', '.join(errs)})" if errs else ""))
check(not list(INPUT.glob("*.eml")), "Eingang leer")

print("\n" + "=" * 70)
if fails:
    print(f"ERGEBNIS: {len(fails)} Pruefung(en) FEHLGESCHLAGEN")
    sys.exit(1)
print("ERGEBNIS: alle Pruefungen bestanden")
sys.exit(0)
