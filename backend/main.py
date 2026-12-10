"""Single-participant local experiment server. Run via start-mac.command."""
import asyncio
import csv
import io
import json
import math
import os
import re
import threading
import time
import zipfile
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
# 既定の保存先はプロジェクト直下の data/ (gaze・basic・checktest・stroke・questionnaire・video を
# すべてここに集約する。main/app/ の特徴量抽出コードが読む data/<被験者>/ と同じ場所)。
# 環境変数で上書きすれば、動作確認モード(.demo-data/backend 等)のように別の場所にも保存できる。
DATA_DIR = Path(os.environ.get('YAMANA_DATA_DIR', str(BASE_DIR.parent / 'data'))).resolve()
WEB_DATA_DIR = Path(os.environ.get('YAMANA_WEB_DATA_DIR', str(BASE_DIR.parent / 'data'))).resolve()
DEMO_MODE = os.environ.get('YAMANA_DEMO', '0') == '1'
SDK_ERROR = None
try:
    import tobii_research as tr
except (ImportError, OSError) as exc:
    tr = None
    SDK_ERROR = str(exc)

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=['http://localhost:3000', 'http://127.0.0.1:3000'], allow_methods=['*'], allow_headers=['*'])
et = None
gaze_data_list = []
is_recording = False
current = None
last_valid_gaze = 0.0
warning_latched = False
recording_started = 0.0
lock = threading.RLock()
# 瞳孔径(left_pupil, right_pupil)はミリメートル、有効フラグ(*_valid)はTobiiが報告する検出可否。
# 解析側(main/app/features_as_old.py)はこれらの列が無い古い記録も読めるよう、無ければNaN扱いにする。
FIELDS = ['timestamp', 'left_x', 'left_y', 'right_x', 'right_y',
          'left_pupil', 'left_pupil_valid', 'right_pupil', 'right_pupil_valid']

# 被験者IDは半角英数字16文字まで。
ID_PATTERN = r'^[A-Za-z0-9]{1,16}$'

class DataRequest(BaseModel):
    userNumber: str = Field(pattern=ID_PATTERN)
    qNumber: int = Field(ge=0, le=10)

class InitRequest(DataRequest):
    # 本番問題の出題順での何問目か(練習問題はNone)。モニタリング動画で問題画面の表示を再現するために保存する。
    position: int | None = Field(default=None, ge=1, le=10)

class UserRequest(BaseModel):
    number: str = Field(pattern=ID_PATTERN)
    # ブラウザごとに固有の識別子。同じ端末が同じIDを続けて使うのか、別の端末が使おうとしているのかを区別する。
    client: str = Field(default='', pattern=r'^[A-Za-z0-9-]{0,64}$')

class CheckRequest(BaseModel):
    userNumber: str = Field(pattern=ID_PATTERN)
    stage: str = Field(pattern=r'^(6-2)$')
    data: list[int]

# 保存済みデータ一覧画面が扱う種類のデータ。(base directory, サブフォルダ名, 拡張子)
# delete_records()はここに挙げた種類すべてを削除するため、関連ファイルを追加したら必ずここにも加えること
# (加えないと、一覧からの削除操作でファイルが消えずに残ってしまう)。
KIND_DIRS = {
    'gaze': (DATA_DIR, 'gaze', '.csv'),
    'stroke': (WEB_DATA_DIR, 'stroke', '.json'),
    'questionnaire': (WEB_DATA_DIR, 'questionnaire', '.json'),
    'video': (WEB_DATA_DIR, 'video', '.mp4'),
    'screenshot': (WEB_DATA_DIR, 'screenshot', '.jpg'),
}
class RecordPair(BaseModel):
    userNumber: str = Field(pattern=ID_PATTERN)
    qNumber: str = Field(pattern=r'^(10|[0-9])$')

class RecordsRequest(BaseModel):
    items: list[RecordPair]


def basic_path_for(pair: RecordPair) -> Path:
    return DATA_DIR / pair.userNumber / 'basic' / f'Q{pair.qNumber}.json'


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(content, encoding='utf-8')
    temporary.replace(path)


def discover():
    global et, SDK_ERROR
    if DEMO_MODE or tr is None:
        return None
    if et is None:
        try:
            trackers = tr.find_all_eyetrackers()
            et = trackers[0] if trackers else None
        except Exception as exc:
            SDK_ERROR = str(exc)
    return et


