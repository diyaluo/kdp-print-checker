KDP Print Compliance Checker — Windows
========================================

No installation. No Python. No internet. Your PDF never leaves this computer.


HOW TO RUN
----------

Easiest way — drag and drop:

  1. Put your interior PDF anywhere (Desktop is fine)
  2. Drag the PDF file onto KDPCheck.exe and release
  3. A black window opens, prints the report, and stays until you press a key
     (copy the text, or read it on screen)

Command line (if you prefer):

  KDPCheck.exe "C:\path\to\interior.pdf"

  KDPCheck.exe "C:\path\to\interior.pdf" --json > report.json
  KDPCheck.exe "C:\path\to\interior.pdf" --trim 6x9
  KDPCheck.exe "C:\path\to\interior.pdf" --sample 80


WHAT YOU GET
------------

A pass/fail line per rule, with numbers:

  ✗ [FAIL] Inside margin (gutter): needs >= 0.375 in (24-150 page band)
             pages: [1, 2, 3, ... all 60]
             fix: set gutter to 0.375 in and tick Mirror margins

  ✓ [PASS] Page size: 6.0 x 9.0 in (no bleed), actual 6.000 x 9.000 in

  Verdict: FAIL (1 FAIL / 0 WARN)
  Rules source: KDP Help: Set Trim Size, Bleed, and Margins


THE 9 CHECKS
------------

  1. Trim size recognised against the published KDP list
  2. All pages the same size (no stray page)
  3. Page count inside the allowed range for that trim
  4. Inside margin (gutter) for your page-count band
  5. Outside / top / bottom margins
  6. Mirror margins (odd and even inside edges match)
  7. Fonts fully embedded
  8. Image resolution per page (DPI)
  9. Encryption flags that block print


EXIT CODES (for scripting)
--------------------------

  0  every check passed
  1  at least one check failed  (this is a normal result, not a crash)
  9  the tool itself could not run

Windows shows a non-zero exit code as a "problem" in some shells. Exit code 1
means "your PDF has a real issue", which is the whole point of running this.


TROUBLESHOOTING
---------------

"Windows protected your PC"
  SmartScreen flags any unsigned exe downloaded from the internet.
  Click More info → Run anyway. The source is public (github.com/diyaluo/
  kdp-print-checker) so you can read every line before running it.

The window flashes and closes
  You dragged something that is not a PDF, or you double-clicked the exe
  without a file. Drag the PDF onto the exe instead.

"检查器自身故障：缺少 poppler"
  The bundled poppler did not unpack. Unzip the whole folder again — do not
  run the exe from inside the zip preview window.

A page is reported as a different size
  Usually a blank page added by the editor, or a cover page pasted in.
  Open that page in Acrobat and check its size; it must match the rest.


WHAT THIS TOOL CANNOT DO
------------------------

  · It does not fix your file. It measures it.
  · It does not check your cover. Cover geometry depends on page count and
    paper stock, and follows a different specification.
  · It cannot promise Amazon accepts your upload. KDP also looks at metadata,
    rights and artwork. What this does is confirm your interior geometry
    matches every published number — which is the part that actually fails
    on a printed proof.

MIT licensed. Source: github.com/diyaluo/kdp-print-checker
