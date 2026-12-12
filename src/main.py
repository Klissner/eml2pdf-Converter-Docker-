#!/usr/bin/env python3
# -*- coding: utf-8 -*-

# ************************************************************************************
# (c) 2026 by KSC www.ksc-llp.uk  
#     Michael Klissner – https://www.klissner.uk
# eml2pdf Converter – EML to PDF | 100% Paperless-ngx kompatibel
# eml2pdf Converter Version: 2.02
#
# Homepage: www.klissner.uk                              Homepage: www.ksc-llp.uk
# Contact: https://www.klissner.uk/en/contact-me/        Kontakt: https://www.klissner.uk/de/kontakt-aufnehmen/
# 
# Donations and support:                                 Spenden und Unterstützung: 
# PayPal: https://www.paypal.com/donate?hosted_button_id=G8CZWPDCM3SNW
#
# Bank, Bitcoin and Lightning:       # https://www.ksc-llp.uk/donateyoutube                  
# ************************************************************************************

import os
import logging
import json
import email
import shutil
import tempfile
import sys
from email import policy
from pathlib import Path
from datetime import datetime
import time
from PIL import Image
from weasyprint import HTML, CSS
from weasyprint.text.fonts import FontConfiguration
from html import escape
import email.utils
import re
from pdf_merge import open_pdf_for_merge, merge_pdfs
import e_rechnung

# HEIC/HEIF (iPhone-Fotos): Pillow-Plugin registrieren, falls installiert
try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
    HEIF_AVAILABLE = True
except Exception:
    HEIF_AVAILABLE = False

# ------------------------------------------------------------------
# MODUL-IMPORTS MIT FALLBACKS
# ------------------------------------------------------------------

# VCF-Modul versuchen zu importieren
try:
    # Füge aktuelles Verzeichnis zum Python-Pfad hinzu
    current_dir = os.path.dirname(os.path.abspath(__file__))
    if current_dir not in sys.path:
        sys.path.insert(0, current_dir)
    
    from vcf import convert_single_vcf_to_pdf
    VCF_MODULE_AVAILABLE = True
except ImportError as e:
    VCF_MODULE_AVAILABLE = False

# ICS-Modul (Kalendereinladungen)
try:
    from ics_handler import convert_ics_to_pdf
    ICS_MODULE_AVAILABLE = True
except ImportError:
    ICS_MODULE_AVAILABLE = False

# CSV-Modul versuchen zu importieren
try:
    from csv_handler import convert_csv_to_pdf
    CSV_MODULE_AVAILABLE = True
except ImportError:
    CSV_MODULE_AVAILABLE = False

# ------------------------------------------------------------------
# KONFIGURATION
# ------------------------------------------------------------------

eml2pdfversion = "eml2pdf Converter 2.02"
INPUT_DIR = Path("/input")
ERROR_DIR = Path("/app/error")
ARCHIV_DIR = Path("/app/archiv")
E_RECHNUNG_DIR = e_rechnung.E_RECHNUNG_DIR   # eigener Mount, vom Aufräumer (archive_retention_days) nie erreicht
CONFIG_FILE = Path("/config.json")

config = {
    "separator_text": "Anlage {num}: {name}",
    "poll_interval_seconds": 300,
    "separator_page": "on"
}

if CONFIG_FILE.exists():
    try:
        config.update(json.load(CONFIG_FILE.open("r", encoding="utf-8")))
    except:
        pass

# ------------------------------------------------------------------
# LOGGING KONFIGURIEREN - SAUBER UND HÜBSCH
# ------------------------------------------------------------------

# Erstelle ERROR_DIR falls nicht existiert
ERROR_DIR.mkdir(parents=True, exist_ok=True)

# Logdatei-Pfad
log_file = ERROR_DIR / "eml2pdf.log"

# Lösche alte Logdatei wenn zu groß (>10MB) - JETZT MIT CONFIG!
max_log_size = config.get("max_logfile_size", 1048576)  # Default 1 MB
max_log_backups = config.get("max_logfile_backups", 5)  # Default 5 Backups

# Prüfe ob Logging deaktiviert ist (max_logfile_size = 0)
if max_log_size == 0:
    # Logging deaktivieren - nur Warnung ausgeben
    print("⚠️  Logging ist deaktiviert (max_logfile_size = 0)")
    # Einfachen Null-Logger erstellen
    logger = logging.getLogger()
    logger.addHandler(logging.NullHandler())
    logger.setLevel(logging.CRITICAL)  # Nur kritische Fehler loggen
else:
    # Logging ist aktiv - normale Konfiguration
    # Filter für WeasyPrint-Warnungen
    class WeasyPrintFilter(logging.Filter):
        def filter(self, record):
            # Filtere alle WeasyPrint-CSS-Warnungen heraus
            message = str(record.getMessage()).lower()
            if 'weasyprint' in record.name or 'weasyprint' in message:
                if any(keyword in message for keyword in [
                    'ignored', 'unknown property', 'expected a media type', 
                    'invalid media type', 'anchor defined twice', 'mso-',
                    'cssparsingwarning', 'htmlparsingwarning'
                ]):
                    return False
            return True

    # Konfiguriere Logging
    logger = logging.getLogger()
    logger.setLevel(getattr(logging, os.getenv("LOGLEVEL", "INFO")))

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # Manuelle Log-Rotation implementieren
    if log_file.exists() and log_file.stat().st_size > max_log_size:
        logger.debug(f"Logdatei zu groß ({log_file.stat().st_size} > {max_log_size}), rotiere...")
        
        # Lösche ältestes Backup falls maximale Anzahl erreicht
        if max_log_backups > 0:
            oldest_backup = ERROR_DIR / f"eml2pdf.log.{max_log_backups}"
            if oldest_backup.exists():
                oldest_backup.unlink()
                logger.debug(f"Ältestes Backup gelöscht: {oldest_backup.name}")
        
        # Rotiere bestehende Backups (log.1 → log.2, etc.)
        for i in range(max_log_backups - 1, 0, -1):
            old_file = ERROR_DIR / f"eml2pdf.log.{i}"
            new_file = ERROR_DIR / f"eml2pdf.log.{i+1}"
            if old_file.exists():
                old_file.rename(new_file)
        
        # Aktuelle Logdatei zu log.1 rotieren
        if max_log_backups > 0:
            log_file.rename(ERROR_DIR / "eml2pdf.log.1")
            logger.debug("Logdatei zu eml2pdf.log.1 rotiert")
        else:
            # Wenn keine Backups gewünscht, einfach löschen
            log_file.unlink()
            logger.debug("Logdatei gelöscht (keine Backups gewünscht)")
    
    # Handler nur EINMAL anlegen: csv_handler.py und vcf.py machen "import main", wodurch dieses
    # Modul zusaetzlich zu __main__ ein zweites Mal ausgefuehrt wird (sonst: jede Logzeile doppelt).
    if not any(getattr(h, "_eml2pdf_handler", False) for h in logger.handlers):
        file_handler = logging.FileHandler(str(log_file), encoding="utf-8")
        file_handler.setFormatter(formatter)
        file_handler._eml2pdf_handler = True

        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(formatter)
        stream_handler._eml2pdf_handler = True

        logger.addHandler(file_handler)
        logger.addHandler(stream_handler)

    logger.propagate = False

    # Beruhigt Font-Subsetting (Hauptlärm)
    logging.getLogger("fontTools").setLevel(logging.WARNING)

    # Vorsorglich – falls WeasyPrint mal INFO spammt
    logging.getLogger("weasyprint").setLevel(logging.ERROR)
    logging.getLogger("weasyprint.css").setLevel(logging.ERROR)
    logging.getLogger("weasyprint.text").setLevel(logging.ERROR)
    logging.getLogger("weasyprint.images").setLevel(logging.ERROR)

