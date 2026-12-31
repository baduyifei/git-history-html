"""Select a bounded set of regular, committed files. Never read worktree previews."""
import base64
import gzip
import hashlib
from pathlib import PurePosixPath
import re
import xml.etree.ElementTree as ET

from history import HistoryError, OID, SECRET, text

MIB = 1024**2
PER_ITEM = 8*MIB
RAW_LIMIT = 96*MIB
PACKED_LIMIT = 24*MIB
COUNT_LIMIT = 4096
EXTS = set('html htm png jpg jpeg gif webp avif md mdx rst txt css scss less svg js mjs cjs ts tsx jsx vue svelte py rb go rs swift kt java c cc h hpp cpp m mm php lua sh zsh fish scala dart ex exs hs clj el pl r tex toml yaml yml json graphql gql sql xml gradle'.split())
DENY = re.compile(r'(?i)(?:^|/)(?:\.|node_modules(?:/|$)|vendor/|private(?:/|$)|personal/|'
                  r'__pycache__/|(?:id_(?:ed25519|rsa|ecdsa)|\.?env)(?:[._/-]|$)|'
                  r'git[-_]?history(?:[._/-]|$)|[^\n/]*(?:secrets?|credentials?|passwords?|'
                  r'passwd|keychains?|tokens?(?:[._/-]|$)|api[-_]?keys?|private[-_]?keys?|'
                  r'firebase-adminsdk|service[-_]?account|kubeconfig|\.local\.|\.min\.|'
                  r'cookie[s_\.]|\.pem\.|个人隐私|私钥|密钥|密码|凭据))')
IMAGE = {'png':b'\x89PNG\r\n\x1a\n','jpg':b'\xff\xd8\xff','jpeg':b'\xff\xd8\xff',
         'webp':b'RIFF','gif':b'GIF8','avif':b''}


def allowed(path):
    if not isinstance(path,str) or not path or '\0' in path or DENY.search(path):
        return False
    p = PurePosixPath(path)
    return (not p.is_absolute() and '..' not in p.parts and
            (p.suffix[1:].lower() in EXTS or p.name in ('Makefile','LICENSE','Dockerfile')))


def good_blob(name, content):
    ext = PurePosixPath(name).suffix[1:].lower()
    if ext in IMAGE:
        if ext == 'avif':
            return content[4:12] == b'ftypavif'
        if ext == 'webp':
            return content.startswith(IMAGE[ext]) and content[8:12] == b'WEBP'
        return content.startswith(IMAGE[ext])
    if b'\0' in content or content.startswith(b'version https://git-lfs.github.com/spec/'):
        return False
    try:
        return not SECRET.search(content.decode('utf-8'))
    except UnicodeDecodeError:
        return False


def is_blob(oid, content):
    if not OID.fullmatch(oid):
        return False
    h = hashlib.new('sha1' if len(oid)==40 else 'sha256')
    h.update(('blob %d\0'%len(content)).encode())
    h.update(content)
    return h.hexdigest() == oid


def batch(repo, oids):
    if not oids:
        return
    data = ''.join(i+'\n' for i in oids).encode('ascii')
    raw = repo.git('cat-file','--batch',data=data)
    pos = 0
    for oid in oids:
        end = raw.index(b'\n',pos)
        parts = raw[pos:end].split()
        if len(parts)!=3 or parts[1]!=b'blob' or text(parts[0])!=oid:
            raise HistoryError('无法读取已选历史对象。')
        start = end+1
        pos = start+int(parts[2])+1
        blob = raw[start:pos-1]
        if not is_blob(oid,blob):
            raise HistoryError('原文件校验失败。')
        yield oid, blob


def order(path):
    ext = PurePosixPath(path).suffix[1:].lower()
    return (0 if ext in ('htm','html') else 1 if ext in IMAGE else 2 if ext in ('md','txt') else 3,
            path.count('/'), len(path),path)


def options(repo, row):
    objects = row.pop('_objects',{})
    override = repo.project.get('commits',{}).get(row['rev'],{}).get('files')
    if isinstance(override,dict):
        selected = [p for p,oid in override.items() if allowed(p) and isinstance(oid,str) and OID.fullmatch(oid)][:20]
        # Optional companion files must belong to this exact tree too.
        extra = [p for p in selected if p not in objects]
        objects.update(repo.tracked_blobs(row['rev'],extra))
        return {p:objects[p] for p in selected if objects.get(p)==override[p]}
    return {p:objects[p] for p in sorted((p for p in objects if allowed(p)),key=order)[:6]}


