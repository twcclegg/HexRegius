// Stand-in for @tauri-apps/plugin-updater in the Linux/macOS fork build.
// Upstream's update feed only carries Windows installers, so this build never
// checks for updates: check() always reports "no update available".
export async function check() {
  return null;
}
