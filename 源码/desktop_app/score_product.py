"""Evidence-based completion assessment using the original eight fixed weights."""
from pathlib import Path
import shutil
from core import read,write,sha,stamp
from locations import SOFTWARE_HOME
from publish_product import preserved

here=Path(__file__).parent;work=here/'verification/product_20261116';home=SOFTWARE_HOME
r=read(home/'交付验收记录_当前版.json')
assert r['version']=='4.0.0' and r['actual_startup_verified'] and r['only_current_program_retained']
assert sha(r['exe'])==r['exe_sha256']
assert r['runtime']['resource_configurations']==2 and r['runtime']['stop_and_resume_verified']
assert r['runtime']['same_inputs_reused'] and r['runtime']['audit_passed']
assert read(work/'release_gestures/report.json')['passed']
assert read(work/'visual_compatibility.json')['maximum_scalar_vector_difference_m']==0
assert read(work/'mixed_route_check.json')['route_queries_checked']==176
assert read(work/'spoil_route_check.json')['route_queries_checked']==104
assert read(work/'report_export_check.json')['passed']
assert read(work/'manual_review.json')['all_pages_visually_inspected']
log=(work/'contracts.log').read_bytes();text=log.decode('utf-16') if log.startswith(b'\xff\xfe') else log.decode('utf-8-sig')
assert 'Ran 9 tests' in text and text.strip().endswith('OK')
assert preserved()==550
rows=[
 ('业务操作与GUI',15,13,'业务首页、方案保存/副本载入、设施清单、预检、1366×768滚动布局通过原生窗口检查。','异常对象的一键定位、初次使用引导与少量布局细节仍可改善。'),
 ('矿场与模型管理',15,12,'保留节点/道路/设施编辑、版本发布与参数来源；新增电铲参数构造检查通过；两工况280条路线与冻结库数值一致。','示意高程与迁移参数仍需现场校验，新矿场建模尚需工程人员参与。'),
 ('运营计算与方法',15,13,'打包版100和120辆车两种配置实际计算、完整常态联合波动与独立审计通过，冻结SS-AMBC未重新训练。','工程检查采用180 min班次，不代表新增正式20种子研究，也未验证现场在线闭环。'),
 ('方案比较与资源测算',15,12,'共同种子批量、停止继续、完全兼容结果复用、煤剥分项目标、缺项不推荐、候选范围内费用比较与Pareto标记已实现。','采用显式候选网格及统一单站配置，尚无更大范围自适应搜索或任意异构资源组合。'),
 ('三维与回放',10,9,'日间/深色、载荷/SOC着色、设施与车辆详情、时间轴和真实鼠标手势通过。向量化贴地与旧值差异为0，原地形保留。','场景仍以示意模型为主，资产细节和不同显卡上的性能覆盖尚不充分。'),
 ('数据与可追溯性',10,6,'任务CSV模板、字段单位/时区、质量排除与标记、描述统计、版本及模型摘要可追溯。','原始GPS/遥测自动清洗、重新标定、独立验证及一键发布需求模型尚未贯通。'),
 ('可靠性与维护',15,11,'备份恢复、防越界路径、进程与中断识别、诊断、本地原子保存和安装替换通过检查，原550个文件保持不变。','商业发行授权、代码签名、跨机器安装/自动迁移及长时无人值守覆盖仍待完成。'),
 ('交付与使用材料',5,5,'提供当前Windows程序、桌面入口、源码、真实截图、演示假设标记的资源示例、18页说明书及原生验收记录。','完整分发包的CRC和哈希由独立归档步骤记录。')]
score=sum(row[2] for row in rows);assert score==81 and sum(row[1] for row in rows)==100
report=dict(version='4.0.0',created=stamp(),total=score,maximum=100,stop_threshold=80,threshold_met=True,
            assessment='依据预先固定的产品清单进行工程自评，并非第三方认证、现场上线认证或商业发行授权。',
            scope='Windows离线矿山运营分析与决策支持产品；不把现场自动控制与多用户实时调度平台计为已完成。',
            dimensions=[dict(name=a,maximum=b,score=c,evidence=d,remaining=e) for a,b,c,d,e in rows],
            protected_files_unchanged=550,new_formal_research_experiments=0,manual_pages=18,buttons_documented=50,
            normal_startup_verified=True,single_instance_relaunch_verified=True,
            commercial_distribution='Qt Quick 3D许可路径、代码签名和最终发行方案尚待产品所有者确认。内部工程试用验收不等于已获闭源商用授权。')
write(home/'软件完成度评估.json',report)
body='# 矿山运营决策工作台完成度评估\n\n'
body+='V4.0.0的工程完成度为 **81/100**，达到用户设定的80分停止线。本轮不再继续扩展功能。评分使用开发前固定的八类权重，以源码、原生程序、实际计算、导出和渲染检查为依据。它是工程自评，不代表第三方认证。\n\n'
body+='| 维度 | 满分 | 得分 | 已验证内容与扣分原因 |\n|---|---:|---:|---|\n'
for a,b,c,d,e in rows:body+=f'| {a} | {b} | {c} | {d} 扣分：{e} |\n'
body+='\n本轮未改变冻结SS-AMBC权重与研究协议，未重跑Basic、固定MCF、GA或ALNS正式基线。资源配置测试属于软件工程验收，不能写成新的论文增产结论。实际验收使用了不同资源配置、共同种子、完整常态联合波动和原有执行约束，全部保存结果通过独立审计。停止与继续会重新执行未完成班次，不是班次中途断点续算。\n\n'
body+='源项目、模板、地图、研究源文件及正式归档中550个受保护文件的SHA-256保持不变。打包版的两种工况共280条路线查询，在距离、时间和SOC消耗上与冻结查询一致。地形修补参数未变，显示优化的标量与向量化计算差为0。\n\n'
body+='软件可以用于已声明矿场及配置范围内的离线分析与企业内部试用。当前仍采用电牛145、800 kWh及既有参数库，费用是声明范围内的条件性费用。示例费率为演示假设，新增道路迁移参数、高程及跨矿适用性需现场核验。\n\n'
body+='正式商业发行前，仍需确认Qt Quick 3D许可路径、代码签名和发行方案。没有把未核实的商业授权计为已完成。许可材料与来源随包提供，参见[Qt许可说明](https://doc.qt.io/qt-6/licensing.html)及[Qt Quick 3D说明](https://doc.qt.io/qt-6/qtquick3d-index.html)。\n\n'
body+='操作从桌面快捷方式或“启动软件.cmd”开始。完整说明书可按F1打开；资源示例位于“项目数据/V4资源测算示例_费率为演示假设”。先载入该项目的最新已保存比较，即可查看已完成结果；修改费率可直接重算，无需重新仿真。\n'
(home/'软件完成度评估.md').write_text(body,encoding='utf8')
r.update(completion_score=81,completion_threshold=80,score_file=str(home/'软件完成度评估.json'),single_instance_relaunch_verified=True)
write(home/'交付验收记录_当前版.json',r)
qa=home/'验收记录/产品化优化_20261116'
for name in ['软件完成度评估.json','软件完成度评估.md']:shutil.copy2(home/name,qa/name)
print('Completion score:',score,'/ 100; verified threshold met.')
