#!/usr/bin/env python3
"""Run the Android form pipeline phase-by-phase and emit a visual HTML report."""

from __future__ import annotations

import argparse
import html
import json
import math
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw, ImageFont, ImageOps

from document_standardization import (
    CANONICAL_HEIGHT,
    CANONICAL_WIDTH,
    register_from_anchors,
    register_from_template,
    standardize_initial,
    normalize_illumination,
)


@dataclass
class Detection:
    center_x: float
    center_y: float
    width: float
    height: float
    angle: float
    confidence: float
    class_id: int = 0


class CheckboxLinearClassifier:
    def __init__(self, path: Path):
        artifact = json.loads(path.read_text())
        self.size = int(artifact["input_size"])
        self.threshold = float(artifact["threshold"])
        self.intercept = float(artifact.get("intercept",0))
        self.weights = np.asarray(artifact.get("weights",[]), dtype=np.float32)
        self.session = None
        if artifact.get('model'):
            options=ort.SessionOptions();options.intra_op_num_threads=2;options.inter_op_num_threads=1
            self.session=ort.InferenceSession(str(path.parent.parent/artifact['model']),sess_options=options,providers=['CPUExecutionProvider'])

    def probability(self, crop: np.ndarray) -> float:
        resized = cv2.resize(crop, (self.size, self.size), interpolation=cv2.INTER_LINEAR).astype(np.float32)
        if self.session is not None:
            tensor=(resized.transpose(2,0,1)[None]/127.5-1).astype(np.float32)
            logit=float(self.session.run(None,{self.session.get_inputs()[0].name:tensor})[0].flat[0])
            from checkbox_mark_evidence import refine_probability
            return refine_probability(crop,1./(1.+math.exp(-np.clip(logit,-30.,30.))))
        gray = resized[:,:,2]*.299 + resized[:,:,1]*.587 + resized[:,:,0]*.114
        gray = (gray - gray.mean()) / max(8.0, float(gray.std()))
        blue, _, red = cv2.split(resized)
        vector = np.concatenate((gray.reshape(-1), [(blue - red).mean() / 64.0, (blue - red).std() / 64.0]))
        logit = float(vector @ self.weights + self.intercept)
        return 1.0 / (1.0 + math.exp(-np.clip(logit, -30.0, 30.0)))

    def checked(self, crop: np.ndarray) -> bool:
        return self.probability(crop) >= self.threshold


class PpOcrV6:
    def __init__(self, assets: Path) -> None:
        self.assets = assets
        self.sessions: dict[Path, ort.InferenceSession] = {}
        self.dictionaries: dict[Path, list[str]] = {}

    def _session(self, path: Path) -> ort.InferenceSession:
        if path not in self.sessions:
            options = ort.SessionOptions()
            options.intra_op_num_threads = 2
            options.inter_op_num_threads = 1
            self.sessions[path] = ort.InferenceSession(str(path), sess_options=options)
        return self.sessions[path]

    def recognize(self, crop: np.ndarray, directory: str) -> dict[str, Any]:
        model_dir = self.assets / directory
        session = self._session(model_dir / "recognizer.onnx")
        metadata_path = model_dir / "input_configuration.json"
        metadata = json.loads(metadata_path.read_text()) if metadata_path.exists() else {}
        shape = session.get_inputs()[0].shape
        input_height = int(shape[2]) if isinstance(shape[2], int) else int(metadata.get("height", 48))
        input_width = int(shape[3]) if isinstance(shape[3], int) else round(320 * input_height / 48)
        if isinstance(metadata.get("width"), int): input_width = metadata["width"]
        if metadata.get("preprocessing", "raw") != "raw":
            from robust_crop_processing import preprocess_crop
            crop = preprocess_crop(crop, metadata["preprocessing"])
        height, width = crop.shape[:2]
        resized_width = input_width if metadata.get("resize_mode") == "stretch" else max(1, min(input_width, math.ceil(input_height * width / height)))
        resized = cv2.resize(crop, (resized_width, input_height), interpolation=cv2.INTER_LINEAR)
        pixels = np.zeros((1, 3, input_height, input_width), dtype=np.float32)
        pixels[0, :, :, :resized_width] = resized.astype(np.float32).transpose(2, 0, 1) / 127.5 - 1.0
        probabilities = session.run(None, {session.get_inputs()[0].name: pixels})[0][0]
        if model_dir not in self.dictionaries:
            characters = (model_dir / "ppocrv6_dict.txt").read_text(encoding="utf-8").splitlines()
            self.dictionaries[model_dir] = [""] + characters + [" "]
        dictionary = self.dictionaries[model_dir]
        if probabilities.shape[-1]!=len(dictionary):
            raise ValueError('Recognizer output classes do not match the character dictionary')
        indices = probabilities.argmax(axis=1)
        scores = probabilities.max(axis=1)
        selected = [index for index in range(len(indices)) if indices[index] != 0 and (index == 0 or indices[index] != indices[index - 1])]
        text = "".join(dictionary[int(indices[index])] for index in selected).strip()
        preview = np.full((input_height, input_width, 3), 128, dtype=np.uint8)
        preview[:, :resized_width] = resized
        return {
            "text": text,
            "confidence": float(np.mean(scores[selected])) if selected else 0.0,
            "tokens": [int(indices[index]) for index in selected],
            "pieces": [dictionary[int(indices[index])] for index in selected],
            "ocr_input": preview,
        }


def load_image(path: Path) -> np.ndarray:
    image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    image.thumbnail((4096, 4096), Image.Resampling.LANCZOS)
    return cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR)


def letterbox(source: np.ndarray, size: int) -> tuple[np.ndarray, float, float, float]:
    height, width = source.shape[:2]
    scale = min(size / width, size / height)
    resized_width = max(1, round(width * scale))
    resized_height = max(1, round(height * scale))
    resized = cv2.resize(source, (resized_width, resized_height), interpolation=cv2.INTER_LINEAR)
    left = (size - resized_width) / 2.0
    top = (size - resized_height) / 2.0
    output = np.full((size, size, 3), 114, dtype=np.uint8)
    x = round(left)
    y = round(top)
    output[y : y + resized_height, x : x + resized_width] = resized
    return output, scale, left, top


def axis_iou(first: Detection, second: Detection) -> float:
    def extent(box):
        cosine,sine=abs(math.cos(box.angle)),abs(math.sin(box.angle))
        return box.width*cosine+box.height*sine,box.width*sine+box.height*cosine
    fw,fh=extent(first);sw,sh=extent(second)
    left = max(first.center_x - fw / 2, second.center_x - sw / 2)
    top = max(first.center_y - fh / 2, second.center_y - sh / 2)
    right = min(first.center_x + fw / 2, second.center_x + sw / 2)
    bottom = min(first.center_y + fh / 2, second.center_y + sh / 2)
    intersection = max(0.0, right - left) * max(0.0, bottom - top)
    union = fw*fh+sw*sh-intersection
    return intersection / union if union > 0 else 0.0


def run_detector(
    source: np.ndarray,
    session: ort.InferenceSession,
    config: dict[str, Any],
    expected_classes: int,
) -> tuple[list[Detection], np.ndarray, tuple[int, ...]]:
    size = int(config["input"]["width"])
    prepared, scale, left, top = letterbox(source, size)
    tensor = cv2.cvtColor(prepared, cv2.COLOR_BGR2RGB).astype(np.float32).transpose(2, 0, 1)[None] / 255.0
    output = session.run(None, {session.get_inputs()[0].name: tensor})[0][0]
    class_count = output.shape[0] - 5
    if class_count != expected_classes:
        raise ValueError(f"Detector has {class_count} classes, expected {expected_classes}")
    candidates: list[Detection] = []
    for candidate in range(output.shape[1]):
        scores = output[4 : 4 + class_count, candidate]
        class_id = int(np.argmax(scores))
        confidence = float(scores[class_id])
        if confidence < float(config["confidence_threshold"]):
            continue
        detection = Detection(
            center_x=(float(output[0, candidate]) - left) / scale,
            center_y=(float(output[1, candidate]) - top) / scale,
            width=float(output[2, candidate]) / scale,
            height=float(output[3, candidate]) / scale,
            angle=float(output[-1, candidate]),
            confidence=confidence,
            class_id=class_id,
        )
        if detection.width >= 2 and detection.height >= 2:
            candidates.append(detection)
    threshold = float(config.get("iou_threshold", 0.45))
    maximum = int(config.get("maximum_detections", 150))
    kept: list[Detection] = []
    for candidate in sorted(candidates, key=lambda item: item.confidence, reverse=True):
        if len(kept) >= maximum:
            break
        if not any(item.class_id == candidate.class_id and axis_iou(item, candidate) > threshold for item in kept):
            kept.append(candidate)
    return kept, prepared, tuple(output.shape)


