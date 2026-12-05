import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect, useMemo, useRef, useState } from "react";
import type { City } from "./types";

interface RouteMapProps {
  cities: City[];
  emptyText: string;
}

function projectCities(cities: City[]) {
  if (cities.length === 0) return [];
  const minLon = Math.min(...cities.map((city) => city.lon));
  const maxLon = Math.max(...cities.map((city) => city.lon));
  const minLat = Math.min(...cities.map((city) => city.lat));
  const maxLat = Math.max(...cities.map((city) => city.lat));
  const lonSpan = Math.max(maxLon - minLon, 1);
  const latSpan = Math.max(maxLat - minLat, 1);

  return cities.map((city, index) => ({
    city,
    index,
    x: 48 + ((city.lon - minLon) / lonSpan) * 264,
    y: 38 + (1 - (city.lat - minLat) / latSpan) * 116,
  }));
}

function FallbackMap({ cities, emptyText }: RouteMapProps) {
  const points = projectCities(cities);
  const line = points.map((point) => `${point.x},${point.y}`).join(" ");

  return (
    <div className="route-map fallback-map" aria-label="Карта маршрута" data-testid="route-map">
      {cities.length === 0 ? (
        <div className="map-empty">{emptyText}</div>
      ) : (
        <svg className="route-svg" viewBox="0 0 360 190" role="img" aria-label="Маршрут по городам">
          <defs>
            <linearGradient id="routeLine" x1="0" x2="1" y1="0" y2="0">
              <stop offset="0%" stopColor="#007AFF" />
              <stop offset="55%" stopColor="#06B6D4" />
              <stop offset="100%" stopColor="#6366F1" />
            </linearGradient>
          </defs>
          <path d="M24 52 C82 18 128 70 184 36 S292 45 336 24" className="map-river" />
          <path d="M28 152 C82 122 134 170 190 134 S286 146 330 116" className="map-road" />
          {points.length > 1 && <polyline className="route-polyline" points={line} />}
          {points.map((point) => (
            <g key={point.index} transform={`translate(${point.x} ${point.y})`}>
              <circle className="map-marker-halo" r="18" />
              <circle className="map-marker" r="12" />
              <text className="map-marker-index" textAnchor="middle" dominantBaseline="central">{point.index + 1}</text>
              <text className="map-city-label" y="30" textAnchor="middle">{point.city.name}</text>
            </g>
          ))}
        </svg>
      )}
    </div>
  );
}

export default function RouteMap({ cities, emptyText }: RouteMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerRef = useRef<L.LayerGroup | null>(null);
  const [tileFailed, setTileFailed] = useState(false);
  const points = useMemo(() => cities.map((city) => L.latLng(city.lat, city.lon)), [cities]);

  useEffect(() => {
    if (!containerRef.current || mapRef.current || tileFailed) return;

    const map = L.map(containerRef.current, {
      zoomControl: false,
      attributionControl: true,
      dragging: true,
      scrollWheelZoom: false,
      doubleClickZoom: true,
    });
    const tileLayer = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    });
    tileLayer.on("tileerror", () => setTileFailed(true));
    tileLayer.addTo(map);
    layerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
      layerRef.current = null;
    };
  }, [tileFailed]);

  useEffect(() => {
    const map = mapRef.current;
    const layer = layerRef.current;
    if (!map || !layer || tileFailed) return;

    layer.clearLayers();
    if (points.length === 0) {
      map.setView([55.7558, 37.6173], 4);
      return;
    }

    points.forEach((point, index) => {
      const label = document.createElement("span");
      label.textContent = cities[index].name;
      L.marker(point, {
        icon: L.divIcon({
          className: "leaflet-route-marker",
          html: `<span>${index + 1}</span>`,
          iconSize: [30, 30],
          iconAnchor: [15, 15],
        }),
      })
        .bindTooltip(label, {
          permanent: points.length <= 3,
          direction: "top",
          offset: [0, -14],
          className: "glass-map-tooltip",
        })
        .addTo(layer);
    });

    if (points.length > 1) {
      L.polyline(points, { color: "rgba(0, 122, 255, 0.24)", weight: 12, opacity: 1, lineCap: "round", lineJoin: "round" }).addTo(layer);
      L.polyline(points, { color: "#007AFF", weight: 4.5, opacity: 0.96, lineCap: "round", lineJoin: "round" }).addTo(layer);
      map.fitBounds(L.latLngBounds(points), { padding: [36, 36], maxZoom: 8 });
    } else {
      map.setView(points[0], 8);
    }
  }, [cities, points, tileFailed]);

  if (tileFailed) {
    return <FallbackMap cities={cities} emptyText={emptyText} />;
  }

  return (
    <div className="route-map real-map" aria-label="Карта маршрута" data-testid="route-map">
      {cities.length === 0 && <div className="map-empty map-empty-over">{emptyText}</div>}
      <div ref={containerRef} className="leaflet-map" />
    </div>
  );
}
