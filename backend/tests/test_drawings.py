import io
import ezdxf
from fastapi.testclient import TestClient
from PIL import Image
from app.main import app
from app.routers import drawings

client = TestClient(app)
BASE = '/api/projects/test-project/drawings'

def upload(name, raw, **fields):
    return client.post(BASE+'/upload', data={'drawing_no':'D-1', **fields}, files={'file':(name,raw)}).json()

def dxf(text, count):
    doc=ezdxf.new(); doc.blocks.new('PUMP').add_circle((0,0),1); m=doc.modelspace(); m.add_text(text, dxfattribs={'insert':(0,0)})
    for i in range(count): m.add_blockref('PUMP',(i*3,0))
    f=io.StringIO(); doc.write(f); return f.getvalue().encode()

def test_versions_and_compare(isolate_data):
    a=upload('a.dxf',dxf('old',1),version_label='V1',received_at='2025-01-01')
    b=upload('b.dxf',dxf('new',2),version_label='V2')
    did=a['drawing']['id']; va=a['version']['id']; vb=b['version']['id']
    listing=client.get(BASE).json(); assert len(listing['drawings'])==1 and listing['kpi']['version_count']==2
    assert client.patch(f'{BASE}/{did}/versions/{va}',json={'received_at':'2025-02-03'}).json()['received_at']=='2025-02-03'
    response=client.post(BASE+'/compare',json={'drawing_id':did,'version_a_id':va,'version_b_id':vb}); assert response.status_code==200, response.text
    result=response.json(); assert result['added_texts']==['new']; assert result['removed_texts']==['old']; assert result['block_diffs'][0]['delta']==1
    with Image.open(isolate_data['VAULT_DIR']/result['diff_image_file']) as image: assert image.format=='PNG'
    assert client.delete(f'{BASE}/{did}/versions/{va}').status_code==200
    assert client.delete(f'{BASE}/{did}/versions/{vb}').status_code==200
    assert client.get(BASE).json()['drawings']==[]

def test_changes_and_parse(isolate_data, monkeypatch):
    monkeypatch.setattr(drawings.llm_client,'request_model',lambda *args: '{"title":"测试变更","drawing_no":"A-1","change_description":"调整管线","items":[{"quantity_delta":"1.25"}]}')
    buf=io.BytesIO(); Image.new('RGB',(10,10),'white').save(buf,format='PNG')
    parsed=client.post(BASE+'/changes/parse',data={'model':'local:test'},files={'file':('source.png',buf.getvalue(),'image/png')}); assert parsed.status_code==200, parsed.text
    draft=parsed.json()['draft']; assert draft['title']=='测试变更' and draft['change_description']=='调整管线' and draft['change_image_file']==parsed.json()['change_image_file']; draft['review_id']=parsed.json()['review_id']
    created=client.post(BASE+'/changes',json=draft).json(); cid=created['id']; assert created['items'][0]['quantity_delta']=='1.25'
    assert client.patch(BASE+'/changes/'+cid,json={'title':'已修改'}).json()['title']=='已修改'
    assert client.delete(BASE+'/changes/'+cid).status_code==200
    assert client.post(BASE+'/changes',json={'source_type':'manual','title':'手动'}).json()['title']=='手动'

def test_change_images_and_description(isolate_data):
    buf = io.BytesIO(); Image.new('RGB', (12, 12), 'white').save(buf, format='PNG'); raw = buf.getvalue()
    uploaded = client.post(BASE+'/changes/image', files={'file': ('change.png', raw, 'image/png')})
    assert uploaded.status_code == 200
    name = uploaded.json()['file']
    created = client.post(BASE+'/changes', json={'change_description':'修改墙体', 'change_image_file':name, 'remark':'现场核对'}).json()
    assert created['change_description']=='修改墙体' and created['remark']=='现场核对' and created['change_image_file']==name
    response = client.post(BASE+'/changes/'+created['id']+'/original-image', files={'file':('original.png',raw,'image/png')})
    assert response.status_code==200
    original = response.json()['original_image_file']
    assert (isolate_data['VAULT_DIR']/original[:2]/original).is_file()
    rows=client.get(BASE).json()['changes']; assert rows[0]['original_image_file']==original
    updated=client.patch(BASE+'/changes/'+created['id'], json={'change_description':'调整门窗','remark':'已确认'}).json()
    assert updated['change_description']=='调整门窗' and updated['remark']=='已确认' and updated['original_image_file']==original
    assert client.post(BASE+'/changes/'+created['id']+'/original-image',files={'file':('bad.png',b'bad','image/png')}).status_code==422

def test_legacy_change_source_fallback(isolate_data):
    from app.core import storage
    path=storage.PROJECTS_DIR/'test-project'/'drawings.json'
    storage.write_json(path, {'drawings':[], 'changes':[{'id':'old','source_file':'legacy.png'}]})
    row=client.get(BASE).json()['changes'][0]
    assert row['change_image_file']=='legacy.png' and row['change_description']=='' and row['remark']==''
