# Общий набор C++ входов

Эксперимент [#5](https://github.com/streetsoulZIP/FKN-hack/issues/5): один набор из
16 входов для каждой из задач 2, 7 и 8 проверяется на пяти программах задачи.
`run.py` не читает исходники проверяемых программ для построения набора. Он
использует валидаторы и runner из `baseline/`, повторяет положительные результаты,
сохраняет выбранный `.in` и журнал проверки каждого кандидата без исходников организаторов и ключей доступа в `results/`.
Кеш компиляции остаётся в игнорируемом `.runs/`.

По первичным официальным ответам приняты семь пар: `2-1`–`2-4`, `7-1`, `7-2`,
`8-1`. Общий счёт команды после второго ответа — 13/50. Подробный разбор и
отрицательные исходы находятся в
[`research/2026-11-28-common-cpp-set.md`](../../research/2026-11-28-common-cpp-set.md).

```powershell
python solutions/common_cpp_set/run.py --problem 2 --wrong 1
python solutions/common_cpp_set/run.py --problem 8 --wrong 1
python solutions/common_cpp_set/verify.py
python contest.py doctor --workspace solutions/common_cpp_set --json
python contest.py submit --workspace solutions/common_cpp_set
```

Команду `run.py` повторяют для `--wrong 1`–`5`. Официальный исход определяется
только сохранённым ответом платформы в `results/`. Локальный timeout не считается
доказанным официальным превышением лимита.
