"""Record the completed rerun in the real V5.3.0 desktop interface."""
import argparse
import asyncio
from pathlib import Path
import re
from shutil import copy2, copytree
import subprocess
import sys
import tempfile
import traceback
import wave

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QVBoxLayout

from core import read, sha, write
from locations import APP_VERSION, SOFTWARE_HOME
from record_walkthrough import BODY, FFMPEG, FPS, WIDTH, Recorder
from rerun_workbench import LOCAL, OUT, REPLAY_PROJECT, RECOVERY, TRAFFIC, V12
from summarize_workbench_rerun import CAMPAIGN
from ui import MainWindow, fill, table


VIDEO_NAME='矿山运营决策工作台_全批次实验重跑_实际回放_AI配音'


def fault_pair(out):
    jobs=[job for job in read(out/'manifest.json')['jobs']
          if job['family']==LOCAL and job['options']['truck_count']==100 and job['options']['seed']==711]
    if len(jobs)!=2:
        raise ValueError('The 100-truck incident comparison is incomplete')
    return tuple(read(out/'runs'/job['id']/'result.json') for job in
                 sorted(jobs,key=lambda r:bool(r['options'].get('incidents'))))


def chapters(data, incidents):
    main={(r['condition'],int(r['resources'].split('/')[-1])):r for r in data['main']}
    fixed5, fixed6 = (main['固定铲位',i] for i in (5,6))
    mobile5, mobile6 = (main['移动铲位',i] for i in (5,6))
    mobile_pass=sum(r['audit'] for r in (mobile5,mobile6))
    total=data['completed']
    catalog=data['summary']
    best=max((r for r in catalog if r['family']==V12 and r['condition']=='mixed'),
             key=lambda r:r['total_tons'])
    cfg=best['resources'].split('/')
    winner=next((r for r in data['recommended'] if r['family']==V12 and r['condition']=='mixed'),None)
    goals=data['campaign']['targets']
    main_text=(f'固定铲位下，每站五块电池运送 {fixed5["total_tons"]:,.0f} 吨，六块运送 '
               f'{fixed6["total_tons"]:,.0f} 吨。加入电铲移动后，两组运量分别为 '
               f'{mobile5["total_tons"]:,.0f} 和 {mobile6["total_tons"]:,.0f} 吨。')
    resource_text=(f'煤剥混合扩容中，最高班均运量出现在 {cfg[0]} 辆车、{cfg[1]} 台电铲、'
                   f'{cfg[2]} 座站、每站 {cfg[3]} 块电池的已测方案，平均 {best["total_tons"]:,.0f} 吨。'
                   + (f'所有班次达标且通过审计的方案中，最低单位费用为每吨 {winner["unit_cost"]:.3f}。'
                      if winner else '这批扩容方案中，三项目标与审计全部通过的组内候选为空。'))
    traffic=next((s for s in data['findings'] if s.startswith('五班验证')), '')
    recovery=next((s for s in data['findings'] if s.startswith('设施停运时，原 SS-AMBC')), '')
    normal,fault = (r['kpi'] for r in incidents)
    event_text=(f'这个八小时班次配置半幅通行、封路、受料点和换电站停运。'
                f'有故障时完成 {fault["total_tons"]:,.1f} 吨，无故障对照为 {normal["total_tons"]:,.0f} 吨。'
                f'有故障时，{fault["returned"]} 辆矿车按时返场。')
    qualified=[r for r in main.values() if all(r['target_met'].values()) and r['audit']]
    if qualified:
        best_fit=min(qualified,key=lambda r:r['unit_cost'])
        capacity=best_fit['resources'].split('/')[-1]
        target_text=(f'吨位目标按八十七吨单趟载重等比例更新。{len(qualified)} 组满足三项运量目标。'
                     f'{best_fit["condition"]}、每站 {capacity} 块电池的方案，在达标组中单位费用最低。')
    else:
        target_text='四组均未同时达到三项运量目标。'
    closing=(f'{target_text} 本轮共重跑 {total} 个班次，逐班指标、配对差异和回放都保存在新批次目录。')
    return [
        ('开场 · 工作台实验重跑','从百车配置出发，再看扩容、到铲预测与故障复运', 
         '这次从一个班次的实际回放出发，再对比扩容、交通和设施复运。 '
         f'新版班次目标为总运量 {goals["total_tons"]:,.0f} 吨、采煤 {goals["coal_tons"]:,.0f} 吨、'
         f'剥离 {goals["spoil_tons"]:,.0f} 吨。'),
        ('百车方案 · 每站 5 块与 6 块', '固定铲位与移动铲位配对比较',main_text),
        ('三维回放 · 移到下一个装载点','金色路径标出电铲的局部位移',
         '把回放定位到电铲移位时刻。金色线是移动轨迹，电铲在这段时间暂停装载。 '
         f'两组移动铲位方案共有 {mobile_pass} 组通过独立审计。'),
        ('三维回放 · 开放式换电场','五座换电站由五条独立车道接入',
         '把镜头转到开放式换电场。五座服务站并列，各自维护工位和电池库存。 '
         '每站五块或六块，改变的是周转电池数。'),
        ('资源扩容 · 配置与策略对比','读取班均运量、达标次数、单位费用及审计',resource_text),
        ('普通道路 · 五班验证','同种子配对查看装载等待与运量',traffic),
        ('设施停运 · 换电站复运','同一停运时间表下检查返场和审计',recovery),
        ('故障回放 · 从路段到设施','二维看封路和绕行，三维看换电站停运与恢复',event_text),
        ('结尾 · 从结果回到方案选择','先查运量目标和审计，再比较单位费用',closing),
    ]


