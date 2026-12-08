import type { Profile } from "./types";

/** A profile with no favorite dishes, no favorite cuisines and no exclusions has not been onboarded. */
export function needsOnboarding(profile: Profile): boolean {
  return (
    profile.favorites.length === 0 &&
    profile.favorite_cuisines.length === 0 &&
    profile.hard_prefs.length === 0
  );
}
