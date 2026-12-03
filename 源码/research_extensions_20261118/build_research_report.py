"""Create a separate research report. Does not open or change the thesis."""
from pathlib import Path
from copy import deepcopy
import re,json
from docx import Document
from docx.shared import Inches,Pt,RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image
P=Path(__file__).resolve().parent
doc=Document();sec=doc.sections[0];sec.page_width=Inches(8.5);sec.page_height=Inches(11);sec.top_margin=sec.bottom_margin=Inches(.8);sec.left_margin=sec.right_margin=Inches(.85)
def font(style,west='Times New Roman',east='宋体',size=11.5,bold=False):
 s=doc.styles[style];s.font.name=west;s.font.size=Pt(size);s.font.bold=bold;s.font.color.rgb=RGBColor(0,0,0);rp=s.element.get_or_add_rPr();rf=rp.find(qn('w:rFonts'))
 if rf is None:rf=OxmlElement('w:rFonts');rp.insert(0,rf)
 rf.set(qn('w:ascii'),west);rf.set(qn('w:hAnsi'),west);rf.set(qn('w:eastAsia'),east)
font('Normal');font('Title',east='黑体',size=21,bold=True);font('Subtitle',size=11);font('Heading 1',east='黑体',size=15,bold=True);font('Heading 2',east='黑体',size=12.5,bold=True);font('Caption',size=10)
for st in ['Title','Subtitle','Normal']:
 for border in list(doc.styles[st].element.findall('.//'+qn('w:pBdr'))):border.getparent().remove(border)
normal=doc.styles['Normal'].paragraph_format;normal.line_spacing=1.28;normal.space_after=Pt(5);normal.first_line_indent=Pt(23);normal.widow_control=True
for st in ['Heading 1','Heading 2']:
 f=doc.styles[st].paragraph_format;f.space_before=Pt(12);f.space_after=Pt(7);f.keep_with_next=True;f.first_line_indent=Pt(0)
for st in ['Title','Subtitle','Caption']:doc.styles[st].paragraph_format.first_line_indent=Pt(0)
footer=sec.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
r=footer.add_run();field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');rr=OxmlElement('w:r');tt=OxmlElement('w:t');tt.text='1';rr.append(tt);field.append(rr);r._r.addnext(field)
header=sec.header.paragraphs[0];header.add_run('工况聚类与载荷交通联动研究报告').font.size=Pt(9);header.alignment=WD_ALIGN_PARAGRAPH.RIGHT
bookmark_id=0
def bookmark(par,name,text):
 global bookmark_id
 bookmark_id+=1;a=OxmlElement('w:bookmarkStart');a.set(qn('w:id'),str(bookmark_id));a.set(qn('w:name'),name);par._p.append(a);par.add_run(text);b=OxmlElement('w:bookmarkEnd');b.set(qn('w:id'),str(bookmark_id));par._p.append(b)
def ref(par,name,display,sup=False):
 f=OxmlElement('w:fldSimple');f.set(qn('w:instr'),f'REF {name} \\h \\* MERGEFORMAT');r=OxmlElement('w:r');rp=OxmlElement('w:rPr')
 if sup:
  # A bookmark hyperlink retains superscript across Word and LO field refresh.
  # Figure references remain actual REF fields for automatic caption updates.
  h=OxmlElement('w:hyperlink');h.set(qn('w:anchor'),name);v=OxmlElement('w:vertAlign');v.set(qn('w:val'),'superscript');rp.append(v);sz=OxmlElement('w:sz');sz.set(qn('w:val'),'18');rp.append(sz);pos=OxmlElement('w:position');pos.set(qn('w:val'),'3');rp.append(pos);r.append(rp);t=OxmlElement('w:t');t.text=display;r.append(t);h.append(r);par._p.append(h);return
 r.append(rp);t=OxmlElement('w:t');t.text=display;r.append(t);f.append(r);par._p.append(f)
