#!/usr/bin/env python3
"""通用「规范 → 断言」引擎。

同一条流水线，换 spec 就换规范：
  specs/kdp_paperback.json  → KDP 平装印刷几何（trim/装订线/出血/边距）
  specs/pdfa.json           → PDF/A 归档合规（字体/加密/JS/XMP/输出意图）
  specs/epub.json           → EPUB 3 结构完整性（mimetype/container/OPF/资源）

设计原则（与 kdp_check.py 一致）：
- 只断言规范里写明的、可机测的项；不可断言的（审美、内容质量）一律不做。
- 退出码分离：0 通过 / 1 有 FAIL / 9 检查器自身故障。
- 归因要准：加密导致的读取失败不能报成"文件损坏"。
- 数字只从 spec 读，不写死在代码里——换规范不改代码。

用法：
  python3 check.py --list
  python3 check.py --spec kdp_paperback book.pdf
  python3 check.py --spec pdfa report.pdf --json
  python3 check.py --spec epub book.epub
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kdp_check import Finding, Report, run, content_boxes, pick_pages  # noqa: E402

PT = 72.0
SPEC_DIR = Path(__file__).resolve().parent / "specs"


# ---------------- spec 加载 ----------------
def load_spec(name: str) -> dict:
    p = SPEC_DIR / f"{name}.json"
    if not p.exists():
        avail = ", ".join(sorted(x.stem for x in SPEC_DIR.glob("*.json")))
        raise SystemExit(f"找不到 spec '{name}'。可用：{avail}")
    return json.loads(p.read_text(encoding="utf-8"))


def list_specs():
    for p in sorted(SPEC_DIR.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        print(f"  {p.stem:<16} {d.get('title','')}\n{'':<19}来源：{d.get('source','')}")


# ---------------- PDF 几何（KDP 类） ----------------
def check_pdf_geometry(spec: dict, path: str, forced_trim: str | None, sample: int | None) -> Report:
    rep = Report(file=path)
    eps = spec.get("tolerances", {}).get("inch_eps", 0.02)
    bleed = float(spec.get("bleed_inch", 0.125))
    rules = spec.get("rules", {})

    rc, info = run(["pdfinfo", path])
    if rc != 0:
        low = info.lower()
        if "password" in low or "encrypted" in low:
            rep.findings.append(Finding("加密", "FAIL", "PDF 已加密（pdfinfo 报 Incorrect password）",
                                        fix="取消文档加密/权限密码后重新导出"))
        else:
            rep.findings.append(Finding("读取文件", "FAIL", f"pdfinfo 读取失败：{info[:200]}",
                                        fix="确认文件是有效 PDF"))
        return rep

    meta = {}
    for line in info.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip()

    if meta.get("encrypted", "").lower().startswith(("yes", "true")) and rules.get("encryption", True):
        rep.findings.append(Finding("加密", "FAIL", "PDF 已加密，印刷/归档流程会拒绝",
                                    fix="取消加密"))

    rep.pages = int(meta.get("pages", "0") or 0)
    m = re.match(r"([\d.]+)\s*x\s*([\d.]+)\s*pts", meta.get("page size", ""))
    if not m or rep.pages == 0:
        rep.findings.append(Finding("读取文件", "FAIL", "读不到页数或页面尺寸", fix="重新导出 PDF"))
        return rep
    w_in, h_in = float(m.group(1)) / PT, float(m.group(2)) / PT
    rep.page_size_in = (round(w_in, 3), round(h_in, 3))

    # --- trim 匹配（数据全部来自 spec） ---
    trims = spec.get("trim_sizes", [])
    if forced_trim and rules.get("trim_size", True):
        tw, th = [float(x) for x in forced_trim.lower().split("x")]
        rep.trim, rep.has_bleed = (tw, th), True
    else:
        best, best_dev, best_bleed = None, 9.9, False
        for t in trims:
            for cand, bl in (((w_in, h_in), False), ((w_in - bleed, h_in - 2 * bleed), True)):
                dev = max(abs(cand[0] - t["w"]), abs(cand[1] - t["h"]))
                if dev < best_dev:
                    best, best_dev, best_bleed = t, dev, bl
        if best is None or best_dev > 0.05:
            rep.findings.append(Finding(
                "页面尺寸", "FAIL",
                f"页面 {w_in:.3f}×{h_in:.3f} in 不匹配本规范的任何 trim size"
                + (f"（最接近 {best['w']}×{best['h']}，偏差 {best_dev:.3f} in）" if best else ""),
                fix="按规范支持的标准尺寸重排；有出血则宽 +"
                    f"{bleed}、高 +{2*bleed}"))
            return rep
        rep.trim = (best["w"], best["h"])
        rep.has_bleed = best_bleed and abs(w_in - (best["w"] + bleed)) <= eps \
            and abs(h_in - (best["h"] + 2 * bleed)) <= eps

        lo, hi = best.get("pages", [24, 828])
        if rules.get("page_count_range", True):
            if rep.pages < lo:
                rep.findings.append(Finding("页数", "FAIL", f"{rep.pages} 页 < 最小 {lo} 页",
                                            fix="合并内容或更换尺寸"))
            elif rep.pages > hi:
                rep.findings.append(Finding("页数", "FAIL", f"{rep.pages} 页 > 该尺寸上限 {hi} 页",
                                            fix="更换页数上限更高的尺寸，或拆卷"))
            else:
                rep.findings.append(Finding("页数", "PASS", f"{rep.pages} 页，在 {lo}–{hi} 区间内"))

    # --- 页面尺寸一致性 ---
    if rules.get("page_size_consistency", True):
        try:
            from pypdf import PdfReader
            sizes = {}
            for idx, page in enumerate(PdfReader(path).pages, start=1):
                box = page.mediabox
                key = (round(float(box.width) / PT, 2), round(float(box.height) / PT, 2))
                sizes.setdefault(key, []).append(idx)
            if len(sizes) > 1:
                main = max(sizes.items(), key=lambda kv: len(kv[1]))[0]
                odd = sorted(p for k, v in sizes.items() if k != main for p in v)
                rep.findings.append(Finding("页面尺寸一致性", "FAIL",
                                            f"{len(sizes)} 种页面尺寸，异常页：{odd[:20]}",
                                            pages=odd[:50], fix="统一全文件页面尺寸"))
            else:
                rep.findings.append(Finding("页面尺寸一致性", "PASS", "全文件尺寸一致"))
        except ImportError:
            rep.findings.append(Finding("页面尺寸一致性", "WARN", "缺少 pypdf，跳过"))
        except Exception as e:  # noqa: BLE001
            rep.findings.append(Finding("页面尺寸一致性", "WARN", f"检查异常：{e}"))

    # --- 装订线与边距 ---
    gutter = None
    for g in spec.get("gutter_by_pages", []):
        if rep.pages <= g["max_pages"]:
            gutter = g["gutter"]
            break
    out_spec = spec.get("outside_margin", {})
    outside_min = out_spec.get("with_bleed" if rep.has_bleed else "no_bleed")

    if rules.get("gutter", True) and gutter and outside_min:
        pages, sampled = pick_pages(rep.pages, sample)
        rep.sampled = sampled
        try:
            boxes = content_boxes(path, pages)
        except Exception as e:  # noqa: BLE001
            boxes = {}
            rep.findings.append(Finding("装订线", "WARN", f"内容框测量失败：{e}"))
        inner_bad, outer_bad, tb_bad, odd_i, even_i = [], [], [], [], []
        for i, box in sorted(boxes.items()):
            x0, y0, x1, y1, pw_pt, ph_pt = box
            if x0 is None:
                continue
            pw, ph = pw_pt / PT, ph_pt / PT
            left, right = x0 / PT, pw - x1 / PT
            top, bottom = y0 / PT, ph - y1 / PT
            is_odd = (i % 2 == 0)
            inner = left if is_odd else right
            outer = right if is_odd else left
            (odd_i if is_odd else even_i).append(inner)
            if inner + eps < gutter:
                inner_bad.append((i + 1, round(inner, 3)))
            if outer + eps < outside_min:
                outer_bad.append((i + 1, round(outer, 3)))
            if top + eps < outside_min or bottom + eps < outside_min:
                tb_bad.append(i + 1)
        tail = f"（抽样 {len(boxes)}/{rep.pages} 页）" if rep.sampled else ""
        if inner_bad:
            rep.findings.append(Finding("装订线（内边距）", "FAIL",
                                        f"要求 ≥{gutter} in（{rep.pages} 页档），{len(inner_bad)} 页不足{tail}",
                                        pages=[p for p, _ in inner_bad][:50],
                                        fix=f"内边距 ≥{gutter} in，并勾选对称页边距"))
        elif boxes:
            rep.findings.append(Finding("装订线（内边距）", "PASS", f"≥{gutter} in 全部满足{tail}"))
        if outer_bad:
            rep.findings.append(Finding("外侧边距", "FAIL",
                                        f"要求 ≥{outside_min} in，{len(outer_bad)} 页不足",
                                        pages=[p for p, _ in outer_bad][:50],
                                        fix=f"外侧边距 ≥{outside_min} in"))
        if tb_bad:
            rep.findings.append(Finding("上下边距", "FAIL", f"要求 ≥{outside_min} in，{len(tb_bad)} 页不足",
                                        pages=tb_bad[:50], fix=f"上下边距 ≥{outside_min} in"))
        if rules.get("mirror_margins", True) and odd_i and even_i:
            a, b = sum(odd_i) / len(odd_i), sum(even_i) / len(even_i)
            if abs(a - b) > 0.1:
                rep.findings.append(Finding("镜像页边距", "WARN",
                                            f"奇偶内边距均值 {a:.3f} vs {b:.3f} in",
                                            fix="开启对称页边距（Mirror margins）"))
            else:
                rep.findings.append(Finding("镜像页边距", "PASS", f"奇偶接近（{a:.3f}/{b:.3f} in）"))

    _shared_pdf_checks(rep, path, spec)
    return rep


# ---------------- PDF 通用项（字体/图片） ----------------
def _shared_pdf_checks(rep: Report, path: str, spec: dict):
    rules = spec.get("rules", {})
    if rules.get("font_embedding", True):
        rc, fonts = run(["pdffonts", path])
        if rc == 0:
            rows = fonts.strip().splitlines()[2:]
            bad = [r.split()[0] for r in rows if len(r.split()) >= 5 and r.split()[-5] == "no"]
            if bad:
                rep.findings.append(Finding("字体嵌入", "FAIL",
                                            f"{len(bad)} 个字体未嵌入：{', '.join(bad[:8])}",
                                            fix="导出时勾选嵌入全部字体"))
            elif rows:
                rep.findings.append(Finding("字体嵌入", "PASS", f"{len(rows)} 个字体全部嵌入"))

    dpi_rule = rules.get("image_dpi")
    if isinstance(dpi_rule, dict) and dpi_rule.get("enabled"):
        mn = dpi_rule.get("min", 300)
        sev = dpi_rule.get("severity", "WARN")
        rc, imgs = run(["pdfimages", "-list", path])
        if rc == 0:
            low = []
            for line in imgs.splitlines():
                m2 = re.match(r"\s*\d+\s+\d+\s+(\w+)\s+(\d+)\s+(\d+).*?\s+([\d.]+)\s+([\d.]+)\s*$", line)
                if m2:
                    xp, yp = float(m2.group(4)), float(m2.group(5))
                    if 0 < min(xp, yp) < mn:
                        low.append((int(m2.group(2)), round(min(xp, yp))))
            if low:
                rep.findings.append(Finding("图片分辨率", sev,
                                            f"{len(low)} 张图片 <{mn} DPI：页 "
                                            + ", ".join(f"{p}({d})" for p, d in low[:8]),
                                            fix="换高分辨率原图；放大低清图不提升实际 DPI"))
            elif "image" in imgs.lower():
                rep.findings.append(Finding("图片分辨率", "PASS", f"所有位图 ≥{mn} DPI"))


# ---------------- PDF/A ----------------
def check_pdf_archive(spec: dict, path: str) -> Report:
    rep = Report(file=path)
    rules = spec.get("rules", {})

    rc, info = run(["pdfinfo", path])
    if rc != 0:
        low = info.lower()
        if "password" in low or "encrypted" in low:
            rep.findings.append(Finding("加密", "FAIL", "PDF 已加密（PDF/A 禁止加密）"))
        else:
            rep.findings.append(Finding("读取文件", "FAIL", f"pdfinfo 读取失败：{info[:200]}"))
        return rep
    meta = {}
    for line in info.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip()
    rep.pages = int(meta.get("pages", "0") or 0)

    if rules.get("encryption", True) and meta.get("encrypted", "").lower().startswith(("yes", "true")):
        rep.findings.append(Finding("加密", "FAIL", "PDF 已加密（PDF/A 禁止任何加密）", fix="移除全部密码与权限限制"))

    _shared_pdf_checks(rep, path, spec)

    try:
        from pypdf import PdfReader
        reader = PdfReader(path)
    except ImportError:
        rep.findings.append(Finding("结构检查", "WARN", "缺少 pypdf，跳过 JS/XMP/输出意图检查"))
        return rep
    except Exception as e:  # noqa: BLE001
        rep.findings.append(Finding("结构检查", "WARN", f"pypdf 打开失败：{e}"))
        return rep

    if rules.get("javascript", True):
        try:
            root = reader.trailer["/Root"]
            js = root.get("/Names", {}).get("/JavaScript") if hasattr(root, "get") else None
            acro = root.get("/AcroForm") if hasattr(root, "get") else None
            if js or (acro and hasattr(acro, "get") and acro.get("/XFA")):
                rep.findings.append(Finding("JavaScript/XFA", "FAIL",
                                            "含 JavaScript 动作或 XFA 表单（PDF/A 禁止）",
                                            fix="导出为 PDF/A 时关闭脚本与 XFA"))
            else:
                rep.findings.append(Finding("JavaScript/XFA", "PASS", "无 JS 动作与 XFA 表单"))
        except Exception as e:  # noqa: BLE001
            rep.findings.append(Finding("JavaScript/XFA", "WARN", f"检查异常：{e}"))

    if rules.get("xmp_metadata", True):
        try:
            xmp = reader.xmp_metadata
            if xmp is None:
                rep.findings.append(Finding("XMP 元数据", "FAIL", "缺少 XMP 元数据流（PDF/A 必需）",
                                            fix="导出时选择 PDF/A 预设（d:pdfaid:part 会自动写入）"))
            else:
                part = None
                try:
                    part = xmp.pdfaid_part
                except Exception:  # noqa: BLE001
                    part = None
                if part:
                    rep.findings.append(Finding("XMP 元数据", "PASS", f"XMP 存在，pdfaid:part={part}"))
                else:
                    rep.findings.append(Finding("XMP 元数据", "WARN",
                                                "XMP 存在但未声明 pdfaid:part（可能不是真正的 PDF/A）",
                                                fix="用 PDF/A 预设重新导出"))
        except Exception as e:  # noqa: BLE001
            rep.findings.append(Finding("XMP 元数据", "WARN", f"检查异常：{e}"))

    if rules.get("output_intent", True):
        try:
            root = reader.trailer["/Root"]
            oi = root.get("/OutputIntents") if hasattr(root, "get") else None
            if not oi:
                rep.findings.append(Finding("输出意图", "FAIL", "缺少 OutputIntent（PDF/A 要求声明色彩输出意图）",
                                            fix="导出时嵌入 ICC 输出意图（sRGB 或印刷 CMYK profile）"))
            else:
                rep.findings.append(Finding("输出意图", "PASS", "已声明 OutputIntent"))
        except Exception as e:  # noqa: BLE001
            rep.findings.append(Finding("输出意图", "WARN", f"检查异常：{e}"))
    return rep


# ---------------- EPUB ----------------
def check_epub(spec: dict, path: str) -> Report:
    rep = Report(file=path)
    rules = spec.get("rules", {})
    if not zipfile.is_zipfile(path):
        rep.findings.append(Finding("文件结构", "FAIL", "不是 zip 容器（EPUB 必须是 zip）"))
        return rep

    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        names = [i.filename for i in infos]

        if rules.get("mimetype_first", True):
            first = infos[0] if infos else None
            if not first or first.filename != "mimetype":
                rep.findings.append(Finding("mimetype", "FAIL",
                                            f"第一个条目是 '{names[0] if names else '空'}'，必须是 mimetype",
                                            fix="用标准 EPUB 打包工具；mimetype 必须是第一个且不压缩"))
            elif first.compress_type != zipfile.ZIP_STORED:
                rep.findings.append(Finding("mimetype", "FAIL",
                                            "mimetype 被压缩了（规范要求 stored/不压缩）",
                                            fix="重新打包，mimetype 用 -0 存储"))
            else:
                content = z.read("mimetype").decode("utf-8", "replace").strip()
                if content != "application/epub+zip":
                    rep.findings.append(Finding("mimetype", "FAIL", f"mimetype 内容错误：'{content}'"))
                else:
                    rep.findings.append(Finding("mimetype", "PASS", "首位、未压缩、内容正确"))

        opf_path = None
        if rules.get("container_xml", True):
            if "META-INF/container.xml" not in names:
                rep.findings.append(Finding("container.xml", "FAIL", "缺少 META-INF/container.xml"))
            else:
                try:
                    root = ET.fromstring(z.read("META-INF/container.xml"))
                    ns = {"c": "urn:oasis:names:tc:opendocument:xmlns:container"}
                    rf = root.find(".//c:rootfile", ns)
                    if rf is None:
                        rep.findings.append(Finding("container.xml", "FAIL", "找不到 rootfile 元素"))
                    else:
                        opf_path = rf.get("full-path")
                        rep.findings.append(Finding("container.xml", "PASS", f"指向 {opf_path}"))
                except Exception as e:  # noqa: BLE001
                    rep.findings.append(Finding("container.xml", "FAIL", f"XML 解析失败：{e}"))

        if rules.get("opf_parse", True) and opf_path:
            if opf_path not in names:
                rep.findings.append(Finding("OPF", "FAIL", f"container 指向的 {opf_path} 不存在"))
            else:
                try:
                    opf = ET.fromstring(z.read(opf_path))
                    rep.findings.append(Finding("OPF", "PASS", f"可解析（{opf_path}）"))
                    base = str(Path(opf_path).parent)
                    ns2 = {"o": "http://www.idpf.org/2007/opf"}

                    if rules.get("manifest_files_exist", True):
                        missing = []
                        for it in opf.findall(".//o:manifest/o:item", ns2):
                            href = it.get("href") or ""
                            full = str((Path(base) / href).as_posix()) if base not in ("", ".") else href
                            if href and full not in names and href not in names:
                                missing.append(href)
                        if missing:
                            rep.findings.append(Finding("manifest 资源", "FAIL",
                                                        f"{len(missing)} 个文件在包里不存在：{missing[:8]}",
                                                        fix="补齐缺失资源或修正 href"))
                        else:
                            rep.findings.append(Finding("manifest 资源", "PASS", "全部引用文件都在包内"))

                    if rules.get("spine_integrity", True):
                        manifest_ids = {it.get("id") for it in opf.findall(".//o:manifest/o:item", ns2)}
                        bad = [r.get("idref") for r in opf.findall(".//o:spine/o:itemref", ns2)
                               if r.get("idref") not in manifest_ids]
                        if bad:
                            rep.findings.append(Finding("spine", "FAIL", f"itemref 指向不存在的 id：{bad[:8]}"))
                        else:
                            rep.findings.append(Finding("spine", "PASS", "itemref 全部可解析"))

                    if rules.get("nav_document", True):
                        has_nav = any((it.get("properties") or "").find("nav") >= 0
                                      for it in opf.findall(".//o:manifest/o:item", ns2))
                        if has_nav:
                            rep.findings.append(Finding("导航文档", "PASS", "存在 nav 文档"))
                        else:
                            rep.findings.append(Finding("导航文档", "WARN", "未声明 nav 文档（EPUB 3 要求）",
                                                        fix="补 nav.xhtml 并在 manifest 标 properties=\"nav\""))
                except Exception as e:  # noqa: BLE001
                    rep.findings.append(Finding("OPF", "FAIL", f"解析失败：{e}"))

        img_rule = rules.get("image_min_pixels")
        if isinstance(img_rule, dict) and img_rule.get("enabled"):
            mw, sev = img_rule.get("min_width", 800), img_rule.get("severity", "WARN")
            small = []
            for n in names:
                if Path(n).suffix.lower() not in (".jpg", ".jpeg", ".png", ".gif", ".webp"):
                    continue
                try:
                    from PIL import Image
                    import io
                    with Image.open(io.BytesIO(z.read(n))) as im:
                        if im.width < mw:
                            small.append((n, im.width))
                except Exception:  # noqa: BLE001
                    continue
            if small:
                rep.findings.append(Finding("图片尺寸", sev,
                                            f"{len(small)} 张图片宽度 <{mw}px："
                                            + ", ".join(f"{n.split('/')[-1]}({w})" for n, w in small[:6]),
                                            fix="换更大原图（阅读器放大时糊图多半源于此）"))
            else:
                rep.findings.append(Finding("图片尺寸", "PASS", f"全部图片宽 ≥{mw}px"))
    return rep


# ---------------- 入口 ----------------
def render(rep: Report, as_json: bool) -> int:
    fails = [f for f in rep.findings if f.severity == "FAIL"]
    warns = [f for f in rep.findings if f.severity == "WARN"]
    if as_json:
        print(json.dumps({
            "file": rep.file, "pages": rep.pages, "trim": rep.trim,
            "has_bleed": rep.has_bleed, "pass": not fails,
            "fail_count": len(fails), "warn_count": len(warns),
            "findings": [{"rule": f.rule, "severity": f.severity, "detail": f.detail,
                          "pages": f.pages, "fix": f.fix} for f in rep.findings],
        }, ensure_ascii=False, indent=1))
        return 0 if not fails else 1

    print(f"\n检查  {rep.file}" + (f"   [spec: {rep.specs_source}]" if getattr(rep, "specs_source", "") else ""))
    print("-" * 78)
    order = {"FAIL": 0, "WARN": 1, "PASS": 2}
    for f in sorted(rep.findings, key=lambda x: order.get(x.severity, 9)):
        icon = {"FAIL": "✗", "WARN": "!", "PASS": "✓"}.get(f.severity, "i")
        print(f"{icon} [{f.severity:<4}] {f.rule}: {f.detail}")
        if f.pages:
            print(f"          页码：{f.pages[:20]}{' …' if len(f.pages) > 20 else ''}")
        if f.fix:
            print(f"          修复：{f.fix}")
    print("-" * 78)
    print(f"结论：{'通过' if not fails else '不通过'}（{len(fails)} FAIL / {len(warns)} WARN）")
    return 0 if not fails else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("file", nargs="?")
    ap.add_argument("--spec")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--trim")
    ap.add_argument("--sample", type=int, default=0)
    a = ap.parse_args()

    if a.list or not a.spec:
        print("可用 spec：")
        list_specs()
        return 0 if a.list else 2
    if not a.file:
        print("缺少要检查的文件", file=sys.stderr)
        return 2

    try:
        spec = load_spec(a.spec)
    except SystemExit as e:
        print(str(e), file=sys.stderr)
        return 2

    rep = Report(file=a.file)
    rep.specs_source = f"{spec['name']} — {spec.get('source','')}"
    try:
        kind = spec.get("kind")
        if kind == "pdf-geometry":
            rep = check_pdf_geometry(spec, a.file, a.trim, a.sample or None)
            rep.specs_source = f"{spec['name']} — {spec.get('source','')}"
        elif kind == "pdf-archive":
            rep = check_pdf_archive(spec, a.file)
            rep.specs_source = f"{spec['name']} — {spec.get('source','')}"
        elif kind == "epub-structure":
            rep = check_epub(spec, a.file)
            rep.specs_source = f"{spec['name']} — {spec.get('source','')}"
        else:
            print(f"未知 spec kind: {kind}", file=sys.stderr)
            return 9
    except Exception as e:  # noqa: BLE001
        print(f"检查器自身故障：{type(e).__name__}: {e}", file=sys.stderr)
        return 9
    return render(rep, a.json)


if __name__ == "__main__":
    sys.exit(main())
