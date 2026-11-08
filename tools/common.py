"""prepare_media.py と build_config.py で共通の、名前の扱い"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from pathlib import Path

ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")

# ドライブで日本語のフォルダ名・ファイル名を使ったときの読み替え
ALIASES = {
    # 決まった役割のフォルダ
    "top動画": "scenes", "トップ動画": "scenes", "動画(top)": "scenes", "scenes": "scenes",
    "曲": "bgm", "音楽": "bgm", "bgm": "bgm",
    # よく使うギャラリー
    "挙式": "ceremony", "結婚式": "ceremony", "新郎": "groom", "新婦": "bride",
    # TOP の動画（サンプルの絵があるもの）
    "式場": "chapel", "チャペル": "chapel", "街": "city", "街並み": "city", "ビーチ": "beach", "海": "beach",
    "観光": "tour", "ドライブ": "drive",
}


def nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", str(s)).strip()


def canon(name: str) -> str:
    """ドライブのフォルダ名・動画の名前 → ページの中で使う名前（半角英小文字）。
    日本語など英数字以外の名前は、名前から計算した短い記号にする（同じ名前なら毎回同じになる）"""
    n = nfkc(name)
    key = n.lower()
    if key in ALIASES:
        return ALIASES[key]
    if ID_RE.match(key):
        return key
    slug = re.sub(r"[\s_]+", "-", key)
    if ID_RE.match(slug):
        return slug
    return "g" + hashlib.sha256(n.encode()).hexdigest()[:8]


def caption_key(gallery: str, filename: str) -> str:
    """キャプションを写真に結びつける鍵。ファイル名そのものは公開しない"""
    stem = unicodedata.normalize("NFC", Path(filename).stem).strip().lower()
    return hashlib.sha256(f"{gallery}/{stem}".encode()).hexdigest()[:12]
