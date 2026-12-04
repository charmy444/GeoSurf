"""Experimental line candidates; none of these are validated geological layers.

Requires a manually verified borehole centre, collar and bottom pixels, and
known elevations/depth. Images have y increasing downward. Coordinates refer
to the original image, not resized or cropped versions.
"""
from dataclasses import dataclass
import numpy as np
from PIL import Image

@dataclass(frozen=True)
class Candidate:
    y_pixel: int
    elevation_m: float
    strength: float
    horizon_like: bool


def layer_boundary_candidates(image, *, x, y_collar, y_bottom, collar_elevation_m,
                              total_depth_m, window=90, min_score=.45):
    """Find dark lines left of well. Treat output as hypotheses for review.

    Long horizontal lines are marked horizon_like; marking is heuristic and
    does not establish that a line is, or is not, a layer boundary.
    """
    if y_bottom <= y_collar or total_depth_m <= 0 or x-window < 0:
        raise ValueError('Invalid geometry or insufficient left margin')
    rgb = np.asarray(image.convert('RGB'), dtype=np.int16)
    height,width=rgb.shape[:2]
    if x>=width or y_collar<0 or y_bottom>=height: raise ValueError('Outside image')
    spread=rgb.max(axis=2)-rgb.min(axis=2)
    ink=(rgb.mean(axis=2)<195)&(spread<24)
    # Sample lines at a small range of slopes; require continuity in every
    # portion to suppress hatch symbols rather than summing scattered dots.
    xs=np.arange(x-window,x-12)
    offsets=xs-x
    all_y=np.arange(y_collar+5,y_bottom-4)
    best=np.zeros(len(all_y),dtype=float)
    for slope in np.linspace(-.12,.12,13):
        ys=all_y[:,None]+np.rint(offsets[None,:]*slope).astype(int)
        ys=np.clip(ys,0,height-1)
        samples=ink[ys,xs[None,:]]
        scores=np.stack([part.mean(axis=1) for part in np.array_split(samples,4,axis=1)],axis=1).min(axis=1)
        best=np.maximum(best,scores)
    # Merge adjacent peaks representing the same line.
    groups=[]; active=[]
    for index,score in enumerate(best):
        if score>=min_score: active.append(index)
        elif active: groups.append(active); active=[]
    if active: groups.append(active)
    candidates=[]
    for group in groups:
        idx=max(group,key=lambda i:best[i]); y=int(all_y[idx])
        # A horizontal dark/grey line crossing much of the page may be the
        # horizontal reference; include as flagged, never discard silently.
        horizon_like=ink[max(0,y-1):min(height,y+2)].any(axis=0).mean()>.40
        candidates.append(Candidate(y,round(collar_elevation_m-(y-y_collar)*total_depth_m/(y_bottom-y_collar),2),round(float(best[idx]),2),bool(horizon_like)))
    return candidates
