"""
bpt.py — чтение, обход и запись шаблонов бизнес-процессов Битрикс24.

Формат .bpt: zlib поверх PHP serialize().
Верхний уровень: VERSION, TEMPLATE, PARAMETERS, VARIABLES, CONSTANTS, DOCUMENT_FIELDS.

Круговой цикл load() -> dump() проверен на 31 боевом шаблоне: байт-в-байт.
Ничего не нормализуй "для красоты" — любое приведение ключей ломает совместимость.

Зависимость: pip install phpserialize
"""

import zlib
import phpserialize

# ---------------------------------------------------------------- ввод-вывод

def loads(raw: bytes) -> dict:
    """Распаковать байты .bpt в дерево."""
    data = None
    for attempt in (lambda d: zlib.decompress(d),        # zlib-обёртка, обычный случай
                    lambda d: zlib.decompress(d, -15),   # raw deflate
                    lambda d: d):                        # несжатый
        try:
            data = attempt(raw)
            break
        except Exception:
            continue
    if data is None:
        raise ValueError("не удалось распаковать: не zlib и не голый serialize")
    return phpserialize.loads(data, decode_strings=True, array_hook=lambda d: dict(d))


def load(path: str) -> dict:
    with open(path, "rb") as fh:
        return loads(fh.read())


def dumps(tpl: dict) -> bytes:
    """
    Собрать байты .bpt обратно.

    Уровень 9 — не вкус, а совпадение с порталом: Битрикс пишет
    gzcompress($buffer, 9). На уровне по умолчанию данные те же, а байты
    другие, и любое сравнение хэшей начинает врать.
    """
    return zlib.compress(phpserialize.dumps(tpl), 9)


def dump(tpl: dict, path: str) -> None:
    with open(path, "wb") as fh:
        fh.write(dumps(tpl))


def roundtrip_ok(path: str) -> bool:
    """
    Проверка, что распаковка-упаковка не теряет данные.

    Сравнивается ВНУТРЕННИЙ слой — результат serialize. Сжатые байты
    сравнивать бессмысленно: разные сборки zlib на одном и том же уровне 9
    дают вывод, отличающийся на десятки байт. Из 31 боевого шаблона три
    крупнейших не воспроизводятся побайтово, хотя писались тем же уровнем.
    Это не потеря данных, а свойство реализации.

    Практическое следствие: хэш для сравнения версий считать по
    распакованным байтам, иначе он будет меняться сам по себе.
    """
    raw = open(path, "rb").read()
    inner = zlib.decompress(raw)
    return phpserialize.dumps(loads(raw)) == inner


def compressed_matches(path: str) -> bool:
    """Совпадает ли и сжатый слой. Справочно, не критерий корректности."""
    raw = open(path, "rb").read()
    return dumps(loads(raw)) == raw


# ---------------------------------------------------------------- обход

def roots(tpl: dict) -> list:
    """Корневые узлы. Обычно один."""
    t = tpl["TEMPLATE"]
    if isinstance(t, dict):
        return [t[k] for k in sorted(t.keys(), key=lambda x: int(x))]
    return list(t)


def children(node: dict) -> dict:
    """Дети узла. Ключ Children может отсутствовать — это норма, не ошибка."""
    ch = node.get("Children")
    return ch if isinstance(ch, dict) else {}


def walk(node: dict, path: str = ""):
    """Обход в глубину. Возвращает (путь, глубина, узел)."""
    yield from _walk(node, path, 0)


def _walk(node, path, depth):
    yield path, depth, node
    ch = children(node)
    for k in sorted(ch.keys(), key=lambda x: int(x)):
        yield from _walk(ch[k], f"{path}/{k}", depth + 1)


def walk_all(tpl: dict):
    """Обход всех корней шаблона."""
    for i, r in enumerate(roots(tpl)):
        yield from walk(r, "" if len(roots(tpl)) == 1 else f"#{i}")


def walk_active(tpl: dict):
    """
    Как walk_all, но с признаком живости: (путь, глубина, узел, активен).

    Узел считается неактивным, если Activated == 'N' у него самого или у
    любого предка. Выключенные ветки не исполняются, поэтому дефект внутри
    них — это отложенная мина, а не текущая поломка, и разговаривать про
    них с человеком надо по-разному.
    """
    for i, r in enumerate(roots(tpl)):
        prefix = "" if len(roots(tpl)) == 1 else f"#{i}"
        yield from _walk_active(r, prefix, 0, True)


