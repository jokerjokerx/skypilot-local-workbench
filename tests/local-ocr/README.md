# Linux OCR: offline synthetic checks

The normal self-test needs no models. The production service checks a fixed root-owned Linux executable and fixed system language files, not a path provided via the request or environment. Only the selected, verified language can be invoked. English, Simplified Chinese and Traditional Chinese can be installed independently.

For an optional repeat of the controlled **research-only** test, build this project with .NET 10. In its build output, create a new `pinned-cjk-testdata/` using `make_cjk_fixtures.py` (Pillow 13 and Noto Sans CJK). Place individual official `chi_sim.traineddata` and `chi_tra.traineddata` files from [tesseract-ocr/tessdata_fast at immutable commit 8741641](https://github.com/tesseract-ocr/tessdata_fast/tree/87416418657359cb625c412a48b6e1d6d41c29bd) there. Do not system-install or commit them. Their [upstream license](https://github.com/tesseract-ocr/tessdata_fast/blob/87416418657359cb625c412a48b6e1d6d41c29bd/LICENSE) is Apache-2.0. Expected file SHA-256:

- Simplified: `a5fcb6f0db1e1d6d8522f39db4e848f05984669172e584e8d76b6b3141e1f730`
- Traditional: `529c5b5797d64b126065cd55f2bb4c7fd7b15790798091b1ff259941a829330b`

Run the built test executable with `--real-synthetic-cjk`. The optional suite pins the exact Tesseract 5.5.0 lab binary, test fixtures and models. A different binary or font stack will not reproduce this exact proof. Missing prerequisites should be reported as untested, not as successful OCR. The test's hard-coded image/input pins and test-data directory are compiled out of the application. No language data is bundled. Avoid inferring a general recognition rate from these cards: small or rotated type can be wrong, and the Traditional Chinese test card lost its title.
