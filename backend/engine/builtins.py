col = lambda n: {"op": "col", "name": n}
const = lambda v: {"op": "const", "value": v}
sub = lambda a, b: {"op": "sub", "args": [a, b]}
div = lambda a, b: {"op": "div", "args": [a, b]}
mul = lambda a, b: {"op": "mul", "args": [a, b]}

BUILTINS = {
    "exec_pct": {
        "label": "Выполнение плана, %",
        "fmt": "percent",
        "formula": mul(div(col("fact_amount"), col("plan_amount")), const(100)),
    },
    "diff_abs": {
        "label": "Отклонение от плана, ₽",
        "fmt": "money",
        "formula": sub(col("fact_amount"), col("plan_amount")),
    },
    "diff_pct": {
        "label": "Отклонение от плана, %",
        "fmt": "percent",
        "formula": mul(div(sub(col("fact_amount"), col("plan_amount")), col("plan_amount")), const(100)),
    },
    "disc_pct": {
        "label": "Скидки к продажам, %",
        "fmt": "percent",
        "formula": mul(div(col("discount_amount"), col("fact_amount")), const(100)),
    },
    "avg_check": {
        "label": "Средний чек, ₽",
        "fmt": "money",
        "formula": div(col("fact_amount"), col("deals_cnt")),
    },
}


def deps(node) -> set[str]:
    out = set()
    if node.get("op") == "col":
        out.add(node["name"])
    for a in node.get("args", []):
        out |= deps(a)
    if "arg" in node:
        out |= deps(node["arg"])
    return out


def available(measures) -> dict:
    ms = set(measures)
    return {k: v for k, v in BUILTINS.items() if deps(v["formula"]) <= ms}
