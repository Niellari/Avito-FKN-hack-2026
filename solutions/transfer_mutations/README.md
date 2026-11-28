# Общие мутации входов: внешний пробный срез

Это исполнимый вариант для [эксперимента #23](https://github.com/streetsoulZIP/FKN-hack/issues/23). Он сравнивает повтор исходного входа с детерминированными мутациями аргументов четырёх публичных задач [QuixBugs](https://github.com/jkoppel/QuixBugs). Здесь нет входов официального комплекта ФКН.

Протокол, разбиение и код заморожены в commit `d5fa3db`; точный внешний commit и исходные входы записаны в [`protocol.json`](protocol.json). Копии восьми небольших программ находятся в `upstream/` вместе с лицензией MIT. Для каждой задачи `run.py` сохраняет хеши исходников, протокола и самого runner в первичном JSON.

Запуск из корня репозитория:

```powershell
python solutions/transfer_mutations/run.py --task bitcount
python solutions/transfer_mutations/run.py --task max_sublist_sum
python solutions/transfer_mutations/run.py --task find_first_in_sorted
python solutions/transfer_mutations/run.py --task is_valid_parenthesization
```

Результаты лежат в [`results/`](results/), интерпретация и ограничения — в [отчёте](../../research/2026-11-28-transfer-mutations.md). Код применяет валидатор до исполнения, проверяет эталон независимым вычислением и повторяет положительный исход проверяемой программы. Локальные остановки по времени сохраняются отдельно от подтверждённого расхождения ответов.
