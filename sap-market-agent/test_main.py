import copy
import json
from pathlib import Path
import tempfile
import unittest
import subprocess
import sys
import os
from main import archive, canonical_url, changes, metrics, normalize


def sample(day='2026-11-30'):
    return {'checked_at': day + 'T09:00:00+09:00', 'coverage': 'partial', 'jobs': [
        {'url': 'https://m.jobkorea.co.kr/Recruit/GI_Read/123?sc=640',
         'employer': 'Example', 'title': 'SAP ABAP', 'status': 'open',
         'deadline': '2026-12-31', 'evidence': '접수기간 및 즉시지원 확인',
         'required_skills': ['ABAP', 'ABAP'], 'modules': ['FI', 'CO']}]}


class HistoryTests(unittest.TestCase):
    def test_mobile_duplicates_and_frequency(self):
        data = sample()
        other = copy.deepcopy(data['jobs'][0])
        other['url'] = 'https://www.jobkorea.co.kr/Recruit/GI_Read/123'
        data['jobs'].append(other)
        result = normalize(data)
        self.assertEqual(len(result['jobs']), 1)
        self.assertEqual(metrics(result)['required_skills'], {'ABAP': 1})

    def test_past_deadline_excluded(self):
        data = sample()
        data['jobs'][0]['deadline'] = '2026-11-29'
        self.assertEqual(metrics(normalize(data))['open'], 0)

    def test_missing_not_closed(self):
        old = normalize(sample())
        data = sample('2026-12-01')
        data['jobs'] = []
        delta = changes(normalize(data), old)
        self.assertEqual(len(delta['not_seen_today']), 1)
        self.assertEqual(delta['confirmed_closed'], [])

    def test_failed_run_has_no_delta(self):
        data = sample('2026-12-01')
        data.update(coverage='failed', jobs=[])
        self.assertIsNone(changes(normalize(data), normalize(sample())))

    def test_requires_current_status_evidence(self):
        data = sample()
        del data['jobs'][0]['evidence']
        with self.assertRaises(ValueError):
            normalize(data)

    def test_korean_calendar_day(self):
        data = sample()
        data['checked_at'] = '2026-11-29T23:59:00+00:00'
        self.assertEqual(normalize(data)['date'], '2026-11-30')

    def test_repeat_and_changed_same_day_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            data = sample()
            archive(data, directory)
            archive(data, directory)
            self.assertFalse((directory / 'revisions').exists())
            data['jobs'][0]['status'] = 'closed'
            archive(data, directory)
            self.assertEqual(len(list((directory / 'revisions').glob('*.json'))), 1)
            self.assertEqual(json.loads((directory / '2026-11-30.json').read_text(encoding='utf-8'))['metrics']['closed'], 1)

    def test_url_credentials_rejected(self):
        with self.assertRaises(ValueError):
            canonical_url('https://secret@example.com/job')

    def test_independent_processes_keep_identical_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            data = sample()
            data['jobs'][0]['required_skills'] = ['RFC', 'ABAP', 'User-Exit']
            input_path = folder / 'input.json'
            input_path.write_text(json.dumps(data), encoding='utf-8')
            target = folder / 'reports'
            for seed in ('1', '2'):
                subprocess.run([sys.executable, str(Path(__file__).with_name('main.py')),
                                '--input', str(input_path), '--archive-dir', str(target)],
                               env={**os.environ, 'PYTHONHASHSEED': seed}, check=True, capture_output=True)
            self.assertFalse((target / 'revisions').exists())


if __name__ == '__main__':
    unittest.main()
