# Границы вместимости рюкзака

Вариант [эксперимента #13](https://github.com/streetsoulZIP/FKN-hack/issues/13)
проверяет открытые программы `4-4` и `4-5` на двух семействах: отсутствие
помещающегося предмета при изменении вместимости на единицу и несколько близких
конкурирующих оптимумов. Для каждого входа точный оптимум вычисляется динамическим
программированием и сверяется с эталоном; verifier дополнительно перебирает
все подмножества предметов на выбранных малых входах.

Из корня репозитория:

```powershell
python solutions/knapsack_boundaries/run.py
python solutions/knapsack_boundaries/verify.py
python contest.py doctor --workspace solutions/knapsack_boundaries --json
python contest.py submit --workspace solutions/knapsack_boundaries
```

Исходы, параметры и хеши сохраняются в `results/local.json`, подтверждённые входы
— в `countertests/`. Ранее проверенные входы исключаются по SHA-256. Вызовов
модели нет.

Исходный commit генератора — `4cfc4de`. На 24 новых входах выполнены 48 проверок:
восемь повторно подтверждённых локальных расхождений для `4-4` и два для
`4-5`. Официальный [ответ](results/ff532e7f-fb49-4f75-84ea-76bfe48dc999.json)
принял обе пары; [общий снимок](results/progress.json) показал 27/50.
Подробности и ограничения — в [отчёте](../../research/2026-11-28-knapsack-boundaries.md).