def audio_file(stage):
    ff=[str(FFMPEG),'-hide_banner','-loglevel','error','-y']
    source=stage.with_suffix('.mp3')
    wave_file=stage.with_suffix('.wav')
    subprocess.run(ff+['-i',str(source),'-c:a','pcm_s16le','-ar','48000','-ac','1',str(wave_file)],check=True)
    with wave.open(str(wave_file)) as stream:
        return wave_file, stream.getnframes()/stream.getframerate()


async def synthesize(parts, work):
    from edge_tts import Communicate
    destinations=[]
    for i,(_,_,spoken) in enumerate(parts):
        if not spoken:
            raise ValueError('Summary does not include the results for a video chapter')
        stage=work/f'chapter_{i:02}'
        for attempt in range(3):
            try:
                cues=[]
                speech=Communicate(spoken,'zh-CN-YunxiNeural',rate='-4%',pitch='-2Hz',boundary='SentenceBoundary')
                with stage.with_suffix('.mp3').open('wb') as audio:
                    async for chunk in speech.stream():
                        if chunk['type']=='audio':
                            audio.write(chunk['data'])
                        elif chunk['type']=='SentenceBoundary':
                            start=chunk['offset']/1e7
                            cues.append((start,start+chunk['duration']/1e7,chunk['text']))
                break
            except Exception:
                if attempt==2:
                    raise
                await asyncio.sleep(2**attempt)
        audio_path,length=audio_file(stage)
        destinations.append((audio_path,length,cues or [(0.,length,spoken)]))
    return destinations


def write_transcript(path,captions,audio,parts):
    def stamp(seconds):
        ms=round(seconds*1000)
        seconds,millis=divmod(ms,1000)
        hours,tail=divmod(seconds,3600)
        minutes,seconds=divmod(tail,60)
        return f'{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}'

    entries=[]
    for index,(first,last,_,_) in enumerate(captions):
        anchor=first/FPS
        end=last/FPS
        if audio:
            cues=audio[index][2]
            anchor+=.25
        else:
            cues=[(0.,end-anchor,parts[index][2])]
        for start,stop,text in cues:
            stop=min(stop,end-anchor)
            if stop<=start or not text.strip():
                continue
            segments=re.findall(r'[^，。！？；]+[，。！？；]*',text)
            lines=[]
            for s in segments:
                if lines and len(lines[-1]+s)<=36:
                    lines[-1]+=s
                else:
                    lines.append(s)
            if not lines:
                lines=[text]
            weight=sum(map(len,lines))
            begin=start
            used=0
            for line in lines:
                left=begin+(stop-begin)*used/weight
                used+=len(line)
                right=begin+(stop-begin)*used/weight
                entries.append((anchor+left,anchor+right,line))
    clamped=[]
    for i,(start,stop,text) in enumerate(entries):
        if i+1<len(entries):
            stop=min(stop,entries[i+1][0])
        if round(stop*1000)>round(start*1000):
            clamped.append((start,stop,text))
    out='\n\n'.join(f'{i}\n{stamp(a)} --> {stamp(b)}\n{text.strip()}'
                    for i,(a,b,text) in enumerate(clamped,1))+'\n'
    path.write_text(out,encoding='utf-8-sig')
    return len(clamped)


