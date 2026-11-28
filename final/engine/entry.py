"""Единый автономный запуск финальных профилей без отправки результатов."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import uuid

HERE=Path(__file__).resolve().parent.parent
from . import harness
from .runner import BaselineError, file_sha256
from .storage import task_lock, write_json
from .model_client import DEFAULT_ENDPOINT, DEFAULT_MODEL, validate_model_endpoint


def summarize(run_dir,state):
    programs={}
    for pair,entry in state['programs'].items():
        row={'status':entry['status']}
        if entry['status']=='saved_locally':
            candidate=run_dir/'candidates'/f'{pair}.in'
            evidence_path=candidate.with_suffix('.json')
            evidence=json.loads(evidence_path.read_text())
            checks=evidence.get('checks',[])
            if (evidence.get('pair')!=pair or len(checks)!=2 or not all(c.get('confirmed') for c in checks)
                    or file_sha256(candidate)!=evidence['input_sha256']):
                raise BaselineError('Не прошла проверка целостности результата')
            row.update(candidate=str(candidate),evidence=str(evidence_path),kind=checks[0]['status'])
            if evidence.get('platform_layout_constraints_verified') is False:
                row['platform_layout_constraints_verified']=False
        programs[pair]=row
    return {'run_id':run_dir.name,'run_dir':str(run_dir),'status':state['status'],
            'model_calls':state['model_calls'],'programs':programs}


def main(argv=None,*,base_dir=HERE):
    base=Path(base_dir).resolve()
    argv=list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ('inspect','solve','resume'):
        command=argv.pop(0)
        argv.insert(0,'--inspect' if command=='inspect' else '--model-api')
        if command=='inspect' and not any(v in argv for v in ['--task','--tasks','--all','--resume','--run-id']):
            argv.append('--all')
    parser=argparse.ArgumentParser(description='Финальный автономный Qwen: задачи, локальная проверка, resume')
    selection=parser.add_mutually_exclusive_group()
    selection.add_argument('--task','--tasks',type=int,nargs='+',choices=range(1,11),help='Одна или несколько задач')
    selection.add_argument('--all',action='store_true',help='Все десять профилей последовательно')
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--inspect',action='store_true',help='Проверить настройки без API и исполнения программ')
    mode.add_argument('--model-api',action='store_true',help='Запустить автономный Qwen через API модели')
    mode.add_argument('--replay-dir',help='Локально исполнить ответы <задача>-<программа>.json без API')
    parser.add_argument('--resume','--run-id',help='ID общего запуска из final/.runs/')
    parser.add_argument('--materials',help='Внешний каталог с task_1, ..., task_10; либо FKN_MATERIALS_DIR')
    parser.add_argument('--key-file',help='Внешний текстовый файл ключа; значение ключа в журналы не записывается')
    parser.add_argument('--api-url',help='Полный endpoint API модели, включая /chat/completions')
    parser.add_argument('--model',help='Идентификатор модели у выбранного провайдера')
    parser.add_argument('--max-model-calls',type=int,help='Бюджет на одну задачу, 1..300; сохраняется при resume')
    args=parser.parse_args(argv)
    if args.resume and (args.task or args.all):parser.error('--resume уже задаёт сохранённый список задач')
    if not args.resume and not (args.task or args.all):parser.error('Укажите --task, --all или --resume')
    if args.task and len(set(args.task))!=len(args.task):parser.error('Номера задач не должны повторяться')
    if args.max_model_calls is not None and not 1<=args.max_model_calls<=300:parser.error('Бюджет: 1..300 на задачу')
    batch=None;batch_dir=None
    try:
        manifest=json.loads((base/'manifest.json').read_text())
        if manifest.get('schema_version')!=1:raise BaselineError('Неизвестная версия финального профиля')
        available=sorted(int(n) for n in manifest['profiles'])
        runs=base/'.runs'
        if args.resume:
            batch_dir=(runs/args.resume).resolve()
            if batch_dir.parent!=runs.resolve():raise BaselineError('Продолжение разрешено только из final/.runs/')
            batch=json.loads((batch_dir/'batch.json').read_text())
            if batch.get('runtime_version')!=1:
                raise BaselineError('Этот журнал создан прежним движком; нужен новый запуск самостоятельного пакета')
            tasks=batch['tasks']
        else:tasks=available if args.all else args.task
        requested_materials=args.materials or os.environ.get('FKN_MATERIALS_DIR')
        materials=Path(requested_materials).expanduser().resolve() if requested_materials else None
        if batch is not None:
            if materials is not None and str(materials)!=batch['materials_dir']:
                raise BaselineError('Продолжение требует прежнего каталога материалов')
            materials=Path(batch['materials_dir'])
        if any(n not in available or not 1<=n<=10 for n in tasks):raise BaselineError('Нет выбранного финального профиля')
        if args.inspect:
            for task in tasks:
                profile_args=['--inspect']
                entry={} if batch is None else batch['profiles'][str(task)]
                if entry.get('run_id'):profile_args+=['--resume',entry['run_id']]
                directory=materials/f'task_{task}' if materials is not None else None
                if harness.main(base/'profiles'/f'task_{task}',profile_args,materials_dir=directory):return 1
            return 0
        if materials is None:materials=base/'materials'
        if not materials.is_dir():
            raise BaselineError('Укажите внешний каталог через --materials или FKN_MATERIALS_DIR')
        if batch is None:
            backend={'endpoint':args.api_url or os.environ.get('LLM_API_URL',DEFAULT_ENDPOINT),
                     'model':args.model or os.environ.get('LLM_MODEL',manifest.get('model',DEFAULT_MODEL))}
        else:
            backend=batch.get('backend',{'endpoint':DEFAULT_ENDPOINT,'model':manifest.get('model',DEFAULT_MODEL)})
            if ((args.api_url and args.api_url!=backend['endpoint']) or
                    (args.model and args.model!=backend['model'])):
                raise BaselineError('Смена API или модели требует нового запуска; checkpoint сохраняет прежнего провайдера')
        validate_model_endpoint(backend['endpoint'])
        if not isinstance(backend['model'],str) or not backend['model'].strip():raise BaselineError('Пустое имя модели')
        run_mode='model-api' if args.model_api else 'replay'
        replay_dir=str(Path(args.replay_dir).resolve()) if args.replay_dir else None
        if batch is not None:
            if batch['mode']!=run_mode or batch.get('replay_dir')!=replay_dir:
                raise BaselineError('Продолжение требует того же режима и источника ответов')
        else:
            batch_dir=runs/uuid.uuid4().hex;batch_dir.mkdir(parents=True)
            batch={'schema_version':1,'runtime_version':1,'scope':'local_only','submission_enabled':False,
                   'started_at':datetime.now(timezone.utc).isoformat(),'mode':run_mode,
                   'replay_dir':replay_dir,'materials_dir':str(materials),'tasks':tasks,'status':'pending',
                   'backend':backend,
                   'max_model_calls':args.max_model_calls,
                   'profiles':{str(n):{'status':'pending'} for n in tasks}}
        if args.max_model_calls is not None:batch['max_model_calls']=args.max_model_calls
        def checkpoint():write_json(batch_dir/'batch.json',batch)
        # Одна активная финальная сессия: без незаметного параллельного расхода квоты.
        with task_lock(runs):
            batch['status']='running';checkpoint()
            print(json.dumps({'batch_id':batch_dir.name,'batch_dir':str(batch_dir),'scope':'local_only'},ensure_ascii=False),flush=True)
            for task in tasks:
                entry=batch['profiles'][str(task)]
                if entry['status'] in ('complete','partial'):continue
                profile=base/'profiles'/f'task_{task}'
                profile_args=['--model-api'] if args.model_api else ['--replay-dir',replay_dir]
                if entry.get('run_id'):
                    # Без task.json запросов модели ещё не было: бюджет сохраняется
                    # до HTTP. Незавершённую подготовку можно начать заново.
                    if (profile/'.runs'/entry['run_id']/'task.json').is_file():
                        profile_args+=['--resume',entry['run_id']]
                if batch.get('max_model_calls') is not None:profile_args+=['--max-model-calls',str(batch['max_model_calls'])]
                def on_run(run_dir):
                    entry.update(status='running',run_id=run_dir.name,run_dir=str(run_dir));checkpoint()
                def on_result(run_dir,state):
                    entry.update(summarize(run_dir,state));checkpoint()
                code=harness.main(profile,profile_args,on_run=on_run,on_result=on_result,
                                  materials_dir=materials/f'task_{task}',key_file=args.key_file,
                                  api_url=backend['endpoint'],model=backend['model'])
                if code==1 or entry['status'] in ('running','execution_error'):
                    batch['status']='execution_error'
                    if code==1:entry['status']='execution_error'
                    checkpoint();return 2 if code!=1 else 1
            batch['status']='complete' if all(e['status']=='complete' for e in batch['profiles'].values()) else 'partial'
            batch['model_calls']=sum(e.get('model_calls',0) for e in batch['profiles'].values())
            batch['locally_confirmed_pairs']=sum(p['status']=='saved_locally' for e in batch['profiles'].values() for p in e.get('programs',{}).values())
            checkpoint()
            print(json.dumps({'batch_id':batch_dir.name,'status':batch['status'],'locally_confirmed_pairs':batch['locally_confirmed_pairs'],
                              'scope':'local_only','results':str(batch_dir/'batch.json')},ensure_ascii=False,indent=2))
            return 0 if batch['status']=='complete' else 2
    except KeyboardInterrupt:
        if batch is not None and batch_dir is not None:
            batch['status']='interrupted';write_json(batch_dir/'batch.json',batch)
        print('Запуск прерван; сохранённые идентификаторы остаются для проверки и продолжения.',file=sys.stderr)
        return 130
    except BaselineError as error:
        print(f'Ошибка финального запуска: {error}',file=sys.stderr)
        return 1
    except (ValueError,OSError,KeyError) as error:
        # Не переносим потенциальный текст API-исключений в общий журнал.
        print(f'Ошибка финального запуска: {type(error).__name__}',file=sys.stderr)
        return 1
