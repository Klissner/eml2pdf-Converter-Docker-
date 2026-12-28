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

"""Text-Anlagen (.txt, .md, .log, .yaml, Programmcode, ...) als PDF.

Erkannt wird am INHALT, nicht an der Endung. Ausnahme: .md/.markdown werden formatiert. Dabei
soll nichts aus der Datei verschwinden (HTML bleibt Text, Linkadressen werden mitgedruckt).
Keine Abhaengigkeit zu main.py.
"""
import codecs
import logging
import re
from html import escape
from pathlib import Path

logger = logging.getLogger(__name__)

# Obergrenze je Anlage (etwa 150-200 Seiten). Groessere Dateien werden MIT HINWEIS gekuerzt.
MAX_CHARS = 500_000

_BINARY_MAGIC = (b"%PDF", b"PK\x03\x04", b"PK\x05\x06", b"\x1f\x8b\x08", b"\x89PNG", b"\xff\xd8\xff",
                 b"Rar!", b"7z\xbc\xaf", b"\x7fELF", b"\xd0\xcf\x11\xe0")
_BOMS = ((codecs.BOM_UTF32_LE, "utf-32"), (codecs.BOM_UTF32_BE, "utf-32"),
         (codecs.BOM_UTF8, "utf-8-sig"),
         (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16"))
_CONTROL = re.compile("[\x00-\x08\x0b\x0e-\x1a\x1c-\x1f\x7f]")
_ALIASES = {"windows-874": "cp874", "tis-620": "cp874", "iso-8859-11": "cp874", "iso-8859-1": "cp1252",
            "ascii": "cp1252", "gb2312": "gb18030", "gbk": "gb18030", "big5": "cp950",
            "euc-kr": "cp949", "shift_jis": "cp932"}


def _normalize(name):
    name = (name or "").strip().lower()
    return _ALIASES.get(name, name)


def _try(raw, encoding):
    try:
        return raw.decode(encoding)
    except (UnicodeError, LookupError):
        return None


def _looks_binary(text):
    sample = text[:20000]
    if "\x00" in sample:
        return True
    return bool(sample) and len(_CONTROL.findall(sample)) / len(sample) > 0.05


def decode_text(raw, charset_hint=None):
    """Gibt (Text, Zeichensatz, geschaetzt) zurueck, bei Binaerdaten None.

    Reihenfolge: BOM, UTF-16 ohne BOM, UTF-8, Angabe in der Mail, chardet, cp1252.
    """
    for bom, encoding in _BOMS:
        if raw.startswith(bom):
            text = _try(raw, encoding)
            if text is not None:
                return None if _looks_binary(text) else (text, encoding, False)
    if raw.startswith(_BINARY_MAGIC):
        return None

    head = raw[:4000]
    if b"\x00" in head:
        # UTF-16 ohne BOM: Nullbytes liegen fast nur auf jeder zweiten Stelle
        even, odd = head[0::2].count(0), head[1::2].count(0)
        half = max(1, len(head) // 2)
        for encoding, high, low in (("utf-16-le", odd, even), ("utf-16-be", even, odd)):
            if high / half > 0.3 and low / half < 0.02:
                text = _try(raw, encoding)
                if text is not None and not _looks_binary(text):
                    return text, encoding, True
        return None

    text = _try(raw, "utf-8")
    if text is not None:
        return None if _looks_binary(text) else (text, "utf-8", False)

    hint = _normalize(charset_hint)
    # "us-ascii"/"utf-8" in der Mail ist hier nachweislich falsch (s.o.)
    if hint and hint not in ("us-ascii", "utf-8", "cp1252"):
        text = _try(raw, hint)
        if text is not None:
            return None if _looks_binary(text) else (text, hint, False)

    guess = None
    try:
        import chardet
        found = chardet.detect(raw[:100_000])
        if found.get("encoding") and (found.get("confidence") or 0) >= 0.7:
            guess = _normalize(found["encoding"])
    except ImportError:
        pass
    for encoding in (guess, "cp1252"):
        if encoding:
            text = _try(raw, encoding)
            if text is not None:
                return None if _looks_binary(text) else (text, encoding, True)
    text = raw.decode("cp1252", errors="replace")
    return None if _looks_binary(text) else (text, "cp1252", True)


MARKDOWN_EXTENSIONS = (".md", ".markdown")


def _show_targets(state):
    """Linkadressen sichtbar machen; Bilder werden nicht geladen, sondern als Text genannt."""
    from markdown_it.token import Token

    def text(content):
        token = Token("text", "", 0)
        token.content = content
        return token

    for block in state.tokens:
        if block.type != "inline" or not block.children:
            continue
        out, links = [], []
        for child in block.children:
            if child.type == "image":
                out.append(text(f"[Image: {child.content}] ({child.attrGet('src')})"))
                continue
            if child.type == "link_open":
                links.append((child.attrGet("href") or "", len(out) + 1))
            out.append(child)
            if child.type == "link_close" and links:
                href, start = links.pop()
                label = "".join(t.content for t in out[start:-1])
                if href and label not in (href, href.removeprefix("mailto:")):
                    out.append(text(f" ({href})"))
        block.children = out


def markdown_to_html(source):
    """Markdown -> HTML-Fragment."""
    from markdown_it import MarkdownIt

    md = MarkdownIt("commonmark", {"html": False, "breaks": True}).enable(["table", "strikethrough"])
    md.normalizeLink = lambda url: url          # Adressen so drucken, wie sie in der Datei stehen
    md.core.ruler.push("show_targets", _show_targets)

    front = ""
    match = re.match(r"---[ \t]*\n(.*?)\n(?:---|\.\.\.)[ \t]*(?:\n|\Z)", source, re.S)
    if match:                                   # YAML-Kopf (z. B. Obsidian) unveraendert zeigen
        front = f"<pre><code>{escape(match.group(1), quote=False)}</code></pre>\n"
        source = source[match.end():]

    env = {}
    body = md.render(source, env)
    # Definitionszeilen "[name]: adresse" erzeugen keine Ausgabe -> am Ende auflisten
    refs = [(label, ref) for label, ref in env.get("references", {}).items()]
    refs += [(ref.get("label", ""), ref) for ref in env.get("duplicate_refs", [])]
    if refs:
        items = "".join(
            f"<li>[{escape(label.lower())}]: {escape(ref.get('href', ''))} {escape(ref.get('title', ''))}</li>"
            for label, ref in refs)
        body += f"<hr><p>Link definitions:</p><ul>{items}</ul>"
    return front + body


_MARKDOWN_CSS = """
  .md { font-size: 10pt; line-height: 1.4; overflow-wrap: anywhere; }
  .md h1 { font-size: 16pt; } .md h2 { font-size: 13pt; } .md h3 { font-size: 11pt; }
  .md h1, .md h2 { border-bottom: 0.5pt solid #ccc; padding-bottom: 1mm; }
  .md p, .md li, .md h1, .md h2, .md h3, .md h4, .md td, .md th { unicode-bidi: plaintext; }
  .md table { border-collapse: collapse; max-width: 100%; }
  .md th, .md td { border: 0.5pt solid #999; padding: 1mm 2mm; vertical-align: top; }
  .md th { background: #eee; }
  .md code { font-family: "DejaVu Sans Mono", "Liberation Mono", monospace; font-size: 8.5pt; background: #f5f5f5; }
  .md pre code { font-size: 8pt; }
  .md blockquote { margin: 0 0 0 1mm; padding-left: 3mm; border-left: 2pt solid #ccc; color: #444; }
  .md a { color: #1a4f8b; }
"""


def build_html(filename, raw, charset_hint=None):
    """HTML fuer eine Anlage. Gibt (html, ist_text) zurueck."""
    decoded = decode_text(raw, charset_hint)
    notes = []
    if decoded is None:
        body = ("⚠️ This file type is not supported and could not be converted "
                "to PDF.\nThe original file is not included in this PDF.")
    else:
        body, encoding, guessed = decoded
        body = body.replace("\r\n", "\n").replace("\r", "\n")
        body = _CONTROL.sub("", body.replace("\x0c", "\n"))
        if encoding not in ("utf-8", "utf-8-sig"):
            notes.append(f"Character set: {encoding}" + (" (guessed)" if guessed else ""))
        if len(body) > MAX_CHARS:
            notes.append(f"TRUNCATED: only the first {MAX_CHARS:,} of {len(body):,} characters. "
                         f"The complete file is in the archived e-mail.")
            logger.warning(f"Textanlage gekuerzt ({len(body)} Zeichen): {filename}")
            body = body[:MAX_CHARS]
        if not body.strip():
            body = "(The file is empty.)"

    formatted = None
    if decoded is not None and Path(filename).suffix.lower() in MARKDOWN_EXTENSIONS:
        try:
            formatted = f"<div class='md'>{markdown_to_html(body)}</div>"
        except Exception as e:
            logger.warning(f"Markdown nicht formatierbar, Ausgabe als Rohtext: {filename}: {e}")
    # Der Parser verschluckt einen Zeilenumbruch direkt nach <pre>, daher wird einer vorangestellt
    content = formatted or f"<pre>\n{escape(body, quote=False)}</pre>"

    note_html = "".join(f"<div class='note'>{escape(n)}</div>" for n in notes)
    html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  @page {{ size: A4; margin: 10mm; }}
  body {{ font-family: Arial, sans-serif; margin: 0; }}
  h4 {{ color: #666; margin: 0 0 3mm 0; overflow-wrap: anywhere; }}
  .note {{ color: #a33; font-size: 8pt; margin: 0 0 2mm 0; }}
  pre {{ font-family: "DejaVu Sans Mono", "Liberation Mono", monospace; font-size: 8pt;
        background: #f5f5f5; padding: 3mm; margin: 0; tab-size: 4;
        white-space: pre-wrap; overflow-wrap: anywhere; unicode-bidi: plaintext; }}
{_MARKDOWN_CSS}</style>
</head>
<body>
<h4>📄 File: {escape(filename)}</h4>
{note_html}{content}
</body>
</html>"""
    return html, decoded is not None