def show_saved_table(parent, results, title, variant):
    dialog=QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setFixedSize(1100,510)
    grid=QVBoxLayout(dialog)
    hint=QLabel('工作台实验重跑 · 同一工况与资源配置下读取对照结果')
    hint.setStyleSheet('font-size:17pt;font-weight:600;color:#1e5d82;padding:10px;')
    grid.addWidget(hint)
    if variant=='main':
        headers=['铲位','资源','运量 t','采煤 t','剥离 t','三项达标','单位费用 / t','审计']
        items=[[r['condition'],r['resources'],f'{r["total_tons"]:,.0f}',f'{r["coal_tons"]:,.0f}',
                f'{r["spoil_tons"]:,.0f}','是' if all(r['target_met'].values()) else '否',f'{r["unit_cost"]:.4f}',
                '通过' if r['audit'] else '未通过'] for r in results]
    else:
        headers=['资源','方法','班均运量 t','装载等待','达标且通过','单位费用 / t','审计']
        items=[[r['resources'],r['method'],f'{r["total_tons"]:,.1f}',f'{r["load_wait"]:,.1f}',
                f'{r["passed_all_audited"]}/{r["n"]}',f'{r["unit_cost"]:.4f}' if r['unit_cost'] is not None else '—',
                f'{r["passed"]}/{r["n"]}'] for r in results]
    gridview=table(headers)
    fill(gridview,items)
    grid.addWidget(gridview)
    dialog.show()
    QTest.qWait(240)
    return dialog


