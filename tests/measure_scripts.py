#!/usr/bin/env python3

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

"""Misst je Schrift, wie sauber die Textebene (pdftotext -layout, wie Paperless) die Mail wiedergibt.
Aufruf: python measure_scripts.py [ausgabe.json]   (im Image: python /tests/measure_scripts.py)
Je Schrift ein Beispielsatz in einer Mail-aehnlichen Seite (LTR-Kopfzeile + Absatz)."""
import json, re, subprocess, sys, tempfile, unicodedata
from pathlib import Path

sys.path.insert(0, "/app")
sys.path.insert(0, "/app/src")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, "/mnt/user-data/uploads/eml2pdf/src")
import html_render as hr  # noqa: E402

# (Kennung, Name, RTL, Text mit Satzzeichen)
S = [
    ("th", "Thai", 0, "เรียน ผู้ใช้โทรศัพท์มือถือ การทดสอบการแปลงอีเมลเป็นไฟล์ PDF ชื่อของฉันคือสมชาย ใจดี"),
    ("hi", "Hindi (Devanagari)", 0, "नमस्ते, यह रूपांतरण का परीक्षण है। भारत की राजधानी नई दिल्ली है। क्षत्रिय ज्ञान श्रमिक राष्ट्र"),
    ("bn", "Bengali", 0, "নমস্কার, এটি একটি রূপান্তর পরীক্ষা। আমার নাম রহিম। ক্ষত্রিয় জ্ঞান শ্রমিক"),
    ("ta", "Tamil", 0, "வணக்கம், இது ஒரு மாற்றும் சோதனை. என் பெயர் குமார். க்ஷ ஸ்ரீ"),
    ("te", "Telugu", 0, "నమస్కారం, ఇది ఒక మార్పిడి పరీక్ష. నా పేరు రాము. క్షత్రియ"),
    ("kn", "Kannada", 0, "ನಮಸ್ಕಾರ, ಇದು ಒಂದು ಪರಿವರ್ತನೆ ಪರೀಕ್ಷೆ. ನನ್ನ ಹೆಸರು ರಾಮ್."),
    ("ml", "Malayalam", 0, "നമസ്കാരം, ഇത് ഒരു പരിവർത്തന പരീക്ഷണമാണ്. എന്റെ പേര് രാമു."),
    ("gu", "Gujarati", 0, "નમસ્તે, આ એક રૂપાંતર પરીક્ષણ છે. મારું નામ રામ છે."),
    ("pa", "Punjabi (Gurmukhi)", 0, "ਸਤ ਸ੍ਰੀ ਅਕਾਲ, ਇਹ ਇੱਕ ਪਰਿਵਰਤਨ ਟੈਸਟ ਹੈ। ਮੇਰਾ ਨਾਮ ਰਾਮ ਹੈ।"),
    ("si", "Sinhala", 0, "ආයුබෝවන්, මෙය පරිවර්තන පරීක්ෂණයකි. මගේ නම රාමු."),
    ("km", "Khmer", 0, "សួស្តី នេះគឺជាការសាកល្បងបំលែងអ៊ីមែល។ ខ្ញុំឈ្មោះសុខា។"),
    ("lo", "Lao", 0, "ສະບາຍດີ ນີ້ແມ່ນການທົດສອບການແປງອີເມວ. ຂ້ອຍຊື່ສົມຊາຍ."),
    ("my", "Myanmar", 0, "မင်္ဂလာပါ ဤသည်မှာ အီးမေးလ် ပြောင်းလဲမှု စမ်းသပ်ချက် ဖြစ်ပါသည်။"),
    ("bo", "Tibetan", 0, "བཀྲ་ཤིས་བདེ་ལེགས། འདི་ནི་བརྡ་འཕྲིན་བསྒྱུར་བའི་ཚོད་ལྟ་ཞིག་རེད།"),
    ("he", "Hebrew", 1, "שלום עולם, זוהי בדיקת המרה. הפגישה תתקיים ביום רביעי בתל אביב"),
    ("yi", "Yiddish", 1, "שלום וועלט, דאָס איז אַ פּרובירונג פֿון קאָנווערטירן. מײַן נאָמען איז משה"),
    ("ar", "Arabic", 1, "مرحبا بكم في اختبار التحويل، هذه رسالة تجريبية. سيعقد الاجتماع يوم الأربعاء في القاهرة"),
    ("fa", "Persian", 1, "سلام دوستان! امروز هوا خیلی خوب است، آیا می‌آیید؟ جلسه روز چهارشنبه در تهران است"),
    ("ur", "Urdu", 1, "آج موسم بہت اچھا ہے، میں آپ کو ایک پیغام بھیج رہا ہوں۔ اجلاس بدھ کو لاہور میں ہے"),
    ("ps", "Pashto", 1, "سلام نړی، دا د بدلون یوه ازموینه ده. غونډه د چهارشنبې په کابل کې ده"),
    ("ckb", "Kurdish (Sorani)", 1, "سڵاو جیهان، ئەمە تاقیکردنەوەی گۆڕینە. کۆبوونەوەکە رۆژی چوارشەممە لە هەولێرە"),
    ("sd", "Sindhi", 1, "هيلو دنيا، هي هڪ تبديلي جي آزمائش آهي. ملاقات اربع تي ڪراچي ۾ آهي"),
    ("ug", "Uyghur", 1, "ياخشىمۇسىز دۇنيا، بۇ ئايلاندۇرۇش سىنىقى. يىغىن چارشەنبە ئۈرۈمچىدە ئۆتىدۇ"),
    ("dv", "Dhivehi (Thaana)", 1, "ހެލޯ ދުނިޔެ، މިއީ ބަދަލުކުރުމުގެ ޓެސްޓެކެވެ. ބައްދަލުވުމަކީ ބުދަ ދުވަހުއެވެ"),
    ("syr", "Syriac", 1, "ܫܠܡܐ ܥܠܡܐ ܗܢܐ ܒܘܚܪܢܐ ܗܘ ܕܦܘܠܚܢܐ. ܟܢܘܫܝܐ ܒܝܘܡܐ ܕܬܠܬܐ ܐܝܬܘܗܝ"),
    ("nqo", "N'Ko", 1, "ߊߟߎ߫ ߞߊ߬ ߘߐ߫ ߞߊ߲߬ ߞߍ߫ ߝߊ߲ ߟߊ߫ ߘߐ߫ ߞߏ߫ ߞߊ߲ ߞߍ߫"),
]

