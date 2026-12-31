import base64
import gzip
import json
from support import Fixture
from history import Repo
from snapshots import allowed, safe_svg, pack, branding, good_blob


class TestSnapshots(Fixture):
    def test_filters(self):
        for p in ['.env','.env.production','app/.env.local.js','client/API_KEYS.txt','app/secrets.md',
                  'id_rsa','id_ed25519.pub','keys/private-key.txt','auth/credentials.json',
                  'work/private/info.md','GitHistory.html','outputs/GitHistory.html','/root.txt',
                  'personal/photo.jpg','../doc.md','docs/.config/secret.key','x.kdbx','foo.pem']:
            self.assertFalse(allowed(p),p)
        self.assertTrue(good_blob('theme.html',b"const token='--brand-'+key; const token=el.querySelector('small')"))
        for token in [b'password = "sensitive-example"', b'{"token":"1234567890abcdef"}',
                      b'-----BEGIN RSA PRIVATE KEY-----', b'API_KEY=1234567890',b'Bearer dummy-synthetic-123456789']:
            self.assertFalse(good_blob('app.txt',token))
        self.assertFalse(safe_svg(b'<svg onload="alert(1)"></svg>'))
        self.assertFalse(safe_svg(b'<svg><image href="https://example.invalid/a"/></svg>'))

    def test_only_history(self):
        orig='<h1>旧版</h1>\r\n'
        self.commit('历史文件',{'index.html':orig,'.env':'DUMMY PRIVATE','api_key.txt':'DUMMY PRIVATE',
                            'plain.md':'password="dummysecret"','doc.txt':'示例','old/GitHistory.html':'report'})
        (self.dir/'index.html').write_text('工作区修改')
        repo=Repo(self.dir)
        rows=repo.rows()
        assets,stats=pack(repo,rows)
        self.assertEqual(list(rows[0]['files']),['index.html','doc.txt'])
        self.assertEqual(stats['interactive'],[])
        self.assertEqual(gzip.decompress(base64.b64decode(assets[rows[0]['files']['index.html']])),orig.encode())
        self.assertEqual((self.dir/'index.html').read_text(),'工作区修改')

    def test_blob_budget_and_companions(self):
        self.commit('项目文件',{'a.txt':'a','bad.html':'bad','logo.svg':'<svg><path d="M5 5"/></svg>'})
        self.assertEqual(branding(Repo(self.dir))[0].split(',')[1],base64.b64encode((self.dir/'logo.svg').read_bytes()).decode())
        self.commit('二版',{'a.txt':'b'})
        repo=Repo(self.dir)
        rows=repo.rows()
        assets,stats=pack(repo,rows,limit=1)
        self.assertTrue(stats['incomplete'])
        self.assertFalse(assets)
        self.assertEqual(len(rows),2)
        rev=rows[-1]['rev']
        repo.project={'commits':{rev:{'files':{'bad.html':self.git('rev-parse','HEAD:a.txt'),
                                             'logo.svg':self.git('rev-parse','HEAD:logo.svg')}}}}
        rows=repo.rows()
        pack(repo,rows)
        self.assertEqual(list(rows[-1]['files']),['logo.svg'])
