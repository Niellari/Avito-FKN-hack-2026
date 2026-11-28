"""Финальный пакет: локальный replay, квота, resume и независимые профили."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'experiment'),str(ROOT/'solutions/llm_baseline')]
from final.run import main
from harness import profile_material
from core import BaselineError


class FinalHarnessTest(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name);self.base=self.root/'final';self.base.mkdir()
        self.replays=self.root/'replays';self.replays.mkdir()
        (self.base/'manifest.json').write_text(json.dumps({'schema_version':1,'profiles':{'1':{},'2':{}}}))
        for task in [1,2]:
            materials=self.root/f'materials_{task}';materials.mkdir()
            (materials/'statement.md').write_text(f'Контракт {task}')
            if task==1:
                reference='print("1 1")';wrong='print("0 0")';data='1 1 1 1 1\n'
            else:
                reference='import math;print(math.gcd(int(input()),int(input())))';wrong='print(0)';data='6\n4\n'
            (materials/f'{task}-correct.py').write_text(reference+'\n');(materials/f'{task}-1.py').write_text(wrong+'\n')
            profile=self.base/'profiles'/f'task_{task}';(profile/'skills').mkdir(parents=True)
            config={'schema_version':1,'task_id':task,'materials_dir':str(materials),'model':'Qwen/Qwen3-Coder-Next',
                    'temperature':.4,'shared_skills':['arithmetic'],'max_model_calls':6,'turns_per_program':4,
                    'max_tokens':512,'program_timeout':2,'max_input_bytes':131072}
            (profile/'config.json').write_text(json.dumps(config));(profile/'prompt.md').write_text('Локальная автономная проверка.')
            (self.replays/f'{task}-1.json').write_text(json.dumps([
                {'tool':'select_skills','args':{'names':['arithmetic'],'reason':'Целые числа'}},
                {'tool':'run_pair','args':{'input':data}}]))

    def invoke(self,args):
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()),patch(
                'task_agent.contract_for',side_effect=lambda p:int(p.parent.name.split('_')[-1])),patch(
                'urllib.request.urlopen',side_effect=AssertionError('Сеть не нужна')):
            return main(args,base_dir=self.base)

    def batch(self):
        path=next((self.base/'.runs').glob('*/batch.json'))
        return path,json.loads(path.read_text())

    def test_inspect_needs_no_credentials_and_creates_no_runs(self):
        self.assertEqual(self.invoke(['--all','--inspect']),0)
        self.assertFalse((self.base/'.runs').exists())
        self.assertFalse(any((self.base/'profiles').glob('*/.runs')))

    def test_replay_batch_and_completed_resume_do_not_repeat_work(self):
        self.assertEqual(self.invoke(['--all','--replay-dir',str(self.replays)]),0)
        path,batch=self.batch();self.assertEqual(batch['status'],'complete')
        self.assertEqual(batch['locally_confirmed_pairs'],2);self.assertEqual(batch['model_calls'],4)
        self.assertFalse(batch['submission_enabled'])
        for entry in batch['profiles'].values():
            self.assertTrue((Path(entry['run_dir'])/'profile-manifest.json').exists())
            for result in entry['programs'].values():self.assertTrue(Path(result['candidate']).is_file())
        with patch('local_agent.ReplayClient.complete',side_effect=AssertionError('Не повторять')):
            self.assertEqual(self.invoke(['--resume',path.parent.name,'--replay-dir',str(self.replays)]),0)
        self.assertEqual(json.loads(path.read_text())['model_calls'],4)

    def test_quota_stops_batch_and_resume_keeps_same_profile_checkpoint(self):
        error=BaselineError('quota');error.code=429;error.api_error_code='insufficient_quota'
        with patch('local_agent.ReplayClient.complete',side_effect=error) as complete:
            self.assertEqual(self.invoke(['--all','--replay-dir',str(self.replays)]),2)
            self.assertEqual(complete.call_count,1)
        path,batch=self.batch();self.assertEqual(batch['status'],'execution_error')
        self.assertEqual(batch['profiles']['2']['status'],'pending')
        run_id=batch['profiles']['1']['run_id']
        self.assertTrue((Path(batch['profiles']['1']['run_dir'])/'task.json').exists())
        self.assertEqual(self.invoke(['--resume',path.parent.name,'--replay-dir',str(self.replays)]),0)
        after=json.loads(path.read_text());self.assertEqual(after['profiles']['1']['run_id'],run_id)
        self.assertEqual(after['model_calls'],5)
        self.assertEqual(len(list((self.base/'profiles/task_1/.runs').glob('*/task.json'))),1)

    def test_promoted_profiles_preserve_frozen_catalogs_and_material_locations(self):
        manifest=json.loads((ROOT/'final/manifest.json').read_text())
        self.assertEqual(set(manifest['profiles']),{str(n) for n in range(1,11)})
        for n in range(1,11):
            profile=ROOT/'final/profiles'/f'task_{n}'
            with patch('harness.discover_task',return_value=[SimpleNamespace(problem_id=n,pair=f'{n}-1')]):
                new,catalog_new,instructions_new,_=profile_material(profile)
            self.assertEqual(str(ROOT/'tasks'/f'task_{n}'),new['materials_dir'])
            self.assertIn('core',catalog_new);self.assertIn('task-strategy',catalog_new)
            self.assertEqual(hashlib.sha256(json.dumps(catalog_new,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),manifest['profiles'][str(n)]['catalog_sha256'])
            self.assertEqual(hashlib.sha256(instructions_new.encode()).hexdigest(),manifest['profiles'][str(n)]['instructions_sha256'])
            for filename,digest in manifest['profiles'][str(n)]['files'].items():
                self.assertEqual(hashlib.sha256((profile/filename).read_bytes()).hexdigest(),digest)


if __name__=='__main__':unittest.main()
