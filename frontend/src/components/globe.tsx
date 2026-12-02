'use client';
import dynamic from 'next/dynamic';
import { useMemo } from 'react';
import { feature } from 'topojson-client';
import world from 'world-atlas/countries-110m.json';

const Globe = dynamic(() => import('react-globe.gl'), { ssr: false, loading: () => <div className="globe-fallback"><div className="globe-fallback-sphere"><span>PAKISTAN + KASHMIR</span></div></div> });

export function PakistanGlobe() {
  const polygons = useMemo(() => {
    const topology = world as unknown as { objects: { countries: unknown } };
    const collection = feature(topology as never, topology.objects.countries as never) as unknown as { features: Array<Record<string, unknown>> };
    const countryFeatures = collection.features.map((f) => ({ ...f, properties: { ...(f.properties as object), regionKey: String((f as { id?: number }).id) === '586' ? 'pakistan' : 'world' } }));
    // Stylised Kashmir-region overlay to include the full intended product coverage.
    // The outline is an editorial illustration, not a legal boundary depiction.
    const kashmir = {
      type: 'Feature', properties: { regionKey: 'kashmir' },
      geometry: { type: 'Polygon', coordinates: [[[73.55, 37.05], [75.1, 37.35], [77.0, 36.75], [78.7, 35.45], [79.2, 33.9], [77.9, 32.55], [76.1, 32.1], [74.7, 33.15], [73.7, 34.6], [73.55, 37.05]]] }
    };
    return [...countryFeatures, kashmir];
  }, []);
  return <div className="globe-wrap">
    <Globe
      width={640} height={500} backgroundColor="rgba(0,0,0,0)"
      globeMaterial={{ color: '#0B1B30', emissive: '#071426', shininess: 0.15 }}
      polygonsData={polygons}
      polygonCapColor={(d: object) => (['pakistan', 'kashmir'].includes(String((d as { properties?: { regionKey?: string } }).properties?.regionKey)) ? '#B69A68' : '#F1F2EF')}
      polygonSideColor={() => 'rgba(182,154,104,0.12)'}
      polygonStrokeColor={(d: object) => (['pakistan', 'kashmir'].includes(String((d as { properties?: { regionKey?: string } }).properties?.regionKey)) ? '#D7C39B' : '#AAB4C0')}
      polygonAltitude={(d: object) => (['pakistan', 'kashmir'].includes(String((d as { properties?: { regionKey?: string } }).properties?.regionKey)) ? 0.018 : 0.004)}
      showAtmosphere atmosphereColor="#9CAFC6" atmosphereAltitude={0.12}
      enablePointerInteraction={false} animateIn
      onGlobeReady={() => {}}
    />
    <div className="globe-caption"><span className="gold-dot" /> Pakistan + Kashmir region <span className="caption-separator">/</span> PSX market focus</div>
  </div>;
}
