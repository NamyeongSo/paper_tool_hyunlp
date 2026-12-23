"""Exercise Folio in headless Chromium with an offline terminal and temp paper."""
import os
import json
from pathlib import Path
import subprocess

from test_codex_terminal import BridgeTests

fixture = BridgeTests()
try:
    fixture.setUp()
    fixture.mock_pty()
    fixture.running = True
    # When available, exercise PDF.js with a real, entirely synthetic PDF.
    try:
        from reportlab.pdfgen.canvas import Canvas
    except ImportError:
        pass
    else:
        base = fixture.workspace.state / 'projects' / fixture.project
        (base / 'pdf').mkdir(parents=True)
        version = 'a' * 32
        doc = Canvas(str(base / 'pdf' / (version + '.pdf')))
        for page in range(1, 4):
            doc.drawString(80, 710, f'Folio test document page {page}')
            doc.showPage()
        doc.save()
        (base / 'latest.json').write_text(json.dumps({'version': version}))
        os.environ['FOLIO_TEST_PDF'] = '1'
    subprocess.run(['node', str(Path(__file__).with_suffix('.cjs')), fixture.url,
                    str(fixture.workspace.project(fixture.project)), os.getenv('FOLIO_ARTIFACTS', '')], check=True)
finally:
    fixture.doCleanups()
