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
    return re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', text)


def content(lines):
    out = []
    while lines:
        line = lines.pop(0).strip()
        if not line:
            continue
        if line.startswith('### '):
            out.append('<h3>'+inline(line[4:])+'</h3>')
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
            out.append('<table><thead><tr>'+''.join('<th scope="col">'+x+'</th>' for x in cols[0])+'</tr></thead><tbody>')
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


def build():
    source = SOURCE.read_text(encoding='utf-8')
    intro, *chunks = source.strip().split('\n## ')
    date = re.search(r'\d{4}-\d{2}-\d{2}', intro).group()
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
                   '지출품의':'req','학교회계':'money','도움말':'help'}[area]
        toc.append(f'<a href="#{ref}" data-area="{area_id}"><span>{area}</span><b>{title}</b><em>{number:02d}</em></a>')
        sections.append(f'<article class="sheet" id="{ref}" data-area="{area_id}"><div class="inside">'
                        f'<div class="eyebrow">{area}<span>{number:02d}</span></div><h2>{title}</h2>'
                        f'<div class="route">{inline(path[2:])}</div>{content(body.splitlines())}</div>'
                        f'<footer><a href="#home">목차로 이동</a><span>K-에듀파인 업무 길잡이　 /　{number:02d}</span></footer></article>')
    if not sections:
        raise ValueError('Guide has no sections')
    return (LAYOUT.read_text(encoding='utf8').replace('@@DATE@@',date).replace('@@N@@',str(len(sections)))
            .replace('@@INDEX@@','\n'.join(toc)).replace('@@SECTIONS@@','\n'.join(sections)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    if args.output.suffix.lower() != '.html' or args.output.resolve()==LAYOUT.resolve():
        parser.error('Choose a separate HTML file')
    args.output.write_text(build(), encoding='utf8',newline='\n')
