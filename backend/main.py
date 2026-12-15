import cv2
import asyncio
import threading
import time
import queue
from pathlib import Path
import subprocess
import sys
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
from vision.recorder import ContinuousRecorder, IncidentRecorder
from vision.poseanalyzer import PoseThreatAnalyzer

import config

app=FastAPI(title="CIPHER")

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

currentframebytes=None
maineventloop=None
rawframequeue=queue.Queue(maxsize=1)

# Select GTX 1650 (CUDA device 0) if available
device=0 if torch.cuda.is_available() else "cpu"

'''modelpath=hf_hub_download(repo_id="Subh775/Threat-Detection-YOLOv8n", filename="weights/best.pt")
model=YOLO(modelpath)    #initializing model'''

posemodel=YOLO("models/yolov8n-pose.pt")

threatmodelpath=hf_hub_download(repo_id="Subh775/Threat-Detection-YOLOv8n", filename="weights/best.pt")
#threatmodelpath=hf_hub_download("Subh775/Firearm_Detection_Yolov8n", "weights/best.pt")
#threatmodelpath = "models/ahsan_weapon_best.pt"
#threatmodel=YOLO(threatmodelpath)
threatmodel=YOLO("models/yolov8s.pt")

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


#Producer Thread: Pulls frames from the camera and places them onto the queue
def streamreaderthread():
    global rawframequeue
    recorder=ContinuousRecorder()
    capture=cv2.VideoCapture(config.cameraurl) 
    
    while True:
        if not capture.isOpened():                      #if no video feed is available
            print("The Camera is not Connected. Retrying in 1s")
            time.sleep(1)    
            capture=cv2.VideoCapture(config.cameraurl)  
            continue

        #try and check if read is success, else print message
        try:
            success,frame=capture.read()            #if camera feed is available: read the frame
        except cv2.error as e:
            print(f"OpenCV read error: {e}. Re-establishing stream...")
            capture.release()
            gc.collect()
            time.sleep(1)
            capture=cv2.VideoCapture(config.cameraurl)
            continue

        if not success:
            print("Dropped Frame. Re-establishing the stream")
            capture.release()
            time.sleep(1)
            capture=cv2.VideoCapture(config.cameraurl)
            continue

        recorder.writeframes(frame)   #calling the recording class for recording raw footage to NVR
        
        if rawframequeue.full():        #when the new frame is grabbed, but the queue is full
            try:
                rawframequeue.get_nowait()  #delete the current frame
            except queue.Empty:
                pass

        try:
            rawframequeue.put_nowait(frame) #insert the new frame into the queue.
        except queue.Full:
            pass


#Consumer Thread: Pulls the latest frames from the Queue and runs Yolo Inference
def inferenceworkerthread():
    global currentframebytes
    requiredhits=2

    occlusiondetector=AdaptiveOcclusionDetector()
    incidentrecorder=IncidentRecorder(dispatchalert)
    poseanalyzer=PoseThreatAnalyzer()
    weaponstreak=0
    requiredweaponframes=3
    occlusioncounter=0
    occlusiontriggerframes=20
    
    while True:
        try:
            frame=rawframequeue.get(timeout=1.0)    #get the frame from the queue
        except queue.Empty:
            continue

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

        poseresults=posemodel(frame, conf=0.45, device=device, imgsz=640, verbose=False)      #classes=[0] targets persons only, verbose=False suppresses thinking logs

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
                    threatresults=threatmodel(handcrop, classes=config.targetclass, conf=config.confidence, device=device, imgsz=320, verbose=False)      #classes=[0] targets persons only, verbose=False suppresses thinking logs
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

        '''#YOLO Proccessing here
        result=model(frame, classes=config.targetclass, conf=config.confidence, imgsz=640, verbose=False)      #classes=[0] targets persons only, verbose=False suppresses thinking logs
        labelledframe=result[0].plot()

        boxes=result[0].boxes                   #check if there is any event happening
        for box in result[0].boxes:
            classid=int(box.cls[0])
            confidence=float(box.conf[0])
            classname=model.names[classid]
            print(f"Detected: {classname} ({classid}) with {confidence:.2f} confidence")

        hasthreat=len(boxes)>0
        incidentrecorder.update(labelledframe, hasthreat)
        #compressing video frames to JPEG Images
        _,buffer=cv2.imencode('.jpg',labelledframe)
        currentframebytes=buffer.tobytes()'''


@app.on_event("startup")
async def startupevent():
    global maineventloop
    maineventloop=asyncio.get_running_loop()

    #Start the camera recorder loop
    readerthread=threading.Thread(target=streamreaderthread, daemon=True)
    readerthread.start()

    #Start the processing thread 
    workerthread=threading.Thread(target=inferenceworkerthread, daemon=True)
    workerthread.start()
    print("Both Reader and Inference worker Thread has started!")


#this endpoint will be used by frontend to stream video
@app.websocket("/ws/video")
async def videowebsocket(websocket: WebSocket):         
    await websocket.accept()
    print("Client connected to WebSocket")

    try:
        while True:
            if currentframebytes:
                await websocket.send_bytes(currentframebytes)   #send bytes to software
                await asyncio.sleep(0.033)          #30FPS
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
            # Keeps connection open and receives client heartbeat/pings
            await websocket.receive_text()
    except WebSocketDisconnect:
        alertmanager.disconnect(websocket)
    except Exception:
        alertmanager.disconnect(websocket)

@app.get("/")
async def get_test_page():
    """Serves a basic HTML page to test the WebSocket stream."""
    return FileResponse("templates/stream.html")

#for laptop only
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app,port=8000)

#cross platform- use ipcongif IPv4 Addess as host
'''if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app,host="0.0.0.0" ,port=8000)'''

