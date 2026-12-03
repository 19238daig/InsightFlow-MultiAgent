"""Export public contracts without including local credentials or datasets."""
import json
import sys
import shutil
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.config import Settings

if __name__ == '__main__':
    runtime = (ROOT / '.runtime').resolve()
    runtime.mkdir(exist_ok=True)
    directory = runtime / ('openapi-export-' + uuid4().hex)
    directory.mkdir()
    try:
        # Importing the ASGI entry point constructs a Store. Bind that first
        # Store to the contract workspace as well, before importing the app.
        with patch('src.storage.get_settings', return_value=Settings(workspace=directory, _env_file=None)):
            from src.api import app
            schema = app.openapi()
        (ROOT / 'frontend/openapi.json').write_text(json.dumps(schema, ensure_ascii=False, indent=2), encoding='utf-8')
    finally:
        if directory.resolve().parent == runtime:
            shutil.rmtree(directory)
    print('Exported frontend/openapi.json; no local configuration included.')
