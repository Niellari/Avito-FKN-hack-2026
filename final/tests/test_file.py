"""Малые семейства файлов и независимая проверка семантики переходов."""
import itertools
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'tests'))
from support import profile_module
_profile=profile_module(3)
Tools=_profile.Tools
fuzz_cases=_profile.fuzz_cases
permutation_cases=_profile.permutation_cases
render=_profile.render
hash_family=_profile.hash_family
scale_input=_profile.scale_input
from engine.file_manager_check import parse_input, graph, distance, valid_output
from engine.agent import ReplayClient, local_target, run_session


class FileProfileTest(unittest.TestCase):
    def test_fuzz_is_reproducible_and_stays_in_checker_domain(self):
        args={'limit':128,'seed':42};cases=fuzz_cases(args)
        self.assertEqual(len(cases),128);self.assertEqual(cases,fuzz_cases(args))
        self.assertNotEqual(cases,fuzz_cases(dict(args,seed=43)))
        for case in cases:
            names,targets=parse_input(case.encode())
            self.assertLessEqual(len(names),40);self.assertLessEqual(max(map(len,names)),200)
            self.assertEqual(len(names),len(set(names)));self.assertTrue(targets)
        for args in [{'limit':129,'seed':1},{'limit':3,'seed':True}]:
            with self.assertRaises(ValueError):fuzz_cases(args)

    def test_permutations_preserve_names_and_numeric_targets(self):
        args={'names':['a','ab','ba'],'targets':[3,1],'limit':128,'seed':9}
        cases=permutation_cases(args);self.assertEqual(len(cases),6)
        self.assertEqual(cases,permutation_cases(args));self.assertEqual(cases[0],render(args['names'],args['targets']))
        for case in cases:
            names,targets=parse_input(case.encode())
            self.assertEqual(set(names),set(args['names']));self.assertEqual(targets,[2,0])
        with self.assertRaises(ValueError):permutation_cases(dict(args,targets=[True]))

    def test_checker_distances_match_direct_prefix_simulation_and_floyd(self):
        pool=['a','aa','ab','b','ba','bb']
        for chosen in itertools.combinations(pool,4):
            for names in itertools.permutations(chosen):
                n=len(names);matrix=[[0 if i==j else 999 for j in range(n)] for i in range(n)]
                prefixes={name[:length] for name in names for length in range(1,len(name)+1)}
                for start in range(n):
                    for delta in [-1,1]:matrix[start][(start+delta)%n]=1
                    for prefix in prefixes:
                        dest=next((start+delta)%n for delta in range(n) if names[(start+delta)%n].startswith(prefix))
                        matrix[start][dest]=min(matrix[start][dest],len(prefix)+1)
                for middle in range(n):
                    for a in range(n):
                        for b in range(n):matrix[a][b]=min(matrix[a][b],matrix[a][middle]+matrix[middle][b])
                adjacency=graph(names)
                for a,b in itertools.product(range(n),repeat=2):self.assertEqual(distance(adjacency,a,b),matrix[a][b])

    def test_different_optimal_outputs_are_accepted_but_wrong_routes_are_not(self):
        data=render(['a','b','c','d'],[3]).encode()
        for output in [b'2\ndown\ndown\n',b'2\nup\nup\n',b'2\nAlt\nc\n']:
            self.assertTrue(valid_output(data,output))
        self.assertFalse(valid_output(data,b'1\ndown\n'))
        self.assertFalse(valid_output(data,b'2\ndown\nup\n'))

    def test_real_semantic_autosave_and_resume_cache(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);task=root/'task';task.mkdir();(task/'statement.md').write_text('Файлы')
            (task/'3-correct.py').write_text('import sys;sys.stdin.read();print("1\\ndown")\n')
            (task/'3-1.py').write_text('import sys;sys.stdin.read();print("1\\nup")\n')
            target=local_target(task,3,1);tools=Tools(target,root/'run',validation_problem=3)
            args={'names':['a','b','c'],'targets':[2],'limit':1,'seed':1}
            replay=root/'replay.json';replay.write_text(json.dumps([
                {'tool':'select_skills','args':{'names':['graphs'],'reason':'Переходы между файлами'}},
                {'tool':'run_file_permutations','args':args}]))
            result=run_session(ReplayClient(replay),tools,max_turns=2,auto_save=True)
            self.assertEqual(result['status'],'saved_locally')
            evidence=json.loads((root/'run/evidence.json').read_text())
            self.assertTrue(all(c['confirmed'] for c in evidence['checks']))
            resumed=Tools(target,root/'run',validation_problem=3);resumed.call('select_skills',{'names':[],'reason':'Продолжение'})
            self.assertEqual(resumed.call('run_pair',{'input':render(args['names'],args['targets'])})['status'],'duplicate_candidate')

    def test_new_hash_collisions_are_real_and_suffix_preserves_hash(self):
        args={'base':13,'modulus':17,'word_length':3,'suffix':'ab','files':8,'limit':4,'seed':7}
        cases,collision=hash_family(args);self.assertIsNotNone(collision)
        def polynomial(s):return sum(ord(c)*pow(args['base'],len(s)-1-i,args['modulus']) for i,c in enumerate(s))%args['modulus']
        self.assertNotEqual(collision['first'],collision['second'])
        self.assertEqual(polynomial(collision['first']),polynomial(collision['second']))
        self.assertEqual(polynomial(collision['first']+'ab'),polynomial(collision['second']+'ab'))
        self.assertEqual((cases,collision),hash_family(args))
        for case in cases:
            names,targets=parse_input(case.encode())
            self.assertEqual(names[targets[0]],collision['first']+'ab')
            self.assertEqual(names[targets[1]],collision['second']+'ab')

    def test_scale_satisfies_full_statement_and_zero_output_checker(self):
        args={'files':1000,'length':2000,'common_prefix':1997,'queries':10,'seed':2}
        data=scale_input(args).encode();names,targets=parse_input(data)
        self.assertEqual(len(names),1000);self.assertEqual(len(set(names)),1000)
        self.assertTrue(all(len(n)==2000 for n in names));self.assertEqual(targets,[0]*10)
        self.assertTrue(valid_output(data,b'0\n'*10));self.assertFalse(valid_output(data,b'0\n'*9))
        with self.assertRaises(ValueError):scale_input(dict(args,common_prefix=1999))

    def test_scale_cpu_requires_three_repeats_and_a_passing_reference(self):
        def execution(cpu,output='0\n'):
            return {'status':'ok','returncode':0,'stdout':output,'stderr':'','elapsed_seconds':5,
                    'cpu_seconds':cpu,'truncated_stdout':False,'truncated_stderr':False}
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);task=root/'task';task.mkdir();(task/'statement.md').write_text('Файлы')
            for name in ['3-correct.py','3-1.py']:(task/name).write_text('print(0)\n')
            target=local_target(task,3,1)
            tools=Tools(target,root/'run',validation_problem=3);tools.call('select_skills',{'names':[],'reason':'CPU'})
            args={'files':41,'length':201,'common_prefix':198,'queries':1,'seed':4}
            with patch.object(_profile,'measured_run',side_effect=[execution(.02),execution(.7)]*3) as mocked:
                result=tools.call('run_file_scale',args)
            self.assertEqual(result['status'],'saved_locally');self.assertEqual(mocked.call_count,6)
            self.assertEqual(len(result['evidence']['checks']),2);self.assertTrue(valid_output(tools.saved.read_bytes(),b'0\n'))
            other=Tools(target,root/'other',validation_problem=3);other.call('select_skills',{'names':[],'reason':'CPU'})
            with patch.object(_profile,'measured_run',side_effect=[execution(.6),execution(.8)]):
                result=other.call('run_file_scale',args)
            self.assertEqual(result['status'],'scale_not_confirmed');self.assertIsNone(other.saved)

    def test_repeated_negative_fuzz_is_bounded_including_resume(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);task=root/'task';task.mkdir();(task/'statement.md').write_text('Файлы')
            for name in ['3-correct.py','3-1.py']:(task/name).write_text('print(0)\n')
            target=local_target(task,3,1);tools=Tools(target,root/'run',validation_problem=3)
            tools.call('select_skills',{'names':[],'reason':'Поиск'})
            with patch.object(tools,'check',return_value={'status':'same','confirmed':False}):
                for seed in [1,2]:self.assertFalse(tools.call('run_file_fuzz',{'limit':1,'seed':seed})['confirmed'])
            self.assertEqual(tools.call('run_file_fuzz',{'limit':1,'seed':3})['status'],'fuzz_budget_exhausted')
            resumed=Tools(target,root/'run',validation_problem=3);resumed.call('select_skills',{'names':[],'reason':'Продолжение'})
            with patch.object(resumed.runner,'run',side_effect=AssertionError('Повторного запуска нет')):
                self.assertEqual(resumed.call('run_file_fuzz',{'limit':1,'seed':4})['status'],'fuzz_budget_exhausted')


if __name__=='__main__':unittest.main()
