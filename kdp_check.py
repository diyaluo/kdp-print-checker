#!/usr/bin/env python3
"""KDP 平装（paperback）印刷文件合规断言。

设计原则：**只断言 KDP 官方写明的规则**，每条断言都能追到官方规范（见 KDP_SPECS 注释）。
不做审美判断，不做"内容建议"——那些不可断言，只会制造假问题。

官方规范来源：KDP Help "Set Trim Size, Bleed, and Margins"（2026-12-08 抓取原文）
  - 装订线五档：24–150=0.375" / 151–300=0.5" / 301–500=0.625" / 501–700=0.75" / 701–828=0.875"
  - 外边距：无出血 ≥0.25"；有出血 ≥0.375"
  - 出血：0.125"（上/下/外侧三边；装订边不裁）→ 6×9 变 6.125×9.25
  - 各 trim size 的页数上限不同（如 8.5×11 只到 590、8.25×8.25 到 800）

用法：
  python3 kdp_check.py book.pdf                 # 人读报告
  python3 kdp_check.py book.pdf --json          # 机器可读
  python3 kdp_check.py book.pdf --trim 6x9      # 强制按指定 trim 判定（PDF 已含出血时有用）
  python3 kdp_check.py book.pdf --sample 60     # 只扫部分页（大书提速，报告会标注"抽样"）

退出码：0=全部通过（允许 warn）/ 1=存在 FAIL / 9=检查器自身故障（与业务结论区分，防误判）
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field, asdict
from decimal import Decimal

PT = 72.0  # points per inch
EPS = 0.02  # 英寸容差（约 0.5mm，吸收导出误差）
BLEED = 0.125

# ---- 官方 trim size 表（宽×高 英寸 → 允许页数范围，按白纸黑字口径） ----
KDP_TRIM = {
    (5.0, 8.0): (24, 828),
    (5.06, 7.81): (24, 828),
    (5.25, 8.0): (24, 828),
    (5.5, 8.5): (24, 828),
    (6.0, 9.0): (24, 828),
    (6.14, 9.21): (24, 828),
    (6.69, 9.61): (24, 828),
    (7.0, 10.0): (24, 828),
    (7.44, 9.69): (24, 828),
    (7.5, 9.25): (24, 828),
    (8.0, 10.0): (24, 828),
    (8.25, 6.0): (24, 800),
    (8.25, 8.25): (24, 800),
    (8.5, 8.5): (24, 590),
    (8.5, 11.0): (24, 590),
    (8.27, 11.69): (24, 780),
}


def gutter_min_for(pages: int) -> float | None:
    if pages < 24:
        return None
    if pages <= 150:
        return 0.375
    if pages <= 300:
        return 0.5
    if pages <= 500:
        return 0.625
    if pages <= 700:
        return 0.75
    if pages <= 828:
        return 0.875
    return None


@dataclass
class Finding:
    rule: str
    severity: str  # FAIL / WARN / PASS / INFO
    detail: str
    pages: list = field(default_factory=list)
    fix: str = ""


@dataclass
class Report:
    file: str
    pages: int = 0
    page_size_in: tuple | None = None
    trim: tuple | None = None
    has_bleed: bool | None = None
    findings: list = field(default_factory=list)
    sampled: bool = False
    specs_source: str = "KDP Help: Set Trim Size, Bleed, and Margins (2026-12-08)"


# ---------- 外部工具定位（打包版优先用自带 poppler） ----------
_POPPLER_SUBDIRS = ("poppler", "poppler/Library/bin", "poppler/bin", "bin", "build/poppler")

def _bin(name: str) -> str | None:
    """定位 poppler 工具：先找打包目录/脚本同目录自带的，再回退系统 PATH。

    冻结版（PyInstaller）解包到 sys._MEIPASS，把 poppler 一起塞进去，
    这样 Windows 用户双击就能跑，不需要自己装 poppler。
    """
    exe = name + (".exe" if os.name == "nt" else "")
    roots = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(meipass)
    roots.append(os.path.dirname(os.path.abspath(__file__)))
    for root in roots:
        for sub in _POPPLER_SUBDIRS:
            cand = os.path.join(root, sub, exe)
            if os.path.isfile(cand):
                return cand
    return shutil.which(name)


def run(cmd: list[str], timeout=120) -> tuple[int, str]:
    resolved = _bin(cmd[0])
    if not resolved:
        return 127, f"{cmd[0]} not found"
    try:
        p = subprocess.run([resolved] + cmd[1:], capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "timeout"
    except Exception as e:  # noqa: BLE001
        return 9, f"{type(e).__name__}: {e}"


# ---------- 1. 页面尺寸与 trim 识别 ----------
def detect_trim(w_in: float, h_in: float) -> tuple[tuple | None, bool, float]:
    """返回 (trim, has_bleed, 最接近的偏差)。先按原尺寸匹配，再按『减出血』匹配。"""
    best, best_dev = None, 9.9
    for (tw, th) in KDP_TRIM:
        for cand, bleed in (((w_in, h_in), False), ((w_in - BLEED, h_in - 2 * BLEED), True)):
            dev = max(abs(cand[0] - tw), abs(cand[1] - th))
            if dev < best_dev:
                best, best_dev = (tw, th), dev
    has_bleed = False
    if best:
        tw, th = best
        has_bleed = abs(w_in - (tw + BLEED)) <= EPS and abs(h_in - (th + 2 * BLEED)) <= EPS
    return best, has_bleed, best_dev


# ---------- 2. 内容框（用 pdfplumber 取文字/图片/线条的联合 bbox） ----------
def content_boxes(pdf_path: str, page_indexes: list[int]) -> dict[int, tuple]:
    """返回 {页序号: (x0, y0, x1, y1, 页宽pt, 页高pt)}；空白页为 None 值。

    只打开一次 PDF（早期版本在循环里重开，60 页要开 60 次，纯浪费）。
    """
    import pdfplumber  # 延迟导入，缺依赖时给明确提示

    out: dict[int, tuple] = {}
    with pdfplumber.open(pdf_path) as pdf:
        for i in page_indexes:
            if i >= len(pdf.pages):
                continue
            page = pdf.pages[i]
            pw, ph = float(page.width), float(page.height)
            xs0, ys0, xs1, ys1 = [], [], [], []
            for ch in page.chars:
                xs0.append(ch["x0"]); xs1.append(ch["x1"])
                ys0.append(ch["top"]); ys1.append(ch["bottom"])
            for im in page.images:
                xs0.append(im["x0"]); xs1.append(im["x1"])
                ys0.append(im["top"]); ys1.append(im["bottom"])
            for ln in page.lines + page.rects:
                xs0.append(ln["x0"]); xs1.append(ln["x1"])
                ys0.append(ln["top"]); ys1.append(ln["bottom"])
            if not xs0:
                out[i] = (None, None, None, None, pw, ph)  # 空白页
                continue
            out[i] = (min(xs0), min(ys0), max(xs1), max(ys1), pw, ph)
    return out


def pick_pages(total: int, sample: int | None) -> tuple[list[int], bool]:
    if not sample or total <= sample:
        return list(range(total)), False
    head = list(range(min(20, total)))
    tail = list(range(max(0, total - 5), total))
    step = max(1, total // max(1, sample - 25))
    mid = list(range(20, total - 5, step))
    pages = sorted(set(head + tail + mid))
    return pages, True


# ---------- 3. 各项检查 ----------
def check(report: Report, path: str, forced_trim: str | None, sample: int | None):
    rc, info = run(["pdfinfo", path])
    if rc != 0:
        low = info.lower()
        # 加密的 PDF 会让 pdfinfo 报 Incorrect password —— 必须归因到"加密"，
        # 否则用户会去怀疑文件损坏（报错了但报错原因错，比不报更坑）
        if "incorrect password" in low or "encrypted" in low or "password" in low:
            report.findings.append(Finding(
                "加密", "FAIL",
                "PDF 已加密（pdfinfo 报 Incorrect password）",
                fix="导出时关闭『文档加密/权限密码』；仅限制打印或复制的加密同样会被 KDP 拒绝"))
        else:
            report.findings.append(Finding("读取文件", "FAIL",
                                           f"pdfinfo 读取失败：{info[:200]}",
                                           fix="确认文件是有效 PDF（可先用其他阅读器打开）"))
        return
    meta = {}
    for line in info.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip()

    report.pages = int(meta.get("pages", "0") or 0)
    if meta.get("encrypted", "").lower().startswith(("yes", "true")):
        report.findings.append(Finding("加密", "FAIL", "PDF 已加密，KDP 拒绝接收",
                                       fix="导出时关闭『文档加密/权限密码』（仅限制打印或复制的加密同样会被拒）"))
    if report.pages == 0:
        report.findings.append(Finding("页数", "FAIL", "读不到页数", fix="重新导出 PDF"))
        return

    # 页面尺寸
    m = re.match(r"([\d.]+)\s*x\s*([\d.]+)\s*pts", meta.get("page size", ""))
    if not m:
        report.findings.append(Finding("页面尺寸", "FAIL", f"无法解析页面尺寸：{meta.get('page size')}", fix="用标准 PDF 导出"))
        return
    w_in, h_in = float(m.group(1)) / PT, float(m.group(2)) / PT
    report.page_size_in = (round(w_in, 3), round(h_in, 3))

    if forced_trim:
        try:
            tw, th = [float(x) for x in forced_trim.lower().split("x")]
            report.trim, report.has_bleed = (tw, th), True
        except Exception:
            report.findings.append(Finding("参数", "WARN", f"--trim {forced_trim} 解析失败，改为自动识别", fix="格式如 6x9"))
    if report.trim is None:
        trim, bleed, dev = detect_trim(w_in, h_in)
        report.trim, report.has_bleed = trim, bleed
        if trim is None or dev > 0.05:
            report.findings.append(Finding(
                "页面尺寸", "FAIL",
                f"页面 {w_in:.3f}×{h_in:.3f} in 不在 KDP 支持范围（最接近 {trim}，偏差 {dev:.3f} in）",
                fix="按 KDP 的 16 种 trim size 之一重排；有出血则宽 +0.125、高 +0.25"))
            return
    tw, th = report.trim
    lo, hi = KDP_TRIM.get((round(tw, 2), round(th, 2)), (24, 828))
    report.findings.append(Finding(
        "页面尺寸", "PASS" if report.has_bleed or abs(w_in - tw) <= EPS else "WARN",
        f"{tw}×{th} in（{'含' if report.has_bleed else '不含'}出血），实际页面 {w_in:.3f}×{h_in:.3f} in",
        fix="" if report.has_bleed or abs(w_in - tw) <= EPS else "若图片要出血，页面应为 "
            f"{tw + BLEED}×{th + 2 * BLEED} in"))

    # 页数范围
    if report.pages < lo:
        report.findings.append(Finding("页数", "FAIL", f"{report.pages} 页 < 该尺寸最小 {lo} 页",
                                       fix="平装最少 24 页；可合并内容或改 trim size"))
    elif report.pages > hi:
        report.findings.append(Finding("页数", "FAIL", f"{report.pages} 页 > 该尺寸上限 {hi} 页（此尺寸 KDP 不印）",
                                       fix="改用页数上限更高的 trim size 或拆分卷册"))
    else:
        report.findings.append(Finding("页数", "PASS", f"{report.pages} 页，在 {lo}–{hi} 允许区间内"))

    # 页面尺寸一致性（逐页 MediaBox）
    try:
        from pypdf import PdfReader
        reader = PdfReader(path)
        sizes = {}
        for idx, page in enumerate(reader.pages, start=1):
            box = page.mediabox
            key = (round(float(box.width) / PT, 2), round(float(box.height) / PT, 2))
            sizes.setdefault(key, []).append(idx)
        if len(sizes) > 1:
            main = max(sizes.items(), key=lambda kv: len(kv[1]))[0]
            odd = [p for k, v in sizes.items() if k != main for p in v]
            report.findings.append(Finding(
                "页面尺寸一致性", "FAIL",
                f"存在 {len(sizes)} 种页面尺寸，与主尺寸 {main} 不同的页码：{sorted(odd)[:20]}",
                pages=sorted(odd)[:50], fix="统一全文件页面尺寸（Word/InDesign 里检查分节符与页面设置）"))
        else:
            report.findings.append(Finding("页面尺寸一致性", "PASS", f"全部 {len(reader.pages)} 页尺寸一致"))
    except ImportError:
        report.findings.append(Finding("页面尺寸一致性", "WARN", "缺少 pypdf，跳过逐页尺寸检查", fix="pip install pypdf"))
    except Exception as e:  # noqa: BLE001
        report.findings.append(Finding("页面尺寸一致性", "WARN", f"逐页尺寸检查异常：{e}"))

    # 装订线与边距
    gutter_min = gutter_min_for(report.pages)
    outside_min = 0.375 if report.has_bleed else 0.25
    if gutter_min is None:
        report.findings.append(Finding("装订线", "WARN", f"{report.pages} 页无对应装订线规范（24–828 之外）"))
    else:
        pages, sampled = pick_pages(report.pages, sample)
        report.sampled = sampled
        try:
            boxes = content_boxes(path, pages)
        except ImportError:
            report.findings.append(Finding("装订线", "WARN", "缺少 pdfplumber，跳过内容框测量", fix="pip install pdfplumber"))
            boxes = {}
        except Exception as e:  # noqa: BLE001
            report.findings.append(Finding("装订线", "WARN", f"内容框测量异常：{e}"))
            boxes = {}

        inner_bad, outer_bad, topbot_bad = [], [], []
        odd_inners, even_inners = [], []
        for i, box in sorted(boxes.items()):
            x0, y0, x1, y1, pw_pt, ph_pt = box
            if x0 is None:
                continue
            pw, ph = pw_pt / PT, ph_pt / PT
            left = x0 / PT
            right = pw - (x1 / PT)
            top = y0 / PT
            bottom = ph - (y1 / PT)
            is_odd = (i % 2 == 0)  # 第 1 页（index 0）为右手页
            inner = left if is_odd else right
            outer = right if is_odd else left
            (odd_inners if is_odd else even_inners).append(inner)
            if inner + EPS < gutter_min:
                inner_bad.append((i + 1, round(inner, 3)))
            if outer + EPS < outside_min:
                outer_bad.append((i + 1, round(outer, 3)))
            if top + EPS < outside_min or bottom + EPS < outside_min:
                topbot_bad.append((i + 1, round(top, 3), round(bottom, 3)))

        label = f"（抽样 {len(boxes)}/{report.pages} 页）" if report.sampled else ""
        if inner_bad:
            report.findings.append(Finding(
                "装订线（内边距）", "FAIL",
                f"要求 ≥{gutter_min} in（{report.pages} 页档），{len(inner_bad)} 页不足{label}",
                pages=[p for p, _ in inner_bad][:50],
                fix=f"内边距调到 ≥{gutter_min} in（Word: 版面配置→边距→装订边设 {gutter_min}，并勾选对称页边距）"))
        elif boxes:
            report.findings.append(Finding("装订线（内边距）", "PASS", f"≥{gutter_min} in 全部满足{label}"))

        if outer_bad:
            report.findings.append(Finding(
                "外侧边距", "FAIL",
                f"要求 ≥{outside_min} in（{'含' if report.has_bleed else '不含'}出血），{len(outer_bad)} 页不足",
                pages=[p for p, _ in outer_bad][:50], fix=f"外侧边距调到 ≥{outside_min} in"))
        if topbot_bad:
            report.findings.append(Finding(
                "上下边距", "FAIL", f"要求 ≥{outside_min} in，{len(topbot_bad)} 页不足",
                pages=[p for p, *_ in topbot_bad][:50], fix=f"上下边距调到 ≥{outside_min} in"))

        if odd_inners and even_inners:
            a, b = sum(odd_inners) / len(odd_inners), sum(even_inners) / len(even_inners)
            if abs(a - b) > 0.1:
                report.findings.append(Finding(
                    "镜像页边距", "WARN",
                    f"奇数页内边距均值 {a:.3f} in，偶数页 {b:.3f} in，差 {abs(a-b):.3f} in",
                    fix="开启『对称页边距 / Mirror margins』，否则奇偶页装订线会一边宽一边窄"))
            else:
                report.findings.append(Finding("镜像页边距", "PASS", f"奇偶内边距接近（{a:.3f} / {b:.3f} in）"))

    # 字体嵌入
    rc, fonts = run(["pdffonts", path])
    if rc == 0:
        lines = fonts.strip().splitlines()
        rows = lines[2:] if len(lines) > 2 else []
        not_emb = []
        for r in rows:
            parts = r.split()
            if len(parts) >= 5 and parts[-5] == "no":
                not_emb.append(parts[0])
        if not_emb:
            report.findings.append(Finding(
                "字体嵌入", "FAIL", f"{len(not_emb)} 个字体未嵌入：{', '.join(not_emb[:8])}",
                fix="PDF 导出时勾选『嵌入所有字体』；Word: 另存为→选项→PDF 选项→符合 ISO 19005-1(PDF/A)"))
        elif rows:
            report.findings.append(Finding("字体嵌入", "PASS", f"共 {len(rows)} 个字体，全部已嵌入"))

    # 图片 DPI
    rc, imgs = run(["pdfimages", "-list", path])
    if rc == 0:
        low = []
        for line in imgs.splitlines():
            m2 = re.match(r"\s*\d+\s+\d+\s+(\w+)\s+(\d+)\s+(\d+).*?\s+([\d.]+)\s+([\d.]+)\s*$", line)
            if m2:
                xppi, yppi = float(m2.group(4)), float(m2.group(5))
                if 0 < min(xppi, yppi) < 300:
                    low.append((int(m2.group(2)), round(min(xppi, yppi))))
        if low:
            report.findings.append(Finding(
                "图片分辨率", "WARN", f"{len(low)} 张图片 <300 DPI（KDP 印刷建议 300 DPI）",
                fix="替换为高分辨率原图；放大低分辨率图不会提升实际 DPI（印刷会糊）"))
        elif "image" in imgs.lower():
            report.findings.append(Finding("图片分辨率", "PASS", "所有位图 ≥300 DPI"))


def render(report: Report, as_json: bool) -> int:
    fails = [f for f in report.findings if f.severity == "FAIL"]
    warns = [f for f in report.findings if f.severity == "WARN"]
    if as_json:
        print(json.dumps({
            "file": report.file, "pages": report.pages, "page_size_in": report.page_size_in,
            "trim": report.trim, "has_bleed": report.has_bleed, "sampled": report.sampled,
            "pass": not fails, "fail_count": len(fails), "warn_count": len(warns),
            "specs_source": report.specs_source,
            "findings": [asdict(f) for f in report.findings],
        }, ensure_ascii=False, indent=1))
        return 0 if not fails else 1

    print(f"\nKDP 印刷合规检查  {report.file}")
    print(f"页数 {report.pages} | 页面 {report.page_size_in} in | trim {report.trim} | "
          f"{'含' if report.has_bleed else '不含'}出血{' | 抽样' if report.sampled else ''}")
    print("-" * 78)
    order = {"FAIL": 0, "WARN": 1, "PASS": 2, "INFO": 3}
    for f in sorted(report.findings, key=lambda x: order.get(x.severity, 9)):
        icon = {"FAIL": "✗", "WARN": "!", "PASS": "✓", "INFO": "i"}[f.severity]
        print(f"{icon} [{f.severity:<4}] {f.rule}: {f.detail}")
        if f.pages:
            print(f"          页码：{f.pages[:20]}{' …' if len(f.pages) > 20 else ''}")
        if f.fix:
            print(f"          修复：{f.fix}")
    print("-" * 78)
    print(f"结论：{'通过' if not fails else '不通过'}（{len(fails)} FAIL / {len(warns)} WARN）")
    print(f"规则来源：{report.specs_source}")
    return 0 if not fails else 1


def _pause_if_double_click() -> None:
    """Windows 上双击或拖放运行时，控制台窗口会在程序退出后立刻关闭，
    用户根本看不到结果。这里在真正的终端里等一下回车（管道/重定向时不阻塞）。"""
    if os.name != "nt":
        return
    try:
        if sys.stdin and sys.stdin.isatty():
            input("\nPress Enter to close...")
    except (EOFError, KeyboardInterrupt):
        pass


USAGE_HINT = """KDP Print Compliance Checker

  Drag a PDF file onto this window to check it, or run:

    {exe} <file.pdf>              check and print the report
    {exe} <file.pdf> --json       machine-readable output
    {exe} <file.pdf> --trim 6x9   force trim size (for PDFs that already have bleed)
    {exe} <file.pdf> --sample 80  sample at most 80 pages (0 = all)

  Nothing is uploaded. The file is read locally and never leaves this computer.
