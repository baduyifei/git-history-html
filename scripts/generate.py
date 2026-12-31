#!/usr/bin/env python3
"""Generate or check a single offline Git history, without changing any commit."""
import sys
sys.dont_write_bytecode = True
import argparse
import base64
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile

from history import Repo, HistoryError, REPORT, SLUG
from render import render
from snapshots import MIB, PACKED_LIMIT, PER_ITEM, allowed, is_blob, good_blob

MARK = b'\n<!-- aaa-git-history-html v1 sha256='
END = b' -->\n'


def seal(content):
    return content+MARK+hashlib.sha256(content).hexdigest().encode()+END


def valid(data):
    body, marker, digest = data.rpartition(MARK)
    return bool(marker and digest == hashlib.sha256(body).hexdigest().encode()+END
                and body.startswith(b'<!doctype html>') and b'<script id="records"' in body)


def owned(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink!=1:
        return False
    return valid(path.read_bytes())


def metadata(data, key):
    start=b'<script id="'+key.encode()+b'" type="application/json">'
    return json.loads(data.split(start,1)[1].split(b'</script>',1)[0])


def check(repo,data):
    if not valid(data):
        raise HistoryError('报告标识或内容摘要不匹配。')
    about=metadata(data,'about')
    rows=metadata(data,'records')
    packed=metadata(data,'assets')
    repo.verify_ids(rows)
    if (about['head']!=repo.head or about['branch']!=repo.branch or about['count']!=len(rows)
            or about['remotes']!=bool(repo.remotes) or about['shallow']!=repo.shallow
            or f'<b id="total">{len(rows)}</b>'.encode() not in data
            or (rows and f'当前版本<span class="slug">{rows[-1]["short"]}</span>'.encode() not in data)):
        raise HistoryError('页面统计、分支、远程配置或 HEAD 已变化，请刷新。')
    previews={}
    for row in rows:
        for path,oid in row['files'].items():
            if not allowed(path):
                raise HistoryError('预览路径不符合安全规则。')
            previews.setdefault(oid,set()).add(path)
    if (set(packed)!=set(previews) or len(packed)!=about['preview']['blobs']
            or about['preview']['count']!=sum(bool(row['files']) for row in rows)):
        raise HistoryError('页面预览索引不一致。')
    for oid,payload in packed.items():
        raw=gzip.decompress(base64.b64decode(payload,validate=True))
        if len(raw)>PER_ITEM or not is_blob(oid,raw) or not all(good_blob(p,raw) for p in previews[oid]):
            raise HistoryError('历史文件的内容或编号核验失败。')
    return dict(branch=repo.branch or '分离 HEAD', commits=len(rows),head=repo.head,
                latest=rows[-1]['short'] if rows else None, previews=about['preview']['count'],
                files=len(packed),remote=about['sync']['label'])


def ignored(repo):
    return repo.value('check-ignore','--no-index','--',REPORT,optional=True)==REPORT


def protect(repo):
    if ignored(repo):
        return True
    path=Path(repo.value('rev-parse','--git-path','info/exclude'))
    if not path.is_absolute():
        path=repo.path/path
    if path.parent.is_symlink() or path.is_symlink() or (path.exists() and
            (not path.is_file() or path.stat().st_nlink!=1)):
        return False
    path.parent.mkdir(exist_ok=True)
    old=path.read_bytes() if path.exists() else b''
    line=b'/outputs/GitHistory.html'
    if line not in old.splitlines():
        with path.open('ab') as f:
            f.write((b'\n' if old and not old.endswith(b'\n') else b'')+line+b'\n')
    return ignored(repo)


def publication(repo):
    # A project can opt into private-only storage even with a custom deployment setup.
    if repo.project.get('private_only') or repo.branch in ('gh-pages','pages'):
        return True
    if any((repo.path/name).exists() for name in ('outputs/.git','outputs/index.html','outputs/index.htm',
            'outputs/CNAME','outputs/.nojekyll','outputs/.gitignore','CNAME','.nojekyll','index.html','index.htm',
            '.vercel/project.json','.netlify/state.json','wrangler.toml','wrangler.jsonc',
            'vercel.json','netlify.toml','firebase.json','_config.yml','public/outputs')):
        return True
    if any(part.lower() in ('public','wwwroot','htdocs','public_html','webroot','www','dist') for part in repo.path.parts):
        return True
    for f in repo.git('ls-files','-z','--','.github/workflows/','package.json','vite.config.*',
                      'Dockerfile','Makefile','.gitlab-ci.yml','deploy.sh').split(b'\0'):
        if not f:
            continue
        config=repo.path/os.fsdecode(f)
        if config.is_symlink() or not config.is_file() or config.stat().st_size>512*1024:
            return True
        if re.search(rb'(?i)(?:outputs\b|gh-pages|deploy-pages|upload-pages-artifact|'
                     rb'(?:publish|deploy|rsync|vercel|netlify|wrangler|copy)\b.{0,40}(?:\s|=)\.(?:/|\s|$))',config.read_bytes()):
            return True
    return False


def risk(repo):
    path=repo.path/REPORT
    if path.parent.is_symlink() or (path.parent.exists() and not path.parent.is_dir()):
        return '输出目录为链接或非目录'
    if path.is_symlink() or (path.exists() and not owned(path)):
        return '同名文件不属于生成器、被手动修改或为链接，保留原件'
    if (repo.git('ls-files','-z','--',REPORT) or
            (repo.head and repo.git('ls-tree','-z',repo.head,'--',REPORT))):
        return '同名文件已被 Git 跟踪'
    if publication(repo):
        return '输出目录可能进入部署范围'
    return ''


def destination(repo, readonly, private):
    reason='本次指定私有位置' if private else risk(repo)
    if not reason and not (ignored(repo) if readonly else protect(repo)):
        reason='Git 本地排除规则不可用'
    if not reason:
        return repo.path/REPORT,reason
    key=hashlib.sha256(os.fsencode(repo.path)).hexdigest()[:24]
    base=Path.home()/'Library'/'Application Support'/SLUG
    path=base/key/'GitHistory.html'
    if (base.is_symlink() or path.parent.is_symlink() or path.is_symlink()
            or (path.exists() and not owned(path)) or repo.path in path.resolve().parents):
        raise HistoryError('私有备用路径也存在冲突，未覆盖任何报告。')
    return path,reason


def generate(repo, readonly=False, limit=PACKED_LIMIT, verify=False, private=False):
    path,reason=destination(repo,readonly,private)
    if readonly:
        if not path.is_file():
            raise HistoryError('此位置尚无可核验的本地报告。')
        result=check(repo,path.read_bytes())
        action='checked'
    else:
        old=path.read_bytes() if path.exists() else None
        if old is not None and not valid(old):
            raise HistoryError('现有文件来源不明，未覆盖。')
        data=seal(render(repo,limit,verify))
        path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(prefix='.history-',dir=path.parent,delete=False) as f:
                tmp=Path(f.name)
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            result=check(repo,tmp.read_bytes())
            if not reason and (risk(repo) or not ignored(repo)):
                raise HistoryError('写入前检测到路径风险，原件保持不变。')
            if path.is_symlink() or path.parent.is_symlink() or (old is not None and path.read_bytes()!=old):
                raise HistoryError('生成期间文件发生变化，已停止替换。')
            if old is None:
                os.link(tmp,path)
                action='created'
            elif old!=data:
                os.replace(tmp,path)
                tmp=None
                action='updated'
            else:
                action='unchanged'
            if path.read_bytes()!=data:
                raise HistoryError('写入后核验失败。')
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
    result.update(action=action,path=str(path),fallback=reason)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo',nargs='?',default='.',help='项目目录或其子目录')
    parser.add_argument('--check',action='store_true',help='仅核验现有报告，绝不写入')
    parser.add_argument('--private',action='store_true',help='保存在项目外的本机私有路径')
    parser.add_argument('--verify-remote',action='store_true',help='仅在获准时只读查询 GitHub 公共上游，无凭据')
    parser.add_argument('--max-mib',type=int,default=24,help='预览压缩总预算，0 表示仅索引，最大 24')
    args=parser.parse_args()
    if not 0<=args.max_mib<=24 or (args.check and args.verify_remote):
        parser.error('预算须为 0 到 24 MiB。--check 为本地核验，不能与远程查询组合。')
    try:
        result=generate(Repo(args.repo),args.check,args.max_mib*MIB,args.verify_remote,args.private)
        print(json.dumps(result,ensure_ascii=False))
    except (HistoryError,OSError,ValueError,KeyError,IndexError,EOFError) as err:
        print('未完成核验：'+str(err),file=sys.stderr)
        return 1
    return 0


if __name__=='__main__':
    sys.exit(main())
