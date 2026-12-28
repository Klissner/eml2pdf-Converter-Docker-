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

"""ICS-Handler: Kalendereinladungen (.ics) als lesbares PDF.

GoBD: Zeitangaben werden so ausgegeben, wie sie in der Datei stehen
(keine Zeitzonen-Umrechnung); Zeitzone/UTC wird nur als Hinweis angezeigt.
"""
import re
from datetime import datetime
from html import escape
from pathlib import Path

from weasyprint import HTML

FIELDS = [
    ("SUMMARY", "Subject"),
    ("DTSTART", "Start"),
    ("DTEND", "End"),
    ("DUE", "Due"),
    ("DURATION", "Duration"),
    ("RRULE", "Recurrence"),
    ("LOCATION", "Location"),
    ("ORGANIZER", "Organizer"),
    ("ATTENDEE", "Attendees"),
    ("STATUS", "Status"),
    ("URL", "Link"),
    ("DESCRIPTION", "Description"),
]


def _read(path):
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="replace")


def _unfold(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"\n[ \t]", "", text).split("\n")


def _unescape(v):
    return (v.replace("\\n", "\n").replace("\\N", "\n")
             .replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\"))


def _parse_line(line):
    if ":" not in line:
        return None
    left, value = line.split(":", 1)
    parts = left.split(";")
    params = {}
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            params[k.upper()] = v.strip('"')
    return parts[0].upper(), params, value


def _fmt_dt(value, params):
    v = value.strip()
    tz = ""
    try:
        if re.fullmatch(r"\d{8}T\d{6}Z", v):
            d = datetime.strptime(v[:-1], "%Y%m%dT%H%M%S")
            tz = " (UTC)"
            return d.strftime("%d.%m.%Y %H:%M") + tz
        if re.fullmatch(r"\d{8}T\d{6}", v):
            d = datetime.strptime(v, "%Y%m%dT%H%M%S")
            if params.get("TZID"):
                tz = f" ({params['TZID']})"
            return d.strftime("%d.%m.%Y %H:%M") + tz
        if re.fullmatch(r"\d{8}", v):
            return datetime.strptime(v, "%Y%m%d").strftime("%d.%m.%Y") + " (all day)"
    except Exception:
        pass
    return v


def _parse_components(lines):
    comps, stack = [], []
    for line in lines:
        pl = _parse_line(line)
        if not pl:
            continue
        name, params, value = pl
        if name == "BEGIN":
            stack.append({"type": value.upper(), "props": []})
        elif name == "END":
            if stack:
                c = stack.pop()
                if c["type"] in ("VEVENT", "VTODO", "VJOURNAL"):
                    comps.append(c)
        elif stack and stack[-1]["type"] in ("VEVENT", "VTODO", "VJOURNAL"):
            stack[-1]["props"].append((name, params, value))
        elif stack:
            # Unterkomponente (z. B. VALARM) ueberspringen, aber Stack halten
            pass
    return comps


def _person(params, value):
    mail = re.sub(r"^mailto:", "", value, flags=re.I)
    cn = params.get("CN")
    out = f"{cn} &lt;{escape(mail)}&gt;" if cn else escape(mail)
    role = params.get("PARTSTAT")
    if role:
        out += f" <span class='small'>[{escape(role)}]</span>"
    return out


def convert_ics_to_pdf(ics_path, pdf_path):
    ics_path, pdf_path = Path(ics_path), Path(pdf_path)
    text = _read(ics_path)
    lines = _unfold(text)
    method = ""
    for line in lines:
        pl = _parse_line(line)
        if pl and pl[0] == "METHOD":
            method = pl[2]
            break
    comps = _parse_components(lines)

    blocks = []
    for c in comps:
        rows = []
        for key, label in FIELDS:
            vals = [(p, v) for (n, p, v) in c["props"] if n == key]
            if not vals:
                continue
            if key in ("DTSTART", "DTEND", "DUE"):
                cell = escape(_fmt_dt(vals[0][1], vals[0][0]))
            elif key in ("ORGANIZER", "ATTENDEE"):
                cell = "<br>".join(_person(p, v) for p, v in vals)
            else:
                cell = escape(_unescape(vals[0][1])).replace("\n", "<br>")
            rows.append(f"<tr><th>{label}</th><td>{cell}</td></tr>")
        kind = {"VEVENT": "Event", "VTODO": "Task", "VJOURNAL": "Note"}[c["type"]]
        blocks.append(f"<h3>📅 {kind}</h3><table>{''.join(rows)}</table>")

    if not blocks:
        blocks.append(f"<pre>{escape(text[:10000])}</pre>")
    meth = f"<p class='small'>Method: {escape(method)}</p>" if method else ""

    html = f"""<html><head><meta charset="utf-8"><style>
    body {{ font-family: 'DejaVu Sans', Arial, sans-serif; font-size: 10pt; margin: 15px; }}
    h4 {{ color: #666; }} h3 {{ margin-bottom: 4px; }}
    table {{ border-collapse: collapse; width: 100%; margin-bottom: 14px; }}
    th {{ text-align: left; vertical-align: top; width: 22%; padding: 4px 8px;
          background: #f0f0f0; border: 1px solid #ccc; }}
    td {{ padding: 4px 8px; border: 1px solid #ccc; word-break: break-word; }}
    .small {{ color: #666; font-size: 8pt; }} pre {{ font-size: 8pt; white-space: pre-wrap; }}
    </style></head><body>
    <h4>📎 Calendar invitation: {escape(ics_path.name)}</h4>{meth}{''.join(blocks)}
    </body></html>"""
    from html_render import html_to_pdf
    html_to_pdf(html, pdf_path)
    return pdf_path
