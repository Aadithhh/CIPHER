import os
import pickle
import urllib.request
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import TensorDataset, DataLoader

dataurl="https://download.openmmlab.com/mmaction/pyskl/data/nturgbd/ntu60_hrnet.pkl"
pklpath="backend/models/ntu60_hrnet.pkl"
savepath="backend/models/posegru.pth"
seqlength=16

# 0-indexed NTU-60 violent actions: A50=punch/slap (49), A51=kick (50), A52=push (51)
aggressiveclasses={49,50,51}

class PoseGRU(nn.Module):
    def __init__(self, inputdimension=68, hiddendimension=64, numlayers=2):
        super().__init__()
        self.gru=nn.GRU(inputdimension, hiddendimension, numlayers, batch_first=True, dropout=0.2)
        self.head=nn.Sequential(nn.Linear(hiddendimension, 32), nn.ReLU(), nn.Linear(32, 2))

    def forward(self, x):
        out,_=self.gru(x)
        return self.head(out[:,-1,:])

def normalizewindow(kptseq):
    # kptseq shape: (16, 17, 2)
    # Use upper-body torso joints (5=LShoulder, 6=RShoulder, 11=LHip, 12=RHip)
    shoulders=kptseq[:,[5,6],:]
    validshoulders=shoulders[shoulders[:,:,0]>0]
    if len(validshoulders)<4:
        return None

    cx,cy=validshoulders.mean(axis=0)
    shoulderwidth=np.linalg.norm(kptseq[:,5,:]-kptseq[:,6,:], axis=1).mean()

    hips=kptseq[:,[11,12],:]
    validhips=hips[hips[:,:,0]>0]
    if len(validhips)>=4:
        hipcenter=validhips.mean(axis=0)
        torsolen=np.linalg.norm(np.array([cx,cy])-hipcenter)
        scale=max(torsolen, shoulderwidth*1.5, 1.0)
    else:
        scale=max(shoulderwidth*1.8, 1.0)

    pos=np.zeros_like(kptseq, dtype=np.float32)
    mask=(kptseq[:,:,0]>0) | (kptseq[:,:,1]>0)
    pos[:,:,0]=np.where(mask, (kptseq[:,:,0]-cx)/scale, 0.0)
    pos[:,:,1]=np.where(mask, (kptseq[:,:,1]-cy)/scale, 0.0)

    # Frame-to-frame joint velocity (zeroed if either frame had a missing joint)
    vel=np.zeros_like(pos, dtype=np.float32)
    validpair=mask[1:] & mask[:-1]
    vel[1:,:,0]=np.where(validpair, pos[1:,:,0]-pos[:-1,:,0], 0.0)
    vel[1:,:,1]=np.where(validpair, pos[1:,:,1]-pos[:-1,:,1], 0.0)

    combined=np.concatenate([pos.reshape(seqlength, 34), vel.reshape(seqlength, 34)], axis=1)
    return combined

def builddataset():
    os.makedirs("models", exist_ok=True)
    if not os.path.exists(pklpath):
        print("[CIPHER] Downloading NTU-60 COCO skeleton dataset...")
        urllib.request.urlretrieve(dataurl, pklpath)

    print("[CIPHER] Loading skeleton annotations...")
    with open(pklpath, "rb") as f:
        raw=pickle.load(f)

    xlist,ylist=[],[]
    for item in raw["annotations"]:
        label=int(item["label"])
        target=1 if label in aggressiveclasses else 0

        kpts=item["keypoint"]  # (M, T, 17, 2)
        numpeople,totalframes,_,_=kpts.shape
        if totalframes<seqlength:
            continue

        actoridx=0
        if numpeople>1:
            motions=[np.abs(np.diff(kpts[m], axis=0)).sum() for m in range(numpeople)]
            actoridx=int(np.argmax(motions))

        seq=kpts[actoridx]
        # Stride 6 for aggressive clips, stride 32 across all 57 normal classes for diverse negatives
        stride=6 if target==1 else 32
        for start in range(0, totalframes-seqlength+1, stride):
            window=normalizewindow(seq[start:start+seqlength])
            if window is not None:
                xlist.append(window)
                ylist.append(target)

    xarr=np.array(xlist, dtype=np.float32)
    yarr=np.array(ylist, dtype=np.int64)
    print(f"[CIPHER] Extracted {len(yarr)} windows | Normal: {(yarr==0).sum()} | Aggressive: {(yarr==1).sum()}")
    return xarr,yarr

def train():
    xarr,yarr=builddataset()
    device=torch.device("cuda:0" if torch.cuda.is_available() else "cpu")

    perm=np.random.permutation(len(yarr))
    split=int(0.85*len(yarr))
    trainds=TensorDataset(torch.from_numpy(xarr[perm[:split]]), torch.from_numpy(yarr[perm[:split]]))
    valds=TensorDataset(torch.from_numpy(xarr[perm[split:]]), torch.from_numpy(yarr[perm[split:]]))

    trainloader=DataLoader(trainds, batch_size=128, shuffle=True)
    valloader=DataLoader(valds, batch_size=256)

    model=PoseGRU().to(device)
    criterion=nn.CrossEntropyLoss()
    optimizer=torch.optim.Adam(model.parameters(), lr=1e-3)

    for epoch in range(1, 21):
        model.train()
        for bx,by in trainloader:
            bx,by=bx.to(device),by.to(device)
            optimizer.zero_grad()
            loss=criterion(model(bx), by)
            loss.backward()
            optimizer.step()

        model.eval()
        correct,total=0,0
        with torch.no_grad():
            for bx,by in valloader:
                bx,by=bx.to(device),by.to(device)
                preds=model(bx).argmax(dim=1)
                correct+=int((preds==by).sum())
                total+=len(by)
        print(f"Epoch {epoch:02d}/20 | Val Acc: {100.0*correct/max(1,total):.2f}%")

    torch.save(model.state_dict(), savepath)
    print(f"[CIPHER] Saved torso-normalized PoseGRU to {savepath}")

if __name__=="__main__":
    train()
