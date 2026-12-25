"""Behavior tests for layout, review, selective reprocessing and image protection."""
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw
import pymupdf as pdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/scan-normalizer/scripts"))
from scan_normalizer import dewarp, enhance, layout, pdfocr, pipeline, recognize, review
from scan_normalizer.config import Settings


def item(text, x=.18, y=.17, score=.99):
    return {"text": text, "box": [x, y, x+.04, y+.02],
            "vertical": len(text) == 1, "detection": score}


def record(n, lines):
    return recognize.page_record(n, {(0, 0, 1, 1): lines})


def quiet(*args):
    pass


class BookTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_gutter_without_embedded_images(self):
        with pdf.open() as doc:
            page = doc.new_page(width=800, height=590)
            for y in range(60, 490, 20):
                for x in [32, 419]:
                    page.draw_rect((x, y, x+346, y+5), fill=(0,0,0))
            self.assertEqual(layout.plan(page, "auto"), ("ltr", .5, "gutter"))
            self.assertEqual(pdfocr._regions(page, "off"), [(0,0,1,1)])
            page.draw_line((100, 215), (680, 215), width=2)
            self.assertIsNone(layout.gutter(page))
            self.assertEqual(layout.plan(page, "rtl", .43), ("rtl", .43, "manual"))
            single = doc.new_page(width=600, height=470)
            self.assertFalse(pdfocr.is_spread(single))
            single.draw_rect((60,20,250,447), fill=(.1,.1,.1))
            self.assertFalse(pdfocr.is_spread(single))

    def test_rules_are_bound_to_book_and_nonoverlapping(self):
        path = self.root/"rules.json"
        def load(choices, sha="OK"):
            path.write_text(json.dumps(dict(source_sha256=sha, pages=choices)), encoding="utf8")
            return layout.page_settings(path, "OK", 4, pdfocr.select_pages)
        self.assertEqual(load({"2-4":{"dpi":300}})[3]["dpi"], 300)
        with self.assertRaises(ValueError):
            load({}, "wrong")
        for choices in ({"5":{}}, {"2-4":{},"3":{}}, {"1":{"cut":.5}},
                        {"2":{"dpi":0}}, {"":{"split":"off"}}, {"1":{"redo":"false"}}):
            with self.assertRaises(ValueError):
                load(choices)

    def test_partial_reprocess_with_overrides_and_original_numbering(self):
        source = self.root/"input.pdf"
        with pdf.open() as doc:
            for i in range(4):
                page = doc.new_page(width=400,height=300)
                if i:
                    page.insert_text((50,90), f"OLD_{i}", render_mode=0 if i == 3 else 3)
            doc.save(source)
        path = self.root/"plan.json"
        path.write_text(json.dumps({"source_sha256": layout.fingerprint(source),
                                    "pages":{"2":{"split":"rtl","dpi":144,"cut":.4}}}))
        s = Settings(source_dir=str(source), output_dir=str(self.root/"out"),
                     reprocess="2,4", page_settings=str(path))
        observed = []
        def recognize_tasks(tasks, *args):
            results = {}
            for n, region, im in tasks:
                observed.append((n, im.width))
                results.setdefault(n,{})[region] = [item("LEFT" if region[0]==0 else "RIGHT")]
            return results
        with patch.object(recognize, "collect_lines", recognize_tasks):
            result = pipeline.run(s,quiet,quiet)
        self.assertEqual(observed, [(2,320),(2,480)])
        with pdf.open(source) as orig, pdf.open(result["pdfs"][0]) as updated:
            self.assertEqual(len(updated), 4)
            self.assertEqual(updated[1].get_text().split(), ["RIGHT","LEFT"])
            for i in (0,2,3):
                self.assertEqual(orig[i].get_text(), updated[i].get_text())
        s.pages = "2"
        self.assertTrue(pipeline.validate(s))

    def test_number_checks_and_two_identical_labels(self):
        rows = [record(n,[item(s),item("Q",.1,.52)])
                for n,s in enumerate(("1","2","3","V","5","Q","7"),1)]
        self.assertEqual([r["page"] for r in review.analyze(rows)], [4,6])
        with self.assertRaises(ValueError):
            recognize.apply_edits(rows, [[6,"Q","6"]])
        with self.assertRaises(ValueError):
            recognize.apply_edits(rows, [[6,1,"X","6"]])
        recognize.apply_edits(rows, [[4,1,"V","4"],[6,1,"Q","6"]])
        self.assertEqual(rows[5]["text"],"6\nQ")
        self.assertFalse(review.analyze(rows))

    def test_interleaved_lines_and_escaped_html(self):
        bad = record(7,[item("<script>bad()</script>",.7 if i%2 else .1,.2+i*.03) for i in range(12)])
        good = record(8,sorted(bad["lines"],key=lambda l:l["box"][0]))
        path = self.root/"page.png"
        Image.new("L",(200,300),255).save(path)
        self.assertEqual(review.build([bad,good], self.root, "sample", 1, images=[path,path]), [7])
        html = (self.root/"sample_review.html").read_text(encoding="utf8")
        self.assertIn("data:image/png;base64,",html)
        self.assertNotIn("<script>",html)
        self.assertIn("&lt;script&gt;",html)
        self.assertEqual(bad["switches"],11)

    def test_detection_ratio_and_sparse(self):
        rows = [record(i,[item("ordinary words") for _ in range(20)]) for i in range(8)]
        rows[3] = record(3,[item("tiny")])
        rows[4]["lines"][0]["detection"] = .3
        for line in rows[5]["lines"][:4]:
            line["detection"] = .4
        self.assertEqual([r["page"] for r in review.analyze(rows)], [3,5])
        self.assertEqual(rows[5]["focus_line"],1)

    def test_protect_figures(self):
        image = Image.new("RGB", (600,500),"white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((10,10,230,200),fill=(200,50,30))
        draw.rectangle((10,260,230,470),fill=(140,140,140))
        draw.line((380,80,580,80),fill=(78,78,78),width=2)
        improved = enhance.enhance_text(image,"A")
        for xy in ((80,80),(120,320)):
            self.assertEqual(improved.getpixel(xy),image.getpixel(xy))
        self.assertLess(improved.getpixel((410,80))[0],78)

    def test_book_consensus_preserves_empty_half(self):
        with pdf.open() as doc:
            for i in range(5):
                page = doc.new_page(width=800,height=590)
                for x in (32,419):
                    for y in range(60,490,20):
                        if x==32 and (i==0 or (i==1 and y>60)):
                            continue
                        page.draw_rect((x,y,x+346,y+5),fill=(0,0,0))
            plans = pdfocr._plans(doc, [1,2,3,4,5], Settings(), {}, {}, quiet)
            self.assertEqual(plans[1]["reason"], "single")
            self.assertEqual(plans[2]["reason"], "neighbors")
            self.assertEqual(plans[3]["reason"], "gutter")

    def test_curves_require_well_distributed_evidence(self):
        for count in (2,14):
            im = Image.new("L",(1200,1600),255)
            draw = ImageDraw.Draw(im)
            for i in range(count):
                points = [(x,round(100 + 100*i + 16*((x-600)/600)**2 + 3*(x-600)/600))
                          for x in range(70,1130)]
                draw.line(points,fill=0,width=4)
            theta, _, _, before, after = dewarp.estimate_warp(im,safe=True)
            if count == 2:
                self.assertTrue(all(abs(t)<.2 for t in theta[1:]))
            else:
                self.assertGreater(abs(theta[1]),1)
                self.assertLess(after,before/2)

    def test_dewarp_safety_and_small_inputs(self):
        tiny = self.root/"tiny.jpg"
        Image.new("L",(24,24),240).save(tiny)
        stat = dewarp.process_page(str(tiny),str(self.root/"copy.jpg"),safe=True)
        self.assertEqual(stat["model"],"unchanged")
        flat = Image.new("L",(800,1000),255)
        draw = ImageDraw.Draw(flat)
        for y in range(50,950,50):
            draw.line((38,y,762,y),0,width=4)
        theta,shear,*_ = dewarp.estimate_warp(flat,safe=True)
        self.assertTrue(all(abs(t)<.2 for t in theta))
        self.assertLess(abs(shear),.2)
