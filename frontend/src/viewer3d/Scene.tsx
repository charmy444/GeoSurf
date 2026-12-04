import { useEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import type { Field, Profile, Result, Well } from '../api';

const COLORS = ['#d4a84e', '#e7cf82', '#84a4a2', '#617b95', '#c4a49f', '#968aa1', '#a8ad75', '#ba8b5e'];
const UNKNOWN_COLOR = '#c9d0ce';
const WATER_COLOR = '#007abf';
const NUMBER = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 6 });
type ModelWell = Well & {
  station_m?: Field<number>;
  groundwater_elevation_m?: Field<number>;
  ore_intervals?: { interval_id: string; top_depth_m: Field<number>; bottom_depth_m: Field<number>; grade: Field<string> }[];
};
type Props = { result: Result; wellId?: string; intervalId?: string; onSelect: (profile: string, well: string, interval?: string) => void };
type DisplayWell = { well: ModelWell; x: number; mouth: number; bottom: number; water: number | null };
const reliable = (field?: Field<number>): number | null => field && ['recognized', 'confirmed'].includes(field.status) && typeof field.value === 'number' && Number.isFinite(field.value) ? field.value : null;

function displayWells(profile: Profile) {
  const valid = profile.wells.map(w => w as ModelWell).filter(w => reliable(w.mouth_elevation_m) !== null && reliable(w.total_depth_m) !== null && reliable(w.total_depth_m)! > 0);
  const metric = valid.length > 0 && valid.every(w => reliable(w.station_m) !== null);
  return { metric, wells: valid.map((well, index): DisplayWell => {
    const mouth = reliable(well.mouth_elevation_m)!;
    const bottom = mouth - reliable(well.total_depth_m)!;
    const waterValue = reliable(well.groundwater_elevation_m);
    return { well, x: metric ? reliable(well.station_m)! : index + 1, mouth, bottom, water: waterValue !== null && waterValue <= mouth && waterValue >= bottom ? waterValue : null };
  }) };
}
function niceStep(span: number): number {
  const raw = Math.max(span, 1e-9) / 4;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const scaled = raw / magnitude;
  return (scaled <= 1 ? 1 : scaled <= 2 ? 2 : scaled <= 5 ? 5 : 10) * magnitude;
}
function ticks(min: number, max: number, step: number): number[] {
  const values: number[] = [];
  for (let i = Math.ceil(min / step); i <= Math.floor(max / step) && values.length < 20; i++) values.push(i * step);
  return values;
}
function hasInvalidLayers(well: DisplayWell): boolean {
  let previous = well.mouth;
  for (const layer of well.well.layers) {
    const bottom = reliable(layer.bottom_elevation_m);
    if (bottom === null || bottom >= previous || bottom < well.bottom) return true;
    previous = bottom;
  }
  return previous > well.bottom;
}

