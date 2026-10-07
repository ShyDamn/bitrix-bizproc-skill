#!/usr/bin/env python3
"""
Дымовой тест записи.

Проверяет цикл: создание, чтение, правка, конфликт, откат.
Созданный шаблон после теста нужно удалить вручную.

    export BPAGENT_URL=...
    export BPAGENT_TOKEN=...       # нужны права create + read + write
    export BPAGENT_INSECURE=1      # если сертификат на staging чужой

    python3 smoke_write.py --document-type=DYNAMIC_1046

Тест работает ТОЛЬКО на шаблоне, который создал сам. Существующие шаблоны
не читаются на запись и не трогаются — иначе первый же прогон на боевом
портале стал бы последним.

Убрать за собой из интерфейса: шаблон называется «АВТОТЕСТ шлюза, можно
удалять» и висит на указанном типе документа.
"""

import argparse
import json
import subprocess
import sys
import os

sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
CLIENT = os.path.join(HERE, "bpagent.py")

PASSED = []
FAILED = []


def run(*args, expect_fail=False):
    result = subprocess.run(
        [sys.executable, CLIENT, *args],
        capture_output=True, text=True, encoding="utf-8",
    )

    ok = (result.returncode != 0) if expect_fail else (result.returncode == 0)
    if not ok:
        raise RuntimeError(
            f"команда {' '.join(args)} завершилась не так, как ожидалось\n"
            f"код {result.returncode}\n{result.stderr.strip()}"
        )

    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return {"_stderr": result.stderr.strip(), "_stdout": result.stdout.strip()}


def check(name, condition, detail=""):
    if condition:
        PASSED.append(name)
        print(f"  ok    {name}")
    else:
        FAILED.append((name, detail))
        print(f"  ПРОВАЛ {name}  {detail}")


def minimal_tree(title):
    """Простейший рабочий шаблон: корень и один блок с заголовком."""
    return [{
        "Type": "SequentialWorkflowActivity",
        "Name": "Template",
        "Properties": {"Title": title},
        "Children": [],
    }]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--document-type", required=True,
                        help="например DYNAMIC_1046, возьмите из bpagent.py list")
    parser.add_argument("--keep", action="store_true",
                        help="не откатывать в конце, оставить как есть")
    args = parser.parse_args()

    print("\nсоздание тестового шаблона")
    payload = {
        "name": "АВТОТЕСТ шлюза, можно удалять",
        "document_type": args.document_type,
        "auto_execute": 0,
        "tree": minimal_tree("исходное состояние"),
        "variables": {},
        "constants": {},
        "parameters": {},
    }

    tmp = os.path.join(HERE, "_smoke_create.json")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)

    created = run("create", f"--file={tmp}")
    os.unlink(tmp)

    template_id = created.get("id")
    check("шаблон создан", bool(template_id), str(created)[:200])
    if not template_id:
        report()
        return

    print(f"  id = {template_id}\n")

    print("чтение")
    fetched = run("get", str(template_id))
    check("hash присутствует", bool(fetched.get("hash")))
    check("дерево вернулось", bool(fetched.get("tree")))
    check("корень распознан",
          fetched.get("dialect", {}).get("root_kind") == "sequential",
          str(fetched.get("dialect")))

    first_hash = fetched.get("hash")

    print("\nхэш стабилен между вызовами")
    again = run("get", str(template_id))
    check("хэш не плавает", again.get("hash") == first_hash,
          f"{first_hash} != {again.get('hash')}")

    print("\nзапись")
    fetched["tree"][0]["Properties"]["Title"] = "правка из дымового теста"
    edited = os.path.join(HERE, "_smoke_edit.json")
    with open(edited, "w", encoding="utf-8") as fh:
        json.dump(fetched, fh, ensure_ascii=False)

    written = run("put", str(template_id), f"--file={edited}",
                  "--comment=дымовой тест")
    check("запись прошла", bool(written.get("version_id")), str(written)[:200])
    check("хэш изменился", written.get("hash") != first_hash)

    version_id = written.get("version_id")

    print("\nправка доехала")
    after = run("get", str(template_id))
    check("заголовок обновился",
          after["tree"][0]["Properties"]["Title"] == "правка из дымового теста",
          after["tree"][0]["Properties"].get("Title", ""))

    print("\nповторная запись со старым хэшем должна быть отклонена")
    conflict = run("put", str(template_id), f"--file={edited}",
                   "--comment=должен быть конфликт", expect_fail=True)
    check("конфликт пойман",
          "изменил" in str(conflict.get("_stderr", "")).lower()
          or "conflict" in str(conflict).lower(),
          str(conflict)[:200])
    os.unlink(edited)

    print("\nверсии")
    versions = run("versions", str(template_id))
    check("снимок сохранён", len(versions.get("items", [])) >= 1)
    check("дата не схлопнулась в объект",
          isinstance((versions.get("items") or [{}])[0].get("CREATED_AT"), str),
          str((versions.get("items") or [{}])[0].get("CREATED_AT")))

    if not args.keep and version_id:
        print("\nоткат")
        restored = run("restore", str(template_id), f"--version={version_id}",
                       f"--hash={after['hash']}")
        check("откат выполнен", bool(restored.get("backup_version_id")))

        back = run("get", str(template_id))
        check("состояние вернулось",
              back["tree"][0]["Properties"]["Title"] == "исходное состояние",
              back["tree"][0]["Properties"].get("Title", ""))

    print(f"\nтестовый шаблон #{template_id} остался на портале, удалите его руками")
    report()


def report():
    line = "-" * 62
    print(f"\n{line}")
    print(f"пройдено {len(PASSED)}, провалено {len(FAILED)}")
    if FAILED:
        for name, detail in FAILED:
            print(f"  {name}: {detail}")
    print(line)
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
