# Ограниченная трасса как обратная связь модели

Исследование [#21](https://github.com/streetsoulZIP/FKN-hack/issues/21) сравнивает один вызов модели с обычными итоговыми ответами и один вызов с теми же ответами плюс ограниченную трассу исполнения. Открытый источник — [CodeContests](https://huggingface.co/datasets/deepmind/code_contests), ревизия `802411c3010cb00d1b05bad57ca77365a3c699d6`, лицензия [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), строки `valid` 60, 66, 67. В `upstream/` лежат только публичные условия, примеры и закреплённые пары программ. Приватные и сгенерированные тесты корпуса не использованы.

Сначала из корня репозитория подготовьте проверенную трассу опубликованного примера:

```powershell
python solutions/trace_feedback/prepare_trace.py --task mocha_math
python solutions/trace_feedback/prepare_trace.py --task dislike_threes
python solutions/trace_feedback/prepare_trace.py --task opposite
```

Затем по порядку в `protocol.json` выполните по одному вызову для каждой ветви:

```powershell
python solutions/trace_feedback/run.py --task mocha_math --arm verdict
python solutions/trace_feedback/run.py --task mocha_math --arm trace
python solutions/trace_feedback/run.py --task dislike_threes --arm trace
python solutions/trace_feedback/run.py --task dislike_threes --arm verdict
python solutions/trace_feedback/run.py --task opposite --arm verdict
python solutions/trace_feedback/run.py --task opposite --arm trace
```

Модель возвращает не более 12 строк stdin. Каждый вход проверяется ручным валидатором по условию; эталон сверяется с отдельным оракулом, различающийся ответ обычной проверяемой программы повторяется. Трасса снимается только с публичного примера и перед использованием сверяется с обычным запуском. Полные ответы модели, входы, исходы, usage и хеши сохраняются в `results/`. Файлы не перезаписываются; перед повторным запуском проверьте уже сохранённые результаты. Это внешний локальный опыт, а не официальная отправка ФКН.

Три ответа с трассой в первичном опыте пришли как JSON-массивы вместо требуемого объекта. Отдельная ретроспективная команда `python solutions/trace_feedback/format_diagnostic.py --task <имя>` проверяет сохранённые массивы обычным runner без нового вызова модели и пишет отдельный JSON; первичные результаты не заменяются. Текущий runner принимает обе формы JSON. Для точного повторения первоначального строгого разбора используйте commit `9c59045`.
