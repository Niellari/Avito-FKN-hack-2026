"""Проверки конечных семейств, независимого oracle и снимков инструментов без API."""
import itertools
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'tests'))
from support import profile_module
_profile=profile_module(6)
Tools=_profile.Tools
family_cases=_profile.family_cases
fuzz_cases=_profile.fuzz_cases
independent_cost=_profile.independent_cost
from engine.harness import profile_material, start_profile, read_frozen_profile
from engine.agent import ReplayClient, local_target, run_session


class CardProfileTest(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name);self.task=self.root/'materials';self.task.mkdir()
        (self.task/'statement.md').write_text('Карточки, требуется покрыть целое число секунд.')
        (self.task/'6-correct.py').write_text('m=int(input());a=list(map(int,input().split()));print((m+a[0]-1)//a[0])\n')
        (self.task/'6-1.py').write_text('input();input();print(0)\n')
        self.args={'seconds':[7],'durations':[[3]],'tail':1,'limit':1,'seed':19}
        self.replay=self.root/'6-1.json'
        self.replay.write_text(json.dumps([
            {'tool':'select_skills','args':{'names':['arithmetic'],'reason':'Целочисленные покупки'}},
            {'tool':'run_card_grid','args':self.args}
        ]))

    def tools(self):
        return Tools(local_target(self.task,6,1),self.root/'run',validation_problem=6)

    def test_families_are_finite_deterministic_and_cover_relational_boundaries(self):
        args={'seconds':{'card':0,'multipliers':[1,2],'offsets':[-1,0,1]},
              'durations':[[1,2,3],[4,5]],'tail':7,'limit':128,'seed':51}
        total,cases=family_cases(args)
        self.assertEqual(total,36);self.assertEqual(len(cases),36)
        self.assertEqual((total,cases),family_cases(args))
        expected={f'{a*m+offset}\n'+' '.join(map(str,[a,b]+[7]*29))+'\n'
                  for a,b,m,offset in itertools.product([1,2,3],[4,5],[1,2],[-1,0,1])}
        self.assertEqual(set(cases),expected)
        for text in cases:
            numbers=list(map(int,text.split()));self.assertEqual(len(numbers),32)
            self.assertEqual(numbers[3:],[7]*29)
        self.assertTrue(any(text.startswith('0\n') for text in cases))

    def test_huge_domains_are_sampled_without_materializing_the_grid(self):
        args={'seconds':{'min':1,'max':10**9},
              'durations':[{'min':1,'max':10**9}]*5,'tail':1,'limit':4,'seed':8}
        total,cases=family_cases(args)
        self.assertEqual(total,10**54);self.assertEqual(len(cases),4)
        self.assertEqual(cases,family_cases(args)[1])
        self.assertTrue(all(len(text.split())==32 for text in cases))

    def test_fuzz_is_bounded_valid_diverse_and_reproducible(self):
        from engine.validation import validate
        args={'limit':128,'seed':87}
        cases=fuzz_cases(args)
        self.assertEqual(cases,fuzz_cases(args))
        self.assertEqual(len(cases),128)
        self.assertNotEqual(cases,fuzz_cases(dict(args,seed=88)))
        for case in cases:
            validate(6,case.encode())
        self.assertGreater(len(set(cases)),120)
        for invalid in [{'limit':129,'seed':1},{'limit':3,'seed':True},{'limit':0,'seed':1}]:
            with self.assertRaises(ValueError):fuzz_cases(invalid)

    def test_integer_oracle_matches_independent_small_unlimited_dp(self):
        for prefix in itertools.product(range(1,4),repeat=3):
            durations=[*prefix,*([1]*28)];dp=[0]
            for need in range(1,21):
                dp.append(min(dp[max(0,need-t)]+(1<<i) for i,t in enumerate(durations)))
                data=(str(need)+'\n'+' '.join(map(str,durations))+'\n').encode()
                self.assertEqual(independent_cost(data),dp[need])

    def test_real_grid_execution_auto_saves_and_checks_oracle(self):
        tools=self.tools()
        with patch('urllib.request.urlopen',side_effect=AssertionError('Нет API')):
            result=run_session(ReplayClient(self.replay),tools,max_turns=2,auto_save=True)
        self.assertEqual(result['status'],'saved_locally')
        evidence=json.loads((self.root/'run/evidence.json').read_text())
        self.assertTrue(all(c['independent_expected']=='3' for c in evidence['checks']))
        self.assertEqual(len(list((self.root/'run/families').glob('*.json'))),1)

    def test_profile_requires_model_family_before_single_input_execution(self):
        tools=self.tools()
        tools.call('select_skills',{'names':['arithmetic'],'reason':'Арифметика'})
        data=family_cases(self.args)[1][0]
        with patch.object(tools.runner,'run',side_effect=AssertionError('До семейства не исполнять')):
            result=tools.call('run_pair',{'input':data})
        self.assertEqual(result['status'],'card_family_required')
        self.assertEqual(tools.call('run_card_grid',self.args)['status'],'card_grid_confirmed')

    def test_skill_and_material_repeats_do_not_duplicate_context(self):
        tools=Tools(local_target(self.task,6,1),self.root/'context',validation_problem=6,
                    skills_dir=ROOT/'profiles/task_6/skills',shared_skills=['arithmetic'])
        args={'names':['arithmetic'],'reason':'Числа'}
        first=tools.call('select_skills',args)
        self.assertIn('card-coverage',first['skills'])
        self.assertEqual(tools.call('select_skills',args)['skills'],{})
        self.assertEqual(tools.call('read_task',{})['status'],'materials_already_in_context')

    def test_family_resume_restores_executed_input_cache(self):
        tools=self.tools();tools.call('select_skills',{'names':['arithmetic'],'reason':'Числа'})
        tools.call('run_card_grid',self.args)
        resumed=self.tools();resumed.call('select_skills',{'names':['arithmetic'],'reason':'Числа'})
        data=family_cases(self.args)[1][0]
        with patch.object(resumed.runner,'run',side_effect=AssertionError('Не повторять')):
            self.assertEqual(resumed.call('run_pair',{'input':data})['status'],'duplicate_candidate')

    def test_wrong_reference_is_not_accepted_as_a_countertest(self):
        (self.task/'6-correct.py').write_text('input();input();print(9999)\n')
        tools=self.tools();data=family_cases(self.args)[1][0].encode()
        result=tools.check(data)
        self.assertFalse(result['confirmed'])
        self.assertEqual(result['status'],'independent_reference_error')

    def test_profile_tools_are_frozen_and_resume_does_not_load_edited_original(self):
        profile=self.root/'profile';(profile/'skills').mkdir(parents=True)
        shutil.copy2(ROOT/'profiles/task_6/card_tools.py',profile/'card_tools.py')
        config=json.loads((ROOT/'profiles/task_6/config.json').read_text())
        config.update(materials_dir=str(self.task),max_model_calls=2,turns_per_program=2,
                      shared_skills=['arithmetic'])
        (profile/'config.json').write_text(json.dumps(config));(profile/'prompt.md').write_text('Автономный поиск')
        config,catalog,instructions,_=profile_material(profile)
        with patch('engine.task_agent.contract_for',return_value=6),patch('urllib.request.urlopen',side_effect=AssertionError('Нет API')):
            run,state=start_profile(profile,config,catalog,instructions,lambda target:ReplayClient(self.replay))
        self.assertEqual(state['status'],'complete')
        self.assertFalse((run/'profile/__pycache__').exists())
        frozen,_,_=read_frozen_profile(profile,run);self.assertEqual(frozen['tools_file'],'tools.py')
        (profile/'card_tools.py').write_text("raise RuntimeError('Не исполнять новую версию при resume')\n")
        with patch('engine.task_agent.contract_for',return_value=6):
            _,again=start_profile(profile,config,catalog,instructions,
                                  lambda target:self.fail('Не повторять вызовы'),resume=run.name)
        self.assertEqual(again['status'],'complete')


if __name__=='__main__':
    unittest.main()
