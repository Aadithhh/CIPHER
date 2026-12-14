import os
import math
from collections import deque
import numpy as np
import torch
import torch.nn as nn

SEQLEN=16

class PoseGRU(nn.Module):
    def __init__(self, inputdim=34, hiddendim=64, numlayers=2):
        super().__init__()
        self.gru=nn.GRU(inputdim, hiddendim, numlayers, batch_first=True, dropout=0.2)
        self.head=nn.Sequential(
            nn.Linear(hiddendim, 32),
            nn.ReLU(),
            nn.Linear(32, 2)
        )

    def forward(self, x):
        out,_=self.gru(x)
        return self.head(out[:,-1,:])

class PoseThreatAnalyzer:
    def __init__(self, modelpath="models/posegru.pth", probthresh=0.82, requiredstreak=2):
        self.probthresh=probthresh
        self.requiredstreak=requiredstreak
        self.prevtracks=[]
        self.device=torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
        self.model=None

        if os.path.exists(modelpath):
            self.model=PoseGRU().to(self.device)
            self.model.load_state_dict(torch.load(modelpath, map_location=self.device))
            self.model.eval()
            print(f"[CIPHER] Loaded PoseGRU temporal classifier from {modelpath}")
        else:
            print(f"[CIPHER] Warning: {modelpath} not found. Run trainposegru.py first.")

    def _normalizeframe(self, personkpts, box):
        px1,py1,px2,py2=box
        cx,cy=(px1+px2)*0.5,(py1+py2)*0.5
        scale=max(py2-py1, px2-px1, 1.0)

        kpts=personkpts.cpu().numpy()  # (17, 3)
        vec=np.zeros((17, 2), dtype=np.float32)
        for i in range(17):
            if kpts[i,2]>=0.35:
                vec[i,0]=(kpts[i,0]-cx)/scale
                vec[i,1]=(kpts[i,1]-cy)/scale
        return vec.reshape(34)

    def update(self, personboxes, keypointsdata):
        if self.model is None:
            return False,[]

        currenttracks=[]
        alerts=[]
        batchwindows=[]
        batchindices=[]

        for idx,personkpts in enumerate(keypointsdata):
            box=personboxes[idx]
            px1,py1,px2,py2=box
            pheight=max(1, py2-py1)
            cx,cy=(px1+px2)//2,(py1+py2)//2

            matched=None
            bestdist=pheight*0.5
            for prev in self.prevtracks:
                d=math.hypot(cx-prev["center"][0], cy-prev["center"][1])
                if d<bestdist:
                    bestdist=d
                    matched=prev

            history=matched["history"] if matched else deque(maxlen=SEQLEN)
            streak=matched["streak"] if matched else 0
            history.append(self._normalizeframe(personkpts, box))

            track={
                "center": (cx,cy),
                "box": box,
                "history": history,
                "streak": streak
            }
            currenttracks.append(track)

            if len(history)==SEQLEN:
                batchwindows.append(np.array(history, dtype=np.float32))
                batchindices.append(idx)

        if len(batchwindows)>0:
            tensorx=torch.from_numpy(np.stack(batchwindows)).to(self.device)
            with torch.no_grad():
                probs=torch.softmax(self.model(tensorx), dim=1)[:,1].cpu().numpy()

            for bidx,prob in enumerate(probs):
                tidx=batchindices[bidx]
                track=currenttracks[tidx]
                track["streak"]=(track["streak"]+1) if prob>=self.probthresh else 0

                if track["streak"]>=self.requiredstreak:
                    bx1,by1,bx2,by2=track["box"]
                    alerts.append((bx1,by1,bx2,by2,"AGGRESSIVE_MOTION",float(prob)))

        self.prevtracks=currenttracks
        return len(alerts)>0,alerts
