from pathlib import Path
from .base import ParseResult
def parse(path: Path) -> ParseResult:
    text=''
    if path.suffix.lower()=='.docx':
        from docx import Document; text='\n'.join(p.text for p in Document(path).paragraphs)
    elif path.suffix.lower()=='.pdf':
        import pdfplumber
        with pdfplumber.open(path) as pdf: text='\n'.join((p.extract_text() or '') for p in pdf.pages)
    return ParseResult(module='adhoc', extracted_records=[{'text':text}] if text else [], uncertain_fields=['supplier','amount'] if text else ['date','supplier','amount'], confidence=.4 if text else .1, source_anchors=[{'page':1}])