# ------------------------------------------------------------------
# START-LOGGING MIT HÜBSCHEM BANNER
# ------------------------------------------------------------------

# Neue Konfigurationsschlüssel, die beim Start in eine vorhandene config.json eingetragen werden,
# falls sie dort fehlen (Update-freundlich). Vorhandene Werte bleiben unverändert.
CONFIG_KEYS_TO_ADD = {"attachment_stamp": "on"}


def ensure_config_keys():
    """Ergänzt fehlende neue Schlüssel in /config.json mit ihrem Standardwert.
    Legt keine Datei an, fasst eine ungültige config.json nicht an und bricht nie den Start ab."""
    try:
        if not CONFIG_FILE.exists():
            return
        with CONFIG_FILE.open("r", encoding="utf-8") as fh:
            raw = json.load(fh)
        if not isinstance(raw, dict):
            return
        missing = {k: v for k, v in CONFIG_KEYS_TO_ADD.items() if k not in raw}
        if not missing:
            return
        updated = {}
        for key, value in raw.items():
            updated[key] = value
            if key == "separator_page":          # neue Schlüssel direkt hinter separator_page
                updated.update(missing)
        updated.update(missing)                  # falls separator_page fehlt: ans Ende
        # In place schreiben: eine einzeln gemountete Datei lässt sich nicht ersetzen (rename)
        with CONFIG_FILE.open("w", encoding="utf-8") as fh:
            json.dump(updated, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        logger.info(f"config.json ergänzt: {', '.join(f'{k}={v!r}' for k, v in missing.items())}")
    except Exception as e:
        logger.warning(f"config.json konnte nicht ergänzt werden (Standardwerte gelten): {e}")


def print_start_banner():
    """Gibt ein hübsches Start-Banner aus"""
    banner = """
    ╔══════════════════════════════════════════════════════════════╗
    ║                  EML2PDF CONVERTER v2.00                     ║
    ║              Paperless-ngx und DMS kompatibel                ║
    ╚══════════════════════════════════════════════════════════════╝
    """
    print(banner)
    
    # Hole Log-Konfiguration
    max_log_size = config.get("max_logfile_size", 1048576)
    max_log_backups = config.get("max_logfile_backups", 5)
    
    info = f"""
    ╔══════════════════════════════════════════════════════════════╗
    ║ CONFIGURATION:                                               
    ║   • Input Directory:    {INPUT_DIR}
    ║   • Archive Directory:  {ARCHIV_DIR}
    ║   • Log File:          {log_file}
    ║   • Max Log Size:      {'DEAKTIVIERT' if max_log_size == 0 else f'{max_log_size:,} Bytes'}
    ║   • Log Backups:       {max_log_backups if max_log_size > 0 else 'N/A'}
    ║   • Poll Interval:     {config['poll_interval_seconds']}s
    ║   • Separator Pages:   {config['separator_page']}
    ║   • Archive Retention: {config.get('archive_retention_days', 0)} Tage
    ║   • E-Rechnung-Archiv: {E_RECHNUNG_DIR} ({'Mount OK' if e_rechnung.archiv_bereit() else 'KEIN MOUNT - E-Rechnung gesperrt'}), {e_rechnung.AUFBEWAHRUNG_JAHRE} Jahre
    ║                                                              
    ║ MODULES:                                                    
    ║   • VCF Handler:       {'✅ AVAILABLE' if VCF_MODULE_AVAILABLE else '❌ NOT AVAILABLE'}
    ║   • CSV Handler:       {'✅ AVAILABLE' if CSV_MODULE_AVAILABLE else '❌ NOT AVAILABLE'}
    ╚══════════════════════════════════════════════════════════════╝
    """
    print(info)
    
    # Schreibe auch ins Logfile (wenn Logging aktiv)
    if max_log_size > 0:
        logger.info("=" * 60)
        logger.info("EML2PDF CONVERTER v2.01 - Started")
        logger.info("=" * 60)
        logger.info(f"Input Directory: {INPUT_DIR}")
        logger.info(f"Archive Directory: {ARCHIV_DIR}")
        logger.info(f"Max Log Size: {max_log_size:,} Bytes")
        logger.info(f"Log Backups: {max_log_backups}")
        logger.info(f"Poll Interval: {config['poll_interval_seconds']}s")
        logger.info(f"Separator Pages: {config['separator_page']}")
        logger.info(f"Archive Retention: {config.get('archive_retention_days', 0)} days")
        logger.info(f"E-Rechnung Archive: {E_RECHNUNG_DIR} (mount: {e_rechnung.archiv_bereit()}), retention {e_rechnung.AUFBEWAHRUNG_JAHRE} years")
        logger.info(f"VCF Module: {'Available' if VCF_MODULE_AVAILABLE else 'Not available'}")
        logger.info(f"CSV Module: {'Available' if CSV_MODULE_AVAILABLE else 'Not available'}")
        logger.info("-" * 60)
        
# ------------------------------------------------------------------
# HELPER-FUNKTIONEN
# ------------------------------------------------------------------

def extract_body(msg):
    """Extrahiert den E-Mail-Body (HTML bevorzugt, sonst Plaintext)"""
    html_parts = []
    text_parts = []
    
    for part in msg.walk():
        if part.get_filename():
            continue

        ctype = part.get_content_type()
        payload = part.get_payload(decode=True)
        if not payload:
            continue

        charset = part.get_content_charset() or 'utf-8'
        try:
            decoded = payload.decode(charset, errors='replace')
        except Exception:
            decoded = payload.decode('utf-8', errors='replace')

        decoded = decoded.strip()
        if not decoded:
            continue

        if ctype == 'text/html':
            html_parts.append(decoded)
        elif ctype == 'text/plain':
            text_parts.append(decoded)
    
    # HTML vorhanden?
    if html_parts:
        joined_html = "\n<!-- SEPARATOR -->\n".join(html_parts).strip()
        
        # Falls der erste HTML-Part leer/nutzlos ist, nimm nur den zweiten
        if len(html_parts) > 1:
            if len(html_parts[0].strip()) < 100:
                logger.debug("Erster HTML-Part scheint leer, nehme nur zweiten")
                body = html_parts[1]
            else:
                body = joined_html
        else:
            body = joined_html
        
        return body

    # Plaintext fallback
    if text_parts:
        joined = "\n\n".join(text_parts)
        body, _ = split_signature(joined)
        return f"<pre>{body}</pre>"

    return "<p>Kein Text gefunden</p>"

def normalize_email_images(html_text):
    """Korrigiert verzerrte Bilder im Mail-HTML (z.B. Logo mit width:100% + fester Höhe).

    Mail-Programme fangen das über die Tabellenzelle ab, WeasyPrint wertet
    width:100% wörtlich aus und streckt das Bild bei fester Höhe.
    Nur dieser Fall wird angefasst: width:<Prozent> + height:<px> im Inline-Style.
    1x1-Tracking-Pixel werden entfernt. Alles andere bleibt unverändert.
    """
    def attr_int(tag, name):
        m = re.search(r'\s' + name + r'\s*=\s*["\']?(\d+)(?:px)?(?=["\'\s/>])', tag, re.I)
        return int(m.group(1)) if m else None

    def fix(m):
        tag = m.group(0)
        w, h = attr_int(tag, "width"), attr_int(tag, "height")
        if w is not None and h is not None and w <= 2 and h <= 2:
            return ""
        sm = re.search(r'style\s*=\s*(["\'])(.*?)\1', tag, re.I | re.S)
        css = sm.group(2) if sm else ""
        # Bild mit fester Größe nur per Attribut (z.B. Social-Icons 24x24):
        # Größe zusätzlich per Style erzwingen, falls der Renderer die Attribute ignoriert.
        if w and h and not re.search(r'(?<![\w-])(width|height)\s*:', css, re.I):
            size = f'width:{w}px; max-width:100%; height:auto;'
            if sm:
                new_css = (css.strip().rstrip(';') + '; ' + size).lstrip('; ')
                return tag[:sm.start()] + f'style="{new_css}"' + tag[sm.end():]
            return tag[:-1].rstrip('/ \n\t') + f' style="{size}"' + ('/>' if tag.rstrip().endswith('/>') else '>')
        if not sm:
            return tag
        width_pct = re.search(r'(?<![\w-])width\s*:\s*[\d.]+%', css, re.I)
        height_fix = re.search(r'(?<![\w-])height\s*:\s*[\d.]+(px)?\s*(?=;|$)', css, re.I)
        if not (width_pct and height_fix):
            return tag
        css = re.sub(r'(?<![\w-])(width|height)\s*:[^;]*;?', '', css, flags=re.I)
        css = css.strip()
        if css and not css.endswith(';'):
            css += ';'
        css += (f' width:{w}px;' if w else ' width:auto;') + ' max-width:100%; height:auto;'
        return tag[:sm.start()] + f'style="{css.strip()}"' + tag[sm.end():]

    return re.sub(r'<img\b[^>]*>', fix, html_text, flags=re.I | re.S)

def extract_email_headers(msg):
    """Extrahiert alle wichtigen Email-Header für die Trennseite"""

    # HTML-escapen: sonst wird '<mail@domain>' als Tag interpretiert und im PDF verschluckt
    from_email = escape(str(msg.get('from', 'Unbekannt')))
    to_email = escape(str(msg.get('to', 'Unbekannt')))
    subject = escape(str(msg.get('subject', 'Ohne Betreff')))
    date_str = escape(str(msg.get('date', 'Unbekannt')))

    return {
        'from': from_email,
        'to': to_email,
        'subject': subject,
        'date': date_str,
        'utc_offset': ""
    }
def split_signature(text):
    """Trennt Signatur vom Haupttext"""
    markers = [
        "<hr",
        "\n-- \n",
        "\n--\n",
        "\n___\n",
        "\n—\n",
    ]

    lower = text.lower()
    for marker in markers:
        idx = lower.find(marker)
        if idx != -1:
            return text[:idx].strip(), text[idx:].strip()

    return text, None

# ------------------------------------------------------------------
# DATEI-KONVERTIERUNGS-FUNKTIONEN
# ------------------------------------------------------------------

def convert_csv_as_text(csv_path, pdf_path):
    """Fallback: Konvertiert CSV als Text-Tabelle (wenn csv_handler fehlt)"""
    try:
        import csv
        content = csv_path.read_text(encoding='utf-8', errors='ignore')
        
        # Einfache HTML-Darstellung
        html = f"""
        <html>
        <head>
            <style>
                body {{ font-family: Arial; margin: 20px; }}
                pre {{ background: #f5f5f5; padding: 15px; border-radius: 5px; }}
                .warning {{ color: #d9534f; }}
            </style>
        </head>
        <body>
            <h3 class='warning'>📊 CSV Datei (Fallback)</h3>
            <h4>Datei: {escape(csv_path.name)}</h4>
            <pre>{escape(content[:5000])}</pre>
        </body>
        </html>
        """
        
        HTML(string=html).write_pdf(str(pdf_path))
        csv_path.unlink()
        logger.debug(f"CSV als Text konvertiert: {csv_path.name}")
        return pdf_path
        
    except Exception as e:
        logger.error(f"CSV-Fallback fehlgeschlagen: {e}")
        return None

def convert_vcf_as_text(vcf_path, pdf_path):
    """Fallback: Konvertiert VCF als Text (wenn vcf.py fehlt)"""
    try:
        content = vcf_path.read_text(encoding='utf-8', errors='ignore')
        
        html = f"""
        <html>
        <head>
            <style>
                body {{ font-family: Arial; margin: 20px; }}
                pre {{ background: #f5f5f5; padding: 15px; }}
                .warning {{ color: #d9534f; }}
            </style>
        </head>
        <body>
            <h3 class='warning'>⚠️ VCF-Datei (Fallback)</h3>
            <h4>vCard Datei: {escape(vcf_path.name)}</h4>
            <pre>{escape(content[:5000])}</pre>
        </body>
        </html>
        """
        
        HTML(string=html).write_pdf(str(pdf_path))
        vcf_path.unlink()
        return pdf_path
    except Exception as e:
        logger.error(f"VCF-Fallback fehlgeschlagen: {e}")
        return None

def convert_as_text_fallback(src_path, pdf_path):
    """Allgemeiner Fallback für unbekannte Dateitypen"""
    try:
        # Binaerdateien (ZIP-Container, NUL-Bytes, viele Steuerzeichen) NICHT als Text ausgeben
        raw = src_path.read_bytes()[:8192]
        ctrl = sum(1 for b in raw if b < 9 or (13 < b < 32))
        is_binary = (
            b'\x00' in raw
            or raw[:2] in (b'PK', b'\x1f\x8b', b'%P')
            or (raw and ctrl / len(raw) > 0.05)
        )
        if is_binary:
            logger.warning(f"Nicht unterstützter Binär-Dateityp {src_path.suffix}: {src_path.name}")
            display_content = (
                "⚠️ Dieser Dateityp wird nicht unterstützt und konnte nicht in PDF "
                "umgewandelt werden.\nDie Originaldatei ist nicht im PDF enthalten."
            )
        else:
            content = src_path.read_text(encoding='utf-8', errors='ignore')
            display_content = escape(content[:10000])
        
        html = f"""
        <html>
        <head>
            <style>
                body {{ font-family: Arial; margin: 20px; }}
                pre {{ background: #f5f5f5; padding: 15px; font-size: 8pt; }}
                .info {{ color: #666; }}
            </style>
        </head>
        <body>
            <h4 class='info'>📄 Datei: {escape(src_path.name)}</h4>
            <pre>{display_content}</pre>
        </body>
        </html>
        """
        
        HTML(string=html).write_pdf(str(pdf_path))
        src_path.unlink()
        return pdf_path
    except Exception as e:
        logger.error(f"Allgemeiner Fallback fehlgeschlagen: {e}")
        return None

IMAGE_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tiff', '.tif', '.webp',
                    '.heic', '.heif')
