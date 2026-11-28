# Исследования

Здесь хранятся короткие воспроизводимые отчёты: анализ конкретного дефекта, сравнение генераторов, оценка runner, разбор неудачного направления. Черновые заметки без решения и одноразовые логи в Git не добавляются.

Оперативный статус и владение экспериментом находятся в GitHub Issues согласно
[`experiments/README.md`](../experiments/README.md). Отчёт в этом каталоге дополняет
карточку долговечными деталями и артефактами, но не заменяет её.

## Индекс

| Дата | Исследование | Issue | Статус | Решение или вывод | Артефакты |
|---|---|---|---|---|---|
| 2026-11-28 | [Переносимый LLM-baseline](2026-11-28-llm-baseline.md) | [#2](https://github.com/streetsoulZIP/FKN-hack/issues/2) | подтверждено | Полный путь проверен; пара `1-1` официально принята | [`solutions/llm_baseline/`](../solutions/llm_baseline/README.md) |
| 2026-11-28 | [Переносимые выводы из решений задач генерации тестовых входов](2026-11-28-transferable-test-generation-evidence.md) | [#4](https://github.com/streetsoulZIP/FKN-hack/issues/4) | обзор; гипотеза в очереди | Разобраны девять решений, их механизмы, ограничения и проверяемые выводы для FKN | [отчёт](2026-11-28-transferable-test-generation-evidence.md) |
| 2026-11-28 | [Общий набор C++ входов](2026-11-28-common-cpp-set.md) | [#5](https://github.com/streetsoulZIP/FKN-hack/issues/5) | семь пар официально приняты | Общие наборы задач 2, 7 и 8 дали 7 новых пар без вызова модели; полное сравнение с прицельным поиском не завершено | [`solutions/common_cpp_set/`](../solutions/common_cpp_set/README.md) |
| 2026-11-28 | [Перебор турнирных очков](2026-11-28-tournament-enumeration.md) | [#6](https://github.com/streetsoulZIP/FKN-hack/issues/6) | две пары официально приняты | 70 новых допустимых случаев выявили `7-3` и `7-4`; `7-5` осталась открытой | [`solutions/tournament_enumeration/`](../solutions/tournament_enumeration/README.md) |
| 2026-11-28 | [Прямая LLM-генерация Python-входов](2026-11-28-python-llm-wave.md) | [#3](https://github.com/streetsoulZIP/FKN-hack/issues/3) | две пары официально приняты | Восемь вызовов дали `1-2` и `4-2`; затем нужен прицельный поиск | [`solutions/llm_baseline/`](../solutions/llm_baseline/README.md) |
| 2026-11-28 | [Карта идей из логики задачи](2026-11-28-first-principles-search-map.md) | [#18](https://github.com/streetsoulZIP/FKN-hack/issues/18) | аналитический срез; статусы в связанных Issues | Девять проверок зарегистрированы; часть уже завершена, #9 закрыта как дубликат #11 | [отчёт](2026-11-28-first-principles-search-map.md) |
| 2026-11-28 | [Повторная проверка накопленных входов](2026-11-28-candidate-replay.md) | [#7](https://github.com/streetsoulZIP/FKN-hack/issues/7) | шесть пар официально приняты | 94 новые локальные проверки дали шесть новых принятых пар без вызова модели; общий результат 23/50 | [`solutions/candidate_replay/`](../solutions/candidate_replay/README.md) |
| 2026-11-28 | [Границы пересечения кассовых смен](2026-11-28-cashier-boundaries.md) | [#14](https://github.com/streetsoulZIP/FKN-hack/issues/14) | пара `5-4` официально принята | Пять граничных расписаний дали четыре локальных расхождения и одну новую принятую пару; общий результат 24/50 | [`solutions/cashier_boundaries/`](../solutions/cashier_boundaries/README.md) |
| 2026-11-28 | [Границы выгодной покупки карточек](2026-11-28-card-boundaries.md) | [#15](https://github.com/streetsoulZIP/FKN-hack/issues/15) | пара `6-1` официально принята | 793 новые проверки дали одну принятую пару; для `6-4` и `6-5` малая сетка результата не дала; общий итог 25/50 | [`solutions/card_boundaries/`](../solutions/card_boundaries/README.md) |
| 2026-11-28 | [Границы вместимости рюкзака](2026-11-28-knapsack-boundaries.md) | [#13](https://github.com/streetsoulZIP/FKN-hack/issues/13) | пары `4-4` и `4-5` официально приняты | 48 локальных проверок дали две новые принятые пары; общий итог 27/50 | [`solutions/knapsack_boundaries/`](../solutions/knapsack_boundaries/README.md) |
| 2026-11-28 | [Порядок и длина запросов Фибоначчи](2026-11-28-fibonacci-sequences.md) | [#17](https://github.com/streetsoulZIP/FKN-hack/issues/17) | три пары приняты, `9-3` локально разошлась, но не принята | 104 проверки 22 входов дали `9-1`, `9-2`, `9-4`; общий итог 30/50 | [`solutions/fibonacci_sequences/`](../solutions/fibonacci_sequences/README.md) |
| 2026-11-28 | [LLM, retrieval и выбор способов поиска входов](2026-11-28-llm-retrieval-search-architecture.md) | [#19](https://github.com/streetsoulZIP/FKN-hack/issues/19), [#20](https://github.com/streetsoulZIP/FKN-hack/issues/20), [#21](https://github.com/streetsoulZIP/FKN-hack/issues/21) | обзор; гипотезы в очереди | Сопоставлены RAG, выбор генератора, обратная связь от исполнения и открытые корпуса; новых запусков нет | [отчёт](2026-11-28-llm-retrieval-search-architecture.md) |
| 2026-11-28 | [Сбои систем поиска тестовых входов](2026-11-28-test-search-failure-modes.md) | [#4](https://github.com/streetsoulZIP/FKN-hack/issues/4), [#19](https://github.com/streetsoulZIP/FKN-hack/issues/19), [#20](https://github.com/streetsoulZIP/FKN-hack/issues/20), [#21](https://github.com/streetsoulZIP/FKN-hack/issues/21) | обзор; новых запусков нет | Разобраны девять проблем из статей, репозиториев и Issues, решения авторов и фактические либо вероятные проявления в FKN | [отчёт](2026-11-28-test-search-failure-modes.md) |
| 2026-11-28 | [Перенос общих мутаций на внешний срез](2026-11-28-transfer-mutations.md) | [#23](https://github.com/streetsoulZIP/FKN-hack/issues/23) | локальный опыт завершён | На одной из двух отложенных задач мутации дали подтверждённое расхождение ответов; исходные входы не дали | [`solutions/transfer_mutations/`](../solutions/transfer_mutations/README.md) |
| 2026-11-28 | [Готовые входы и ограниченный генератор модели](2026-11-28-llm-generator-comparison.md) | [#4](https://github.com/streetsoulZIP/FKN-hack/issues/4) | внешний опыт завершён | Обе формы нашли одни и те же две пары из четырёх; три ответа не прошли строгий формат | [`solutions/llm_generator_comparison/`](../solutions/llm_generator_comparison/README.md) |
| 2026-11-28 | [Момент вызова модели после локального поиска](2026-11-28-llm-timing.md) | [#22](https://github.com/streetsoulZIP/FKN-hack/issues/22) | внешний опыт завершён | Условный вызов сэкономил два запроса; преимущество 4/4 против 2/4 по исходному парсеру исчезло после ручной коррекции оболочки аргументов | [`solutions/llm_timing/`](../solutions/llm_timing/README.md) |
| 2026-11-28 | [Перенос поиска на конкурсный stdin](2026-11-28-stdin-transfer.md) | [#24](https://github.com/streetsoulZIP/FKN-hack/issues/24) | внешний опыт завершён | Мутации и случайный контроль нашли те же две новые пары на трёх задачах; случайный контроль дал больше различающих входов при равном числе проверок | [`solutions/stdin_transfer/`](../solutions/stdin_transfer/README.md) |
| 2026-11-28 | [Автоматическая схема ввода новой задачи](2026-11-28-auto-stdin-schema.md) | [#25](https://github.com/streetsoulZIP/FKN-hack/issues/25) | внешний опыт завершён | Две схемы модели из трёх дали допустимые входы; один промах в структуре stdin убрал пару, но отсекается проверкой опубликованного примера | [`solutions/auto_stdin_schema/`](../solutions/auto_stdin_schema/README.md) |
| 2026-11-28 | [Выбор модели между способами построения входов](2026-11-28-strategy-routing.md) | [#20](https://github.com/streetsoulZIP/FKN-hack/issues/20) | внешний опыт завершён | Равное распределение нашло две пары из трёх, выбор модели — одну; полный пулы показали ограничение самого портфеля | [`solutions/strategy_routing/`](../solutions/strategy_routing/README.md) |

| 2026-11-28 | [Турниры большего размера](2026-11-28-tournament-scaling.md) | [#16](https://github.com/streetsoulZIP/FKN-hack/issues/16) | пара `7-5` официально принята | Для `7-5` найден допустимый вход с шестью командами; независимый общий результат 31/50 | [`solutions/tournament_scaling/`](../solutions/tournament_scaling/README.md) |

## Как добавить

1. Создайте или получите claim на карточку `[FKN-EXP]`.
2. Скопируйте [`_template.md`](_template.md) в файл `YYYY-MM-DD-короткая-тема.md`.
3. Заполните вопрос и критерий решения до дорогого запуска.
4. Сохраните команду, входы, версию кода и наблюдения.
5. Отделите измеренное от интерпретации и предположений.
6. Добавьте строку в индекс со ссылкой на Issue и на реализацию в `solutions/`, если она появилась.

Отрицательный результат сохраняется, если он предотвращает повтор проверки той же гипотезы. Большие или регенерируемые данные не добавляются: вместо них фиксируются способ получения, идентификатор и контрольная сумма, когда это доступно.
