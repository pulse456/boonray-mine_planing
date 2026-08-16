# -*- coding: utf-8 -*-
import zipfile, sys
from xml.etree import ElementTree as ET

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
def ln(t): return t.split('}')[-1]

def run_text_and_fmt(r, inherited=None):
    """Extract text and formatting from a single w:r run. Returns list of (text, fmt_dict)."""
    rpr = r.find(W+'rPr')
    fmt = {'hl': None, 'color': None, 'shd': None, 'b': None, 'i': None, 'u': None, 'strike': None}
    if rpr is not None:
        h = rpr.find(W+'highlight')
        if h is not None: fmt['hl'] = h.get(W+'val')
        c = rpr.find(W+'color')
        if c is not None: fmt['color'] = c.get(W+'val')
        sh = rpr.find(W+'shd')
        if sh is not None: fmt['shd'] = sh.get(W+'val') or sh.get(W+'fill')
        if rpr.find(W+'b') is not None: fmt['b'] = True
        if rpr.find(W+'i') is not None: fmt['i'] = True
        if rpr.find(W+'u') is not None: fmt['u'] = True
        if rpr.find(W+'strike') is not None: fmt['strike'] = True
    texts = []
    for t in r.iter():
        tl = ln(t.tag)
        if tl == 't':
            texts.append((t.text or '', 't'))
        elif tl == 'delText':
            texts.append((t.text or '', 'delText'))
    return texts, fmt

def walk_container(elem, out, ctx):
    """Walk paragraph content in order, emitting runs with ins/del context."""
    for child in elem:
        cl = ln(child.tag)
        if cl == 'r':
            texts, fmt = run_text_and_fmt(child)
            for txt, kind in texts:
                out.append({'t': txt, 'kind': kind, 'ctx': ctx, 'fmt': fmt})
        elif cl == 'ins':
            walk_container(child, out, 'ins')
        elif cl == 'del':
            walk_container(child, out, 'del')
        elif cl == 'smartTag':
            walk_container(child, out, ctx)
        elif cl == 'hyperlink':
            walk_container(child, out, ctx)
        elif cl == 'oMath' or cl == 'oMathPara':
            # math - capture as placeholder
            mtxt = ''.join(t.text or '' for t in child.iter() if ln(t.tag)=='t')
            out.append({'t': mtxt, 'kind': 'math', 'ctx': ctx, 'fmt': {'hl':None,'color':None,'shd':None}})
        elif cl == 'pPr':
            pass
        elif cl == 'bookmarkStart' or cl == 'bookmarkEnd' or cl == 'proofErr':
            pass
        elif cl == 'fldSimple' or cl == 'fldChar' or cl == 'instrText':
            pass
        # ignore other non-run content

def para_marks(p):
    marks = []
    walk_container(p, marks, None)
    return marks

def iter_blocks(root):
    body = root.find(W+'body')
    if body is None: return
    for child in body:
        cl = ln(child.tag)
        if cl == 'p':
            yield ('p', para_marks(child))
        elif cl == 'tbl':
            for row in child.findall(W+'tr'):
                cells = []
                for tc in row.findall(W+'tc'):
                    ctexts = []
                    for p in tc.findall(W+'p'):
                        marks = para_marks(p)
                        ctexts.append(''.join(m['t'] for m in marks))
                    cells.append(' | '.join(ctexts))
                yield ('row', [{'t':' || '.join(cells)}])

def render(marks):
    parts = []
    for m in marks:
        t = m['t']
        f = m['fmt']
        tags = []
        if m['kind'] == 'delText' or m['ctx'] == 'del':
            tags.append('DEL')
        if m['ctx'] == 'ins':
            tags.append('INS')
        if f.get('hl'): tags.append('HL='+str(f['hl']))
        if f.get('color') and f['color'] not in ('000000','auto','FF0000','windowText'):
            tags.append('COL='+str(f['color']))
        if f.get('shd'): tags.append('SHD='+str(f['shd']))
        if tags:
            parts.append('[['+';'.join(tags)+']]'+t+'[[/'+tags[0]+']]')
        else:
            parts.append(t)
    return ''.join(parts)

def extract(path):
    z = zipfile.ZipFile(path)
    root = ET.fromstring(z.read('word/document.xml'))
    lines = []
    for kind, marks in iter_blocks(root):
        if kind == 'p':
            txt = render(marks)
            lines.append(txt if txt.strip() else '')
        elif kind == 'row':
            lines.append('[TBL] ' + ''.join(m['t'] for m in marks))
    return lines

if __name__ == '__main__':
    lines = extract(sys.argv[1])
    print('\n'.join(lines))