def local_center(detection: Detection, anchor: Detection) -> tuple[float, float]:
    cosine = math.cos(anchor.angle)
    sine = math.sin(anchor.angle)
    dx = detection.center_x - anchor.center_x
    dy = detection.center_y - anchor.center_y
    return (
        0.5 + (dx * cosine + dy * sine) / max(anchor.width, 1.0),
        0.5 + (-dx * sine + dy * cosine) / max(anchor.height, 1.0),
    )


def association_cost(region: list[float], anchor: Detection, handwriting: Detection, presence_only: bool = False, pressure_pair: bool = False, numeric: bool = False) -> float:
    x, y = local_center(handwriting, anchor)
    x1, y1, x2, y2 = region
    region_width = max(x2 - x1, 0.2)
    region_height = max(y2 - y1, 0.5)
    # Screen/print grids sometimes create huge boxes covering several fields.
    # Keep those out of single-line assignments so close-range detection can
    # retry the field instead of sending a page heading to OCR.
    if handwriting.height>region_height*anchor.height*3 or handwriting.width>region_width*anchor.width*(4. if pressure_pair else 2.5 if numeric else 1.5):
        return 10.0
    relative_angle=handwriting.angle-anchor.angle
    half_width=(abs(math.cos(relative_angle))*handwriting.width+abs(math.sin(relative_angle))*handwriting.height)/(2*max(anchor.width,1.))
    # A label wholly beside a writable area is not writing in that field.
    # Preserve words that straddle its boundary, even if their center is outside.
    if x+half_width<x1 or x-half_width>x2:
        return 10.0
    outside_x = max(x1 - x, 0.0) + max(x - x2, 0.0)
    outside_y = max(y1 - y, 0.0) + max(y - y2, 0.0)
    outside = math.hypot(outside_x / region_width, outside_y / region_height)
    if presence_only and outside>.05:
        return 10.0
    if outside > 0.65:
        return 10.0
    expected_x = (x1 + x2) / 2
    expected_y = (y1 + y2) / 2
    center = math.hypot((x - expected_x) / region_width, (y - expected_y) / region_height)
    angle = abs((handwriting.angle - anchor.angle + math.pi / 2) % math.pi - math.pi / 2)
    return outside * 3 + center * 0.35 + angle * 0.08 + (1 - handwriting.confidence) * 0.6


def hungarian(cost: np.ndarray) -> list[int]:
    rows, columns = cost.shape
    row_potential = np.zeros(rows + 1, dtype=np.float64)
    column_potential = np.zeros(columns + 1, dtype=np.float64)
    matched_row = np.zeros(columns + 1, dtype=np.int32)
    path = np.zeros(columns + 1, dtype=np.int32)
    for row in range(1, rows + 1):
        matched_row[0] = row
        current_column = 0
        minimum = np.full(columns + 1, np.inf)
        used = np.zeros(columns + 1, dtype=bool)
        while True:
            used[current_column] = True
            current_row = matched_row[current_column]
            delta = np.inf
            next_column = 0
            for column in range(1, columns + 1):
                if used[column]:
                    continue
                reduced = cost[current_row - 1, column - 1] - row_potential[current_row] - column_potential[column]
                if reduced < minimum[column]:
                    minimum[column] = reduced
                    path[column] = current_column
                if minimum[column] < delta:
                    delta = minimum[column]
                    next_column = column
            for column in range(columns + 1):
                if used[column]:
                    row_potential[matched_row[column]] += delta
                    column_potential[column] -= delta
                else:
                    minimum[column] -= delta
            current_column = next_column
            if matched_row[current_column] == 0:
                break
        while current_column != 0:
            previous = path[current_column]
            matched_row[current_column] = matched_row[previous]
            current_column = previous
    result = [-1] * rows
    for column in range(1, columns + 1):
        if matched_row[column] > 0:
            result[matched_row[column] - 1] = column - 1
    return result


def match_handwriting(
    anchors_by_class: dict[int, Detection],
    anchors: list[dict[str, Any]],
    handwriting: list[Detection],
) -> tuple[dict[str, Detection], dict[str, float]]:
    fields: list[dict[str, Any]] = []
    for anchor in anchors:
        if int(anchor["class_id"]) not in anchors_by_class:
            continue
        if anchor["field_type"] in {"text", "number", "numeric"}:
            fields.append(anchor)
        for option in anchor.get("options", []):
            if option.get("handwriting_presence", False):
                fields.append(anchor | {"relative_crop": option["relative_crop"],"presence_only":True})
    if not fields or not handwriting:
        return {}, {}
    costs = np.full((len(fields), len(handwriting) + len(fields)), 2.5, dtype=np.float64)
    for row, field in enumerate(fields):
        detected_anchor = anchors_by_class[int(field["class_id"])]
        for column, hand in enumerate(handwriting):
            costs[row, column] = association_cost(field["relative_crop"], detected_anchor, align_reading_axis(hand,detected_anchor.angle),field.get('presence_only',False),field['field_id'].endswith(('systolic_bp_mmhg','diastolic_bp_mmhg')),field.get('ocr_route') in ('numeric','date'))
    # An extra word belonging inside Province must not fill a blank Region
    # merely because that other field has no primary detection yet.
    for column,hand in enumerate(handwriting):
        owners=[]
        for row,field in enumerate(fields):
            x,y=local_center(hand,anchors_by_class[int(field['class_id'])])
            a,b,c,d=field['relative_crop']
            if a<=x<=c and b<=y<=d:owners.append(row)
        if owners:
            for row in range(len(fields)):
                if row not in owners:costs[row,column]=10.
    assignment = hungarian(costs)
    matches: dict[str, Detection] = {}
    scores: dict[str, float] = {}
    used=set()
    for row, column in enumerate(assignment):
        if 0 <= column < len(handwriting) and costs[row, column] < 2.5:
            field_id = fields[row]["field_id"]
            matches[field_id] = align_reading_axis(handwriting[column],anchors_by_class[int(fields[row]['class_id'])].angle)
            scores[field_id] = float(costs[row, column])
            used.add(column)
    for field in fields:
        field_id=field['field_id']
        if field.get('presence_only') or field_id not in matches:continue
        primary=matches[field_id];anchor=anchors_by_class[int(field['class_id'])]
        cluster=[primary]
        while True:
            added=False
            for index,candidate in enumerate(handwriting):
                candidate=align_reading_axis(candidate,anchor.angle)
                owned_elsewhere=any(other['field_id']!=field_id and all(a<=v<=b for v,a,b in zip(local_center(candidate,anchors_by_class[int(other['class_id'])]),other['relative_crop'][:2],other['relative_crop'][2:])) for other in fields)
                if index in used or owned_elsewhere or not compatible_fragment(primary,cluster,candidate,anchor,field['relative_crop']):continue
                cluster.append(candidate);used.add(index);added=True
            if not added:break
        if len(cluster)>1:
            matches[field_id]=enclose_handwriting(cluster,primary.angle)
            scores[field_id]=association_cost(field['relative_crop'],anchor,matches[field_id])
    return matches, scores


def align_reading_axis(box,field_angle):
    """Choose the OBB axis nearest the printed line, including tall short words."""
    delta=(box.angle-field_angle+math.pi/2)%math.pi-math.pi/2
    width,height=box.width,box.height
    if delta>math.pi/4:
        delta-=math.pi/2;width,height=height,width
    elif delta<-math.pi/4:
        delta+=math.pi/2;width,height=height,width
    return Detection(float(box.center_x),float(box.center_y),float(width),float(height),
        float(field_angle+delta),float(box.confidence),box.class_id)


def projected_box(box,origin,angle):
    corners=local_corners(box,[0,0,1,1])-np.float32(origin)
    cosine,sine=math.cos(angle),math.sin(angle)
    projected=corners@np.float32([[cosine,-sine],[sine,cosine]])
    return np.r_[projected.min(axis=0),projected.max(axis=0)]


