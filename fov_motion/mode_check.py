"""Readback-only hardware/lightpath gate; never switches a microscope mode.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
class ModeChangeRequired(RuntimeError):pass
class PreflightModeChangeRequired(ModeChangeRequired):pass


def require_ao2p(snapshot):
    if snapshot.get('hardwareMode',{}).get('ao2pConfirmed') is not True:
        raise ModeChangeRequired('Switch the microscope hardware/lightpath back to AO 2P mode in MES before matching. Python will not switch it.')
