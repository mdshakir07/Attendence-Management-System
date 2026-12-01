import base64
import binascii
import math
from functools import lru_cache

import cv2
import numpy as np
from flask import current_app, has_app_context

from config import Config
from errors import ApiError

LEFT_EYE = [33, 160, 158, 133, 153, 144]
RIGHT_EYE = [362, 385, 387, 263, 373, 380]


def _setting(name):
    if has_app_context():
        return current_app.config[name]
    return getattr(Config, name)


@lru_cache(maxsize=1)
def _detector():
    detector = cv2.FaceDetectorYN_create(
        str(_setting("YUNET_MODEL_PATH")),
        "",
        (320, 320),
        float(_setting("FACE_DETECTION_CONFIDENCE")),
        0.3,
        5000,
    )
    if detector is None:
        raise RuntimeError("Unable to load the YuNet face detection model.")
    return detector


@lru_cache(maxsize=1)
def _recognizer():
    recognizer = cv2.FaceRecognizerSF_create(str(_setting("SFACE_MODEL_PATH")), "")
    if recognizer is None:
        raise RuntimeError("Unable to load the SFace recognition model.")
    return recognizer


@lru_cache(maxsize=1)
def _landmarker():
    from mediapipe.tasks import python as mediapipe_python
    from mediapipe.tasks.python import vision

    options = vision.FaceLandmarkerOptions(
        base_options=mediapipe_python.BaseOptions(
            model_asset_path=str(_setting("FACE_LANDMARKER_PATH"))
        ),
        running_mode=vision.RunningMode.IMAGE,
        num_faces=5,
        min_face_detection_confidence=0.5,
    )
    return vision.FaceLandmarker.create_from_options(options)


def decode_frame(image_data):
    if not isinstance(image_data, str) or not image_data.strip():
        raise ApiError("Image data is missing.", 400, "INVALID_IMAGE")
    encoded = image_data.strip()
    if encoded.startswith("data:"):
        encoded = encoded.split(",", 1)[-1]
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise ApiError("Image data could not be decoded.", 400, "INVALID_IMAGE")
    frame = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None or frame.size == 0:
        raise ApiError(
            "The captured image could not be read. Please retake it in good lighting.",
            400,
            "INVALID_IMAGE",
        )
    return frame


def detect_faces(frame):
    height, width = frame.shape[:2]
    detector = _detector()
    detector.setInputSize((width, height))
    _, faces = detector.detect(frame)
    return [] if faces is None else [face for face in faces]


def require_single_face(frame):
    faces = detect_faces(frame)
    if not faces:
        raise ApiError(
            "No face detected. Center your face inside the oval in good lighting and retake.",
            422,
            "NO_FACE_DETECTED",
        )
    if len(faces) > 1:
        raise ApiError(
            "Multiple faces detected. Ensure only you are in the camera frame.",
            422,
            "MULTIPLE_FACES",
        )
    return faces[0]


def extract_embedding(frame, face_box=None):
    face_box = require_single_face(frame) if face_box is None else face_box
    aligned = _recognizer().alignCrop(frame, face_box)
    feature = _recognizer().feature(aligned)
    return [float(value) for value in np.asarray(feature).flatten()]


def embedding_distance(first, second):
    if len(first) != len(second):
        raise ValueError("Face embeddings must have the same length.")
    return float(np.linalg.norm(np.asarray(first, dtype=float) - np.asarray(second, dtype=float)))


def embeddings_match(first, second, threshold=None):
    threshold = float(_setting("FACE_DISTANCE_THRESHOLD")) if threshold is None else float(threshold)
    distance = embedding_distance(first, second)
    return distance <= threshold, distance


def sharpness(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def compute_ear(landmarks):
    def point(index):
        landmark = landmarks[index]
        return float(landmark.x), float(landmark.y)

    def eye_ear(indices):
        p1, p2, p3, p4, p5, p6 = [point(i) for i in indices]
        vertical = (
            math.dist(p2, p6) + math.dist(p3, p5)
        )
        horizontal = 2 * math.dist(p1, p4)
        return vertical / horizontal if horizontal else 0.0

    return (eye_ear(LEFT_EYE) + eye_ear(RIGHT_EYE)) / 2


def extract_ear_values(frame):
    import mediapipe as mp

    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    result = _landmarker().detect(image)
    if not result.face_landmarks:
        return []
    return [compute_ear(landmarks) for landmarks in result.face_landmarks]


def detect_blink(ear_values, delta_threshold=None, closed_threshold=None):
    if len(ear_values) < 2:
        return False
    delta = float(_setting("EAR_DELTA_THRESHOLD")) if delta_threshold is None else float(delta_threshold)
    closed = float(_setting("EAR_CLOSED_THRESHOLD")) if closed_threshold is None else float(closed_threshold)
    return max(ear_values) - min(ear_values) >= delta and min(ear_values) <= closed


def _has_movement(face_boxes):
    if len(face_boxes) < 2:
        return False
    centers = [(float(box[0]) + float(box[2]) / 2, float(box[1]) + float(box[3]) / 2) for box in face_boxes]
    return any(
        math.dist(centers[index], centers[index - 1]) > 3
        for index in range(1, len(centers))
    )


def prepare_enrollment(image_data):
    frame = decode_frame(image_data)
    face_box = require_single_face(frame)
    return {
        "frame": frame,
        "face_encoding": extract_embedding(frame, face_box),
        "sharpness": sharpness(frame),
    }


def check_liveness(frames_data):
    if not isinstance(frames_data, (list, tuple)) or len(frames_data) < 2:
        raise ApiError(
            "Liveness check failed. Please capture the blink burst and try again.",
            403,
            "LIVENESS_FAILED",
        )

    frames, boxes, sharpness_values, ear_values = [], [], [], []
    minimum_sharpness = float(_setting("MIN_SHARPNESS"))
    for item in frames_data:
        frame = decode_frame(item)
        face_box = require_single_face(frame)
        blur_score = sharpness(frame)
        if blur_score < minimum_sharpness:
            raise ApiError(
                "Liveness check failed. The frame is blurry or looks like a screen recording.",
                403,
                "LIVENESS_FAILED",
            )
        frames.append(frame)
        boxes.append(face_box)
        sharpness_values.append(blur_score)
        ears = extract_ear_values(frame)
        if ears:
            ear_values.append(ears[0])

    blink = detect_blink(ear_values) if len(ear_values) >= 2 else False
    if not blink:
        if ear_values or not _has_movement(boxes):
            raise ApiError(
                "Liveness check failed. Please blink naturally when capturing your selfie.",
                403,
                "LIVENESS_FAILED",
            )
        method = "passive_motion"
    else:
        method = "active_blink"

    best = max(range(len(frames)), key=lambda index: sharpness_values[index])
    return {
        "frame": frames[best],
        "face_box": boxes[best],
        "method": method,
        "blink_detected": blink,
        "ears": ear_values,
    }
