import { readFileSync, writeFileSync } from "node:fs";

function replace(path, before, after) {
    const source = readFileSync(path, "utf8");
    if (!source.includes(before)) {
        throw new Error(`The Element Admin patch no longer matches ${path}`);
    }
    writeFileSync(path, source.replace(before, after));
}

replace("vite.config.ts", "=> ({", '=> ({\n  base: "/admin/",');
replace("src/router.ts", "    routeTree,", '    routeTree,\n    basepath: "/admin",');

replace("src/constants.ts", "/callback", "/admin/callback");
