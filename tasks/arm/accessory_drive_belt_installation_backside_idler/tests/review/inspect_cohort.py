"""Check registered stationary starts and the sensor wire. Read a JSON request from stdin."""
import sys,os,json,hashlib
from pathlib import Path
here = Path(__file__).resolve().parent
sys.path[:0] = [str(here), str(here.parent)]
import select_set as S, observe as O
from beltcell.layout import draw_layout
from beltcell.client import decode_frame
import numpy as np
import mujoco
def signature(seed):
    L=draw_layout(seed)
    state=dict(translation=L['prm']['dpos'],yaw=L['prm']['yaw'],roll=L['prm']['roll'],drape=L['drape'])
    return hashlib.sha256(json.dumps(state,sort_keys=True,allow_nan=False).encode()).hexdigest()
def winding(sc):
    geom=sc.data.geom('peg')
    plane=(np.asarray(sc.belt.centres(sc.data))-geom.xpos)@geom.xmat.reshape(3,3)
    u=plane[:,0]+1j*plane[:,1]
    return int(round(abs(np.angle(np.roll(u,-1)/u).sum())/(2*np.pi)))
def sensor(srv):
    sc=srv.scene;m=sc.model;d=sc.data
    cell=O.loopback(srv)
    assert not srv.privileged
    out={'cameras':{},'objects':{}}
    front=None
    for name in ('front','left_wrist','right_wrist'):
        rgb,depth=decode_frame(cell.get_camera(name,depth=True))
        assert rgb.ndim==3 and depth is not None and rgb.shape[:2]==depth.shape and np.std(rgb)>1
        out['cameras'][name]=[int(depth.size),int(np.isfinite(depth).sum()),float(np.std(rgb))]
        if name=='front':front=(rgb,depth)
    rgb,depth=front
    h,w=depth.shape
    rr=mujoco.Renderer(m,height=h,width=w)
    rr.enable_segmentation_rendering()
    opt=mujoco.MjvOption();opt.geomgroup[3:5]=0
    rr.update_scene(d,camera='front',scene_option=opt)
    seg=rr.render().copy();rr.close()
    names=[m.geom(g).name or '' for g in range(m.ngeom)]
    feats=dict(O.FEATURES)
    for pulley in ('C','T','WP','ALT','I'):
        if any(k.startswith('eng/'+pulley+'/') for k in names):
            feats['pulley_'+pulley]=('eng/'+pulley+'/',)
    for feat,pre in feats.items():
        mask=np.isin(seg[...,0],[i for i,k in enumerate(names) if k.startswith(pre)])
        n=int(mask.sum())
        out['objects'][feat]=[n,int(np.isfinite(depth[mask]).sum()),float(np.mean(rgb[mask])) if n else None]
    return out
def main():
    from pathlib import Path
    request = json.load(sys.stdin)
    pool = request["candidates"]
    exclude = request["excluded"]
    cfg = json.loads((here.parent / "grader_config.json").read_text())
    seen=set(signature(seed) for seed in exclude)
    for i,seed in enumerate(pool):
        geom=signature(seed)
        assert geom not in seen
        seen.add(geom)
        srv=O.BeltCellServer('/opt/task-assets/panda',config=cfg,render=True,log=lambda text:None)
        srv.reset(seed)
        a=winding(srv.scene)
        cam=sensor(srv)
        # Independence of the idle physics check from the preceding sensor reads.
        srv.cameras.close()
        start=O.BeltCellServer('/opt/task-assets/panda',config=cfg,render=False,log=lambda text:None)
        start.reset(seed)
        assert winding(start.scene)==a
        dep,mov,low=S.start_state(start)
        b=winding(start.scene)
        rec=dict(index=i,seed=seed,geometry=geom,start_contact_depth_mm=dep,idle_1s_max_move_mm=mov,belt_lowest_mm=low,
                 winding=[a,b],start_ok=dep<.5 and mov<5.0 and a==b==1,physics=start.layout['prm'],drape=start.layout['drape'],exposure=cam)
        print('START '+json.dumps(rec,allow_nan=False),flush=True)


if __name__ == "__main__":
    main()
