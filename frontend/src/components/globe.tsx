'use client';

import dynamic from 'next/dynamic';
import { useCallback, useEffect, useRef, useState } from 'react';
import type { GlobeMethods } from 'react-globe.gl';
import pakistanAdmin1 from '@/data/pakistan-admin1.json';

type AdminBoundary = {
  type: 'Feature';
  properties: { shapeName: string; shapeISO: string };
  geometry: { type: string; coordinates: unknown };
};

const boundaries = (pakistanAdmin1 as { features: AdminBoundary[] }).features;
const capColor = () => '#B69A68';
const sideColor = () => 'rgba(91, 72, 42, 0.88)';
const strokeColor = () => '#E0D0AC';
const altitude = () => 0.012;
const globeMaterial = { color: '#0B1B30', emissive: '#071426', shininess: 0.15 };
const Globe = dynamic(() => import('react-globe.gl'), {
  ssr: false,
  loading: () => <div className="globe-loading" aria-hidden="true"><span/></div>
});

export function PakistanGlobe() {
  const containerRef = useRef<HTMLDivElement>(null);
  const globeRef = useRef<GlobeMethods | undefined>(undefined);
  const [size, setSize] = useState({ width: 640, height: 500 });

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
    globe.pointOfView({ lat: 29.5, lng: 70.5, altitude: 1.75 }, 0);
    const controls = globe.controls();
    controls.autoRotate = true;
    controls.autoRotateSpeed = 0.35;
    controls.enableRotate = true;
    controls.enableZoom = true;
    controls.enableDamping = true;
    controls.dampingFactor = 0.065;
    const radius = globe.getGlobeRadius();
    controls.minDistance = radius * 1.18;
    controls.maxDistance = radius * 3.4;
    controls.update();
  }, []);

  return <div ref={containerRef} className="globe-wrap" aria-label="Interactive rotating globe highlighting Pakistan, Gilgit-Baltistan and Azad Kashmir">
    <Globe
      ref={globeRef}
      width={size.width}
      height={size.height}
      backgroundColor="rgba(0,0,0,0)"
      globeMaterial={globeMaterial}
      polygonsData={boundaries}
      polygonCapColor={capColor}
      polygonSideColor={sideColor}
      polygonStrokeColor={strokeColor}
      polygonAltitude={altitude}
      showAtmosphere
      atmosphereColor="#9CAFC6"
      atmosphereAltitude={0.12}
      enablePointerInteraction={false}
      animateIn
      onGlobeReady={onGlobeReady}
    />
  </div>;
}
