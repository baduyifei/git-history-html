"""Read current HEAD history without a checkout, lazy fetch or index refresh."""
import datetime as dt
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import quote

BEIJING = dt.timezone(dt.timedelta(hours=8))
SLUG = 'aaa-git-history-html'
REPORT = 'outputs/GitHistory.html'
OID = re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})\Z')
SECRET = re.compile(r'(?i)(?:-----BEGIN (?:[A-Z0-9 ]*?)PRIVATE KEY-----|'
                    r'\b(?:gh[pousr]_|github_pat_|sk-(?:proj-)?|xox[baprs]-)[a-zA-Z0-9_-]{16,}|'
                    r'\bAKIA[A-Z0-9]{16}\b|(?:https?|ssh)://[^/\s]+:[^/\s]+@|'
                    r'(?i:\b(?:api[_-]?key|token|secret|password|private[_-]?key|access[_-]?token)'
                    r"""['"]?\s*[:=]\s*(?!['"]--[\w-]+['"]|[\w$]+\.querySelector\()['"]?[^\s'";,{}]{6,})|bearer\s+[a-zA-Z0-9._-]{12,})""")


class HistoryError(Exception):
    pass


def localtime(n):
    return dt.datetime.fromtimestamp(int(n), BEIJING).isoformat(timespec='seconds')


def text(b):
    return b.decode('utf-8', 'replace')


def safe_line(s):
    return '[敏感内容已隐藏]' if SECRET.search(s) else s


