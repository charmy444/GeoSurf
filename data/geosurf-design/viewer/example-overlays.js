function buildExampleOverlays(wells, point, back, front, cut, clipPlane, oreColor, waterSpline, ground, floor, width, thickness) {
  const { oreSpans, oreVolume, oreFace, waterBody, waterSection } = window.GeoSurfOverlays;
  const ore = new THREE.Group();
  const oreCaps = [];
  const clippingPlanes = clipPlane ? [clipPlane] : [];
  const scale = 17 / width;

  const levels = Array.from({ length: 221 }, (_, index) => {
    const station = index * 100 / 220;
    const top = Math.max(floor, Math.min(ground(station), waterSpline(station)));
    return { station, top, bottom: Math.max(floor, top - thickness) };
  });
  const edgeOffset = .016 * 100 / width;
  levels[0].station -= edgeOffset;
  levels.at(-1).station += edgeOffset;
  const water = waterBody(THREE, levels, point, { back: back - .016, front, scale, clippingPlanes, moveFront: true });
  const waterFace = waterSection(THREE, levels, 0, point, scale);
  waterFace.position.z = cut + .016;
  water.add(waterFace);

  const samples = wells.map(well => {
    const interval = well.ore;
    const valid = interval && Number.isFinite(interval.from) && Number.isFinite(interval.to) &&
      interval.from >= 0 && interval.to > interval.from;
    return {
      station: well.x_percent,
      mouth: well.collar_z,
      bottom: well.collar_z - well.total_depth,
      orePresence: valid ? 'present' : well.ore_presence ?? (interval === null ? 'none' : null),
      ore: valid ? [{ top: well.collar_z - interval.from, bottom: well.collar_z - interval.to }] : [],
    };
  });
  for (const span of oreSpans(samples)) {
    ore.add(oreVolume(THREE, span, back, front, point, oreColor, clippingPlanes));
    const face = oreFace(THREE, span, 0, point, oreColor);
    oreCaps.push({ group: face, zStart: back, zEnd: front });
    ore.add(face);
  }
  return { water, waterFace, ore, oreCaps };
}
