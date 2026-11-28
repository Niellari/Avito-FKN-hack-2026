"""Проверенные контракты входов и семантика турнирного вывода."""
from collections import deque

SUPPORTED_PROBLEMS = {1, 2, 4, 5, 6, 7, 8, 9}


class InvalidInput(ValueError):
    pass


def _ints(data: bytes) -> list[int]:
    try:
        tokens = data.decode("ascii").split()
        if any(not token.lstrip("-").isdigit() for token in tokens):
            raise ValueError
        return [int(token) for token in tokens]
    except (UnicodeDecodeError, ValueError) as error:
        raise InvalidInput("ожидались целые числа в ASCII") from error


def _count(values: list[int], expected: int) -> None:
    if len(values) != expected:
        raise InvalidInput(f"ожидалось {expected} чисел, получено {len(values)}")


def _range(value: int, low: int, high: int, name: str) -> None:
    if not low <= value <= high:
        raise InvalidInput(f"{name}: допустимый диапазон {low}..{high}")


def _lines(data: bytes, counts: list[int]) -> None:
    lines = data.splitlines()
    if len(lines) != len(counts):
        raise InvalidInput(f"ожидалось {len(counts)} строк")
    for line, count in zip(lines, counts):
        _count(_ints(line), count)


def validate_input(problem: int, data: bytes) -> None:
    """Raise on a broken documented input contract; unknown tasks are unverified."""
    if problem not in SUPPORTED_PROBLEMS:
        raise InvalidInput(f"для задачи {problem} нет проверенного валидатора/checker")
    if not data or len(data) > 1_048_576 and problem == 9:
        raise InvalidInput("пустой вход или превышен лимит 1 МБ")

    if problem == 9:
        lines = data.splitlines()
        if not lines:
            raise InvalidInput("нет числа запросов")
        header = _ints(lines[0])
        _count(header, 1)
        n = header[0]
        _range(n, 1, 1_000_000, "N")
        if len(lines) != n + 1:
            raise InvalidInput(f"ожидалось {n} строк запросов")
        for line in lines[1:]:
            token = line.strip()
            digits = token[1:] if token.startswith(b"-") else token
            if not digits or not digits.isdigit():
                raise InvalidInput("запрос должен быть целым числом")
            if len(token.lstrip(b"-")) > 5000:
                raise InvalidInput("запрос длиннее 5000 цифр")
        return

    v = _ints(data)
    if problem == 1:
        _lines(data, [5])
        _count(v, 5)
        for i, value in enumerate(v, 1):
            _range(value, 1, 1_000_000, f"число {i}")
        return
    if problem == 2:
        _lines(data, [1, 1])
        _count(v, 2)
        for i, value in enumerate(v, 1):
            _range(value, 1, 1_000_000_000, f"число {i}")
        return
    if problem == 4:
        if len(v) < 2:
            raise InvalidInput("нет N и M")
        n, capacity = v[:2]
        _range(n, 1, 100, "N")
        _range(capacity, 1, 10_000, "M")
        _lines(data, [2, n, n])
        _count(v, 2 + 2 * n)
        for value in v[2:]:
            _range(value, 1, 100, "масса или стоимость")
        return
    if problem == 5:
        if not v:
            raise InvalidInput("нет N")
        n = v[0]
        _range(n, 1, 1000, "N")
        _lines(data, [1] + [4] * n)
        _count(v, 1 + 4 * n)
        for i, value in enumerate(v[1:]):
            _range(value, 0, 23 if i % 2 == 0 else 59, "час или минута")
        return
    if problem == 6:
        _lines(data, [1, 31])
        _count(v, 32)
        for i, value in enumerate(v):
            _range(value, 1, 1_000_000_000, "M" if i == 0 else "a_i")
        return
    if problem == 7:
        if not v:
            raise InvalidInput("нет K")
        k = v[0]
        _range(k, 1, 100, "K")
        _lines(data, [1, k])
        _count(v, 1 + k)
        scores = v[1:]
        for score in scores:
            _range(score, 0, 2 * (k - 1), "очки")
        if scores != sorted(scores, reverse=True) or sum(scores) != k * (k - 1):
            raise InvalidInput("очки не соответствуют порядку или общей сумме")
        subtotal = 0
        for size, score in enumerate(reversed(scores), 1):
            subtotal += score
            if subtotal < size * (size - 1):
                raise InvalidInput("очки не соответствуют возможному турниру")
        return
    if len(v) < 4:
        raise InvalidInput("нет размеров графа и вершин S, T")
    n, m = v[:2]
    _range(n, 2, 100_000, "N")
    _range(m, 1, 100_000, "M")
    _lines(data, [2] + [2] * m + [2])
    _count(v, 2 + 2 * m + 2)
    graph = [[] for _ in range(n)]
    for i in range(2, 2 + 2 * m, 2):
        a, b = v[i:i + 2]
        _range(a, 1, n, "A_i")
        _range(b, 1, n, "B_i")
        if a == b:
            raise InvalidInput("петля запрещена")
        graph[a - 1].append(b - 1)
        graph[b - 1].append(a - 1)
    s, t = v[-2:]
    _range(s, 1, n, "S")
    _range(t, 1, n, "T")
    if s == t:
        raise InvalidInput("S и T должны различаться")
    seen = {0}
    queue = deque([0])
    while queue:
        for neighbor in graph[queue.popleft()]:
            if neighbor not in seen:
                seen.add(neighbor)
                queue.append(neighbor)
    if len(seen) != n:
        raise InvalidInput("граф не связен")


def _valid_tournament_output(data: bytes, output: bytes) -> bool:
    values = _ints(data)
    k, scores = values[0], values[1:]
    try:
        matrix = _ints(output)
    except InvalidInput:
        return False
    if len(matrix) != k * k:
        return False
    for i in range(k):
        if matrix[i * k + i] != 0 or sum(matrix[i * k:(i + 1) * k]) != scores[i]:
            return False
        for j in range(k):
            value = matrix[i * k + j]
            if not 0 <= value <= 2 or (i != j and value + matrix[j * k + i] != 2):
                return False
    return True
