"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Photo } from "../../components/Photo";
import { ProblemBanner } from "../../components/ProblemBanner";
import { api, ApiError, toProblem } from "../../lib/api";
import { COMMON_DISLIKES } from "../../lib/ingredients";
import { cuisineLabel, tileAsDish, toggleCuisine } from "../../lib/cuisines";
import { layoutClass } from "../../lib/layout-classes";
import { useLayoutView } from "../../lib/layout-view";
import { setOnboardingSkipped } from "../../lib/onboarding";
import { saveSessionId } from "../../lib/session-store";
import type { CuisineTile } from "../../lib/types";

type BannerProblem = { title: string; detail: string; code: string };

const DEMO_CUISINES = ["italian", "japanese", "mexican"];

const DEMO_CHIPS = ["peanut", "shrimp"].every((c) => COMMON_DISLIKES.includes(c))
  ? ["peanut", "shrimp"]
  : COMMON_DISLIKES.slice(0, 2);

export default function OnboardingPage() {
  const router = useRouter();
  const { layout } = useLayoutView();
  const [step, setStep] = useState<1 | 2>(1);
  const [tiles, setTiles] = useState<CuisineTile[] | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [chips, setChips] = useState<string[]>([]);
  const [problem, setProblem] = useState<BannerProblem | null>(null);
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState<() => void>(() => () => {});

  const load = useCallback(async () => {
    setProblem(null);
    try {
      setTiles(await api.catalog.cuisines());
    } catch (e) {
      setProblem(toProblem(e));
      setRetry(() => load);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const toggleTile = (c: string) => setSelected((s) => toggleCuisine(s, c));
  const toggleChip = (c: string) =>
    setChips((s) => (s.includes(c) ? s.filter((x) => x !== c) : [...s, c]));

  const saveFavorites = useCallback(async () => {
    setBusy(true);
    setProblem(null);
    try {
      await api.profile.putFavoriteCuisines(selected);
      setStep(2);
    } catch (e) {
      setProblem(toProblem(e));
      setRetry(() => saveFavorites);
    } finally {
      setBusy(false);
    }
  }, [selected]);

  const finish = useCallback(async () => {
    setBusy(true);
    setProblem(null);
    try {
      for (const name of chips) {
        try {
          await api.profile.addHardPref("hated_ingredient", name, "onboarding");
        } catch (e) {
          if (!(e instanceof ApiError && e.status === 409)) throw e;
        }
      }
      // New picks apply to the next session: forget the session and its stored view.
      saveSessionId(null);
      router.push("/");
    } catch (e) {
      setProblem(toProblem(e));
      setRetry(() => finish);
      setBusy(false);
    }
  }, [chips, router]);

  const useDemo = useCallback(async () => {
    const present = new Set((tiles ?? []).map((t) => t.cuisine));
    const picks = DEMO_CUISINES.filter((c) => present.has(c));
    setSelected(picks);
    setChips(DEMO_CHIPS);
    setBusy(true);
    setProblem(null);
    try {
      await api.profile.putFavoriteCuisines(picks);
    } catch (e) {
      setProblem(toProblem(e));
      setRetry(() => useDemo);
    } finally {
      setBusy(false);
    }
  }, [tiles]);

  const skip = () => {
    setOnboardingSkipped(true);
    saveSessionId(null);
    router.push("/");
  };

  const skipButton = (
    <button type="button" disabled={busy} onClick={skip} className="self-start text-muted underline">
      Skip for now
    </button>
  );

  const primary =
    "rounded-button bg-saffron px-5 py-3 font-bold text-ink disabled:opacity-50 disabled:cursor-not-allowed";

  return (
    <section className="flex flex-col gap-4 pb-4">
      {step === 1 ? (
        <>
          <div>
            <h2 className="m-0 text-xl">Pick cuisines you love</h2>
            <p className="m-0 mt-1 text-muted">Choose at least one. We use them to pick dishes you will like.</p>
          </div>
          {problem && <ProblemBanner problem={problem} onRetry={retry} />}
          {tiles === null && !problem && <p className="text-muted">Loading cuisines…</p>}
          {tiles !== null && tiles.length === 0 && <p className="text-muted">No cuisines are available yet.</p>}
          <ul
            className={`m-0 grid list-none gap-3 p-0 ${layoutClass(layout, "grid-cols-2", "grid-cols-2 md:grid-cols-4 xl:grid-cols-5")}`}
          >
            {(tiles ?? []).map((t) => {
              const on = selected.includes(t.cuisine);
              const label = cuisineLabel(t.cuisine);
              return (
                <li
                  key={t.cuisine}
                  className={`relative overflow-hidden rounded-card bg-surface pb-2 ring-2 [&_a]:relative [&_a]:z-10 [&_a:focus-visible]:outline-offset-[-2px] ${
                    on ? "ring-saffron" : "ring-transparent hover:ring-saffron/50"
                  }`}
                >
                  <Photo dish={tileAsDish(t)} />
                  <span className="block px-2 pt-1 text-sm font-bold">{label}</span>
                  <button
                    type="button"
                    aria-pressed={on}
                    aria-label={label}
                    onClick={() => toggleTile(t.cuisine)}
                    className="absolute inset-0 rounded-card focus-visible:outline-offset-[-4px]"
                  />
                </li>
              );
            })}
          </ul>
          <button type="button" className={primary} disabled={selected.length === 0 || busy} onClick={saveFavorites}>
            Continue
          </button>
          {skipButton}
        </>
      ) : (
        <>
          <div>
            <h2 className="m-0 text-xl">Anything to leave out?</h2>
            <p className="m-0 mt-1 text-muted">Pick ingredients you never want to see. You can change this later.</p>
          </div>
          {problem && <ProblemBanner problem={problem} onRetry={retry} />}
          <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
            {COMMON_DISLIKES.map((c) => {
              const on = chips.includes(c);
              return (
                <li key={c}>
                  <button
                    type="button"
                    aria-pressed={on}
                    onClick={() => toggleChip(c)}
                    className={`rounded-full px-4 py-2 text-sm ring-2 ${
                      on ? "bg-surface font-bold ring-saffron" : "bg-surface ring-transparent"
                    }`}
                  >
                    {c}
                  </button>
                </li>
              );
            })}
          </ul>
          <div className="flex gap-3">
            <button type="button" className={primary} disabled={busy} onClick={finish}>
              Finish
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={useDemo}
              className="rounded-button bg-surface px-5 py-3 font-bold text-ink"
            >
              Use demo profile
            </button>
          </div>
          {skipButton}
        </>
      )}
    </section>
  );
}
