# Аналогии и механизмы ошибок для поиска входов

Исследование [#19](https://github.com/streetsoulZIP/FKN-hack/issues/19) сравнивает четыре вида контекста на новых внешних задачах. Источник: CodeContests, закреплённая ревизия и строки указаны в `protocol.json`, лицензия CC BY 4.0. Используются только публичные условия и примеры; закрытые и сгенерированные тесты корпуса не загружаются.

Из корня репозитория последовательно подготовьте пары:

```powershell
python solutions/retrieval_search/prepare.py miracle
python solutions/retrieval_search/prepare.py memory
python solutions/retrieval_search/prepare.py min_mex
```

Затем выполните по одному вызову модели для каждой записи `order` в `protocol.json`:

```powershell
python solutions/retrieval_search/run.py --task miracle --arm none
```

Аналогично для остальных задач и режимов. Скрипт не перезаписывает существующий результат. `run.py` сохраняет полный публичный промпт, ответ, usage, входы, результаты запуска, хеши кода и источников. Для задачи с несколькими допустимыми ответами действует семантический checker. Каждый положительный результат повторяется обычным запуском. Это локальное подтверждение на внешнем корпусе, не официальный результат ФКН.

В первичном запуске модель часто пропускала начальное число случаев. Только для отдельной проверки уже сохранённых ответов выполните:

```powershell
python solutions/retrieval_search/format_diagnostic.py --task memory
python solutions/retrieval_search/format_diagnostic.py --task min_mex
python solutions/retrieval_search/positive_control.py
```

Диагностика добавляет `t=1` только к однозначному единичному случаю; для оборванного JSON берёт только завершённые строки. Первичные файлы не меняются, новых вызовов модели нет. Положительный контроль перебирает двузначные случаи `memory` и не относится ни к одному модельному режиму. Подробные результаты и ограничения — в [отчёте](../../research/2026-11-28-retrieval-search.md).
