import math
import cv2
import numpy as np

class PoseThreatAnalyzer:
    def __init__(self, requiredstreak=4, minpersonheight=160, minmotionenergy=10.5):
        self.requiredstreak=requiredstreak
        self.minpersonheight=minpersonheight
        self.minmotionenergy=minmotionenergy
        self.prevgray=None
        self.prevboxes=[]
        self.clashstreak=0
        print("[CIPHER] Initialized Medium-Close Collision & Motion Analyzer")

    def _boxoverlapratio(self, boxa, boxb):
        wa=boxa[2]-boxa[0]
        ha=boxa[3]-boxa[1]
        wb=boxb[2]-boxb[0]
        hb=boxb[3]-boxb[1]

        # Tight padding suited for medium-close subjects
        ax1,ay1=boxa[0]-0.05*wa,boxa[1]-0.04*ha
        ax2,ay2=boxa[2]+0.05*wa,boxa[3]+0.04*ha
        bx1,by1=boxb[0]-0.05*wb,boxb[1]-0.04*hb
        bx2,by2=boxb[2]+0.05*wb,boxb[3]+0.04*hb

        interw=min(ax2, bx2)-max(ax1, bx1)
        interh=min(ay2, by2)-max(ay1, by1)
        if interw<=0 or interh<=0:
            return 0.0

        interarea=interw*interh
        minarea=max(1.0, min(wa*ha, wb*hb))
        return interarea/minarea

    def _boxshiftenergy(self, currentboxes):
        if len(self.prevboxes)==0 or len(currentboxes)==0:
            return 0.0

        shifts=[]
        for bx1,by1,bx2,by2 in currentboxes:
            cx,cy=(bx1+bx2)*0.5,(by1+by2)*0.5
            h=max(1.0, float(by2-by1))
            bestdist=h*0.5
            matched=None
            for px1,py1,px2,py2 in self.prevboxes:
                pcx,pcy=(px1+px2)*0.5,(py1+py2)*0.5
                d=math.hypot(cx-pcx, cy-pcy)
                if d<bestdist:
                    bestdist=d
                    matched=(px1,py1,px2,py2)
            if matched is not None:
                dw=abs((bx2-bx1)-(matched[2]-matched[0]))
                dh=abs((by2-by1)-(matched[3]-matched[1]))
                shifts.append(((bestdist+0.5*(dw+dh))/h)*100.0)
        return max(shifts) if shifts else 0.0

    def update(self, personboxes, keypointsdata, frame=None):
        validboxes=[]
        for box in personboxes:
            px1,py1,px2,py2=box
            if (py2-py1)>=self.minpersonheight:
                validboxes.append((int(px1),int(py1),int(px2),int(py2)))

        gray=None
        if frame is not None:
            gray=cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            gray=cv2.GaussianBlur(gray, (5,5), 0)

        activeclashes=[]
        numpeople=len(validboxes)

        for i in range(numpeople):
            for j in range(i+1, numpeople):
                overlap=self._boxoverlapratio(validboxes[i], validboxes[j])
                if overlap<0.22:
                    continue

                ux1=min(validboxes[i][0], validboxes[j][0])
                uy1=min(validboxes[i][1], validboxes[j][1])
                ux2=max(validboxes[i][2], validboxes[j][2])
                uy2=max(validboxes[i][3], validboxes[j][3])

                if gray is not None and self.prevgray is not None and gray.shape==self.prevgray.shape:
                    roicurr=gray[max(0,uy1):uy2, max(0,ux1):ux2]
                    roiprev=self.prevgray[max(0,uy1):uy2, max(0,ux1):ux2]
                    if roicurr.size>0:
                        diff=cv2.absdiff(roicurr, roiprev)
                        # Filter out minor camera grain and slow talking/swaying motion
                        diff[diff<22]=0
                        motionenergy=float(np.mean(diff))
                    else:
                        motionenergy=0.0
                else:
                    motionenergy=self._boxshiftenergy([validboxes[i], validboxes[j]])

                if motionenergy>=self.minmotionenergy:
                    conf=min(0.99, 0.72+(motionenergy-self.minmotionenergy)/45.0)
                    activeclashes.append((ux1,uy1,ux2,uy2,"AGGRESSIVE_MOTION",conf))

        if len(activeclashes)>0:
            self.clashstreak+=1
        else:
            self.clashstreak=0

        self.prevgray=gray
        self.prevboxes=validboxes

        if self.clashstreak>=self.requiredstreak:
            return True,activeclashes
        return False,[]
