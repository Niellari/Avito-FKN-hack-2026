# Локальный комплект задач организаторов

Исходники задач используются для локальной проверки, но не перепубликуются в GitHub. Каталог `official/problems/` и архив `official/problems.zip` добавлены в `.gitignore`.

Скачайте официальный архив:

```text
https://hack-contest.hse-hack-club.ru/tasks/archive.zip
```

После распаковки ожидается структура:

```text
official/problems/
├── 1/
│   ├── statement.md
│   ├── 1-correct.py
│   └── 1-1.py ... 1-5.py
└── ...
```

В комплекте 10 каталогов. В каждом находятся условие, одно эталонное решение и пять неправильных решений; используются Python и C++.

Проверьте, что baseline видит комплект:

```powershell
python baseline/verify.py
```

Если формат или адрес архива изменятся, сначала обновите этот документ и [`docs/hackathon.md`](../docs/hackathon.md), указав дату проверки.
