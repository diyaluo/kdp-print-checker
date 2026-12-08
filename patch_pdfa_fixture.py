#!/usr/bin/env python3
"""给 gs 输出的 PDF/A 注入 OutputIntent，得到"真合规"样本。

背景（2026-12-08 实测）：Ghostscript 10.02.1 无论怎么配参数（-sOutputICCProfile /
-dPDFACompatibilityPolicy=1|2 / -dProcessColorModel）都**不写 /OutputIntents**。
文件里有 XMP pdfaid:part=2，看起来像 PDF/A，但 veraPDF 会判不合规。
→ 这就是"用 gs 一键转 PDF/A"的假合规陷阱，也是本检查器 OutputIntent 断言的现实价值。

用法：python3 patch_pdfa_fixture.py in.pdf out.pdf
"""
import sys
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject,
                           NameObject, NumberObject, TextStringObject)

ICC = "/usr/share/ghostscript/10.02.1/iccprofiles/default_rgb.icc"


def main():
    src, dst = sys.argv[1], sys.argv[2]
    reader = PdfReader(src)
    # 用 clone 保留原文档的 XMP(/Metadata)、页面树等；手工 add_page 会把 /Metadata 丢掉
    writer = PdfWriter(clone_from=reader)

    icc = open(ICC, "rb").read()
    stream = DecodedStreamObject()
    stream.set_data(icc)
    stream.update({
        NameObject("/N"): NumberObject(3),          # RGB 分量数
        NameObject("/Alternate"): NameObject("/DeviceRGB"),
    })
    icc_ref = writer._add_object(stream)

    oi = DictionaryObject({
        NameObject("/Type"): NameObject("/OutputIntent"),
        NameObject("/S"): NameObject("/GTS_PDFA1"),
        NameObject("/OutputConditionIdentifier"): TextStringObject("sRGB IEC61966-2.1"),
        NameObject("/Info"): TextStringObject("sRGB IEC61966-2.1"),
        NameObject("/DestOutputProfile"): icc_ref,
    })
    writer._root_object[NameObject("/OutputIntents")] = ArrayObject([writer._add_object(oi)])

    # 保留原 XMP（含 pdfaid:part）
    try:
        if reader.xmp_metadata is not None:
            writer.add_metadata({"/Producer": "patched for fixture"})
    except Exception:
        pass

    with open(dst, "wb") as f:
        writer.write(f)
    print(f"written {dst}")


if __name__ == "__main__":
    main()
