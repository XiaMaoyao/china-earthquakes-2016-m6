import copy
import datetime as dt
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('updater', Path(__file__).resolve().parents[1] / 'scripts/update_earthquakes.py')
u = importlib.util.module_from_spec(spec)
spec.loader.exec_module(u)


class CatalogUpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.now = dt.datetime(2026, 12, 14, 12, tzinfo=u.CST)
        self.baseline = '2026-12-13T08:00:00+08:00'
        self.domestic = dict(id='CEA-20261214051319', source='中国地震台网官方地震目录', time='2026-12-14T05:13:19+08:00', date='2026-12-14 05:13:19', year=2026, magnitude=5.8, mag_type='M（原站未说明标度）', latitude=35.79, longitude=105.38, depth_km=10, place='甘肃白银市会宁县', url='https://www.ceic.ac.cn/')
        self.regional = dict(self.domestic, id='test-usgs-event', source='USGS ComCat', magnitude=5.4, mag_type='mb', url='https://earthquake.usgs.gov/earthquakes/eventpage/test')
        self.old = {'cea': [self.domestic], 'usgs': [self.regional]}
        self.meta = dict(checked_at=self.baseline, sources={k: dict(updated_at=self.baseline, count=1, status='ok', warning='') for k in self.old})
        html = 'const DATA=' + json.dumps(self.old) + ',LAND={};\nconst UPDATE_META=' + json.dumps(self.meta) + ';\n'
        (self.root / 'index.html').write_text(html, encoding='utf-8')
        u.dump(self.root / 'data/update-status.json', self.meta)

    def tearDown(self):
        self.tmp.cleanup()

    def good_fetch(self, url):
        if 'cea.gov.cn' in url:
            # Empty annual catalog is valid at the beginning of a year.
            return b'var earthList=[];<input id="totalCount" value="0">'
        if 'ceic.ac.cn' in url:
            return json.dumps([dict(id='CC.test', time='2026-12-14 05:13:19', latitude=35.79, longitude=105.38, depth=10, magnitude=5.8, location='甘肃白银市会宁县')], ensure_ascii=False).encode()
        if '/count?' in url:
            return b'1'
        if '/query?' in url:
            milliseconds = dt.datetime.fromisoformat(self.regional['time']).timestamp() * 1000
            return json.dumps(dict(metadata=dict(count=1), features=[dict(id=self.regional['id'], properties=dict(time=milliseconds, mag=self.regional['magnitude'], magType='mb', place=self.regional['place'], url=self.regional['url']), geometry=dict(coordinates=[105.38, 35.79, 10]))])).encode()
        raise AssertionError(url)

    def test_complete_refresh_preserves_source_specific_magnitudes_and_deduplicates(self):
        report = u.refresh(self.root, self.now, self.good_fetch)
        data = u.read_embedded((self.root / 'index.html').read_text(encoding='utf-8'))
        self.assertEqual(report['counts'], {'cea': 1, 'usgs': 1})
        self.assertEqual(data['cea'][0]['magnitude'], 5.8)
        self.assertEqual(data['usgs'][0]['magnitude'], 5.4)
        self.assertFalse(report['errors'])
        self.assertTrue(all(x['updated_at'] == self.now.isoformat() for x in report['sources'].values()))
        self.assertTrue((self.root / 'work/update-raw/manifest.json').exists())

    def test_all_network_failures_keep_existing_data_and_last_success(self):
        def broken(url):
            raise OSError('test network outage')
        report = u.refresh(self.root, self.now, broken)
        data = u.read_embedded((self.root / 'index.html').read_text(encoding='utf-8'))
        self.assertEqual(data, self.old)
        self.assertEqual(report['sources']['usgs']['updated_at'], self.baseline)
        self.assertEqual(report['sources']['cea']['updated_at'], self.baseline)
        self.assertEqual(report['sources']['cea']['status'], 'error')
        self.assertIn('获取失败', report['sources']['cea']['warning'])

    def test_count_mismatch_retains_usgs_while_domestic_updates(self):
        def mismatch(url):
            return b'2' if '/count?' in url else self.good_fetch(url)
        report = u.refresh(self.root, self.now, mismatch)
        data = u.read_embedded((self.root / 'index.html').read_text(encoding='utf-8'))
        self.assertEqual(data['usgs'], self.old['usgs'])
        self.assertEqual(report['sources']['usgs']['updated_at'], self.baseline)
        self.assertEqual(report['sources']['cea']['status'], 'ok')

    def test_partial_domestic_failure_does_not_claim_full_update(self):
        def broken_feed(url):
            if 'ceic.ac.cn' in url:
                return b'not json'
            return self.good_fetch(url)
        report = u.refresh(self.root, self.now, broken_feed)
        self.assertEqual(report['sources']['cea']['status'], 'partial')
        self.assertEqual(report['sources']['cea']['updated_at'], self.baseline)
        self.assertEqual(report['sources']['cea']['annual_checked_at'], self.now.isoformat())
        self.assertEqual(report['sources']['usgs']['status'], 'ok')

    def test_corrupt_location_and_invalid_coordinates_rejected(self):
        with self.assertRaises(ValueError):
            u.decode_json('[{"location":"\ufffd"}]'.encode())
        event = copy.deepcopy(self.regional)
        event['latitude'] = 60
        with self.assertRaises(ValueError):
            u.checked_event(event, self.now, regional=True)

    def test_scientific_revision_and_removal_are_auditable(self):
        revised = dict(self.regional, magnitude=5.5)
        delta = u.differences([self.regional, self.domestic], [revised])
        self.assertEqual(delta['revised'][0]['fields']['magnitude'], {'old': 5.4, 'new': 5.5})
        self.assertEqual(delta['removed'][0]['id'], self.domestic['id'])


if __name__ == '__main__':
    unittest.main()