def gaze_callback(data):
    global last_valid_gaze
    with lock:
        if not is_recording:
            return
        left = data['left_gaze_point_on_display_area']
        right = data['right_gaze_point_on_display_area']
        for name, point in [('left', left), ('right', right)]:
            if data.get(name + '_gaze_point_validity', True) and all(math.isfinite(v) for v in point):
                last_valid_gaze = time.monotonic()
        # 瞳孔径はTobiiのSDKがas_dictionary=Trueで返す辞書に含まれる(left/right_pupil_diameter・
        # left/right_pupil_validity)。視線点と同じコールバックから、同じサンプルとして記録する。
        left_pupil = data.get('left_pupil_diameter')
        right_pupil = data.get('right_pupil_diameter')
        row = [
            time.time(), *left, *right,
            left_pupil if data.get('left_pupil_validity', 0) else None,
            int(bool(data.get('left_pupil_validity', 0))),
            right_pupil if data.get('right_pupil_validity', 0) else None,
            int(bool(data.get('right_pupil_validity', 0))),
        ]
        gaze_data_list.append(dict(zip(FIELDS, row)))


def start_gaze_recording():
    global is_recording, gaze_data_list, recording_started, last_valid_gaze, warning_latched
    if not DEMO_MODE and discover() is None:
        raise HTTPException(503, 'Tobiiが見つかりません。接続を確認するか、動作確認モードで起動してください。')
    gaze_data_list = []
    last_valid_gaze = 0.0
    warning_latched = False
    recording_started = time.monotonic()
    is_recording = True
    if not DEMO_MODE:
        try:
            et.subscribe_to(tr.EYETRACKER_GAZE_DATA, gaze_callback, as_dictionary=True)
        except Exception as exc:
            is_recording = False
            raise HTTPException(503, '視線計測を開始できませんでした: ' + str(exc))


def stop_gaze_recording():
    global is_recording
    was_recording = is_recording
    is_recording = False
    if was_recording and et is not None and not DEMO_MODE:
        try:
            et.unsubscribe_from(tr.EYETRACKER_GAZE_DATA, gaze_callback)
        except Exception as exc:
            raise HTTPException(503, '視線計測の停止に失敗しました: ' + str(exc))


def write_gaze(path):
    output = io.StringIO(newline='')
    writer = csv.DictWriter(output, fieldnames=FIELDS)
    writer.writeheader()
    writer.writerows(gaze_data_list)
    atomic_write(path, output.getvalue())


def read_data(path):
    if not path.is_file():
        raise HTTPException(404, '記録データが見つかりません。先に該当する問題を終了してください。')
    return json.loads(path.read_text(encoding='utf-8'))


@app.get('/')
def root():
    return {'status': 'ok', 'demo': DEMO_MODE}


@app.get('/api/eyetracker')
def eyetracker_info():
    tracker = discover()
    return {'connected': tracker is not None, 'demo': DEMO_MODE,
            'recording': is_recording, 'sdk_available': tr is not None,
            'message': '動作確認モード：視線は記録しません。' if DEMO_MODE else ('Tobii接続済み' if tracker else 'Tobii未接続（SDK・機器接続を確認してください）'),
            'model': tracker.model if tracker else None}


# 現在サーバーにアクセスして使用中の被験者ID。{ID: (ブラウザ識別子, 最後に確認した時刻)}
# 画面から定期的に送られる生存通知(heartbeat)が一定時間途絶えたIDは、使用中とみなさない。
SESSION_TTL_SECONDS = 30
active_sessions = {}


def active_owner(subject_id):
    entry = active_sessions.get(subject_id)
    if entry is None:
        return None
    client, seen = entry
    if time.monotonic() - seen > SESSION_TTL_SECONDS:
        del active_sessions[subject_id]
        return None
    return client


def claim_session(subject_id, client):
    """使用中の別のブラウザがいなければ、このIDをclientが使用中として記録する。"""
    with lock:
        owner = active_owner(subject_id)
        if owner is not None and owner != client:
            raise HTTPException(409, 'このIDはすでに使用されています')
        active_sessions[subject_id] = (client, time.monotonic())


