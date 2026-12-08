#!/usr/bin/env python3
"""生成 EPUB / PDF-A 的测试样本（规范复用部分的 fixtures）。

EPUB：
  fixtures/good.epub              → 期望通过
  fixtures/bad_mimetype.epub      → 期望 FAIL mimetype（压缩了）
  fixtures/bad_missing_asset.epub → 期望 FAIL manifest 资源
PDF/A：
  fixtures/pdfa_ok.pdf            → gs 转 PDF/A-2b，期望 XMP/输出意图通过（字体看 gs 行为）
  fixtures/no_embed.pdf           → 用已有样本，期望 FAIL 字体嵌入
"""
import io
import os
import subprocess
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "fixtures")

CONTAINER = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""

NAV = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
<head><title>Contents</title></head>
<body><nav epub:type="toc"><ol><li><a href="text/ch1.xhtml">Chapter 1</a></li></ol></nav></body>
</html>
"""

CH1 = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml">
<head><title>Chapter 1</title></head>
<body><h1>Chapter 1</h1><p>Sample text.</p></body>
</html>
"""


def opf(with_missing=False):
    extra = '<item id="missing" href="images/missing.png" media-type="image/png"/>' if with_missing else ""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="uid">urn:uuid:00000000-0000-0000-0000-000000000001</dc:identifier>
    <dc:title>Fixture Book</dc:title>
    <dc:language>en</dc:language>
  </metadata>
  <manifest>
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
    <item id="ch1" href="text/ch1.xhtml" media-type="application/xhtml+xml"/>
    <item id="cover" href="images/cover.png" media-type="image/png"/>
    {extra}
  </manifest>
  <spine><itemref idref="ch1"/></spine>
</package>
"""


def make_epub(path, compress_mimetype=False, with_missing=False, small_image=False):
    from PIL import Image
    w = 400 if small_image else 1200
    buf = io.BytesIO()
    Image.new("RGB", (w, 900), (200, 200, 200)).save(buf, format="PNG")
    png = buf.getvalue()

    comp = zipfile.ZIP_DEFLATED if compress_mimetype else zipfile.ZIP_STORED
    with zipfile.ZipFile(path, "w") as z:
        # mimetype 必须第一个；compress_mimetype=True 时故意压缩，用于负例
        z.writestr(zipfile.ZipInfo("mimetype"), b"application/epub+zip",
                   compress_type=comp)
        for name, data in [
            ("META-INF/container.xml", CONTAINER),
            ("OEBPS/content.opf", opf(with_missing)),
            ("OEBPS/nav.xhtml", NAV),
            ("OEBPS/text/ch1.xhtml", CH1),
        ]:
            z.writestr(name, data.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/images/cover.png", png, compress_type=zipfile.ZIP_DEFLATED)
    print(f"  {os.path.basename(path)}  mimetype_compressed={compress_mimetype} "
          f"missing={with_missing} small_image={small_image}")


def make_pdfa(src, dst):
    cmd = ["gs", "-dPDFA=2", "-dBATCH", "-dNOPAUSE", "-dNOOUTERSAVE",
           "-sColorConversionStrategy=RGB", "-sDEVICE=pdfwrite",
           "-dPDFACompatibilityPolicy=1", "-dAutoRotatePages=/None",
           f"-sOutputFile={dst}", src]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    ok = os.path.exists(dst) and os.path.getsize(dst) > 1000
    print(f"  {os.path.basename(dst)}  gs_pdfa2={'ok' if ok else 'FAILED'}"
          f"{'' if ok else ' :: ' + p.stderr[-300:]}")


def main():
    os.makedirs(OUT, exist_ok=True)
    print("EPUB:")
    make_epub(f"{OUT}/good.epub")
    make_epub(f"{OUT}/bad_mimetype.epub", compress_mimetype=True)
    make_epub(f"{OUT}/bad_missing_asset.epub", with_missing=True)
    print("PDF/A:")
    make_pdfa(f"{OUT}/good_6x9.pdf", f"{OUT}/pdfa_ok.pdf")


if __name__ == "__main__":
    main()
