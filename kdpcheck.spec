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
poppler = ROOT / "build" / "poppler"
binaries = []
if poppler.exists():
    for f in poppler.rglob("*"):
        if f.is_file() and f.suffix.lower() in (".exe", ".dll"):
            binaries.append((str(f), "poppler"))
    if not binaries:
        raise SystemExit(f"poppler dir exists but no exe/dll found: {poppler}")
else:
    print("WARNING: build/poppler not found — exe will need system poppler on PATH")

a = Analysis(
    [str(ROOT / "kdp_check.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=["check"],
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