export default function Scene({ result, wellId, intervalId, onSelect }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const cameraState = useRef<{ profile: string; position: THREE.Vector3; target: THREE.Vector3; zoom: number } | null>(null);
  const initialProfile = result.draft.profiles.find(p => p.wells.some(w => w.well_id === wellId))?.profile_id || result.draft.profiles[0]?.profile_id || '';
  const [profileId, setProfileId] = useState(initialProfile);
  const [unavailable, setUnavailable] = useState(false);
  useEffect(() => {
    const selected = result.draft.profiles.find(p => p.wells.some(w => w.well_id === wellId));
    if (selected) setProfileId(selected.profile_id);
    else setProfileId(current => result.draft.profiles.some(p => p.profile_id === current) ? current : result.draft.profiles[0]?.profile_id || '');
  }, [result, wellId]);
  const profile = result.draft.profiles.find(p => p.profile_id === profileId);
  const model = useMemo(() => profile ? displayWells(profile) : { metric: false, wells: [] }, [profile]);
  const classes = result.draft.classes;
  const colors = useMemo(() => new Map(classes.map((item, index) => [item.lithology_class_id, COLORS[index % COLORS.length]])), [classes]);
  const usedClasses = classes.filter(item => model.wells.some(({ well }) => well.layers.some(l => l.lithology_class_id.value === item.lithology_class_id && ['recognized', 'confirmed'].includes(l.lithology_class_id.status))));
  const unknownClass = model.wells.some(({ well }) => well.layers.some(l => !l.lithology_class_id.value || !colors.has(l.lithology_class_id.value) || !['recognized', 'confirmed'].includes(l.lithology_class_id.status)));
  const incomplete = model.wells.some(hasInvalidLayers) || (profile?.wells.length || 0) > model.wells.length;

  useEffect(() => {
    const element = host.current;
    if (!element || !profile || !model.wells.length) return;
    let renderer: THREE.WebGLRenderer;
    try { renderer = new THREE.WebGLRenderer({ antialias: true }); setUnavailable(false); } catch { setUnavailable(true); return; }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setClearColor(0xf1f5f7);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    element.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const xValues = model.wells.map(w => w.x);
    const xMin = Math.min(...xValues), xMax = Math.max(...xValues);
    const yMin = Math.min(...model.wells.map(w => w.bottom)), yMax = Math.max(...model.wells.map(w => w.mouth));
    const ySpan = Math.max(yMax - yMin, 1);
    // Normalise horizontal spacing for an ordinal axis; real stations remain proportional.
    const xScale = model.metric ? 1 : Math.max(ySpan * .7, 10);
    const minX = xMin * xScale, maxX = xMax * xScale;
    const plotWidth = Math.max(maxX - minX, ySpan * .6);
    const yStep = niceStep(ySpan);
    const gridMinY = Math.floor(yMin / yStep) * yStep;
    const gridMaxY = Math.ceil(yMax / yStep) * yStep;
    const baseLeft = maxX === minX ? minX - plotWidth / 2 : minX;
    const baseRight = maxX === minX ? maxX + plotWidth / 2 : maxX;
    const left = baseLeft - plotWidth * .12, right = baseRight + plotWidth * .12;
    const sceneWidth = right - left, sceneHeight = gridMaxY - gridMinY;
    const center = new THREE.Vector3((left + right) / 2, (gridMinY + gridMaxY) / 2, 0);
    const aspect = (element.clientWidth || 600) / (element.clientHeight || 420);
    const viewSize = Math.max(sceneHeight * 1.35, sceneWidth * 1.4 / aspect, 15);
    const camera = new THREE.OrthographicCamera(-viewSize, viewSize, viewSize / 2, -viewSize / 2, .01, viewSize * 100);
    camera.position.copy(center).add(new THREE.Vector3(viewSize * .12, viewSize * .08, viewSize * 2));
    camera.lookAt(center);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true; controls.target.copy(center);
    if (cameraState.current?.profile === profileId) {
      camera.position.copy(cameraState.current.position); controls.target.copy(cameraState.current.target); camera.zoom = cameraState.current.zoom;
    }
    controls.update();
    const geometries: THREE.BufferGeometry[] = [];
    const materials: THREE.Material[] = [];
    const textures: THREE.Texture[] = [];
    const clickable: THREE.Object3D[] = [];
    const addLine = (points: THREE.Vector3[], color: string, dashed = false) => {
      const geometry = new THREE.BufferGeometry().setFromPoints(points);
      const material = dashed ? new THREE.LineDashedMaterial({ color, dashSize: ySpan * .025, gapSize: ySpan * .015 }) : new THREE.LineBasicMaterial({ color });
      const line = new THREE.Line(geometry, material); if (dashed) line.computeLineDistances();
      scene.add(line); geometries.push(geometry); materials.push(material);
    };
    const addText = (text: string, position: THREE.Vector3, color = '#3e5a6c', align = 'center') => {
      const canvas = document.createElement('canvas'); canvas.width = 512; canvas.height = 96;
      const ctx = canvas.getContext('2d'); if (!ctx) return;
      ctx.font = '600 48px system-ui'; ctx.fillStyle = color; ctx.textAlign = align as CanvasTextAlign; ctx.textBaseline = 'middle';
      ctx.fillText(text, align === 'right' ? 500 : align === 'left' ? 12 : 256, 48, 490);
      const texture = new THREE.CanvasTexture(canvas); texture.colorSpace = THREE.SRGBColorSpace; textures.push(texture);
      const material = new THREE.SpriteMaterial({ map: texture, transparent: true, depthTest: false }); materials.push(material);
      const sprite = new THREE.Sprite(material); const labelHeight = Math.max(ySpan * .11, 1.4); sprite.scale.set(labelHeight * 5.33, labelHeight, 1); sprite.position.copy(position); if (align === 'right') sprite.position.x -= labelHeight * 2.66; if (align === 'left') sprite.position.x += labelHeight * 2.66; sprite.renderOrder = 10; scene.add(sprite);
    };
    // Horizontal lines and labels use absolute elevations, shared only within this profile.
    ticks(gridMinY, gridMaxY, yStep).forEach(y => { addLine([new THREE.Vector3(left, y, 0), new THREE.Vector3(right, y, 0)], '#cfdee5'); addText(NUMBER.format(y), new THREE.Vector3(left - plotWidth * .04, y, 0), '#587384', 'right'); });
    addLine([new THREE.Vector3(left, gridMinY, 0), new THREE.Vector3(left, gridMaxY, 0)], '#91aebc');
    addLine([new THREE.Vector3(left, gridMinY, 0), new THREE.Vector3(right, gridMinY, 0)], '#91aebc');
    const xTicks = model.metric ? (xMin === xMax ? [xMin] : ticks(xMin, xMax, niceStep(xMax - xMin))) : model.wells.map(w => w.x);
    xTicks.forEach(x => { const xpos = x * xScale; addLine([new THREE.Vector3(xpos, gridMinY, 0), new THREE.Vector3(xpos, gridMinY - ySpan * .025, 0)], '#91aebc'); addText(NUMBER.format(x), new THREE.Vector3(xpos, gridMinY - ySpan * .1, 0)); });
    const barWidth = Math.max(Math.min(plotWidth * .05, ySpan * .16), ySpan * .025);
    const box = (x: number, top: number, bottom: number, color: string, id: { well: string; interval?: string }, z = 0, width = barWidth) => {
      if (!(top > bottom)) return;
      const geometry = new THREE.BoxGeometry(width, top - bottom, barWidth * .6);
      const material = new THREE.MeshBasicMaterial({ color });
      const mesh = new THREE.Mesh(geometry, material); mesh.position.set(x, (top + bottom) / 2, z);
      mesh.userData = { profile: profile.profile_id, ...id }; scene.add(mesh); geometries.push(geometry); materials.push(material); clickable.push(mesh);
    };
    const surface: THREE.Vector3[] = [];
    const waterRuns: THREE.Vector3[][] = []; let waterRun: THREE.Vector3[] = [];
    [...model.wells].sort((a, b) => a.x - b.x).forEach(({ well, x, mouth, bottom, water }) => {
      const px = x * xScale;
      surface.push(new THREE.Vector3(px, mouth, -barWidth));
      if (water !== null) waterRun.push(new THREE.Vector3(px, water, barWidth));
      else { if (waterRun.length > 1) waterRuns.push(waterRun); waterRun = []; }
      box(px, mouth, bottom, UNKNOWN_COLOR, { well: well.well_id });
      let layerTop = mouth;
      for (const layer of well.layers) {
        const layerBottom = reliable(layer.bottom_elevation_m);
        if (layerBottom === null || layerBottom >= layerTop || layerBottom < bottom) break;
        const cls = layer.lithology_class_id;
        const known = cls.value && ['recognized', 'confirmed'].includes(cls.status) ? colors.get(cls.value) : undefined;
        box(px, layerTop, layerBottom, known || UNKNOWN_COLOR, { well: well.well_id }, barWidth * .35);
        addLine([new THREE.Vector3(px - barWidth / 2, layerBottom, barWidth * .68), new THREE.Vector3(px + barWidth / 2, layerBottom, barWidth * .68)], '#607b85');
        layerTop = layerBottom;
      }
      // Ore overlays are narrow so that lithology remains visible.
      (well.ore_intervals || []).forEach(interval => {
        const topDepth = reliable(interval.top_depth_m), bottomDepth = reliable(interval.bottom_depth_m);
        if (topDepth === null || bottomDepth === null || topDepth < 0 || bottomDepth <= topDepth || mouth - bottomDepth < bottom) return;
        const grade = ['recognized', 'confirmed'].includes(interval.grade.status) ? interval.grade.value : null;
        const color = interval.interval_id === intervalId ? '#1b5b95' : grade === 'gte_0_01' ? '#b95835' : grade === 'below_0_01' ? '#b78931' : '#68777b';
        box(px + barWidth * .36, mouth - topDepth, mouth - bottomDepth, color, { well: well.well_id, interval: interval.interval_id }, barWidth * .8, barWidth * .22);
      });
      if (water !== null) {
        const rimGeometry = new THREE.SphereGeometry(barWidth * .57, 16, 12); const rimMaterial = new THREE.MeshBasicMaterial({ color: '#ffffff' }); const rim = new THREE.Mesh(rimGeometry, rimMaterial); rim.position.set(px, water, barWidth * .9); scene.add(rim); geometries.push(rimGeometry); materials.push(rimMaterial);
        const geometry = new THREE.SphereGeometry(barWidth * .42, 16, 12); const material = new THREE.MeshBasicMaterial({ color: WATER_COLOR });
        const mark = new THREE.Mesh(geometry, material); mark.position.set(px, water, barWidth * 1.35); mark.userData = { profile: profile.profile_id, well: well.well_id }; scene.add(mark); geometries.push(geometry); materials.push(material); clickable.push(mark);
      }
      if (well.well_id === wellId) {
        const outlineBox = new THREE.BoxGeometry(barWidth * 1.35, mouth - bottom, barWidth); const geometry = new THREE.EdgesGeometry(outlineBox); outlineBox.dispose();
        const material = new THREE.LineBasicMaterial({ color: '#bd6b1c' }); const outline = new THREE.LineSegments(geometry, material);
        outline.position.set(px, (mouth + bottom) / 2, barWidth * .3); scene.add(outline); geometries.push(geometry); materials.push(material);
      }
      addText(well.number.value || well.well_id, new THREE.Vector3(px, mouth + ySpan * .1, 0), '#174462');
    });
    if (waterRun.length > 1) waterRuns.push(waterRun);
    if (surface.length > 1) addLine(surface, '#809b91', true);
    waterRuns.forEach(run => addLine(run, WATER_COLOR, true));
    const raycaster = new THREE.Raycaster(), mouse = new THREE.Vector2();
    const click = (event: MouseEvent) => { const r = renderer.domElement.getBoundingClientRect(); mouse.set((event.clientX - r.left) / r.width * 2 - 1, -((event.clientY - r.top) / r.height) * 2 + 1); raycaster.setFromCamera(mouse, camera); const hit = raycaster.intersectObjects(clickable)[0]?.object; if (hit) onSelect(hit.userData.profile, hit.userData.well, hit.userData.interval); };
    renderer.domElement.addEventListener('click', click);
    const resize = () => { const width = element.clientWidth || 600, height = element.clientHeight || 420, aspect = width / height; const resizedView = Math.max(sceneHeight * 1.35, sceneWidth * 1.4 / aspect, 15); camera.left = -resizedView * aspect / 2; camera.right = resizedView * aspect / 2; camera.top = resizedView / 2; camera.bottom = -resizedView / 2; camera.updateProjectionMatrix(); renderer.setSize(width, height); };
    const observer = new ResizeObserver(resize); observer.observe(element); resize();
    let frame = 0; const draw = () => { controls.update(); renderer.render(scene, camera); frame = requestAnimationFrame(draw); }; draw();
    return () => { cameraState.current = { profile: profileId, position: camera.position.clone(), target: controls.target.clone(), zoom: camera.zoom }; cancelAnimationFrame(frame); observer.disconnect(); renderer.domElement.removeEventListener('click', click); controls.dispose(); geometries.forEach(g => g.dispose()); materials.forEach(m => m.dispose()); textures.forEach(t => t.dispose()); renderer.dispose(); renderer.domElement.remove(); };
  }, [profile, profileId, model, colors, wellId, intervalId, onSelect]);

  return <section aria-label="3D модель" className="model-section">
    <div className="model-heading"><div><span className="eyebrow">04 / ПРОСТРАНСТВЕННЫЙ ВИД</span><h2>3D-модель скважин</h2><p className="muted">Вращение — перетаскивание, масштаб — колесо. Выберите скважину в модели или таблице.</p></div>
      <label>Профиль <select aria-label="Профиль модели" value={profileId} onChange={event => setProfileId(event.target.value)}>{result.draft.profiles.map(p => <option value={p.profile_id} key={p.profile_id}>{p.name.value || p.profile_id}</option>)}</select></label></div>
    {!model.metric && model.wells.length > 0 && <p className="model-note">Расстояния известны не для всех скважин: по горизонтали показан условный порядок, не метры.</p>}
    {incomplete && <p className="model-note">Часть скважин или слоёв не показана полностью: не хватает подтверждённых отметок либо нарушен порядок подошв. Серым обозначены неизвестные участки.</p>}
    {model.wells.length === 0 && <p>Недостаточно данных для модели: нужны подтверждённые отметка устья и глубина хотя бы одной скважины. Редактор остаётся доступен.</p>}
    {unavailable && <p>3D недоступна в этом браузере. Данные можно проверить в таблице и на разрезе.</p>}
    {model.wells.length > 0 && <><div className="model-plot"><span className="axis-y">Отметка, м</span><div className="scene" ref={host} aria-label="Интерактивная 3D-сцена" /><span className="axis-x">{model.metric ? 'Расстояние вдоль профиля, м' : 'Порядок скважин'}</span></div>
      <div className="model-legend" aria-label="Условные обозначения">{usedClasses.map(item => <span key={item.lithology_class_id}><i style={{ backgroundColor: colors.get(item.lithology_class_id) }} />{item.label}</span>)}{(unknownClass || incomplete) && <span><i style={{ backgroundColor: UNKNOWN_COLOR }} />Неизвестный или непроверенный слой</span>}{model.wells.some(w => w.water !== null) && <span><i className="water-key" />Уровень воды</span>}<span><i className="ore-key" />Рудный интервал</span></div>
      <p className="muted">Цвета пород условные. Пунктирные линии между скважинами показывают предполагаемую связь; участки без подтверждённых данных не достраиваются. Интервалы руды показаны узкой полосой справа от слоя.</p>
      <details className="model-data"><summary>Данные модели в таблице</summary><div className="table-wrap"><table><thead><tr><th>Скважина</th><th>{model.metric ? 'Расстояние, м' : 'Порядок'}</th><th>Устье, м</th><th>Забой, м</th><th>Уровень воды, м</th><th>Слои</th></tr></thead><tbody>{model.wells.map(({ well, x, mouth, bottom, water }) => <tr key={well.well_id}><td><button className="link" onClick={() => onSelect(profileId, well.well_id)}>{well.number.value || well.well_id}</button></td><td>{NUMBER.format(x)}</td><td>{NUMBER.format(mouth)}</td><td>{NUMBER.format(bottom)}</td><td>{water === null ? 'Нет данных' : NUMBER.format(water)}</td><td>{well.layers.map(layer => { const id = layer.lithology_class_id.value; const cls = classes.find(c => c.lithology_class_id === id); const reliableClass = ['recognized', 'confirmed'].includes(layer.lithology_class_id.status); const end = reliable(layer.bottom_elevation_m); return `${reliableClass ? cls?.label || 'Неизвестная порода' : 'Неизвестная порода'}: ${end === null ? 'подошва не подтверждена' : NUMBER.format(end) + ' м'}`; }).join('; ') || 'Нет данных'}</td></tr>)}</tbody></table></div></details></>}
  </section>;
}
