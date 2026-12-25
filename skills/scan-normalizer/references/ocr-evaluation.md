# Compare two OCR text layers

1. Keep the baseline unchanged. Choose representative page numbers and record them before examining the results. Use the same page images for both engines and note any input limitations.
2. Render pages and transcribe passages from their visible content. Set search terms in advance. Use an independent transcription if available. Never use either OCR text as the answer key. Keep the reference JSON private.
3. Write a UTF-8 JSON array. Each entry is an original PDF page number, an exact visible passage in reading order, and terms to search on that page. Example:

   ```json
   [[2, "農業と漁業の違いを説明しなさい。", ["農業", "漁業"]]]
   ```

4. Run the skill launcher with `--src baseline.pdf --out comparison --pages 2 --ocr redo --name test`.
   Check identical rendered pages and ensure the new PDF does not retain the old OCR layer.
   If the reference includes multiple pages, pass each distinct source page in ascending order.
5. Run the same launcher with `--compare baseline.pdf comparison/test_ocr.pdf truth.json --subset --out scores.json`.
   Omit `--subset` for two complete PDFs. The report file must be new.
6. Report raw OCR results before any manual corrections. The script applies Unicode NFKC and removes whitespace. It counts exact term hits and exact non-overlapping ten-character chunks present anywhere on the reference page, discarding short tails. The weighted passage error sum uses the closest contiguous substring in each page's extracted text. It includes reading-order and layout errors and is **not** a whole-book character error rate. Terms can occur elsewhere on a page. Do not generalize a body-text sample to tables, maps, formulas or the entire book.
