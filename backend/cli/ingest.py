import argparse, json, sys, uuid
from pathlib import Path
from app.core.storage import read_json, write_json, resolve_project, ProjectResolutionError
from app.core.vault import Vault

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--project', required=True); parser.add_argument('--module', required=True)
    parser.add_argument('--supplier', default='未指定'); parser.add_argument('--file', required=True)
    parser.add_argument('--payload-json'); parser.add_argument('--payload-file'); parser.add_argument('--auto-parse', action='store_true')
    args = parser.parse_args()
    if not args.auto_parse and bool(args.payload_json) == bool(args.payload_file): parser.error('必须二选一提供 --payload-json 或 --payload-file')
    if args.auto_parse:
        from app.parsers import parse_file
        parsed = parse_file(Path(args.file)); payload = {'records': parsed.extracted_records}; parsed_uncertain = parsed.uncertain_fields; parsed_warnings = parsed.validation_warnings
    else:
        payload_text = args.payload_json if args.payload_json else Path(args.payload_file).read_text(encoding='utf-8'); payload = json.loads(payload_text); parsed_uncertain = ['amount','supplier']; parsed_warnings = []
    try:
        project = resolve_project(args.project)
    except ProjectResolutionError as exc:
        raise SystemExit(str(exc))
    archived = Vault().archive(args.file, project['id'], args.supplier)
    item = {'id': uuid.uuid4().hex, 'project_id': project['id'], 'module': args.module, 'supplier': args.supplier,
            'source_path': Path(args.file).as_posix(), **archived, 'payload': json.loads(payload_text),
            'confidence': 0.5, 'uncertain_fields': ['amount', 'supplier'], 'status': 'pending'}
    path = Path('data/staging/pending_review.json'); rows = read_json(path, []); rows.append(item); write_json(path, rows)
    print(json.dumps({'pending_review': item, 'review_id': item['id'], 'sha256': archived['sha256'], 'fields': list(item['payload'].keys()), 'uncertain_fields': item['uncertain_fields'], 'review_url': f'http://localhost:5173/?review={item["id"]}', 'message': '待人工核验'}, ensure_ascii=False))
if __name__ == '__main__': main()
