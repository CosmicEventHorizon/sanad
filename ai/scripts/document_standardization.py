#!/usr/bin/env python3
"""Shared OpenCV document canonicalization and camera-domain augmentation primitives."""

from __future__ import annotations

import math
from pathlib import Path

import cv2
import numpy as np


CANONICAL_WIDTH = 1654
CANONICAL_HEIGHT = 2339
CANONICAL_CORNERS = np.float32(
    [[0, 0], [CANONICAL_WIDTH - 1, 0], [CANONICAL_WIDTH - 1, CANONICAL_HEIGHT - 1], [0, CANONICAL_HEIGHT - 1]]
)


def preserving_canvas(matrix, width, height, minimum_width=CANONICAL_WIDTH, minimum_height=CANONICAL_HEIGHT):
    """Translate a safe warp into a canvas containing every visible source pixel.

    Canonical coordinates move by the returned offset; they are never rescaled.
    A horizon crossing or excessive allocation declines this transform, not the photo.
    """
    matrix = np.asarray(matrix, dtype=np.float64)
    corners = np.float64([[0, 0, 1], [width-1, 0, 1], [width-1, height-1, 1], [0, height-1, 1]])
    projected = corners @ matrix.T
    denominators = projected[:, 2]
    if not np.isfinite(projected).all() or np.any(np.abs(denominators) < 1e-6) or np.any(denominators * denominators[0] <= 0):
        return None
    xy = projected[:, :2] / denominators[:, None]
    left = min(0, math.floor(float(xy[:, 0].min())))
    top = min(0, math.floor(float(xy[:, 1].min())))
    right = max(minimum_width-1, math.ceil(float(xy[:, 0].max())))
    bottom = max(minimum_height-1, math.ceil(float(xy[:, 1].max())))
    out_width, out_height = right-left+1, bottom-top+1
    if out_width > 4096 or out_height > 4096 or out_width*out_height > 8_000_000:
        return None
    shift = np.float64([[1, 0, -left], [0, 1, -top], [0, 0, 1]])
    return shift @ matrix, (out_width, out_height), (-left, -top)


def normalize_illumination(image: np.ndarray) -> np.ndarray:
    """Match Android: correct only Lab luminance and retain ink chroma."""
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    luminance, green_red, blue_yellow = cv2.split(lab)
    scale = min(1.0, 640.0 / max(luminance.shape))
    small = cv2.resize(luminance, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    sigma = max(9.0, min(small.shape) / 14.0)
    background_small = cv2.GaussianBlur(small, (0, 0), sigmaX=sigma, sigmaY=sigma)
    background = cv2.resize(background_small, (luminance.shape[1], luminance.shape[0]), interpolation=cv2.INTER_LINEAR)
    corrected = cv2.divide(luminance, np.maximum(background, 1), scale=238)
    corrected = cv2.createCLAHE(clipLimit=1.35, tileGridSize=(8, 8)).apply(corrected)
    return cv2.cvtColor(cv2.merge((corrected, green_red, blue_yellow)), cv2.COLOR_LAB2BGR)


def rectify_known_form(image: np.ndarray, homography: list[list[float]]) -> np.ndarray:
    inverse = np.linalg.inv(np.asarray(homography, dtype=np.float64))
    return cv2.warpPerspective(
        image,
        inverse,
        (CANONICAL_WIDTH, CANONICAL_HEIGHT),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255),
    )


