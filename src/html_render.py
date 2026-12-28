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

"""HTML -> PDF mit zwei Engines.

Standard ist WeasyPrint fuer Schriften, deren Textebene geprueft sauber ist (Latein,
Griechisch, Kyrillisch, Armenisch, Georgisch, Aethiopisch, CJK, Hangul, Symbole, Emoji).
Enthaelt der Text irgendein anderes Zeichen (Thai, Arabisch, Hebraeisch, indische
Schriften, Khmer, Myanmar, ... und alle seltenen Schriften), schreibt WeasyPrint eine
fehlerhafte Textebene in die PDF (Leerzeichen mitten im Wort, verlorene Zeichen wie
das Thai-Zeichen Sara Am). Fuer diese Texte rendert Headless-Chromium, dessen
Textebene korrekt ist. Schlaegt Chromium fehl, rendert WeasyPrint als Rueckfall
(Warnung im Log). Die Auswahl trifft das Programm selbst, es gibt keinen Schalter.

Verhalten wie bisher bei WeasyPrint: Bilder (lokal, data:, http/https) werden geladen.
Zusaetzlich verbietet eine Content-Security-Policy Skripte, Frames, Formulare und
externe Stylesheets/Schriften.
"""
import html as _html
import logging
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

logger = logging.getLogger("eml2pdf")

CHROMIUM_TIMEOUT = 120  # Sekunden je Rendervorgang

# Zeichen, bei denen WeasyPrint eine geprueft saubere Textebene schreibt ("sichere" Schriften).
# Alles ausserhalb dieser Bereiche loest Chromium aus (Allow-List: seltene Schriften sind so
# automatisch abgedeckt, ohne dass sie einzeln nachgetragen werden muessen).
_SAFE_RANGES = (
    "\u0000-\u036F"        # Latein (Basic, Latin-1, Erweiterungen A/B, IPA) + Kombinationszeichen
    "\u0370-\u03FF"        # Griechisch
    "\u0400-\u052F"        # Kyrillisch (+ Ergaenzung)
    "\u0530-\u058F"        # Armenisch
    "\u10A0-\u10FF"        # Georgisch
    "\u1100-\u11FF"        # Hangul Jamo
    "\u1200-\u139F"        # Aethiopisch
    "\u1E00-\u1FFF"        # Latein erweitert, Griechisch erweitert
    "\u2000-\u2BFF"        # Interpunktion, Symbole, Pfeile, Mathe, Dingbats (inkl. ZWJ/ZWNJ)
    "\u2E00-\u9FFF"        # CJK-Symbole, Kana, Hangul-Kompatibilitaet, CJK-Ideogramme
    "\uA960-\uA97F"        # Hangul Jamo erweitert A
    "\uAC00-\uD7FF"        # Hangul-Silben
    "\uF900-\uFAFF"        # CJK-Kompatibilitaets-Ideogramme
    "\uFE00-\uFE0F"        # Variationsselektoren (Emoji)
    "\uFE30-\uFE4F"        # CJK-Kompatibilitaetsformen
    "\uFF00-\uFFEF"        # Halb-/Vollbreite Formen
    "\uFFFD"                # Ersatzzeichen
    "\U0001F000-\U0001FAFF"  # Emoji und Symbole
    "\U00020000-\U0002FA1F"  # CJK-Ideogramme, Erweiterungen
    "\U000E0000-\U000E01EF"  # Tags, Variationsselektoren (Emoji-Flaggen)
)
_UNSAFE = re.compile("[^" + _SAFE_RANGES + "]")

_CHROMIUM_NAMES = ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable")

_CSP = ("default-src 'none'; img-src file: data: http: https:; style-src 'unsafe-inline'; "
        "font-src file: data:; script-src 'none'")

_BASE_CSS = ("@page{size:A4}"
             "*{-webkit-print-color-adjust:exact;print-color-adjust:exact}")


def needs_chromium(html_text):
    """True, wenn der Text ein Zeichen ausserhalb der geprueft sicheren Schriften enthaelt
    (auch als &#...;)."""
    if not html_text:
        return False
    if _UNSAFE.search(html_text):
        return True
    if "&" in html_text:
        return bool(_UNSAFE.search(_html.unescape(html_text)))
    return False


def _find_chromium():
    for name in _CHROMIUM_NAMES:
        path = shutil.which(name)
        if path:
            return path
    return None