BIDI = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")


def norm(s):
    return unicodedata.normalize("NFC", BIDI.sub("", s))


def collapse(s):
    return re.sub(r"\s+", " ", norm(s)).strip()


def nospace(s):
    return re.sub(r"\s+", "", norm(s))


def sig(w):  # Buchstabenmenge eines Wortes: unempfindlich gegen poppler-Eigenheiten, empfindlich fuer Wortreihenfolge
    return "".join(sorted(unicodedata.normalize("NFKC", w)))


def order_share(exp, got):
    import difflib
    e = [sig(w) for w in norm(exp).split()]
    g = [sig(w) for w in norm(got).split()]
    b = difflib.SequenceMatcher(None, e, g, autojunk=False).get_matching_blocks()
    return sum(x.size for x in b) / max(1, len(e))


def run(out_json=None):
    res = []
    with tempfile.TemporaryDirectory() as tmp:
        for code, name, rtl, text in S:
            d = ' dir="rtl" style="direction:rtl"' if rtl else ""
            html = (f'<html dir="ltr"><body style="direction:ltr"><h3>E-Mail</h3>'
                    f'<p>Von: Max Mustermann &lt;max@example.org&gt;<br>Betreff: {code}</p>'
                    f'<div class="email-body"{d}><p>{text}</p></div></body></html>')
            pdf = Path(tmp) / f"{code}.pdf"
            engine = "Chromium" if hr.needs_chromium(html) else "WeasyPrint"
            r = {"code": code, "name": name, "rtl": bool(rtl), "engine": engine}
            try:
                hr.html_to_pdf(html, str(pdf))
                got = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True).stdout
                fonts = subprocess.run(["pdffonts", str(pdf)], capture_output=True, text=True).stdout
                names = sorted({re.sub(r"^[A-Z]{6}\+", "", l.split()[0]) for l in fonts.splitlines()[2:] if l.strip()})
                r["fonts"] = names
                r["exact"] = collapse(text) in collapse(got)
                r["nospace"] = nospace(text) in nospace(got)
                letters = {c for c in norm(text) if unicodedata.category(c)[0] in "LM"}
                r["chars"] = round(len([c for c in letters if c in norm(got)]) / max(1, len(letters)), 3)
                r["order"] = round(order_share(text, got), 3) if rtl else None
                # Textteil der Auslese (ohne Kopf), fuer die Anzeige
                lines = [l.strip() for l in got.splitlines() if re.search(r"[^\x00-\x7f]", l)]
                r["sample_out"] = norm(" ".join(lines))[:120]
            except Exception as e:  # noqa: BLE001
                r["error"] = str(e)[:200]
            res.append(r)
    if out_json:
        Path(out_json).write_text(json.dumps(res, ensure_ascii=False, indent=1))
    return res


if __name__ == "__main__":
    res = run(sys.argv[1] if len(sys.argv) > 1 else None)
    print(f"{'Schrift':<22}{'Engine':<11}{'exakt':<7}{'ohne Lz':<9}{'Zeichen':<9}{'Reihenf.':<9}Schriften")
    for r in res:
        if "error" in r:
            print(f"{r['name']:<22}FEHLER {r['error']}")
            continue
        o = "-" if r["order"] is None else f"{r['order']:.0%}"
        print(f"{r['name']:<22}{r['engine']:<11}{'ja' if r['exact'] else 'nein':<7}{'ja' if r['nospace'] else 'nein':<9}"
              f"{r['chars']:<9.0%}{o:<9}{', '.join(r['fonts'])}")
