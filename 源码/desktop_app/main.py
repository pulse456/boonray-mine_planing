"""Native Windows entry point. No HTTP listener, HTML view or browser process."""
import os
import sys
from pathlib import Path
from locations import APP_VERSION

# Small terrain interpolation matrices must not launch a full BLAS thread pool.
# Also keep multiple business workers from oversubscribing the workstation.
for _pool in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:
    os.environ[_pool]='1'


def main():
    if '--worker' in sys.argv:
        from worker_io import configure_worker_streams
        configure_worker_streams()
    if sys.stdout is None:sys.stdout=open(os.devnull,'w',encoding='utf8')
    if sys.stderr is None:sys.stderr=open(os.devnull,'w',encoding='utf8')
    if '--worker' in sys.argv:
        import worker
        from core import read
        from vehicle_load import attach_to_worker
        job_file=sys.argv[sys.argv.index('--worker')+1]
        job=read(job_file)
        if job['kind']=='run':
            attach_to_worker(worker,job['payload']['scenario'])
        if job['kind'] in {'run','audit'}:
            from shovel_runtime import attach
            attach(worker,job)
        return worker.main(job_file)
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QFont
    app=QApplication(sys.argv)
    app.setApplicationName('矿山运营决策工作台')
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName('MineOperations')
    app.setFont(QFont('Microsoft YaHei UI',10))
    if '--verify-closeups' in sys.argv:
        from PySide6.QtCore import qInstallMessageHandler
        log=Path(sys.argv[sys.argv.index('--verify-closeups')+1]).parent/'renderer.log';log.parent.mkdir(parents=True,exist_ok=True)
        def renderer_message(kind,context,message):
            with log.open('a',encoding='utf8') as stream:stream.write(str(message)+'\n')
        qInstallMessageHandler(renderer_message)
    # Publish the local endpoint before constructing the expensive 3D scene.
    # A second shortcut click queues activation rather than racing the project lock.
    automated=any(flag in sys.argv for flag in ['--verify-3d','--export-report','--ui-check','--verify-update','--verify-interaction','--verify-product','--verify-product-runtime','--verify-visual','--verify-closeups','--verify-study','--verify-traffic-v5','--verify-road-rules','--verify-replay-monitor','--verify-history','--verify-history-batch','--verify-history-review','--verify-operations-insights'])
    automated=automated or any(flag in sys.argv for flag in ('--verify-incidents','--verify-ordinary-mcf','--verify-eta-validation','--verify-operations-charts','--verify-workflow','--verify-resource-decision'))
    automated=automated or '--verify-vehicle-conditions' in sys.argv
    automated=automated or '--verify-shovel-yard' in sys.argv
    automated=automated or '--verify-rerun-matrix' in sys.argv
    automated=automated or '--verify-paper-cost' in sys.argv
    if not automated:
        from desktop_instance import DesktopInstance
        instance=DesktopInstance(app);app.desktop_instance=instance
        if instance.notify_existing(sys.argv[1:]):return 0
        if not instance.listen():
            if instance.notify_existing(sys.argv[1:]):return 0
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(None,'矿山运营决策工作台','软件正在启动，请稍候再点击桌面入口。')
            return 0
    from ui import MainWindow
    window=MainWindow()
    if not automated:
        def activate(args):
            requested=Path(args[args.index('--project')+1]).resolve() if '--project' in args and args.index('--project')+1<len(args) else None
            if requested and (window.project is None or requested!=window.project.file):
                window.guarded(lambda:window.open_project(requested))
            if '--history-demo' in args:window.guarded(window.history_compare.load_demo)
            if '--history-batch-demo' in args:window.guarded(window.history_compare.load_batch)
            if '--resource-matrix' in args:window.guarded(window.product.show_resource_matrix)
            if window.isMinimized():window.showNormal()
            else:window.show()
            window.raise_();window.activateWindow()
            if window.windowHandle():window.windowHandle().requestActivate()
            window.log.appendPlainText('已唤回当前窗口，未重复打开项目。')
        instance.requested.connect(activate)
        app.aboutToQuit.connect(instance.close)
    if '--project' in sys.argv:window.open_project(Path(sys.argv[sys.argv.index('--project')+1]))
    if '--replay-run' in sys.argv:
        run_id=sys.argv[sys.argv.index('--replay-run')+1]
        index=next((i for i,row in enumerate(window.rows) if row['run_id']==run_id),-1)
        if index<0:raise ValueError('项目中找不到指定的回放')
        window.run_select.setCurrentIndex(index)
    if '--view-3d' in sys.argv:
        window.tabs.setCurrentIndex(3);window.replay_views.setCurrentIndex(0)
        if '--replay-minute' in sys.argv:window.slider.setValue(round(float(sys.argv[sys.argv.index('--replay-minute')+1])*10))
        if '--repair-view' in sys.argv:window.replay_3d.camera('repair')
    if '--current-mine' in sys.argv:window.tabs.setCurrentIndex(3);window.replay_mode.setCurrentIndex(1)
    if '--history-demo' in sys.argv:window.guarded(window.history_compare.load_demo)
    if '--history-batch-demo' in sys.argv:window.guarded(window.history_compare.load_batch)
    if '--verify-paper-cost' in sys.argv:
        from paper_cost_acceptance import verify_ui
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-paper-cost')+1])
        window.show();QTimer.singleShot(700,lambda:verify_ui(window,app,target))
        return app.exec()
    if '--verify-rerun-matrix' in sys.argv:
        from rerun_matrix_acceptance import verify
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-rerun-matrix')+1])
        window.show();QTimer.singleShot(700,lambda:verify(window,app,target))
        return app.exec()
    if '--resource-matrix' in sys.argv:
        from PySide6.QtCore import QTimer
        window.tabs.setCurrentIndex(6)
        QTimer.singleShot(100,lambda:window.guarded(window.product.show_resource_matrix))
    if '--verify-shovel-yard' in sys.argv:
        from shovel_yard_acceptance import verify
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-shovel-yard')+1])
        window.show();QTimer.singleShot(900,lambda:verify(window,app,target))
        return app.exec()
    if '--verify-vehicle-conditions' in sys.argv:
        from vehicle_conditions_acceptance import verify
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-vehicle-conditions')+1])
        window.show()
        QTimer.singleShot(700,lambda:verify(window,app,target))
        return app.exec()
    if '--verify-resource-decision' in sys.argv:
        from resource_decision_acceptance import verify
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-resource-decision')+1])
        window.show()
        QTimer.singleShot(800,lambda:verify(window,app,target))
        return app.exec()
    if '--verify-workflow' in sys.argv:
        from workflow_acceptance import verify
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-workflow')+1])
        window.show()
        QTimer.singleShot(800,lambda:verify(window,app,target))
        return app.exec()
    if '--verify-operations-charts' in sys.argv:
        from operations_charts_acceptance import verify
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-operations-charts')+1])
        window.show()
        QTimer.singleShot(700,lambda:verify(window,app,target))
        return app.exec()
    if '--verify-eta-validation' in sys.argv:
        from ordinary_mcf_acceptance import verify_validation
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-eta-validation')+1])
        window.show()
        QTimer.singleShot(700,lambda:verify_validation(window,app,target))
        return app.exec()
    if '--verify-ordinary-mcf' in sys.argv:
        from ordinary_mcf_acceptance import verify
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-ordinary-mcf')+1])
        window.show()
        QTimer.singleShot(700,lambda:verify(window,app,target))
        return app.exec()
    if '--verify-incidents' in sys.argv:
        from incident_acceptance import verify_incidents
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-incidents')+1])
        window.show()
        QTimer.singleShot(900,lambda:verify_incidents(window,app,target))
        return app.exec()
    if '--verify-operations-insights' in sys.argv:
        from operations_insights_acceptance import verify_insights
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-operations-insights')+1])
        window.show()
        QTimer.singleShot(750,lambda:verify_insights(window,app,target))
        return app.exec()
    if '--verify-history-review' in sys.argv:
        from history_review_acceptance import verify_history_review
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-history-review')+1])
        window.show()
        QTimer.singleShot(900,lambda:verify_history_review(window,app,target))
        return app.exec()
    if '--verify-history-batch' in sys.argv:
        from history_batch_acceptance import verify_history_batch
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-history-batch')+1])
        window.show()
        QTimer.singleShot(900,lambda:verify_history_batch(window,app,target))
        return app.exec()
    if '--verify-history' in sys.argv:
        from history_acceptance import verify_history
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-history')+1])
        window.show()
        QTimer.singleShot(900,lambda:verify_history(window,app,target))
        return app.exec()
    if '--verify-replay-monitor' in sys.argv:
        from replay_monitor_acceptance import verify_replay_monitor
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-replay-monitor')+1])
        window.show()
        QTimer.singleShot(1100,lambda:verify_replay_monitor(window,app,target))
        return app.exec()
    if '--verify-road-rules' in sys.argv:
        from road_traffic_acceptance import verify_roads
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-road-rules')+1])
        window.show()
        QTimer.singleShot(1100,lambda:verify_roads(window,app,target))
        return app.exec()
    if '--verify-traffic-v5' in sys.argv:
        from traffic_acceptance import verify_traffic
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-traffic-v5')+1])
        window.show()
        QTimer.singleShot(1300,lambda:verify_traffic(window,app,target))
        return app.exec()
    if '--verify-3d' in sys.argv:
        from acceptance3d import verify_window
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-3d')+1]);window.show()
        QTimer.singleShot(1800,lambda:verify_window(window,app,target))
        return app.exec()
    if '--verify-study' in sys.argv:
        from study_acceptance import verify_study
        from PySide6.QtCore import QTimer
        target = Path(sys.argv[sys.argv.index('--verify-study') + 1])
        window.show()
        QTimer.singleShot(150, lambda: verify_study(window, app, target))
        return app.exec()
    if '--verify-visual' in sys.argv:
        from visual_acceptance import verify_visual
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-visual')+1]);window.show()
        QTimer.singleShot(1500,lambda:verify_visual(window,app,target))
        return app.exec()
    if '--verify-closeups' in sys.argv:
        from closeup_acceptance import verify_closeups
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-closeups')+1]);window.show()
        QTimer.singleShot(1500,lambda:verify_closeups(window,app,target))
        return app.exec()
    if '--verify-startup' in sys.argv:
        from startup_acceptance import verify_startup
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-startup')+1]);window.show()
        QTimer.singleShot(1500,lambda:verify_startup(window,app,target))
        return app.exec()
    if '--verify-update' in sys.argv:
        from update_acceptance import verify_update
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-update')+1]);window.show()
        QTimer.singleShot(1500,lambda:verify_update(window,app,target))
        return app.exec()
    if '--verify-interaction' in sys.argv:
        from interaction_acceptance import verify_interaction
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-interaction')+1]);window.show()
        QTimer.singleShot(1500,lambda:verify_interaction(window,app,target))
        return app.exec()
    if '--verify-product' in sys.argv:
        from product_acceptance import verify_product
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-product')+1]);window.show()
        QTimer.singleShot(1200,lambda:verify_product(window,app,target))
        return app.exec()
    if '--verify-product-runtime' in sys.argv:
        from product_runtime_acceptance import verify_product_runtime
        from PySide6.QtCore import QTimer
        target=Path(sys.argv[sys.argv.index('--verify-product-runtime')+1]);window.show()
        QTimer.singleShot(1200,lambda:verify_product_runtime(window,app,target))
        return app.exec()
    if '--export-report' in sys.argv:
        window.export_to(Path(sys.argv[sys.argv.index('--export-report')+1]));window.close();return 0
    window.show()
    if '--ui-check' in sys.argv:
        from PySide6.QtCore import QTimer
        def capture():
            target=Path(sys.argv[sys.argv.index('--ui-check')+1]);target.parent.mkdir(parents=True,exist_ok=True)
            window.grab().save(str(target));app.quit()
        QTimer.singleShot(1800,capture)
    return app.exec()


if __name__=='__main__':
    try:
        sys.exit(main())
    except Exception:
        import traceback
        from locations import SOFTWARE_HOME
        folder=SOFTWARE_HOME/'日志';folder.mkdir(parents=True,exist_ok=True)
        file=folder/'desktop_crash.txt';file.write_text(traceback.format_exc(),encoding='utf8')
        if not any(flag in sys.argv for flag in ['--ui-check','--worker','--verify-3d','--verify-startup','--verify-update','--verify-interaction','--verify-closeups','--verify-visual','--verify-product','--verify-product-runtime','--verify-study','--verify-traffic-v5','--verify-road-rules','--verify-replay-monitor','--verify-history','--verify-incidents','--verify-ordinary-mcf','--verify-eta-validation','--verify-operations-charts','--verify-workflow','--verify-resource-decision','--verify-vehicle-conditions','--verify-shovel-yard']):
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,'启动失败，诊断已保存至：'+str(file),'矿山运营决策工作台',0)
        sys.exit(1)
