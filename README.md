# eml2pdf Converter 2.02

**[Deutsch](#deutsch) · [English](#english)**

Paperless-ngx · Docker · `linux/amd64` + `linux/arm64` · MIT

---

## Deutsch

Vollautomatischer E-Mail-zu-PDF-Konverter für Docker, optimiert für Paperless-ngx. Jede `.eml`-Datei wird zu einem durchsuchbaren PDF mit allen Anhängen. Die Verarbeitung läuft komplett offline.

### Neu in 2.02

- **E-Rechnung:** XRechnung (UBL, CII) und ZUGFeRD werden erkannt. Die Original-XML wird bytegleich archiviert (SHA-256, schreibgeschützt, 8 Jahre). Details unter [E-Rechnung und GoBD](#e-rechnung-und-gobd).
- **Textebene bleibt erhalten:** PDF-Anhänge werden als echte Seiten übernommen, mit Lesezeichen und Seitenstempel „Anlage n: Dateiname - Seite i/n“.
- **14 neue Formate:** `.tif` `.heic` `.heif` `.svg` `.rtf` `.odp` `.pps` `.ppsx` `.pages` `.numbers` `.key` `.html` `.htm` `.ics`
- **Schriften und OCR:** erweiterte Schriften für Chinesisch, Japanisch, Koreanisch und Thai, dazu Calibri- und Cambria-kompatible Ersatzschriften.
- **E-Mail-Kopf:** Von und An erscheinen vollständig als „Name &lt;Adresse&gt;“, Betreff und Datum bleiben unverfälscht.
- **Layout:** Newsletter, Quittungen und mehrspaltige Mails (MJML) werden sauber und mit weniger Seiten dargestellt.
- **Fehlerbehebungen:** Pages-Dateien, Umlaute im Anlagenstempel, doppelte Logzeilen, Binärdateien.

### Images

Registry: `ghcr.io/klissner/eml2pdf`

| Plattform | Tag fest | Tag rolling | Einsatz |
|---|---|---|---|
| x86_64 / AMD64 | `2.02-x86` | `latest-x86` | NAS, Server, PC |
| ARM64 | `2.02-arm` | `latest-arm` | Raspberry Pi, Apple Silicon |

### Schnellstart

```yaml
services:
  eml2pdf:
    image: ghcr.io/klissner/eml2pdf:latest-x86   # ARM: latest-arm
    restart: unless-stopped
    volumes:
      - ./data/input:/input
      - ./data/consume:/consume
      - ./data/archiv:/app/archiv
      - ./data/archiv-e-rechnung:/app/archiv-e-rechnung
      - ./data/error:/app/error
      - ./config.json:/config.json
    environment:
      - TZ=Europe/Berlin
```

| Ordner | Zweck |
|---|---|
| `/input` | Eingang der `.eml`-Dateien |
| `/consume` | fertige PDFs für Paperless-ngx |
| `/app/archiv` | Archiv der Original-Mails |
| `/app/archiv-e-rechnung` | E-Rechnungs-Originale, SHA-256, Audit-Log |
| `/app/error` | Fehlerfälle und Log |

### Unterstützte Anhänge

PDF (unverändert), Bilder, Office, Apple iWork, Präsentationen, HTML, SVG, ICS, CSV und VCF. Office und iWork laufen über LibreOffice. Nicht umwandelbare Dateien erscheinen als Hinweisseite, `.eml`-Anhänge werden ignoriert.

### Konfiguration (`config.json`, optional)

| Schlüssel | Bedeutung |
|---|---|
| `attachment_stamp` | `"on"` / `"off"`: Seitenstempel an Anlagenseiten (Standard `on`) |
| `separator_page` / `separator_text` | Trennseite vor jeder Anlage und ihr Text |
| `poll_interval_seconds` | Abfrageintervall (Standard 300) |
| `archive_retention_days` | Aufbewahrung des normalen Archivs |
| `max_logfile_size` / `max_logfile_backups` | Log-Rotation |

### E-Rechnung und GoBD

- **Maßgebliches Original:** die empfangene XML (bei ZUGFeRD zusätzlich das PDF), bytegleich unter `JJJJ/MM/` mit `.sha256`-Datei, Rechte 0444. Gleicher Name mit anderem Inhalt überschreibt nie das Original.
- **Nur Ansicht:** Mail-PDF und Wrapper-PDF in Paperless. Weicht eine Ansicht ab, gilt die XML.
- **ZUGFeRD** geht unangetastet nach Paperless, eml2pdf erzeugt kein ZUGFeRD. Bei **XRechnung** entsteht ein Wrapper-PDF mit der unveränderten XML.
- **Nachweis:** `audit-log.jsonl` mit Zeit, SHA-256, Format, Ablageort und Validierungsstand. Aufbewahrung 8 Jahre, es wird nichts gelöscht.
- **Grenzen:** keine Validierung („nicht validiert“). Zwei Rechtsfragen (Wrapper-PDF als Konvertierung, GoBD Rz. 135, und Fristbeginn) sind mit dem Steuerberater zu klären. Keine Steuerberatung.

### Wichtig beim Update von früheren Versionen

1. Mount `./data/archiv-e-rechnung:/app/archiv-e-rechnung` in der eigenen `docker-compose.yml` ergänzen. Ohne ihn bleiben Mails mit E-Rechnung im Eingang liegen, Mails ohne E-Rechnung laufen normal.
2. Image neu ziehen oder bauen (neu: `lxml`, `pypdf`, `cryptography`, `pillow-heif`).
3. Den Ordner `archiv-e-rechnung` ins Backup aufnehmen.

### Lizenz, Support und Spenden

MIT, siehe [LICENSE.md](LICENSE.md). © 2026 KSC · Michael Klissner.
Homepage: [www.klissner.uk](https://www.klissner.uk) · [www.ksc-llp.uk](https://www.ksc-llp.uk) · [Kontakt](https://www.klissner.uk/de/kontakt-aufnehmen/) · [Admin Handbuck](https://www.klissner.uk/de/eml2pdf-offizielle-web-seite/)
Spenden: [PayPal](https://www.paypal.com/donate?hosted_button_id=G8CZWPDCM3SNW) · [Bank, Bitcoin, Lightning](https://www.ksc-llp.uk/donateyoutube)

---

## English

Fully automatic e-mail-to-PDF converter for Docker, optimized for Paperless-ngx. Every `.eml` file becomes a searchable PDF including all attachments. Processing runs entirely offline.

### New in 2.02

- **E-invoicing:** XRechnung (UBL, CII) and ZUGFeRD are detected. The original XML is archived byte-for-byte (SHA-256, read-only, 8 years). See [E-invoicing and GoBD](#e-invoicing-and-gobd).
- **Text layer preserved:** PDF attachments are kept as real pages, with bookmarks and a page stamp “Attachment n: file name - page i/n”.
- **14 new formats:** `.tif` `.heic` `.heif` `.svg` `.rtf` `.odp` `.pps` `.ppsx` `.pages` `.numbers` `.key` `.html` `.htm` `.ics`
- **Fonts and OCR:** extended fonts for Chinese, Japanese, Korean and Thai, plus Calibri- and Cambria-compatible substitute fonts.
- **E-mail header:** From and To now show in full as “Name &lt;address&gt;”; subject and date are no longer altered.
- **Layout:** newsletters, receipts and multi-column mails (MJML) render cleanly and need fewer pages.
- **Bug fixes:** Pages files, umlauts in the attachment stamp, duplicated log lines, binary files.

### Images

Registry: `ghcr.io/klissner/eml2pdf`

| Platform | Fixed tag | Rolling tag | Use case |
|---|---|---|---|
| x86_64 / AMD64 | `2.02-x86` | `latest-x86` | NAS, server, PC |
| ARM64 | `2.02-arm` | `latest-arm` | Raspberry Pi, Apple Silicon |

### Quick start

Use the compose example from the German section above (ARM: `latest-arm`, set your own `TZ`).

| Folder | Purpose |
|---|---|
| `/input` | input for `.eml` files |
| `/consume` | finished PDFs for Paperless-ngx |
| `/app/archiv` | archive of the original mails |
| `/app/archiv-e-rechnung` | e-invoice originals, SHA-256, audit log |
| `/app/error` | failed items and log |

### Supported attachments

PDF (unchanged), images, Office, Apple iWork, presentations, HTML, SVG, ICS, CSV and VCF. Office and iWork are converted with LibreOffice. Files that cannot be converted appear as a notice page; `.eml` attachments are ignored.

### Configuration (`config.json`, optional)

| Key | Meaning |
|---|---|
| `attachment_stamp` | `"on"` / `"off"`: page stamp on attachment pages (default `on`) |
| `separator_page` / `separator_text` | separator page before each attachment and its text |
| `poll_interval_seconds` | polling interval (default 300) |
| `archive_retention_days` | retention of the regular archive |
| `max_logfile_size` / `max_logfile_backups` | log rotation |

### E-invoicing and GoBD

- **Authoritative original:** the received XML (for ZUGFeRD also the PDF), stored byte-for-byte under `YYYY/MM/` with a `.sha256` file, permissions 0444. The same name with different content never overwrites the original.
- **View only:** mail PDF and wrapper PDF in Paperless. If a view differs, the XML prevails.
- **ZUGFeRD** goes to Paperless untouched; eml2pdf does not create ZUGFeRD. For **XRechnung** a wrapper PDF containing the unchanged XML is created.
- **Evidence:** `audit-log.jsonl` with time, SHA-256, format, storage location and validation status. Retention is 8 years; nothing is deleted.
- **Limits:** no validation (“not validated”). Two legal questions (wrapper PDF as a conversion, GoBD Rz. 135, and the start of the retention period) are to be clarified with your tax advisor. This is not tax advice.

### Important when updating from earlier versions

1. Add the mount `./data/archiv-e-rechnung:/app/archiv-e-rechnung` to your own `docker-compose.yml`. Without it, mails with an e-invoice stay in the input folder; mails without one run normally.
2. Pull or rebuild the image (new: `lxml`, `pypdf`, `cryptography`, `pillow-heif`).
3. Include the folder `archiv-e-rechnung` in your backup.

### License, support and donations

MIT, see [LICENSE.md](LICENSE.md). © 2026 KSC · Michael Klissner.
Homepage: [www.klissner.uk](https://www.klissner.uk) · [www.ksc-llp.uk](https://www.ksc-llp.uk) · [Contact](https://www.klissner.uk/en/contact-me/) · [Admin Handbuck](https://www.klissner.uk/en/eml2pdf-official-web-site/)
Donations: [PayPal](https://www.paypal.com/donate?hosted_button_id=G8CZWPDCM3SNW) · [Bank, Bitcoin, Lightning](https://www.ksc-llp.uk/donateyoutube)
