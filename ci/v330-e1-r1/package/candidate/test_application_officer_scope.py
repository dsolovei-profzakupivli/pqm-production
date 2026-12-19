"""Registry totals include the selected officer. Officer facets retain all other filters."""
from contextlib import nullcontext
import unittest
from unittest.mock import patch
import test_supplier_filter_excel as fixture


class OfficerScopeTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixture.SupplierFilterExcelTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.con=self.fixture.con
        # The delivered runner loads the default reference roster. Isolate these
        # identities and keep both the exact-ID route and the name-only fallback.
        self.con.execute('DELETE FROM authorized_officers')
        self.con.executemany(
            "INSERT INTO authorized_officers(id,full_name,active,created_at,updated_at) VALUES(?,?,?,'fixture','fixture')",
            [(1001,'Олена ЄРЬОМІНА',1), (1002,'Тетяна ФЕДЧЕНКО',0)])
        for i in range(83):
            officer='Олена ЄРЬОМІНА' if i<2 else 'Тетяна ФЕДЧЕНКО' if i<28 else 'Дмитро САВВА'
            code='1531000'+str(i) if i<2 else f'{1000+i:010d}'
            self.fixture.add('k'+str(i),code=code)
            self.con.execute('INSERT INTO application_fields(submission_id,protocol_officer,review_officer) VALUES(?,?,?)',('k'+str(i),officer,'Інша УО розгляду'))
    def stats(self,**query):
        with patch.object(fixture.server,'db',side_effect=lambda:nullcontext(self.con)):
            return fixture.server.application_stats({k:[v] for k,v in query.items()})
    yeriomina = {'officer': 'Олена ЄРЬОМІНА', 'protocol_card_officer_key': 'id:1001', 'applications': 2}
    horbatko = {'officer': 'Тетяна ФЕДЧЕНКО', 'protocol_card_officer_key': 'id:1002', 'applications': 26}
    savva = {'officer': 'Дмитро САВВА', 'protocol_card_officer_key': 'name:дмитро савва', 'applications': 55}

    def test_search_1531_only_two_yeriomina(self):
        result = self.stats(search='1531')
        self.assertEqual(result['applications'], 2)
        self.assertEqual(result['officers'], [self.yeriomina])
        self.assertEqual(result['active_protocol_card_officer_key'], '')

    def test_active_officer_filter_has_only_its_26_rows(self):
        key = self.horbatko['protocol_card_officer_key']
        result = self.stats(protocol_card_officer_key=key, page='2', size='10')
        self.assertEqual(result['applications'], 26)
        self.assertEqual(result['active_protocol_card_officer_key'], key)
        self.assertEqual(result['officers'], [self.savva, self.horbatko, self.yeriomina])
        self.assertEqual(self.stats(officer=self.horbatko['officer']), result)
        self.assertEqual(self.stats(protocol_card_officer_key=key, officer=self.savva['officer']), result)

    def test_empty_and_other_filters_combine(self):
        result = self.stats(search='1531', officer=self.savva['officer'])
        self.assertEqual(result['applications'], 0)
        self.assertEqual(result['officers'], [self.yeriomina])
        self.assertEqual(result['active_protocol_card_officer_key'], self.savva['protocol_card_officer_key'])
        self.assertEqual(self.stats(search='never-exists')['applications'], 0)
        self.assertEqual(self.stats(status='Очікує рішення')['officers'], [])
        self.assertEqual(sum(item['applications'] for item in self.stats()['officers']), 83)
