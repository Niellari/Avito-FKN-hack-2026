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
from engine.runner import BaselineError, Execution
from engine.agent import LocalTools, ReplayClient, local_target, run_session, skill_catalog, decode_tool_call
from engine.validation import InvalidInput, UnsupportedValidation, polygon, validate, valid_output


class LocalQwenTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        task=self.root/'task_2'
        task.mkdir()
        (task/'statement.md').write_text('Два натуральных числа 1..10^9, по одному в строке. Вывести НОД.')
        (task/'2-correct.py').write_text('import math\na=int(input()); b=int(input()); print(math.gcd(a,b))\n')
        (task/'2-1.py').write_text('a=int(input()); b=int(input()); print(min(a,b))\n')
        self.target=local_target(task,2,1)
        self.tools=LocalTools(self.target,self.root/'runs')

    def select(self):
        return self.tools.call('select_skills',{'names':['arithmetic'],'reason':'НОД и деление'})

    def test_replay_real_execution_and_reconfirmation_without_network(self):
        path=self.root/'replay.json'
        path.write_text(json.dumps([
            {'tool':'select_skills','args':{'names':['arithmetic'],'reason':'Проверяем делимость'}},
            {'tool':'run_pair','args':{'input':'6\n4\n'}},
            {'tool':'save_candidate','args':{'input':'6\n4\n'}}]))
        with patch('urllib.request.urlopen',side_effect=AssertionError('Сеть запрещена')):
            result=run_session(ReplayClient(path),self.tools)
        self.assertEqual(result['status'],'saved_locally')
        self.assertIn('arithmetic',result['skills'])
        self.assertEqual((self.root/'runs/2-1.in').read_bytes(),b'6\n4\n')
        evidence=json.loads((self.root/'runs/evidence.json').read_text())
        self.assertEqual(len(evidence['checks']),2)
        for check in evidence['checks']:
            self.assertEqual(check['reference']['stdout'].strip(),'2')
            self.assertEqual(check['checked']['stdout'].strip(),'4')

    def test_invalid_and_unsupported_inputs_do_not_execute(self):
        self.select()
        with patch.object(self.tools.runner,'run',side_effect=AssertionError('Не запускать')):
            with self.assertRaises(InvalidInput):
                self.tools.call('run_pair',{'input':'0\n4\n'})
        with self.assertRaises(UnsupportedValidation):
            validate(11,b'anything')

    def test_unknown_tools_and_paths_are_not_available(self):
        with self.assertRaises(ValueError):
            self.tools.call('submit',{})
        with self.assertRaises(ValueError):
            self.tools.call('read_task',{'path':'../../.secrets/participant.token'})
        with self.assertRaises(ValueError):
            self.tools.call('select_skills',{'names':['../../secrets'],'reason':'x'})
        self.assertFalse(self.tools.selected)

    def test_same_answer_cannot_be_saved(self):
        self.select()
        result=self.tools.call('save_candidate',{'input':'8\n4\n'})
        self.assertEqual(result['status'],'not_saved')
        self.assertIsNone(self.tools.saved)
        self.assertFalse((self.root/'runs/2-1.in').exists())

    def test_repeated_candidate_does_not_execute_programs_again(self):
        self.select()
        self.tools.call('run_pair',{'input':'8\n4\n'})
        with patch.object(self.tools.runner,'run',side_effect=AssertionError('Не повторять')):
            result=self.tools.call('run_pair',{'input':'8\n4\n'})
        self.assertEqual(result['status'],'duplicate_candidate')

    def test_batch_skips_invalid_duplicates_and_saves_first_confirmed_input(self):
        path=self.root/'batch.json'
        path.write_text(json.dumps([
            {'tool':'select_skills','args':{'names':['arithmetic'],'reason':'Пакетная проверка'}},
            {'tool':'run_batch','args':{'inputs':['8\n4\n','0\n4\n','8\n4\n','6\n4\n','15\n5\n']}}
        ]))
        with patch.object(self.tools.runner,'run',wraps=self.tools.runner.run) as execution:
            result=run_session(ReplayClient(path),self.tools,max_turns=2,auto_save=True)
        self.assertEqual(result['status'],'saved_locally')
        self.assertEqual((self.root/'runs/2-1.in').read_bytes(),b'6\n4\n')
        self.assertEqual(execution.call_count,8)
        log=json.loads((self.root/'runs/session.json').read_text())
        batch=log['turns'][1]['result']['search_result']
        self.assertEqual([r['result']['status'] for r in batch['results']],
                         ['same','invalid_input','duplicate_candidate','different'])
        self.assertEqual(batch['index'],4)
        self.assertEqual(len(log['turns'][1]['result']['evidence']['checks']),2)

    def test_batch_rejects_invalid_container_before_execution(self):
        self.select()
        for inputs in [[],['8\n4\n']*9,[1,2]]:
            with patch.object(self.tools.runner,'run',side_effect=AssertionError('Не запускать')):
                with self.assertRaises(ValueError):
                    self.tools.call('run_batch',{'inputs':inputs})

    def test_timeout_and_output_truncation_do_not_confirm(self):
        self.select()
        ref=Execution('ok',0,b'2\n',b'',0.01)
        for checked in [Execution('timeout',None,b'',b'',2),
                        Execution('ok',0,b'4',b'',.01,truncated_stdout=True)]:
            with patch.object(self.tools.runner,'run',side_effect=[ref,checked]):
                result=self.tools.call('save_candidate',{'input':'6\n4\n'})
            self.assertEqual(result['status'],'not_saved')

    def test_source_change_and_symlink_escape_rejected(self):
        self.select()
        self.target.wrong.write_text('print(0)')
        with self.assertRaises(BaselineError):
            self.tools.call('run_pair',{'input':'6\n4\n'})
        self.target.wrong.unlink()
        outside=self.root/'outside.py'
        outside.write_text('print(0)')
        self.target.wrong.symlink_to(outside)
        with self.assertRaises(BaselineError):
            local_target(self.target.statement.parent,2,1)

    def test_bad_model_response_recovers_and_budget_stops(self):
        path=self.root/'bad.json'
        path.write_text(json.dumps(['not JSON',{'tool':'submit','args':{}}]))
        result=run_session(ReplayClient(path),self.tools,max_turns=2)
        self.assertEqual(result['status'],'turn_limit')
        log=json.loads((self.root/'runs/session.json').read_text())
        self.assertTrue(all(t['result']['status']=='tool_error' for t in log['turns']))

    def test_unfinished_selection_reason_keeps_model_skill_choice_and_raw_response(self):
        response='{"tool":"select_skills","args":{"names":["arithmetic"],"reason":"Незавершённый текст'
        path=self.root/'unfinished.json';path.write_text(json.dumps([response]))
        run_session(ReplayClient(path),self.tools,max_turns=1)
        log=json.loads((self.root/'runs/session.json').read_text())
        self.assertEqual(log['turns'][0]['response'],response)
        result=log['turns'][0]['result']
        self.assertIn('arithmetic',result['skills'])
        self.assertEqual(result['response_recovery']['kind'],'unfinished_selection_reason')
        self.assertFalse(result['response_recovery']['input_or_code_recovered'])

    def test_unfinished_test_input_is_never_repaired_or_executed(self):
        path=self.root/'unfinished-test.json'
        path.write_text(json.dumps(['{"tool":"run_pair","args":{"input":"6\\n4']))
        with patch.object(self.tools.runner,'run',side_effect=AssertionError('Не запускать')):
            run_session(ReplayClient(path),self.tools,max_turns=1)
        log=json.loads((self.root/'runs/session.json').read_text())
        self.assertEqual(log['turns'][0]['result']['status'],'tool_error')

    def test_complete_tool_object_with_surplus_brace_preserves_arguments(self):
        args={'input':'6\n4\n} literal'}
        response=json.dumps({'tool':'run_pair','args':args})+'\n}'
        parsed=decode_tool_call(response)
        self.assertEqual(parsed['args'],args)
        self.assertEqual(parsed['_recovery']['kind'],'surplus_closing_braces')
        for suffix in [' {}',' trailing',' ]',' {"tool":"finish","args":{}}']:
            with self.subTest(suffix=suffix),self.assertRaises(ValueError):
                decode_tool_call(json.dumps({'tool':'run_pair','args':args})+suffix)

    def test_catalog_and_selection_return_only_requested_instructions(self):
        catalog=skill_catalog()
        self.assertEqual(set(self.select()['skills']),{'arithmetic'})
        self.assertNotIn('geometry',self.tools.loaded)
        self.assertIn('graphs',catalog)

    def test_single_fenced_tool_call_is_accepted(self):
        path=self.root/'fenced.json'
        path.write_text(json.dumps(['```json\n{"tool":"finish","args":{"reason":"done"}}\n```']))
        result=run_session(ReplayClient(path),self.tools,instructions='Дополнительные инструкции')
        self.assertEqual(result['status'],'finished_without_candidate')
        prompt=json.loads((self.root/'runs/prompt.json').read_text())
        self.assertEqual(prompt[-1]['content'],'Дополнительные инструкции')

    def test_resume_after_api_error_preserves_context_and_does_not_repeat_checks(self):
        path=self.root/'before-error.json'
        path.write_text(json.dumps([
            {'tool':'select_skills','args':{'names':['arithmetic'],'reason':'НОД'}},
            {'tool':'run_pair','args':{'input':'8\n4\n'}}]))
        replay=ReplayClient(path)
        class FailingAfterTwo:
            def complete(self,messages,max_tokens=3072):
                if replay.index==2:
                    raise RuntimeError('сбой API')
                return replay.complete(messages,max_tokens=max_tokens)
        with self.assertRaises(RuntimeError):
            run_session(FailingAfterTwo(),self.tools,max_turns=3,auto_save=True)
        prompt=(self.root/'runs/prompt.json').read_bytes()
        path=self.root/'continued.json'
        path.write_text(json.dumps([
            {'tool':'run_pair','args':{'input':'8\n4\n'}},
            {'tool':'run_pair','args':{'input':'6\n4\n'}}]))
        tools=LocalTools(self.target,self.root/'runs')
        with patch.object(tools.runner,'run',wraps=tools.runner.run) as execution:
            result=run_session(ReplayClient(path),tools,max_turns=2,auto_save=True,resume=True)
        self.assertEqual(result['status'],'saved_locally')
        self.assertEqual(execution.call_count,6)  # Новый вход и два подтверждения; старый не запускался.
        self.assertEqual((self.root/'runs/prompt.json').read_bytes(),prompt)
        log=json.loads((self.root/'runs/session.json').read_text())
        self.assertEqual(log['turns'][2]['result']['status'],'duplicate_candidate')
        self.assertIn('arithmetic',result['skills'])

    def test_resume_can_finish_previously_validated_candidate_without_api(self):
        path=self.root/'before-validation-error.json'
        path.write_text(json.dumps([
            {'tool':'select_skills','args':{'names':['arithmetic'],'reason':'НОД'}},
            {'tool':'validate_input','args':{'input':'6\n4\n'}}]))
        replay=ReplayClient(path)
        class FailingAfterTwo:
            def complete(self,messages,max_tokens=3072):
                if replay.index==2:
                    raise RuntimeError('API недоступен')
                return replay.complete(messages,max_tokens=max_tokens)
        with self.assertRaises(RuntimeError):
            run_session(FailingAfterTwo(),self.tools,max_turns=3)
        tools=LocalTools(self.target,self.root/'runs')
        with patch.object(replay,'complete',side_effect=AssertionError('Не вызывать API')):
            result=run_session(replay,tools,max_turns=1,auto_save=True,resume=True)
        self.assertEqual(result['status'],'saved_locally')
        log=json.loads((self.root/'runs/session.json').read_text())
        self.assertEqual(log['turns'][-1]['result'],{'status':'valid'})
        self.assertEqual(log['local_recovery'][-1]['result']['status'],'saved_locally')


