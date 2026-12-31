from support import Fixture
from history import Repo, synchronization, github_slug
from unittest.mock import patch


class TestHistory(Fixture):
    def rows(self):
        repo = Repo(self.dir)
        rows = repo.rows()
        repo.verify_ids(rows)
        return rows

    def test_empty_and_clock(self):
        self.assertEqual(self.rows(),[])
        self.commit('先完成',{'时间.md':'1'},'2024-02-01T20:00:10+00:00')
        self.commit('后完成',{'时间.md':'2'},'2024-01-02T14:00:00+08:00')
        rows = self.rows()
        self.assertEqual(rows[0]['dt'],'2024-02-02T04:00:10+08:00')
        self.assertEqual(rows[-1]['rev'],self.git('rev-parse','HEAD'))
        self.assertNotIn('backfill',rows[-1])
        self.assertEqual(rows[0]['author'],'本地验证')

    def test_merge_moves_and_deletes(self):
        self.commit('初版',{'旧\t名.md':'一','已失.txt':'二'})
        self.git('switch','-qc','feat')
        self.git('mv','旧\t名.md','新\n名.md')
        self.git('rm','已失.txt')
        self.commit('重命名和删除',{})
        self.git('switch','-q','main')
        main = self.commit('并行',{'main.txt':'其他'})
        self.git('merge','-q','--no-ff','feat','-m','合并')
        rows = self.rows()
        self.assertEqual(len(rows),4)
        self.assertEqual(len(rows[-1]['parents']),2)
        self.assertEqual(rows[-1]['parents'][0],main)
        self.assertIn(['R','新\n名.md','旧\t名.md'],rows[-1]['changes'])
        self.assertIn(['D','已失.txt'],rows[-1]['changes'])
        self.git('switch','--detach','-q','HEAD')
        self.assertFalse(Repo(self.dir).branch)

    def test_multiroot_shallow(self):
        self.commit('初版',{'start.md':'开始'})
        self.git('switch','-q','--orphan','second')
        self.commit('另一根',{'item.md':'项目'})
        self.git('merge','-q','--allow-unrelated-histories','main','-m','合并两份记录')
        self.assertEqual(sum(not r['parents'] for r in self.rows()),2)
        self.git('clone','-q','--depth=1',self.dir.as_uri(),str(self.base/'shallow'))
        shallow = Repo(self.base/'shallow')
        self.assertTrue(shallow.shallow)
        rows = shallow.rows()
        shallow.verify_ids(rows)
        self.assertTrue(rows[0]['boundary'])
        self.assertEqual(len(rows[0]['parents']),2)
        self.assertEqual(rows[0]['changes'],[])

    def test_remote_unverified_and_fixture(self):
        a=self.commit('first',{'a.txt':'a'})
        self.assertEqual(synchronization(Repo(self.dir), self.rows())['label'],'仅本地')
        self.git('remote','add','origin','https://github.com/example/offline-fixture.git')
        self.git('update-ref','refs/remotes/origin/main',a)
        with patch('history.github_head') as api:
            self.assertEqual(synchronization(Repo(self.dir), self.rows(),True)['label'],'远程状态未核实')
            self.git('branch','--set-upstream-to=origin/main')
            self.assertEqual(synchronization(Repo(self.dir), self.rows())['label'],'远程状态未核实')
            api.assert_not_called()
            api.return_value=a
            first=self.rows()
            self.assertEqual(synchronization(Repo(self.dir),first,True)['label'],'已同步')
            self.assertTrue(first[0]['github'].endswith('/commit/'+a))
            self.commit('local',{'a.txt':'b'})
            rows=self.rows()
            self.assertEqual(synchronization(Repo(self.dir),rows,True)['label'],'本地领先')
            self.assertNotIn('github',rows[-1])
            api.side_effect=OSError('offline')
            self.assertEqual(synchronization(Repo(self.dir),self.rows(),True)['label'],'远程状态未核实')
        self.assertEqual(github_slug('https://user:foo@github.com/name/repo.git'),'')
        self.assertEqual(github_slug('git@github.com:org/name.git'),'org/name')
