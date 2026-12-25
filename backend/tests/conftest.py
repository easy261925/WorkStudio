import pytest

@pytest.fixture(autouse=True)
def isolate_data(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    from app.core import storage
    roots = {
        'DATA_ROOT': tmp_path / 'data',
        'PROJECTS_DIR': tmp_path / 'data' / 'projects',
        'STAGING_FILE': tmp_path / 'data' / 'staging' / 'pending_review.json',
        'VAULT_DIR': tmp_path / 'data' / 'vault',
    }
    for name, value in roots.items():
        monkeypatch.setattr(storage, name, value)
    import app.core.audit as audit
    import app.core.vault as vault
    import app.routers.ingest as ingest
    import app.routers.staging as staging
    import app.routers.labor as labor
    for module in (audit, vault, ingest, staging, labor):
        for name, value in roots.items():
            if hasattr(module, name):
                monkeypatch.setattr(module, name, value)
    monkeypatch.setattr(staging, 'P', roots['STAGING_FILE'])
    return roots