@app.post('/api/mkdir')
def mkdir(request: UserRequest):
    # 保存済みデータ一覧にあるID、または他のユーザーが現在使用中のIDだけを拒否する。
    if any(record['userNumber'] == request.number for record in collect_records()):
        raise HTTPException(409, 'このIDはすでに使用されています')
    claim_session(request.number, request.client)
    for base, kinds in [(DATA_DIR, ['gaze', 'basic', 'checktest']), (WEB_DATA_DIR, ['stroke', 'questionnaire', 'video'])]:
        for kind in kinds:
            (base / request.number / kind).mkdir(parents=True, exist_ok=True)
    return {'status': 'ok'}


@app.post('/api/session/heartbeat')
def session_heartbeat(request: UserRequest):
    claim_session(request.number, request.client)
    return {'status': 'ok'}


@app.post('/api/checktestdata')
def checktest(request: CheckRequest):
    path = DATA_DIR / str(request.userNumber) / 'checktest' / (request.stage + '.json')
    atomic_write(path, json.dumps({'data': request.data, 'time': int(time.time()*1000)}, ensure_ascii=False))
    return {'status': 'saved'}


@app.post('/api/start')
@app.post('/api/subscribe')
def start_recording():
    with lock:
        if current is not None or is_recording:
            raise HTTPException(409, 'すでに計測中です。先に現在の計測を終了してください。')
        start_gaze_recording()
    return {'status': 'started', 'demo': DEMO_MODE}


@app.post('/api/stop')
@app.post('/api/unsubscribe')
def stop_recording():
    with lock:
        if current is not None:
            raise HTTPException(409, '問題画面から計測を終了してください。')
        stop_gaze_recording()
        path = DATA_DIR.parent / 'data' / ('gaze_' + str(time.time_ns()) + '.csv')
        write_gaze(path)
    return {'status': 'stopped', 'count': len(gaze_data_list), 'demo': DEMO_MODE}


@app.post('/api/init')
def init_experiment(request: InitRequest):
    global current
    with lock:
        if current is not None or is_recording:
            raise HTTPException(409, 'すでに計測中です。現在の問題を終了するか、サーバーを再起動してください。')
        start_gaze_recording()
        current = {'userNumber': request.userNumber, 'qNumber': request.qNumber,
                   'start': int(time.time()*1000), 'demo': DEMO_MODE}
        if request.position is not None:
            current['position'] = request.position
    return {'status': 'started', **current}


@app.post('/api/end')
def end_experiment():
    global current
    with lock:
        if current is None:
            raise HTTPException(409, '計測が開始されていません。')
        stop_gaze_recording()
        basic = {**current, 'end': int(time.time()*1000)}
        folder = DATA_DIR / str(current['userNumber'])
        filename = 'Q' + str(current['qNumber'])
        write_gaze(folder / 'gaze' / (filename + '.csv'))
        atomic_write(folder / 'basic' / (filename + '.json'), json.dumps(basic, ensure_ascii=False))
        current = None
    return {'status': 'stopped', 'count': len(gaze_data_list), **basic}


@app.post('/api/basicdata')
def basicdata(request: DataRequest):
    return read_data(DATA_DIR / str(request.userNumber) / 'basic' / f'Q{request.qNumber}.json')


@app.post('/api/strokedata')
def strokedata(request: DataRequest):
    return read_data(WEB_DATA_DIR / str(request.userNumber) / 'stroke' / f'Q{request.qNumber}.json')


@app.post('/api/gazedata')
def gazedata(request: DataRequest):
    path = DATA_DIR / str(request.userNumber) / 'gaze' / f'Q{request.qNumber}.csv'
    if not path.is_file():
        raise HTTPException(404, '記録データが見つかりません。先に該当する問題を終了してください。')

    def parse(value):
        try:
            number = float(value)
            return number if math.isfinite(number) else None
        except (TypeError, ValueError):
            return None

    rows = []
    with path.open('r', newline='', encoding='utf-8') as file:
        for row in csv.DictReader(file):
            rows.append({
                'timestamp': parse(row.get('timestamp')),
                'left_x': parse(row.get('left_x')),
                'left_y': parse(row.get('left_y')),
                'right_x': parse(row.get('right_x')),
                'right_y': parse(row.get('right_y')),
            })
    return rows


