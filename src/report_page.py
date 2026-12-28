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

"""Report-Seite fuer Anlagen, die nicht in das PDF uebernommen werden.

Die Seite ersetzt die Trennseite der Anlage und wird auch bei separator_page = "off" ausgegeben.
"""
import io
import logging
import re
import zipfile
from html import escape
from pathlib import Path

from pypdf import PdfReader

logger = logging.getLogger("eml2pdf")

# ------------------------------------------------------------------
# NICHT UNTERSTUETZTE DATEIENDUNGEN (Liste auch in der README pflegen)
# ------------------------------------------------------------------
_GROUPS = {
    "Archive": {
        "ZIP files": (".zip",), "RAR files": (".rar",), "7-Zip files": (".7z",),
        "TAR archives": (".tar", ".tgz", ".tbz2", ".txz"),
        "Compressed files": (".gz", ".bz2", ".xz", ".zst"),
        "CAB, ARJ and LZH archives": (".cab", ".arj", ".lzh"),
    },
    "Programme": {
        "Program files": (".exe", ".dll", ".com", ".scr", ".bin", ".app", ".jar"),
        "Installation packages": (".msi", ".pkg", ".deb", ".rpm", ".apk", ".ipa"),
        "Disk images": (".iso", ".img", ".dmg"),
    },
    "Medien": {
        "Audio files": (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".wma", ".amr", ".opus"),
        "Video files": (".mp4", ".mov", ".avi", ".mkv", ".wmv", ".webm", ".m4v", ".3gp"),
    },
    "Sonstige": {
        "Outlook files": (".msg", ".pst", ".ost"),
        "Databases": (".db", ".sqlite", ".mdb", ".accdb"),
        "Office files with macros or in binary format": (".docm", ".xlsm", ".xlsb", ".pptm"),
        "Graphics and CAD project files": (".psd", ".ai", ".indd", ".dwg"),
    },
}
UNSUPPORTED = {ext: label for group in _GROUPS.values()
               for label, extensions in group.items() for ext in extensions}

PASSWORD_HINT = "Open the original from the e-mail. You need the password from the sender."
DEFAULT_HINT = "Open the original from the e-mail with a suitable program."


SIGNATURE = object()     # Ergebnis von classify_crypto: reine Signaturdatei
_SIGNATURE_TYPES = ("application/pkcs7-signature", "application/x-pkcs7-signature", "application/pgp-signature")
_WRAPPED_TYPES = ("application/pkcs7-mime", "application/x-pkcs7-mime")


# PGP direkt im Mailtext (ohne Anhang). Der lange Base64-Lauf unterscheidet einen echten Block
# von einer Mail, die nur ueber diese Zeilen schreibt.
PGP_NOTICE = ("[This part of the e-mail is PGP-encrypted and cannot be shown. "
              "The original is in the archived e-mail.]")
_PGP_BLOCK = re.compile(r"-----BEGIN PGP MESSAGE-----(?:(?!-----BEGIN PGP).)*?-----END PGP MESSAGE-----", re.DOTALL)


def hide_pgp(text):
    """Ersetzt PGP-verschluesselte Bloecke im Mailtext durch einen Hinweis."""
    return _PGP_BLOCK.sub(
        lambda m: PGP_NOTICE if re.search(r"[A-Za-z0-9+/]{40}", m.group(0)) else m.group(0), text)


def classify_crypto(part, filename):
    """SIGNATURE = nur nennen; NotIncluded = Inhalt nicht lesbar (Report-Seite); None = normale Datei."""
    ctype = part.get_content_type()
    ext = Path(filename or "").suffix.lower()
    if ctype in _SIGNATURE_TYPES or ext == ".p7s":
        return SIGNATURE
    if ctype in _WRAPPED_TYPES or ext == ".p7m":
        if str(part.get_param("smime-type") or "").lower() == "signed-data":
            return NotIncluded("Signed S/MIME content wrapped in one file (opaque signature); it cannot be read.",
                               "Open the original e-mail in a mail program.")
        return NotIncluded("Encrypted S/MIME content; it cannot be read without the recipient's key.",
                           "Open the original e-mail in a mail program that has your key.")
    if ext in (".asc", ".pgp", ".gpg"):
        head = (part.get_payload(decode=True) or b"")[:200].lstrip()
        if head.startswith(b"-----BEGIN PGP SIGNATURE-----"):
            return SIGNATURE
        if ext != ".asc" or head.startswith(b"-----BEGIN PGP MESSAGE-----"):
            return NotIncluded("PGP-encrypted content; it cannot be read without the recipient's key.",
                               "Decrypt the original with your PGP program.")
    return None


class NotIncluded(Exception):
    """Eine Anlage kommt nicht ins PDF. reason = Warum, hint = Was tun."""

    def __init__(self, reason, hint=DEFAULT_HINT):
        super().__init__(reason)
        self.reason = reason
        self.hint = hint


def _archive_is_encrypted(path, ext):
    if ext == ".zip":
        with zipfile.ZipFile(path) as archive:
            return any(info.flag_bits & 0x1 for info in archive.infolist())
    if ext == ".rar":
        import rarfile
        with rarfile.RarFile(path) as archive:
            return archive.needs_password()
    if ext == ".7z":
        import py7zr
        try:
            with py7zr.SevenZipFile(path) as archive:
                return archive.needs_password()
        except py7zr.PasswordRequired:
            return True
    return False


