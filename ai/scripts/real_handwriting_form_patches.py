"""Place real, attributed handwriting pixels on synthetic Form 1 pages."""
import collections
import json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image


def foreground_alpha(image):
    """Transfer dark strokes without copying the source paper's polygon edge.

    The annotation library has white outside each word, but its original paper
    can be gray. A global white point would turn that entire polygon opaque.
    A local closing instead estimates the paper under thin ink strokes.
    """
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    size=max(9,min(41,round(image.shape[0]*.25)))|1
    background=cv2.morphologyEx(gray,cv2.MORPH_CLOSE,
        cv2.getStructuringElement(cv2.MORPH_RECT,(size,size)))
    difference=(background.astype(np.float32)-gray.astype(np.float32))*255/np.maximum(background,40)
    return np.clip(difference-6,0,255)


def source_documents(manifests,split):
    documents=collections.defaultdict(list)
    for manifest in manifests:
        for line in Path(manifest).read_text().splitlines():
            row=json.loads(line)
            if row.get('font')!='real_handwriting' or row['split']!=split: continue
            if row.get('quad_ordering')!='cyclic_minimum_sum_v2':
                raise ValueError('Real source cutouts must be rebuilt with the slanted-quadrilateral fix: '+str(manifest))
            if row.get('training_variant','clean')!='clean': continue
            if not 1<=len(row['text'])<=40: continue
            documents[row['source_document']].append(row)
    if not documents: raise ValueError('No real handwriting documents in requested source split')
    return dict(sorted(documents.items()))


def word_patch(rows,rng,field=None):
    """Soft foreground transfer; no generated glyphs or recognized values.

    Bright-paper selection is pixel-based and identical for every split. The
    complete original GNHK validation set remains a separate, unfiltered test.
    """
    if field=='record_code':
        rows=[r for r in rows if len(r['text'])<=15 and any(c.isdigit() for c in r['text'])
            and all(c.isascii() and (c.isalnum() or c=='-') for c in r['text'])]
        if not rows:return None
    for _ in range(32):
        row=rows[int(rng.integers(len(rows)))]
        image=cv2.imread(row['path'])
        if image is None: raise FileNotFoundError(row['path'])
        if min(image.shape[:2])<10: continue
        gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
        if float(np.median(gray))<160: continue
        alpha_path=row.get('foreground_alpha_path')
        if alpha_path:
            alpha=cv2.imread(alpha_path,cv2.IMREAD_GRAYSCALE)
            if alpha is None:raise FileNotFoundError(alpha_path)
            alpha=alpha.astype(np.float32)
        else:
            alpha=foreground_alpha(image)
        foreground=alpha[alpha>20]
        strength=float(np.percentile(foreground,85)) if foreground.size else 0.
        gain=min(3.,max(1.,220/max(60.,strength)))
        alpha=np.clip(alpha*gain,0,255).astype(np.uint8)
        if np.count_nonzero(alpha>40)<12: continue
        rgba=np.full((*alpha.shape,4),25,np.uint8); rgba[:,:,3]=alpha
        provenance={key:row.get(key) for key in ['path','text','source_document','group','split','license','sample_id']}
        provenance.update(quad_ordering=row['quad_ordering'],foreground_transfer='local rectangular closing; soft alpha; contrast target 220')
        patch=Image.fromarray(rgba)
        bounds=patch.getchannel('A').getbbox()
        if bounds is None: continue
        return patch.crop(bounds),row['text'],provenance
    return None
