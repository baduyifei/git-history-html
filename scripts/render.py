"""Populate the fixed, self-contained report. Values never become executable code."""
from collections import Counter
import hashlib
from html import escape as e
import json
from pathlib import Path
import re
import shlex

from history import safe_line, synchronization
from snapshots import branding, pack

ASSETS = Path(__file__).resolve().parent.parent/'assets'


def encode(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')


def ranges(rows):
    days=Counter(r['dt'][:10] for r in rows)
    if not days:
        return '',False,days
    start,end=min(days),max(days)
    cross=start[:4]!=end[:4]
    label=start.replace('-','.')
    if start!=end:
        label+=' — '+(end if cross else end[5:]).replace('-','.')
    return label+'　/　',cross,days


def filters(days,n,late,quiet,cross):
    def button(key,title,count):
        status='true' if key=='all' else 'false'
        return f'<button data-filter="{key}" aria-pressed="{status}">{title}<span>{count}</span></button>'
    result=button('all','全部',n)
    if len(days)<=4 and n<=120:
        for day in sorted(days):
            year,month,date=map(int,day.split('-'))
            result+=button(day,(f'{year} 年 ' if cross else '')+f'{month} 月 {date} 日',days[day])
    else:
        months=Counter()
        for day,count in days.items():
            months[day[:7]]+=count
        result+='<select id="period" aria-label="按年月筛选"><option value="">全部月份</option>'
        for key in sorted(months,reverse=True):
            result+=f'<option value="{key}">{key}　{months[key]}</option>'
        result+='</select>'
    if late or quiet:
        result+='<i class="sp"></i>'
    if late:
        result+=button('later','历史补录',late)
    if quiet:
        result+=button('quiet','回复未列号',quiet)
    return result


def render(repo, limit, verify):
    rows=repo.rows()
    n=len(rows)
    sync=synchronization(repo,rows,verify)
    blobs,stats=pack(repo,rows,limit)
    logo,icon=branding(repo)
    name=safe_line(str(repo.project.get('name') or repo.path.name))
    subtitle=safe_line(str(repo.project.get('subtitle','')))
    branch=safe_line(repo.branch or '分离 HEAD')
    roots=[r for r in rows if not r['parents']]
    dates,cross,days=ranges(rows)
    late=sum(bool(r.get('backfill')) for r in rows)
    quiet=sum(r.get('reply')=='' for r in rows)
    replies=sum('reply' in r for r in rows)
    notice=[]
    if repo.shallow:
        notice.append('浅克隆，仅统计本地可达历史')
    if len(roots)>1:
        notice.append(f'包含 {len(roots)} 个根提交')
    if stats['count']<n or stats['incomplete']:
        notice.append(f"可预览 {stats['count']} / {n} 次提交，完整索引已保留")
    if stats['incomplete']:
        notice.append('文件内嵌受体积限制，优先保留近期版本')
    if sync.get('checked'):
        notice.append(sync['detail'])
    def jump(r,title):
        return f'<button data-jump="{r["i"]}">{title}<span class="slug">{r["short"]}</span></button>'
    jumps=''
    if n:
        first='本地起点' if repo.shallow else ('历史起点' if len(roots)>1 else '首次提交')
        jumps=jump(rows[0],first)+'<span class="bar"></span>'+jump(rows[-1],'当前版本')
    git='git --no-pager -C '+shlex.quote(str(repo.path))+' '
    cmd="TZ=Asia/Shanghai "+git+("log --topo-order --reverse --date=format-local:'%Y-%m-%d %H:%M:%S' --format='%cd  %h  %s'" if n else 'status --short --branch')
    example=''
    notes=''
    if n:
        example=('<h3>查看某一次提交</h3><p>下面的命令会显示第一条提交的说明和文件变动。把末尾的编号换成其他编号即可查看对应版本。</p>'
                 f'<pre id="example">{e(git)}show --stat {rows[0]["short"]}</pre>'
                 '<button class="copy" data-source="example"><svg><use href="#copy"/></svg>复制查看命令</button>')
    if replies:
        notes+=f'<h3>回复和提交为什么不一一对应？</h3><p>一次答复可能包含多次提交。已核对 {replies} 次提交，其中 {replies-quiet} 个编号出现在回复中，另有 {quiet} 个未单独列号。</p>'
    if late:
        notes+=f'<p>其中 {late} 次为有记录的历史补录，提交时间沿用当时的版本时间。展开对应记录可查看补录说明。</p>'
    if len(roots)>1:
        notes+='<h3>各历史起点</h3><p>'+'、'.join(r['short'] for r in roots)+'</p>'
    notes+='<h3>本地预览</h3><p>编号与顺序以当前 HEAD 的可达历史为准。合并记录与首个父提交比较。文件来自对应的 Git 对象，保存时保留原字节。普通网页以隔离静态模式打开，只有项目已审核的快照可运行内联脚本。</p>'
    if stats['incomplete']:
        notes+=f'<p>每个原文件最多 8 MiB，压缩后总预算 {limit/1048576:g} MiB。索引完整保留，可在对应提交中查看其他文件。</p>'
    about=dict(head=repo.head,branch=repo.branch,shallow=repo.shallow,count=n,hasReply=bool(replies),
               git=git,multiYear=cross,sync=sync,preview=stats,remotes=bool(repo.remotes))
    fields=dict(NAME=e(name),ICON=icon,LOGO=logo,SUBTITLE=e(' · '+subtitle) if subtitle else '',BRANCH=e(branch),
                SYNC=e(sync['label']),DATES=dates,COUNT=str(n),BACKFILL=f'，其中 <b>{late}</b> 次为历史补录' if late else '',
                HINT='点击编号查看文件变动，点击预览查看当时的版本。' if n else '创建首次提交后刷新此页。',
                NOTICE=('<p class="notice">'+e(' · '.join(notice))+'</p>') if notice else '',
                JUMPS=jumps,FILTERS=filters(days,n,late,quiet,cross),
                REPLYCOL='<col class="c5">' if replies else '',
                REPLYTITLE='<th class="c5" scope="col">回复标记</th>' if replies else '',
                EMPTY='没有匹配的提交' if n else '暂无提交',EMPTYNOTE='试试短编号、作者或文件名。' if n else '当前分支尚无可展示的历史。',
                FOOT='回复标记取自当时的回答开头。未列号表示该次提交的编号未在之前的回答里单独写出。' if replies else '当前 HEAD 可达历史 · 北京时间 UTC+8',
                GUIDE=f'本地记录共 {n} 次提交，当前为 <code>{e(branch)}</code>。'+e(sync['detail']),
                DIR=e(str(repo.path)),COMMANDNAME='全部记录' if n else '仓库状态',COMMAND=e(cmd),EXAMPLE=example,NOTES=notes,
                RECORDS=encode(rows),ASSETS=encode(blobs),ABOUT=encode(about),JS=(ASSETS/'history.js').read_text(encoding='utf-8'))
    page=re.sub(r'@@([A-Z]+)@@',lambda m:fields[m[1]],(ASSETS/'template.html').read_text(encoding='utf-8'))
    return page.encode('utf-8')
