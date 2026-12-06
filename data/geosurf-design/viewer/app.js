import * as THREE from 'three';
import { OrbitControls } from './vendor/OrbitControls.js';
import { blockBounds, buildBlock, scenePoint, unknownRock, viewBounds } from './geology-block.js';
import { paintRockTile, rockColor } from './map-legend.js';
import { sectionViewData } from './section-view-data.js';

const byId = id => document.getElementById(id);
const sceneColor = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const modelView = byId('model-view');
const scanView = byId('scan-view');
const viewport = byId('viewport');
const annotations = byId('well-annotations');
const wellSelect = byId('well');
const layerDetail = byId('layer-detail');
const tabs = [...document.querySelectorAll('[data-view]')];
const inspector = byId('inspector');
const inspectorToggle = byId('inspector-toggle');
const photoButton = document.querySelector('[data-section-photo]');
const inspectorTabs = [...inspector.querySelectorAll('[role="tab"]')];
const error = byId('error');
const numberFormat = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 });
const compactValue = value => value === null ? '—' : numberFormat.format(value);
const metres = value => value === null ? '—' : `${compactValue(value)} м`;
const oreColor = '#e45350';
const geologyOverlays = window.GeoSurfOverlays;
let active = null;
let selected = 0;
let visibleMeshes = [];
let wellLabels = [];
let mouthMarkers = [];
let axisLabels = [];
let labelsDirty = true;
let scene;
let renderer;
let camera;
let controls;
let geometry;
let oreGroup;
let waterGroup;
let bounds;
let view = 'block';
let preferredView = 'block';
let stationMode = 'none';
let cameraFocus;
let fitPoints = [];
let cutSide = 0;
let distance = 55;
const xray = byId('xray');
const showWater = byId('show-water');
const showOre = byId('show-ore');

function displayError(message = '') {
  error.textContent = message;
  error.hidden = !message;
}

function showInspectorTab(current, focus = false) {
  for (const tab of inspectorTabs) {
    const selected = tab === current;
    tab.setAttribute('aria-selected', String(selected));
    tab.tabIndex = selected ? 0 : -1;
    byId(tab.getAttribute('aria-controls')).hidden = !selected;
  }
  if (focus) current.focus();
}

function inspectWell(index, layerIndex) {
  setInspectorExpanded(inspectorToggle, true);
  showInspectorTab(byId('well-tab'));
  selectWell(index, layerIndex);
}

function setView(replot = true) {
  const canPlot = Boolean(renderer && active.wells[selected]?.plottable);
  const nextView = canPlot ? preferredView : 'scan';
  const showModel = nextView !== 'scan';
  const changed = nextView !== view;
  view = nextView;
  modelView.hidden = !showModel;
  scanView.hidden = showModel;
  byId('axis-note').hidden = !showModel;
  xray.disabled = view !== 'block';
  for (const button of tabs) {
    button.disabled = !canPlot;
    button.setAttribute('aria-pressed', String(button.dataset.view === view));
  }
  if (showModel && (replot || changed)) { plot(); frame(); }
  if (!showModel) {
    const image = byId('scan-image');
    if (!image.hasAttribute('src')) image.src = image.dataset.source;
    const note = !active.wells.length ? 'Скважины не определены. Можно открыть исходный скан.'
      : !renderer ? 'Для 3D нужен WebGL. Скан и данные доступны.'
        : !canPlot ? 'Для 3D выбранной скважины нужны отметка устья и глубина или отметка подошвы.'
          : '';
    byId('model-note').textContent = note;
    byId('model-note').hidden = !note;
    updateScanMarker();
  }
}

function initializeScene() {
  try { renderer = new THREE.WebGLRenderer({ antialias: true }); }
  catch { return; }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.domElement.setAttribute('aria-label', 'Скважины, геологические слои, урановые интервалы и уровень подземных вод');
  viewport.append(renderer.domElement);
  scene = new THREE.Scene();
  scene.background = new THREE.Color(sceneColor('--background'));
  camera = new THREE.OrthographicCamera(-1, 1, 1, -1, .1, 100000);
  controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.enableZoom = false;
  scene.add(new THREE.HemisphereLight('#e5f5ff', '#40515f', 2.4));
  const light = new THREE.DirectionalLight('#f0fbff', 2.8);
  light.position.set(-80, 175, 140);
  scene.add(light);
  renderer.setAnimationLoop(() => {
    if (modelView.hidden) return;
    if (waterGroup?.visible) geologyOverlays.animate();
    const cameraMoved = controls.update();
    if (cameraMoved || labelsDirty) placeWellLabels();
    renderer.render(scene, camera);
  });
  new ResizeObserver(resize).observe(viewport);
  let pressed;
  renderer.domElement.addEventListener('pointerdown', event => { pressed = [event.clientX, event.clientY]; });
  renderer.domElement.addEventListener('pointerup', event => {
    if (!pressed || Math.hypot(event.clientX - pressed[0], event.clientY - pressed[1]) > 5) { pressed = null; return; }
    pressed = null;
    const rect = renderer.domElement.getBoundingClientRect();
    const pointer = new THREE.Vector2((event.clientX - rect.x) / rect.width * 2 - 1, 1 - (event.clientY - rect.y) / rect.height * 2);
    const ray = new THREE.Raycaster();
    ray.setFromCamera(pointer, camera);
    const hit = ray.intersectObjects(visibleMeshes, false)[0];
    if (hit) inspectWell(hit.object.userData.well, hit.object.userData.layer);
  });
}

