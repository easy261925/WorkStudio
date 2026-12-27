from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import hashlib, json, os, shutil, subprocess
from filelock import FileLock
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from ..core import storage
from ..core.vault import safe_name
from ..parsers import llm_client, vision_parser
from .vault import find_file

router = APIRouter(prefix='/projects/{project_id}/drawings', tags=['drawings'])
EXTENSIONS = {'.dwg', '.dxf', '.pdf', '.png', '.jpg', '.jpeg', '.webp'}
CHANGE_FIELDS = ('change_no','title','drawing_no','received_at','location','reason','summary','source_type','source_file','diff_image_file','change_description','original_image_file','change_image_file','remark','items')
ITEM_FIELDS = ('item_name','spec_before','spec_after','quantity_delta','unit','action_type','remark')

def path_for(pid):
    pid = storage.resolve_project_id(pid)
    if not pid or pid in ('.', '..') or '/' in pid or '\\' in pid:
        raise HTTPException(422, '项目标识无效')
    path = storage.PROJECTS_DIR / pid / 'drawings.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    return path

def load(path):
    data = storage.read_json(path, {'drawings': [], 'changes': []})
    for item in data.get('changes', []):
        for key in ('change_description', 'original_image_file', 'remark'):
            item.setdefault(key, '')
        item['change_image_file'] = item.get('change_image_file') or item.get('source_file', '')
    return data

def now(): return datetime.now(timezone.utc).isoformat()
def identify(): return uuid4().hex

def archive(raw, filename):
    digest = hashlib.sha256(raw).hexdigest()
    name = digest + '_' + safe_name(Path(filename.replace('\\', '/')).name)
    dest = storage.VAULT_DIR / digest[:2] / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists(): dest.write_bytes(raw)
    return name, digest

def version(data, drawing_id, version_id=None):
    drawing = next((x for x in data['drawings'] if x['id'] == drawing_id), None)
    if drawing is None: raise HTTPException(404, '图纸不存在')
    if version_id is None: return drawing
    v = next((x for x in drawing['versions'] if x['id'] == version_id), None)
    if v is None: raise HTTPException(404, '图纸版本不存在')
    return v

def clean_change(body):
    result = {k: body.get(k, '') for k in CHANGE_FIELDS}
    if not isinstance(result['items'], list): result['items'] = []
    result['items'] = [{k: str(item.get(k) or '') for k in ITEM_FIELDS} for item in result['items'] if isinstance(item, dict)]
    for k in CHANGE_FIELDS[:-1]: result[k] = str(result[k] or '')
    return result

def model_json(model, prompt, text, images):
    try:
        raw = llm_client.request_model(model or vision_parser.default_model_id(), prompt, text, images)
        raw = raw.strip().removeprefix('```json').removeprefix('```').removesuffix('```').strip()
        result = json.loads(raw)
        if not isinstance(result, dict): raise ValueError('模型未返回 JSON 对象')
        return result
    except (ValueError, TypeError) as exc: raise HTTPException(502, str(exc)) from exc

PROMPT = '你是工程造价专家。重点识别局部变更图中的修改云线区域、标题栏和变更说明文字，只根据原稿提取，不推测缺失内容，缺失字段填空字符串。只返回 JSON 对象，字段为 change_no、title、drawing_no、received_at、location、reason、summary、change_description、items。change_description 完整清晰地分点归纳修改内容；items 可选，每项包含 item_name、spec_before、spec_after、quantity_delta、unit、action_type（新增、删减、修改或空）、remark，数量用字符串。'

@router.get('')
def list_drawings(project_id: str):
    data = load(path_for(project_id))
    versions = [v for d in data['drawings'] for v in d['versions']]
    return {**data, 'kpi': {'drawing_count': len(data['drawings']), 'version_count': len(versions), 'change_count': len(data['changes']), 'latest_received_at': max((v.get('received_at', '') for v in versions), default='')}}

