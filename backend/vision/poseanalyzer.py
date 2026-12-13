import math
import numpy as np

class PoseThreatAnalyzer:
    def __init__(self, speedthresh=0.17, clashspeedthresh=0.13, velstreak=2, holdstreak=3):
        self.speedthresh=speedthresh
        self.clashspeedthresh=clashspeedthresh
        self.velstreak=velstreak
        self.holdstreak=holdstreak
        self.prevtracks=[]

    def _angle(self, a, b, c):
        ba=np.array([a[0]-b[0], a[1]-b[1]])
        bc=np.array([c[0]-b[0], c[1]-b[1]])
        norm=np.linalg.norm(ba)*np.linalg.norm(bc)
        if norm==0:
            return 0.0
        cosval=np.clip(np.dot(ba, bc)/norm, -1.0, 1.0)
        return math.degrees(math.acos(cosval))

    def _boxoverlap(self, boxa, boxb):
        ix1=max(boxa[0], boxb[0])
        iy1=max(boxa[1], boxb[1])
        ix2=min(boxa[2], boxb[2])
        iy2=min(boxa[3], boxb[3])
        if ix2<=ix1 or iy2<=iy1:
            return 0.0
        inter=(ix2-ix1)*(iy2-iy1)
        areaa=max(1, (boxa[2]-boxa[0])*(boxa[3]-boxa[1]))
        areab=max(1, (boxb[2]-boxb[0])*(boxb[3]-boxb[1]))
        return inter/min(areaa, areab)

    def _nearhead(self, wx, wy, personkpts, pheight):
        for headidx in [0,3,4]:
            hx,hy,hconf=personkpts[headidx].cpu().numpy()
            if hconf>=0.45:
                if math.hypot(wx-hx, wy-hy)<(0.18*pheight):
                    return True
        return False

    def update(self, personboxes, keypointsdata):
        currenttracks=[]
        alerts=[]
        debuginfo=[]

        for idx,personkpts in enumerate(keypointsdata):
            px1,py1,px2,py2=personboxes[idx]
            pheight=max(1, py2-py1)
            cx,cy=(px1+px2)//2,(py1+py2)//2

            matched=None
            bestdist=pheight*0.5
            for prev in self.prevtracks:
                d=math.hypot(cx-prev['center'][0], cy-prev['center'][1])
                if d<bestdist:
                    bestdist=d
                    matched=prev

            prevwrists=matched['wrists'] if matched else {}
            faststreak=matched['faststreak'] if matched else 0
            raisestreak=matched['raisestreak'] if matched else 0
            clashstreak=matched['clashstreak'] if matched else 0

            currwrists={}
            maxspeed=0.0
            maxangle=0.0
            raisedstrike=False

            for sidx,eidx,widx in [(5,7,9),(6,8,10)]:
                sx,sy,sconf=personkpts[sidx].cpu().numpy()
                ex,ey,econf=personkpts[eidx].cpu().numpy()
                wx,wy,wconf=personkpts[widx].cpu().numpy()

                if wconf<0.40:
                    continue

                currwrists[widx]=(wx,wy)

                if self._nearhead(wx, wy, personkpts, pheight):
                    continue

                elbowangle=0.0
                if sconf>=0.40 and econf>=0.40:
                    elbowangle=self._angle((sx,sy), (ex,ey), (wx,wy))
                    if elbowangle>maxangle:
                        maxangle=elbowangle

                # 1. Fast wrist strike velocity (requires opening elbow > 105 deg, no wide horizontal lock)
                if widx in prevwrists and elbowangle>105.0:
                    px,py=prevwrists[widx]
                    speed=math.hypot(wx-px, wy-py)/pheight
                    if speed>maxspeed:
                        maxspeed=speed

                # 2. Overhead raised-arm posture (wrist clearly above shoulder + straight arm)
                if sconf>=0.40 and econf>=0.40:
                    if wy<(sy-0.08*pheight) and elbowangle>135.0:
                        raisedstrike=True

            faststreak=(faststreak+1) if maxspeed>=self.speedthresh else 0
            raisestreak=(raisestreak+1) if raisedstrike else 0

            track={
                'center': (cx,cy),
                'box': (px1,py1,px2,py2),
                'wrists': currwrists,
                'maxspeed': maxspeed,
                'faststreak': faststreak,
                'raisestreak': raisestreak,
                'clashstreak': clashstreak
            }
            currenttracks.append(track)
            debuginfo.append((px1, py2, maxspeed, maxangle, faststreak, raisestreak))

            if faststreak>=self.velstreak:
                alerts.append((px1,py1,px2,py2,"STRIKE_VELOCITY",maxspeed))
            elif raisestreak>=self.holdstreak:
                alerts.append((px1,py1,px2,py2,"RAISED_POSTURE",maxspeed))

        # 3. Multi-person close altercation check
        for i in range(len(currenttracks)):
            inclash=False
            combinedspeed=0.0
            for j in range(len(currenttracks)):
                if i==j:
                    continue
                overlap=self._boxoverlap(currenttracks[i]['box'], currenttracks[j]['box'])
                speed=max(currenttracks[i]['maxspeed'], currenttracks[j]['maxspeed'])
                if overlap>0.15 and speed>=self.clashspeedthresh:
                    inclash=True
                    combinedspeed=max(combinedspeed, speed)

            currenttracks[i]['clashstreak']=(currenttracks[i]['clashstreak']+1) if inclash else 0
            if currenttracks[i]['clashstreak']>=self.velstreak:
                bx1,by1,bx2,by2=currenttracks[i]['box']
                alerts.append((bx1,by1,bx2,by2,"PHYSICAL_CLASH",combinedspeed))

        self.prevtracks=currenttracks
        return len(alerts)>0,alerts,debuginfo