SVG_EXTENSIONS = ('.svg',)
HTML_EXTENSIONS = ('.html', '.htm')

# Office-Formate, die LibreOffice (headless) zu PDF konvertiert.
# Apple iWork (.pages/.numbers/.key) laeuft ueber den LibreOffice-Importfilter libetonyek.
OFFICE_EXTENSIONS = (
    '.doc', '.docx', '.odt', '.rtf',         # Textdokumente
    '.xls', '.xlsx', '.ods',                 # Tabellen
    '.ppt', '.pptx', '.pps', '.ppsx', '.odp',  # Praesentationen
    '.pages', '.numbers', '.key',            # Apple iWork
)

def _local_only_fetcher(url, *args, **kwargs):
    """Verhindert Nachladen externer Ressourcen (Datenschutz/Tracking, GoBD-Reproduzierbarkeit)."""
    if url.startswith(('file:', 'data:')):
        from weasyprint import default_url_fetcher
        return default_url_fetcher(url, *args, **kwargs)
    raise ValueError(f"Externer Zugriff blockiert: {url[:80]}")

def convert_attachment_to_pdf(src_path, work_dir):
    """
    Konvertiert eine Anlage zu PDF falls nötig.
    WICHTIG: Dateityp-Hierarchie beachten!
    """
    ext = src_path.suffix.lower()

    # Ziel-PDF festlegen
    dst = work_dir / f"{src_path.stem}.pdf"
    
    # Bereits PDF - nichts zu tun
    if ext == '.pdf':
        return src_path
    
    # EML-Anhänge ignorieren (Rekursionsschutz)
    if ext == '.eml':
        logger.info(f"EML-Anhang ignoriert: {src_path.name}")
        src_path.unlink()
        return None
    
    # 1. CSV-DATEIEN (vor Office-Formaten prüfen!)
    if ext == '.csv':
        logger.info(f"📊 CSV erkannt: {src_path.name}")
        
        if CSV_MODULE_AVAILABLE:
            try:
                result = convert_csv_to_pdf(src_path, dst)
                if result and result.exists():
                    src_path.unlink()
                    logger.info(f"✓ CSV erfolgreich konvertiert: {src_path.name}")
                    return result
            except Exception as e:
                logger.error(f"CSV-Handler Fehler: {e}")
                # Fallback zu Text
                return convert_csv_as_text(src_path, dst)
        else:
            # Direkter Fallback
            return convert_csv_as_text(src_path, dst)
    
    # 2. VCF-DATEIEN
    elif ext == ".vcf":
        logger.info(f"📇 VCF erkannt: {src_path.name}")
        
        if VCF_MODULE_AVAILABLE:
            try:
                result = convert_single_vcf_to_pdf(src_path, dst)
                if result and result.exists():
                    src_path.unlink()
                    logger.info(f"✓ VCF erfolgreich konvertiert: {src_path.name}")
                    return result
            except Exception as e:
                logger.error(f"VCF-Konvertierung fehlgeschlagen: {e}")
                return convert_vcf_as_text(src_path, dst)
        else:
            # Fallback ohne vcf.py
            return convert_vcf_as_text(src_path, dst)
    
    # 3. BILDER
    elif ext in IMAGE_EXTENSIONS:
        try:
            pdf_file = work_dir / (src_path.stem + ".pdf")
            img = Image.open(src_path)
            from PIL import ImageOps
            frames = []
            for i in range(getattr(img, "n_frames", 1)):
                img.seek(i)
                fr = ImageOps.exif_transpose(img.copy())
                if fr.mode != 'RGB':
                    fr = fr.convert('RGB')
                frames.append(fr)
            frames[0].save(pdf_file, "PDF", resolution=100.0,
                           save_all=len(frames) > 1, append_images=frames[1:])
            src_path.unlink()
            logger.info(f"🖼️  Bild konvertiert: {src_path.name}")
            return pdf_file
        except Exception as e:
            logger.error(f"Bildkonvertierungsfehler {src_path}: {e}")
            return None
    
    # 3b. SVG
    elif ext in SVG_EXTENSIONS:
        try:
            svg_uri = src_path.resolve().as_uri()
            html = ("<html><body style='margin:0'><img src='" + svg_uri +
                    "' style='max-width:100%;max-height:250mm'></body></html>")
            HTML(string=html, base_url=str(work_dir) + "/",
                 url_fetcher=_local_only_fetcher).write_pdf(str(dst))
            src_path.unlink()
            logger.info(f"🖼️  SVG konvertiert: {src_path.name}")
            return dst
        except Exception as e:
            logger.error(f"SVG-Konvertierungsfehler {src_path}: {e}")
            return convert_as_text_fallback(src_path, dst)

    # 3c. HTML-Anhaenge (ohne Nachladen externer Inhalte)
    elif ext in HTML_EXTENSIONS:
        try:
            raw = src_path.read_bytes()
            try:
                import chardet
                enc = chardet.detect(raw[:50000]).get('encoding') or 'utf-8'
            except Exception:
                enc = 'utf-8'
            html_text = raw.decode(enc, errors='replace')
            HTML(string=html_text, url_fetcher=_local_only_fetcher).write_pdf(str(dst))
            src_path.unlink()
            logger.info(f"🌐 HTML konvertiert: {src_path.name}")
            return dst
        except Exception as e:
            logger.error(f"HTML-Konvertierungsfehler {src_path}: {e}")
            return convert_as_text_fallback(src_path, dst)

    # 3d. ICS (Kalendereinladungen)
    elif ext == '.ics':
        try:
            if ICS_MODULE_AVAILABLE:
                convert_ics_to_pdf(src_path, dst)
                src_path.unlink()
                logger.info(f"📅 ICS konvertiert: {src_path.name}")
                return dst
        except Exception as e:
            logger.error(f"ICS-Konvertierungsfehler {src_path}: {e}")
        return convert_as_text_fallback(src_path, dst)

    # 4. OFFICE-DOKUMENTE (Excel, Word, etc.)
    elif ext in OFFICE_EXTENSIONS:
        try:
            import subprocess
            logger.info(f"📄 Office-Dokument konvertieren: {src_path.name}")
            
            subprocess.run([
                'libreoffice', '--headless', '--convert-to', 'pdf',
                '--outdir', str(work_dir), str(src_path)
            ], check=True, timeout=120)
            
            pdf_file = work_dir / (src_path.stem + ".pdf")
            if pdf_file.exists():
                src_path.unlink()
                logger.info(f"✓ Office-Dokument konvertiert: {src_path.name}")
                return pdf_file
            else:
                logger.error(f"LibreOffice: PDF wurde nicht erstellt für {src_path}")
                return None
        except Exception as e:
            logger.error(f"LibreOffice Fehler {src_path}: {e}")
            return None
    
    # 5. ANDERE DATEITYPEN (Fallback)
    else:
        logger.debug(f"Ignoriere unbekannten Dateityp {ext}: {src_path.name}")
        return convert_as_text_fallback(src_path, dst)

