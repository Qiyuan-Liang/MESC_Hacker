"""Read-only MESc catalog and private image snapshots for the copied browser.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
No live file is opened with h5py. All HDF5 writes below create new project-owned
cache files exclusively. No API acquisition, motion, save, edit or delete call.
"""
from __future__ import annotations

from dataclasses import replace
from copy import deepcopy
import json
from pathlib import Path
import re
from threading import RLock
import uuid
from time import monotonic

import h5py
import numpy as np

from .femtoapi_transport import PROJECT_ROOT, ReadOnlyFemtoAPI, download_recording, normalize_handle
from .femtoapi_binary.client import FemtoAPIBusy
from .models import MeasurementUnit, LogicalDatasetLayout
from .reader import MODES, ADAPTERS, analysis_rois, check_cancel, index_file, load_unit


def method_number(value):
    if type(value) is int:
        return value
    key = re.sub(r"[^a-z0-9]", "", str(value).lower())
    special={'multiROIPointScan':5,'multiROILineScan':6,'multiROIMultiLineScan':7,
        'multiROIChessboard':8,'multiROIChessboardScan':8,'multiROITransverseRibbon':9,
        'multiROILongitudinalRibbon':10,'multiROIMultiCube':11,'multiROISnake':12}
    aliases={k.lower():v for k,v in special.items()}
    if key in aliases:return aliases[key]
    return {re.sub(r"[^a-z0-9]", "", name.lower()): n for n, name in MODES.items()}.get(key, -1)


def native_attributes(base):
    """Keep raw metadata too; translate only known native reader conventions."""
    attrs = {key[0].upper() + key[1:]: value for key, value in base.items() if key}
    attrs["MethodType"] = method_number(base.get("methodType"))
    role = base.get("imageRole", "unknown")
    roles = {"measurement": 0, "background": 1, "reference": 1, "motionCorrection": 2}
    attrs["ImageRole"] = role if type(role) is int else roles.get(role, 99)
    attrs["ImageRoleDebugString"] = str(role)
    attrs["FemtoAPIBaseMetadataJSON"] = json.dumps(base)
    attrs["FemtoAPIReadOnly"] = True
    return attrs


def set_attributes(group, attrs):
    for name, value in attrs.items():
        if value is None:
            continue
        if isinstance(value, dict):
            value = json.dumps(value)
        elif isinstance(value, list):
            array = np.asarray(value)
            value = array if array.dtype.kind in "biuf" else json.dumps(value)
        group.attrs[name] = value


def preview_rois(unit, metadata):
    """Parse spatial metadata with the validated adapter, without trial datasets.

    The temporary logical layout describes the recorded packed ROI frame only;
    the returned reference-only unit keeps layout=None and cannot read traces.
    """
    if unit.method not in (6, 8):
        unit.warnings.append('ROI overlay metadata adapter is not validated for this special-scan mode.')
        return
    try:
        dims=unit.attributes.get('LogicalDimSizes')
        if not isinstance(dims,list) or len(dims) not in (2,3) or any(type(n) is not int or n<1 for n in dims):
            raise ValueError('Invalid or oversized packed ROI frame dimensions')
        if len(dims)==2 and unit.method==6:
            width,height,samples=dims[0],1,dims[1]
        elif len(dims)==3:
            width,height,samples=dims
        else:
            raise ValueError('Unsupported packed ROI frame rank')
        if width*height>1_000_000:raise ValueError('Oversized packed ROI frame dimensions')
        attrs=dict(unit.attributes)
        for item,alias in (('CoordinateMap','CoordinateMapJSON'),('MultiRoiProtocol','MultiROIProtocolJSON'),('Roi','ROIJSON')):
            if item in metadata:attrs[alias]=json.dumps(metadata[item])
        spatial=replace(unit,attributes=attrs,layout=LogicalDatasetLayout(1 if unit.method==6 else 0,samples,height,width,'T'))
        measured=ADAPTERS[unit.method].geometry(spatial)
        spatial.measurement_rois=measured;spatial.rois=analysis_rois(spatial)
        unit.attributes=attrs;unit.measurement_rois=measured;unit.rois=spatial.rois
    except (ValueError,KeyError,IndexError,TypeError) as exc:
        unit.warnings.append('ROI overlay metadata unavailable: '+str(exc))


