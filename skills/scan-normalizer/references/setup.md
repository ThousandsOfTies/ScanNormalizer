# 初回セットアップと再利用

GitHub CLI がスキル内のファイルを配置し、最初の起動時にランチャーが専用環境を準備します。スキルのディレクトリに移動する必要はありません。

| 環境 | 起動例 |
|---|---|
| Windows PowerShell | `& "<skill_dir>/scripts/launch.cmd" --src input.pdf --out output` |
| macOS・Linux | `sh "<skill_dir>/scripts/launch.sh" --src input.pdf --out output` |

`<skill_dir>` はインストールされた `SKILL.md` のあるディレクトリです。CLIに直接渡すパスに空白があれば引用符で囲みます。事前準備だけを行う場合は引数を `--setup-only` に置き換えます。通常はOCRの依頼だけで準備が完了します。

## 取得元と保存先

1. 既存のPython 3.11とvenvが使えるときはそれを利用します。見つからないときは [uv 0.14.0 の公式配布物](https://github.com/astral-sh/uv/releases/tag/0.14.0) を取得し、ランチャーに記録したSHA-256と照合したうえで、専用の保存先にPython 3.11を導入します。ユーザーのPATHやPowerShell実行ポリシーは変更しません。
2. 専用の保存先は標準で `~/.cache/scan-normalizer` です。環境変数 `SCAN_NORMALIZER_HOME` で書き込み可能な自分専用の絶対パスに変更できます。Python本体を取得する場合はその中の `python` に置きます。既存の `venv` は互換性があればそのまま利用し、新規環境は `py311-<依存定義の識別子>` に作ります。PyPIから [requirements-ocr.txt](../requirements-ocr.txt) のバイナリ配布パッケージを取得します。
3. OCRエンジンは [NDLOCR-Lite](https://github.com/ndl-lab/ndlocr-lite) です。初回OCR時に国立国会図書館から4個のモデルを取得し、エンジンがSHA-256を検証します。画像補正だけならモデルの取得は不要です。モデルは専用環境とは別に、Windowsでは `%LOCALAPPDATA%/ndlocr-lite/models/v2`、macOSでは `~/Library/Caches/ndlocr-lite/models/v2`、Linuxでは `$XDG_CACHE_HOME/ndlocr-lite/models/v2`（既定は `~/.cache/ndlocr-lite/models/v2`）に保存されます。

## うまく起動しないとき

- 初回は数分かかる場合があります。途中で停止した場合は、通信と空き容量を確認して同じコマンドを再実行してください。環境作成時は同時インストールを防ぐため他の起動が待機します。
- エージェントがオフラインの場合は、接続できる環境で同じユーザーとして `--setup-only` を実行してから再試行してください。許可が必要な場合は、GitHub、PyPI、国立国会図書館からの取得とキャッシュ書き込みについて確認してください。
- 自動取得の対象はWindows・macOS・Linuxのx64とARM64です。依存パッケージの配布状況によっては利用できないOSやCPUがあります。Pythonの取得にはWindowsでWindows PowerShell、macOS・Linuxでsh、curl、tar、sha256sumまたはshasumを使用します。ハッシュが一致しない場合はダウンロードしたファイルを実行しません。
- 破損した環境を残したまま再構築するには、`SCAN_NORMALIZER_HOME` に新しい空のフォルダを指定します。仮想環境やモデル、教材の出力をスキルの中に保存しないでください。