"""


def main() -> int:
    # Windows 控制台默认 cp936，直接 print 中文会变成乱码。
    # reconfigure 到 UTF-8 后至少不会花屏；真正面向国际买家时输出用英文。
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass

    exe = os.path.basename(sys.argv[0]) or "KDPCheck.exe"

    # 双击运行（无参数）：给提示而不是让 argparse 报错闪一下就没了
    if len(sys.argv) == 1:
        print(USAGE_HINT.format(exe=exe))
        _pause_if_double_click()
        return 2

    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--trim", help="强制 trim 尺寸，如 6x9（用于已含出血的 PDF）")
    ap.add_argument("--sample", type=int, default=0, help="抽样页数上限；0=全量")
    args = ap.parse_args()

    if not os.path.isfile(args.pdf):
        print(f"File not found: {args.pdf}", file=sys.stderr)
        _pause_if_double_click()
        return 2

    if not _bin("pdfinfo"):
        print("检查器自身故障：缺少 poppler-utils（pdfinfo/pdffonts/pdfimages）", file=sys.stderr)
        _pause_if_double_click()
        return 9  # 独立退出码：自身故障 ≠ 文件不合规
    report = Report(file=args.pdf)
    try:
        check(report, args.pdf, args.trim, args.sample or None)
    except Exception as e:  # noqa: BLE001
        print(f"检查器自身故障：{type(e).__name__}: {e}", file=sys.stderr)
        _pause_if_double_click()
        return 9
    rc = render(report, args.json)
    _pause_if_double_click()
    return rc


if __name__ == "__main__":
    sys.exit(main())
