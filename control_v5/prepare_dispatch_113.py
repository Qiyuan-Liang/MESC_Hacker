"""Prepare an inactive project-only native-stack bridge; no hardware access.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
from pathlib import Path
import hashlib,json
root=Path(__file__).resolve().parent
text=(root/'mes_live_match_dispatch.m').read_text()
original_hash=hashlib.sha256((root/'mes_live_match_dispatch.m').read_bytes()).hexdigest()
text=text.replace("if strcmp(request.command,'connect'),ensure_stack_panel();end", "if strcmp(request.command,'connect'),require_ao2p();ensure_stack_panel();end")
text=text.replace("{'inspect_profile','authorize_run','focus','capture'}", "{'inspect_profile','authorize_run','focus','capture','prepare_stack','start_stack'}")
a=text.index("                        case 'prepare_stack'")
b=text.index("                        case {'start_stack','capture'}",a)
text=text[:a]+'''                        case 'prepare_stack'
                            p=request.parameters;number(p.startSumZUm);number(p.stepUm);number(p.layers);
                            if ~strcmp(p.axis,S.approval.axis),error('MESLIVE:Axis','Wrong stack actuator.');end
                            span=(p.layers-1)*p.stepUm;
                            if p.stepUm<.1||p.stepUm>S.approval.maximumStep||p.layers<3||p.layers~=floor(p.layers)||p.layers>61||span<=0||span>100.00001
                                error('MESLIVE:Plan','Native stack needs 3..61 planes, <=100 um span and approved step.');
                            end
                            if abs(p.stepUm*10-round(p.stepUm*10))>1e-7||abs(p.startSumZUm*10-round(p.startSumZUm*10))>1e-6
                                error('MESLIVE:Grid','Unsupported native 0.1 um grid.');
                            end
                            if strcmp(p.axis,'objective')
                                endpoints=p.startSumZUm+[0 span]-snap.fastZUm;origin=S.approval.objectiveOrigin;globalOrigin=S.approval.globalObjectiveOrigin;
                                minimum=snap.objectiveMinUm;maximum=snap.objectiveMaxUm;
                            else
                                endpoints=p.startSumZUm+[0 span]-snap.objectiveUm;origin=S.approval.aoOrigin;globalOrigin=S.approval.globalAOOrigin;
                                minimum=snap.fastZMinUm;maximum=snap.fastZMaxUm;
                            end
                            if any(endpoints<minimum)||any(endpoints>maximum)||any(abs(endpoints-origin)>S.approval.maximumDelta)||any(abs(endpoints-globalOrigin)>200)
                                error('MESLIVE:Bounds','Stack endpoints exceed original/native bounds.');
                            end
                            if abs(snap.sumUm-p.startSumZUm)>.051,error('MESLIVE:Start','Move to first plane through bounded focus calls before preparing stack.');end
                            if ~snap.fastFocusSelected
                                select_fast_focus(ctx);[after,ctx]=snapshot();unchanged(snap,after);snap=after;
                            end
                            source=ctx.stack;if isempty(source),error('MESZ5:Stack','Native stack task unavailable.');end
                            sourceBefore=geometry(source);t=copy(source);check_independent(source,t);
                            S.task=t;S.plan=[];S.uncertain=true;
                            write_new(fullfile(folder,'attempt.json'),struct('operation','configure_project_copy','before',snap,'requested',p));
                            t.disableAutoZMode();t.disableAlignToSpaceViewport();
                            if strcmp(p.axis,'ao'),t.setZMode(ZStackModes.Fast);expectedMode='Fast';else,t.setZMode(ZStackModes.Slow);expectedMode='Slow';end
                            mode=mes_match_mode();p.average=mode.displayAverage;number(p.average);
                            if p.average<1||p.average>50||p.average~=floor(p.average),error('MESLIVE:Average','Unknown native display averaging.');end
                            t.setStepSize(p.stepUm,false);t.setLayerNumber(p.layers,false);t.setAverage(p.average);
                            g=geometry(t);
                            if norm(g.normal(:)-[0;0;1])>1e-8,error('MESZ5:Orientation','Only positive-Z axis-aligned stacks supported.');end
                            t.setStartDistance(p.startSumZUm-g.secondaryCenter(3));g=geometry(t);
                            if abs(g.firstCenter(3)-p.startSumZUm)>1e-7||abs(g.step-p.stepUm)>1e-8||g.layers~=p.layers||g.average~=p.average|| ...
                                    ~strcmp(g.mode,expectedMode)||g.autoZ||g.align||~isequal(sourceBefore,geometry(source))|| ...
                                    ~isequal(g.channels,S.approval.profile.channels)||~isequal(g.shutters,S.approval.profile.shutters)|| ...
                                    ~isequal(g.deviceValuesStart,S.approval.profile.deviceStart)
                                error('MESLIVE:Readback','Independent native stack geometry/averaging/profile mismatch.');
                            end
                            [after,~]=snapshot();unchanged(snap,after);
                            S.plan=struct('requested',p,'effective',g,'source',sourceBefore,'id',request.id,'timing',mode);
                            S.preparedSnapshot=after;S.uncertain=false;
''' +text[b:]
text=text.replace("if S.approval.captures>=S.approval.captureBudget,error('MESLIVE:Budget','Accepted capture budget exhausted.');end", "cost=1;if strcmp(request.command,'start_stack'),cost=plan.requested.layers;end\n                            if S.approval.captures+cost>S.approval.captureBudget,error('MESLIVE:Budget','Accepted plane budget exhausted.');end")
text=text.replace('S.approval.captures=S.approval.captures+1;', 'S.approval.captures=S.approval.captures+cost;')
text=text.replace("function check_run(S,s,c)\n", "function check_run(S,s,c)\n    require_ao2p();\n")
text=text.replace("        'fastFocusSelected',false,'figureName',get(found,'Name'));", "        'fastFocusSelected',false,'figureName',get(found,'Name'),'hardwareMode',mes_match_mode());")
old="""        if abs(s.objectiveUm-p.before.objectiveUm)>0.051|| ...
                (strcmp(p.command,'capture')&&abs(s.fastZUm-p.before.fastZUm)>0.051)"""
new="""        stackAllowed=false;
        if strcmp(p.command,'start_stack')
            q=p.plan.requested;last=q.startSumZUm+(q.layers-1)*q.stepUm;
            if strcmp(q.axis,'objective'),other=s.fastZUm-p.before.fastZUm;else,other=s.objectiveUm-p.before.objectiveUm;end
            if abs(other)>.051||s.sumUm<q.startSumZUm-.051||s.sumUm>last+.051
                S.uncertain=true;error('MESLIVE:StackResponse','Native stack axis response needs reconciliation; no return.');
            end
            stackAllowed=true;
        end
        if ~stackAllowed&&(abs(s.objectiveUm-p.before.objectiveUm)>0.051|| ...
                (strcmp(p.command,'capture')&&abs(s.fastZUm-p.before.fastZUm)>0.051))"""
assert old in text;text=text.replace(old,new)
text+='''
function require_ao2p()
    mode=mes_match_mode();
    if ~mode.ao2pConfirmed
        error('MESLIVE:ModeRequired','Switch the microscope hardware/lightpath back to AO 2P mode in MES before matching. Python will not switch it.');
    end
end
'''
folder=root/'runtime/release_113';folder.mkdir(exist_ok=True)
(folder/'mes_live_match_dispatch.m').write_text(text,encoding='utf-8')
(folder/'expected_source.json').write_text(json.dumps(dict(sha256=original_hash)),encoding='utf-8')
print('Prepared inactive project bridge candidate. No active source or hardware touched.')
