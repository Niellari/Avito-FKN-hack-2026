"""Проверка копии только final/, внешних материалов и API-контракта без сети."""
import ast
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from engine.entry import main
from engine.model_client import ApiSettings
from engine.runner import BaselineError


class StandaloneTest(unittest.TestCase):
    def fixture(self,root):
        package=root/'detached_agent'
        shutil.copytree(ROOT,package,ignore=shutil.ignore_patterns('.runs','__pycache__','*.pyc','.secrets','materials'))
        materials=root/'external_materials';task=materials/'task_2';task.mkdir(parents=True)
        statement='Синтетический контракт: два положительных числа и их НОД.\n'
        (task/'statement.md').write_text(statement)
        (task/'2-correct.py').write_text('import math;print(math.gcd(int(input()),int(input())))\n')
        (task/'2-1.py').write_text('input();input();print(0)\n')
        contracts=package/'engine/contracts.json';payload=json.loads(contracts.read_text())
        payload['contracts'].append({'statement_sha256':hashlib.sha256(statement.encode()).hexdigest(),'adapter':2})
        contracts.write_text(json.dumps(payload))
        profile=package/'profiles/task_2/config.json';config=json.loads(profile.read_text())
        config.update(api_min_interval=0,rate_limit_retries=0,max_model_calls=6)
        profile.write_text(json.dumps(config))
        replies=root/'external_replies';replies.mkdir()
        turns=[{'tool':'select_skills','args':{'names':['arithmetic'],'reason':'Делимость'}},
               {'tool':'run_pair','args':{'input':'6\n4\n'}}]
        (replies/'2-1.json').write_text(json.dumps(turns))
        return package,materials,replies,turns

    def test_copied_package_inspect_solve_and_resume_without_repository(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);package,materials,replies,_=self.fixture(root)
            cwd=root/'empty_workdir';cwd.mkdir()
            env=dict(os.environ,PYTHONPATH='')
            for name in ['LLM_API_KEY','HACK_TOKEN','LLM_API_KEY_FILE','LLM_API_URL','FKN_MATERIALS_DIR']:env.pop(name,None)
            def invoke(args):
                result=subprocess.run([sys.executable,'-I',str(package/'run.py'),*args],cwd=cwd,env=env,capture_output=True,text=True,timeout=25)
                self.assertEqual(result.returncode,0,result.stderr+'\n'+result.stdout[-1200:])
            invoke(['inspect'])
            self.assertFalse((package/'.runs').exists())
            invoke(['--tasks','2','--replay-dir',str(replies),'--materials',str(materials)])
            path=next((package/'.runs').glob('*/batch.json'));batch=json.loads(path.read_text())
            self.assertEqual(batch['locally_confirmed_pairs'],1);self.assertEqual(batch['model_calls'],2)
            self.assertNotIn(str(ROOT),path.read_text())
            (replies/'2-1.json').write_text('[]')
            invoke(['--resume',path.parent.name,'--replay-dir',str(replies)])
            self.assertEqual(json.loads(path.read_text())['model_calls'],2)

    def test_external_key_file_and_http_model_interface_leave_no_key_in_logs(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);package,materials,_,turns=self.fixture(root)
            key=root/'external_key';key.write_text('fixture-key-do-not-log')
            captured=[]
            def response(request,timeout):
                self.assertEqual(request.full_url,'https://model.example/v1/chat/completions')
                self.assertEqual(request.get_header('Authorization'),'Bearer fixture-key-do-not-log')
                payload=json.loads(request.data);self.assertEqual(payload['model'],'Qwen/Qwen3-Coder-Next')
                captured.append(payload)
                content=json.dumps(turns[len(captured)-1])
                return io.BytesIO(json.dumps({'choices':[{'message':{'content':content}}],'usage':{}}).encode())
            with patch.dict(os.environ,{'LLM_API_URL':'https://model.example/v1/chat/completions'},clear=True),patch(
                    'engine.task_agent.contract_for',return_value=2),patch('urllib.request.urlopen',side_effect=response),contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(['solve','--tasks','2','--materials',str(materials),'--key-file',str(key)],base_dir=package),0)
            self.assertEqual(len(captured),2)
            for path in package.rglob('*.json'):
                self.assertNotIn(key.read_text(),path.read_text())

    def test_key_is_explicit_and_never_implicitly_loaded_from_parent_repository(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'key';path.write_text('fixture-key')
            with patch.dict(os.environ,{},clear=True):
                with self.assertRaises(BaselineError):ApiSettings.from_environment()
                self.assertEqual(ApiSettings.from_environment(key_file=path).api_key,'fixture-key')
            with patch.dict(os.environ,{'LLM_API_URL':'http://localhost:8000/v1/chat/completions','HACK_TOKEN':'do-not-forward'},clear=True):
                with self.assertRaises(BaselineError):ApiSettings.from_environment()

    def test_runtime_imports_are_internal_or_standard_library(self):
        forbidden={'experiment','solutions','baseline','contest'}
        for path in [ROOT/'run.py',*list((ROOT/'engine').glob('*.py')),*list((ROOT/'profiles').glob('*/*.py'))]:
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node,ast.Import):
                    for alias in node.names:self.assertNotIn(alias.name.split('.')[0],forbidden,str(path))
                elif isinstance(node,ast.ImportFrom) and not node.level:
                    self.assertNotIn((node.module or '').split('.')[0],forbidden,str(path))

    def test_named_provider_and_model_are_pinned_across_quota_resume(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);package,materials,_,turns=self.fixture(root)
            key=root/'key';key.write_text('fixture-key')
            endpoint='https://api.nano-gpt.com/api/v1/chat/completions'
            model='qwen/qwen3-coder-next:parasail';requests=[]
            def response(request,timeout):
                self.assertEqual(request.full_url,endpoint)
                self.assertEqual(json.loads(request.data)['model'],model)
                requests.append(request)
                if len(requests)==1:
                    raise urllib.error.HTTPError(endpoint,429,'quota',{'Retry-After':'60'},
                        io.BytesIO(b'{"error":{"code":"insufficient_quota"}}'))
                return io.BytesIO(json.dumps({'choices':[{'message':{'content':json.dumps(turns[len(requests)-2])}}],'usage':{}}).encode())
            with patch.dict(os.environ,{},clear=True),patch('engine.task_agent.contract_for',return_value=2),patch(
                    'urllib.request.urlopen',side_effect=response),contextlib.redirect_stdout(io.StringIO()):
                args=['solve','--tasks','2','--materials',str(materials),'--key-file',str(key),'--api-url',endpoint,'--model',model]
                self.assertEqual(main(args,base_dir=package),2)
                path=next((package/'.runs').glob('*/batch.json'));before=json.loads(path.read_text())
                with patch.dict(os.environ,{'LLM_API_URL':'https://other.example/v1/chat/completions','LLM_MODEL':'other-model'}):
                    self.assertEqual(main(['resume','--run-id',path.parent.name,'--key-file',str(key)],base_dir=package),0)
            after=json.loads(path.read_text())
            self.assertEqual(before['profiles']['2']['run_id'],after['profiles']['2']['run_id'])
            self.assertEqual(after['backend'],{'endpoint':endpoint,'model':model});self.assertEqual(len(requests),3)

    def test_non_model_endpoint_is_rejected_before_reading_or_sending_key(self):
        with patch.dict(os.environ,{},clear=True),patch('urllib.request.urlopen',side_effect=AssertionError('Нет запроса')):
            with self.assertRaises(BaselineError):
                ApiSettings.from_environment(endpoint='https://example.test/api/submit',key_file=Path('/nonexistent/key'))


if __name__=='__main__':unittest.main()
