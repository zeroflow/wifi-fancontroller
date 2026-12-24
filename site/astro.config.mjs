import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';
import starlightBlog from 'starlight-blog';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig({
  site: 'https://fancontroller.arthofer.dev',
  vite: { plugins: [tailwindcss()] },
  markdown: {
    // D-08 (docs style guide): keep dashes literal so the prose lint can see
    // them in the built HTML. Quotes, ellipses and backticks keep the
    // smartypants defaults; German quotation marks are deferred.
    smartypants: { dashes: false },
    // Keep this explicit: Astro 6.4 dropped the default, and the @astrojs/mdx 5
    // that Starlight 0.38 brings in then renders every table in .mdx as text.
    gfm: true,
  },
  redirects: {
    '/rev-1-0': '/reference/hardware/rev-1-0/',
    '/rev-2-0': '/reference/hardware/rev-2-0/',
    '/rev-3-0': '/reference/hardware/rev-3-0/',
    '/rev-3-1': '/reference/hardware/rev-3-x/',
    '/rev-3-2': '/reference/hardware/rev-3-x/',
    '/rev-3-3': '/reference/hardware/rev-3-x/',
    '/rev-3-x': '/reference/hardware/rev-3-x/',
    '/rev-4-0': '/reference/hardware/rev-4-0/',
    // Rev 4.0 A/B-sample label, no docs page of its own yet
    '/rev-4-0b': 'https://github.com/zeroflow/wifi-fancontroller/blob/dev/fancontroller-rev4.0b-esp32c6.yaml',
  },
  integrations: [
    starlight({
      // Starlight v0.38 route middleware registration
      components: {
        Head: './src/components/StarlightHead.astro',
      },
      routeMiddleware: './src/routeData.ts',
      plugins: [starlightBlog()],
      title: 'ESP32 WiFi Fan Controller',
      // 19.1-01 (D-03): register the `de` Starlight i18n locale so `/de/...`
      // routes resolve for the curated legal-manual pages populated in plan 02.
      // Scope is narrow per D-03: only the curated PDF pages get German
      // content this phase; the rest of the site stays English/EN-fallback.
      locales: {
        root: { label: 'English', lang: 'en' },
        de: { label: 'Deutsch', lang: 'de' },
      },
      social: [
        {
          icon: 'github',
          label: 'GitHub',
          href: 'https://github.com/zeroflow/wifi-fancontroller',
        },
      ],
      favicon: '/favicon.ico',
      customCss: ['./src/styles/global.css'],
      sidebar: [
        {
          label: 'Getting Started',
          autogenerate: { directory: 'getting-started' },
        },
        {
          label: 'Reference',
          items: [
            { label: 'Overview', slug: 'reference' },
            { slug: 'reference/datasheet' },
            { slug: 'reference/compliance' },
            { slug: 'reference/fan-compatibility' },
            {
              label: 'Hardware',
              autogenerate: { directory: 'reference/hardware' },
            },
            {
              label: 'Modules',
              autogenerate: { directory: 'reference/modules' },
            },
            {
              label: 'Qwiic / STEMMA QT',
              items: [
                { label: 'General', slug: 'reference/qwiic' },
                { label: 'Combining Modules', slug: 'reference/qwiic/combining' },
                {
                  label: 'Expansion Board Examples',
                  autogenerate: { directory: 'reference/qwiic/examples' },
                },
              ],
            },
            { slug: 'reference/web-server' },
            { slug: 'reference/standalone' },
          ],
        },
      ],
    }),
  ],
});
