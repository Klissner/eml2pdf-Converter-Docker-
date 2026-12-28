# eml2pdf Converter 2.03

Paperless-ngx · Docker · `linux/amd64` + `linux/arm64` · MIT

---

Fully automatic e-mail-to-PDF converter for Docker, optimized for Paperless-ngx. Every `.eml` file becomes a searchable PDF including all attachments. Processing runs entirely offline.

### New in 2.03

- **Text attachments:** plain-text files are detected by content and printed in full, see [Supported attachments](#supported-attachments).
- **Report page:** attachments that are not included are listed in the PDF with the reason, see [Unsupported files](#unsupported-files-and-report-page).
- **All scripts:** Thai, Arabic, Hebrew, Hindi and other scripts are rendered with Chromium and keep a searchable text layer. Limits are listed under [Supported scripts and languages](#supported-scripts-and-languages).
- **Bug fixes:** attachments with the same name no longer overwrite each other, text attachments without an attachment marker are no longer lost, short CSV files keep all rows, the mail header is no longer mirrored for right-to-left mails.

### Images

Registry: `ghcr.io/klissner/eml2pdf`

| Platform | Fixed tag | Rolling tag | Use case |
|---|---|---|---|
| x86_64 / AMD64 | `2.03-x86` | `latest-x86` | NAS, server, PC |
| ARM64 | `2.03-arm` | `latest-arm` | Raspberry Pi, Apple Silicon |

### Quick start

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
      - TZ=Europe/Berlin   # set your own time zone
```

| Folder | Purpose |
|---|---|
| `/input` | input for `.eml` files |
| `/consume` | finished PDFs for Paperless-ngx |
| `/app/archiv` | archive of the original mails |
| `/app/archiv-e-rechnung` | e-invoice originals, SHA-256, audit log |
| `/app/error` | failed items and log |

### Supported attachments

PDF (unchanged), images, Office, Apple iWork, presentations, HTML, SVG, ICS, CSV and VCF. Office and iWork are converted with LibreOffice.

#### New in 2.03: text attachments

| Group | Extensions |
|---|---|
| Text, docs | `.txt` `.text` `.md` `.markdown` `.rst` `.adoc` `.tex` `.org` |
| Logs | `.log` `.out` `.err` |
| Configuration | `.yaml` `.yml` `.toml` `.ini` `.cfg` `.conf` `.properties` `.env` |
| Data | `.json` `.jsonl` `.ndjson` `.xml` `.tsv` `.sql` |
| Scripts | `.sh` `.bash` `.zsh` `.ps1` `.bat` `.cmd` |
| Source code | `.py` `.js` `.ts` `.jsx` `.tsx` `.java` `.kt` `.c` `.h` `.cpp` `.cs` `.go` `.rs` `.rb` `.php` `.pl` `.swift` `.r` `.lua` |
| Web, style | `.css` `.scss` `.vue` |
| Other | `.diff` `.patch` `.srt` `.vtt`, `Dockerfile`, `Makefile`, `.gitignore` |

Detection is based on content, so other plain-text files are processed too. `.md` and `.markdown` are printed formatted (link addresses are shown, embedded HTML stays as text, images are not loaded), all other files as raw text. Files over 500,000 characters are truncated with a notice. Files that cannot be converted and `.eml` attachments appear as a report page.

### Unsupported files and report page

If an attachment cannot be included, the PDF gets a **report page** instead of the separator page, with file name, size, reason and what to do, also with `separator_page: "off"`. Page 1 lists the numbers of the missing attachments. The original is in the archived e-mail; how long it is kept depends on `archive_retention_days`. All text that eml2pdf adds to a PDF is in English.

**Signed and encrypted e-mails.** Signature files (`smime.p7s`, `signature.asc`) are named on page 1, not counted as attachments and not verified. Encrypted or wrapped content (`smime.p7m`, PGP) cannot be read and gets a report page. PGP-encrypted text directly in the message body is replaced by a notice and mentioned on page 1.

Reasons include: unsupported file type, password protection (PDF, Office, OpenDocument, Apple iWork, ZIP, RAR, 7-Zip), damaged or empty file, conversion error, timeout, attached e-mail (`.eml`).

**Unsupported file extensions.** These files are not opened or unpacked:

| Type | Extensions |
|---|---|
| ZIP files | `.zip` |
| RAR files | `.rar` |
| 7-Zip files | `.7z` |
| TAR archives | `.tar` `.tgz` `.tbz2` `.txz` |
| Compressed files | `.gz` `.bz2` `.xz` `.zst` |
| CAB, ARJ and LZH archives | `.cab` `.arj` `.lzh` |
| Program files | `.exe` `.dll` `.com` `.scr` `.bin` `.app` `.jar` |
| Installation packages | `.msi` `.pkg` `.deb` `.rpm` `.apk` `.ipa` |
| Disk images | `.iso` `.img` `.dmg` |
| Audio files | `.mp3` `.wav` `.m4a` `.aac` `.ogg` `.flac` `.wma` `.amr` `.opus` |
| Video files | `.mp4` `.mov` `.avi` `.mkv` `.wmv` `.webm` `.m4v` `.3gp` |
| Outlook files | `.msg` `.pst` `.ost` |
| Databases | `.db` `.sqlite` `.mdb` `.accdb` |
| Office files with macros or in binary format | `.docm` `.xlsm` `.xlsb` `.pptm` |
| Graphics and CAD project files | `.psd` `.ai` `.indd` `.dwg` |

Also: `winmail.dat` and other binary files not listed above.

### Supported scripts and languages

Mail text, appointments (ICS), contact cards (VCF), CSV and attachment names appear in the original script. The PDF contains a searchable text layer that Paperless takes over. The rendering engine is chosen automatically: Latin, Cyrillic, Greek and the East Asian scripts use WeasyPrint, every other script uses Chromium (included in the image). If Chromium fails, eml2pdf falls back to WeasyPrint and writes a warning to the log. The page stamp of an attachment shows the file name in the original script, otherwise in Latin transliteration (not a translation).

**How good is the text layer?** The PDF looks correct in every script. The table tells how reliably the text inside can be searched and copied, as Paperless reads it.

| Level | Scripts and languages | What to expect |
|---|---|---|
| **Very good** | Latin (German, English, French, Polish …), Cyrillic (Russian …), Greek, Armenian, Georgian, Ethiopic, Chinese, Japanese, Korean, emoji | Text complete, correct order, words as in the mail. |
| **Very good** | Thai, Hindi, Bengali, Telugu, Malayalam, Gujarati, Punjabi, Sinhala, Khmer, Lao, Myanmar, Tibetan | Characters complete and in the correct order. Thai and Hindi were checked with real mails, the others in a preliminary measurement. |
| **Good** | Tamil, Kannada, Hindi in very large type | Characters complete. A space can appear inside a word (for example `कु मार`). A search for the whole word can then miss. |
| **Good, right to left** | Arabic, Urdu, Uyghur, Syriac, Yiddish | Words and order are correct. For Arabic and Urdu the text reader swaps the letters of lam-alef (`الاجتماع` becomes `االجتماع`). Single words stay findable, a search for such words can differ. |
| **Limited, right to left** | Hebrew, Persian, Pashto, Kurdish (Sorani), Sindhi | All words are present and findable one by one. **If a comma, full stop, question or exclamation mark sits in the middle of a sentence, the text reader swaps the parts of the sentence** (`שלום עולם, זוהי` becomes `זוהי ,שלום עולם`). A search for a phrase across the punctuation finds nothing. |
| **Not usable** | Dhivehi (Thaana), N'Ko | The text reader does not recognize these scripts as right to left. Words and letters come out in reversed order, search practically does not work. The PDF itself looks correct. |

Other scripts not listed here are not tested individually. The same method (Chromium) applies, but a result is not guaranteed. The values for the levels "Limited" and "Not usable" come from `poppler` (`pdftotext -layout`), the text reader that Paperless also uses. The PDF itself is fine: other readers such as PyMuPDF and pypdf read the same file in the correct order. This is a known `poppler` problem with right-to-left scripts.

The mail header (From, To, Subject, Date) always stays left-aligned and correct. On pages that are mostly RTL text, `poppler` moves the closing `>` of the sender line to the front, the address itself stays intact.

**Paperless:** so that Paperless takes over the text layer of the PDF instead of running OCR again, set `PAPERLESS_OCR_MODE=skip` and `PAPERLESS_OCR_SKIP_ARCHIVE_FILE=with_text`. For right-to-left scripts check the "Content" tab of the document to see how the text arrives.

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

0. PDF texts are now in English. If your own `config.json` contains `"separator_text": "Anlage {num}: {name}"`, change it to `"Attachment {num}: {name}"`.
1. Add the mount `./data/archiv-e-rechnung:/app/archiv-e-rechnung` to your own `docker-compose.yml`. Without it, mails with an e-invoice stay in the input folder; mails without one run normally.
2. Pull or rebuild the image (new: `lxml`, `pypdf`, `cryptography`, `pillow-heif`, `rarfile`, `py7zr`, `msoffcrypto-tool`).
3. Include the folder `archiv-e-rechnung` in your backup.

### License, support and donations

MIT, see [LICENSE.md](LICENSE.md). © 2026 KSC · Michael Klissner.
Homepage: [www.klissner.uk](https://www.klissner.uk) · [www.ksc-llp.uk](https://www.ksc-llp.uk) · [Contact](https://www.klissner.uk/en/contact-me/) · [Admin Handbook](https://www.klissner.uk/en/eml2pdf-official-web-site/)
Donations: [PayPal](https://www.paypal.com/donate?hosted_button_id=G8CZWPDCM3SNW) · [Bank, Bitcoin, Lightning](https://www.ksc-llp.uk/donateyoutube)
