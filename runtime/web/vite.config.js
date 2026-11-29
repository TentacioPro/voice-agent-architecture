import { defineConfig } from 'vite';
import { readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { brotliCompressSync, gzipSync } from 'node:zlib';

export default defineConfig({
  plugins: [{
    name: 'precompress-call-assets',
    apply: 'build',
    async writeBundle({ dir }, bundle) {
      for (const name of Object.keys(bundle)) {
        if (!/\.(js|css)$/.test(name)) continue;
        const file = join(dir, name);
        const source = await readFile(file);
        await Promise.all([
          writeFile(`${file}.br`, brotliCompressSync(source)),
          writeFile(`${file}.gz`, gzipSync(source)),
        ]);
      }
    },
  }],
});
