"""Input contracts and independent small-case output checks for the onsite set."""

from __future__ import annotations

from collections import deque
import math


class InvalidInput(ValueError):
    pass


def _integer(token: bytes) -> int:
    try:
        return int(token)
    except ValueError as error:
        raise InvalidInput("ожидалось целое число") from error


def parse(task: int, data: bytes):
    if not data or len(data) > 1_000_000:
        raise InvalidInput("пустой или слишком большой вход")
    lines = data.splitlines()
    try:
        if task == 1:
            n = _integer(lines[0].strip())
            if not 0 <= n <= 1_000_000 or len(lines) != 2:
                raise InvalidInput("ожидались N и строка массива")
            values = [_integer(x) for x in lines[1].split()]
            if len(values) != n or any(abs(x) > 10**9 for x in values):
                raise InvalidInput("размер или значение массива вне ограничений")
            return values
        if task == 2:
            n = _integer(lines[0].strip())
            if not 3 <= n <= 1200 or len(lines) != n + 1:
                raise InvalidInput("неверное число вышек")
            points = [tuple(_integer(x) for x in line.split()) for line in lines[1:]]
            if any(len(p) != 2 or any(abs(x) > 10_000 for x in p) for p in points):
                raise InvalidInput("координаты вне ограничений")
            if len(set(points)) != n:
                raise InvalidInput("координаты вышек должны различаться")
            return points
        if task == 3:
            tokens = data.split()
            n = _integer(tokens[0])
            if not 0 <= n <= 100_000:
                raise InvalidInput("неверный размер дерева")
            if n == 0:
                if len(tokens) != 1:
                    raise InvalidInput("лишние поля после N=0")
                return (0, None, {})
            if len(tokens) != 2 + 5 * n:
                raise InvalidInput("неверное число полей дерева")
            root = _integer(tokens[1])
            if not 1 <= root <= n:
                raise InvalidInput("неверный корень")
            nodes = {}
            for i in range(n):
                row = tokens[2 + i * 5:7 + i * 5]
                number, key = _integer(row[0]), _integer(row[1])
                children = [None if x == b"null" else _integer(x) for x in row[2:4]]
                color = row[4]
                if number in nodes or not 1 <= number <= n or color not in (b"R", b"B"):
                    raise InvalidInput("неверная вершина или цвет")
                nodes[number] = (key, *children, color)
            if len(nodes) != n or any(child is not None and child not in nodes
                                       for node in nodes.values() for child in node[1:3]):
                raise InvalidInput("неверные номера вершин")
            seen = set()
            stack = [root]
            while stack:
                v = stack.pop()
                if v in seen:
                    raise InvalidInput("граф не является деревом")
                seen.add(v)
                stack.extend(x for x in nodes[v][1:3] if x is not None)
            if len(seen) != n:
                raise InvalidInput("граф не является деревом")
            return (n, root, nodes)
        if task == 4:
            header = [_integer(x) for x in lines[0].split()]
            if len(header) != 3:
                raise InvalidInput("ожидались N W L")
            n, w, length = header
            if not (1 <= n <= 100_000 and 1 <= w <= 10_000 and 1 <= length <= 10_000
                    and len(lines) == n + 1):
                raise InvalidInput("неверные размеры комплекса")
            blocks = [tuple(_integer(x) for x in line.split()) for line in lines[1:]]
            for b in blocks:
                if len(b) != 6:
                    raise InvalidInput("блок должен иметь шесть координат")
                x1, y1, z1, x2, y2, z2 = b
                if not (0 <= x1 < x2 <= w and 0 <= y1 < y2 <= length
                        and 0 <= z1 < z2 <= 10**9):
                    raise InvalidInput("координаты блока вне ограничений")
            for i, a in enumerate(blocks):
                for b in blocks[i + 1:]:
                    if all(max(a[j], b[j]) < min(a[j + 3], b[j + 3]) for j in range(3)):
                        raise InvalidInput("места установки блоков пересекаются")
            return (w, length, blocks)
        if task == 5:
            values = [_integer(x) for x in data.split()]
            t = values[0]
            if not 1 <= t <= 10_000:
                raise InvalidInput("неверное число наборов")
            cases = []
            i = 1
            for _ in range(t):
                if i >= len(values):
                    raise InvalidInput("неполный набор")
                n = values[i]
                i += 1
                if not 2 <= n <= 200_000 or i + n > len(values):
                    raise InvalidInput("неверная длина массива")
                a = values[i:i + n]
                i += n
                if any(not 0 <= x < 2**18 for x in a):
                    raise InvalidInput("элемент массива вне ограничений")
                cases.append(a)
            if i != len(values) or sum(map(len, cases)) > 200_000:
                raise InvalidInput("лишние числа или слишком большой суммарный массив")
            return cases
    except IndexError as error:
        raise InvalidInput("неполный вход") from error
    raise InvalidInput("неизвестная задача")


