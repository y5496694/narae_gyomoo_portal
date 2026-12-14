"""Build the offline Korean field guide from a small, checked Markdown subset."""
import argparse
import re
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'references' / 'field-guide.md'
LAYOUT = ROOT / 'scripts' / 'guide-template.html'


def inline(s):
    text = escape(s.strip().replace(r'\_', '_'))
    text = re.sub(r'\[([^\]\n]+)\]\((https://(?:www\.law\.go\.kr|prize\.cbe\.go\.kr|www\.goe\.go\.kr)/[^\s()]+)\)',
                  r'<a class="source" target="_blank" rel="noopener noreferrer" href="\2">\1</a>', text)
    return re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', text)


def content(lines):
    out = []
    while lines:
        line = lines.pop(0).strip()
        if not line:
            continue
        if line.startswith('### '):
            out.append('<h3>'+inline(line[4:])+'</h3>')
        elif line.startswith('- [ ] '):
            out.append('<label class="check"><input type="checkbox" autocomplete="off"><span>'+inline(line[6:])+'</span></label>')
        elif line.startswith('> '):
            tag, msg = line[2:].split(' | ', 1)
            out.append('<aside><b>'+inline(tag)+'</b>'+inline(msg)+'</aside>')
        elif line.startswith('|'):
            rows = [line]
            while lines and lines[0].startswith('|'):
                rows.append(lines.pop(0))
            cols = [[inline(cell) for cell in row.strip('|').split('|')] for row in rows]
            if not (len(cols) >= 3 and all(len(row) == len(cols[0]) for row in cols)
                    and all(x == '---' for x in cols[1])):
                raise ValueError('Check table at '+line)
            table = '<table class="routes">' if cols[0][0] == '본문 상단에서 선택' else '<table>'
            out.append(table+'<thead><tr>'+''.join('<th scope="col">'+x+'</th>' for x in cols[0])+'</tr></thead><tbody>')
            for row in cols[2:]:
                out.append('<tr><th scope="row">'+row[0]+'</th>'+''.join('<td>'+x+'</td>' for x in row[1:])+'</tr>')
            out.append('</tbody></table>')
        elif re.match(r'^\d+\. ',line):
            steps = [line]
            while lines and re.match(r'^\d+\. ', lines[0]):
                steps.append(lines.pop(0))
            out.append('<ol>'+''.join('<li>'+inline(x.split('. ',1)[1])+'</li>' for x in steps)+'</ol>')
        elif line.startswith('~~~text'):
            example = []
            while lines and lines[0]!='~~~':
                example.append(lines.pop(0))
            if not lines:
                raise ValueError('Unclosed example')
            lines.pop(0)
            out.append('<pre>'+escape('\n'.join(example))+'</pre>')
        else:
            out.append('<p>'+inline(line)+'</p>')
    return '\n'.join(out)


def build(supplement=False, iep=False):
    if iep:
        sources = [ROOT.parent / 'narae-gyomu-neis' / 'references' / 'iep.md']
        book = '나이스 개별화교육계획 실무'
        summary = '학기별·월별 계획과 평가를 입력하고 교과담당과 담임이 마감을 확인하는 방법을 담았습니다.'
        tip = '처음에는 상단 특수교육에서 개별화교육계획을 선택하세요.'
    elif supplement:
        sources = [ROOT.parent / ('narae-gyomu-'+name) / 'references' / 'field-guide.md'
                   for name in ('edmgr', 'neis')]
        book = '교데통과 나이스 업무 길잡이'
        summary = '기관의 자료 제출 요청부터 개인 복무와 특수교육 메뉴까지, 화면별 확인 방법을 담았습니다.'
        tip = '교데통과 나이스는 업무포털에서 각각 열고 현재 소속을 확인하세요.'
    else:
        sources = [SOURCE]
        book = 'K-에듀파인 업무 길잡이'
        summary = '교직원이 자주 찾는 조회 화면과 지출품의 절차를 업무별로 모았습니다.'
        tip = '문서관리 경로는 상단에서 업무관리를 선택한 뒤 따라가세요.'
    chunks, dates, areas = [], [], {}
    for path in sources:
        intro, *parts = path.read_text(encoding='utf-8').strip().split('\n## ')
        dates.append(re.search(r'\d{4}-\d{2}-\d{2}', intro).group())
        chunks.extend(parts)
    date = ' ~ '.join(sorted(set(dates)))
    sections, toc, headings = [], [], set()
    for number, chunk in enumerate(chunks, 2):
        heading, path, body = chunk.strip().split('\n\n',2)
        if heading in headings:
            raise ValueError('Duplicate heading: '+heading)
        headings.add(heading)
        area, title = (inline(part) for part in heading.split(' · ',1))
        if not path.startswith('> '):
            raise ValueError(heading)
        ref = f'p{number:02d}'
        area_id = {'시작':'start','문서관리':'doc','업무관리':'work','지식관리':'knowledge',
                   '지출품의':'req','학교회계':'money','도움말':'help','교데통':'edmgr',
                   '나이스':'neis','복무':'duty','특수교육':'special','준비':'prep','작성':'plan',
                   '평가':'evaluate','전입·전송':'transfer','점검':'review'}[area]
        if area_id!='start':
            areas[area_id]=area
        toc.append(f'<a href="#{ref}" data-area="{area_id}"><span>{area}</span><b>{title}</b><em>{number:02d}</em></a>')
        sections.append(f'<article class="sheet" id="{ref}" data-area="{area_id}"><div class="inside">'
                        f'<div class="eyebrow">{area}<span>{number:02d}</span></div><h2>{title}</h2>'
                        f'<div class="route">{inline(path[2:])}</div>{content(body.splitlines())}</div>'
                        f'<footer><a href="#home">목차로 이동</a><span>{book}　 /　{number:02d}</span></footer></article>')
    if not sections:
        raise ValueError('Guide has no sections')
    filters = ''.join(f'<button data-area="{key}">{value}</button>' for key,value in areas.items())
    return (LAYOUT.read_text(encoding='utf8').replace('@@DATE@@',date).replace('@@N@@',str(len(sections)))
            .replace('@@BOOK@@',book).replace('@@SUMMARY@@',summary).replace('@@TIP@@',tip)
            .replace('@@FILTERS@@',filters)
            .replace('@@INDEX@@','\n'.join(toc)).replace('@@SECTIONS@@','\n'.join(sections)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--supplement',action='store_true',help='교데통·나이스 합본 생성')
    group.add_argument('--iep',action='store_true',help='특수학급 개별화교육계획 실무편 생성')
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    if args.output.suffix.lower() != '.html' or args.output.resolve()==LAYOUT.resolve():
        parser.error('Choose a separate HTML file')
    args.output.write_text(build(args.supplement, args.iep), encoding='utf8',newline='\n')
