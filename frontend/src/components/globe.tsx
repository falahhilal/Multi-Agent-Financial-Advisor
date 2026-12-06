'use client';

import dynamic from 'next/dynamic';
import { feature } from 'topojson-client';
import type { Feature, FeatureCollection, Geometry, Polygon, MultiPolygon } from 'geojson';
import type { Topology, GeometryCollection as TopologyGeometryCollection } from 'topojson-specification';
import { useCallback, useEffect, useRef, useState } from 'react';
import type { GlobeMethods } from 'react-globe.gl';
import countriesTopology from 'world-atlas/countries-110m.json';
import pakistanAdmin1 from '@/data/pakistan-admin1.json';

type Ring = number[][];
type PolygonGeometry = Polygon | MultiPolygon;
type Country = Feature<Geometry, { name?: string } | null>;
type AdminBoundary = Feature<PolygonGeometry, { shapeName: string; shapeISO: string }>;
type WorldTopology = Topology<{ countries: TopologyGeometryCollection<{ name: string }> }>;

const COUNTRY_LAYER = '#AEB9C7';
const COUNTRY_SIDE = '#738196';
const BORDER = '#D8E0E9';
const PAKISTAN_GOLD = '#B69A68';

function signedRingArea(ring: Ring): number {
  let area = 0;
  for (let i = 0; i < ring.length - 1; i += 1) {
    const [x1, y1] = ring[i];
    const [x2, y2] = ring[i + 1];
    area += x1 * y2 - x2 * y1;
  }
  return area / 2;
}

// The existing Pakistan dataset uses the opposite winding from three-globe's
// polygon convention. Normalize its clockwise exterior rings (and counter-
// clockwise holes) so regions cannot become the spherical complement. Keep
// world-atlas's tested source winding intact.
function normalizePolygon(polygon: Ring[]): Ring[] {
  return polygon.map((ring, index) => {
    const wantsPositive = index !== 0;
    return (signedRingArea(ring) > 0) === wantsPositive ? ring : [...ring].reverse();
  });
}

function normalizeGeometry(geometry: PolygonGeometry): PolygonGeometry {
  if (geometry.type === 'Polygon') {
    return { ...geometry, coordinates: normalizePolygon(geometry.coordinates as Ring[]) };
  }
  return {
    ...geometry,
    coordinates: geometry.coordinates.map((polygon) => normalizePolygon(polygon as Ring[])),
  };
}

function isPakistanRegion(polygon: object): boolean {
  const properties = (polygon as { properties?: Record<string, unknown> }).properties;
  return properties != null && 'shapeISO' in properties;
}

const topology = countriesTopology as unknown as WorldTopology;
const worldFeatures = feature(topology, topology.objects.countries) as FeatureCollection<Geometry, { name?: string }>;
const worldCountries: Country[] = worldFeatures.features
  .filter((country) => (country.id == null ? country.properties?.name !== 'Pakistan' : String(country.id) !== '586'));

const pakistanBoundaries = (pakistanAdmin1 as { features: AdminBoundary[] }).features.map((region) => ({
  ...region,
  geometry: normalizeGeometry(region.geometry),
}));

const Globe = dynamic(() => import('react-globe.gl'), {
  ssr: false,
  loading: () => <div className="globe-loading" aria-hidden="true"><span /></div>,
});

export function PakistanGlobe() {
  const containerRef = useRef<HTMLDivElement>(null);
  const globeRef = useRef<GlobeMethods | undefined>(undefined);
  const [size, setSize] = useState({ width: 640, height: 480 });

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const resize = () => {
      const { width, height } = container.getBoundingClientRect();
      if (width > 0 && height > 0) setSize({ width: Math.round(width), height: Math.round(height) });
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(container);
    return () => observer.disconnect();
  }, []);

  const onGlobeReady = useCallback(() => {
    const globe = globeRef.current;
    if (!globe) return;
    const globeWithMaterial = globe as GlobeMethods & {
      globeMaterial: () => {
        color: { set: (value: string) => void };
        emissive: { set: (value: string) => void };
        shininess: number;
      };
    };
    const material = globeWithMaterial.globeMaterial();
    material.color.set('#101C2B');
    material.emissive.set('#080F19');
    material.shininess = 0.18;
    globe.pointOfView({ lat: 27, lng: 67, altitude: 2.05 }, 0);
    const controls = globe.controls();
    controls.autoRotate = true;
    controls.autoRotateSpeed = 0.62;
    controls.enableRotate = false;
    controls.enableZoom = false;
    controls.enablePan = false;
    controls.enableDamping = false;
    controls.update();
  }, []);

  return <div ref={containerRef} className="globe-wrap" aria-label="Rotating world globe highlighting Pakistan">
    <Globe
      ref={globeRef}
      width={size.width}
      height={size.height}
      backgroundColor="rgba(0,0,0,0)"
      polygonsData={[...worldCountries, ...pakistanBoundaries]}
      polygonCapColor={(polygon: object) => (isPakistanRegion(polygon) ? PAKISTAN_GOLD : COUNTRY_LAYER)}
      polygonSideColor={(polygon: object) => (isPakistanRegion(polygon) ? '#594A31' : COUNTRY_SIDE)}
      polygonStrokeColor={() => BORDER}
      polygonAltitude={(polygon: object) => (isPakistanRegion(polygon) ? 0.012 : 0.0015)}
      showAtmosphere
      atmosphereColor="#71839A"
      atmosphereAltitude={0.09}
      enablePointerInteraction={false}
      animateIn={false}
      onGlobeReady={onGlobeReady}
    />
  </div>;
}
