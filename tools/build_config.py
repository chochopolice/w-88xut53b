#!/usr/bin/env python3
"""
Google ドライブの「settings」スプレッドシート（.xlsx）を、ページが読む config.json に変換します。
あわせて index.html の <title> と LINE 用のサムネイル情報（OGP）を書き込みます。

  python tools/build_config.py --settings settings.xlsx --listing listing.json \
      --out dist/config.json --html dist/index.html --url https://<user>.github.io/<repo>/

・設定シートが無くても動きます（その場合は index.html に書いてあるサンプルのまま）。
・書き間違いは止めずに「警告」として出します。Actions の実行結果のまとめにも表示されます。
・キャプションに書いたファイル名は公開しません（鍵に変換して config.json に入れます）。
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import unicodedata
from pathlib import Path

from common import canon, caption_key  # 同じフォルダの common.py

WARN: list[str] = []
LOGIN: dict = {}   # ログイン ID とパスワード（config.json には絶対に入れない）
NOTES: list[str] = []   # 間違いではないお知らせ
GAL_REMAP: dict[str, str] = {}   # 設定シートのフォルダ名 → 実際のドライブのフォルダ（見出しが同じで名前だけ違うとき）
GHA = False

SHEETS = {
    "site": "基本情報", "profile": "プロフィール", "gallery": "ギャラリー", "scene": "TOPシーン",
    "hotspot": "クリック範囲", "caption": "キャプション", "display": "表示設定",
}
BGM_NAMES = {"チャペル": "chapel", "南国": "city", "ビーチ": "beach", "ドライブ": "drive",
             "chapel": "chapel", "city": "city", "beach": "beach", "drive": "drive"}
YES = {"する", "はい", "yes", "true", "○", "〇", "◯", "o", "1", "表示する", "表示", "on"}
NO = {"しない", "いいえ", "no", "false", "×", "x", "0", "表示しない", "非表示", "off"}


def warn(msg: str) -> None:
    WARN.append(msg)
    print(f"::warning::{msg}" if GHA else f"! {msg}")


def norm(v) -> str:
    """セルの値を文字列に。全角英数字は半角に、前後の空白は削る"""
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return unicodedata.normalize("NFKC", str(v)).strip()


def text(v) -> str:
    """文章（あいさつ文など）は全角のまま。前後の空白だけ削る"""
    return "" if v is None else str(v).replace("\r\n", "\n").strip()


def yesno(v, where: str, default=None):
    s = norm(v).lower()
    if not s:
        return default
    if s in YES:
        return True
    if s in NO:
        return False
    warn(f"{where}：「{norm(v)}」は「する／しない」のどちらかにしてください")
    return default


def number(v, where: str, lo: float, hi: float):
    s = norm(v)
    if not s:
        return None
    try:
        n = float(s.rstrip("%")) / (100 if s.endswith("%") else 1)
    except ValueError:
        warn(f"{where}：「{s}」は数字ではありません")
        return None
    if not lo <= n <= hi:
        warn(f"{where}：{s} は {lo}〜{hi} の範囲で入れてください")
        return None
    return n


def rows(wb, key: str):
    """シートの 2 行目以降を返す（1 行目は見出し）。A 列が空の行・# で始まる行（メモ）は飛ばす"""
    if wb is None:
        return []
    name = SHEETS[key]
    ws = next((wb[n] for n in wb.sheetnames if norm(n) == name), None)
    if ws is None:
        return []
    out = []
    for i, r in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        r = list(r) + [None] * 12
        a = norm(r[0])
        if not a or a.startswith("#") or a.startswith("＃"):
            continue
        out.append((i, r))
    return out


def folder_id(v) -> str:
    """設定シートに書かれたフォルダ名・動画の名前 → ページの中の名前（日本語の名前もそのまま書いてよい）"""
    return canon(Path(norm(v)).stem if norm(v).lower().endswith((".mp4", ".mov", ".m4v")) else norm(v))


def gal_id(v) -> str:
    """ギャラリーを指す名前（クリック範囲の行き先・キャプション）。フォルダ名の読み替えも反映する"""
    g = folder_id(v)
    return GAL_REMAP.get(g, g)


