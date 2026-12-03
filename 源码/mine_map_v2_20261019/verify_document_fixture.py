"""Layout fixture for new native equations and expanded-map tables."""
from pathlib import Path
from docx import Document
from docx.oxml.ns import qn
from sync_thesis import SOURCE,heading,body,equation,table,figure,W
def main():
    d=Document(SOURCE)
    for x in list(d.element.body):
        if x.tag!=qn('w:sectPr'):d.element.body.remove(x)
    heading(d,'扩展模型排版核验',1)
    p=body(d,'核验新迁移公式、卸载服务公式和参数表的可编辑公式与对应LaTeX。')
    end=d.add_paragraph()._p
    equation(d,'4-4',r'r_j=\frac{\delta_j^{old}}{L_j^{old}/1000},\quad\theta_j=\frac{\tau_j^{old}}{L_j^{old}/1000}',end)
    equation(d,'4-12',r'f_{ij}^{L}=s_{ij}^{L}+p_j,\quad f_{ij}^{T}=\max(f_{ij}^{L}+\tau_{j,d_{ij}}^{l},A_{d_{ij}}^{D})+p_{d_{ij}}^{D}',end)
    table(d,'4-2','参数来源长度占比',[['来源','长度/km','占比/%','说明'],['对应迁移','7.20','6.50','冻结旧参数'],['条件性迁移','5.60','5.06','坡度或几何条件保留说明'],['相似工况外推','97.91','88.43','同载荷及坡度类别的旧参照']])
    figure(d,'4-1','扩展矿区道路与设施',W/'figures/expanded_mine.png')
    target=W/'qa_fixture/layout_fixture.docx';target.parent.mkdir(exist_ok=True);d.save(target);print(target)
if __name__=='__main__':main()