function resize() {
  if (!renderer || !viewport.clientWidth || !viewport.clientHeight) return;
  renderer.setSize(viewport.clientWidth, viewport.clientHeight, false);
  fitFrustum();
}

function frame() {
  if (!controls || !cameraFocus) return;
  camera.zoom = 1;
  controls.target.copy(cameraFocus);
  const [x, y, z] = view === 'slice' ? [cutSide * 1.42, .72, .96] : view === 'profile' ? [.16, .33, 1.55] : [.78, .85, 1.40];
  camera.position.copy(cameraFocus).add(new THREE.Vector3(x, y, z).setLength(distance * 2.7));
  controls.update();
  fitFrustum();
}

function fitFrustum() {
  if (!fitPoints.length || !viewport.clientWidth || !viewport.clientHeight) return;
  const width = viewport.clientWidth, height = viewport.clientHeight;
  camera.updateMatrixWorld();
  const inCamera = fitPoints.map(point => point.clone().applyMatrix4(camera.matrixWorldInverse));
  const fitted = new THREE.Box3().setFromPoints(inCamera);
  const size = fitted.getSize(new THREE.Vector3());
  const center = fitted.getCenter(new THREE.Vector3());
  const scale = Math.max(size.x / Math.max(width - 72, width * .73), size.y / Math.max(height - 104, height * .69));
  camera.left = center.x - width * scale / 2;
  camera.right = center.x + width * scale / 2;
  camera.top = center.y + height * scale / 2;
  camera.bottom = center.y - height * scale / 2;
  camera.updateProjectionMatrix();
  labelsDirty = true;
}

function zoomScene(factor) {
  if (!camera || !fitPoints.length) return;
  camera.zoom = THREE.MathUtils.clamp(camera.zoom * factor, .65, 1.75);
  camera.updateProjectionMatrix();
  labelsDirty = true;
}

function addWellLabel(well, index, anchor) {
  const label = document.createElement('button');
  label.type = 'button';
  label.className = 'well-label';
  label.textContent = well.id;
  label.title = `Скважина ${well.id}`;
  label.setAttribute('aria-label', label.title);
  label.addEventListener('click', () => inspectWell(index));
  const leader = document.createElement('span');
  leader.className = 'well-leader';
  leader.setAttribute('aria-hidden', 'true');
  annotations.append(leader, label);
  wellLabels.push({ label, leader, index, anchor });
}

function placeWellLabels() {
  labelsDirty = false;
  const width = viewport.clientWidth, height = viewport.clientHeight;
  if (!width || !height) return;
  const unitsPerPixel = (camera.top - camera.bottom) / (camera.zoom * height);
  for (const { sprite, pixels } of axisLabels) {
    const size = unitsPerPixel * pixels;
    sprite.scale.set(size * 4, size, 1);
  }
  const toolbar = byId('scene-actions');
  const occupied = [{ x: width - toolbar.offsetWidth - 20, y: 8, w: toolbar.offsetWidth + 18, h: toolbar.offsetHeight + 10 }];
  const ordered = [...wellLabels].sort((a, b) => Number(b.index === selected) - Number(a.index === selected));
  const projected = new THREE.Vector3();
  const collides = (a, b) => a.x < b.x + b.w + 4 && a.x + a.w + 4 > b.x && a.y < b.y + b.h + 4 && a.y + a.h + 4 > b.y;
  for (const { label, leader, index, anchor } of ordered) {
    projected.copy(anchor).project(camera);
    const ax = (projected.x + 1) * width / 2;
    const ay = (1 - projected.y) * height / 2;
    const w = label.offsetWidth, h = label.offsetHeight;
    const x = THREE.MathUtils.clamp(ax - w / 2, 4, Math.max(4, width - w - 4));
    const outside = projected.z < -1 || projected.z > 1 || ax < -8 || ax > width + 8 || ay < -8 || ay > height + 8;
    const choices = [ay - h - 9, ay - 2 * h - 15, ay + 10, ay - 3 * h - 21, ay + h + 16];
    const y = outside ? undefined : choices.find(top => top >= 5 && top + h <= height - 49 && !occupied.some(other => collides({x, y: top, w, h}, other)));
    label.style.visibility = leader.style.visibility = y === undefined ? 'hidden' : 'visible';
    if (y === undefined) continue;
    occupied.push({ x, y, w, h });
    label.style.transform = `translate(${x}px, ${y}px)`;
    label.setAttribute('aria-pressed', String(index === selected));
    leader.classList.toggle('is-selected', index === selected);
    const dx = ax - (x + w / 2), dy = ay - (y < ay ? y + h : y);
    leader.style.width = `${Math.hypot(dx, dy)}px`;
    leader.style.transform = `translate(${x + w / 2}px, ${y < ay ? y + h : y}px) rotate(${Math.atan2(dy, dx)}rad)`;
  }
}