def transform_points(points: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    return cv2.perspectiveTransform(np.asarray(points, dtype=np.float32).reshape(1, -1, 2), matrix.astype(np.float64))[0]


def camera_augment(
    canonical: np.ndarray,
    rng: np.random.Generator,
    partial: bool,
) -> tuple[np.ndarray, np.ndarray]:
    """Return a standardized camera-like image and canonical-to-output transform."""
    matrix = np.eye(3, dtype=np.float64)
    if partial:
        zoom = float(rng.uniform(1.08, 1.65))
        crop_width = CANONICAL_WIDTH / zoom
        crop_height = CANONICAL_HEIGHT / zoom
        left = float(rng.uniform(0, CANONICAL_WIDTH - crop_width))
        top = float(rng.uniform(0, CANONICAL_HEIGHT - crop_height))
        matrix = np.asarray([[zoom, 0, -left * zoom], [0, zoom, -top * zoom], [0, 0, 1]], dtype=np.float64)

    jitter = np.column_stack(
        (
            rng.uniform(-0.018, 0.018, 4) * CANONICAL_WIDTH,
            rng.uniform(-0.018, 0.018, 4) * CANONICAL_HEIGHT,
        )
    ).astype(np.float32)
    if partial:
        jitter *= 0.45
    perspective = cv2.getPerspectiveTransform(CANONICAL_CORNERS, CANONICAL_CORNERS + jitter)
    matrix = perspective @ matrix
    augmented = cv2.warpPerspective(
        canonical,
        matrix,
        (CANONICAL_WIDTH, CANONICAL_HEIGHT),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255),
    )

    height, width = augmented.shape[:2]
    yy, xx = np.mgrid[0:height, 0:width]
    direction = float(rng.uniform(0, math.tau))
    gradient = (np.cos(direction) * (xx / width - 0.5) + np.sin(direction) * (yy / height - 0.5))
    illumination = 1.0 + gradient * float(rng.uniform(-0.40, 0.40))
    for _ in range(int(rng.integers(0, 4))):
        center_x = float(rng.uniform(-0.1, 1.1) * width)
        center_y = float(rng.uniform(-0.1, 1.1) * height)
        radius_x = float(rng.uniform(0.12, 0.50) * width)
        radius_y = float(rng.uniform(0.10, 0.45) * height)
        shadow = np.exp(-(((xx - center_x) / radius_x) ** 2 + ((yy - center_y) / radius_y) ** 2) * 1.8)
        illumination *= 1.0 - shadow * float(rng.uniform(0.08, 0.38))
    colour = np.asarray(
        [rng.uniform(0.88, 1.12), rng.uniform(0.90, 1.10), rng.uniform(0.88, 1.12)], dtype=np.float32
    )
    augmented = np.clip(augmented.astype(np.float32) * illumination[..., None] * colour, 0, 255).astype(np.uint8)
    if rng.random() < 0.35:
        kernel = int(rng.choice([3, 5]))
        augmented = cv2.GaussianBlur(augmented, (kernel, kernel), float(rng.uniform(0.35, 1.2)))
    noise = float(rng.uniform(0.0, 7.0))
    if noise:
        augmented = np.clip(augmented.astype(np.float32) + rng.normal(0, noise, augmented.shape), 0, 255).astype(np.uint8)
    quality = int(rng.integers(58, 96))
    success, encoded = cv2.imencode(".jpg", augmented, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if success:
        augmented = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    return normalize_illumination(augmented), matrix


def load_bgr(path: Path) -> np.ndarray:
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise FileNotFoundError(path)
    return image


def detect_page_quad(image: np.ndarray) -> np.ndarray | None:
    scale = min(1.0, 1280.0 / max(image.shape[:2]))
    small = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(gray, 45, 135)
    edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9)))
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    area = small.shape[0] * small.shape[1]
    for contour in sorted(contours, key=cv2.contourArea, reverse=True):
        if cv2.contourArea(contour) < area * 0.22:
            break
        polygon = cv2.approxPolyDP(contour, cv2.arcLength(contour, True) * 0.025, True)
        if len(polygon) == 4 and cv2.isContourConvex(polygon):
            points = polygon.reshape(4, 2).astype(np.float32) / scale
            sums = points.sum(axis=1)
            differences = points[:, 0] - points[:, 1]
            ordered = np.float32([points[np.argmin(sums)], points[np.argmax(differences)], points[np.argmax(sums)], points[np.argmin(differences)]])
            if has_paper_boundary(small, ordered * scale):
                return ordered
    return None