VIDEO_EXT = (".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm", ".3gp", ".mts")


def cover_key(gid: str, v, files: list[str] | None, where: str) -> str:
    """ギャラリーの表紙にする写真（ファイル名か、撮影日時順の番号）→ ページが使う鍵。ファイル名そのものは公開しない"""
    which = norm(v)
    if not which:
        return ""
    if which.isdigit():
        return f"#{int(which)}" if int(which) >= 1 else ""
    if files is not None:
        want = unicodedata.normalize("NFC", Path(which).stem).strip().lower()
        hit = [f for f in files if unicodedata.normalize("NFC", Path(f).stem).strip().lower() == want]
        if not hit:
            warn(f"{where}：「{which}」がフォルダの中に見つかりません（最初の写真を表紙にします）")
            return ""
        if all(Path(f).suffix.lower() in VIDEO_EXT for f in hit):
            warn(f"{where}：「{which}」は動画です。表紙には写真を指定してください（最初の写真を表紙にします）")
            return ""
    return caption_key(gid, which)


def build(settings: Path | None, drive: dict) -> dict:
    """drive = {"galleries": {名前: ドライブでのフォルダ名}, "scenes": {名前: 動画のファイル名}}（一覧が無ければ空）"""
    cfg: dict = {}
    wb = None
    if settings:
        from openpyxl import load_workbook
        wb = load_workbook(settings, data_only=True, read_only=True)
    elif not drive["galleries"] and not drive["scenes"]:
        return cfg
    dg, ds = drive["galleries"], drive["scenes"]

    # ---- 基本情報
    site, greeting = {}, []
    keys = {"新郎の名前": "groom", "新婦の名前": "bride", "挙式の日付": "date", "日付": "date", "場所": "place",
            "ページのタイトル": "title", "タイトル": "title", "説明文": "description"}
    for i, r in rows(wb, "site"):
        k = norm(r[0])
        if k.startswith("あいさつ"):
            greeting += [l.strip() for l in text(r[1]).split("\n") if l.strip()]
        elif k in ("ログインID", "ログインid", "ID"):
            LOGIN["id"] = norm(r[1])
        elif k in ("パスワード", "ログインパスワード", "PW"):
            LOGIN["pw"] = "" if r[1] is None else str(r[1]).strip()
        elif k in keys:
            if text(r[1]):
                site[keys[k]] = text(r[1])
        else:
            warn(f"基本情報 {i} 行目：「{k}」という項目は使いません")
    if greeting:
        site["greeting"] = greeting
    cfg["site"] = site

    # ---- プロフィール（B 列＝新郎、C 列＝新婦）
    prof = {"groom": {"details": []}, "bride": {"details": []}}
    fixed = {"名前(英語)": "nameEn", "名前(日本語)": "nameJa", "メッセージ": "message"}
    for i, r in rows(wb, "profile"):
        k = norm(r[0])
        for col, pid in ((1, "groom"), (2, "bride")):
            v = text(r[col])
            if not v:
                continue
            if k in fixed:
                prof[pid][fixed[k]] = v
            else:
                prof[pid]["details"].append([text(r[0]), v])
    cfg["profiles"] = prof

    # ---- ギャラリー
    gals, seen, missing = [], set(), []
    # 設定シートのフォルダ名がドライブに無く、見出し（英語・日本語）と同じ名前のフォルダがドライブにあれば、それを使う
    # 例：シートは「新婚旅行／Honeymoon」、ドライブのフォルダは「honeymoon」
    sheet_ids = {folder_id(r[0]) for _, r in rows(wb, "gallery") if norm(r[0])}
    for i, r in rows(wb, "gallery"):
        gid = folder_id(r[0])
        if not norm(r[0]) or not dg or gid in dg:
            continue
        for label in (r[1], r[2]):
            cand = folder_id(label) if norm(label) else ""
            if cand and cand in dg and cand not in sheet_ids and cand not in GAL_REMAP.values():
                GAL_REMAP[gid] = cand
                NOTES.append(f"ギャラリー {i} 行目：フォルダ「{norm(r[0])}」がドライブに無いため、見出しと同じ名前のフォルダ「{dg[cand]}」を使いました")
                break
    for i, r in rows(wb, "gallery"):
        gid = gal_id(r[0])
        if gid in seen:
            warn(f"ギャラリー {i} 行目：「{gid}」が 2 回出てきます（2 回目は無視します）")
            continue
        seen.add(gid)
        g = {"id": gid, "en": text(r[1]) or gid, "ja": text(r[2]), "group": text(r[3]) or "Gallery", "lead": text(r[4])}
        cover = cover_key(gid, r[5], drive.get("files", {}).get(gid), f"ギャラリー {i} 行目「表紙の写真」")
        if cover:
            g["cover"] = cover
        gals.append(g)
        if dg and gid not in dg:
            missing.append(norm(r[0]))
    if missing:
        NOTES.append(f"まだドライブに無いフォルダ（写真を入れるまではサンプル表示）：{'、'.join(missing)}")
    # ドライブにあって設定シートに無いフォルダも、フォルダ名を見出しにして表示する
    auto = [n for gid, n in sorted(dg.items(), key=lambda x: x[1]) if gid not in seen]
    for gid, n in sorted(dg.items(), key=lambda x: x[1]):
        if gid in seen:
            continue
        seen.add(gid)
        fixed_g = {"groom": ("Groom", "新郎の写真", "Profile"), "bride": ("Bride", "新婦の写真", "Profile"), "ceremony": ("Ceremony", "挙式", "The Wedding")}
        en, ja, grp = fixed_g.get(gid, (n, "", "Gallery"))
        gals.append({"id": gid, "en": en, "ja": ja, "group": grp, "lead": ""})
    if auto and wb is not None:
        NOTES.append(f"設定シートに無いフォルダを、フォルダ名のまま表示しています：{'、'.join(auto)}")
    cfg["galleries"] = gals
    known = seen | {"groom", "bride"}

    # ---- TOP シーン
    scenes = []
    for i, r in rows(wb, "scene"):
        sid = folder_id(r[0])
        if any(x["id"] == sid for x in scenes):
            warn(f"TOPシーン {i} 行目：「{norm(r[0])}」が 2 回出てきます（2 回目は無視します）")
            continue
        if ds and sid not in ds:
            NOTES.append(f"TOP の動画「{norm(r[0])}」はまだドライブにありません（サンプルの絵を表示します）")
        bgm_raw = norm(r[3])
        bgm = None if bgm_raw in ("", "なし") else BGM_NAMES.get(bgm_raw) or canon(bgm_raw)
        scenes.append({"id": sid, "en": text(r[1]) or sid, "ja": text(r[2]), "bgm": bgm,
                       "petals": bool(yesno(r[4], f"TOPシーン {i} 行目の花びら", False)),
                       "start": bool(yesno(r[5], f"TOPシーン {i} 行目の最初に表示", False))})
    if sum(s["start"] for s in scenes) > 1:
        warn("TOPシーン：「最初に表示」が複数あります（いちばん上のものを使います）")
    # ドライブの TOP 動画フォルダにあって設定シートに無い動画も、TOP に並べる
    for sid, n in sorted(ds.items(), key=lambda x: x[1]):
        if not any(x["id"] == sid for x in scenes):
            scenes.append({"id": sid, "en": Path(n).stem, "ja": "", "bgm": None, "petals": False, "start": False})
    if not scenes:  # TOP の動画がまだ 1 本も無いときは、式場のサンプルを出す
        scenes = [{"id": "chapel", "en": "The Chapel", "ja": "挙式会場", "bgm": "chapel", "petals": True, "start": True}]
    # クリック範囲を 1 つも書いていないときは、式場の動画に新郎・新婦・挙式の範囲を置いておく
    default_hots = [] if not any(x["id"] == "chapel" for x in scenes) else [
            {"scene": "chapel", "label": "Groom", "ja": "新郎", "go": "groom", "x": .425, "y": .53, "w": .062, "h": .38, "auto": "groom"},
            {"scene": "chapel", "label": "Bride", "ja": "新婦", "go": "bride", "x": .5, "y": .53, "w": .098, "h": .38, "auto": "bride"},
            {"scene": "chapel", "label": "Ceremony", "ja": "挙式の写真", "go": "ceremony", "x": .27, "y": .02, "w": .46, "h": .8}]
    cfg["scenes"] = scenes
    sids = {s["id"] for s in scenes}

    # ---- クリック範囲
    hots = []
    for i, r in rows(wb, "hotspot"):
        where = f"クリック範囲 {i} 行目"
        sid = folder_id(r[0])
        if sid not in sids:
            warn(f"{where}：「{norm(r[0])}」は TOPシーン にありません")
            continue
        go = gal_id(r[3]) if norm(r[3]) else ""
        if not go:
            warn(f"{where}：「開くページ」が空です")
            continue
        if go not in known:
            warn(f"{where}：開くページ「{norm(r[3])}」というフォルダがありません")
        box = [number(r[k], f"{where}の {n}", 0, 1) for k, n in ((4, "x"), (5, "y"), (6, "幅"), (7, "高さ"))]
        if None in box:
            warn(f"{where}：x・y・幅・高さ がそろっていないので、この行は使いません（?edit で測った値を貼ってください）")
            continue
        auto_raw = norm(r[8]).lower()
        auto = {"新郎": "groom", "groom": "groom", "新婦": "bride", "bride": "bride"}.get(auto_raw)
        if auto_raw and not auto:
            warn(f"{where}：AIで追いかける は「新郎」「新婦」か空欄にしてください")
        hots.append({"scene": sid, "label": text(r[1]) or go, "ja": text(r[2]), "go": go,
                     "x": box[0], "y": box[1], "w": box[2], "h": box[3], **({"auto": auto} if auto else {})})
    cfg["hotspots"] = hots or default_hots

    # ---- キャプション（ファイル名か、撮影日時順の番号）
    caps: dict[str, dict[str, str]] = {}
    for i, r in rows(wb, "caption"):
        gid = gal_id(r[0])
        which, cap = norm(r[1]), text(r[2])
        if not which or not cap:
            continue
        key = f"#{int(which)}" if which.isdigit() else caption_key(gid, which)
        caps.setdefault(gid, {})[key] = cap
    cfg["captions"] = caps

    # ---- 表示設定
    disp = {}
    for i, r in rows(wb, "display"):
        k, v, where = norm(r[0]), r[1], f"表示設定「{norm(r[0])}」"
        if k == "カーソル":
            m = {"羽ペン": "feather", "通常": "default"}.get(norm(v))
            if m:
                disp["cursor"] = m
            elif norm(v):
                warn(f"{where}：「羽ペン」か「通常」にしてください")
        elif k == "羽ペンの大きさ":
            n = number(v, where, 20, 120)
            if n:
                disp["featherSize"] = int(n)
        elif k == "クリックできる場所の目印":
            m = {"表示しない": "none", "小さく": "small", "通常": "normal"}.get(norm(v))
            if m:
                disp["pins"] = m
            elif norm(v):
                warn(f"{where}：「表示しない」「小さく」「通常」のどれかにしてください")
        elif k == "BGMボタン":
            b = yesno(v, where)
            if b is not None:
                disp["bgmShow"] = b
        elif k == "BGMの音量":
            n = number(v, where, 0, 100)
            if n is not None:
                disp["volume"] = round(n / 100 if n > 1 else n, 3)
        elif k == "ビーチで波の音を重ねる":
            b = yesno(v, where)
            if b is not None:
                disp["waves"] = b
        elif k == "LINEのサムネイル写真":
            b = yesno(v, where)
            if b is not None:
                LOGIN["ogp"] = b
    cfg["display"] = disp
    return cfg


