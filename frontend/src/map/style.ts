import type { ExpressionSpecification, StyleSpecification } from "maplibre-gl";
import type { Lang } from "../i18n";

export const TILEJSON = "https://tiles.openfreemap.org/planet";
export const GLYPHS = "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf";
export const TERRAIN_TILES = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png";
export const EOX_TILES = "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2021_3857/default/g/{z}/{y}/{x}.jpg";
export const FONT_REG = ["Noto Sans Regular"];
export const FONT_BOLD = ["Noto Sans Bold"];
export const EXAGGERATION = 1.4;

export function labelField(lang: Lang): ExpressionSpecification {
  return lang === "hi"
    ? ["coalesce", ["get", "name:hi"], ["get", "name:latin"], ["get", "name"]]
    : ["coalesce", ["get", "name:latin"], ["get", "name_en"], ["get", "name"]];
}

export function baseStyle(lang: Lang): StyleSpecification {
  return {
    version: 8,
    glyphs: GLYPHS,
    sources: {
      omt: { type: "vector", url: TILEJSON, attribution: '&copy; <a href="https://openfreemap.org">OpenFreeMap</a> &copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' },
      dem: { type: "raster-dem", tiles: [TERRAIN_TILES], encoding: "terrarium", tileSize: 256, maxzoom: 14, attribution: "Terrain: Mapzen / AWS Terrain Tiles" },
      sat: { type: "raster", tiles: [EOX_TILES], tileSize: 256, maxzoom: 13, attribution: '<a href="https://s2maps.eu">Sentinel-2 cloudless</a> by EOX (CC BY-NC-SA). Contains modified Copernicus Sentinel data 2021' },
    },
    layers: [
      { id: "bg", type: "background", paint: { "background-color": "#07131F" } },
      { id: "sat", type: "raster", source: "sat", layout: { visibility: "none" }, paint: { "raster-opacity": 0.92, "raster-saturation": -0.15 } },
      { id: "landcover", type: "fill", source: "omt", "source-layer": "landcover", filter: ["in", ["get", "class"], ["literal", ["wood", "grass", "farmland"]]],
        paint: { "fill-color": "#0c2a2e", "fill-opacity": 0.55 } },
      { id: "water", type: "fill", source: "omt", "source-layer": "water", paint: { "fill-color": "#0d2f4f" } },
      { id: "hillshade", type: "hillshade", source: "dem",
        paint: { "hillshade-exaggeration": 0.5, "hillshade-shadow-color": "#02060a", "hillshade-highlight-color": "#2a6f7a", "hillshade-accent-color": "#0b1f33" } },
      { id: "waterway", type: "line", source: "omt", "source-layer": "waterway", paint: { "line-color": "#1b4f80", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 0.5, 14, 2] } },
      { id: "boundary", type: "line", source: "omt", "source-layer": "boundary", filter: ["<=", ["get", "admin_level"], 4],
        paint: { "line-color": "#4a6a82", "line-width": 1, "line-dasharray": [3, 2] } },
      { id: "osm-roads", type: "line", source: "omt", "source-layer": "transportation", filter: ["in", ["get", "class"], ["literal", ["motorway", "trunk", "primary", "secondary", "tertiary", "minor", "service"]]],
        paint: { "line-color": "#27465e", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 0.4, 14, 1.4], "line-opacity": 0.8 } },
      { id: "peaks", type: "symbol", source: "omt", "source-layer": "mountain_peak", minzoom: 9,
        layout: { "text-field": ["get", "name"], "text-font": FONT_REG, "text-size": 11, "text-anchor": "top" },
        paint: { "text-color": "#8FA6B8", "text-halo-color": "#07131F", "text-halo-width": 1.2 } },
      { id: "place-labels", type: "symbol", source: "omt", "source-layer": "place", filter: ["in", ["get", "class"], ["literal", ["city", "town"]]],
        layout: { "text-field": labelField(lang), "text-font": FONT_BOLD, "text-size": 13 },
        paint: { "text-color": "#EAF2F5", "text-halo-color": "#07131F", "text-halo-width": 1.5 } },
    ],
    terrain: { source: "dem", exaggeration: EXAGGERATION },
    sky: { "sky-color": "#07131F", "horizon-color": "#12304D", "fog-color": "#07131F", "sky-horizon-blend": 0.6, "horizon-fog-blend": 0.8, "fog-ground-blend": 0.9 },
  };
}