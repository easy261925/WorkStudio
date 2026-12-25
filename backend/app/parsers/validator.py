from .base import ParseResult
def validate(result: ParseResult, project=None, supplier=None):
    if project: 
        for r in result.extracted_records: r.setdefault('project', project.get('name', project.get('id')))
    if supplier:
        for r in result.extracted_records: r.setdefault('supplier', supplier)
    return result
