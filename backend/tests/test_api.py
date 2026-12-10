import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from fastapi.testclient import TestClient

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data = Path(self.temp.name)
        os.environ['YAMANA_DEMO'] = '1'
        os.environ['YAMANA_DATA_DIR'] = str(self.data / 'backend')
        os.environ['YAMANA_WEB_DATA_DIR'] = str(self.data / 'web')
        spec = importlib.util.spec_from_file_location('server_under_test', Path(__file__).resolve().parents[1] / 'main.py')
        self.server = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.server)
        self.client = TestClient(self.server.app)

    def tearDown(self):
        self.client.close()
        self.temp.cleanup()

    def test_full_demo_session_and_readback(self):
        identity = {'userNumber': 'ab983201', 'qNumber': 1}
        self.assertEqual(self.client.post('/api/mkdir', json={'number': identity['userNumber']}).status_code, 200)
        response = self.client.post('/api/init', json={**identity, 'position': 3})
        self.assertTrue(response.json()['demo'])
        self.assertEqual(self.client.post('/api/init', json=identity).status_code, 409)
        self.assertEqual(self.client.post('/api/stop').status_code, 409)
        result = self.client.post('/api/end').json()
        self.assertGreaterEqual(result['end'], result['start'])
        self.assertEqual(result['count'], 0)
        basic = self.client.post('/api/basicdata', json=identity).json()
        self.assertTrue(basic['demo'])
        self.assertEqual(basic['position'], 3)
        gaze = self.data / 'backend/ab983201/gaze/Q1.csv'
        self.assertEqual(len(gaze.read_text().splitlines()), 1)
        stroke = self.data / 'web/ab983201/stroke/Q1.json'
        stroke.write_text('[{"pressure": 0.5}]')
        self.assertEqual(self.client.post('/api/strokedata', json=identity).json(), [{'pressure': 0.5}])
        self.assertEqual(self.client.post('/api/end').status_code, 409)

    def test_mkdir_only_rejects_ids_with_saved_records_or_active_other_users(self):
        # フォルダがあるだけ(保存済みデータ一覧に載らない)のIDは使える
        (self.data / 'web/olddir/questionnaire').mkdir(parents=True)
        self.assertEqual(self.client.post('/api/mkdir', json={'number': 'olddir', 'client': 'a'}).status_code, 200)

        # 保存済みデータ一覧にあるIDは使えない
        stroke = self.data / 'web/saved1/stroke'
        stroke.mkdir(parents=True)
        (stroke / 'Q1.json').write_text('[]')
        response = self.client.post('/api/mkdir', json={'number': 'saved1', 'client': 'a'})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['detail'], 'このIDはすでに使用されています')

        # 他のユーザーが使用中のIDは使えない。同じブラウザなら再入力できる
        self.assertEqual(self.client.post('/api/mkdir', json={'number': 'live1', 'client': 'a'}).status_code, 200)
        self.assertEqual(self.client.post('/api/mkdir', json={'number': 'live1', 'client': 'a'}).status_code, 200)
        self.assertEqual(self.client.post('/api/mkdir', json={'number': 'live1', 'client': 'b'}).status_code, 409)
        self.assertEqual(self.client.post('/api/session/heartbeat', json={'number': 'live1', 'client': 'b'}).status_code, 409)

        # 通知が途絶えたIDは使用中ではなくなる
        client, seen = self.server.active_sessions['live1']
        self.server.active_sessions['live1'] = (client, seen - self.server.SESSION_TTL_SECONDS - 1)
        self.assertEqual(self.client.post('/api/mkdir', json={'number': 'live1', 'client': 'b'}).status_code, 200)

        self.assertEqual(self.client.post('/api/mkdir', json={'number': 'あいう'}).status_code, 422)

    def test_missing_data_and_validation(self):
        self.assertEqual(self.client.post('/api/basicdata', json={'userNumber': '1', 'qNumber': 1}).status_code, 404)
        self.assertEqual(self.client.post('/api/init', json={'userNumber': 'bad id!', 'qNumber': 1}).status_code, 422)
        self.assertEqual(self.client.post('/api/init', json={'userNumber': 'x' * 17, 'qNumber': 1}).status_code, 422)

    def test_checktest_stages_and_manual_recording(self):
        response = self.client.post('/api/checktestdata', json={'userNumber': '2', 'stage': '6-2', 'data': [1, 2]})
        self.assertEqual(response.status_code, 200)
        self.assertTrue((self.data / 'backend/2/checktest/6-2.json').exists())
        self.assertEqual(self.client.post('/api/checktestdata', json={'userNumber': '2', 'stage': '4-2', 'data': [1]}).status_code, 422)
        self.assertEqual(self.client.post('/api/subscribe').status_code, 200)
        self.assertEqual(self.client.post('/api/unsubscribe').status_code, 200)

    def test_real_mode_does_not_fake_a_tracker(self):
        self.server.DEMO_MODE = False
        self.server.tr = None
        self.assertFalse(self.client.get('/api/eyetracker').json()['connected'])
        self.assertEqual(self.client.post('/api/init', json={'userNumber': '1', 'qNumber': 1}).status_code, 503)
        self.assertIsNone(self.server.current)

    def test_records_group_by_user_and_question_and_hide_questionnaire_only_rows(self):
        stroke_dir = self.data / 'web/3/stroke'
        stroke_dir.mkdir(parents=True)
        (stroke_dir / 'Q1.json').write_text('[]')
        questionnaire_only_dir = self.data / 'web/3/questionnaire'
        questionnaire_only_dir.mkdir(parents=True)
        (questionnaire_only_dir / 'Q2.json').write_text('{}')
        video_dir = self.data / 'web/3/video'
        video_dir.mkdir(parents=True)
        (video_dir / 'Q1.mp4').write_bytes(b'0')

        records = self.client.get('/api/records').json()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]['userNumber'], '3')
        self.assertEqual(records[0]['qNumber'], '1')
        self.assertTrue(records[0]['hasVideo'])

    def test_download_and_delete_bundle_all_kinds_for_a_pair(self):
        for folder, name, content in [
            ('backend/4/gaze', 'Q1.csv', 'timestamp\n'),
            ('backend/4/basic', 'Q1.json', '{}'),
            ('web/4/stroke', 'Q1.json', '[]'),
            ('web/4/questionnaire', 'Q1.json', '{}'),
            ('web/4/video', 'Q1.mp4', '0'),
            ('web/4/screenshot', 'Q1.jpg', '0'),
        ]:
            path = self.data / folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)

        response = self.client.post('/api/records/download', json={'items': [{'userNumber': '4', 'qNumber': '1'}]})
        self.assertEqual(response.status_code, 200)
        import io as _io
        import zipfile as _zipfile
        names = _zipfile.ZipFile(_io.BytesIO(response.content)).namelist()
        self.assertEqual(set(names), {'4/gaze/Q1.csv', '4/basic/Q1.json', '4/stroke/Q1.json', '4/questionnaire/Q1.json', '4/video/Q1.mp4', '4/screenshot/Q1.jpg'})

        deleted = self.client.post('/api/records/delete', json={'items': [{'userNumber': '4', 'qNumber': '1'}]}).json()
        self.assertEqual(deleted['count'], 5)
        self.assertEqual(self.client.get('/api/records').json(), [])
        self.assertFalse((self.data / 'web/4/screenshot/Q1.jpg').exists())

if __name__ == '__main__':
    unittest.main()
