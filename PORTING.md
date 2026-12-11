# Porting plan: HexRegius on Linux (Mint) and macOS (M1)

Fork: `twcclegg/HexRegius`. Upstream: `Hippo-Regius/HexRegius` (GPL-3.0). Branch: `port/linux-macos`.
Goal: build and run on Linux Mint (x86_64, WebKitGTK) and on the M1 Air (WKWebView), and stay easy to merge with upstream.

## What we're starting from
- **Rust (src-tauri, ~9k lines):** already portable. `lib.rs` has Windows / macOS / other branches; the rest is plain std + serde/regex/quick-xml.
  Edition 2024 (Rust ≥ 1.85; Mint has 1.100).
- **Front end:** 33 ES modules, bundled by Vite. Six npm packages: `@tauri-apps/api` (+ `plugin-dialog`, `plugin-updater`),
  `three` (+ OrbitControls), `split.js`, `lucide`. The only Vite-specific use is `CHANGELOG.md?raw` in `updater.js`.
- **Windows-only:** the bundle targets (`nsis`, `msi`), the updater endpoint (upstream's Windows releases) and `windows_subsystem` (already cfg-gated).
- **Custom title bar:** `decorations: false` plus `window-controls.js`. This behaves differently on GNOME/Cinnamon and macOS.

## Decision needed: how to get the JS dependencies
| | A. Install npm, `npm ci --ignore-scripts` | B. npm-free build (recommended) |
|---|---|---|
| Effort | ~1–2 h | ~½ day |
| Changes to upstream files | none | small: import specifiers via a build step, `tauri.conf.json` build commands |
| Supply-chain exposure | npm back on the laptop (shims and deny rules removed); lockfile pins versions; `--ignore-scripts` blocks install hooks | no npm. Exact lockfile tarballs, fetched with curl and checked against the lockfile's sha512 |
| Works the same on Mint and M1 | yes | yes |

**B in detail:**
1. `cargo install tauri-cli --locked`: the Tauri CLI as a Rust crate, no npm.
2. `scripts/vendor.py`: for each package in `package-lock.json`, download the `resolved` tarball, verify its `integrity` (sha512),
   and extract only the ES-module files we import into `vendor/`. A manifest records each file's hash.
3. `scripts/build_frontend.py`: copy `src/` to `dist/`, rewrite bare imports (`'three'`, `'@tauri-apps/api/core'`, …) to
   `./vendor/...` paths, and drop the `?raw` import. This replaces Vite. It can't change behaviour, because it only rewrites import paths.
4. `tauri.conf.json`: `beforeBuildCommand` / `beforeDevCommand` run the Python script; `frontendDist: ../dist`. The dev
   server is no longer needed (rebuild + reload instead).

## Steps (either option)
1. **System deps.** Mint (sudo): `libwebkit2gtk-4.1-dev libssl-dev librsvg2-dev libxdo-dev`. M1: Xcode Command Line Tools only.
2. **Disable the updater in the fork.** It points at upstream's Windows releases. Remove the plugin (Cargo, capabilities,
   `tauri.conf.json` plugins block) and stub `updater.js` / the About-page check. All changes stay isolated in those spots.
3. **Platform config files instead of edits.** Tauri merges these over `tauri.conf.json`:
   - `tauri.linux.conf.json`: bundle targets `deb`, `appimage`; decide on native decorations if dragging or resizing the
     undecorated window misbehaves on Cinnamon.
   - `tauri.macos.conf.json`: bundle targets `app`, `dmg`; `titleBarStyle: "Overlay"` so the traffic lights show.
   - New `identifier` (e.g. `dev.clegg.hexregius`) so the fork never collides with upstream installs.
4. **Build:** `CARGO_BUILD_JOBS=4 cargo tauri build` (or `--no-bundle` to just get the binary). Check `df` first.
5. **Known Linux issues to check:** blank window on NVIDIA (`WEBKIT_DISABLE_DMABUF_RENDERER=1` workaround); WebGL for the
   3D view in WebKitGTK; native file dialogs (xdg portal); text in hex rows when the font is missing (Consolas/Segoe fallbacks).
6. **Tests:** `cargo fmt --check`, `cargo clippy --all-targets --locked -- -D warnings`, `cargo test --locked`, and
   `node --test tests/` (the node runtime is present; the tests need no packages). Gate on exit codes.
7. **Real-data smoke test (no car needed):** `dmacpro91/BMW-XDFs` ships S55 factory bins and "MapSwitchBase" bins with
   matching XDFs. Open `00005BA8135A01_original.bin` against `00005BA8135A01_MapSwitchBase.bin` and import
   `00005BA8135A01.xdf`. We should see ECU identification (MEVD17.2.G), a list of changed maps, named maps from the XDF, and 3D views.
   Once Abel's files arrive, the same flow becomes factory vs his tune.
8. **Then the M1:** clone, same steps (no apt), `cargo tauri build` produces a `.app`.

## Keeping it mergeable
- New files over edits: `PORTING.md`, `tauri.{linux,macos}.conf.json`, `scripts/*.py`, `vendor/` + manifest.
- Edits to upstream files kept to: `tauri.conf.json` build commands / identifier, updater removal, at most one
  `window-controls.js` platform check.
- `git fetch upstream && git merge upstream/main` periodically; re-run `vendor.py` when `package-lock.json` changes.
- **Upstream contributions:** not now. Read their full contributing / AI policy before proposing anything upstream.