def _walk_active(node, path, depth, parent_active):
    active = parent_active and node.get("Activated", "Y") != "N"
    yield path, depth, node, active
    ch = children(node)
    for k in sorted(ch.keys(), key=lambda x: int(x)):
        yield from _walk_active(ch[k], f"{path}/{k}", depth + 1, active)


def clean_path(path: str) -> str:
    """
    Привести путь к виду 0/1/3.

    Git Bash под Windows превращает аргумент /0/0/6 в C:/Program Files/Git/0/0/6,
    поэтому берём с конца самую длинную цепочку из цифр и слэшей. Заодно
    принимаем путь и с ведущим слэшем, и без него.
    """
    import re
    m = re.search(r"(?:\d+/)*\d+$", path.strip().rstrip("/"))
    return m.group(0) if m else ""


def at(tpl: dict, path: str) -> dict:
    """Узел по пути вида /0/1/3. Пустой путь — корень."""
    node = roots(tpl)[0]
    for part in clean_path(path).split("/"):
        if not part:
            continue
        ch = children(node)
        node = ch[part] if part in ch else ch[int(part)]
    return node


def parent_of(tpl: dict, path: str):
    """(родитель, ключ) для узла по пути. Для корня — (None, None)."""
    parts = [p for p in clean_path(path).split("/") if p]
    if not parts:
        return None, None
    return at(tpl, "/".join(parts[:-1])), parts[-1]


def find(tpl: dict, type_=None, title=None, contains=None, name=None) -> list:
    """
    Поиск узлов. Все условия комбинируются через И.
      type_    — точное совпадение Type
      title    — подстрока в Properties.Title (регистронезависимо)
      contains — подстрока где угодно в Properties
      name     — точное совпадение Name
    Возвращает [(путь, узел)]. Никогда не догадывайся, какой из нескольких
    результатов нужен — покажи список пользователю.
    """
    import json
    out = []
    for path, _, node in walk_all(tpl):
        props = node.get("Properties") or {}
        if type_ and node.get("Type") != type_:
            continue
        if name and node.get("Name") != name:
            continue
        if title and title.lower() not in str(props.get("Title", "")).lower():
            continue
        if contains and contains.lower() not in json.dumps(
                props, ensure_ascii=False, default=str).lower():
            continue
        out.append((path, node))
    return out


# ---------------------------------------------------------------- диалект

KNOWN_ROOTS = {
    "SequentialWorkflowActivity": "sequential",
    "StateMachineWorkflowActivity": "state_machine",
    "NodeWorkflowActivity": "nodes",
}


def dialect(tpl: dict) -> dict:
    """
    Определить особенности конкретного шаблона ДО правки.
    Новые узлы должны наследовать диалект файла, иначе шаблон становится
    смесью двух форматов.
    """
    import json
    import re
    nodes = [n for _, _, n in walk_all(tpl)]
    blob = json.dumps(tpl, ensure_ascii=False, default=str)
    root_type = roots(tpl)[0].get("Type")
    return {
        "root_type": root_type,
        "root_kind": KNOWN_ROOTS.get(root_type, "unknown"),
        "is_state_machine": root_type == "StateMachineWorkflowActivity",
        "has_node_key": any("Node" in n for n in nodes),
        "has_activated_key": any("Activated" in n for n in nodes),
        "modifier_style": (
            "suffix" if len(re.findall(r"\{=\w+:\w+_(?:printable|friendly)\}", blob))
            > len(re.findall(r">\s*(?:printable|friendly)\s*\}", blob))
            else "arrow"
        ),
        "node_count": len(nodes),
        "max_depth": max((d for _, d, _ in walk_all(tpl)), default=0),
    }


def new_node(tpl: dict, type_: str, name: str, props: dict = None,
             with_children: bool = True) -> dict:
    """
    Создать узел в диалекте шаблона. Порядок ключей повторяет тот,
    что генерирует редактор Битрикса.
    """
    d = dialect(tpl)
    node = {"Type": type_, "Name": name}
    if d["has_activated_key"]:
        node["Activated"] = "Y"
    if d["has_node_key"]:
        node["Node"] = None
    node["Properties"] = props or {}
    if with_children:
        node["Children"] = {}
    return node


def renumber(node: dict) -> None:
    """
    Привести ключи Children к последовательным целым 0..n-1.
    Вызывать после любой вставки или удаления ребёнка: Битрикс ожидает
    сплошную нумерацию, дырки приводят к непредсказуемому порядку.
    """
    ch = children(node)
    if not ch:
        return
    ordered = [ch[k] for k in sorted(ch.keys(), key=lambda x: int(x))]
    node["Children"] = {i: c for i, c in enumerate(ordered)}
    for c in ordered:
        renumber(c)