def convert_pdf_to_images(pdf_path, work_dir):
    """Konvertiert PDF-Seiten zu PNG-Bildern für die Einbettung"""
    try:
        import subprocess
        
        # Überprüfen ob pdftoppm verfügbar ist
        try:
            subprocess.run(['pdftoppm', '-v'], capture_output=True, check=True)
        except:
            logger.debug("pdftoppm nicht verfügbar, kann PDF nicht in Bilder konvertieren")
            return []
        
        # PDF zu PNG konvertieren
        image_prefix = work_dir / f"{pdf_path.stem}_page"
        subprocess.run([
            'pdftoppm', '-png', '-r', '150', 
            str(pdf_path), str(image_prefix)
        ], check=True, timeout=60)
        
        # Alle erstellten PNG-Dateien sammeln
        image_files = sorted(work_dir.glob(f"{pdf_path.stem}_page-*.png"))
        logger.debug(f"PDF zu {len(image_files)} Bildern konvertiert")
        return image_files
        
    except Exception as e:
        logger.error(f"PDF to Image Konvertierungsfehler {pdf_path}: {e}")
        return []

# ------------------------------------------------------------------
# HAUPTVERARBEITUNG
# ------------------------------------------------------------------

_er_gemeldet = set()   # Mails, deren E-Rechnungs-Fehler schon gemeldet wurde (kein Log-Spam je Durchlauf)

