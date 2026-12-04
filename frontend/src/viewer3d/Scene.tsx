import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import type { Field, Result } from '../api';

type ModelWell = Result['draft']['profiles'][number]['wells'][number] & { station_m: Field<number>; plan_offset_m: Field<number>; ore_intervals: { interval_id: string; top_depth_m: Field<number>; bottom_depth_m: Field<number>; grade: Field<string> }[] };
type Props = { result: Result; wellId?: string; intervalId?: string; onSelect: (profile: string, well: string, interval?: string) => void };
export default function Scene({ result, wellId, intervalId, onSelect }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const [unavailable, setUnavailable] = useState(false);
  const wells = result.draft.profiles.flatMap(p => p.wells.map(w => ({ profile: p.profile_id, well: w as ModelWell })));
  const missingStation = wells.some(({ well }) => well.station_m?.value == null || well.plan_offset_m?.value == null);
  useEffect(() => {
    const element = host.current; if (!element) return;
    let renderer: THREE.WebGLRenderer;
    try { renderer = new THREE.WebGLRenderer({ antialias: true }); setUnavailable(false); } catch { setUnavailable(true); return; }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2)); renderer.setClearColor(0xf1f5f0); element.appendChild(renderer.domElement);
    const scene = new THREE.Scene(); const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 20000);
    const controls = new OrbitControls(camera, renderer.domElement); controls.enableDamping = true;
    const geometries: THREE.BufferGeometry[] = []; const materials: THREE.Material[] = []; const clickable: THREE.Object3D[] = [];
    const box = new THREE.Box3();
    const addLine = (a: THREE.Vector3, b: THREE.Vector3, color: number, width = 1) => { const length=a.distanceTo(b); if (!length) return; const geometry = new THREE.CylinderGeometry(width, width, length, 8); const material = new THREE.MeshBasicMaterial({color}); const mesh = new THREE.Mesh(geometry,material); mesh.position.copy(a).add(b).multiplyScalar(.5); mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),b.clone().sub(a).normalize()); scene.add(mesh); geometries.push(geometry); materials.push(material); box.expandByPoint(a); box.expandByPoint(b); return mesh; };
    // Profiles have independent coordinate systems; display each in its own local row.
    result.draft.profiles.forEach((profile, pi) => profile.wells.forEach((raw, wi) => {
      const well = raw as ModelWell; const mouth=well.mouth_elevation_m?.value; const depth=well.total_depth_m?.value;
      if (mouth == null || depth == null || depth <= 0) return;
      const x=well.station_m?.value ?? wi * 20; const z=pi * 50 + (well.plan_offset_m?.value ?? 0); const top=new THREE.Vector3(x,mouth,z); const bottom=new THREE.Vector3(x,mouth-depth,z);
      let layerTop=mouth; well.layers.forEach(layer => { const layerBottom=layer.bottom_elevation_m?.value; if (layerBottom == null || layerBottom >= layerTop || layerBottom < mouth-depth) return; const cls=layer.lithology_class_id?.value || ''; let hash=0; for (const char of cls) hash=(hash*31+char.charCodeAt(0))>>>0; const colors=[0xa6a878,0x9b8270,0x7ca7a1,0xc0a779,0x9295b0]; const layerMesh=addLine(new THREE.Vector3(x,layerTop,z),new THREE.Vector3(x,layerBottom,z),cls ? colors[hash%colors.length] : 0xaaaaaa, .8); if(layerMesh){layerMesh.userData={profile:profile.profile_id,well:well.well_id};clickable.push(layerMesh);} layerTop=layerBottom; });
      const stem=addLine(top,bottom,well.well_id === wellId ? 0xdc8531 : 0x346d5b,well.well_id === wellId ? 1.25 : .35); if(stem){ if (well.well_id === wellId) (stem.material as THREE.MeshBasicMaterial).wireframe = true; stem.userData={profile:profile.profile_id,well:well.well_id}; clickable.push(stem); }
      (well.ore_intervals || []).forEach(interval => { const a=interval.top_depth_m?.value, b=interval.bottom_depth_m?.value; if(a == null || b == null || b<=a || a<0 || b>depth)return; const ore=addLine(new THREE.Vector3(x,mouth-a,z),new THREE.Vector3(x,mouth-b,z),interval.interval_id === intervalId ? 0x2266bb : interval.grade?.value==='gte_0_01'?0xc56132:interval.grade?.value==='below_0_01'?0xd9a749:0x888888,1.05); if(ore){ore.userData={profile:profile.profile_id,well:well.well_id,interval:interval.interval_id};clickable.push(ore);} });
    }));
    if (!box.isEmpty()) { const center=box.getCenter(new THREE.Vector3()); const size=box.getSize(new THREE.Vector3()); const span=Math.max(size.x,size.y,size.z,20); camera.position.copy(center).add(new THREE.Vector3(span*1.1,span*.8,span*1.5)); camera.near=span/1000; camera.far=span*100; camera.updateProjectionMatrix(); controls.target.copy(center); controls.update(); }
    const raycaster=new THREE.Raycaster(), mouse=new THREE.Vector2(); const click=(event: MouseEvent) => { const r=renderer.domElement.getBoundingClientRect(); mouse.set((event.clientX-r.left)/r.width*2-1,-((event.clientY-r.top)/r.height)*2+1); raycaster.setFromCamera(mouse,camera); const hit=raycaster.intersectObjects(clickable)[0]?.object; if(hit) onSelect(hit.userData.profile,hit.userData.well,hit.userData.interval); }; renderer.domElement.addEventListener('click',click);
    const resize=()=>{ const w=element.clientWidth || 600,h=element.clientHeight || 360; renderer.setSize(w,h); camera.aspect=w/h; camera.updateProjectionMatrix(); }; const observer=new ResizeObserver(resize); observer.observe(element); resize();
    let frame=0; const draw=()=>{controls.update();renderer.render(scene,camera);frame=requestAnimationFrame(draw);}; draw();
    return ()=>{cancelAnimationFrame(frame);observer.disconnect();renderer.domElement.removeEventListener('click',click);controls.dispose();geometries.forEach(g=>g.dispose());materials.forEach(m=>m.dispose());renderer.dispose();renderer.domElement.remove();};
  },[result,wellId,intervalId,onSelect]);
  const visible=wells.filter(({well})=>well.mouth_elevation_m?.value != null && (well.total_depth_m?.value ?? 0)>0).length;
  return <section aria-label="3D модель"><span className="eyebrow">04 / ПРОСТРАНСТВЕННЫЙ ВИД</span><h2>3D-модель скважин</h2><p className="muted">Вращение — перетаскивание, масштаб — колесо. Профили показаны в отдельных условных рядах; взаимное положение профилей не задано.</p>{missingStation && <p className="muted">Для части скважин координаты отсутствуют: используются условные локальные позиции.</p>}{visible === 0 && <p>Недостаточно данных для модели: нужны отметка устья и глубина хотя бы одной скважины. Редактор остаётся доступен.</p>}{unavailable && <p>3D недоступна в этом браузере. Данные можно проверить в редакторе и на разрезе.</p>}<div className="scene" ref={host} aria-label="Интерактивная 3D-сцена" /> <p className="muted">Цвета столбцов условно обозначают классы слоёв; рудные интервалы выделены отдельно. Данные модели обновляются после сохранения.</p></section>;
}
