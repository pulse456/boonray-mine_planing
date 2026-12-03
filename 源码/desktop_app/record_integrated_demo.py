"""Record the complete workbench workflow and the road-condition display."""
import argparse
import asyncio
from pathlib import Path
from shutil import copy2
import subprocess
import tempfile
from time import monotonic

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QLabel, QMessageBox

from core import read, sha, write
from finish_workbench_rerun import verify_paper_archive
from locations import APP_VERSION, PROJECTS_HOME, SOFTWARE_HOME
from record_walkthrough import BODY, FFMPEG, FPS, WIDTH, Recorder
from record_workbench_rerun import mux, stage_project, synthesize, write_transcript
from rerun_catalog import ARCHIVE, MAIN_PROJECT
from ui import MainWindow, NewProjectDialog


MOVIES = SOFTWARE_HOME/'操作示例_100车'
NAME = f'矿山运营决策工作台_V{APP_VERSION}_完整演示_实车工况校准_AI配音'
HISTORIC = PROJECTS_HOME/'多日实车对照示例_V5'
CSV_SAMPLE = PROJECTS_HOME/'煤剥混合_100车示例_20261130_181510'/'reports/合成任务示例.csv'
OLD_SPEED_SCREEN = SOFTWARE_HOME/'实际截图/V5.4.0/旧版_S00208.png'


