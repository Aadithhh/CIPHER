import cv2
import time
import datetime
import os
from collections import deque
import traceback
import config
from concurrent.futures import ThreadPoolExecutor

from blockchain.decentralised_pipeline import process_and_anchor_evidence


def safedecentralizedworker(file_path: str):
    """Safely executes the blockchain pipeline and forces errors to print."""
    print(f"[CIPHER] Background thread picked up file: {file_path}", flush=True)
    try:
        if not os.path.exists(file_path):
            print(f"[CIPHER Error] File not found on disk: {file_path}", flush=True)
            return

        # Explicitly flush stdout so prints appear instantly
        print(f"[CIPHER] Calling process_and_anchor_evidence...", flush=True)
        cid = process_and_anchor_evidence(file_path)
        print(f"[CIPHER] Worker successfully finished with CID: {cid}", flush=True)
    except Exception as e:
        print(f"\n[CIPHER Pipeline CRASHED in Background Thread]:", flush=True)
        traceback.print_exc()


class ContinuousRecorder:
    def __init__(self):
        self.outputdirectory=config.recordingsdir
        self.segmentduration=config.nvrsegmentduration
        self.fps=config.targetfps
        self.framesize=None
        self.writer=None
        self.currentsegemntstart=0.0
        os.makedirs(self.outputdirectory, exist_ok=True)

    def writeframes(self,frame):
        if frame is None or frame.size==0:
            return

        
        currenttime=time.time()
        height,width,_=frame.shape
        incomingframesize=(width,height)

        #rotate if uninitialized, duration expired, or stream resolution changed
        if (
            self.writer is None
            or not self.writer.isOpened()
            or (currenttime-self.currentsegemntstart>=self.segmentduration)
            or (self.framesize!=incomingframesize)
        ):
            self._rotatesegment(frame,currenttime)

        if self.writer is not None and self.writer.isOpened():
            self.writer.write(frame)

    def _rotatesegment(self,frame,currenttime):
        if self.writer is not None:
            self.writer.release()
            self.writer=None

        height,width,_=frame.shape               #set video height and width same as labelled video height and width
        self.framesize=(width,height)
        timestamp=datetime.datetime.now().strftime("%Y%m%d_%H%M%S")         #set timestamp in the video recording
        archivepath=os.path.join(self.outputdirectory, f"archive_{timestamp}.mp4")

        fourcc=cv2.VideoWriter_fourcc(*'mp4v')          #fourcc is an indentifier which tells the system which compression algorithm to apply            
        writer=cv2.VideoWriter(archivepath, fourcc, 15.0, (width,height))    #declaring parameters of videowriter- where to save, how to save etc
        if not writer.isOpened():
            print(f"[NVR Error] FFmpeg failed to open {archivepath}. Check disk space or folder locks.")
            self.writer=None
            return

        self.writer=writer
        self.currentsegemntstart=currenttime
        print("New Recording Segment Initialized [NVR]")

    def release(self):
        if self.writer is not None:
            self.writer.release()
            self.writer=None

os.makedirs("incidents", exist_ok=True)

class IncidentRecorder:
    def __init__(self, onalertcallback):
        os.makedirs(config.incidentsdir, exist_ok=True)
        preeventframes=int(config.preeventtime * 15.0)      #seconds * target FPS
        self.posteventframes=int(config.posteventtime * 15.0)      #seconds * target FPS
        
        self.framebuffer=deque(maxlen=preeventframes)
        self.decentralizedworker=ThreadPoolExecutor(max_workers=2)
        self.onalert=onalertcallback
        
        self.isrecording=False
        self.posteventcounter=0
        self.consecutivehits=0
        self.lastrecordingendtime=0.0
        self.videowriter=None
        self.activeincidentpath=None

    def update(self, labelledframe, hasthreat: bool, alerttype: str="THREAT_DETECTED", description: str="Security alert triggered", confidence: float=0.0):
        self.framebuffer.append(labelledframe)           #continuosly push the frame into the frame buffer inorder to roll pre-event clips
        
        if hasthreat:
            self.consecutivehits=self.consecutivehits+1
        else:
            self.consecutivehits=0

        currenttime=time.time()
        timesincelastincident=currenttime-self.lastrecordingendtime

        #if any event is happening and if its not already recording then, save pre event clips
        if self.consecutivehits>=config.requiredhits  and not self.isrecording and (timesincelastincident > config.cooldowntime):
            print("Incident Detected- Stitching up and saving the clips")
            self.isrecording=True
            self.posteventcounter=0

            timestamp=datetime.datetime.now().strftime("%Y%m%d_%H%M%S")         #set timestamp in the video recording
            filename=f"incident_{timestamp}.mp4"
            self.activeincidentpath=os.path.join(config.incidentsdir, filename)

            fourcc=cv2.VideoWriter_fourcc(*'mp4v')          #fourcc is an indentifier which tells the system which compression algorithm to apply
            height,width,_=labelledframe.shape              #set video height and width same as labelled video height and width
            self.videowriter=cv2.VideoWriter(self.activeincidentpath, fourcc, 15.0, (width,height))    #declaring parameters of videowriter- where to save, how to save etc

            #dump already recorded frames into filename as pre-event footage
            for bufferedframe in self.framebuffer:
                self.videowriter.write(bufferedframe)
            print("Pre Event Frames are saved!")

            self.onalert({
                "event": "INCIDENT_TRIGGERED",
                "type": alerttype,
                "description": description,
                "confidence": round(confidence, 2),
                "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "filename": filename
            })

        #for post event clip saving
        if self.isrecording:
            self.videowriter.write(labelledframe)

            if hasthreat:
                self.posteventcounter=0
            else:
                self.posteventcounter=self.posteventcounter+1

            if self.posteventcounter>=self.posteventframes:   #when the post event queue is full, stop the recording
                completedpath=self.activeincidentpath
                self.videowriter.release()
                self.isrecording=False
                self.consecutivehits=0                   #reset hit counter
                self.lastrecordingendtime=time.time()    
                self.framebuffer.clear()
                print("Post Event Recording Compelete")

                if completedpath and os.path.exists(completedpath):
                    if getattr(config, "blockchain", True):
                        self.decentralizedworker.submit(safedecentralizedworker, completedpath)
                        print(f"Decentralized Worker Active- Uploading {completedpath} to IPFS")
                    else:
                        print(f"[Test Mode] Blockchain disabled. Local clip saved: {completedpath}")