@router.post('/upload')
async def upload(project_id: str, file: UploadFile = File(...), drawing_no: str = Form(...), title: str = Form(''), discipline: str = Form(''), version_label: str = Form(''), received_at: str = Form(''), remark: str = Form('')):
    filename = file.filename or ''
    ext = Path(filename).suffix.lower()
    if ext not in EXTENSIONS or not drawing_no.strip(): raise HTTPException(422, '请选择支持的文件并填写图号')
    raw = await file.read()
    if not raw: raise HTTPException(422, '文件为空')
    source, digest = archive(raw, filename)
    dxf = ''
    if ext == '.dwg':
        converter = os.getenv('ODA_CONVERTER_PATH') or shutil.which('ODAFileConverter')
        if converter:
            try:
                with TemporaryDirectory() as tmp:
                    root = Path(tmp); inp = root/'in'; out = root/'out'; inp.mkdir(); out.mkdir()
                    (inp/'source.dwg').write_bytes(raw)
                    subprocess.run([converter, str(inp), str(out), 'ACAD2018', 'DXF', '0', '1'], timeout=120, check=True, capture_output=True)
                    converted = next(out.glob('*.dxf'))
                    dxf, _ = archive(converted.read_bytes(), digest + '.dxf')
            except (OSError, subprocess.SubprocessError, StopIteration): pass
    item = {'id': identify(), 'version_label': version_label, 'received_at': received_at, 'source_file': source, 'original_filename': filename, 'file_ext': ext, 'dxf_file': dxf, 'sha256': digest, 'remark': remark, 'created_at': now()}
    path = path_for(project_id)
    with FileLock(str(path)+'.transaction.lock'):
        data = load(path)
        drawing = next ( (x for x in data['drawings'] if x['drawing_no'] == drawing_no.strip()), None)
        if not drawing:
            drawing = {'id': identify(), 'drawing_no': drawing_no.strip(), 'title': title, 'discipline': discipline, 'versions': []}; data['drawings'].append(drawing)
        drawing['versions'].append(item); storage.write_json(path, data)
    return {'drawing': drawing, 'version': item, 'dwg_converted': bool(dxf)}

@router.patch('/{drawing_id}/versions/{version_id}')
def patch_version(project_id: str, drawing_id: str, version_id: str, body: dict):
    path = path_for(project_id)
    with FileLock(str(path)+'.transaction.lock'):
        data = load(path); v = version(data, drawing_id, version_id)
        for k in ('version_label', 'received_at', 'remark'):
            if k in body: v[k] = str(body[k] or '')
        storage.write_json(path, data)
    return v

@router.delete('/{drawing_id}/versions/{version_id}')
def delete_version(project_id: str, drawing_id: str, version_id: str):
    path = path_for(project_id)
    with FileLock(str(path)+'.transaction.lock'):
        data = load(path); drawing = version(data, drawing_id); v = version(data, drawing_id, version_id)
        drawing['versions'].remove(v)
        if not drawing['versions']: data['drawings'].remove(drawing)
        storage.write_json(path, data)
    return {'ok': True}

@router.post('/changes/parse')
async def parse_change(project_id: str, file: UploadFile = File(...), model: str = Form('')):
    path_for(project_id)
    ext = Path(file.filename or '').suffix.lower()
    if ext not in {'.pdf', '.png', '.jpg', '.jpeg', '.webp'}: raise HTTPException(422, '请选择图片或 PDF')
    raw = await file.read()
    source, _ = archive(raw, file.filename or '')
    text = ''
    try:
        if ext == '.pdf':
            import fitz
            with fitz.open(stream=raw, filetype='pdf') as doc:
                text = '\n'.join(page.get_text() for page in doc)
                image = doc[0].get_pixmap(matrix=fitz.Matrix(2,2), alpha=False).tobytes('png')
            mime = 'image/png'
        else:
            from PIL import Image
            import io
            im = Image.open(io.BytesIO(raw)).convert('RGB'); out = io.BytesIO(); im.save(out, format='PNG'); image = out.getvalue(); mime = 'image/png'
    except Exception as exc: raise HTTPException(422, '文件无法读取') from exc
    parsed = clean_change(model_json(model, PROMPT, text or '请识别图中的工程变更。', [(mime, image)]))
    parsed.update(source_file=source, change_image_file=source, source_type='ai_parse')
    # A parsed document remains in the review queue until explicitly confirmed.
    pending = storage.STAGING_FILE; pending.parent.mkdir(parents=True, exist_ok=True)
    review_id = identify()
    with FileLock(str(pending)+'.transaction.lock'):
        queue = storage.read_json(pending, []) or []
        queue.append({'id': review_id, 'project_id': project_id, 'module': 'drawings', 'status': 'pending', 'payload': parsed, 'source_file': source})
        storage.write_json(pending, queue)
    return {'draft': parsed, 'source_file': source, 'change_image_file': source, 'review_id': review_id}

