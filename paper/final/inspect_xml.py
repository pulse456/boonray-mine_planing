# -*- coding: utf-8 -*-
import zipfile, sys, re
from xml.etree import ElementTree as ET
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
def ln(t): return t.split('}')[-1]

path = sys.argv[1]
z = zipfile.ZipFile(path)
xml = z.read('word/document.xml').decode('utf-8')
root = ET.fromstring(xml)

# count ins/del elements
n_ins = sum(1 for e in root.iter() if ln(e.tag)=='ins')
n_del = sum(1 for e in root.iter() if ln(e.tag)=='del')
n_delText = sum(1 for e in root.iter() if ln(e.tag)=='delText')
print("INS elements:", n_ins, "| DEL elements:", n_del, "| delText:", n_delText)

# count highlight usage
n_hl = sum(1 for e in root.iter() if ln(e.tag)=='highlight')
print("highlight runs:", n_hl)
for e in root.iter():
    if ln(e.tag)=='highlight':
        print("  hl val =", e.get(W+'val'))

# count color values used (non-default)
colors = {}
for e in root.iter():
    if ln(e.tag)=='color':
        v = e.get(W+'val')
        colors[v] = colors.get(v,0)+1
print("color values:", colors)
