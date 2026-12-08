#!/usr/bin/env python3
"""fixtures 判定矩阵验证：每个样本的期望结果必须是确定的。

跑法：env -u PYTHONPATH <venv>/python3 run_fixtures_test.py
退出码 0 = 全绿；1 = 有断言不符；9 = 自身故障
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CHECK = os.path.join(HERE, "kdp_check.py")

# (文件, 期望 rc, 期望必须命中的规则名, 说明)
CASES = [
    ("good_6x9.pdf", 0, [], "全合规模板"),
    ("bad_gutter_6x9.pdf", 1, ["装订线（内边距）"], "内边距 0.20 < 0.375"),
    ("bad_trim.pdf", 1, ["页面尺寸"], "7x9.5 非 KDP 标准 trim"),
    ("bleed_6x9.pdf", 0, [], "6.125x9.25 含出血合规"),
    ("no_embed.pdf", 1, ["字体嵌入"], "Helvetica 未嵌入"),
    ("few_pages.pdf", 1, ["页数"], "20 页 < 24"),
]


def run_one(name: str):
    path = os.path.join(HERE, "fixtures", name)
    p = subprocess.run([sys.executable, CHECK, path, "--json"],
                       capture_output=True, text=True, timeout=300)
    try:
        data = json.loads(p.stdout)
    except Exception:
        return p.returncode, None, p.stdout + p.stderr
    return p.returncode, data, ""


def main() -> int:
    ok_all = True
    print(f"{'样本':<22}{'期望':<6}{'实际':<6}{'FAIL 规则':<34}结论")
    print("-" * 96)
    for name, want_rc, want_rules, note in CASES:
        rc, data, err = run_one(name)
        if data is None:
            print(f"{name:<22}{want_rc:<6}{'ERR':<6}{'':<34}检查器崩溃：{err[:60]}")
            ok_all = False
            continue
        got_rules = [f["rule"] for f in data["findings"] if f["severity"] == "FAIL"]
        rc_ok = rc == want_rc
        rules_ok = all(any(w in g for g in got_rules) for w in want_rules) if want_rules else True
        # 负例额外要求：不能出现「本该合规却报 FAIL」的情况
        extra_ok = True if want_rules else (len(got_rules) == 0)
        ok = rc_ok and rules_ok and extra_ok
        ok_all &= ok
        print(f"{name:<22}{want_rc:<6}{rc:<6}{','.join(got_rules) or '（无）':<34}{'✓ ' + note if ok else '✗ 不符合'}")
    print("-" * 96)
    print("判定矩阵：" + ("全部符合" if ok_all else "存在不符，需修正断言"))
    return 0 if ok_all else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        print(f"测试自身故障：{type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(9)