def write_cached_unit(out,path,attrs,manifest,directory):
    """Write fetched arrays only into the private snapshot, never the source file."""
    group=out.require_group(path);set_attributes(group,attrs)
    channels={c['channelIdx']:c for c in manifest['metadata'].get('ChannelInfo',{}).get('channels',[])}
    for entry in manifest['channels']:
        name='Channel_'+str(entry['index']);pixels=np.load(directory/entry['file'],allow_pickle=False)
        # Canonical Line snapshots have (singleton spatial Y, time, packed X).
        # Rank-2 native data already exports in that form; rank-3 temporal Z
        # exports need the historical transpose. Never transpose time to space.
        if attrs.get('MethodType')==6 and len(attrs.get('LogicalDimSizes',[]))!=2:
            pixels=pixels.transpose(1,0,2)
        group.create_dataset(name,data=pixels,compression='gzip',compression_opts=1)
        c=channels[entry['index']];conversion=c.get('conversion',{})
        group.attrs[name+'_Name']=entry['name'];group.attrs[name+'_Conversion_Type']=1 if conversion.get('type')=='LinearMapping' else 99
        if conversion.get('type')=='LinearMapping':
            group.attrs[name+'_Conversion_ConversionLinearScale']=conversion['scale'];group.attrs[name+'_Conversion_ConversionLinearOffset']=conversion['offset']


class ApiSource:
    read_only = True
    is_femtoapi = True

    def __init__(self, repository, file_info, source):
        self.repository = repository
        self.file_info = file_info
        self.source = source
        self.path = source  # Virtual UI identity; never opened as the live file.
        self.units = []
        self.source_signature = None
        self.removed_backups = []

    def close(self):
        # Closing this tree source never closes a file or session in MESc.
        pass


