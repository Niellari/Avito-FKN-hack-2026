# Последовательности запросов Фибоначчи

Вариант [эксперимента #17](https://github.com/streetsoulZIP/FKN-hack/issues/17)
проверяет одиночные запросы, повтор, перестановку и чередование чисел разной
длины для пяти программ задачи 9. Ответ каждого запроса независимо определяется
точным множеством чисел Фибоначчи, затем сверяется с эталоном.

Из корня репозитория:

```powershell
python solutions/fibonacci_sequences/run.py
python solutions/fibonacci_sequences/long_probe.py
python solutions/fibonacci_sequences/verify.py
python contest.py doctor --workspace solutions/fibonacci_sequences --json
python contest.py submit --workspace solutions/fibonacci_sequences
```

Исходы и связь последовательности с преобразованием сохраняются в
`results/local.json`, повторно подтверждённые входы — в `countertests/`.
Ранее проверенные входы исключаются по SHA-256. Вызовов модели нет.

Локально выполнены 104 проверки 22 последовательностей: подтверждены входы для
`9-1`…`9-4`. Официальный [ответ](results/2f6e169d-19e3-4238-af77-74c9923dbac7.json)
принял только `9-1`, `9-2`, `9-4`. Вход `countertests/9-3.in` оставлен для
воспроизведения локального исхода и сохранения состава отправленного архива;
платформа его не приняла, поэтому в baseline он не входит. Повторная отправка
не требуется. [Общий снимок](results/progress.json) показывает 30/50.
Подробности и ограничения — в [отчёте](../../research/2026-11-28-fibonacci-sequences.md).
