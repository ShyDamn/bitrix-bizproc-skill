#!/usr/bin/env python3
"""
Клиент к шлюзу бизнес-процессов.

Через него скилл работает с живым порталом, не выгружая .bpt руками.

    export BPAGENT_URL=https://portal.example.com/bitrix/tools/synapseaagency.bpagent/gateway.php
    export BPAGENT_TOKEN=...

    bpagent.py ping
    bpagent.py list --name=премия
    bpagent.py get 2746 --include=tree > tpl.json
    bpagent.py graph 2746 --summary
    bpagent.py find 2746 --type=IfElseActivity
    bpagent.py subtree 2746 --path=/0/1/0/5
    bpagent.py validate 2746
    bpagent.py users --query=Иванов
    bpagent.py versions 2746
    bpagent.py put 2746 --file=tpl.json --comment="починил маршрут"
    bpagent.py restore 2746 --version=17

`put` сверяет текущий хэш с хэшем из файла и передаёт его в If-Match.
`restore` получает текущий хэш либо использует явно заданный --hash.
Модуль 0.3.1 требует If-Match для обеих операций. При конфликте клиент
останавливается и не повторяет запись с новым хэшем.
"""

import argparse
import json
import os
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")


class GatewayError(Exception):
    def __init__(self, status, payload):
        self.status = status
        self.payload = payload
        error = (payload or {}).get("error", {})
        code = error.get("code", "?")
        message = error.get("message", "без описания")
        super().__init__(f"[{status} {code}] {message}")


def call(method, path, params=None, body=None, headers=None):
    """
    Вызов шлюза.

    Запись идёт POST с заголовком X-HTTP-Method-Override, а не настоящим PUT.
    Причина в платформе: на Битрикс24 в коробке модуль WebDAV перехватывает
    PUT для всего сайта и отвечает 401 с пустым телом, не доходя до скрипта.
    По коду это выглядит как отказ авторизации при полностью рабочем ключе,
    и опознаётся только по заголовкам X-WebDAV-Status и X-Dav-Powered-By.

    Настоящий PUT шлюз тоже понимает, если WebDAV выключен, но рассчитывать
    на это нельзя.
    """
    if method == "PUT":
        method = "POST"
        headers = dict(headers or {})
        headers["X-HTTP-Method-Override"] = "PUT"

    return _request(method, path, params, body, headers)


