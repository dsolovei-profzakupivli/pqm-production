import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sandbox_runtime as sandbox


def assert_sandbox_decoration_scope(testcase):
    """Exercise the static GET handler without opening a socket or a database."""
    import server

    for sandbox_mode in (False, True):
        for path in ("/", "/index.html", "/theme.css"):
            with testcase.subTest(sandbox=sandbox_mode, path=path), (
                patch.dict(os.environ, PQM_SANDBOX="1" if sandbox_mode else "0")
            ), patch.object(server, "SANDBOX_MODE", sandbox_mode), patch.object(
                server, "sandbox_runtime", sandbox, create=True
            ), patch.object(sandbox, "decorate_html", wraps=sandbox.decorate_html) as decorate:
                handler = Mock(path=path)
                server.Handler._do_GET(handler)
                handler.send_response.assert_called_once_with(200)
                body = handler.wfile.write.call_args.args[0]
                sandbox_html = sandbox_mode and path != "/theme.css"
                testcase.assertEqual(decorate.call_count, int(sandbox_html))
                testcase.assertEqual(b'id="pqmSandboxTheme"' in body, sandbox_html)
                testcase.assertEqual(b'data-pqm-environment="sandbox"' in body, sandbox_html)
                if path == "/theme.css":
                    testcase.assertEqual(body, (sandbox.ROOT / "theme.css").read_bytes())
                else:
                    handler.send_header.assert_any_call("Cache-Control", server.pqm_static.NO_STORE)


def luminance(value):
    rgb = [int(value[i:i+2], 16)/255 for i in (1, 3, 5)]
    rgb = [v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in rgb]
    return sum(v*w for v, w in zip(rgb, (.2126, .7152, .0722)))


