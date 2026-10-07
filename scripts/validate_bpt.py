#!/usr/bin/env python3
"""
validate_bpt.py — проверка целостности шаблона бизнес-процесса.

Битрикс не проверяет ссылки при сохранении. Шаблон со ссылкой на удалённую
активити или на необъявленную константу сохранится, импортируется и
запустится — просто подставит пустую строку. Письмо уйдёт с дыркой,
согласующий не назначится, и никакой ошибки в журнале не будет.

Поэтому проверяем не форму узла, а ссылки.

Использование:
    python validate_bpt.py файл.bpt [файл2.bpt ...]
    python validate_bpt.py --all  файл.bpt     показать и выключенные находки
    python validate_bpt.py --json файл.bpt

Код возврата: 0 — чисто, 1 — есть ошибки в активных ветках.
"""

import io
import json
import re
import sys
import os

# Windows отдаёт cp1251 в stdout и превращает кириллицу в мусор.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
else:  # pragma: no cover
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bpt import load, walk_active, roots, children  # noqa: E402

# {=Источник:тело} и {=Источник:тело > модификатор}
EXPR = re.compile(r"\{=\s*([A-Za-z0-9_]+)\s*:\s*([^}>]+?)\s*(?:>\s*([^}]*?))?\s*\}")
ACTIVITY_NAME = re.compile(r"^A\d+_\d+_\d+_\d+$")

# Старая запись модификатора приклеена к имени через подчёркивание:
# {=Variable:Approver_printable} вместо {=Variable:Approver > printable}.
# Регистр гуляет: у полей документа встречается _PRINTABLE.
LEGACY_SUFFIXES = ("_printable", "_friendly", "_shortlink", "_int",
                   "_string", "_user", "_date")

KNOWN_SOURCES = {"Document", "Variable", "Constant", "Template", "Workflow",
                 "System", "GlobalConst", "GlobalVar", "User"}

# Встречается при пустом PARAMETERS — похоже на встроенное значение,
# а не на объявленный параметр. На портале не подтверждено.
BUILTIN_TEMPLATE_REFS = {"TargetUser"}

# В mixedcondition поле object обычно содержит имя активити, но не всегда:
# встречается "Document". Такие значения ссылками не считаем.
NON_ACTIVITY_OBJECTS = KNOWN_SOURCES | {"Variables", "Constants"}


def strip_legacy(name: str, declared: set) -> str:
    if name in declared:
        return name
    low = name.lower()
    for suf in LEGACY_SUFFIXES:
        if low.endswith(suf) and name[: -len(suf)] in declared:
            return name[: -len(suf)]
    return name


# --------------------------------------------------------------- сбор фактов

def collect(tpl):
    nodes = [(p, n, a) for p, _, n, a in walk_active(tpl)]
    return {
        "nodes": nodes,
        "names": {n.get("Name") for _, n, _ in nodes},
        "states": {n.get("Name") for _, n, _ in nodes if n.get("Type") == "StateActivity"},
        "variables": set((tpl.get("VARIABLES") or {}).keys()),
        "constants": set((tpl.get("CONSTANTS") or {}).keys()),
        "parameters": set((tpl.get("PARAMETERS") or {}).keys()),
        "fields": set((tpl.get("DOCUMENT_FIELDS") or {}).keys()),
    }


def iter_expressions(nodes):
    for path, node, active in nodes:
        blob = json.dumps(node.get("Properties") or {}, ensure_ascii=False, default=str)
        for src, body, mod in EXPR.findall(blob):
            yield path, node, active, src, body.strip(), (mod or "").strip()


def _row_first(row):
    """Первое поле строки условия. Ключ бывает и строкой, и целым."""
    if not isinstance(row, dict):
        return None
    for key in ("0", 0):
        if key in row:
            return str(row[key])
    return None


