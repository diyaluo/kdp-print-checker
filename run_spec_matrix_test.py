#!/usr/bin/env python3
"""跨规范判定矩阵：check.py 三个 spec 的正/负例必须判定正确。

跑法：env -u PYTHONPATH <venv>/python3 run_spec_matrix_test.py
退出码 0 = 全绿；1 = 有断言不符；9 = 自身故障
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CHECK = os.path.join(HERE, "check.py")
F = os.path.join(HERE, "fixtures")

# (文件, spec, 期望 rc, 必须命中的 FAIL 规则(子串), 说明)
CASES = [
    ("good_6x9.pdf", "kdp_paperback", 0, [], "KDP 全合规"),
    ("bad_gutter_6x9.pdf", "kdp_paperback", 1, ["装订线"], "内边距 0.20 < 0.375"),
    ("bad_trim.pdf", "kdp_paperback", 1, ["页面尺寸"], "7x9.5 非标准 trim"),
    ("bleed_6x9.pdf", "kdp_paperback", 0, [], "含出血合规"),
    ("no_embed.pdf", "kdp_paperback", 1, ["字体嵌入"], "Helvetica 未嵌入"),
    ("few_pages.pdf", "kdp_paperback", 1, ["页数"], "20 页 < 24"),
    ("encrypted.pdf", "kdp_paperback", 1, ["加密"], "加密 PDF 归因必须是加密"),
    ("pdfa_compliant.pdf", "pdfa", 0, [], "PDF/A 全合规（含 OutputIntent）"),
    ("pdfa_ok.pdf", "pdfa", 1, ["输出意图"], "gs 转 PDF/A 但缺 OutputIntent"),
    ("no_embed.pdf", "pdfa", 1, ["字体嵌入"], "PDF/A 字体未嵌"),
    ("good.epub", "epub", 0, [], "EPUB 结构完整"),
    ("bad_mimetype.epub", "epub", 1, ["mimetype"], "mimetype 被压缩"),
    ("bad_missing_asset.epub", "epub", 1, ["manifest"], "manifest 引用缺失文件"),
]


def run_one(fname, spec):
    p = subprocess.run([sys.executable, CHECK, "--spec", spec,
                        os.path.join(F, fname), "--json"],
                       capture_output=True, text=True, timeout=300)
    try:
        return p.returncode, json.loads(p.stdout), ""
    except Exception:
        return p.returncode, None, (p.stdout or "") + (p.stderr or "")


def main() -> int:
    ok_all = True
    print(f"{'fixture':<26}{'spec':<15}{'期望':<5}{'实际':<5}{'FAIL 规则':<28}结论")
    print("-" * 100)
    for fname, spec, want_rc, want_rules, note in CASES:
        rc, data, err = run_one(fname, spec)
        if data is None:
            print(f"{fname:<26}{spec:<15}{want_rc:<5}{'ERR':<5}{'':<28}检查器崩溃：{err[:50]}")
            ok_all = False
            continue
        got = [f["rule"] for f in data["findings"] if f["severity"] == "FAIL"]
        rc_ok = rc == want_rc
        rules_ok = all(any(w in g for g in got) for w in want_rules) if want_rules else True
        clean_ok = True if want_rules else (len(got) == 0)
        ok = rc_ok and rules_ok and clean_ok
        ok_all &= ok
        print(f"{fname:<26}{spec:<15}{want_rc:<5}{rc:<5}{','.join(got) or '（无）':<28}{'✓ ' + note if ok else '✗ 不符合'}")
    print("-" * 100)
    print(f"跨规范判定：{len(CASES)} 例，" + ("全部符合" if ok_all else "存在不符"))
    return 0 if ok_all else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        print(f"测试自身故障：{type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(9)