function textSprite(value, size, color = sceneColor('--ink')) {
  const canvas = document.createElement('canvas');
  canvas.width = 256;
  canvas.height = 64;
  const ctx = canvas.getContext('2d');
  ctx.font = '600 38px Segoe UI';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.strokeStyle = sceneColor('--background');
  ctx.lineWidth = 5;
  ctx.strokeText(value, 128, 34, 250);
  ctx.fillStyle = color;
  ctx.fillText(value, 128, 34, 250);
  const map = new THREE.CanvasTexture(canvas);
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map, depthTest: false }));
  sprite.renderOrder = 20;
  sprite.scale.set(size * 4, size, 1);
  return sprite;
}

function polyline(points, color, dash = 0, overlay = false) {
  if (points.length < 2) return;
  const options = { color, depthTest: !overlay, depthWrite: !overlay };
  const material = dash ? new THREE.LineDashedMaterial({ ...options, dashSize: dash, gapSize: dash * .65 }) : new THREE.LineBasicMaterial(options);
  const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(points), material);
  line.computeLineDistances();
  if (overlay) line.renderOrder = 11;
  geometry.add(line);
}

function addAxes(radius, endX, endCross) {
  const tick = radius * 2.8;
  const { xMin, low, high, crossMin } = bounds;
  const front = endCross + tick, left = xMin - tick;
  const p = (station, cross, z) => scenePoint(bounds, station, cross, z);
  const labels = [[p(endX + tick, front, low), 'X', sceneColor('--axis-x')], [p(left, crossMin - tick, low), 'Y', sceneColor('--axis-y')], [p(left, front, high + tick), 'Z', sceneColor('--axis-z')]];
  for (const [position, label, tint] of labels) {
    polyline([p(left, front, low), position], tint);
    const sprite = textSprite(label, 6.1 * radius, tint);
    sprite.position.copy(position);
    axisLabels.push({ sprite, pixels: 25 });
    geometry.add(sprite);
  }
  const fmt = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 0 });
  const hFormat = value => stationMode === 'metres' ? fmt.format(value) : `${fmt.format((value - xMin) / (bounds.xMax - xMin) * 100)}%`;
  for (const ratio of [.05, .5, .95]) {
    const at = THREE.MathUtils.lerp(xMin, endX, ratio);
    const z = THREE.MathUtils.lerp(low, high, ratio);
    const across = THREE.MathUtils.lerp(crossMin, endCross, ratio);
    const measures = [
      [p(at, front, low), p(at, front + tick * .7, low), hFormat(at)],
      [p(left, across, low), p(left - tick * .85, across, low), active.crossCoordinates ? fmt.format(across) : ''],
      [p(left, front, z), p(left - tick, front, z), fmt.format(z)],
    ];
    for (const [start, marker, value] of measures) {
      polyline([start, marker], sceneColor('--axis-tick'));
      if (!value) continue;
      const sprite = textSprite(value, 4.65 * radius);
      sprite.position.copy(marker);
      if (start.y === marker.y && start.z !== marker.z) sprite.position.y -= radius * 1.5;
      else sprite.position.x -= radius * 2.1;
      axisLabels.push({ sprite, pixels: 20 });
      geometry.add(sprite);
    }
  }
}

