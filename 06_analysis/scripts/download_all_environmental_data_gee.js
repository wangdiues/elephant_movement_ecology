// ============================================================
// ROBUST GEE SCRIPT WITH BUILDINGS + ROAD PROXY
// Study area:
// projects/concise-orb-492302-p8/assets/study_area
// ============================================================

// ------------------------------
// 0. STUDY AREA
// ------------------------------
var studyArea = ee.FeatureCollection('projects/concise-orb-492302-p8/assets/study_area');
var region = studyArea.geometry();

Map.centerObject(studyArea, 8);
Map.addLayer(studyArea, {}, 'Study Area');

// ------------------------------
// 1. HELPERS
// ------------------------------
function exportImage(img, desc, scale, crs) {
  Export.image.toDrive({
    image: img.clip(region),
    description: desc,
    folder: 'GEE_Elephant_Environmental_Data',
    fileNamePrefix: desc,
    region: region,
    scale: scale,
    crs: crs || 'EPSG:4326',
    maxPixels: 1e13,
    fileFormat: 'GeoTIFF',
    formatOptions: { cloudOptimized: true }
  });
}

function exportTable(fc, desc, selectors, fileFormat) {
  Export.table.toDrive({
    collection: selectors ? fc.select(selectors) : fc,
    description: desc,
    folder: 'GEE_Elephant_Environmental_Data',
    fileNamePrefix: desc,
    fileFormat: fileFormat || 'GeoJSON'
  });
}

// Build a simple fishnet for chunked exports
function makeGrid(geometry, dxDeg, dyDeg) {
  var bounds = geometry.bounds();
  var coords = ee.List(bounds.coordinates().get(0));
  var xs = coords.map(function(pt) { return ee.Number(ee.List(pt).get(0)); });
  var ys = coords.map(function(pt) { return ee.Number(ee.List(pt).get(1)); });

  var xmin = ee.Number(xs.reduce(ee.Reducer.min()));
  var xmax = ee.Number(xs.reduce(ee.Reducer.max()));
  var ymin = ee.Number(ys.reduce(ee.Reducer.min()));
  var ymax = ee.Number(ys.reduce(ee.Reducer.max()));

  var xSeq = ee.List.sequence(xmin, xmax.subtract(dxDeg), dxDeg);
  var ySeq = ee.List.sequence(ymin, ymax.subtract(dyDeg), dyDeg);

  var cells = xSeq.map(function(x) {
    x = ee.Number(x);
    return ySeq.map(function(y) {
      y = ee.Number(y);
      var cell = ee.Geometry.Rectangle([x, y, x.add(dxDeg), y.add(dyDeg)], null, false);
      return ee.Feature(cell);
    });
  }).flatten();

  return ee.FeatureCollection(cells).filterBounds(geometry);
}

// ------------------------------
// 2. DEM + TERRAIN
// ------------------------------
var dem = ee.Image('USGS/SRTMGL1_003').select('elevation').clip(region);
var slope = ee.Terrain.slope(dem).rename('slope');
var aspect = ee.Terrain.aspect(dem).rename('aspect');

exportImage(dem, 'DEM_SRTM_30m', 30);
exportImage(slope, 'Slope_SRTM_30m', 30);
exportImage(aspect, 'Aspect_SRTM_30m', 30);

// ------------------------------
// 3. LAND COVER
// ------------------------------
var worldCover = ee.ImageCollection('ESA/WorldCover/v200')
  .first()
  .select('Map')
  .rename('worldcover')
  .clip(region);

exportImage(worldCover, 'ESA_WorldCover_2021_10m', 10);

var dw = ee.ImageCollection('GOOGLE/DYNAMICWORLD/V1')
  .filterBounds(region)
  .filterDate('2023-01-01', '2023-12-31');

var dwBuilt = dw.select('built').mean().rename('dw_built_prob').clip(region);
var dwCrops = dw.select('crops').mean().rename('dw_crops_prob').clip(region);
var dwLabel = dw.select('label').reduce(ee.Reducer.mode()).rename('dw_label_mode').clip(region);

exportImage(dwBuilt, 'DynamicWorld_BuiltProb_2023_10m', 10);
exportImage(dwCrops, 'DynamicWorld_CropsProb_2023_10m', 10);
exportImage(dwLabel, 'DynamicWorld_LabelMode_2023_10m', 10);

// ------------------------------
// 4. VEGETATION
// ------------------------------
var mod13 = ee.ImageCollection('MODIS/061/MOD13Q1')
  .filterBounds(region)
  .filterDate('2020-01-01', '2024-12-31')
  .select(['NDVI', 'EVI']);

var mod13Mean = mod13.mean().clip(region);
exportImage(mod13Mean, 'MODIS_MOD13Q1_NDVI_EVI_Mean_2020_2024_250m', 250);

// ------------------------------
// 5. CLIMATE
// ------------------------------
var chirps = ee.ImageCollection('UCSB-CHG/CHIRPS/DAILY')
  .filterBounds(region)
  .filterDate('2020-01-01', '2024-12-31')
  .select('precipitation');

exportImage(chirps.sum().rename('precip_total_2020_2024'), 'CHIRPS_TotalRainfall_2020_2024_5566m', 5566);
exportImage(chirps.mean().rename('precip_daily_mean_2020_2024'), 'CHIRPS_DailyMeanRainfall_2020_2024_5566m', 5566);

