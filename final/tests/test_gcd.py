"""Генераторы НОД, границы CPU-контракта и потоковая запись без живого API."""
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'tests'))
from support import profile_module
_profile=profile_module(2)
Tools=_profile.Tools
classify_cpu=_profile.classify_cpu
fuzz_cases=_profile.fuzz_cases
measured_run=_profile.measured_run
write_layout=_profile.write_layout
from engine.agent import local_target
from engine.validation import validate


def execution(cpu=.1,wall=.2,output='2\n',status='ok'):
    return {'status':status,'returncode':0,'stdout':output,'stderr':'','cpu_seconds':cpu,
            'elapsed_seconds':wall,'truncated_stdout':False,'truncated_stderr':False}


class GcdProfileTest(unittest.TestCase):
    def test_fuzz_is_finite_reproducible_and_legal(self):
        args={'limit':128,'seed':42};cases=fuzz_cases(args)
        self.assertEqual(cases,fuzz_cases(args));self.assertEqual(len(cases),128)
        self.assertNotEqual(cases,fuzz_cases(dict(args,seed=43)))
        for value in cases:validate(2,value.encode())
        self.assertTrue(any(math.gcd(*map(int,value.split()))>1 for value in cases))
        for invalid in [{'limit':129,'seed':1},{'limit':2,'seed':True}]:
            with self.assertRaises(ValueError):fuzz_cases(invalid)

    def test_layout_is_exact_two_lines_and_rejects_invalid_limits(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'input'
            write_layout(path,6,4,1024)
            self.assertEqual(path.read_bytes(),b'6\n'+b' '*1024+b'4\n')
            validate(2,path.read_bytes())
            for args in [(0,4,2),(6,4,-1),(6,4,128*1024*1024+1),(6,4,True)]:
                with self.assertRaises(ValueError):write_layout(path,*args)

    def test_cpu_classification_does_not_confuse_wall_time_or_failed_reference(self):
        ref=execution()
        self.assertEqual(classify_cpu(ref,execution(cpu=.1,wall=5),'2')['status'],'same')
        self.assertTrue(classify_cpu(ref,execution(cpu=2.1),'2')['confirmed'])
        self.assertFalse(classify_cpu(execution(cpu=2.1),execution(cpu=3),'2')['confirmed'])
        self.assertFalse(classify_cpu(execution(output='3'),execution(cpu=3),'2')['confirmed'])
        self.assertFalse(classify_cpu(ref,execution(cpu=3,status='timeout'),'2')['confirmed'])

    def test_actual_wait4_measures_child_and_output(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'input';write_layout(path,6,4,20)
            result=measured_run([sys.executable,'-c','import sys;print(sum(map(int,sys.stdin.read().split())))'],path)
            self.assertEqual(result['stdout'].strip(),'10');self.assertEqual(result['status'],'ok')
            self.assertGreaterEqual(result['cpu_seconds'],0);self.assertEqual(result['measurement'],'wait4_child_cpu')
            result=measured_run([sys.executable,'-c','import time;time.sleep(2)'],path,wall_timeout=.02)
            self.assertEqual(result['status'],'timeout')

    def test_layout_requires_three_measurements_and_saves_two_confirmations(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);task=root/'task';task.mkdir()
            (task/'statement.md').write_text('НОД')
            for name in ['2-correct.py','2-1.py']:(task/name).write_text('input();input();print(2)\n')
            tools=Tools(local_target(task,2,1),root/'run',validation_problem=2)
            tools.call('select_skills',{'names':['arithmetic'],'reason':'Делимость'})
            args={'A':6,'B':4,'prefix_bytes':20}
            with patch.object(_profile,'measured_run',side_effect=[execution(),execution(cpu=3)]*3) as mocked:
                result=tools.call('run_gcd_layout',args)
            self.assertEqual(mocked.call_count,6);self.assertEqual(result['status'],'saved_locally')
            evidence=json.loads((root/'run/evidence.json').read_text());self.assertEqual(len(evidence['checks']),2)
            self.assertFalse(evidence['platform_layout_constraints_verified'])
            self.assertEqual(tools.saved.read_bytes(),b'6\n'+b' '*20+b'4\n')
            other=Tools(local_target(task,2,1),root/'other',validation_problem=2)
            other.call('select_skills',{'names':[],'reason':'Проверка устойчивости'})
            with patch.object(_profile,'measured_run',side_effect=[execution(),execution(cpu=3),execution(),execution()]):
                result=other.call('run_gcd_layout',args)
            self.assertEqual(result['status'],'layout_not_confirmed');self.assertIsNone(other.saved)


if __name__=='__main__':unittest.main()
