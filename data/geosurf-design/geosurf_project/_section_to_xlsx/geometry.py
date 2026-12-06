"""Experimental line candidates; none of these are validated geological layers.

Requires a manually verified borehole centre, collar and bottom pixels, and
known elevations/depth. Images have y increasing downward. Coordinates refer
to the original image, not resized or cropped versions.
"""
from dataclasses import dataclass
import numpy as np
from PIL import Image

@dataclass(frozen=True)
class WellAxis:
    x_start: int
    y_start: int
    x_end: int
    y_end: int
    ink_fraction: float


def well_axis_candidates(image):
    """Propose long, nearly vertical strokes on an upright full-page profile."""
    width, height = image.size
    scaled_width = min(width, 3200)
    scaled_height = max(1, round(height * scaled_width / width))
    if scaled_height < 32 or scaled_width < 32:
        return []
    resized = image.convert('RGB').resize((scaled_width, scaled_height), Image.Resampling.BOX)
    pixels = np.asarray(resized, dtype=np.int16)
    ink = (pixels.min(axis=2) < 200) & (np.ptp(pixels, axis=2) < 45)
    rows = np.arange(scaled_height)
    columns = np.arange(scaled_width)
    middle = scaled_height // 2
    block_size = max(3, min(8, scaled_height // 100))
    num_blocks = scaled_height // block_size
    proposals = []

    for slope in np.arange(-.052, .053, .0015):
        x = columns[None, :] + np.rint((rows[:, None] - middle) * slope).astype(int)
        inside = (x >= 0) & (x < scaled_width)
        aligned = ink[rows[:, None], np.clip(x, 0, scaled_width - 1)] & inside
        counts = aligned[:num_blocks * block_size].reshape(num_blocks, block_size, scaled_width).sum(axis=1)
        hits = counts >= np.ceil(block_size * .375)
        hits[1:-1] |= hits[:-2] & hits[2:]
        run = np.zeros(scaled_width, dtype=int)
        for index, row in enumerate(hits):
            run = np.where(row, run + 1, 0)
            ends = ~hits[index + 1] if index + 1 < num_blocks else True
            for col in np.flatnonzero(ends & (run * block_size >= scaled_height * .12)):
                y_start = (index - run[col] + 1) * block_size
                y_end = (index + 1) * block_size
                if not (.05 * scaled_height < y_start < .46 * scaled_height
                        and y_end < .80 * scaled_height and .03 * scaled_width < col < .97 * scaled_width):
                    continue
                fraction = counts[y_start // block_size:index + 1, col].mean() / block_size
                if fraction < .5:
                    continue
                proposals.append((fraction * (y_end - y_start), col, y_start, y_end, slope, fraction))

    def same_stroke(first, second):
        _, col_a, start_a, end_a, slope_a, _ = first
        _, col_b, start_b, end_b, slope_b, _ = second
        start, end = max(start_a, start_b), min(end_a, end_b)
        if start >= end:
            return False
        y = (start + end) / 2
        return abs(col_a - col_b + (y - middle) * (slope_a - slope_b)) < max(4, scaled_width * .008)

    chosen = []
    for proposal in sorted(proposals, reverse=True):
        if not any(same_stroke(proposal, other) for other in chosen):
            chosen.append(proposal)

    def x_original(col, y, slope):
        return round((col + (y - middle) * slope) * width / scaled_width)

    return [
        WellAxis(x_original(col, start, slope), round(start * height / scaled_height),
                 x_original(col, end, slope), round(end * height / scaled_height), round(float(fraction), 3))
        for _, col, start, end, slope, fraction in sorted(chosen, key=lambda proposal: proposal[1])
    ]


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