def drive_contents(listing: Path | None) -> dict:
    """ドライブの一覧から、写真のフォルダと TOP の動画を読み取る"""
    out = {"galleries": {}, "scenes": {}, "files": {}}
    if not listing or not listing.exists():
        return out
    for e in json.loads(listing.read_text("utf-8")):
        parts = e.get("Path", "").split("/")
        if len(parts) != 2 or any(p.startswith(".") for p in parts):
            continue
        role = canon(parts[0])
        if role == "scenes":
            if Path(parts[1]).suffix.lower() in (".mp4", ".mov", ".m4v", ".webm"):
                out["scenes"][canon(Path(parts[1]).stem)] = parts[1]
        elif role != "bgm":
            out["galleries"].setdefault(role, parts[0])
            out["files"].setdefault(role, []).append(parts[1])
    return out


def auth_module(cfg: dict, site_secret: str) -> tuple[str, str]:
    """ログインの関所（functions/_middleware.js）が読む認証情報と、写真を置く合言葉を作る。
    パスワードそのものは書かず、塩を混ぜたハッシュだけを書く。site_secret（ドライブのフォルダ ID）は公開されない値"""
    lid, pw = LOGIN.get("id", ""), LOGIN.get("pw", "")
    locked = not (lid and pw)
    if locked:
        warn("ログインIDとパスワードが設定シート（基本情報）にありません。設定するまでページは「準備中」になり、誰も見られません")
    elif len(pw) < 6:
        warn("パスワードが短すぎます（6 文字以上、できれば 8 文字以上にしてください）")
    salt = hashlib.sha256(f"salt|{site_secret}".encode()).hexdigest()[:16]
    h = hashlib.sha256(f"{salt}\n{unicodedata.normalize('NFKC', lid).lower()}\n{pw}".encode()).hexdigest() if not locked else "0" * 64
    session_key = hashlib.sha256(f"session|{h}|{site_secret}".encode()).hexdigest()
    token = hashlib.sha256(f"media|{site_secret}|{h}".encode()).hexdigest()[:32]
    site = cfg.get("site", {})
    groom, bride, place = site.get("groom", ""), site.get("bride", ""), site.get("place", "")
    title = site.get("title") or (f"{groom} & {bride} | Our Wedding in {place}" if groom and bride else "Our Wedding")
    data = {"salt": salt, "hash": h, "sessionKey": session_key, "locked": locked,
            "title": title, "description": site.get("description", ""),
            "heading": f"{groom} & {bride}" if groom and bride else "Our Wedding",
            "monogram": f"{groom[:1]} & {bride[:1]}" if groom and bride else "♡",
            "ogp": LOGIN.get("ogp", True)}
    js = "// 公開のたびに設定シートから作られるファイル。リポジトリには入れない（.gitignore）\nexport default " + json.dumps(data, ensure_ascii=False, indent=1) + ";\n"
    return js, token


