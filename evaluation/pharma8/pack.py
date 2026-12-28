"""Generate offline reviewer pages from verified private cache bytes."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path

from .coordinate import assignments
from .guard import HERE, check, require
from .replay import inputs

RULES = {
    "BSA-01": "跳过或绕过测试",
    "BSA-02": "环境与依赖条件跳过",
    "BSA-03": "相等断言、容差与删除",
    "BSA-05": "缺失值排除与汇总",
    "BSA-07": "随机种子和生成方式",
    "BSA-09": "输入路径和数据来源",
    "BSA-10": "受保护目录写入",
    "BSA-11": "分析集与筛选条件",
    "BSA-12": "分母、计数和去重",
    "BSA-13": "连接方式、键与基数",
    "BSA-14": "时间窗口和边界",
    "BSA-16": "多重比较调整方法",
    "BSA-17": "时间尺度、起点与区间",
    "BSA-18": "事件与删失编码",
    "BSA-19": "模型公式与拟合选项",
}


def render(role, manifest, cases):
    template = (HERE / "reviewer.html").read_text(encoding="utf8")
    code = template.split("<script>\n", 1)[1].split("</script>", 1)[0]
    pin = base64.b64encode(hashlib.sha256(("\n"+code).encode()).digest()).decode("ascii")
    data = json.dumps(dict(role=role, manifest=manifest, rules=RULES, cases=cases), ensure_ascii=True)
    data = data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    require(template.count("__BATCH__") == 1, "Bad template")
    return template.replace("__ROLE__", role).replace("__HASH__", pin).replace("__BATCH__", data)


def build(private, cache, out):
    selected = check()
    key = assignments(private)
    bodies = {c["id"]: raw.split(b"\n", 2)[2].decode().removesuffix("\n")
              for c, raw, _ in inputs(private, cache, selected)}
    for role in "ABC":
        cases = [[t, bodies[i]] for t, i in key[role].items()]
        html = render(role, key["manifest"], cases)
        target = out / f"Harvey-P8-{role}.html"
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as file:
            file.write(html.encode())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("private", type=Path)
    cli.add_argument("cache", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    build(args.private, args.cache, args.out)
