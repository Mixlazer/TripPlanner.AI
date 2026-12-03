import generatedCities from "./cityCatalog.generated.json";
import type { CitySuggestion } from "./types";

type GeneratedCity = Omit<CitySuggestion, "score"> & {
  population?: number;
  source?: string;
};

export const fallbackCities: CitySuggestion[] = (generatedCities as GeneratedCity[]).map((city) => ({
  city_id: city.city_id,
  name: city.name,
  country: city.country,
  region: city.region,
  lat: city.lat,
  lon: city.lon,
  timezone: city.timezone,
  aliases: city.aliases ?? [],
  popularity_score: city.popularity_score,
  score: city.popularity_score,
}));