def _bipartite(points, threshold):
    colors = [0] * len(points)
    for start in range(len(points)):
        if colors[start]:
            continue
        colors[start] = 1
        queue = deque([start])
        while queue:
            i = queue.popleft()
            x, y = points[i]
            for j, (u, v) in enumerate(points):
                if i == j or (x - u)**2 + (y - v)**2 > threshold:
                    continue
                if colors[j] == colors[i]:
                    return False
                if colors[j] == 0:
                    colors[j] = -colors[i]
                    queue.append(j)
    return True


def _radio_optimum(points):
    distances = sorted({(x - u)**2 + (y - v)**2
                        for i, (x, y) in enumerate(points)
                        for u, v in points[i + 1:]})
    lo, hi = 0, len(distances) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if _bipartite(points, distances[mid]):
            lo = mid + 1
        else:
            hi = mid
    return math.sqrt(distances[lo]) / 2


def _red_black(tree):
    n, root, nodes = tree
    if n == 0:
        return True
    if nodes[root][3] != b"B":
        return False
    heights = {}
    stack = [(root, False, None, None)]
    while stack:
        v, post, low, high = stack.pop()
        key, left, right, color = nodes[v]
        if not post:
            if (low is not None and key <= low) or (high is not None and key >= high):
                return False
            if color == b"R" and any(child is not None and nodes[child][3] == b"R"
                                       for child in (left, right)):
                return False
            stack.append((v, True, low, high))
            if left is not None:
                stack.append((left, False, low, key))
            if right is not None:
                stack.append((right, False, key, high))
        else:
            a = heights[left] if left is not None else 1
            b = heights[right] if right is not None else 1
            if a != b:
                return False
            heights[v] = a + (color == b"B")
    return True


def _cover_minimum(w, length, blocks):
    events = []
    for i, (x1, y1, z1, x2, y2, z2) in enumerate(blocks):
        area = (x2 - x1) * (y2 - y1)
        events.extend(((z1, area, 1), (z2, -area, -1)))
    events.sort()
    area = count = 0
    best = None
    for i, (z, da, dc) in enumerate(events):
        area += da
        count += dc
        if i + 1 < len(events) and events[i + 1][0] > z and area == w * length:
            best = count if best is None else min(best, count)
    return best


def _interesting(a):
    best = 0
    for i in range(len(a) - 1):
        maximum = xor = 0
        for j in range(i, len(a)):
            maximum = max(maximum, a[j])
            xor ^= a[j]
            if j > i:
                best = max(best, xor & maximum)
    return best


def valid_output(task: int, parsed, output: bytes, reference: bytes | None = None) -> bool:
    tokens = output.split()
    try:
        if task == 1:
            return [_integer(x) for x in tokens] == sorted(parsed)
        if task == 2:
            points = parsed
            if len(tokens) != len(points) + 1:
                return False
            radius = float(tokens[0])
            colors = tokens[1:]
            if not math.isfinite(radius) or radius < 0 or any(x not in (b"1", b"2") for x in colors):
                return False
            optimum = (_radio_optimum(points) if len(points) <= 40 else
                       float(reference.split()[0]) if reference else None)
            if optimum is None or abs(radius - optimum) > 1e-6:
                return False
            for i, (x, y) in enumerate(points):
                for j in range(i + 1, len(points)):
                    if colors[i] == colors[j]:
                        u, v = points[j]
                        if math.hypot(x - u, y - v) < 2 * radius - 2e-6 - 1e-10:
                            return False
            return True
        if task == 3:
            return len(tokens) == 1 and tokens[0] == (b"YES" if _red_black(parsed) else b"NO")
        if task == 4:
            w, length, blocks = parsed
            minimum = _cover_minimum(w, length, blocks)
            if minimum is None:
                return tokens == [b"NO"]
            if len(tokens) < 2 or tokens[0] != b"YES":
                return False
            count = _integer(tokens[1])
            indices = [_integer(x) for x in tokens[2:]]
            if count != minimum or len(indices) != count or len(set(indices)) != count:
                return False
            if any(not 1 <= i <= len(blocks) for i in indices):
                return False
            chosen = [blocks[i - 1] for i in indices]
            return (max(b[2] for b in chosen) < min(b[5] for b in chosen)
                    and sum((b[3] - b[0]) * (b[4] - b[1]) for b in chosen) == w * length)
        if task == 5:
            if len(tokens) != len(parsed) or any(len(a) > 80 for a in parsed):
                return False
            return [_integer(x) for x in tokens] == [_interesting(a) for a in parsed]
    except (InvalidInput, ValueError, OverflowError, IndexError):
        return False
    return False
