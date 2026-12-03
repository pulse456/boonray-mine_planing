"""Check upgrade reuse, matrix-to-replay, hotspots, and distinct home contexts."""
from copy import deepcopy
import traceback

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from bottlenecks import Interval, rank_waits
from core import read, sha, write
from operations import computation_signatures, resolve_cached


def verify(window, app, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        w=window
        errors=[]
        w.error=lambda error:errors.append(str(error))
        project=w.project
        assert project.root.name.startswith('煤剥混合_100车示例')
        watched={file:sha(file) for name in ('runs','models') for file in (project.root/name).rglob('*') if file.is_file()}
        watched[project.file]=sha(project.file)

        def capture(widget,name):
            QTest.qWait(320)
            assert widget.grab().save(str(target.parent/(name+'.png')))

        # Use genuine older packaged-app results. Only the acceptance copy's campaign is staged as interrupted.
        original=next((project.root/'campaigns').glob('*.json'))
        prior=read(original); staged=deepcopy(prior)
        staged['id']='v527-cache-verification';staged['state']='paused'
        row=staged['rows'][0]; legacy=row['signature']; historical=row['run_id']
        current,*aliases=computation_signatures(project,row['scenario'],prior['mine_revision'])
        assert legacy in aliases and legacy!=current
        assert resolve_cached(project,(current,*aliases),prior['mine_revision'])['run_id']==historical
        altered=dict(row['scenario'],seed=row['scenario']['seed']+1)
        assert legacy not in computation_signatures(project,altered,prior['mine_revision'])
        row.update(state='interrupted',run_id=None)
        jobs=set((project.root/'jobs').glob('*.json')); w.product.campaign=staged
        w.product.resume_campaign()
        QTest.qWait(375)
        assert staged['state']=='completed' and row['reused'] and row['run_id']==historical
        assert set((project.root/'jobs').glob('*.json'))==jobs and all(sha(p)==h for p,h in watched.items())

        # Home keeps live form and saved metrics separate.
        w.tabs.setCurrentIndex(1)
        w.preset.setCurrentIndex(w.preset.findData('ss_ambc'))
        w.inputs['truck_count'].setValue(117)
        w.tabs.setCurrentIndex(w.product.home_index)
        plan,plan_context=w.product.home_cards['plan']; result,result_context=w.product.home_cards['result']
        assert '117 车' in plan.text() and '未保存' in plan_context.text()
        assert '100 车' in result_context.text() and '117 车' not in result_context.text()
        capture(w,'01_首页分开显示配置和所选班次')

        w.tabs.setCurrentIndex(w.product.planning_index)
        matrix=w.product.show_resource_matrix()
        matrix.source.setCurrentIndex(matrix.source.findData('v12'))
        matrix.seeds.setCurrentCell(0,0)
        assert '暂无兼容回放' in matrix.replay_hint.text() and not matrix.replay_buttons[0].isEnabled()
        matrix.source.setCurrentIndex(matrix.source.findData('eta_validation'))
        chart=matrix.open_charts();QTest.qWait(300)
        hit=next(hit for hit in chart.plot.hits if hit[2]==20884005)
        QTest.mouseClick(chart.plot,Qt.MouseButton.LeftButton,pos=hit[0].center().toPoint())
        assert matrix.seeds.item(matrix.seeds.currentRow(),0).text()=='20884005'
        assert all(button.isEnabled() for button in matrix.replay_buttons)
        assert all(link.project!=project.file for link in matrix.replay_links)
        assert matrix.replay_links[0].result['replay_sha256']!=matrix.replay_links[1].result['replay_sha256']
        capture(matrix,'02_点选20884005后可打开两侧回放')
        QTest.mouseClick(matrix.replay_buttons[1],Qt.MouseButton.LeftButton)
        assert not matrix.isVisible() and w.tabs.currentIndex()==3,errors
        assert w.result['parameters']['seed']==20884005 and w.replay_total==100 and w.replay_time_s==0
        assert w.result['parameters']['preset']=='point_demand_mcf'
        capture(w,'03_从矩阵打开对应项目和班次')

        np=Interval('排队','排队','V','A',3590,3610)
        assert rank_waits([np],True)==[(0,10,1),(1,10,1)]
        w.show_bottlenecks(); bd=w.bottleneck_dialog
        queued=bd.events['排队']; by_location=rank_waits(queued); by_hour=rank_waits(queued,True)
        assert abs(sum(t for _,t,_ in by_location)-sum(t for _,t,_ in by_hour))<1e-5
        dialog,mode,rankings=bd.show_rank()
        capture(dialog,'04_设施和路段排队排行')
        mode.setCurrentIndex(1)
        capture(dialog,'05_按小时查看排队热点')
        item=rankings.item(0,0)
        QTest.mouseClick(rankings.viewport(),Qt.MouseButton.LeftButton,pos=rankings.visualItemRect(item).center())
        group=by_hour[0][0]
        assert bd.ranked_filter==(group,True) and bd.model.rows
        index=bd.model.index(0,0); event=bd.model.rows[0]
        QTest.mouseClick(bd.detail.viewport(),Qt.MouseButton.LeftButton,pos=bd.detail.visualRect(index).center())
        assert abs(w.replay_time_s-max(event.seek_time,group*3600))<1e-8
        assert w.replay_3d.scene._selected==event.vehicle and w.process is None
        outcome=dict(passed=True,legacy_reused=True,replay='point_demand_mcf/20884005',ranking=True,simulations=0)
    except Exception:
        outcome=dict(passed=False,error=traceback.format_exc())
    write(target,outcome)
    app.exit(0 if outcome['passed'] else 1)