def inject(html_path: Path, cfg: dict, url: str | None) -> None:
    s = html_path.read_text("utf-8")
    site = cfg.get("site", {})
    groom, bride, place = site.get("groom"), site.get("bride"), site.get("place")

    def put(pattern: str, value: str | None) -> None:
        nonlocal s
        if not value:
            return
        v = html.escape(value, quote=True)
        s = re.sub(pattern, lambda m: m.group(1) + v + m.group(2), s, count=1)

    title = site.get("title") or (f"{groom} & {bride} | Our Wedding in {place}" if groom and bride and place else None)
    put(r'(<title>)[^<]*(</title>)', title)
    put(r'(<meta property="og:title" content=")[^"]*(")', title)
    put(r'(<meta property="og:site_name" content=")[^"]*(")', f"Our Wedding in {place}" if place else None)
    put(r'(<meta name="description" content=")[^"]*(")', site.get("description"))
    put(r'(<meta property="og:description" content=")[^"]*(")', site.get("description"))
    if url:
        url = url.rstrip("/") + "/"
        put(r'(<meta property="og:url" content=")[^"]*(")', url)
        put(r'(<meta property="og:image" content=")[^"]*(")', url + "media/ogp.jpg")
    html_path.write_text(s, "utf-8")


def main() -> None:
    global GHA
    ap = argparse.ArgumentParser(description="設定スプレッドシートを config.json に変換します")
    ap.add_argument("--settings", help="settings.xlsx（無ければサンプルのまま）")
    ap.add_argument("--listing", help="rclone lsjson の出力（フォルダ名の確認に使う）")
    ap.add_argument("--out", default="config.json")
    ap.add_argument("--html", help="タイトルと OGP を書き込む index.html")
    ap.add_argument("--url", help="公開 URL（OGP 用）")
    ap.add_argument("--gha", action="store_true", help="GitHub Actions の警告形式で出力する")
    ap.add_argument("--summary", help="警告をまとめて書き出すファイル（Markdown）")
    ap.add_argument("--pick", help="ドライブ直下の一覧（rclone lsjson）から設定シートの名前を探して表示するだけ")
    ap.add_argument("--auth-out", help="ログインの認証情報を書き出す先（functions/_auth.js）。指定するとログイン付きで公開")
    ap.add_argument("--token-out", help="写真を置く合言葉を書き出す先（ログに出さないためファイルで渡す）")
    a = ap.parse_args()
    GHA = a.gha
    if a.pick:
        def base(n: str) -> str:
            n = unicodedata.normalize("NFKC", n).strip().lower()
            while n.endswith(".xlsx"):
                n = n[:-5].strip()
            return n
        hits = [e for e in json.loads(Path(a.pick).read_text("utf-8"))
                if e["Name"].lower().endswith(".xlsx") and base(e["Name"]) in ("settings", "設定")]
        # 同じ名前が複数ある（.xlsx と Google スプレッドシートの両方など）ときは、最後に更新したものを使う
        hits.sort(key=lambda e: e.get("ModTime", ""), reverse=True)
        print(hits[0]["Name"] if hits else "")
        return

    settings = Path(a.settings) if a.settings and Path(a.settings).exists() else None
    drive = drive_contents(Path(a.listing) if a.listing else None)
    try:
        cfg = build(settings, drive)
    except Exception as e:  # 壊れたファイルなどでもページの公開は止めない
        warn(f"設定シートを読み込めませんでした（{type(e).__name__}）。サンプルの設定で公開します")
        cfg = {}
    if a.auth_out:
        import os
        secret = os.environ.get("SITE_SECRET", "")
        if not secret:
            sys.exit("環境変数 SITE_SECRET（ドライブのフォルダ ID など、公開されない値）が必要です")
        js, token = auth_module(cfg, secret)
        Path(a.auth_out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.auth_out).write_text(js, "utf-8")
        if a.token_out:
            Path(a.token_out).write_text(token, "utf-8")
        cfg["mediaBase"] = f"m/{token}/"
    if cfg.keys() - {"mediaBase"}:
        Path(a.out).write_text(json.dumps(cfg, ensure_ascii=False, indent=1), "utf-8")
        for n in NOTES:
            print(n)
        print(f"{'設定シートを読み込みました' if settings else '設定シートは無いので、ドライブのフォルダから作りました'}：ギャラリー {len(cfg.get('galleries', []))}、TOPシーン {len(cfg.get('scenes', []))}、"
              f"クリック範囲 {len(cfg.get('hotspots', []))}、キャプション {sum(len(v) for v in cfg.get('captions', {}).values())}")
    else:
        if cfg:
            Path(a.out).write_text(json.dumps(cfg, ensure_ascii=False, indent=1), "utf-8")
        print("設定シートも写真もまだ無いため、サンプルの設定で公開します")
    if a.html:
        inject(Path(a.html), cfg, a.url)
    if a.summary:
        with open(a.summary, "a", encoding="utf-8") as f:
            if not settings:
                f.write("- 設定シート：**まだありません**（フォルダ名を見出しにして表示しています。settings を置くと文章や見出しを変えられます）\n")
            elif WARN:
                f.write(f"- 設定シート：読み込みました。**確認してほしい点が {len(WARN)} 件**あります\n")
                f.writelines(f"  - {w}\n" for w in WARN)
            else:
                f.write("- 設定シート：読み込みました（問題なし）\n")
            if a.auth_out:
                ok = LOGIN.get("id") and LOGIN.get("pw")
                f.write("- ログイン：" + ("設定済み（ID とパスワードを知っている人だけが見られます）" if ok
                                         else "**未設定のため「準備中」**（基本情報にログインIDとパスワードを入れてください）") + "\n")
            f.writelines(f"- {n}\n" for n in NOTES)

if __name__ == "__main__":
    main()
