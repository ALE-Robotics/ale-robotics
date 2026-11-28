from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
from fr3_ik import pose_matrix

UP=np.array([0.,0.,1.])
SIDES=('left','right')
SL={'left':slice(4,11),'right':slice(12,19)}
JAW={'left':11,'right':19}
def unit(v):return v/max(np.linalg.norm(v),1e-9)
def ease(x):return .5-.5*np.cos(np.pi*np.clip(x,0.,1.))
def rot(fromvec,tovec):
    a,b=unit(fromvec),unit(tovec);v=np.cross(a,b)
    return Rotation.from_rotvec(unit(v)*np.arctan2(np.linalg.norm(v),np.dot(a,b))).as_matrix()
def interp(a,b,f):
    out=a.copy();out[:3,3]+=f*(b[:3,3]-a[:3,3]);out[:3,:3]=Rotation.from_rotvec(f*Rotation.from_matrix(b[:3,:3]@a[:3,:3].T).as_rotvec()).as_matrix()@a[:3,:3]
    return out
def shift(p,xyz):
    g=p.copy();g[:3,3]+=xyz;return g
def rot2(yaw):
    c,s=np.cos(yaw),np.sin(yaw);return np.array([[c,-s],[s,c]])

class Manipulate:
    def __init__(self,ik,reference,action,obs):
        self.anchors={};self.ik=ik;self.ref=reference;self.a=np.array(action).copy();self.update(obs)
        self.q={s:self.fb[sl].copy() for s,sl in SL.items()}
        self.i={s:self.a[sl]-self.q[s] for s,sl in SL.items()}
        self.phase='begin'
        self.servos={}
        self.reference_step=None
    def update(self,obs):
        self.obs=obs;self.ik.observe(obs);self.fb=np.asarray(obs['robot_state'])
        p=obs['privileged'];self.rod=np.asarray(p['rod']['endpoints_world_m']);self.eyes=np.asarray(p['eyelets']['centers_world_m']);self.normals=np.asarray(p['eyelets']['normals_world'])
    def tcp(self,s):return self.ik.tcp_pose(s)
    def servo(self,s,g=None,q=None,seed=None,restart=False):
        if g is not None and s in self.anchors:self.anchors[s]=g.copy()
        if q is None:q=self.ik.solve(s,g,seed=self.q[s] if seed is None else seed,restart=restart,position_tol=.0045,rotation_tol_rad=.068)
        self.q[s]=q.copy();sl=SL[s];err=q-self.fb[sl]
        self.servos[s]=(q.copy(),self.i[s].copy(),self.a[sl].copy())
        self.i[s]=np.clip(self.i[s]+np.where(abs(err)<.13,.13*err,0),-.14,.14)
        self.a[sl]+=np.clip(q+self.i[s]-self.a[sl],-.085,.085)
    def travel(self,name,side,g,steps,width=None,joint=False,seed=None):
        self.phase=name;start=self.tcp(side);w0=self.a[JAW[side]]
        if joint:
            qstart=self.fb[SL[side]].copy();qt=self.ik.solve(side,g,seed=self.q[side] if seed is None else seed,restart=True,position_tol=.002,rotation_tol_rad=.045)
        for k in range(steps):
            f=ease((k+1)/steps)
            if joint:self.servo(side,q=qstart+f*(qt-qstart))
            else:self.servo(side,interp(start,g,f))
            if width is not None:self.a[JAW[side]]=w0+f*(width-w0)
            yield self.a
    def chassis(self,name,goal,steps):
        self.phase=name;start=self.fb[:3].copy()
        for k in range(steps+90):
            f=ease((k+1)/(.78*steps));err=start+f*(goal-start)-self.fb[:3]
            self.a[:2]=rot2(-self.fb[2])@np.clip(2.8*err[:2],-.26,.26);self.a[2]=np.clip(2.8*err[2],-.42,.42)
            if k>=steps and np.linalg.norm(err[:2])<.003 and abs(err[2])<.011:break
            yield self.a
        self.a[:3]=0.
    def ready1(self):
        # Lift the open jaws before the lateral move so the bevel cannot push the parked rod.
        self.phase='clear the parked shaft'
        self.a[[11,19]]=.085;self.a[3]=.13
        for k in range(20):yield self.a
        park=np.array([1.224,1.163,.053,-2.160,.318,3.732,-.972])
        q0=self.fb[4:11].copy()
        self.phase='park the left hand'
        for k in range(36):
            self.a[4:11]=q0+ease((k+1)/36)*(park-q0)
            yield self.a
        yield from self.chassis('orient toward the hem',np.array([-.045,-.074,-1.334]),55)
        self.phase='lower carriage for scooping'
        for k in range(23):
            self.a[3]=.13*(1-ease((k+1)/21));yield self.a
        self.q['left']=self.fb[4:11].copy();self.i['left']=self.a[4:11]-self.q['left']
    def fold(self,key,idx,resume=None):
        pair=key in ('one','two');anchor=self.eyes[idx:idx+(2 if pair else 1)].mean(0)
        template='one' if key=='two' else key
        pfx=template+'_lower'
        refidx={'one':0,'two':0,'five':4,'six':5}[key]
        refeyes=self.ref[pfx+'_rings'][0];x=refeyes[refidx:refidx+(2 if pair else 1)].mean(0)
        offset=anchor-x;offset[2]=0
        if key=='two':
            offset[0]-=.04
            hem=np.array(self.obs['privileged']['cloth_hem'][1]['points_world_m'])
            near=hem[np.abs(hem[:,0]-(anchor[0]-.02))<.019]
            if len(near):offset[1]=near[:,1].max()+.720
        targets=self.ref[pfx+'_right']
        seed=self.ref[key+'_lower_q'][-1,12:19]
        ab=shift(targets[-1],offset+[0,0,.125])
        aperture=.085 if template=='one' else .026
        if resume:
            pass
        elif pair:
            yield from self.travel('clear before scooping','right',shift(self.tcp('right'),.14*UP),29,.085)
        elif self.tcp('right')[2,3]<.095:
            self.phase='clear before scooping'
            self.a[19]=.085
            yield self.a
        if not resume:yield from self.travel(key+' approach','right',ab,74,aperture,True,seed)
        # Jaw closure follows the retreat of the lower pad as the linkage closes.
        phases=['lower','pause','wedge','close','settle']
        if pair:phases+=['lift','level-hold']
        if key=='one':phases+=['turn','turn-hold','slide','hold']
        bias=0.
        if resume:phases=phases[phases.index(resume):]
        for phase in phases:
            self.phase=key+' '+phase
            poses=self.ref[template+'_'+phase+'_right'];L=len(poses)
            if key=='two' and phase in ('lift','level-hold','turn','turn-hold'):
                # Reflect the demonstrated fold about the vertical plane through the grasp.
                S=np.diag([-1.,1.,1.]);origin=self.ref['one_settle_right'][-1];poses=poses.copy()
                for g in poses:
                    g[:3,3]=origin[:3,3]+S@(g[:3,3]-origin[:3,3])
                    g[:3,:3]=S@(g[:3,:3]@origin[:3,:3].T)@S@origin[:3,:3]
            if phase=='lower':
                g=shift(poses[-1],offset)
                yield from self.travel(self.phase,'right',g,36,aperture)
                continue
            n={'pause':32,'wedge':66,'close':34,'settle':12,'lift':36,'level-hold':9,'turn':58,'turn-hold':10,'slide':24,'hold':12}[phase]
            for k in range(n):
                j=min(L-1,int((k+1)*L/n))
                g=shift(poses[j],offset)
                if not pair and phase in ('wedge','close','settle'):
                    delta=self.eyes[idx]-self.ref[template+'_'+phase+'_rings'][j,refidx]
                    g[:2,3]+=np.clip(delta[:2]-offset[:2],-.012,.012)
                if phase in ('pause','wedge'):
                    actual=self.tcp('right')
                    verts=self.ref['pad_vertices'][int(np.clip(round(self.fb[19]*1000),0,85))]
                    toe=(verts@actual[:3,:3].T)[:,2].min()+actual[2,3]
                    ahead=g[1,3]-actual[1,3]
                    gap=.00015+np.clip((-ahead-.003)*.06,0,.0014)
                    bias=np.clip(bias+np.clip(.65*(gap-toe),-.0004,.00055),-.005,.014)
                    g[2,3]+=bias
                if phase in ('close','settle'):
                    lift=.007 if template=='one' else .0007
                    g[2,3]+=lift+(bias-lift)*max(0.,1-3*(k+1)/n) if phase=='close' else lift
                if key=='six':
                    if phase=='wedge':
                        g[1,3]-=.005*ease((k+1)/n)
                    if phase in ('close','settle'):
                        normal=self.normals[idx];out=np.array([-.08,1.,0.]);out=unit(out-normal*(out@normal))
                        contact=self.eyes[idx]+.0235*out+.0005*normal
                        center=contact-g[:3,:3]@np.array([.0016,.0011,.0438])
                        weight=ease((k/n-.18)/.65) if phase=='close' else 1.
                        g[:3,3]+=weight*np.clip(center-g[:3,3],-.022,.022)
                self.servo('right',g)
                self.a[19]=aperture*(1-ease((k+1)/n)) if phase=='close' else aperture if phase in ('pause','wedge') else 0.
                yield self.a
    def grasp(self,frac=.5,height=.041,tilt=0):
        def target():
            a,b=self.rod;u=unit(b-a);down=-UP;y=unit(np.cross(UP,u))
            R=Rotation.from_rotvec(u*np.deg2rad(tilt)).as_matrix()@np.column_stack((np.cross(y,down),y,down))
            return pose_matrix(a+(b-a)*frac-height*R[:,2],R)
        seed=np.array([.06,1.17,.42,-2.35,2.49,2.25,-.93])
        yield from self.travel('left approaches shaft','left',shift(target(),.12*UP),55,.062,True,seed)
        self.phase='left descends onto shaft';start=self.tcp('left')
        for k in range(47):
            g=target();f=ease((k+1)/34);self.servo('left',interp(start,g,f));self.a[11]=.062;yield self.a
        self.phase='left closes on shaft'
        for k in range(40):
            self.servo('left',target());self.a[11]=.062*(1-ease((k+1)/30));yield self.a
        self.anchors['left']=self.tcp('left')
        if self.fb[11]<.003:
            raise RuntimeError('shaft escaped the left jaw while closing')
    def first_feed(self):
        self.anchors['right']=self.tcp('right')
        yield from self.grasp()
        g=self.tcp('left')
        yield from self.travel('lift unthreaded rod','left',shift(g,.09*UP),38,0.)
        return (yield from self.feed_pair(0))
    def feed_pair(self,idx):
        start=self.tcp('left');initial=self.rod.copy();R=start[:3,:3].copy()
        tip_local=R.T@(initial[1]-start[:3,3]);u_local=R.T@unit(initial[1]-initial[0])
        for phase,n in [('line up shaft',62),('thread both eyelets',78),('hold threaded shaft',12)]:
            self.phase=phase
            for k in range(n):
                centers=self.eyes[idx:idx+2].copy();normals=self.normals[idx:idx+2]
                vy=UP[None,:]-normals*normals[:,2,None]
                vy/=np.maximum(np.linalg.norm(vy,axis=1)[:,None],1e-6)
                dz=centers[1,2]-centers[0,2]+.04*np.linalg.norm(centers[1,:2]-centers[0,:2])
                rise=np.clip(dz/max(.1,vy[:,2].sum()),-.010,.010)
                centers+=np.array([rise,-rise])[:,None]*vy
                u=unit(centers[1]-centers[0]);entry=centers[0]-.026*u
                f=ease((k+1)/(.90*n));tip=initial[1]*(1-f)+entry*f if phase=='line up shaft' else entry*(1-f)+(centers[1]+.045*u)*f if phase=='thread both eyelets' else centers[1]+.045*u
                axis=unit(unit(initial[1]-initial[0])*(1-f)+u*f) if phase=='line up shaft' else u
                h=self.tcp('left');meas=unit(self.rod[1]-self.rod[0]);tip_local=.92*tip_local+.08*(h[:3,:3].T@(self.rod[1]-h[:3,3]));u_local=unit(.92*u_local+.08*(h[:3,:3].T@meas))
                desired=rot(start[:3,:3]@u_local,axis)@start[:3,:3];v=Rotation.from_matrix(desired@R.T).as_rotvec();R=Rotation.from_rotvec(v*min(.48,.024/max(1e-7,np.linalg.norm(v)))).as_matrix()@R
                self.servo('left',pose_matrix(tip-R@tip_local,R))
                yield self.a
    def first(self):
        yield from self.ready1()
        yield from self.fold('one',0)
        yield from self.first_feed()
    def release_hand(self,side,clear,steps=20):
        self.anchors.pop(side,None)
        g=self.tcp(side)
        yield from self.travel(side+' opens',side,g,15,.085)
        yield from self.travel(side+' withdraws',side,shift(g,np.asarray(clear)),steps,.085)
    def lay(self):
        yield from self.release_hand('right',[0,.03,.08])
        h=self.tcp('left');ends=self.rod.copy();u=unit(ends[1]-ends[0]);flat=unit(np.r_[u[:2],0])
        turn=Rotation.from_matrix(rot(u,flat)).as_rotvec();mid=ends.mean(0)
        self.phase='lower and level the threaded rod'
        for k in range(62):
            f=ease((k+1)/54);R=Rotation.from_rotvec(f*turn).as_matrix();center=mid.copy();center[2]+=(.0105-mid[2])*f
            g=pose_matrix(center+R@(h[:3,3]-mid),R@h[:3,:3]);self.servo('left',g);yield self.a
        yield from self.release_hand('left',[0,0,.105])
    def reference_command(self,obs,k):
        # Nominal actuator feedforward plus tracking of the measured base and arm positions.
        target=self.ref['middle_positions'][k]
        measured=np.asarray(obs['robot_state'][:20])
        error=target-measured
        cmd=self.ref['middle_actions'][k].copy()
        cmd[:2]+=rot2(-measured[2])@np.clip(2.2*error[:2],-.17,.17)
        cmd[2]+=np.clip(2.2*np.arctan2(np.sin(error[2]),np.cos(error[2])),-.24,.24)
        cmd[3]+=.5*error[3]
        for side in SIDES:cmd[SL[side]]+=np.clip(.65*error[SL[side]],-.11,.11)
        return cmd
    def nominal_middle(self):
        self.anchors.clear()
        for k,phase in enumerate(self.ref['middle_phases'][:-1]):
            self.reference_step=k;self.phase=str(phase);self.a=self.reference_command(self.obs,k)
            yield self.a
        self.reference_step=None
        self.a=self.ref['middle_actions'][-1].copy()
        self.q={side:self.fb[sl].copy() for side,sl in SL.items()}
        self.i={side:self.a[sl]-self.q[side] for side,sl in SL.items()}
    def mid(self):
        if 'middle_positions' in self.ref:
            yield from self.nominal_middle()
            return
        yield from self.lay()
        target=self.ref['two_pause_q'][0,:3].copy()
        target[:2]+=self.eyes[2:4,:2].mean(0)-self.ref['two_pause_rings'][0,2:4,:2].mean(0)
        yield from self.chassis('move to second pair',target,65)
        yield from self.grasp(.48,.043,0)
        yield from self.fold('two',2)
        yield from self.half_under()
    def present(self,key):
        for step in ['lift','turn']:
            tag=key+'up_'+step;poses=self.ref[tag+'_right']
            start=self.tcp('right');inv=np.linalg.inv(poses[0]);self.phase='present '+key+' '+step
            n=26 if step=='lift' else 58
            for k in range(n):
                g=start@inv@poses[min(len(poses)-1,(k+1)*len(poses)//n)]
                self.servo('right',g);yield self.a
    def support_reach(self):
        # Follow a held object with the chassis. Both wrists stay in world coordinates.
        h=self.tcp('left');u=unit(self.rod[1]-self.rod[0]);base=self.fb[:3].copy()
        for side in SIDES:self.anchors[side]=self.tcp(side)
        along=(base[:2]-h[:2,3])@u[:2]
        base[:2]+=np.clip(.095-along,0,.145)*u[:2]
        base[1]-=np.clip((base[1]-h[1,3])-.67,0,.048)
        yield from self.chassis('bring chassis under both wrists',base,30)
    def feed_eye(self,idx,depth):
        if idx>=4:yield from self.support_reach()
        h=self.tcp('left');initial=self.rod.copy();u0=unit(initial[1]-initial[0])
        R0=h[:3,:3].copy();R=R0.copy();local=R.T@(initial[1]-h[:3,3]);axis_local=R.T@u0
        for phase,n in [('aim',48)]:
            self.phase=f'{phase} ring {idx+1}';tip0=self.rod[1].copy()
            for k in range(n):
                c=self.eyes[idx];f=ease((k+1)/(.80*n))
                zaxis=np.clip((c[2]-.012)/.781,-.05,.14)
                axis=unit(np.r_[unit(u0[:2]),zaxis])
                if phase=='aim':axis=unit((1-f)*u0+f*axis)
                des=(1-f)*tip0+f*(c+(-.026 if phase=='aim' else depth)*axis)
                hand=self.tcp('left');u=unit(self.rod[1]-self.rod[0])
                local=.94*local+.06*(hand[:3,:3].T@(self.rod[1]-hand[:3,3]))
                axis_local=unit(.94*axis_local+.06*(hand[:3,:3].T@u))
                want=rot(R0@axis_local,axis)@R0
                dv=Rotation.from_matrix(want@R.T).as_rotvec()
                R=Rotation.from_rotvec(dv*min(.45,.009/max(np.linalg.norm(dv),1e-8))).as_matrix()@R
                self.servo('left',pose_matrix(des-R@local,R));yield self.a
                bore=self.normals[idx];u=unit(self.rod[1]-self.rod[0]);cos=bore@u
                if phase=='pass' and abs(cos)>.22:
                    beyond=(self.rod[1]-self.eyes[idx])@bore/cos
                    radial=np.linalg.norm(self.rod[1]-beyond*u-self.eyes[idx])
                    if beyond>=depth-.004 and radial<.014:break
        # Guide the tip through the measured ring plane, advancing only while centered.
        self.phase=f'insert through ring {idx+1}'
        L=self.tcp('left');H=self.tcp('right');g=L.copy();right=H.copy();axis0=unit(self.rod[1]-self.rod[0])
        for k in range(148):
            u=unit(self.rod[1]-self.rod[0]);v=self.eyes[idx]-self.rod[1];N=self.normals[idx];cs=N@u
            if abs(cs)<.18:raise RuntimeError(f'ring {idx+1} too flat, cosine {cs:.3f}')
            gap=v@N/cs;lat=v-u*(u@v);miss=np.linalg.norm(v-u*gap)
            if -gap>=depth-.004 and miss<.011:break
            speed=np.clip(.15*(gap+depth),-.0006,.0016*min(1,(k+1)/6))
            if gap>0 and miss>.005:speed=0.
            # Share the short final stroke between the shaft and the held end ring.
            share=.70 if idx==5 else .40 if idx>=4 or getattr(self,'direct',False) else 0.
            correction=np.clip(.22*lat,-.0008,.0008)
            g[:3,3]+=(1-share)*(speed*axis0+correction)
            self.servo('left',g)
            if share:
                right[:3,3]-=share*(speed*axis0+correction)
                self.servo('right',right)
            yield self.a
        else:raise RuntimeError(f'ring {idx+1} insertion stalled at gap {gap:.4f}, miss {miss:.4f}')
    def fifth(self):
        yield from self.release_hand('right',[0,.035,.077])
        yield from self.release_hand('left',[0,0,.095])
        target=self.ref['five_pause_q'][0,:3].copy()
        target[:2]+=self.eyes[4,:2]-self.ref['five_pause_rings'][0,4,:2]
        yield from self.chassis('move to fifth ring',target,70)
        a,b=self.rod;u=unit(b-a);c=self.eyes[1]*.54+self.eyes[2]*.46
        frac=np.clip((c-a)@u/np.linalg.norm(b-a),.19,.77)
        yield from self.grasp(frac,.041,0)
        yield from self.fold('five',4)
        yield from self.present('five')
        yield from self.feed_eye(4,.029)
    def sixth(self):
        # Keep the fifth ring supported while the left hand changes grip.
        yield from self.release_hand('left',[0,0,.072],16)
        yield from self.last_grasp()
    def last_grasp(self):
        self.anchors['right']=self.tcp('right')
        along=unit(self.rod[1]-self.rod[0]);base=self.fb[:3].copy();base[:2]+=.062*along[:2]
        yield from self.chassis('make room for the last regrasp',base,26)
        a,b=self.rod;u=unit(b-a);c=.64*self.eyes[2]+.36*self.eyes[3]
        frac=np.clip((c-a)@u/np.linalg.norm(b-a),.25,.78)
        yield from self.grasp(frac,.04,0)
        yield from self.release_hand('right',[0,.018,.036],14)
        yield from self.final_ring()
    def final_ring(self):
        self.anchors['left']=self.tcp('left')
        yield from self.fold('six',5)
        yield from self.present('six')
        yield from self.stand_six()
        yield from self.feed_eye(5,.050)
    def pickup(self):
        yield from self.release_hand('left',[0,0,.105],28)
        yield from self.release_hand('right',[0,.035,.065],26)
        r0=self.ref['rise_vertical_rod'][0];a,b=self.rod.copy()
        u=unit(b-a);ref_u=unit(r0[1]-r0[0])
        yaw=np.arctan2(u[1],u[0])-np.arctan2(ref_u[1],ref_u[0]);Q=rot2(yaw)
        b0=self.ref['rise_vertical_q'][0,:3]
        center=(a+b)/2
        left_margin=(self.eyes[0]-a)@u;right_margin=(b-self.eyes[-1])@u
        center+=u*np.clip(.78*(left_margin-right_margin),-.135,.135)
        goal=np.r_[center[:2]+Q@(b0[:2]-r0.mean(0)[:2]),np.arctan2(np.sin(b0[2]+yaw),np.cos(b0[2]+yaw))]
        yield from self.chassis('base parallel to threaded rod',goal,83)
        Rz=Rotation.from_euler('z',yaw).as_matrix()
        rr=[Rz@self.ref['top_stage-both_'+side][-1,:3,:3] for side in SIDES]
        startq=[self.fb[SL[s]].copy() for s in SIDES]
        def ends_grip():
            u=unit(self.rod[1]-self.rod[0]);return self.rod+np.array([.020,-.018])[:,None]*u
        qs=[self.ik.solve(s,pose_matrix(p+.145*UP,R),seed=self.ref['top_topdown-ready_q'][-1,SL[s]],restart=True,position_tol=.002,rotation_tol_rad=.04) for s,p,R in zip(SIDES,ends_grip(),rr)]
        self.phase='two hands approach the rod ends'
        for k in range(60):
            for j,side in enumerate(SIDES):self.servo(side,q=startq[j]+ease((k+1)/53)*(qs[j]-startq[j]))
            self.a[[11,19]]=.065;yield self.a
        for j,side in [(1,'right'),(0,'left')]:
            if side=='left':
                yield from self.center_curtain()
            goal=pose_matrix(ends_grip()[j]+.043*UP,rr[j])
            yield from self.travel(side+' grips its rod end',side,goal,36,.040)
            yield from self.travel(side+' closes at rod end',side,goal,30,0.)
        self.phase='level the shaft before lifting'
        hands=[self.tcp(s) for s in SIDES];ends=self.rod.copy()
        for k in range(35):
            for j,s in enumerate(SIDES):
                self.servo(s,shift(hands[j],(.053-ends[j,2])*ease((k+1)/27)*UP))
            yield self.a
    def lift(self):
        # The accepted outward wrist motion is expressed relative to the current chassis.
        for key,steps in [('rise_vertical',64),('out_forward',67),('turn_roll',140),('up_rise',57),('up_hold',16)]:
            self.phase=key
            qref=self.ref[key+'_q'];startq=self.fb[:20].copy()
            for k in range(steps):
                j=min(len(qref)-1,(k+1)*len(qref)//steps)
                for s in SIDES:
                    sl=SL[s];self.servo(s,q=qref[j,sl]+(1-ease((k+1)/max(steps,1)))*(startq[sl]-qref[0,sl]))
                self.a[3]=np.clip(qref[j,3]+.004,0,.81)
                if j and key in ('out_forward','turn_roll'):
                    step=(qref[j,:2]-qref[max(0,j-round(len(qref)/steps)),:2]);self.a[:2]=rot2(-qref[j,2])@step/.05
                else:self.a[:3]=0
                yield self.a
    def install(self):
        initial=self.fb[:3].copy();a,b=self.rod;v=unit(a-b)
        yaw=initial[2]+np.pi/2-np.arctan2(v[1],v[0]);yaw=initial[2]+np.arctan2(np.sin(yaw-initial[2]),np.cos(yaw-initial[2]))
        offset=rot2(yaw-initial[2])@(self.rod.mean(0)[:2]-initial[:2]);goal=np.r_[np.array([.045,0])-offset,yaw]
        yield from self.chassis('turn to the window',goal,175)
        self.phase='raise above the bracket lips'
        poses={s:self.ik.tcp_pose(s,frame='base') for s in SIDES}
        dh=2.181-self.rod[:,2].mean()
        for k in range(110):
            f=ease((k+1)/92)
            for s in SIDES:
                g=shift(poses[s],np.array([.11,0,dh])*f)
                qt=self.ik.solve(s,g,frame='base',seed=self.q[s],position_tol=.002,rotation_tol_rad=.04);self.servo(s,q=qt)
            yield self.a
        self.phase='align over both brackets';start=self.rod.mean(0)[:2]
        for k in range(120):
            v=unit(self.rod[0]-self.rod[1]);err=start+ease((k+1)/85)*(np.array([.5,0])-start)-self.rod.mean(0)[:2]
            self.a[:2]=rot2(-self.fb[2])@np.clip(2.*err,-.22,.22);self.a[2]=np.clip(1.7*np.arctan2(v[0],v[1]),-.17,.17);yield self.a
        self.a[:3]=0.;self.phase='lower into the bracket seats'
        initial=self.rod.mean(0);poses={s:self.tcp(s) for s in SIDES};offsets={s:np.zeros(3) for s in SIDES}
        for k in range(92):
            target=initial+ease((k+1)/65)*(np.array([.5,0,2.133])-initial)
            for s in SIDES:
                end=self.rod[np.argmin(abs(self.rod[:,1]-poses[s][1,3]))];err=target-end;err[1]=target[1]-self.rod.mean(0)[1]
                offsets[s]=np.clip(offsets[s]+np.clip(.16*err,-.00065,.00065),-.012,.012)
                self.servo(s,shift(poses[s],target-initial+offsets[s]))
            yield self.a
        yield from self.leave_brackets()
    def leave_brackets(self):
        self.phase='open both grippers and retreat'
        self.anchors.clear()
        base=self.fb[:2].copy();q=self.fb[:20].copy()
        for k in range(115):
            self.a[[11,19]]=.085*ease((k+1)/14)
            self.a[3]=q[3]-.12*ease((k-16)/30)
            for side in SIDES:self.servo(side,q=q[SL[side]])
            target=base+ease((k-26)/67)*np.array([-.34,.31]);self.a[:2]=rot2(-self.fb[2])@np.clip(2*(target-self.fb[:2]),-.23,.23)
            yield self.a
        self.a[:3]=0.

    def foldmid(self):
        yield from self.fold('two',2)
        yield from self.half_under()
    def foldfirst(self):
        yield from self.fold('one',0)
        yield from self.first_feed()

    def hold_other_hand(self):
        for side,goal in list(self.anchors.items()):
            if side not in self.servos:self.servo(side,g=goal)

    def repeat(self,obs):
        if self.reference_step is not None:
            return self.reference_command(obs,self.reference_step)
        # Sample the same planned setpoints against the newest encoder readings.
        action=self.a.copy()
        fb=np.asarray(obs['robot_state'])
        for side,(target,previous_integral,previous_command) in self.servos.items():
            sl=SL[side];err=target-fb[sl]
            integral=np.clip(previous_integral+np.where(abs(err)<.13,.13*err,0),-.14,.14)
            action[sl]=previous_command+np.clip(target+integral-previous_command,-.085,.085)
        return action
    def sequence(self):
        for stage in (self.first,self.mid,self.fifth,self.sixth,self.pickup,self.lift,self.install):
            yield from stage()
        self.phase='installed'
        while True:yield self.a
    def midgrip(self):
        yield from self.grasp(.48,.043,0)
        yield from self.foldmid()
    def foldfive(self):
        yield from self.fold('five',4)
        yield from self.present('five')
        yield from self.feed_eye(4,.029)

    def center_curtain(self):
        self.phase='center the curtain on the shaft'
        initial=self.rod.copy();flat=unit(np.r_[initial[1,:2]-initial[0,:2],0.]);ax=unit(np.cross(flat,UP));R0=self.tcp('right');p0=initial[1]-.018*flat
        loc=R0[:3,:3].T@(p0-R0[:3,3]);travel=0.;dz=0.;good=0
        for k in range(130):
            f=ease((k+1)/24);u=unit(self.rod[1]-self.rod[0]);le=(self.eyes[0]-self.rod[0])@u;ri=(self.rod[1]-self.eyes[-1])@u
            if k>=24:travel+=np.clip(.09*(le-ri),-.00135,.00165)
            if abs(travel)>.14:break
            h=.035*f;R=Rotation.from_rotvec(np.arcsin(h/.781)*ax).as_matrix()@R0[:3,:3]
            dz=np.clip(dz+np.clip(.10*(initial[1,2]+h-self.rod[1,2]),-.0003,.0003),-.006,.008)
            self.servo('right',pose_matrix(p0+travel*flat+(h+dz)*UP-R@loc,R))
            good=good+1 if k>24 and abs(le-ri)<.012 else 0
            yield self.a
            if good>=5:break

    def finishfive(self):
        self.anchors['right']=self.tcp('right')
        yield from self.feed_eye(4,.029)

    def stand_six(self,idx=5):
        self.phase='align the sixth bore with the shaft'
        C=self.eyes[idx].copy();N=self.normals[idx].copy();H=self.tcp('right');u=unit(self.rod[1]-self.rod[0])
        axis=unit(np.r_[u[:2],.10]);vec=Rotation.from_matrix(rot(N,axis)).as_rotvec()
        dst=self.rod[1]+.033*axis;dst[:2]=C[:2]+np.clip(dst[:2]-C[:2],-.055,.055);dst[2]=max(.036,min(.060,dst[2]))
        correction=np.zeros(3)
        for k in range(85):
            f=ease((k+1)/74);T=Rotation.from_rotvec(f*vec).as_matrix()
            T=Rotation.from_rotvec(np.deg2rad(-45)*f*(T@N)).as_matrix()@T
            wanted=C+f*(dst-C);wanted[2]=max(wanted[2],.003+.032*np.sqrt(max(0.,1-(T@N)[2]**2)))
            correction=np.clip(correction+np.clip(.05*(wanted-self.eyes[idx]),-.0003,.0003),-.012,.012)
            goal=pose_matrix(wanted+T@(H[:3,3]-C)+correction,T@H[:3,:3])
            self.servo('right',goal);yield self.a
        self.anchors['right']=self.tcp('right')

    def direct34(self):
        self.direct=True
        for idx,key,depth in [(2,'five',.027),(3,'six',.058)]:
            yield from self.fold(key,idx)
            yield from self.present(key)
            if key=='six':yield from self.stand_six(idx)
            self.anchors['right']=self.tcp('right')
            yield from self.feed_eye(idx,depth)
            if idx==2:yield from self.release_hand('right',[0,.035,.065],22)
    def halfmid(self):
        self.phase='form middle passage';start=self.tcp('right');S=np.diag([-1.,1.,1.])
        curve=self.ref['one_turn_right'];first=curve[0].copy()
        for k in range(38):
            g=start.copy();ref=curve[int(.54*(len(curve)-1)*ease((k+1)/31))]
            g[:3,:3]=(S@(ref[:3,:3]@first[:3,:3].T)@S)@start[:3,:3]
            g[:3,3]+=S@(ref[:3,3]-first[:3,3])
            self.servo('right',g);yield self.a
        self.anchors['right']=g.copy()
        yield from self.feed_eye(2,.023)
        yield from self.feed_eye(3,.060)

    def fourth_direct(self):
        yield from self.fold('six',3)
        yield from self.present('six')
        yield from self.stand_six(3)
        self.direct=True
        self.anchors['right']=self.tcp('right')
        yield from self.feed_eye(3,.06)
    def gather_mid(self):
        self.phase='gather middle fold against the rod'
        start=self.tcp('right');delta=self.rod[1]-self.eyes[2]
        goal=shift(start,np.array([.051,-.005,-.010]))
        yield from self.travel(self.phase,'right',goal,28,0.)
        self.anchors['right']=goal
        yield from self.feed_eye(2,.023)
        yield from self.feed_eye(3,.060)

    def fold_first_mid(self):
        self.anchors['left']=self.tcp('left')
        yield from self.fold('one',2)
        self.anchors['right']=self.tcp('right')
        yield from self.feed_eye(2,.025)
        yield from self.feed_eye(3,.058)
    def fixed_bore3(self):
        self.phase='thread ring three from below the fold'
        H=self.tcp('left');R0=H[:3,:3];u=unit(self.rod[1]-self.rod[0])
        C=self.eyes[2].copy();N=self.normals[2].copy();tip0=self.rod[1].copy();right=self.tcp('right')
        axis=u.copy();axis[2]=.035;axis=unit(axis);R=rot(u,axis)@R0;loc=R0.T@(tip0-H[:3,3]);delta=np.zeros(3)
        for k in range(110):
            f=ease((k+1)/38);progress=ease((k-8)/80);now=self.eyes[2];n=self.normals[2]
            # Lift the fabric on the leading side if the already threaded rings tension it.
            delta[0]=np.clip(delta[0]+np.clip(.002*(n@axis+.47),-.00045,.0009),-.006,.054)
            delta[2]=np.clip(delta[2]+np.clip(.08*(now[2]-.050),-.0004,.0004),-.012,.018)
            self.servo('right',shift(right,np.array([delta[0],0.,delta[2]])))
            side=unit(UP-n*n[2]);center=now-.009*side
            des=(1-f)*tip0+f*(center+(-.028+.065*progress)*axis)
            goal=interp(H,pose_matrix(des-R@loc,R),f)
            self.servo('left',goal);yield self.a
        self.anchors['right']=self.tcp('right')
        yield from self.feed_eye(3,.060)

    def deeper3(self):
        self.anchors['right']=self.tcp('right')
        self.direct=True
        yield from self.feed_eye(2,.060)
        self.anchors['left']=self.tcp('left')
        yield from self.release_hand('right',[0,.025,.042],15)
        yield from self.fourth_direct()

    def half_under(self):
        self.phase='form middle passage';start=self.tcp('right');S=np.diag([-1.,1.,1.])
        curve=self.ref['one_turn_right'];first=curve[0].copy()
        for k in range(38):
            g=start.copy();ref=curve[int(.54*(len(curve)-1)*ease((k+1)/31))]
            g[:3,:3]=(S@(ref[:3,:3]@first[:3,:3].T)@S)@start[:3,:3]
            g[:3,3]+=S@(ref[:3,3]-first[:3,3])
            self.servo('right',g);yield self.a
        self.anchors['right']=g.copy()
        yield from self.fixed_bore3()

    def metal6(self):
        self.anchors['left']=self.tcp('left')
        yield from self.fold('six',5,'wedge')
        yield from self.present('six')
        yield from self.stand_six()
        yield from self.feed_eye(5,.050)
    def metal4(self):
        self.anchors['left']=self.tcp('left')
        yield from self.fold('six',3,'wedge')
        yield from self.present('six')
        yield from self.stand_six(3)
        self.direct=True
        yield from self.feed_eye(3,.060)

    def final_stroke(self):
        self.anchors['right']=self.tcp('right')
        yield from self.feed_eye(5,.050)
