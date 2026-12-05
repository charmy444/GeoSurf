// Shared by the example and uploaded profiles, which use different Three.js versions.
window.GeoSurfOverlays = (() => {
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const time = { value: 0 };
  const lerp = (a, b, t) => a + (b - a) * t;
  const middle = interval => (interval.top + interval.bottom) / 2;
  const atStation = (a, b, t) => ({
    station: lerp(a.station, b.station, t),
    top: lerp(a.top, b.top, t),
    bottom: lerp(a.bottom, b.bottom, t),
  });

  function oreSpans(wells) {
    const ordered = [...wells].sort((a, b) => a.station - b.station);
    const spans = [];
    for (let index = 1; index < ordered.length; index += 1) {
      const left = ordered[index - 1], right = ordered[index];
      if (left.station >= right.station) continue;
      const pairs = [];
      for (const a of left.ore) {
        for (const b of right.ore) {
          const gap = Math.max(a.bottom - b.top, b.bottom - a.top, 0);
          if (gap <= Math.max(a.top - a.bottom, b.top - b.bottom)) pairs.push({ a, b });
        }
      }
      const used = new Set();
      pairs.sort((a, b) => Math.abs(middle(a.a) - middle(a.b)) - Math.abs(middle(b.a) - middle(b.b)));
      for (const { a, b } of pairs) {
        if (used.has(a) || used.has(b)) continue;
        spans.push([{ ...a, station: left.station }, { ...b, station: right.station }]);
        used.add(a);
        used.add(b);
      }
      for (const [source, target] of [[left, right], [right, left]]) {
        if (target.orePresence !== 'none' && !target.ore.length) continue;
        for (const interval of source.ore) {
          if (used.has(interval)) continue;
          const elevation = middle(interval);
          if (!(elevation >= target.bottom && elevation <= target.mouth)) continue;
          const measured = { ...interval, station: source.station };
          const station = target.orePresence === 'none' ? target.station : (source.station + target.station) / 2;
          const tip = { station, top: elevation, bottom: elevation };
          spans.push(measured.station < station ? [measured, tip] : [tip, measured]);
        }
      }
    }
    return spans;
  }

  function limitSpan([a, b], start, end) {
    const minimum = Math.max(a.station, start);
    const maximum = Math.min(b.station, end);
    if (maximum <= minimum) return null;
    const width = b.station - a.station;
    return [atStation(a, b, (minimum - a.station) / width), atStation(a, b, (maximum - a.station) / width)];
  }

  function mesh(THREE, vertices, indices, material) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(vertices.flatMap(point => [point.x, point.y, point.z]), 3));
    geometry.setIndex(indices);
    return new THREE.Mesh(geometry, material);
  }

  function ribbon(THREE, rows, material) {
    const indices = [];
    for (let row = 1; row < rows.length; row += 1) {
      const i = (row - 1) * 2;
      indices.push(i, i + 2, i + 1, i + 1, i + 2, i + 3);
    }
    return mesh(THREE, rows.flat(), indices, material);
  }

  function oreFace(THREE, span, cross, point, color) {
    return ribbon(THREE, span.map(({ station, top, bottom }) => [
      point(station, cross, top), point(station, cross, bottom),
    ]), new THREE.MeshBasicMaterial({ color, side: THREE.DoubleSide }));
  }

  function oreVolume(THREE, span, back, front, point, color, clippingPlanes = []) {
    const vertices = span.flatMap(({ station, top, bottom }) => [
      point(station, back, top), point(station, back, bottom),
      point(station, front, top), point(station, front, bottom),
    ]);
    return mesh(THREE, vertices, [
      0, 4, 2, 2, 4, 6, 1, 3, 5, 3, 7, 5,
      0, 1, 4, 1, 5, 4, 2, 6, 3, 3, 6, 7,
      0, 2, 1, 1, 2, 3, 4, 5, 6, 5, 7, 6,
    ], new THREE.MeshBasicMaterial({ color, side: THREE.DoubleSide, clippingPlanes }));
  }

  function waterMaterial(THREE, scale, clippingPlanes, face = false) {
    return new THREE.ShaderMaterial({
      uniforms: {
        uTime: time,
        uScale: { value: scale },
        uFace: { value: face ? 1 : 0 },
      },
      vertexShader: `
        #include <clipping_planes_pars_vertex>
        varying vec3 vWorld;
        void main() {
          vWorld = (modelMatrix * vec4(position, 1.0)).xyz;
          vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);
          gl_Position = projectionMatrix * mvPosition;
          #include <clipping_planes_vertex>
        }
      `,
      fragmentShader: `
        #include <clipping_planes_pars_fragment>
        uniform float uTime;
        uniform float uScale;
        uniform float uFace;
        varying vec3 vWorld;
        void main() {
          #include <clipping_planes_fragment>
          vec2 uv = vec2(vWorld.x + vWorld.z * uFace * 0.75, mix(vWorld.z, vWorld.y * 2.8, uFace)) * uScale;
          vec2 phase = uv + vec2(-uTime * 0.62, uTime * 0.17);
          vec2 flow = phase + 0.38 * sin(phase.yx * vec2(2.2, 1.7));
          float a = sin(flow.x * 2.9 + flow.y * 3.8);
          float b = sin(flow.y * 5.2 - flow.x * 2.4 + uTime * 0.51);
          float ripple = smoothstep(0.52, 1.35, a + 0.55 * b);
          float gleam = pow(max(0.0, a * b), 9.0);
          vec3 water = mix(vec3(0.02, 0.32, 0.61), vec3(0.12, 0.72, 0.86), 0.33 + 0.67 * ripple);
          water = mix(water, vec3(0.75, 0.96, 1.0), gleam * 0.8);
          gl_FragColor = vec4(water, mix(0.48, 0.87, uFace) + ripple * 0.09);
        }
      `,
      transparent: true,
      depthWrite: false,
      clipping: clippingPlanes.length > 0,
      clippingPlanes,
    });
  }

  function waterSection(THREE, levels, cross, point, scale) {
    const fill = ribbon(THREE, levels.map(({ station, top, bottom }) => [
      point(station, cross, bottom), point(station, cross, top),
    ]), waterMaterial(THREE, scale, [], true));
    fill.name = 'groundwater-section';
    fill.renderOrder = 4;
    return fill;
  }

  function waterBody(THREE, levels, point, { back, front, scale, clippingPlanes = [], moveFront = false }) {
    const vertices = levels.flatMap(({ station, top, bottom }) => [
      point(station, back, bottom), point(station, back, top),
      point(station, front, bottom), point(station, front, top),
    ]);
    const sides = [];
    const quad = (a, b, c, d) => sides.push(a, b, c, a, c, d);
    for (let index = 1; index < levels.length; index += 1) {
      const a = (index - 1) * 4;
      const b = index * 4;
      quad(a, a + 1, b + 1, b);
      quad(a, b, b + 2, a + 2);
      if (!moveFront) quad(a + 2, b + 2, b + 3, a + 3);
    }
    quad(0, 2, 3, 1);
    const end = vertices.length - 4;
    quad(end, end + 1, end + 3, end + 2);
    const fill = mesh(THREE, vertices, sides, waterMaterial(THREE, scale, clippingPlanes, true));
    fill.name = 'groundwater-volume';
    fill.renderOrder = 4;

    const surface = ribbon(THREE, levels.map(({ station, top }) => [
      point(station, front, top), point(station, back, top),
    ]), waterMaterial(THREE, scale, clippingPlanes));
    surface.name = 'groundwater-surface';
    surface.renderOrder = 6;
    const water = new THREE.Group();
    water.add(fill, surface);
    return water;
  }

  function animate() {
    time.value = reducedMotion.matches ? 0 : (performance.now() / 1000) % 4096;
  }

  return { oreSpans, limitSpan, oreFace, oreVolume, waterBody, waterSection, animate };
})();
