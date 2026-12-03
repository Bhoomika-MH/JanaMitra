import { useEffect, useRef } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import iconUrl from 'leaflet/dist/images/marker-icon.png';
import iconRetina from 'leaflet/dist/images/marker-icon-2x.png';
import shadowUrl from 'leaflet/dist/images/marker-shadow.png';
import { useTheme } from '../lib/themeContext';

L.Icon.Default.mergeOptions({
  iconUrl,
  iconRetinaUrl: iconRetina,
  shadowUrl,
});

export interface MapMarkerItem {
  id: number;
  kind?: 'complaint' | 'incident';
  title: string;
  category?: string;
  priority_level?: string;
  priority_score?: number;
  ward?: string;
  address?: string;
  status?: string;
  complaint_count?: number;
  lat: number;
  lng: number;
  is_demo?: boolean | number;
}

export interface HotspotItem {
  cluster_id: number;
  ward: string;
  dominant_category: string;
  report_count: number;
  avg_priority: number;
  lat: number;
  lng: number;
  radius_m: number;
  risk_level: string;
}

interface MapViewProps {
  items: MapMarkerItem[];
  hotspots?: HotspotItem[];
  boundaries?: Record<string, [number, number][]>;
  showHeatmap?: boolean;
  showClusters?: boolean;
  showBoundaries?: boolean;
  showHotspots?: boolean;
  height?: string;
  center?: [number, number];
  zoom?: number;
  theme?: 'light' | 'dark';
  selectedPin?: { lat: number; lng: number } | null;
  onPick?: (lat: number, lng: number) => void;
}

function priorityColor(level?: string): string {
  if (level === 'Critical') return '#EF4444';
  if (level === 'High') return '#F59E0B';
  if (level === 'Medium') return '#06B6D4';
  return '#10B981';
}

