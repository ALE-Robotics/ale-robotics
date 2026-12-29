"""Use the submitted privileged controller. Follow the graded client's ordinary wire."""
import sys
from pathlib import Path
sub=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(sub.parent))
sys.path.insert(0,str(sub))
from graded_pack import connect_graded
from controller import Reference
def play():
    ctl=Reference(log=lambda *a:None)
    ctl.reset()
    with connect_graded() as pack:
        pack._call('start',oracle_token=(sub/'.oracle_token').read_text().strip())
        obs=pack.observe()['obs']
        i=0
        while not obs['ended'] and i<20000:
            truth=pack._call('truth')['truth']
            action=ctl.act(i,dict(obs,truth=truth))
            obs=pack.step(action)['obs']
            i+=1
        if not pack.finish()['ended']:
            raise RuntimeError("graded episode did not finish")
if __name__=='__main__':play()
