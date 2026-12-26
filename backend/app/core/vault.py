from pathlib import Path
import hashlib, shutil, re
from datetime import datetime
from .storage import VAULT_DIR, PROJECTS_DIR
def safe_name(value): return re.sub(r'[\\/:*?"<>|]+', '_', str(value)).strip() or '未指定'
class Vault:
 def __init__(self, root=None): self.root=Path(root if root is not None else VAULT_DIR); self.root.mkdir(parents=True,exist_ok=True)
 def archive(self, source, project, supplier='未指定', application_date=None):
  src=Path(source); digest=hashlib.sha256(src.read_bytes()).hexdigest(); safe_file=safe_name(src.name); target=self.root/digest[:2]/f'{digest}_{safe_file}'; target.parent.mkdir(parents=True,exist_ok=True)
  if not target.exists(): shutil.copy2(src,target)
  date=application_date or datetime.now().strftime('%Y-%m-%d'); nas=PROJECTS_DIR/safe_name(project)/'nas_archive'/date[:7]/date/safe_name(supplier); nas.mkdir(parents=True,exist_ok=True); shutil.copy2(target,nas/safe_file)
  return {'sha256':digest,'vault_path':target.as_posix(),'nas_path':(nas/safe_file).as_posix(),'source_files':[target.as_posix()]}
