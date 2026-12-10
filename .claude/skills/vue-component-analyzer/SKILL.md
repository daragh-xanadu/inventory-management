---
name: vue-component-analyzer
description: Analyse Vue 3 single-file components for performance problems and code-reuse opportunities, then produce a ranked, evidence-backed report and offer to apply the fixes the user picks. Use this whenever someone asks to review, audit, analyse, optimise, speed up, clean up, refactor or "find duplication" in Vue components, views or .vue files, asks why a Vue page is slow or re-renders too much, wants to know what could become a shared component or composable, or asks what to refactor first in a Vue frontend. Also use it for a single component ("look at Dashboard.vue, anything we should improve?"), even when the user doesn't say "performance" or "reuse". Not for backend code, or for building a new feature from scratch.
---

# Vue component analyzer

Analyse Vue 3 components and report the optimisations that are worth doing, with evidence, so the user can decide what to change. The value is in the judgement: a short list of real, verified findings ranked by impact beats a long list of generic Vue tips. A report padded with "consider using computed" on code that renders once teaches the reader to ignore it.

This skill **reports first and changes nothing** until the user chooses which suggestions to apply.

## Workflow

### 1. Establish scope and conventions

- Work out what to analyse from the request: one file, a folder, or the whole frontend. If it's unclear, default to the app's `src/` directory and say so.
- Read the project's instructions files (CLAUDE.md at the root and in the client folder, if present). They state conventions your suggestions must respect. For example, one component style over another, how keys should be chosen, or that `.vue` changes must be delegated to a particular agent. A suggestion that breaks the project's own rules is a bad suggestion.
- Note what shared code already exists (`utils/`, `composables/`, base components). Reuse findings should point at those homes, not invent new ones beside them.

### 2. Run the inventory script

```bash
python3 <this-skill-dir>/scripts/inventory.py <path-to-src-or-files>
```

Add `--json` for machine-readable output. It reports, per file:
- sizes of the template, script and style blocks, and which component style is used;
- risky `v-for` keys;
- components used in a template but never registered;
- array operations inside interpolations;
- listeners and timers without cleanup;
- deep watchers;
- back-to-back awaited API calls;
- leftover `console.log` calls;
- function names defined in more than one file.

Treat its output as **leads, not findings**. It works by pattern matching, so it misses things (methods called in templates, duplicated markup, watchers that should be computeds) and flags things that are fine (an index key on a static list, a one-shot `setTimeout`). It just tells you where to read first.

### 3. Read the code and confirm each finding

Read [references/checklist.md](references/checklist.md) for what to look for in each category, why it matters, and what is usually *not* worth reporting. Then read the components, starting with the largest files and those with the most signals.

For each candidate finding:
- **Confirm it by reading the code.** For duplicates, open each copy and compare the bodies: same name with different behaviour is not a duplicate. For performance, check how often the code actually runs. Is it inside a `v-for`? On a list of 10 rows or 1,000?
- **Look past the script's coverage:**
  - methods called from the template that filter or sort;
  - watchers that set one ref from another;
  - modal and card markup copied between components;
  - the same `loading`/`error` fetch boilerplate in several places;
  - independent requests awaited in series;
  - formatting done several different ways.
- **Drop it if you can't point at a specific line and say what goes wrong.**

If you find a real bug along the way (a component that's never registered, a handler `setup()` doesn't return, a date that displays a day early), report it at the top. The user asked about optimisation, but they'd want to know their Create button does nothing.

### 4. Rank

Give each finding an impact level and order the report by it:

- **High:** a user-visible bug or a measurable cost. Examples:
  - work repeated per row in large lists or on every keystroke;
  - a leak on each route visit;
  - the same logic duplicated in five or more places, where a bug fix has to be repeated in each.
- **Medium:** a real cost, but bounded. Examples:
  - duplication in two to four places;
  - a component doing several unrelated jobs;
  - requests in series that could run in parallel.
- **Low:** worth doing when the file is next touched, such as small consistency issues.

Also say how much work each fix is (Small: under an hour; Medium: about half a day; Large: more), and how sure you are, when you can't be sure without running the app.

### 5. Write the report

Use this structure. Keep the language plain: the reader may be a developer, or a product owner deciding what to prioritise.

```markdown
# Vue component analysis: <scope>

<2-3 sentences: what was analysed (file count), the headline (e.g. "one real bug, three high-value reuse opportunities, performance is fine for the current data sizes"), and the single change you'd make first.>

## Fix first
<Only if there are correctness bugs. Same format as findings below.>

## Findings

### 1. <Short title saying what to change> (High impact, Small effort)
**Where:** `path/File.vue:123`, `path/Other.vue:45` (list every location for duplication)
**What's happening:** <what the code does now, concretely>
**Why it matters here:** <the cost in this codebase, e.g. "runs for each of the 250 order rows on every filter change", "7 copies; the UTC date bug fixed in one is still in the other 6">
**Suggested change:** <the concrete change: target file, function or component name and signature, a short code sketch if it helps>

### 2. ...

## Checked and fine
<A few lines on things the inventory flagged or that a reader might expect, which you checked and decided not to change, and why. E.g. "Index keys in Reports.vue are on static, read-only tables: harmless." This shows the analysis was done, and stops someone "fixing" them later.>

## What I'd do next
<Numbered list of the findings in the recommended order, grouped where one change unlocks another (e.g. create the shared util before migrating the callers).>
```

Aim for the 5-12 findings that matter. If there are more, list the remainder in one line each under "Smaller items". Every finding needs at least one `file:line`.

### 6. Offer the fixes and stop

End by asking which findings to apply, by number. Make no edits until the user answers. Analysis is cheap and reversible, and edits across many components are not.

When the user picks items:
- Follow the project's delegation rules. If its instructions say `.vue` work goes to a specific agent (such as `vue-expert`), hand each change to that agent with a brief containing:
  - the finding;
  - the target design (file names and signatures);
  - every file to migrate;
  - how to verify it.
- Order the work so shared pieces land first (the util or composable, then the callers).
- Verify afterwards: build the app, run any tests, and if a browser tool is available, load the affected pages and check the console is clean. Report what was verified and what wasn't.
