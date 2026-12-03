"""Read-only source inventory and chapter reuse contract; no originals modified."""
from pathlib import Path
import hashlib,json
from docx import Document

W=Path(__file__).resolve().parent
ROOT=Path(r'D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文')
names=['面向纯电动矿用运输系统的电池健康评估与安全调度优化研究109.docx',
       '第二章 相关理论与总体研究框架_109修订稿.docx',
       '第五章 纯电矿用运输系统建模与健康感知能量约束_109修订稿.docx',
       '第六章 安全防护自适应微批调度及系统验证_重构稿.docx',
       '检查节点/中期检查报告最终版.docx']
reuse=[];sources={}
for name in names:
    path=ROOT/name
    sources[str(path)]={'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    d=Document(path)
    if name.startswith(('第五章','第六章','第二章')):
        for i,p in enumerate(d.paragraphs):
            if p.style.name.startswith('Heading'):
                if name.startswith('第五章'):
                    action='删除健康接口，其他内容局部修改并迁移至第四章' if '健康' in p.text or '偏差' in p.text else '优先保留并迁移至第四章'
                elif name.startswith('第六章'):
                    action='删除' if '健康' in p.text or '偏差传播' in p.text else '优先保留并迁移至第五章'
                else:
                    action='删除健康理论' if any(k in p.text for k in ['健康','寿命','时序','对比','单调','随机轨迹']) else '适用内容保留'
                reuse.append({'source':str(path),'paragraph_index':i,'heading':p.text,'action':action})
repo=Path(__file__).resolve().parents[1]
for rel in ['real_mine_reconstruction/src/simulator.py','real_mine_reconstruction/src/centralized_dispatcher.py',
            'real_mine_reconstruction/src/real_route_network.py','real_mine_reconstruction/outputs/complete_energy_model_table.json',
            'real_mine_reconstruction/outputs/task_type_inference.json']:
    path=repo/rel;sources[str(path)]={'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
(W/'sources.json').write_text(json.dumps(sources,ensure_ascii=False,indent=2),encoding='utf8')
(W/'reuse_manifest.json').write_text(json.dumps(reuse,ensure_ascii=False,indent=2),encoding='utf8')
(W/'artifact.md').write_text('''# 文档重构约定

保留源稿，交付新题目七章整本。以109整本样式及最新第二、五、六章为权威。源文件SHA见sources.json；复用定位见reuse_manifest.json。

源样式A4，左右2.50119cm、上3.50132cm、下4.00050cm。正文宋体/TNR12pt、20pt行距、首行24pt；Heading1/2/3分别16/14/12pt。图表风格沿用原稿，数学使用原生OMML并附LaTeX。标题、正文、图表、公式、目录及各章页眉须统一新题目与编号。

原第五、六章已有逐页渲染的独立稿沿用其保留内容与图表模式。新正文、图表与迁移的编号都属于允许修改槽；源文件和原实验属于保留项。最终新文件全文渲染，逐页检查，REF目标完整。只交付最终论文与软件交付包，QA中间产物不作最终文件。

不写审稿答复式语句；不预置实验改善结论；主线退出SOH/RUL和第一篇小论文数据。保留矿山调度成熟段落，仅按接口、章节号和业务目标作必要调整。
''',encoding='utf8')
print(json.dumps({'sources':len(sources),'reuse_sections':len(reuse),'originals_unchanged':True},ensure_ascii=False))
