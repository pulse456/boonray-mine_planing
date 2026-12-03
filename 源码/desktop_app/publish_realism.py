"""Publish the accepted 4.2 visualization and its actual runtime evidence."""
from pathlib import Path
import html,shutil,json
import publish_visual
from core import read,write,sha
from locations import SOFTWARE_HOME

HERE=Path(__file__).resolve().parent
WORK=HERE/'verification/realism_20261117'

def main():
    close=read(WORK/'closeups/report.json')
    assert close['passed'] and close['packaged'] and close['closeup_inspection_enabled']
    assert close['timeline_verified'] and close['quality_switch_verified']
    messages=(WORK/'closeups/renderer.log').read_text(encoding='utf8')
    bad=[s for s in messages.splitlines() if any(t in s for t in ['TypeError','ReferenceError','Cannot assign','Unable to assign'])]
    assert not bad,bad[:5]
    original=read(WORK/'before/report.json')
    keys=['terrain_positions_sha256','road_positions_sha256']
    assert all(close[k]==original[k] for k in keys)
    write(WORK/'compatibility.json',dict(passed=True,unchanged={k:close[k] for k in keys},new_simulations=0))
    publish_visual.main(work=WORK,stage_relative='更新暂存/三维真实感_V4_2_最终',backup_relative='更新暂存/V4_1_三维更新前程序',
        version='4.2.0',release_note='RELEASE_V4_2.md',qa_folder='设备真实感_20261117',shots_folder='设备真实感_V4_2')
    home=SOFTWARE_HOME;qa=home/'验收记录/设备真实感_20261117';shots=home/'截图/设备真实感_V4_2'
    for p in (WORK/'closeups').glob('*'):
        if p.is_file():
            dest=(shots if p.suffix=='.png' else qa/'closeups')/p.name
            dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dest)
    shutil.copy2(WORK/'source_before.zip',qa/'V4_1修改前源码.zip')
    for p in (WORK/'before').glob('*.png'):
        dest=qa/'旧版近景'/p.name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dest)
    scores=[('设备外形',20,18,'外扩车斗、倒角车体、履带电铲、工业棚架；仍为原创示意外形'),
            ('机械细节',20,18,'胎肩胎纹、轮毂螺栓、支重轮、桁架、绳索、斗齿、交换导轨'),
            ('材质与道路',20,18,'漆面/金属/橡胶/玻璃分材质，碎石沿路铺设及粗糙度；尚无现场材质标定'),
            ('光照与接地',10,8,'近景接触阴影与分级阴影；使用实时近似，不是离线路径追踪'),
            ('可读性',10,10,'标签避让、保留原色、设备检视及完整上下文可切换'),
            ('交互',10,10,'原生拖动、旋转、选车、跟随、画质切换与时间轴通过验收'),
            ('显示工程',10,8,'共享网格与远近分级，实际100车回放验证；跨机器和更大车队仍需测试')]
    score=dict(version='4.2.0',score=sum(x[2] for x in scores),maximum=100,scope='三维工程展示',
        assessment='内部视觉与功能自评，不是第三方评分或整套软件商业运营评分',
        criteria=[dict(name=n,maximum=m,score=s,evidence=e) for n,m,s,e in scores],
        local_live_rotation_fps=close.get('live_rotation_fps_local'),data_unchanged=True)
    write(home/'三维视觉验收评分.json',score);write(qa/'视觉评分.json',score)
    paragraphs=[
        '# V4.2 三维近景检查与真实感提升',
        '\n本轮内部评分：90/100，范围仅为离线三维工程展示。原软件整体商业化完成度未重新评分，不能将这90分解释为商业上线认证。评分包含主观视觉判断，功能与数据一致性另有可复核检查。',
        '\n## 检查对象与截图口径\n\n使用归档100车回放的600 min时刻。电铲FAC_001、换电站FAC_023、矿卡'+str(close['views']['truck_close']['vehicle'])+'均来自实际回放，SOC与任务未修改。设备近景勾选“设备检视”，只暂时隐藏其他设备；shovel_context.png与mine.png保留完整回放上下文。图为原生软件截帧，不是生图或渲染效果图。旧版与新版近景的观察侧有所调整，不能据此进行像素级精度比较。',
        '\n## 旧版观察与本轮处理\n\n电铲的简化机身及履带轮廓、矿卡方块式车斗和轮胎、换电站简化棚架，使近景仍有图标感。原路面的平涂轮迹会盖住碎石，部分反射把漆面和玻璃冲白。现分别改为共享实体网格、分材质表面和沿路铺设的纹理，近景补全必要机构；远景使用简化网格，避免把大量细部同时提交绘制。',
        '\n## 内部评分\n\n| 项目 | 满分 | 自评 | 依据 |\n|---|---:|---:|---|']
    paragraphs += [f'| {n} | {m} | {s} | {e} |' for n,m,s,e in scores]
    paragraphs += [
        '\n## 运行验证与性能口径\n\n打包版检查了鼠标平移与旋转、从车辆标签拖动、标签选择、跟随退出、画质、时间轴和重复启动。渲染器记录未发现运行中的TypeError或ReferenceError。矿坑顶点、道路顶点、局部填坑配置、项目及冻结资料通过一致性核对，没有重跑研究实验。',
        '\n本机100车完整场景旋转的短时测量约为 '+str(close.get('live_rotation_fps_local'))+' 帧/秒，使用本机AMD Radeon RX 5700 XT及当前窗口尺寸。同步截图速率为 '+str(close.get('render_capture_fps_local'))+' 次/秒，二者含义不同。短时结果受桌面负载影响，不是长期性能保证，也不能与不同负载下的旧值直接推导精确加速比。',
        '\n## 剩余真实感差距\n\n厂家授权CAD或实物尺寸可进一步改善比例与连接结构；现场照片和测量资料可形成更可靠的岩土、积尘和道路材质；装卸、斗杆、钢绳及电池交换运动尚未形成真实机构动画；完整回放使用抽象服务节点，停靠车辆可能重叠，需实际车位与作业场地资料才能复原空间停靠。更大车队、不同显卡和高分辨率屏幕仍需性能验收。',
        '\n本轮没有把这些缺口伪装成已完成。90分表示当前工程展示目标的内部评价，不表示摄影级数字孪生、交通冲突校验或商业交付条件全部满足。',
        '\n## 操作\n\n执行回放 → 选设备 → 设施近景或车辆跟随 → 勾选设备检视 → 旋转/缩放。取消设备检视恢复完整回放。精细画质显示近景机构，流畅画质用于降低绘制负担。其他业务操作沿用原说明书。']
    text='\n'.join(paragraphs)+'\n'
    (home/'三维近景检查与优化说明.md').write_text(text,encoding='utf8')
    (qa/'三维近景检查与优化说明.md').write_text(text,encoding='utf8')
    cards=''
    for file,title in [('shovel_close.png','电铲：设备检视'),('station_close.png','换电站：设备检视'),('truck_close.png','矿卡：设备检视'),('road_close.png','道路材质'),('shovel_context.png','电铲完整回放上下文'),('mine.png','矿区全景')]:
        cards+=f'<section><h2>{html.escape(title)}</h2><img src="截图/设备真实感_V4_2/{file}"></section>'
    document='<!doctype html><meta charset="utf-8"><title>V4.2实际近景检查</title><style>body{margin:32px auto;max-width:1280px;background:#f4f5f2;color:#26383d;font:16px/1.7 "Microsoft YaHei",sans-serif}img{width:100%;border:1px solid #ccc;border-radius:8px}section{margin-bottom:36px}h1,h2{font-weight:600}</style><h1>V4.2 实际运行近景</h1><p>近景使用软件“设备检视”隐藏其他对象，完整上下文另附。素材均为原生软件实际截帧。内部三维工程展示自评90/100，非商业化评分。</p>'+cards
    (home/'三维近景实际运行展示.html').write_text(document,encoding='utf8')
    record=read(home/'交付验收记录_当前版.json');record['closeups']=close;record['visual_assessment']=score
    record['retained_rollback_program']=record.pop('previous_program_pending_cleanup');record['rollback_excluded_from_distribution_zip']=True
    write(home/'交付验收记录_当前版.json',record);write(qa/'交付记录.json',record)
    print(json.dumps(dict(version='4.2.0',score=score['score'],protected=record['protected_files_unchanged']),ensure_ascii=False))

if __name__=='__main__':main()