def compatible_fragment(primary,cluster,candidate,anchor,region):
    x,y=local_center(candidate,anchor)
    mx=candidate.height*.5/max(anchor.width,1.);my=candidate.height*.75/max(anchor.height,1.)
    if not (region[0]-mx<=x<=region[2]+mx and region[1]-my<=y<=region[3]+my):return False
    if association_cost(region,anchor,candidate)>=2.5:return False
    angle=abs((candidate.angle-primary.angle+math.pi/2)%math.pi-math.pi/2)
    ratio=candidate.height/max(primary.height,1.)
    if angle>math.pi/12 or not .15<=ratio<=4 or candidate.width/max(candidate.height,1.)>60:return False
    origin=(primary.center_x,primary.center_y)
    target=projected_box(candidate,origin,primary.angle)
    height=max(primary.height,target[3]-target[1])
    boxes=np.asarray([projected_box(box,origin,primary.angle) for box in cluster])
    if not any(abs((target[1]+target[3]-b[1]-b[3])*.5)<=height*.9 for b in boxes):return False
    left,right=boxes[:,0].min(),boxes[:,2].max()
    gap=max(left-target[2],target[0]-right,0.)
    return gap<=max(4*height,(region[2]-region[0])*anchor.width*.12)


def enclose_handwriting(boxes,angle):
    primary=boxes[0];origin=(primary.center_x,primary.center_y)
    projected=np.asarray([projected_box(box,origin,angle) for box in boxes])
    x1,y1=projected[:,:2].min(axis=0);x2,y2=projected[:,2:].max(axis=0)
    x,y=(x1+x2)*.5,(y1+y2)*.5
    cosine,sine=math.cos(angle),math.sin(angle)
    return Detection(float(primary.center_x+x*cosine-y*sine),float(primary.center_y+x*sine+y*cosine),
        float(x2-x1),float(y2-y1),angle,min(box.confidence for box in boxes),primary.class_id)


def refine_missing_handwriting(source, session, config, anchors_by_class, anchors, handwriting):
    """Retry missing fields at close range with the same detector session.

    Search windows depend only on the form layout. Every returned box is still
    an actual neural detection, mapped back to original page coordinates.
    """
    initial,_=match_handwriting(anchors_by_class,anchors,handwriting)
    refined=list(handwriting); attempts=[]
    for anchor in anchors:
        field=anchor['field_id']
        detected=anchors_by_class.get(int(anchor['class_id']))
        refine_matched=config.get('refine_matched_fields',False) and anchor['field_type'] in {'text','number','numeric'}
        if detected is None or (field in initial and not refine_matched): continue
        relative=anchor['relative_crop'] if anchor['field_type'] in {'text','number','numeric'} else None
        if relative is None:
            presence=next((o for o in anchor.get('options',[]) if o.get('handwriting_presence')),None)
            if presence is not None: relative=presence['relative_crop']
        if relative is None: continue
        a,b,c,d=relative; margin=(c-a)*.05
        window,corners=rectify(source,detected,[a-margin,b-1,c+margin,d+1])
        if np.max(np.ptp(window,axis=(0,1)))<=1:
            attempts.append({'field':field,'local_detections':0,'reason':'uniform_window'})
            continue
        height,width=window.shape[:2]
        inverse=cv2.getPerspectiveTransform(np.float32([[0,0],[width,0],[width,height],[0,height]]),corners)
        local_config=dict(config)
        threshold=float(config.get('local_confidence_threshold',.5))
        if anchor['field_type'] not in {'text','number','numeric'}:
            threshold=max(threshold,float(config.get('local_presence_confidence_threshold',.5)))
        local_config['confidence_threshold']=max(float(config['confidence_threshold']),threshold)
        candidates,_,_=run_detector(window,session,local_config,1)
        mapped=[]
        for candidate in candidates:
            points=cv2.perspectiveTransform(local_corners(candidate,[0,0,1,1])[None],inverse)[0]
            center,dimensions,angle=cv2.minAreaRect(points)
            width,height=dimensions
            if height>width: width,height=height,width; angle+=90
            angle=(math.radians(angle)+math.pi/2)%math.pi-math.pi/2
            box=Detection(center[0],center[1],width,height,angle,candidate.confidence,0)
            box=align_reading_axis(box,detected.angle)
            if association_cost(relative,detected,box,True)<2.5:
                mapped.append(box)
        # A line can be emitted as separate words. Keep actual local fragments
        # so field matching can enclose compatible words in one OCR input.
        for candidate in sorted(mapped,key=lambda item:item.confidence,reverse=True):
            if not any(axis_iou(candidate,item)>.5 for item in refined):refined.append(candidate)
        attempts.append({'field':field,'local_detections':len(mapped)})
    return refined,attempts


def local_corners(detection: Detection, relative: list[float]) -> np.ndarray:
    ux = math.cos(detection.angle)
    uy = math.sin(detection.angle)
    vx = -uy
    vy = ux

    def point(x: float, y: float) -> tuple[float, float]:
        return (
            detection.center_x + (x - 0.5) * detection.width * ux + (y - 0.5) * detection.height * vx,
            detection.center_y + (x - 0.5) * detection.width * uy + (y - 0.5) * detection.height * vy,
        )

    x1, y1, x2, y2 = relative
    return np.asarray([point(x1, y1), point(x2, y1), point(x2, y2), point(x1, y2)], dtype=np.float32)


def rectify(source: np.ndarray, detection: Detection, relative: list[float]) -> tuple[np.ndarray, np.ndarray]:
    corners = local_corners(detection, relative)
    width = max(32, int(np.linalg.norm(corners[0] - corners[1])))
    height = max(24, int(np.linalg.norm(corners[1] - corners[2])))
    destination = np.asarray([[0, 0], [width, 0], [width, height], [0, height]], dtype=np.float32)
    matrix = cv2.getPerspectiveTransform(corners, destination)
    crop = cv2.warpPerspective(
        source,
        matrix,
        (width, height),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255),
    )
    return crop, corners


