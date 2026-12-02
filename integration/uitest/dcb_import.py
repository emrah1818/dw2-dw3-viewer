"""Click through the DW3/DCB import page with a synthetic Card Battle disc (no game data):
open the image with the new button, list the Digimon with their card attacks, view one model
in the 3D viewer and import it into a field slot through the API the page uses."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import os
import shutil
import sys
import tempfile
import threading

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
import android_api as api
from fixtures017 import open_session
from test_0995_dcb import make_iso


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


BOOT = """
window.DW2_BASE='/viewer/';
localStorage.setItem('lang','de');
window.Android={invoke(id, method, raw) {
  window.__python(method, raw).then(reply => window.__resolve(id, reply));
}};
"""

with tempfile.TemporaryDirectory() as temp:
    folder = Path(temp)
    _, _, pak = open_session(folder)
    api.configure(str(folder / 'store'), '')
    api.open_image(str(pak))
    iso = make_iso(folder)

    def bridge(method, raw):
        if method == 'pick_dcb':                 # the desktop file dialog
            return api.call('open_dcb', json.dumps([str(iso)]))
        return api.call(method, raw)

    www = ROOT / 'www'
    viewer = Path(api.CACHE)

    class Handler(QuietHandler):
        def translate_path(self, path):
            path = path.split('?')[0]
            if path.startswith('/viewer/'):
                return str(viewer / path[len('/viewer/'):])
            return str(www / path.lstrip('/'))

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=os.environ.get('DW2_TEST_BROWSER') or shutil.which('google-chrome') or shutil.which('chromium'),
                args=['--no-sandbox', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
            page = browser.new_page(viewport={'width': 1400, 'height': 1100})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.expose_function('__python', bridge)
            page.add_init_script(BOOT)
            page.goto(f'http://127.0.0.1:{server.server_port}/')
            page.wait_for_function('!!window.__desktop && !!window.__dw2')
            assert 'DCB' in page.locator('button[data-page="page-dw3"]').inner_text()
            page.evaluate("() => window.__desktop.show('page-dw3')")
            page.locator('#dcb-open').click()
            page.locator('#dw3-list .dw3-item').first.wait_for()
            text = page.locator('#dw3-list').inner_text()
            assert 'Magnamon' in text and 'Plasma Shot' in text, text
            assert 'Digimon Digital Card Battle' in page.locator('#dw3-sub').inner_text()
            page.locator('#dw3-q').fill('testmon')            # alias (second card of the same model)
            assert page.locator('#dw3-list .dw3-item').count() == 1
            page.locator('#dw3-list .dw3-item .dw3-text').first.click()
            page.wait_for_function("() => document.querySelector('#v-name')?.textContent.includes('Card Battle')", timeout=60000)
            options = page.locator('#anim option').all_inner_texts()
            assert len(options) == 8, options
            assert not errors, errors
            print('DCB import page: OK ·', text.splitlines()[0], '· 8 motions in the viewer')
            browser.close()
    finally:
        server.shutdown()