PARTS = [
    ('01  运营工作流总览','从新建项目、配置和运行，到三维回放与资源方案对比',
     '这次从新建煤剥混合项目开始。我们先导入任务，调整道路和设施，再看新版的五类工况，以及实车数据如何校准车速和净电量。接着配置百车方案，查看班次费用和三维回放。最后进入资源方案对比矩阵，按运量目标和审计结果筛选，再查看具体班次的执行过程。'),
    ('02  新建煤剥混合项目','新建项目 → 选择 D 盘保存目录 → 煤剥混合',
     '在左上角选择新建项目，填写独立项目名称，指定 D 盘保存目录，再选煤剥混合模板。创建后，左侧会出现运营总览、道路与设施、方案和结果等入口。项目目录里有项目描述文件和模型版本。以后需要接续工作，只需在打开项目窗口选择对应的项目描述文件。'),
    ('03  导入任务样例','历史数据 → 导入任务 CSV → 查看数据检查',
     '进入历史数据页，可以先下载模板了解任务记录格式。这里直接导入一份已经准备好的样例，字段包含车辆、起点、终点、起止时间、里程和荷电状态。导入后核对有效任务、异常原因和路线分组。这个页面用于整理原始数据，后面会单独选择运营方案和它所使用的矿场版本。'),
    ('04  从当前版本建立地图草稿','道路与设施编辑 → 从当前版本新建草稿',
     '打开道路与设施编辑，从当前模型建立草稿。上方明确显示正在编辑的版本。道路连接按节点编号确定，设施有各自的编号和接入道路。我们先在一条已有道路附近建立示例节点，再接出一条支路。修改集中在这个独立示例中，便于之后核对发布前后的差异。'),
    ('05  新增节点与道路','用既有道路作为参照，设置接入节点与通行方向',
     '在节点页填写新的唯一编号和坐标。然后进入道路页，选既有节点作为起点，新节点作为终点，填写新的道路编号并设为双向。参照道路为新支路提供工况参数的来源。道路建好后，可以检查方向、连接关系和切片，后面新增的装载点就从这条道路接入。'),
    ('06  设置道路通行条件','有效宽度、会车限速、受限区间',
     '选中新增支路，打开道路通行属性。本例选会车限速，填写十八米有效宽度、每小时十二公里的会车限速，并限定到这条路的一段。应用后看右侧的道路属性。普通道路、会车限速和单向受限路段在配置上有各自的意义，录入时应对应现场实际条件。'),
    ('07  新增采煤装载点','选择采煤电铲类型，位置对齐到支路后添加',
     '在设施页面填写新采煤点的编号、名称和设施类型。接入道路选刚才的支路，接入比例设为零点八，相当于从起点向终点走百分之八十。点位置对齐接入点，再保存设施。回到地图，可以查看它和周边道路的关系。装载点接入以后，后续可以被选进生产方案。'),
    ('08  调整其他生产设施','删除示例剥离点，并调整一座换电站的接入位置',
     '接下来做两类常见调整。先选定一台剥离电铲，核对名称后删除。若需要恢复，可用撤销与重做。在同一个草稿里，选中一座既有换电站，保留站点编号，将接入位置沿原道路调整，再对齐坐标并应用。这样能把设施位置调整同原来的道路连接关系一起保存。'),
    ('09  检查和发布矿场版本','先检查连通性与参数迁移，再填写说明并发布',
     '草稿编辑完以后先保存，再检查连通性和参数迁移。检查表会列出设施是否可达，以及哪些道路沿用了已有参数。确认通过后，填写这次变更的说明，再发布新的矿场版本。发布对后续方案有效。早先保存的班次仍然使用它运行时绑定的模型，查归档时可以看到版本号。'),
    ('10  查询线路与车辆工况','查询重载路线 · 查看 DN145 与坡度、载荷条件',
     '在矿场与路线页面选起点、终点和载荷。这里从示例采煤点查询到原煤受料点的重载线路，地图高亮路径，右侧列出距离、预计行驶时间和电量需求。再打开车辆与工况，可根据道路方向和货物选择查看估计值。查询用途是确认路线与工况，为方案配置提供参考。'),
    ('11  打开已有百车运营项目','打开项目 → 载入煤剥混合百车归档',
     '刚才的编辑操作是在独立项目里完成的。现在打开已经保存的百车运营项目。接着看这个矿场的道路工况和实车校准，再用已保存的班次查看生产、费用和三维回放。每个班次都会保留执行时使用的矿场版本和车辆配置。'),
    ('12  切换五类道路工况','下坡 · 缓坡与近水平 · 近水平较快 · 一般上坡 · 较陡上坡',
     '在车辆与工况页，按顺序切换五个工况。第一类是下坡，第二类是缓坡和普通近水平路。第三类是近水平较快道路，坡度在正负百分之二以内，并且有同路同向的实车速度支持。第四类是一般上坡，第五类是较陡上坡。每次切换，都会同时更新代表道路、车速和净电量。'),
    ('13  S00208 空载车速校准前后','同一路段 AB 方向 · 空载估算 19.88 → 30.02 km/h',
     '先看同一路段的旧版画面。左边的方点接近每小时三十公里，旧曲线的空载端约为十九点九公里。切回新版，同一行驶方向，两天六段空载实车记录的结果都接近三十公里。用这些记录更新空载速度后，两端速度接近，原来随载重上升的曲线也基本放平了。'),
    ('14  S00172 空载净电量复核','同一通过区间 · 19 段、4 天 · 保留原 SOC 修正权重',
     '再看另一条路的反向，右边是净电量。我们把空载记录对齐到道路中间的同一段，找到四天共十九段。各天样本数量差得多，电量换算结果也有明显波动，所以沿用原来的修正权重。曲线空载端仍约为每公里十点三度。十八度左右的观测点继续画在图上，方便查看这个差距。'),
    ('12  选路并叠加实车轨迹','左侧路段地图 · 中间估算车速 · 右侧净电量',
     '进入车辆与工况，从轨迹复核道路中选择第二条路。左边是所选路段，蓝线表示从 A 到 B，粉线表示反向的实车轨迹。两组轨迹沿同一条路的两侧通过。可以只显示一个方向，也可以恢复双向叠加。地图旁边一直保留两张曲线，分别是估算车速和净电量。'),
    ('13  调整载重，读取两张曲线','更改有效载重比例 · 同时查看车速和电量',
     '两张图的横轴都是载重。把有效载重比例从百分之五十提高到百分之七十五，两个圆点和下方表格会一起更新。切换地图叠加只改变左侧显示。要查看反向估算，请切换代表道路的行驶方向。第二条路沿用地图的模拟坡度，图上的线反映这一工况下的模型估算。'),
    ('14  区分共同区间和校正范围','橙色标出共同区间 · 绿色标出实际校正',
     '接着选一条通过局部复核的道路。橙色标出共同区间，绿色标出实际应用校正的范围。这条路采用十二到九十七米的局部校正，其余区间沿用地图坡度。车速和净电量依照选中方向计算。核对完这些条件，回到运营方案继续配置车队和服务资源。'),
    ('12  配置运营方案','100 车 · 10 铲 · 5 站 · 每站 5 块 · 21 小时',
     '运营方案设为一百辆矿车、十台电铲、五座换电站，每站五个周转名额，班次为二十一小时。核对车辆载重口径，再检查电铲和站点数量。需要明确启用资源时，可以在这里选具体设施。相同的班次时长、模型版本和场景种子有助于对照不同资源方案。'),
    ('13  保存方案并核对运行入口','另存方案 → 运行前检查 → 运行 SS-AMBC',
     '填入方案名称并另存，再用运行前检查确认资源、设施连通性和配置完整性。日常运行的入口在工具栏顶部的运行按钮。本片直接打开同配置下已完成的班次，从审核后的结果继续。可以在结果列表核对车辆数量、班次时长与总运量，再点选对应的记录。'),
    ('14  查看生产结果和审计记录','核对总运量、煤剥分项、SOC、等待与返场',
     '结果页先看总运量，再分开读取采煤量和剥离量。还可以看到换电次数、最低到站荷电状态、空驶距离和不同活动的等待。结果上方显示保存的审计状态和矿场版本。如果以后要重新核查，可从这里发起独立审计。本片沿用原记录里的审计结果。'),
    ('15  进入三维回放','按实际班次时间播放、定位车辆或电铲',
     '执行回放页与结果列表选中的班次关联。先用时间轴跳到一个正在生产的时刻，再按播放观察车辆运行。点车辆列表中的编号，镜头跟随该车，右侧显示它的位置、任务和荷电状态。用设备定位可以查看具体电铲或换电站。三维适合看设备细节，二维适合看全场道路。'),
    ('16  从等待事件定位拥堵','等待事件 → 瓶颈统计 → 定位到车与时刻',
     '在等待事件列表中，按种类、车辆和位置筛查。选择一条记录，会定位到相应时刻和车辆。瓶颈统计则把全班次累计车时拆成行驶、装载、卸载、排队和换电。选中排队可以看到逐车区间。这个入口能帮助解释两组资源投入接近但等待构成不同的结果。'),
    ('17  按现有结果重算费用','核对示例费率与三个目标，再读取班次总费用和单位费用',
     '在费用栏检查电价、车辆和电铲工时费、站点与周转名额费、换电服务费和里程维护费。统一填写总运量十七万四千吨、采煤七万八千三百吨、剥离九万五千七百吨。重算费用从当前班次读取运量、电量、里程和换电数据，再按填入的费率计算。'),
    ('18  导出报告并查看实车对照','导出报告 · 打开多日实车样例 · 查看标定核查',
     '从工具栏导出报告，选择保存目录后，可以获得一份便于查阅的报告和结构化数据。若要用实车历史数据核对路线和换电，可打开配套的多日实车对照项目，载入多车多时段样例。多日标定核查把这些记录按方向、载荷与时段整理，帮助找到值得进一步检查的位置。'),
    ('19  打开本轮重跑矩阵','资源方案测算 → 归档对比矩阵 → 工作台重跑',
     '回到百车项目，从资源方案测算进入归档对比矩阵。第一项是这次的工作台重跑，按百车、资源扩容、交通和设施停运等分组。顶端有三个默认运量目标，每个方案格汇总该组班均运量、单位费用、达标和审计次数。先选一致的工况和班次，再看组内对照。'),
    ('20  使用达标和审计筛选','仅三项达标 · 仅审计全通过',
     '勾选仅三项达标后，方案的每个班次都要同时满足三项产量目标。再勾选仅审计全通过，就能把审计也纳入筛选。若想看一个临时的更高目标，可在本窗口调整，再恢复原值。百车组在现有费率下，满足条件的方案中，每站五块电池的较低单位费用为一点五四四九。'),
    ('21  逐班查看费用','点击方案格，再看每班总费用、单位费用和分项',
     '切换到煤剥混合资源扩容，按单位费用着色。选中三百五十车、二十台电铲、十座站、每站十块的基础策略，可以看到这个方案的二十条记录，每条对应一个随机种子。逐行核对总量、煤剥量和审计。选中某一行，表下会列出该班次的费用分项。'),
    ('22  从具体班次打开回放','选定种子 → 打开本次回放 → 返回项目回放',
     '从逐班表选择一条记录，再点打开本次回放，也可以直接双击这一班。工作台按它实际运行时的矿场版本载入二维和三维场景。该页会显示方法、种子和审计状态。检查完以后，用返回项目回放退出归档视图，再换另一个方案或班次继续核对。'),
    ('23  对照故障与恢复','在项目交通算例中分别查看道路、受料点和换电站',
     '另一个入口是项目交通算例。从列表选百车故障班次，先在二维查看半幅通行和道路封闭，再到三维定位受料点与换电站。在停运期间能看到剩余时间的提示，越过恢复时刻后标记消失。查看这些班次时，要把短班次的运量和费用同二十一小时班次区分开。'),
    ('24  完成方案复核','选对工况 → 检查逐班目标与审计 → 核对费用和执行',
     '回到资源方案矩阵，确认了班次目标、审计、费用和执行过程，这次百车方案复核就结束了。日常使用时，可以先核对地图和实车记录，再决定采用哪一组资源。保存方案和报告以后，下次打开项目，就能接着查看同一版本和同一班次。'),
]
# Renumber after the vehicle display insert.
PARTS=[(f'{i+1:02d}  {title.split("  ",1)[1]}',banner,spoken)
       for i,(title,banner,spoken) in enumerate(PARTS)]


