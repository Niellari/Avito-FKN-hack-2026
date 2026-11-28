"""Независимые профили задач поверх общего автономного агента; без отправки тестов."""
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys
import uuid
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT/'solutions/llm_baseline'))

from core import BaselineError
from local_agent import MAX_TEXT, ReplayClient, resolve_skill_catalog, skill_catalog
from task_agent import AUTONOMOUS_INSTRUCTIONS, contract_for, discover_task, run_task, write_json


def load_config(profile_dir):
    profile_dir = Path(profile_dir).resolve()
    config = json.loads((profile_dir/'config.json').read_text(encoding='utf-8'))
    fields = {'schema_version', 'task_id', 'materials_dir', 'model', 'temperature',
              'shared_skills', 'max_model_calls', 'turns_per_program', 'max_tokens',
              'program_timeout', 'max_input_bytes'}
    if (not isinstance(config, dict) or not fields.issubset(config)
            or set(config)-fields-{'programs'}):
        raise BaselineError('Поля config.json не соответствуют схеме профиля')
    bounds = {'task_id': (1, 10), 'max_model_calls': (1, 300),
              'turns_per_program': (1, 30), 'max_tokens': (128, 8192),
              'max_input_bytes': (1, MAX_TEXT)}
    if type(config['schema_version']) is not int or config['schema_version'] != 1:
        raise BaselineError('Неизвестная версия профиля')
    if not isinstance(config['shared_skills'], list):
        raise BaselineError('shared_skills должен быть списком имён')
    if 'programs' in config:
        programs=config['programs']
        if (not isinstance(programs,list) or not programs
                or any(type(value) is not int or value < 1 for value in programs)
                or len(programs) != len(set(programs))):
            raise BaselineError('programs должен содержать разные положительные номера программ')
    for name, (low, high) in bounds.items():
        if type(config[name]) is not int or not low <= config[name] <= high:
            raise BaselineError(f'Поле {name}: требуется целое {low}..{high}')
    for name, low, high in [('temperature', 0, 2), ('program_timeout', 0, 10)]:
        value = config[name]
        if type(value) not in (int, float) or not low <= value <= high:
            raise BaselineError(f'Некорректное поле {name}')
    if config['program_timeout'] == 0:
        raise BaselineError('program_timeout должен быть положительным')
    if not isinstance(config['model'], str) or not config['model'].strip():
        raise BaselineError('Не задана модель')
    if not isinstance(config['materials_dir'], str) or not config['materials_dir']:
        raise BaselineError('Не задан materials_dir')
    config['materials_dir'] = str((profile_dir/config['materials_dir']).resolve())
    return config


def profile_material(profile_dir):
    profile_dir = Path(profile_dir).resolve()
    config = load_config(profile_dir)
    catalog = resolve_skill_catalog(profile_dir/'skills', config['shared_skills'])
    prompt = (profile_dir/'prompt.md').read_text(encoding='utf-8')
    instructions = AUTONOMOUS_INSTRUCTIONS + '\n' + prompt
    targets = discover_task(config['materials_dir'],config.get('programs'))
    if any(t.problem_id != config['task_id'] for t in targets):
        raise BaselineError('Номер задачи в материалах не совпадает с task_id')
    return config, catalog, instructions, targets


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze_profile(profile_dir, run_dir, config, catalog, instructions):
    """Снимок содержит именно те тексты, которые будут переданы модели."""
    snapshot = run_dir/'profile'
    snapshot.mkdir()
    write_json(snapshot/'config.json', config)
    (snapshot/'prompt.md').write_text(instructions, encoding='utf-8')
    for name, skill in catalog.items():
        target = snapshot/'skills'/name/'SKILL.md'
        target.parent.mkdir(parents=True)
        target.write_text(f'---\nname: {name}\ndescription: {skill["description"]}\n---\n'
                          + skill['body'], encoding='utf-8')
    files = [p for p in snapshot.rglob('*') if p.is_file()]
    write_json(run_dir/'profile-manifest.json', {
        'schema_version': 1, 'profile_dir': str(Path(profile_dir).resolve()),
        'task_id': config['task_id'],
        'files': {str(p.relative_to(run_dir)): sha256(p) for p in files},
    })


def read_frozen_profile(profile_dir, run_dir):
    manifest = json.loads((run_dir/'profile-manifest.json').read_text(encoding='utf-8'))
    if manifest['profile_dir'] != str(Path(profile_dir).resolve()):
        raise BaselineError('Запуск принадлежит другому профилю')
    actual = {str(p.relative_to(run_dir)) for p in (run_dir/'profile').rglob('*') if p.is_file()}
    if actual != set(manifest['files']):
        raise BaselineError('Состав снимка профиля изменён; используйте новый запуск')
    for name, expected in manifest['files'].items():
        path = (run_dir/name).resolve()
        if not path.is_relative_to(run_dir.resolve()) or not path.is_file() or sha256(path) != expected:
            raise BaselineError('Снимок профиля изменён; используйте новый запуск')
    snapshot = run_dir/'profile'
    config = load_config(snapshot)
    if config['task_id'] != manifest['task_id']:
        raise BaselineError('Номер задачи в снимке не совпадает с манифестом')
    catalog = skill_catalog(snapshot/'skills')
    instructions = (snapshot/'prompt.md').read_text(encoding='utf-8')
    return config, catalog, instructions