class Repo:
    def __init__(self, start):
        self.env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        self.env.update(GIT_OPTIONAL_LOCKS='0', GIT_NO_LAZY_FETCH='1', GIT_NO_REPLACE_OBJECTS='1',
                        GIT_TERMINAL_PROMPT='0', GIT_ALLOW_PROTOCOL='', LC_ALL='C')
        self.path = Path(start).expanduser().resolve(strict=True)
        root = self.value('rev-parse', '--show-toplevel', optional=True)
        if not root:
            raise HistoryError('请在非裸 Git 工作区内运行。未创建或修改仓库。')
        self.path = Path(root).resolve()
        self.gitdir = Path(self.value('rev-parse', '--absolute-git-dir')).resolve()
        self.config = self.gitdir / SLUG / 'project.json'
        self.head = self.value('rev-parse', '--verify', '-q', 'HEAD^{commit}', optional=True)
        self.branch = self.value('symbolic-ref', '--quiet', '--short', 'HEAD', optional=True)
        self.shallow = self.value('rev-parse', '--is-shallow-repository') == 'true'
        self.remotes = self.value('remote').splitlines()
        self.upstream = ''
        self.remote = ''
        if self.branch:
            key = 'branch.' + self.branch
            self.remote = self.value('config', '--get', key+'.remote', optional=True)
            merge = self.value('config', '--get', key+'.merge', optional=True)
            if self.remote in self.remotes and merge.startswith('refs/heads/'):
                self.upstream = merge[11:]
        if not self.head:
            if not self.branch or self.value('show-ref', '--verify', 'refs/heads/'+self.branch, optional=True):
                raise HistoryError('HEAD 无法解析，已保留先前记录。')
        self.project = self.read_project()

    def git(self, *args, data=None, optional=False):
        p = subprocess.run(['git', '--no-pager', '-c', 'core.fsmonitor=false',
                            '-c', 'core.hooksPath=/dev/null', '-c', 'log.showSignature=false',
                            '-c', 'diff.external=', *args],
                           cwd=self.path, env=self.env, input=data, capture_output=True)
        if p.returncode:
            if optional:
                return b''
            raise HistoryError('Git 读取失败（%s，退出码 %s）。请检查对象是否完整。' % (args[0], p.returncode))
        return p.stdout

    def value(self, *args, **kwargs):
        return text(self.git(*args, **kwargs)).removesuffix('\n')

    def read_project(self):
        if self.config.parent.is_symlink() or self.config.is_symlink():
            raise HistoryError('本地项目配置不能是符号链接。')
        if not self.config.exists():
            return {}
        if not self.config.is_file() or self.config.stat().st_size > 4*1024*1024:
            raise HistoryError('本地项目配置无效或过大。')
        config = json.loads(self.config.read_text(encoding='utf-8'))
        if not isinstance(config, dict) or not isinstance(config.get('commits', {}), dict):
            raise HistoryError('project.json 格式无效。')
        return config

    def verify_ids(self, rows):
        current = self.value('rev-parse', '--verify', '-q', 'HEAD^{commit}', optional=True)
        branch = self.value('symbolic-ref', '--quiet', '--short', 'HEAD', optional=True)
        if current != self.head or branch != self.branch:
            raise HistoryError('生成时分支或 HEAD 已改变，请重新运行。')
        ids = self.value('rev-list', 'HEAD').splitlines() if current else []
        count = int(self.value('rev-list', '--count', 'HEAD')) if current else 0
        if (len(rows) != count or set(r['rev'] for r in rows) != set(ids)
                or (rows[-1]['rev'] if rows else '') != current
                or (rows and [r['rev'] for r in rows] != self.value('rev-list','--topo-order','--reverse','HEAD').splitlines())):
            raise HistoryError('记录顺序、总数、完整编号集合或 HEAD 核验失败。')
        used = set()
        for i, row in enumerate(rows, 1):
            short = row['short']
            if (row['i'] != i or len(short) < 7 or not row['rev'].startswith(short)
                    or short in used or not OID.fullmatch(row['rev'])):
                raise HistoryError('序号或短编号核验失败。')
            used.add(short)

    def rows(self):
        if not self.head:
            return []
        fmt = '%H%x00%h%x00%P%x00%ct%x00%at%x00%an%x00%cn%x00%s'
        raw = self.git('log', '-z', '--no-patch', '--no-show-signature', '--encoding=UTF-8',
                       '--reverse', '--topo-order', '--abbrev=7', '--format='+fmt, self.head)
        fields = text(raw).removesuffix('\0').split('\0')
        rows = []
        if len(fields) % 8:
            raise HistoryError('提交字段不完整。')
        for off in range(0, len(fields), 8):
            rev, short, parents, stamp, authored, author, committer, subject = fields[off:off+8]
            row = dict(i=len(rows)+1, rev=rev, short=short, parents=parents.split(), dt=localtime(stamp),
                       authored=localtime(authored), author=safe_line(author), committer=safe_line(committer),
                       subject=safe_line(subject), changes=[], files={})
            annotation = self.project.get('commits', {}).get(rev, {})
            for key in ('stage', 'reply', 'seen', 'backfill'):
                val = annotation.get(key)
                if isinstance(val, str) and (val or key == 'reply'):
                    row[key] = safe_line(val)
            if 'reply' in row and row['reply'] and not re.fullmatch(r'\d{4}-\d\d-\d\d-\d{4}', row['reply']):
                del row['reply']
            if row.get('seen') and not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+08:00',row['seen']):
                del row['seen']
            rows.append(row)
        if self.shallow:
            bounds = self.value('rev-list','--max-parents=0', self.head).splitlines()
            for r in rows:
                if r['rev'] not in bounds:
                    continue
                # A shallow graph omits inaccessible parents. Preserve their real IDs.
                headers = self.git('cat-file','commit',r['rev']).split(b'\n\n',1)[0]
                original = [text(l[7:]) for l in headers.splitlines() if l.startswith(b'parent ')]
                if original:
                    r.update(boundary=True, parents=original)
        self._diff(rows)
        return rows

    def _diff(self, rows):
        # Read raw tree records, never execute a textconv or external diff.
        by_rev = {r['rev']:r for r in rows}
        for offset in range(0, len(rows), 256):
            lines = [' '.join([r['rev']]+r['parents'][:1])+'\n' for r in rows[offset:offset+256]
                     if not r.get('boundary')]
            if not lines:
                continue
            raw = self.git('diff-tree','--stdin','-r','--root','--raw','--no-abbrev','-z',
                           '--no-ext-diff','--no-textconv','--ignore-submodules=none','-M','-l500',
                           data=''.join(lines).encode())
            parts = iter(raw.split(b'\0'))
            current = None
            for rec in parts:
                if not rec:
                    continue
                if not rec.startswith(b':'):
                    current = by_rev[text(rec)]
                    continue
                _, newmode, _, oid, status = rec.split()
                p = next(parts)
                old = None
                if status[:1] in (b'R',b'C'):
                    old, p = p, next(parts)
                name = safe_line(text(p))
                change = [chr(status[0]), name]
                if old is not None:
                    change.append(safe_line(text(old)))
                current['changes'].append(change)
                if newmode.startswith(b'100') and name.encode() == p:
                    current.setdefault('_objects', {})[name] = text(oid)

    def tracked_blobs(self, rev, paths):
        if not paths:
            return {}
        found = {}
        data = self.git('ls-tree', '-rz', rev, '--', *[':(literal)'+p for p in paths])
        for line in data.split(b'\0'):
            if line:
                meta, name = line.split(b'\t',1)
                mode, typ, obj = meta.split()
                if mode.startswith(b'100') and typ == b'blob' and text(name) in paths:
                    found[text(name)] = text(obj)
        return found