def bare_variable_reads(nodes):
    """
    Переменные читаются не только через {=Variable:x}.

    В propertyvariablecondition имя переменной лежит голым в поле "0" строки
    условия. Проверка, не знающая об этом, объявляет рабочие флаги мёртвыми:
    именно так FO_need и RUK_need попадали в отчёт как непрочитанные, хотя на
    них построены целые ветки согласования.
    """
    reads = set()
    for _, node, _ in nodes:
        props = node.get("Properties") or {}

        cond = props.get("propertyvariablecondition")
        if isinstance(cond, dict):
            for row in cond.values():
                name = _row_first(row)
                if name:
                    reads.add(name)

        mixed = props.get("mixedcondition")
        if isinstance(mixed, dict):
            for row in mixed.values():
                if isinstance(row, dict) and str(row.get("object", "")).startswith("Variable"):
                    reads.add(str(row.get("field", "")))

        if node.get("Type") == "ForEachActivity" and props.get("Variable"):
            reads.add(str(props["Variable"]))

    return reads


def variable_writes(nodes):
    """Переменные, в которые пишет SetVariableActivity — ключи VariableValue."""
    writes = set()
    for _, node, _ in nodes:
        if node.get("Type") != "SetVariableActivity":
            continue
        vv = (node.get("Properties") or {}).get("VariableValue")
        if isinstance(vv, dict):
            writes |= {str(k) for k in vv.keys()}
    return writes


# ------------------------------------------------------------------ проверка

def validate(tpl):
    """
    Вернуть список находок: (уровень, код, путь, активна, сообщение).

    Признак активности важен: дефект внутри выключенного блока сегодня не
    стреляет, но сработает, как только блок включат обратно. Смешивать это
    с текущими поломками нельзя.
    """
    ctx = collect(tpl)
    variable_names = ctx["variables"] | ctx["parameters"]
    out = []

    def add(level, code, path, active, msg):
        out.append((level, code, path, active, msg))

    # --- структура
    seen = {}
    for path, node, active in ctx["nodes"]:
        if "Type" not in node or "Name" not in node:
            add("ERROR", "NODE_SHAPE", path, active, "у узла нет Type или Name")
            continue
        nm = node["Name"]
        if nm in seen:
            add("ERROR", "DUP_NAME", path, active, f"имя {nm} уже занято узлом {seen[nm]}")
        seen[nm] = path
        ch = children(node)
        if ch:
            keys = sorted(int(k) for k in ch.keys())
            if keys != list(range(len(keys))):
                add("WARN", "CHILD_KEYS", path, active, f"ключи Children не сплошные: {keys}")

    if not roots(tpl):
        add("ERROR", "NO_ROOT", "", True, "в TEMPLATE нет корневого узла")
        return out

    # --- ссылки в выражениях
    for path, node, active, src, body, mod in iter_expressions(ctx["nodes"]):
        title = (node.get("Properties") or {}).get("Title", "")
        where = f"«{title}»: " if title else ""

        if ACTIVITY_NAME.match(src):
            if src not in ctx["names"]:
                add("ERROR", "DEAD_ACTIVITY_REF", path, active,
                    f"{where}ссылка на активити {src}, которой нет в шаблоне")
            continue

        if src == "Variable":
            nm = strip_legacy(body, variable_names)
            if nm not in variable_names:
                add("ERROR", "UNDECLARED_VAR", path, active,
                    f"{where}имя {nm} не объявлено в VARIABLES или PARAMETERS")
        elif src == "Constant":
            nm = strip_legacy(body, ctx["constants"])
            if nm not in ctx["constants"]:
                add("ERROR", "UNDECLARED_CONST", path, active,
                    f"{where}константа {nm} не объявлена в CONSTANTS")
        elif src == "Template":
            nm = strip_legacy(body, ctx["parameters"])
            if nm not in ctx["parameters"] and nm not in BUILTIN_TEMPLATE_REFS:
                add("WARN", "UNKNOWN_PARAM", path, active,
                    f"{where}параметр {nm} не объявлен в PARAMETERS")
        elif src == "Document":
            nm = strip_legacy(body, ctx["fields"])
            if ctx["fields"] and nm not in ctx["fields"]:
                add("WARN", "UNKNOWN_DOC_FIELD", path, active,
                    f"{where}поле документа {nm} отсутствует в DOCUMENT_FIELDS")
        elif src not in KNOWN_SOURCES:
            add("WARN", "UNKNOWN_SOURCE", path, active,
                f"{where}незнакомый источник {{={src}:...}}")

    # --- ссылки на активити внутри mixedcondition
    for path, node, active in ctx["nodes"]:
        mixed = (node.get("Properties") or {}).get("mixedcondition")
        if not isinstance(mixed, dict):
            continue
        for row in mixed.values():
            if not isinstance(row, dict):
                continue
            obj = str(row.get("object", ""))
            if not obj or obj in NON_ACTIVITY_OBJECTS:
                continue
            if obj not in ctx["names"]:
                add("ERROR", "DEAD_ACTIVITY_REF", path, active,
                    f"условие ссылается на активити {obj}, которой нет в шаблоне")

    # --- переходы машины состояний
    root_path, root, root_active = ctx["nodes"][0]
    if root.get("Type") == "StateMachineWorkflowActivity":
        def check_state(properties, key, code, path, active):
            # Пропуск свойства и пустая строка сохраняют прежнее поведение.
            # Явный null, boolean, число или массив — неверное имя состояния.
            if key not in properties:
                return
            value = properties[key]
            if not isinstance(value, str):
                add("ERROR", code, path, active, f"{key} должен быть строкой")
            elif value != "" and value not in ctx["states"]:
                add("ERROR", code, path, active,
                    f"{key}={value} не соответствует ни одному StateActivity")

        check_state(root.get("Properties") or {}, "InitialStateName",
                    "BAD_INITIAL_STATE", root_path, root_active)
        for path, node, active in ctx["nodes"]:
            if node.get("Type") == "SetStateActivity":
                check_state(node.get("Properties") or {}, "TargetStateName",
                            "BAD_STATE_TARGET", path, active)

    # --- жизнь переменных и констант
    reads = bare_variable_reads(ctx["nodes"])
    const_reads = set()
    for _, _, _, src, body, _ in iter_expressions(ctx["nodes"]):
        if src == "Variable":
            reads.add(strip_legacy(body, variable_names))
        if src == "Constant":
            const_reads.add(strip_legacy(body, ctx["constants"]))
    writes = variable_writes(ctx["nodes"])

    for nm in sorted(ctx["variables"]):
        if nm in reads:
            continue
        if nm in writes:
            # Записывают и не читают. Ровно так выглядит неполная правка:
            # флаг завели, к логике не подключили.
            add("WARN", "WRITE_ONLY_VAR", "", True,
                f"переменная {nm} записывается, но нигде не читается")
        else:
            add("WARN", "UNUSED_VAR", "", True,
                f"переменная {nm} объявлена, но не читается и не записывается")

    for nm in sorted(ctx["constants"] - const_reads):
        add("WARN", "UNUSED_CONST", "", True,
            f"константа {nm} объявлена, но нигде не читается")

    return out


