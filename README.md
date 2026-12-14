# ScanNormalizer

書籍・ドキュメントのスキャン／キャプチャー画像を整えて、きれいで軽量な PDF にまとめるための **Agent Plugin / Skill パッケージ** です。  
Codex CLI・Antigravity・GitHub Copilot など、Agent Skills / Agent Plugins 対応の AI エージェントから直接呼び出して使います。

## できること
1. **自然順での収集・連番化** (`collect.py`): `001`〜`012` のようなサブフォルダや、表紙・目次用の別フォルダ（前付け）をページ順に並べて連番コピー（元画像は変更しません）。
2. **傾き・湾曲補正** (`dewarp.py`): 罫線と文字行のベースラインから直交多項式（ルジャンドル基底）で 2 次元曲面を推定し、全体の回転とノド側の反りを滑らかに補正。3D 図の斜線による誤補正防止や要確認ページの自動抽出にも対応。
3. **文字のくっきり化** (`enhance.py`): 網点ノイズを増幅しない閾値付きアンシャープマスク＋文字帯域だけを引き締める S 字トーンカーブ。コード枠の薄いグレーや図の陰影を潰さず、カラー表紙・白紙は自動スキップ。
4. **高画質・軽量 PDF 生成** (`pdfbuild.py`): モノクロ本文は JPEG ではなく **4bit（16 階調）または 2bit（4 階調）の可逆グレースケール PNG** で埋め込み、モスキートノイズゼロのまま容量を大幅に削減。単ページ版・見開き 2in1 版（左開き／右開き）の両方に対応。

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
