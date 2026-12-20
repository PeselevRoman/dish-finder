"""End-to-end smoke test of the helper's API flow against running services.

Needs Postgres, Catalog, Profile and Recommender running (the recommender also calls Bedrock, about
$0.02 per run). It RESETS the demo profile (favorites, hard preferences, orders).

    uv run --project services/recommender python scripts/e2e_smoke.py \
        --recommender http://localhost:8003 --profile http://localhost:8002

Exit code 0 when every step passes, 1 otherwise (the failed steps are printed).
"""

import argparse
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

TIMEOUT = 30.0  # an agent call can take a few seconds


@dataclass
class StepResult:
    name: str
    ok: bool
    detail: str = ""


RESULTS: list[StepResult] = []


# app/agent/graph.py NOTHING_TO_ASK_MESSAGE: the agent's answer when it has no useful question.
NOTHING_TO_ASK = "Nothing useful to ask right now."


def reset() -> None:
    RESULTS.clear()


def check_step(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append(StepResult(name, ok, detail))
    suffix = f" ({detail})" if detail and ok else ""
    print(f"{'ok  ' if ok else 'FAIL'} {name}{suffix if ok else f': {detail}'}")


def summary() -> int:
    failed = [r for r in RESULTS if not r.ok]
    print(f"\n{len(RESULTS) - len(failed)} of {len(RESULTS)} steps passed")
    for r in failed:
        print(f"FAIL {r.name}: {r.detail}")
    return 0 if RESULTS and not failed else 1


LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def is_local(url: str) -> bool:
    return urlparse(url).hostname in LOCAL_HOSTS


def wait_for_stack(
    rec: str,
    prof: str,
    client: httpx.Client,
    seconds: float,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> bool:
    """Poll both /health endpoints until each answers 200, or `seconds` have passed."""
    deadline = clock() + seconds
    while True:
        ok = True
        for base in (rec, prof):
            try:
                ok = ok and client.get(f"{base.rstrip('/')}/health").status_code == 200
            except httpx.HTTPError:
                ok = False
        if ok:
            return True
        if clock() >= deadline:
            return False
        sleep(5.0)


class Abort(Exception):
    """A step the rest of the flow depends on failed."""


class Smoke:
    def __init__(self, recommender: str, profile: str, client: httpx.Client) -> None:
        self.rec = recommender.rstrip("/")
        self.prof = profile.rstrip("/")
        self.http = client

    def call(
        self, name: str, method: str, url: str, expect: int, json: Any = None, need: bool = True
    ) -> dict | None:
        """One request. Records the step; returns the JSON body (or {} for 204), None on failure."""
        try:
            resp = self.http.request(method, url, json=json)
        except httpx.HTTPError as exc:
            check_step(name, False, f"{type(exc).__name__}")
            if need:
                raise Abort(name) from exc
            return None
        if resp.status_code != expect:
            check_step(
                name, False, f"status {resp.status_code}, wanted {expect}: {resp.text[:200]}"
            )
            if need:
                raise Abort(name)
            return None
        check_step(name, True, str(resp.status_code))
        return resp.json() if resp.content else {}

    def suggestions_after(self, sid: str, name: str, body: dict | None = None) -> dict:
        """Ask for suggestions; if the agent asks a question on its own, skip it and ask again."""
        out = self.call(name, "POST", f"{self.rec}/sessions/{sid}/suggestions", 200, body or {})
        assert out is not None
        if out["kind"] == "question":
            tag = out["question"]["tag"]
            out = self.call(
                f"{name}: skip the agent's question",
                "POST",
                f"{self.rec}/sessions/{sid}/answers",
                200,
                {"tag": tag, "answer": "skip"},
            )
            assert out is not None
        return out

    def run(self) -> None:
        for service, url in (("recommender", self.rec), ("profile", self.prof)):
            self.call(f"{service} health", "GET", f"{url}/health", 200)

        self.call("reset profile", "POST", f"{self.prof}/profile/reset", 204)
        profile = self.call("profile is empty after reset", "GET", f"{self.prof}/profile", 200)
        assert profile is not None
        check_step(
            "no favorites or preferences left",
            not profile["favorites"] and not profile["preferables"],
            str(profile["preferables"])[:80],
        )
        self.call(
            "set favorite cuisines",
            "PUT",
            f"{self.prof}/profile/favorite-cuisines",
            200,
            {"cuisines": ["thai", "italian"]},
        )

        session = self.call(
            "create session (vegetarian)",
            "POST",
            f"{self.rec}/sessions",
            201,
            {"required_tags": ["diet:vegetarian"]},
        )
        assert session is not None
        sid = session["id"]
        first = self.suggestions_after(sid, "first suggestions")
        dishes = first["suggestions"]
        check_step("suggestions are not empty", bool(dishes), f"{len(dishes)} dishes")
        if not dishes:
            raise Abort("first suggestions")
        check_step(
            "every suggestion is vegetarian",
            all("vegetarian" in d["tags"].get("diet", []) for d in dishes),
            ", ".join(d["name"] for d in dishes),
        )
        check_step("every suggestion has a reason", all(d["reason"].strip() for d in dishes), "")
        check_step("no dish is shown twice", len({d["id"] for d in dishes}) == len(dishes), "")
        favorite, other = dishes[0], dishes[-1]

        self.call(
            "set a favorite dish",
            "PUT",
            f"{self.prof}/profile/favorites",
            200,
            {"dish_ids": [favorite["id"]]},
        )
        thumb = self.call(
            "thumb up the first dish",
            "POST",
            f"{self.rec}/sessions/{sid}/feedback",
            200,
            {"dish_id": favorite["id"], "rating": "up"},
        )
        assert thumb is not None
        check_step(
            "the thumb is saved to the long-term profile",
            thumb["learning"] == "saved",
            thumb["learning"],
        )
        shown = {d["id"] for d in dishes}
        check_step(
            "the next set repeats no shown dish",
            not shown & {d["id"] for d in thumb["suggestions"]},
            "",
        )

        text = self.call(
            "free text: something spicy",
            "POST",
            f"{self.rec}/sessions/{sid}/suggestions",
            200,
            {"free_text": "something spicy"},
        )
        assert text is not None
        check_step(
            "free text gives dishes or a clear message",
            bool(text["suggestions"]) or bool(text["message"]),
            str(text["message"]),
        )

        ask = self.call(
            "ask me a question",
            "POST",
            f"{self.rec}/sessions/{sid}/suggestions",
            200,
            {"ask": True},
        )
        assert ask is not None
        if ask["kind"] == "question":
            answered = self.call(
                "answer the question with skip",
                "POST",
                f"{self.rec}/sessions/{sid}/answers",
                200,
                {"tag": ask["question"]["tag"], "answer": "skip"},
            )
            assert answered is not None
            check_step("skip returns dishes", answered["kind"] == "suggestions", answered["kind"])
        else:
            nothing = ask["kind"] == "suggestions" and ask.get("message") == NOTHING_TO_ASK
            check_step(
                "the agent asked a question, or had nothing to ask",
                nothing,
                f"kind was {ask['kind']}",
            )

        relaxed = self.call("relax the session", "POST", f"{self.rec}/sessions/{sid}/relax", 200)
        assert relaxed is not None
        check_step("relax keeps the same session", relaxed["id"] == sid, "")

        order = self.call(
            "order a shown dish",
            "POST",
            f"{self.rec}/sessions/{sid}/orders",
            201,
            {"dish_id": other["id"]},
        )
        assert order is not None
        check_step("the order is for that dish", order["dish_id"] == other["id"], "")

        fresh = self.call(
            "create a new session after the order", "POST", f"{self.rec}/sessions", 201, {}
        )
        assert fresh is not None
        check_step("the new session is a different session", fresh["id"] != sid, "")
        again = self.suggestions_after(fresh["id"], "suggestions in the new session")
        debug = self.call(
            "debug view of the new session", "GET", f"{self.rec}/sessions/{fresh['id']}/debug", 200
        )
        assert debug is not None
        check_step(
            "the old session's shown dishes were not carried over",
            debug["shown_count"] == len(again["suggestions"]),
            f"shown {debug['shown_count']}, returned {len(again['suggestions'])}",
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--recommender", required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument(
        "--yes-reset",
        action="store_true",
        help="required when a URL is not on this machine: the run RESETS the demo profile there",
    )
    parser.add_argument(
        "--wait",
        type=float,
        default=0.0,
        metavar="SECONDS",
        help="first wait up to this long for both services to answer /health (after a wake)",
    )
    args = parser.parse_args(argv)
    if not (is_local(args.recommender) and is_local(args.profile)) and not args.yes_reset:
        print(
            "Refusing to run: a URL is not on this machine and this run resets the demo profile "
            "there. Add --yes-reset if that is what you want."
        )
        return 2
    reset()
    with httpx.Client(timeout=TIMEOUT) as client:
        if args.wait > 0 and not wait_for_stack(args.recommender, args.profile, client, args.wait):
            print(f"The services did not answer /health within {args.wait:.0f} s.")
            return 1
        try:
            Smoke(args.recommender, args.profile, client).run()
        except Abort as stop:
            print(f"\nstopped after the failed step: {stop}")
        except Exception as exc:  # noqa: BLE001  an odd response shape must still end in a summary
            check_step("unexpected error", False, f"{type(exc).__name__}: {exc}"[:200])
    return summary()


if __name__ == "__main__":
    sys.exit(main())
