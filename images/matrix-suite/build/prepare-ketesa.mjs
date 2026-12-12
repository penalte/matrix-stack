// Adapt the pinned Ketesa sources for a single homeserver sharing Element Web's origin.
import { readFileSync, writeFileSync, globSync } from "node:fs";
import { dirname, relative } from "node:path";

function replace(file, pattern, replacement) {
    const source = readFileSync(file, "utf8");
    const updated = source.replace(pattern, replacement);
    if (source === updated) throw new Error("Review Ketesa integration in " + file);
    writeFileSync(file, updated);
}

// Never fall back to unrestricted login or overlay settings from a saved server.
const config = "src/utils/config.ts";
replace(config, /export const FetchConfig = async[\s\S]*?\/\/ Loads config from context/, `
export const FetchWellKnownConfig = async () => false;
export const FetchConfig = async () => {
  const response = await fetch("/admin/config.json", { cache: "no-store" });
  if (!response.ok) throw new Error("Missing Ketesa configuration");
  const settings = await response.json();
  if (new URL(settings.restrictBaseUrl).origin !== location.origin) {
    throw new Error("Open Ketesa on the configured Matrix public URL");
  }
  LoadConfig(settings);
  SetExternalAuthProvider(settings.externalAuthProvider);
};

// Loads config from context`);

// Use local instance branding without enabling etke.cc hosting and billing APIs.
const instance = "src/components/etke.cc/InstanceConfig.tsx";
replace(instance, /export const FetchInstanceConfig =[\s\S]*?export const GetInstanceConfig/, `
export const FetchInstanceConfig = async () => {
  const response = await fetch("/admin/instance.json", { cache: "no-store" });
  if (!response.ok) throw new Error("Missing Ketesa instance settings");
  instanceConfig = await response.json();
  notifyInstanceConfigListeners();
};

export const GetInstanceConfig`);

// Scope all first-party storage, including logout and the OAuth callback.
replace(config, "localStorage.clear()", "suiteStorage.clear()");
for (const file of globSync("src/**/*.{ts,tsx}")) {
    if (file.includes(".test.")) continue;
    const source = readFileSync(file, "utf8");
    if (!source.includes("localStorage.") && file !== config) continue;
    const path = relative(dirname(file), "src/suiteStorage");
    writeFileSync(file, `import { suiteStorage } from "./${path}";\n` +
        source.replaceAll(/\blocalStorage\./g, "suiteStorage."));
}
writeFileSync("src/suiteStorage.ts", `
const prefix = "matrix-suite.ketesa.";
export const suiteStorage = {
  getItem: (key: string) => localStorage.getItem(prefix + key),
  setItem: (key: string, value: string) => localStorage.setItem(prefix + key, value),
  removeItem: (key: string) => localStorage.removeItem(prefix + key),
  clear() {
    for (const key of Object.keys(localStorage)) {
      if (key.startsWith(prefix)) localStorage.removeItem(key);
    }
  },
};
`);