class PolygonValidationTest(unittest.TestCase):
    INPUT=b'8 3 4\n0 0\n6 0\n6 6\n4 6\n4 2\n2 2\n2 6\n0 6\n'

    def test_concave_polygon_and_boundary(self):
        self.assertEqual(polygon(self.INPUT),b'NO')
        self.assertTrue(valid_output(10,self.INPUT,b'NO\n',b'NO'))
        self.assertFalse(valid_output(10,self.INPUT,b'YES\n',b'NO'))
        self.assertEqual(polygon(b'4 0 1\n0 0\n2 0\n2 2\n0 2\n'),b'YES')

    def test_degenerate_and_broken_polygons_rejected(self):
        for data in [b'4 0 0\n0 0\n2 2\n0 2\n2 0\n',
                     b'3 0 0\n0 0\n2 0\n1 0\n',
                     b'3 0 0\n0 0\n2 0\n0 10001\n',
                     b'3 0 0\n0 0\n2 0\n']:
            with self.assertRaises(InvalidInput):
                polygon(data)


class FileManagerCheckerTest(unittest.TestCase):
    DATA=b'4\na\nb\nc\nd\n1\n3\n'

    def test_accepts_distinct_optimal_sequences(self):
        validate(3,self.DATA)
        for output in (b'2\ndown\ndown\n',b'2\nup\nup\n',b'2\nAlt\nc\n'):
            self.assertTrue(valid_output(3,self.DATA,output,b''))

    def test_rejects_nonminimal_wrong_target_and_malformed(self):
        for output in (b'1\ndown\n',b'3\ndown\ndown\nup\n',
                       b'99999999\nAlt\n',b'2\nc\nc\n',b'2\nAlt\na\n'):
            self.assertFalse(valid_output(3,self.DATA,output,b''))

    def test_current_prefix_keeps_cursor_and_repeated_targets_cost_zero(self):
        data=b'6\naa\nab\nb\nc\nd\ne\n2\n2 2\n'
        self.assertTrue(valid_output(3,data,b'1\ndown\n0\n',b''))
        self.assertFalse(valid_output(3,data,b'2\nAlt\na\n0\n',b''))

    def test_input_contract_and_supported_size(self):
        with self.assertRaises(InvalidInput):
            validate(3,b'2\na\na\n1\n2\n')
        with self.assertRaises(UnsupportedValidation):
            validate(3,('2\n'+'a'*201+'\nb\n1\n2\n').encode())

    def test_large_no_movement_case_has_exact_zero_optimum_without_graph(self):
        names=['a'+chr(97+i//26)+chr(97+i%26) for i in range(100)]
        data=('100\n'+'\n'.join(names)+'\n2\n1 1\n').encode()
        validate(3,data)
        with patch('engine.file_manager_check.graph',side_effect=AssertionError('Граф не требуется')):
            self.assertTrue(valid_output(3,data,b'0\n0\n',b''))
            self.assertFalse(valid_output(3,data,b'1\ndown\n0\n',b''))


if __name__=='__main__':
    unittest.main()
