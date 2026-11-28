import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'solutions/llm_baseline'))
from core import BaselineError
from local_agent import ReplayClient
from task_agent import contract_for, discover_task, run_task, task_lock


class TaskAgentTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.task = self.root/'task_2'
        self.task.mkdir()
        (self.task/'statement.md').write_text('Два положительных целых числа; найти НОД.')
        (self.task/'2-correct.py').write_text('import math\na=int(input());b=int(input());print(math.gcd(a,b))\n')
        (self.task/'2-1.py').write_text('a=int(input());b=int(input());print(min(a,b))\n')
        (self.task/'2-2.py').write_text('a=int(input());b=int(input());print(max(a,b))\n')
        self.replays = self.root/'replays'
        self.replays.mkdir()
        for pair in ('2-1', '2-2'):
            (self.replays/f'{pair}.json').write_text(json.dumps([
                {'tool': 'select_skills', 'args': {'names': ['arithmetic'], 'reason': 'Проверить НОД'}},
                {'tool': 'run_pair', 'args': {'input': '6\n4\n'}},
                {'tool': 'finish', 'args': {'reason': 'Этот ответ не должен потребоваться'}}
            ]))
        self.run_dir = self.root/'run'

    def factory(self, target):
        return ReplayClient(self.replays/f'{target.pair}.json')

    def run_known(self, **kwargs):
        # Явно регистрируем контракт синтетической тестовой задачи.
        with patch('task_agent.contract_for', return_value=2):
            return run_task(self.task, self.run_dir, self.factory, **kwargs)

    def test_discovers_all_programs_and_ignores_old_results(self):
        (self.task/'local_results').mkdir()
        (self.task/'local_results/2-3.py').write_text('print(0)')
        self.assertEqual([t.pair for t in discover_task(self.task)], ['2-1', '2-2'])
        (self.task/'2-1.cpp').write_text('int main(){}')
        with self.assertRaises(BaselineError):
            discover_task(self.task)

    def test_full_task_real_execution_one_candidate_each_no_network(self):
        with patch('urllib.request.urlopen', side_effect=AssertionError('Нет сети')):
            result = self.run_known(max_calls=6)
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(result['model_calls'], 4)
        self.assertEqual({p.name for p in (self.run_dir/'candidates').glob('*.in')}, {'2-1.in', '2-2.in'})
        for pair, entry in result['programs'].items():
            self.assertEqual(entry['status'], 'saved_locally')
            self.assertEqual(Path(entry['candidate']).read_bytes(), b'6\n4\n')
            evidence = json.loads((self.run_dir/f'candidates/{pair}.json').read_text())
            self.assertEqual(len(evidence['checks']), 2)
            prompt = json.loads((self.run_dir/f'programs/{pair}/prompt.json').read_text())
            material = json.loads(prompt[1]['content'])
            self.assertEqual(material['checked'], (self.task/f'{pair}.py').read_text())

    def test_unrecognized_condition_is_not_trusted_by_filename(self):
        self.assertIsNone(contract_for(self.task/'statement.md'))
        def forbidden(target):
            raise AssertionError('Не обращаться к модели без адаптера')
        result = run_task(self.task, self.run_dir, forbidden)
        self.assertEqual(result['model_calls'], 0)
        self.assertTrue(all(e['status'] == 'validation_unsupported' for e in result['programs'].values()))

    def test_unknown_selected_program_is_rejected(self):
        with self.assertRaises(BaselineError):
            discover_task(self.task,[3])
        with self.assertRaises(BaselineError):
            discover_task(self.task,[1,1])

    def test_resume_complete_never_calls_model_again(self):
        before = self.run_known(max_calls=6)
        with patch.object(self, 'factory', side_effect=AssertionError('Не повторять')):
            after = self.run_known(max_calls=6, resume=True)
        self.assertEqual(after['model_calls'], before['model_calls'])
        self.assertEqual(after['status'], 'complete')

    def test_resume_continues_only_pending_programs(self):
        first = self.run_known(max_calls=1)
        self.assertEqual(first['status'], 'budget_exhausted')
        self.assertEqual(first['programs']['2-2']['status'], 'pending')
        original = self.factory
        seen = []
        def factory(target):
            seen.append(target.pair)
            return original(target)
        with patch.object(self, 'factory', side_effect=factory):
            result = self.run_known(max_calls=4, resume=True)
        self.assertEqual(seen, ['2-2'])
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['programs']['2-2']['status'], 'saved_locally')

    def test_source_change_or_tampered_candidate_blocks_resume(self):
        self.run_known(max_calls=6)
        (self.run_dir/'programs/2-1/2-1.in').write_text('8\n4\n')
        with self.assertRaises(BaselineError):
            self.run_known(max_calls=6, resume=True)
        (self.task/'2-1.py').write_text('print(0)')
        with self.assertRaises(BaselineError):
            self.run_known(max_calls=6, resume=True)

    def test_failure_is_checkpointed_and_remaining_program_is_pending(self):
        class FailingClient:
            def complete(self, messages, max_tokens):
                raise RuntimeError('Не сохранять этот текст в журнал')
        with patch('task_agent.contract_for', return_value=2):
            result = run_task(self.task, self.run_dir, lambda target: FailingClient())
        self.assertEqual(result['model_calls'], 1)
        self.assertEqual(result['status'], 'execution_error')
        self.assertEqual(result['programs']['2-2']['status'], 'pending')
        self.assertNotIn('Не сохранять этот текст', (self.run_dir/'task.json').read_text())

    def test_interrupted_session_without_evidence_is_not_duplicated(self):
        self.run_known(max_calls=1)
        path = self.run_dir/'task.json'
        state = json.loads(path.read_text())
        state['programs']['2-1']['status'] = 'running'
        path.write_text(json.dumps(state))
        result = self.run_known(max_calls=4, resume=True)
        self.assertEqual(result['programs']['2-1']['status'], 'interrupted')
        self.assertEqual(result['programs']['2-2']['status'], 'saved_locally')

    def test_live_run_cannot_be_started_twice(self):
        self.run_dir.mkdir()
        with task_lock(self.run_dir):
            with self.assertRaises(BaselineError):
                with task_lock(self.run_dir):
                    self.fail('Не должны получить вторую блокировку')


if __name__ == '__main__':
    unittest.main()
