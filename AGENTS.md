# ERA bot and Mini App

- Start with `docs/CODEX_HANDOFF.md` and the existing 40 requirements in `docs/AUTONOMOUS_PROGRESS.md`. Read code, history, and pull requests only as needed for the selected requirement.
- Work on one concrete unmet requirement at a time. Check `main` and related open PRs, then reuse an existing PR where practical. Close duplicates only after verifying which changes supersede them.
- Preserve existing user flows. Add targeted regression tests for the defect and require full CI and review on the exact PR head before merging.
- After merging, check `main` CI, the automatic Render LIVE SHA, `/health`, and `/ready`. Do not deploy manually or bypass CI.
- Test with isolated data. Do not send real test broadcasts, edit production user data or roles, expose secrets, or retry uncertain deliveries. Risky migrations require verified reversibility and a backup.
- Keep the handoff short and update it in substantive PRs. Use `NOT STARTED`, `IN PROGRESS`, `CODE COMPLETE`, `DEPLOYED`, `VERIFIED`, or `BLOCKED` in the requirements registry. Real device and role acceptance require direct evidence.
- Mini App interface work follows the `apple-design` skill (`.claude/skills/apple-design/SKILL.md`, unmodified copy of emilkowalski/skills@68bb9f8, MIT). The owner's decisions win over it: no glass/translucent surfaces (skip its §12 materials), indigo + red + white palette, Unbounded/Onest fonts, the animated «Орбита» stays.
- Companion skills, same owner overrides: `mobile-native`, `improve-animations`, `break-ui` (emilkowalski/skills@f5ea3bc, MIT) for touch CSS, motion review and hostile-data checks; `tg-miniapp-ui`, `tg-classic-messages` (serejaris/telegram-skills@7cadf1d, MIT) for Telegram surfaces. For the 3D look: `shader-glsl` (iart-ai/webgl-animation-skills@e4430a8, MIT) and `threejs-performance` (CloudAI-X/threejs-skills@9dd1234, MIT); the app itself ships no 3D library.