def pack(repo, rows, limit=PACKED_LIMIT):
    candidates = {}
    trusted = set(repo.project.get('interactive_blobs',[]))
    stats = {'enabled':bool(limit),'limit':limit,'incomplete':False,'interactive':[]}
    for r in reversed(rows):
        names = options(repo,r) if limit else {}
        r.pop('_objects',None)
        r['files'] = names
        for name,oid in names.items():
            candidates.setdefault(oid,set()).add(name)
    if len(candidates)>COUNT_LIMIT:
        stats['incomplete']=True
    ids=list(candidates)[:COUNT_LIMIT]
    sizes = {}
    if ids:
        out=repo.git('cat-file','--batch-check',data=''.join(i+'\n' for i in ids).encode())
        for line in out.splitlines():
            entry = line.decode().split()
            if len(entry)==3 and entry[1]=='blob' and int(entry[2]) <= PER_ITEM:
                sizes[entry[0]]=int(entry[2])
            else:
                stats['incomplete']=True
    raw_size = packed_size = 0
    assets = {}
    queue=[]
    size=0
    def flush():
        nonlocal raw_size,packed_size
        for oid, blob in batch(repo,queue):
            if not all(good_blob(file,blob) for file in candidates[oid]):
                continue
            gz = gzip.compress(blob,compresslevel=6,mtime=0)
            if packed_size+len(gz)>limit:
                stats['incomplete']=True
                continue
            packed_size+=len(gz)
            raw_size+=len(blob)
            assets[oid]=base64.b64encode(gz).decode('ascii')
            if oid in trusted:
                stats['interactive'].append(oid)
        queue.clear()
    for oid,n in sizes.items():
        if size+n>PER_ITEM:
            flush()
            size=0
        if raw_size+size+n>RAW_LIMIT or packed_size >= limit:
            stats['incomplete']=True
            continue
        queue.append(oid)
        size+=n
    flush()
    for r in rows:
        r['files']={k:v for k,v in r['files'].items() if v in assets}
        if not r['files']:
            if not limit:
                r['reason']='此记录只包含提交索引，未嵌入文件。'
            elif r.get('boundary'):
                r['reason']='浅克隆缺少父对象，无法核对本次文件变动。'
            elif not r['changes']:
                r['reason']='本次提交相对首个父提交没有文件变动。'
            elif all(c[0]=='D' for c in r['changes']):
                r['reason']='本次仅删除文件。可展开记录，从父提交查看之前的版本。'
            else:
                r['reason']='没有可独立预览的安全文件，或已达到内嵌上限。可展开记录查看文件变动。'
    stats.update(count=sum(bool(r['files']) for r in rows),blobs=len(assets),bytes=packed_size)
    return assets, stats


def data_url(mime, data):
    return 'data:'+mime+';base64,'+base64.b64encode(data).decode('ascii')


def safe_svg(blob):
    if len(blob)>128*1024 or b'<!' in blob or b'<?' in blob or SECRET.search(text(blob)):
        return False
    try:
        node=ET.fromstring(blob)
    except (ValueError, ET.ParseError):
        return False
    if node.tag.split('}')[-1]!='svg':
        return False
    for child in node.iter():
        if child.tag.split('}')[-1] not in {'svg','g','circle','ellipse','line','path','polygon','polyline',
                                        'rect','defs','linearGradient','radialGradient','stop','title','desc'}:
            return False
        for key,value in child.attrib.items():
            if (key.lower().startswith('on') or key.lower().endswith(('style','href','src')) or
                    re.search(r'(?i)url\((?!#)|javascript:|https?:|data:',value)):
                return False
    return True


def branding(repo):
    config=repo.project
    logo=icon=''
    if isinstance(config.get('logo_svg'),str) and safe_svg(config['logo_svg'].encode()):
        logo=data_url('image/svg+xml',config['logo_svg'].encode())
    if isinstance(config.get('favicon_svg'),str) and safe_svg(config['favicon_svg'].encode()):
        icon=data_url('image/svg+xml',config['favicon_svg'].encode())
    if repo.head and not logo:
        paths = [config.get('logo','')] + [prefix+name for prefix in ('','assets/','public/','src/assets/','docs/')
                                          for name in ('logo.svg','logo.png','favicon.svg','favicon.png')]
        paths = [p for p in paths if allowed(p) and p.lower().endswith(('.svg','.png'))]
        objects = repo.tracked_blobs(repo.head,paths)
        for p in paths:
            oid=objects.get(p)
            if not oid or int(repo.value('cat-file','-s',oid))>128*1024:
                continue
            content=repo.git('cat-file','blob',oid)
            if p.lower().endswith('.png') and good_blob(p,content):
                logo=data_url('image/png',content)
            elif safe_svg(content):
                logo=data_url('image/svg+xml',content)
            if logo:
                break
    if not logo:
        logo=data_url('image/svg+xml',b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect x="0" y="0" width="24" height="24" rx="6" fill="#205ec6"/><g fill="none" stroke="white" stroke-width="1.7"><path d="M7 7v10m0-5c6 0 10-1 10-5"/><circle cx="7" cy="6" r="1.8"/><circle cx="7" cy="18" r="1.8"/><circle cx="17" cy="6" r="1.8"/></g></svg>')
    return logo,icon or logo