def start_profile(profile_dir, config, catalog, instructions, client_factory,
                  resume=None, max_model_calls=None, progress=None, model_record=None):
    profile_dir = Path(profile_dir).resolve()
    runs = profile_dir/'.runs'
    if max_model_calls is not None and (type(max_model_calls) is not int or not 1 <= max_model_calls <= 300):
        raise BaselineError('Бюджет: 1..300 обращений к модели')
    if resume:
        run_dir = (runs/resume).resolve()
        if run_dir.parent != runs.resolve():
            raise BaselineError('Продолжать можно только собственный запуск из .runs/')
        config, catalog, instructions = read_frozen_profile(profile_dir, run_dir)
        if max_model_calls is None and (run_dir/'task.json').is_file():
            previous = json.loads((run_dir/'task.json').read_text(encoding='utf-8'))
            max_model_calls = previous['limits']['max_model_calls']
    else:
        if max_model_calls is not None:
            config = dict(config, max_model_calls=max_model_calls)
        run_dir = runs/uuid.uuid4().hex
        run_dir.mkdir(parents=True)
        freeze_profile(profile_dir, run_dir, config, catalog, instructions)
    state = run_task(
        config['materials_dir'], run_dir, client_factory,
        max_calls=config['max_model_calls'] if max_model_calls is None else max_model_calls,
        turns_per_program=config['turns_per_program'], max_tokens=config['max_tokens'],
        timeout=config['program_timeout'], max_input_bytes=config['max_input_bytes'],
        resume=bool(resume), progress=progress, model_record=model_record,
        skills_dir=run_dir/'profile/skills', shared_skills=[], instructions=instructions,
        wrong_ids=config.get('programs'),
    )
    return run_dir, state


def main(profile_dir=None, argv=None):
    parser = argparse.ArgumentParser(description='Автономный Qwen с отдельным профилем задачи')
    if profile_dir is None:
        parser.add_argument('--task', type=int, choices=range(1, 11), required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--inspect', action='store_true', help='Проверить профиль без модели и исполнения программ')
    mode.add_argument('--model-api', action='store_true', help='Запустить автономный поиск через API Qwen')
    mode.add_argument('--replay-dir', help='Исполнить сохранённые ответы <пара>.json без сети')
    parser.add_argument('--resume', help='ID собственного запуска из .runs/; используется его снимок настроек')
    parser.add_argument('--max-model-calls', type=int, help='Изменить общий бюджет вызовов, в том числе при продолжении')
    args = parser.parse_args(argv)
    profile_dir = Path(profile_dir) if profile_dir is not None else HERE/f'task_{args.task}'
    try:
        if args.resume:
            run_dir = (profile_dir/'.runs'/args.resume).resolve()
            if run_dir.parent != (profile_dir/'.runs').resolve():
                raise BaselineError('Запуск должен находиться в .runs/ этого профиля')
            config, catalog, instructions = read_frozen_profile(profile_dir, run_dir)
            targets = discover_task(config['materials_dir'],config.get('programs'))
        else:
            config, catalog, instructions, targets = profile_material(profile_dir)
        if args.max_model_calls is not None and not 1 <= args.max_model_calls <= 300:
            raise BaselineError('Бюджет: 1..300 обращений к модели')
        if args.inspect:
            print(json.dumps({'profile': str(profile_dir.resolve()), 'config': config,
                              'programs': [t.pair for t in targets],
                              'adapter': contract_for(targets[0].statement),
                              'available_skills': {n: s['description'] for n, s in catalog.items()},
                              'scope': 'local_only'}, ensure_ascii=False, indent=2))
            return 0
        api_record = None
        if args.replay_dir:
            replay_dir = Path(args.replay_dir).resolve()

            def client_factory(target):
                return ReplayClient(replay_dir/f'{target.pair}.json')
        else:
            from api import ApiSettings, OpenAIChatClient
            settings = replace(ApiSettings.from_environment(ROOT), model=config['model'], max_attempts=1)
            if urlsplit(settings.endpoint).path.rstrip('/') != '/v1/chat/completions':
                raise BaselineError('Разрешён только API модели /v1/chat/completions')
            api_record = dict(settings.public_record(), temperature=config['temperature'])

            class ProfileClient:
                def complete(self, messages, max_tokens):
                    return OpenAIChatClient(settings).complete(
                        messages, max_tokens=max_tokens, temperature=config['temperature'])

            def client_factory(target):
                return ProfileClient()

        def progress(value):
            print(json.dumps(value, ensure_ascii=False), flush=True)

        run_dir, state = start_profile(
            profile_dir, config, catalog, instructions, client_factory,
            resume=args.resume, max_model_calls=args.max_model_calls,
            progress=progress, model_record=api_record,
        )
        print(json.dumps({'run_dir': str(run_dir), 'status': state['status'],
                          'model_calls': state['model_calls'], 'programs': state['programs']},
                         ensure_ascii=False, indent=2))
        return 0 if state['status'] == 'complete' else 2
    except (BaselineError, ValueError, OSError, KeyError) as error:
        print(f'Ошибка профиля: {error}', file=sys.stderr)
        return 1
