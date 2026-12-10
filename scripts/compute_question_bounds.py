"""
問題文画像(Q1〜Q10.png)の余白を検出し、testapp/util/questionImageBounds.json を再生成する。

Q*.png を差し替えた際は、このスクリプトを再実行して境界情報を更新すること。
(境界がずれたままだと、questionImage.tsx のクロップ表示が画像とずれてしまう)
"""
import json
from pathlib import Path
from PIL import Image

BASE_DIR = Path(__file__).resolve().parent.parent
IMG_DIR = BASE_DIR / 'testapp' / 'public' / 'initialData' / 'img'
OUTPUT_PATH = BASE_DIR / 'testapp' / 'util' / 'questionImageBounds.json'

# 白に近い(=余白とみなす)しきい値。アンチエイリアスのグレーは余白として扱う。
WHITE_THRESHOLD = 250
PADDING = 4  # 文字が縁ギリギリにならないよう少し余白を残す


def content_bbox(image: Image.Image):
    gray = image.convert('L')
    width, height = gray.size
    pixels = gray.load()

    min_x, min_y, max_x, max_y = width, height, -1, -1
    for y in range(height):
        for x in range(width):
            if pixels[x, y] < WHITE_THRESHOLD:
                if x < min_x: min_x = x
                if x > max_x: max_x = x
                if y < min_y: min_y = y
                if y > max_y: max_y = y

    if max_x < 0:
        return 0, 0, width, height

    min_x = max(0, min_x - PADDING)
    min_y = max(0, min_y - PADDING)
    max_x = min(width - 1, max_x + PADDING)
    max_y = min(height - 1, max_y + PADDING)
    return min_x, min_y, max_x - min_x + 1, max_y - min_y + 1


def main():
    bounds = {}
    for number in range(1, 11):
        path = IMG_DIR / f'Q{number}.png'
        if not path.is_file():
            continue
        with Image.open(path) as image:
            source_width, source_height = image.size
            x, y, width, height = content_bbox(image)
        bounds[str(number)] = {
            'x': x, 'y': y, 'width': width, 'height': height,
            'sourceWidth': source_width, 'sourceHeight': source_height,
        }
        print(f'Q{number}: source={source_width}x{source_height} crop=({x},{y},{width},{height})')

    OUTPUT_PATH.write_text(json.dumps(bounds, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(f'wrote {OUTPUT_PATH}')


if __name__ == '__main__':
    main()
