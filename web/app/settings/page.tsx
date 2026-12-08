"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Photo } from "../../components/Photo";
import { ProblemBanner } from "../../components/ProblemBanner";
import { api, ApiError, toProblem } from "../../lib/api";
import { COMMON_DISLIKES } from "../../lib/ingredients";
import { setOnboardingSkipped } from "../../lib/onboarding";
import { useTechView } from "../../lib/tech-view";
import { saveSessionId } from "../../lib/session-store";
import { favoriteCuisineLabels, formatWeight, hardPrefLabel, learnedLabel, learnedPreferences, restaurantIdsToResolve } from "../../lib/settings";
import type { Dish, Problem, Profile } from "../../lib/types";

type FavDish = { id: number; dish: Dish | null };

export default function SettingsPage() {
  const router = useRouter();
  const { on: techOn } = useTechView();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [favs, setFavs] = useState<FavDish[]>([]);
  const [dishNames, setDishNames] = useState<Record<string, string>>({});
  const [restaurantNames, setRestaurantNames] = useState<Record<string, string>>({});
  const knownRestaurants = useRef<Record<string, string>>({});
  const [problem, setProblem] = useState<Problem | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const lock = useRef(false);
  const mounted = useRef(true);
  const retryRef = useRef<() => void>(() => {});

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const loadProfile = useCallback(async (): Promise<boolean> => {
    try {
      const p = await api.profile.get();
      if (!mounted.current) return false;
      const bannedDishIds = p.hard_prefs.filter((h) => h.type === "banned_dish").map((h) => Number(h.value));
      const ids = Array.from(new Set([...p.favorites, ...bannedDishIds])).filter((n) => Number.isInteger(n));
      const [fetched, restaurants] = await Promise.all([
        Promise.all(
          ids.map(async (id) => {
            try {
              return [id, await api.catalog.dish(id)] as const;
            } catch {
              return [id, null] as const;
            }
          }),
        ),
        // Names already known are not fetched again; failures fall back to "Restaurant {id}".
        Promise.all(
          restaurantIdsToResolve(p, knownRestaurants.current).map(async (id) => {
            try {
              return [id, (await api.catalog.restaurant(id)).name] as const;
            } catch {
              return [id, null] as const;
            }
          }),
        ),
      ]);
      if (!mounted.current) return false;
      for (const [id, name] of restaurants) if (name) knownRestaurants.current[String(id)] = name;
      setRestaurantNames({ ...knownRestaurants.current });
      const byId = new Map(fetched);
      const names: Record<string, string> = {};
      for (const [id, d] of fetched) if (d) names[String(id)] = d.name;
      setDishNames(names);
      setFavs(p.favorites.map((id) => ({ id, dish: byId.get(id) ?? null })));
      setProfile(p);
      setProblem(null);
      return true;
    } catch (e) {
      if (mounted.current) setProblem(toProblem(e));
      return false;
    }
  }, []);

  useEffect(() => {
    retryRef.current = () => void loadProfile();
    void loadProfile();
  }, [loadProfile]);

  /** Runs a write under the lock, then reloads the profile. */
  const write = (action: () => Promise<void>) => {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setProblem(null);
    void (async () => {
      try {
        await action();
        await loadProfile();
      } catch (e) {
        if (mounted.current) {
          setProblem(toProblem(e));
          retryRef.current = () => void loadProfile();
        }
      } finally {
        lock.current = false;
        if (mounted.current) setBusy(false);
      }
    })();
  };

  const removeFavorite = (id: number) =>
    write(async () => {
      await api.profile.putFavorites((profile?.favorites ?? []).filter((x) => x !== id));
    });

  const removeCuisine = (cuisine: string) =>
    write(async () => {
      await api.profile.putFavoriteCuisines((profile?.favorite_cuisines ?? []).filter((x) => x !== cuisine));
    });

  const deletePref = (id: number) =>
    write(async () => {
      await api.profile.deleteHardPref(id);
    });

  const addChip = (name: string) =>
    write(async () => {
      try {
        await api.profile.addHardPref("hated_ingredient", name, "settings");
      } catch (e) {
        if (!(e instanceof ApiError && e.status === 409)) throw e;
      }
    });

  const reset = () => {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setProblem(null);
    void (async () => {
      try {
        await api.profile.reset();
        setOnboardingSkipped(false);
        saveSessionId(null);
        router.push("/onboarding");
        return; // keep the lock while navigating
      } catch (e) {
        if (mounted.current) {
          setProblem(toProblem(e));
          retryRef.current = () => void loadProfile();
        }
      }
      lock.current = false;
      if (mounted.current) setBusy(false);
    })();
  };

  if (!profile) {
    return (
      <section className="flex flex-col gap-4 pb-4">
        {problem ? (
          <ProblemBanner problem={problem} onRetry={() => retryRef.current()} />
        ) : (
          <p role="status" className="m-0 text-muted motion-safe:animate-pulse">
            Loading settings…
          </p>
        )}
      </section>
    );
  }

  const banned = new Set(profile.hard_prefs.filter((h) => h.type === "hated_ingredient").map((h) => h.value));
  const learned = learnedPreferences(profile.preferables);
  const cuisineLabels = favoriteCuisineLabels(profile);
  const secondary = "rounded-button bg-surface px-4 py-2 text-sm font-bold text-ink ring-1 ring-muted/40 disabled:cursor-not-allowed disabled:opacity-50";
  const destructive = "rounded-button bg-chili px-4 py-2 text-sm font-bold text-surface disabled:cursor-not-allowed disabled:opacity-50";

  return (
    <div className="flex flex-col gap-8 pb-4">
      {problem && <ProblemBanner problem={problem} onRetry={() => retryRef.current()} />}

      <section aria-labelledby="fav-h" className="flex flex-col gap-3">
        <h2 id="fav-h" className="m-0 text-xl">Favorites</h2>
        {favs.length === 0 ? (
          <p className="m-0 text-muted">No favorites yet.</p>
        ) : (
          <ul className="m-0 grid list-none grid-cols-2 gap-3 p-0">
            {favs.map(({ id, dish }) => {
              const name = dish?.name ?? `Dish ${id}`;
              return (
                <li key={id} className="flex flex-col overflow-hidden rounded-card bg-surface pb-2">
                  <Photo dish={dish} />
                  <span className="block px-2 pt-1 text-sm font-bold">{name}</span>
                  <div className="px-2 pt-2">
                    <button
                      type="button"
                      disabled={busy}
                      aria-label={`Remove ${name} from favorites`}
                      onClick={() => removeFavorite(id)}
                      className={destructive}
                    >
                      Remove
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section aria-labelledby="cuisine-h" className="flex flex-col gap-3">
        <h2 id="cuisine-h" className="m-0 text-xl">Favorite cuisines</h2>
        {profile.favorite_cuisines.length === 0 ? (
          <p className="m-0 text-muted">No favorite cuisines yet.</p>
        ) : (
          <ul className="m-0 flex list-none flex-col gap-2 p-0">
            {profile.favorite_cuisines.map((c, i) => (
              <li key={c} className="flex items-center justify-between gap-3 rounded-card bg-surface p-3">
                <span className="text-sm font-bold">{cuisineLabels[i]}</span>
                <button
                  type="button"
                  disabled={busy}
                  aria-label={`Remove ${cuisineLabels[i]} from favorite cuisines`}
                  onClick={() => removeCuisine(c)}
                  className={destructive}
                >
                  Remove
                </button>
              </li>
            ))}
          </ul>
        )}
        <Link href="/onboarding" className="font-bold underline">
          Choose again
        </Link>
      </section>

      <section aria-labelledby="excl-h" className="flex flex-col gap-3">
        <h2 id="excl-h" className="m-0 text-xl">Exclusions</h2>
        {profile.hard_prefs.length === 0 ? (
          <p className="m-0 text-muted">Nothing is excluded.</p>
        ) : (
          <ul className="m-0 flex list-none flex-col gap-2 p-0">
            {profile.hard_prefs.map((h) => {
              const label = hardPrefLabel(
                h,
                h.type === "banned_restaurant" ? restaurantNames[h.value] : dishNames[h.value],
              );
              return (
                <li key={h.id} className="flex items-center justify-between gap-3 rounded-card bg-surface p-3">
                  <span className="text-sm">
                    <span className="font-bold">{label}</span>
                    <span className="text-muted"> · {h.source}</span>
                  </span>
                  <button
                    type="button"
                    disabled={busy}
                    aria-label={`Delete exclusion ${label}`}
                    onClick={() => deletePref(h.id)}
                    className={destructive}
                  >
                    Delete
                  </button>
                </li>
              );
            })}
          </ul>
        )}
        <p className="m-0 text-sm text-muted">Add an ingredient to leave out</p>
        <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
          {COMMON_DISLIKES.map((c) => {
            const on = banned.has(c);
            return (
              <li key={c}>
                <button
                  type="button"
                  disabled={busy || on}
                  aria-label={on ? `${c} is excluded` : `Add ${c} to exclusions`}
                  onClick={() => addChip(c)}
                  className={`rounded-full px-4 py-2 text-sm ring-2 disabled:cursor-not-allowed ${
                    on ? "bg-surface font-bold ring-saffron" : "bg-surface ring-transparent disabled:opacity-50"
                  }`}
                >
                  {c}
                </button>
              </li>
            );
          })}
        </ul>
      </section>

      {techOn && (
        <section aria-labelledby="learn-h" className="flex flex-col gap-3">
          <h2 id="learn-h" className="m-0 text-xl">Learned preferences</h2>
          {learned.length === 0 ? (
            <p className="m-0 text-muted">Nothing learned yet. Weights grow when you place orders.</p>
          ) : (
            <ul className="m-0 flex list-none flex-col gap-2 p-0">
              {learned.map((p) => (
                <li key={p.id} className="flex items-center justify-between gap-3 rounded-card bg-surface p-3 text-sm">
                  <span>
                    <span className="text-muted">{p.type === "tag" ? "Tag" : "Restaurant"}: </span>
                    <span className="font-bold">{learnedLabel(p, restaurantNames)}</span>
                  </span>
                  <span className="font-bold">{formatWeight(p.weight)}</span>
                </li>
              ))}
            </ul>
          )}
          <p className="m-0 text-sm text-muted">Orders and 👍/👎 change these slowly.</p>
        </section>
      )}

      <section aria-labelledby="reset-h" className="flex flex-col gap-3">
        <h2 id="reset-h" className="m-0 text-xl">Reset demo profile</h2>
        {confirmReset ? (
          <>
            <p className="m-0">This deletes favorites, exclusions, orders and learned preferences. Reset?</p>
            <div className="flex gap-3">
              <button type="button" disabled={busy} onClick={reset} className={destructive}>
                Reset
              </button>
              <button type="button" disabled={busy} onClick={() => setConfirmReset(false)} className={secondary}>
                Cancel
              </button>
            </div>
          </>
        ) : (
          <div>
            <button type="button" disabled={busy} onClick={() => setConfirmReset(true)} className={destructive}>
              Reset demo profile
            </button>
          </div>
        )}
      </section>
    </div>
  );
}
