"""Publish only browser assets. Personal JSON and server code never become static files."""
from pathlib import Path
import shutil

root = Path(__file__).resolve().parent.parent
out = root / 'public'
if out.exists():
    shutil.rmtree(out)
shutil.copytree(root / 'site', out / 'site')
