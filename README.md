# ScanNormalizer

**スキャンした本を、もっときれいに、もっと読みやすく。**

ScanNormalizer は、スキャン画像を一冊のPDFにまとめるAIエージェント用スキルです。ページの傾きや綴じ目のゆがみを補正し、薄い文字をくっきり読みやすくします。

| 補正前 | 補正後 |
| :---: | :---: |
| ![薄い文字と弓なりに曲がった罫線](docs/images/moon-before.png) | ![罫線が水平に近づき、文字と月の図がくっきりしたページ](docs/images/moon-after.jpg) |

*薄い印字と紙の反りを再現したサンプルです。右は実際にScanNormalizerで補正した画像です。*

## 使えるAIとインストール方法

**Codex、Claude Code、GitHub Copilot CLI、Cursor、Google Antigravity、Gemini CLI、OpenCode** にインストールできます。

GPT、Claude、Gemini など、各ツールで利用できるモデルを選んでください。ScanNormalizer 専用のモデル設定は不要です。手元のファイルを開き、コマンドを実行できるエージェントモードで使います。

[GitHub CLI](https://cli.github.com/manual/gh_skill_install) を使い、ターミナルで次のコマンドを実行すると、インストール先のツールを選べます。

```sh
gh skill install ThousandsOfTies/ScanNormalizer scan-normalizer --scope user
```

<details>
<summary>ツール別のインストールコマンドを見る</summary>

インストール先を直接指定する場合は、上のコマンドの代わりに次の中から1つ選びます。

**Codex**

```sh
gh skill install ThousandsOfTies/ScanNormalizer scan-normalizer --agent codex --scope user
```

**Claude Code**

```sh
gh skill install ThousandsOfTies/ScanNormalizer scan-normalizer --agent claude-code --scope user
```

**GitHub Copilot CLI**

```sh
gh skill install ThousandsOfTies/ScanNormalizer scan-normalizer --agent github-copilot --scope user
```

**Cursor**

```sh
gh skill install ThousandsOfTies/ScanNormalizer scan-normalizer --agent cursor --scope user
```

**Google Antigravity**

```sh
gh skill install ThousandsOfTies/ScanNormalizer scan-normalizer --agent antigravity --scope user
```

**Gemini CLI**

```sh
gh skill install ThousandsOfTies/ScanNormalizer scan-normalizer --agent gemini-cli --scope user
```

**OpenCode**

```sh
gh skill install ThousandsOfTies/ScanNormalizer scan-normalizer --agent opencode --scope user
```

上記7ツールのインストール先にスキルと起動ファイルが配置されることを確認しました。各ツール・モデルでのOCR実行は個別に検証していません。

</details>

## まずは数ページ、試してみる

スキャン画像の入ったフォルダを指定して、AIにこう頼んでみてください。

> ScanNormalizer で「理科の参考書」フォルダの画像を補正して。まずは4ページだけ、補正前と後を見比べたい。

仕上がりが気に入ったら、そのまま一冊分を依頼できます。

> この設定で一冊まるごとお願い。タブレット用に、単ページ版と見開き版のPDFを両方作って。

元の画像はそのまま残ります。初回はインターネットに接続して必要なソフトを自動で準備するので、Pythonの手動インストールは不要です。

## 本の中を検索したいときは

「文字も検索できるようにして」とひと言添えてください。すでにPDFにした本にも、ページの見た目を保ったまま検索用の文字を追加できます。

文字認識（OCR）には国立国会図書館の [NDLOCR-Lite](https://github.com/ndl-lab/ndlocr-lite) を使用します。日本語・英語の教材で動作確認済みです。

## AIのトークンはどれくらい使う？

**画像補正・PDF作成・OCRは手元のPCで実行するため、処理自体には生成AIのトークンを使いません。**

AIへの依頼や、AIに画像・本文を読ませるときにはトークンを使います。OCR後も一冊まるごと読ませると、使用量があまり減らないことがあります。消費を抑えたいときは「読み間違いが疑われる箇所だけ確認して」と頼むのがおすすめです。

[セットアップに困ったら](skills/scan-normalizer/references/setup.md) · [読み取り結果の確認と訂正](skills/scan-normalizer/references/review.md) · [スキルの使い方](skills/scan-normalizer/SKILL.md)
