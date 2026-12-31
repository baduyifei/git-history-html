from pathlib import Path
import json
import os
import subprocess
from unittest.mock import patch

from support import Fixture, HERE, ENV
from generate import generate, metadata
from history import Repo, HistoryError


class Report(Fixture):
    def setUp(self):
        super().setUp()
        self.out=self.dir/'outputs/GitHistory.html'
        self.home=patch.dict(os.environ,{'HOME':str(self.base)})
        self.home.start()
        self.addCleanup(self.home.stop)

    def run_report(self,**kwargs):
        return generate(Repo(self.dir),**kwargs)

    def test_roll_forward(self):
        self.assertEqual(self.run_report()['commits'],0)
        self.assertTrue(self.git('check-ignore','--','outputs/GitHistory.html'))
        self.assertEqual(self.git('status','--short'),'')
        self.assertEqual(self.run_report()['action'],'unchanged')
        old=self.out.read_bytes()
        sha=self.commit('第一版 </script><img src=x>',{'a.html':'<h1>测试</h1>'})
        with self.assertRaises(HistoryError):
            self.run_report(readonly=True)
        self.assertEqual(self.out.read_bytes(),old)
        self.assertEqual(self.run_report()['head'],sha)
        self.assertNotIn(b'</script><img src=x>',self.out.read_bytes())
        self.assertNotIn('回复标记'.encode(),self.out.read_bytes().split(b'<script id="about"')[0])
        self.assertEqual(metadata(self.out.read_bytes(),'records')[0]['rev'],sha)
        self.git('switch','-qc','different')
        with self.assertRaises(HistoryError):
            self.run_report(readonly=True)
        self.assertEqual(self.run_report()['branch'],'different')
        self.assertEqual(self.run_report(readonly=True)['action'],'checked')
        self.assertEqual(self.git('status','--short'),'')
        self.assertEqual(self.git('ls-files'),'a.html')

    def test_preserve_foreign_and_tracked(self):
        self.out.parent.mkdir()
        self.out.write_text('保留原件')
        r=self.run_report()
        self.assertNotEqual(r['path'],str(self.out))
        self.assertTrue(Path(r['path']).is_file())
        self.assertEqual(self.run_report()['action'],'unchanged')
        self.commit('已有同名文件',{})
        self.assertEqual(self.run_report()['commits'],1)
        self.assertEqual(self.out.read_text(),'保留原件')
        self.assertEqual(self.git('status','--short'),'')
        self.assertFalse((self.dir/'.gitignore').exists())

    def test_tracked_generator_output(self):
        self.run_report()
        self.git('add','-f','--','outputs/GitHistory.html')
        before=self.out.read_bytes()
        self.assertIn('跟踪',self.run_report()['fallback'])
        self.assertEqual(before,self.out.read_bytes())

    def test_public_or_symlink(self):
        self.out.parent.symlink_to(self.base,target_is_directory=True)
        self.assertTrue(self.run_report()['fallback'])
        self.assertFalse((self.base/'GitHistory.html').exists())

    def test_site(self):
        self.commit('站点',{'outputs/index.html':'hello'})
        self.assertTrue(self.run_report()['fallback'])
        self.assertFalse(self.out.exists())

    def test_staged_and_dirty(self):
        self.commit('第一个',{'doc.md':'首版'})
        (self.dir/'doc.md').write_text('暂存')
        self.git('add','doc.md')
        (self.dir/'doc.md').write_text('工作区')
        baseline=(self.dir/'.git/index').read_bytes()
        self.run_report()
        self.assertEqual(baseline,(self.dir/'.git/index').read_bytes())
        self.assertEqual(self.git('show',':doc.md'),'暂存')
        self.assertEqual((self.dir/'doc.md').read_text(),'工作区')
        original=self.out.read_bytes()
        with patch('generate.render',return_value=b'bad'):
            with self.assertRaises(HistoryError):
                self.run_report()
        self.assertEqual(self.out.read_bytes(),original)
        self.out.write_bytes(original+b'manual')
        self.assertTrue(self.run_report()['fallback'])
        self.assertEqual(self.out.read_bytes(),original+b'manual')

    def test_no_write(self):
        self.commit('提交',{'a.txt':'a'})
        before=(self.dir/'.git/info/exclude').read_bytes()
        with self.assertRaises(HistoryError):
            self.run_report(readonly=True)
        self.assertFalse(self.out.exists())
        self.assertEqual((self.dir/'.git/info/exclude').read_bytes(),before)

    def test_months_and_local_range(self):
        for i in range(1,7):
            self.commit('月份'+str(i),{'a.txt':str(i)},f'2025-0{i}-02T09:33:00+08:00')
        self.run_report(limit=0)
        self.assertIn(b'id="period"',self.out.read_bytes())
        self.assertEqual(self.run_report(readonly=True)['previews'],0)
        self.assertEqual(self.run_report()['previews'],6)
        self.assertEqual(self.git('status','--short'),'')