def body(text):
 p=doc.add_paragraph()
 for part in re.split(r'(图[1-8])',text):
  if re.fullmatch(r'图[1-8]',part):ref(p,'fig'+part[1:],part)
  else:p.add_run(part)
 ids=[]
 if 'FORWARD v2提供' in text:ids=[1,2,3]
 elif 'Nobahar等' in text:ids=[4,6]
 elif '官网列出的电牛145' in text:ids=[8]
 elif '同为505/95R29' in text:ids=[9,10]
 elif 'TKPH相关文献' in text:ids=[7]
 elif '参考Mining Technology' in text:ids=[4,5]
 for i in ids:ref(p,'ref'+str(i),f'[{i}]',True)
 return p
table_count=0
table_names=[('研究内容与本轮工作','Research scope and completed work'),('公开数据的适用范围','Applicability of public datasets'),('分物料有效装载水平','Effective payload levels by material'),('整矿探索运行结果','Integrated mine exploration results')]
def table(block):
 global table_count
 table_count+=1;rows=[[c.strip() for c in x.strip().strip('|').split('|')] for x in block.splitlines() if not re.fullmatch(r'[\s|:\-]+',x)];cn,en=table_names[table_count-1]
 p=doc.add_paragraph(style='Caption');p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.keep_with_next=True;bookmark(p,'table'+str(table_count),f'表{table_count}');p.add_run(' '+cn)
 p=doc.add_paragraph(f'Table {table_count} {en}',style='Caption');p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.keep_with_next=True
 t=doc.add_table(rows=len(rows),cols=len(rows[0]));t.autofit=False
 widths=([1.4,2.6,2.7] if len(rows[0])==3 else [1.25,.55,.95,.95,.95,1.15,.65])
 for i,row in enumerate(rows):
  for j,value in enumerate(row):
   cell=t.cell(i,j);cell.width=Inches(widths[j]);p=cell.paragraphs[0];p.paragraph_format.first_line_indent=Pt(0);p.paragraph_format.line_spacing=1.12;p.paragraph_format.space_after=Pt(2);p.paragraph_format.space_before=Pt(2)
   if table_count<4 and i<len(rows)-1:p.paragraph_format.keep_with_next=True
   if len(rows[0])==7 or i==0 or table_count==3:p.alignment=WD_ALIGN_PARAGRAPH.CENTER
   r=p.add_run(value);r.font.size=Pt(9.5);r.bold=i==0
   tcpr=cell._tc.get_or_add_tcPr();b=OxmlElement('w:tcBorders')
   for side in ['top','left','bottom','right']:
    v=OxmlElement('w:'+side);v.set(qn('w:val'),'single' if (i==0 and side in ['top','bottom']) or (i==len(rows)-1 and side=='bottom') else 'nil');v.set(qn('w:sz'),'10' if side in ['top','bottom'] else '0');v.set(qn('w:color'),'000000');b.append(v)
   tcpr.append(b)
   mar=OxmlElement('w:tcMar')
   for side in ['top','bottom','left','right']:
    v=OxmlElement('w:'+side);v.set(qn('w:w'),'45' if side in ['top','bottom'] else '85');v.set(qn('w:type'),'dxa');mar.append(v)
   tcpr.append(mar)
  if i==0:
   trpr=t.rows[i]._tr.get_or_add_trPr();repeat=OxmlElement('w:tblHeader');trpr.append(repeat)
  pr=t.rows[i]._tr.get_or_add_trPr();pr.append(OxmlElement('w:cantSplit'))
 doc.add_paragraph().paragraph_format.space_after=Pt(2)
def figure(filename,cn,en):
 file=P/filename
 if not file.exists():raise FileNotFoundError(file)
 w,h=Image.open(file).size;width=min(6.7,4.9*w/h)
 p=doc.add_paragraph();p.paragraph_format.first_line_indent=Pt(0);p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.keep_with_next=True;p.add_run().add_picture(str(file),width=Inches(width))
 p=doc.add_paragraph(style='Caption');p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.keep_with_next=True;num=re.match(r'图(\d+)',cn)[1];bookmark(p,'fig'+num,'图'+num);p.add_run(cn[len(num)+1:])
 p=doc.add_paragraph(en,style='Caption');p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.space_after=Pt(9)
