"""Provisional acquisition-time reads, separate from final scientific results.

An advertised dimension is not a committed-frame watermark. Retain a bounded
prefix while recording, then compare it against the full final verified read.
Never publish active pixels as QC or skip the final identity/geometry checks.
"""
from copy import deepcopy
import json
from weakref import WeakKeyDictionary
import numpy as np
from ..reader import check_cancel
from ..femtoapi_binary.client import open_reader

CAPTURES=WeakKeyDictionary()
MAX_BYTES=32*1024*1024
SLAB_VALUES=262144


def clear(repository):CAPTURES.pop(repository,None)


def grab(unit,repository,cancel,channel='UG',progress=None):
    emit=progress or (lambda n,t:None)
    with repository.lock:
        check_cancel(cancel)
        api=repository.api
        if not repository.connected or api is None:raise ConnectionError('FemtoAPI disconnected')
        expected=json.loads(unit.attributes['FemtoAPIFileMetadataJSON'])['uuid']
        file_handle=unit.api_handle.split(',')[0]
        if api.query('getFileMetadata',file_handle).get('uuid')!=expected:raise ValueError('Active file identity changed')
        base=api.unit_metadata(unit.api_handle,'BaseUnitMetadata')
        if base.get('uuid')!=unit.api_unit_uuid:raise ValueError('Active recording identity changed')
        if base.get('isBeingRecorded') is not True:return 'Recording ended; waiting for finalized data'
        dims=base.get('logicalDimSizes',[])
        if (unit.method not in (6,8) or len(dims) not in (2,3) or (len(dims)==2 and unit.method!=6)
                or any(type(n) is not int or n<1 for n in dims)):return 'Recording; waiting for readable frame dimensions'
        pixels=int(np.prod(dims[:-1]))
        if pixels>1_000_000:raise ValueError('Active frame exceeds the bounded reader size')
        descriptors=api.unit_metadata(unit.api_handle,'ChannelInfo').get('channels',[])
        chosen=[c for c in descriptors if c.get('name')==channel]
        if len(chosen)!=1 or chosen[0].get('dataType') not in ('uint16','double'):raise ValueError('Active channel descriptor unavailable')
        desc=chosen[0]
        if type(desc.get('channelIdx')) is not int or desc['channelIdx']<0:raise ValueError('Invalid channel identity')
        key=(id(api),expected,unit.api_handle,unit.api_unit_uuid,channel)
        signature=json.dumps(dict(spatial=dims[:-1],channel=desc,interval=base.get('tStepInMs'),origin=base.get('t0InMs'),method=base.get('methodType')),sort_keys=True)
        capture=CAPTURES.get(repository)
        if capture is None or capture['key']!=key or capture['signature']!=signature:
            capture=dict(key=key,signature=signature,samples=0,chunks=[],bytes=0,channel=deepcopy(desc));CAPTURES[repository]=capture
        first=capture['samples'];available=dims[-1]
        message=f'Grabbing {channel} during recording: {first} samples retained / {available} API-exposed'
        if first>=available:return message+'; waiting for more exposed samples'
        itemsize=2 if desc['dataType']=='uint16' else 8
        size=min(available-first,max(1,SLAB_VALUES//pixels),(MAX_BYTES-capture['bytes'])//(pixels*itemsize))
        if size<1:return message+'; provisional memory limit reached'
        origins=[0]*(len(dims)-1)+[first];counts=dims[:-1]+[size]
        emit(1,message)
        binary=None
        try:
            binary,_=open_reader(api,unit.api_handle,base,expected)
            check_cancel(cancel)
            if binary is None:return 'Recording; fast binary reader unavailable, deferring pixel transfer until completion'
            raw=binary.read_raw(unit.api_handle+','+str(desc['channelIdx']),origins,counts,desc['dataType'])
            array=np.asarray(raw)
            if array.ndim!=1 or array.size!=size*pixels or array.dtype.kind not in 'iuf' or not np.isfinite(array).all():raise ValueError('Active slab is incomplete; waiting for the next catalog update')
            if desc['dataType']=='uint16' and (array.min()<0 or array.max()>65535 or not np.equal(array,np.floor(array)).all()):raise ValueError('Invalid active uint16 samples')
            after=api.unit_metadata(unit.api_handle,'BaseUnitMetadata')
            if (after.get('uuid')!=unit.api_unit_uuid or after.get('logicalDimSizes',[])[:-1]!=dims[:-1]
                    or after.get('logicalDimSizes',[0])[-1]<first+size
                    or api.unit_metadata(unit.api_handle,'ChannelInfo').get('channels')!=descriptors
                    or api.query('getFileMetadata',file_handle).get('uuid')!=expected):
                clear(repository);raise ValueError('Acquisition identity/layout changed during provisional read')
            saved=array.astype('<u2' if desc['dataType']=='uint16' else '<f8').reshape(size,pixels).copy()
            capture['chunks'].append((first,saved));capture['samples']+=size;capture['bytes']+=saved.nbytes
            return f'Grabbing {channel} during recording: {capture["samples"]} samples retained / {available} API-exposed (provisional)'
        finally:
            if binary is not None:binary.close()


def verification(repository,unit,channel):
    capture=CAPTURES.get(repository)
    if capture is None:return None
    key=capture['key']
    if key[0]!=id(repository.api) or key[2:]!=(unit.api_handle,unit.api_unit_uuid,channel):return None
    return dict(capture=capture,checked=0,matches=True)


def compare(state,first,block):
    if state is None:return
    flat=block.reshape(len(block),-1)
    for offset,raw in state['capture']['chunks']:
        start=max(first,offset);end=min(first+len(flat),offset+len(raw))
        if end>start:
            a=flat[start-first:end-first];b=raw[start-offset:end-offset]
            state['matches']=state['matches'] and a.shape==b.shape and np.array_equal(a,b)
            state['checked']+=end-start
