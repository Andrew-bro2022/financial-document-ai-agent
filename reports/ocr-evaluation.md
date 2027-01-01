# OCR feasibility on fictional bank reports

This experiment measures how well local OCR preserves the table fields needed for a quarterly comparison. It uses the two generated fictional reports, four pages in total. Each page is rasterized to RGB at 150 and 300 DPI. The input to Tesseract contains only pixels. The benchmark runs through PyMuPDF 1.28.2 using the English `tessdata_fast` 4.1.0 model.

## Method

- Use the existing parser on the original text fixtures to identify eight reported quarterly amounts, four row labels and six distinct quarter headers. Count a header once when more than one fact links to it.
- Compare OCR on full pages with OCR on known field boxes. In both strategies, reference boxes come from the original fixture. The cropped strategy insets each box by two points to avoid table rules. This setup measures recognition with supplied coordinates.
- Count an exact match after normalizing whitespace. Keep punctuation, digits and fiscal periods in the comparison. The timing columns show one local run per strategy over both documents, including rasterization and text extraction. The experiment requires no paid service.

## Results

| DPI | OCR input | Amounts | Row labels | Quarter headers | Total elapsed |
| ---: | --- | ---: | ---: | ---: | ---: |
| 150 | Full page | 0/8 | 0/4 | 0/6 | 1,049 ms |
| 150 | Known field crop | 0/8 | 0/4 | 0/6 | 336 ms |
| 300 | Full page | 0/8 | 0/4 | 0/6 | 1,896 ms |
| 300 | Known field crop | 8/8 | 4/4 | 6/6 | 378 ms |

The full-page output recovered surrounding text such as the report title and left most target table regions empty. At 150 DPI, cropped OCR returned the expected content followed by `|` on all 18 fields, including `1,200 |` and `FY2025 Q2 Quarter |`. The 300 DPI crops matched all targets on these clean generated layouts.

At both resolutions, current ingestion marked both pages of each image-only report as scans and rejected both reports before activation. Automatic recognition of table boundaries, noisy scans and support for new scan layouts still need separate evaluation. Keep OCR-derived financial facts out of the active index until their amount, row and period can be verified against the original page.

## Reproduce on Windows

Store the pinned English model in the project cache and generate the fictional fixtures before running the benchmark. The command prints JSON with exact counts, field mismatches and scan rejection reasons. [PyMuPDF OCR documentation](https://pymupdf.readthedocs.io/en/latest/recipes-ocr.html) · [Tesseract English data release](https://github.com/tesseract-ocr/tessdata_fast/releases/tag/4.1.0)

```powershell
$modelDir = '.cache/tessdata-fast-4.1.0'
New-Item -ItemType Directory -Force $modelDir | Out-Null
$modelPath = Join-Path $modelDir 'eng.traineddata'
$modelUrl = 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/65727574dfcd264acbb0c3e07860e4e9e9b22185/eng.traineddata'
Invoke-WebRequest -Uri $modelUrl -OutFile $modelPath
$expectedHash = '7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2'
if ((Get-FileHash -Algorithm SHA256 $modelPath).Hash -ine $expectedHash) { throw 'Unexpected OCR model hash.' }
uv run --locked python fixtures/generate.py
uv run --locked python fixtures/benchmark_ocr.py --tessdata $modelDir
```