def capture_parts(rec,data,parts,durations,incidents=None,*,project_home=REPLAY_PROJECT,fault_home=None):
    window=rec.window
    errors=[]
    window.error=lambda e:errors.append(str(e))
    window.open_project(project_home/'project.json')
    main=data['main']
    catalog=data['summary']

    def capture(i):
        title,caption,_=parts[i]
        rec.step(title,caption,durations[i]+.95)
        if errors:
            raise RuntimeError(str(errors))

    window.tabs.setCurrentIndex(window.product.home_index)
    capture(0)
    dialog=show_saved_table(window, main,'百车配对方案结果','main')
    capture(1)
    dialog.close()
    selected=next(x for x in main if x['condition']=='移动铲位' and x['resources'].endswith('/5'))
    window.open_saved_replay(project_home/'project.json',selected['id'],selected['replay_sha256'])
    window.replay_views.setCurrentIndex(0)
    window.toggle_3d_focus()
    view=window.replay_3d
    view.labels.setChecked(False)
    qml=view.quick.rootObject()
    if not qml:
        raise RuntimeError('3D scene did not initialize')
    schedule=window.replay['scenario']['shovel_motion']
    facility=max(schedule,key=lambda f:sum(x['distance_m'] for x in schedule[f]['moves']))
    move=schedule[facility]['moves'][-1]
    window.seek_replay_time((move['start_min']+.32*move['distance_m']/move['speed_m_min'])*60)
    view.scene.selectFacility(facility)
    view.camera('facility')
    qml.setProperty('distance',15.)
    qml.setProperty('pitch',-38.)
    QTest.qWait(700)
    assert view.scene._selected_facility['relocating'] and not view.qml_errors
    title,caption,_=parts[2]
    rec.caption(title,caption)
    rec.hold(durations[2]*.55)
    window.seek_replay_time((move['end_min']+.5)*60)
    rec.hold(durations[2]*.45+.95)
    view.camera('yard')
    bay=next((float(t['start']+t['end'])*30 for t in window.replay['trace_segments']
              if t['state']=='swapping' and t['target_id'] in {f['id'] for f in view.scene._all_fac if 'yardSlot' in f}),None)
    if bay is not None:
        window.seek_replay_time(bay)
    assert view.scene._swap_yard['slots']==5
    QTest.qWait(700)
    capture(3)
    window.toggle_3d_focus()
    window.tabs.setCurrentIndex(2)
    for i,(label,results) in enumerate((
        ('煤剥混合扩容方案',sorted((x for x in catalog if x['family']==V12 and x['condition']=='mixed'),
                             key=lambda x:(x['recommended'],x['total_tons']),reverse=True)[:8]),
        ('普通道路五班验证',[x for x in catalog if x['family']==TRAFFIC and x['condition']=='validation/ordinary']),
        ('煤剥混合设施停运',[x for x in catalog if x['family']==RECOVERY and x['condition']=='fault'])
    ),4):
        dialog=show_saved_table(window,results,label,'study')
        capture(i)
        dialog.close()
    if incidents:
        fault=incidents[1]
        local=(fault_home or REPLAY_PROJECT/'交通算例快照'/fault['run_id'])/'project.json'
        window.open_saved_replay(local,fault['run_id'],fault['replay_sha256'])
        view=window.replay_3d
        markers=window.traffic_replay.incidents
        if len(markers)!=4:
            raise ValueError('The incident replay does not contain all four events')
        frames={z['kind']:z for z in markers}
        window.replay_views.setCurrentIndex(1)
        event=frames['road_partial']
        window.seek_replay_time((event['start_s']+event['end_s'])/2)
        title,caption,_=parts[7]
        rec.caption(title,caption)
        rec.hold(durations[7]*.22)
        event=frames['road_full']
        window.seek_replay_time((event['start_s']+event['end_s'])/2)
        rec.hold(durations[7]*.22)
        window.replay_views.setCurrentIndex(0)
        window.toggle_3d_focus()
        event=frames['crusher_out']
        window.seek_replay_time((event['start_s']+event['end_s'])/2)
        view.locate_device('facility',event['target'])
        rec.hold(durations[7]*.22)
        event=frames['swap_out']
        window.seek_replay_time((event['start_s']+event['end_s'])/2)
        view.camera('yard')
        rec.hold(durations[7]*.24)
        window.seek_replay_time(event['end_s']+60)
        rec.hold(durations[7]*.10+.95)
        window.toggle_3d_focus()
        window.open_project(project_home/'project.json')
    matrix=window.product.show_resource_matrix()
    idx=next(i for i in range(matrix.source.count()) if matrix.source.itemData(i)==
             project_home/'campaigns'/f'{CAMPAIGN}-固定铲位.json')
    matrix.source.setCurrentIndex(idx)
    matrix.goals_only.setChecked(True)
    matrix.audit_only.setChecked(True)
    QTest.qWait(300)
    capture(8 if incidents else 7)
    matrix.close()
    if view.qml_errors:
        raise RuntimeError(str(view.qml_errors))


