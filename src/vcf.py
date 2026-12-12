#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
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
VCF-Konvertierung für Paperless-ngx
Spezialbehandlung für Apple/iOS VCF-Dateien mit Fotos
"""

import os
import sys
import logging
import base64
import re
import main
from pathlib import Path
from html import escape
from io import BytesIO
from datetime import datetime

# ------------------------------------------------------------------
# MODUL-IMPORTS MIT FALLBACKS
# ------------------------------------------------------------------

try:
    import vobject
    VOBJECT_AVAILABLE = True
    logging.info("vobject Modul verfügbar")
except ImportError:
    VOBJECT_AVAILABLE = False
    logging.warning("vobject Modul nicht verfügbar, verwende einfachen VCF-Parser")

try:
    from weasyprint import HTML
    WEASYPRINT_AVAILABLE = True
except ImportError:
    WEASYPRINT_AVAILABLE = False
    logging.warning("WeasyPrint nicht verfügbar")

# Logging einrichten
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ------------------------------------------------------------------
# PARSING-FUNKTIONEN
# ------------------------------------------------------------------

def parse_vcf_with_vobject(vcf_path):
    """Parse VCF mit vobject Library (am besten für Standard-VCFs)"""
    try:
        with open(vcf_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        vcards = []
        for vcard in vobject.readComponents(content):
            card_data = {
                'name': '',
                'full_name': '',
                'organization': '',
                'title': '',
                'emails': [],
                'phones': [],
                'addresses': [],
                'photo': None,
                'photo_type': 'image/jpeg',
                'notes': ''
            }
            
            # Name
            if hasattr(vcard, 'fn'):
                card_data['name'] = str(vcard.fn.value)
            
            # Vollständiger Name (N-Feld)
            if hasattr(vcard, 'n'):
                name_parts = []
                if vcard.n.value.given:
                    name_parts.append(vcard.n.value.given)
                if vcard.n.value.family:
                    name_parts.append(vcard.n.value.family)
                if name_parts:
                    card_data['full_name'] = ' '.join(name_parts)
            
            # Organisation
            if hasattr(vcard, 'org'):
                card_data['organization'] = str(vcard.org.value)
            
            # Titel
            if hasattr(vcard, 'title'):
                card_data['title'] = str(vcard.title.value)
            
            # E-Mails
            if hasattr(vcard, 'email_list'):
                for email in vcard.email_list:
                    card_data['emails'].append(str(email.value))
            
            # Telefone
            if hasattr(vcard, 'tel_list'):
                for tel in vcard.tel_list:
                    card_data['phones'].append(str(tel.value))
            
            # Adressen
            if hasattr(vcard, 'adr_list'):
                for adr in vcard.adr_list:
                    addr_parts = []
                    if adr.value.street:
                        addr_parts.append(str(adr.value.street))
                    if adr.value.city:
                        addr_parts.append(str(adr.value.city))
                    if adr.value.code:
                        addr_parts.append(str(adr.value.code))
                    if adr.value.country:
                        addr_parts.append(str(adr.value.country))
                    if addr_parts:
                        card_data['addresses'].append(', '.join(addr_parts))
            
            # Foto/Logo (Apple-spezifisch)
            for attr_name in dir(vcard):
                if attr_name.lower() in ['photo', 'logo']:
                    attr = getattr(vcard, attr_name)
                    if hasattr(attr, 'value'):
                        # Base64-Daten
                        if isinstance(attr.value, str) and len(attr.value) > 100:
                            card_data['photo'] = attr.value.strip()
                            # Typ ermitteln
                            if 'png' in attr_name.lower() or 'image/png' in str(attr.params).lower():
                                card_data['photo_type'] = 'image/png'
            
            # Notizen
            if hasattr(vcard, 'note'):
                card_data['notes'] = str(vcard.note.value)
            
            vcards.append(card_data)
        
        return vcards
    
    except Exception as e:
        logger.error(f"vobject-Parsing fehlgeschlagen: {e}")
        return None

def parse_vcf_manual(vcf_path):
    """Manuelles VCF-Parsing für Apple/iOS Dateien"""
    try:
        # Datei mit verschiedenen Encodings lesen
        content = None
        encodings = ['utf-8', 'utf-8-sig', 'iso-8859-1', 'cp1252', 'mac_roman']
        
        for encoding in encodings:
            try:
                with open(vcf_path, 'r', encoding=encoding) as f:
                    content = f.read()
                break
            except UnicodeDecodeError:
                continue
        
        if content is None:
            # Letzter Versuch: Binary lesen und decode
            with open(vcf_path, 'rb') as f:
                content = f.read().decode('utf-8', errors='replace')
        
        # VCard-Begrenzungen finden
        vcards = []
        vcard_sections = re.split(r'BEGIN:VCARD', content, flags=re.IGNORECASE)
        
        for section in vcard_sections:
            if not section.strip() or 'END:VCARD' not in section.upper():
                continue
            
            card_data = {
                'name': '',
                'full_name': '',
                'organization': '',
                'title': '',
                'emails': [],
                'phones': [],
                'addresses': [],
                'photo': None,
                'photo_type': 'image/jpeg',
                'notes': '',
                'raw_fields': []
            }
            
            # Zeilenfaltung auflösen
            lines = []
            current_line = ''
            
            for line in section.split('\n'):
                line = line.rstrip('\r')
                if line.startswith(' ') or line.startswith('\t'):
                    # Fortsetzung der vorherigen Zeile
                    current_line += line[1:]
                else:
                    if current_line:
                        lines.append(current_line)
                    current_line = line
            
            if current_line:
                lines.append(current_line)
            
            # Felder parsen
            for line in lines:
                if ':' not in line:
                    continue
                
                key, value = line.split(':', 1)
                key_upper = key.upper()
                
                # Apple-spezifische Photo/Logo Felder
                if 'PHOTO' in key_upper or 'LOGO' in key_upper:
                    # Encoding-Parameter prüfen
                    if 'BASE64' in key_upper or 'ENCODING=B' in key_upper or 'ENCODING= BASE64' in key_upper:
                        # Base64-Daten extrahieren
                        photo_data = value.strip()
                        # Leerzeichen entfernen
                        photo_data = re.sub(r'\s+', '', photo_data)
                        if len(photo_data) > 100:  # Sinnvolle Mindestgröße
                            card_data['photo'] = photo_data
                            if 'PNG' in key_upper or 'image/png' in line:
                                card_data['photo_type'] = 'image/png'
                
                # Name Felder
                elif 'FN' in key_upper:
                    card_data['name'] = value.strip()
                elif 'N:' in key_upper or key_upper.startswith('N;'):
                    # N-Feld formatieren: Nachname;Vorname;...
                    name_parts = value.split(';')
                    if len(name_parts) >= 2:
                        family = name_parts[0].strip()
                        given = name_parts[1].strip()
                        if given and family:
                            card_data['full_name'] = f"{given} {family}"
                        elif given:
                            card_data['full_name'] = given
                        elif family:
                            card_data['full_name'] = family
                
                # Organisation
                elif 'ORG' in key_upper:
                    card_data['organization'] = value.strip()
                
                # Titel
                elif 'TITLE' in key_upper:
                    card_data['title'] = value.strip()
                
                # E-Mails
                elif 'EMAIL' in key_upper:
                    card_data['emails'].append(value.strip())
                
                # Telefone
                elif 'TEL' in key_upper:
                    card_data['phones'].append(value.strip())
                
                # Adressen
                elif 'ADR' in key_upper:
                    # ADR:;;Straße;Stadt;;PLZ;Land
                    addr_parts = value.split(';')
                    if len(addr_parts) >= 7:
                        street = addr_parts[2].strip()
                        city = addr_parts[3].strip()
                        postal = addr_parts[5].strip()
                        country = addr_parts[6].strip()
                        
                        address_parts = []
                        if street:
                            address_parts.append(street)
                        if city:
                            address_parts.append(city)
                        if postal:
                            address_parts.append(postal)
                        if country:
                            address_parts.append(country)
                        
                        if address_parts:
                            card_data['addresses'].append(', '.join(address_parts))
                
                # Notizen
                elif 'NOTE' in key_upper:
                    card_data['notes'] = value.strip()
                
                # Alle Felder für Raw-Ansicht speichern
                card_data['raw_fields'].append(f"{key}: {value}")
            
            vcards.append(card_data)
        
        return vcards
    
    except Exception as e:
        logger.error(f"Manuelles VCF-Parsing fehlgeschlagen: {e}")
        return None

# ------------------------------------------------------------------
# HTML-ERSTELLUNG
# ------------------------------------------------------------------

def create_vcard_html(vcards):
    """Erstellt HTML aus VCard-Daten"""
    html_parts = []
    
    for i, card in enumerate(vcards):
        card_html = f'''
        <div class="vcard" style="
            margin-bottom: 25px; 
            padding: 15px; 
            border: 1px solid #ddd; 
            border-radius: 8px;
            background: #f9f9f9;
            page-break-inside: avoid;
        ">
            <div style="display: flex;">
        '''
        
        # Foto/Logo
        if card['photo']:
            card_html += f'''
                <div style="flex: 0 0 120px; margin-right: 15px;">
                    <img src="data:{card['photo_type']};base64,{card['photo']}" 
                         style="max-width: 100px; max-height: 100px; border-radius: 4px;">
                </div>
            '''
        
        card_html += f'''
                <div style="flex: 1;">
                    <h3 style="margin-top: 0; color: #2c3e50;">
        '''
        
        # Name anzeigen
        if card['name']:
            card_html += escape(card['name'])
        elif card['full_name']:
            card_html += escape(card['full_name'])
        else:
            card_html += f"Kontakt {i+1}"
        
        card_html += f'''
                    </h3>
        '''
        
        # Organisation und Titel
        if card['organization']:
            card_html += f'''
                    <div style="margin-bottom: 8px;">
                        <strong>🏢 Organisation:</strong> {escape(card['organization'])}
                    </div>
            '''
        
        if card['title']:
            card_html += f'''
                    <div style="margin-bottom: 8px;">
                        <strong>💼 Titel:</strong> {escape(card['title'])}
                    </div>
            '''
        
        # E-Mails
        if card['emails']:
            card_html += '''
                    <div style="margin-bottom: 8px;">
                        <strong>📧 E-Mails:</strong><br>
            '''
            for email_addr in card['emails']:
                card_html += f'                        {escape(email_addr)}<br>'
            card_html += '                    </div>'
        
        # Telefone
        if card['phones']:
            card_html += '''
                    <div style="margin-bottom: 8px;">
                        <strong>📞 Telefone:</strong><br>
            '''
            for phone in card['phones']:
                card_html += f'                        {escape(phone)}<br>'
            card_html += '                    </div>'
        
        # Adressen
        if card['addresses']:
            card_html += '''
                    <div style="margin-bottom: 8px;">
                        <strong>🏠 Adressen:</strong><br>
            '''
            for addr in card['addresses']:
                card_html += f'                        {escape(addr)}<br>'
            card_html += '                    </div>'
        
        # Notizen
        if card['notes']:
            # Notizen auf 200 Zeichen begrenzen
            notes = card['notes']
            if len(notes) > 200:
                notes = notes[:200] + "..."
            card_html += f'''
                    <div style="margin-top: 10px; padding: 8px; background: #fff; border-radius: 4px;">
                        <strong>📝 Notizen:</strong> {escape(notes)}
                    </div>
            '''
        
        card_html += '''
                </div>
            </div>
        </div>
        '''
        
        html_parts.append(card_html)
    
    return html_parts

# ------------------------------------------------------------------
# HAUPTKONVERTIERUNGS-FUNKTIONEN
# ------------------------------------------------------------------

def convert_single_vcf_to_pdf(vcf_path, pdf_path):
    """
    Hauptfunktion: Konvertiert eine einzelne VCF-Datei zu PDF
    """
    try:
        # Pfade sicherstellen
        vcf_path = Path(vcf_path)
        pdf_path = Path(pdf_path)
        
        if not vcf_path.exists():
            logger.error(f"VCF-Datei nicht gefunden: {vcf_path}")
            return None
        
        logger.info(f"Konvertiere VCF: {vcf_path.name}")
        
        # Versuche vobject zuerst (beste Qualität)
        vcards = None
        if VOBJECT_AVAILABLE:
            vcards = parse_vcf_with_vobject(vcf_path)
        
        # Fallback: Manuelles Parsing
        if not vcards:
            vcards = parse_vcf_manual(vcf_path)
        
        if not vcards:
            logger.error(f"Keine VCard-Daten gefunden in {vcf_path.name}")
            return create_fallback_pdf(vcf_path, pdf_path)
        
        logger.info(f"Gefunden: {len(vcards)} Kontakt(e)")
        
        # HTML erstellen
        html_parts = create_vcard_html(vcards)
        
        # Vollständiges HTML
        html = f'''
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <title>Kontakte - {escape(vcf_path.name)}</title>
            <style>
                body {{
                    text-align: center;
                    font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
                    margin: 20px;
                    color: #333;
                    background: #fff;
                }}
                .header {{
                    text-align: center; !important;
                    margin-bottom: 30px;
                    padding-bottom: 15px;
                    border-bottom: 2px solid #3498db;
                }}
                .header h1 {{
                    color: #2c3e50;
                    margin-bottom: 5px;
                }}
                .file-info {{
                    color: #7f8c8d;
                    font-size: 14px;
                }}
                .contact-count {{
                    display: inline-block;
                    background: #3498db;
                    color: white;
                    padding: 3px 10px;
                    border-radius: 12px;
                    font-size: 14px;
                    margin-left: 10px;
                }}
                .vcard h3 {{
                    color: #2c3e50;
                    border-bottom: 1px solid #eee;
                    padding-bottom: 5px;
                }}
                @media print {{
                    .vcard {{
                        page-break-inside: avoid;
                    }}
                }}
            </style>
        </head>
        <body>
            <div class="header">
                <h1>📇 Kontaktdaten 
                    <span class="contact-count">{len(vcards)} Kontakt(e)</span>
                </h1>
                <div class="file-info">
                    Datei: {escape(vcf_path.name)} | 
                    Erstellt am: {escape(datetime.fromtimestamp(Path(vcf_path).stat().st_mtime).strftime('%d.%m.%Y %H:%M:%S'))}
                </div>
            </div>
            
            {' '.join(html_parts)}
            
            <div style="
                margin-top: 40px; 
                padding-top: 15px; 
                border-top: 1px solid #ddd;
                color: #95a5a6;
                font-size: 12px;
                text-align: center;
            ">
                Converted with {main.eml2pdfversion}
            </div>
        </body>
        </html>
        '''
        
        # PDF erstellen
        if WEASYPRINT_AVAILABLE:
            HTML(string=html).write_pdf(str(pdf_path))
            logger.info(f"PDF erstellt: {pdf_path}")
            return pdf_path
        else:
            logger.error("WeasyPrint nicht verfügbar")
            return create_fallback_pdf(vcf_path, pdf_path)
    
    except Exception as e:
        logger.error(f"Fehler bei VCF-Konvertierung: {e}", exc_info=True)
        return create_fallback_pdf(vcf_path, pdf_path)

def create_fallback_pdf(vcf_path, pdf_path):
    """Erstellt einfaches Fallback-PDF wenn alles fehlschlägt"""
    try:
        # Dateiinhalt lesen
        try:
            content = Path(vcf_path).read_text(encoding='utf-8')
        except:
            content = Path(vcf_path).read_bytes().decode('utf-8', errors='replace')
        
        # Einfaches HTML
        html = f'''
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ font-family: Arial; margin: 20px; }}
                pre {{ 
                    background: #f5f5f5; 
                    padding: 15px; 
                    border-radius: 5px;
                    white-space: pre-wrap;
                    font-size: 9pt;
                }}
                .warning {{ 
                    background: #fff3cd; 
                    border: 1px solid #ffeaa7;
                    padding: 10px;
                    border-radius: 5px;
                    margin-bottom: 15px;
                }}
            </style>
        </head>
        <body>
            <div class="warning">
                ⚠️ VCF-Konvertierung fehlgeschlagen - Rohdaten angezeigt
            </div>
            <h2>vCard Datei: {escape(Path(vcf_path).name)}</h2>
            <pre>{escape(content[:10000])}</pre>
        </body>
        </html>
        '''
        
        if WEASYPRINT_AVAILABLE:
            HTML(string=html).write_pdf(str(pdf_path))
            return pdf_path
        else:
            # Letzter Fallback: Datei kopieren
            import shutil
            shutil.copy2(vcf_path, pdf_path)
            return pdf_path
    
    except Exception as e:
        logger.error(f"Fallback-PDF fehlgeschlagen: {e}")
        return None

def convert_vcf_to_pdf(vcf_path, pdf_path):
    """Alias für Kompatibilität mit main.py"""
    return convert_single_vcf_to_pdf(vcf_path, pdf_path)

# ------------------------------------------------------------------
# TESTFUNKTION
# ------------------------------------------------------------------

if __name__ == "__main__":
    # Testfunktion wenn direkt ausgeführt
    if len(sys.argv) == 3:
        input_file = sys.argv[1]
        output_file = sys.argv[2]
        result = convert_single_vcf_to_pdf(input_file, output_file)
        if result:
            print(f"✅ Konvertierung erfolgreich: {result}")
        else:
            print("❌ Konvertierung fehlgeschlagen")
            sys.exit(1)
    else:
        print("Verwendung: python vcf.py <input.vcf> <output.pdf>")
        sys.exit(1)
