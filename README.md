# VigilanceAI – AI-Powered Threat Detection for Intelligent Surveillance

VigilanceAI is an AI-powered intelligent surveillance project designed to support real-time monitoring of CCTV and camera feeds. It aims to reduce the effort involved in continuous manual monitoring by detecting potential security threats, analyzing suspicious activity, generating alerts, and maintaining incident records.

## Problem Statement

Traditional CCTV surveillance depends heavily on people continuously watching multiple camera feeds. This can lead to fatigue, human error, missed incidents, and delayed responses. VigilanceAI explores an automated approach using computer vision and deep learning to identify potential threats and support faster security response.

## Objectives

- Detect potential threats such as weapons, unauthorized intrusions, and loitering.
- Identify and track people across surveillance frames.
- Support authorized-staff identification and facial-expression analysis.
- Generate alerts and maintain incident records for monitoring and review.
- Develop an intelligent surveillance workflow with real-time video processing.

;; ## Key Modules

;; | Module | Purpose | Current status |
;; |---|---|---|
;; | Weapon detection | Detect weapon classes in video frames | Partially completed: initial model integration; accuracy improvements are under development |
;; | Person detection and tracking | Detect people and maintain tracking across frames | Partially completed: initial detection and tracking setup; tracking reliability is under development |
;; | Facial-expression recognition | Analyze facial expressions | Pending: model not yet loaded; integration is under development |
;; | Staff verification | Identify authorized staff | Pending: verification model not yet loaded; integration is under development |
;; | Threat analysis | Analyze suspicious activity | Partially completed: initial analysis pipeline; suspicious-activity analysis is under development |
;; | Alerts and incident logging | Present alerts and maintain incident records | Partially completed: initial interface setup; automated alerts and incident storage are under development |



## System Workflow

1. **Video input:** Receive a live CCTV/camera feed or an uploaded image/video.
2. **Frame processing:** Decode the video and extract frames for analysis.
3. **Preprocessing:** Prepare frames in the input format expected by the detection model.
4. **AI-based detection:** Run the relevant detection modules, including weapon detection and person/zone analysis.
5. **Threat analysis:** Pass detection information to the threat-analysis and decision workflow.
6. **Alerts and records:** Present alerts and support incident monitoring through the dashboard.

### Weapon Detection Workflow

The presentation describes the following weapon-detection flow:

- Capture a live camera feed or accept an uploaded image/video.
- Extract frames and resize the input to **320 × 320**.
- Run the YOLO detection model (`best.pt`, Ultralytics 8.3.12).
- Predict bounding boxes, class labels, and confidence scores for the classes **handgun, knife, and rifle**.
- Apply confidence filtering at **0.65 or above**.
- Return detection results to the dashboard and generate an incident alert when configured.

### Person / Zone Analysis Workflow

The person/zone workflow uses a YOLO-based person detector with frame processing, preprocessing, prediction, and confidence filtering. It is intended to support person detection, zone-related analysis, loitering alerts, suspicious-activity flags, and incident records. Tracking is part of the project workflow and is being improved.

## Technology Stack

| Area | Technologies |
|---|---|
| Programming language | Python |
| Backend framework | FastAPI |
| Deep learning | PyTorch |
| Computer vision | OpenCV |
| Object detection | YOLOv8 / YOLO11 |
| Object tracking | ByteTrack / DeepSORT |
| Frontend | React.js, HTML, CSS, JavaScript |
| Database | MySQL |

## Application Screenshots

The following screenshots are taken from the project presentation.

### Detection interface
![VigilanceAI detection interface](assets/detection-interface.png)

### Monitoring dashboard
![VigilanceAI monitoring dashboard](assets/monitoring-dashboard.png)

### Alerts and incident logging
![VigilanceAI alerts and incident logging](assets/alerts-incident-logging.png)


## Repository Structure

The structure below is a suggested organization. Adjust the paths to match the actual repository.

```text
VigilanceAI/
├── backend/
├── frontend/
├── models/
├── assets/
│   ├── detection-interface.png
│   ├── monitoring-dashboard.png
│   └── alerts-incident-logging.png
└── README.md
```

## Setup and Execution

The presentation identifies the main technologies but does not specify the exact dependency files, environment variables, or run commands. Use the commands below only if they match the current repository layout.

### Backend (FastAPI)

```bash
cd backend
# Activate your Python virtual environment, if applicable.
pip install -r requirements.txt
uvicorn main:app --reload
```

### Frontend (React)

```bash
cd frontend
npm install
npm run dev
```

If your backend entry point or frontend folder has a different name, update these commands to match the repository.

## Future Development

- Improve weapon-detection accuracy.
- Improve person tracking reliability.
- Complete facial-expression recognition and staff verification model integration.
- Extend suspicious-activity analysis.
- Implement automated alert generation and incident storage.

