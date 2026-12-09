"""Layout contracts supplement real Chromium measurements, not replace them."""
from html.parser import HTMLParser
from pathlib import Path
import unittest


class ConsolidatedUiContractTests(unittest.TestCase):
    def test_history_filters_have_original_two_groups_and_valid_decisions(self):
        class Controls(HTMLParser):
            def __init__(self):
                super().__init__()
                self.row = None
                self.div_depth = 0
                self.row_depth = 0
                self.groups = {}
                self.options = []
                self.secondary_ids = set()
                self.in_decision = False

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == 'div':
                    self.div_depth += 1
                    classes = attrs.get('class', '').split()
                    if 'history-filter-row' in classes:
                        self.row = next(name for name in classes if name in {
                            'history-filter-primary', 'history-filter-secondary'
                        })
                        self.row_depth = self.div_depth
                        self.groups[self.row] = []
                if self.row and 'data-history' in attrs:
                    self.groups[self.row].append(attrs['data-history'])
                if self.row == 'history-filter-secondary':
                    if 'id' in attrs:
                        self.secondary_ids.add(attrs['id'])
                    if tag == 'select':
                        self.in_decision = attrs.get('data-history') == 'status'
                    if tag == 'option' and self.in_decision:
                        self.options.append(attrs.get('value'))

            def handle_endtag(self, tag):
                if tag == 'select':
                    self.in_decision = False
                if tag == 'div':
                    if self.row and self.div_depth == self.row_depth:
                        self.row = None
                    self.div_depth -= 1

        html = Path(__file__).with_name('index.html').read_text(encoding='utf-8')
        parser = Controls()
        parser.feed(html)
        self.assertEqual(parser.groups, {
            'history-filter-primary': ['search','code','supplier','cpv','framework','contract','manager'],
            'history-filter-secondary': ['remarks','officer','from','to','status'],
        })
        self.assertTrue({'historyReviewOfficerSearch','historyReviewOfficerOptions','historyReset'} <= parser.secondary_ids)
        self.assertEqual(parser.options, ['','pending','active','unsuccessful'])
        self.assertIn('id="historyReset" class="pqm-filter-reset"', html)

    def test_dynamic_officers_and_existing_personal_group_only(self):
        root=Path(__file__).parent;js=(root/'app.js').read_text(encoding='utf-8')
        self.assertNotIn('officerKpiItems',js)
        self.assertNotIn('data-officer-kpi',js)
        css=(root/'ui_improvements.css').read_text(encoding='utf-8')
        self.assertIn('#workQueueView .qualification-summary-officer{flex:0 0 auto;',css)
        self.assertNotIn('#workQueueView .qualification-summary-officer{height:',css)
        self.assertIn('#historyFilters .history-filter-secondary{grid-template-columns:minmax(220px,1fr) auto auto auto auto}',css)