def _request(method, path, params=None, body=None, headers=None):
    base = os.environ.get("BPAGENT_URL", "").rstrip("/")
    token = os.environ.get("BPAGENT_TOKEN", "")

    if not base or not token:
        sys.exit("нужны переменные BPAGENT_URL и BPAGENT_TOKEN")

    url = base + path
    if params:
        clean = {k: v for k, v in params.items() if v is not None}
        if clean:
            url += "?" + urllib.parse.urlencode(clean)

    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None

    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Authorization", f"Bearer {token}")
    if data:
        request.add_header("Content-Type", "application/json")
    for name, value in (headers or {}).items():
        request.add_header(name, value)

    # На staging сертификат часто выписан на другое имя. Отключать проверку
    # целиком нельзя, поэтому это отдельный осознанный флаг.
    context = None
    if os.environ.get("BPAGENT_INSECURE") == "1":
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE

    try:
        with urllib.request.urlopen(request, context=context, timeout=120) as response:
            return json.loads(response.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            raise GatewayError(e.code, json.loads(raw)) from None
        except json.JSONDecodeError:
            raise GatewayError(e.code, {"error": {"code": "?", "message": raw[:400]}}) from None


def emit(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


# ----------------------------------------------------------------- команды

def cmd_ping(args):
    emit(call("GET", "/ping"))


def cmd_list(args):
    emit(call("GET", "/templates", {
        "document_type": args.document_type,
        "name": args.name,
        "limit": args.limit,
        "offset": args.offset,
        "include_robots": "1" if args.include_robots else None,
    }))


def cmd_get(args):
    # Сначала дешёвый запрос без дерева: он вернёт диалект и число узлов.
    # Иначе про размер узнаёшь, уже вытащив полмегабайта.
    head = call("GET", f"/templates/{args.id}", {"include": ""})
    nodes = head.get("dialect", {}).get("node_count", 0)

    wants_tree = args.include is None or "tree" in args.include

    if wants_tree and nodes > args.max_nodes and not args.force:
        sys.exit(
            f"в шаблоне {nodes} узлов — целиком его брать не надо.\n"
            f"Самый крупный на боевом портале даёт 416 КБ JSON, и это не влезает\n"
            f"ни в один разумный контекст.\n\n"
            f"Работайте точечно:\n"
            f"  bpagent.py find {args.id} --title=... --type=...\n"
            f"  bpagent.py subtree {args.id} --path=/0/3/0/1\n\n"
            f"Если дерево нужно целиком для правки — --force, но тогда\n"
            f"обрабатывайте его файлом, а не чтением глазами."
        )

    emit(call("GET", f"/templates/{args.id}", {"include": args.include}))


def cmd_subtree(args):
    emit(call("GET", f"/templates/{args.id}/subtree", {"path": args.path}))


def graph_summary(graph):
    counts = {}
    for key in ("blocks", "connections", "template_blocks"):
        value = graph.get(key)
        if not isinstance(value, (list, dict)):
            sys.exit(f"неожиданный формат графа: отсутствует коллекция {key}")
        counts[key] = len(value)
    return {"id": graph.get("id"), "hash": graph.get("hash"), **counts}


def cmd_graph(args):
    if args.id < 1 or args.max_blocks < 1:
        sys.exit("ID и предел числа блоков должны быть положительными")

    # Summary never prints block content. For full output, check the existing
    # metadata first and the actual graph size after reading it.
    if not args.summary and not args.force:
        head = call("GET", f"/templates/{args.id}", {"include": ""})
        dialect = head.get("dialect")
        nodes = dialect.get("node_count") if isinstance(dialect, dict) else None
        if type(nodes) is not int or nodes < 0 or nodes > args.max_blocks:
            sys.exit("размер шаблона неизвестен или превышает предел. "
                     "Используйте graph ID --summary или явно --force")

    graph = call("GET", f"/templates/{args.id}/graph")
    summary = graph_summary(graph)
    if args.summary:
        emit(summary)
    elif not args.force and summary["blocks"] > args.max_blocks:
        sys.exit("граф превышает предел блоков. Используйте --summary или явно --force")
    else:
        emit(graph)


def cmd_find(args):
    result = call("GET", f"/templates/{args.id}/find", {
        "type": args.type,
        "title": args.title,
        "contains": args.contains,
        "name": args.name,
    })
    emit(result)

    if result.get("total", 0) > 1:
        print(
            f"\nсовпадений {result['total']} — уточните условие, "
            "не берите первое наугад",
            file=sys.stderr,
        )


def cmd_validate(args):
    result = call("GET", f"/templates/{args.id}/validate")
    emit(result)
    sys.exit(0 if result.get("ok") else 1)


def cmd_versions(args):
    emit(call("GET", f"/templates/{args.id}/versions"))


def cmd_users(args):
    emit(call("GET", "/users", {"query": args.query, "ids": args.ids, "limit": args.limit}))


def cmd_put(args):
    with open(args.file, encoding="utf-8") as fh:
        payload = json.load(fh)

    stored_hash = payload.get("hash")
    if not stored_hash:
        sys.exit(
            "в файле нет поля hash. Он приходит вместе с шаблоном в GET и нужен,\n"
            "чтобы портал понял, какую версию вы правили. Возьмите файл из get."
        )

    # Сверяем до отправки: так понятнее, чем ловить 409 после.
    current = call("GET", f"/templates/{args.id}", {"include": ""})
    if current.get("hash") != stored_hash:
        sys.exit(
            f"шаблон изменился с момента чтения.\n"
            f"  в файле:  {stored_hash[:16]}…\n"
            f"  на портале: {current.get('hash', '?')[:16]}…\n"
            "Перечитайте его и перенесите правку заново — иначе затрёте чужую."
        )

    body = {k: payload[k] for k in ("tree", "variables", "constants", "parameters")
            if k in payload}
    body["comment"] = args.comment
    if args.force:
        body["force"] = True

    result = call("PUT", f"/templates/{args.id}", body=body,
                  headers={"If-Match": stored_hash})
    emit(result)

    changes = result.get("changes", {})
    if changes.get("children_renumbered"):
        print("\nнумерация Children была дырявой и починена", file=sys.stderr)
    if changes.get("code_activities_changed"):
        print(f"\nизменён PHP в {changes['code_activities_changed']} активити",
              file=sys.stderr)


def cmd_restore(args):
    expected = args.expected_hash
    if expected is None:
        current = call("GET", f"/templates/{args.id}", {"include": ""})
        expected = current.get("hash")
    if not isinstance(expected, str) or not expected.strip():
        sys.exit("для отката нужен непустой hash из GET или --hash")

    body = {"version_id": args.version}
    if args.force:
        body["force"] = True
    emit(call("POST", f"/templates/{args.id}/restore", body=body,
              headers={"If-Match": expected}))


def cmd_create(args):
    with open(args.file, encoding="utf-8") as fh:
        emit(call("POST", "/templates", body=json.load(fh)))


def main():
    parser = argparse.ArgumentParser(description="клиент шлюза бизнес-процессов")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("ping").set_defaults(func=cmd_ping)

    p = sub.add_parser("list")
    p.add_argument("--document-type", dest="document_type")
    p.add_argument("--name")
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--include-robots", action="store_true",
                   help="показать заготовки роботов, обычно не нужно")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("get")
    p.add_argument("id", type=int)
    p.add_argument("--include", default=None,
                   help="tree,variables,constants,parameters")
    p.add_argument("--max-nodes", dest="max_nodes", type=int, default=150,
                   help="порог, выше которого дерево целиком не отдаётся")
    p.add_argument("--force", action="store_true",
                   help="отдать дерево несмотря на размер")
    p.set_defaults(func=cmd_get)

    p = sub.add_parser("subtree")
    p.add_argument("id", type=int)
    p.add_argument("--path", required=True)
    p.set_defaults(func=cmd_subtree)

    p = sub.add_parser("graph", help="прочитать граф нового конструктора")
    p.add_argument("id", type=int)
    p.add_argument("--summary", action="store_true", help="вывести только ID, hash и размеры коллекций")
    p.add_argument("--max-blocks", dest="max_blocks", type=int, default=150,
                   help="предел блоков для полного вывода")
    p.add_argument("--force", action="store_true", help="разрешить полный вывод независимо от размера")
    p.set_defaults(func=cmd_graph)

    p = sub.add_parser("find")
    p.add_argument("id", type=int)
    p.add_argument("--type")
    p.add_argument("--title")
    p.add_argument("--contains")
    p.add_argument("--name")
    p.set_defaults(func=cmd_find)

    p = sub.add_parser("validate")
    p.add_argument("id", type=int)
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("versions")
    p.add_argument("id", type=int)
    p.set_defaults(func=cmd_versions)

    p = sub.add_parser("users")
    p.add_argument("--query")
    p.add_argument("--ids", help="271,383 или user_271,user_383")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_users)

    p = sub.add_parser("put")
    p.add_argument("id", type=int)
    p.add_argument("--file", required=True)
    p.add_argument("--comment", required=True,
                   help="зачем меняли — попадёт в версию и в журнал")
    p.add_argument("--force", action="store_true",
                   help="писать несмотря на ошибки валидации")
    p.set_defaults(func=cmd_put)

    p = sub.add_parser("restore")
    p.add_argument("id", type=int)
    p.add_argument("--version", type=int, required=True)
    p.add_argument("--hash", dest="expected_hash",
                   help="ожидаемый hash; если не задан, клиент читает текущее состояние")
    p.add_argument("--force", action="store_true",
                   help="откатить несмотря на структурные ошибки, с записью обхода в журнал")
    p.set_defaults(func=cmd_restore)

    p = sub.add_parser("create")
    p.add_argument("--file", required=True)
    p.set_defaults(func=cmd_create)

    args = parser.parse_args()

    try:
        args.func(args)
    except GatewayError as e:
        print(e, file=sys.stderr)
        details = (e.payload or {}).get("error", {}).get("details")
        if details:
            print(json.dumps(details, ensure_ascii=False, indent=2), file=sys.stderr)
        sys.exit(1)
    except urllib.error.URLError as e:
        sys.exit(f"не достучались до портала: {e.reason}")


if __name__ == "__main__":
    main()
