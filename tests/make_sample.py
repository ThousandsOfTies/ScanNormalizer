"""Generate a reproducible, non-personal, image-only OCR benchmark and transcription."""
from pathlib import Path
import json
import sys
import pymupdf as pdf

SAMPLES = [
    ("横書き", [
        "第３章　池の水位と雨の関係",
        "朝の八時に、校庭の池の深さを測りました。",
        "昨日の夕方よりも水位が上がっています。",
        "池の周囲には、落ち葉と小さな石がありました。",
        "水面の高さは、雨量だけで決まるのでしょうか。",
        "太陽の光が強い日には、蒸発する量も増えます。",
        "次の実験では、気温と風の強さをそろえます。",
        "問一　観察した事実を二つ書きなさい。",
        "問二　実験の条件を変える理由を説明しなさい。",
    ]),
    ("英数字混在", [
        "情報処理の基礎　第１２回",
        "問題３　ファイル名と拡張子を確認しましょう。",
        "保存先は data_2026 フォルダです。",
        "配列の要素数は 128 で、添字は 0 から始まります。",
        "Python 3.11 で次のコードを実行します。",
        "values = [12, 25, 37, 48]",
        "total = sum(values) / len(values)",
        "print(total)",
        "The quick brown fox jumps over the lazy dog.",
        "大文字の O と数字の 0 を区別してください。",
    ]),
    ("算数", [
        "算数　練習問題（７）",
        "問１　直角三角形の面積を求めなさい。",
        "底辺は 12 cm、高さは 5 cm です。",
        "面積 ＝ 底辺 × 高さ ÷ ２",
        "問２　次の式の値を計算しなさい。",
        "（１） 35 + 48 - 16 =",
        "（２） 2.5 × 0.4 ÷ 0.2 =",
        "（３） 3/4 + 1/6 =",
        "問３　秒速８ｍで走る人がいます。",
        "３分２０秒で何ｍ進むでしょうか。",
        "ただし、速さは一定とします。",
    ]),
    ("二段組", [
        "第一節　海辺の調査", "海岸には大小の石がある。", "波が石を少しずつ削る。", "表面は滑らかになり、", "角の取れた形が生まれる。", "問一　石の形を記録せよ。",
        "第二節　川辺の調査", "上流には大きな岩が多い。", "下流には砂が積もる。", "流れる水の速さによって", "運ばれる粒の大きさが違う。", "問二　違いを説明せよ。",
    ]),
    ("縦書き", [
        "国語　読解練習", "夕暮れの図書館で一冊の本を開いた。", "窓の外では小鳥たちが枝を渡っている。", "遠くから聞こえる鐘の音に耳を澄ます。", "机の上には古い地図が広がっていた。", "問一　物語の舞台はどこですか。", "問二　季節を想像してみましょう。",
    ]),
]

def main(folder):
    folder.mkdir(exist_ok=True, parents=True)
    output = pdf.open()
    for kind, lines in SAMPLES:
        with pdf.open() as original:
            p = original.new_page(width=450, height=540)
            for i, line in enumerate(lines):
                if kind == "縦書き":
                    for j, char in enumerate(line):
                        p.insert_text((393 - 49*i, 62 + 19*j), char, fontname="japan", fontsize=15)
                else:
                    col = i // 6 if kind == "二段組" else 0
                    row = i % 6 if kind == "二段組" else i
                    p.insert_text((25+214*col, 56+row*39), line, fontname="japan" if not line.isascii() else "cour",
                                  fontsize=13 if not line.isascii() else 12, color=(0.12,)*3)
            pix = p.get_pixmap(dpi=200, colorspace=pdf.csGRAY)
            q = output.new_page(width=450, height=540)
            q.insert_image(q.rect, stream=pix.tobytes("jpeg", jpg_quality=85))
    output.save(folder/"scan-test.pdf", deflate=True)
    output.close()
    (folder/"truth.json").write_text(json.dumps(SAMPLES, ensure_ascii=False, indent=2), encoding="utf8")

if __name__ == "__main__":
    main(Path(sys.argv[1]))
