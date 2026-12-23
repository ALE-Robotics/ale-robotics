"""Substep fixtures isolate the two force bands. Contacts are controlled here."""
import sys
from types import SimpleNamespace
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import toycar_env as E
assert (E.F_SEAT,E.F_DAMAGE,E.YIELD_S,E.DAMAGE_S,E.TIMESTEP)==(10.,30.,.030,.020,.002)
class Rig:
    def __init__(self,typ):
        self.m=E.Mate('test',typ,np.zeros(3),axis=[1.,0.,0.])
        self.m.logged=True
        self.m.detent_pose=(np.zeros(3),np.array([1.,0.,0.,0.]))
        self.rearmed=False
        self.mates=[self.m]
        self.parts=[dict(type=typ,model=md,dims={}) for md in ('kit','sibling')]
        self.pbody=[0,1]
        self.latched={}
        self.damaged=set()
        self.pqadr=[0,7]
        self.pdadr=[0,6]
        self.data=SimpleNamespace(xpos=np.zeros((2,3)),qpos=np.zeros(14),qvel=np.zeros(12))
        self.t=0
        self.events=[]
        self.force=np.zeros(2)
        self.contact=True
        self.near=None
    def _park_detent(self,m):pass
    def _detent_push(self,i,m):return self.force[i]
    def _engaged(self,i,m):return self.contact
    def step(self,i,v,count=1):
        self.force[:]=0.
        self.force[i]=v
        for _ in range(count):E.ToyCarEnv._press_fits(self)
    def _press_geometry(self,i,m):
        if i!=self.near:return None
        return 0.,np.zeros(3),0.,np.zeros(3),np.zeros(3),m.axis
    def _seat_pose(self,*a):return 0.
    def _latch(self,i,m,pose):self.latched[i]=m;m.part=i
    def _place_detent(self,*a):self.rearmed=True
for typ in ['wheel','axle']:
    total=0
    for f in [0.,9.9999,10.,10.0001,29.9999,30.,30.0001]:
        for ticks in [9,10,14,15,16]:
            x=Rig(typ);x.step(0,f,ticks)
            assert x.m.yielded==(10<=f<30 and ticks>=15),(f,ticks,x.m.yielded)
            assert bool(x.damaged)==(f>=30 and ticks>=10)
            total+=1
    for f,size in [(10.,15),(30.,10)]:
        x=Rig(typ)
        x.step(0,f,size-1);x.step(0,0.);x.step(0,f,size-1)
        assert not x.m.yielded and not x.damaged
        x.step(0,f)
        assert x.m.yielded or x.damaged
        x=Rig(typ)
        x.step(0,f,size-1);x.step(1,f)
        print(typ,'mixed contacts',f,'yielded',x.m.yielded,'damaged',len(x.damaged))
        assert not x.m.yielded and not x.damaged
        x.step(1,f,size-1)
        if f==30.:assert x.damaged=={1}
        else:assert x.m.yielded and x.m.yield_part==1
    x=Rig(typ)
    x.step(1,10.,15);assert x.m.yielded and x.m.yield_part==1
    x.near=0
    x.data.xpos[1,0]=.05
    x.step(0,0.)
    assert not x.latched and x.m.yielded and not x.rearmed
    x.near=1
    x.data.xpos[1,0]=0.
    x.step(1,0.)
    assert x.m.part==1
    x=Rig(typ)
    x.step(1,10.,15)
    x.data.xpos[1,0]=.050001
    x.step(0,0.)
    assert x.rearmed and not x.m.yielded and not x.m.hold and not x.m.over
    x.near=0
    x.step(0,10.,14)
    assert not x.latched
    x.step(0,10.)
    assert x.m.part==0
    print(typ,'seat ownership and rearm passed')
    print(typ,'boundary checks',total,'interrupted pressure passed')
