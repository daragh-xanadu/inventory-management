# Vue 3 component checklist

What to look for, why it matters, how to confirm it, and the usual fix. Each entry says what *real* impact looks like, so you can tell a finding worth reporting from a pattern that only looks suspicious.

Contents:
1. Correctness problems found along the way
2. Performance
3. Code reuse
4. Consistency
5. Things that are usually NOT worth reporting

---

## 1. Correctness problems found along the way

These aren't optimisations, but if you find one, report it first. A broken feature matters more than a slow one.

**Component used but never registered.** Vue renders an unknown tag as an empty custom element and only warns in the console, so the feature silently does nothing (for example a button that opens a modal that doesn't exist).
- Confirm: the tag is not imported (`<script setup>`), not in `components: {}`, and not registered globally in `main.js`. Check that the file exists.
- Fix: create or import the component, or remove the dead usage.

**Properties the template uses but `setup()` doesn't return** (Options API with `setup()`). The template can't see them, so handlers silently do nothing. Vue warns "Property X was accessed during render but is not defined".
- Confirm: grep the template for each event handler and binding and check that it's in the `return {}`.

**Date strings parsed as UTC and shown in local time.** `new Date('2026-12-20')` is UTC midnight, so `toLocaleDateString()` shows the previous day for anyone west of UTC.
- Fix: format with `timeZone: 'UTC'`, or build the date from its year, month and day parts.

## 2. Performance

Rank performance findings by how often the code runs, multiplied by how much it costs each time. A slow function inside a 500-row `v-for` matters. The same function in a header that renders once doesn't.

**v-for keys**
- *Missing `:key`, or keyed by the loop index, on a list that can reorder, filter, insert or delete.* Vue patches the DOM by position, so component state, input values and transitions end up attached to the wrong row.
- *Why the index is sometimes fine:* if the list is static, display-only and has no stateful children (plain text cells), an index key causes no visible bug. Report it as low priority, or not at all, and say why.
- *Fix:* use a stable unique field (`id`, `sku`, `month`).

**`v-if` and `v-for` on the same element.** In Vue 3, `v-if` is evaluated first, so it can't see the loop variable. This is usually a bug as well as a performance problem.
- *Fix:* filter in a `computed`, or move the `v-if` onto a wrapping `<template>`.

**Derived data computed in the template or in methods.**
- `{{ items.filter(...).length }}`, or a method that sorts or filters and is called from the template, reruns on every render of the component, including renders unrelated to that data.
- A `computed` is cached until its dependencies change.
- *Report it when:* the operation is over a list or is called inside a `v-for`.
- *Fix:* move it to a `computed`. For per-row values, precompute a mapped array in a computed instead of calling a function per row.

**Watchers doing a computed's job.** A `watch` that sets one ref from another ref is a computed written the long way. It's also a render behind, and easy to get out of sync.

**Deep watchers on large objects.** `deep: true` walks the whole object graph on every change.
- *Report it when:* the watched value is a large array or a nested API response.
- *Fix:* watch a specific getter (`() => filters.value.category`), or the identity of the array if it's replaced rather than mutated.

**Large, never-mutated data made deeply reactive.** Wrapping a big API response in `ref()` makes every nested object a reactive proxy.
- *Report it when:* the data is large (hundreds of rows or more), only replaced wholesale and never mutated in place.
- *Fix:* `shallowRef`, or `markRaw` / `Object.freeze` on the payload. Check nothing mutates nested fields first, or the UI will stop updating.

**Network calls**
- *Independent requests awaited one after another:* they add up their latencies. Use `Promise.all`.
- *Requests fired by a watcher on every keystroke:* add a debounce.
- *Requests a filter change can fire out of order:* a stale response can overwrite a fresh one. Track the latest request, or use `AbortController`.
- *The same endpoint fetched by several components on one page:* hoist it into a composable or the parent.

**Listeners and timers that outlive the component**
- `window.addEventListener` or `setInterval` without matching cleanup in `onUnmounted` / `beforeUnmount` leaks the listener, and the closure keeps the component alive. This is a real leak each time a route is mounted.
- A short one-shot `setTimeout` (for example closing a dropdown on blur) is normally harmless. Mention it only if the callback touches state that may be gone.

**Toggling: `v-if` vs `v-show`.** `v-if` destroys and recreates the subtree, which is right for rarely shown content. Something toggled often (tabs, a panel opened repeatedly) that is expensive to mount is better with `v-show`. Only report this when the subtree is heavy *and* toggled often.

**Heavy components loaded eagerly.**
- Route views can be lazy: `component: () => import('./views/Reports.vue')`.
- Big modals and charts that are rarely opened can use `defineAsyncComponent`.
- *Report it when:* the component is large and not on the first screen.

**Debug logging in hot paths.** `console.log` inside a formatter or a render-time function prints on every render and slows rendering with devtools open. In production it's noise, and it can leak data. Keep `console.error` in `catch` blocks.

**Very long lists.** Only with more than a few hundred rows rendered at once: consider pagination or virtual scrolling. Below that, don't suggest it.

## 3. Code reuse

Reuse findings are about maintenance cost: one bug fixed in one place instead of seven. Count the copies, and check they really do the same thing before calling them duplicates. Two `formatDate` functions with different output formats aren't duplicates, though they may be a consistency finding.

**The same helper defined in several components** (formatters, status-to-class maps, translation lookups).
- Compare the function bodies. If they match, or differ only by accident, propose one function in `utils/` (pure functions) or a composable (if it needs reactive state such as the current locale).
- Name the target file, the function signature and every file that should import it.
- If the copies differ in behaviour, say which behaviour should win, or flag it as a question.

**Repeated component shells.** The same overlay, header, close button and footer markup and CSS copied across modals, or the same card or table layout across views.
- *Fix:* propose a base component with slots (for example `BaseModal` with `header`, `default` and `footer` slots), plus a migration order.
- Estimate how many lines of template and style it removes.

**Repeated stateful logic.** The same `loading` / `error` / `try`-`catch` fetch pattern, the same click-outside dropdown logic, or the same filter wiring in several components.
- *Fix:* a composable such as `useAsyncData(fn)` or `useClickOutside(el, cb)`. Show its API in a few lines.

**Oversized components.** Line count alone isn't the problem. A component doing several unrelated jobs is: a page that holds five independent widgets, each with its own data and modals.
- *Fix:* propose a split along those responsibilities, naming each child component and what moves into it (template, state, styles).
- Skip splits that would only shuffle code into props-heavy children.

**Repeated CSS across scoped styles.** The same badge, button or table rules pasted into many `<style scoped>` blocks.
- *Fix:* shared classes in a global stylesheet or CSS variables, or the base component above.
- Only report this if it's substantial (a block repeated three or more times, not a single shared colour).

## 4. Consistency

Report these briefly and only when they cost something real (confusion, harder reuse).

- **Mixed component styles in one codebase** (Options API, `setup()` returning an object, `<script setup>`). Say what the project's own instructions (CLAUDE.md) prefer. Suggest converting only files that are being touched anyway: a big-bang rewrite is rarely worth it.
- **Hard-coded user-facing strings** in an app that has an i18n system.
- **Formatting done several different ways** (currency or dates formatted inline in some views, and through a utility in others). This is how bugs like inconsistent decimals happen.

## 5. Things that are usually NOT worth reporting

Leave these out unless you have specific evidence. Reporting them buries the findings that matter.

- **Micro-optimisations without a hot path:** inline arrow functions in templates, object literals passed as props, `v-once` on small static text. The Vue 3 compiler already hoists static content and caches handlers.
- **"Use `computed` instead of a method"** for a cheap expression rendered once.
- **Splitting a component that is long but single-purpose and easy to follow.**
- **Generic advice not tied to a line of this code** ("consider using Pinia", "add unit tests"), unless the code shows a concrete problem it would solve.
