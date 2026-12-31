"""Fixtures are new local repositories. No global Git configuration or hooks."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE/'scripts'))
ENV = {k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
ENV.update(GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_NOSYSTEM='1',
           GIT_AUTHOR_NAME='本地验证', GIT_AUTHOR_EMAIL='test@example.invalid',
           GIT_COMMITTER_NAME='本地验证', GIT_COMMITTER_EMAIL='test@example.invalid',
           GIT_ALLOW_PROTOCOL='file', PYTHONDONTWRITEBYTECODE='1', LC_ALL='C')


class Fixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='history-unit-')
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.dir = self.base/'独立项目 $ 中文'
        self.dir.mkdir()
        self.git('init','-q','-b','main')

    def git(self, *args, data=None, when=None, where=None):
        env = ENV.copy()
        if when:
            env.update(GIT_COMMITTER_DATE=when, GIT_AUTHOR_DATE=when)
        p = subprocess.run(['git','-c','core.hooksPath=/dev/null',*args],cwd=where or self.dir,input=data,
                           env=env,check=True,capture_output=True)
        return p.stdout.decode().rstrip('\n')

    def commit(self, subject, files, when=None):
        for key, value in files.items():
            path = self.dir/key
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(value.encode() if isinstance(value,str) else value)
        self.git('add','-A')
        self.git('commit','-q','-m',subject,when=when)
        return self.git('rev-parse','HEAD')
