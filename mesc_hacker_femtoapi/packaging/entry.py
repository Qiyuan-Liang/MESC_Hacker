# Mandatory: Do not modify ANY existing MES program, code, or installation file.
import sys
from pathlib import Path

if getattr(sys,'frozen',False):
    project=Path(sys._MEIPASS)/'project'
    sys.path[:0]=[str(project/'mesc_hacker_femtoapi/src'),str(project)]

def build_check():
    import json
    import subprocess
    from scipy.io import loadmat
    from scipy.optimize import minimize
    from fov_motion.live_factory import lazy_services
    from roi_relocation.mes_config import MesMatchedRoiConfig,MesCellMapRoiConfig
    from mesc_reader_app.femtoapi_transport import WHEEL
    from control_v5.controller import ROOT as CONTROL_ROOT
    from mesc_reader_app.femto_window import FemtoMainWindow
    from mesc_reader_app import DISPLAY_NAME
    from mesc_reader_app.femtoapi_binary.client import helper_command
    from PySide6.QtWidgets import QApplication
    from websocket import create_connection
    assert callable(create_connection)
    assert CONTROL_ROOT==project/'control_v5'
    assert (project/'control_v5/mes_native_stack_1132.m').is_file()
    assert (project/'control_v5'/MesMatchedRoiConfig.dispatcher).is_file()
    for name in (MesCellMapRoiConfig.dispatcher,'prepare_native_pattern_1217.m','mes_live_readout_1217.m'):
        assert (project/'control_v5'/name).is_file()
    app=QApplication([]);w=FemtoMainWindow(viewer_only=True);w.connection_timer.stop()
    assert w.windowTitle()==f'{DISPLAY_NAME} · Viewer only'
    from mesc_reader_app.cell_map.window import CellMapWindow
    from mesc_reader_app.cell_map.manager import PatternManager
    from control_v5.controller import MesController
    from mesc_reader_app import femtoapi_transport
    assert MesController._reader() is femtoapi_transport
    cell_map=CellMapWindow()
    assert cell_map.match_fov_button.text()=='Match FOV'
    assert cell_map.export_mes_button.text()=='Export to MES'
    assert not cell_map.match_fov_button.isEnabled() and not cell_map.export_mes_button.isEnabled()
    cell_map.close()
    assert w.cell_map_button.text()=='Cell Map'
    w.close();app.quit()
    binary_check=None
    if sys.platform=='win32':
        command=helper_command();assert command
        completed=subprocess.run(command+['--self-test'],capture_output=True,text=True,timeout=20,
                                 creationflags=subprocess.CREATE_NO_WINDOW,check=True)
        binary_check=json.loads(completed.stdout)
        assert binary_check['passed'] and binary_check['connected'] is False
    (Path(sys.executable).parent/'build-check.json').write_text(json.dumps(dict(passed=True,title=DISPLAY_NAME,hardwareActions=False,binaryHelper=binary_check)))

if __name__ == "__main__":
    if '--build-check' in sys.argv:
        try:build_check()
        except Exception:
            import traceback
            (Path(sys.executable).parent/'build-check-error.txt').write_text(traceback.format_exc())
            sys.exit(1)
    else:
        from mesc_reader_app.app import main
        main()

