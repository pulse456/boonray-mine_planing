# -*- coding: utf-8 -*-
import zipfile, re, sys, json
from xml.etree import ElementTree as ET

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'

def localname(tag):
    return tag.split('}')[-1]

def extract_para_runs(p_elem, out):
    """Walk a paragraph (or any container) and emit (text, highlight, color, ins, del) tuples in order."""
    for child in p_elem.iter():
        ln = localname(child.tag)
        if ln == 't':
            # get parent run
            txt = child.text or ''
            # find run props by walking up
            highlight = None
            color = None
            ins = False
            dele = False
            shade = None
            rpr = child.find(W+'rPr')
            if rpr is not None:
                h = rpr.find(W+'highlight')
                if h is not None:
                    highlight = h.get(W+'val')
                c = rpr.find(W+'color')
                if c is not None:
                    color = c.get(W+'val')
                sh = rpr.find(W+'shd')
                if sh is not None:
                    shade = sh.get(W+'fill')
            # check ancestors for ins/del
            anc = child
            while anc is not None:
                an = localname(anc.tag)
                if an == 'ins':
                    ins = True
                if an == 'del':
                    dele = True
                anc = None  # only direct; do full ancestor walk instead
            # full ancestor walk
            node = child
            while node is not None:
                an = localname(node.tag)
                if an == 'ins':
                    ins = True
                if an == 'del' or an == 'delText':
                    dele = True
                node = node.getparent() if hasattr(node, 'getparent') else None
            out.append({'t': txt, 'hl': highlight, 'color': color, 'shade': shade, 'ins': ins, 'del': dele})
        elif ln == 'delText':
            txt = child.text or ''
            out.append({'t': txt, 'hl': None, 'color': None, 'shade': None, 'ins': False, 'del': True})

def para_text_with_marks(p_elem):
    runs = []
    extract_para_runs(p_elem, runs)
    return runs

def style_of(p_elem):
    ppr = p_elem.find(W+'pPr')
    if ppr is None:
        return None
    ps = ppr.find(W+'pStyle')
    if ps is None:
        return None
    return ps.get(W+'val')

def iter_block_text(root):
    """Yield (kind, text, marks) for paragraphs and tables in document order."""
    body = root.find(W+'body')
    if body is None:
        return
    for child in body:
        ln = localname(child.tag)
        if ln == 'p':
            yield ('p', style_of(child), para_text_with_marks(child))
        elif ln == 'tbl':
            yield ('TABLE_START', None, [])
            for row in child.findall(W+'tr'):
                cells = []
                for tc in row.findall(W+'tc'):
                    celltexts = []
                    for p in tc.findall(W+'p'):
                        marks = para_text_with_marks(p)
                        celltexts.append(''.join(m['t'] for m in marks))
                    cells.append(' | '.join(celltexts))
                yield ('ROW', None, [{'t': ' || '.join(cells), 'hl':None,'color':None,'shade':None,'ins':False,'del':False}])
            yield ('TABLE_END', None, [])

def render(marks):
    """Render marks into a plain string; highlight del as [[DEL:...]] and ins as <<INS:...>>, highlight as [[HL=yellow:...]]."""
    parts = []
    for m in marks:
        t = m['t']
        if m['del']:
            parts.append('[[DEL:'+t+']]')
        elif m['ins']:
            parts.append('<<INS:'+t+'>>')
        elif m['hl']:
            parts.append('[[HL='+m['hl']+':'+t+']]')
        elif m['color'] and m['color'] not in ('000000', 'auto'):
            parts.append('[[COL='+m['color']+':'+t+']]')
        elif m['shade'] and m['shade'] not in ('auto',):
            parts.append('[[SHD='+m['shade']+':'+t+']]')
        else:
            parts.append(t)
    return ''.join(parts)

def extract(path):
    z = zipfile.ZipFile(path)
    xml = z.read('word/document.xml')
    root = ET.fromstring(xml)
    lines = []
    for kind, sty, marks in iter_block_text(root):
        if kind == 'p':
            txt = render(marks)
            if txt.strip():
                lines.append(txt)
            else:
                lines.append('')  # blank line
        elif kind == 'ROW':
            lines.append('[TBL] ' + marks[0]['t'])
        elif kind in ('TABLE_START', 'TABLE_END'):
            pass
    return lines

if __name__ == '__main__':
    path = sys.argv[1]
    lines = extract(path)
    out = '\n'.join(lines)
    print(out)