var era5 = ee.ImageCollection('ECMWF/ERA5_LAND/DAILY_AGGR')
  .filterBounds(region)
  .filterDate('2020-01-01', '2024-12-31');

exportImage(
  era5.select('temperature_2m').mean().subtract(273.15).rename('temp2m_mean_c'),
  'ERA5Land_Tmean_2020_2024_11132m',
  11132
);

// ------------------------------
// 6. WATER
// ------------------------------
var rivers = ee.FeatureCollection('WWF/HydroSHEDS/v1/FreeFlowingRivers')
  .filterBounds(region);

exportTable(rivers, 'HydroSHEDS_FreeFlowingRivers', null, 'SHP');

var gsw = ee.Image('JRC/GSW1_4/GlobalSurfaceWater').clip(region);
exportImage(gsw.select('occurrence'), 'JRC_GSW_Occurrence_30m', 30);

// ------------------------------
// 7. HUMAN MODIFICATION
// ------------------------------
var ghm = ee.ImageCollection('CSP/HM/GlobalHumanModification')
  .first()
  .select('gHM')
  .clip(region);

exportImage(ghm, 'GlobalHumanModification_1000m', 1000);

var worldpop2020 = ee.ImageCollection('WorldPop/GP/100m/pop')
  .filterBounds(region)
  .filter(ee.Filter.eq('year', 2020))
  .mosaic()
  .rename('population')
  .clip(region);

exportImage(worldpop2020, 'WorldPop_2020_100m', 100);

// ------------------------------
// 8. ROADS PROXY
// There is no confirmed official global road vector here.
// Use friction/accessibility instead.
// ------------------------------
var friction = ee.Image('projects/malariaatlasproject/assets/accessibility/friction_surface/2019_v5_1')
  .clip(region);

exportImage(friction, 'MAP_FrictionSurface_2019', 1000);

// ------------------------------
// 9. BUILDINGS
// Use Open Buildings, but export by tiles.
// Do NOT render all polygons or centroids.
// ------------------------------
var openBuildings = ee.FeatureCollection('GOOGLE/Research/open-buildings/v3/polygons')
  .filterBounds(region)
  .filter(ee.Filter.gte('confidence', 0.7));

// Preview only a small sample to avoid timeout
var sampleBuildings = openBuildings.limit(2000);
Map.addLayer(sampleBuildings.style({color: 'red', fillColor: '00000000', width: 1}), {}, 'Open Buildings sample');

// Create coarse export tiles.
// Adjust 0.25 / 0.25 if area is very large; smaller = safer
var grid = makeGrid(region, 0.25, 0.25);
Map.addLayer(grid.style({color: 'yellow', fillColor: '00000000', width: 1}), {}, 'Export grid');

// Export buildings tile-by-tile.
// Start only the tiles you need in the Tasks tab.
var gridList = grid.toList(grid.size());
var nTiles = grid.size().getInfo();

for (var i = 0; i < nTiles; i++) {
  var cell = ee.Feature(gridList.get(i));
  var cellGeom = cell.geometry();

  var b = openBuildings.filterBounds(cellGeom);

  Export.table.toDrive({
    collection: b.select(['confidence', 'full_plus_code', 'area_in_meters']),
    description: 'OpenBuildings_tile_' + i,
    folder: 'GEE_Elephant_Environmental_Data',
    fileNamePrefix: 'OpenBuildings_tile_' + i,
    fileFormat: 'GeoJSON'
  });
}

// ------------------------------
// 10. LIGHT MAP PREVIEW
// ------------------------------
Map.addLayer(dem, {min: 100, max: 6000}, 'DEM');
Map.addLayer(worldCover, {}, 'WorldCover');
Map.addLayer(dwBuilt, {min: 0, max: 1}, 'Dynamic World Built Prob');
Map.addLayer(dwCrops, {min: 0, max: 1}, 'Dynamic World Crops Prob');
Map.addLayer(mod13Mean.select('EVI'), {min: 0, max: 6000}, 'EVI Mean');
Map.addLayer(gsw.select('occurrence'), {min: 0, max: 100}, 'Water Occurrence');
Map.addLayer(worldpop2020, {min: 0, max: 100}, 'WorldPop 2020');
Map.addLayer(ghm, {min: 0, max: 1}, 'Human Modification');
Map.addLayer(rivers.style({color: 'blue', width: 1}), {}, 'Rivers');


// ------------------------------
// 11. ROAD NETWORK (VECTOR)
// GRIP4 regional roads layer for South-East Asia
// Bhutan falls under this regional dataset.
// ------------------------------
var roads = ee.FeatureCollection('projects/sat-io/open-datasets/GRIP4/South-East-Asia')
  .filterBounds(region);

Map.addLayer(
  roads.style({color: 'black', width: 1}),
  {},
  'GRIP4 Roads'
);

// Export road network as shapefile
Export.table.toDrive({
  collection: roads,
  description: 'GRIP4_Roads_StudyArea',
  folder: 'GEE_Elephant_Environmental_Data',
  fileNamePrefix: 'GRIP4_Roads_StudyArea',
  fileFormat: 'SHP'
});


