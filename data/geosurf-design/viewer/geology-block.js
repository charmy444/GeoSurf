import * as THREE from 'three';
import { paintRockTile } from './map-legend.js';

export const unknownRock = '#485868';

export function blockBounds(wells) {
  const stations = wells.map(well => well.station);
  const crosses = wells.map(well => well.cross ?? 0);
  const first = Math.min(...stations), last = Math.max(...stations);
  const acrossMin = Math.min(...crosses), acrossMax = Math.max(...crosses);
  const span = Math.max(24, last - first);
  const lower = Math.min(...wells.map(well => well.bottom));
  const upper = Math.max(...wells.map(well => well.mouth));
  const crossHalf = Math.max(span * .20, (acrossMax - acrossMin) / 2 + span * .035);
  return {
    xMin: first - span * .035, xMax: last + span * .035,
    crossMin: (acrossMin + acrossMax) / 2 - crossHalf,
    crossMax: (acrossMin + acrossMax) / 2 + crossHalf,
    low: lower - Math.max(1, (upper - lower) * .025), high: upper,
    midX: (first + last) / 2, midCross: (acrossMin + acrossMax) / 2, midZ: (lower + upper) / 2,
  };
}

export function scenePoint(bounds, station, cross, elevation) {
  return new THREE.Vector3(station - bounds.midX, elevation - bounds.midZ, cross - bounds.midCross);
}

export function viewBounds(bounds, view, selectedStation) {
  const { xMin, xMax, crossMax, midCross } = bounds;
  const endCross = view === 'profile' ? midCross : crossMax;
  if (view !== 'slice' || !Number.isFinite(selectedStation)) {
    return { startX: xMin, endX: xMax, endCross, cutX: null, cutSide: 0 };
  }
  const cutX = THREE.MathUtils.clamp(selectedStation, xMin, xMax);
  const keepLeft = cutX - xMin >= xMax - cutX;
  return {
    startX: keepLeft ? xMin : cutX,
    endX: keepLeft ? cutX : xMax,
    endCross,
    cutX,
    cutSide: keepLeft ? 1 : -1,
  };
}

function profileLog(well, mergeAdjacent = true) {
  let top = well.mouth;
  const layers = [];
  for (const layer of well.layers) {
    const key = layer.name ? layer.key : null;
    if (mergeAdjacent && layers.at(-1)?.key === key) layers.at(-1).bottom = layer.bottom;
    else layers.push({ key, name: key, top, bottom: layer.bottom });
    top = layer.bottom;
  }
  return layers;
}

// Align like lithologies in stratigraphic order. A layer observed on one side
// pinches out at the corresponding contact on the other side.
export function matchLayers(leftWell, rightWell, floor) {
  const left = profileLog(leftWell), right = profileLog(rightWell);
  const leftThickness = leftWell.mouth - left.at(-1).bottom;
  const rightThickness = rightWell.mouth - right.at(-1).bottom;
  const center = (layer, mouth, thickness) => (mouth - (layer.top + layer.bottom) / 2) / thickness;
  const scores = Array.from({ length: left.length + 1 }, () => new Float64Array(right.length + 1));
  const moves = Array.from({ length: left.length + 1 }, () => new Uint8Array(right.length + 1));
  for (let i = left.length; i >= 0; i--) {
    for (let j = right.length; j >= 0; j--) {
      if (i === left.length && j === right.length) continue;
      const a = i < left.length ? scores[i + 1][j] : -Infinity;
      const b = j < right.length ? scores[i][j + 1] : -Infinity;
      let best = Math.max(a, b);
      let move = a >= b ? 1 : 2;
      if (i < left.length && j < right.length && left[i].key === right[j].key) {
        const offset = Math.abs(center(left[i], leftWell.mouth, leftThickness) - center(right[j], rightWell.mouth, rightThickness));
        const matched = scores[i + 1][j + 1] + 1 - offset * 1.8;
        if ((i === 0 && j === 0) || (offset <= .43 && matched >= best)) { best = matched; move = 3; }
      }
      scores[i][j] = best;
      moves[i][j] = move;
    }
  }
  const bands = [];
  let i = 0, j = 0, leftTop = leftWell.mouth, rightTop = rightWell.mouth;
  while (i < left.length || j < right.length) {
    const move = moves[i][j];
    const a = (move & 1) ? left[i++] : null;
    const b = (move & 2) ? right[j++] : null;
    const leftBottom = a?.bottom ?? leftTop;
    const rightBottom = b?.bottom ?? rightTop;
    bands.push({ name: (a ?? b).name, leftTop, leftBottom, rightTop, rightBottom });
    leftTop = leftBottom;
    rightTop = rightBottom;
  }
  bands.push({ name: null, leftTop, leftBottom: floor, rightTop, rightBottom: floor });
  return bands;
}