def ink_ratio(crop: np.ndarray, trim_border: bool) -> float:
    height, width = crop.shape[:2]
    # Match Android: keep only the center third to reject shifted printed box borders.
    margin_x = max(1, width // 3) if trim_border else 0
    margin_y = max(1, height // 3) if trim_border else 0
    usable = crop[margin_y : height - margin_y, margin_x : width - margin_x]
    if usable.size == 0:
        return 0.0
    gray = cv2.cvtColor(usable, cv2.COLOR_BGR2GRAY).astype(np.float32)
    threshold = min(190.0, float(gray.mean()) * 0.78)
    return float(np.mean(gray < threshold))


def checkbox_confidence(ratio: float, threshold: float) -> float:
    return float(np.clip(0.5 + min(0.49, abs(ratio - threshold) / max(threshold, 0.01)), 0.0, 0.99))


def blue_ink_ratio(crop: np.ndarray) -> float:
    blue, _, red = cv2.split(crop.astype(np.int16))
    return float(np.mean(blue - red > 10))


def horizontal_ink_spread(crop: np.ndarray) -> float:
    """Reject a shifted vertical checkbox border while retaining ticks and crosses."""
    height, width = crop.shape[:2]
    usable = crop[height // 3 : height - height // 3, width // 3 : width - width // 3]
    if usable.size == 0:
        return 0.0
    gray = cv2.cvtColor(usable, cv2.COLOR_BGR2GRAY).astype(np.float32)
    _, xs = np.where(gray < min(190.0, float(gray.mean()) * 0.78))
    return float(np.std(xs)) if len(xs) else 0.0


def edit_distance(first: str, second: str) -> int:
    row = list(range(len(second) + 1))
    for first_index, first_char in enumerate(first, 1):
        next_row = [first_index]
        for second_index, second_char in enumerate(second, 1):
            next_row.append(min(next_row[-1] + 1, row[second_index] + 1, row[second_index - 1] + (first_char != second_char)))
        row = next_row
    return row[-1]


def normalize_constrained_text(field_id: str, value: str, recognized: dict[str, str]) -> str:
    """Compatibility name; normalize encoding/spacing without changing content."""
    return " ".join(unicodedata.normalize("NFC", value).split())


def save_image(path: Path, image: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), image)


def save_choice_crop_sheet(path: Path, choices: list[tuple[str, np.ndarray, bool, str]]) -> None:
    tiles: list[np.ndarray] = []
    for option_id, crop, selected, mode in choices:
        scale = min(5.0, 80.0 / max(crop.shape[0], 1))
        width = max(1, round(crop.shape[1] * scale))
        resized = cv2.resize(crop, (width, 80), interpolation=cv2.INTER_NEAREST)
        tile = np.full((120, width + 20, 3), 255, dtype=np.uint8)
        tile[32:112, 10 : 10 + width] = resized
        label = f"{option_id} ({mode}){' SELECTED' if selected else ''}"
        cv2.putText(tile, label, (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 120 if selected else 0, 220 if selected else 0), 1, cv2.LINE_AA)
        tiles.append(tile)
    save_image(path, cv2.hconcat(tiles))


def draw_detection_overlay(image: np.ndarray, detections: dict[int, Detection], anchors: list[dict[str, Any]]) -> np.ndarray:
    overlay = image.copy()
    for anchor in anchors:
        class_id = int(anchor["class_id"])
        detection = detections.get(class_id)
        if detection is None:
            continue
        corners = local_corners(detection, [0.0, 0.0, 1.0, 1.0]).astype(np.int32)
        cv2.polylines(overlay, [corners], True, (0, 210, 0), 3, cv2.LINE_AA)
        label = f"{class_id}:{anchor['field_id']} {detection.confidence:.2f}"
        location = tuple(corners[np.argmin(corners[:, 1])])
        cv2.putText(overlay, label, location, cv2.FONT_HERSHEY_SIMPLEX, 0.55, (10, 10, 240), 2, cv2.LINE_AA)
    return overlay


def draw_crop_overlay(image: np.ndarray, detections: dict[int, Detection], anchors: list[dict[str, Any]]) -> np.ndarray:
    overlay = image.copy()
    colors = [(255, 0, 0), (0, 180, 255), (255, 0, 255), (0, 220, 0)]
    for anchor in anchors:
        detection = detections.get(int(anchor["class_id"]))
        if detection is None:
            continue
        regions = [(anchor["field_id"], anchor["relative_crop"])]
        regions += [(f"{anchor['field_id']}:{option['id']}", option["relative_crop"]) for option in anchor.get("options", [])]
        for index, (label, relative) in enumerate(regions):
            corners = local_corners(detection, relative).astype(np.int32)
            color = colors[index % len(colors)]
            cv2.polylines(overlay, [corners], True, color, 3, cv2.LINE_AA)
            cv2.putText(overlay, label, tuple(corners[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 2, cv2.LINE_AA)
    return overlay


def rectify_detection(source: np.ndarray, detection: Detection, padding: float) -> tuple[np.ndarray, np.ndarray]:
    horizontal = max(4.0, detection.height * padding)
    vertical = max(3.0, detection.height * padding)
    padded = Detection(
        detection.center_x,
        detection.center_y,
        detection.width + horizontal * 2,
        detection.height + vertical * 2,
        detection.angle,
        detection.confidence,
        detection.class_id,
    )
    return rectify(source, padded, [0.0, 0.0, 1.0, 1.0])


def canonical_anchor_geometry(detections,anchors,observed=None,offset=(0,0)):
    """Template sizes plus local printed-label displacement; Android parity."""
    observed=detections if observed is None else observed
    refs={int(a['class_id']):a['canonical_anchor'] for a in anchors}
    centers={i:((c[0]+c[2])*CANONICAL_WIDTH/2+offset[0],(c[1]+c[3])*CANONICAL_HEIGHT/2+offset[1]) for i,c in refs.items()}
    valid=[]
    for i,raw in observed.items():
        if i not in refs:continue
        box=align_reading_axis(raw,0.);c=refs[i];x,y=centers[i]
        dx,dy=box.center_x-x,box.center_y-y
        if box.confidence<.45 or abs(dx)>180 or abs(dy)>180 or not .3<=box.width/max(1.,(c[2]-c[0])*CANONICAL_WIDTH)<=3 or not .3<=box.height/max(1.,(c[3]-c[1])*CANONICAL_HEIGHT)<=3:continue
        valid.append((i,dx,dy,box))
    result={}
    for i,detection in detections.items():
        if i not in refs:continue
        c=refs[i];x,y=centers[i]
        near=sorted(valid,key=lambda a:math.hypot(x-centers[a[0]][0],y-centers[a[0]][1]))[:5]
        dx=dy=angle=0.
        if near:
            dx=sorted(a[1] for a in near)[len(near)//2];dy=sorted(a[2] for a in near)[len(near)//2]
            own=next((a for a in near if a[0]==i),None)
            if own and math.hypot(own[1]-dx,own[2]-dy)<=50:_,dx,dy,box=own;angle=box.angle
        result[i]=Detection(x+dx,y+dy,(c[2]-c[0])*CANONICAL_WIDTH,(c[3]-c[1])*CANONICAL_HEIGHT,angle,detection.confidence,i)
    return result


def draw_handwriting_overlay(image: np.ndarray, handwriting: list[Detection]) -> np.ndarray:
    overlay = image.copy()
    for index, detection in enumerate(handwriting):
        corners = local_corners(detection, [0.0, 0.0, 1.0, 1.0]).astype(np.int32)
        cv2.polylines(overlay, [corners], True, (255, 0, 220), 3, cv2.LINE_AA)
        cv2.putText(
            overlay,
            f"H{index} {detection.confidence:.2f}",
            tuple(corners[np.argmin(corners[:, 1])]),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (180, 0, 180),
            2,
            cv2.LINE_AA,
        )
    return overlay


def draw_assignment_overlay(
    image: np.ndarray,
    anchors_by_class: dict[int, Detection],
    anchors: list[dict[str, Any]],
    matches: dict[str, Detection],
    scores: dict[str, float],
) -> np.ndarray:
    overlay = image.copy()
    for anchor in anchors:
        field_id = anchor["field_id"]
        if field_id not in matches:
            continue
        printed = anchors_by_class[int(anchor["class_id"])]
        hand = matches[field_id]
        search = local_corners(printed, anchor["relative_crop"]).astype(np.int32)
        detected = local_corners(hand, [0.0, 0.0, 1.0, 1.0]).astype(np.int32)
        cv2.polylines(overlay, [search], True, (0, 170, 255), 2, cv2.LINE_AA)
        cv2.polylines(overlay, [detected], True, (255, 0, 220), 3, cv2.LINE_AA)
        start = (round(printed.center_x), round(printed.center_y))
        end = (round(hand.center_x), round(hand.center_y))
        cv2.line(overlay, start, end, (40, 190, 40), 2, cv2.LINE_AA)
        cv2.putText(
            overlay,
            f"{field_id} cost={scores[field_id]:.2f}",
            tuple(detected[np.argmin(detected[:, 1])]),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (20, 40, 220),
            2,
            cv2.LINE_AA,
        )
    return overlay


def correct_perspective(
    source: np.ndarray,
    detections: dict[int, Detection],
    anchors: list[dict[str, Any]],
) -> tuple[np.ndarray, dict[int, Detection], np.ndarray | None]:
    reference_ids = [0, 2, 7, 9]
    if any(class_id not in detections for class_id in reference_ids):
        return source, detections, None
    height, width = source.shape[:2]
    by_id = {int(anchor["class_id"]): anchor for anchor in anchors}
    source_points = np.asarray(
        [[detections[class_id].center_x, detections[class_id].center_y] for class_id in reference_ids],
        dtype=np.float32,
    )
    destination_points = []
    for class_id in reference_ids:
        x1, y1, x2, y2 = by_id[class_id]["canonical_anchor"]
        destination_points.append([((x1 + x2) * 0.5) * width, ((y1 + y2) * 0.5) * height])
    destination_points = np.asarray(destination_points, dtype=np.float32)
    matrix = cv2.getPerspectiveTransform(source_points, destination_points)
    corrected = cv2.warpPerspective(
        source,
        matrix,
        (width, height),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255),
    )
    canonical: dict[int, Detection] = {}
    for anchor in anchors:
        class_id = int(anchor["class_id"])
        if class_id not in detections:
            continue
        x1, y1, x2, y2 = anchor["canonical_anchor"]
        canonical[class_id] = Detection(
            center_x=((x1 + x2) * 0.5) * width,
            center_y=((y1 + y2) * 0.5) * height,
            width=(x2 - x1) * width,
            height=(y2 - y1) * height,
            angle=0.0,
            confidence=detections[class_id].confidence,
        )
    return corrected, canonical, matrix


def make_contact_sheet(output: Path, form_name: str, rows: list[dict[str, Any]]) -> None:
    width = 1500
    row_height = 245
    canvas = Image.new("RGB", (width, 90 + row_height * len(rows)), "white")
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(size=20)
    small = ImageFont.load_default(size=16)
    draw.text((20, 20), f"Sanad model-input crops: {form_name}", fill="black", font=font)
    draw.text(
        (20, 52),
        "Only crops consumed by OCR or the checkbox classifier are shown.",
        fill="black",
        font=small,
    )
    for index, row in enumerate(rows):
        y = 90 + index * row_height
        draw.line((0, y, width, y), fill=(210, 210, 210), width=2)
        draw.text((18, y + 10), row["field_id"], fill="black", font=font)
        crop = Image.open(row["crop_path"]).convert("RGB")
        crop.thumbnail((650, 170))
        canvas.paste(crop, (18, y + 52))
        if row.get("ocr_input_path"):
            ocr = Image.open(row["ocr_input_path"]).convert("RGB")
            ocr.thumbnail((400, 170))
            canvas.paste(ocr, (690, y + 52))
        details = [
            f"anchor confidence: {row['anchor_confidence']:.4f}",
            f"handwriting confidence: {row.get('handwriting_confidence', 0.0):.4f}",
            f"assignment cost: {row.get('assignment_cost', 0.0):.4f}",
            f"crop size: {row['crop_width']} x {row['crop_height']}",
            f"value: {row.get('value', '')!r}",
            f"field confidence: {row.get('field_confidence', 0.0):.4f}",
        ]
        if row.get("tokens"):
            details.append(f"tokens: {row['tokens']}")
        draw.multiline_text((1120, y + 52), "\n".join(details), fill="black", font=small, spacing=7)
    canvas.save(output)


def process_form(
    image_path: Path,
    output_dir: Path,
    anchor_detector: ort.InferenceSession,
    handwriting_detector: ort.InferenceSession,
    anchors: list[dict[str, Any]],
    spec: dict[str, Any],
    recognizer: PpOcrV6,
    registration_template: np.ndarray,
    checkbox_classifier: CheckboxLinearClassifier | None = None,
    debug_pages: bool = False,
) -> dict[str, Any]:
    form_dir = output_dir / image_path.stem
    form_dir.mkdir(parents=True, exist_ok=True)
    original = load_image(image_path)
    canonical_offset = (0, 0)
    anchor_config = spec['pipeline']['anchor_detection']
    class_count = max(int(a['class_id']) for a in anchors)+1
    oriented=original
    orientation_path = recognizer.assets / "models/document_orientation.onnx"
    if orientation_path.exists():
        from benchmark_document_orientation import DocumentOrientation
        orientation = DocumentOrientation(orientation_path)
        quarter, _ = orientation.predict(original)
        oriented = np.ascontiguousarray(np.rot90(original, quarter))
        del orientation
    # Labels on the FULL frame are a form-specific page locator. An inner table
    # must never remove the header before this registration has had a chance.
    bootstrap,_,_=run_detector(oriented,anchor_detector,anchor_config,class_count)
    best={}
    for box in sorted(bootstrap,key=lambda b:b.confidence):best[box.class_id]=box
    refs={int(a['class_id']):a['canonical_anchor'] for a in anchors if a.get('canonical_anchor')}
    available=[k for k in best if k in refs and best[k].confidence>=.5]
    label_registration=None
    if len(available)>=max(8,round(class_count*.4)):
        points=np.float32([[best[k].center_x,best[k].center_y] for k in available])
        targets=np.float32([[(refs[k][0]+refs[k][2])*827,(refs[k][1]+refs[k][3])*1169.5] for k in available])
        matrix,mask=cv2.findHomography(points,targets,cv2.RANSAC,5.)
        if matrix is not None and mask is not None and mask.sum()>=max(8,len(available)*.4):
            selected=targets[mask.ravel().astype(bool)]
            if np.ptp(selected[:,0])>1654*.2 and np.ptp(selected[:,1])>2339*.3:
                label_registration=register_from_anchors(oriented,points,targets,return_geometry=True)
    if label_registration is not None:
        source,standardization_mode,canonical_offset=label_registration
    else:
        template_result=register_from_template(oriented,registration_template,return_geometry=True)
        if template_result is not None:source,standardization_mode,_,canonical_offset=template_result
        else:source,standardization_mode=normalize_illumination(oriented),'deskew_only'
    anchor_config = spec["pipeline"]["anchor_detection"]
    handwriting_config = spec["pipeline"]["handwriting_detection"]
    class_count = max(int(a['class_id']) for a in anchors)+1
    anchor_candidates, anchor_input, anchor_shape = run_detector(source, anchor_detector, anchor_config, class_count)
    bootstrap_by_class: dict[int, Detection] = {}
    for candidate in anchor_candidates:
        previous = bootstrap_by_class.get(candidate.class_id)
        if previous is None or candidate.confidence > previous.confidence:
            bootstrap_by_class[candidate.class_id] = candidate
    sparse_confidence=1.
    if standardization_mode == "deskew_only" and bootstrap_by_class:
        from sparse_label_geometry import estimate_sparse_labels,references_from_anchors,transform_box
        from document_standardization import preserving_canvas
        sparse=estimate_sparse_labels(references_from_anchors(anchors),bootstrap_by_class)
        fitted=preserving_canvas(sparse.inverse,source.shape[1],source.shape[0]) if sparse else None
        if fitted is not None:
            matrix,size,canonical_offset=fitted
            source=normalize_illumination(cv2.warpPerspective(source,matrix,size,borderValue=(255,255,255)))
            standardization_mode='anchor_similarity';sparse_confidence=sparse.confidence
            anchor_candidates=[transform_box(box,matrix) for box in anchor_candidates]
    if debug_pages: save_image(form_dir / "00_input.png", source)
    handwriting, handwriting_input, handwriting_shape = run_detector(source, handwriting_detector, handwriting_config, 1)
    if debug_pages:
        save_image(form_dir / "01_anchor_letterboxed.png", anchor_input)
        save_image(form_dir / "02_handwriting_letterboxed.png", handwriting_input)
    anchors_by_class: dict[int, Detection] = {}
    for candidate in anchor_candidates:
        previous = anchors_by_class.get(candidate.class_id)
        if previous is None or candidate.confidence > previous.confidence:
            anchors_by_class[candidate.class_id] = candidate
    observed_anchor_count = len(anchors_by_class)
    observed_anchors = dict(anchors_by_class)
    checkbox_source, checkbox_anchors = source, anchors_by_class
    canonical_registered=standardization_mode in {'template_homography','anchor_homography','anchor_similarity'}
    if not canonical_registered:
        checkbox_source, checkbox_anchors, _ = correct_perspective(source, anchors_by_class, anchors)
    inferred_text_anchors = []
    inferred_field_anchors = []
    if canonical_registered:
        for anchor in anchors:
            class_id = int(anchor["class_id"])
            if class_id not in anchors_by_class:
                x1, y1, x2, y2 = anchor["canonical_anchor"]
                anchors_by_class[class_id] = Detection(
                    (x1+x2)*CANONICAL_WIDTH/2+canonical_offset[0], (y1+y2)*CANONICAL_HEIGHT/2+canonical_offset[1],
                    (x2-x1)*CANONICAL_WIDTH, (y2-y1)*CANONICAL_HEIGHT, 0., min(.5,sparse_confidence*.65), class_id,
                )
                inferred_field_anchors.append(anchor["field_id"])
                if anchor["field_type"] in {"text", "number", "numeric"}: inferred_text_anchors.append(anchor["field_id"])
        # Template registration has already measured page geometry. A label's
        # detector-box width must not rescale a 22-pixel checkbox or a field.
        anchors_by_class=canonical_anchor_geometry(anchors_by_class,anchors,observed_anchors,canonical_offset)
        checkbox_source,checkbox_anchors=source,anchors_by_class
    geometry=None;structure_observations=[];checkbox_regions=[]
    def text_relative(anchor):
        relative=anchor['relative_crop']
        if anchor['field_id'].endswith(('systolic_bp_mmhg','diastolic_bp_mmhg')):
            prefix=anchor['field_id'].rsplit('.',1)[0]+'.' if '.' in anchor['field_id'] else ''
            partners=[a['relative_crop'] for a in anchors if a['class_id']==anchor['class_id'] and a['field_id'] in {prefix+'systolic_bp_mmhg',prefix+'diastolic_bp_mmhg'}]
            if partners:relative=[min(p[0] for p in partners),min(p[1] for p in partners),max(p[2] for p in partners),max(p[3] for p in partners)]
        return relative
    matching_anchors,matching_boxes=anchors,anchors_by_class
    from structure_geometry import StructureGeometry,colored_handwriting,is_checkbox_mark,locate_relative_outline,relative_box as box_from_relative
    if spec['pipeline'].get('structure_detection'):
        from dayone_ocr import session as model_session
        configuration=spec['pipeline']['structure_detection']
        structure_session=model_session(recognizer.assets/configuration['model'])
        structure_observations,_,_=run_detector(source,structure_session,configuration,2)
        del structure_session
        if canonical_registered:
            layout=json.loads((recognizer.assets/configuration['layout']).read_text())
            geometry=StructureGeometry(layout,structure_observations,anchors,observed_anchors,canonical_offset,sparse_confidence)
    def located_region(anchor,relative,checkbox=False,expand_for_ink=False):
        if geometry is not None:return geometry.region(anchor,relative,checkbox,expand_for_ink)
        observed=observed_anchors.get(anchor['class_id'])
        return locate_relative_outline(observed,relative,structure_observations,checkbox) if observed else None
    for anchor in anchors:
        relative=[anchor['relative_crop']] if anchor['field_type']=='boolean' else [o['relative_crop'] for o in anchor.get('options',[]) if not o.get('handwriting_presence')]
        for rect in relative:
            located=located_region(anchor,rect,checkbox=True)
            if located is not None:checkbox_regions.append(located[0])
    handwriting=[box for box in handwriting if not is_checkbox_mark(box,checkbox_regions)]
    if geometry is not None or structure_observations:
        matching_anchors=[];matching_boxes={}
        for index,anchor in enumerate(anchors):
            presence=next((o for o in anchor.get('options',[]) if o.get('handwriting_presence')),None)
            if anchor['field_type'] not in {'text','number','numeric'} and presence is None:continue
            if anchor['class_id'] not in anchors_by_class:continue
            relative=presence['relative_crop'] if presence else text_relative(anchor)
            located=located_region(anchor,relative)
            region=located[0] if located else box_from_relative(anchors_by_class[anchor['class_id']],relative)
            matching_boxes[index]=region
            item=dict(anchor,class_id=index,relative_crop=[0.,0.,1.,1.])
            if presence:item['options']=[dict(presence,relative_crop=[0.,0.,1.,1.])]
            matching_anchors.append(item)
    matches, assignment_scores = match_handwriting(matching_boxes, matching_anchors, handwriting)
    if geometry is not None:
        neural_matches=dict(matches)
        for item in matching_anchors:
            if item['field_type'] not in {'text','number','numeric'}:continue
            original_anchor=next(a for a in anchors if a['field_id']==item['field_id'])
            region,_,_=geometry.region(original_anchor,text_relative(original_anchor),expand_for_ink=True)
            ink=colored_handwriting(source,region,item.get('ocr_route') in {'numeric','date'},
                matching_boxes[item['class_id']],list(matching_boxes.values()),checkbox_regions,neural_matches.get(item['field_id']),
                [b for b in observed_anchors.values() if b.confidence>=.5])
            if ink is not None:
                # Include the complete visible writing in its observed cell/field.
                matches[item['field_id']]=ink;assignment_scores[item['field_id']]=0.
    refinement_attempts=[]
    if handwriting_config.get('field_refinement',False) and geometry is None:
        handwriting,refinement_attempts=refine_missing_handwriting(
            source,handwriting_detector,handwriting_config,anchors_by_class,anchors,handwriting)
        matches,assignment_scores=match_handwriting(anchors_by_class,anchors,handwriting)
    from ink_presence import has_ink
    matches={key:box for key,box in matches.items() if has_ink(rectify_detection(source,box,float(handwriting_config.get('crop_padding',.15)))[0])}
    if debug_pages:
        save_image(form_dir / "01_anchor_detections.png", draw_detection_overlay(source, anchors_by_class, anchors))
        save_image(form_dir / "02_handwriting_detections.png", draw_handwriting_overlay(source, handwriting))
        save_image(form_dir / "03_field_assignments.png", draw_assignment_overlay(source, anchors_by_class, anchors, matches, assignment_scores))
        save_image(form_dir / "04_anchor_search_regions.png", draw_crop_overlay(source, anchors_by_class, anchors))

    minimum_ink = float(spec["pipeline"]["checkbox_recognition"]["minimum_ink_ratio"])
    if hasattr(recognizer, 'prepare_fields'):
        recognizer.prepare_fields(source, anchors, matches, float(handwriting_config.get('crop_padding',.15)))
    text_directory = spec["pipeline"]["handwriting_recognition"]["model_directory"]
    numeric_directory = spec["pipeline"]["numeric_recognition"]["model_directory"]
    fields: list[dict[str, Any]] = []
    contact_rows: list[dict[str, Any]] = []
    recognized_values: dict[str, str] = {}
    def checkbox_crop_at(image,detection,relative):
        if standardization_mode=='template_homography' and spec['pipeline']['checkbox_recognition'].get('template_alignment',False):
            from checkbox_alignment import checkbox_translation
            from dataclasses import replace
            shift,_=checkbox_translation(image,registration_template,local_corners(detection,relative))
            detection=replace(detection,center_x=detection.center_x+shift[0],center_y=detection.center_y+shift[1])
        return rectify(image,detection,relative)
    def observed_checkbox(anchor,relative):
        located=located_region(anchor,relative,checkbox=True)
        if located is not None:
            region,witness,method=located
            return (*rectify(source,region,[0.,0.,1.,1.]),witness,method)
        crop,corners=checkbox_crop_at(checkbox_source,checkbox_anchors[anchor['class_id']],relative)
        return crop,corners,1.,'legacy_relative'
    for anchor in anchors:
        class_id = int(anchor["class_id"])
        field_id = anchor["field_id"]
        field_type = anchor["field_type"]
        if field_type == 'geometry': continue
        if field_type == 'printed':
            fields.append(dict(field_id=field_id,type=field_type,value=anchor['fixed_value'],confidence=1.0))
            continue
        detected_anchor = anchors_by_class.get(class_id)
        if detected_anchor is None:
            fields.append({"field_id": field_id, "type": field_type, "value": "", "confidence": 0.0, "failure": "anchor_not_detected"})
            continue
        search_crop, search_corners = rectify(source, detected_anchor, anchor["relative_crop"])
        search_path = form_dir / "search_regions" / f"{class_id:02d}_{field_id}.png"
        if debug_pages: save_image(search_path, search_crop)
        crop_path = form_dir / "crops" / f"{class_id:02d}_{field_id}.png"
        row: dict[str, Any] = {
            "field_id": field_id,
            "type": field_type,
            "anchor_confidence": detected_anchor.confidence,
            "search_width": int(search_crop.shape[1]),
            "search_height": int(search_crop.shape[0]),
            "search_corners": search_corners.tolist(),
            "search_path": str(search_path),
            "crop_path": str(crop_path),
        }
        if field_type == "boolean":
            boolean_source=checkbox_source if standardization_mode=="template_homography" else source
            boolean_anchor=checkbox_anchors.get(class_id,detected_anchor) if standardization_mode=="template_homography" else detected_anchor
            checkbox_crop, checkbox_corners, witness, method = observed_checkbox(anchor,anchor['relative_crop'])
            save_image(crop_path, checkbox_crop)
            row.update(crop_width=int(checkbox_crop.shape[1]), crop_height=int(checkbox_crop.shape[0]), crop_corners=checkbox_corners.tolist())
            ratio = ink_ratio(checkbox_crop, True)
            blue_ratio = blue_ink_ratio(checkbox_crop)
            spread = horizontal_ink_spread(checkbox_crop)
            black_mark = ratio >= 0.01 and (spread >= 0.7 or ratio < 0.06)
            probability = checkbox_classifier.probability(checkbox_crop) if checkbox_classifier else None
            from checkbox_mark_evidence import has_visible_pixels
            observable=has_visible_pixels(checkbox_crop)
            checked = probability >= checkbox_classifier.threshold if checkbox_classifier else blue_ratio >= 0.001 or black_mark
            value = str(checked).lower()
            confidence = float(max(probability, 1.0 - probability)) if probability is not None else checkbox_confidence(max(ratio, blue_ratio), 0.01)
            confidence=min(confidence,witness)
            if not observable:value,confidence='',0.
            row.update(
                value=value,
                field_confidence=confidence,
                ink_ratio=ratio,
                blue_ink_ratio=blue_ratio,
                horizontal_ink_spread=spread,
                checkbox_probability=probability,
                ink_threshold=0.01,
                localization=method,
                observable=observable,
            )
        elif field_type in {"single_choice", "multiple_choice"}:
            row.update(crop_width=int(search_crop.shape[1]), crop_height=int(search_crop.shape[0]), crop_corners=search_corners.tolist())
            option_scores: dict[str, float] = {}
            option_blue_scores: dict[str, float] = {}
            option_full_scores: dict[str, float] = {}
            option_details: list[dict[str, Any]] = []
            choice_crops: list[tuple[str, np.ndarray, bool, str]] = []
            unobserved_options=False
            handwriting_option = next(
                (option for option in anchor.get("options", []) if option.get("handwriting_presence", False)),
                None,
            )
            handwriting_selected = handwriting_option is not None and field_id in matches
            evaluated_options = [] if (field_type == "single_choice" and handwriting_selected) else [
                option for option in anchor.get("options", []) if not option.get("handwriting_presence", False)
            ]
            use_registered = standardization_mode=="template_homography" or anchor.get("registration_group",field_id) in {"health_facility_type", "risk_factors"}
            choice_source = checkbox_source if use_registered else source
            checkbox_anchor = checkbox_anchors.get(class_id, detected_anchor) if use_registered else detected_anchor
            for option in evaluated_options:
                option_crop, option_corners, witness, method = observed_checkbox(anchor,option['relative_crop'])
                option_path = form_dir / "crops" / f"{class_id:02d}_{field_id}__{option['id']}.png"
                save_image(option_path, option_crop)
                option_threshold = float(option.get("ink_threshold", minimum_ink))
                ratio = ink_ratio(option_crop, bool(option.get("trim_border", True)))
                probability = checkbox_classifier.probability(option_crop) if checkbox_classifier else None
                from checkbox_mark_evidence import has_visible_pixels
                observable=has_visible_pixels(option_crop)
                if not observable:probability=0.;unobserved_options=True
                option_scores[option["id"]] = ratio
                option_blue_scores[option["id"]] = blue_ink_ratio(option_crop)
                option_full_scores[option["id"]] = ink_ratio(option_crop, False)
                selected_option = False
                option_details.append(
                    {
                        "id": option["id"],
                        "ink_ratio": ratio,
                        "threshold": option_threshold,
                        "selection_mode": "checkbox_ink",
                        "selected": selected_option,
                        "observable": observable,
                        "checkbox_probability": probability,
                        "crop_path": str(option_path.relative_to(output_dir)),
                        "crop_corners": option_corners.tolist(),
                    }
                )
                choice_crops.append((option["id"], option_crop, selected_option, "checkbox"))
            if handwriting_selected:
                option_details.append(
                    {
                        "id": handwriting_option["id"],
                        "ink_ratio": None,
                        "threshold": None,
                        "selection_mode": "handwriting_presence",
                        "selected": True,
                    }
                )
            selected = [option for option in option_details if option["selected"]]
            selected_by_handwriting = [option for option in selected if option["selection_mode"] == "handwriting_presence"]
            if field_type == "single_choice" and selected_by_handwriting:
                selected = selected_by_handwriting[:1]
            elif field_type == "single_choice" and option_details:
                if checkbox_classifier:
                    selected_id = max(option_details, key=lambda item: item["checkbox_probability"])["id"]
                    best = next(item for item in option_details if item["id"] == selected_id)
                    if best["checkbox_probability"] < checkbox_classifier.threshold:
                        selected_id = None
                else:
                    blue_order = sorted(option_blue_scores, key=option_blue_scores.get, reverse=True)
                    ink_order = sorted(option_scores, key=option_scores.get, reverse=True)
                    full_order = sorted(option_full_scores, key=option_full_scores.get, reverse=True)
                    selected_id = None
                    if option_blue_scores[blue_order[0]] >= 0.001:
                        selected_id = blue_order[0]
                    elif option_scores[ink_order[0]] >= 0.01 and option_scores[ink_order[0]] - option_scores[ink_order[1]] >= 0.01:
                        selected_id = ink_order[0]
                    elif option_full_scores[full_order[0]] >= 0.02 and option_full_scores[full_order[0]] - option_full_scores[full_order[1]] >= 0.02:
                        selected_id = full_order[0]
                selected = [item for item in option_details if item["id"] == selected_id]
            elif field_type == "multiple_choice" and option_details:
                if checkbox_classifier:
                    selected_ids = {
                        item["id"] for item in option_details
                        if item['selection_mode']=='handwriting_presence' or item["checkbox_probability"] >= checkbox_classifier.threshold
                    }
                else:
                    selected_ids = {option_id for option_id, score in option_blue_scores.items() if score >= 0.001}
                if not selected_ids and not checkbox_classifier:
                    option_ids = [item["id"] for item in option_details]
                    for group in (option_ids[:4], option_ids[4:]):
                        median = float(np.median([option_scores[option_id] for option_id in group]))
                        maximum = max(option_scores[option_id] for option_id in group)
                        chosen = {
                            option_id for option_id in group
                            if option_scores[option_id] >= 0.03
                            and option_scores[option_id] - median >= 0.03
                            and option_scores[option_id] >= maximum * 0.35
                        }
                        if not chosen:
                            nonzero = [option_id for option_id in group if option_scores[option_id] >= 0.005]
                            if len(nonzero) == 1:
                                chosen = set(nonzero)
                        selected_ids.update(chosen)
                selected = [item for item in option_details if item["id"] in selected_ids or item['selection_mode']=='handwriting_presence']
            selected_ids = {item["id"] for item in selected}
            for item in option_details:
                item['selected'] = item['id'] in selected_ids
            value = ",".join(option["id"] for option in selected)
            option_confidence = min(
                (
                    checkbox_confidence(item["ink_ratio"], item["threshold"])
                    for item in option_details
                    if item["selection_mode"] == "checkbox_ink"
                ),
                default=0.0,
            )
            if selected_by_handwriting:
                option_confidence = matches[field_id].confidence
            if unobserved_options:option_confidence=0.
            if choice_crops:
                selected_ids = {option["id"] for option in selected}
                save_choice_crop_sheet(
                    crop_path,
                    [
                        (option_id, crop, option_id in selected_ids, mode)
                        for option_id, crop, _, mode in choice_crops
                    ],
                )
            row.update(
                value=value,
                field_confidence=detected_anchor.confidence * option_confidence,
                option_scores=option_scores,
                option_blue_scores=option_blue_scores,
                option_full_scores=option_full_scores,
                options=option_details,
            )
        else:
            hand = matches.get(field_id)
            if hand is None:
                row.update(
                    value="",
                    field_confidence=0.0,
                    handwriting_confidence=0.0,
                    assignment_cost=0.0,
                    crop_width=int(search_crop.shape[1]),
                    crop_height=int(search_crop.shape[0]),
                    crop_corners=search_corners.tolist(),
                    failure="no_handwriting_match",
                )
                fields.append(
                    {key: value for key, value in row.items() if key not in {"crop_path", "search_path", "field_confidence"}}
                    | {
                        "confidence": 0.0,
                        "crop_path": str(crop_path.relative_to(output_dir)),
                        "search_path": str(search_path.relative_to(output_dir)),
                    }
                )
                continue
            crop, corners = rectify_detection(source, hand, float(handwriting_config.get("crop_padding", 0.15)))
            save_image(crop_path, crop)
            directory = numeric_directory if field_type in {"number", "numeric"} else text_directory
            result = recognizer.recognize_routed(crop, anchor) if hasattr(recognizer, 'recognize_routed') else recognizer.recognize(crop, directory)
            model_input=result.pop("ocr_input")
            input_height,input_width=model_input.shape[:2]
            ocr_path = form_dir / "ocr_inputs" / f"{class_id:02d}_{field_id}_{input_height}x{input_width}.png"
            save_image(ocr_path, model_input)
            value = result["text"]
            value = normalize_constrained_text(field_id, value, recognized_values)
            confidence = min(detected_anchor.confidence, hand.confidence) * float(result["confidence"])
            row.update(
                value=value,
                field_confidence=confidence,
                handwriting_confidence=hand.confidence,
                assignment_cost=assignment_scores[field_id],
                crop_width=int(crop.shape[1]),
                crop_height=int(crop.shape[0]),
                crop_corners=corners.tolist(),
                ocr_confidence=result["confidence"],
                raw_text=result['text'],
                tokens=result["tokens"],
                pieces=result["pieces"],
                ocr_route=result.get('route', directory),
                routes_tried=result.get('routes_tried', [directory]),
                ocr_input_path=str(ocr_path),
            )
        fields.append(
            {
                key: value
                for key, value in row.items()
                if key not in {"crop_path", "search_path", "ocr_input_path", "field_confidence"}
            }
            | {
                "confidence": row["field_confidence"],
                "crop_path": str(crop_path.relative_to(output_dir)),
                "search_path": str(search_path.relative_to(output_dir)),
            }
        )
        recognized_values[field_id] = row["value"]
        if crop_path.exists():
            contact_rows.append(row)

    if standardization_mode not in {'anchor_homography','template_homography'}:
        confidence_cap=min(.55,sparse_confidence if standardization_mode=='anchor_similarity' else .25)
        for field in fields:
            if field.get('type')!='printed':field['confidence']=min(field.get('confidence',0),confidence_cap)
    make_contact_sheet(form_dir / "05_crop_contact_sheet.png", image_path.name, contact_rows)
    report = {
        "image": str(image_path),
        "source_size": {"width": source.shape[1], "height": source.shape[0]},
        "standardization_mode": standardization_mode,
        "canonical_offset": list(canonical_offset),
        "layout_confidence_cap": sparse_confidence,
        "outline_detector_ran": bool(spec['pipeline'].get('structure_detection')),
        "outline_detection_count": len(structure_observations),
        "observed_checkbox_count": sum(box.class_id==0 for box in structure_observations),
        "observed_cell_count": sum(box.class_id==1 for box in structure_observations),
        "anchor_detector_output_shape": list(anchor_shape),
        "handwriting_detector_output_shape": list(handwriting_shape),
        "accepted_anchor_count": observed_anchor_count,
        "inferred_text_anchors": inferred_text_anchors,
        "inferred_field_anchors": inferred_field_anchors,
        "handwriting_detection_count": len(handwriting),
        "handwriting_refinement_attempts": refinement_attempts,
        "matched_text_field_count": sum(a['field_id'] in matches for a in anchors if a['field_type'] in {'text','number','numeric'}),
        "matched_presence_field_count": sum(a['field_id'] in matches for a in anchors if any(o.get('handwriting_presence') for o in a.get('options',[]))),
        "anchors": [detection.__dict__ for detection in anchor_candidates],
        "handwriting": [detection.__dict__ for detection in handwriting],
        "assignments": {
            field_id: {"cost": assignment_scores[field_id], **detection.__dict__}
            for field_id, detection in matches.items()
        },
        "fields": fields,
    }
    if hasattr(recognizer,'finalize_report'):
        report=recognizer.finalize_report(report,anchors)
    (form_dir / "pipeline.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    return report


def write_html(output_dir: Path, reports: list[dict[str, Any]]) -> None:
    sections = []
    for report in reports:
        stem = Path(report["image"]).stem
        rows = []
        for field in report["fields"]:
            rows.append(
                "<tr>"
                f"<td>{html.escape(field['field_id'])}</td>"
                f"<td>{html.escape(str(field.get('value', '')))}</td>"
                f"<td>{field.get('anchor_confidence', 0):.3f}</td>"
                f"<td>{field.get('confidence', 0):.3f}</td>"
                "</tr>"
            )
        sections.append(
            f"<section><h2>{html.escape(Path(report['image']).name)}</h2>"
            f"<p>Anchors: {report['accepted_anchor_count']}; handwriting detections: {report['handwriting_detection_count']}; "
            f"matched text fields: {report['matched_text_field_count']}</p>"
            f"<figure><img class='sheet' src='{stem}/05_crop_contact_sheet.png'><figcaption>Actual OCR and checkbox-recognition inputs</figcaption></figure>"
            "<table><thead><tr><th>Field</th><th>Output</th><th>Anchor conf.</th><th>Final conf.</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table><p><a href='{stem}/pipeline.json'>Full JSON diagnostics</a></p></section>"
        )
    document = f"""<!doctype html><html><head><meta charset='utf-8'><title>Sanad pipeline diagnostic</title>
<style>body{{font:16px system-ui;margin:24px;max-width:1500px}}section{{border-top:3px solid #166b64;padding-top:20px;margin-top:40px}}.grid{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}figure{{margin:8px}}img{{width:100%;max-height:700px;object-fit:contain;background:#eee}}img.sheet{{max-height:none}}table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid #bbb;padding:8px;text-align:left}}</style></head>
<body><h1>Sanad Android model-input diagnostic</h1><p>Only crops consumed by OCR or the checkbox classifier are displayed.</p>{''.join(sections)}</body></html>"""
    (output_dir / "index.html").write_text(document)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("images", nargs="+", type=Path)
    parser.add_argument("--assets", type=Path, default=Path("app/src/main/assets"))
    parser.add_argument("--output", type=Path, default=Path("ai/runs/pipeline_diagnostic"))
    parser.add_argument("--form-type", default="auto")
    parser.add_argument("--script", choices=["auto","latin","arabic"], default="auto")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    from dayone_ocr import Classifier, DayOneOCR, session
    reports=[]
    for path in args.images:
        form_id=args.form_type
        if form_id=='auto':
            routing_path=args.assets/'models/dayone/form_routing.json'
            if routing_path.exists():
                image=load_image(path)
                from benchmark_document_orientation import DocumentOrientation
                orientation=DocumentOrientation(args.assets/'models/document_orientation.onnx')
                quarter,_=orientation.predict(image);del orientation
                classifier=Classifier(args.assets/'models/dayone/forms.onnx',320)
                index,_=classifier.predict(np.ascontiguousarray(np.rot90(image,quarter)));del classifier
                form_id=json.loads(routing_path.read_text())['classes'][index]
            else:form_id='pregnancy_monitoring'
        if not form_id or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789_' for c in form_id):
            raise ValueError('Invalid form identifier')
        spec = json.loads((args.assets / f'forms/{form_id}/spec.json').read_text())
        anchors = json.loads((args.assets / spec['anchors']).read_text())['classes']
        anchor_detector = session(args.assets/spec['pipeline']['anchor_detection']['model'])
        handwriting_detector = session(args.assets/spec['pipeline']['handwriting_detection']['model'])
        recognizer = DayOneOCR(args.assets,script_override=args.script) if spec['pipeline']['handwriting_recognition']['engine']=='dayone_transformer' else PpOcrV6(args.assets)
        registration_template = cv2.imread(str(args.assets/spec['registration_template']),cv2.IMREAD_COLOR)
        if registration_template is None:raise FileNotFoundError(args.assets/spec['registration_template'])
        checkbox_classifier=CheckboxLinearClassifier(args.assets/spec['pipeline']['checkbox_recognition']['model'])
        try:
            report=process_form(path,args.output,anchor_detector,handwriting_detector,anchors,spec,recognizer,registration_template,checkbox_classifier)
            report['form_id']=form_id;reports.append(report)
        finally:
            if hasattr(recognizer,'close'):recognizer.close()
            del anchor_detector,handwriting_detector
    (args.output / "summary.json").write_text(json.dumps(reports, indent=2, ensure_ascii=False))
    write_html(args.output, reports)
    for report in reports:
        values = {field["field_id"]: field.get("value", "") for field in report["fields"]}
        print(
            Path(report["image"]).name,
            f"anchors={report['accepted_anchor_count']}",
            f"hands={report['handwriting_detection_count']}",
            f"matches={report['matched_text_field_count']}",
            values,
        )
    print(f"Report: {(args.output / 'index.html').resolve()}")


if __name__ == "__main__":
    main()
