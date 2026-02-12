import os
import math
import osmnx as ox
import shapely.geometry as geom
import shapely.ops as ops
import pyproj
from litemapy import Schematic, Region, BlockState
from tqdm import tqdm

PLACE_NAME = "San Gimignano, Italy"
TILE_SIZE = 512
BASE_HEIGHT = 0
MAX_BUILDING_HEIGHT = 80
ROAD_BLOCK = "minecraft:gray_concrete"
BUILDING_BLOCK = "minecraft:stone"
OUTPUT_FOLDER = "tiles"

os.makedirs(OUTPUT_FOLDER, exist_ok=True)

print("Downloading OSM data...")

tags = {"building": True}
gdf_buildings = ox.features_from_place(PLACE_NAME, tags=tags)

road_tags = {"highway": ["residential", "tertiary", "secondary", "primary", "living_street", "unclassified"]}
gdf_roads = ox.features_from_place(PLACE_NAME, tags=road_tags)

print("Buildings:", len(gdf_buildings))
print("Urban roads:", len(gdf_roads))

print("Calculating UTM CRS...")

centroid = gdf_buildings.unary_union.centroid
lon0, lat0 = centroid.x, centroid.y
zone_number = int((lon0 + 180) / 6) + 1
is_north = lat0 >= 0
utm_crs = f"+proj=utm +zone={zone_number} {'+north' if is_north else '+south'} +datum=WGS84 +units=m +no_defs"
print("UTM CRS:", utm_crs)

proj_to_utm = pyproj.Transformer.from_crs("EPSG:4326", utm_crs, always_xy=True)

def project_geom(g):
    if g.is_empty:
        return g
    if g.geom_type == "Polygon":
        coords = [proj_to_utm.transform(lon, lat) for lon, lat in g.exterior.coords]
        return geom.Polygon(coords)
    if g.geom_type == "LineString":
        coords = [proj_to_utm.transform(lon, lat) for lon, lat in g.coords]
        return geom.LineString(coords)
    return g

print("Projecting geometries...")
gdf_buildings["geometry"] = gdf_buildings["geometry"].apply(project_geom)
gdf_roads["geometry"] = gdf_roads["geometry"].apply(project_geom)

all_buildings = list(gdf_buildings.geometry)
union_buildings = ops.unary_union(all_buildings)
minx, miny, maxx, maxy = union_buildings.bounds

buffer_m = 200
minx -= buffer_m
miny -= buffer_m
maxx += buffer_m
maxy += buffer_m

total_w = int(maxx - minx)
total_l = int(maxy - miny)
tiles_x = math.ceil(total_w / TILE_SIZE)
tiles_z = math.ceil(total_l / TILE_SIZE)

print("Urban bounding box (meters):", total_w, total_l)
print("Tiles X:", tiles_x, "Tiles Z:", tiles_z)

road_state = BlockState(ROAD_BLOCK)
building_state = BlockState(BUILDING_BLOCK)

def world_coords(x, y):
    return int(x - minx), int(y - miny)

for tx in range(tiles_x):
    for tz in range(tiles_z):
        print(f"Generating tile {tx}_{tz}")

        start_x = tx * TILE_SIZE
        start_z = tz * TILE_SIZE
        end_x = start_x + TILE_SIZE
        end_z = start_z + TILE_SIZE

        region = Region(0, 0, 0, TILE_SIZE, MAX_BUILDING_HEIGHT + 10, TILE_SIZE)

        for geom_obj in gdf_roads.geometry:
            if geom_obj.geom_type != "LineString":
                continue
            for xm, zm in geom_obj.coords:
                x, z = world_coords(xm, zm)
                if start_x <= x < end_x and start_z <= z < end_z:
                    lx = x - start_x
                    lz = z - start_z
                    for dx in range(-1, 2):
                        for dz in range(-1, 2):
                            region.setblock(lx + dx, BASE_HEIGHT, lz + dz, road_state)

        for geom_obj in gdf_buildings.geometry:
            if geom_obj.geom_type != "Polygon":
                continue
            pxmin, pymin, pxmax, pymax = geom_obj.bounds
            if pxmax < minx + start_x or pxmin > minx + end_x:
                continue
            if pymax < miny + start_z or pymin > miny + end_z:
                continue
            min_px, min_pz = world_coords(pxmin, pymin)
            max_px, max_pz = world_coords(pxmax, pymax)
            for x in range(min_px, max_px):
                for z in range(min_pz, max_pz):
                    if not (start_x <= x < end_x and start_z <= z < end_z):
                        continue
                    if geom_obj.contains(geom.Point(minx + x, miny + z)):
                        lx = x - start_x
                        lz = z - start_z
                        for y in range(BASE_HEIGHT, BASE_HEIGHT + MAX_BUILDING_HEIGHT):
                            region.setblock(lx, y, lz, building_state)

        schem = Schematic(name=f"tile_{tx}_{tz}")
        schem.regions["region"] = region
        filename = f"{OUTPUT_FOLDER}/urban_{tx}_{tz}.litematic"
        schem.save(filename)

print("Done. Files saved in:", OUTPUT_FOLDER)
