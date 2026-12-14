import os
import pickle
import urllib.request
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import TensorDataset, DataLoader

dataurl="https://download.openmmlab.com/mmaction/pyskl/data/nturgbd/ntu60_hrnet.pkl"
pklpath="models/ntu60_hrnet.pkl"
savepath="models/posegru.pth"
seqlength=16

aggressiveclasses={49,50,51}    #49=Punch/Slap, 50=Kick, 51=Push
normalclasses={0,3,7,8,9,21,22,27,30,36,58}

class PoseGRU(nn.Module):
    def __init__(self, inputdimention=34, hiddendimention=64, numlayers=2):
        super().__init__()
        self.gru=nn.GRU(inputdimention, hiddendimention, numlayers, batch_first=True, dropout=0.2)
        self.head=nn.Sequential(nn.Linear(hiddendimention, 32), nn.ReLU(), nn.Linear(32,2))

    def forward(self, x):
        out,_=self.gru(x)
        return self.head(out[:,-1,:])

#normalize the distance at which incidents happen
def normalizewindow(kptseq):            #takes a 16-frame slice of raw pixel coordinates with shape (16, 17, 2)
    valid=kptseq[kptseq[:,:,0]>0]       #checks for any missing joints
    if len(valid)==0:
        return None

    minxy=valid.min(axis=0)     #top-left corner of the person's movement envelope
    maxxy=valid.max(axis=0)     #bottom-right corner of the movement envelope
    cx,cy=(minxy+maxxy)*0.5     #find the midpoint
    scale=max(maxxy[1]-minxy[1], maxxy[0]-minxy[0], 1.0)    #find person's largest dimension and clamp to 1

    norm=np.zeros_like(kptseq, dtype=np.float32)
    mask=(kptseq[:,:,0]>0) | (kptseq[:,:,1]>0)
    norm[:,:,0]=np.where(mask, (kptseq[:,:,0]-cx)/scale, 0.0)
    norm[:,:,1]=np.where(mask, (kptseq[:,:,1]-cy)/scale, 0.0)
    return norm.reshape(seqlength, 34)

def builddataset():
    os.makedirs("models", exist_ok=True)
    if not os.path.exists(pklpath):
        print(f"[CIPHER] Downloading NTU-60 COCO skeleton dataset from OpenMMLab...")
        urllib.request.urlretrieve(dataurl, pklpath)

    print("[CIPHER] Loading skeleton annotations...")
    with open(pklpath, "rb") as f:
        raw=pickle.load(f)

    xlist,ylist=[],[]
    for item in raw["annotations"]:
        label=int(item["label"])
        if label in aggressiveclasses:
            target=1
        elif label in normalclasses:
            target=0
        else:
            continue

        kpts=item["keypoint"]  # shape: (M, T, 17, 2)
        numpeople,totalframes,_,_=kpts.shape
        if totalframes<seqlength:
            continue

        # Pick the person with higher motion energy (active attacker in mutual actions)
        actoridx=0
        if numpeople>1:
            motions=[np.abs(np.diff(kpts[m], axis=0)).sum() for m in range(numpeople)]
            actoridx=int(np.argmax(motions))

        seq=kpts[actoridx]
        stride=8 if target==1 else 16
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

    # Balance class weights so Aggressive vs Normal stays calibrated
    poscount=max(1, int((yarr==1).sum()))
    negcount=max(1, int((yarr==0).sum()))
    weights=torch.tensor([1.0, negcount/poscount], dtype=torch.float32, device=device)

    perm=np.random.permutation(len(yarr))
    split=int(0.85*len(yarr))
    trainds=TensorDataset(torch.from_numpy(xarr[perm[:split]]), torch.from_numpy(yarr[perm[:split]]))
    valds=TensorDataset(torch.from_numpy(xarr[perm[split:]]), torch.from_numpy(yarr[perm[split:]]))

    trainloader=DataLoader(trainds, batch_size=128, shuffle=True)
    valloader=DataLoader(valds, batch_size=256)

    model=PoseGRU().to(device)
    criterion=nn.CrossEntropyLoss(weight=weights)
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
    print(f"[CIPHER] Saved trained skeleton classifier to {savepath}")

if __name__=="__main__":
    train()
