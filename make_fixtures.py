#!/usr/bin/env python3
"""生成 KDP 检查器的测试样本（fixtures）。

每个样本对应一条断言的正/负例，检查器对它们的判定必须是确定的：
  good_6x9.pdf        全合规模板      → 期望 通过
  bad_gutter_6x9.pdf  内边距 0.20in   → 期望 FAIL 装订线
  bad_trim.pdf        7x9.5 非标准    → 期望 FAIL 页面尺寸
  bleed_6x9.pdf       6.125x9.25 含出血 → 期望 通过
  no_embed.pdf        标准 Helvetica（未嵌入） → 期望 FAIL 字体嵌入
  few_pages.pdf       20 页           → 期望 FAIL 页数
"""
import os
import sys

from reportlab.lib.pagesizes import inch
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def make(path, w_in, h_in, pages, inner_in, outer_in, v_in, embed=True, title="Sample"):
    """mirror margins：奇数页（第1页起）内边距在左，偶数页在右。"""
    # 字体必须在创建 canvas 之前注册——initialFontName 在构造函数里就被使用
    if embed and "DejaVu" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("DejaVu", FONT_PATH))
    c = canvas.Canvas(path, pagesize=(w_in * inch, h_in * inch),
                      initialFontName=("DejaVu" if embed else "Helvetica"))
    if embed:
        if "DejaVu" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("DejaVu", FONT_PATH))
        font = "DejaVu"
    else:
        font = "Helvetica"  # 标准 14 字体：pdffonts 显示 emb=no
    for i in range(pages):
        is_odd = (i % 2 == 0)
        left = inner_in if is_odd else outer_in
        right = outer_in if is_odd else inner_in
        x0 = left * inch
        x1 = (w_in - right) * inch
        y0 = v_in * inch
        y1 = (h_in - v_in) * inch
        # 用白色描边框精确占住"内容框"，使 bbox 可预测（视觉上不可见）
        c.setStrokeColorRGB(1, 1, 1)
        c.setLineWidth(0.1)
        c.rect(x0, y0, max(1.0, x1 - x0), max(1.0, y1 - y0), stroke=1, fill=0)
        c.setFillColorRGB(0, 0, 0)
        c.setFont(font, 10)
        c.drawString(x0 + 4, y1 - 14, f"{title} — page {i + 1}")
        c.showPage()
    c.save()
    print(f"  {os.path.basename(path)}  {pages}p  {w_in}x{h_in}in  inner={inner_in} outer={outer_in} v={v_in} embed={embed}")


def main():
    os.makedirs(OUT, exist_ok=True)
    print("生成 fixtures:")
    make(f"{OUT}/good_6x9.pdf", 6, 9, 60, 0.45, 0.30, 0.30)
    make(f"{OUT}/bad_gutter_6x9.pdf", 6, 9, 60, 0.20, 0.30, 0.30)
    make(f"{OUT}/bad_trim.pdf", 7, 9.5, 60, 0.55, 0.30, 0.30)
    # 含出血：页面 6.125x9.25；trim 6x9；奇页装订边在左（无出血），偶页装订边在右
    make(f"{OUT}/bleed_6x9.pdf", 6.125, 9.25, 60, 0.45, 0.40, 0.42)
    make(f"{OUT}/no_embed.pdf", 6, 9, 60, 0.45, 0.30, 0.30, embed=False)
    make(f"{OUT}/few_pages.pdf", 6, 9, 20, 0.45, 0.30, 0.30)
    print("done ->", OUT)


if __name__ == "__main__":
    sys.exit(main())