class FemtoRepository:
    def __init__(self, factory=ReadOnlyFemtoAPI):
        self.factory = factory
        self.api = None
        self.connected = False
        self.lock = RLock()
        self.sources = {}
        self.preview_cache = {}
        self.reference_cache = {}
        self.cache = {}
        self.catalog_signature = None
        self.discovery = None
        self.root = PROJECT_ROOT / "runtime" / ("femtoapi_sources_" + uuid.uuid4().hex)
        self.root.mkdir(parents=True, exist_ok=False)

    def _analysis_roi_cache_current(self, unit):
        """Analysis polygons can change without BaseUnitMetadata changing."""
        key=(unit.api_handle,unit.api_unit_uuid)
        cached=self.cache.get(key) or self.preview_cache.get(key)
        if unit.method not in (6,8) or cached is None or not self.connected or self.api is None:return True
        try:current=self.api.unit_metadata(unit.api_handle,'Roi')
        except ValueError:current=None  # Optional analysis metadata may be absent.
        previous=json.loads(cached.attributes.get('ROIJSON','null'))
        if current==previous:return True
        self.cache.pop(key,None);self.preview_cache.pop(key,None)
        return False

    _chessboard_roi_cache_current = _analysis_roi_cache_current  # Existing module callers.

    def refresh(self, cancel=None, progress=None, *, only_changes=False, _catalog=None):
        with self.lock:
            check_cancel(cancel)
            try:
                if self.api is None:
                    self.api = self.factory().connect()
                catalog = _catalog if _catalog is not None else (self.api.inventory(cancel) if type(self.api) is ReadOnlyFemtoAPI else self.api.inventory())
                check_cancel(cancel)
                signature=json.dumps(catalog,sort_keys=True)
                roi_changed=set()
                if only_changes and _catalog is None:
                    present={(u['handle'],u['base'].get('uuid')) for f in catalog for u in f['units'] if u['base'].get('isBeingRecorded') is False}
                    for holder in self.sources.values():
                        for u in holder.units:
                            check_cancel(cancel)
                            if (u.api_handle,u.api_unit_uuid) in present and not self._analysis_roi_cache_current(u):
                                roi_changed.add((u.api_handle,u.api_unit_uuid))
                if only_changes and signature==self.catalog_signature and not roi_changed:return None
                old_sources=self.sources
                sources = {}
                for entry in catalog:
                    info = deepcopy(entry["metadata"])
                    file_handle = normalize_handle(info["handle"], 1)
                    token = re.sub(r"[^a-zA-Z0-9_-]", "_", str(info.get("uuid", file_handle)))
                    name = re.sub(r'[<>:"/\\|?*]', "_", str(info.get("path", "MESc.mesc")).replace("\\", "/").split("/")[-1])
                    source = (self.root / token / (name or "MESc.mesc")).resolve()
                    holder = ApiSource(self, info, source)
                    for record in entry["units"]:
                        base = deepcopy(record["base"])
                        handle = normalize_handle(record["handle"], 3)
                        _, session, number = map(int, handle.split(","))
                        attrs = native_attributes(base)
                        attrs["FemtoAPIHandle"] = handle
                        attrs['FemtoAPICatalogOnly'] = True
                        attrs["FemtoAPIFileMetadataJSON"] = json.dumps(info)
                        method = attrs["MethodType"]
                        holder.units.append(MeasurementUnit(source, f"/MSession_{session}/MUnit_{number}",
                            session, number, method, MODES.get(method, str(base.get('methodType','Unknown'))),
                            str(base.get("comment", "")), attrs["ImageRole"] != 0, [], attrs,
                            source_file=source, api_handle=handle, api_unit_uuid=base.get("uuid"),
                            source_read_only=True))
                    sources[source] = holder
                if only_changes:
                    unchanged=set()
                    for source,holder in sources.items():
                        old=old_sources.get(source)
                        old_units={u.api_handle:u for u in old.units} if old else {}
                        holder.units=[old_units[u.api_handle] if u.api_handle in old_units and
                            (u.api_handle,u.api_unit_uuid) not in roi_changed and
                            old_units[u.api_handle].api_unit_uuid==u.api_unit_uuid and
                            old_units[u.api_handle].attributes.get('FemtoAPIBaseMetadataJSON')==u.attributes.get('FemtoAPIBaseMetadataJSON')
                            else u for u in holder.units]
                        unchanged.update((u.api_handle,u.api_unit_uuid) for u in holder.units if old_units.get(u.api_handle) is u)
                    self.cache={k:v for k,v in self.cache.items() if k in unchanged}
                    self.preview_cache={k:v for k,v in self.preview_cache.items() if k in unchanged}
                self.sources = sources
                self.catalog_signature=signature
                if not only_changes:
                    self.cache.clear()
                    self.preview_cache.clear();self.reference_cache.clear()
                self.connected = True
                if _catalog is None:
                    from .femtoapi_discovery import CompletedDiscovery
                    self.discovery = CompletedDiscovery(catalog)
                with (self.root / ("catalog_" + uuid.uuid4().hex + ".json")).open("x", encoding="utf-8") as out:
                    json.dump(catalog, out, indent=2)
                return list(sources.values())
            except FemtoAPIBusy:
                raise
            except Exception:
                self.disconnect()
                raise

    def discover_step(self, cancel=None, progress=None, *, paced=False):
        """One paced small query; no complete-catalog rescan or ROI metadata reads."""
        with self.lock:
            if not self.connected or self.api is None or self.discovery is None:
                raise ConnectionError('Connect FemtoAPI before enabling Auto.')
            try:
                started = monotonic()
                catalog = self.discovery.cycle(self.api, cancel) if paced else self.discovery.step(self.api, cancel)
                if catalog is None:return None
                if not paced and monotonic() - started > 1.0:
                    raise TimeoutError('Automatic metadata reply took over one second; Auto paused without retry.')
                return self.refresh(cancel, progress, only_changes=True, _catalog=catalog)
            except FemtoAPIBusy:
                raise
            except Exception:
                self.disconnect()
                raise

    def automatic_ready(self, unit):
        return bool(self.connected and self.discovery and self.discovery.ready(unit))

    def discover_if_idle(self, cancel=None, progress=None):
        """Do not queue metadata behind a bulk API read; CPU analysis may coexist."""
        if not self.lock.acquire(blocking=False):return None
        try:return self.discover_step(cancel, progress, paced=True)
        finally:self.lock.release()

    def defer_automatic_read(self, unit):
        with self.lock:
            if self.discovery:self.discovery.defer(unit)

    def validate_automatic_read(self, unit, cancel=None):
        from .spike_qc.engine import RecordingPending
        with self.lock:
            check_cancel(cancel)
            if not self.connected or self.api is None:
                raise ConnectionError('FemtoAPI disconnected; automatic read stopped.')
            if self.discovery is None or not self.discovery.validate_session(self.api, unit):
                raise RecordingPending('Waiting for finalized inactive data and current session topology.')

    def disconnect(self):
        with self.lock:
            self.connected = False
            self.discovery = None
            if self.api is not None:
                self.api.close()
                self.api = None

    def probe(self):
        with self.lock:
            if not self.connected or self.api is None:
                raise ConnectionError("FemtoAPI is disconnected")
            try:
                return self.api.query("getFileList")
            except Exception:
                self.disconnect()
                raise

    def refresh_unit_state(self, unit, cancel=None):
        """Explicit selected-unit metadata check; no pixels or native actions.

        A catalog can predate completion. Never replace UUIDs or infer completion
        from the microscope GUI, elapsed time, or available dimensions.
        """
        with self.lock:
            check_cancel(cancel)
            if not self.connected or self.api is None:raise ConnectionError('Connect FemtoAPI before checking recording state.')
            holder=self.sources.get(Path(unit.source_file))
            if holder is None:raise ValueError('Source is no longer in the current FemtoAPI catalog.')
            info=self.api.query('getFileMetadata',unit.api_handle.split(',')[0]);check_cancel(cancel)
            if info.get('uuid')!=holder.file_info.get('uuid'):raise ValueError('MESc file identity changed; reconnect the browser.')
            base=self.api.unit_metadata(unit.api_handle,'BaseUnitMetadata');check_cancel(cancel)
            if base.get('uuid')!=unit.api_unit_uuid:raise ValueError('Recording UUID changed; select the recording again after reconnecting.')
            attrs=native_attributes(base)
            attrs.update(FemtoAPIHandle=unit.api_handle,FemtoAPICatalogOnly=True,
                         FemtoAPIFileMetadataJSON=json.dumps(info))
            fresh=replace(unit,file=holder.source,attributes=attrs,comment=str(base.get('comment','')),
                method=attrs['MethodType'],mode=MODES.get(attrs['MethodType'],str(base.get('methodType','Unknown'))),
                channels=[],layout=None,rois=[],measurement_rois=[],viewport=None,reference_path=None,
                metadata={},warnings=[],error=None,motion_curves=[])
            if unit.attributes.get('FemtoAPIBaseMetadataJSON')!=attrs['FemtoAPIBaseMetadataJSON']:
                key=(unit.api_handle,unit.api_unit_uuid);self.cache.pop(key,None);self.preview_cache.pop(key,None)
            holder.units=[fresh if u.api_handle==unit.api_handle and u.api_unit_uuid==unit.api_unit_uuid else u for u in holder.units]
            if self.discovery:self.discovery.accept(('getUnitMetadata',unit.api_handle,'BaseUnitMetadata'),base)
            return fresh

    def materialize(self, unit, cancel=None, progress=None):
        """Fetch selected image data, then use the unchanged scientific reader."""
        with self.lock:
            check_cancel(cancel)
            key = (unit.api_handle, unit.api_unit_uuid)
            self._analysis_roi_cache_current(unit)
            if key in self.cache:
                return load_unit(self.cache[key], cancel)
            if not self.connected or self.api is None:
                raise ConnectionError("Connect FemtoAPI to load this recording; no source file will be opened")
            holder = self.sources.get(Path(unit.source_file))
            if holder is None:
                raise ValueError("Source is no longer in the current FemtoAPI catalog")
            file_handle = unit.api_handle.split(",")[0]
            current_file = self.api.query("getFileMetadata", file_handle)
            if current_file.get("uuid") != holder.file_info.get("uuid"):
                raise ValueError("MESc file identity changed. Refresh FemtoAPI before loading")
            base = self.api.unit_metadata(unit.api_handle, "BaseUnitMetadata")
            if base.get("uuid") != unit.api_unit_uuid:
                raise ValueError("Recording identity changed. Refresh FemtoAPI before loading")
            metadata_only = unit.method not in (1, 2, 6, 8) or base.get("isBeingRecorded") is not False
            warnings = []
            if metadata_only:
                directory = self.root / ("metadata_" + uuid.uuid4().hex)
                directory.mkdir()
                manifest = {"metadata": {"BaseUnitMetadata": base}, "channels": []}
                warnings.append("FemtoAPI metadata only: active/unsupported scan type. API pixel snapshots currently support completed Time Series, Z-stack, Line and Chessboard scans; other modes use the saved-file adapter.")
            else:
                def update(done, total):
                    check_cancel(cancel)
                    if progress:
                        progress(int(90*done/total), f"Reading {unit.title}: {done}/{total} channel planes")
                directory, manifest = download_recording(self.api, unit.api_handle, update,chunk_planes=512 if unit.method in (6,8) else 1,require_viewport=unit.method in (1,2))
                self.last_pixel_transfer=deepcopy(manifest.get('transfer',{}))
                check_cancel(cancel)
                warnings.append("Read-only FemtoAPI snapshot. Ancillary I/O curves are not included. Refresh to read new recordings or metadata.")
            attrs = native_attributes(base)
            # Preserve the API's optional scientific metadata for the original
            # All metadata panel. Missing/unsupported items remain explicit.
            optional_items = ["ReferenceViewport", "ChannelInfo", "Roi", "Points", "Device",
                "AxisControl", "AoSettings", "IntensityCompensation", "CoordinateTuning",
                "Protocol", "MultiRoiProtocol", "RasterScanProtocol", "CurveInfo",
                "FullFrameParams", "Modality", "CameraSettings", "BreakView", "CoordinateMap",
                "VersionInfo", "ViewerParams", "TriggeredActions", "TileScan"]
            unavailable = {}
            for item in optional_items:
                check_cancel(cancel)
                if item in manifest["metadata"]:
                    continue
                try:
                    value = self.api.unit_metadata(unit.api_handle, item)
                    if value is None:
                        unavailable[item] = "No metadata returned"
                    else:
                        manifest["metadata"][item] = value
                except ValueError as failure:
                    unavailable[item] = str(failure)
            after_metadata = self.api.unit_metadata(unit.api_handle, "BaseUnitMetadata")
            if after_metadata.get("uuid") != unit.api_unit_uuid:
                raise ValueError("Recording identity changed during metadata retrieval")
            attrs.update(FemtoAPIHandle=unit.api_handle,
                         FemtoAPIFileMetadataJSON=json.dumps(holder.file_info),
                         FemtoAPICacheWarningsJSON=json.dumps(warnings),
                         FemtoAPIMetadataUnavailableJSON=json.dumps(unavailable))
            if manifest.get('transfer'):attrs['FemtoAPITransferJSON']=json.dumps(manifest['transfer'])
            aliases = {"Roi": "ROIJSON", "MultiRoiProtocol": "MultiROIProtocolJSON", "AoSettings": "AOSettingsJSON"}
            for name, data in manifest["metadata"].items():
                attrs[aliases.get(name, name + "JSON")] = json.dumps(data)
            reference=None
            if base.get('backgroundImagePath'):
                from .registration_source import resolve_reference
                ref_handle=resolve_reference(unit.api_handle,base)
                try:
                    rd,rm=download_recording(self.api,ref_handle)
                    rb=rm['metadata']['BaseUnitMetadata']
                    if rb.get('methodType')!='timeSeries' or rb.get('logicalDimSizes',[0,0,0])[-1]!=1:raise ValueError('Linked reference is not a single frame')
                    ra=native_attributes(rb)
                    for name,data in rm['metadata'].items():ra[name+'JSON']=json.dumps(data)
                    reference=(base['backgroundImagePath'],ra,rm,rd)
                except ValueError as exc:
                    warnings.append('Linked reference could not be cached: '+str(exc))
            if self.api.query('getFileMetadata',file_handle).get('uuid')!=holder.file_info.get('uuid'):raise ValueError('File identity changed while caching data')
            if self.api.unit_metadata(unit.api_handle,'BaseUnitMetadata')!=base:raise ValueError('Source metadata changed while caching data')
            attrs['FemtoAPICacheWarningsJSON']=json.dumps(warnings)
            cache_file = directory / "reader_snapshot.h5"
            with h5py.File(cache_file, "x") as out:
                out.attrs["FemtoAPIPrivateSnapshot"] = True
                out.attrs["SourceFileMetadataJSON"] = json.dumps(holder.file_info)
                write_cached_unit(out,unit.path,attrs,manifest,directory)
                if reference:write_cached_unit(out,*reference)
            cached = next(record for record in index_file(cache_file, cancel) if record.path == unit.path)
            cached = replace(cached, source_file=unit.source_file, api_handle=unit.api_handle,
                             api_unit_uuid=unit.api_unit_uuid, source_read_only=True)
            self.cache[key] = cached
            loaded = load_unit(cached, cancel)
            if metadata_only:
                loaded.error = warnings[0]
            if progress:
                transport=manifest.get('transfer',{}).get('transport','metadata')
                progress(100, f"Loaded {unit.title} through FemtoAPI ({transport}; read only)")
            return loaded

    def preview(self,unit,cancel=None):
        """Completed special scan: only its linked frame and essential metadata.

        Full pixels/optional metadata are deliberately deferred to materialize().
        Full-frame/stack browsing retains its existing validated adapter.
        """
        if unit.method not in range(5,13):return self.materialize(unit,cancel)
        with self.lock:
            check_cancel(cancel);key=(unit.api_handle,unit.api_unit_uuid)
            self._analysis_roi_cache_current(unit)
            if key in self.cache:return load_unit(self.cache[key],cancel)
            if key in self.preview_cache:return deepcopy(self.preview_cache[key])
            if not self.connected or self.api is None:raise ConnectionError('Connect FemtoAPI first')
            holder=self.sources.get(Path(unit.source_file))
            if holder is None:raise ValueError('Source no longer in catalog')
            file_id=unit.api_handle.split(',')[0];info=self.api.query('getFileMetadata',file_id)
            if info.get('uuid')!=holder.file_info.get('uuid'):raise ValueError('File identity changed; refresh FemtoAPI')
            base=self.api.unit_metadata(unit.api_handle,'BaseUnitMetadata')
            if base.get('uuid')!=unit.api_unit_uuid:raise ValueError('Recording identity changed; refresh FemtoAPI')
            if base.get('isBeingRecorded') is not False or not base.get('backgroundImagePath'):
                return self.materialize(unit,cancel)
            from .registration_source import resolve_reference
            ref_handle=resolve_reference(unit.api_handle,base);rb=self.api.unit_metadata(ref_handle,'BaseUnitMetadata')
            if rb.get('isBeingRecorded') is not False or rb.get('methodType')!='timeSeries' or rb.get('logicalDimSizes',[0,0,0])[-1]!=1:
                raise ValueError('Linked reference must be one completed full frame')
            rk=(info['uuid'],ref_handle,json.dumps(rb,sort_keys=True),info.get('modificationTime'))
            if rk in self.reference_cache:rd,rm=self.reference_cache[rk]
            else:
                rd,rm=download_recording(self.api,ref_handle,lambda *_:check_cancel(cancel))
                if rm['metadata']['BaseUnitMetadata']!=rb:raise ValueError('Reference changed while reading')
            geometry={};geometry_warnings=[]
            for item in ('CoordinateMap','MultiRoiProtocol','Roi'):
                check_cancel(cancel)
                try:
                    value=self.api.unit_metadata(unit.api_handle,item)
                    if value is not None:geometry[item]=value
                except ValueError as exc:geometry_warnings.append(f'{item}: {exc}')
            if self.api.unit_metadata(ref_handle,'BaseUnitMetadata')!=rb:raise ValueError('Reference metadata changed')
            if self.api.unit_metadata(unit.api_handle,'BaseUnitMetadata')!=base or self.api.query('getFileMetadata',file_id).get('uuid')!=info['uuid']:
                raise ValueError('Source changed while preparing reference')
            check_cancel(cancel)
            folder=self.root/('reference_preview_'+uuid.uuid4().hex);folder.mkdir();cache=folder/'preview.h5'
            attrs=native_attributes(base);attrs.update(FemtoAPIPreviewOnly=True,FemtoAPIHandle=unit.api_handle,FemtoAPIFileMetadataJSON=json.dumps(info))
            ra=native_attributes(rb)
            for name,value in rm['metadata'].items():ra[name+'JSON']=json.dumps(value)
            for item,alias in (('CoordinateMap','CoordinateMapJSON'),('MultiRoiProtocol','MultiROIProtocolJSON'),('Roi','ROIJSON')):
                if item in geometry:attrs[alias]=json.dumps(geometry[item])
            with h5py.File(cache,'x') as out:
                out.attrs['FemtoAPIPrivateSnapshot']=True
                set_attributes(out.require_group(unit.path),attrs)
                write_cached_unit(out,base['backgroundImagePath'],ra,rm,rd)
            ref=load_unit(next(r for r in index_file(cache,cancel) if r.path==base['backgroundImagePath']),cancel)
            preview=replace(unit,file=cache,attributes=attrs,channels=ref.channels,viewport=ref.viewport,
                reference_path=base['backgroundImagePath'],layout=None,rois=[],measurement_rois=[],warnings=[],error=None,
                metadata=dict(recording=dict(attributes=deepcopy(attrs)),loading=dict(referenceOnly=True,fullDataDeferred=True)))
            preview_rois(preview,geometry)
            preview.warnings.extend(geometry_warnings)
            preview.metadata['recording']['attributes']=deepcopy(preview.attributes)
            preview.metadata['loading']['roiGeometryLoaded']=bool(preview.measurement_rois)
            check_cancel(cancel);self.reference_cache[rk]=(rd,rm);self.preview_cache[key]=deepcopy(preview)
            return preview
