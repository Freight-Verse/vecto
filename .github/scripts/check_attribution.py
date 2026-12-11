#!/usr/bin/env python3
"""Fail a pull request that carries agent or bot attribution (AGENTS.md §1).

Inputs:
  --commits FILE  JSON list from `GET /repos/{owner}/{repo}/pulls/{n}/commits`
  --event FILE    the `pull_request` event payload ($GITHUB_EVENT_PATH), for the PR title and body

Exit code 0 when clean, 1 with one line per violation otherwise. Standard library only.
"""

import argparse
import json
import re
import sys

TRAILER_RE = re.compile(
	r"^[ \t]*(co-authored-by|reviewed-by|made-with|generated-by)[ \t]*:",
	re.IGNORECASE | re.MULTILINE,
)
GENERATED_RE = re.compile(
	r"generated (?:with|by)\s+\[?\s*(claude|cursor|copilot|chatgpt|openai|codex|devin|aider|gemini|windsurf)",
	re.IGNORECASE,
)
BOT_EMAIL_RE = re.compile(
	r"(\[bot\]|@anthropic\.com$|@cursor\.(com|sh)$|@openai\.com$|@cognition\.ai$"
	r"|\+copilot@users\.noreply\.github\.com$)",
	re.IGNORECASE,
)


def text_violations(text: str, where: str) -> list[str]:
	"""Attribution trailers or 'Generated with <tool>' lines in a commit message, PR title or body."""
	out = []
	if not text:
		return out
	for m in TRAILER_RE.finditer(text):
		out.append(f"{where}: attribution trailer '{m.group(1)}:'")
	for m in GENERATED_RE.finditer(text):
		out.append(f"{where}: tool attribution '{m.group(0)}'")
	return out


def is_bot_identity(
	name: str | None, email: str | None, login: str | None = None, kind: str | None = None
) -> bool:
	if kind == "Bot":
		return True
	for value in (name, login):
		if value and "[bot]" in value.lower():
			return True
	return bool(email and BOT_EMAIL_RE.search(email.strip()))


def commit_violations(commit: dict) -> list[str]:
	sha = (commit.get("sha") or "")[:10]
	data = commit.get("commit") or {}
	out = []
	for role in ("author", "committer"):
		person = data.get(role) or {}
		account = commit.get(role) or {}
		if is_bot_identity(
			person.get("name"), person.get("email"), account.get("login"), account.get("type")
		):
			out.append(
				f"commit {sha}: {role} '{person.get('name')} <{person.get('email')}>' is a bot or agent"
			)
	out.extend(text_violations(data.get("message") or "", f"commit {sha} message"))
	return out


def check(commits: list[dict], title: str, body: str) -> list[str]:
	out = []
	for commit in commits:
		out.extend(commit_violations(commit))
	out.extend(text_violations(title, "PR title"))
	out.extend(text_violations(body, "PR body"))
	return out


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
	parser.add_argument("--commits", required=True)
	parser.add_argument("--event", required=True)
	args = parser.parse_args(argv)

	with open(args.commits) as f:
		commits = json.load(f)
	with open(args.event) as f:
		pr = json.load(f).get("pull_request") or {}

	violations = check(commits, pr.get("title") or "", pr.get("body") or "")
	if violations:
		print("Attribution check failed (AGENTS.md §1, CONTRIBUTING.md 'AI coding tools'):")
		for v in violations:
			print(f"  - {v}")
		print(
			"Remove the trailers or text, or re-author the commits in your own git identity, then push again."
		)
		return 1
	print(f"Attribution check passed ({len(commits)} commits).")
	return 0


if __name__ == "__main__":
	sys.exit(main())
