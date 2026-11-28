"""Контракт адресного поиска без обращения к модели или платформе."""
import itertools
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'tests'))
from support import profile_module
_profile=profile_module(1)
Tools=_profile.Tools
independent_address=_profile.independent_address
fuzz_cases=_profile.fuzz_cases
grid_cases=_profile.grid_cases
from engine.agent import ReplayClient, local_target, run_session
from engine.validation import validate


def brute(values):
    k,m,k2,p2,n2=values
    found=[]
    if n2<=m:
        for x in range(1,max(k,k2)+1):
            f=(k2-1)//x
            if (f//m+1,f%m+1)==(p2,n2):
                f1=(k-1)//x;found.append((f1//m+1,f1%m+1))
    if not found:return '-1 -1'
    answer=[]
    for i in range(2):
        coordinates={v[i] for v in found}
        answer.append(str(next(iter(coordinates))) if len(coordinates)==1 else '0')
    return ' '.join(answer)


class AddressProfileTest(unittest.TestCase):
    def test_interval_oracle_matches_exhaustive_small_houses(self):
        for values in itertools.product(range(1,6),repeat=5):
            data=(' '.join(map(str,values))+'\n').encode()
            self.assertEqual(independent_address(data),brute(values),values)

    def test_oracle_handles_unbounded_latent_parameter_and_maximum_inputs(self):
        self.assertEqual(independent_address(b'1000000 1 1 1 1\n'),'0 1')
        self.assertEqual(independent_address(b'1 1000000 1000000 1 1\n'),'1 1')
        self.assertEqual(independent_address(b'1000000 1 1000000 1 2\n'),'-1 -1')

    def test_fuzz_is_legal_reproducible_and_covers_consistency_classes(self):
        args={'limit':128,'seed':42};total,cases=fuzz_cases(args)
        self.assertEqual(total,128);self.assertEqual(cases,fuzz_cases(args)[1])
        self.assertNotEqual(cases,fuzz_cases(dict(args,seed=43))[1])
        for data in cases:validate(1,data.encode())
        outcomes={independent_address(data.encode()) for data in cases}
        self.assertIn('-1 -1',outcomes)
        self.assertTrue(any(outcome!='-1 -1' for outcome in outcomes))
        for args in [{'limit':0,'seed':1},{'limit':129,'seed':1},{'limit':3,'seed':True}]:
            with self.assertRaises(ValueError):fuzz_cases(args)

    def test_grid_covers_small_product_and_samples_large_without_materialization(self):
        names=['K1','M','K2','P2','N2']
        args={'domains':{n:[1,2] for n in names},'limit':128,'seed':3}
        total,cases=grid_cases(args);self.assertEqual(total,32);self.assertEqual(len(set(cases)),32)
        self.assertEqual(set(cases),{' '.join(map(str,v))+'\n' for v in itertools.product([1,2],repeat=5)})
        args['domains']={n:{'min':1,'max':10**6} for n in names};args['limit']=4
        total,cases=grid_cases(args);self.assertEqual(total,10**30);self.assertEqual(len(cases),4)
        self.assertEqual(cases,grid_cases(args)[1])
        args['domains']['M']=[True]
        with self.assertRaises(ValueError):grid_cases(args)

    def test_actual_grid_autosave_and_cache_resume(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);task=root/'task';task.mkdir()
            (task/'statement.md').write_text('Адреса квартир')
            (task/'1-correct.py').write_text('input();print("1 1")\n')
            (task/'1-1.py').write_text('input();print("0 0")\n')
            target=local_target(task,1,1);tools=Tools(target,root/'run',validation_problem=1)
            args={'domains':{n:[1] for n in ['K1','M','K2','P2','N2']},'limit':1,'seed':7}
            replay=root/'replay.json';replay.write_text(json.dumps([
                {'tool':'select_skills','args':{'names':['arithmetic'],'reason':'Целочисленные адреса'}},
                {'tool':'run_address_grid','args':args}]))
            result=run_session(ReplayClient(replay),tools,max_turns=2,auto_save=True)
            self.assertEqual(result['status'],'saved_locally')
            evidence=json.loads((root/'run/evidence.json').read_text())
            self.assertTrue(all(c['confirmed'] and c['independent_expected']=='1 1' for c in evidence['checks']))
            resumed=Tools(target,root/'run',validation_problem=1)
            resumed.call('select_skills',{'names':[],'reason':'Продолжение'})
            self.assertEqual(resumed.call('run_pair',{'input':'1 1 1 1 1\n'})['status'],'duplicate_candidate')
            (task/'1-correct.py').write_text('input();print("2 2")\n')
            other=Tools(local_target(task,1,1),root/'other',validation_problem=1)
            result=other.check(b'1 1 1 1 1\n')
            self.assertEqual(result['status'],'independent_reference_error');self.assertFalse(result['confirmed'])


if __name__=='__main__':unittest.main()