def has_paper_boundary(image, corners):
    """Same edge-strip test as Android: exclude rectangles printed inside paper."""
    sides = 0
    for a, b in zip(corners, np.roll(corners, -1, axis=0)):
        delta=b-a; length=max(1.,float(np.linalg.norm(delta)))
        normal=np.array([-delta[1],delta[0]])/length
        contrasts=[]
        for t in np.arange(2,19)/20:
            point=a+delta*t; inside=[];outside=[]
            for offset in range(7,14):
                x,y=np.floor(point+normal*offset+.5).astype(int)
                u,v=np.floor(point-normal*offset+.5).astype(int)
                if 0<=x<image.shape[1] and 0<=u<image.shape[1] and 0<=y<image.shape[0] and 0<=v<image.shape[0]:
                    inside.append(image[y,x,:3]);outside.append(image[v,u,:3])
            if inside:contrasts.append(float(np.abs(np.mean(inside,axis=0)-np.mean(outside,axis=0)).mean()))
        if len(contrasts)>=8 and sorted(contrasts)[len(contrasts)//2]>=18.:sides+=1
    return sides>=2


def deskew(image: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, 100, minLineLength=image.shape[1] * 0.2, maxLineGap=20)
    if lines is None:
        return image
    angles = sorted(
        math.degrees(math.atan2(y2 - y1, x2 - x1))
        for x1, y1, x2, y2 in lines.reshape(-1, 4)
        if abs(math.degrees(math.atan2(y2 - y1, x2 - x1))) <= 20
    )
    if not angles:
        return image
    angle = angles[len(angles) // 2]
    if abs(angle) < 0.35:
        return image
    center = (image.shape[1] / 2, image.shape[0] / 2)
    matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
    transform = np.vstack((matrix, [0, 0, 1]))
    # Deskew must not clip a footer either. Unlike template geometry, a rotation
    # can be safely reduced uniformly if its bounding canvas exceeds the budget.
    corners = transform_points(np.float32([[0,0],[image.shape[1]-1,0],[image.shape[1]-1,image.shape[0]-1],[0,image.shape[0]-1]]), transform)
    low = np.floor(corners.min(axis=0)); high = np.ceil(corners.max(axis=0))
    size = high-low+1
    scale = min(1., 4096/max(size), math.sqrt(8_000_000/np.prod(size)))
    fit = np.float64([[scale,0,-low[0]*scale],[0,scale,-low[1]*scale],[0,0,1]]) @ transform
    return cv2.warpPerspective(image, fit, tuple(np.ceil(size*scale).astype(int)), borderValue=(255,255,255))


def standardize_initial(image: np.ndarray) -> tuple[np.ndarray, str]:
    quad = detect_page_quad(image)
    if quad is not None:
        matrix = cv2.getPerspectiveTransform(quad, CANONICAL_CORNERS)
        image = cv2.warpPerspective(image, matrix, (CANONICAL_WIDTH, CANONICAL_HEIGHT), borderValue=(255, 255, 255))
        return normalize_illumination(image), "page_quad"
    return normalize_illumination(deskew(image)), "deskew_only"


def _register_template_canonical(
    image: np.ndarray,
    canonical_template: np.ndarray,
    *,
    minimum_inliers: int = 18,
    return_matrix: bool = False,
    refine: bool = True,
    sift_refinement: bool = True,
    retry_orientation: bool = True,
    feature_blur: float = 0.,
) -> tuple[np.ndarray, str, int] | tuple[np.ndarray, str, int, np.ndarray] | None:
    """Register even a borderless/zoomed form using printed-template features.

    ORB is available in both OpenCV Android and desktop builds, so this is also
    the partial-page fallback used by the app. Unseen page areas are left white;
    visible content is never stretched to pretend that it covers the full page.
    """
    def retry_quarters(current=None):
        if not retry_orientation:return None
        height,width=image.shape[:2]
        rotations=[np.float64([[0,1,0],[-1,0,width-1],[0,0,1]]),
            np.float64([[-1,0,width-1],[0,-1,height-1],[0,0,1]]),
            np.float64([[0,-1,height-1],[1,0,0],[0,0,1]])]
        candidates=[] if current is None else [(template_alignment_score(current[0],canonical_template),current,np.eye(3))]
        for quarter,rotation in enumerate(rotations,1):
            result=_register_template_canonical(np.ascontiguousarray(np.rot90(image,quarter)),canonical_template,
                minimum_inliers=minimum_inliers,return_matrix=True,refine=refine,
                sift_refinement=sift_refinement,retry_orientation=False)
            if result is not None:
                candidates.append((template_alignment_score(result[0],canonical_template),result,rotation))
        # Smooth only feature images to suppress fine camera/screen grids.
        # The chosen homography still samples the original ink pixels once.
        result=_register_template_canonical(image,canonical_template,minimum_inliers=minimum_inliers,
            return_matrix=True,refine=refine,sift_refinement=sift_refinement,
            retry_orientation=False,feature_blur=.6)
        if result is not None:
            candidates.append((template_alignment_score(result[0],canonical_template),result,np.eye(3)))
        if not candidates:return None
        _,best,rotation=max(candidates,key=lambda item:item[0])
        result=best[:3]
        return (*result,best[3]@rotation) if return_matrix else result
    source_scale = min(1.0, 1800.0 / max(image.shape[:2]))
    template_scale = min(1.0, 1800.0 / max(canonical_template.shape[:2]))
    source = cv2.resize(image, None, fx=source_scale, fy=source_scale, interpolation=cv2.INTER_AREA)
    template = cv2.resize(
        canonical_template,
        None,
        fx=template_scale,
        fy=template_scale,
        interpolation=cv2.INTER_AREA,
    )
    source_gray = cv2.cvtColor(source, cv2.COLOR_BGR2GRAY)
    template_gray = cv2.cvtColor(template, cv2.COLOR_BGR2GRAY)
    if feature_blur:
        source_gray=cv2.GaussianBlur(source_gray,(0,0),feature_blur)
        template_gray=cv2.GaussianBlur(template_gray,(0,0),feature_blur)
    orb = cv2.ORB_create(nfeatures=7000, scaleFactor=1.2, nlevels=8, edgeThreshold=19, fastThreshold=10)
    source_keys, source_descriptors = orb.detectAndCompute(source_gray, None)
    template_keys, template_descriptors = orb.detectAndCompute(template_gray, None)
    if source_descriptors is None or template_descriptors is None:
        return retry_quarters()
    candidates = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(source_descriptors, template_descriptors, k=2)
    matches = [first for first, second in candidates if first.distance < 0.74 * second.distance]
    if len(matches) < minimum_inliers:
        return retry_quarters()
    source_points = np.float32([source_keys[match.queryIdx].pt for match in matches]) / source_scale
    target_points = np.float32([template_keys[match.trainIdx].pt for match in matches]) / template_scale
    matrix, mask = cv2.findHomography(source_points, target_points, cv2.RANSAC, 5.0)
    inliers = 0 if mask is None else int(mask.sum())
    if matrix is None or inliers < minimum_inliers or inliers < len(matches) * 0.28:
        return retry_quarters()
    registered = cv2.warpPerspective(
        image,
        matrix,
        (CANONICAL_WIDTH, CANONICAL_HEIGHT),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255),
    )
    if refine:
        # A coarse match can concentrate on the upper part of a photo, leaving
        # a projective error near the lower fields. Match again after coarse
        # alignment, then compose the transforms and sample the original once.
        fine=_register_template_canonical(normalize_illumination(registered),canonical_template,
            minimum_inliers=minimum_inliers,return_matrix=True,refine=False,retry_orientation=False)
        if fine is not None and fine[2]>=max(30,inliers):
            correction=fine[3]
            moved=cv2.perspectiveTransform(CANONICAL_CORNERS[None],correction)[0]
            if np.isfinite(moved).all() and np.max(np.linalg.norm(moved-CANONICAL_CORNERS,axis=1))<150:
                matrix=correction@matrix
                inliers=fine[2]
                registered=cv2.warpPerspective(image,matrix,(CANONICAL_WIDTH,CANONICAL_HEIGHT),
                    flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT,borderValue=(255,255,255))
        # Dense camera/screen interference can leave hundreds of ORB matches
        # concentrated near the header. A separate scale-invariant fit must
        # span the printed form before it may correct this projective drift.
        if sift_refinement:
            fine=estimate_sift_correction(normalize_illumination(registered),canonical_template)
            if fine is not None:
                candidate_matrix=fine[0]@matrix
                candidate=cv2.warpPerspective(image,candidate_matrix,(CANONICAL_WIDTH,CANONICAL_HEIGHT),
                    flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT,borderValue=(255,255,255))
                if template_alignment_score(candidate,canonical_template)>template_alignment_score(registered,canonical_template)+.003:
                    matrix=candidate_matrix
                    inliers=fine[1]
                    registered=candidate
    result = (normalize_illumination(registered), "template_homography", inliers)
    if retry_orientation and template_alignment_score(result[0],canonical_template)<.30:
        return retry_quarters((*result,matrix))
    return (*result, matrix) if return_matrix else result


def register_from_template(image, canonical_template, *, return_matrix=False, return_geometry=False, **options):
    """Estimate in canonical space, then render the original into a non-clipping canvas."""
    raw = _register_template_canonical(image, canonical_template, return_matrix=True, **options)
    if raw is None:
        return None
    fitted = preserving_canvas(raw[3], image.shape[1], image.shape[0])
    if fitted is None:
        return None
    matrix, size, offset = fitted
    registered = cv2.warpPerspective(image, matrix, size, flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT, borderValue=(255,255,255))
    result = (normalize_illumination(registered), raw[1], raw[2])
    if return_matrix:
        result += (matrix,)
    if return_geometry:
        result += (offset,)
    return result


def template_alignment_score(source,canonical_template):
    """Correlation of printed detail after suppressing lighting and fine noise."""
    def detail(image):
        gray=cv2.cvtColor(cv2.resize(image,(827,1170),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY).astype(np.float32)
        return cv2.GaussianBlur(gray,(3,3),.65)-cv2.GaussianBlur(gray,(0,0),3.)
    a,b=detail(source),detail(canonical_template)
    return float(np.sum(a*b)/max(1e-8,np.sqrt(np.sum(a*a)*np.sum(b*b))))


def estimate_sift_correction(source,canonical_template):
    """Refine visible printed content; no page borders or field values needed."""
    scale=min(1.,1800/max(canonical_template.shape[:2]))
    def gray(image):
        return cv2.cvtColor(cv2.resize(image,None,fx=scale,fy=scale,
            interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
    detector=cv2.SIFT_create(nfeatures=7000,contrastThreshold=.025)
    source_keys,source_descriptors=detector.detectAndCompute(gray(source),None)
    target_keys,target_descriptors=detector.detectAndCompute(gray(canonical_template),None)
    if source_descriptors is None or target_descriptors is None: return None
    candidates=cv2.BFMatcher(cv2.NORM_L2).knnMatch(source_descriptors,target_descriptors,k=2)
    matches=[pair[0] for pair in candidates if len(pair)==2 and pair[0].distance<.7*pair[1].distance]
    if len(matches)<50: return None
    points=np.float32([source_keys[m.queryIdx].pt for m in matches])/scale
    targets=np.float32([target_keys[m.trainIdx].pt for m in matches])/scale
    correction,mask=cv2.findHomography(points,targets,cv2.RANSAC,3.)
    if correction is None or mask is None: return None
    inliers=int(mask.sum()); selected=targets[mask.ravel().astype(bool)]
    if inliers<50 or inliers<len(matches)*.28: return None
    span=np.ptp(selected,axis=0)
    if span[0]<CANONICAL_WIDTH*.3 or span[1]<CANONICAL_HEIGHT*.25: return None
    if cv2.contourArea(cv2.convexHull(selected))<CANONICAL_WIDTH*CANONICAL_HEIGHT*.06: return None
    moved=cv2.perspectiveTransform(CANONICAL_CORNERS[None],correction)[0]
    if not np.isfinite(moved).all() or not cv2.isContourConvex(moved): return None
    if np.max(np.linalg.norm(moved-CANONICAL_CORNERS,axis=1))>CANONICAL_HEIGHT*.4: return None
    area=cv2.contourArea(moved,oriented=True)/(CANONICAL_WIDTH*CANONICAL_HEIGHT)
    if not .4<area<2.5: return None
    return correction,inliers


def register_from_anchors(
    image: np.ndarray,
    source_points: np.ndarray,
    target_points: np.ndarray,
    return_geometry: bool = False,
) -> tuple[np.ndarray, str] | None:
    if len(source_points) < 2:
        return None
    if len(source_points) >= 4:
        matrix, _ = cv2.findHomography(source_points, target_points, cv2.RANSAC, 4.0)
        mode = "anchor_homography"
    else:
        affine, _ = cv2.estimateAffinePartial2D(source_points, target_points)
        matrix = None if affine is None else np.vstack((affine, [0, 0, 1]))
        mode = "anchor_similarity"
    if matrix is None:
        return None
    fitted = preserving_canvas(matrix, image.shape[1], image.shape[0])
    if fitted is None:
        return None
    matrix,size,offset = fitted
    registered = cv2.warpPerspective(image, matrix, size, borderValue=(255, 255, 255))
    result=(normalize_illumination(registered), mode)
    return result+(offset,) if return_geometry else result