def github_slug(url):
    # Reject embedded credentials, non-GitHub hosts and custom Git transports.
    match = re.fullmatch(r'(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)'
                         r'([A-Za-z0-9-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?',url, re.I)
    if match and match[1].split('/')[-1] not in {'.','..'}:
        return match[1]
    return ''


def github_head(slug, branch):
    conn = http.client.HTTPSConnection('api.github.com',timeout=6)
    try:
        conn.request('GET','/repos/'+slug+'/git/ref/heads/'+quote(branch,safe='/'),
                     headers={'User-Agent':SLUG, 'Accept':'application/vnd.github+json'})
        res = conn.getresponse()
        if res.status != 200:
            return ''
        body = json.loads(res.read(65536))
        obj = body.get('object', {})
        if body.get('ref') == 'refs/heads/'+branch and obj.get('type') == 'commit':
            return obj.get('sha','')
        return ''
    finally:
        conn.close()


def synchronization(repo, rows, verify=False):
    if not repo.remotes:
        return dict(label='仅本地',detail='本地仓库未配置远程地址。')
    unknown = dict(label='远程状态未核实',
                   detail='当前分支没有上游。' if not repo.upstream else '尚未核实远程分支，未将本地追踪引用视为同步凭证。')
    if not verify or not repo.upstream or not repo.head:
        return unknown
    slug = github_slug(repo.value('config', '--get', 'remote.'+repo.remote+'.url',optional=True))
    if not slug:
        return unknown
    try:
        tip = github_head(slug, repo.upstream)
    except (OSError, http.client.HTTPException, ValueError, AttributeError):
        return unknown
    if not isinstance(tip, str) or not OID.fullmatch(tip):
        return unknown
    checked = dt.datetime.now(BEIJING).strftime('%Y-%m-%d %H:%M:%S')
    ref = slug+' · '+repo.upstream
    base = 'https://github.com/'+slug+'/commit/'
    if tip == repo.head:
        contained = {r['rev'] for r in rows}
        label = '已同步'
    else:
        contained = set(repo.value('rev-list', tip, optional=True).splitlines())
        if not contained:
            return dict(label=unknown['label'], detail=f'{ref} 的分支头为 {tip}，本地缺少核对祖先所需的对象。核验于 {checked} 北京时间。')
        ids = {r['rev'] for r in rows}
        if repo.head in contained:
            label = '远程领先'
        elif tip in ids:
            label = '本地领先'
        else:
            label = unknown['label'] if repo.shallow else '分支已分歧'
    for row in rows:
        if row['rev'] in contained:
            row['github'] = base+row['rev']
    return dict(label=label, detail=f'{ref} · {label}。核验于 {checked} 北京时间。', branch=ref,
                checked=checked, tip=tip)