def process_eml(eml_path: str):
    """Verarbeitet eine einzelne EML-Datei"""
    try:
        eml_path = Path(eml_path)
        msg = email.message_from_binary_file(eml_path.open('rb'), policy=policy.default)
        
        # Dateinamen säubern
        subject = "".join(c if c.isalnum() or c in " -_()[]" else "_" for c in (msg.get('subject') or 'Ohne Betreff'))[:100]
        now = datetime.now()
        final_name = eml_path.with_suffix(".pdf").name

        logger.debug(f"📧 Verarbeite E-Mail: {eml_path.name}")
        logger.debug(f"   Betreff: {msg.get('subject', 'Ohne Betreff')}")

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            attachments = []
            e_invoices = []      # erkannte E-Rechnungen (XRechnung / ZUGFeRD)
            er_info = {}         # Anlagen-Nr -> E-Rechnungs-Info (fuer den Hinweis auf der Trennseite)

            # Email-Header extrahieren
            headers = extract_email_headers(msg)

            # Anlagen verarbeiten
            for part in msg.walk():
                filename = part.get_filename()
                if not filename or part.get_content_disposition() not in ['attachment', 'inline']:
                    continue
                
                filename = Path(filename).name
                src = work / filename
                payload = part.get_payload(decode=True)
                if not payload:
                    continue
                    
                src.write_bytes(payload)

                # E-Rechnung? Rohdatei wird zuerst bytegleich gesichert (wirft ERechnungArchivFehler,
                # wenn der Mount fehlt: dann bleibt die Mail im Eingang)
                er = e_rechnung.pruefe_anlage(filename, payload, work, eml_path.name)
                if er:
                    e_invoices.append(er)
                    if er["art"] == "XRechnung" and er["view_pdf"]:
                        # reine XML: lesbare Ansicht statt Text-Fallback, Seiten kommen ins Mail-PDF
                        src.unlink()
                        attachments.append((len(attachments)+1, er["view_pdf"], filename))
                        er_info[len(attachments)] = er
                        continue

                # Anlage zu PDF konvertieren
                pdf_attachment = convert_attachment_to_pdf(src, work)
                if pdf_attachment and pdf_attachment.exists():
                    attachments.append((len(attachments)+1, pdf_attachment, filename))
                    if er:
                        er_info[len(attachments)] = er
                    logger.debug(f"   Anlage konvertiert: {filename} → {pdf_attachment.name}")
                else:
                    if src.exists() and src.suffix.lower() != '.eml':
                        logger.debug(f"   Anlage konnte nicht konvertiert werden: {filename}")

            # Anlagen: JEDE ANLAGE MIT EIGENER TRENNSEITE (HTML) + Originalseiten als ECHTE PDF-Seiten.
            # Die PDF-Seiten werden NICHT mehr in Bilder gewandelt -> Textebene bleibt durchsuchbar.
            # attachment_parts: ("html", fragment, lesezeichen, stempel) | ("pdf", PdfReader, lesezeichen, auf_a4, stempel)
            attachment_parts = []
            separator_on = config.get("separator_page", "on").lower() == "on"
            stamp_on = config.get("attachment_stamp", "on").lower() == "on"   # Seitenstempel "Anlage n: name - Seite i/n"
            for num, pdf_path, name in attachments:
                title = config["separator_text"].format(num=num, name=name)
                bookmark = title
                stamp = title if stamp_on else None
                # Hinweis fuer Formate, die LibreOffice nur naeherungsweise abbildet (Numbers: freie Blaetter
                # werden in Tabellen + Grafik-Blatt zerlegt und in Kacheln auf Seiten verteilt)
                layout_hint = ""
                hint_html = ""
                if Path(name).suffix.strip().lower() == ".numbers":
                    layout_hint = (
                        "Hinweis: Layout und Reihenfolge der Inhalte können vom Original abweichen "
                        "(Apple Numbers). Bitte bei Bedarf die Originaldatei beachten."
                    )
                    hint_html = f'<div style="font-size: 9pt; color: #777; margin-top: 8mm;">{escape(layout_hint)}</div>'

                er_i = er_info.get(num)
                if er_i:
                    hint_html += (f'<div style="font-size: 9pt; color: #222; margin: 8mm 10mm 0 10mm; padding: 3mm; '
                                  f'border: 0.5px solid #888; text-align: left;">{escape(er_i["hinweis"])}</div>')

                # TRENNSEITE für jede Anlage - NUR WENN separator_page = "on"
                if separator_on:
                    attachment_parts.append(("html", f'''
                        <div>
                            <div style="margin: 5mm 5mm 5mm 5mm;">
                                <!-- Email Header -->
                                <div style="margin-bottom: 15mm; padding: 3mm; background: #f8f9fa; border-radius: 2mm;">
                                    <table class="hdr-table" style="font-family: Arial; font-size: 9pt; color: #555; width: 100%;">
                                        <tr>
                                            <td style="width: 15mm; font-weight: bold; vertical-align: top; padding-top: 1mm;">Von:</td>
                                            <td style="word-wrap: break-word; overflow-wrap: break-word;">{headers["from"]}</td>
                                        </tr>
                                        <tr>
                                            <td style="font-weight: bold; vertical-align: top; padding-top: 1mm;">An:</td>
                                            <td style="word-wrap: break-word; overflow-wrap: break-word;">{headers["to"]}</td>
                                        </tr>
                                        <tr>
                                            <td style="font-weight: bold; vertical-align: top; padding-top: 1mm;">Betreff:</td>
                                            <td style="word-wrap: break-word; overflow-wrap: break-word;">{headers["subject"]}</td>
                                        </tr>
                                        <tr>
                                            <td style="font-weight: bold; vertical-align: top; padding-top: 1mm;">Datum:</td>
                                            <td style="word-wrap: break-word; overflow-wrap: break-word;">{headers["date"]}</td>
                                        </tr>
                                    </table>
                                </div>

                                <!-- Anlagen-Titel - ZENTRIERT -->
                                <div style="text-align: center; margin: 30mm 0 20mm 0;">
                                    <div style="font-size: 12pt; color: #333; font-weight: bold; margin-bottom: 5mm;">
                                        {escape(title)}
                                    </div>
                                    {hint_html}
                                </div>
                            </div>
                        </div>
                        ''', bookmark, None))
                    bookmark = None

                # Normalfall: Original-PDF-Seiten unverändert übernehmen (Bild-Anlagen auf A4 einpassen)
                reader = open_pdf_for_merge(pdf_path)
                if reader is not None:
                    attachment_parts.append(("pdf", reader, bookmark, Path(name).suffix.lower() in IMAGE_EXTENSIONS, stamp))
                    continue

                # Fallback (verschlüsselt/defekt): wie bisher als Bilder einbetten
                logger.warning(f"Anlage '{name}': PDF nicht übernehmbar, Fallback auf Seitenbilder (ohne Textebene)")
                image_files = convert_pdf_to_images(pdf_path, work)
                if image_files:
                    fallback_html = ""
                    for i, img_path in enumerate(image_files):
                        page_break = "page-break-before:always;" if i > 0 else ""
                        fallback_html += f'''
                            <div style="{page_break}">
                                <div style="margin: 5mm 5mm 5mm 5mm;">
                                    <img src="{img_path.name}" style="width: 100%; max-width: 100%; border: 0.5px solid #ccc;">
                                </div>
                            </div>
                            '''
                else:
                    fallback_html = f'''
                        <div style="margin: 20mm; text-align: center;">
                            <p style="color: #666; font-style: italic;">
                                Anlage "{escape(name)}" konnte nicht als Vorschau angezeigt werden.
                            </p>
                        </div>
                        '''
                attachment_parts.append(("html", fallback_html, bookmark, stamp))

            # Gesamtes HTML-Dokument
            body = normalize_email_images(extract_body(msg))
            
            html_head = f'''
            <html>
            <head>
                <meta charset="utf-8">
                <style>
                    body {{
                        font-family: Arial, sans-serif;
                        margin: 5mm 5mm 5mm 5mm;
                        line-height: 1.4;
                        color: #333;
                        text-align: left;
                        font-size: 10pt;
                        word-wrap: break-word;
                        overflow-wrap: break-word;
                    }}
                    .email-header {{
                        background: #f8f9fa;
                        padding: 3mm;
                        border-left: 1mm solid #007cba;
                        margin-bottom: 3mm;
                        border-radius: 1mm;
                        page-break-inside: avoid;
                    }}
                    .email-header h1 {{
                        font-size: 12pt;
                        margin-top: 0;
                        margin-bottom: 2mm;
                        color: #007cba;
                        text-align: left;
                    }}
                    .email-body {{
                        margin-top: 3mm;
                        font-weight: normal;
                        font-size: 10pt;
                        max-width: 100%;
                    }}
                    /* Bilder im Email-Body skalieren */
                    .email-body img {{
                        max-width: 100%;
                        max-height: 150mm;
                        height: auto;
                        display: block;
                        margin: 2mm auto;
                    }}
                    /* Tabellen skalieren */
                    .email-body table {{
                        max-width: 100%;
                        overflow: auto;
                    }}
                    /* Alle Elemente skalieren */
                    /* MJML-Mails (z.B. Wise): Spalten sind inline-block mit width:100%.
                       WeasyPrint leitet daraus die Zellbreite aus dem Textmaximum ab, der
                       Inhalt läuft rechts aus der Seite. Als Block = volle Zellbreite. */
                    .email-body div[class*="mj-column-per-100"] {{
                        display: block !important;
                        width: 100% !important;
                    }}
                    .email-body * {{
                        max-width: 100%;
                    }}
                    /* Pre/Code umbrechen */
                    .email-body pre,
                    .email-body code {{
                        white-space: pre-wrap;
                        word-wrap: break-word;
                    }}
                    /* Nur Kopf-Tabellen (Header/Trennseite) - NICHT die Layout-Tabellen der Mail */
                    table.hdr-table {{
                        border-collapse: collapse;
                        width: 100%;
                        max-width: 100%;
                    }}
                    table.hdr-table td {{
                        padding: 1mm 2mm 1mm 0;
                        vertical-align: top;
                        border-bottom: 0.5px solid #eee;
                        text-align: left;
                        font-weight: normal;
                        font-size: 9pt;
                        word-wrap: break-word;
                        overflow-wrap: break-word;
                    }}
                    table.hdr-table td:first-child {{
                        font-weight: bold;
                        width: 15mm;
                        color: #555;
                        min-width: 15mm;
                    }}
                    .attachment-info {{
                        background: #e7f3ff;
                        border: 0.5px solid #b3d9ff;
                        padding: 2mm;
                        border-radius: 1mm;
                        margin: 3mm 0;
                        font-size: 9pt;
                        font-weight: normal;
                        page-break-inside: avoid;
                        text-align: left;
                    }}
                    /* Anlagen-Bilder skalieren */
                    img {{
                        max-width: 100%;
                        height: auto;
                        page-break-inside: avoid;
                    }}
                    h1, h2, h3 {{
                        font-weight: normal;
                        text-align: left;
                        page-break-after: avoid;
                    }}
                    /* Lange URLs und Wörter umbrechen */
                    a {{
                        word-break: break-all;
                    }}
                    /* Container für den gesamten Inhalt */
                    .content-container {{
                        max-width: 100%;
                        overflow-wrap: break-word;
                    }}
                </style>
            </head>
            '''
            html = html_head + f'''
            <body>
                <div class="content-container">
                    <!-- Haupt-Email-Inhalt -->
                    <div class="email-header">
                        <h1>E-Mail</h1>
                        <table class="hdr-table">
                            <tr>
                                <td>Von:</td>
                                <td style="word-wrap: break-word; overflow-wrap: break-word;">{headers["from"]}</td>
                            </tr>
                            <tr>
                                <td>An:</td>
                                <td style="word-wrap: break-word; overflow-wrap: break-word;">{headers["to"]}</td>
                            </tr>
                            <tr>
                                <td>Betreff:</td>
                                <td style="word-wrap: break-word; overflow-wrap: break-word;">{headers["subject"]}</td>
                            </tr>
                            <tr>
                                <td>Datum:</td>
                                <td style="word-wrap: break-word; overflow-wrap: break-word;">{headers["date"]}</td>
                            </tr>
                        </table>
                    </div>
                    
                    <div class="email-body">
                        {body}
                    </div>
                    
                    <!-- Hinweis auf Anlagen -->
                    {f'<div class="attachment-info"><strong>📎 Diese E-Mail enthält {len(attachments)} Anlage(n)</strong></div>' if attachments else ''}
                    
                </div>
            </body>
            </html>
            '''

            # PDF erstellen
            font_config = FontConfiguration()
            css = CSS(string='''
                @page { 
                    margin: 5mm; 
                }
                body { 
                    font-family: 
                        "Noto Sans",
                        "Noto Sans Thai",
                        "Noto Sans Arabic",
                        "Noto Sans CJK",
                        "Noto Color Emoji",
                        sans-serif;
                    line-height: 1.4;
                    text-align: left;
                    font-weight: normal;
                    font-size: 10pt;
                    word-wrap: break-word;
                    overflow-wrap: break-word;
                }
                /* CID-Bilder automatisch ausblenden - KEIN FEHLER MEHR! */
                img[src^="cid:"],
                img[src*="cid:"],
                *[background^="cid:"],
                *[background*="cid:"] {
                    display: none !important;
                    visibility: hidden !important;
                    width: 0 !important;
                    height: 0 !important;
                    opacity: 0 !important;
                }
                /* Leere/fehlende Bilder ausblenden */
                img:not([src]),
                img[src=""],
                img[src=" "],
                img:not([src]):not([alt]) {
                    display: none !important;
                }
                /* Placeholder für entfernte Bilder */
                .cid-placeholder {
                    display: block;
                    background: #f5f5f5;
                    border: 1px dashed #ccc;
                    padding: 10px;
                    margin: 5px 0;
                    color: #666;
                    font-style: italic;
                    text-align: center;
                }
                .email-body img {
                    max-width: 100%;
                    max-height: 150mm;
                    height: auto;
                    display: block;
                    margin: 2mm auto;
                }
                .email-body table {
                    max-width: 100%;
                    overflow: auto;
                }
                /* MJML-Spalten (z.B. Wise) als Block darstellen */
                .email-body div[class*="mj-column-per-100"] {
                    display: block !important;
                    width: 100% !important;
                }
                .email-body * {
                    max-width: 100%;
                }
                pre, code {
                    white-space: pre-wrap;
                    word-wrap: break-word;
                }
                .email-header {
                    page-break-inside: avoid;
                }
                table.hdr-table td {
                    word-wrap: break-word;
                    overflow-wrap: break-word;
                }
            ''', font_config=font_config)
            
            def render_html(fragment, filename):
                out = work / filename
                HTML(string=fragment, base_url=str(work)).write_pdf(
                    str(out), stylesheets=[css], font_config=font_config)
                return out

            temp_pdf = work / final_name
            merge_items = [(open_pdf_for_merge(render_html(html, "_part_mail.pdf")), None, False, None)]
            for idx, part in enumerate(attachment_parts):
                if part[0] == "html":
                    seg = html_head + '<body><div class="content-container">' + part[1] + '</div></body></html>'
                    merge_items.append((open_pdf_for_merge(render_html(seg, f"_part_{idx}.pdf")), part[2], False, part[3]))
                else:
                    merge_items.append((part[1], part[2], part[3], part[4]))
            merge_pdfs(merge_items, temp_pdf)
            
            separator_status = "aktiv" if config.get("separator_page", "on").lower() == "on" else "inaktiv"
            logger.info(f"DATEI KONVERTIERT: {final_name} ({len(attachments)} Anlagen, Trennseiten: {separator_status})")

            # PDF an beide Zielorte kopieren
            windows_consume = Path("/consume")
            windows_consume.mkdir(exist_ok=True)
            shutil.copy2(str(temp_pdf), str(windows_consume / final_name))

            container_consume = Path("/usr/src/paperless/consume")
            container_consume.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(temp_pdf), str(container_consume / final_name))

            logger.debug(f"   PDF kopiert nach: /consume/{final_name}")

            # E-Rechnung: ZUGFeRD-Original bzw. Wrapper-PDF zusaetzlich an Paperless, danach Nachweis.
            # Dubletten (gleiche XML schon an Paperless uebergeben) werden nicht erneut uebergeben.
            for k, er in enumerate(e_invoices, 1):
                ziel = None
                if er["schon_weitergegeben"]:
                    logger.info(f"E-Rechnung '{er['datei']}': Dublette (SHA-256 {er['sha256'][:12]}...), "
                                f"nicht erneut an Paperless uebergeben")
                else:
                    if er["art"] == "ZUGFeRD":
                        daten, basis = er["original_pdf"], e_rechnung.safe_name(er["datei"])
                    else:
                        daten, basis = er["wrapper_bytes"], e_rechnung.safe_name(Path(er["datei"]).stem) + ".pdf"
                    if daten:
                        if not basis.lower().endswith(".pdf"):
                            basis += ".pdf"
                        ziel = f"{Path(final_name).stem}_E-Rechnung{k}_{basis}"
                        for zielverz in (Path("/consume"), Path("/usr/src/paperless/consume")):
                            zielverz.mkdir(parents=True, exist_ok=True)
                            (zielverz / ziel).write_bytes(daten)
                        logger.info(f"E-Rechnung an Paperless uebergeben: {ziel}")
                e_rechnung.protokolliere(er, weitergegeben_an=ziel)

        # Archivierung
        archive_target = ARCHIV_DIR / now.strftime("%Y") / now.strftime("%m")
        archive_target.mkdir(parents=True, exist_ok=True)
        shutil.move(str(eml_path), str(archive_target / eml_path.name))
        logger.info(f"DATEI ARCHIVIERT → {archive_target}")

    except e_rechnung.ERechnungArchivFehler as e:
        # NICHT nach error verschieben und nicht archivieren: die Mail bleibt im Eingang und wird
        # nach Behebung (Mount ergaenzen) beim naechsten Durchlauf normal verarbeitet.
        if eml_path.name not in _er_gemeldet:
            _er_gemeldet.add(eml_path.name)
            logger.error(f"❌ E-RECHNUNG NICHT VERARBEITET (bleibt im Eingang): {eml_path.name}: {e}")
    except Exception as e:
        logger.error(f"❌ FEHLER bei {eml_path.name}: {str(e)[:200]}")
        try:
            shutil.move(str(eml_path), str(ERROR_DIR / eml_path.name))
        except:
            pass
        
