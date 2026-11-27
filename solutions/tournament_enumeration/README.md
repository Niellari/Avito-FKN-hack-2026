# Перебор турнирных очков

Эксперимент [#6](https://github.com/streetsoulZIP/FKN-hack/issues/6) перечисляет
все разные последовательности очков, которые возникают при результатах матчей для
2–5 команд. Общие 16 случаев из эксперимента #5 исключены. Вход проверяется
валидатором, выход — семантическим checker задачи 7.

Официально приняты `7-3` и `7-4`; первичный ответ сохранён в
[`results/a4dedd44-0495-422a-9a9e-a5d87047a879.json`](results/a4dedd44-0495-422a-9a9e-a5d87047a879.json).
На `7-5` перебор не выявил расхождения. Подробности — в
[`research/2026-11-28-tournament-enumeration.md`](../../research/2026-11-28-tournament-enumeration.md).

```powershell
python solutions/tournament_enumeration/run.py --wrong 3
python solutions/tournament_enumeration/run.py --wrong 4
python solutions/tournament_enumeration/run.py --wrong 5
python solutions/tournament_enumeration/verify.py
python contest.py doctor --workspace solutions/tournament_enumeration --json
python contest.py submit --workspace solutions/tournament_enumeration
```

`results/local-*.json` хранит хеши, параметры и результаты кандидатов без исходников
организаторов. Официальное принятие подтверждает только `results/<submission-id>.json`.
