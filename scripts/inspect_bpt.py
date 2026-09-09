#!/usr/bin/env python3
"""
inspect_bpt.py — разведка шаблона перед правкой.

Шаблоны большие: в боевой выборке до 1100 узлов и 130 КБ JSON. Целиком в
контекст такое грузить не нужно и вредно. Смотри выборочно.

Команды:
    python inspect_bpt.py info    файл.bpt              сводка и диалект
    python inspect_bpt.py tree    файл.bpt [--depth 4]  дерево до глубины
    python inspect_bpt.py find    файл.bpt --type IfElseActivity
                                            --title "маршрут"
                                            --contains "user_boss"
    python inspect_bpt.py node    файл.bpt --path /0/0/6   один узел целиком
    python inspect_bpt.py vars    файл.bpt              переменные и константы
    python inspect_bpt.py code    файл.bpt              все блоки PHP
"""

import argparse
import io
import json
import os
import sys

# Windows отдаёт cp1251 в stdout и превращает кириллицу в мусор.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
else:  # pragma: no cover
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bpt import load, walk_all, at, find, dialect, roots  # noqa: E402


def j(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2, default=str)


def cmd_info(tpl, args):
    d = dialect(tpl)
    print(f"корень              {d['root_type']}")
    print(f"машина состояний    {'да' if d['is_state_machine'] else 'нет'}")
    print(f"узлов               {d['node_count']}")
    print(f"глубина             {d['max_depth']}")
    print(f"ключ Node           {'есть' if d['has_node_key'] else 'нет'}")
    print(f"ключ Activated      {'есть' if d['has_activated_key'] else 'нет'}")
    print(f"запись модификатора {d['modifier_style']}")
    print(f"переменных          {len(tpl.get('VARIABLES') or {})}")
    print(f"констант            {len(tpl.get('CONSTANTS') or {})}")
    print(f"параметров          {len(tpl.get('PARAMETERS') or {})}")
    print(f"полей документа     {len(tpl.get('DOCUMENT_FIELDS') or {})}")
    if d["is_state_machine"]:
        init = (roots(tpl)[0].get("Properties") or {}).get("InitialStateName")
        print("\nстатусы:")
        for path, _, n in walk_all(tpl):
            if n.get("Type") == "StateActivity":
                mark = " ← стартовый" if n.get("Name") == init else ""
                print(f"  {path:10} {(n.get('Properties') or {}).get('Title')}{mark}")


def cmd_tree(tpl, args):
    for path, depth, n in walk_all(tpl):
        if depth > args.depth:
            continue
        props = n.get("Properties") or {}
        title = str(props.get("Title", ""))[:52]
        kids = len(n.get("Children") or {})
        tail = f"  детей={kids}" if kids else ""
        print(f"{'  ' * depth}{path or '/':<26} {n.get('Type'):<30} «{title}»{tail}")


def cmd_find(tpl, args):
    hits = find(tpl, type_=args.type, title=args.title,
                contains=args.contains, name=args.name)
    if not hits:
        print("ничего не найдено")
        return
    for path, n in hits:
        props = n.get("Properties") or {}
        print(f"{path:<28} {n.get('Type'):<30} {n.get('Name'):<26} «{props.get('Title', '')}»")
    print(f"\nвсего: {len(hits)}")
    if len(hits) > 1:
        print("Больше одного совпадения — уточни условие, не выбирай наугад.")


def cmd_node(tpl, args):
    print(j(at(tpl, args.path)))


def cmd_vars(tpl, args):
    for section in ("VARIABLES", "CONSTANTS", "PARAMETERS"):
        block = tpl.get(section) or {}
        print(f"=== {section} ({len(block)})")
        for k, v in block.items():
            if isinstance(v, dict):
                default = v.get("Default")
                default = "" if default in ("", None, {}) else f"  = {default}"
                print(f"  {k:<28} {v.get('Type', ''):<14} «{v.get('Name', '')}»{default}")
            else:
                print(f"  {k:<28} {v}")
        print()


def cmd_code(tpl, args):
    total = 0
    for path, _, n in walk_all(tpl):
        if n.get("Type") != "CodeActivity":
            continue
        code = (n.get("Properties") or {}).get("ExecuteCode", "")
        total += len(code)
        print(f"--- {path}  «{(n.get('Properties') or {}).get('Title')}»  {len(code)} симв.")
        print(code if args.full else code[:400] + ("…" if len(code) > 400 else ""))
        print()
    print(f"блоков PHP: суммарно {total} символов")


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["info", "tree", "find", "node", "vars", "code"])
    p.add_argument("file")
    p.add_argument("--depth", type=int, default=3)
    p.add_argument("--type")
    p.add_argument("--title")
    p.add_argument("--contains")
    p.add_argument("--name")
    p.add_argument("--path", default="")
    p.add_argument("--full", action="store_true")
    args = p.parse_args()

    tpl = load(args.file)
    {"info": cmd_info, "tree": cmd_tree, "find": cmd_find,
     "node": cmd_node, "vars": cmd_vars, "code": cmd_code}[args.command](tpl, args)


if __name__ == "__main__":
    main()
