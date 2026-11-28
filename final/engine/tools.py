"""Разрешённые инструменты Qwen, каталоги скиллов и подтверждение входов."""
import hashlib
import json
from pathlib import Path
import re
from .runner import BaselineError, ProblemTarget, ProgramRunner, _find_source
from .validation import InvalidInput, UnsupportedValidation, validate, valid_output

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SKILLS = ROOT/'skills'
MAX_TEXT = 128*1024

TOOLS = {
    'read_task': {'args': {}, 'description': 'Прочитать условие, эталон и проверяемую программу выбранной пары.'},
    'select_skills': {'args': {'names': ['имя скилла'], 'reason': 'Почему нужны эти скиллы; список может быть пустым.'},
                      'description': 'Загрузить инструкции из каталога. Общий core уже подключён. Можно вызвать повторно.'},
    'validate_input': {'args': {'input': 'полный stdin'}, 'description': 'Проверить формат и ограничения. Неизвестный контракт не подтверждается.'},
    'run_pair': {'args': {'input': 'полный stdin'}, 'description': 'Проверить вход и запустить программы с лимитами; получить фактические ответы.'},
    'run_batch': {'args': {'inputs': ['полный stdin первого теста', 'полный stdin следующего теста']},
                  'description': 'Проверить пакет от 1 до 8 самостоятельно составленных stdin. Пропускать недопустимые и уже проверенные входы; остановиться на первом подтверждённом расхождении.'},
    'save_candidate': {'args': {'input': 'полный stdin'}, 'description': 'Повторно проверить расхождение и сохранить локально. Не отправляет результат.'},
    'finish': {'args': {'reason': 'вывод'}, 'description': 'Завершить работу без нового результата.'},
}


def read_text(path):
    data=path.read_bytes()
    if len(data) > MAX_TEXT:
        raise BaselineError(f'Файл превышает лимит контекста: {path.name}')
    return data.decode('utf-8-sig')


def skill_catalog(directory=SKILLS, *, require_core=True):
    result={}
    for path in sorted(directory.glob('*/SKILL.md')):
        text=read_text(path)
        match=re.match(r'---\nname: ([a-z0-9-]+)\ndescription: ([^\n]+)\n---\n',text)
        if not match or match[1] != path.parent.name:
            raise BaselineError(f'Некорректный скилл: {path}')
        result[match[1]]={'description':match[2], 'body':text[match.end():]}
    if require_core and 'core' not in result:
        raise BaselineError('Отсутствует обязательный скилл core')
    return result


def resolve_skill_catalog(skills_dir=None, shared_skills=None):
    """Общие скиллы и независимые переопределения конкретной задачи."""
    catalog=skill_catalog()
    if shared_skills is not None:
        if (not isinstance(shared_skills,list)
                or any(not isinstance(name,str) or name not in catalog for name in shared_skills)
                or len(shared_skills) != len(set(shared_skills))):
            raise BaselineError('Некорректный список общих скиллов')
        catalog={name:catalog[name] for name in dict.fromkeys(['core',*shared_skills])}
    if skills_dir is not None:
        directory=Path(skills_dir)
        if not directory.is_dir():
            raise BaselineError('Каталог локальных скиллов не найден')
        catalog.update(skill_catalog(directory,require_core=False))
    return catalog


def local_target(task_dir,problem,wrong):
    if problem < 1 or wrong < 1:
        raise BaselineError('Номера задачи и программы должны быть положительными')
    task_dir=task_dir.resolve()
    target=ProblemTarget(problem,wrong,task_dir/'statement.md',
                         _find_source(task_dir,f'{problem}-correct'),
                         _find_source(task_dir,f'{problem}-{wrong}'))
    for path in (target.statement,target.reference,target.wrong):
        if path.resolve().parent != task_dir:
            raise BaselineError('Материалы должны находиться внутри выбранного каталога задачи')
        read_text(path)
    return target


