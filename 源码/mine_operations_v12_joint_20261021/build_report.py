"""Readable Word version of the archived analysis, using bundled python-docx."""
from pathlib import Path
import re
import json
from docx import Document
from docx.shared import Cm,Pt,RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT

W=Path(__file__).resolve().parent
def format_run(run,size=11,bold=False):
    run.font.name='Times New Roman';run.font.size=Pt(size);run.font.bold=bold
    run.font.color.rgb=RGBColor(0,0,0)
    run._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体')

def table(doc,lines):
    records=[[c.strip() for c in line.strip().strip('|').split('|')] for line in lines]
    records=[row for row in records if not all(re.fullmatch(r':?-+:?',c) for c in row)]
    n=len(records[0]);tbl=doc.add_table(rows=0,cols=n);tbl.alignment=WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit=False
    width=17/n
    for col in tbl.columns:col.width=Cm(width)
    pr=tbl._tbl.tblPr
    borders=OxmlElement('w:tblBorders')
    for edge in ['top','left','bottom','right','insideH','insideV']:
        item=OxmlElement('w:'+edge);item.set(qn('w:val'),'single');item.set(qn('w:sz'),'4');item.set(qn('w:color'),'D9D9D9');borders.append(item)
    pr.append(borders)
    margins=OxmlElement('w:tblCellMar')
    for edge in ['top','bottom','left','right']:
        item=OxmlElement('w:'+edge);item.set(qn('w:w'),'75');item.set(qn('w:type'),'dxa');margins.append(item)
    pr.append(margins)
    for i,values in enumerate(records):
        row=tbl.add_row();rpr=row._tr.get_or_add_trPr()
        if i==0:rpr.append(OxmlElement('w:tblHeader'))
        rpr.append(OxmlElement('w:cantSplit'))
        for j,value in enumerate(values):
            cell=row.cells[j];cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            cell.width=Cm(width)
            if i==0:
                shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'D9E2F3');cell._tc.get_or_add_tcPr().append(shade)
            p=cell.paragraphs[0];p.alignment=WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.keep_with_next=(i==0)
            p.paragraph_format.space_after=Pt(2);p.paragraph_format.space_before=Pt(2);p.paragraph_format.line_spacing=1.12
            format_run(p.add_run(value),9 if n>=8 else 9.5,i==0)
    doc.add_paragraph().paragraph_format.space_after=Pt(1)

def main():
    text=(W/'联合扰动实验分析报告.md').read_text(encoding='utf8').splitlines()
    doc=Document();sec=doc.sections[0]
    sec.page_width=Cm(21);sec.page_height=Cm(29.7)
    sec.left_margin=sec.right_margin=Cm(2);sec.top_margin=Cm(2);sec.bottom_margin=Cm(1.8)
    for name in ['Normal','Title','Heading 1','Heading 2']:
        style=doc.styles[name];style.font.name='Times New Roman';style.font.color.rgb=RGBColor(0,0,0)
        style._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'黑体' if name!='Normal' else '宋体')
    # The bundled default template may attach a blue paragraph border to Title.
    # Keep typography and whitespace only; table borders are unaffected.
    for node in list(doc.styles.element.xpath('.//w:pBdr')):
        node.getparent().remove(node)
    doc.styles['Normal'].font.size=Pt(11)
    doc.styles['Normal'].paragraph_format.line_spacing=1.3
    doc.styles['Normal'].paragraph_format.space_after=Pt(6)
    doc.styles['Title'].font.size=Pt(20)
    doc.styles['Heading 1'].font.size=Pt(14)
    doc.styles['Heading 1'].paragraph_format.space_before=Pt(12)
    doc.styles['Heading 1'].paragraph_format.space_after=Pt(7)
    i=0
    while i<len(text):
        line=text[i].strip()
        if line.startswith('|'):
            block=[]
            while i<len(text) and text[i].strip().startswith('|'):block.append(text[i]);i+=1
            table(doc,block);continue
        if line.startswith('# '):doc.add_paragraph(line[2:],style='Title')
        elif line.startswith('## '):doc.add_heading(line[3:].replace('／',' '),level=1)
        elif line:doc.add_paragraph(line)
        i+=1
    doc.core_properties.title='常态联合扰动下的矿用运输调度实验分析'
    doc.core_properties.subject='两工况五策略与三组高负荷资源配置的独立配对比较'
    doc.core_properties.author=''
    for node in list(doc.element.xpath('.//w:pBdr')):
        node.getparent().remove(node)
    output=W/'delivery';output.mkdir(exist_ok=True)
    path=output/'常态联合扰动调度实验分析报告.docx';doc.save(path)
    print(path)

if __name__=='__main__':main()
