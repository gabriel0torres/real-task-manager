import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import type { Plugin } from "vite";

// For MIT packages published without their license file.
const MIT_TEXT = `Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.`;

/** Folder of the npm package a module belongs to, or null for our own code. */
function packageDir(moduleId: string): string | null {
  const id = moduleId.replace(/^\0/, "").split("?")[0].replaceAll("\\", "/");
  return id.match(/^.*\/node_modules\/(?:@[^/]+\/)?[^/]+/)?.[0] ?? null;
}

/**
 * Writes third-party-notices.txt next to the built UI, with the license of every
 * package in the bundle: most of them require the notice to go with the copies.
 */
export function thirdPartyNotices(alsoBundled: string[] = []): Plugin {
  return {
    name: "third-party-notices",
    apply: "build",
    generateBundle(_options, bundle) {
      const dirs = new Set(alsoBundled.map((name) => join(import.meta.dirname, "node_modules", name)));
      for (const chunk of Object.values(bundle)) {
        if (chunk.type !== "chunk") continue;
        for (const id of Object.keys(chunk.modules)) {
          const dir = packageDir(id);
          if (dir && existsSync(join(dir, "package.json"))) dirs.add(dir);
        }
      }
      const notices = new Map<string, string>();
      for (const dir of dirs) {
        const pkg = JSON.parse(readFileSync(join(dir, "package.json"), "utf-8"));
        const files = readdirSync(dir).filter((f) => /^(licen[sc]e|copying|notice)/i.test(f));
        const texts = files.map((f) => readFileSync(join(dir, f), "utf-8").trim());
        if (texts.length === 0) {
          if (pkg.license !== "MIT") this.error(`${pkg.name}: license text not found (${pkg.license}).`);
          const author = pkg.author?.name ?? pkg.author ?? `the ${pkg.name} authors`;
          const source = pkg.repository?.url ?? pkg.homepage ?? "";
          texts.push(`Copyright (c) ${author}\n${source}`.trim(), MIT_TEXT);
        }
        notices.set(`${pkg.name} ${pkg.version}`, [`License: ${pkg.license}`, ...texts].join("\n\n"));
      }
      const line = "=".repeat(78);
      this.emitFile({
        type: "asset",
        fileName: "third-party-notices.txt",
        source:
          "The RTS web interface includes the following third-party software.\n\n" +
          [...notices]
            .sort(([a], [b]) => a.localeCompare(b))
            .map(([name, text]) => `${line}\n${name}\n${line}\n${text}\n`)
            .join("\n"),
      });
    },
  };
}