function originalFace(well, floor, mergeAdjacent) {
  const known = profileLog(well, mergeAdjacent);
  return [...known, { name: null, top: known.at(-1).bottom, bottom: floor }];
}

function stationWells(wells, focus, midCross) {
  const unique = new Map();
  for (const well of wells) {
    const previous = unique.get(well.station);
    if (!previous || well === focus || (previous !== focus &&
      Math.abs((well.cross ?? midCross) - midCross) < Math.abs((previous.cross ?? midCross) - midCross))) {
      unique.set(well.station, well);
    }
  }
  return [...unique.values()].sort((a, b) => a.station - b.station);
}

function smooth(a, b, t) {
  return THREE.MathUtils.lerp(a, b, t * t * (3 - 2 * t));
}

export function buildBlock(wells, bounds, palette, classes, view, selected) {
  const group = new THREE.Group();
  const focus = view === 'slice' ? wells[selected] : undefined;
  const { startX, endX, endCross: front, cutX, cutSide } = viewBounds(bounds, view, focus?.station);
  const ordered = stationWells(wells, focus, bounds.midCross);
  const visible = ordered.filter(well => well.station >= startX && well.station <= endX);
  const first = visible[0], last = visible.at(-1);
  const { xMin, crossMin, low } = bounds;
  const sections = [...visible];
  if (first.station > startX) sections.unshift({ ...first, station: startX });
  if (last.station < endX) sections.push({ ...last, station: endX });

  const tone = '#91968e';
  const unit = Math.max(10, (bounds.xMax - xMin) / 23);
  const chunks = new Map();
  const point = (station, cross, elevation) => scenePoint(bounds, station, cross, elevation);
  function face(points, name, shade, surface = false) {
    const key = JSON.stringify([name, shade, surface]);
    let chunk = chunks.get(key);
    if (!chunk) {
      chunk = { name, shade, surface, positions: [], uvs: [] };
      chunks.set(key, chunk);
    }
    const sideways = points[0].x === points[1].x && points[1].x === points[2].x;
    for (const i of [0, 1, 2, 0, 2, 3]) {
      const current = points[i];
      chunk.positions.push(current.x, current.y, current.z);
      chunk.uvs.push((sideways ? current.z : current.x) / unit, (surface ? current.z : current.y) / unit);
    }
  }

  const traces = [];
  const nudge = unit * .001;
  for (let index = 1; index < sections.length; index++) {
    const a = sections[index - 1], b = sections[index];
    if (a.station === b.station) continue;
    const strips = matchLayers(a, b, low);
    const steps = Math.max(4, Math.ceil(128 * (b.station - a.station) / (bounds.xMax - xMin)));
    for (let step = 0; step < steps; step++) {
      const t0 = step / steps, t1 = (step + 1) / steps;
      const x0 = THREE.MathUtils.lerp(a.station, b.station, t0);
      const x1 = THREE.MathUtils.lerp(a.station, b.station, t1);
      const surface0 = smooth(a.mouth, b.mouth, t0), surface1 = smooth(a.mouth, b.mouth, t1);
      let surfaceName;
      strips.forEach((band, bi) => {
        const top0 = smooth(band.leftTop, band.rightTop, t0), top1 = smooth(band.leftTop, band.rightTop, t1);
        const low0 = smooth(band.leftBottom, band.rightBottom, t0), low1 = smooth(band.leftBottom, band.rightBottom, t1);
        if (top0 === low0 && top1 === low1) return;
        if (surfaceName === undefined) surfaceName = band.name;
        for (const [cross, shade] of [[front, focus ? .62 : 1], [crossMin, focus ? .57 : .78]]) {
          face([point(x0, cross, low0), point(x1, cross, low1), point(x1, cross, top1), point(x0, cross, top0)], band.name, shade);
        }
        if (bi + 1 < strips.length && band.name !== strips[bi + 1].name && a.station >= first.station && b.station <= last.station) {
          traces.push(point(x0, front + nudge, low0), point(x1, front + nudge, low1));
        }
      });
      face([point(x0, crossMin, surface0), point(x1, crossMin, surface1), point(x1, front, surface1), point(x0, front, surface0)], surfaceName ?? null, focus ? .73 : 1, true);
    }
  }
  const cutContacts = [];
  for (const [station, well, outsideShade] of [[startX, first, .73], [endX, last, .82]]) {
    const isCut = station === cutX;
    const shade = isCut ? 1 : focus ? .59 : outsideShade;
    for (const band of originalFace(well, low, !isCut)) {
      face([point(station, crossMin, band.bottom), point(station, front, band.bottom), point(station, front, band.top), point(station, crossMin, band.top)], band.name, shade);
      if (isCut && band.name !== null) {
        const faceX = station + cutSide * nudge;
        cutContacts.push(point(faceX, crossMin, band.bottom), point(faceX, front, band.bottom));
      }
    }
  }
  face([point(startX, crossMin, low), point(endX, crossMin, low), point(endX, front, low), point(startX, front, low)], null, .65);
  const textures = new Map();
  for (const chunk of chunks.values()) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(chunk.positions, 3));
    geometry.setAttribute('uv', new THREE.Float32BufferAttribute(chunk.uvs, 2));
    if (chunk.name && !textures.has(chunk.name)) {
      const canvas = document.createElement('canvas');
      canvas.width = canvas.height = 128;
      paintRockTile(canvas, classes.get(chunk.name).label, palette.get(chunk.name) ?? unknownRock);
      const texture = new THREE.CanvasTexture(canvas);
      texture.colorSpace = THREE.SRGBColorSpace;
      texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
      texture.anisotropy = 4;
      textures.set(chunk.name, texture);
    }
    const color = new THREE.Color(chunk.name ? '#ffffff' : chunk.surface ? tone : unknownRock).multiplyScalar(chunk.shade);
    const material = new THREE.MeshBasicMaterial({ color, map: textures.get(chunk.name) ?? null, side: THREE.DoubleSide });
    group.add(new THREE.Mesh(geometry, material));
  }
  if (traces.length) {
    const contacts = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(traces),
      new THREE.LineDashedMaterial({ color: '#30414d', opacity: .46, transparent: true, depthWrite: false, dashSize: unit * .22, gapSize: unit * .16 }));
    contacts.computeLineDistances();
    contacts.renderOrder = 5;
    group.add(contacts);
  }
  if (cutContacts.length) {
    const contacts = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(cutContacts),
      new THREE.LineBasicMaterial({ color: '#30414d', opacity: .52, transparent: true, depthWrite: false }));
    contacts.renderOrder = 6;
    group.add(contacts);
  }
  if (cutSide) {
    const { xMax, crossMax, high } = bounds;
    const box = new THREE.BoxGeometry(xMax - xMin, high - low, crossMax - crossMin);
    const outline = new THREE.LineSegments(new THREE.EdgesGeometry(box),
      new THREE.LineDashedMaterial({ color: '#8096a7', opacity: .25, transparent: true, depthWrite: false,
        dashSize: unit * .24, gapSize: unit * .18 }));
    box.dispose();
    outline.position.copy(point((xMin + xMax) / 2, (crossMin + crossMax) / 2, (low + high) / 2));
    outline.computeLineDistances();
    group.add(outline);
  }
  return group;
}