async def archive_image_upload(file: UploadFile, allow_pdf=False):
    import io
    from PIL import Image
    ext = Path(file.filename or '').suffix.lower()
    if ext not in ({'.png', '.jpg', '.jpeg', '.webp', '.pdf'} if allow_pdf else {'.png', '.jpg', '.jpeg', '.webp'}):
        raise HTTPException(422, '请选择支持的图片或 PDF' if allow_pdf else '请选择 PNG、JPG 或 WEBP 图片')
    raw = await file.read()
    try:
        if ext == '.pdf':
            import fitz
            with fitz.open(stream=raw, filetype='pdf') as doc:
                if not len(doc): raise ValueError('空文件')
        else:
            with Image.open(io.BytesIO(raw)) as image:
                image.verify()
                if image.format not in {'PNG', 'JPEG', 'WEBP'}: raise ValueError('图片格式不支持')
    except Exception as exc:
        raise HTTPException(422, '文件无法读取') from exc
    name, _ = archive(raw, file.filename or '')
    return name

@router.post('/changes/image')
async def upload_change_image(project_id: str, file: UploadFile = File(...)):
    path_for(project_id)
    name = await archive_image_upload(file, allow_pdf=True)
    return {'file': name, 'view_url': '/api/vault/view/' + name}

@router.post('/changes/{change_id}/original-image')
async def upload_original_image(project_id: str, change_id: str, file: UploadFile = File(...)):
    path = path_for(project_id)
    name = await archive_image_upload(file)
    with FileLock(str(path)+'.transaction.lock'):
        data = load(path)
        item = next((x for x in data['changes'] if x['id'] == change_id), None)
        if item is None: raise HTTPException(404, '变更记录不存在')
        item['original_image_file'] = name
        storage.write_json(path, data)
    return {'original_image_file': name, 'view_url': '/api/vault/view/' + name}

@router.post('/changes')
def create_change(project_id: str, body: dict):
    path = path_for(project_id); item = clean_change(body); item.update(id=identify(), created_at=now())
    with FileLock(str(path)+'.transaction.lock'):
        data = load(path); data['changes'].append(item); storage.write_json(path, data)
    review_id = body.get('review_id')
    if review_id:
        pending = storage.STAGING_FILE; pending.parent.mkdir(parents=True, exist_ok=True)
        with FileLock(str(pending)+'.transaction.lock'):
            queue = storage.read_json(pending, []) or []
            storage.write_json(pending, [x for x in queue if not (x.get('id') == review_id and x.get('project_id') == project_id and x.get('module') == 'drawings')])
    return item

@router.patch('/changes/{change_id}')
def patch_change(project_id: str, change_id: str, body: dict):
    path = path_for(project_id)
    with FileLock(str(path)+'.transaction.lock'):
        data = load(path); item = next((x for x in data['changes'] if x['id']==change_id), None)
        if item is None: raise HTTPException(404, '变更记录不存在')
        item.update(clean_change({**item, **body})); storage.write_json(path, data)
    review_id = body.get('review_id')
    if review_id:
        pending = storage.STAGING_FILE; pending.parent.mkdir(parents=True, exist_ok=True)
        with FileLock(str(pending)+'.transaction.lock'):
            queue = storage.read_json(pending, []) or []
            storage.write_json(pending, [x for x in queue if not (x.get('id') == review_id and x.get('project_id') == project_id and x.get('module') == 'drawings')])
    return item

@router.delete('/changes/{change_id}')
def delete_change(project_id: str, change_id: str):
    path = path_for(project_id)
    with FileLock(str(path)+'.transaction.lock'):
        data = load(path); item = next((x for x in data['changes'] if x['id']==change_id), None)
        if item is None: raise HTTPException(404, '变更记录不存在')
        data['changes'].remove(item); storage.write_json(path, data)
    return {'ok': True}

class Compare(BaseModel):
    drawing_id: str
    version_a_id: str
    version_b_id: str
    generate_ai_summary: bool = False
    model: str = ''

def dxf_path(v):
    name = v.get('dxf_file') or (v['source_file'] if v.get('file_ext') == '.dxf' else '')
    return find_file(name) if name else None

def extract(path):
    import ezdxf
    msp = ezdxf.readfile(path).modelspace(); texts = Counter(); blocks = Counter()
    for entity in msp:
        kind = entity.dxftype()
        if kind == 'TEXT': texts[entity.dxf.text.strip()] += 1
        elif kind == 'MTEXT': texts[entity.plain_text().strip()] += 1
        elif kind == 'INSERT': blocks[entity.dxf.name] += 1
    texts.pop('', None)
    return texts, blocks

