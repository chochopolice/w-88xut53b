# Wedding Page Template

挙式の写真・動画を家族や友人に見てもらうためのページの本体です。

**このリポジトリは運営用リポジトリ（wedding-admin）の「新しいページを作る」から、1 組に 1 つずつ自動で作られます。**
ふたり（友人・家族）が触るのは Google ドライブだけで、このリポジトリを開く必要はありません。

- TOP は式場などの動画。左右にスライドして別の場所の動画へ。動画の中の人や建物を押すと写真一覧が開きます
- 名前・あいさつ文・見出し・キャプションは、ドライブの **設定シート（スプレッドシート）** で変えられます
- ドライブのフォルダ名は日本語でもよい（挙式・新郎・新婦・TOP動画・曲 などは決まった役割として読み替え）
- 写真は自動で軽くして、撮影場所（位置情報）などは削除してから公開します
- ページは Cloudflare Pages（無料）に公開し、設定シートで決めた ID とパスワードでログインした人だけが見られます

## 全体の流れ

```
Google ドライブ「Wedding」フォルダ（元の写真・動画・設定シート。ここだけに置く）
        │  1日3回＋ボタンで、GitHub Actions が読み取り専用で「変わった分だけ」取りに行く
        ▼
このリポジトリ（GitHub・Public）… ページの本体と変換ツール。書き換え不要
        │  変換（位置情報は削除、AVIF/WebP に圧縮）→ 元の写真はその場で破棄
        ▼
Cloudflare Pages → https://<リポジトリ名>.pages.dev/（ログイン画面 → ID・パスワード）
```

## ドライブの「Wedding」フォルダ

| 置くもの | 内容 |
|---|---|
| `settings` | 設定シート。`template/settings.xlsx`（友人向けのシンプル版）か `template/settings-example-guam.xlsx`（5 シーンの例）をアップロードし、Google スプレッドシートとして保存 |
| `TOP動画/`（`scenes/` でも可） | TOP の動画。`式場.mp4` など、設定シート「TOPシーン」の動画の名前と同じにする。シートに無い動画も右端に並ぶ |
| `挙式/` `新郎/` `新婦/`（`ceremony/` `groom/` `bride/` でも可）、自由な名前のフォルダ | 写真・動画のフォルダ。1 フォルダが 1 つの写真一覧ページになる。新郎・新婦の `profile.jpg` はプロフィール写真 |
| `曲/`（`bgm/` でも可・任意） | 自分の曲を使うとき。無ければページが雰囲気に合う曲を自動演奏 |
| `ogp.jpg`（任意） | LINE で URL を送ったときのサムネイル（無ければ ceremony の 1 枚目） |

フォルダの中にさらにフォルダは作りません。

## 1 組だけで使う場合（運営用リポジトリを使わない）

1. このテンプレートからリポジトリを作る
2. Settings → Pages の Source を **GitHub Actions** にする
3. Settings → Secrets and variables → Actions に `GDRIVE_SA_JSON` と `GDRIVE_FOLDER_ID` を登録
4. `.github/workflows/build-and-deploy.yml` の schedule の行の # を外す（1 日 3 回自動で確認）
5. Actions タブ →「Build media & deploy」→「Run workflow」

## ふだんの使い方

- 写真を足す・消す：ドライブに入れる・消すだけ（運営用リポジトリが 1 時間ごとに確認して反映）
- 名前・キャプション・クリック範囲など：ドライブの設定シートを書き換えるだけ
- クリック範囲を測る：公開ページの URL の最後に `?edit` を付けて開き、動画の上をドラッグ → 設定シート「クリック範囲」の x の欄に貼り付け
- 設定の書き間違い：Actions の実行結果のまとめ（Summary）に「確認してほしい点」として出ます
- 全部作り直す：「Run workflow」で `full` にチェック

## セキュリティ（このリポジトリは公開です）

- 元の写真（位置情報入り）はリポジトリにもキャッシュにも残りません。実行のたびに必要な分だけ取得し、変換後に破棄します。
- 公開されるのは変換後の写真だけで、位置情報・撮影日時・機種などのメタデータは削除されます。写真のファイル名も公開しません。
- Actions のログは誰でも見られるため、元のファイル名は出力しません。
- 鍵（JSON・秘密鍵）は絶対にこのリポジトリに置かないでください。Secrets 以外に保存しないのが原則です。
- ページ・設定・写真の一覧は、ID とパスワードでログインした人にだけ返します。写真と動画は、ログインした人だけが知る推測できない場所に置きます。
- パスワードそのものはどこにも保存しません（公開されない関所のコードに、塩を混ぜたハッシュだけを入れます）。

## ファイル構成

| ファイル | 役割 |
|---|---|
| `index.html` | ページ本体。設定シートが無いときはサンプルを表示 |
| `tools/prepare_media.py` | 写真・動画・曲を Web 用に変換 |
| `tools/build_config.py` | 設定シートを `config.json` に変換し、タイトルと OGP を書き込む |
| `functions/_middleware.js` | ログインの関所（Cloudflare Pages Functions）。認証情報 `_auth.js` は公開のたびに設定シートから作る |
| `tools/common.py` | 日本語のフォルダ名の読み替えなど（上の 2 つで共通） |
| `template/settings.xlsx` | 設定シートのひな形（友人向けのシンプル版） |
| `template/settings-example-guam.xlsx` | 設定シートの例（観光・街・式場・ビーチ・ドライブの 5 シーン） |
| `.github/workflows/build-and-deploy.yml` | ドライブから取得・変換・公開を行う（運営用リポジトリから呼ばれる） |

## 手元で変換する場合（任意）

ドライブの「Wedding」フォルダをダウンロードして `raw/` に置き、`python tools/prepare_media.py` と
`python tools/build_config.py --settings raw/settings.xlsx --out config.json` を実行します（Pillow・pillow-heif・openpyxl・ffmpeg が必要）。
