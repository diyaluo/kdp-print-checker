# kdp-print-checker

Check an interior PDF against Amazon KDP paperback print rules **before** you upload, so the upload does not get rejected and the printed book does not come back with text buried in the gutter.

Every rule here is traceable to KDP's own help page — no invented thresholds.

> Specs source: KDP Help, *Set Trim Size, Bleed, and Margins*, retrieved 2026-12-08.

## What it checks

| Rule | What is measured | KDP requirement |
|---|---|---|
| Trim size | Page size vs KDP's 16 paperback trims | must match one of them (with or without bleed) |
| Page size consistency | every page's MediaBox | one size for the whole file |
| Page count | total pages vs the trim's allowed range | 24–828 depending on trim (e.g. 8.5"×11" stops at 590) |
| Gutter (inside margin) | content edge to the binding side | 0.375" (24–150p) / 0.5" (151–300) / 0.625" (301–500) / 0.75" (501–700) / 0.875" (701–828) |
| Outside / top / bottom margins | content edge to trim | ≥0.25" no bleed, ≥0.375" with bleed |
| Mirror margins | odd vs even inside margins | should match (else one side is buried) |
| Font embedding | `pdffonts` emb flag | all fonts embedded |
| Image DPI | `pdfimages -list` | ≥300 DPI (print quality) |
| Encryption | `pdfinfo` | unencrypted |

Bleed handling: a 6"×9" trim with bleed is a **6.125"×9.25"** page (0.125" top, bottom, outside; the binding edge is never trimmed).

## Usage

```bash
python3 kdp_check.py interior.pdf              # human-readable report
python3 kdp_check.py interior.pdf --json       # machine-readable
python3 kdp_check.py interior.pdf --trim 6x9   # force the trim when the PDF already contains bleed
python3 kdp_check.py interior.pdf --sample 60  # sample pages on very large files (reported as sampled)
```

Exit codes are deliberately separated:

| code | meaning |
|---|---|
| 0 | passes (warnings allowed) |
| 1 | at least one FAIL |
| 9 | the checker itself broke (missing poppler, unreadable file) |

That separation matters: a broken checker must never be reported as "your file is non-compliant".

## Requirements

- `poppler-utils` (`pdfinfo`, `pdffonts`, `pdfimages`)
- Python: `pypdf`, `pdfplumber`

```bash
apt-get install -y poppler-utils
pip install pypdf pdfplumber
```

## Self-test

`fixtures/` contains one sample per rule, each with a known correct verdict:

```bash
python3 make_fixtures.py        # regenerate samples (needs reportlab)
python3 run_fixtures_test.py    # 6/6 must pass
```

```
good_6x9.pdf          0   全合规模板
bad_gutter_6x9.pdf    1   装订线（内边距）
bad_trim.pdf          1   页面尺寸
bleed_6x9.pdf         0   含出血合规
no_embed.pdf          1   字体嵌入
few_pages.pdf         1   页数
```

## Specs — one engine, three standards

`kdp_check.py` is the KDP-tuned entry point. `check.py` is the general engine: it reads
thresholds from a JSON spec, so supporting a new standard is a data file, not code.

```bash
python3 check.py --list
python3 check.py --spec kdp_paperback book.pdf     # same 9 checks as kdp_check.py
python3 check.py --spec pdfa report.pdf            # PDF/A core conformance
python3 check.py --spec epub book.epub             # EPUB 3 structural integrity
```

| spec | what it asserts |
|---|---|
| `specs/kdp_paperback.json` | trim, page-count tiers, gutter, bleed geometry, margins, mirror margins, fonts, image DPI, encryption |
| `specs/pdfa.json` | font embedding, no encryption, no JavaScript/XFA, XMP with `pdfaid:part`, OutputIntent |
| `specs/epub.json` | mimetype first & uncompressed, container.xml, OPF parse, manifest files exist, spine integrity, nav document, image width |

Honest scope note: `pdfa.json` implements the subset that decides most real-world failures.
It does **not** validate colour-space conformance or transparency — use veraPDF/Preflight for a
formal PDF/A verdict. `epub.json` does not replace epubcheck for full conformance.

### Found while building the PDF/A spec

Ghostscript 10.02.1 writes `pdfaid:part=2` into XMP but **never writes `/OutputIntents`** — not with
`-sOutputICCProfile`, not with `-dPDFACompatibilityPolicy=1|2`, not with `-dProcessColorModel`.
The file looks like PDF/A and fails conformance. `patch_pdfa_fixture.py` shows what a real
OutputIntent requires (an ICC stream plus the `/OutputIntents` array on the document catalog).

That is the practical value of asserting it: "exported with a PDF/A preset" and "is PDF/A" are two
different claims.

### Adding a fourth standard

Drop a JSON file in `specs/` with `kind` set to one of `pdf-geometry` / `pdf-archive` /
`epub-structure`, plus the thresholds and a `rules` map. If the new standard needs a different
measurement kind, add a `check_*` function in `check.py` and dispatch on `kind`.

## What this does NOT do

- No aesthetic judgement (no "this looks bad") — that is not assertable.
- No cover design.
- No rewriting or editing of your manuscript.
- Not affiliated with Amazon; it only re-implements publicly documented numeric rules.

## Why

KDP rejects interiors at upload for a small number of mechanical reasons, and a book that *passes* upload can still print badly if the gutter is under the minimum for its page count (the thicker the book, the more the page curves into the binding). Both failure modes are pure geometry — cheap to check, expensive to discover after a print run.

MIT licensed.