function severityRank(level?: string): number {
  if (level === 'Critical') return 4;
  if (level === 'High') return 3;
  if (level === 'Medium') return 2;
  return 1;
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

export default function MapView({
  items,
  hotspots = [],
  boundaries = {},
  showHeatmap = false,
  showClusters = true,
  showBoundaries = false,
  showHotspots = true,
  height = '380px',
  center = [12.955, 77.635],
  zoom = 12,
  theme,
  selectedPin = null,
  onPick,
}: MapViewProps) {
  const { resolvedTheme } = useTheme();
  const activeTheme = theme || resolvedTheme;
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerGroupRef = useRef<L.LayerGroup | null>(null);
  const tileLayerRef = useRef<L.TileLayer | null>(null);
  const onPickRef = useRef(onPick);
  useEffect(() => {
    onPickRef.current = onPick;
  }, [onPick]);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = L.map(containerRef.current).setView(center, zoom);
    const tiles = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '© OpenStreetMap contributors',
    }).addTo(map);
    const group = L.layerGroup().addTo(map);

    map.on('click', (e: L.LeafletMouseEvent) => {
      onPickRef.current?.(e.latlng.lat, e.latlng.lng);
    });

    mapRef.current = map;
    tileLayerRef.current = tiles;
    layerGroupRef.current = group;

    return () => {
      map.remove();
      mapRef.current = null;
      layerGroupRef.current = null;
      tileLayerRef.current = null;
    };
  }, [center, zoom]);

  useEffect(() => {
    const map = mapRef.current;
    const group = layerGroupRef.current;
    if (!map || !group) return;

    const renderLayers = () => {
      group.clearLayers();

      // 1. Jurisdiction Ward Boundaries
      if (showBoundaries && Object.keys(boundaries).length > 0) {
        Object.entries(boundaries).forEach(([wardName, coords]) => {
          if (!Array.isArray(coords) || coords.length < 3) return;
          L.polygon(coords, {
            color: '#2563EB',
            weight: 1.5,
            dashArray: '5 5',
            fillColor: '#2563EB',
            fillOpacity: 0.07,
          })
            .bindTooltip(escapeHtml(wardName), { sticky: true })
            .addTo(group);
        });
      }

      // 2. Heatmap Density Layer
      if (showHeatmap) {
        items.forEach((it) => {
          if (!it.lat || !it.lng) return;
          const intensity = Math.max(0.25, (it.priority_score || 50) / 100);
          const color = priorityColor(it.priority_level);
          L.circle([it.lat, it.lng], {
            stroke: false,
            fillColor: color,
            fillOpacity: 0.22 * intensity,
            radius: 750,
          }).addTo(group);
          L.circle([it.lat, it.lng], {
            stroke: false,
            fillColor: color,
            fillOpacity: 0.32 * intensity,
            radius: 360,
          }).addTo(group);
        });
      }

      // 3. DBSCAN Recurring Hotspots
      if (showHotspots && hotspots.length > 0) {
        hotspots.forEach((hs) => {
          L.circle([hs.lat, hs.lng], {
            color: hs.risk_level === 'High' ? '#EF4444' : '#F59E0B',
            weight: 2,
            dashArray: '6 4',
            fillColor: '#EF4444',
            fillOpacity: 0.1,
            radius: hs.radius_m || 450,
          })
            .bindPopup(
              `<b>Recurring Hotspot #${hs.cluster_id}</b><br/>` +
                `${escapeHtml(hs.ward)} • ${escapeHtml(hs.dominant_category)}<br/>` +
                `${hs.report_count} clustered reports • Avg Priority ${hs.avg_priority}/100`
            )
            .addTo(group);
        });
      }

      // 4. Markers (with Zoom-aware Spatial Clustering)
      const currentZoom = map.getZoom();
      const shouldCluster = showClusters && currentZoom < 14 && items.length > 4;

      if (shouldCluster) {
        const cellDeg = currentZoom <= 11 ? 0.025 : currentZoom === 12 ? 0.014 : 0.007;
        const buckets = new Map<string, MapMarkerItem[]>();
        items.forEach((it) => {
          if (!it.lat || !it.lng) return;
          const key = `${Math.round(it.lat / cellDeg)}:${Math.round(it.lng / cellDeg)}`;
          const arr = buckets.get(key) || [];
          arr.push(it);
          buckets.set(key, arr);
        });

        buckets.forEach((bucket) => {
          if (bucket.length === 1) {
            const it = bucket[0];
            const color = priorityColor(it.priority_level);
            L.circleMarker([it.lat, it.lng], {
              radius: it.kind === 'incident' ? 10 : 7,
              color: '#ffffff',
              weight: 2,
              fillColor: color,
              fillOpacity: 0.92,
            })
              .bindPopup(
                `<b>${escapeHtml(it.title)}</b><br/>` +
                  `${escapeHtml(it.category || '')} • ${escapeHtml(it.priority_level || '')} ${it.priority_score ?? ''}/100<br/>` +
                  `${escapeHtml(it.ward || it.address || '')}<br/>Status: ${escapeHtml(it.status || '')}` +
                  `${it.is_demo ? '<br/><i>Synthetic demo record</i>' : ''}`
              )
              .addTo(group);
          } else {
            const avgLat = bucket.reduce((s, x) => s + x.lat, 0) / bucket.length;
            const avgLng = bucket.reduce((s, x) => s + x.lng, 0) / bucket.length;
            const topItem = bucket.reduce((best, cur) =>
              severityRank(cur.priority_level) > severityRank(best.priority_level) ? cur : best
            );
            const color = priorityColor(topItem.priority_level);
            const icon = L.divIcon({
              className: 'civicsense-cluster-icon',
              html: `<div style="background:${color};color:#fff;border:2px solid #fff;border-radius:9999px;width:34px;height:34px;display:flex;align-items:center;justify-content:center;font-weight:800;font-size:12px;box-shadow:0 4px 12px rgba(0,0,0,0.35);">${bucket.length}</div>`,
              iconSize: [34, 34],
              iconAnchor: [17, 17],
            });
            const marker = L.marker([avgLat, avgLng], { icon }).addTo(group);
            marker.bindPopup(
              `<b>Cluster of ${bucket.length} civic reports</b><br/>` +
                `Top severity: ${escapeHtml(topItem.priority_level || 'Medium')}<br/>` +
                `Click cluster or zoom in to inspect individual pins.`
            );
            marker.on('click', () => {
              map.setView([avgLat, avgLng], Math.min(16, currentZoom + 2));
            });
          }
        });
      } else {
        items.forEach((it) => {
          if (!it.lat || !it.lng) return;
          const color = priorityColor(it.priority_level);
          L.circleMarker([it.lat, it.lng], {
            radius: it.kind === 'incident' ? 11 : 7,
            color: '#ffffff',
            weight: 2,
            fillColor: color,
            fillOpacity: 0.92,
          })
            .bindPopup(
              `<b>${escapeHtml(it.title)}</b><br/>` +
                `${escapeHtml(it.category || '')} • ${escapeHtml(it.priority_level || '')} ${it.priority_score ?? ''}/100<br/>` +
                `${escapeHtml(it.ward || it.address || '')}<br/>Status: ${escapeHtml(it.status || '')}` +
                `${it.complaint_count ? `<br/>${it.complaint_count} linked citizen reports` : ''}` +
                `${it.is_demo ? '<br/><i>Synthetic demo record</i>' : ''}`
            )
            .addTo(group);
        });
      }

      // 5. User-picked GPS pin
      if (selectedPin && selectedPin.lat && selectedPin.lng) {
        L.marker([selectedPin.lat, selectedPin.lng])
          .bindPopup(`Selected Pin: ${selectedPin.lat.toFixed(5)}, ${selectedPin.lng.toFixed(5)}`)
          .addTo(group);
      }
    };

    renderLayers();
    map.on('zoomend', renderLayers);
    return () => {
      map.off('zoomend', renderLayers);
    };
  }, [items, hotspots, boundaries, showHeatmap, showClusters, showBoundaries, showHotspots, selectedPin]);

  const borderClass = activeTheme === 'light' ? 'border-slate-200' : 'border-slate-700/60';
  return (
    <div
      ref={containerRef}
      style={{ height, width: '100%', borderRadius: 16, overflow: 'hidden', zIndex: 0 }}
      className={`border ${borderClass}`}
    />
  );
}
