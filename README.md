# ScanNormalizer

書籍のスキャン画像を補正し、画像フォルダや既存PDFから日本語を検索できるPDFを作成する **Agent Plugin / Skill パッケージ** です。
Codex CLI・Antigravity・GitHub Copilot など、Agent Skills / Agent Plugins 対応の AI エージェントから直接呼び出して使います。

## できること
1. **自然順での収集・連番化** (`collect.py`): `001`〜`012` のようなサブフォルダや、表紙・目次用の別フォルダ（前付け）をページ順に並べて連番コピー（元画像は変更しません）。
2. **傾き・湾曲補正** (`dewarp.py`): 罫線と文字行のベースラインから直交多項式（ルジャンドル基底）で 2 次元曲面を推定し、全体の回転とノド側の反りを滑らかに補正。3D 図の斜線による誤補正防止や要確認ページの自動抽出にも対応。
3. **文字のくっきり化** (`enhance.py`): 網点ノイズを増幅しない閾値付きアンシャープマスク＋文字帯域だけを引き締める S 字トーンカーブ。コード枠の薄いグレーや図の陰影を潰さず、カラー表紙・白紙は自動スキップ。
4. **高画質・軽量 PDF 生成** (`pdfbuild.py`): モノクロ本文は JPEG ではなく **4bit（16 階調）または 2bit（4 階調）の可逆グレースケール PNG** で埋め込み、モスキートノイズゼロのまま容量を大幅に削減。単ページ版・見開き 2in1 版（左開き／右開き）の両方に対応。

## PDF入力とローカルOCR

日本語OCRには国立国会図書館の [NDLOCR-Lite](https://github.com/ndl-lab/ndlocr-lite) を使用します。初回はモデルをダウンロードし、CPUで処理します。教材は外部に送信しません。Python 3.11の独立した環境を推奨します。

```powershell
python -m venv .venv
$py = ".venv/Scripts/python.exe"
$run = "skills/scan-normalizer/scripts/run.py"
& $py -m pip install -r requirements-ocr.txt

# PDFの画像ページに透明テキストを追加。既存の文字があるページは保持
& $py $run --src input.pdf --out output --name book

# 既存の透明テキストを再認識。指定した3ページだけを出力
& $py $run --src input.pdf --out trial --name sample --ocr redo --pages 3,8-9

# 画像フォルダを補正し、軽量化前にOCR。単ページと見開きに同じ結果を使用
& $py $run --src scans --out output --name material --ocr
```

- PDFの標準出力は `<name>_ocr.pdf` です。自動で判定できる見開きは左右を別々に読み、元のページ配置を保ちます。1枚の画像に左右が入った場合は `--ocr-split ltr`、右から読む本は `rtl`、分割しないときは `off` を指定します。
- `--ocr redo` は不可視の文字だけのページが対象です。印刷テキストのあるページはスキップします。再認識で文字が得られなければ元の文字を保持します。注釈やリンクがあるページでの旧文字削除は安全のため停止します。
- PDFの傾き・湾曲も補正するには `--normalize-pdf` を指定します。画像化して再構成するため、既存テキストやリンク、注釈は引き継ぎません。補正のみなら `--ocr off` を併用します。画像フォルダは既定でOCRなしです。
- `--preview 4` は4ページを抽出してPDF作成前まで試します。OCR済み領域は出力先の `_ocr_cache` に保存され、中断後や再実行時に利用できます。出力先は原稿ごとに分けてください。
- 本文は `*_ocr.txt` と `*_ocr.json`、確認候補は `*_review.csv` です。JSONには認識した行の座標を収録します。座標は表示上の左上を原点とした0〜1の割合です。本文・キャッシュ・設定・ログは原稿と同様に扱ってください。
- 誤読は `--corrections edits.json` で訂正できます。例は `[[5,"食品口ス","食品ロス"]]` です。行内で一意に一致する語を指定します。元の認識結果を残す場合は新しい `--name` を付けます。
- [OCR比較の手順](skills/scan-normalizer/references/ocr-evaluation.md) に従うと、書き起こしを基準に検索できた語句や段落の読み順を比較できます。

動作確認は `python -m unittest discover -s tests` で実行できます。モデルを使う試験用の画像PDFと正解テキストは `python tests/make_sample.py .benchmark` で作成します。

## 構成
```text
ScanNormalizer/
├── plugin.json                            # Codex / Antigravity / Copilot 共通マニフェスト
├── requirements.txt                       # 必要 Python パッケージ
└── skills/
    └── scan-normalizer/
        ├── SKILL.md                       # AI 向け実行手順（エントリポイント）
        ├── agents/openai.yaml             # Codex 向け表示メタデータ
        ├── references/troubleshooting.md  # 設計メモ・パラメータ調整・異常時対処
        └── scripts/
            ├── run.py                     # CLI エントリポイント
            └── scan_normalizer/           # 処理本体モジュール群
```

## セットアップ
```powershell
pip install -r requirements.txt
```

### Codex / Antigravity でグローバルに使う（Windows）
`~/.agents/skills/scan-normalizer` へジャンクションを張ると、Codex と Antigravity の両方からどのフォルダでも自動認識されます。

```powershell
New-Item -ItemType Junction -Path "$env:USERPROFILE\.agents\skills\scan-normalizer" -Target "<path-to-ScanNormalizer>\skills\scan-normalizer"
```

## CLI での直接実行例
```powershell
# まずは代表 4 枚だけでお試しプレビュー
python skills/scan-normalizer/scripts/run.py --src "C:\scan\body" --front "C:\scan\index" --out "C:\scan\out_preview" --preview 4

# 本番一括実行（単ページ PDF + 見開き 2in1 PDF）
python skills/scan-normalizer/scripts/run.py --src "C:\scan\body" --front "C:\scan\index" --out "C:\scan\out" --name "mybook"
```