# Rechts-nach-links-Schriften (Hebraeisch, Arabisch, Syrisch, Thaana, N'Ko, Presentation Forms).
_RTL = re.compile("[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]")

# Eine einzige Schrift fuer den ganzen Text eines RTL-Dokuments. Bei einem Schriftwechsel mitten in der
# Zeile (Buchstaben aus Schrift A, Satzzeichen aus Schrift B) zerlegt Chromium die Zeile in getrennte
# Textteile und die Textebene verliert die Reihenfolge (Satzzeichen vor dem Wort, Woerter vertauscht).
# DejaVu Sans deckt Hebraeisch, Arabisch, Persisch, Latein, Kyrillisch und die Satzzeichen ab.
RTL_FONT_STACK = "'DejaVu Sans', 'Noto Sans', sans-serif"
_RTL_CSS = f"html, body, body * {{ font-family: {RTL_FONT_STACK} !important; }}"


def has_rtl(html_text):
    """True, wenn der Text Zeichen einer Rechts-nach-links-Schrift enthaelt."""
    if _RTL.search(html_text):
        return True
    return "&" in html_text and bool(_RTL.search(_html.unescape(html_text)))


def _inject(html_text, css_text):
    """Setzt CSP, Zeichensatz und Stylesheets an den Anfang des head (Mail-CSS gewinnt
    nicht gegen spaeter folgende Mail-Styles, daher Mail-CSS ans Ende des head)."""
    top = (f'<meta http-equiv="Content-Security-Policy" content="{_CSP}">'
           '<meta charset="utf-8">')
    bottom = f"<style>{_BASE_CSS}{css_text or ''}{_RTL_CSS if has_rtl(html_text) else ''}</style>"
    m = re.search(r"<head\b[^>]*>", html_text, re.I)
    if m:
        out = html_text[:m.end()] + top + html_text[m.end():]
        m2 = re.search(r"</head\s*>", out, re.I)
        if m2:
            return out[:m2.start()] + bottom + out[m2.start():]
        return out.replace(top, top + bottom, 1)
    m = re.search(r"<html\b[^>]*>", html_text, re.I)
    if m:
        return html_text[:m.end()] + "<head>" + top + bottom + "</head>" + html_text[m.end():]
    return "<!DOCTYPE html><html><head>" + top + bottom + "</head><body>" + html_text + "</body></html>"


def _pdf_ok(path):
    try:
        p = Path(path)
        if not p.is_file() or p.stat().st_size < 200:
            return False
        with open(p, "rb") as f:
            if f.read(5) != b"%PDF-":
                return False
        from pypdf import PdfReader
        return len(PdfReader(str(p)).pages) >= 1
    except Exception:
        return False


def _render_chromium(html_text, out_path, base_dir, css_text):
    chromium = _find_chromium()
    if not chromium:
        raise RuntimeError("Chromium nicht gefunden")
    out_path = Path(out_path).resolve()
    html_text = _inject(html_text, css_text)
    # HTML-Datei neben die Bilder legen, damit relative Bildpfade (img src="x.png") greifen
    html_dir = Path(base_dir).resolve() if base_dir else None
    with tempfile.TemporaryDirectory(prefix="e2p_chromium_") as tmp:
        tmp = Path(tmp)
        page_dir = html_dir if html_dir and html_dir.is_dir() else tmp
        page = page_dir / f"_chromium_{out_path.stem}.html"
        try:
            page.write_text(html_text, encoding="utf-8")
            cmd = [
                chromium, "--headless=new", "--no-sandbox", "--disable-gpu",
                "--disable-dev-shm-usage", "--no-first-run", "--no-default-browser-check",
                "--disable-extensions", "--disable-background-networking",
                "--disable-crash-reporter", "--hide-scrollbars",
                f"--user-data-dir={tmp / 'profile'}",
                "--no-pdf-header-footer",
                f"--print-to-pdf={out_path}",
                page.as_uri(),
            ]
            res = subprocess.run(cmd, capture_output=True, timeout=CHROMIUM_TIMEOUT)
            if res.returncode != 0 and not _pdf_ok(out_path):
                tail = (res.stderr or b"").decode("utf-8", "replace").strip()[-300:]
                raise RuntimeError(f"Chromium Rueckgabecode {res.returncode}: {tail}")
        finally:
            try:
                page.unlink()
            except OSError:
                pass
    if not _pdf_ok(out_path):
        raise RuntimeError("Chromium lieferte keine gueltige PDF")


