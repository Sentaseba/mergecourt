# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
from genlayer import *
import json
from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# MergeCourt — an escrow court for open-source bounties.
#
# Bounty escrows pay out when a pull request is merged, but today the payer
# (or a centralized platform) is the one who says "yes, it merged". That is
# the trust problem: the party holding the money also certifies the trigger.
#
# MergeCourt removes that party. Anyone asks the court to judge a GitHub
# pull request; the contract reads the PR's live state from GitHub's public
# REST API (keyless for public repos), reduces it to one verdict, and
# GenLayer validators must independently re-fetch and agree on the reduced
# facts before anything is stored. The stored verdict is a public,
# queryable judgment an escrow can gate release on:
#   MERGED          -> release the bounty
#   CLOSED_UNMERGED -> refund / re-open the bounty
#   OPEN            -> wait; re-judge later
#   NOT_FOUND       -> no such PR (or private); never treated as failure
# No LLM is used anywhere: the non-deterministic input is an authoritative
# API document, reduced deterministically. Consensus is over the reduced
# facts only (Equivalence Principle), never the raw payload.
# ---------------------------------------------------------------------------

GITHUB_API = "https://api.github.com/repos"
VERDICTS = ("MERGED", "CLOSED_UNMERGED", "OPEN", "NOT_FOUND")
PURPOSE = (
    "MergeCourt is an escrow court for open-source bounties. It reads a "
    "GitHub pull request's live state from GitHub's public API and records "
    "a validator-consensus verdict - MERGED, CLOSED_UNMERGED, OPEN or "
    "NOT_FOUND - that anyone can query, for example to release a bounty "
    "escrow only when the work has been judged merged."
)


class MergeCourt(gl.Contract):
    total_judgments: u256
    verdicts: TreeMap[str, str]

    def __init__(self):
        self.total_judgments = u256(0)

    # -- helpers -----------------------------------------------------------
    def _clean(self, s: str) -> str:
        return s.strip().strip('"').strip("'").strip()

    def _key(self, owner: str, repo: str, number: int) -> str:
        return owner.lower() + "/" + repo.lower() + "#" + str(number)

    def _valid_name(self, s: str) -> bool:
        if len(s) == 0 or len(s) > 100:
            return False
        for ch in s:
            if not (ch.isalnum() or ch in "-_."):
                return False
        return True

    def _tx_timestamp(self) -> int:
        try:
            raw = gl.message_raw.get("datetime")
            if raw:
                dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return int(dt.timestamp())
        except Exception:
            pass
        return 0

    def _reduce(self, payload) -> dict:
        reduced = {
            "verdict": "NOT_FOUND", "state": "", "merged": False,
            "merged_at": "", "merge_commit_sha": "", "author": "",
            "base_ref": "", "title": "", "html_url": "",
        }
        if not isinstance(payload, dict) or "state" not in payload:
            return reduced
        state = str(payload.get("state", "")).strip().lower()
        merged = payload.get("merged") is True
        reduced["state"] = state
        reduced["merged"] = merged
        reduced["merged_at"] = str(payload.get("merged_at") or "")
        reduced["merge_commit_sha"] = str(payload.get("merge_commit_sha") or "")
        user = payload.get("user")
        if isinstance(user, dict):
            reduced["author"] = str(user.get("login") or "")
        base = payload.get("base")
        if isinstance(base, dict):
            reduced["base_ref"] = str(base.get("ref") or "")
        reduced["title"] = str(payload.get("title") or "")[:200]
        reduced["html_url"] = str(payload.get("html_url") or "")
        if merged:
            reduced["verdict"] = "MERGED"
        elif state == "closed":
            reduced["verdict"] = "CLOSED_UNMERGED"
        elif state == "open":
            reduced["verdict"] = "OPEN"
        return reduced

    def _fetch_and_reduce(self, owner: str, repo: str, number: int) -> dict:
        url = f"{GITHUB_API}/{owner}/{repo}/pulls/{number}"
        try:
            body = gl.nondet.web.render(url, mode="text")
        except Exception:
            # Non-2xx (404 unknown/private PR, rate limit) raises on this
            # runner. A failed read proves nothing about the PR: NOT_FOUND.
            return self._reduce(None)
        if body is None:
            return self._reduce(None)
        try:
            payload = json.loads(str(body))
        except Exception:
            return self._reduce(None)
        return self._reduce(payload)

    # -- write -------------------------------------------------------------
    @gl.public.write
    def judge_pull_request(self, owner: str, repo: str, number: u256) -> str:
        owner = self._clean(owner)
        repo = self._clean(repo)
        if not self._valid_name(owner) or not self._valid_name(repo):
            raise gl.vm.UserError("owner/repo must be plain GitHub names")
        n = int(number)
        if n <= 0:
            raise gl.vm.UserError("number must be a positive PR number")
        key = self._key(owner, repo, n)

        def leader_fn() -> dict:
            return self._fetch_and_reduce(owner, repo, n)

        def validator_fn(leader_result) -> bool:
            if not isinstance(leader_result, gl.vm.Return):
                return False
            data = leader_result.calldata
            if not isinstance(data, dict) or data.get("verdict") not in VERDICTS:
                return False
            # Self-consistency: the leader's verdict must follow from its
            # own reduced facts (steward rule learned on SkySettle).
            if data.get("merged") is True and data.get("verdict") != "MERGED":
                return False
            if data.get("verdict") == "MERGED" and data.get("merged") is not True:
                return False
            try:
                mine = self._fetch_and_reduce(owner, repo, n)
            except Exception:
                return False
            for field in ("verdict", "state", "merged", "merge_commit_sha", "author"):
                if mine.get(field) != data.get(field):
                    return False
            return True

        outcome = gl.vm.run_nondet_unsafe(leader_fn, validator_fn)
        record = {
            "repo": owner + "/" + repo, "number": n,
            "verdict": outcome["verdict"], "state": outcome["state"],
            "merged": outcome["merged"], "merged_at": outcome["merged_at"],
            "merge_commit_sha": outcome["merge_commit_sha"],
            "author": outcome["author"], "base_ref": outcome["base_ref"],
            "title": outcome["title"], "html_url": outcome["html_url"],
            "judged_by": str(gl.message.sender_address),
            "judged_at": self._tx_timestamp(),
        }
        record_json = json.dumps(record)
        self.verdicts[key] = record_json
        self.total_judgments = self.total_judgments + u256(1)
        return record_json

    # -- views -------------------------------------------------------------
    @gl.public.view
    def get_verdict(self, owner: str, repo: str, number: u256) -> str:
        key = self._key(self._clean(owner), self._clean(repo), int(number))
        try:
            return self.verdicts[key]
        except Exception:
            raise gl.vm.UserError("No verdict recorded for this pull request yet")

    @gl.public.view
    def get_total_judgments(self) -> u256:
        return self.total_judgments

    @gl.public.view
    def get_purpose(self) -> str:
        return PURPOSE