class Theme(unittest.TestCase):
    def test_detail_surface_contract(self):
        css = (sandbox.ROOT / 'sandbox_theme.css').read_text()
        for selector in ('dialog>form', 'dialog form>header', 'dialog form>footer',
                         '.request-details-body section', '.supplier-profile-section',
                         '.supplier-profile-stats>div', '.module-kpis>article',
                         '.operational-summary', '.operational-workspace>details',
                         '.operational-workspace>section', '.operational-facts>div',
                         '.operational-registry-list:has(table)', '.status-chip',
                         '.supplier-status-count:not(.inactive)', '.supplier-registry-state.registered'):
            self.assertIn(selector, css)
        for fg, bg in (('#edf3fc', '#132840'), ('#b2c3db', '#132840'),
                       ('#8be0b6', '#173e38'), ('#ffdc8a', '#443b26'),
                       ('#ffb1b8', '#492936'), ('#edf3fc', '#203e62')):
            self.assertGreaterEqual((luminance(fg)+.05)/(luminance(bg)+.05), 4.5)
    def test_sandbox_favicon_isolated(self):
        import xml.etree.ElementTree as ET
        import struct
        raw = (sandbox.ROOT / 'index.html').read_bytes()
        for flag in ('0', '1'):
            with patch.dict(os.environ, PQM_SANDBOX=flag):
                html = sandbox.decorate_html(raw).decode()
                self.assertEqual('pqm-q-favicon.svg?v=4' in html, flag == '1')
                self.assertEqual('pqm-q-favicon-16.png?v=4' in html, flag == '1')
                self.assertEqual('pqm-q-favicon-180.png?v=4' in html, flag == '1')
                self.assertEqual('pqm-brand-mark.svg' in html, flag == '1')
                if flag == '0': self.assertIn('pqm-q-favicon-prod-192.png?v=6', html)
        root = ET.parse(sandbox.ROOT / 'assets/pqm-q-favicon.svg').getroot()
        self.assertEqual(root.find('{http://www.w3.org/2000/svg}rect').get('fill'), '#132840')
        self.assertEqual(root.find('{http://www.w3.org/2000/svg}title').text, 'Q — PQM')
        logo = ET.parse(sandbox.ROOT / 'assets/pqm-brand-mark.svg').getroot()
        ns='{http://www.w3.org/2000/svg}'
        self.assertEqual([p.get('fill') for p in logo.findall(ns+'path')], ['#fff', '#fff'])
        q=logo.find(ns+'g')
        self.assertEqual(q.get('fill'), '#63b2ff')
        self.assertEqual(q.find(ns+'path').get('d'),root.find(ns+'path').get('d'))
        self.assertEqual([circle.get('r') for circle in root.findall(ns+'circle')], ['19', '10'])
        self.assertNotIn('filter', ET.tostring(logo,encoding='unicode'))
        for size in (16, 32, 180, 192):
            png = (sandbox.ROOT / 'assets' / f'pqm-q-favicon-{size}.png').read_bytes()
            self.assertEqual(png[:8], b'\x89PNG\r\n\x1a\n')
            self.assertEqual(struct.unpack('>II', png[16:24]), (size, size))
    def test_compact_filters_are_sandbox_scoped_and_keep_actions(self):
        css = (sandbox.ROOT / 'sandbox_theme.css').read_text(encoding='utf-8')
        html = (sandbox.ROOT / 'index.html').read_text(encoding='utf-8')
        self.assertIn('html[data-pqm-environment="sandbox"] :is(.applications-toolbar,.edr-monitoring-toolbar,.frameworks-toolbar,.history-filters)', css)
        self.assertIn('flex-wrap:wrap', css)
        self.assertIn('max-width:calc(100vw - 24px)', css)
        for control in ('edrMonitoringReset', 'edrMonitoringChips', 'clearFiltersBtn', 'historyReset'):
            self.assertIn(f'id="{control}"', html)
    def test_sandbox_only(self):
        raw = (sandbox.ROOT / 'index.html').read_bytes()
        for flag in ('0', '1'):
            with patch.dict(os.environ, PQM_SANDBOX=flag):
                html = sandbox.decorate_html(raw).decode()
                self.assertEqual('id="pqmSandboxTheme"' in html, flag == '1')
                self.assertEqual('data-pqm-environment="sandbox"' in html, flag == '1')
                self.assertEqual('/sandbox_contrast.js?v=1' in html, flag == '1')
                self.assertIn('id="sandboxWarning"', html)
        self.assertNotIn(b'sandbox_theme.css', raw)
        self.assertNotIn(b'id="pqmSandboxTheme"', raw)
        self.assertNotIn(b'id="sandboxWarning"', raw)
        assert_sandbox_decoration_scope(self)
    def test_navbar_brand_is_sandbox_only(self):
        raw = (sandbox.ROOT / 'index.html').read_bytes()
        with patch.dict(os.environ, PQM_SANDBOX='1'):
            html = sandbox.decorate_html(raw).decode()
        with patch.dict(os.environ, PQM_SANDBOX='0'):
            prod_html = sandbox.decorate_html(raw).decode()
        self.assertIn('class="brand sandbox-brand"', html)
        self.assertIn('<img class="sandbox-brand-initials" src="/assets/pqm-brand-mark.svg"', html)
        self.assertIn('class="sandbox-brand-divider"', html)
        self.assertIn('<strong>Професійні закупівлі</strong>', html)
        self.assertIn('<small>Procurement Qualification Manager</small>', html)
        self.assertIn('id="environmentBanner" class="sandbox-brand-accessible"', html)
        self.assertNotIn('<img class="brand-logo"', html)
        self.assertIn('id="sandboxWarning"', html)
        self.assertIn('<nav id="mainNav" aria-label="Основна навігація"></nav>', html)
        self.assertNotIn('sandbox-brand', prod_html)
        self.assertIn('<img class="prod-brand-initials" src="/assets/pqm-brand-mark-prod.svg"', prod_html)
        self.assertIn('id="environmentBanner" class="prod-brand-accessible">PQM</em>', prod_html)
        self.assertIn('<nav id="mainNav" aria-label="Основна навігація"></nav>', prod_html)
    def test_prod_brand_reuses_sandbox_geometry(self):
        import xml.etree.ElementTree as ET
        ns = '{http://www.w3.org/2000/svg}'
        sandbox_logo = ET.parse(sandbox.ROOT / 'assets/pqm-brand-mark.svg').getroot()
        prod_logo = ET.parse(sandbox.ROOT / 'assets/pqm-brand-mark-prod.svg').getroot()
        sandbox_favicon = ET.parse(sandbox.ROOT / 'assets/pqm-q-favicon.svg').getroot()
        prod_favicon = ET.parse(sandbox.ROOT / 'assets/pqm-q-favicon-prod.svg').getroot()
        def geometry(root):
            return [(node.tag, tuple(sorted((key, value) for key, value in node.attrib.items() if key != 'fill')))
                    for node in root.iter()]
        self.assertEqual(geometry(sandbox_logo), geometry(prod_logo))
        self.assertEqual(geometry(sandbox_favicon), geometry(prod_favicon))
        self.assertEqual(prod_logo.find(ns + 'g').get('fill'), sandbox_logo.find(ns + 'g').get('fill'))
        self.assertEqual(prod_favicon.find(ns + 'path').get('d'), sandbox_favicon.find(ns + 'path').get('d'))
        self.assertEqual(prod_favicon.find(ns + 'path').get('fill'), '#63b2ff')
        self.assertEqual(prod_favicon.find(ns + 'rect').get('fill'), '#f5f7f8')
    def test_text_contrast(self):
        for foreground in ('#edf3fc', '#b2c3db', '#86bdff'):
            for background in ('#0b172a', '#132840', '#193451'):
                ratio = (luminance(foreground)+.05)/(luminance(background)+.05)
                self.assertGreaterEqual(ratio, 4.5, (foreground, background, ratio))
    def test_light_surfaces_contrast(self):
        css = (sandbox.ROOT / 'sandbox_theme.css').read_text()
        for selector in ('.multi-filter', '.advanced-filters', '.toolbar-settings', '.table-card>footer', '.paperclip>span'):
            self.assertIn(selector, css)
        for background in ('#f2f5fa', '#e8eff7'):
            self.assertGreaterEqual((luminance(background)+.05)/(luminance('#172b43')+.05), 4.5)


if __name__ == '__main__':
    unittest.main()