# ===================== ADDED: Archive cleanup based on archive_retention_days =====================
def cleanup_archive():
    try:
        retention = config.get("archive_retention_days", 0)
        if retention <= 0:
            logger.debug("Archiv-Bereinigung deaktiviert (retention_days <= 0)")
            return

        from datetime import timedelta, datetime
        cutoff = datetime.now() - timedelta(days=retention)
        deleted_count = 0
        
        for f in ARCHIV_DIR.rglob("*"):
            if f.is_file():
                try:
                    file_mtime = datetime.fromtimestamp(f.stat().st_mtime)
                    if file_mtime < cutoff:
                        f.unlink()
                        deleted_count += 1
                except Exception as e:
                    logger.debug(f"Konnte Datei nicht prüfen/löschen {f}: {e}")
        
        if deleted_count > 0:
            logger.info(f"Archiv bereinigt: {deleted_count} Datei(en) älter als {retention} Tage gelöscht")
        
    except Exception as e:
        logger.error(f"Fehler bei Archiv-Bereinigung: {e}")
# ================================================================================================


# ------------------------------------------------------------------
# HAUPTSCHLEIFE
# ------------------------------------------------------------------

if __name__ == "__main__":
    # Zeige Start-Banner
    print_start_banner()

    # Fehlende neue Einstellungen in config.json eintragen
    ensure_config_keys()

    # E-Rechnung: ohne echten Mount keine E-Rechnungs-Verarbeitung (laute Meldung)
    if not e_rechnung.archiv_bereit():
        logger.error("=" * 60)
        logger.error(f"E-RECHNUNG GESPERRT: {E_RECHNUNG_DIR} ist kein eingebundener Docker-Mount.")
        logger.error("Mails mit XRechnung/ZUGFeRD bleiben im Eingang liegen, damit keine XML verloren geht.")
        logger.error("Abhilfe: in docker-compose.yml './data/archiv-e-rechnung:/app/archiv-e-rechnung' eintragen.")
        logger.error("=" * 60)

    # Polling-Intervall (einmalig, INFO)
    logger.info(f"Polling every: {config.get('poll_interval_seconds', 300)} seconds")

    while True:
        try:
            eml_files = list(INPUT_DIR.glob("*.eml"))

            if eml_files:
                logger.debug(f"📂 Gefunden: {len(eml_files)} EML-Datei(en)")
                for eml_file in eml_files:
                    process_eml(str(eml_file))
            
            # ARCHIV-BEREINIGUNG basierend auf retention_days
            cleanup_archive()

            # E-Rechnung: abgelaufene Jahrgaenge nur melden (einmal pro Tag), nie loeschen
            if e_rechnung.archiv_bereit():
                e_rechnung.melde_ausgelaufene()

        except Exception as e:
            logger.error(f"⚠️  Loop-Fehler: {e}")

        time.sleep(config.get("poll_interval_seconds", 300))