class LocalTools:
    def __init__(self,target,run_dir,timeout=2.0,max_input_bytes=MAX_TEXT,validation_problem=None,
                 skills_dir=None,shared_skills=None):
        if not 0 < timeout <= 10 or not 1 <= max_input_bytes <= MAX_TEXT:
            raise BaselineError('Лимиты: timeout 0..10 секунд, вход 1..131072 байт')
        self.target=target
        self.validation_problem=target.problem_id if validation_problem is None else validation_problem
        self.run_dir=run_dir
        self.run_dir.mkdir(parents=True,exist_ok=True)
        self.runner=ProgramRunner(run_dir/'cache',timeout_seconds=timeout,max_output_bytes=65536)
        self.max_input_bytes=max_input_bytes
        self.catalog=resolve_skill_catalog(skills_dir,shared_skills)
        self.loaded={'core'}
        self.selected=False
        self.source_hashes=target.source_hashes()
        self.saved=None
        self.checked_inputs={}

    def material(self):
        return {name:read_text(path) for name,path in [('statement',self.target.statement),
                 ('reference',self.target.reference),('checked',self.target.wrong)]}

    def tool_specs(self):
        return TOOLS

    def input_bytes(self,args):
        value=args.get('input')
        if not isinstance(value,str) or not value.strip():
            raise ValueError('input должен быть непустой строкой')
        data=value.encode('utf-8')
        if len(data) > self.max_input_bytes:
            raise ValueError('превышен лимит входа')
        return data

    def check(self,data):
        validate(self.validation_problem,data)
        ref=self.runner.run(self.target.reference,data)
        result={'reference':ref.record(),'confirmed':False}
        if ref.status != 'ok' or ref.truncated_stdout or ref.truncated_stderr:
            return dict(result,status='reference_error')
        if not valid_output(self.validation_problem,data,ref.stdout,ref.stdout):
            return dict(result,status='reference_checker_error')
        other=self.runner.run(self.target.wrong,data)
        result['checked']=other.record()
        if other.status == 'timeout':
            return dict(result,status='local_timeout')
        if other.truncated_stdout or other.truncated_stderr:
            return dict(result,status='output_limit')
        if other.status == 'runtime_error':
            return dict(result,status='runtime_error',confirmed=True)
        different=not valid_output(self.validation_problem,data,other.stdout,ref.stdout)
        return dict(result,status='different' if different else 'same',confirmed=different)

    def validate_tool_call(self,name,args):
        specs=self.tool_specs()
        if name not in specs:
            raise ValueError('неизвестный инструмент')
        if not isinstance(args,dict) or set(args) != set(specs[name]['args']):
            raise ValueError('аргументы не соответствуют описанию инструмента')
        if self.target.source_hashes() != self.source_hashes:
            raise BaselineError('Материалы задачи изменились во время работы')

    def call(self,name,args):
        self.validate_tool_call(name,args)
        if name == 'read_task':
            return self.material()
        if name == 'select_skills':
            names=args['names']
            if (not isinstance(names,list) or len(names)>len(self.catalog)
                    or any(not isinstance(n,str) or n not in self.catalog for n in names)):
                raise ValueError('неизвестный скилл или неверный список')
            if not isinstance(args['reason'],str) or not args['reason'].strip():
                raise ValueError('нужно обоснование выбора')
            self.selected=True
            self.loaded.update(names)
            return {'skills':{n:self.catalog[n]['body'] for n in names},'reason':args['reason']}
        if name == 'finish':
            if not isinstance(args['reason'],str):
                raise ValueError('reason должен быть строкой')
            return {'status':'finished','reason':args['reason']}
        if not self.selected:
            raise ValueError('сначала выбери скиллы через select_skills, можно пустой список с обоснованием')
        if name == 'run_batch':
            inputs=args['inputs']
            if (not isinstance(inputs,list) or not 1 <= len(inputs) <= 8
                    or any(not isinstance(value,str) for value in inputs)):
                raise ValueError('inputs должен содержать от 1 до 8 строк stdin')
            results=[]
            for index,value in enumerate(inputs,1):
                try:
                    check=self.call('run_pair',{'input':value})
                except UnsupportedValidation:
                    raise
                except (InvalidInput,ValueError) as error:
                    check={'status':'invalid_input','error':str(error)}
                results.append({'index':index,'result':check})
                if check.get('confirmed'):
                    return {'status':'batch_confirmed','confirmed':True,'input':value,
                            'index':index,'results':results}
            return {'status':'batch_completed','confirmed':False,'results':results}
        data=self.input_bytes(args)
        if name == 'validate_input':
            validate(self.validation_problem,data)
            return {'status':'valid'}
        digest=hashlib.sha256(data).hexdigest()
        if name == 'run_pair' and digest in self.checked_inputs:
            return {'status':'duplicate_candidate','previous':self.checked_inputs[digest],
                    'detail':'Этот вход уже проверялся; предложи другой или заверши поиск.'}
        checks=[self.check(data)]
        if name == 'run_pair':
            self.checked_inputs[digest]=checks[0]
            return checks[0]
        if not checks[0]['confirmed']:
            return {'status':'not_saved','checks':checks}
        checks.append(self.check(data))
        a,b=checks
        stable=(b['confirmed'] and a['status']==b['status']
                and a['reference']['stdout']==b['reference']['stdout']
                and a['checked']['stdout']==b['checked']['stdout']
                and a['checked']['returncode']==b['checked']['returncode'])
        if not stable:
            return {'status':'unstable','checks':checks}
        path=self.run_dir/f'{self.target.pair}.in'
        path.write_bytes(data)
        evidence={'pair':self.target.pair,'scope':'local_only','source_hashes':self.source_hashes,
                  'input_sha256':hashlib.sha256(data).hexdigest(),'checks':checks,
                  'skills':sorted(self.loaded)}
        (self.run_dir/'evidence.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+'\n')
        self.saved=path
        return {'status':'saved_locally','path':str(path),'evidence':evidence}