def _render_weasyprint(html_text, out_path, base_dir, css_text, stylesheets,
                       font_config, url_fetcher):
    from weasyprint import HTML, CSS
    kwargs = {}
    if base_dir:
        kwargs["base_url"] = str(base_dir)
    if url_fetcher:
        kwargs["url_fetcher"] = url_fetcher
    sheets = list(stylesheets) if stylesheets else []
    if not sheets and css_text:
        sheets.append(CSS(string=css_text, font_config=font_config)
                      if font_config else CSS(string=css_text))
    wkw = {}
    if sheets:
        wkw["stylesheets"] = sheets
    if font_config:
        wkw["font_config"] = font_config
    HTML(string=html_text, **kwargs).write_pdf(str(out_path), **wkw)


def html_to_pdf(html_text, out_path, *, base_dir=None, css_text=None, stylesheets=None,
                font_config=None, url_fetcher=None, label=None, force_chromium=False):
    """Rendert HTML zu PDF und gibt out_path zurueck.

    css_text:    zusaetzliches Stylesheet als Text (fuer beide Engines).
    force_chromium: Chromium auch ohne Komplexschrift verwenden (zum Beispiel Seitenstempel).
    stylesheets: fertige WeasyPrint-CSS-Objekte (nur WeasyPrint; sonst aus css_text gebaut).
    base_dir:    Verzeichnis fuer relative Bildpfade.
    """
    out_path = Path(out_path)
    name = label or out_path.name
    if force_chromium or needs_chromium(html_text):
        try:
            _render_chromium(html_text, out_path, base_dir, css_text)
            logger.info(f"PDF mit Chromium erstellt (Komplexschrift): {name}")
            return out_path
        except Exception as e:
            logger.warning(f"Chromium-Rendering fehlgeschlagen fuer {name}: {e} - "
                           f"Rueckfall auf WeasyPrint, die Textebene kann bei Thai/Arabisch fehlerhaft sein")
            try:
                out_path.unlink()
            except OSError:
                pass
    _render_weasyprint(html_text, out_path, base_dir, css_text, stylesheets,
                       font_config, url_fetcher)
    return out_path


def render_stamp_labels(name, suffixes, width_pt, font_size_pt=7.0, color="#404040"):
    """Rendert Stempeltexte "<name><suffix>" in Originalschrift: je Suffix eine Seite
    (width_pt breit, 1,5 x Schriftgroesse hoch), Text mittig, bei Platzmangel wird der Name
    mit "..." gekuerzt. Gibt (pypdf-PdfReader, Seitenhoehe, Grundlinien-Abstand) zurueck."""
    import tempfile
    from pypdf import PdfReader
    height = round(font_size_pt * 1.5, 2)
    css = (f"@page{{size:{width_pt}pt {height}pt;margin:0}}"
           "html,body{margin:0;padding:0}"
           f".l{{width:{width_pt}pt;height:{height}pt;display:flex;justify-content:center;"
           f"align-items:center;overflow:hidden;font-family:'Noto Sans',sans-serif;"
           f"font-size:{font_size_pt}pt;color:{color};line-height:1;white-space:nowrap;"
           "break-after:page;page-break-after:always}"
           ".l:last-child{break-after:auto;page-break-after:auto}"
           ".n{min-width:0;overflow:hidden;text-overflow:ellipsis;unicode-bidi:plaintext}"
           ".s{flex:none;white-space:pre}")
    rows = "".join(f'<div class="l"><span class="n">{_html.escape(name)}</span>'
                   f'<span class="s">{_html.escape(sfx)}</span></div>' for sfx in suffixes)
    doc = f"<!DOCTYPE html><html><head><meta charset='utf-8'></head><body>{rows}</body></html>"
    with tempfile.TemporaryDirectory(prefix="e2p_stamp_") as tmp:
        out = Path(tmp) / "stamp.pdf"
        # Chromium bevorzugt (Schriftwahl per fontconfig fuer jede Schrift); WeasyPrint nur als Rueckfall
        html_to_pdf(doc, out, css_text=css, force_chromium=True, label="Stempel")
        data = out.read_bytes()
    import io
    reader = PdfReader(io.BytesIO(data))
    if len(reader.pages) != len(suffixes):
        raise RuntimeError(f"Stempel-PDF hat {len(reader.pages)} statt {len(suffixes)} Seiten")
    return reader, height, round(font_size_pt * 0.28, 2)
