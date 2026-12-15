import os
import math
from pathlib import Path
from collections import deque
import numpy as np
import torch
import torch.nn as nn

seqlength=16
basedir=Path(__file__).resolve().parents[1]
defaultmodelpath=basedir/"models"/"posegru.pth"

class PoseGRU(nn.Module):
    def __init__(self, inputdimension=68, hiddendimension=64, numlayers=2):
        super().__init__()
        self.gru=nn.GRU(inputdimension, hiddendimension, numlayers, batch_first=True, dropout=0.2)
        self.head=nn.Sequential(nn.Linear(hiddendimension, 32), nn.ReLU(), nn.Linear(32, 2))

    def forward(self, x):
        out,_=self.gru(x)
        return self.head(out[:,-1,:])

class PoseThreatAnalyzer:
    def __init__(self, modelpath=defaultmodelpath, probthresh=0.88, requiredstreak=2, minwristmotion=0.06):
        self.probthresh=probthresh
        self.requiredstreak=requiredstreak
        self.minwristmotion=minwristmotion
        self.prevtracks=[]
        self.device=torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
        self.model=None

        modelstr=str(modelpath)
        if os.path.exists(modelstr):
            self.model=PoseGRU().to(self.device)
            self.model.load_state_dict(torch.load(modelstr, map_location=self.device))
            self.model.eval()
            print(f"[CIPHER] Loaded PoseGRU temporal classifier from {modelstr}")
        else:
            print(f"[CIPHER] Warning: {modelstr} not found. Run trainposegru.py first.")

    def _normalizeframe(self, personkpts):
        kpts=personkpts.cpu().numpy()  # (17, 3)
        ls,rs=kpts[5],kpts[6]
        if ls[2]<0.35 or rs[2]<0.35:
            return None

        cx,cy=(ls[0]+rs[0])*0.5,(ls[1]+rs[1])*0.5
        shoulderwidth=math.hypot(ls[0]-rs[0], ls[1]-rs[1])

        lh,rh=kpts[11],kpts[12]
        if lh[2]>=0.35 and rh[2]>=0.35:
            hx,hy=(lh[0]+rh[0])*0.5,(lh[1]+rh[1])*0.5
            torsolen=math.hypot(cx-hx, cy-hy)
            scale=max(torsolen, shoulderwidth*1.5, 1.0)
        else:
            scale=max(shoulderwidth*1.8, 1.0)

        pos=np.zeros((17, 2), dtype=np.float32)
        mask=np.zeros(17, dtype=bool)
        for i in range(17):
            if kpts[i,2]>=0.35:
                pos[i,0]=(kpts[i,0]-cx)/scale
                pos[i,1]=(kpts[i,1]-cy)/scale
                mask[i]=True
        return pos,mask

    def _buildsequence(self, history):
        posseq=np.stack([item[0] for item in history], axis=0)   # (16, 17, 2)
        maskseq=np.stack([item[1] for item in history], axis=0)  # (16, 17)

        velseq=np.zeros_like(posseq, dtype=np.float32)
        validpair=maskseq[1:] & maskseq[:-1]
        velseq[1:,:,0]=np.where(validpair, posseq[1:,:,0]-posseq[:-1,:,0], 0.0)
        velseq[1:,:,1]=np.where(validpair, posseq[1:,:,1]-posseq[:-1,:,1], 0.0)

        # Peak wrist speed across the 16-frame window (joints 9=LWrist, 10=RWrist)
        wristvel=velseq[:,[9,10],:]
        peakwristspeed=float(np.linalg.norm(wristvel, axis=2).max())

        combined=np.concatenate([posseq.reshape(seqlength, 34), velseq.reshape(seqlength, 34)], axis=1)
        return combined,peakwristspeed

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

            history=matched["history"] if matched else deque(maxlen=seqlength)
            streak=matched["streak"] if matched else 0

            normdata=self._normalizeframe(personkpts)
            if normdata is not None:
                history.append(normdata)
            else:
                history.clear()
                streak=0

            track={
                "center": (cx,cy),
                "box": box,
                "history": history,
                "streak": streak
            }
            currenttracks.append(track)

            if len(history)==seqlength:
                seqtensor,peakwristspeed=self._buildsequence(history)
                if peakwristspeed>=self.minwristmotion:
                    batchwindows.append(seqtensor)
                    batchindices.append(idx)
                else:
                    track["streak"]=0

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