def mr(s):
 r=OxmlElement('m:r');t=OxmlElement('m:t');t.text=s;r.append(t);return r
def seq(*items):
 a=OxmlElement('m:e')
 for x in items:a.append(mr(x) if isinstance(x,str) else x)
 return a
def sub(a,b):
 x=OxmlElement('m:sSub');x.append(seq(a));s=OxmlElement('m:sub');s.append(mr(b));x.append(s);return x
def power(a,b):
 x=OxmlElement('m:sSup');x.append(seq(a) if isinstance(a,str) else a);s=OxmlElement('m:sup');s.append(mr(b));x.append(s);return x
def fraction(a,b):
 x=OxmlElement('m:f');num=OxmlElement('m:num');den=OxmlElement('m:den');num.append(mr(a));den.append(mr(b));x.append(num);x.append(den);return x
def fence(a):
 x=OxmlElement('m:d');pr=OxmlElement('m:dPr');beg=OxmlElement('m:begChr');beg.set(qn('m:val'),'(');end=OxmlElement('m:endChr');end.set(qn('m:val'),')');pr.append(beg);pr.append(end);x.append(pr);x.append(seq(a));return x
def eq(kind):
 p=doc.add_paragraph();p.paragraph_format.first_line_indent=Pt(0);p.alignment=WD_ALIGN_PARAGRAPH.CENTER;o=OxmlElement('m:oMathPara');m=OxmlElement('m:oMath')
 if kind=='wear':items=[sub('C','wear'),' = d ',sub('c','0'),' ',power(seq(fence(fraction('58+q','145'))),'p'),' [1+β ',power(seq('max(',fraction('v','20'),'−1, 0)'),'2'),']']
 else:items=[sub('P','fail'),' = 1−exp(−λH),   ',sub('C','risk'),' = ',sub('P','fail'),'(',sub('C','repair'),'+',sub('c','h'),' ',sub('T','repair'),')']
 for x in items:m.append(mr(x) if isinstance(x,str) else x)
 o.append(m);p._p.append(o);p.paragraph_format.space_after=Pt(8)
text=(P/'完整研究报告_20261118.md').read_text(encoding='utf8');blocks=re.split(r'\n\s*\n',text)
for block in blocks:
 if block.startswith('# '):p=doc.add_paragraph(block[2:],style='Title')
 elif block.startswith('## '):doc.add_paragraph(block[3:],style='Heading 1')
 elif block.startswith('|'):table(block)
 elif block.startswith('[[FIG '):figure(*block[6:-2].split('|'))
 elif block.startswith('[[EQ '):eq(block[5:-2])
 elif re.match(r'^\[\d+\]',block):
  n=re.match(r'^\[(\d+)\]',block)[1];p=doc.add_paragraph();p.paragraph_format.first_line_indent=Pt(-18);p.paragraph_format.left_indent=Pt(18);bookmark(p,'ref'+n,f'[{n}]');p.add_run(block[len(n)+2:])
 elif block.startswith('研究报告 '):p=doc.add_paragraph(block,style='Subtitle')
 else:body(block)
settings=doc.settings.element;upd=OxmlElement('w:updateFields');upd.set(qn('w:val'),'true');settings.append(upd)
doc.core_properties.title='矿用电动载运装备工况聚类与载荷交通联动研究';doc.core_properties.subject='独立研究报告';doc.core_properties.author='';doc.core_properties.keywords='工况聚类 载荷费用 中观交通 探索性仿真'
file=P/'研究扩展综合分析报告_20261118.docx';doc.save(file)
print(json.dumps({'docx':str(file),'tables':len(doc.tables),'figures':len(doc.inline_shapes),'native_equations':len(doc.element.findall('.//'+qn('m:oMath')))},ensure_ascii=False))
