"""把 pytest junit 结果里的失败用例写入 GitHub Step Summary。

GitHub Actions 的原始日志需要登录才能查看；run 页的 Summary 是公开的。
CI 里在 always() 步骤调用本脚本，匿名访问者（包括没有仓库权限的自动化）
也能直接看到失败的用例与断言，便于无认证环境定位 CI 失败。

用法: python .github/pytest_summary.py [junit_xml 路径，默认 pytest-results.xml]
"""
import os
import sys
import xml.etree.ElementTree as ET


def main() -> int:
    path = sys.argv[1] if len(sys.argv) > 1 else "pytest-results.xml"
    if not os.path.exists(path):
        return 0
    root = ET.parse(path).getroot()
    sections = []
    for case in root.iter("testcase"):
        for node in case.iter("failure"):
            sections.append(
                f"## {case.get('classname')}.{case.get('name')}\n\n"
                f"```\n{(node.text or '')[-3000:]}\n```"
            )
            # 同时发 ::error 工作流命令 → 变成 check-run annotation，
            # 匿名（未登录）也能通过 Checks API 读到失败用例名与简因
            title = f"{case.get('classname')}.{case.get('name')}"[:200]
            brief = (node.get("message") or node.get("type") or "assertion failed")
            brief = brief.replace("\r", " ").replace("\n", " ")[:300]
            print(f"::error title={title}::{brief}", flush=True)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if sections and summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("## pytest 失败详情\n\n" + "\n\n".join(sections) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
