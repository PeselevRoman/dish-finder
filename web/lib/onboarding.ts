import type { Profile } from "./types";

const SKIP_KEY = "df.onboarding_skipped";

type Store = Pick<Storage, "getItem" | "setItem" | "removeItem">;

function store(): Store | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

/** The user chose "Skip for now": the helper stops sending them to onboarding. */
export function onboardingSkipped(storage: Store | null = store()): boolean {
  try {
    return storage?.getItem(SKIP_KEY) === "1";
  } catch {
    return false;
  }
}

export function setOnboardingSkipped(skipped: boolean, storage: Store | null = store()): void {
  try {
    if (skipped) storage?.setItem(SKIP_KEY, "1");
    else storage?.removeItem(SKIP_KEY);
  } catch {
    // storage unavailable: the helper will offer onboarding again
  }
}

/**
 * A profile with no favorite dishes, no favorite cuisines and no exclusions has not been
 * onboarded, unless the user skipped it.
 */
export function needsOnboarding(profile: Profile, skipped = false): boolean {
  if (skipped) return false;
  return (
    profile.favorites.length === 0 &&
    profile.favorite_cuisines.length === 0 &&
    profile.hard_prefs.length === 0
  );
}