function addCutAxis(radius, clip) {
  const isLeftEdge = clip.cutSide < 0;
  const cross = (isLeftEdge ? bounds.crossMin : clip.endCross) + (isLeftEdge ? -1 : 1) * radius * 2.4;
  const p = elevation => scenePoint(bounds, clip.cutX, cross, elevation);
  polyline([p(bounds.low), p(bounds.high + radius)], sceneColor('--axis-z'));
  const label = textSprite('Z', 6 * radius, sceneColor('--axis-z'));
  label.position.copy(p(bounds.high + radius * 3));
  axisLabels.push({ sprite: label, pixels: 25 });
  geometry.add(label);
  const fmt = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 0 });
  for (const fraction of [.04, .50, .96]) {
    const height = THREE.MathUtils.lerp(bounds.low, bounds.high, fraction);
    const tickEnd = scenePoint(bounds, clip.cutX, cross + clip.cutSide * radius * .9, height);
    polyline([p(height), tickEnd], sceneColor('--axis-tick'));
    const tickLabel = textSprite(fmt.format(height), 5 * radius);
    tickLabel.position.copy(tickEnd);
    tickLabel.position.z += clip.cutSide * radius * 2.8;
    axisLabels.push({ sprite: tickLabel, pixels: 20 });
    geometry.add(tickLabel);
  }
}

function addWaterVolume(wells, clip, radius, point) {
  const { limitSpan, waterBody } = geologyOverlays;
  const byStation = new Map();
  for (const { station, mouth, water } of wells) {
    if (!Number.isFinite(water)) continue;
    const top = Math.max(bounds.low, Math.min(water, mouth));
    byStation.set(station, { station, top, bottom: Math.max(bounds.low, top - radius) });
  }
  const samples = [...byStation.values()].sort((a, b) => a.station - b.station);
  if (samples.length < 2) return;
  samples.unshift({ ...samples[0], station: bounds.xMin });
  samples.push({ ...samples.at(-1), station: bounds.xMax });
  const levels = [];
  for (let index = 1; index < samples.length; index += 1) {
    const span = limitSpan(samples.slice(index - 1, index + 1), clip.startX, clip.endX);
    if (!span) continue;
    if (!levels.length) levels.push(span[0]);
    levels.push(span[1]);
  }
  if (levels.length < 2) return;
  const offset = radius * .045;
  levels[0].station -= offset;
  levels.at(-1).station += offset;
  waterGroup.add(waterBody(THREE, levels, point, {
    back: bounds.crossMin - offset,
    front: clip.endCross + offset,
    scale: 17 / (bounds.xMax - bounds.xMin),
  }));
}

function addOreSpans(wells, chosen, clip, radius, point) {
  const { oreSpans, limitSpan, oreFace, oreVolume } = geologyOverlays;
  let plotted = false;
  for (const span of oreSpans(wells)) {
    const visibleSpan = limitSpan(span, clip.startX, clip.endX);
    if (!visibleSpan) continue;
    oreGroup.add(oreVolume(THREE, visibleSpan, bounds.crossMin, clip.endCross, point, oreColor));
    oreGroup.add(oreFace(THREE, visibleSpan, clip.endCross + radius * .12, point, oreColor));
    plotted = true;
  }
  if (clip.cutSide) {
    for (const interval of chosen.ore) {
      const span = [bounds.crossMin, clip.endCross].map(station => ({ ...interval, station }));
      const crossPoint = (cross, station, elevation) => point(station, cross, elevation);
      oreGroup.add(oreFace(THREE, span, clip.cutX + clip.cutSide * radius * .12, crossPoint, oreColor));
    }
  }
  return plotted;
}

