"""Shared finite pixel-read session with binary preference and JSON fallback."""
from time import perf_counter
from ..femtoapi_transport import ReadOnlyFemtoAPI
from .client import open_reader, FemtoAPIBusy


class RawPixels:
    def __init__(self,api,unit,base):
        self.api=api;self.unit=unit;self.base=base;self.binary=None;self.file_uuid=None
        self.started=perf_counter();self.values=0;self.read_seconds=0.;self.calls=0
        if type(api) is ReadOnlyFemtoAPI:
            self.file_uuid=api.query('getFileMetadata',unit.split(',')[0]).get('uuid')
            if not self.file_uuid:raise ValueError('A pinned file UUID is required for binary reads')
            self.binary,self.transport=open_reader(api,unit,base,self.file_uuid)
        else:self.transport='JSON (custom API adapter)'

    def read(self,handle,origin,counts,dtype):
        if handle.rsplit(',',1)[0]!=self.unit:raise ValueError('Pixel channel is outside the pinned recording')
        origin=list(map(int,origin.split(','))) if isinstance(origin,str) else list(origin)
        counts=list(map(int,counts.split(','))) if isinstance(counts,str) else list(counts)
        tick=perf_counter()
        try:
            if self.binary is not None:
                try:return self.binary.read_raw(handle,origin,counts,dtype)
                except FemtoAPIBusy:raise
                except TimeoutError:
                    self.binary.close();self.binary=None
                    raise
                except (OSError,EOFError,TimeoutError):
                    self.binary.close();self.binary=None;self.transport='JSON fallback after binary disconnect'
            return self.api.query('readRawChannelDataJSON',handle,','.join(map(str,origin)),','.join(map(str,counts)))
        finally:
            from math import prod
            self.read_seconds+=perf_counter()-tick;self.values+=prod(counts);self.calls+=1

    def verify(self):
        if self.file_uuid is not None:
            if self.api.query('getFileMetadata',self.unit.split(',')[0]).get('uuid')!=self.file_uuid:
                raise ValueError('Source file identity changed during pixel transfer')
            if self.api.unit_metadata(self.unit,'BaseUnitMetadata')!=self.base:
                raise ValueError('Source metadata changed during pixel transfer')
        if self.binary is not None:
            if (self.binary.query('getFileMetadata',self.unit.split(',')[0])['result'].get('uuid')!=self.file_uuid
                    or self.binary.query('getUnitMetadata',self.unit,'BaseUnitMetadata')['result']!=self.base):
                raise ValueError('Binary source identity/state changed during pixel transfer')

    def close(self):
        if self.binary is not None:self.binary.close();self.binary=None

    def diagnostics(self):
        return dict(transport=self.transport,pixelReadCalls=self.calls,requestedValues=self.values,
                    readSeconds=self.read_seconds,totalSeconds=perf_counter()-self.started)

    def __enter__(self):return self
    def __exit__(self,*args):self.close()
