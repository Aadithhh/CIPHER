cameraurl="http://127.0.0.1:5001/"      #url of the live stream. code from camsimulation.py
targetfps=15.0

# Recording & Clips
preeventtime=8
posteventtime=8
cooldowntime=5
incidentsdir="incidents"
recordingsdir="recordings/"
nvrsegmentduration=120

# YOLO Detection
yolomodel="yolov8s.pt"
targetclass=[43,76,67]
confidence=0.70
requiredhits=2

# Occlusion Detection
caliberationframes=60
occlussiontriggerframes=20

blockchain=False