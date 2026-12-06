const number = field => Number.isFinite(field?.value) ? field.value : null;

function scanPoint(axis, width, height) {
  const point = axis[0];
  if (!point || !Number.isFinite(point.x) || !Number.isFinite(point.y) ||
      point.x < 0 || point.x > width || point.y < 0 || point.y > height) return null;
  return { x: point.x / width, y: point.y / height };
}

function readWell(well, profile, profileName, classes, width, height) {
  const mouth = number(well.mouth_elevation_m);
  const reportedBottom = number(well.bottom_elevation_m);
  const depth = number(well.total_depth_m);
  const declaredBottom = reportedBottom ?? (mouth !== null && depth !== null ? mouth - depth : null);
  const displayLayers = well.layers.map(layer => {
    const key = layer.lithology_class_id?.value;
    return {
      key,
      name: classes.get(key)?.label ?? null,
      bottom: number(layer.bottom_elevation_m),
    };
  });
  const layers = [];
  let cap = mouth;
  for (const layer of displayLayers) {
    if (cap === null || layer.bottom === null || layer.bottom >= cap || (declaredBottom !== null && layer.bottom < declaredBottom)) break;
    layers.push(layer);
    cap = layer.bottom;
  }
  const bottom = declaredBottom ?? layers.at(-1)?.bottom ?? null;
  const ore = [];
  for (const interval of well.ore_intervals ?? []) {
    const from = number(interval.top_depth_m);
    const to = number(interval.bottom_depth_m);
    if (mouth !== null && from !== null && to !== null && from >= 0 && to > from) {
      ore.push({ top: mouth - from, bottom: mouth - to });
    }
  }
  return {
    id: well.number?.value ?? well.well_id,
    profile, profileName, mouth, reportedBottom, bottom, depth, layers, displayLayers,
    water: number(well.groundwater_elevation_m),
    ore,
    orePresence: well.ore_presence?.value ?? null,
    scan: scanPoint(well.axis_px, width, height),
    x: number(well.station_m),
    cross: number(well.plan_offset_m),
    plottable: mouth !== null && bottom !== null && bottom < mouth,
  };
}

function positionWells(wells) {
  if (!wells.length) return 'none';
  if (wells.every(well => well.x !== null)) {
    wells.forEach(well => { well.station = well.x; });
    return 'metres';
  }
  const height = Math.max(...wells.map(well => well.mouth)) - Math.min(...wells.map(well => well.bottom));
  const width = Math.max(80, height * 2.55);
  if (wells.every(well => well.scan)) {
    const left = Math.min(...wells.map(well => well.scan.x));
    const right = Math.max(...wells.map(well => well.scan.x));
    wells.forEach(well => { well.station = width * (well.scan.x - left) / Math.max(.001, right - left); });
    return 'scan';
  }
  wells.forEach((well, index) => { well.station = width * index / Math.max(1, wells.length - 1); });
  return 'order';
}

export function sectionViewData(section) {
  const { width_px: width, height_px: height } = section.source;
  const classes = new Map(section.classes.map(item => [item.lithology_class_id, item]));
  const placement = new Map();
  const wells = section.profiles.flatMap((profile, index) => {
    const profileName = profile.name?.value ?? `Профиль ${index + 1}`;
    const rows = profile.wells.map(well => readWell(well, profile.profile_id, profileName, classes, width, height));
    placement.set(profile.profile_id, positionWells(rows.filter(well => well.plottable)));
    return rows;
  });
  return { wells, classes, placement };
}