def capture(rec, timing):
    w=rec.window
    ed=w.editor
    original_submit=w.submit
    requested=[]
    errors=[]
    w.error=lambda error:errors.append(str(error))

    def submit(kind,payload):
        if kind not in {'data_import','map_check','map_publish','route'}:
            raise RuntimeError(f'演示不提交实验任务：{kind}')
        requested.append(kind)
        return original_submit(kind,payload)

    w.submit=submit
    matrix=None
    existing=rec.folder/'百车运营归档'/'project.json'
    historic=rec.folder/'多日实车对照'/'project.json'
    archived=read(existing)
    run=next(r for p in sorted(existing.parent.glob('runs/*/result.json')) if
             (r:=read(p))['operating_scenario']==archived['scenario'])
    replay_hash=run['replay_sha256']
    scratch_name='煤剥混合_完整演示'
    comparison_screen=None

    def chapter(index,actions):
        rec.caption(*PARTS[index][:2])
        seconds=timing[index]+2.5
        start=rec.frames
        for at,action in actions:
            left=start+round(seconds*at*FPS)-rec.frames
            if left>0:rec.hold(left/FPS)
            action()
            if errors:raise RuntimeError(str(errors))
        left=start+round(seconds*FPS)-rec.frames
        if left>0:rec.hold(left/FPS)

    def new_project():
        def setup(dialog):
            dialog.name.setText(scratch_name)
            dialog.folder.setText(str(rec.folder))
            dialog.case.setCurrentIndex(dialog.case.findData('mixed'))
        rec.modal(lambda:rec.click(rec.toolbutton('new')),NewProjectDialog,setup,
                  lambda d:rec.click(d.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok)),3)

    def intake():
        rec.file_dialog(lambda:rec.press('导入任务CSV'),rec.folder/'合成任务示例.csv')
        assert rec.worker()['accepted']==1

    def start_draft():
        rec.tab(4)
        rec.press('从当前版本新建草稿',ed)
        ed.forms.setCurrentIndex(0)

    road_id,node_id,coal_id='EXAMPLE_ROAD_01','EXAMPLE_NODE_01','EXAMPLE_COAL_01'
    def add_node():
        loader=next(f for f in ed.source['facilities'] if f['type']=='coal_shovel')
        donor=ed.find('roads',loader['access_road_id'])
        end_node=donor['to']
        x,y=ed.find('nodes',end_node)['xy']
        add_node.donor=donor['id']
        add_node.start=end_node
        for widget,value in ((ed.node_id,node_id),(ed.node_x,x+32),(ed.node_y,y+38)):
            rec.field(widget,value)
        rec.press('新增节点',ed)

    def add_road():
        ed.forms.setCurrentIndex(1)
        rec.combo(ed.roads,add_node.donor)
        for widget,value in ((ed.road_id,road_id),(ed.points,'[]'),(ed.z_start,''),(ed.z_end,'')):
            rec.field(widget,value)
        for widget,value in ((ed.road_from,add_node.start),(ed.road_to,node_id),(ed.direction,'both'),
                             (ed.donor,add_node.donor),(ed.traffic_mode,'ordinary')):
            rec.combo(widget,value)
        rec.press('新增道路',ed)
        assert ed.find('roads',road_id)

    def set_passing():
        rec.combo(ed.roads,road_id)
        rec.combo(ed.traffic_mode,'passing')
        for widget,value in ((ed.traffic_width,'18'),(ed.passing_speed,12),(ed.traffic_start,20),(ed.traffic_end,80)):
            rec.field(widget,value)
        rec.press('应用通行属性',ed)

    def add_coal():
        ed.forms.setCurrentIndex(2)
        loader=next(f for f in ed.source['facilities'] if f['type']=='coal_shovel')
        rec.combo(ed.facilities,loader['id'])
        rec.field(ed.fac_id,coal_id)
        rec.field(ed.fac_label,'示例采煤点 01')
        rec.combo(ed.fac_kind,'coal_shovel')
        rec.combo(ed.fac_access,road_id)
        rec.field(ed.fac_fraction,.80)
        rec.press('位置对齐接入点',ed)
        rec.press('新增设施',ed)

    def delete_spoil():
        spoil=next(f for f in reversed(ed.source['facilities']) if f['type']=='overburden_shovel')
        rec.combo(ed.facilities,spoil['id'])
        rec.press('删除设施',ed)

    def adjust_station():
        station=next(f for f in ed.source['facilities'] if f['type']=='swap_station')
        rec.combo(ed.facilities,station['id'])
        rec.field(ed.fac_fraction,station['access_fraction']+(.18 if station['access_fraction']<=.8 else -.18))
        rec.press('位置对齐接入点',ed)
        rec.press('应用修改',ed)

    def map_check():
        rec.press('保存草稿',ed)
        rec.press('检查连通性与迁移',ed)
        assert rec.worker()['passed']

    def publish_map():
        rec.field(ed.note,'完整演示：支路、采煤点、剥离点与换电站')
        rec.press('发布新版本',ed)
        assert rec.worker()['report']['passed']

    def query_route():
        rec.tab(0)
        rec.combo(w.from_id,coal_id)
        rec.combo(w.to_id,next(f['id'] for f in w.mine['facilities'] if f['type']=='coal_unload'))
        rec.combo(w.load,'loaded')
        rec.press('查询并高亮路线')
        assert rec.worker()['distance_km']>0

    def vehicle_conditions():
        rec.tab(w.product.vehicle_index)
        conditions=w.product.vehicle_conditions
        rec.reveal(conditions.material)

    def open_project(path):
        rec.file_dialog(lambda:rec.click(rec.toolbutton('open')),path)
        assert w.project.file==path

    def show_group(code):
        page=w.product.vehicle_conditions
        if w.tabs.currentIndex()!=w.product.vehicle_index:
            vehicle_conditions()
        rec.combo(page.cluster,code)
        page.verticalScrollBar().setValue(page.verticalScrollBar().maximum())
        if code=='G03':
            assert all(abs(r['grade_pct'])<=2 for r in page.groups[page.cluster.currentIndex()]['roads'])

    def select_condition_road(key):
        page=w.product.vehicle_conditions
        group,member=next((i,j) for i,g in enumerate(page.groups) for j,r in enumerate(g['roads'])
                          if r['key']==key)
        show_group(page.groups[group]['code'])
        rec.combo(page.road,member)
        assert page.chosen_road()['key']==key
        page.verticalScrollBar().setValue(page.verticalScrollBar().maximum())

    def prior_speed():
        nonlocal comparison_screen
        frame=QPixmap(str(OLD_SPEED_SCREEN))
        if frame.isNull():
            raise ValueError('缺少 V5.3.9 的 S00208 实际截图')
        comparison_screen=QLabel(w)
        comparison_screen.setStyleSheet('background:#edf2f6')
        comparison_screen.setGeometry(0,0,WIDTH,BODY)
        comparison_screen.setAlignment(Qt.AlignmentFlag.AlignCenter)
        comparison_screen.setPixmap(frame.scaled(WIDTH,BODY,Qt.AspectRatioMode.KeepAspectRatio,
                                                 Qt.TransformationMode.SmoothTransformation))
        comparison_screen.show()
        comparison_screen.raise_()
        rec.pointer=None

    def corrected_speed():
        if comparison_screen:
            comparison_screen.hide()
            page=w.product.vehicle_conditions
            select_condition_road('S00208@240 / AB')
            assert abs(page.speed.rows[0]['speed_kmh']-30.02)<.1
            rec.reveal(page.speed)

    def energy_review():
        page=w.product.vehicle_conditions
        select_condition_road('S00172@194 / BA')
        cell=page.chosen_road()['curve_observed']['empty']['soc']
        assert cell['n']==19 and cell['days']==4 and 'confirmed_window' not in cell
        assert abs(page.energy.rows[0]['kwh_km']-10.26)<.03
        rec.reveal(page.energy)

    def show_traces():
        vehicle_conditions()
        page=w.product.vehicle_conditions
        assert len(page.trace_overlay.entries)==8
        rec.combo(page.review_road,'S00179@213')
        assert page.trace_overlay.drawn_directions==('ab','ba')
        page.verticalScrollBar().setValue(page.verticalScrollBar().maximum())

    def reverse_estimate():
        page=w.product.vehicle_conditions
        i,j=next((i,j) for i,g in enumerate(page.groups) for j,r in enumerate(g['roads'])
                 if r['key']=='S00179@213 / BA')
        rec.reveal(page.road)
        page.cluster.setCurrentIndex(i)
        page.road.setCurrentIndex(j)
        assert page.chosen_road()['way']=='ba'

    def configure():
        rec.tab(1)
        rec.combo(w.preset,'ss_ambc')
        for key in ('truck_count','shovel_count','station_count','battery_packs_per_station','shift_min','seed'):
            rec.field(w.inputs[key],archived['scenario'][key])
        rec.click(rec.toolbutton('save'))
        assert all(w.project.meta['scenario'][k]==v for k,v in archived['scenario'].items())

    def save_plan():
        rec.field(w.product.plan_name,'百车运营演示')
        rec.press('另存为方案')

    def check_plan():
        rec.tab(w.product.home_index)
        rec.modal(lambda:rec.press('运行前检查'),QMessageBox,lambda d:None,
                  lambda d:rec.click(d.button(QMessageBox.StandardButton.Ok)),2.0)

    def show_result():
        rec.tab(2)
        w.run_select.setCurrentIndex(next(i for i,r in enumerate(w.rows) if r['run_id']==run['run_id']))
        assert w.result['replay_sha256']==replay_hash

    def show_replay():
        rec.tab(3)
        w.replay_views.setCurrentIndex(0)
        w.seek_replay_time(150*60)
        rec.combo(w.speed,60)
        rec.click(w.play_button)

    def follow_truck():
        if w.play_timer.isActive():rec.click(w.play_button)
        w.replay_lists.setCurrentIndex(0)
        w.locate_replay_vehicle(next(iter(w.replay_vehicle_rows)))

    def select_shovel():
        w.replay_3d.locate_device('facility','FAC_001')

    def waiting():
        w.replay_lists.setCurrentIndex(1)
        if w.wait_model.rowCount():w.jump_to_wait_event(w.wait_model.index(0,0))

    def bottlenecks():
        rec.click(w.bottleneck_button)
        assert w.bottleneck_dialog.isVisible()

    def price():
        rec.tab(2)
        for key,value in archived['targets'].items():rec.field(w.targets[key],value)
        rec.press('重算费用 · 不重跑仿真')
        assert w.valuation['run_id']==run['run_id']

    def export():
        path=w.project.root/'reports'
        path.mkdir(exist_ok=True)
        rec.file_dialog(lambda:rec.click(rec.toolbutton('export')),path)
        assert any(path.glob('*.pdf'))

    def history():
        open_project(historic)
        rec.tab(3)
        w.replay_views.setCurrentIndex(w.history_tab)
        rec.press('载入多车多时段样例',w.history_compare)
        rec.click(w.history_compare.review_button)
        assert w.history_compare.review_dialog.isVisible()

    def open_matrix():
        nonlocal matrix
        rec.tab(w.product.planning_index)
        rec.click(w.product.matrix_button)
        matrix=w.product.resource_matrix
        assert matrix.source.currentData()=='rerun'

    def pick(predicate):
        key=next(k for k,r in matrix.grid.items() if predicate(r))
        item=matrix.matrix.item(*key)
        matrix.matrix.scrollToItem(item)
        point=matrix.matrix.visualItemRect(item).center()
        rec.pointer=(w.mapFromGlobal(matrix.matrix.viewport().mapToGlobal(point)),monotonic()+1.5)
        QTest.mouseClick(matrix.matrix.viewport(),Qt.MouseButton.LeftButton,pos=point)

    def resource():
        rec.combo(matrix.rerun_group,'resource')
        rec.combo(matrix.shade,'cost')
        pick(lambda r:r['label']=='Basic' and r['configuration']==(350,20,10,10))

    def open_match():
        rec.click(matrix.replay_buttons[0])
        assert w.rerun_replay

    def fault():
        rec.click(w.close_rerun_button)
        open_matrix()
        rec.combo(matrix.rerun_group,'local_traffic')
        pick(lambda r:r['configuration'][0].startswith('100车／480分钟 · 故障'))
        open_match()

    def locate_incident(kind,view):
        w.replay_views.setCurrentIndex(view)
        event=next(e for e in w.traffic_replay.incidents if e['kind']==kind)
        w.seek_replay_time((event['start_s']+event['end_s'])/2)
        if not view:w.replay_3d.locate_device('facility',event['target'])

    def done():
        rec.click(w.close_rerun_button)
        open_matrix()
        rec.click(matrix.goals_only)
        rec.click(matrix.audit_only)

    chapter(0,[])
    chapter(1,[(.2,new_project)])
    chapter(2,[(.14,lambda:rec.tab(w.product.data_index)),(.37,intake)])
    chapter(3,[(.19,start_draft)])
    chapter(4,[(.08,add_node),(.46,add_road)])
    chapter(5,[(.22,set_passing)])
    chapter(6,[(.25,add_coal)])
    chapter(7,[(.18,delete_spoil),(.58,adjust_station)])
    chapter(8,[(.16,map_check),(.56,publish_map)])
    chapter(9,[(.09,query_route),(.67,vehicle_conditions)])
    chapter(10,[(.23,lambda:open_project(existing))])
    conditions=w.product.vehicle_conditions
    chapter(11,[(.06,lambda:show_group('G01')),(.30,lambda:show_group('G02')),
                (.43,lambda:show_group('G03')),(.64,lambda:show_group('G04')),(.77,lambda:show_group('G05'))])
    chapter(12,[(.04,prior_speed),(.41,corrected_speed)])
    chapter(13,[(.06,energy_review),(.64,lambda:rec.reveal(conditions.measured))])
    chapter(14,[(.06,show_traces),(.60,lambda:rec.combo(conditions.gps_layer,'ba')),
                (.81,lambda:rec.combo(conditions.gps_layer,'both'))])
    chapter(15,[(.23,lambda:rec.field(conditions.load,75)),(.52,lambda:rec.reveal(conditions.energy)),
                (.66,reverse_estimate)])
    chapter(16,[(.10,lambda:rec.combo(conditions.review_road,'S00194@143')),
                (.52,lambda:rec.reveal(conditions.map)),(.72,lambda:rec.reveal(conditions.speed))])
    chapter(17,[(.16,configure)])
    chapter(18,[(.12,save_plan),(.38,check_plan),(.68,lambda:rec.reveal(rec.toolbutton('run'))),(.81,show_result)])
    chapter(19,[(.20,lambda:rec.reveal(w.result_table)),(.68,lambda:rec.reveal(w.result_status))])
    chapter(20,[(.10,show_replay),(.39,follow_truck),(.69,select_shovel),(.83,lambda:w.replay_views.setCurrentIndex(1))])
    chapter(21,[(.12,waiting),(.44,bottlenecks),(.87,lambda:w.bottleneck_dialog.close())])
    chapter(22,[(.22,price)])
    chapter(23,[(.10,export),(.43,history),(.86,lambda:w.history_compare.review_dialog.close())])
    chapter(24,[(.11,lambda:open_project(existing)),(.41,open_matrix)])
    chapter(25,[(.16,lambda:rec.click(matrix.goals_only)),(.45,lambda:rec.click(matrix.audit_only))])
    chapter(26,[(.17,resource),(.61,lambda:matrix.seeds.setCurrentCell(6,4))])
    chapter(27,[(.26,open_match),(.54,lambda:w.seek_replay_time(430*60))])
    chapter(28,[(.07,fault),(.29,lambda:locate_incident('road_partial',1)),
                (.45,lambda:locate_incident('road_full',1)),(.62,lambda:locate_incident('crusher_out',0)),
                (.81,lambda:locate_incident('swap_out',0))])
    chapter(29,[(.12,done)])
    matrix.close()
    assert sha(existing.parent/run['replay_file'])==replay_hash
    return requested,run['run_id']


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--capture-interval-ms',type=int,default=round(1000/FPS))
    options=parser.parse_args()
    prior_names=[name for name in MOVIES.glob('*') if name.is_file() and name.stem!=NAME
                 and name.suffix in ('.mp4','.srt')]
    priors={name:sha(name) for name in prior_names}
    output=MOVIES/(NAME+'.mp4')
    with tempfile.TemporaryDirectory(prefix='integrated_demo_',dir=MOVIES) as temp:
        folder=Path(temp)
        # Use disposable project copies for UI operations and fee/report exports.
        stage_project(MAIN_PROJECT,folder/'百车运营归档')
        stage_project(HISTORIC,folder/'多日实车对照')
        copy2(CSV_SAMPLE,folder/'合成任务示例.csv')
        audio=None if options.check else asyncio.run(synthesize(PARTS,folder))
        timing=[row[1] for row in audio] if audio else [1.6]*len(PARTS)
        print('Narration seconds:',round(sum(timing),1),flush=True)
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs)
        app=QApplication([])
        app.setApplicationVersion(APP_VERSION)
        app.setQuitOnLastWindowClosed(False)
        app.setFont(QFont('Microsoft YaHei UI',10))
        w=MainWindow()
        w.setFixedSize(WIDTH,BODY)
        w.show()
        QTest.qWait(600)
        rec=Recorder(app,w,folder)
        rec.tick.start(options.capture_interval_ms)
        try:
            jobs,run_id=capture(rec,timing)
        finally:
            rec.finish()
            w.close()
        baseline=read(ARCHIVE/'论文冻结归档_完成时校验.json')
        proof=verify_paper_archive(folder,'冻结归档校验.json')
        assert all(baseline[k]==proof[k] for k in ('registry_sha256','protocol_sha256','hashes','issues'))
        assert all(sha(path)==digest for path,digest in priors.items())
        print('Native workflow verified',jobs,run_id,flush=True)
        if options.check:return
        srt=folder/'transcript.srt'
        cues=write_transcript(srt,rec.captions,audio,PARTS)
        stage=folder/'recorded.mp4'
        mux(rec,audio,stage,folder,subtitles=srt)
        index=folder/'chapters.txt'
        index.write_text(';FFMETADATA1\n'+''.join(
            f'\n[CHAPTER]\nTIMEBASE=1/1000\nSTART={round(start*1000/FPS)}\n'
            f'END={round(end*1000/FPS)}\ntitle={title}\n' for start,end,title,_ in rec.captions),
            encoding='utf-8')
        chaptered=folder/'chaptered.mp4'
        subprocess.run([str(FFMPEG),'-hide_banner','-loglevel','error','-i',str(stage),'-i',str(index),
                        '-map','0','-map_chapters','1','-c','copy','-movflags','+faststart',str(chaptered)],check=True)
        chaptered.replace(output)
        copy2(srt,output.with_suffix('.srt'))
        write(output.with_name(output.stem+'_核验.json'),
              dict(version=APP_VERSION,duration_s=rec.frames/FPS,subtitle_cues=cues,voice='zh-CN-YunxiNeural',
                   sha256=sha(output),run_id=run_id,ui_jobs=jobs,original_media_verified=len(priors),
                   frozen_files_verified=proof['verified'],
                   chapters=[dict(at_s=round(start/FPS,1),title=title) for start,_,title,_ in rec.captions]))
    print(output,flush=True)


if __name__=='__main__':
    main()
