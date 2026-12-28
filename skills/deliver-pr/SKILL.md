---
name: deliver-pr
description: "Use when a change is ready to go out: opening or finishing a pull request, merging it, or installing the result."
---

# Deliver a pull request

1. Do only what was approved. Without a yes to merge, stop at a pull request that is ready to merge.
2. Put work that can be reviewed together in one pull request. Split it only for a separate review, a risk or a blocker.
3. Stage only your own files, by name.
4. Fill in the repo's pull request template. Say what changes for the user, how you checked it, what you didn't check, and which review findings you declined.
5. Get the review that `delegate-and-review` describes.
6. Look for merge conflicts before you wait for checks. Read a failing check's log before you change or rerun anything. A required check that is missing has not passed.
7. Before merging, make sure the checks and the review cover the latest commit.
8. After merging, update the local default branch without overwriting anyone's work. Run the repo's install or build step, and check the result where the owner will use it. If something blocks this, say what.
9. For several pull requests, merge in order of dependency and recheck the next one after each merge. A blocked one holds up only those that depend on it.
10. Follow-up work goes on a new branch, never on a merged one.
