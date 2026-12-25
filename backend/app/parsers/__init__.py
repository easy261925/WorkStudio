from pathlib import Path
from .base import ParseResult
from .excel_parser import parse as parse_excel
from .doc_parser import parse as parse_doc
from .labor_parser import parse as parse_labor
from .vision_parser import parse as parse_vision
def parse_file(path: Path, model_id=None):
    ext=path.suffix.lower()
    if ext=='.xlsx': return parse_labor(path) if model_id=='labor' else parse_excel(path)
    if ext in {'.pdf','.docx'}: return parse_doc(path)
    if ext in {'.png','.jpg','.jpeg'}: return parse_vision(path, model_id)
    return ParseResult(uncertain_fields=['content'], validation_warnings=['暂不支持该文件格式'])
