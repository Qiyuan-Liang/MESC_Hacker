"""Operator presets transcribed from the supplied standalone screenshots."""
from copy import deepcopy
from .engine import DEFAULTS

NAMES=('Default','Microzone','1 PC','Customize')

def preset(name):
    p=dict(DEFAULTS)
    result=dict(params=p,baseline=dict(method='Median',window_ms=30.,percentile=20.),
                frames=3,frame_mode='Rolling average',channel='UG')
    if name in ('Microzone','1 PC'):
        result['baseline']['window_ms']=100. if name=='Microzone' else 50.
        result['frames']=3 if name=='Microzone' else 4
        p.update(CS_HIGH_CUT_HZ=0. if name=='Microzone' else 150.,
                 CS_THRESHOLD_SIGMA=4. if name=='Microzone' else 6.,
                 SS_THRESHOLD_SIGMA=0. if name=='Microzone' else 3.,
                 TEMPLATE_CS_SIGMA=20.,TEMPLATE_SS_SIGMA=5. if name=='Microzone' else 6.,
                 SS_MAX_FWHM_MS=4.)
    elif name!='Default':raise ValueError('Unknown built-in preset')
    return deepcopy(result)

def signature(settings):
    """Channel/table/view choices do not change a detection preset."""
    return {k:deepcopy(settings[k]) for k in ('params','baseline','frames','frame_mode')}

def identify(settings):
    value=signature(settings)
    return next((n for n in NAMES[:-1] if signature(preset(n))==value),'Customize')
