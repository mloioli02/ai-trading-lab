# GitHub publishing history

**Phase 3 update, December 16, 2026.** The GitHub app now has repository access. The original two local commits were published through the connector on `codex/paper-trading-foundation`. Their file trees match exactly. GitHub generated new commit metadata and IDs. The original local branch retains the original commits. Phase 3 builds on the published history on `codex/phase-3`. Local HTTPS credentials are separate from app permissions. Avoid pushing the divergent original branch over the published branch.

| Phase | Original local commit | Published commit |
| --- | --- | --- |
| 1 | `f6ad194` | [3efa3dd](https://github.com/mloioli02/ai-trading-lab/commit/3efa3dd964704fa46431f22365aad54f48424391) |
| 2 | `c1f6177` | [2925258](https://github.com/mloioli02/ai-trading-lab/commit/29252589f4bd671c914b8218a007298d9bf2de93) |

## Original Phase 2 diagnosis

Checked December 16, 2026. The checkout points at `https://github.com/mloioli02/ai-trading-lab.git`. The connected user has repository push and admin rights. The GitHub App installation is limited to selected repositories and its list excludes this repository. That explains the connector's earlier HTTP 403. Independently, the previous HTTPS push could not obtain a username. Git is configured for the macOS Keychain helper, and GitHub CLI was absent during the check.

Choose the path you plan to use. App access and command-line Git credentials are independent. No access settings were changed and no push was attempted in Phase 2.

## Allow the GitHub connector to write

1. Sign in to GitHub as `mloioli02`. Open [the existing app installation](https://github.com/settings/installations/169648976). Alternatively open **Settings → Applications → Installed GitHub Apps → Configure** for the connected app.
2. Under **Repository access**, keep **Only select repositories**. Add **mloioli02/ai-trading-lab** with **Select repositories**. Keep the other selection intact and click **Save**.
3. Review **Repository permissions**. Verify **Contents** has read and write access. If GitHub shows a pending permissions update, review it before accepting. Repository selection alone cannot grant a scope the app does not request.
4. Refresh the connector's repository list and verify this exact repository appears. If it remains absent, reconnect the correct GitHub account. A successful read of a public README alone does not verify write access.

See [GitHub's installation instructions](https://docs.github.com/en/apps/using-github-apps/reviewing-and-modifying-installed-github-apps).

## Authenticate Git for future changes

Use these commands for future changes on the Phase 3 branch. Install [GitHub CLI](https://cli.github.com/) if needed. On macOS with Homebrew, run `brew install gh`. From the checkout root run

```sh
gh auth login --hostname github.com --git-protocol https --web
gh auth setup-git --hostname github.com
gh auth status --hostname github.com
git remote get-url origin
git status --short --branch
git fetch origin
git log --oneline origin/main..HEAD
git push --dry-run origin HEAD:refs/heads/codex/phase-3
```

In the browser, authenticate as `mloioli02`. Confirm the remote URL above, the branch `codex/phase-3`, and the commits to publish. If the dry run succeeds, publish and compare the two printed commit IDs.

```sh
git push --set-upstream origin codex/phase-3
git rev-parse HEAD
git ls-remote origin refs/heads/codex/phase-3
```

A dry run cannot guarantee that every server-side rule will pass. If the remote branch has diverged, inspect its history before proceeding. Do not force-push. Leave `main` unchanged. Never paste credentials in chat or commit tokens. See [GitHub's HTTPS authentication instructions](https://docs.github.com/en/get-started/git-basics/caching-your-github-credentials-in-git).