@app.get('/api/export')
def export_data(userNumber: str):
    if not re.fullmatch(ID_PATTERN, userNumber):
        raise HTTPException(400, '被験者IDを確認してください。')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
        for base, kinds in [(DATA_DIR, ['gaze', 'basic']), (WEB_DATA_DIR, ['stroke', 'questionnaire', 'video', 'screenshot'])]:
            folder = base / str(userNumber)
            for kind in kinds:
                kind_dir = folder / kind
                if not kind_dir.is_dir():
                    continue
                for file in sorted(kind_dir.iterdir()):
                    if file.is_file():
                        zf.write(file, arcname=f'{kind}/{file.name}')
        if not zf.namelist():
            raise HTTPException(404, '記録データが見つかりません。被験者番号を確認してください。')
    buffer.seek(0)
    filename = f'user_{userNumber}_data.zip'
    return StreamingResponse(buffer, media_type='application/zip',
                              headers={'Content-Disposition': f'attachment; filename="{filename}"'})


def collect_records():
    # 被験者ID・問題ごとに、視線運動/筆記データ/アンケート/動画のサイズと更新日時を集約する。
    aggregate = {}
    for kind, (base, folder, ext) in KIND_DIRS.items():
        if not base.is_dir():
            continue
        for user_dir in sorted(base.iterdir(), key=lambda p: p.name):
            if not user_dir.is_dir() or not re.fullmatch(ID_PATTERN, user_dir.name):
                continue
            kind_dir = user_dir / folder
            if not kind_dir.is_dir():
                continue
            for file in kind_dir.iterdir():
                match = re.fullmatch(r'Q(10|[0-9])' + re.escape(ext), file.name)
                if not file.is_file() or not match:
                    continue
                stat = file.stat()
                key = (user_dir.name, match.group(1))
                entry = aggregate.setdefault(key, {
                    'userNumber': user_dir.name, 'qNumber': match.group(1),
                    'size': 0, 'modified': 0, 'hasVideo': False, 'hasData': False,
                })
                entry['size'] += stat.st_size
                entry['modified'] = max(entry['modified'], int(stat.st_mtime * 1000))
                if kind == 'video':
                    entry['hasVideo'] = True
                if kind in ('gaze', 'stroke'):
                    entry['hasData'] = True
    records = [entry for entry in aggregate.values() if entry.pop('hasData')]
    records.sort(key=lambda r: (r['userNumber'], int(r['qNumber'])))
    return records


@app.get('/api/records')
def list_records():
    return collect_records()


@app.post('/api/records/download')
def download_records(request: RecordsRequest):
    if not request.items:
        raise HTTPException(400, 'ダウンロードするデータを選択してください。')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
        for pair in request.items:
            for kind, (base, folder, ext) in KIND_DIRS.items():
                path = base / pair.userNumber / folder / f'Q{pair.qNumber}{ext}'
                if path.is_file():
                    zf.write(path, arcname=f'{pair.userNumber}/{kind}/Q{pair.qNumber}{ext}')
            basic = basic_path_for(pair)
            if basic.is_file():
                zf.write(basic, arcname=f'{pair.userNumber}/basic/Q{pair.qNumber}.json')
        if not zf.namelist():
            raise HTTPException(404, '選択したデータが見つかりません。')
    buffer.seek(0)
    return StreamingResponse(buffer, media_type='application/zip',
                              headers={'Content-Disposition': 'attachment; filename="selected_data.zip"'})


@app.post('/api/records/delete')
def delete_records(request: RecordsRequest):
    if not request.items:
        raise HTTPException(400, '削除するデータを選択してください。')
    deleted = 0
    with lock:
        for pair in request.items:
            for kind, (base, folder, ext) in KIND_DIRS.items():
                path = base / pair.userNumber / folder / f'Q{pair.qNumber}{ext}'
                if path.is_file():
                    path.unlink()
                    deleted += 1
            basic = basic_path_for(pair)
            if basic.is_file():
                basic.unlink()
    return {'status': 'deleted', 'count': deleted}


@app.get('/stream')
async def stream():
    async def events():
        global warning_latched
        while True:
            valid = DEMO_MODE or (is_recording and time.monotonic() - last_valid_gaze < 2)
            if is_recording and not valid and time.monotonic() - recording_started > 3:
                warning_latched = True
            yield 'data: ' + json.dumps({'state': valid, 'stream_flg': warning_latched, 'demo': DEMO_MODE}) + '\n\n'
            await asyncio.sleep(1)
    return StreamingResponse(events(), media_type='text/event-stream', headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


@app.post('/api/stopstream')
def stopstream():
    global warning_latched
    warning_latched = False
    return {'status': 'ok'}