function plot() {
  const chosen = active?.wells[selected];
  if (!renderer || !chosen?.plottable || view === 'scan') return;
  if (geometry) {
    scene.remove(geometry);
    const textures = new Set();
    geometry.traverse(item => { item.geometry?.dispose(); if (item.material?.map) textures.add(item.material.map); item.material?.dispose(); });
    for (const texture of textures) texture.dispose();
  }
  geometry = new THREE.Group();
  oreGroup = new THREE.Group();
  waterGroup = new THREE.Group();
  oreGroup.visible = showOre.checked;
  waterGroup.visible = showWater.checked;
  geometry.add(oreGroup, waterGroup);
  visibleMeshes = [];
  wellLabels = [];
  mouthMarkers = [];
  axisLabels = [];
  annotations.replaceChildren();
  labelsDirty = true;
  const wells = active.wells.filter(well => well.profile === chosen.profile && well.plottable);
  stationMode = active.placement.get(chosen.profile);
  active.crossCoordinates = wells.some(well => well.cross !== null);
  const canBuildBlock = wells.every(well => well.layers.length) && wells.some(well => well.layers.some(layer => layer.name));
  bounds = blockBounds(wells);
  const clip = viewBounds(bounds, view, chosen.station);
  const endCross = clip.endCross;
  cutSide = clip.cutSide;
  const wholeSpan = Math.max(30, bounds.xMax - bounds.xMin, bounds.high - bounds.low);
  const axisRadius = Math.max(.45, wholeSpan / 170);
  const radius = Math.max(.55, wholeSpan / 128);
  distance = Math.max(30, bounds.xMax - bounds.xMin, endCross - bounds.crossMin, bounds.high - bounds.low);
  cameraFocus = scenePoint(bounds, bounds.midX, (bounds.crossMin + endCross) / 2, (bounds.low + bounds.high) / 2);
  const padding = axisRadius * 5.2;
  fitPoints = [bounds.xMin - padding, bounds.xMax + padding].flatMap(station =>
    [bounds.crossMin - padding, endCross + padding].flatMap(cross =>
      [bounds.low - radius * 2, bounds.high + radius * 4].map(elevation => scenePoint(bounds, station, cross, elevation))));
  const grid = new THREE.GridHelper(distance * 1.32, 12, sceneColor('--scene-grid-center'), sceneColor('--scene-grid'));
  grid.position.copy(cameraFocus);
  grid.position.y = bounds.low - bounds.midZ - radius * 3.2;
  geometry.add(grid);
  if (canBuildBlock) geometry.add(buildBlock(wells, bounds, active.palette, active.classes, view, wells.indexOf(chosen)));
  if (view === 'slice') addCutAxis(axisRadius, clip);
  else addAxes(axisRadius, bounds.xMax, endCross);
  const point = (station, cross, elevation) => scenePoint(bounds, station, cross, elevation);
  addWaterVolume(wells, clip, radius, point);
  const interpolatedOre = addOreSpans(wells, chosen, clip, radius, point);
  const xrayBlock = view === 'block' && xray.checked;
  const overlay = view !== 'block' || xrayBlock;
  for (const well of wells) {
    const wi = active.wells.indexOf(well);
    if (view === 'slice' && wi !== selected) continue;
    const across = view === 'profile' ? endCross + radius * .15 : well.cross ?? bounds.midCross;
    const station = view === 'slice' ? clip.cutX + clip.cutSide * radius * .45 : well.station;
    const at = elevation => scenePoint(bounds, station, across, elevation);
    const observedBottom = well.layers.at(-1)?.bottom;
    if (overlay && observedBottom !== undefined) {
      const backing = new THREE.Mesh(new THREE.CylinderGeometry(radius * 1.52, radius * 1.52, well.mouth - observedBottom, 12),
        new THREE.MeshBasicMaterial({ color: '#061a26', depthTest: false, depthWrite: false }));
      backing.position.copy(at((well.mouth + observedBottom) / 2));
      backing.renderOrder = 8;
      geometry.add(backing);
    }
    let cap = well.mouth;
    well.layers.forEach((layer, li) => {
      const shade = active.palette.get(layer.key) ?? unknownRock;
      const material = new THREE.MeshBasicMaterial({ color: shade, depthTest: !overlay, depthWrite: !overlay });
      const mesh = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, cap - layer.bottom, 12), material);
      mesh.position.copy(at((cap + layer.bottom) / 2));
      mesh.renderOrder = overlay ? 10 : 0;
      mesh.userData = { well: wi, layer: li, shade, xrayBlock, overlay };
      visibleMeshes.push(mesh);
      geometry.add(mesh);
      if (li < well.layers.length - 1) {
        const boundary = new THREE.Mesh(new THREE.CylinderGeometry(radius * 1.32, radius * 1.32, Math.min(radius * .075, (cap - layer.bottom) * .14), 12),
          new THREE.MeshBasicMaterial({ color: '#173443', depthTest: !overlay, depthWrite: !overlay }));
        boundary.position.copy(at(layer.bottom));
        boundary.renderOrder = overlay ? 12 : 0;
        geometry.add(boundary);
      }
      cap = layer.bottom;
    });
    if (cap > well.bottom) polyline([at(cap), at(well.bottom)], '#c5d5e0', radius, overlay);
    const mouth = new THREE.Mesh(new THREE.ConeGeometry(radius * 1.42, radius * 1.95, 3), new THREE.MeshBasicMaterial({ color: '#f2fbff', depthTest: false, depthWrite: false }));
    mouth.position.copy(at(well.mouth + radius * .88));
    mouth.rotation.y = Math.PI / 6;
    mouth.renderOrder = 16;
    mouthMarkers.push({ index: wi, mouth });
    geometry.add(mouth);
    addWellLabel(well, wi, at(well.mouth + radius * 1.88));
    for (const interval of well.ore) {
      const observed = new THREE.Mesh(
        new THREE.CylinderGeometry(radius * 1.8, radius * 1.8, interval.top - interval.bottom, 14),
        new THREE.MeshBasicMaterial({ color: '#ff9d81', depthTest: !overlay, depthWrite: !overlay }),
      );
      observed.position.copy(at((interval.top + interval.bottom) / 2));
      observed.renderOrder = 14;
      oreGroup.add(observed);
    }
    if (well.water !== null) {
      const coordinate = at(well.water);
      coordinate.z += radius * 1.66;
      const material = new THREE.MeshBasicMaterial({ color: '#39c1ff', depthTest: !overlay, depthWrite: !overlay });
      const head = new THREE.Mesh(new THREE.ConeGeometry(radius * .65, radius * 1.24, 3), material);
      const markerStem = new THREE.Mesh(new THREE.CylinderGeometry(radius * .17, radius * .17, radius * .85, 8), material);
      head.rotation.z = Math.PI;
      head.position.copy(coordinate).add(new THREE.Vector3(0, radius * .62, 0));
      markerStem.position.copy(coordinate).add(new THREE.Vector3(0, radius * 1.62, 0));
      head.renderOrder = markerStem.renderOrder = 14;
      waterGroup.add(head, markerStem);
    }
  }
  scene.add(geometry);
  resize();
  highlightWell();
  const notes = [];
  if (canBuildBlock) notes.push('Границы слоёв между скважинами интерполированы и показаны пунктиром.');
  else notes.push('Слои между скважинами не построены. Нужны данные о подошвах и литологии.');
  if (wells.some(well => well.reportedBottom === null && well.depth === null)) notes.push('Часть стволов показана до последней известной подошвы.');
  if (stationMode === 'scan') notes.push('X — относительное положение устьев на скане.');
  if (stationMode === 'order') notes.push('X — порядок скважин в результатах. Расстояния условные.');
  if (interpolatedOre) notes.push('Красные рудные зоны между скважинами построены линейной интерполяцией.');
  notes.push('Ширина блока условная.');
  byId('model-note').textContent = notes.join(' ');
  byId('model-note').hidden = false;
  renderLegend(wells, canBuildBlock);
}

