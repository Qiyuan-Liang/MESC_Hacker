"""Bounded selected-channel ROI means from an inactive FemtoAPI recording.
No reference images, HDF5 source handles, native commands or active-unit reads.
"""
from collections import OrderedDict
from dataclasses import replace
from time import perf_counter
from weakref import WeakKeyDictionary, ref
import json
from copy import deepcopy
from contextlib import ExitStack
import numpy as np
from ..femtoapi_source import native_attributes, preview_rois
from ..femtoapi_transport import validate_recording
from ..reader import check_cancel, mean_traces
from .roi_geometry import recorded_roi

_CACHES=WeakKeyDictionary()
CACHE_BYTES=64*1024*1024
SLAB_VALUES=262144


def read_traces(unit,repository,cancel,channel='UG',progress=None,*,binary_only=False):
    from .engine import Recording, RecordingPending
    emit=progress or (lambda value,text:None)
    start=perf_counter();timings={};audit_start=len(getattr(repository.api,'audit',[])) if repository.api else 0
    def stage(value,text):check_cancel(cancel);emit(value,text)
    with repository.lock, ExitStack() as resources:
        stage(1,'Verifying recording identity and inactive state')
        api=repository.api
        if not repository.connected or api is None:raise ConnectionError('Connect FemtoAPI before reading this recording.')
        file_info=json.loads(unit.attributes['FemtoAPIFileMetadataJSON']);file_handle=unit.api_handle.split(',')[0]
        if not file_info.get('uuid') or not unit.api_unit_uuid:raise ValueError('File and recording UUIDs are required for QC.')
        def file_check():
            if api.query('getFileMetadata',file_handle).get('uuid')!=file_info.get('uuid'):
                raise ValueError('MESc file UUID changed; refresh the browser.')
        def base_check(base):
            if base.get('uuid')!=unit.api_unit_uuid:raise ValueError('Recording UUID changed; refresh the browser.')
            if base.get('isBeingRecorded') is not False:
                raise RecordingPending(f'MESc still marks {unit.title} ({unit.api_handle}) as recording or unfinished. No pixels were read. Select a completed recording; stopped MES controls alone do not finalize this API entry.')
        file_check();base=api.unit_metadata(unit.api_handle,'BaseUnitMetadata');base_check(base)
        dims=base.get('logicalDimSizes',[])
        if not dims or dims[-1]<=1:raise RecordingPending('Waiting for recorded temporal samples.')
        x,y,z=validate_recording(base);rank=len(dims)
        if unit.method not in (6,8) or (rank==2 and unit.method!=6):raise ValueError('Fast QC supports Line/Chessboard temporal layouts only.')
        def scientific_metadata():
            result={}
            for name in ('ChannelInfo','CoordinateMap','MultiRoiProtocol','Roi'):
                try:value=api.unit_metadata(unit.api_handle,name)
                except ValueError:
                    if name!='Roi':raise
                    value=None
                if value is not None:result[name]=deepcopy(value)
            return result
        metadata=scientific_metadata()
        if not all(isinstance(metadata.get(k),dict) for k in ('ChannelInfo','CoordinateMap','MultiRoiProtocol')):
            raise ValueError('Required channel/ROI geometry metadata is missing.')
        attrs=native_attributes(base)
        if attrs['MethodType']!=unit.method:raise RecordingPending('Scan layout changed since the catalog read; waiting for refresh.')
        spatial=replace(unit,attributes=attrs,rois=[],measurement_rois=[],warnings=[])
        preview_rois(spatial,metadata)
        if not spatial.rois:raise ValueError('Recorded ROI geometry unavailable: '+'; '.join(spatial.warnings))
        descriptors=metadata['ChannelInfo'].get('channels',[])
        chosen=[c for c in descriptors if c.get('name')==channel]
        if len(chosen)!=1:raise ValueError(f'Require exactly one {channel} channel descriptor.')
        desc=chosen[0];index=desc.get('channelIdx');dtype=desc.get('dataType');conversion=desc.get('conversion',{})
        if type(index) is not int or index<0 or dtype not in ('uint16','double'):raise ValueError('Unsupported raw channel descriptor.')
        if conversion.get('type')!='LinearMapping':raise ValueError('Unsupported intensity conversion; no guessed scaling.')
        scale,offset=float(conversion['scale']),float(conversion['offset'])
        if not np.isfinite([scale,offset]).all():raise ValueError('Nonfinite channel calibration.')
        interval=float(base.get('tStepInMs',0));origin=float(base.get('t0InMs',0))
        if not np.isfinite([interval,origin]).all() or interval<=0:raise ValueError('Missing temporal sampling calibration.')
        # Pin scientific metadata too, so even cache hits have current provenance.
        fingerprint=json.dumps(dict(base=base,metadata=metadata),sort_keys=True)
        key=(file_info.get('uuid'),unit.api_unit_uuid,unit.api_handle,channel,fingerprint)
        context=_CACHES.get(repository)
        if context is None or context[0]() is not api:
            cache=OrderedDict();_CACHES[repository]=(ref(api),cache)
        else:cache=context[1]
        timings['metadata_seconds']=perf_counter()-start
        if key in cache:
            stage(75,'Converting: using verified ROI trace cache')
            cached=cache.pop(key);cache[key]=cached
            after=api.unit_metadata(unit.api_handle,'BaseUnitMetadata');base_check(after);file_check()
            if after!=base or scientific_metadata()!=metadata:raise RecordingPending('Recording metadata changed while validating cached traces.')
            timings.update(cache_hit=True,total_seconds=perf_counter()-start,api_calls=len(getattr(api,'audit',[]))-audit_start)
            _record_timing(repository,timings)
            return Recording(unit.title,cached[0],cached[1],list(cached[2]),cached[3],
                             [recorded_roi(r,channel) for r in spatial.rois])
        from ..femtoapi_binary.client import open_reader, FemtoAPIBusy
        stage(3,'Connecting fast binary data reader')
        try:binary,transport=open_reader(api,unit.api_handle,base,file_info['uuid'])
        except FemtoAPIBusy as exc:raise RecordingPending('MESc is busy; yielding data access.') from exc
        if binary is not None:resources.callback(binary.close)
        if binary_only and binary is None:
            raise ConnectionError('Automatic QC requires the binary reader; no JSON pixel fallback was sent.')
        timings['transport']=transport
        def raw_read(origins,counts):
            nonlocal binary
            if binary is not None:
                try:return binary.read_raw(unit.api_handle+','+str(index),origins,counts,dtype)
                except FemtoAPIBusy as exc:raise RecordingPending('MESc is busy; yielding data access.') from exc
                except TimeoutError:
                    binary.close();binary=None
                    raise
                except (OSError,EOFError,TimeoutError):
                    binary.close();binary=None
                    if binary_only:raise
                    timings['transport']='JSON fallback after binary disconnect'
                    stage(5,'Binary connection interrupted; continuing through JSON')
            return api.query('readRawChannelDataJSON',unit.api_handle+','+str(index),','.join(map(str,origins)),','.join(map(str,counts)))
        samples=y if rank==2 else z;spatial_y=1 if rank==2 else y
        from .active_capture import verification, compare, clear
        provisional=verification(repository,unit,channel)
        if provisional is not None:
            stage(5,f'Verifying completed data against {provisional["capture"]["samples"]} provisional samples grabbed during recording')
        count=max(1,SLAB_VALUES//(x*spatial_y));values=np.empty((samples,len(spatial.rois)),float)
        transfer=convert=0.;first_raw=None
        stage(5,f'Transferring {channel}: 0 / {samples} samples')
        for first in range(0,samples,count):
            check_cancel(cancel);size=min(count,samples-first)
            origins=[0,first] if rank==2 else [0,0,first]
            counts=[x,size] if rank==2 else [x,y,size]
            tick=perf_counter();raw=raw_read(origins,counts);transfer+=perf_counter()-tick
            tick=perf_counter();array=np.asarray(raw)
            if array.ndim!=1 or array.size!=size*x*spatial_y or array.dtype.kind not in 'iuf' or not np.isfinite(array).all():raise ValueError('Invalid pixel slab shape/type/values.')
            if dtype=='uint16' and (array.min()<0 or array.max()>65535 or not np.equal(array,np.floor(array)).all()):raise ValueError('Raw values do not fit uint16.')
            block=array.reshape(size,spatial_y,x)
            compare(provisional,first,block)
            if first==0:first_raw=block[0].copy()
            stage(5+int(65*(first+size)/samples),f'Converting {channel}: {first+size} / {samples} samples to ROI means')
            calibrated=block.astype(float)*scale+offset
            values[first:first+size]=mean_traces(calibrated,spatial.rois);convert+=perf_counter()-tick
            stage(5+int(65*(first+size)/samples),f'Transferring {channel}: {first+size} / {samples} samples')
        stage(72,'Verifying transferred layout and final recording metadata')
        # Independent first-frame row/column proofs, as in the established snapshot path.
        row=min(1,spatial_y-1);col=min(1,x-1);w=min(11,x);h=min(13,spatial_y)
        if rank==2:
            ro,rc=[0,0],[w,1];co,cc=[col,0],[1,1]
        else:ro,rc=[0,row,0],[w,1,1];co,cc=[col,0,0],[1,h,1]
        read=lambda o,c:np.asarray(raw_read(o,c))
        if not np.array_equal(first_raw[row,:w],read(ro,rc)) or not np.array_equal(first_raw[:h,col],read(co,cc)):
            raise ValueError('Row/column slab comparison failed; layout is unverified.')
        after_metadata=scientific_metadata()
        after=api.unit_metadata(unit.api_handle,'BaseUnitMetadata');base_check(after);file_check()
        if after!=base or after_metadata!=metadata:raise RecordingPending('Recording/ROI/channel metadata changed during QC read.')
        if binary is not None:
            if binary.query('getUnitMetadata',unit.api_handle,'BaseUnitMetadata')['result']!=base or binary.query('getFileMetadata',file_handle)['result'].get('uuid')!=file_info['uuid']:
                raise RecordingPending('Binary recording identity/state changed during QC read.')
        time=(origin/1000+np.arange(samples)*(interval/1000))*1000;names=[f'ROI{r.number}_{channel}' for r in spatial.rois]
        source=json.dumps(dict(fileUuid=file_info.get('uuid'),unitUuid=unit.api_unit_uuid,handle=unit.api_handle),sort_keys=True)
        result=Recording(unit.title,time,values,names,source,
                         [recorded_roi(r,channel) for r in spatial.rois]);result.validate()
        time.setflags(write=False);values.setflags(write=False)
        size=time.nbytes+values.nbytes
        if size<=CACHE_BYTES:
            while cache and (len(cache)>=16 or sum(c[0].nbytes+c[1].nbytes for c in cache.values())+size>CACHE_BYTES):cache.popitem(last=False)
            cache[key]=(time,values,tuple(names),source)
        timings.update(cache_hit=False,transfer_seconds=transfer,conversion_seconds=convert,total_seconds=perf_counter()-start,
                       raw_values=samples*x*spatial_y,trace_values=values.size,api_calls=len(getattr(api,'audit',[]))-audit_start)
        if provisional is not None:
            timings.update(acquisition_prefetched_samples=provisional['capture']['samples'],
                           acquisition_prefix_verified=bool(provisional['matches'] and provisional['checked']==provisional['capture']['samples']))
            clear(repository)
        _record_timing(repository,timings)
        stage(75,f'Converting complete: {len(names)} {channel} ROI traces')
        return result


def _record_timing(repository,timings):
    # In-memory diagnostics; release benchmark receipts are saved explicitly.
    repository.spike_qc_last_read_timings=dict(timings)
