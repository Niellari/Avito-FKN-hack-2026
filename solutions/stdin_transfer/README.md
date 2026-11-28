# Перенос поиска на задачи со стандартным вводом

Исследование [#24](https://github.com/streetsoulZIP/FKN-hack/issues/24) сравнивает повтор опубликованного примера, общие мутации допустимого входа и случайные допустимые входы при одинаковом числе новых проверок (до 32 на способ и задачу). Исходные данные — открытый [CodeContests](https://huggingface.co/datasets/deepmind/code_contests), ревизия `802411c3010cb00d1b05bad57ca77365a3c699d6`, лицензия [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Выбраны три разные задачи из `valid`, строки 8, 11, 16. Описание, открытый пример, индексы и SHA-256 выбранных программ сохранены в `upstream/<task>/manifest.json`. Приватные и сгенерированные тесты источника не использованы.

Выбор пары сделан скриптом `prepare.py`: кратчайшие исходники Python 3, которые проходят опубликованный пример. Для `coins` результат сверяется семантически, так как допустимо более одного ответа. Исходники, выбранные до поиска, сохранены в `upstream/`. Скрипт запускает незнакомые программы в отдельном дочернем Python с ограничением времени и проверкой AST; это не полноценная песочница. Используйте только доверенную копию закреплённых исходников.

Из корня репозитория:

```powershell
python solutions/stdin_transfer/run.py --task coins
python solutions/stdin_transfer/run.py --task story
python solutions/stdin_transfer/run.py --task permutation
```

Для повторной подготовки исходников требуется доступ к публичному API Hugging Face:

```powershell
python solutions/stdin_transfer/prepare.py coins
python solutions/stdin_transfer/prepare.py story
python solutions/stdin_transfer/prepare.py permutation
```

`run.py` использует правило преобразований из `solutions/transfer_mutations/run.py`, проверяет ограничения входа, эталон отдельным оракулом, затем повторяет каждый различающийся исход проверяемой программы. Полные входы, выходы, статусы, хеши и время записываются в `results/<task>.json`. Никаких входов для ФКН этот вариант не добавляет и официальной отправки не делает.

Отдельный диагностический контроль меняет лишь один случай опубликованного примера на вход, а для `story` — одно слово. Его собственный протокол сохранён в `single_case_control.json`; первичные JSON остаются без изменений:

```powershell
python solutions/stdin_transfer/single_case_control.py --task coins
python solutions/stdin_transfer/single_case_control.py --task story
python solutions/stdin_transfer/single_case_control.py --task permutation
```