function highlightWell(layerIndex = null) {
  for (const mesh of visibleMeshes) {
    const chosen = mesh.userData.well === selected;
    const layerChosen = chosen && mesh.userData.layer === layerIndex;
    const xrayColor = layerChosen ? '#ffd37e' : chosen ? '#a9f6e8' : '#f3fbff';
    mesh.material.color.set(mesh.userData.xrayBlock ? xrayColor : mesh.userData.shade);
    mesh.scale.setScalar(1);
    mesh.scale.x = mesh.scale.z = layerChosen ? 1.38 : chosen ? 1.16 : 1;
    mesh.renderOrder = mesh.userData.overlay ? (layerChosen ? 13 : chosen ? 11 : 10) : 0;
  }
  for (const { index, mouth } of mouthMarkers) mouth.material.color.set(index === selected ? '#a9f6e8' : '#f2fbff');
  labelsDirty = true;
}

function updateScanMarker() {
  const marker = byId('scan-marker');
  const image = byId('scan-image');
  const well = active?.wells[selected];
  if (scanView.hidden || !well?.scan || !image.naturalWidth) { marker.hidden = true; return; }
  const scale = Math.min(image.clientWidth / image.naturalWidth, image.clientHeight / image.naturalHeight);
  marker.style.left = `${(image.clientWidth - image.naturalWidth * scale) / 2 + well.scan.x * image.naturalWidth * scale}px`;
  marker.style.top = `${(image.clientHeight - image.naturalHeight * scale) / 2 + well.scan.y * image.naturalHeight * scale}px`;
  marker.dataset.well = well.id;
  marker.hidden = false;
}

