"""Профили задач: изоляция, снимки и исполнение replay без сети."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'experiment'), str(ROOT/'solutions/llm_baseline')]
from core import BaselineError
from harness import main, profile_material, read_frozen_profile, start_profile
from local_agent import ReplayClient, resolve_skill_catalog


class ExperimentProfilesTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.materials = self.root/'materials'
        self.materials.mkdir()
        (self.materials/'statement.md').write_text('Два натуральных числа, найти НОД.')
        (self.materials/'2-correct.py').write_text('import math\na=int(input());b=int(input());print(math.gcd(a,b))\n')
        (self.materials/'2-1.py').write_text('a=int(input());b=int(input());print(min(a,b))\n')
        (self.materials/'2-2.py').write_text('a=int(input());b=int(input());print(max(a,b))\n')
        self.replays = self.root/'replays'
        self.replays.mkdir()
        for pair in ['2-1', '2-2']:
            (self.replays/f'{pair}.json').write_text(json.dumps([
                {'tool': 'select_skills', 'args': {'names': ['task-strategy'], 'reason': 'Локальная стратегия'}},
                {'tool': 'run_pair', 'args': {'input': '6\n4\n'}},
            ]))

    def make_profile(self, name, body):
        directory = self.root/name
        skill = directory/'skills/task-strategy/SKILL.md'
        skill.parent.mkdir(parents=True)
        skill.write_text('---\nname: task-strategy\ndescription: Локальная инструкция профиля.\n---\n'+body)
        config = json.loads((ROOT/'experiment/task_2/config.json').read_text())
        config.pop('programs', None)
        config.update(materials_dir=str(self.materials), max_model_calls=6,
                      shared_skills=['arithmetic'], turns_per_program=4)
        (directory/'config.json').write_text(json.dumps(config))
        (directory/'prompt.md').write_text('Индивидуальный промпт '+name)
        return directory

    def factory(self, target):
        return ReplayClient(self.replays/f'{target.pair}.json')

    def start(self, profile, **kwargs):
        config, catalog, instructions, _ = profile_material(profile)
        with patch('task_agent.contract_for', return_value=2), patch(
                'urllib.request.urlopen', side_effect=AssertionError('Сеть запрещена')):
            return start_profile(profile, config, catalog, instructions, self.factory, **kwargs)

    def test_profiles_have_separate_skills_prompts_and_results(self):
        a = self.make_profile('profile_a', 'Только инструкция А')
        b = self.make_profile('profile_b', 'Только инструкция Б')
        run_a, state_a = self.start(a)
        run_b, state_b = self.start(b)
        self.assertEqual(state_a['status'], 'complete')
        self.assertEqual(state_b['status'], 'complete')
        self.assertEqual(run_a.parent, a/'.runs')
        self.assertEqual(run_b.parent, b/'.runs')
        for run, expected, absent in [(run_a, 'Только инструкция А', 'Только инструкция Б'),
                                       (run_b, 'Только инструкция Б', 'Только инструкция А')]:
            session = json.loads((run/'programs/2-1/session.json').read_text())
            selected = session['turns'][0]['result']['skills']['task-strategy']
            self.assertIn(expected, selected)
            self.assertNotIn(absent, selected)
            self.assertEqual((run/'candidates/2-1.in').read_text(), '6\n4\n')
            evidence = json.loads((run/'candidates/2-1.json').read_text())
            self.assertEqual(len(evidence['checks']), 2)

    def test_local_skill_can_override_shared_skill_without_changing_another_profile(self):
        a = self.make_profile('a', 'А')
        b = self.make_profile('b', 'Б')
        override = a/'skills/arithmetic/SKILL.md'
        override.parent.mkdir()
        override.write_text('---\nname: arithmetic\ndescription: Локальная арифметика.\n---\nОсобая инструкция только А')
        catalog_a = resolve_skill_catalog(a/'skills', ['arithmetic'])
        catalog_b = resolve_skill_catalog(b/'skills', ['arithmetic'])
        self.assertIn('Особая инструкция только А', catalog_a['arithmetic']['body'])
        self.assertNotIn('Особая инструкция только А', catalog_b['arithmetic']['body'])
        self.assertNotIn('geometry', catalog_a)

    def test_resume_uses_frozen_profile_and_never_repeats_completed_work(self):
        profile = self.make_profile('a', 'Исходный скилл')
        run, before = self.start(profile)
        (profile/'prompt.md').write_text('Полностью другой промпт')
        (profile/'skills/task-strategy/SKILL.md').write_text('Новая сломанная версия')
        config, catalog, instructions = read_frozen_profile(profile, run)
        self.assertIn('Исходный скилл', catalog['task-strategy']['body'])
        self.assertNotIn('Полностью другой промпт', instructions)
        with patch('task_agent.contract_for', return_value=2):
            def forbidden(target):
                raise AssertionError('Не повторять обращение к модели')
            _, after = start_profile(profile, config, catalog, instructions, forbidden, resume=run.name)
        self.assertEqual(after['model_calls'], before['model_calls'])
        self.assertEqual(after['status'], 'complete')

    def test_changed_snapshot_or_foreign_profile_cannot_resume(self):
        a = self.make_profile('a', 'Исходный скилл')
        b = self.make_profile('b', 'Другой скилл')
        run, _ = self.start(a)
        with self.assertRaises(BaselineError):
            read_frozen_profile(b, run)
        (run/'profile/skills/task-strategy/SKILL.md').write_text('Подменённый скилл')
        with self.assertRaises(BaselineError):
            read_frozen_profile(a, run)

    def test_explicit_budget_is_frozen_and_later_resume_keeps_extended_budget(self):
        profile = self.make_profile('a', 'Скилл')
        run, _ = self.start(profile, max_model_calls=8)
        config, _, _ = read_frozen_profile(profile, run)
        self.assertEqual(config['max_model_calls'], 8)
        _, extended = self.start(profile, resume=run.name, max_model_calls=10)
        self.assertEqual(extended['limits']['max_model_calls'], 10)
        _, continued = self.start(profile, resume=run.name)
        self.assertEqual(continued['limits']['max_model_calls'], 10)

    def test_inspect_and_replay_cli_need_neither_api_nor_credentials(self):
        profile = self.make_profile('a', 'Скилл')
        with patch('urllib.request.urlopen', side_effect=AssertionError('Нет сети')):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(main(profile, ['--inspect']), 0)
            self.assertFalse((profile/'.runs').exists())
            info = json.loads(output.getvalue())
            self.assertEqual(info['programs'], ['2-1', '2-2'])
            with patch('task_agent.contract_for', return_value=2), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(profile, ['--replay-dir', str(self.replays)]), 0)

    def test_program_selection_is_respected_and_frozen(self):
        profile = self.make_profile('a', 'Скилл')
        path = profile/'config.json'
        config = json.loads(path.read_text())
        config['programs'] = [2]
        path.write_text(json.dumps(config))
        run, result = self.start(profile)
        self.assertEqual(set(result['programs']), {'2-2'})
        self.assertFalse((run/'candidates/2-1.in').exists())
        config['programs'] = [1]
        path.write_text(json.dumps(config))
        _, resumed = self.start(profile, resume=run.name)
        self.assertEqual(set(resumed['programs']), {'2-2'})

    def test_all_ten_profiles_discover_their_materials_without_execution(self):
        for task in range(1, 11):
            with self.subTest(task=task):
                profile = ROOT/f'experiment/task_{task}'
                def fake_discover(directory, wrong_ids=None):
                    return [SimpleNamespace(problem_id=task, pair=f'{task}-{w}')
                            for w in (wrong_ids or range(1, 6))]
                with patch('harness.discover_task', side_effect=fake_discover):
                    config, catalog, _, targets = profile_material(profile)
                self.assertEqual(config['task_id'], task)
                self.assertEqual([t.pair for t in targets],
                                 [f'{task}-{w}' for w in config.get('programs', range(1, 6))])
                self.assertIn('core', catalog)
                self.assertIn('task-strategy', catalog)


if __name__ == '__main__':
    unittest.main()
