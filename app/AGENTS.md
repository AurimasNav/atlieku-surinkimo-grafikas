This is an Expo/React Native mobile application. Prioritize mobile-first patterns, performance, and cross-platform compatibility.

## Expo has changed — do not trust your training data

Expo ships breaking changes every SDK release. APIs you remember are likely renamed, moved, or removed. Before writing any code that touches an Expo, EAS, or React Native API:

1. Read the major version of the `expo` package in `package.json`.
2. Fetch the matching versioned docs: `https://docs.expo.dev/versions/v<major>.0.0/`
3. For anything else, fetch https://docs.expo.dev/llms.txt — an index of all Expo docs with corrections to common LLM misconceptions. Follow its links to the specific page you need; never answer from memory.

## Commands

Use `bunx` instead of `npx` if the project uses bun (`bun.lock` present).

```bash
npx expo install <package>  # ALWAYS use instead of npm/yarn/pnpm/bun add — resolves SDK-compatible versions
npx expo start              # start the dev server
npx expo lint               # lint
npx tsc --noEmit            # typecheck
npx expo-doctor             # diagnose dependency and config issues
npx expo install --fix      # fix incompatible package versions
```

Run lint and typecheck before declaring any task done.

## Deprecations

When lint, a build, a dependency update or Play Console reports a deprecation, trace it to
the caller. Fix every app-owned use you find in the same change, including config plugins.
Use the supported replacement for the installed SDK, test the affected behavior and rerun
the check that reported it. Keep `@typescript-eslint/no-deprecated` enabled.

For dependency or generated code, check for a compatible upstream fix. If one is available,
apply it and verify a release build. Otherwise record the owner, affected version, impact
and recheck trigger in `docs/releasing.md`. Revisit those entries on SDK or dependency
upgrades. Avoid broad suppressions, edits to generated files and recurring CI alerts for
warnings only upstream can fix.

## Navigation & Routing

- Use **Expo Router** for all navigation. Routes live in `src/app/` — every file there is a screen, `_layout.tsx` files define navigators. Keep non-route code (components, hooks, utils) outside `src/app/`.
- Import `Link`, `router`, and `useLocalSearchParams` from `expo-router`.
- Docs: https://docs.expo.dev/router/introduction.md

## Building and releasing

Keep native symbols in every Android release. When Play Console reports missing symbols,
inspect the signed AAB for that version with `scripts/native_symbols.py`. Preserve the release
check before upload. Resolve new gaps by building from source or obtaining matching symbols.
Only exempt a specific library after verifying its upstream binary is stripped and documenting
why its exact symbols are unavailable. Remove exemptions when upstream provides symbols.
Never reuse symbols from a different build or package stripped libraries as symbols.

This project doesn't use EAS. Releases are built, signed and uploaded to Google Play by
`.github/workflows/release.yml` on GitHub Actions (`npx expo prebuild` + Gradle), with release
signing added by `plugins/with-release-signing.js`. See `docs/releasing.md`.

## Rules

- If `ios/` and `android/` directories do not exist, they are generated (Continuous Native Generation). Never create or edit them by hand — configure native behavior in `app.json` and config plugins.
- Expo Go only includes its bundled native modules. After adding a library with native code, the app needs a development build: `npx expo run:ios|android` locally.
- Prefer recommended Expo modules over third-party libraries, and check your available skills before adding dependencies. Docs: https://docs.expo.dev/versions/latest/index.md