# -------------------------------------------------------------------- вывод

def main():
    as_json = "--json" in sys.argv
    show_all = "--all" in sys.argv
    paths = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not paths:
        print(__doc__)
        return 2

    failed = False
    report = {}
    for path in paths:
        findings = validate(load(path))
        report[path] = [
            {"level": lvl, "code": code, "path": p, "active": act, "message": msg}
            for lvl, code, p, act, msg in findings
        ]

        live = [f for f in findings if f[0] == "ERROR" and f[3]]
        dormant = [f for f in findings if f[0] == "ERROR" and not f[3]]
        warns = [f for f in findings if f[0] == "WARN"]
        failed = failed or bool(live)

        if as_json:
            continue

        print(f"\n=== {os.path.basename(path)}")
        print(f"    ошибок в рабочих ветках:     {len(live)}")
        print(f"    ошибок в выключенных ветках: {len(dormant)}")
        print(f"    предупреждений:              {len(warns)}")

        for group, title in ((live, "ОШИБКИ В РАБОЧИХ ВЕТКАХ — исполняются сейчас"),
                             (dormant, "ОШИБКИ В ВЫКЛЮЧЕННЫХ ВЕТКАХ — выстрелят при включении"),
                             (warns, "ПРЕДУПРЕЖДЕНИЯ")):
            if not group:
                continue
            if group is dormant and not show_all:
                print(f"\n  {title}: {len(group)}. Показать: --all")
                continue
            print(f"\n  {title}")
            for _, code, p, _, msg in group:
                print(f"    {code:20} {p or '—':24} {msg}")

    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