def mux(rec, audio, output, work, subtitles=None):
    ff=[str(FFMPEG),'-hide_banner','-loglevel','error','-y']
    merged=work/'narration.wav'
    if audio:
        with wave.open(str(merged),'wb') as dest:
            rate=48000
            dest.setparams((1,2,rate,0,'NONE','not compressed'))
            for (start,end,_,_),(p,length,_) in zip(rec.captions,audio,strict=True):
                duration=round((end-start)/FPS*rate)
                lead=rate//4
                with wave.open(str(p),'rb') as src:
                    data=src.readframes(src.getnframes())
                remain=duration-lead-len(data)//2
                if remain<0:
                    raise ValueError(f'Chapter audio ({length:.2f} s) exceeds video cue')
                dest.writeframesraw(b'\0\0'*lead+data+b'\0\0'*remain)
    args=['-i',str(rec.raw)]
    stream_map=['-map','0:v:0']
    if audio:
        args+=['-i',str(merged)]
        stream_map+=['-map','1:a:0','-af','loudnorm=I=-17:LRA=8:TP=-1.5','-c:a','aac','-b:a','128k']
    if subtitles:
        args+=['-i',str(subtitles)]
        stream_map+=['-map',f'{2 if audio else 1}:s:0','-c:s','mov_text',
                     '-metadata:s:s:0','language=zho','-disposition:s:0','default']
    tmp=work/'published.mp4'
    subprocess.run(ff+args+stream_map+['-c:v','copy','-movflags','+faststart',str(tmp)],check=True)
    subprocess.run(ff[:-1]+['-i',str(tmp),'-map','0:v:0','-map','0:a:0?' if audio else '0:v:0','-f','null','-'],check=True)
    if subtitles:
        recovered=subprocess.check_output(ff[:-1]+['-i',str(tmp),'-map','0:s:0','-f','srt','-'])
        if not recovered.strip():
            raise ValueError('The exported video has no readable subtitles')
    tmp.replace(output)


def stage_project(source,destination):
    destination.mkdir()
    copy2(source/'project.json',destination/'project.json')
    for name in ('models','campaigns','runs'):
        if (source/name).is_dir():
            copytree(source/name,destination/name)


def record(out,destination,*,voice=True):
    summary=out/'完整重跑汇总.json'
    data=read(summary)
    if data['missing'] or data['completed']!=data['planned']:
        raise ValueError('Video requires the completed full batch')
    incidents=fault_pair(out)
    parts=chapters(data,incidents)
    destination.mkdir(parents=True,exist_ok=True)
    name=VIDEO_NAME if voice else VIDEO_NAME.removesuffix('_AI配音')
    output=destination/f'{name}.mp4'
    with tempfile.TemporaryDirectory(prefix='rerun_studio_',dir=destination) as temp:
        work=Path(temp)
        audio=asyncio.run(synthesize(parts,work)) if voice else None
        timing=[x[1] for x in audio] if audio else [max(5.,len(x[2])/4.3) for x in parts]
        sample=work/'main_project'
        stage_project(REPLAY_PROJECT,sample)
        fault=work/'incident_project'
        stage_project(REPLAY_PROJECT/'交通算例快照'/incidents[1]['run_id'],fault)
        app=QApplication([])
        app.setApplicationVersion(APP_VERSION)
        app.setQuitOnLastWindowClosed(False)
        app.setFont(QFont('Microsoft YaHei UI',10))
        window=MainWindow()
        window.setFixedSize(WIDTH,BODY)
        window.show()
        QTest.qWait(550)
        rec=Recorder(app,window,work)
        rec.tick.start(round(1000/FPS))
        try:
            capture_parts(rec,data,parts,timing,incidents,project_home=sample,fault_home=fault)
        finally:
            rec.finish()
            window.close()
        subtitles=work/'transcript.srt'
        number=write_transcript(subtitles,rec.captions,audio,parts)
        if not number:
            raise ValueError('No subtitle cues were generated')
        mux(rec,audio,output,work,subtitles=subtitles)
        copy2(subtitles,output.with_suffix('.srt'))
        write(destination/f'{name}_核验.json',dict(passed=True,software=APP_VERSION,runs=data['completed'],
              video_sha256=sha(output),source_sha256=sha(summary),duration_s=rec.frames/FPS,
              subtitles=output.with_suffix('.srt').name,subtitle_cues=number,
              audio='zh-CN-YunxiNeural' if voice else None,
              chapters=[{'at_s':round(start/FPS,1),'title':name} for start,_,name,_ in rec.captions]))
    return output


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',type=Path,default=OUT)
    parser.add_argument('--destination',type=Path,default=SOFTWARE_HOME/'操作示例_100车')
    parser.add_argument('--subtitles-only',action='store_true')
    options=parser.parse_args()
    try:
        print(record(options.out,options.destination,voice=not options.subtitles_only))
    except Exception:
        traceback.print_exc()
        raise SystemExit(1)
