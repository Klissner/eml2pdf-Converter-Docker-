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
CSV-Konvertierung für Paperless-ngx
Behandelt CSV aus Google, Outlook, Apple, etc. mit korrekter Tabellen-Darstellung
Unterstützt Multilingual (UTF-8) und Thailändische/Asiatische Schriftzeichen
"""

import csv
import logging
from pathlib import Path
from html import escape
import chardet
import re
import main
from datetime import datetime

# Logging mit optimiertem Format
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%H:%M:%S',
    handlers=[
        logging.FileHandler('csv_converter.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)
logger.info("=== CSV Handler gestartet ===")

# ------------------------------------------------------------------
# ENCODING-ERKENNUNG MIT MULTILINGUAL SUPPORT - KORRIGIERT
# ------------------------------------------------------------------

def detect_file_encoding(file_path):
    """Erkennung der Datei-Encoding mit verbesserter Unicode-Erkennung"""
    try:
        with open(file_path, 'rb') as f:
            raw_data = f.read(100000)  # Mehr Daten für bessere Erkennung
            
            # 1. BOM erkennen (sehr zuverlässig)
            if raw_data.startswith(b'\xef\xbb\xbf'):
                logger.info("✓ UTF-8 mit BOM erkannt")
                return 'utf-8-sig'
            elif raw_data.startswith(b'\xff\xfe'):
                logger.info("✓ UTF-16 LE erkannt")
                return 'utf-16-le'
            elif raw_data.startswith(b'\xfe\xff'):
                logger.info("✓ UTF-16 BE erkannt")
                return 'utf-16-be'
            
            # 2. Wichtige Encodings basierend auf Byte-Mustern erkennen
            
            # Thailändisch: cp874/TIS-620 hat charakteristische Byte-Bereiche
            thai_bytes = sum(1 for b in raw_data if 0xA0 <= b <= 0xFB and b != 0xD0)
            if thai_bytes > len(raw_data) * 0.05:  # >5% thailändische Bytes
                logger.info("✓ Thailändisches Encoding (cp874/TIS-620) erkannt")
                return 'cp874'
            
            # Russisch/Kyrillisch: cp1251, KOI8-R
            cyrillic_bytes = sum(1 for b in raw_data if 0xC0 <= b <= 0xFF)
            if cyrillic_bytes > len(raw_data) * 0.1:  # >10% kyrillische Bytes
                # Versuche zwischen cp1251 und KOI8-R zu unterscheiden
                logger.info("✓ Kyrillisches Encoding wahrscheinlich (cp1251)")
                return 'cp1251'
            
            # Arabisch: cp1256
            arabic_bytes = sum(1 for b in raw_data if 0xC1 <= b <= 0xFE)
            if arabic_bytes > len(raw_data) * 0.05:
                logger.info("✓ Arabisches Encoding (cp1256) wahrscheinlich")
                return 'cp1256'
            
            # 3. Chardet für den Rest
            result = chardet.detect(raw_data)
            encoding = result['encoding']
            confidence = result['confidence']
            
            if encoding is None or confidence < 0.7:
                encoding = 'utf-8'
                logger.info("○ Encoding unklar, verwende UTF-8")
            else:
                # Normalisiere ähnliche Encodings
                encoding_lower = encoding.lower()
                
                if encoding_lower in ['ascii', 'windows-1252', 'iso-8859-1', 'latin-1']:
                    # Für Westeuropa: UTF-8 oder cp1252
                    encoding = 'cp1252'
                    logger.info(f"→ Westeuropäisch, verwende {encoding}")
                elif encoding_lower == 'macintosh':
                    encoding = 'mac_roman'
                elif 'tis-620' in encoding_lower or '874' in encoding_lower:
                    encoding = 'cp874'
                elif '1251' in encoding_lower or 'cyrillic' in encoding_lower:
                    encoding = 'cp1251'
                elif '1256' in encoding_lower or 'arabic' in encoding_lower:
                    encoding = 'cp1256'
                elif '1250' in encoding_lower:  # Mitteleuropa
                    encoding = 'cp1250'
                elif '932' in encoding_lower or 'shift' in encoding_lower:
                    encoding = 'cp932'  # Japanisch
                elif '936' in encoding_lower or 'gb' in encoding_lower:
                    encoding = 'cp936'  # Chinesisch vereinfacht
                elif 'big5' in encoding_lower:
                    encoding = 'big5'  # Chinesisch traditionell
                
                logger.info(f"✓ Encoding erkannt: {encoding} ({confidence:.0%} Vertrauen)")
            
            return encoding
            
    except Exception as e:
        logger.warning(f"Encoding-Erkennung fehlgeschlagen: {e}, verwende UTF-8")
        return 'utf-8'
    
# ------------------------------------------------------------------
# CSV-DIALEKT-ERKENNUNG
# ------------------------------------------------------------------

def detect_csv_dialect(file_path, encoding='utf-8'):
    """Erkennt CSV-Format (Komma, Semikolon, Tab, etc.)"""
    try:
        with open(file_path, 'r', encoding=encoding, errors='ignore') as f:
            sample = f.read(10240)
            
            # Delimiter erkennen
            delimiter_counts = {
                ',': sample.count(','),
                ';': sample.count(';'),
                '\t': sample.count('\t'),
                '|': sample.count('|')
            }
            
            delimiter = max(delimiter_counts, key=delimiter_counts.get)
            
            # Delimiter-Typ bestimmen
            delimiter_map = {
                ',': "CSV (Komma)",
                ';': "CSV (Semikolon)",
                '\t': "TSV (Tab)",
                '|': "PSV (Pipe)"
            }
            csv_type = delimiter_map.get(delimiter, f"CSV ({repr(delimiter)})")
            
            logger.info(f"CSV-Typ: {csv_type}")
            return delimiter, '"', csv_type
            
    except Exception as e:
        logger.warning(f"CSV-Erkennung fehlgeschlagen: {e}")
        return ',', '"', "CSV (Standard)"

# ------------------------------------------------------------------
# SPEZIALFÄLLE: GOOGLE/OUTLOOK/APPLE CSV
# ------------------------------------------------------------------

def detect_csv_source(rows):
    """Versucht die Quelle der CSV-Datei zu erkennen"""
    if not rows or len(rows) < 2:
        return "Unbekannt"
    
    first_row = ' '.join(str(cell).lower() for cell in rows[0])
    
    if 'given name' in first_row or 'family name' in first_row:
        return "Google Contacts"
    elif 'first name' in first_row and 'last name' in first_row:
        return "Microsoft Outlook"
    elif 'first' in first_row and 'last' in first_row:
        return "Apple Kontakte"
    elif 'linkedin' in first_row:
        return "LinkedIn"
    
    return "Unbekannt"

# ------------------------------------------------------------------
# CSV-EINLESEN MIT MULTILINGUAL SUPPORT - KORRIGIERTE VERSION
# ------------------------------------------------------------------

def read_csv_with_fallback(file_path, encoding='utf-8', delimiter=',', quotechar='"'):
    """Liest CSV mit erweiterter Unicode-Unterstützung für alle Sprachen"""
    rows = []
    
    try:
        logger.info(f"Lese CSV: {Path(file_path).name}, Encoding-Versuch: {encoding}")
        
        # Strategie 1: Direktes Lesen mit verschiedenen Encodings - BEHALTE ORIGINAL ENCODING
        encodings_to_try = [
            'utf-8-sig',    # UTF-8 mit BOM (Windows) - WICHTIG!
            'utf-8',        # Standard UTF-8
            'latin-1',      # ISO-8859-1 (West-Europa)
            'cp1252',       # Windows Westeuropäisch
            'cp1251',       # Windows Kyrillisch (Russisch)
            'cp1256',       # Windows Arabisch
            'cp874',        # Windows Thailändisch (WICHTIG!)
            'cp932',        # Windows Japanisch
            'cp936',        # Windows Chinesisch vereinfacht
            'big5',         # Traditionelles Chinesisch
            'cp1250',       # Windows Mitteleuropäisch
            'cp1253',       # Windows Griechisch
            'cp1254',       # Windows Türkisch
            'cp1255',       # Windows Hebräisch
            'cp1257',       # Windows Baltisch
            'mac_roman',    # Mac Roman
        ]
        
        if encoding and encoding not in encodings_to_try:
            encodings_to_try.insert(0, encoding)
        
        best_rows = []
        best_encoding = None
        max_rows_found = 0
        
        for enc in encodings_to_try:
            try:
                logger.debug(f"Versuche Encoding: {enc}")
                with open(file_path, 'r', encoding=enc, errors='strict') as f:
                    # Versuche mit csv.reader
                    reader = csv.reader(f, delimiter=delimiter, quotechar=quotechar)
                    temp_rows = []
                    
                    for row_idx, row in enumerate(reader):
                        # BEHALTE ORIGINAL ZEICHEN - KEINE REINIGUNG!
                        str_row = []
                        for cell_idx, cell in enumerate(row):
                            if isinstance(cell, str):
                                # WICHTIG: Behalte alle Zeichen, keine Filterung!
                                str_row.append(cell.strip())
                            else:
                                str_row.append(str(cell).strip() if cell else '')
                        
                        # Prüfe auf nicht-leere Zeilen
                        if any(cell for cell in str_row):
                            temp_rows.append(str_row)
                    
                    if len(temp_rows) > max_rows_found:
                        max_rows_found = len(temp_rows)
                        best_rows = temp_rows
                        best_encoding = enc
                        
                        logger.debug(f"  {enc}: {len(temp_rows)} Zeilen gelesen")
                        
                        # Unicode-Analyse der ersten Datenzeile
                        if len(temp_rows) > 1 and temp_rows[1]:
                            sample_cell = temp_rows[1][0] if temp_rows[1][0] else ''
                            if sample_cell:
                                # Prüfe auf hohe Unicode-Zeichen
                                high_chars = [c for c in sample_cell if ord(c) > 127]
                                if high_chars:
                                    hex_codes = ' '.join([f'U+{ord(c):04X}' for c in high_chars[:3]])
                                    logger.info(f"    {enc}: Unicode-Zeichen gefunden: {hex_codes}")
                        
            except UnicodeDecodeError:
                logger.debug(f"  {enc}: UnicodeDecodeError")
                continue
            except Exception as e:
                logger.debug(f"  {enc}: Fehler - {e}")
                continue
        
        if best_rows:
            rows = best_rows
            logger.info(f"✓ Bestes Encoding: {best_encoding} ({len(rows)} Zeilen)")
            
            # Zeige Unicode-Status
            if rows and len(rows) > 0:
                total_high_chars = 0
                for row in rows[:3]:  # Erste 3 Zeilen prüfen
                    for cell in row[:5]:  # Erste 5 Zellen
                        if cell:
                            high_chars = [c for c in str(cell) if ord(c) > 127]
                            total_high_chars += len(high_chars)
                
                if total_high_chars > 0:
                    logger.info(f"  Unicode-Zeichen gesamt: {total_high_chars}")
                    
                    # Beispiele zeigen
                    sample_chars = []
                    for row in rows[:2]:
                        for cell in row[:3]:
                            if cell:
                                for char in str(cell)[:20]:
                                    if ord(char) > 127 and char not in sample_chars:
                                        sample_chars.append(char)
                                        if len(sample_chars) >= 5:
                                            break
                        if len(sample_chars) >= 5:
                            break
                    
                    if sample_chars:
                        hex_codes = ' '.join([f'U+{ord(c):04X}' for c in sample_chars])
                        logger.info(f"  Unicode-Beispiele: {hex_codes}")
                        logger.info(f"  Text-Beispiele: {' '.join(sample_chars)}")
        
        # Strategie 2: Binary lesen und Encoding erraten
        if not rows:
            logger.info("Strategie 2: Binary lesen und Encoding manuell bestimmen")
            try:
                with open(file_path, 'rb') as f:
                    raw_bytes = f.read()
                
                # Probiere wichtige Encodings mit errors='replace'
                for enc in ['utf-8-sig', 'utf-8', 'cp874', 'cp1252', 'latin-1', 'cp1251']:
                    try:
                        # Ersetze ungültige Zeichen, anstatt zu scheitern
                        content = raw_bytes.decode(enc, errors='replace')
                        
                        # Manuelles CSV-Parsing
                        lines = content.replace('\r\n', '\n').replace('\r', '\n').split('\n')
                        temp_rows = []
                        for line in lines:
                            if not line.strip():
                                continue
                            
                            # Einfache Delimiter-Trennung
                            cells = line.split(delimiter)
                            str_cells = []
                            for cell in cells:
                                # Behalte Original-String, entferne nur Anführungszeichen
                                cell_stripped = cell.strip()
                                if cell_stripped.startswith('"') and cell_stripped.endswith('"'):
                                    cell_stripped = cell_stripped[1:-1]
                                if cell_stripped.startswith("'") and cell_stripped.endswith("'"):
                                    cell_stripped = cell_stripped[1:-1]
                                str_cells.append(cell_stripped)
                            
                            if any(cell for cell in str_cells):
                                temp_rows.append(str_cells)
                        
                        if temp_rows and len(temp_rows) > 0:
                            rows = temp_rows
                            logger.info(f"✓ Binary decode mit {enc} (replace): {len(rows)} Zeilen")
                            break
                    except Exception as e:
                        logger.debug(f"  Binary {enc}: {e}")
                        continue
            except Exception as e:
                logger.debug(f"  Binary read fehlgeschlagen: {e}")
        
        # Strategie 3: Als letzte Option mit errors='ignore'
        if not rows:
            logger.info("Strategie 3: errors='ignore' als letzter Versuch")
            try:
                with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                    reader = csv.reader(f, delimiter=delimiter, quotechar=quotechar)
                    temp_rows = []
                    for row in reader:
                        str_row = [cell.strip() if cell else '' for cell in row]
                        if any(cell for cell in str_row):
                            temp_rows.append(str_row)
                    
                    if temp_rows:
                        rows = temp_rows
                        logger.info(f"✓ errors='ignore' erfolgreich: {len(rows)} Zeilen")
            except Exception as e:
                logger.error(f"Alle Strategien fehlgeschlagen: {e}")
        
        # Finale Bereinigung und Logging
        if rows:
            # Entferne komplett leere Zeilen
            rows = [row for row in rows if any(str(cell).strip() for cell in row)]
            
            logger.info(f"Endergebnis: {len(rows)} Zeilen, {len(rows[0]) if rows else 0} Spalten")
            
            # Debug-Ausgabe der ersten Zeile mit Encoding-Info
            if rows and rows[0]:
                preview = ' | '.join([f"'{cell[:30]}'" for cell in rows[0][:3]])
                logger.info(f"  Header (Vorschau): {preview}")
                
                # Zeige spezielle Zeichen in den Headern
                for i, header in enumerate(rows[0][:5]):
                    high_chars = [c for c in str(header) if ord(c) > 127]
                    if high_chars:
                        hex_codes = ' '.join([f'U+{ord(c):04X}' for c in high_chars[:3]])
                        logger.debug(f"    Spalte {i} ('{header[:20]}'): {hex_codes}")
            
            # Daten-Vorschau
            if len(rows) > 1:
                data_preview = []
                for i, cell in enumerate(rows[1][:3]):
                    if cell and len(str(cell)) > 0:
                        preview = str(cell)[:30]
                        # Prüfe auf Unicode
                        high_chars = [c for c in preview if ord(c) > 127]
                        if high_chars:
                            hex_sample = ' '.join([f'U+{ord(c):04X}' for c in high_chars[:2]])
                            data_preview.append(f"'{preview}' [{hex_sample}]")
                        else:
                            data_preview.append(f"'{preview}'")
                
                if data_preview:
                    logger.info(f"  Daten (Vorschau): {' | '.join(data_preview)}")
        
        return rows
        
    except Exception as e:
        logger.error(f"❌ CSV-Einlesen komplett fehlgeschlagen: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return []
    
# ------------------------------------------------------------------
# VISITENKARTEN-ERKENNUNG - VERBESSERT
# ------------------------------------------------------------------

def is_single_contact_csv(rows):
    """Erkennt ob CSV eine Einzelkontakt-Visitenkarte ist"""
    if len(rows) < 2:
        return False
    
    # Maximal 3 Datenzeilen für Einzelkontakt
    if len(rows) > 4:  # Header + max 3 Datenzeilen
        return False
    
    header_text = ' '.join(str(cell).lower() for cell in rows[0])
    
    # Erweiterte Liste von Kontakt-Keywords
    contact_keywords = [
        'name', 'vorname', 'nachname', 'first', 'last', 'full',
        'email', 'mail', 'e-mail',
        'phone', 'telefon', 'mobile', 'handy', 'tel',
        'address', 'adresse', 'street', 'straße', 'strasse',
        'city', 'stadt', 'ort', 'plz', 'zip', 'postal',
        'country', 'land',
        'company', 'firma', 'organisation', 'organization',
        'title', 'position', 'job', 'beruf',
        'website', 'web', 'url', 'homepage',
        'note', 'notes', 'comment', 'bemerkung'
    ]
    
    # Zähle wie viele Kontakt-Keywords im Header vorkommen
    keyword_count = 0
    for keyword in contact_keywords:
        if keyword in header_text:
            keyword_count += 1
            if keyword_count >= 3:  # Schon 3 Keywords reichen
                logger.debug(f"Einzelkontakt erkannt: {keyword_count} Keywords")
                return True
    
    # Alternative: Wenn sehr wenige Spalten (typisch für Kontakt)
    if len(rows[0]) <= 8:  # Wenige Spalten = wahrscheinlich Kontakt
        logger.debug(f"Einzelkontakt (wenige Spalten): {len(rows[0])} Spalten")
        return True
    
    return False

# ------------------------------------------------------------------
# PROFESSIONELLE VISITENKARTE MIT UNICODE - KORRIGIERTE FELDERKENNUNG
# ------------------------------------------------------------------

def create_single_contact_html(header_row, data_row):
    """Erstellt professionelle Visitenkarten-HTML - ZEIGT ALLE FELDER"""
    if not data_row:
        return "<div style='padding: 20px; text-align: center; color: #666;'>Keine Kontaktdaten gefunden</div>"
    
    logger.info(f"=== VISITENKARTE ERSTELLEN ===")
    logger.info(f"Header-Felder ({len(header_row)}): {header_row}")
    logger.info(f"Daten-Zeile ({len(data_row)}): {data_row}")
    
    # Sammle ALLE Datenpaare (Header + Wert)
    all_fields = []
    max_columns = max(len(header_row), len(data_row))
    
    for i in range(max_columns):
        header = str(header_row[i]).strip() if i < len(header_row) else f"Feld {i+1}"
        value = str(data_row[i]).strip() if i < len(data_row) else ""
        
        # Nur Felder mit Inhalt anzeigen (oder alle bei Debug)
        if value or True:  # Immer anzeigen für Debug
            all_fields.append({
                'header': header,
                'value': value,
                'index': i
            })
            logger.debug(f"Feld {i}: '{header}' = '{value}'")
    
    logger.info(f"Anzuzeigende Felder: {len(all_fields)}")
    
    # Finde den Namen (einfacher Ansatz)
    full_name = ""
    for field in all_fields:
        header_lower = field['header'].lower()
        if 'name' in header_lower and field['value']:
            if not full_name or ('full' in header_lower):
                full_name = field['value']
    
    # Fallback: Erste nicht-leere Zelle
    if not full_name:
        for field in all_fields:
            if field['value'] and 2 <= len(field['value']) <= 50:
                full_name = field['value']
                break
    
    if not full_name:
        full_name = "Kontakt"
    
    # Einfaches, WeasyPrint-kompatibles Design
    html = f'''
    <div style="
        max-width: 450px;
        margin: 20px auto;
        padding: 25px;
        background: #f8f9fa;
        border-radius: 5px;
        color: #2c3e50;
        border: 2px solid #3498db;
        font-family: Arial, sans-serif;
    ">
        <!-- Kopfbereich -->
        <div style="margin-bottom: 25px; padding-bottom: 20px; border-bottom: 2px solid #3498db;">
            <div style="font-size: 20pt; font-weight: bold; margin-bottom: 10px;">
                {escape(full_name)}
            </div>
        </div>
        
        <!-- Kontaktdaten - ALLE FELDER -->
        <div style="background: white; padding: 20px; border-radius: 5px;">
    '''
    
    # Zähle wie viele Felder wir anzeigen
    displayed_count = 0
    
    # Prioritätsreihenfolge für häufige Felder
    priority_fields = [
        # (Icon, Keywords für Header, Display Name)
        ('📧', ['email', 'e-mail', 'mail'], 'E-Mail'),
        ('📱', ['phone', 'telefon', 'tel'], 'Telefon'),
        ('📱', ['mobile', 'handy', 'cell'], 'Mobil'),
        ('📍', ['address', 'adresse', 'street'], 'Adresse'),
        ('🏢', ['company', 'firma', 'organization'], 'Firma'),
        ('💼', ['title', 'position', 'job', 'beruf'], 'Position'),
        ('🌐', ['website', 'web', 'url', 'homepage'], 'Website'),
        ('📠', ['fax', 'telefax'], 'Fax'),
        ('🏙️', ['city', 'stadt', 'ort'], 'Stadt'),
        ('📮', ['zip', 'plz', 'postal', 'postcode'], 'PLZ'),
        ('🌍', ['country', 'land'], 'Land'),
    ]
    
    processed_indices = set()
    
    # 1. Priorisierte Felder mit Icons
    for icon, keywords, display_name in priority_fields:
        for field in all_fields:
            if field['index'] in processed_indices:
                continue
                
            header_lower = field['header'].lower()
            if any(keyword in header_lower for keyword in keywords) and field['value']:
                value_html = escape(field['value'])
                
                # Links für Email und Website
                if 'email' in header_lower and '@' in field['value']:
                    value_html = f'<a href="mailto:{escape(field["value"])}" style="color: #3498db; text-decoration: none;">{escape(field["value"])}</a>'
                elif 'website' in header_lower and field['value']:
                    url = field['value'] if field['value'].startswith(('http://', 'https://')) else f'https://{field["value"]}'
                    value_html = f'<a href="{escape(url)}" style="color: #3498db; text-decoration: none;">{escape(field["value"])}</a>'
                
                html += f'''
                <div style="margin-bottom: 12px; display: flex; align-items: flex-start;">
                    <div style="width: 30px; font-size: 14pt; text-align: center; margin-right: 10px;">
                        {icon}
                    </div>
                    <div style="flex: 1;">
                        <div style="font-weight: bold; font-size: 10pt; color: #546e7a; margin-bottom: 2px;">
                            {display_name}
                        </div>
                        <div style="font-size: 11pt; color: #263238; word-break: break-word;">
                            {value_html}
                        </div>
                    </div>
                </div>
                '''
                processed_indices.add(field['index'])
                displayed_count += 1
                break
    
    # 2. Alle restlichen Felder
    for field in all_fields:
        if field['index'] in processed_indices or not field['value']:
            continue
        
        # Header anzeigen (oder Feld-Nummer)
        header_display = field['header'] if field['header'].strip() else f"Feld {field['index'] + 1}"
        
        # Kürze lange Werte
        display_value = escape(field['value'])
        if len(field['value']) > 120:
            display_value = escape(field['value'][:117]) + '...'
        
        html += f'''
        <div style="margin-bottom: 12px; display: flex; align-items: flex-start;">
            <div style="width: 30px; font-size: 12pt; text-align: center; margin-right: 10px;">
                •
            </div>
            <div style="flex: 1;">
                <div style="font-weight: bold; font-size: 10pt; color: #546e7a; margin-bottom: 2px;">
                    {escape(header_display)}
                </div>
                <div style="font-size: 11pt; color: #263238; word-break: break-word;">
                    {display_value}
                </div>
            </div>
        </div>
        '''
        displayed_count += 1
        processed_indices.add(field['index'])
    
    # Wenn keine Felder angezeigt wurden (alle leer)
    if displayed_count == 0:
        html += '''
        <div style="text-align: center; padding: 30px; color: #95a5a6;">
            <div style="font-size: 24pt; margin-bottom: 15px;">📭</div>
            <div style="font-size: 11pt;">Keine Kontaktdaten verfügbar</div>
        </div>
        '''
    
    html += f'''
        </div>
        
        <!-- Footer mit Feldanzahl -->
        <div style="text-align: center; margin-top: 20px; padding-top: 15px;
                    border-top: 1px solid #ddd; font-size: 9pt; color: #7f8c8d;">
            Visitenkarte • {displayed_count} Felder
        </div>
    </div>
    '''
    
    logger.info(f"Visitenkarte erstellt: {displayed_count} Felder angezeigt")
    return html

# ------------------------------------------------------------------
# PROFESSIONELLE TABELLE MIT UNICODE - WEAASYPRINT-KOMPATIBEL
# ------------------------------------------------------------------

def create_csv_table_html(rows, max_rows=100, max_cell_length=80):
    """Erstellt HTML-Tabelle aus CSV-Daten (WeasyPrint-kompatibel)"""
    if not rows:
        return "<p style='padding: 20px; text-align: center; color: #666;'>Keine Daten gefunden</p>"
    
    header_row = rows[0]
    data_rows = rows[1:] if len(rows) > 1 else []
    
    # Einfacheres Tabellen-Design für WeasyPrint
    table_html = '''
    <div style="margin: 20px 0;">
        <table style="width: 100%; border-collapse: collapse; font-family: Arial, sans-serif; font-size: 9pt;">
    '''
    
    # Header
    table_html += '''
    <thead>
        <tr style="background-color: #4CAF50; color: white;">
    '''
    
    for header in header_row:
        header_text = str(header).strip() or "Spalte"
        if len(header_text) > 20:
            header_text = header_text[:17] + "..."
        
        table_html += f'''
            <th style="padding: 8px 6px; border: 1px solid #3d8b40; text-align: left; font-weight: bold;">
                {escape(header_text)}
            </th>
        '''
    
    table_html += '''
        </tr>
    </thead>
    <tbody>
    '''
    
    # Datenzeilen
    displayed_rows = min(max_rows, len(data_rows))
    
    for i, row in enumerate(data_rows[:displayed_rows]):
        # Einfache alternierende Farben
        bg_color = '#ffffff' if i % 2 == 0 else '#f9f9f9'
        table_html += f'<tr style="background-color: {bg_color};">'
        
        for j, cell in enumerate(row):
            cell_text = str(cell).strip() if cell else ""
            cell_content = escape(cell_text)
            
            # Spezielle Formatierung für bestimmte Datentypen
            cell_style = "padding: 6px 5px; border: 1px solid #e0e0e0; text-align: left;"
            
            # Email-Links
            if '@' in cell_text and '.' in cell_text and cell_text.find('@') < cell_text.find('.'):
                cell_content = f'<a href="mailto:{escape(cell_text)}" style="color: #0066cc;">{escape(cell_text)}</a>'
            
            # Kürze lange Zellen
            if len(cell_text) > max_cell_length:
                cell_content = f'{escape(cell_text[:max_cell_length])}...'
            
            table_html += f'<td style="{cell_style}">{cell_content}</td>'
        
        # Fehlende Zellen
        missing_cols = len(header_row) - len(row)
        for _ in range(missing_cols):
            table_html += '<td style="padding: 6px 5px; border: 1px solid #e0e0e0; color: #999; font-style: italic;">—</td>'
        
        table_html += '</tr>'
    
    table_html += '</tbody>'
    
    # Einfache Fußzeile
    if len(data_rows) > displayed_rows:
        table_html += f'''
        <tfoot>
            <tr>
                <td colspan="{len(header_row)}" style="padding: 10px; text-align: center; 
                            background-color: #f0f0f0; color: #666; font-style: italic;">
                    Zeige {displayed_rows} von {len(data_rows)} Zeilen
                </td>
            </tr>
        </tfoot>
        '''
    
    table_html += '''
        </table>
    </div>
    '''
    
    return table_html

# ------------------------------------------------------------------
# HAUPTKONVERTIERUNGS-FUNKTION
# ------------------------------------------------------------------

def convert_csv_to_pdf(csv_path, pdf_path):
    """Hauptfunktion: Konvertiert CSV zu PDF"""
    try:
        csv_path = Path(csv_path)
        pdf_path = Path(pdf_path)
        
        if not csv_path.exists():
            logger.error(f"Datei nicht gefunden: {csv_path}")
            return None
        
        logger.info(f"Starte Konvertierung: {csv_path.name}")
        
        # 1. Encoding erkennen
        encoding = detect_file_encoding(csv_path)
        logger.info(f"Verwendetes Encoding: {encoding}")
        
        # 2. CSV-Dialekt erkennen
        delimiter, quotechar, csv_type = detect_csv_dialect(csv_path, encoding)
        
        # 3. CSV einlesen mit Debugging
        rows = read_csv_with_fallback(csv_path, encoding, delimiter, quotechar)
        
        if not rows:
            logger.warning("CSV ist leer oder konnte nicht gelesen werden")
            return create_empty_csv_pdf(csv_path, pdf_path)
        
        logger.info(f"Eingelesen: {len(rows)} Zeilen")
        
        # 4. Quelle erkennen
        csv_source = detect_csv_source(rows)
        
        # 5. Entscheidung: Tabelle oder Visitenkarte?
        if is_single_contact_csv(rows):
            logger.info(f"Erstelle Visitenkarte ({csv_source})")
            display_html = create_single_contact_html(rows[0], rows[1] if len(rows) > 1 else [])
            display_type = "visitenkarte"
        else:
            logger.info(f"Erstelle Tabelle ({len(rows)} Zeilen)")
            display_html = create_csv_table_html(rows)
            display_type = "tabelle"
        
        # 6. Vollständiges HTML erstellen
        html = create_complete_html(csv_path, rows, display_html, csv_type, csv_source, delimiter, display_type)
        
        # 7. PDF erstellen
        try:
            from weasyprint import HTML
            HTML(string=html).write_pdf(str(pdf_path))
            logger.info(f"✓ PDF erstellt: {pdf_path.name}")
            return pdf_path
            
        except ImportError:
            logger.error("WeasyPrint nicht verfügbar")
            return None
    
    except Exception as e:
        logger.error(f"❌ Fehler: {e}")
        return create_error_pdf(csv_path, pdf_path, str(e))

# ------------------------------------------------------------------
# HTML-GENERIERUNG - WEAASYPRINT-KOMPATIBEL
# ------------------------------------------------------------------

def create_complete_html(csv_path, rows, display_html, csv_type, csv_source, delimiter, display_type="tabelle"):
    """Erstellt vollständiges HTML-Dokument (WeasyPrint-kompatibel)"""
    
    from datetime import datetime
    
    # Datei-Info
    try:
        mtime = csv_path.stat().st_mtime
        created_date = datetime.fromtimestamp(mtime).strftime('%d.%m.%Y %H:%M')
    except:
        created_date = "Unbekannt"
    
    # Einfaches, WeasyPrint-kompatibles CSS
    html = f'''<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <meta http-equiv="Content-Type" content="text/html; charset=utf-8">
    <title>CSV - {escape(csv_path.name)}</title>
    <style>
        body {{
            font-family: Arial, Helvetica, sans-serif;
            margin: 15mm;
            color: #333;
            font-size: 10pt;
            line-height: 1.4;
        }}
        
        .header {{
            margin-bottom: 15px;
            padding-bottom: 10px;
            border-bottom: 2px solid #4CAF50;
        }}
        
        .header h1 {{
            color: #2c3e50;
            margin: 0 0 8px 0;
            font-size: 16pt;
        }}
        
        .file-info {{
            background: #f8f9fa;
            padding: 8px 10px;
            margin: 10px 0;
            border-left: 3px solid #4CAF50;
            font-size: 9pt;
        }}
        
        .badge {{
            display: inline-block;
            padding: 2px 6px;
            border-radius: 3px;
            font-size: 8pt;
            margin-left: 5px;
        }}
        
        .badge-source {{
            background: #e3f2fd;
            color: #1565c0;
        }}
        
        .badge-type {{
            background: #f3e5f5;
            color: #7b1fa2;
        }}
        
        .footer {{
            margin-top: 20px;
            padding-top: 10px;
            border-top: 1px solid #ddd;
            color: #95a5a6;
            font-size: 8pt;
            text-align: center;
        }}
        
        @media print {{
            body {{
                margin: 10mm;
            }}
        }}
    </style>
</head>
<body>
    <div class="header">
        <h1>
            {escape(csv_path.name)}
            <span class="badge badge-source">{escape(csv_source)}</span>
            <span class="badge badge-type">{csv_type}</span>
        </h1>
        
        <div class="file-info">
            <strong>Datei:</strong> {escape(csv_path.name)}<br>
            <strong>Geändert:</strong> {created_date}
        </div>
    </div>
    
    <!-- Hauptinhalt -->
    {display_html}
    
    <div class="footer">
        Converted with {main.eml2pdfversion}
    </div>
</body>
</html>'''
    
    return html

# ------------------------------------------------------------------
# FEHLERBEHANDLUNG
# ------------------------------------------------------------------

def create_empty_csv_pdf(csv_path, pdf_path):
    """Erstellt PDF für leere CSV-Datei"""
    html = f'''
    <html>
    <head><meta charset="UTF-8"><style>body{{font-family:Arial;margin:40px;text-align:center;color:#666;}}</style></head>
    <body>
        <div style="font-size:40pt;margin:30px 0;">📭</div>
        <h1>Leere CSV-Datei</h1>
        <div>{escape(csv_path.name)}</div>
    </body>
    </html>
    '''
    
    try:
        from weasyprint import HTML
        HTML(string=html).write_pdf(str(pdf_path))
        logger.info("Leere CSV-PDF erstellt")
        return pdf_path
    except Exception as e:
        logger.error(f"Leere CSV-PDF fehlgeschlagen: {e}")
        return None

def create_error_pdf(csv_path, pdf_path, error_message):
    """Erstellt Fehler-PDF"""
    html = f'''
    <html>
    <head><meta charset="UTF-8"><style>body{{font-family:Arial;margin:40px;color:#333;}}</style></head>
    <body>
        <div style="font-size:40pt;margin:30px 0;color:#d9534f;">❌</div>
        <h1>CSV-Konvertierungsfehler</h1>
        <div>Datei: {escape(csv_path.name)}</div>
        <div style="background:#f2dede;padding:15px;margin:15px 0;border-radius:3px;">
            {escape(str(error_message)[:300])}
        </div>
    </body>
    </html>
    '''
    
    try:
        from weasyprint import HTML
        HTML(string=html).write_pdf(str(pdf_path))
        logger.info("Fehler-PDF erstellt")
        return pdf_path
    except Exception as e:
        logger.error(f"Fehler-PDF fehlgeschlagen: {e}")
        return None

# ------------------------------------------------------------------
# TESTFUNKTION
# ------------------------------------------------------------------

if __name__ == "__main__":
    import sys
    
    if len(sys.argv) == 3:
        input_file = sys.argv[1]
        output_file = sys.argv[2]
        
        print(f"CSV-Handler: {input_file} → {output_file}")
        result = convert_csv_to_pdf(input_file, output_file)
        
        if result:
            print(f"✅ Erfolgreich: {result}")
            sys.exit(0)
        else:
            print("❌ Fehlgeschlagen")
            sys.exit(1)
    else:
        print("Verwendung: python csv_handler.py <input.csv> <output.pdf>")
        sys.exit(1)