function selectWell(index, layerIndex = null) {
  const well = active?.wells[index];
  if (!well) return;
  const previous = active.wells[selected];
  const needsPlot = !previous?.plottable || previous.profile !== well.profile || (index !== selected && view === 'slice');
  selected = index;
  wellSelect.value = String(index);
  setView(needsPlot);
  byId('well-heading').textContent = `Скважина ${well.id}`;
  byId('previous-well').disabled = index === 0;
  byId('next-well').disabled = index === active.wells.length - 1;
  const layerSelect = byId('layer');
  layerSelect.replaceChildren(new Option('Все слои', ''), ...well.displayLayers.map((layer, i) => new Option(`${i + 1}. ${layer.name ?? 'Порода неизвестна'}`, i)));
  layerSelect.value = layerIndex === null ? '' : String(layerIndex);
  layerSelect.disabled = !well.displayLayers.length;
  const fields = [
    ['Устье', metres(well.mouth)], ['Уровень воды', metres(well.water)], ['Забой', metres(well.reportedBottom)],
    ['Глубина', metres(well.depth)], ['Интервалы слоёв', well.displayLayers.length],
  ];
  byId('well-details').replaceChildren(...fields.map(([name, value]) => {
    const block = document.createElement('div');
    block.className = 'detail-field';
    const label = document.createElement('dt');
    label.textContent = name;
    const amount = document.createElement('dd');
    amount.textContent = value;
    block.append(label, amount);
    return block;
  }));
  const layer = well.displayLayers[layerIndex];
  layerDetail.hidden = !layer;
  if (layer) {
    const cap = layerIndex ? well.displayLayers[layerIndex - 1].bottom : well.mouth;
    layerDetail.textContent = `${layer.name ?? 'Порода неизвестна'} · ${metres(cap)} — ${metres(layer.bottom)}`;
  }
  highlightWell(layerIndex);
  updateScanMarker();
}

function renderLegend(wells, canBuildBlock) {
  const rockKeys = new Set(wells.flatMap(well => well.layers.filter(layer => layer.name).map(layer => layer.key)));
  const entries = [...rockKeys].map(key => {
    const rock = active.classes.get(key);
    return { label: rock.label, color: active.palette.get(key), reference: rock.legend_ref };
  });
  if (wells.some(well => well.water !== null)) entries.push({ label: 'Уровень воды', color: '#67daff', water: true });
  if (wells.some(well => well.ore.length)) entries.push({ label: 'Урановые интервалы', color: oreColor });
  if (canBuildBlock || wells.some(well => well.layers.some(layer => !layer.name))) {
    entries.push({ label: 'Порода неизвестна', color: unknownRock });
  }
  byId('legend').replaceChildren(...entries.map(({ label, color, reference, water }) => {
    const item = document.createElement('li');
    item.className = 'legend-item';
    const swatch = document.createElement(reference ? 'canvas' : 'span');
    swatch.className = reference ? 'swatch rock-swatch' : water ? 'swatch water-swatch' : 'swatch';
    swatch.setAttribute('aria-hidden', 'true');
    if (reference) {
      swatch.width = 48;
      swatch.height = 30;
      paintRockTile(swatch, label, color);
      item.title = reference;
    } else swatch.style.backgroundColor = color;
    item.append(swatch, document.createTextNode(label));
    return item;
  }));
  byId('legend').hidden = !entries.length;
  byId('legend-empty').hidden = !!entries.length;
}

function showDataset(result, endpoint) {
  const data = result.draft ? sectionViewData(result.draft) : { wells: [], classes: new Map(), placement: new Map() };
  const { wells, classes } = data;
  const palette = new Map([...classes].map(([key, { label }]) => [key, rockColor(label)]));
  active = { ...data, palette };
  selected = Math.max(0, wells.findIndex(well => well.plottable));
  preferredView = 'block';
  byId('scan-marker').hidden = true;
  const photoUrl = `${endpoint}/original-image`;
  byId('scan-image').dataset.source = photoUrl;
  byId('scan-image').dataset.preview = `${endpoint}/image`;
  byId('scan-source').href = photoUrl;
  photoButton.dataset.sectionPhoto = photoUrl;
  photoButton.dataset.photoPreview = `${endpoint}/image`;
  photoButton.disabled = false;
  const filename = geosurfFilename(result.draft?.source?.filename ?? 'Геологический разрез');
  byId('scene-name').textContent = filename.replace(/\.[^.]+$/, '');
  document.title = `GeoSurf 3D · ${filename}`;
  const layerCount = wells.reduce((count, well) => count + well.displayLayers.length, 0);
  const counts = wells.length ? `Скважин: ${wells.length} · Интервалов слоёв: ${layerCount}` : 'Данные о скважинах отсутствуют';
  byId('status').textContent = result.recognition === 'polza' ? `Предварительные данные · ${counts}` : counts;
  wellSelect.replaceChildren(...wells.map((well, index) => new Option(`${well.id} · ${well.profileName}`, index)));
  const notes = [...new Set((result.warnings ?? result.validation?.warnings ?? []).map(warning => warning.message).filter(Boolean))];
  if (result.status === 'needs_input' && !notes.length) notes.push('Часть данных требует проверки.');
  byId('warning-list').replaceChildren(...notes.map(message => {
    const item = document.createElement('li');
    item.textContent = GeoSurfJobs.displayMessage(message);
    return item;
  }));
  byId('warnings').hidden = !notes.length;
  byId('empty-view').hidden = true;
  byId('scene-tabs').hidden = false;
  inspectorToggle.closest('.inspector-dock').hidden = false;
  byId('well-tab').disabled = !wells.length;
  byId('legend-empty').hidden = false;
  setView();
  if (wells.length) selectWell(selected);
}