def render(v, bounds=None):
    from PIL import Image
    import io
    path = dxf_path(v)
    if path:
        import ezdxf
        import matplotlib
        matplotlib.use('Agg')
        from matplotlib import pyplot as plt
        from ezdxf.addons.drawing import RenderContext, Frontend
        from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
        doc = ezdxf.readfile(path); fig = plt.figure(figsize=(12, 9), dpi=150); ax = fig.add_axes([0,0,1,1]); ax.set_facecolor('white'); ax.axis('off')
        Frontend(RenderContext(doc), MatplotlibBackend(ax)).draw_layout(doc.modelspace(), finalize=True)
        if bounds:
            ax.set_xlim(bounds[0], bounds[2]); ax.set_ylim(bounds[1], bounds[3]); ax.set_aspect('equal', adjustable='box')
        out = io.BytesIO(); fig.savefig(out, format='png', facecolor='white', dpi=150); plt.close(fig); out.seek(0)
        return Image.open(out).convert('L')
    source = find_file(v['source_file'])
    if v['file_ext'] == '.pdf':
        import fitz
        with fitz.open(source) as doc: raw = doc[0].get_pixmap(matrix=fitz.Matrix(2,2), alpha=False).tobytes('png')
        return Image.open(io.BytesIO(raw)).convert('L')
    if v['file_ext'] == '.dwg': raise HTTPException(422, 'DWG 尚未转换为 DXF，无法比对')
    return Image.open(source).convert('L')

@router.post('/compare')
def compare(project_id: str, req: Compare):
    import numpy as np
    from PIL import Image, ImageOps
    if req.version_a_id == req.version_b_id: raise HTTPException(422, '请选择不同版本')
    data = load(path_for(project_id)); a = version(data, req.drawing_id, req.version_a_id); b = version(data, req.drawing_id, req.version_b_id)
    pa, pb = dxf_path(a), dxf_path(b); added = []; removed = []; blocks = []
    try:
        if pa and pb:
            ta, ba = extract(pa); tb, bb = extract(pb)
            added = list((tb-ta).elements()); removed = list((ta-tb).elements())
            blocks = [{'block_name': name, 'count_a': ba[name], 'count_b': bb[name], 'delta': bb[name]-ba[name]} for name in sorted(ba.keys() | bb.keys()) if ba[name] != bb[name]]
        bounds = None
        if pa and pb:
            import ezdxf
            from ezdxf import bbox
            boxes = [bbox.extents(ezdxf.readfile(p).modelspace()) for p in (pa, pb)]
            boxes = [box for box in boxes if box.has_data]
            if boxes:
                x0 = min(box.extmin.x for box in boxes); y0 = min(box.extmin.y for box in boxes)
                x1 = max(box.extmax.x for box in boxes); y1 = max(box.extmax.y for box in boxes)
                margin = max(x1-x0, y1-y0, 1) * 0.02
                bounds = (x0-margin, y0-margin, x1+margin, y1+margin)
        ia, ib = render(a, bounds), render(b, bounds); size = (max(ia.width, ib.width), max(ia.height, ib.height))
        ia = ImageOps.pad(ia, size, color=255); ib = ImageOps.pad(ib, size, color=255)
        ma, mb = np.asarray(ia) < 200, np.asarray(ib) < 200
        pixels = np.full((size[1], size[0], 3), 255, dtype=np.uint8)
        pixels[ma & mb] = (176,176,176); pixels[ma & ~mb] = (229,57,53); pixels[mb & ~ma] = (46,125,50)
        name = 'diff_' + identify() + '.png'; storage.VAULT_DIR.mkdir(parents=True, exist_ok=True); target = storage.VAULT_DIR/name; Image.fromarray(pixels).save(target)
    except HTTPException: raise
    except Exception as exc: raise HTTPException(422, f'图纸比对失败：{exc}') from exc
    result = {'added_texts': added, 'removed_texts': removed, 'block_diffs': blocks, 'hard_compare_available': bool(pa and pb), 'diff_image_file': name, 'diff_image_url': '/api/vault/view/'+name}
    if req.generate_ai_summary:
        result['ai_summary'] = clean_change(model_json(req.model, PROMPT, json.dumps(result, ensure_ascii=False), [('image/png', target.read_bytes())]))
    return result
