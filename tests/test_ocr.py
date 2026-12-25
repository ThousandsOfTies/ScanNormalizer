"""Offline checks. Only the integration sample needs downloaded OCR weights."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
import pymupdf as pdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/scan-normalizer/scripts'))
from scan_normalizer import pdfocr, pdfbuild, pipeline, recognize
from scan_normalizer.config import Settings
from compare import normalize, passage_distance, compare


def line(text="検索できる教材", box=None):
    return dict(text=text, box=box or [.10, .20, .65, .28], vertical=False, detection=.95)


def quiet(*args):
    pass


class TestOCR(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base = Path(t.name)
        self.source = self.base/'source.pdf'
        self.out = self.base/'result'
        self.s = Settings(source_dir=str(self.source), output_dir=str(self.out), ocr='redo')

    def run_fake(self, lines):
        def fake(tasks, *args):
            return {n: {r: lines} for n, r, im in tasks}
        with patch.object(recognize, 'collect_lines', fake):
            return pipeline.run(self.s, quiet, quiet)

    def make_pdf(self):
        with pdf.open() as doc:
            for angle in (0,90,180,270):
                page = doc.new_page(width=260, height=405)
                page.draw_rect((15,15,70,65), fill=(.75,.7,.62))
                page.insert_text((15,90), "OLD_LAYER", render_mode=3)
                page.set_rotation(angle)
            page = doc.new_page()
            page.insert_text((50,50), "VISIBLE_REFERENCE")
            doc.save(self.source)

    def test_rotations_replacement_visible_text_and_alignment(self):
        self.make_pdf()
        before = self.source.read_bytes()
        result = self.run_fake([line()])
        self.assertEqual(before, self.source.read_bytes())
        with pdf.open(self.source) as old, pdf.open(result["pdfs"][0]) as new:
            for a,b in zip(old,new):
                self.assertEqual(a.rotation,b.rotation)
                self.assertEqual(a.get_pixmap().digest, b.get_pixmap().digest)
                if b.number == 4:
                    self.assertEqual(b.get_text().strip(),"VISIBLE_REFERENCE")
                    continue
                self.assertEqual(b.get_text().strip(),line()['text'])
                r = b.search_for(line()['text'])[0]*b.rotation_matrix
                for value, expected in zip(r, line()['box']):
                    extent = b.rect.width if value in (r.x0,r.x1) else b.rect.height
                    self.assertAlmostEqual(value/extent,expected,delta=.012)

    def test_auto_preserves_text_and_explicit_subset(self):
        self.make_pdf()
        self.s.ocr = "auto"
        self.s.pages = "5,1-2,2"
        with patch.object(recognize, '_invoke', side_effect=AssertionError):
            result = pipeline.run(self.s, quiet, quiet)
        with pdf.open(result['pdfs'][0]) as doc:
            self.assertEqual([p.get_text().strip() for p in doc],["OLD_LAYER","OLD_LAYER","VISIBLE_REFERENCE"])
        rows = json.loads((self.out/'book_ocr.json').read_text(encoding="utf8"))['pages']
        self.assertEqual([r["page"] for r in rows],[1,2,5])
        self.assertEqual(pdfocr.select_pages("",20,3),[1,11,20])
        for invalid in ("0","2-1","10","1,","1-9999999999"):
            with self.assertRaises(ValueError):
                pdfocr.select_pages(invalid, 5)

    def test_empty_ocr_keeps_previous_and_flags(self):
        self.make_pdf()
        self.s.pages="1"
        result=self.run_fake([])
        self.assertEqual(result['flagged'],[1])
        with pdf.open(result['pdfs'][0]) as doc:
            self.assertEqual(doc[0].get_text().strip(),"OLD_LAYER")

    def test_preview_and_collision(self):
        self.make_pdf()
        self.s.preview_count=2
        self.assertFalse(self.run_fake([line()])["pdfs"])
        self.assertFalse((self.out/'book_ocr.pdf').exists())
        self.s.output_dir=str(self.base)
        self.s.pdf_basename="source"
        self.s.preview_count=0
        other=self.base/"source_ocr.pdf"
        other.write_bytes(self.source.read_bytes())
        self.s.source_dir=str(other)
        with self.assertRaises(ValueError):
            self.run_fake([line()])
        self.assertEqual(other.read_bytes(),self.source.read_bytes())

    def test_corrections_require_unique_page_match(self):
        record=recognize.page_record(2, {(0,0,1,1):[line("食品口ス")]})
        recognize.apply_edits([record],[[2,"食品口ス","食品ロス"]])
        self.assertEqual(record["text"],"食品ロス")
        for bad in ([2,"missing","new"],[3,"食品","old"],[2,"食品ロス",""]):
            with self.assertRaises(ValueError):
                recognize.apply_edits([record],[bad])

    def test_cached_half_preserves_order_and_boxes(self):
        def fake(folder, results):
            results.mkdir(exist_ok=True)
            for file in folder.glob("*.png"):
                data={"imginfo":{"img_width":10,"img_height":10},"contents":[[
                    {"text":"文字","boundingBox":[[1,2],[9,3]],"isVertical":"false","confidence":.9}]]}
                (results/(file.stem+'.json')).write_text(json.dumps(data),encoding="utf8")
        left=(0,0,.5,1)
        right=(.5,0,.5,1)
        tasks=[(1,left,Image.new("RGB",(10,10),"black")),(1,right,Image.new("RGB",(10,10),"white"))]
        with patch.object(recognize, '_invoke',side_effect=fake) as engine:
            recognize.collect_lines(tasks[1:],self.out,quiet,quiet)
            rows=recognize.collect_lines(tasks,self.out,quiet,quiet)
            recognize.collect_lines(tasks,self.out,quiet,quiet)
            self.assertEqual(engine.call_count,2)
        first=recognize.page_record(1,rows[1])
        self.assertEqual(first["lines"][0]["box"],[.05,.2,.45,.3])
        rtl=recognize.page_record(1,rows[1],True)
        self.assertEqual(rtl["lines"][0]["box"],[.55,.2,.95,.3])

    def test_image_spread_and_vertical(self):
        img=self.base/"x.png"
        Image.new("L",(100,140),160).save(img)
        item=pdfbuild.encode_page(img,200,16,182,90)
        data=[{"lines":[line("一番")]},{"lines":[line("二番")]}]
        pdfbuild.build_spread_pdf([item,item],self.source,182,rtl=True,records=data)
        with pdf.open(self.source) as doc:
            pg=doc[0]
            self.assertTrue(pdfocr.is_spread(pg))
            self.assertLess(pg.search_for("二番")[0].x1,pg.rect.width/2)
            self.assertGreater(pg.search_for("一番")[0].x0,pg.rect.width/2)
            vertical=line("縦書き",[.72,.2,.76,.68])
            vertical['vertical']=True
            pdfocr.overlay(pg,[vertical])
            self.assertIn("縦書き",normalize(pg.get_text()))

    def test_passage_search(self):
        self.assertEqual(passage_distance("甲乙丙","前甲〇乙丙後"),1)
        self.assertEqual(normalize("甲　Ａ \nＢ"),"甲AB")
        with pdf.open() as a,pdf.open() as b:
            a.new_page().insert_text((10,40),"123456789x")
            b.new_page().insert_text((10,40),"1234567890")
            t=compare([[1,"1234567890",["890"]]],a,b)['totals']
            self.assertEqual((t['baseline_errors'], t['baseline_hits'], t['candidate_chunks']), (1,0,1))


if __name__ == "__main__":
    unittest.main()