function showProgress(message, percent) {
  byId('job-status').hidden = false;
  if (byId('job-message').textContent !== message) byId('job-message').textContent = message;
  const progress = byId('job-progress');
  if (Number.isFinite(percent)) progress.value = percent;
  else progress.removeAttribute('value');
}

function publishModelPreview(id) {
  if (!renderer || view === 'scan') return;
  const source = renderer.domElement;
  if (!source.width || !source.height) return;
  const preview = document.createElement('canvas');
  const scale = Math.min(1, 960 / source.width, 720 / source.height);
  preview.width = Math.max(1, Math.round(source.width * scale));
  preview.height = Math.max(1, Math.round(source.height * scale));
  renderer.render(scene, camera);
  preview.getContext('2d').drawImage(source, 0, 0, preview.width, preview.height);
  try {
    sessionStorage.setItem('geosurf-model-preview', JSON.stringify({ id, image: preview.toDataURL('image/jpeg', 0.8) }));
  } catch { /* Просмотр модели работает и без сохранения миниатюры. */ }
  if (!globalThis.BroadcastChannel) return;
  preview.toBlob(blob => {
    if (!blob) return;
    const channel = new BroadcastChannel(`geosurf-preview-${id}`);
    channel.postMessage(blob);
    channel.close();
  }, 'image/jpeg', 0.9);
}

async function openJob() {
  const params = new URLSearchParams(location.search);
  const id = params.get('job');
  try {
    const endpoint = GeoSurfJobs.endpoint(id);
    showProgress('Запрашиваем данные разреза…');
    const result = await GeoSurfJobs.result(id, { onProgress: showProgress });
    showDataset(result, endpoint);
    if (params.get('preview') === '1') publishModelPreview(id);
  } catch (failure) {
    displayError(failure instanceof Error ? failure.message : 'Не удалось загрузить модель.');
  } finally {
    byId('job-status').hidden = true;
  }
}

for (const tab of inspectorTabs) {
  tab.addEventListener('click', () => showInspectorTab(tab));
  tab.addEventListener('keydown', event => {
    const step = event.key === 'ArrowLeft' ? -1 : event.key === 'ArrowRight' ? 1 : 0;
    if (!step) return;
    event.preventDefault();
    const enabled = inspectorTabs.filter(button => !button.disabled);
    const next = (enabled.indexOf(tab) + step + enabled.length) % enabled.length;
    showInspectorTab(enabled[next], true);
  });
}
for (const button of tabs) button.addEventListener('click', () => { preferredView = button.dataset.view; setView(); });
byId('zoom-in').addEventListener('click', () => zoomScene(1.18));
byId('zoom-out').addEventListener('click', () => zoomScene(1 / 1.18));
xray.addEventListener('change', () => { plot(); highlightWell(byId('layer').value === '' ? null : Number(byId('layer').value)); });
showWater.addEventListener('change', () => { if (waterGroup) waterGroup.visible = showWater.checked; });
showOre.addEventListener('change', () => { if (oreGroup) oreGroup.visible = showOre.checked; });
wellSelect.addEventListener('change', () => selectWell(Number(wellSelect.value)));
byId('previous-well').addEventListener('click', () => selectWell(selected - 1));
byId('next-well').addEventListener('click', () => selectWell(selected + 1));
byId('layer').addEventListener('change', event => selectWell(selected, event.target.value === '' ? null : Number(event.target.value)));
byId('scan-image').addEventListener('load', updateScanMarker);
byId('scan-image').addEventListener('error', event => {
  const image = event.currentTarget;
  if (image.getAttribute('src') !== image.dataset.preview) image.src = image.dataset.preview;
});
new ResizeObserver(updateScanMarker).observe(scanView);
initializeScene();
document.addEventListener('geosurf-theme-changed', () => {
  if (!scene) return;
  scene.background.set(sceneColor('--background'));
  if (!modelView.hidden) {
    plot();
    const layer = byId('layer').value;
    highlightWell(layer === '' ? null : Number(layer));
  }
});
void openJob();
