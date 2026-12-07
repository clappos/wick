"""Best-effort extraction only. Always ask the user to review values."""
from __future__ import annotations
import io
import re
from datetime import datetime, date
from PIL import Image
import pdfplumber

MAX_BYTES = 6 * 1024 * 1024
ALLOWED = {'.pdf':'application/pdf','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp'}

def _decimal(raw):
    if not raw: return None
    try: return round(float(raw.replace(',','')),2)
    except ValueError: return None

def extract_values(text: str) -> dict:
    cleaned = text.replace('\u00a0',' ').replace('\r','\n')
    result = dict(usage_kwh=None,total_kyd=None,period_start=None,period_end=None,demand_kw=None,energy_charge=None,fuel_charge=None)
    # The labels must be close to values; different bills have different layouts.
    candidates = [
      (r'(?:total\s+(?:energy\s+)?(?:used|usage|consumption)|(?:energy\s+)?consumption|total\s+kwh|units\s+used)\s*[:\-]?\s*([\d,]+(?:\.\d+)?)\s*(?:kwh)?', 'usage_kwh'),
      (r'([\d,]+(?:\.\d+)?)\s*kwh\b','usage_kwh'),
      (r'(?:amount\s+due|total\s+(?:amount\s+)?due|total\s+current\s+charges|total\s+bill)\s*[:\-]?\s*(?:CI\$|KYD|\$)?\s*([\d,]+(?:\.\d+)?)','total_kyd'),
      (r'(?:peak\s+demand|billed\s+demand|maximum\s+demand)\s*[:\-]?\s*([\d,]+(?:\.\d+)?)\s*(?:kw)?','demand_kw'),
      (r'(?:energy\s+charge|base\s+energy\s+charge)\s*[:\-]?\s*(?:CI\$|\$)?\s*([\d,]+(?:\.\d+)?)','energy_charge'),
      (r'(?:fuel\s+(?:cost\s+)?charge|fuel\s+factor)\s*[:\-]?\s*(?:CI\$|\$)?\s*([\d,]+(?:\.\d+)?)','fuel_charge'),
    ]
    for pattern,field in candidates:
        if result[field] is None:
            m = re.search(pattern,cleaned,re.I)
            if m: result[field] = _decimal(m.group(1))
    patterns=[r'(?:billing\s+period|billing\s+dates|period)\s*[:\-]?\s*(\d{1,2}[\-/]\d{1,2}[\-/]\d{2,4})\s*(?:to|\-|through)\s*(\d{1,2}[\-/]\d{1,2}[\-/]\d{2,4})',
              r'(?:billing\s+period|period)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2})\s*(?:to|through|\s+\-\s+)\s*(\d{4}-\d{2}-\d{2})']
    for pattern in patterns:
        found = re.search(pattern,cleaned,re.I)
        if found:
            try:
                start,end=(_date_to_iso(found.group(1)),_date_to_iso(found.group(2)))
                if start <= end:
                    result['period_start'],result['period_end']=start,end
                    break
            except ValueError: pass
    return result

def _date_to_iso(s: str):
    for fmt in ('%d/%m/%Y','%m/%d/%Y','%d-%m-%Y','%m-%d-%Y','%Y-%m-%d','%d/%m/%y','%m/%d/%y'):
        try: return datetime.strptime(s,fmt).date().isoformat()
        except ValueError: continue
    raise ValueError('unrecognized billing date')

def extract_file(file_bytes: bytes, filename: str):
    from pathlib import Path
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED: raise ValueError('Upload a PDF, JPG, PNG or WEBP file.')
    if not file_bytes or len(file_bytes)>MAX_BYTES: raise ValueError('File is empty or exceeds 6 MB.')
    if ext == '.pdf':
        try:
            with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
                if len(pdf.pages)>30: raise ValueError('PDF has too many pages (maximum 30).')
                text='\n'.join((p.extract_text() or '') for p in pdf.pages[:3])
        except ValueError: raise
        except Exception as exc: raise ValueError('Could not read this PDF.') from exc
    else:
        try:
            import pytesseract
            im=Image.open(io.BytesIO(file_bytes))
            if im.width*im.height>24_000_000: raise ValueError('Image is too large.')
            text=pytesseract.image_to_string(im.convert('RGB'))
        except ValueError: raise
        except Exception as exc: raise ValueError('Could not read this image. Check that Tesseract OCR is installed.') from exc
    result=extract_values(text)
    result['found_any']=any(v is not None for v in result.values())
    result['notice']='Extraction is a suggestion only. Confirm every figure against the original bill before saving.'
    return result
