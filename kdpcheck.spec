# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec —— 打出 Windows 单文件 exe。

两个版本靠 BUILD_EDITION 环境变量区分（不写授权代码，物理隔离更可靠）：
  basic  → 只打包 specs/kdp_paperback.json（KDP 内文检查）
  pro    → 打包 specs/ 下全部规范（KDP + PDF/A + EPUB3）

poppler（pdfinfo / pdffonts / pdfimages）整个塞进包里，
用户双击就能跑，不需要自己装任何东西。
"""
import os
from pathlib import Path

ROOT = Path(SPECPATH)
EDITION = os.environ.get("BUILD_EDITION", "basic").lower()
assert EDITION in ("basic", "pro"), f"BUILD_EDITION must be basic|pro, got {EDITION}"

EXE_NAME = "KDPCheck" if EDITION == "basic" else "SpecCheck"

# ---- 规范文件：basic 只给 KDP，pro 给全部 ----
if EDITION == "basic":
    spec_files = [ROOT / "specs" / "kdp_paperback.json"]
else:
    spec_files = sorted((ROOT / "specs").glob("*.json"))
missing = [p for p in spec_files if not p.exists()]
assert not missing and spec_files, f"spec files missing: {missing}"

datas = [(str(p), "specs") for p in spec_files]

# ---- 演示用 PDF（让用户开箱就能验证工具能跑）----
demo = ROOT / "fixtures" / "bad_gutter_6x9.pdf"
if demo.exists():
    datas.append((str(demo), "samples"))

# ---- poppler：CI 会先把它解压到 build/poppler ----
# 用 datas 而不是 binaries：binaries 会让 PyInstaller 递归解析每个 dll 的依赖
# （poppler-glib.dll 依赖 glib/gobject/gio，解析不出来会报警告），而且我们只需要
# 那几个命令行 exe 本身。原样复制到 _MEIPASS/poppler/ 后，Windows 加载 dll 时
# 会先找 exe 同目录，pdfinfo.exe 自然能找到自己的 poppler.dll。
poppler = ROOT / "build" / "poppler"
if poppler.exists():
    poppler_files = [p for p in poppler.rglob("*") if p.is_file()]
    if not poppler_files:
        raise SystemExit(f"poppler dir exists but empty: {poppler}")
    if not (poppler / "pdfinfo.exe").exists():
        raise SystemExit(f"pdfinfo.exe not in {poppler}")
    datas += [(str(p), "poppler") for p in poppler_files]
    print(f"poppler: {len(poppler_files)} files bundled as data")
else:
    print("WARNING: build/poppler not found — exe will need system poppler on PATH")

a = Analysis(
    [str(ROOT / "kdp_check.py")],
    pathex=[str(ROOT)],
    binaries=[],          # poppler 走 datas，见上面的注释
    datas=datas,
    hiddenimports=["check", "pypdf", "pdfplumber"],
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "PIL", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=EXE_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,          # 命令行工具，必须有控制台窗口
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