def _office_is_encrypted(path, ext):
    if ext in (".odt", ".ods", ".odp"):
        with zipfile.ZipFile(path) as doc:
            return b"encryption-data" in doc.read("META-INF/manifest.xml")
    import msoffcrypto
    with open(path, "rb") as handle:
        office = msoffcrypto.OfficeFile(handle)
        if not office.is_encrypted():
            return False
        # Excel-Standardkennwort (reiner Blattschutz): oeffnet ohne Eingabe, also kein Kennwortschutz
        try:
            check = {"verify_password": True} if type(office).__name__ == "OOXMLFile" else {}
            office.load_key(password="VelvetSweatshop", **check)
            return False
        except Exception:
            return True


def _iwork_is_encrypted(path):
    """Pages/Numbers/Keynote mit Kennwort enthalten den Pruefwert '.iwpv2'; aeltere ggf. ZIP-Kennwort."""
    with zipfile.ZipFile(path) as doc:
        return any(info.filename.rsplit("/", 1)[-1] == ".iwpv2" or info.flag_bits & 0x1 for info in doc.infolist())


def _pdf_needs_password(path):
    reader = PdfReader(str(path), strict=False)
    return reader.is_encrypted and not reader.decrypt("")


_OFFICE = (".doc", ".docx", ".docm", ".xls", ".xlsx", ".xlsm", ".xlsb", ".ppt", ".pptx", ".pptm",
           ".pps", ".ppsx", ".odt", ".ods", ".odp")


# Dateityp im Klartext fuer die Report-Seite
_OFFICE_KIND = {".doc": "Word document", ".docx": "Word document", ".xls": "Excel file", ".xlsx": "Excel file",
                ".ppt": "PowerPoint presentation", ".pptx": "PowerPoint presentation",
                ".pps": "PowerPoint presentation", ".ppsx": "PowerPoint presentation",
                ".odt": "OpenDocument text", ".ods": "OpenDocument spreadsheet",
                ".odp": "OpenDocument presentation",
                ".pages": "Pages document", ".numbers": "Numbers spreadsheet", ".key": "Keynote presentation"}


def check_attachment(path):
    """Prueft vor der Konvertierung. Wirft NotIncluded bei Kennwortschutz oder gesperrtem Dateityp."""
    ext = path.suffix.strip().lower()
    label = UNSUPPORTED.get(ext)

    encrypted = False
    try:
        if label and ext in (".zip", ".rar", ".7z"):
            encrypted = _archive_is_encrypted(path, ext)
        elif ext in _OFFICE:
            encrypted = _office_is_encrypted(path, ext)
        elif ext in (".pages", ".numbers", ".key"):
            encrypted = _iwork_is_encrypted(path)
        elif ext == ".pdf":
            encrypted = _pdf_needs_password(path)
    except Exception as e:      # defekte Datei: die Konvertierung meldet den Fehler
        logger.debug(f"Kennwortpruefung nicht moeglich ({path.name}): {e}")

    if path.name.lower() == "winmail.dat":
        raise NotIncluded("The Outlook format winmail.dat is not supported.",
                          "Ask the sender to send the message again as HTML or plain text.")
    if label:
        reason = f"{label} are not supported."
        if encrypted:
            raise NotIncluded(reason + " The archive is also password-protected.", PASSWORD_HINT)
        raise NotIncluded(reason)
    if encrypted:
        kind = "PDF" if ext == ".pdf" else _OFFICE_KIND.get(ext, "Office document")
        raise NotIncluded(f"The {kind} is password-protected.", PASSWORD_HINT)


def _size(number):
    if number < 1024:
        return f"{number} bytes"
    if number < 1024 * 1024:
        return f"{number / 1024:.1f} KB"
    return f"{number / 1024 / 1024:.1f} MB"


def build_report(headers, title, name, size, problem, eml_name):
    """HTML-Fragment der Report-Seite. headers sind bereits HTML-sicher (wie auf der Trennseite)."""
    mail_rows = "".join(
        f'<tr><td>{label}</td><td style="overflow-wrap: break-word;">{headers[key]}</td></tr>'
        for label, key in (("From:", "from"), ("To:", "to"), ("Subject:", "subject"), ("Date:", "date")))
    rows = "".join(
        f'<tr><td style="width: 28mm; font-weight: bold; vertical-align: top; padding: 2mm 3mm 2mm 0;">{label}</td>'
        f'<td style="vertical-align: top; padding: 2mm 0; overflow-wrap: anywhere;">{escape(value)}</td></tr>'
        for label, value in (
            ("File:", name),
            ("Size:", _size(size)),
            ("Why:", problem.reason),
            ("What to do:", problem.hint),
            ("Original:", f"In the archived e-mail {eml_name} (kept according to the archive setting)"),
        ))
    return f"""
        <div style="margin: 5mm;">
            <div style="margin-bottom: 15mm; padding: 3mm; background: #f8f9fa; border-radius: 2mm;">
                <table class="hdr-table" style="font-size: 9pt; color: #555; width: 100%;">{mail_rows}</table>
            </div>
            <div style="text-align: center; margin: 20mm 0 10mm 0;">
                <div style="font-size: 12pt; font-weight: bold; margin-bottom: 5mm;">{escape(title)}</div>
                <div style="font-size: 12pt; font-weight: bold; color: #a00;">NOT INCLUDED IN THIS PDF</div>
            </div>
            <div style="border: 0.5px solid #a00; padding: 4mm;">
                <table style="width: 100%; border-collapse: collapse; font-size: 10pt;">{rows}</table>
            </div>
        </div>
    """
