import sys
import cv2
import asyncio
import threading
import time
import queue
import os
import gc
import torch
from fastapi.responses import FileResponse
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from ultralytics import YOLO
from huggingface_hub import hf_hub_download

#authentication route import
from auth.authroute import router as authrouter 

#client and admin route import
from routes.clientroute import router as clientrouter
from routes.adminroute import router as adminrouter

#vision pipeline function imports
from vision.occlusion import AdaptiveOcclusionDetector
from vision.recorder import IncidentRecorder
from vision.poseanalyzer import PoseThreatAnalyzer

import config

app=FastAPI(title="CIPHER - Video Feed")

#other routes
app.include_router(authrouter)
app.include_router(clientrouter)
app.include_router(adminrouter)

orgins=["http://localhost:5173", "http://localhost:5174"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Set your test video path here (or pass via CLI: python videomain.py yourvideo.mp4)
videopath=sys.argv[1] if len(sys.argv)>1 else "test_video.mp4"
loopvideo=True

currentframebytes=None
maineventloop=None
rawframequeue=queue.Queue(maxsize=1)
resettrackersflag=False

# Select GTX 1650 (CUDA device 0) if available
device=0 if torch.cuda.is_available() else "cpu"

posemodel=YOLO("models/yolov8n-pose.pt")

threatmodelpath=hf_hub_download(repo_id="Subh775/Threat-Detection-YOLOv8n", filename="weights/best.pt")
#threatmodelpath = "models/ahsan_weapon_best.pt"
threatmodel=YOLO(threatmodelpath)
#threatmodel=YOLO("models/yolov8s.pt")

print(f"[CIPHER] Both models loaded on {'GPU (0)' if device==0 else 'CPU'}")

class ConnectionManager:
    def __init__(self):
        self.activeconnections: list[WebSocket]=[]

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.activeconnections.append(websocket)
        print(f"New Client Connected. ({len(self.activeconnections)}) ")

    def disconnect(self, websocket: WebSocket):
        if websocket in self.activeconnections:
            self.activeconnections.remove(websocket)
            print(f"Client Disconnected. ({len(self.activeconnections)}) ")

    async def broadcast(self,data: dict):
        for connection in list(self.activeconnections):
            try:
                await connection.send_json(data)
            except:
                self.disconnect(connection)

alertmanager=ConnectionManager()

def dispatchalert(payload: dict):
    global maineventloop
    if maineventloop is not None and maineventloop.is_running():
        asyncio.run_coroutine_threadsafe(alertmanager.broadcast(payload), maineventloop)


#Producer Thread: Reads frames from the video file at native FPS and places them onto the queue
def videoreaderthread():
    global rawframequeue, resettrackersflag

    if not os.path.exists(videopath):
        print(f"[CIPHER ERROR] Video file not found: {videopath}")
        return

    capture=cv2.VideoCapture(videopath)
    videofps=capture.get(cv2.CAP_PROP_FPS)
    if videofps<=0 or videofps>120:
        videofps=30.0
    framedelay=1.0/videofps
    print(f"[CIPHER] Playing video '{videopath}' at {videofps:.1f} FPS")

    while True:
        loopstart=time.time()

        if not capture.isOpened():
            print(f"[CIPHER ERROR] Could not open video: {videopath}")
            break

        try:
            success,frame=capture.read()
        except cv2.error as e:
            print(f"OpenCV read error: {e}")
            capture.release()
            gc.collect()
            break

        if not success:
            if loopvideo:
                print("[CIPHER] End of video reached. Restarting from frame 0...")
                capture.set(cv2.CAP_PROP_POS_FRAMES, 0)
                resettrackersflag=True
                continue
            else:
                print("[CIPHER] Video playback finished.")
                capture.release()
                break

        if rawframequeue.full():
            try:
                rawframequeue.get_nowait()
            except queue.Empty:
                pass

        try:
            rawframequeue.put_nowait(frame)
        except queue.Full:
            pass

        # Pace playback to match the video's native frame rate
        elapsed=time.time()-loopstart
        sleepfor=framedelay-elapsed
        if sleepfor>0:
            time.sleep(sleepfor)


#Consumer Thread: Pulls the latest frames from the Queue and runs Inference
def inferenceworkerthread():
    global currentframebytes, resettrackersflag

    occlusiondetector=AdaptiveOcclusionDetector()
    incidentrecorder=IncidentRecorder(dispatchalert)
    poseanalyzer=PoseThreatAnalyzer()
    weaponstreak=0
    requiredweaponframes=3
    occlusioncounter=0
    occlusiontriggerframes=20
    
    while True:
        try:
            frame=rawframequeue.get(timeout=1.0)
        except queue.Empty:
            continue

        if resettrackersflag:
            poseanalyzer.prevtracks=[]
            weaponstreak=0
            occlusioncounter=0
            resettrackersflag=False

        isoccluded,contrastratio,sharpnessratio=occlusiondetector.update(frame)
        
        if occlusiondetector.iscalibrated:
            if isoccluded:
                occlusioncounter=occlusioncounter+1
                print("The CAMERA IS OBSTRUCTED!!!!")
            else:
                occlusioncounter=0

        labelledframe=frame.copy()
        frameheight,framewidth,_=frame.shape
        hasthreat=False
        framehasweapon=False
        alerttype=""
        alertdescription=""
        topconfidence=0.0

        if occlusioncounter>=occlusiontriggerframes:
            hasthreat=True
            alerttype="CAMERA_TAMPER"
            alertdescription="Camera lens obstructed or covered"
            topconfidence=1.0

        poseresults=posemodel(frame, conf=0.45, device=device, imgsz=640, verbose=False)

        if poseresults[0].keypoints is not None and len(poseresults[0].keypoints.data)>0:
            personboxes=poseresults[0].boxes.xyxy.cpu().numpy().astype(int)
            for idx,personkpts in enumerate(poseresults[0].keypoints.data):
                #Scale crop radius dynamically from person height (clamped between 90px and 220px)
                px1,py1,px2,py2=personboxes[idx]
                pheight=py2-py1
                halfbox=max(90, min(220, int(pheight*0.24)))

                #(elbow_idx, wrist_idx): (7,9)=Left Arm, (8,10)=Right Arm
                for elbowidx,wristidx in [(7,9),(8,10)]:
                    wx,wy,wconf=personkpts[wristidx].cpu().numpy()
                    if wconf<0.45:
                        continue

                    ex,ey,econf=personkpts[elbowidx].cpu().numpy()

                    #Shift crop center forward from wrist along forearm vector toward held object
                    if econf>=0.45:
                        cx=int(wx+0.35*(wx-ex))
                        cy=int(wy+0.35*(wy-ey))
                    else:
                        cx,cy=int(wx),int(wy)

                    cropx1=max(0,cx-halfbox)
                    cropy1=max(0,cy-halfbox)
                    cropx2=min(framewidth,cx+halfbox)
                    cropy2=min(frameheight,cy+halfbox)

                    handcrop=frame[cropy1:cropy2,cropx1:cropx2]
                    if handcrop.size==0:
                        continue

                    croparea=(cropx2-cropx1)*(cropy2-cropy1)
                    cv2.rectangle(labelledframe, (cropx1,cropy1), (cropx2,cropy2), (255,180,0), 2)

                    #run the threat analysis model on the cropped part
                    threatresults=threatmodel(handcrop, classes=None, conf=config.confidence, device=device, imgsz=320, verbose=False)
                    threatboxes=threatresults[0].boxes

                    for tbox in threatboxes:
                        tx1,ty1,tx2,ty2=tbox.xyxy[0].cpu().numpy().astype(int)
                        boxarea=(tx2-tx1)*(ty2-ty1)

                        #Reject oversized false positives that span most of the torso/body
                        if croparea>0 and (boxarea/croparea)>0.65:
                            continue

                        framehasweapon=True
                        classid=int(tbox.cls[0])
                        confidence=float(tbox.conf[0])
                        classname=threatmodel.names[classid]

                        if confidence>=topconfidence:
                            topconfidence=confidence
                            alerttype="WEAPON_DETECTED"
                            alertdescription=f"{classname.capitalize()} detected ({int(confidence*100)}%)"

                        fullx1=tx1+cropx1
                        fully1=ty1+cropy1
                        fullx2=tx2+cropx1
                        fully2=ty2+cropy1

                        print(f"[CIPHER ALERT] {classname} ({classid}) inside person ROI | conf: {confidence:.2f}")
                        cv2.rectangle(labelledframe, (fullx1,fully1), (fullx2,fully2), (0,0,255), 2)
                        cv2.putText(labelledframe, f"{classname} {confidence:.2f}",
                                    (fullx1, max(20, fully1-8)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0,0,255), 2)
                        
            weaponstreak=(weaponstreak+1) if framehasweapon else 0
            if weaponstreak>=requiredweaponframes:
                hasthreat=True
                print(f"[CIPHER ALERT] Confirmed weapon in hand ROI ({weaponstreak} frames)")

            hasposealert,posealerts=poseanalyzer.update(personboxes, poseresults[0].keypoints.data)
            if hasposealert:
                hasthreat=True
                for ax1,ay1,ax2,ay2,reason,prob in posealerts:
                    print(f"[CIPHER POSE ALERT] {reason} | prob: {prob:.2f}")
                    if prob>=topconfidence and alerttype!="WEAPON_DETECTED":
                        topconfidence=prob
                        alerttype="AGGRESSIVE_MOTION"
                        alertdescription=f"Aggressive motion detected ({int(prob*100)}%)"
                    cv2.rectangle(labelledframe, (ax1,ay1), (ax2,ay2), (0,140,255), 2)
                    cv2.putText(labelledframe, f"{reason} {prob:.2f}",
                                (ax1, max(20, ay1-10)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0,140,255), 2)                    
        else:
            weaponstreak=0
            poseanalyzer.prevtracks=[]
                
        incidentrecorder.update(labelledframe, hasthreat, alerttype, alertdescription, topconfidence)

        #Compress and push to WebSocket stream
        _,buffer=cv2.imencode('.jpg', labelledframe)
        currentframebytes=buffer.tobytes()


@app.on_event("startup")
async def startupevent():
    global maineventloop
    maineventloop=asyncio.get_running_loop()

    readerthread=threading.Thread(target=videoreaderthread, daemon=True)
    readerthread.start()

    workerthread=threading.Thread(target=inferenceworkerthread, daemon=True)
    workerthread.start()
    print("Both Video Reader and Inference Worker Threads have started!")


@app.websocket("/ws/video")
async def videowebsocket(websocket: WebSocket):         
    await websocket.accept()
    print("Client connected to WebSocket")

    try:
        while True:
            if currentframebytes:
                await websocket.send_bytes(currentframebytes)
                await asyncio.sleep(0.033)
            else:
                await asyncio.sleep(0.05)
    except WebSocketDisconnect:
        print("Client disconnected")
    except Exception as e:
        print(f"WebSocket error: {e}")

@app.websocket("/ws/alerts")
async def alertswebsocket(websocket: WebSocket):
    await alertmanager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        alertmanager.disconnect(websocket)
    except Exception:
        alertmanager.disconnect(websocket)

@app.get("/")
async def get_test_page():
    """Serves a basic HTML page to test the WebSocket stream."""
    return FileResponse("templates/stream.html")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, port=8000)