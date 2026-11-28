"""Атомарные checkpoint и блокировка локального запуска."""
from contextlib import contextmanager
import json
import os
from .runner import BaselineError


def write_json(path, payload):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2)+'\n')
    temporary.replace(path)


@contextmanager
def task_lock(directory):
    # flock освобождается ОС даже после остановки процесса; файл оставляем на месте,
    # чтобы разные исполнители не заблокировали разные inode одного имени.
    try:
        import fcntl
    except ImportError as error:
        raise BaselineError('Блокировка task-agent пока требует Linux/Unix') from error
    with (directory/'run.lock').open('a+') as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise BaselineError('Этот запуск уже выполняется; копия не запущена') from error
        try:
            stream.seek(0)
            stream.truncate()
            stream.write(str(os.getpid())+'\n')
            stream.flush()
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)
